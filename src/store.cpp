#include "anpm/store.h"
#include "anpm/graph_codec.h"
#include "store_internal.hpp"

#include <openssl/sha.h>
#include <sqlite3.h>
#include <zlib.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <list>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_map>
#include <unordered_set>

namespace anpm::store_detail {

namespace fs = std::filesystem;

namespace {
thread_local std::string g_last_error;
thread_local int g_last_errno = 0;

void check_finite_json(const json &j) {
    if (j.is_number_float()) {
        double d = j.get<double>();
        if (!std::isfinite(d))
            throw std::invalid_argument("Out of range float values are not JSON compliant");
    } else if (j.is_array()) {
        for (const auto &v : j) check_finite_json(v);
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) check_finite_json(it.value());
    }
}

std::string iso_utc_now() {
    auto now = std::chrono::system_clock::now();
    auto secs = std::chrono::time_point_cast<std::chrono::seconds>(now);
    auto us = std::chrono::duration_cast<std::chrono::microseconds>(now - secs).count();
    std::time_t tt = std::chrono::system_clock::to_time_t(secs);
    std::tm tm_utc{};
    ::gmtime_r(&tt, &tm_utc);
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02d.%06lld+00:00",
                  tm_utc.tm_year + 1900, tm_utc.tm_mon + 1, tm_utc.tm_mday,
                  tm_utc.tm_hour, tm_utc.tm_min, tm_utc.tm_sec,
                  static_cast<long long>(us));
    return std::string(buf);
}

int64_t read_process_rss_bytes() {
    std::ifstream in("/proc/self/status");
    std::string line;
    while (std::getline(in, line)) {
        if (line.rfind("VmRSS:", 0) == 0) {
            std::istringstream iss(line.substr(6));
            int64_t kb = 0;
            if (iss >> kb) return kb * 1024;
        }
    }
    return -1;
}

bool is_hex64(std::string_view s) {
    return s.size() == 64 && s.find_first_not_of("0123456789abcdef") == std::string_view::npos;
}

} // namespace

void clear_error() {
    g_last_error.clear();
    g_last_errno = 0;
}

void set_error(const std::string &msg, int err) {
    g_last_error = msg;
    g_last_errno = err;
}

const char *last_error() { return g_last_error.c_str(); }
int last_errno() { return g_last_errno; }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

uint8_t *dup_bytes(const uint8_t *src, size_t n) {
    uint8_t *p = static_cast<uint8_t *>(std::malloc(n ? n : 1));
    if (!p) throw std::bad_alloc();
    if (n && src) std::memcpy(p, src, n);
    return p;
}

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, d.data()))
        throw std::runtime_error("SHA-256 failed");
    return d;
}

Digest sha256_sv(std::string_view sv) { return sha256_bytes(sv.data(), sv.size()); }

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char digits[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(digits[data[i] >> 4]);
        out.push_back(digits[data[i] & 0x0f]);
    }
    return out;
}

std::string to_hex(const Digest &d) { return to_hex(d.data(), d.size()); }

bool from_hex(std::string_view hex, Bytes &out) {
    if (hex.size() % 2 != 0) return false;
    out.clear();
    out.reserve(hex.size() / 2);
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    for (size_t i = 0; i < hex.size(); i += 2) {
        int hi = nib(hex[i]), lo = nib(hex[i + 1]);
        if (hi < 0 || lo < 0) return false;
        out.push_back(static_cast<uint8_t>((hi << 4) | lo));
    }
    return true;
}

bool from_hex_digest(std::string_view hex, Digest &out) {
    if (!is_hex64(hex)) return false;
    Bytes tmp;
    if (!from_hex(hex, tmp) || tmp.size() != 32) return false;
    std::memcpy(out.data(), tmp.data(), 32);
    return true;
}

std::string canonical_json(const json &j) {
    check_finite_json(j);
    return j.dump(-1, ' ', true);
}

std::string canonical_json_str(std::string_view raw) {
    return canonical_json(json::parse(raw));
}

Digest contract_digest(const json &contract) { return sha256_sv(canonical_json(contract)); }
std::string contract_id_hex(const json &contract) { return to_hex(contract_digest(contract)); }

uint32_t read_u32le(const uint8_t *p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

void append_u32le(Bytes &dst, uint32_t v) {
    dst.push_back(static_cast<uint8_t>(v & 0xff));
    dst.push_back(static_cast<uint8_t>((v >> 8) & 0xff));
    dst.push_back(static_cast<uint8_t>((v >> 16) & 0xff));
    dst.push_back(static_cast<uint8_t>((v >> 24) & 0xff));
}

uint32_t crc32_bytes(const uint8_t *data, size_t len) {
    return static_cast<uint32_t>(::crc32(0L, data, static_cast<uInt>(len)));
}

Bytes zlib_compress_level1(const uint8_t *data, size_t len) {
    uLongf bound = ::compressBound(static_cast<uLong>(len));
    Bytes out(bound);
    int rc = ::compress2(out.data(), &bound, data, static_cast<uLong>(len), 1);
    if (rc != Z_OK) throw std::runtime_error("zlib compression failed");
    out.resize(bound);
    return out;
}

Bytes zlib_decompress_bounded(const uint8_t *data, size_t len, size_t max_bytes) {
    Bytes buf(std::max<size_t>(1024, len * 2));
    while (buf.size() <= max_bytes) {
        uLongf out_len = static_cast<uLongf>(buf.size());
        int rc = ::uncompress(buf.data(), &out_len, data, static_cast<uLong>(len));
        if (rc == Z_OK) {
            buf.resize(out_len);
            return buf;
        }
        if (rc != Z_BUF_ERROR)
            throw std::invalid_argument("Invalid compressed evidence payload");
        if (buf.size() == max_bytes) break;
        buf.resize(std::min(max_bytes, buf.size() * 2));
    }
    throw std::invalid_argument("Oversized compressed evidence payload");
}

Bytes pack_evidence_json(const json &ev) {
    std::string raw = canonical_json(ev);
    Bytes raw_b(raw.begin(), raw.end());
    Bytes comp = zlib_compress_level1(raw_b.data(), raw_b.size());
    if (1 + comp.size() < raw_b.size()) {
        Bytes packed;
        packed.reserve(1 + comp.size());
        packed.push_back(0);
        packed.insert(packed.end(), comp.begin(), comp.end());
        return packed;
    }
    return raw_b;
}

json unpack_evidence_bytes(const uint8_t *data, size_t len) {
    if (!data || len == 0)
        throw std::invalid_argument("Empty evidence payload");
    if (data[0] == 0) {
        auto raw = zlib_decompress_bounded(data + 1, len - 1);
        return json::parse(raw.begin(), raw.end());
    }
    return json::parse(data, data + len);
}

bool is_numeric_qualified(const json &ev) {
    if (!ev.is_object()) return false;
    auto truthy = [&](const char *key) {
        auto it = ev.find(key);
        if (it == ev.end() || it->is_null()) return false;
        if (it->is_boolean()) return it->get<bool>();
        if (it->is_string()) return !it->get_ref<const std::string &>().empty();
        if (it->is_number()) return it->get<double>() != 0.0;
        return !it->empty();
    };
    auto sha = ev.find("teacher_answer_sha256");
    if (sha == ev.end() || !sha->is_string()) return false;
    return is_hex64(sha->get_ref<const std::string &>()) &&
           truthy("teacher_request_id") && truthy("proof") && truthy("teacher_equation");
}

Bytes read_entire_file(const fs::path &p) {
    int fd = ::open(p.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot open " + p.string() + ": " + std::strerror(errno));
    struct stat st {};
    if (::fstat(fd, &st) != 0) {
        int e = errno;
        ::close(fd);
        throw OsError(e, "Cannot stat " + p.string());
    }
    Bytes out(static_cast<size_t>(st.st_size));
    size_t pos = 0;
    while (pos < out.size()) {
        ssize_t n = ::read(fd, out.data() + pos, out.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int e = n < 0 ? errno : EIO;
            ::close(fd);
            throw OsError(e, "Incomplete read: " + p.string());
        }
        pos += static_cast<size_t>(n);
    }
    ::close(fd);
    return out;
}

void fsync_directory(const fs::path &p) {
    int fd = ::open(p.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot open directory " + p.string());
    int rc = ::fsync(fd);
    int e = errno;
    ::close(fd);
    if (rc != 0)
        throw OsError(e, "Cannot sync directory " + p.string());
}

void ensure_directory_synced(const fs::path &p) {
    if (fs::is_directory(p)) return;
    if (p.has_parent_path() && p.parent_path() != p)
        ensure_directory_synced(p.parent_path());
    std::error_code ec;
    fs::create_directory(p, ec);
    if (ec && !fs::is_directory(p))
        throw OsError(ec.value(), "Cannot create directory " + p.string());
    if (p.has_parent_path() && p.parent_path() != p)
        fsync_directory(p.parent_path());
}

} // namespace anpm::store_detail

using namespace anpm::store_detail;
namespace fs = std::filesystem;

namespace {

constexpr size_t HDR_SIZE = 28;
constexpr std::string_view MAGIC_V1 = "ANPMram1";
constexpr std::string_view MAGIC_V2 = "ANPMram2";

struct DigestHash {
    size_t operator()(const Digest &d) const noexcept {
        size_t h = 0;
        std::memcpy(&h, d.data(), sizeof(h));
        return h;
    }
};

struct PackedRecord {
    Bytes contract;
    Bytes program;
    Bytes provenance;
    Bytes nodes;
    Bytes edges;

    Bytes serialize() const {
        Bytes body;
        body.reserve(HDR_SIZE + contract.size() + program.size() + provenance.size() +
                     nodes.size() + edges.size() + 32);
        body.insert(body.end(), MAGIC_V2.begin(), MAGIC_V2.end());
        for (size_t len : {contract.size(), program.size(), provenance.size(), nodes.size(), edges.size()})
            append_u32le(body, static_cast<uint32_t>(len));
        for (const Bytes *part : {&contract, &program, &provenance, &nodes, &edges})
            body.insert(body.end(), part->begin(), part->end());
        auto sig = sha256_bytes(body.data(), body.size());
        body.insert(body.end(), sig.begin(), sig.end());
        return body;
    }

    json executable_fields() const {
        if (!nodes.empty()) {
            json g = unpack_graph_cpp(nodes.data(), nodes.size(), edges.data(), edges.size());
            json prog = json::array();
            for (const auto &n : g.at("nodes")) prog.push_back(n.at("op"));
            return json{{"graph", std::move(g)}, {"program", std::move(prog)}};
        }
        return json{{"program", json::parse(program.begin(), program.end())}};
    }

    json to_public(bool include_evidence) const {
        json out = executable_fields();
        out["contract"] = json::parse(contract.begin(), contract.end());
        out["provenance"] = include_evidence
                                ? unpack_evidence_bytes(provenance.data(), provenance.size())
                                : json::object();
        return out;
    }
};

PackedRecord read_packed_file(const fs::path &file, const Digest &expected_key) {
    Bytes raw = read_entire_file(file);
    if (raw.size() < HDR_SIZE + 32)
        throw std::invalid_argument("Invalid checkpoint checksum: " + file.string());
    const size_t body_len = raw.size() - 32;
    auto sig = sha256_bytes(raw.data(), body_len);
    if (std::memcmp(sig.data(), raw.data() + body_len, 32) != 0)
        throw std::invalid_argument("Invalid checkpoint checksum: " + file.string());
    std::string_view magic(reinterpret_cast<const char *>(raw.data()), 8);
    if (magic != MAGIC_V1 && magic != MAGIC_V2)
        throw std::invalid_argument("Invalid checkpoint header: " + file.string());
    std::array<uint32_t, 5> lens{};
    size_t total = HDR_SIZE + 32;
    for (size_t i = 0; i < 5; ++i) {
        lens[i] = read_u32le(raw.data() + 8 + i * 4);
        if (lens[i] > raw.size() - total)
            throw std::invalid_argument("Invalid checkpoint header: " + file.string());
        total += lens[i];
    }
    if (total != raw.size())
        throw std::invalid_argument("Invalid checkpoint header: " + file.string());
    size_t pos = HDR_SIZE;
    auto slice = [&](uint32_t n) {
        Bytes b(raw.begin() + pos, raw.begin() + pos + n);
        pos += n;
        return b;
    };
    PackedRecord rec{slice(lens[0]), slice(lens[1]), slice(lens[2]), slice(lens[3]), slice(lens[4])};
    if (sha256_bytes(rec.contract.data(), rec.contract.size()) != expected_key)
        throw std::invalid_argument("Checkpoint contract mismatch: " + file.string());
    try {
        if (magic == MAGIC_V1) {
            if (!rec.nodes.empty()) {
                json g = read_v1_graph_cpp(rec.nodes.data(), rec.nodes.size(),
                                           rec.edges.data(), rec.edges.size());
                json prog = json::array();
                for (const auto &n : g.at("nodes")) prog.push_back(n.at("op"));
                auto [n2, e2] = pack_graph_cpp(g, prog);
                rec.nodes = std::move(n2);
                rec.edges = std::move(e2);
            }
            json ev = json::parse(rec.provenance.begin(), rec.provenance.end());
            rec.provenance = pack_evidence_json(ev);
        }
        json row = rec.to_public(true);
        if (!row["contract"].is_object() || !row["provenance"].is_object())
            throw std::invalid_argument("Invalid record fields");
        if (!rec.nodes.empty()) {
            auto [n2, e2] = pack_graph_cpp(row["graph"], row["program"]);
            if (n2 != rec.nodes || e2 != rec.edges || !rec.program.empty())
                throw std::invalid_argument("Invalid binary expression");
        } else if (!rec.edges.empty() || !row["program"].is_array()) {
            throw std::invalid_argument("Invalid procedure");
        }
    } catch (const std::exception &e) {
        throw std::invalid_argument("Invalid checkpoint payload: " + file.string() + ": " + e.what());
    }
    return rec;
}

struct HotEntry {
    Digest key{};
    bool is_pending = false;
    bool numeric_qualified = false;
    Bytes contract;
    Bytes program;
    Bytes provenance;
    Bytes nodes;
    Bytes edges;

    size_t weight() const {
        size_t w = 32 + sizeof(HotEntry);
        w += program.size() + nodes.size() + edges.size();
        if (is_pending) w += contract.size() + provenance.size();
        return w;
    }

    json executable_fields() const {
        if (!nodes.empty()) {
            json g = unpack_graph_cpp(nodes.data(), nodes.size(), edges.data(), edges.size());
            json prog = json::array();
            for (const auto &n : g.at("nodes")) prog.push_back(n.at("op"));
            return json{{"graph", std::move(g)}, {"program", std::move(prog)}};
        }
        return json{{"program", json::parse(program.begin(), program.end())}};
    }

    PackedRecord to_packed() const {
        return PackedRecord{contract, program, provenance, nodes, edges};
    }

    static HotEntry make_resident(const Digest &k, const PackedRecord &p) {
        HotEntry e;
        e.key = k;
        e.is_pending = false;
        e.program = p.program;
        e.nodes = p.nodes;
        e.edges = p.edges;
        e.numeric_qualified = is_numeric_qualified(
            unpack_evidence_bytes(p.provenance.data(), p.provenance.size()));
        return e;
    }

    static HotEntry make_pending(const Digest &k, const PackedRecord &p) {
        HotEntry e;
        e.key = k;
        e.is_pending = true;
        e.contract = p.contract;
        e.program = p.program;
        e.provenance = p.provenance;
        e.nodes = p.nodes;
        e.edges = p.edges;
        e.numeric_qualified = is_numeric_qualified(
            unpack_evidence_bytes(p.provenance.data(), p.provenance.size()));
        return e;
    }
};

struct AuxKey {
    std::string category;
    Digest id{};
    bool operator==(const AuxKey &) const = default;
};

struct AuxKeyHash {
    size_t operator()(const AuxKey &k) const noexcept {
        size_t h1 = std::hash<std::string>{}(k.category);
        size_t h2 = DigestHash{}(k.id);
        return h1 ^ (h2 + 0x9e3779b97f4a7c15ULL + (h1 << 6) + (h1 >> 2));
    }
};

struct AuxEntry {
    AuxKey key;
    Bytes data;
    size_t weight() const { return sizeof(AuxEntry) + key.category.size() + 32 + data.size(); }
};

bool valid_policy(std::string_view p) {
    return p == "always" || p == "batch" || p == "manual";
}

std::unordered_map<std::string, std::string> parse_policies(const char *raw) {
    std::unordered_map<std::string, std::string> out;
    if (!raw || !*raw) return out;
    auto j = json::parse(raw);
    if (!j.is_object())
        throw std::invalid_argument("Invalid ANPM checkpoint policy override");
    for (auto it = j.begin(); it != j.end(); ++it) {
        if (it.key().empty() || !it.value().is_string() ||
            !valid_policy(it.value().get_ref<const std::string &>()))
            throw std::invalid_argument("Invalid ANPM checkpoint policy override");
        out.emplace(it.key(), it.value().get<std::string>());
    }
    return out;
}

std::mutex g_pending_mutex;
std::unordered_set<anpm_store *> g_pending_stores;
bool g_atexit_registered = false;

void flush_all_pending_atexit();

} // namespace

struct anpm_store {
    fs::path dir;
    uint64_t budget_bytes = 64ULL * 1024 * 1024;
    std::string sync_policy = "always";
    uint32_t batch_size = 16;
    std::unordered_map<std::string, std::string> root_policies;
    std::unordered_map<std::string, std::string> op_policies;
    pid_t owner_pid = 0;

    anpm_store_hooks hooks{};
    std::recursive_mutex lock;

    std::list<HotEntry> hot_list;
    std::unordered_map<Digest, std::list<HotEntry>::iterator, DigestHash> hot_map;
    std::unordered_set<Digest, DigestHash> dirty;
    std::unordered_set<Digest, DigestHash> batch_pending;
    bool has_batch_pending = false;

    std::list<AuxEntry> aux_list;
    std::unordered_map<AuxKey, std::list<AuxEntry>::iterator, AuxKeyHash> aux_map;

    std::unordered_map<Digest, int64_t, DigestHash> layout_ctime;
    std::map<std::string, std::string> checkpoint_errors;
    uint64_t retained_bytes = 0;
    std::string last_learning_utc;

    anpm_store(const fs::path &d, uint64_t budget, std::string policy, uint32_t batch,
               std::unordered_map<std::string, std::string> rp,
               std::unordered_map<std::string, std::string> op)
        : dir(fs::weakly_canonical(d)),
          budget_bytes(budget),
          sync_policy(std::move(policy)),
          batch_size(batch),
          root_policies(std::move(rp)),
          op_policies(std::move(op)),
          owner_pid(::getpid()) {
        std::lock_guard g(g_pending_mutex);
        if (!g_atexit_registered) {
            std::atexit(flush_all_pending_atexit);
            g_atexit_registered = true;
        }
    }

    ~anpm_store() {
        std::lock_guard g(g_pending_mutex);
        g_pending_stores.erase(this);
    }

    fs::path file_for(const Digest &k) const { return dir / (to_hex(k) + ".apm"); }

    struct LockGuard {
        int fd = -1;
        bool exists = false;
        LockGuard() = default;
        LockGuard(int f, bool ex) : fd(f), exists(ex) {}
        ~LockGuard() {
            if (fd >= 0) ::close(fd);
        }
        LockGuard(const LockGuard &) = delete;
        LockGuard &operator=(const LockGuard &) = delete;
        LockGuard(LockGuard &&o) noexcept : fd(o.fd), exists(o.exists) { o.fd = -1; }
    };

    LockGuard acquire_read_lock() {
        fs::path lp = dir / ".admit.lock";
        int fd = ::open(lp.c_str(), O_RDONLY | O_CLOEXEC);
        if (fd < 0 && errno == ENOENT) {
            bool any_apm = false;
            if (fs::is_directory(dir)) {
                for (const auto &it : fs::directory_iterator(dir)) {
                    if (it.path().extension() == ".apm") { any_apm = true; break; }
                }
            }
            if (!any_apm) return LockGuard(-1, false);
            fd = ::open(lp.c_str(), O_CREAT | O_WRONLY | O_APPEND | O_CLOEXEC, 0644);
        }
        if (fd < 0)
            throw OsError(errno, "Cannot open checkpoint lock");
        while (::flock(fd, LOCK_SH) != 0) {
            if (errno == EINTR) continue;
            int e = errno;
            ::close(fd);
            throw OsError(e, "Cannot acquire shared checkpoint lock");
        }
        return LockGuard(fd, true);
    }

    LockGuard acquire_exclusive_lock() {
        ensure_directory_synced(dir);
        fs::path lp = dir / ".admit.lock";
        int fd = ::open(lp.c_str(), O_CREAT | O_WRONLY | O_APPEND | O_CLOEXEC, 0644);
        if (fd < 0)
            throw OsError(errno, "Cannot open exclusive checkpoint lock");
        while (::flock(fd, LOCK_EX) != 0) {
            if (errno == EINTR) continue;
            int e = errno;
            ::close(fd);
            throw OsError(e, "Cannot acquire exclusive checkpoint lock");
        }
        return LockGuard(fd, true);
    }

    void do_fsync_fd(int fd) {
        if (hooks.fsync_fd) {
            if (hooks.fsync_fd(hooks.ctx, fd) != 0)
                throw OsError(last_errno() ? last_errno() : EIO,
                              std::string(last_error()).empty() ? "fsync hook failed" : last_error());
            return;
        }
        if (::fsync(fd) != 0)
            throw OsError(errno, "fsync checkpoint failed");
    }

    void do_fsync_dir(const fs::path &p) {
        if (hooks.fsync_dir) {
            if (hooks.fsync_dir(hooks.ctx, p.c_str()) != 0)
                throw OsError(last_errno() ? last_errno() : EIO,
                              std::string(last_error()).empty() ? "fsync_dir hook failed" : last_error());
            return;
        }
        fsync_directory(p);
    }

    void track_component(const Digest &k, const json &ctx) {
        if (ctx.is_object() && ctx.value("policy", "") == "typed-component-v1") {
            std::string dom = ctx.value("domain", "");
            if (dom == "basic_math" || dom == "basic_economics")
                layout_ctime.emplace(k, -1);
        }
    }

    void put_hot(HotEntry entry) {
        auto it = hot_map.find(entry.key);
        if (it != hot_map.end()) {
            retained_bytes -= it->second->weight();
            hot_list.erase(it->second);
            hot_map.erase(it);
        }
        retained_bytes += entry.weight();
        hot_list.push_back(std::move(entry));
        auto lit = std::prev(hot_list.end());
        hot_map[lit->key] = lit;
    }

    void erase_hot(const Digest &k) {
        auto it = hot_map.find(k);
        if (it != hot_map.end()) {
            retained_bytes -= it->second->weight();
            hot_list.erase(it->second);
            hot_map.erase(it);
        }
    }

    void discard_aux(const AuxKey &k) {
        auto it = aux_map.find(k);
        if (it != aux_map.end()) {
            retained_bytes -= it->second->weight();
            aux_list.erase(it->second);
            aux_map.erase(it);
        }
    }

    void mark_clean(const Digest &k) {
        dirty.erase(k);
        if (has_batch_pending) {
            batch_pending.erase(k);
            if (batch_pending.empty()) has_batch_pending = false;
        }
        if (dirty.empty()) {
            std::lock_guard g(g_pending_mutex);
            g_pending_stores.erase(this);
        }
    }

    void agree_or_throw(const PackedRecord &prior, const PackedRecord &candidate) {
        if (prior.contract == candidate.contract &&
            prior.nodes == candidate.nodes && prior.edges == candidate.edges) {
            if (prior.program == candidate.program) return;
            if (prior.nodes.empty() &&
                goods_verify_program_cpp(json::parse(prior.contract.begin(), prior.contract.end()),
                                         json::parse(prior.program.begin(), prior.program.end()),
                                         json::parse(candidate.program.begin(), candidate.program.end())))
                return;
        }
        throw std::invalid_argument("A conflicting computation already occupies this contract");
    }

    void refresh_component(const Digest &k) {
        auto lit = layout_ctime.find(k);
        if (lit == layout_ctime.end() || dirty.count(k) || !hot_map.count(k))
            return;
        fs::path path = file_for(k);
        struct stat st {};
        if (::stat(path.c_str(), &st) != 0) return;
        int64_t ver = static_cast<int64_t>(st.st_ctim.tv_sec) * 1000000000LL + st.st_ctim.tv_nsec;
        if (ver != lit->second) {
            auto rlock = acquire_read_lock();
            struct stat st2 {};
            if (::stat(path.c_str(), &st2) != 0) return;
            int64_t actual = static_cast<int64_t>(st2.st_ctim.tv_sec) * 1000000000LL + st2.st_ctim.tv_nsec;
            PackedRecord full = read_packed_file(path, k);
            const auto &prior = *hot_map.at(k);
            if (prior.program != full.program || prior.nodes != full.nodes || prior.edges != full.edges) {
                PackedRecord prior_as_packed = full;
                prior_as_packed.program = prior.program;
                prior_as_packed.nodes = prior.nodes;
                prior_as_packed.edges = prior.edges;
                agree_or_throw(prior_as_packed, full);
                put_hot(HotEntry::make_resident(k, full));
            }
            lit->second = actual;
        }
    }

    bool recover_file(const fs::path &file, Digest &out_key, PackedRecord &out_rec) {
        try {
            if (!from_hex_digest(file.stem().string(), out_key))
                throw std::invalid_argument("Invalid checkpoint filename: " + file.string());
            out_rec = read_packed_file(file, out_key);
        } catch (const std::exception &e) {
            checkpoint_errors[file.filename().string()] = e.what();
            return false;
        }
        checkpoint_errors.erase(file.filename().string());
        track_component(out_key, json::parse(out_rec.contract.begin(), out_rec.contract.end()));
        return true;
    }

    void load_startup() {
        const uint64_t min_entry = 32 + sizeof(HotEntry);
        auto rlock = acquire_read_lock();
        if (!rlock.exists || !fs::is_directory(dir)) return;
        for (const auto &it : fs::directory_iterator(dir)) {
            if (it.path().extension() != ".apm") continue;
            if (retained_bytes >= budget_bytes || (budget_bytes - retained_bytes) < min_entry)
                break;
            Digest k{};
            PackedRecord rec;
            if (recover_file(it.path(), k, rec)) {
                HotEntry res = HotEntry::make_resident(k, rec);
                if (res.weight() <= (budget_bytes - retained_bytes))
                    put_hot(std::move(res));
            }
        }
    }

    bool read_checkpoint(const Digest &k, PackedRecord &out) {
        fs::path target = file_for(k);
        if (!fs::exists(target)) return false;
        try {
            out = read_packed_file(target, k);
        } catch (const std::exception &e) {
            checkpoint_errors[target.filename().string()] = e.what();
            throw;
        }
        checkpoint_errors.erase(target.filename().string());
        track_component(k, json::parse(out.contract.begin(), out.contract.end()));
        return true;
    }

    PackedRecord save_under_lock(const Digest &k, const PackedRecord &candidate,
                                 std::vector<fs::path> &written) {
        fs::path target = file_for(k);
        if (fs::exists(target)) {
            PackedRecord prior = read_packed_file(target, k);
            agree_or_throw(prior, candidate);
            do_fsync_dir(dir);
            return prior;
        }
        if (hooks.before_commit)
            hooks.before_commit(hooks.ctx, dir.c_str(), "", "");
        Bytes serialized = candidate.serialize();
        std::string tmpl = (dir / ".writing-XXXXXX").string();
        int fd = ::mkstemp(tmpl.data());
        if (fd < 0) throw OsError(errno, "Cannot create temp checkpoint");
        bool renamed = false;
        try {
            size_t pos = 0;
            while (pos < serialized.size()) {
                ssize_t n = ::write(fd, serialized.data() + pos, serialized.size() - pos);
                if (n < 0 && errno == EINTR) continue;
                if (n <= 0) throw OsError(errno, "Failed writing checkpoint");
                pos += static_cast<size_t>(n);
            }
            do_fsync_fd(fd);
            ::close(fd);
            fd = -1;
            if (::rename(tmpl.c_str(), target.c_str()) != 0)
                throw OsError(errno, "Failed renaming checkpoint");
            renamed = true;
            try {
                do_fsync_dir(dir);
            } catch (const OsError &) {
                ::unlink(target.c_str());
                try { do_fsync_dir(dir); } catch (...) {}
                throw;
            }
        } catch (...) {
            if (fd >= 0) ::close(fd);
            if (!renamed) ::unlink(tmpl.c_str());
            throw;
        }
        written.push_back(target);
        return candidate;
    }

    bool flush_keys(const std::vector<Digest> &keys, const Digest *capture_key,
                    PackedRecord *captured_out) {
        bool did_capture = false;
        if (keys.empty()) return false;
        std::vector<fs::path> written;
        try {
            auto ex = acquire_exclusive_lock();
            for (const auto &k : keys) {
                auto it = hot_map.find(k);
                if (it == hot_map.end() || !it->second->is_pending) continue;
                PackedRecord cand = it->second->to_packed();
                PackedRecord saved = save_under_lock(k, cand, written);
                put_hot(HotEntry::make_resident(k, saved));
                mark_clean(k);
                if (capture_key && *capture_key == k && captured_out) {
                    *captured_out = std::move(saved);
                    did_capture = true;
                }
            }
        } catch (...) {
            if (hooks.committed) {
                for (const auto &p : written)
                    hooks.committed(hooks.ctx, dir.c_str(), "Pathway admitted", p.c_str());
            }
            throw;
        }
        if (hooks.committed) {
            for (const auto &p : written)
                hooks.committed(hooks.ctx, dir.c_str(), "Pathway admitted", p.c_str());
        }
        return did_capture;
    }

    bool trim(const Digest *capture_key, PackedRecord *captured_out) {
        bool did_capture = false;
        while (retained_bytes > budget_bytes) {
            if (!aux_list.empty()) {
                discard_aux(aux_list.front().key);
                continue;
            }
            if (hot_list.empty()) break;
            Digest oldest = hot_list.front().key;
            if (dirty.count(oldest)) {
                if (flush_keys({oldest}, capture_key, captured_out))
                    did_capture = true;
                continue;
            }
            erase_hot(oldest);
        }
        return did_capture;
    }

    std::string policy_for(const json &ctx) const {
        std::string root = ctx.is_object() && ctx.contains("domain") && ctx["domain"].is_string()
                               ? ctx["domain"].get<std::string>()
                               : "";
        std::string op_part = ctx.is_object() && ctx.contains("operation") && ctx["operation"].is_string()
                                  ? ctx["operation"].get<std::string>()
                                  : "";
        std::string full_op = root + "." + op_part;
        auto oit = op_policies.find(full_op);
        if (oit != op_policies.end()) return oit->second;
        auto rit = root_policies.find(root);
        if (rit != root_policies.end()) return rit->second;
        return sync_policy;
    }

    // Returns 0 = not found, 1 = found in hot (possibly resident), 2 = loaded from disk (out_packed valid)
    int get_entry(const Digest &k, HotEntry &out_hot, PackedRecord &out_packed) {
        if (retained_bytes > budget_bytes)
            trim(nullptr, nullptr);
        auto it = hot_map.find(k);
        if (it != hot_map.end()) {
            refresh_component(k);
            it = hot_map.find(k);
            hot_list.splice(hot_list.end(), hot_list, it->second);
            out_hot = *it->second;
            return 1;
        }
        fs::path f = file_for(k);
        struct stat st {};
        if (::stat(f.c_str(), &st) != 0 && errno == ENOENT)
            return 0;
        auto rlock = acquire_read_lock();
        if (!rlock.exists || !read_checkpoint(k, out_packed))
            return 0;
        put_hot(HotEntry::make_resident(k, out_packed));
        trim(nullptr, nullptr);
        return 2;
    }

    PackedRecord hydrate_full(const Digest &k, int state, const HotEntry &hot, const PackedRecord &loaded) {
        if (state == 2) return loaded;
        if (hot.is_pending) return hot.to_packed();
        PackedRecord full;
        if (!read_checkpoint(k, full))
            throw std::invalid_argument("Missing checkpoint for resident pathway " + to_hex(k));
        if (hot.program != full.program || hot.nodes != full.nodes || hot.edges != full.edges) {
            PackedRecord prior_as_packed = full;
            prior_as_packed.program = hot.program;
            prior_as_packed.nodes = hot.nodes;
            prior_as_packed.edges = hot.edges;
            agree_or_throw(prior_as_packed, full);
            put_hot(HotEntry::make_resident(k, full));
        }
        return full;
    }

    json resident_view_no_evidence(const Digest &k, const HotEntry &res) {
        fs::path file = file_for(k);
        auto rlock = acquire_read_lock();
        int fd = ::open(file.c_str(), O_RDONLY | O_CLOEXEC);
        if (fd < 0)
            throw OsError(errno, "Cannot open checkpoint " + file.string());
        uint8_t header[HDR_SIZE];
        ssize_t n = ::read(fd, header, HDR_SIZE);
        struct stat st {};
        bool stat_ok = (::fstat(fd, &st) == 0);
        if (n != static_cast<ssize_t>(HDR_SIZE) || !stat_ok) {
            ::close(fd);
            throw std::invalid_argument("Invalid checkpoint header: " + file.string());
        }
        std::string_view magic(reinterpret_cast<const char *>(header), 8);
        uint32_t clen = read_u32le(header + 8);
        uint64_t sum = HDR_SIZE + 32;
        for (size_t i = 0; i < 5; ++i) sum += read_u32le(header + 8 + i * 4);
        if ((magic != MAGIC_V1 && magic != MAGIC_V2) || sum != static_cast<uint64_t>(st.st_size)) {
            ::close(fd);
            throw std::invalid_argument("Invalid checkpoint framing: " + file.string());
        }
        Bytes contract_b(clen);
        size_t pos = 0;
        while (pos < clen) {
            ssize_t r = ::read(fd, contract_b.data() + pos, clen - pos);
            if (r < 0 && errno == EINTR) continue;
            if (r <= 0) break;
            pos += static_cast<size_t>(r);
        }
        ::close(fd);
        if (pos != clen || sha256_bytes(contract_b.data(), clen) != k)
            throw std::invalid_argument("Checkpoint contract mismatch: " + file.string());
        json out = res.executable_fields();
        out["contract"] = json::parse(contract_b.begin(), contract_b.end());
        out["provenance"] = json::object();
        return out;
    }

    json measure_json(bool scene_disk) {
        std::lock_guard g(lock);
        for (const auto &[k, _] : layout_ctime)
            refresh_component(k);
        uint64_t b_contract = 0, b_program = 0, b_provenance = 0, b_nodes = 0, b_edges = 0;
        uint64_t b_cids = 0, b_layout = 0, b_overhead = sizeof(*this);
        uint64_t graph_nodes = 0, graph_edges = 0, graph_opcodes = 0, graph_headers = 0, graph_operands = 0;
        if (!layout_ctime.empty())
            b_layout = layout_ctime.size() * (32 + sizeof(int64_t));
        for (const auto &e : hot_list) {
            b_cids += 32;
            b_overhead += sizeof(HotEntry);
            b_program += e.program.size();
            b_nodes += e.nodes.size();
            b_edges += e.edges.size();
            if (e.is_pending) {
                b_contract += e.contract.size();
                b_provenance += e.provenance.size();
            }
            if (!e.nodes.empty()) {
                uint32_t w = 0, n = 0, ed = 0;
                layout_graph_cpp(e.nodes.data(), e.nodes.size(), e.edges.data(), e.edges.size(), w, n, ed);
                graph_nodes += n;
                graph_edges += ed;
                graph_opcodes += n;
                graph_headers += 1 + w;
                graph_operands += static_cast<uint64_t>(w) * ed;
            }
        }
        json breakdown = {
            {"contract", b_contract},
            {"program", b_program},
            {"provenance", b_provenance},
            {"nodes", b_nodes},
            {"edges", b_edges},
            {"contract_ids", b_cids},
            {"index_and_bookkeeping", b_overhead},
        };
        if (b_layout > 0) breakdown["layout_version_index"] = b_layout;
        json aux_payloads = json::object();
        for (const auto &a : aux_list) {
            const auto &cat = a.key.category;
            breakdown[cat] = breakdown.value(cat, uint64_t(0)) + a.data.size();
            aux_payloads[cat] = aux_payloads.value(cat, uint64_t(0)) + a.data.size();
            b_overhead += sizeof(AuxEntry) + cat.size() + 32;
        }
        breakdown["index_and_bookkeeping"] = b_overhead;
        uint64_t resident_total = 0;
        for (auto it = breakdown.begin(); it != breakdown.end(); ++it)
            resident_total += it.value().get<uint64_t>();

        uint64_t ck_records = 0, ck_bytes = 0;
        if (fs::is_directory(dir)) {
            for (const auto &it : fs::directory_iterator(dir)) {
                if (it.path().extension() == ".apm" && it.is_regular_file()) {
                    ++ck_records;
                    std::error_code ec;
                    auto sz = fs::file_size(it.path(), ec);
                    if (!ec) ck_bytes += sz;
                }
            }
        }
        int64_t rss = read_process_rss_bytes();
        json out = {
            {"schema", "anpm.pathway-memory.v1"},
            {"native_store", true},
            {"checkpoint_errors", checkpoint_errors},
            {"measured_at_utc", iso_utc_now()},
            {"last_learning_at_utc", last_learning_utc.empty() ? json(nullptr) : json(last_learning_utc)},
            {"resident_bytes", resident_total},
            {"breakdown", std::move(breakdown)},
            {"contract_id_payload_bytes", 32ULL * hot_list.size()},
            {"entry_budget_used_bytes", retained_bytes},
            {"auxiliary_payload_bytes", std::move(aux_payloads)},
            {"resident_records", hot_list.size()},
            {"checkpoint_records", ck_records},
            {"checkpoint_bytes", ck_bytes},
            {"pending_records", dirty.size()},
            {"budget_bytes", budget_bytes},
            {"process_rss_bytes", rss < 0 ? json(nullptr) : json(rss)},
            {"sync_policy", sync_policy},
            {"batch_size", batch_size},
            {"root_policies", root_policies},
            {"operation_policies", op_policies},
            {"shared_opcode_table_bytes", 0},
            {"graph_opcode_bytes", graph_opcodes},
            {"graph_header_bytes", graph_headers},
            {"graph_operand_bytes", graph_operands},
            {"graph_nodes", graph_nodes},
            {"graph_edges", graph_edges},
        };
        if (scene_disk) {
            uint64_t sc_files = 0, sc_bytes = 0;
            fs::path sc_dir = dir / "scene-pathways-v1";
            if (fs::is_directory(sc_dir)) {
                for (const auto &it : fs::directory_iterator(sc_dir)) {
                    if (it.path().extension() == ".bin" && is_hex64(it.path().stem().string()) &&
                        it.is_regular_file()) {
                        ++sc_files;
                        std::error_code ec;
                        auto sz = fs::file_size(it.path(), ec);
                        if (!ec) sc_bytes += sz;
                    }
                }
            }
            out["scene_checkpoint_files"] = sc_files;
            out["scene_checkpoint_bytes"] = sc_bytes;
        }
        return out;
    }

    json list_records(bool include_evidence) {
        std::vector<HotEntry> hot_copy;
        std::vector<fs::path> remaining;
        {
            std::lock_guard g(lock);
            auto rlock = acquire_read_lock();
            for (const auto &[k, _] : layout_ctime)
                refresh_component(k);
            std::unordered_set<std::string> res_names;
            hot_copy.reserve(hot_list.size());
            for (const auto &e : hot_list) {
                hot_copy.push_back(e);
                res_names.insert(to_hex(e.key));
            }
            if (rlock.exists && fs::is_directory(dir)) {
                for (const auto &it : fs::directory_iterator(dir)) {
                    if (it.path().extension() == ".apm" && !res_names.count(it.path().stem().string()))
                        remaining.push_back(it.path());
                }
            }
        }
        std::vector<std::pair<Digest, json>> rows;
        for (const auto &e : hot_copy) {
            if (!e.is_pending) {
                if (!include_evidence) {
                    try {
                        rows.emplace_back(e.key, resident_view_no_evidence(e.key, e));
                    } catch (const std::exception &ex) {
                        std::lock_guard g(lock);
                        checkpoint_errors[file_for(e.key).filename().string()] = ex.what();
                    }
                    continue;
                }
                Digest k{};
                PackedRecord rec;
                bool ok = false;
                {
                    std::lock_guard g(lock);
                    ok = recover_file(file_for(e.key), k, rec);
                }
                if (ok) rows.emplace_back(k, rec.to_public(true));
            } else {
                rows.emplace_back(e.key, e.to_packed().to_public(include_evidence));
            }
        }
        for (const auto &f : remaining) {
            Digest k{};
            PackedRecord rec;
            bool ok = false;
            {
                std::lock_guard g(lock);
                ok = recover_file(f, k, rec);
            }
            if (ok) rows.emplace_back(k, rec.to_public(include_evidence));
        }
        std::sort(rows.begin(), rows.end(), [](const auto &a, const auto &b) {
            return a.first < b.first;
        });
        json out = json::array();
        for (auto &[_, r] : rows) out.push_back(std::move(r));
        return out;
    }
};

namespace {
void flush_all_pending_atexit() {
    std::vector<anpm_store *> stores;
    {
        std::lock_guard g(g_pending_mutex);
        stores.assign(g_pending_stores.begin(), g_pending_stores.end());
    }
    pid_t me = ::getpid();
    for (auto *s : stores) {
        if (s->owner_pid == me) {
            try {
                std::lock_guard g(s->lock);
                std::vector<Digest> keys(s->dirty.begin(), s->dirty.end());
                s->flush_keys(keys, nullptr, nullptr);
            } catch (...) {
            }
        }
    }
}

struct SqliteHandle {
    sqlite3 *db = nullptr;
    ~SqliteHandle() {
        if (db) ::sqlite3_close(db);
    }
};

void ensure_sqlite_table(sqlite3 *db) {
    const char *sql =
        "CREATE TABLE IF NOT EXISTS procedures ("
        "contract TEXT PRIMARY KEY,"
        "program TEXT NOT NULL,"
        "provenance TEXT NOT NULL"
        ") WITHOUT ROWID";
    char *err = nullptr;
    if (::sqlite3_exec(db, sql, nullptr, nullptr, &err) != SQLITE_OK) {
        std::string msg = err ? err : "SQLite schema error";
        ::sqlite3_free(err);
        throw std::runtime_error(msg);
    }
}
} // namespace

extern "C" {

const char *anpm_store_last_error(void) { return last_error(); }
int anpm_store_last_errno(void) { return last_errno(); }
void anpm_store_free(void *ptr) { std::free(ptr); }

anpm_store *anpm_store_open(const char *directory, uint64_t budget_bytes,
                            const char *sync_policy, uint32_t batch_size,
                            const char *root_policies_json,
                            const char *op_policies_json) {
    clear_error();
    try {
        if (!directory || !*directory || !sync_policy || !valid_policy(sync_policy) || batch_size < 1)
            throw std::invalid_argument("Invalid ANPM memory budget, checkpoint policy or batch size");
        auto rp = parse_policies(root_policies_json);
        auto op = parse_policies(op_policies_json);
        auto s = std::make_unique<anpm_store>(fs::path(directory), budget_bytes, sync_policy,
                                              batch_size, std::move(rp), std::move(op));
        s->load_startup();
        return s.release();
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return nullptr;
    } catch (const std::exception &e) {
        set_error(e.what());
        return nullptr;
    }
}

void anpm_store_set_hooks(anpm_store *store, const anpm_store_hooks *hooks) {
    if (!store) return;
    std::lock_guard g(store->lock);
    if (hooks) store->hooks = *hooks;
    else store->hooks = {};
}

void anpm_store_close(anpm_store *store) { delete store; }

int anpm_store_evidence_pack(const char *evidence_json, uint8_t **out_bytes, size_t *out_len) {
    clear_error();
    try {
        if (!evidence_json || !out_bytes || !out_len) throw std::invalid_argument("Null argument");
        auto packed = pack_evidence_json(json::parse(evidence_json));
        *out_bytes = dup_bytes(packed.data(), packed.size());
        *out_len = packed.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_evidence_unpack(const uint8_t *data, size_t len, char **out_json) {
    clear_error();
    try {
        if (!out_json) throw std::invalid_argument("Null argument");
        auto ev = unpack_evidence_bytes(data, len);
        *out_json = dup_string(ev.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_numeric_qualified(const char *evidence_json) {
    clear_error();
    try {
        if (!evidence_json) return 0;
        return is_numeric_qualified(json::parse(evidence_json)) ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_checkpoint_read(const char *file_path, const char *expected_hex_key,
                               char **out_json) {
    clear_error();
    try {
        if (!file_path || !expected_hex_key || !out_json)
            throw std::invalid_argument("Null argument");
        Digest key{};
        if (!from_hex_digest(expected_hex_key, key))
            throw std::invalid_argument("Invalid contract digest");
        PackedRecord rec = read_packed_file(fs::path(file_path), key);
        json out = {
            {"contract_hex", to_hex(rec.contract.data(), rec.contract.size())},
            {"program_hex", to_hex(rec.program.data(), rec.program.size())},
            {"provenance_hex", to_hex(rec.provenance.data(), rec.provenance.size())},
            {"nodes_hex", to_hex(rec.nodes.data(), rec.nodes.size())},
            {"edges_hex", to_hex(rec.edges.data(), rec.edges.size())},
        };
        *out_json = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_checkpoint_serialize(const char *contract_json, const char *program_json,
                                    const char *evidence_json, const uint8_t *nodes,
                                    size_t nodes_len, const uint8_t *edges,
                                    size_t edges_len, uint8_t **out_bytes, size_t *out_len) {
    clear_error();
    try {
        if (!contract_json || !evidence_json || !out_bytes || !out_len)
            throw std::invalid_argument("Null argument");
        std::string c_str = canonical_json_str(contract_json);
        std::string p_str = (nodes_len == 0 && program_json) ? canonical_json_str(program_json) : "";
        PackedRecord rec{
            Bytes(c_str.begin(), c_str.end()),
            Bytes(p_str.begin(), p_str.end()),
            pack_evidence_json(json::parse(evidence_json)),
            nodes && nodes_len ? Bytes(nodes, nodes + nodes_len) : Bytes{},
            edges && edges_len ? Bytes(edges, edges + edges_len) : Bytes{},
        };
        auto ser = rec.serialize();
        *out_bytes = dup_bytes(ser.data(), ser.size());
        *out_len = ser.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_admit(anpm_store *store, const char *contract_json,
                     const char *program_json, const char *evidence_json,
                     const char *graph_json_or_null, char **out_provenance_json) {
    clear_error();
    try {
        if (!store || !contract_json || !program_json || !evidence_json || !out_provenance_json)
            throw std::invalid_argument("Invalid record fields");
        json ctx = json::parse(contract_json);
        json prog = json::parse(program_json);
        json ev = json::parse(evidence_json);
        if (!ctx.is_object() || !ev.is_object())
            throw std::invalid_argument("Invalid record fields");
        std::string encoded = canonical_json(ctx);
        Digest key = sha256_sv(encoded);
        Bytes nodes, edges;
        if (graph_json_or_null && *graph_json_or_null) {
            auto [n, e] = pack_graph_cpp(json::parse(graph_json_or_null), prog);
            nodes = std::move(n);
            edges = std::move(e);
        }
        std::string prog_enc = nodes.empty() ? canonical_json(prog) : "";
        PackedRecord rec{
            Bytes(encoded.begin(), encoded.end()),
            Bytes(prog_enc.begin(), prog_enc.end()),
            pack_evidence_json(ev),
            std::move(nodes),
            std::move(edges),
        };
        std::lock_guard g(store->lock);
        store->track_component(key, ctx);
        HotEntry hot;
        PackedRecord loaded;
        int st = store->get_entry(key, hot, loaded);
        if (st != 0) {
            PackedRecord prior = store->hydrate_full(key, st, hot, loaded);
            store->agree_or_throw(prior, rec);
            auto prov = unpack_evidence_bytes(prior.provenance.data(), prior.provenance.size());
            *out_provenance_json = dup_string(prov.dump());
            return 1;
        }
        std::string policy = store->policy_for(ctx);
        if (policy == "always") {
            std::vector<fs::path> written;
            try {
                auto ex = store->acquire_exclusive_lock();
                rec = store->save_under_lock(key, rec, written);
            } catch (...) {
                if (store->hooks.committed)
                    for (const auto &p : written)
                        store->hooks.committed(store->hooks.ctx, store->dir.c_str(), "Pathway admitted", p.c_str());
                throw;
            }
            if (store->hooks.committed)
                for (const auto &p : written)
                    store->hooks.committed(store->hooks.ctx, store->dir.c_str(), "Pathway admitted", p.c_str());
            store->put_hot(HotEntry::make_resident(key, rec));
        } else {
            store->put_hot(HotEntry::make_pending(key, rec));
            store->dirty.insert(key);
            {
                std::lock_guard pg(g_pending_mutex);
                g_pending_stores.insert(store);
            }
            if (policy == "batch") {
                store->has_batch_pending = true;
                store->batch_pending.insert(key);
            }
        }
        try {
            if (policy == "batch" && store->batch_pending.size() >= store->batch_size) {
                std::vector<Digest> batch(store->batch_pending.begin(), store->batch_pending.end());
                PackedRecord cap;
                if (store->flush_keys(batch, &key, &cap)) rec = std::move(cap);
            }
            PackedRecord cap;
            if (store->trim(&key, &cap)) rec = std::move(cap);
        } catch (const OsError &) {
            if (store->dirty.count(key)) {
                store->mark_clean(key);
                store->erase_hot(key);
            }
            throw;
        }
        store->last_learning_utc = iso_utc_now();
        auto prov = unpack_evidence_bytes(rec.provenance.data(), rec.provenance.size());
        *out_provenance_json = dup_string(prov.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

static thread_local uint64_t directory_probes = 0;
uint64_t anpm_store_thread_lookups(void) { return directory_probes; }

int anpm_store_lookup(anpm_store *store, const char *contract_json, char **out_json) {
    ++directory_probes;
    clear_error();
    try {
        if (!store || !contract_json || !out_json) throw std::invalid_argument("Null argument");
        std::string encoded = canonical_json_str(contract_json);
        Digest key = sha256_sv(encoded);
        std::lock_guard g(store->lock);
        HotEntry hot;
        PackedRecord loaded;
        int st = store->get_entry(key, hot, loaded);
        if (st == 0) return 0;
        PackedRecord rec = store->hydrate_full(key, st, hot, loaded);
        if (rec.contract.size() != encoded.size() ||
            std::memcmp(rec.contract.data(), encoded.data(), encoded.size()) != 0)
            throw std::invalid_argument("Contract digest collision");
        json out = rec.executable_fields();
        out["provenance"] = unpack_evidence_bytes(rec.provenance.data(), rec.provenance.size());
        *out_json = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

static int lookup_execution_digest(anpm_store *store, const Digest &key, char **out_json) {
    std::lock_guard g(store->lock);
    HotEntry hot;
    PackedRecord loaded;
    int st = store->get_entry(key, hot, loaded);
    if (st == 0) return 0;
    if (st == 2) {
        json out = loaded.executable_fields();
        out["numeric_qualified"] = is_numeric_qualified(
            unpack_evidence_bytes(loaded.provenance.data(), loaded.provenance.size()));
        *out_json = dup_string(out.dump());
        return 1;
    }
    json out = hot.executable_fields();
    out["numeric_qualified"] = hot.numeric_qualified;
    *out_json = dup_string(out.dump());
    return 1;
}

int anpm_store_lookup_execution(anpm_store *store, const char *contract_json, char **out_json) {
    ++directory_probes;
    clear_error();
    try {
        if (!store || !contract_json || !out_json) throw std::invalid_argument("Null argument");
        Digest key = sha256_sv(canonical_json_str(contract_json));
        return lookup_execution_digest(store, key, out_json);
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_lookup_execution_id(anpm_store *store, const char *hex_digest, char **out_json) {
    ++directory_probes;
    clear_error();
    try {
        if (!store || !hex_digest || !out_json) throw std::invalid_argument("Null argument");
        Digest key{};
        if (!from_hex_digest(hex_digest, key))
            throw std::invalid_argument("Invalid contract digest");
        return lookup_execution_digest(store, key, out_json);
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_lookup_id(anpm_store *store, const char *hex_digest, int include_evidence,
                         char **out_json) {
    ++directory_probes;
    clear_error();
    try {
        if (!store || !hex_digest || !out_json) throw std::invalid_argument("Null argument");
        Digest key{};
        if (!from_hex_digest(hex_digest, key))
            throw std::invalid_argument("Invalid contract digest");
        std::lock_guard g(store->lock);
        HotEntry hot;
        PackedRecord loaded;
        int st = store->get_entry(key, hot, loaded);
        if (st == 0) return 0;
        if (st == 1 && !hot.is_pending && !include_evidence) {
            *out_json = dup_string(store->resident_view_no_evidence(key, hot).dump());
            return 1;
        }
        PackedRecord rec = store->hydrate_full(key, st, hot, loaded);
        *out_json = dup_string(rec.to_public(include_evidence != 0).dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_inspect_packed(anpm_store *store, const char *contract_json, char **out_json) {
    clear_error();
    try {
        if (!store || !contract_json || !out_json) throw std::invalid_argument("Null argument");
        Digest key = sha256_sv(canonical_json_str(contract_json));
        std::lock_guard g(store->lock);
        auto it = store->hot_map.find(key);
        PackedRecord rec;
        if (it != store->hot_map.end()) {
            rec = store->hydrate_full(key, 1, *it->second, PackedRecord{});
        } else {
            auto rlock = store->acquire_read_lock();
            if (!rlock.exists || !store->read_checkpoint(key, rec))
                return 0;
        }
        json out = {
            {"contract_hex", to_hex(rec.contract.data(), rec.contract.size())},
            {"program_hex", to_hex(rec.program.data(), rec.program.size())},
            {"provenance_hex", to_hex(rec.provenance.data(), rec.provenance.size())},
            {"nodes_hex", to_hex(rec.nodes.data(), rec.nodes.size())},
            {"edges_hex", to_hex(rec.edges.data(), rec.edges.size())},
        };
        *out_json = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_metadata_residency(anpm_store *store, const char *contract_json,
                                  char **out_status) {
    clear_error();
    try {
        if (!store || !contract_json || !out_status) throw std::invalid_argument("Null argument");
        Digest key = sha256_sv(canonical_json_str(contract_json));
        std::lock_guard g(store->lock);
        if (store->dirty.count(key)) {
            *out_status = dup_string("pending");
            return 1;
        }
        if (store->hot_map.count(key)) {
            *out_status = dup_string("checkpoint");
            return 1;
        }
        auto rlock = store->acquire_read_lock();
        if (rlock.exists && fs::is_regular_file(store->file_for(key))) {
            *out_status = dup_string("checkpoint");
            return 1;
        }
        return 0;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_flush(anpm_store *store, const char *contract_json_or_null,
                     int *flushed_count_out) {
    clear_error();
    try {
        if (!store) throw std::invalid_argument("Null store");
        std::lock_guard g(store->lock);
        std::vector<Digest> keys;
        if (contract_json_or_null && *contract_json_or_null) {
            Digest k = sha256_sv(canonical_json_str(contract_json_or_null));
            if (store->dirty.count(k)) keys.push_back(k);
        } else {
            keys.assign(store->dirty.begin(), store->dirty.end());
        }
        store->flush_keys(keys, nullptr, nullptr);
        if (flushed_count_out) *flushed_count_out = static_cast<int>(keys.size());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_release_checkpointed(anpm_store *store, const char *hex_keys_json,
                                    int *released_count_out) {
    clear_error();
    try {
        if (!store || !hex_keys_json) throw std::invalid_argument("Null argument");
        int released = 0;
        std::lock_guard g(store->lock);
        auto rlock = store->acquire_read_lock();
        if (rlock.exists) {
            for (const auto &item : json::parse(hex_keys_json)) {
                Digest k{};
                if (!item.is_string() || !from_hex_digest(item.get_ref<const std::string &>(), k))
                    continue;
                auto it = store->hot_map.find(k);
                if (it == store->hot_map.end() || store->dirty.count(k))
                    continue;
                Digest rec_k{};
                PackedRecord saved;
                if (!store->recover_file(store->file_for(k), rec_k, saved))
                    continue;
                HotEntry saved_res = HotEntry::make_resident(k, saved);
                const auto &cur = *it->second;
                if (cur.program != saved_res.program || cur.nodes != saved_res.nodes ||
                    cur.edges != saved_res.edges || cur.numeric_qualified != saved_res.numeric_qualified) {
                    store->checkpoint_errors[store->file_for(k).filename().string()] =
                        "Durable executable or qualification disagrees with resident pathway";
                    continue;
                }
                store->erase_hot(k);
                ++released;
            }
        }
        if (released_count_out) *released_count_out = released;
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_records(anpm_store *store, int include_evidence, char **out_json) {
    clear_error();
    try {
        if (!store || !out_json) throw std::invalid_argument("Null argument");
        *out_json = dup_string(store->list_records(include_evidence != 0).dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_snapshot(anpm_store *store, int include_evidence, int scene_disk,
                        char **out_json) {
    clear_error();
    try {
        if (!store || !out_json) throw std::invalid_argument("Null argument");
        std::lock_guard g(store->lock);
        auto rlock = store->acquire_read_lock();
        json out = {
            {"records", store->list_records(include_evidence != 0)},
            {"measure", store->measure_json(scene_disk != 0)},
        };
        *out_json = dup_string(out.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_measure(anpm_store *store, int scene_disk, char **out_json) {
    clear_error();
    try {
        if (!store || !out_json) throw std::invalid_argument("Null argument");
        *out_json = dup_string(store->measure_json(scene_disk != 0).dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_checkpoint_errors(anpm_store *store, char **out_json) {
    clear_error();
    try {
        if (!store || !out_json) throw std::invalid_argument("Null argument");
        std::lock_guard g(store->lock);
        *out_json = dup_string(json(store->checkpoint_errors).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_record_error(anpm_store *store, const char *name, const char *message) {
    clear_error();
    try {
        if (!store || !name) throw std::invalid_argument("Null argument");
        std::lock_guard g(store->lock);
        if (message) store->checkpoint_errors[name] = message;
        else store->checkpoint_errors.erase(name);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_recover_sessions(anpm_store *store) {
    clear_error();
    try {
        if (!store) throw std::invalid_argument("Null argument");
        fs::path parent = store->dir.parent_path() / (store->dir.filename().string() + "-sessions");
        if (!fs::is_directory(parent)) return 1;
        auto valid_run_name = [](const std::string &name) -> bool {
            if (name.size() < 18 || name[8] != 'T' || name[15] != 'Z' || name[16] != '-')
                return false;
            for (int idx : {0,1,2,3,4,5,6,7,9,10,11,12,13,14})
                if (!std::isdigit(static_cast<unsigned char>(name[idx]))) return false;
            for (size_t i = 17; i < name.size(); ++i) {
                char c = name[i];
                if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_'))
                    return false;
            }
            int mo = std::stoi(name.substr(4, 2));
            int dy = std::stoi(name.substr(6, 2));
            int hr = std::stoi(name.substr(9, 2));
            int mi = std::stoi(name.substr(11, 2));
            int sc = std::stoi(name.substr(13, 2));
            return mo >= 1 && mo <= 12 && dy >= 1 && dy <= 31 && hr <= 23 && mi <= 59 && sc <= 59;
        };
        std::vector<fs::path> dirs;
        for (const auto &it : fs::directory_iterator(parent)) {
            std::error_code ec;
            if (!fs::is_symlink(it.path(), ec) && fs::is_directory(it.path(), ec) &&
                valid_run_name(it.path().filename().string()))
                dirs.push_back(it.path());
        }
        std::sort(dirs.begin(), dirs.end());
        for (const auto &src : dirs) {
            std::vector<fs::path> files;
            for (const auto &it : fs::directory_iterator(src))
                if (it.path().extension() == ".apm")
                    files.push_back(it.path());
            std::sort(files.begin(), files.end());
            for (const auto &ck : files) {
                try {
                    std::error_code ec;
                    Digest key{};
                    if (fs::is_symlink(ck, ec) || !from_hex_digest(ck.stem().string(), key))
                        throw std::invalid_argument("Invalid source checkpoint");
                    PackedRecord rec = read_packed_file(ck, key);
                    json pub = rec.to_public(true);
                    std::string c = pub.at("contract").dump();
                    std::string p = pub.at("program").dump();
                    std::string e = pub.at("provenance").dump();
                    std::string g_str = pub.contains("graph") ? pub.at("graph").dump() : "";
                    char *prov = nullptr;
                    int rc = anpm_store_admit(store, c.c_str(), p.c_str(), e.c_str(),
                                              g_str.empty() ? nullptr : g_str.c_str(), &prov);
                    if (prov) anpm_store_free(prov);
                    if (rc < 0)
                        throw std::invalid_argument(anpm_store_last_error());
                } catch (const std::exception &ex) {
                    std::lock_guard g(store->lock);
                    store->checkpoint_errors[fs::relative(ck, parent.parent_path()).string()] = ex.what();
                }
            }
        }
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_aux_get(anpm_store *store, const char *category, const uint8_t id[32],
                       uint8_t **out_bytes, size_t *out_len) {
    clear_error();
    try {
        if (!store || !category || !*category || !id || !out_bytes || !out_len)
            throw std::invalid_argument("Expected an auxiliary category and binary SHA-256 identity");
        AuxKey k;
        k.category = category;
        std::memcpy(k.id.data(), id, 32);
        std::lock_guard g(store->lock);
        if (store->retained_bytes > store->budget_bytes)
            store->trim(nullptr, nullptr);
        auto it = store->aux_map.find(k);
        if (it == store->aux_map.end()) return 0;
        store->aux_list.splice(store->aux_list.end(), store->aux_list, it->second);
        *out_bytes = dup_bytes(it->second->data.data(), it->second->data.size());
        *out_len = it->second->data.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_aux_put(anpm_store *store, const char *category, const uint8_t id[32],
                       const uint8_t *data, size_t len, int single_version) {
    clear_error();
    try {
        if (!store || !category || !*category || !id || (len > 0 && !data))
            throw std::invalid_argument("Expected an auxiliary category and binary SHA-256 identity");
        AuxKey k;
        k.category = category;
        std::memcpy(k.id.data(), id, 32);
        std::lock_guard g(store->lock);
        if (single_version) {
            std::vector<AuxKey> stale;
            for (const auto &a : store->aux_list)
                if (a.key.category == category) stale.push_back(a.key);
            for (const auto &sk : stale) store->discard_aux(sk);
        }
        AuxEntry entry{k, Bytes(data, data + len)};
        if (entry.weight() <= store->budget_bytes) {
            store->discard_aux(k);
            store->retained_bytes += entry.weight();
            store->aux_list.push_back(std::move(entry));
            auto lit = std::prev(store->aux_list.end());
            store->aux_map[lit->key] = lit;
            store->trim(nullptr, nullptr);
        }
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_build_packed_index(anpm_store *store, anpm_index **out_index) {
    clear_error();
    try {
        if (!store || !out_index) throw std::invalid_argument("Null argument");
        std::vector<fs::path> files;
        {
            std::lock_guard g(store->lock);
            auto rlock = store->acquire_read_lock();
            if (rlock.exists && fs::is_directory(store->dir)) {
                for (const auto &it : fs::directory_iterator(store->dir)) {
                    if (it.path().extension() == ".apm" && it.is_regular_file())
                        files.push_back(it.path());
                }
            }
        }
        std::sort(files.begin(), files.end());
        std::vector<anpm_index_entry> entries;
        entries.reserve(files.size());
        Bytes payload;
        for (const auto &p : files) {
            Digest k{};
            if (!from_hex_digest(p.stem().string(), k))
                throw std::invalid_argument("Invalid contract digest");
            PackedRecord rec = read_packed_file(p, k);
            if (rec.nodes.size() > (UINT32_MAX >> 1))
                throw std::invalid_argument("Graph node stream exceeds the 31-bit field");
            const size_t sz = rec.nodes.size() + rec.edges.size() + rec.program.size();
            if (sz > UINT32_MAX - payload.size())
                throw std::invalid_argument("Snapshot payload exceeds the 32-bit offset range");
            bool qual = is_numeric_qualified(
                unpack_evidence_bytes(rec.provenance.data(), rec.provenance.size()));
            anpm_index_entry row{};
            std::memcpy(row.key, k.data(), 32);
            row.offset = static_cast<uint32_t>(payload.size());
            row.node_size_flags = (static_cast<uint32_t>(rec.nodes.size()) << 1) | (qual ? 1u : 0u);
            payload.insert(payload.end(), rec.nodes.begin(), rec.nodes.end());
            payload.insert(payload.end(), rec.edges.begin(), rec.edges.end());
            payload.insert(payload.end(), rec.program.begin(), rec.program.end());
            entries.push_back(row);
        }
        anpm_index *idx = nullptr;
        int rc = anpm_index_create(entries.data(), entries.size(), payload.data(), payload.size(), &idx);
        if (rc != ANPM_INDEX_OK)
            throw std::runtime_error("anpm_index_create failed");
        *out_index = idx;
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_sqlite_lookup(const char *sqlite_path, const char *contract_json, char **out_json) {
    clear_error();
    try {
        if (!sqlite_path || !contract_json || !out_json) throw std::invalid_argument("Null argument");
        fs::path p(sqlite_path);
        if (p.has_parent_path()) fs::create_directories(p.parent_path());
        SqliteHandle h;
        if (::sqlite3_open_v2(sqlite_path, &h.db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nullptr) != SQLITE_OK)
            throw std::runtime_error(::sqlite3_errmsg(h.db));
        ::sqlite3_busy_timeout(h.db, 5000);
        ensure_sqlite_table(h.db);
        std::string key = canonical_json_str(contract_json);
        sqlite3_stmt *stmt = nullptr;
        if (::sqlite3_prepare_v2(h.db, "SELECT program, provenance FROM procedures WHERE contract = ?", -1, &stmt, nullptr) != SQLITE_OK)
            throw std::runtime_error(::sqlite3_errmsg(h.db));
        ::sqlite3_bind_text(stmt, 1, key.c_str(), static_cast<int>(key.size()), SQLITE_TRANSIENT);
        int rc = ::sqlite3_step(stmt);
        if (rc == SQLITE_ROW) {
            const char *prog = reinterpret_cast<const char *>(::sqlite3_column_text(stmt, 0));
            const char *prov = reinterpret_cast<const char *>(::sqlite3_column_text(stmt, 1));
            json out = {
                {"program", json::parse(prog ? prog : "[]")},
                {"provenance", json::parse(prov ? prov : "{}")},
            };
            ::sqlite3_finalize(stmt);
            *out_json = dup_string(out.dump());
            return 1;
        }
        ::sqlite3_finalize(stmt);
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_sqlite_admit(const char *sqlite_path, const char *contract_json,
                      const char *program_json, const char *evidence_json,
                      char **out_provenance_json) {
    clear_error();
    try {
        if (!sqlite_path || !contract_json || !program_json || !evidence_json || !out_provenance_json)
            throw std::invalid_argument("Null argument");
        fs::path p(sqlite_path);
        if (p.has_parent_path()) fs::create_directories(p.parent_path());
        SqliteHandle h;
        if (::sqlite3_open_v2(sqlite_path, &h.db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nullptr) != SQLITE_OK)
            throw std::runtime_error(::sqlite3_errmsg(h.db));
        ::sqlite3_busy_timeout(h.db, 5000);
        ensure_sqlite_table(h.db);
        std::string key = canonical_json_str(contract_json);
        json prog = json::parse(program_json);
        std::string prog_str = canonical_json(prog);
        std::string ev_str = canonical_json_str(evidence_json);

        ::sqlite3_exec(h.db, "BEGIN IMMEDIATE", nullptr, nullptr, nullptr);
        sqlite3_stmt *ins = nullptr;
        ::sqlite3_prepare_v2(h.db, "INSERT OR IGNORE INTO procedures VALUES (?, ?, ?)", -1, &ins, nullptr);
        ::sqlite3_bind_text(ins, 1, key.c_str(), static_cast<int>(key.size()), SQLITE_TRANSIENT);
        ::sqlite3_bind_text(ins, 2, prog_str.c_str(), static_cast<int>(prog_str.size()), SQLITE_TRANSIENT);
        ::sqlite3_bind_text(ins, 3, ev_str.c_str(), static_cast<int>(ev_str.size()), SQLITE_TRANSIENT);
        int rc = ::sqlite3_step(ins);
        ::sqlite3_finalize(ins);
        if (rc != SQLITE_DONE) {
            ::sqlite3_exec(h.db, "ROLLBACK", nullptr, nullptr, nullptr);
            throw std::runtime_error(::sqlite3_errmsg(h.db));
        }

        sqlite3_stmt *sel = nullptr;
        ::sqlite3_prepare_v2(h.db, "SELECT program, provenance FROM procedures WHERE contract = ?", -1, &sel, nullptr);
        ::sqlite3_bind_text(sel, 1, key.c_str(), static_cast<int>(key.size()), SQLITE_TRANSIENT);
        rc = ::sqlite3_step(sel);
        if (rc != SQLITE_ROW) {
            ::sqlite3_finalize(sel);
            ::sqlite3_exec(h.db, "ROLLBACK", nullptr, nullptr, nullptr);
            throw std::runtime_error("Missing admitted SQLite row");
        }
        json saved = json::parse(reinterpret_cast<const char *>(::sqlite3_column_text(sel, 0)));
        std::string saved_prov = reinterpret_cast<const char *>(::sqlite3_column_text(sel, 1));
        ::sqlite3_finalize(sel);
        if (saved != prog) {
            ::sqlite3_exec(h.db, "ROLLBACK", nullptr, nullptr, nullptr);
            throw std::invalid_argument("A conflicting procedure already occupies this calendar contract.");
        }
        ::sqlite3_exec(h.db, "COMMIT", nullptr, nullptr, nullptr);
        *out_provenance_json = dup_string(json::parse(saved_prov).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_sqlite_list_all(const char *sqlite_path, char **out_json) {
    clear_error();
    try {
        if (!sqlite_path || !out_json) throw std::invalid_argument("Null argument");
        json arr = json::array();
        if (!fs::is_regular_file(sqlite_path)) {
            *out_json = dup_string(arr.dump());
            return 1;
        }
        SqliteHandle h;
        if (::sqlite3_open_v2(sqlite_path, &h.db, SQLITE_OPEN_READONLY, nullptr) != SQLITE_OK)
            throw std::runtime_error(::sqlite3_errmsg(h.db));
        sqlite3_stmt *stmt = nullptr;
        if (::sqlite3_prepare_v2(h.db, "SELECT contract, program, provenance FROM procedures", -1, &stmt, nullptr) == SQLITE_OK) {
            while (::sqlite3_step(stmt) == SQLITE_ROW) {
                const char *c = reinterpret_cast<const char *>(::sqlite3_column_text(stmt, 0));
                const char *p = reinterpret_cast<const char *>(::sqlite3_column_text(stmt, 1));
                const char *e = reinterpret_cast<const char *>(::sqlite3_column_text(stmt, 2));
                arr.push_back(json{
                    {"contract", json::parse(c ? c : "{}")},
                    {"program", json::parse(p ? p : "[]")},
                    {"provenance", json::parse(e ? e : "{}")},
                });
            }
            ::sqlite3_finalize(stmt);
        }
        *out_json = dup_string(arr.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_store_import_sqlite(anpm_store *store, const char *sqlite_path, int *imported_count_out) {
    clear_error();
    try {
        if (!store || !sqlite_path) throw std::invalid_argument("Null argument");
        char *raw = nullptr;
        if (anpm_sqlite_list_all(sqlite_path, &raw) < 0) return -1;
        std::unique_ptr<char, decltype(&anpm_store_free)> guard(raw, anpm_store_free);
        int count = 0;
        for (const auto &row : json::parse(raw)) {
            std::string c = row.at("contract").dump();
            std::string p = row.at("program").dump();
            std::string e = row.at("provenance").dump();
            char *prov = nullptr;
            int rc = anpm_store_admit(store, c.c_str(), p.c_str(), e.c_str(), nullptr, &prov);
            if (prov) anpm_store_free(prov);
            if (rc > 0) {
                ++count;
            } else {
                std::string hex = contract_id_hex(row.at("contract")) + ".apm";
                std::lock_guard g(store->lock);
                if (!store->checkpoint_errors.count(hex))
                    return -1;
            }
        }
        int flushed = 0;
        if (anpm_store_flush(store, nullptr, &flushed) < 0) return -1;
        if (imported_count_out) *imported_count_out = count;
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
