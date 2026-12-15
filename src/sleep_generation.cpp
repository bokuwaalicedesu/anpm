#include "sleep_internal.hpp"

#include <openssl/sha.h>
#include <zlib.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <fstream>
#include <iomanip>
#include <map>
#include <mutex>
#include <queue>
#include <random>
#include <regex>
#include <set>
#include <sstream>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <thread>
#include <unistd.h>

namespace anpm::sleep_detail {

/* ============================================================================
 * Thread-local error state & heap helpers
 * ============================================================================ */

namespace {
thread_local std::string g_last_error;
thread_local int g_last_errno = 0;

void check_finite_json(const json &j) {
    if (j.is_number_float()) {
        if (!std::isfinite(j.get<double>()))
            throw std::invalid_argument("Out of range float values are not JSON compliant");
    } else if (j.is_array()) {
        for (const auto &v : j) check_finite_json(v);
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) check_finite_json(it.value());
    }
}

void on_link_before_commit(void *, const char *store_dir, const char *, const char *) {
    if (store_dir) anpm_learning_before_commit(store_dir);
}

void on_link_committed(void *, const char *store_dir, const char *reason, const char *path) {
    if (store_dir && reason && path) anpm_learning_committed(store_dir, reason, path);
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

void throw_store_error(const char *fallback) {
    const char *msg = anpm_store_last_error();
    int err = anpm_store_last_errno();
    std::string text = (msg && *msg) ? std::string(msg) : std::string(fallback);
    if (err != 0) throw OsSleepError(err, text);
    throw std::invalid_argument(text);
}

CheckFn make_check(anpm_sleep_check_fn fn, void *ctx) {
    if (!fn) return {};
    return [fn, ctx]() {
        int rc = fn(ctx);
        if (rc == 0) return;
        if (rc == ANPM_SLEEP_ERR_STALE)
            throw StaleGenerationError("Operation aborted: stale generation");
        if (rc == ANPM_SLEEP_ERR_LOW_MEMORY)
            throw LowMemorySleepError("Operation aborted: RAM headroom low");
        if (rc == ANPM_SLEEP_ERR_FOREGROUND)
            throw ForegroundPriorityError("A foreground request took priority");
        throw SleepError(rc < 0 ? rc : ANPM_SLEEP_ERR, "Operation interrupted by check callback");
    };
}

/* ============================================================================
 * Crypto, hex, JSON, binary & filesystem helpers
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, d.data()))
        throw std::runtime_error("SHA-256 failed");
    return d;
}

Digest sha256_sv(std::string_view sv) { return sha256_bytes(sv.data(), sv.size()); }

uint32_t crc32_bytes(const uint8_t *data, size_t len) {
    return static_cast<uint32_t>(::crc32(0L, data, static_cast<uInt>(len)));
}

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(kHex[data[i] >> 4]);
        out.push_back(kHex[data[i] & 0x0f]);
    }
    return out;
}

std::string to_hex(const Digest &d) { return to_hex(d.data(), d.size()); }

bool is_hex64(std::string_view s) {
    return s.size() == 64 &&
           s.find_first_not_of("0123456789abcdef") == std::string_view::npos;
}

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

uint32_t read_u32le(const uint8_t *p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) |
           (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

void append_u32le(Bytes &dst, uint32_t v) {
    dst.push_back(static_cast<uint8_t>(v & 0xff));
    dst.push_back(static_cast<uint8_t>((v >> 8) & 0xff));
    dst.push_back(static_cast<uint8_t>((v >> 16) & 0xff));
    dst.push_back(static_cast<uint8_t>((v >> 24) & 0xff));
}

std::string canonical_json(const json &j) {
    check_finite_json(j);
    return j.dump(-1, ' ', true);
}

std::string contract_id_hex(const json &contract) {
    return to_hex(sha256_sv(canonical_json(contract)));
}

bool is_strict_int(const json &j) {
    return j.is_number_integer() || j.is_number_unsigned();
}

bool is_strict_number(const json &j) { return j.is_number(); }

fs::path resolve_path(const fs::path &p) {
    std::string raw = p.string();
    if (!raw.empty() && raw[0] == '~' && (raw.size() == 1 || raw[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home && *home) raw = std::string(home) + raw.substr(1);
    }
    std::error_code ec;
    fs::path abs = fs::weakly_canonical(fs::absolute(fs::path(raw), ec), ec);
    if (ec) abs = fs::path(raw).lexically_normal();
    return abs;
}

fs::path resolve_store_path(const char *raw) {
    if (!raw || !*raw) throw std::invalid_argument("Empty store path");
    return resolve_path(fs::path(raw));
}

std::vector<std::string> path_components(const fs::path &p) {
    std::vector<std::string> parts;
    for (const auto &part : p) parts.push_back(part.string());
    return parts;
}

bool path_is_relative_to(const fs::path &path, const fs::path &base) {
    auto a = path_components(path.lexically_normal());
    auto b = path_components(base.lexically_normal());
    while (!b.empty() && b.back().empty()) b.pop_back();
    while (!a.empty() && a.back().empty()) a.pop_back();
    if (a.size() < b.size()) return false;
    for (size_t i = 0; i < b.size(); ++i) {
        if (a[i] != b[i]) return false;
    }
    return true;
}

Bytes read_entire_file(const fs::path &p) {
    int fd = ::open(p.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        throw OsSleepError(errno, "Cannot open " + p.string() + ": " + std::strerror(errno));
    struct stat st {};
    if (::fstat(fd, &st) != 0) {
        int e = errno;
        ::close(fd);
        throw OsSleepError(e, "Cannot stat " + p.string());
    }
    Bytes out(static_cast<size_t>(st.st_size));
    size_t pos = 0;
    while (pos < out.size()) {
        ssize_t n = ::read(fd, out.data() + pos, out.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int e = n < 0 ? errno : EIO;
            ::close(fd);
            throw OsSleepError(e, "Incomplete read: " + p.string());
        }
        pos += static_cast<size_t>(n);
    }
    ::close(fd);
    return out;
}

void fsync_dir(const fs::path &p) {
    int fd = ::open(p.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) throw OsSleepError(errno, "Cannot open directory " + p.string());
    int rc = ::fsync(fd);
    int e = errno;
    ::close(fd);
    if (rc != 0) throw OsSleepError(e, "Cannot sync directory " + p.string());
}

void ensure_dir_synced(const fs::path &p) {
    std::error_code ec;
    if (fs::is_directory(p, ec)) return;
    if (p.has_parent_path() && p.parent_path() != p)
        ensure_dir_synced(p.parent_path());
    fs::create_directory(p, ec);
    if (ec && !fs::is_directory(p))
        throw OsSleepError(ec.value(), "Cannot create directory " + p.string());
    if (p.has_parent_path() && p.parent_path() != p)
        fsync_dir(p.parent_path());
}

void atomic_write_file(const fs::path &dest, const uint8_t *data, size_t len,
                       const char *prefix) {
    fs::path parent = dest.parent_path();
    ensure_dir_synced(parent);
    std::string tmpl = (parent / (std::string(prefix) + "XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) throw OsSleepError(errno, "mkstemp failed in " + parent.string());
    fs::path temp(buf.data());
    try {
        size_t pos = 0;
        while (pos < len) {
            ssize_t n = ::write(fd, data + pos, len - pos);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) throw OsSleepError(errno, "write failed: " + temp.string());
            pos += static_cast<size_t>(n);
        }
        if (::fsync(fd) != 0) throw OsSleepError(errno, "fsync failed: " + temp.string());
        ::close(fd);
        fd = -1;
        if (::rename(temp.c_str(), dest.c_str()) != 0)
            throw OsSleepError(errno, "rename failed: " + dest.string());
        fsync_dir(parent);
    } catch (...) {
        if (fd >= 0) ::close(fd);
        std::error_code ec;
        fs::remove(temp, ec);
        throw;
    }
}

void atomic_write_file(const fs::path &dest, const Bytes &data, const char *prefix) {
    atomic_write_file(dest, data.data(), data.size(), prefix);
}

void atomic_write_file(const fs::path &dest, std::string_view data, const char *prefix) {
    atomic_write_file(dest, reinterpret_cast<const uint8_t *>(data.data()), data.size(), prefix);
}

FileLock::FileLock(const fs::path &lock_file, bool exclusive, bool create) {
    int flags = create ? (O_CREAT | O_APPEND | O_WRONLY | O_CLOEXEC) : (O_RDONLY | O_CLOEXEC);
    fd = ::open(lock_file.c_str(), flags, 0600);
    if (fd < 0) throw OsSleepError(errno, "Cannot open lock file " + lock_file.string());
    int op = exclusive ? LOCK_EX : LOCK_SH;
    while (::flock(fd, op) != 0) {
        if (errno == EINTR) continue;
        int e = errno;
        ::close(fd);
        fd = -1;
        throw OsSleepError(e, "Cannot flock " + lock_file.string());
    }
}

FileLock &FileLock::operator=(FileLock &&o) noexcept {
    if (this != &o) {
        release();
        fd = o.fd;
        o.fd = -1;
    }
    return *this;
}

FileLock::~FileLock() { release(); }

void FileLock::release() {
    if (fd >= 0) {
        ::close(fd);
        fd = -1;
    }
}

std::string random_uuid_hex() {
    uint8_t buf[16]{};
    int fd = ::open("/dev/urandom", O_RDONLY | O_CLOEXEC);
    bool ok = false;
    if (fd >= 0) {
        size_t pos = 0;
        while (pos < sizeof(buf)) {
            ssize_t n = ::read(fd, buf + pos, sizeof(buf) - pos);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            pos += static_cast<size_t>(n);
        }
        ::close(fd);
        ok = (pos == sizeof(buf));
    }
    if (!ok) {
        std::random_device rd;
        for (size_t i = 0; i < 16; i += 4) {
            uint32_t r = rd();
            std::memcpy(buf + i, &r, 4);
        }
    }
    return to_hex(buf, sizeof(buf));
}

uint64_t monotonic_ns() {
    struct timespec ts {};
    ::clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<uint64_t>(ts.tv_sec) * 1000000000ULL +
           static_cast<uint64_t>(ts.tv_nsec);
}

double monotonic_sec() { return static_cast<double>(monotonic_ns()) / 1e9; }

double wall_epoch_sec() {
    struct timespec ts {};
    ::clock_gettime(CLOCK_REALTIME, &ts);
    return static_cast<double>(ts.tv_sec) + static_cast<double>(ts.tv_nsec) / 1e9;
}

bool is_wsl_host() {
    struct utsname u {};
    if (::uname(&u) != 0) return false;
    std::string rel(u.release);
    for (char &c : rel) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return rel.find("microsoft") != std::string::npos;
}

void require_ram_headroom_cpp() {
    /* Allow tests to disable slow Windows host probe via env if explicitly requested;
       otherwise match moc_ram_guard.py (include_wsl_host = is_wsl_host()). */
    int include_wsl = is_wsl_host() ? 1 : 0;
    if (const char *env = std::getenv("ANPM_RAM_GUARD_SKIP_HOST");
        env && (std::strcmp(env, "1") == 0 || std::strcmp(env, "true") == 0)) {
        include_wsl = 0;
    }
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(kRamFloorPercent, include_wsl, &out);
    if (rc == 1) {
        if (out) anpm_store_free(out);
        return;
    }
    if (rc == 0) {
        std::string msg = "Low RAM headroom";
        if (out) {
            try {
                json err = json::parse(take_store_string(out));
                msg = err.value("message", msg);
            } catch (...) {
            }
        }
        throw LowMemorySleepError(msg);
    }
    const char *se = anpm_store_last_error();
    throw LowMemorySleepError(se && *se ? std::string(se) : "Could not measure RAM headroom");
}

/* ============================================================================
 * LinkRec wrappers around libanpm_store.so
 * ============================================================================ */

json link_to_json(const LinkRec &l) {
    return {{"parent", l.parent},
            {"target", l.target},
            {"role", l.role},
            {"input_type", l.input_type},
            {"output_type", l.output_type}};
}

LinkRec link_from_json(const json &j) {
    return LinkRec{
        j.at("parent").get<std::string>(),
        j.at("target").get<std::string>(),
        j.at("role").get<std::string>(),
        j.at("input_type").get<std::string>(),
        j.at("output_type").get<std::string>(),
    };
}

std::pair<std::vector<LinkRec>, json> link_inventory_cpp(const fs::path &store_dir) {
    char *out = nullptr;
    if (anpm_link_inventory(store_dir.c_str(), &out) < 0)
        throw_store_error("Could not read context links inventory");
    json data = json::parse(take_store_string(out));
    std::vector<LinkRec> links;
    for (const auto &row : data.at("links")) links.push_back(link_from_json(row));
    return {std::move(links), data.at("errors")};
}

bool link_resolve_cpp(const fs::path &store_dir, const json &parent_contract,
                      const std::string &role, const json &target_contract,
                      const std::string &input_type, const std::string &output_type) {
    std::string ps = canonical_json(parent_contract);
    std::string ts = canonical_json(target_contract);
    int rc = anpm_link_resolve(store_dir.c_str(), ps.c_str(), role.c_str(),
                               ts.c_str(), input_type.c_str(), output_type.c_str());
    return rc == 1;
}

LinkRec link_remember_cpp(const fs::path &store_dir, const json &parent_contract,
                          const std::string &role, const json &target_contract,
                          const std::string &input_type, const std::string &output_type) {
    std::string ps = canonical_json(parent_contract);
    std::string ts = canonical_json(target_contract);
    char *out = nullptr;
    if (anpm_link_remember(store_dir.c_str(), ps.c_str(), role.c_str(), ts.c_str(),
                           input_type.c_str(), output_type.c_str(),
                           on_link_before_commit, on_link_committed, nullptr, &out) < 0)
        throw_store_error("Could not persist context link");
    return link_from_json(json::parse(take_store_string(out)));
}

json link_publish_active_cpp(const fs::path &store_dir, const std::vector<LinkRec> &links) {
    json payload = json::array();
    for (const auto &l : links) payload.push_back(link_to_json(l));
    std::string ps = canonical_json(payload);
    char *out = nullptr;
    if (anpm_link_publish_active(store_dir.c_str(), ps.c_str(),
                                 on_link_before_commit, on_link_committed, nullptr, &out) < 0)
        throw_store_error("Could not publish active expression links");
    return json::parse(take_store_string(out));
}

/* ============================================================================
 * 1. Packed Layout Selection (moc_packed_selection.py)
 * ============================================================================ */

std::string qualified_slot_cpp(const std::string &base, const std::string &source,
                               const json &baseline_head, const std::string &runtime_hash) {
    if (!baseline_head.is_object() || !baseline_head.contains("revision") ||
        !is_strict_int(baseline_head["revision"])) {
        throw std::invalid_argument("Invalid baseline head");
    }
    std::string active = "canonical";
    if (baseline_head.contains("active") && baseline_head["active"].is_string() &&
        !baseline_head["active"].get_ref<const std::string &>().empty()) {
        active = baseline_head["active"].get<std::string>();
    }
    std::string head_dir = "head-" + std::to_string(baseline_head["revision"].get<int64_t>()) +
                           "-" + active;
    fs::path slot = fs::path(base) / source / kSelectionPolicy / head_dir / runtime_hash;
    return slot.string();
}

json ranked_challengers_cpp(const json &rows, const std::string &baseline_id, double limit) {
    if (!rows.is_array()) throw std::invalid_argument("Rows must be a JSON array");
    const json *baseline = nullptr;
    for (const auto &row : rows) {
        if (row.is_object() && row.contains("id") && row["id"].is_string() &&
            row["id"].get_ref<const std::string &>() == baseline_id) {
            baseline = &row;
            break;
        }
    }
    if (!baseline) throw std::invalid_argument("Baseline layout ID not found");
    if (!baseline->contains("packed_bytes") || !is_strict_int((*baseline)["packed_bytes"]) ||
        (*baseline)["packed_bytes"].get<int64_t>() <= 0 ||
        !std::isfinite(limit) || limit <= 0.0) {
        throw std::invalid_argument("Invalid graph baseline or inference latency limit");
    }
    const int64_t base_bytes = (*baseline)["packed_bytes"].get<int64_t>();
    std::vector<json> eligible;
    for (const auto &row : rows) {
        if (!row.is_object()) continue;
        if (!row.contains("arm") || !row["arm"].is_string() || row["arm"] != "direct") continue;
        if (!row.contains("preflight_passed") || !row["preflight_passed"].is_boolean() ||
            !row["preflight_passed"].get<bool>()) continue;
        if (!row.contains("sealed_passed") || !row["sealed_passed"].is_boolean() ||
            !row["sealed_passed"].get<bool>()) continue;
        if (!row.contains("packed_bytes") || !is_strict_int(row["packed_bytes"])) continue;
        int64_t pb = row["packed_bytes"].get<int64_t>();
        if (pb <= 0 || pb >= base_bytes) continue;
        if (!row.contains("public_p95_us") || !is_strict_number(row["public_p95_us"])) continue;
        double p95 = row["public_p95_us"].get<double>();
        if (!std::isfinite(p95) || p95 <= 0.0 || p95 > limit) continue;
        eligible.push_back(row);
    }
    std::sort(eligible.begin(), eligible.end(), [](const json &a, const json &b) {
        int64_t pa = a["packed_bytes"].get<int64_t>();
        int64_t pb = b["packed_bytes"].get<int64_t>();
        if (pa != pb) return pa < pb;
        double ta = a["public_p95_us"].get<double>();
        double tb = b["public_p95_us"].get<double>();
        if (ta != tb) return ta < tb;
        return a["id"].get<std::string>() < b["id"].get<std::string>();
    });
    json out = json::array();
    for (auto &row : eligible) out.push_back(std::move(row));
    return out;
}

json select_layout_cpp(const json &rows, const std::string &baseline_id, double limit) {
    json ranked = ranked_challengers_cpp(rows, baseline_id, limit);
    if (!ranked.empty()) return ranked[0];
    for (const auto &row : rows) {
        if (row.is_object() && row.contains("id") && row["id"].is_string() &&
            row["id"].get_ref<const std::string &>() == baseline_id) {
            return row;
        }
    }
    throw std::invalid_argument("Baseline layout ID not found");
}

/* ============================================================================
 * 2. Foreground Priority Markers (/dev/shm/anpm-sleep-<uid>) & Scan Priority
 * ============================================================================ */

namespace {

constexpr uint64_t kBusyBit = 1ULL << 63;

std::optional<std::string> proc_birth(pid_t pid) {
    std::ifstream in("/proc/" + std::to_string(pid) + "/stat");
    if (!in) return std::nullopt;
    std::ostringstream ss;
    ss << in.rdbuf();
    std::string text = ss.str();
    auto rparen = text.rfind(')');
    if (rparen == std::string::npos) return std::nullopt;
    std::istringstream iss(text.substr(rparen + 1));
    std::string tok;
    for (int i = 0; i <= 19; ++i) {
        if (!(iss >> tok)) return std::nullopt;
    }
    return tok;
}

struct PriorityMarker {
    bool unavailable = false;
    fs::path file_path;
    int fd = -1;
    uint64_t *mapped = nullptr;
    int depth = 0;

    explicit PriorityMarker(const fs::path &store_path) {
        try {
            fs::path folder = volatile_dir_cpp(store_path);
            std::error_code ec;
            fs::create_directories(folder, ec);
            ::chmod(folder.c_str(), 0700);
            file_path = folder / (std::to_string(::getpid()) + "-" + random_uuid_hex());
            fd = ::open(file_path.c_str(), O_CREAT | O_EXCL | O_RDWR | O_CLOEXEC, 0600);
            if (fd < 0) throw OsSleepError(errno, "Cannot create volatile marker");
            if (::flock(fd, LOCK_EX) != 0) throw OsSleepError(errno, "Cannot flock volatile marker");
            if (::ftruncate(fd, sizeof(uint64_t)) != 0)
                throw OsSleepError(errno, "Cannot size volatile marker");
            void *p = ::mmap(nullptr, sizeof(uint64_t), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
            if (p == MAP_FAILED) throw OsSleepError(errno, "Cannot mmap volatile marker");
            mapped = static_cast<uint64_t *>(p);
        } catch (const std::exception &exc) {
            if (mapped) {
                ::munmap(mapped, sizeof(uint64_t));
                mapped = nullptr;
            }
            if (fd >= 0) {
                ::close(fd);
                fd = -1;
            }
            if (!file_path.empty()) {
                std::error_code ec;
                fs::remove(file_path, ec);
            }
            unavailable = true;
            pid_t pid = ::getpid();
            auto birth = proc_birth(pid).value_or("0");
            file_path = store_path / kAutoSleepDirectory / "foreground-unavailable" /
                        (std::to_string(pid) + "-" + birth);
            try {
                atomic_write_file(file_path, canonical_json(json{{"reason", exc.what()}}));
            } catch (...) {
            }
        }
    }

    void mark(int delta) {
        depth += delta;
        if (depth < 0) depth = 0;
        if (!unavailable && mapped) {
            uint64_t bits = monotonic_ns() | (depth > 0 ? kBusyBit : 0ULL);
            __atomic_store_n(mapped, bits, __ATOMIC_RELEASE);
        }
    }

    void close() {
        if (unavailable) {
            if (!file_path.empty()) {
                std::error_code ec;
                fs::remove(file_path, ec);
                file_path.clear();
            }
            return;
        }
        if (mapped) {
            uint64_t bits = __atomic_load_n(mapped, __ATOMIC_ACQUIRE);
            uint64_t stamp = (bits & kBusyBit) ? monotonic_ns() : bits;
            try {
                fs::path last_path = file_path.parent_path() / ".last";
                int lfd = ::open(last_path.c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600);
                if (lfd >= 0) {
                    if (::flock(lfd, LOCK_EX) == 0) {
                        uint64_t old = 0;
                        ssize_t n = ::pread(lfd, &old, sizeof(old), 0);
                        if (n != static_cast<ssize_t>(sizeof(old)) || old < stamp) {
                            if (::ftruncate(lfd, 0) == 0) {
                                ssize_t wn = ::pwrite(lfd, &stamp, sizeof(stamp), 0);
                                (void)wn;
                            }
                        }
                    }
                    ::close(lfd);
                }
            } catch (...) {
            }
            std::error_code ec;
            fs::remove(file_path, ec);
            ::munmap(mapped, sizeof(uint64_t));
            mapped = nullptr;
        }
        if (fd >= 0) {
            ::close(fd);
            fd = -1;
        }
    }

    ~PriorityMarker() { close(); }
};

struct MarkerRegistry {
    std::mutex mu;
    std::map<std::pair<fs::path, pid_t>, std::unique_ptr<PriorityMarker>> markers;
    std::map<uint64_t, std::pair<fs::path, pid_t>> active_tokens;
    uint64_t next_token = 1;

    uint64_t enter(const fs::path &store_path) {
        std::lock_guard lk(mu);
        auto key = std::make_pair(store_path, ::getpid());
        auto it = markers.find(key);
        if (it == markers.end()) {
            it = markers.emplace(key, std::make_unique<PriorityMarker>(store_path)).first;
        }
        it->second->mark(1);
        uint64_t tok = next_token++;
        active_tokens.emplace(tok, key);
        return tok;
    }

    void leave(const fs::path &store_path, uint64_t token) {
        std::lock_guard lk(mu);
        auto tit = active_tokens.find(token);
        if (tit == active_tokens.end())
            throw std::invalid_argument("Unknown or already released foreground priority token");
        if (tit->second.first != store_path)
            throw std::invalid_argument("Foreground priority token does not match store path");
        auto key = tit->second;
        active_tokens.erase(tit);
        auto mit = markers.find(key);
        if (mit != markers.end()) mit->second->mark(-1);
    }

    void close_all(const fs::path *only_store) {
        std::lock_guard lk(mu);
        for (auto it = markers.begin(); it != markers.end();) {
            if (!only_store || it->first.first == *only_store) {
                it->second->close();
                it = markers.erase(it);
            } else {
                ++it;
            }
        }
        for (auto it = active_tokens.begin(); it != active_tokens.end();) {
            if (!only_store || it->second.first == *only_store) it = active_tokens.erase(it);
            else ++it;
        }
    }

    ~MarkerRegistry() { close_all(nullptr); }
};

MarkerRegistry &marker_registry() {
    static MarkerRegistry reg;
    return reg;
}

} // namespace

fs::path volatile_dir_cpp(const fs::path &store_path) {
    std::string raw = store_path.string();
    std::string key = to_hex(sha256_sv(raw)).substr(0, 32);
    return fs::path("/dev/shm") / ("anpm-sleep-" + std::to_string(::getuid())) / key;
}

bool inhibited_cpp(const fs::path &store_path) {
    fs::path dir = store_path / kAutoSleepDirectory / "foreground-unavailable";
    std::error_code ec;
    if (!fs::is_directory(dir, ec)) return false;
    for (const auto &entry : fs::directory_iterator(dir, ec)) {
        std::string name = entry.path().filename().string();
        auto dash = name.find('-');
        if (dash == std::string::npos || dash == 0) continue;
        bool digits = true;
        for (size_t i = 0; i < dash; ++i)
            if (!std::isdigit(static_cast<unsigned char>(name[i]))) digits = false;
        if (!digits) continue;
        pid_t pid = static_cast<pid_t>(std::stol(name.substr(0, dash)));
        std::string version = name.substr(dash + 1);
        auto b = proc_birth(pid);
        if (b && *b == version) return true;
        fs::remove(entry.path(), ec);
    }
    return false;
}

ForegroundState foreground_status_cpp(const fs::path &store_path) {
    ForegroundState st{};
    fs::path folder = volatile_dir_cpp(store_path);
    std::error_code ec;
    if (fs::is_directory(folder, ec)) {
        uint64_t now = monotonic_ns();
        for (const auto &entry : fs::directory_iterator(folder, ec)) {
            std::string name = entry.path().filename().string();
            auto dash = name.find('-');
            if (dash == std::string::npos || dash == 0) continue;
            bool digits = true;
            for (size_t i = 0; i < dash; ++i)
                if (!std::isdigit(static_cast<unsigned char>(name[i]))) digits = false;
            if (!digits) continue;
            int fd = ::open(entry.path().c_str(), O_RDONLY | O_CLOEXEC);
            if (fd < 0) continue;
            uint64_t bits = 0;
            ssize_t n = ::read(fd, &bits, sizeof(bits));
            if (n == static_cast<ssize_t>(sizeof(bits))) {
                uint64_t ts = bits & ~kBusyBit;
                st.latest_ns = std::max(st.latest_ns, ts);
                if (::flock(fd, LOCK_EX | LOCK_NB) != 0) {
                    if (errno == EWOULDBLOCK || errno == EAGAIN) {
                        st.busy = st.busy || ((bits & kBusyBit) != 0);
                    }
                } else {
                    if (now > ts && (now - ts) > 86400ULL * 1000000000ULL) {
                        fs::remove(entry.path(), ec);
                    }
                }
            }
            ::close(fd);
        }
        fs::path last = folder / ".last";
        int lfd = ::open(last.c_str(), O_RDONLY | O_CLOEXEC);
        if (lfd >= 0) {
            if (::flock(lfd, LOCK_SH) == 0) {
                uint64_t ts = 0;
                if (::read(lfd, &ts, sizeof(ts)) == static_cast<ssize_t>(sizeof(ts))) {
                    st.latest_ns = std::max(st.latest_ns, ts);
                }
            }
            ::close(lfd);
        }
    }
    return st;
}

void close_local_markers_cpp(const fs::path *only_store) {
    marker_registry().close_all(only_store);
}

/* moc_sleep_priority.py: trace_uses & plan_scan */

json trace_uses_cpp(const fs::path &store_path, int limit, const CheckFn &check) {
    if (limit < 0)
        throw std::invalid_argument("Receipt limit must be a nonnegative integer");
    fs::path req_dir = store_path / "requests";
    struct FileEntry {
        int64_t mtime_ns;
        std::string name;
        fs::path path;
    };
    std::vector<FileEntry> all;
    std::error_code ec;
    if (fs::is_directory(req_dir, ec)) {
        size_t i = 0;
        for (const auto &entry : fs::directory_iterator(req_dir, ec)) {
            if (entry.path().extension() != ".json") continue;
            if (check && (i % 32 == 0)) check();
            ++i;
            struct stat st {};
            if (::stat(entry.path().c_str(), &st) != 0) continue;
            int64_t mtime_ns = static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL +
                               static_cast<int64_t>(st.st_mtim.tv_nsec);
            all.push_back(FileEntry{mtime_ns, entry.path().filename().string(), entry.path()});
        }
    }
    auto cmp_desc = [](const FileEntry &a, const FileEntry &b) {
        if (a.mtime_ns != b.mtime_ns) return a.mtime_ns > b.mtime_ns;
        return a.name > b.name;
    };
    size_t take = std::min(static_cast<size_t>(limit), all.size());
    if (take < all.size()) {
        std::partial_sort(all.begin(), all.begin() + static_cast<ptrdiff_t>(take), all.end(),
                          cmp_desc);
        all.resize(take);
    } else {
        std::sort(all.begin(), all.end(), cmp_desc);
    }

    static const std::regex kNodeRe(R"(^([0-9a-f]{64})/(?:0|[1-9][0-9]*)$)");
    std::map<std::tuple<std::string, std::string, std::string>, int> counts;
    int unreadable = 0;

    for (const auto &item : all) {
        if (check) check();
        try {
            Bytes raw = read_entire_file(item.path);
            json doc = json::parse(raw.begin(), raw.end());
            const auto &trace = doc.at("trace");
            const auto &stages = trace.at("stages");
            if (!stages.is_array()) throw std::invalid_argument("Invalid stages");
            std::set<std::tuple<std::string, std::string, std::string>> used;
            for (const auto &stage : stages) {
                if (!stage.is_object()) throw std::invalid_argument("Invalid stage");
                if (stage.at("name").get<std::string>() != "plan") continue;
                json details = stage.contains("details") ? stage["details"] : json::object();
                if (!details.is_object()) throw std::invalid_argument("Invalid details");
                if (!details.contains("dendrite") || details["dendrite"].is_null() ||
                    (details["dendrite"].is_object() && details["dendrite"].empty()) ||
                    (details["dendrite"].is_boolean() && !details["dendrite"].get<bool>())) {
                    continue;
                }
                const auto &link = details.at("dendrite");
                if (!link.is_object() || !link.contains("used") || !link["used"].is_boolean())
                    throw std::invalid_argument("Dendrite use must be a boolean");
                if (!link["used"].get<bool>()) continue;
                std::string link_role = link.at("role").get<std::string>();
                if (details.contains("edges")) {
                    const auto &edges = details["edges"];
                    if (!edges.is_array()) throw std::invalid_argument("Invalid edges");
                    for (const auto &edge : edges) {
                        if (!edge.is_object()) throw std::invalid_argument("Invalid edge");
                        if (!edge.contains("role") || !edge["role"].is_string()) continue;
                        std::string erole = edge["role"].get<std::string>();
                        if (erole.empty() || erole != link_role) continue;
                        std::string from_s = edge.at("from").get<std::string>();
                        std::string to_s = edge.at("to").get<std::string>();
                        std::smatch m1, m2;
                        if (!std::regex_match(from_s, m1, kNodeRe) ||
                            !std::regex_match(to_s, m2, kNodeRe)) {
                            throw std::invalid_argument("Invalid logical node in dendrite receipt");
                        }
                        used.emplace(m1[1].str(), m2[1].str(), erole);
                    }
                }
            }
            for (const auto &u : used) counts[u] += 1;
        } catch (...) {
            ++unreadable;
        }
    }

    json edges_out = json::array();
    for (const auto &[k, n] : counts) {
        edges_out.push_back({
            {"sender", std::get<0>(k)},
            {"receiver", std::get<1>(k)},
            {"role", std::get<2>(k)},
            {"requests", n},
        });
    }
    return {
        {"receipts_examined", all.size()},
        {"unreadable", unreadable},
        {"limit", limit},
        {"edges", std::move(edges_out)},
    };
}

json plan_scan_cpp(const std::vector<RootRec> &roots, const fs::path &store_path,
                   const json &heat) {
    auto [links, errors] = link_inventory_cpp(store_path);
    std::set<std::tuple<std::string, std::string, std::string>> certified;
    for (const auto &l : links) certified.emplace(l.parent, l.target, l.role);

    std::map<std::string, int> frequency;
    if (heat.is_object() && heat.contains("edges") && heat["edges"].is_array()) {
        for (const auto &row : heat["edges"]) {
            std::string a = row.at("sender").get<std::string>();
            std::string b = row.at("receiver").get<std::string>();
            std::string r = row.at("role").get<std::string>();
            int n = row.at("requests").get<int>();
            if (certified.count({a, b, r}) || certified.count({b, a, r})) {
                frequency[a] += n;
                frequency[b] += n;
            }
        }
    }

    std::set<Digest> unique_keys;
    for (const auto &r : roots) unique_keys.insert(r.key);
    if (unique_keys.size() != roots.size())
        throw std::invalid_argument("Duplicate contract identity in consolidation scan");

    std::vector<size_t> recent(roots.size());
    for (size_t i = 0; i < roots.size(); ++i) recent[i] = i;
    std::sort(recent.begin(), recent.end(), [&](size_t a, size_t b) {
        if (roots[a].changed_ns != roots[b].changed_ns)
            return roots[a].changed_ns > roots[b].changed_ns;
        return roots[a].key < roots[b].key;
    });

    std::vector<size_t> hot;
    for (size_t i = 0; i < roots.size(); ++i) {
        if (frequency[roots[i].key_hex] > 0) hot.push_back(i);
    }
    std::sort(hot.begin(), hot.end(), [&](size_t a, size_t b) {
        int fa = frequency[roots[a].key_hex];
        int fb = frequency[roots[b].key_hex];
        if (fa != fb) return fa > fb;
        if (roots[a].changed_ns != roots[b].changed_ns)
            return roots[a].changed_ns > roots[b].changed_ns;
        return roots[a].key < roots[b].key;
    });

    std::vector<size_t> older(recent.rbegin(), recent.rend());

    std::deque<size_t> q_recent(recent.begin(), recent.end());
    std::deque<size_t> q_hot(hot.begin(), hot.end());
    std::deque<size_t> q_older(older.begin(), older.end());

    std::set<Digest> seen;
    json ordered = json::array();
    const std::array<std::pair<const char *, std::deque<size_t> *>, 4> cycle = {{
        {"recent", &q_recent},
        {"dendrite use", &q_hot},
        {"recent", &q_recent},
        {"older", &q_older},
    }};

    while (ordered.size() < roots.size()) {
        for (const auto &[reason, q] : cycle) {
            while (!q->empty() && seen.count(roots[q->front()].key)) q->pop_front();
            if (!q->empty()) {
                size_t idx = q->front();
                q->pop_front();
                const auto &root = roots[idx];
                seen.insert(root.key);
                json op = root.contract.contains("operation") ? root.contract["operation"] : json(nullptr);
                json dom = root.contract.contains("domain") ? root.contract["domain"] : json(nullptr);
                json ref = root.contract.contains("reference") ? root.contract["reference"] : json(nullptr);
                ordered.push_back({
                    {"contract", root.key_hex},
                    {"operation", op},
                    {"domain", dom},
                    {"reference", ref},
                    {"priority", reason},
                    {"observed_link_requests", frequency[root.key_hex]},
                });
            }
        }
    }

    return {
        {"roots", std::move(ordered)},
        {"invalid_certificates", std::move(errors)},
        {"trace_heat", heat},
    };
}

/* ============================================================================
 * 3. Sleep Generations (moc_sleep_generation.py)
 * ============================================================================ */

std::vector<fs::path> source_files_cpp(const fs::path &store) {
    std::vector<fs::path> out;
    std::error_code ec;
    if (!fs::is_directory(store, ec)) return out;

    auto add_if_exists = [&](const fs::path &p) {
        std::error_code e2;
        if (fs::exists(p, e2) && fs::is_regular_file(p, e2)) out.push_back(p);
    };
    auto add_glob_ext = [&](const fs::path &dir, std::string_view ext) {
        std::error_code e2;
        if (!fs::is_directory(dir, e2)) return;
        for (const auto &entry : fs::directory_iterator(dir, e2)) {
            if (entry.path().extension() == ext) out.push_back(entry.path());
        }
    };
    auto add_rglob_ext = [&](const fs::path &dir, std::string_view ext) {
        std::error_code e2;
        if (!fs::is_directory(dir, e2)) return;
        for (const auto &entry : fs::recursive_directory_iterator(dir, e2)) {
            if (entry.is_regular_file(e2) && entry.path().extension() == ext)
                out.push_back(entry.path());
        }
    };

    add_glob_ext(store, ".apm");
    add_glob_ext(store / "context-links", ".acl");
    add_if_exists(store / "context-links" / "active-expressions.bin");
    add_if_exists(store / "phrase-lessons-v1" / "bindings.bin");
    add_glob_ext(store / "routers", ".json");
    for (const char *name : {"public-binding", "offer-scope", "retail-context"}) {
        fs::path folder = store / name;
        add_if_exists(folder / "active.json");
        add_rglob_ext(folder, ".bin");
    }

    std::sort(out.begin(), out.end(), [&](const fs::path &a, const fs::path &b) {
        return path_components(fs::relative(a, store)) < path_components(fs::relative(b, store));
    });
    return out;
}

std::string source_identity_cpp(const fs::path &store, const CheckFn &check) {
    auto files = source_files_cpp(store);
    SHA256_CTX outer{};
    SHA256_Init(&outer);
    std::vector<uint8_t> buf(65536);

    for (size_t idx = 0; idx < files.size(); ++idx) {
        if (check && (idx % 32 == 0)) check();
        const auto &file = files[idx];
        SHA256_CTX part{};
        SHA256_Init(&part);
        int fd = ::open(file.c_str(), O_RDONLY | O_CLOEXEC);
        if (fd < 0) throw OsSleepError(errno, "Cannot open source file " + file.string());
        size_t block_n = 0;
        while (true) {
            ssize_t n = ::read(fd, buf.data(), buf.size());
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) {
                int e = errno;
                ::close(fd);
                throw OsSleepError(e, "Failed reading source file " + file.string());
            }
            if (n == 0) break;
            if (check && block_n > 0 && (block_n % 16 == 0)) check();
            SHA256_Update(&part, buf.data(), static_cast<size_t>(n));
            ++block_n;
        }
        ::close(fd);
        Digest digest{};
        SHA256_Final(digest.data(), &part);
        std::string rel = fs::relative(file, store).generic_string();
        SHA256_Update(&outer, rel.data(), rel.size());
        char nul = '\0';
        SHA256_Update(&outer, &nul, 1);
        SHA256_Update(&outer, digest.data(), digest.size());
    }

    Digest final_d{};
    SHA256_Final(final_d.data(), &outer);
    return to_hex(final_d);
}

json start_head_json() {
    return {{"active", nullptr}, {"previous", nullptr}, {"revision", 0}};
}

json read_head_from_folder(const fs::path &folder) {
    fs::path hp = folder / "head.json";
    std::error_code ec;
    if (!fs::exists(hp, ec)) return start_head_json();
    Bytes raw = read_entire_file(hp);
    json obj = json::parse(raw.begin(), raw.end());
    if (!obj.is_object() || obj.size() != 3 ||
        !obj.contains("active") || !obj.contains("previous") || !obj.contains("revision")) {
        throw std::invalid_argument("Invalid generation head");
    }
    auto valid_opt_id = [](const json &v) {
        return v.is_null() || (v.is_string() && is_hex64(v.get_ref<const std::string &>()));
    };
    if (!is_strict_int(obj["revision"]) || obj["revision"].get<int64_t>() < 1 ||
        !valid_opt_id(obj["active"]) || !valid_opt_id(obj["previous"]) ||
        obj["active"] == obj["previous"]) {
        throw std::invalid_argument("Invalid generation head state");
    }
    return obj;
}

json read_head_cpp(const fs::path &store_path) {
    return read_head_from_folder(store_path / kGenerationDirectory);
}

void check_results_cpp(const json &q, const std::string &source, const std::string &checksum) {
    if (!q.is_object())
        throw std::invalid_argument("A measured qualification receipt is required");
    if (q.contains("release_checkpointed") && !q["release_checkpointed"].is_boolean())
        throw std::invalid_argument(
            "Generation failed identity, held-out correctness or tail latency");
    if (!q.contains("source") || !q["source"].is_string() || q["source"] != source ||
        !q.contains("arena_sha256") || !q["arena_sha256"].is_string() ||
        q["arena_sha256"] != checksum ||
        !q.contains("heldout_cases") || !is_strict_int(q["heldout_cases"]) ||
        q["heldout_cases"].get<int64_t>() < 1 ||
        !q.contains("heldout_passed") || !is_strict_int(q["heldout_passed"]) ||
        q["heldout_passed"].get<int64_t>() != q["heldout_cases"].get<int64_t>() ||
        !q.contains("regressions") || !is_strict_int(q["regressions"]) ||
        q["regressions"].get<int64_t>() != 0) {
        throw std::invalid_argument(
            "Generation failed identity, held-out correctness or tail latency");
    }
    for (const char *k : {"candidate_p95_us", "limit_p95_us"}) {
        if (!q.contains(k) || !is_strict_number(q[k]) ||
            !std::isfinite(q[k].get<double>()) || q[k].get<double>() <= 0.0) {
            throw std::invalid_argument(
                "Generation failed identity, held-out correctness or tail latency");
        }
    }
    if (q["candidate_p95_us"].get<double>() > q["limit_p95_us"].get<double>()) {
        throw std::invalid_argument(
            "Generation failed identity, held-out correctness or tail latency");
    }
}

void check_qualification_cpp(const json &q, const std::string &source,
                             const std::string &checksum) {
    check_results_cpp(q, source, checksum);
    bool fixture_truthy = false;
    if (q.contains("fixture")) {
        const auto &f = q["fixture"];
        if (f.is_boolean()) fixture_truthy = f.get<bool>();
        else if (f.is_string()) fixture_truthy = !f.get_ref<const std::string &>().empty();
        else if (f.is_number()) fixture_truthy = f.get<double>() != 0.0;
        else if (!f.is_null()) fixture_truthy = !f.empty();
    }
    if (!q.contains("selection_policy") || !q["selection_policy"].is_string() ||
        q["selection_policy"] != kSelectionPolicy || fixture_truthy ||
        !q.contains("baseline_arena_sha256") || !q["baseline_arena_sha256"].is_string() ||
        !is_hex64(q["baseline_arena_sha256"].get_ref<const std::string &>()) ||
        !q.contains("baseline_packed_bytes") || !is_strict_int(q["baseline_packed_bytes"]) ||
        q["baseline_packed_bytes"].get<int64_t>() < 1 ||
        !q.contains("candidate_packed_bytes") || !is_strict_int(q["candidate_packed_bytes"]) ||
        q["candidate_packed_bytes"].get<int64_t>() < 1 ||
        q["candidate_packed_bytes"].get<int64_t>() >= q["baseline_packed_bytes"].get<int64_t>()) {
        throw std::invalid_argument(
            "A new release requires a strictly smaller verified packed graph");
    }
}

namespace {

bool is_benchmark_path(const fs::path &store) {
    fs::path cur = store;
    while (true) {
        fs::path marker = cur / kBenchmarkMarker;
        std::error_code ec;
        if (fs::is_regular_file(marker, ec)) {
            Bytes content = read_entire_file(marker);
            std::string text(content.begin(), content.end());
            if (text == cur.string()) return true;
        }
        fs::path parent = cur.parent_path();
        if (parent == cur || parent.empty()) break;
        cur = parent;
    }
    return false;
}

struct GenerationInfo {
    std::string id;
    fs::path path;
    std::string source;
    std::string checksum;
    bool release_checkpointed = false;

    Bytes read() const {
        Bytes data = read_entire_file(path);
        if (to_hex(sha256_bytes(data.data(), data.size())) != checksum)
            throw std::invalid_argument("Corrupt generation arena");
        return data;
    }
};

GenerationInfo load_checked_generation(const fs::path &folder, const std::string &key) {
    Bytes raw = read_entire_file(folder / "evidence" / (key + ".json"));
    json meta = json::parse(raw.begin(), raw.end());
    if (!meta.is_object() ||
        to_hex(sha256_sv(canonical_json(meta))) != key ||
        !meta.contains("source") || !meta["source"].is_string() ||
        !is_hex64(meta["source"].get_ref<const std::string &>()) ||
        !meta.contains("arena_sha256") || !meta["arena_sha256"].is_string() ||
        !is_hex64(meta["arena_sha256"].get_ref<const std::string &>())) {
        throw std::invalid_argument("Invalid generation identity or qualification receipt");
    }
    std::string src = meta["source"].get<std::string>();
    std::string sha = meta["arena_sha256"].get<std::string>();
    if (meta.contains("selection_policy")) {
        std::string policy = meta["selection_policy"].is_string()
                                 ? meta["selection_policy"].get<std::string>()
                                 : "";
        if (policy == kFixturePolicy) {
            bool fix = meta.contains("fixture") && !meta["fixture"].is_null() &&
                       (!meta["fixture"].is_boolean() || meta["fixture"].get<bool>()) &&
                       (!meta["fixture"].is_string() || !meta["fixture"].get_ref<const std::string &>().empty());
            if (!fix || !is_benchmark_path(folder.parent_path()))
                throw std::invalid_argument("Benchmark generation outside its disposable workspace");
        } else {
            check_qualification_cpp(meta, src, sha);
        }
    } else {
        /* Legacy immutable generation */
        check_results_cpp(meta, src, sha);
        if (!meta.contains("baseline_resident_bytes") || !is_strict_int(meta["baseline_resident_bytes"]) ||
            !meta.contains("candidate_resident_bytes") || !is_strict_int(meta["candidate_resident_bytes"]) ||
            meta["candidate_resident_bytes"].get<int64_t>() <= 0 ||
            meta["candidate_resident_bytes"].get<int64_t>() >= meta["baseline_resident_bytes"].get<int64_t>()) {
            throw std::invalid_argument("Invalid historical generation receipt");
        }
    }
    return GenerationInfo{
        key,
        folder / "arenas" / (key + ".arena"),
        std::move(src),
        std::move(sha),
        meta.value("release_checkpointed", false),
    };
}

json switch_head(const fs::path &folder, const json &old, const json &target) {
    json row = {
        {"active", target},
        {"previous", old.at("active")},
        {"revision", old.at("revision").get<int64_t>() + 1},
    };
    atomic_write_file(folder / "head.json", canonical_json(row));
    return row;
}

Bytes baseline_image_locked(const fs::path &store, const std::string &source,
                            const std::optional<GenerationInfo> &active, const CheckFn &check) {
    if (active && active->source == source) return active->read();
    auto roots = load_roots_cpp(store, check);
    return pack_roots_cpp(roots, {}, {}, false, check).first;
}

using EpochTuple = std::vector<std::optional<std::tuple<uint64_t, int64_t, int64_t>>>;

EpochTuple compute_epoch(const fs::path &store, const std::vector<fs::path> &watched) {
    static const std::array<const char *, 12> kSubs = {
        ".",
        "context-links",
        "phrase-lessons-v1",
        "routers",
        "public-binding",
        "offer-scope",
        "retail-context",
        "phrase-lessons-v1/bindings.bin",
        "context-links/active-expressions.bin",
        "public-binding/active.json",
        "offer-scope/active.json",
        "retail-context/active.json",
    };
    EpochTuple vals;
    vals.reserve(kSubs.size() + watched.size());
    auto push_stat = [&](const fs::path &p) {
        struct stat st {};
        if (::stat(p.c_str(), &st) == 0) {
            int64_t ctime_ns = static_cast<int64_t>(st.st_ctim.tv_sec) * 1000000000LL +
                               static_cast<int64_t>(st.st_ctim.tv_nsec);
            vals.emplace_back(std::make_tuple(static_cast<uint64_t>(st.st_ino), ctime_ns,
                                              static_cast<int64_t>(st.st_size)));
        } else {
            vals.emplace_back(std::nullopt);
        }
    };
    for (const char *sub : kSubs) push_stat(store / sub);
    for (const auto &w : watched) push_stat(w);
    return vals;
}

struct LeaseHolder {
    std::optional<GenerationInfo> info;
    int lease_fd = -1;

    ~LeaseHolder() {
        if (lease_fd >= 0) ::close(lease_fd);
    }
    LeaseHolder() = default;
    LeaseHolder(LeaseHolder &&o) noexcept : info(std::move(o.info)), lease_fd(o.lease_fd) {
        o.lease_fd = -1;
    }
    LeaseHolder(const LeaseHolder &) = delete;
    LeaseHolder &operator=(const LeaseHolder &) = delete;
};

LeaseHolder pin_generation(const fs::path &store) {
    LeaseHolder holder;
    fs::path folder = store / kGenerationDirectory;
    std::error_code ec;
    if (!fs::is_regular_file(folder / "head.json", ec)) return holder;
    FileLock rlock(folder / "writer.lock", false, false);
    json h = read_head_from_folder(folder);
    if (h["active"].is_string()) {
        std::string key = h["active"].get<std::string>();
        GenerationInfo g = load_checked_generation(folder, key);
        int fd = ::open(g.path.c_str(), O_RDONLY | O_CLOEXEC);
        if (fd < 0) throw OsSleepError(errno, "Cannot open leased arena " + g.path.string());
        while (::flock(fd, LOCK_SH) != 0) {
            if (errno == EINTR) continue;
            int e = errno;
            ::close(fd);
            throw OsSleepError(e, "Cannot lock leased arena " + g.path.string());
        }
        holder.info = std::move(g);
        holder.lease_fd = fd;
    }
    return holder;
}

} // namespace

Bytes incumbent_image_cpp(const fs::path &store, const std::string &source,
                          const json &expected_head, const CheckFn &check) {
    LeaseHolder lease = pin_generation(store);
    json cur_head = read_head_cpp(store);
    std::string active_id = lease.info ? lease.info->id : "";
    bool id_match = (lease.info.has_value() && expected_head.at("active").is_string() &&
                     expected_head.at("active").get<std::string>() == active_id) ||
                    (!lease.info.has_value() && expected_head.at("active").is_null());
    if (!id_match || cur_head != expected_head)
        throw StaleGenerationError("Generation head moved before reading the incumbent");
    Bytes image = baseline_image_locked(store, source, lease.info, check);
    if (source_identity_cpp(store, check) != source || read_head_cpp(store) != expected_head)
        throw StaleGenerationError(
            "Learned state or generation head changed while reading the incumbent");
    return image;
}

std::string publish_or_stage_cpp(const fs::path &store, const Bytes &arena,
                                 const std::string &source, const json &expected_head,
                                 const json &raw_qualification, const CheckFn &check,
                                 bool staged) {
    if (arena.empty() || !is_hex64(source))
        throw std::invalid_argument("Invalid arena or source identity");
    std::string checksum = to_hex(sha256_bytes(arena.data(), arena.size()));
    json qualification = raw_qualification;

    if (staged) {
        bool fix = qualification.is_object() && qualification.contains("fixture") &&
                   !qualification["fixture"].is_null() &&
                   (!qualification["fixture"].is_boolean() || qualification["fixture"].get<bool>()) &&
                   (!qualification["fixture"].is_string() ||
                    !qualification["fixture"].get_ref<const std::string &>().empty());
        if (!fix || !is_benchmark_path(store))
            throw std::invalid_argument(
                "Staging requires a labelled fixture inside a fresh benchmark workspace");
        qualification["selection_policy"] = kFixturePolicy;
        if (qualification.value("source", "") != source ||
            qualification.value("arena_sha256", "") != checksum)
            throw std::invalid_argument("Benchmark image and supplied snapshot identity differ");
    } else {
        check_qualification_cpp(qualification, source, checksum);
    }

    std::string report = canonical_json(qualification);
    std::string key = to_hex(sha256_sv(report));

    require_ram_headroom_cpp();
    fs::path folder = store / kGenerationDirectory;
    ensure_dir_synced(folder);
    FileLock writer_lock(folder / "writer.lock", true, true);

    json state = read_head_from_folder(folder);
    if (state != expected_head)
        throw StaleGenerationError("Generation head moved during sleep");

    ensure_dir_synced(store);
    FileLock admit_lock(store / ".admit.lock", false, true);
    if (source_identity_cpp(store, check) != source)
        throw StaleGenerationError("Canonical learned state changed during sleep");
    if (check) check();
    auto combined_check = [&]() {
        if (check) check();
        require_ram_headroom_cpp();
    };
    verify_arena_cpp(store, arena, combined_check);

    if (state["active"].is_string() && state["active"].get<std::string>() == key) {
        if (load_checked_generation(folder, key).read() != arena)
            throw std::invalid_argument("Active immutable arena failed its checksum");
        return key;
    }

    if (!staged) {
        std::optional<GenerationInfo> current;
        if (state["active"].is_string()) {
            current = load_checked_generation(folder, state["active"].get<std::string>());
        }
        Bytes before = baseline_image_locked(store, source, current, combined_check);
        if (qualification.at("baseline_arena_sha256").get<std::string>() !=
                to_hex(sha256_bytes(before.data(), before.size())) ||
            qualification.at("baseline_packed_bytes").get<size_t>() != before.size() ||
            qualification.at("candidate_packed_bytes").get<size_t>() != arena.size()) {
            throw std::invalid_argument(
                "Reported packed sizes or baseline hash differ from the actual images");
        }
    }

    ensure_dir_synced(folder / "arenas");
    ensure_dir_synced(folder / "evidence");
    fs::path artifact = folder / "arenas" / (key + ".arena");
    std::error_code ec;
    if (fs::exists(artifact, ec)) {
        Bytes existing = read_entire_file(artifact);
        if (to_hex(sha256_bytes(existing.data(), existing.size())) != checksum)
            throw std::invalid_argument("Existing immutable arena failed its checksum");
    } else {
        atomic_write_file(artifact, arena);
    }
    atomic_write_file(folder / "evidence" / (key + ".json"), report);
    require_ram_headroom_cpp();
    if (source_identity_cpp(store, check) != source)
        throw StaleGenerationError("Live bindings or dendrites changed during checkpoint");
    if (check) check();
    (void)switch_head(folder, state, json(key));
    return key;
}

json rollback_cpp(const fs::path &store, const json &expected_head) {
    fs::path folder = store / kGenerationDirectory;
    FileLock writer_lock(folder / "writer.lock", true, false);
    json state = read_head_from_folder(folder);
    if (state != expected_head || state.at("revision").get<int64_t>() == 0)
        throw StaleGenerationError("No matching generation to roll back");
    json previous = state.at("previous");
    if (previous.is_string()) {
        (void)load_checked_generation(folder, previous.get<std::string>()).read();
    }
    return switch_head(folder, state, previous);
}

json collect_cpp(const fs::path &store) {
    fs::path folder = store / kGenerationDirectory;
    json removed = json::array();
    json leased = json::array();
    std::error_code ec;
    if (!fs::exists(folder / "writer.lock", ec)) {
        return {{"removed", std::move(removed)}, {"leased", std::move(leased)}};
    }
    FileLock writer_lock(folder / "writer.lock", true, false);
    json state = read_head_from_folder(folder);
    std::set<std::string> prot;
    if (state["active"].is_string()) prot.insert(state["active"].get<std::string>());
    if (state["previous"].is_string()) prot.insert(state["previous"].get<std::string>());

    fs::path arenas_dir = folder / "arenas";
    if (fs::is_directory(arenas_dir, ec)) {
        std::vector<fs::path> files;
        for (const auto &entry : fs::directory_iterator(arenas_dir, ec)) {
            if (entry.path().extension() == ".arena") files.push_back(entry.path());
        }
        std::sort(files.begin(), files.end());
        for (const auto &arena : files) {
            std::string stem = arena.stem().string();
            if (!is_hex64(stem) || prot.count(stem)) continue;
            int fd = ::open(arena.c_str(), O_RDONLY | O_CLOEXEC);
            if (fd < 0) continue;
            if (::flock(fd, LOCK_EX | LOCK_NB) != 0) {
                if (errno == EWOULDBLOCK || errno == EAGAIN) leased.push_back(stem);
                ::close(fd);
                continue;
            }
            fs::remove(arena, ec);
            ::close(fd);
            removed.push_back(stem);
        }
        if (!removed.empty()) fsync_dir(arenas_dir);
    }

    for (const fs::path &parent : {folder, folder / "arenas", folder / "evidence"}) {
        if (!fs::is_directory(parent, ec)) continue;
        bool any = false;
        for (const auto &entry : fs::directory_iterator(parent, ec)) {
            std::string name = entry.path().filename().string();
            if (name.rfind(".writing-", 0) == 0) {
                fs::remove(entry.path(), ec);
                any = true;
            }
        }
        if (any) fsync_dir(parent);
    }
    return {{"removed", std::move(removed)}, {"leased", std::move(leased)}};
}

} // namespace anpm::sleep_detail

using namespace anpm::sleep_detail;

struct anpm_sleep_lease {
    GenerationInfo info;
    int fd = -1;
    ~anpm_sleep_lease() {
        if (fd >= 0) ::close(fd);
    }
};

struct anpm_sleep_dispatch {
    anpm_store *canonical = nullptr;
    bool owns_canonical = false;
    fs::path store_path;
    anpm_sleep_lease *lease = nullptr;
    std::optional<DirectImageCpp> direct;
    anpm_index *packed_index = nullptr;
    std::string mode = "canonical";
    std::string generation_id;
    std::string error;

    ~anpm_sleep_dispatch() {
        if (packed_index) anpm_index_destroy(packed_index);
        delete lease;
        if (owns_canonical && canonical) anpm_store_close(canonical);
    }
};

extern "C" {

const char *anpm_sleep_last_error(void) { return last_error(); }
int anpm_sleep_last_errno(void) { return last_errno(); }
void anpm_sleep_free(void *ptr) { std::free(ptr); }
const char *anpm_sleep_selection_policy(void) { return kSelectionPolicy; }

/* 1. Packed Selection */
int anpm_packed_qualified_slot(const char *base, const char *source,
                               const char *baseline_head_json,
                               const char *runtime_hash, char **path_out) {
    return wrap_c_api([&]() -> int {
        if (!base || !source || !baseline_head_json || !runtime_hash || !path_out)
            throw std::invalid_argument("Null argument");
        std::string slot = qualified_slot_cpp(base, source, json::parse(baseline_head_json),
                                              runtime_hash);
        *path_out = dup_string(slot);
        return ANPM_SLEEP_OK;
    });
}

int anpm_packed_ranked_challengers(const char *rows_json, const char *baseline_id,
                                   double limit, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!rows_json || !baseline_id || !json_out)
            throw std::invalid_argument("Null argument");
        json res = ranked_challengers_cpp(json::parse(rows_json), baseline_id, limit);
        *json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_packed_select_layout(const char *rows_json, const char *baseline_id,
                              double limit, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!rows_json || !baseline_id || !json_out)
            throw std::invalid_argument("Null argument");
        json res = select_layout_cpp(json::parse(rows_json), baseline_id, limit);
        *json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

/* 2. Foreground Priority & Scan Priority */
int anpm_sleep_priority_enter(const char *store_path, uint64_t *token_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !token_out) throw std::invalid_argument("Null argument");
        *token_out = marker_registry().enter(resolve_store_path(store_path));
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_priority_leave(const char *store_path, uint64_t token) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        marker_registry().leave(resolve_store_path(store_path), token);
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_priority_busy(const char *store_path) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        fs::path sp = resolve_store_path(store_path);
        if (inhibited_cpp(sp) || foreground_status_cpp(sp).busy) return ANPM_SLEEP_OK;
        return ANPM_SLEEP_NONE;
    });
}

int anpm_sleep_priority_wait_idle(const char *store_path, double timeout_s) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !std::isfinite(timeout_s) || timeout_s < 0.0)
            throw std::invalid_argument("Invalid store path or timeout");
        fs::path sp = resolve_store_path(store_path);
        double deadline = monotonic_sec() + timeout_s;
        while (true) {
            if (!inhibited_cpp(sp) && !foreground_status_cpp(sp).busy) return ANPM_SLEEP_OK;
            double rem = deadline - monotonic_sec();
            if (rem <= 0.0) return ANPM_SLEEP_NONE;
            std::this_thread::sleep_for(
                std::chrono::milliseconds(static_cast<int>(std::min(rem * 1000.0, 5.0)) + 1));
        }
    });
}

int anpm_sleep_trace_uses(const char *store_path, int limit, anpm_sleep_check_fn check,
                          void *ctx, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        json res = trace_uses_cpp(resolve_store_path(store_path), limit, make_check(check, ctx));
        *json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_plan_scan(const char *store_path, const char *roots_json_or_null,
                         const char *heat_json_or_null, anpm_sleep_check_fn check,
                         void *ctx, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        fs::path sp = resolve_store_path(store_path);
        auto chk = make_check(check, ctx);
        std::vector<RootRec> roots;
        if (roots_json_or_null && *roots_json_or_null) {
            for (const auto &item : json::parse(roots_json_or_null)) {
                RootRec r;
                r.contract = item.at("contract");
                r.key_hex = item.contains("key_hex") ? item["key_hex"].get<std::string>()
                                                     : contract_id_hex(r.contract);
                if (!from_hex_digest(r.key_hex, r.key))
                    throw std::invalid_argument("Invalid root key hex");
                r.changed_ns = item.value("changed_ns", int64_t{0});
                roots.push_back(std::move(r));
            }
        } else {
            roots = load_roots_cpp(sp, chk);
        }
        json heat = (heat_json_or_null && *heat_json_or_null)
                        ? json::parse(heat_json_or_null)
                        : trace_uses_cpp(sp, 1024, chk);
        json res = plan_scan_cpp(roots, sp, heat);
        *json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

/* 3. Sleep Generations & Dispatch */
int anpm_sleep_source_identity(const char *store_path, anpm_sleep_check_fn check,
                               void *ctx, char out_hex[65]) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !out_hex) throw std::invalid_argument("Null argument");
        std::string hex = source_identity_cpp(resolve_store_path(store_path), make_check(check, ctx));
        std::memcpy(out_hex, hex.c_str(), 65);
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_read_head(const char *store_path, char **head_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !head_json_out) throw std::invalid_argument("Null argument");
        *head_json_out = dup_string(read_head_cpp(resolve_store_path(store_path)).dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_incumbent_image(const char *store_path, const char *source_hex,
                               const char *expected_head_json,
                               anpm_sleep_check_fn check, void *ctx,
                               uint8_t **blob_out, size_t *len_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !source_hex || !expected_head_json || !blob_out || !len_out)
            throw std::invalid_argument("Null argument");
        Bytes img = incumbent_image_cpp(resolve_store_path(store_path), source_hex,
                                        json::parse(expected_head_json), make_check(check, ctx));
        *blob_out = dup_bytes(img.data(), img.size());
        *len_out = img.size();
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_benchmark_workspace_mark(const char *dir_path) {
    return wrap_c_api([&]() -> int {
        if (!dir_path) throw std::invalid_argument("Null argument");
        fs::path root = resolve_store_path(dir_path);
        ensure_dir_synced(root);
        atomic_write_file(root / kBenchmarkMarker, root.string());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_stage_generation(const char *store_path, const uint8_t *arena,
                                size_t arena_len, const char *source_hex,
                                const char *expected_head_json,
                                const char *qualification_json,
                                anpm_sleep_check_fn check, void *ctx,
                                char out_key[65]) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !arena || !source_hex || !expected_head_json ||
            !qualification_json || !out_key)
            throw std::invalid_argument("Null argument");
        Bytes buf(arena, arena + arena_len);
        std::string key = publish_or_stage_cpp(
            resolve_store_path(store_path), buf, source_hex, json::parse(expected_head_json),
            json::parse(qualification_json), make_check(check, ctx), true);
        std::memcpy(out_key, key.c_str(), 65);
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_publish_generation(const char *store_path, const uint8_t *arena,
                                  size_t arena_len, const char *source_hex,
                                  const char *expected_head_json,
                                  const char *qualification_json,
                                  anpm_sleep_check_fn check, void *ctx,
                                  char out_key[65]) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !arena || !source_hex || !expected_head_json ||
            !qualification_json || !out_key)
            throw std::invalid_argument("Null argument");
        Bytes buf(arena, arena + arena_len);
        std::string key = publish_or_stage_cpp(
            resolve_store_path(store_path), buf, source_hex, json::parse(expected_head_json),
            json::parse(qualification_json), make_check(check, ctx), false);
        std::memcpy(out_key, key.c_str(), 65);
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_rollback_generation(const char *store_path,
                                   const char *expected_head_json,
                                   char **new_head_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !expected_head_json || !new_head_json_out)
            throw std::invalid_argument("Null argument");
        json h = rollback_cpp(resolve_store_path(store_path), json::parse(expected_head_json));
        *new_head_json_out = dup_string(h.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_acquire_lease(const char *store_path, anpm_sleep_lease **lease_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !lease_out) throw std::invalid_argument("Null argument");
        *lease_out = nullptr;
        LeaseHolder h = pin_generation(resolve_store_path(store_path));
        if (!h.info) return ANPM_SLEEP_NONE;
        auto lease = std::make_unique<anpm_sleep_lease>();
        lease->info = std::move(*h.info);
        lease->fd = h.lease_fd;
        h.lease_fd = -1;
        *lease_out = lease.release();
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_lease_info(const anpm_sleep_lease *lease, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!lease || !json_out) throw std::invalid_argument("Null argument");
        json out = {
            {"id", lease->info.id},
            {"path", lease->info.path.string()},
            {"source", lease->info.source},
            {"checksum", lease->info.checksum},
            {"release_checkpointed", lease->info.release_checkpointed},
        };
        *json_out = dup_string(out.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_lease_read(const anpm_sleep_lease *lease, uint8_t **bytes_out,
                          size_t *len_out) {
    return wrap_c_api([&]() -> int {
        if (!lease || !bytes_out || !len_out) throw std::invalid_argument("Null argument");
        Bytes data = lease->info.read();
        *bytes_out = dup_bytes(data.data(), data.size());
        *len_out = data.size();
        return ANPM_SLEEP_OK;
    });
}

void anpm_sleep_release_lease(anpm_sleep_lease *lease) { delete lease; }

int anpm_sleep_prune_generations(const char *store_path, char **report_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !report_json_out) throw std::invalid_argument("Null argument");
        json rep = collect_cpp(resolve_store_path(store_path));
        *report_json_out = dup_string(rep.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_serving_image_for_store(anpm_store *canonical, const char *store_path,
                                       anpm_sleep_dispatch **dispatch_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !dispatch_out) throw std::invalid_argument("Null argument");
        *dispatch_out = nullptr;
        fs::path sp = resolve_store_path(store_path);
        auto disp = std::make_unique<anpm_sleep_dispatch>();
        disp->store_path = sp;
        if (canonical) {
            disp->canonical = canonical;
            disp->owns_canonical = false;
        } else {
            disp->canonical = anpm_store_open(sp.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
            if (!disp->canonical) throw_store_error("Could not open canonical store");
            disp->owns_canonical = true;
        }

        try {
            LeaseHolder h = pin_generation(sp);
            if (h.info) {
                std::vector<fs::path> watched;
                watched.push_back(h.info->path);
                std::error_code ec;
                if (fs::is_directory(sp / "routers", ec)) {
                    for (const auto &e : fs::directory_iterator(sp / "routers", ec))
                        if (e.path().extension() == ".json") watched.push_back(e.path());
                }
                for (const char *name : {"public-binding", "offer-scope", "retail-context"}) {
                    if (fs::is_directory(sp / name, ec)) {
                        for (const auto &e : fs::recursive_directory_iterator(sp / name, ec))
                            if (e.is_regular_file(ec) && e.path().extension() == ".bin")
                                watched.push_back(e.path());
                    }
                }
                std::sort(watched.begin(), watched.end());
                EpochTuple before_epoch = compute_epoch(sp, watched);
                if (source_identity_cpp(sp) == h.info->source) {
                    Bytes blob = h.info->read();
                    DirectImageCpp img(blob.data(), blob.size());
                    if (compute_epoch(sp, watched) == before_epoch) {
                        if (h.info->release_checkpointed && blob.size() >= 8) {
                            uint32_t count = read_u32le(blob.data());
                            json keys = json::array();
                            for (uint32_t i = 0; i < count && 8 + size_t(i + 1) * 40 <= blob.size(); ++i) {
                                keys.push_back(to_hex(blob.data() + 8 + size_t(i) * 40, 32));
                            }
                            int released = 0;
                            (void)anpm_store_release_checkpointed(
                                disp->canonical, keys.dump().c_str(), &released);
                        }
                        auto lease = std::make_unique<anpm_sleep_lease>();
                        lease->info = std::move(*h.info);
                        lease->fd = h.lease_fd;
                        h.lease_fd = -1;
                        disp->generation_id = lease->info.id;
                        disp->lease = lease.release();
                        disp->direct.emplace(std::move(img));
                        disp->mode = "direct";
                    }
                }
            }
        } catch (const std::exception &exc) {
            /* Graceful fallback to canonical store, exposing the reason. */
            disp->error = exc.what();
            disp->mode = "canonical";
        }

        if (disp->mode == "canonical") {
            /* Build read-only C++ packed index snapshot for fast canonical lookup metadata */
            anpm_index *idx = nullptr;
            if (anpm_store_build_packed_index(disp->canonical, &idx) == 1) {
                disp->packed_index = idx;
            }
        }
        *dispatch_out = disp.release();
        return ANPM_SLEEP_OK;
    });
}

void anpm_sleep_dispatch_close(anpm_sleep_dispatch *dispatch) { delete dispatch; }

int anpm_sleep_dispatch_info(const anpm_sleep_dispatch *dispatch, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!dispatch || !json_out) throw std::invalid_argument("Null argument");
        json out = {
            {"mode", dispatch->mode},
            {"generation_id", dispatch->generation_id.empty() ? json(nullptr) : json(dispatch->generation_id)},
            {"error", dispatch->error.empty() ? json(nullptr) : json(dispatch->error)},
            {"has_direct", dispatch->direct.has_value()},
            {"has_packed_index", dispatch->packed_index != nullptr},
        };
        if (dispatch->packed_index) {
            anpm_index_stats st = anpm_index_measure(dispatch->packed_index);
            out["packed_index_count"] = st.count;
        }
        *json_out = dup_string(out.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_dispatch_lookup(const anpm_sleep_dispatch *dispatch,
                               const char *contract_json, char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!dispatch || !contract_json || !out_json) throw std::invalid_argument("Null argument");
        json c = json::parse(contract_json);
        if (dispatch->direct) {
            auto row = dispatch->direct->lookup_execution(c);
            if (row) {
                *out_json = dup_string(row->dump());
                return ANPM_SLEEP_OK;
            }
        }
        char *res = nullptr;
        int rc = anpm_store_lookup_execution(dispatch->canonical, contract_json, &res);
        if (rc < 0) throw_store_error("Canonical lookup failed");
        if (rc == 0) return ANPM_SLEEP_NONE;
        *out_json = dup_string(take_store_string(res));
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_dispatch_lookup_id(const anpm_sleep_dispatch *dispatch,
                                  const char *hex_digest, char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!dispatch || !hex_digest || !out_json) throw std::invalid_argument("Null argument");
        Digest key{};
        if (!from_hex_digest(hex_digest, key))
            throw std::invalid_argument("Invalid contract digest");
        if (dispatch->direct) {
            auto row = dispatch->direct->lookup_execution_id(key);
            if (row) {
                *out_json = dup_string(row->dump());
                return ANPM_SLEEP_OK;
            }
        }
        char *res = nullptr;
        int rc = anpm_store_lookup_execution_id(dispatch->canonical, hex_digest, &res);
        if (rc < 0) throw_store_error("Canonical lookup by ID failed");
        if (rc == 0) return ANPM_SLEEP_NONE;
        *out_json = dup_string(take_store_string(res));
        return ANPM_SLEEP_OK;
    });
}

int anpm_sleep_dispatch_execute(const anpm_sleep_dispatch *dispatch,
                                const char *parts_json,
                                const char *links_json_or_null, char **out_json) {
    return wrap_c_api([&]() -> int {
        if (!dispatch || !parts_json || !out_json) throw std::invalid_argument("Null argument");
        json parts = json::parse(parts_json);
        if (!parts.is_array() || parts.empty())
            throw std::invalid_argument("Parts must be a non-empty array");

        std::vector<LinkRec> flat_links;
        std::map<std::string, std::vector<LinkRec>> by_target;
        if (links_json_or_null && *links_json_or_null) {
            json lj = json::parse(links_json_or_null);
            if (lj.is_array()) {
                for (const auto &item : lj) {
                    LinkRec l = link_from_json(item);
                    by_target[l.target].push_back(l);
                    flat_links.push_back(std::move(l));
                }
            } else if (lj.is_object()) {
                for (auto it = lj.begin(); it != lj.end(); ++it) {
                    for (const auto &item : it.value()) {
                        LinkRec l = link_from_json(item);
                        by_target[it.key()].push_back(l);
                        flat_links.push_back(std::move(l));
                    }
                }
            }
        } else {
            auto [inv, _] = link_inventory_cpp(dispatch->store_path);
            (void)_;
            for (const auto &l : inv) {
                if (l.role.rfind(kExprPrefix, 0) == 0) {
                    by_target[l.target].push_back(l);
                    flat_links.push_back(l);
                }
            }
        }

        bool all_in_direct = dispatch->direct.has_value();
        if (all_in_direct) {
            for (const auto &p : parts) {
                std::string cid = contract_id_hex(p.at("contract"));
                Digest k{};
                from_hex_digest(cid, k);
                anpm_direct_view v{};
                if (!dispatch->direct->lookup_view(k, v) || v.logical_count == 0) {
                    all_in_direct = false;
                    break;
                }
            }
        }

        if (all_in_direct) {
            auto res = dispatch->direct->run_direct(dispatch->store_path, parts, by_target);
            json out = {
                {"results", std::move(res.rows)},
                {"reused_plan", false},
                {"backend", "C++ direct shared helpers"},
                {"helper_descents", res.helper_descents},
            };
            *out_json = dup_string(out.dump());
            return ANPM_SLEEP_OK;
        }

        /* Ensure each part has its graph hydrated from canonical store if omitted */
        json arena_parts = json::array();
        for (const auto &p : parts) {
            json item = p;
            if (!item.contains("graph") || !item["graph"].is_object()) {
                std::string cs = canonical_json(item.at("contract"));
                char *row_c = nullptr;
                int rc = anpm_store_lookup_execution(dispatch->canonical, cs.c_str(), &row_c);
                if (rc != 1) throw std::invalid_argument("Missing executable graph in canonical store");
                json row = json::parse(take_store_string(row_c));
                item["graph"] = row.at("graph");
            }
            arena_parts.push_back(std::move(item));
        }
        /* Filter links verified against store */
        std::map<std::string, json> contracts;
        for (const auto &p : arena_parts)
            contracts[contract_id_hex(p.at("contract"))] = p.at("contract");
        std::vector<LinkRec> active_links;
        for (const auto &l : flat_links) {
            auto pit = contracts.find(l.parent);
            auto tit = contracts.find(l.target);
            if (pit != contracts.end() && tit != contracts.end() &&
                link_resolve_cpp(dispatch->store_path, pit->second, l.role, tit->second,
                                 l.input_type, l.output_type)) {
                active_links.push_back(l);
            }
        }
        json rows = run_native_arena_parts(arena_parts, active_links);
        json out = {
            {"results", std::move(rows)},
            {"reused_plan", false},
            {"backend", "C++ arena"},
        };
        *out_json = dup_string(out.dump());
        return ANPM_SLEEP_OK;
    });
}

} // extern "C"
