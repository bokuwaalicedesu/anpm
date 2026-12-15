#include "anpm/teaching_claims.h"

#include <nlohmann/json.hpp>
#include <openssl/sha.h>
#include <zlib.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

namespace {

using json = nlohmann::json;
namespace fs = std::filesystem;

constexpr char kMagic[4] = {'A', 'T', 'C', '1'};
constexpr size_t kHeaderSize = 13; // <4sBII
constexpr size_t kEntrySize = 65;  // <32sB32s
constexpr size_t kCrcSize = 4;     // <I

constexpr uint8_t kLocal = 1;
constexpr uint8_t kAccepted = 2;
constexpr uint8_t kRejected = 3;

constexpr uint8_t kBroad = 1;
constexpr uint8_t kDisputed = 2;

thread_local std::string g_claims_error;
thread_local int g_claims_errno = 0;

struct OsError : std::runtime_error {
    int err;
    OsError(int e, const std::string &msg) : std::runtime_error(msg), err(e) {}
};

void clear_err() {
    g_claims_error.clear();
    g_claims_errno = 0;
}

void set_err(const std::string &msg, int err = 0) {
    g_claims_error = msg;
    g_claims_errno = err;
}

char *dup_str(std::string_view sv) {
    char *p = static_cast<char *>(std::malloc(sv.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!sv.empty()) std::memcpy(p, sv.data(), sv.size());
    p[sv.size()] = '\0';
    return p;
}

void check_finite_json(const json &j) {
    if (j.is_number_float()) {
        if (!std::isfinite(j.get<double>()))
            throw std::invalid_argument("Out of range float values are not JSON compliant");
    } else if (j.is_array()) {
        for (const auto &el : j) check_finite_json(el);
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) check_finite_json(it.value());
    }
}

std::string canonical_json(const json &j) {
    check_finite_json(j);
    return j.dump(-1, ' ', true);
}

std::array<uint8_t, 32> sha256_bytes(const void *data, size_t len) {
    std::array<uint8_t, 32> out{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, out.data()))
        throw std::runtime_error("SHA-256 failed");
    return out;
}

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kDigits[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(kDigits[data[i] >> 4]);
        out.push_back(kDigits[data[i] & 0x0f]);
    }
    return out;
}

bool from_hex32(std::string_view hex, std::array<uint8_t, 32> &out) {
    if (hex.size() != 64) return false;
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    for (size_t i = 0; i < 32; ++i) {
        int hi = nib(hex[2 * i]);
        int lo = nib(hex[2 * i + 1]);
        if (hi < 0 || lo < 0) return false;
        out[i] = static_cast<uint8_t>((hi << 4) | lo);
    }
    return true;
}

std::array<uint8_t, 32> hash_id_bytes(const json &value) {
    std::string enc = canonical_json(value);
    return sha256_bytes(enc.data(), enc.size());
}

std::string hash_id_hex(const json &value) {
    auto d = hash_id_bytes(value);
    return to_hex(d.data(), d.size());
}

size_t utf8_codepoints(std::string_view s) {
    size_t count = 0;
    for (unsigned char c : s) {
        if ((c & 0xC0u) != 0x80u) ++count;
    }
    return count;
}

bool has_non_space(std::string_view s) {
    for (unsigned char c : s) {
        if (!std::isspace(c)) return true;
    }
    return false;
}

std::string validate_text(const char *value, const char *name) {
    if (!value) throw std::invalid_argument(std::string("Invalid teaching ") + name);
    std::string_view sv(value);
    if (!has_non_space(sv) || utf8_codepoints(sv) > 2048)
        throw std::invalid_argument(std::string("Invalid teaching ") + name);
    return std::string(sv);
}

std::string validate_json_text(const json &obj, const char *field, const char *name) {
    auto it = obj.find(field);
    if (it == obj.end() || !it->is_string())
        throw std::invalid_argument(std::string("Invalid teaching ") + name);
    const std::string &s = it->get_ref<const std::string &>();
    if (!has_non_space(s) || utf8_codepoints(s) > 2048)
        throw std::invalid_argument(std::string("Invalid teaching ") + name);
    return s;
}

fs::path expand_and_resolve(const char *store_path) {
    if (!store_path || !*store_path)
        throw std::invalid_argument("Invalid teaching store path");
    std::string raw(store_path);
    if (raw[0] == '~' && (raw.size() == 1 || raw[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home && *home)
            raw = std::string(home) + raw.substr(1);
    }
    std::error_code ec;
    fs::path abs = fs::absolute(fs::path(raw), ec);
    if (ec) throw OsError(ec.value(), "Cannot resolve store path: " + ec.message());
    fs::path resolved = fs::weakly_canonical(abs, ec);
    if (ec) throw OsError(ec.value(), "Cannot canonicalize store path: " + ec.message());
    return resolved;
}

fs::path claims_root(const char *store_path) {
    return expand_and_resolve(store_path) / "teaching-v1";
}

std::pair<std::string, fs::path> compute_where(const char *store_path, const std::string &domain,
                                               const std::string &relation) {
    std::string key = hash_id_hex(json::array({domain, relation}));
    return {key, claims_root(store_path) / "claims" / key};
}

std::array<uint8_t, 32> compute_source(const std::string &source_id) {
    return hash_id_bytes(json(source_id));
}

uint32_t read_u32le(const uint8_t *p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

void write_u32le(uint8_t *p, uint32_t v) {
    p[0] = static_cast<uint8_t>(v & 0xffu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xffu);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xffu);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xffu);
}

uint32_t crc32_bytes(const uint8_t *data, size_t len) {
    uLong crc = ::crc32(0L, Z_NULL, 0);
    size_t off = 0;
    while (off < len) {
        uInt chunk = static_cast<uInt>(std::min<size_t>(len - off, 1u << 30));
        crc = ::crc32(crc, data + off, chunk);
        off += chunk;
    }
    return static_cast<uint32_t>(crc);
}

void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot open directory " + dir.string() + ": " + std::strerror(errno));
    int rc = ::fsync(fd);
    int e = errno;
    ::close(fd);
    if (rc != 0)
        throw OsError(e, "Cannot sync directory " + dir.string() + ": " + std::strerror(e));
}

void ensure_dir_synced(const fs::path &p) {
    if (fs::is_directory(p)) return;
    if (p.has_parent_path() && p.parent_path() != p)
        ensure_dir_synced(p.parent_path());
    std::error_code ec;
    fs::create_directory(p, ec);
    if (ec && !fs::is_directory(p))
        throw OsError(ec.value(), "Cannot create directory " + p.string() + ": " + ec.message());
    if (p.has_parent_path() && p.parent_path() != p)
        fsync_dir(p.parent_path());
}

void write_all_fd(int fd, const void *data, size_t len, const std::string &ctx) {
    const uint8_t *p = static_cast<const uint8_t *>(data);
    size_t done = 0;
    while (done < len) {
        ssize_t n = ::write(fd, p + done, len - done);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0)
            throw OsError(n < 0 ? errno : EIO, "Failed writing " + ctx);
        done += static_cast<size_t>(n);
    }
}

void atomic_write_bytes(const fs::path &target, std::string_view prefix, const uint8_t *data, size_t len) {
    ensure_dir_synced(target.parent_path());
    std::string tmpl = (target.parent_path() / (std::string(prefix) + "XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkostemp(buf.data(), O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot create temp file for " + target.string());
    fs::path tmp_path(buf.data());
    try {
        write_all_fd(fd, data, len, tmp_path.string());
        if (::fsync(fd) != 0)
            throw OsError(errno, "Cannot fsync " + tmp_path.string());
        if (::close(fd) != 0) {
            fd = -1;
            throw OsError(errno, "Cannot close " + tmp_path.string());
        }
        fd = -1;
        if (::rename(tmp_path.c_str(), target.c_str()) != 0)
            throw OsError(errno, "Cannot rename " + tmp_path.string() + " to " + target.string());
        fsync_dir(target.parent_path());
    } catch (...) {
        if (fd >= 0) ::close(fd);
        ::unlink(tmp_path.c_str());
        throw;
    }
}

void save_json_atomic(const fs::path &target, const json &obj) {
    check_finite_json(obj);
    std::string text = obj.dump(2, ' ', false) + "\n";
    atomic_write_bytes(target, target.filename().string() + ".",
                       reinterpret_cast<const uint8_t *>(text.data()), text.size());
}

std::vector<uint8_t> read_file_bytes(const fs::path &p, bool &found) {
    int fd = ::open(p.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        if (errno == ENOENT) {
            found = false;
            return {};
        }
        throw OsError(errno, "Cannot open " + p.string() + ": " + std::strerror(errno));
    }
    found = true;
    struct stat st {};
    if (::fstat(fd, &st) != 0) {
        int e = errno;
        ::close(fd);
        throw OsError(e, "Cannot stat " + p.string());
    }
    std::vector<uint8_t> out(static_cast<size_t>(st.st_size));
    size_t pos = 0;
    while (pos < out.size()) {
        ssize_t n = ::read(fd, out.data() + pos, out.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int e = n < 0 ? errno : EIO;
            ::close(fd);
            throw OsError(e, "Incomplete read of " + p.string());
        }
        pos += static_cast<size_t>(n);
    }
    ::close(fd);
    return out;
}

json read_json_file(const fs::path &p) {
    bool found = false;
    auto bytes = read_file_bytes(p, found);
    if (!found)
        throw OsError(ENOENT, "File not found: " + p.string());
    return json::parse(bytes.begin(), bytes.end());
}

struct FileLock {
    int fd = -1;
    explicit FileLock(const fs::path &lock_path) {
        ensure_dir_synced(lock_path.parent_path());
        fd = ::open(lock_path.c_str(), O_CREAT | O_APPEND | O_WRONLY | O_CLOEXEC, 0644);
        if (fd < 0)
            throw OsError(errno, "Cannot open lock " + lock_path.string());
        while (::flock(fd, LOCK_EX) != 0) {
            if (errno == EINTR) continue;
            int e = errno;
            ::close(fd);
            fd = -1;
            throw OsError(e, "Cannot acquire lock " + lock_path.string());
        }
    }
    ~FileLock() {
        if (fd >= 0) {
            ::flock(fd, LOCK_UN);
            ::close(fd);
        }
    }
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
};

struct ClaimRow {
    std::array<uint8_t, 32> source{};
    uint8_t outcome = 0;
    std::array<uint8_t, 32> witness{};
};

struct ClaimIndex {
    uint8_t flags = 0;
    uint32_t count = 0;
    uint32_t known = 0;
    std::vector<uint8_t> data; // count * kEntrySize bytes
};

ClaimIndex read_index(const fs::path &path) {
    bool found = false;
    auto payload = read_file_bytes(path, found);
    if (!found) return ClaimIndex{};
    if (payload.size() < kHeaderSize + kCrcSize)
        throw std::invalid_argument("Incomplete teaching index");
    if (std::memcmp(payload.data(), kMagic, 4) != 0)
        throw std::invalid_argument("Invalid teaching index");
    uint8_t flags = payload[4];
    uint32_t count = read_u32le(payload.data() + 5);
    uint32_t known = read_u32le(payload.data() + 9);
    uint64_t expected = static_cast<uint64_t>(kHeaderSize) +
                        static_cast<uint64_t>(count) * kEntrySize + kCrcSize;
    if (flags > kDisputed || known > count || payload.size() != expected)
        throw std::invalid_argument("Invalid teaching index");
    uint32_t stored_crc = read_u32le(payload.data() + payload.size() - kCrcSize);
    uint32_t actual_crc = crc32_bytes(payload.data(), payload.size() - kCrcSize);
    if (stored_crc != actual_crc)
        throw std::invalid_argument("Invalid teaching index");
    ClaimIndex idx;
    idx.flags = flags;
    idx.count = count;
    idx.known = known;
    idx.data.assign(payload.begin() + kHeaderSize, payload.end() - kCrcSize);
    return idx;
}

std::pair<uint32_t, bool> find_row(const ClaimIndex &idx, const std::array<uint8_t, 32> &source,
                                   ClaimRow &out_row) {
    uint32_t lo = 0, hi = idx.count;
    while (lo < hi) {
        uint32_t mid = lo + (hi - lo) / 2;
        const uint8_t *entry = idx.data.data() + static_cast<size_t>(mid) * kEntrySize;
        if (std::memcmp(entry, source.data(), 32) < 0)
            lo = mid + 1;
        else
            hi = mid;
    }
    if (lo < idx.count) {
        const uint8_t *entry = idx.data.data() + static_cast<size_t>(lo) * kEntrySize;
        if (std::memcmp(entry, source.data(), 32) == 0) {
            std::memcpy(out_row.source.data(), entry, 32);
            out_row.outcome = entry[32];
            std::memcpy(out_row.witness.data(), entry + 33, 32);
            return {lo, true};
        }
    }
    return {lo, false};
}

json make_status_json(const std::string &key, uint8_t flags, uint32_t known,
                      const ClaimRow *row) {
    bool active = row && (row->outcome == kLocal || row->outcome == kAccepted);
    std::string global_scope;
    if (flags == 0)
        global_scope = known ? "local" : "withheld";
    else if (flags == kBroad)
        global_scope = "promoted";
    else
        global_scope = "quarantined";

    std::string scope;
    if (active && flags == kBroad)
        scope = global_scope;
    else if (active)
        scope = "local";
    else if (flags == kDisputed)
        scope = "quarantined";
    else
        scope = "withheld";

    return json{
        {"claim_id", key},
        {"scope", scope},
        {"active", active},
        {"local_count", known},
        {"generalization", global_scope},
        {"evidence_id", row ? json(to_hex(row->witness.data(), 32)) : json(nullptr)},
    };
}

void publish_index(const fs::path &path, uint8_t flags, uint32_t count, uint32_t known,
                   const std::vector<uint8_t> &entries) {
    std::vector<uint8_t> buf;
    buf.resize(kHeaderSize + entries.size() + kCrcSize);
    std::memcpy(buf.data(), kMagic, 4);
    buf[4] = flags;
    write_u32le(buf.data() + 5, count);
    write_u32le(buf.data() + 9, known);
    if (!entries.empty())
        std::memcpy(buf.data() + kHeaderSize, entries.data(), entries.size());
    uint32_t crc = crc32_bytes(buf.data(), kHeaderSize + entries.size());
    write_u32le(buf.data() + kHeaderSize + entries.size(), crc);
    atomic_write_bytes(path, ".index-", buf.data(), buf.size());
}

} // namespace

extern "C" {

const char *anpm_claims_last_error(void) { return g_claims_error.c_str(); }
int anpm_claims_last_errno(void) { return g_claims_errno; }
void anpm_claims_free(void *ptr) { std::free(ptr); }

int anpm_claims_where(const char *store_path, const char *domain,
                      const char *relation, char **claim_id_out,
                      char **dir_out) {
    clear_err();
    try {
        std::string dom = validate_text(domain, "domain");
        std::string rel = validate_text(relation, "relation");
        auto [key, dir] = compute_where(store_path, dom, rel);
        char *key_dup = claim_id_out ? dup_str(key) : nullptr;
        char *dir_dup = nullptr;
        try {
            if (dir_out) dir_dup = dup_str(dir.string());
        } catch (...) {
            std::free(key_dup);
            throw;
        }
        if (claim_id_out) *claim_id_out = key_dup;
        if (dir_out) *dir_out = dir_dup;
        return 1;
    } catch (const OsError &e) {
        set_err(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

int anpm_claims_source_hash(const char *source_id, uint8_t out32[32]) {
    clear_err();
    try {
        if (!out32) throw std::invalid_argument("Null output buffer");
        std::string src = validate_text(source_id, "source");
        auto d = compute_source(src);
        std::memcpy(out32, d.data(), 32);
        return 1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

int anpm_claims_witness_id(const char *proof_json, char **hex_out) {
    clear_err();
    try {
        if (!proof_json || !hex_out) throw std::invalid_argument("Null argument");
        json j = json::parse(proof_json);
        *hex_out = dup_str(hash_id_hex(j));
        return 1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

int anpm_claims_status(const char *store_path, const char *domain,
                       const char *relation, const char *source_id,
                       char **json_out) {
    clear_err();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        std::string dom = validate_text(domain, "domain");
        std::string rel = validate_text(relation, "relation");
        std::string src = validate_text(source_id, "source");
        auto [key, folder] = compute_where(store_path, dom, rel);
        ClaimIndex idx = read_index(folder / "index.bin");
        ClaimRow row{};
        auto [pos, found] = find_row(idx, compute_source(src), row);
        (void)pos;
        json status = make_status_json(key, idx.flags, idx.known, found ? &row : nullptr);
        *json_out = dup_str(status.dump());
        return 1;
    } catch (const OsError &e) {
        set_err(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

int anpm_claims_freeze_challenge(const char *store_path, const char *domain,
                                 const char *relation, const char *source_id,
                                 const char *prediction_json,
                                 char **challenge_id_out) {
    clear_err();
    try {
        if (!prediction_json || !challenge_id_out) throw std::invalid_argument("Null argument");
        std::string dom = validate_text(domain, "domain");
        std::string rel = validate_text(relation, "relation");
        std::string src = validate_text(source_id, "source");
        json prediction = json::parse(prediction_json);
        if (!prediction.is_object() || prediction.empty())
            throw std::invalid_argument("A transfer challenge requires a concrete prediction");
        auto [key, folder] = compute_where(store_path, dom, rel);
        auto source = compute_source(src);
        std::string challenge_id = hash_id_hex(json::array({key, src, prediction}));
        fs::path path = folder / ("challenge-" + to_hex(source.data(), 32) + ".json");
        FileLock lock(folder / "lock");
        if (fs::is_regular_file(path)) {
            json existing = read_json_file(path);
            if (!existing.is_object() || existing.value("challenge_id", "") != challenge_id)
                throw std::invalid_argument("A different prediction was already frozen for this source");
            *challenge_id_out = dup_str(challenge_id);
            return 1;
        }
        ClaimIndex idx = read_index(folder / "index.bin");
        ClaimRow row{};
        auto [pos, exists] = find_row(idx, source, row);
        (void)pos;
        if (idx.known == 0 || exists)
            throw std::invalid_argument(
                "Freeze a prediction after a local lesson and before grading a different source");
        auto prior_hash = sha256_bytes(idx.data.data(), idx.data.size());
        json doc = {
            {"claim_id", key},
            {"challenge_id", challenge_id},
            {"source_id", src},
            {"prediction", prediction},
            {"prior_index_sha256", to_hex(prior_hash.data(), 32)},
        };
        save_json_atomic(path, doc);
        *challenge_id_out = dup_str(challenge_id);
        return 1;
    } catch (const OsError &e) {
        set_err(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

int anpm_claims_record_trial(const char *store_path, const char *trial_json,
                             char **json_out) {
    clear_err();
    try {
        if (!trial_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(trial_json);
        if (!req.is_object())
            throw std::invalid_argument("Invalid teaching trial payload");

        std::string dom = validate_json_text(req, "domain", "domain");
        std::string rel = validate_json_text(req, "relation", "relation");
        std::string src = validate_json_text(req, "source_id", "source");
        std::string teacher_id = validate_json_text(req, "teacher_id", "teacher request ID");

        auto checks_it = req.find("checks");
        if (checks_it == req.end() || !checks_it->is_object() ||
            !checks_it->contains("target") || !checks_it->contains("control")) {
            throw std::invalid_argument("Independent target and control results are required");
        }
        const json &checks = *checks_it;
        bool passed = true;
        for (auto it = checks.begin(); it != checks.end(); ++it) {
            if (!it.value().is_boolean())
                throw std::invalid_argument("Independent target and control results are required");
            if (!it.value().get<bool>()) passed = false;
        }

        json challenge = nullptr;
        bool has_challenge = false;
        if (auto cit = req.find("challenge"); cit != req.end() && !cit->is_null()) {
            challenge = *cit;
            if (challenge.is_string()) {
                has_challenge = !challenge.get_ref<const std::string &>().empty();
            } else if (challenge.is_boolean()) {
                has_challenge = challenge.get<bool>();
            } else if (challenge.is_number()) {
                has_challenge = challenge.get<double>() != 0.0;
            } else {
                has_challenge = !challenge.empty();
            }
        }

        json evidence = json::object();
        if (auto eit = req.find("evidence"); eit != req.end() && !eit->is_null()) {
            if (!eit->is_object())
                throw std::invalid_argument("Invalid teaching evidence");
            evidence = *eit;
        }

        auto [key, folder] = compute_where(store_path, dom, rel);
        auto source = compute_source(src);

        json receipt = {
            {"domain", dom},
            {"relation", rel},
            {"source_id", src},
            {"teacher_id", teacher_id},
            {"checks", checks},
            {"challenge", challenge},
            {"evidence", evidence},
        };
        std::string witness_hex = hash_id_hex(receipt);
        std::array<uint8_t, 32> witness_bytes{};
        if (!from_hex32(witness_hex, witness_bytes))
            throw std::runtime_error("Internal witness digest error");

        json status;
        {
            FileLock lock(folder / "lock");
            ClaimIndex idx = read_index(folder / "index.bin");
            ClaimRow old{};
            auto [pos, has_old] = find_row(idx, source, old);
            if (has_old && old.witness == witness_bytes) {
                status = make_status_json(key, idx.flags, idx.known, &old);
                *json_out = dup_str(status.dump());
                return 1;
            }
            if (has_challenge) {
                fs::path freeze = folder / ("challenge-" + to_hex(source.data(), 32) + ".json");
                json frozen = fs::is_regular_file(freeze) ? read_json_file(freeze) : json::object();
                bool match_cid = frozen.is_object() && frozen.contains("challenge_id") &&
                                 frozen["challenge_id"] == challenge;
                bool match_pred = frozen.is_object() && frozen.contains("prediction") &&
                                  evidence.contains("prediction") &&
                                  frozen["prediction"] == evidence["prediction"];
                if (!match_cid || !match_pred || has_old) {
                    throw std::invalid_argument(
                        "This result has no matching ungraded prediction for this source");
                }
            }
            uint8_t outcome = (passed && has_challenge) ? kAccepted
                              : passed                  ? kLocal
                                                        : kRejected;
            uint8_t flags = idx.flags;
            if (has_challenge) {
                flags = (passed && flags != kDisputed) ? kBroad : kDisputed;
            } else if (has_old && !passed && flags == kBroad) {
                flags = kDisputed;
            }

            fs::path record_file = folder / (witness_hex + ".json");
            if (!fs::exists(record_file))
                save_json_atomic(record_file, receipt);

            ClaimRow new_row{source, outcome, witness_bytes};
            std::array<uint8_t, kEntrySize> packed_row{};
            std::memcpy(packed_row.data(), new_row.source.data(), 32);
            packed_row[32] = new_row.outcome;
            std::memcpy(packed_row.data() + 33, new_row.witness.data(), 32);

            size_t prefix_len = static_cast<size_t>(pos) * kEntrySize;
            size_t suffix_start = static_cast<size_t>(pos + (has_old ? 1 : 0)) * kEntrySize;
            std::vector<uint8_t> next_data;
            next_data.reserve(idx.data.size() + (has_old ? 0 : kEntrySize));
            next_data.insert(next_data.end(), idx.data.begin(),
                             idx.data.begin() + static_cast<std::ptrdiff_t>(prefix_len));
            next_data.insert(next_data.end(), packed_row.begin(), packed_row.end());
            next_data.insert(next_data.end(),
                             idx.data.begin() + static_cast<std::ptrdiff_t>(suffix_start),
                             idx.data.end());

            uint32_t new_count = idx.count + (has_old ? 0u : 1u);
            bool old_active = has_old && (old.outcome == kAccepted || old.outcome == kLocal);
            uint32_t new_known = idx.known + (passed ? 1u : 0u) - (old_active ? 1u : 0u);

            publish_index(folder / "index.bin", flags, new_count, new_known, next_data);
            status = make_status_json(key, flags, new_known, &new_row);
        }
        *json_out = dup_str(status.dump());
        return 1;
    } catch (const OsError &e) {
        set_err(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

int anpm_claims_recent(const char *store_path, size_t limit, char **json_out) {
    clear_err();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        fs::path claims_dir = claims_root(store_path) / "claims";
        json rows = json::array();
        if (fs::is_directory(claims_dir)) {
            struct Item {
                int64_t mtime_ns;
                fs::path index_path;
            };
            std::vector<Item> items;
            for (const auto &ent : fs::directory_iterator(claims_dir)) {
                fs::path idx_path = ent.path() / "index.bin";
                struct stat st {};
                if (::stat(idx_path.c_str(), &st) == 0 && S_ISREG(st.st_mode)) {
                    int64_t ns = static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL +
                                 static_cast<int64_t>(st.st_mtim.tv_nsec);
                    items.push_back({ns, idx_path});
                }
            }
            std::sort(items.begin(), items.end(),
                      [](const Item &a, const Item &b) { return a.mtime_ns > b.mtime_ns; });
            if (items.size() > limit) items.resize(limit);
            for (const auto &it : items) {
                ClaimIndex idx = read_index(it.index_path);
                if (idx.count == 0) continue;
                std::string witness_hex = to_hex(idx.data.data() + 33, 32);
                json entry = read_json_file(it.index_path.parent_path() / (witness_hex + ".json"));
                json st = make_status_json("", idx.flags, idx.known, nullptr);
                rows.push_back(json{
                    {"domain", entry.at("domain")},
                    {"relation", entry.at("relation")},
                    {"sources", idx.count},
                    {"active", idx.known},
                    {"scope", st.at("generalization")},
                });
            }
        }
        *json_out = dup_str(rows.dump());
        return 1;
    } catch (const OsError &e) {
        set_err(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_err(e.what());
        return -1;
    }
}

} // extern "C"
