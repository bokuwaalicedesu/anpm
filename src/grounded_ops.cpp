#include "grounded_internal.hpp"

#include <openssl/sha.h>
#include <zlib.h>

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <numeric>
#include <set>
#include <sstream>
#include <unordered_map>

namespace anpm::grounded_detail {

namespace {
thread_local std::string g_last_error;
} // namespace

void clear_error() { g_last_error.clear(); }
void set_error(const std::string &msg) { g_last_error = msg; }
const char *last_error() { return g_last_error.c_str(); }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

/* ==================== Crypto / zlib / Filesystem ==================== */

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    SHA256(static_cast<const unsigned char *>(data), len, d.data());
    return d;
}

Digest sha256_sv(std::string_view sv) { return sha256_bytes(sv.data(), sv.size()); }

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.resize(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out[2 * i] = kHex[(data[i] >> 4) & 0x0f];
        out[2 * i + 1] = kHex[data[i] & 0x0f];
    }
    return out;
}

std::string to_hex(const Digest &d) { return to_hex(d.data(), d.size()); }

static int hex_nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

bool from_hex(std::string_view hex, Bytes &out) {
    if ((hex.size() & 1u) != 0) return false;
    out.clear();
    out.reserve(hex.size() / 2);
    for (size_t i = 0; i < hex.size(); i += 2) {
        int hi = hex_nibble(hex[i]);
        int lo = hex_nibble(hex[i + 1]);
        if (hi < 0 || lo < 0) return false;
        out.push_back(static_cast<uint8_t>((hi << 4) | lo));
    }
    return true;
}

bool is_hex64(std::string_view s) {
    if (s.size() != 64) return false;
    for (char c : s) {
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    return true;
}

uint32_t crc32_bytes(const uint8_t *data, size_t len) {
    uLong c = ::crc32(0L, Z_NULL, 0);
    size_t off = 0;
    while (off < len) {
        uInt chunk = static_cast<uInt>(std::min<size_t>(len - off, 1u << 28));
        c = ::crc32(c, data + off, chunk);
        off += chunk;
    }
    return static_cast<uint32_t>(c);
}

Bytes zlib_compress_default(const uint8_t *data, size_t len) {
    uLongf bound = ::compressBound(static_cast<uLong>(len));
    Bytes out(bound);
    int rc = ::compress2(out.data(), &bound, data, static_cast<uLong>(len), Z_DEFAULT_COMPRESSION);
    if (rc != Z_OK) throw std::runtime_error("zlib compression failed");
    out.resize(bound);
    return out;
}

Bytes zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_bytes) {
    z_stream zs{};
    if (::inflateInit(&zs) != Z_OK) throw std::runtime_error("zlib inflateInit failed");
    struct Guard {
        z_stream *p;
        ~Guard() { ::inflateEnd(p); }
    } g{&zs};
    zs.next_in = const_cast<Bytef *>(data);
    zs.avail_in = static_cast<uInt>(len);
    Bytes out;
    uint8_t buf[16384];
    int rc = Z_OK;
    while (rc == Z_OK) {
        zs.next_out = buf;
        zs.avail_out = sizeof(buf);
        rc = ::inflate(&zs, Z_NO_FLUSH);
        if (rc != Z_OK && rc != Z_STREAM_END) {
            throw GuardError("Damaged zlib stream");
        }
        size_t produced = sizeof(buf) - zs.avail_out;
        if (out.size() + produced > max_bytes) {
            throw GuardError("Decompressed payload exceeds size limit");
        }
        out.insert(out.end(), buf, buf + produced);
    }
    if (rc != Z_STREAM_END || zs.avail_in != 0) {
        throw GuardError("Incomplete or trailing zlib stream");
    }
    return out;
}

Bytes read_file_bounded(const std::filesystem::path &p, size_t max_bytes) {
    int fd = ::open(p.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) throw GuardError("Cannot open file: " + p.string());
    struct FdGuard {
        int f;
        ~FdGuard() {
            if (f >= 0) ::close(f);
        }
    } fg{fd};
    struct stat st {};
    if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
        throw GuardError("Not a regular file: " + p.string());
    }
    if (st.st_size < 0 || static_cast<size_t>(st.st_size) > max_bytes) {
        throw GuardError("File exceeds bounded size limit: " + p.string());
    }
    Bytes out;
    out.resize(static_cast<size_t>(st.st_size));
    size_t got = 0;
    while (got < out.size()) {
        ssize_t n = ::read(fd, out.data() + got, out.size() - got);
        if (n < 0) {
            if (errno == EINTR) continue;
            throw GuardError("Read error on file: " + p.string());
        }
        if (n == 0) break;
        got += static_cast<size_t>(n);
    }
    uint8_t extra = 0;
    ssize_t more = ::read(fd, &extra, 1);
    if (more > 0 || got != out.size()) {
        throw GuardError("File changed size while reading: " + p.string());
    }
    return out;
}

void fsync_dir_cpp(const std::filesystem::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return;
    ::fsync(fd);
    ::close(fd);
}

void ensure_dir_synced(const std::filesystem::path &dir) {
    if (std::filesystem::is_directory(dir)) return;
    std::vector<std::filesystem::path> missing;
    std::filesystem::path cur = dir;
    while (!cur.empty() && !std::filesystem::exists(cur)) {
        missing.push_back(cur);
        auto parent = cur.parent_path();
        if (parent == cur) break;
        cur = parent;
    }
    std::filesystem::create_directories(dir);
    for (auto it = missing.rbegin(); it != missing.rend(); ++it) {
        if (!it->parent_path().empty()) fsync_dir_cpp(it->parent_path());
    }
    fsync_dir_cpp(dir);
}

void atomic_packed_write(const std::filesystem::path &path, const Bytes &data,
                         const char *conflict_msg) {
    if (std::filesystem::exists(path)) {
        Bytes existing = read_file_bounded(path, std::max<size_t>(data.size() + 1, 16u << 20));
        if (existing != data) throw GuardError(conflict_msg);
        return;
    }
    ensure_dir_synced(path.parent_path());
    std::string tmpl = (path.parent_path() / ".anpm_tmp_XXXXXX").string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) throw GuardError("Failed to create temporary file in " + path.parent_path().string());
    std::filesystem::path tmp_path(buf.data());
    try {
        size_t written = 0;
        while (written < data.size()) {
            ssize_t n = ::write(fd, data.data() + written, data.size() - written);
            if (n < 0) {
                if (errno == EINTR) continue;
                throw GuardError("Write failed for " + path.string());
            }
            written += static_cast<size_t>(n);
        }
        if (::fsync(fd) != 0) throw GuardError("fsync failed for " + path.string());
        ::close(fd);
        fd = -1;
        if (::link(tmp_path.c_str(), path.c_str()) != 0) {
            if (errno == EEXIST) {
                Bytes existing =
                    read_file_bounded(path, std::max<size_t>(data.size() + 1, 16u << 20));
                if (existing != data) throw GuardError(conflict_msg);
            } else {
                throw GuardError("link failed for " + path.string());
            }
        }
        fsync_dir_cpp(path.parent_path());
        ::unlink(tmp_path.c_str());
    } catch (...) {
        if (fd >= 0) ::close(fd);
        ::unlink(tmp_path.c_str());
        throw;
    }
}

/* ==================== Store Wrappers ==================== */

StoreHandle::StoreHandle(const std::filesystem::path &dir, uint64_t budget) : path(dir) {
    ptr = anpm_store_open(dir.c_str(), budget, "always", 1, nullptr, nullptr);
    if (!ptr) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "Failed to open ANPM store");
    }
}

StoreHandle::~StoreHandle() {
    if (ptr) anpm_store_close(ptr);
}

StoreHandle::StoreHandle(StoreHandle &&other) noexcept
    : ptr(other.ptr), path(std::move(other.path)) {
    other.ptr = nullptr;
}

StoreHandle &StoreHandle::operator=(StoreHandle &&other) noexcept {
    if (this != &other) {
        if (ptr) anpm_store_close(ptr);
        ptr = other.ptr;
        path = std::move(other.path);
        other.ptr = nullptr;
    }
    return *this;
}

std::string canonical_json_cpp(const json &j) {
    std::string raw = j.dump();
    char *out = nullptr;
    int rc = anpm_canonical_json(raw.c_str(), &out);
    if (rc != 1 || !out) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_canonical_json failed");
    }
    std::string res(out);
    anpm_store_free(out);
    return res;
}

std::string contract_id_cpp(const json &contract) {
    std::string raw = contract.dump();
    char hex[65] = {};
    int rc = anpm_contract_id(raw.c_str(), hex);
    if (rc != 1) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_contract_id failed");
    }
    return std::string(hex, 64);
}

std::optional<json> store_lookup_execution_cpp(anpm_store *store, const json &contract) {
    std::string raw = contract.dump();
    char *out = nullptr;
    int rc = anpm_store_lookup_execution(store, raw.c_str(), &out);
    if (rc == 0) return std::nullopt;
    if (rc != 1 || !out) {
        const char *err = anpm_store_last_error();
        throw GuardError(err && *err ? err : "anpm_store_lookup_execution failed");
    }
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

std::optional<json> store_lookup_id_cpp(anpm_store *store, const std::string &hex_id,
                                        bool include_evidence) {
    char *out = nullptr;
    int rc = anpm_store_lookup_id(store, hex_id.c_str(), include_evidence ? 1 : 0, &out);
    if (rc == 0) return std::nullopt;
    if (rc != 1 || !out) {
        const char *err = anpm_store_last_error();
        throw GuardError(err && *err ? err : "anpm_store_lookup_id failed");
    }
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

json store_records_cpp(anpm_store *store, bool include_evidence) {
    char *out = nullptr;
    int rc = anpm_store_records(store, include_evidence ? 1 : 0, &out);
    if (rc != 1 || !out) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_records failed");
    }
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

json store_admit_cpp(anpm_store *store, const json &contract, const json &program,
                     const json &evidence, const json *graph) {
    std::string c_str = contract.dump();
    std::string p_str = program.dump();
    std::string e_str = evidence.dump();
    std::string g_str = graph ? graph->dump() : "";
    char *out = nullptr;
    int rc = anpm_store_admit(store, c_str.c_str(), p_str.c_str(), e_str.c_str(),
                              graph ? g_str.c_str() : nullptr, &out);
    if (rc != 1) {
        if (out) anpm_store_free(out);
        const char *err = anpm_store_last_error();
        throw GuardError(err && *err ? err : "anpm_store_admit failed");
    }
    json res = out ? json::parse(out) : json::object();
    if (out) anpm_store_free(out);
    return res;
}

/* ==================== Exact 128-bit Arithmetic ==================== */

std::string u128_to_string(unsigned __int128 v) {
    if (v == 0) return "0";
    std::string s;
    while (v > 0) {
        s.push_back(static_cast<char>('0' + static_cast<int>(v % 10)));
        v /= 10;
    }
    std::reverse(s.begin(), s.end());
    return s;
}

std::string i128_to_string(__int128 v) {
    if (v < 0) {
        unsigned __int128 mag = static_cast<unsigned __int128>(-(v + 1)) + 1;
        return "-" + u128_to_string(mag);
    }
    return u128_to_string(static_cast<unsigned __int128>(v));
}

__int128 i128_abs(__int128 v) { return v < 0 ? -v : v; }

__int128 i128_gcd(__int128 a, __int128 b) {
    unsigned __int128 ua =
        a < 0 ? (static_cast<unsigned __int128>(-(a + 1)) + 1) : static_cast<unsigned __int128>(a);
    unsigned __int128 ub =
        b < 0 ? (static_cast<unsigned __int128>(-(b + 1)) + 1) : static_cast<unsigned __int128>(b);
    while (ub != 0) {
        unsigned __int128 r = ua % ub;
        ua = ub;
        ub = r;
    }
    return static_cast<__int128>(ua);
}

static __int128 pow10_i128(int n) {
    __int128 r = 1;
    for (int i = 0; i < n; ++i) r *= 10;
    return r;
}

ExactRat::ExactRat(__int128 n, __int128 d) {
    if (d == 0) throw GuardError("Division by zero");
    if (d < 0) {
        n = -n;
        d = -d;
    }
    if (n == 0) {
        num = 0;
        den = 1;
    } else {
        __int128 g = i128_gcd(n, d);
        num = n / g;
        den = d / g;
    }
}

static __int128 parse_uint_digits(std::string_view s) {
    if (s.empty() || s.size() > 30) throw GuardError("Invalid numeric literal");
    __int128 val = 0;
    for (char c : s) {
        if (!is_ascii_digit(c)) throw GuardError("Invalid digit in numeric literal");
        val = val * 10 + (c - '0');
    }
    return val;
}

ExactRat ExactRat::parse(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (s.empty()) throw GuardError("Empty rational literal");
    auto slash = s.find('/');
    if (slash != std::string::npos) {
        if (s.find('/', slash + 1) != std::string::npos)
            throw GuardError("Invalid rational literal");
        ExactRat a = ExactRat::parse(std::string_view(s).substr(0, slash));
        ExactRat b = ExactRat::parse(std::string_view(s).substr(slash + 1));
        return a / b;
    }
    return ExactDec::parse(s).to_rat();
}

ExactRat ExactRat::operator+(const ExactRat &o) const {
    __int128 g = i128_gcd(den, o.den);
    __int128 n = num * (o.den / g) + o.num * (den / g);
    __int128 d = (den / g) * o.den;
    return ExactRat(n, d);
}

ExactRat ExactRat::operator-(const ExactRat &o) const { return *this + (-o); }

ExactRat ExactRat::operator*(const ExactRat &o) const {
    __int128 g1 = i128_gcd(num, o.den);
    __int128 g2 = i128_gcd(o.num, den);
    return ExactRat((num / g1) * (o.num / g2), (den / g2) * (o.den / g1));
}

ExactRat ExactRat::operator/(const ExactRat &o) const {
    if (o.num == 0) throw GuardError("Division by zero");
    return *this * ExactRat(o.den, o.num);
}

std::string ExactRat::frac_string() const {
    if (den == 1) return i128_to_string(num);
    return i128_to_string(num) + "/" + i128_to_string(den);
}

std::string ExactRat::display_string() const {
    __int128 d = den;
    int c2 = 0, c5 = 0;
    while (d % 2 == 0) {
        d /= 2;
        ++c2;
    }
    while (d % 5 == 0) {
        d /= 5;
        ++c5;
    }
    if (d != 1) return frac_string();
    int places = std::max(c2, c5);
    std::string sign = (num < 0) ? "-" : "";
    unsigned __int128 scaled = static_cast<unsigned __int128>(i128_abs(num));
    for (int i = 0; i < places; ++i) scaled *= 10;
    scaled /= static_cast<unsigned __int128>(den);
    std::string digits = u128_to_string(scaled);
    if (places == 0) return sign + digits;
    if (digits.size() <= static_cast<size_t>(places)) {
        digits.insert(digits.begin(), static_cast<size_t>(places) + 1 - digits.size(), '0');
    }
    size_t split = digits.size() - static_cast<size_t>(places);
    return sign + digits.substr(0, split) + "." + digits.substr(split);
}

ExactDec ExactDec::parse(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (s.empty()) throw GuardError("Empty decimal literal");
    bool neg = false;
    size_t pos = 0;
    if (s[pos] == '+') {
        ++pos;
    } else if (s[pos] == '-') {
        neg = true;
        ++pos;
    }
    if (pos >= s.size()) throw GuardError("Invalid decimal literal");
    std::string_view body = std::string_view(s).substr(pos);
    auto dot = body.find('.');
    std::string digits;
    int scale = 0;
    if (dot == std::string_view::npos) {
        digits = std::string(body);
    } else {
        if (body.find('.', dot + 1) != std::string_view::npos)
            throw GuardError("Invalid decimal literal");
        std::string_view int_part = body.substr(0, dot);
        std::string_view frac_part = body.substr(dot + 1);
        if (int_part.empty() && frac_part.empty()) throw GuardError("Invalid decimal literal");
        digits = std::string(int_part) + std::string(frac_part);
        scale = static_cast<int>(frac_part.size());
    }
    __int128 mag = parse_uint_digits(digits);
    return ExactDec(neg ? -mag : mag, scale);
}

ExactRat ExactDec::to_rat() const { return ExactRat(coeff, pow10_i128(scale)); }

ExactDec ExactDec::add(const ExactDec &o) const {
    int s = std::max(scale, o.scale);
    __int128 a = coeff * pow10_i128(s - scale);
    __int128 b = o.coeff * pow10_i128(s - o.scale);
    return ExactDec(a + b, s);
}

ExactDec ExactDec::sub(const ExactDec &o) const {
    int s = std::max(scale, o.scale);
    __int128 a = coeff * pow10_i128(s - scale);
    __int128 b = o.coeff * pow10_i128(s - o.scale);
    return ExactDec(a - b, s);
}

ExactDec ExactDec::mul_int(int64_t k) const { return ExactDec(coeff * static_cast<__int128>(k), scale); }

ExactDec ExactDec::mul_nine_div_five() const {
    __int128 num = coeff * 9;
    if (num % 5 == 0) {
        return ExactDec(num / 5, scale);
    }
    return ExactDec(num * 2, scale + 1);
}

std::string ExactDec::to_string() const {
    std::string sign = (coeff < 0) ? "-" : "";
    std::string digits = u128_to_string(static_cast<unsigned __int128>(i128_abs(coeff)));
    if (scale == 0) return sign + digits;
    if (digits.size() <= static_cast<size_t>(scale)) {
        digits.insert(digits.begin(), static_cast<size_t>(scale) + 1 - digits.size(), '0');
    }
    size_t split = digits.size() - static_cast<size_t>(scale);
    return sign + digits.substr(0, split) + "." + digits.substr(split);
}

std::string ExactDec::to_fixed_2() const {
    __int128 c = coeff;
    int s = scale;
    if (s < 2) {
        c *= pow10_i128(2 - s);
        s = 2;
    } else if (s > 2) {
        /* Round half to even to 2 decimal places */
        __int128 div = pow10_i128(s - 2);
        __int128 q = c / div;
        __int128 r = i128_abs(c % div);
        if (r * 2 > div || (r * 2 == div && (i128_abs(q) % 2 == 1))) {
            q += (c < 0) ? -1 : 1;
        }
        c = q;
        s = 2;
    }
    return ExactDec(c, s).to_string();
}

/* ==================== String / UTF-8 Utilities ==================== */

bool is_ascii_space(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f';
}
bool is_ascii_digit(char c) { return c >= '0' && c <= '9'; }
bool is_ascii_alpha(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
bool is_ascii_alnum(char c) { return is_ascii_alpha(c) || is_ascii_digit(c); }
bool is_ascii_hex(char c) {
    return is_ascii_digit(c) || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}
char ascii_tolower_char(char c) {
    return (c >= 'A' && c <= 'Z') ? static_cast<char>(c - 'A' + 'a') : c;
}

std::string ascii_lower(std::string_view s) {
    std::string out(s);
    for (char &c : out) c = ascii_tolower_char(c);
    return out;
}

std::string ascii_upper(std::string_view s) {
    std::string out(s);
    for (char &c : out) {
        if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
    }
    return out;
}

std::string trim_ws(std::string_view s) {
    size_t a = 0;
    while (a < s.size() && is_ascii_space(s[a])) ++a;
    size_t b = s.size();
    while (b > a && is_ascii_space(s[b - 1])) --b;
    return std::string(s.substr(a, b - a));
}

std::string rtrim_ws(std::string_view s) {
    size_t b = s.size();
    while (b > 0 && is_ascii_space(s[b - 1])) --b;
    return std::string(s.substr(0, b));
}

std::string collapse_ws(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    bool in_ws = false;
    for (char c : s) {
        if (is_ascii_space(c)) {
            if (!out.empty()) in_ws = true;
        } else {
            if (in_ws) {
                out.push_back(' ');
                in_ws = false;
            }
            out.push_back(c);
        }
    }
    return out;
}

std::string strip_chars(std::string_view s, std::string_view chars) {
    size_t a = 0;
    while (a < s.size() && chars.find(s[a]) != std::string_view::npos) ++a;
    size_t b = s.size();
    while (b > a && chars.find(s[b - 1]) != std::string_view::npos) --b;
    return std::string(s.substr(a, b - a));
}

std::string rstrip_chars(std::string_view s, std::string_view chars) {
    size_t b = s.size();
    while (b > 0 && chars.find(s[b - 1]) != std::string_view::npos) --b;
    return std::string(s.substr(0, b));
}

std::string replace_all(std::string_view s, std::string_view from, std::string_view to) {
    if (from.empty()) return std::string(s);
    std::string out;
    out.reserve(s.size());
    size_t pos = 0;
    while (pos < s.size()) {
        size_t found = s.find(from, pos);
        if (found == std::string_view::npos) {
            out.append(s.substr(pos));
            break;
        }
        out.append(s.substr(pos, found - pos));
        out.append(to);
        pos = found + from.size();
    }
    return out;
}

std::vector<std::string> split_ws(std::string_view s) {
    std::vector<std::string> out;
    size_t i = 0;
    while (i < s.size()) {
        while (i < s.size() && is_ascii_space(s[i])) ++i;
        if (i >= s.size()) break;
        size_t j = i;
        while (j < s.size() && !is_ascii_space(s[j])) ++j;
        out.emplace_back(s.substr(i, j - i));
        i = j;
    }
    return out;
}

std::string html_escape(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    for (char c : s) {
        switch (c) {
            case '&': out += "&amp;"; break;
            case '<': out += "&lt;"; break;
            case '>': out += "&gt;"; break;
            case '"': out += "&quot;"; break;
            case '\'': out += "&#x27;"; break;
            default: out.push_back(c); break;
        }
    }
    return out;
}

std::string normalized_teacher(std::string_view txt) {
    std::string s = replace_all(txt, "**", "");
    s = replace_all(s, "\xe2\x80\x99", "'"); /* ’ -> ' */
    return ascii_lower(collapse_ws(s));
}

static bool is_word_char(char c) {
    return is_ascii_alnum(c) || c == '_' || (static_cast<unsigned char>(c) >= 0x80);
}

bool contains_word_ci(std::string_view haystack, std::string_view word) {
    std::string h = ascii_lower(haystack);
    std::string w = ascii_lower(word);
    if (w.empty()) return false;
    size_t pos = 0;
    while ((pos = h.find(w, pos)) != std::string::npos) {
        bool left_ok = (pos == 0 || !is_word_char(h[pos - 1]));
        size_t end = pos + w.size();
        bool right_ok = (end == h.size() || !is_word_char(h[end]));
        if (left_ok && right_ok) return true;
        pos += 1;
    }
    return false;
}

/* Matches Python moc_grounded.number(text, n, unit) with exact lookbehind/lookahead:
 *   (?<![\d.])([+-]?\d+(?:\.\d+)?)(?!\d)\s*<unit>
 * unit_mode: "" | "F" | "C" | "MHz"
 */
bool has_number_with_unit(std::string_view text, const ExactRat &value,
                          std::string_view unit_mode) {
    std::string lower = ascii_lower(text);
    const size_t n = lower.size();
    for (size_t i = 0; i < n; ++i) {
        char c = lower[i];
        size_t start = i;
        if (c == '+' || c == '-') {
            if (i + 1 >= n || !is_ascii_digit(lower[i + 1])) continue;
            if (i > 0 && (is_ascii_digit(lower[i - 1]) || lower[i - 1] == '.')) continue;
            ++i;
        } else if (is_ascii_digit(c)) {
            if (i > 0 && (is_ascii_digit(lower[i - 1]) || lower[i - 1] == '.')) continue;
        } else {
            continue;
        }
        size_t j = i;
        while (j < n && is_ascii_digit(lower[j])) ++j;
        if (j < n && lower[j] == '.' && j + 1 < n && is_ascii_digit(lower[j + 1])) {
            ++j;
            while (j < n && is_ascii_digit(lower[j])) ++j;
        }
        /* Lookahead (?!\d) is satisfied because we consumed all digits */
        std::string_view num_sv(lower.data() + start, j - start);
        size_t k = j;
        while (k < n && is_ascii_space(lower[k])) ++k;
        bool unit_ok = false;
        if (unit_mode.empty()) {
            unit_ok = true;
        } else if (unit_mode == "F" || unit_mode == "C") {
            /* (?:°\s*)?(?:f\b|fahrenheit) or (?:°\s*)?(?:c\b|celsius) */
            if (k + 1 < n && static_cast<unsigned char>(lower[k]) == 0xc2 &&
                static_cast<unsigned char>(lower[k + 1]) == 0xb0) {
                k += 2;
                while (k < n && is_ascii_space(lower[k])) ++k;
            }
            std::string_view rest(lower.data() + k, n - k);
            std::string_view full_name = (unit_mode == "F") ? "fahrenheit" : "celsius";
            char letter = (unit_mode == "F") ? 'f' : 'c';
            if (rest.rfind(full_name, 0) == 0) {
                unit_ok = true;
            } else if (!rest.empty() && rest[0] == letter &&
                       (rest.size() == 1 || !is_word_char(rest[1]))) {
                unit_ok = true;
            }
        } else if (unit_mode == "MHz") {
            std::string_view rest(lower.data() + k, n - k);
            if (rest.rfind("mhz", 0) == 0 && (rest.size() == 3 || !is_word_char(rest[3]))) {
                unit_ok = true;
            }
        }
        if (unit_ok) {
            try {
                if (ExactDec::parse(num_sv).to_rat() == value) return true;
            } catch (...) {
            }
        }
        i = start;
    }
    return false;
}

std::string utf8_prefix_chars(std::string_view s, size_t max_chars) {
    size_t count = 0;
    size_t i = 0;
    while (i < s.size() && count < max_chars) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        size_t step = 1;
        if ((c & 0xe0u) == 0xc0u) step = 2;
        else if ((c & 0xf0u) == 0xe0u) step = 3;
        else if ((c & 0xf8u) == 0xf0u) step = 4;
        if (i + step > s.size()) break;
        i += step;
        ++count;
    }
    return std::string(s.substr(0, i));
}

/* ==================== Civil Dates & TZif Timezone Parser ==================== */

static int64_t days_from_civil(int64_t y, unsigned m, unsigned d) {
    y -= (m <= 2) ? 1 : 0;
    const int64_t era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + static_cast<int64_t>(doe) - 719468;
}

static CivilDate civil_from_days(int64_t z) {
    z += 719468;
    const int64_t era = (z >= 0 ? z : z - 146096) / 146097;
    const unsigned doe = static_cast<unsigned>(z - era * 146097);
    const unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    const int64_t y = static_cast<int64_t>(yoe) + era * 400;
    const unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    const unsigned mp = (5 * doy + 2) / 153;
    const unsigned d = doy - (153 * mp + 2) / 5 + 1;
    const unsigned m = mp + (mp < 10 ? 3 : -9);
    return CivilDate{y + (m <= 2 ? 1 : 0), static_cast<int>(m), static_cast<int>(d)};
}

static bool is_leap_year(int64_t y) {
    return (y % 4 == 0 && y % 100 != 0) || (y % 400 == 0);
}

static int days_in_month(int64_t y, int m) {
    static constexpr int kDim[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (m < 1 || m > 12) return 0;
    return (m == 2 && is_leap_year(y)) ? 29 : kDim[m - 1];
}

std::string CivilDate::iso() const {
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%04lld-%02d-%02d", static_cast<long long>(year), month, day);
    return std::string(buf);
}

CivilDate civil_add_days(CivilDate d, int64_t delta) {
    return civil_from_days(days_from_civil(d.year, static_cast<unsigned>(d.month),
                                           static_cast<unsigned>(d.day)) +
                           delta);
}

std::string civil_weekday_name(CivilDate d) {
    static constexpr const char *kDays[7] = {
        "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"};
    int64_t days = days_from_civil(d.year, static_cast<unsigned>(d.month),
                                   static_cast<unsigned>(d.day));
    int w = static_cast<int>(((days + 4) % 7 + 7) % 7);
    return kDays[w];
}

static int parse_fixed_digits(std::string_view s, size_t pos, size_t len) {
    if (pos + len > s.size()) throw GuardError("Invalid ISO-8601 timestamp");
    int v = 0;
    for (size_t i = 0; i < len; ++i) {
        if (!is_ascii_digit(s[pos + i])) throw GuardError("Invalid ISO-8601 timestamp");
        v = v * 10 + (s[pos + i] - '0');
    }
    return v;
}

int64_t parse_iso_instant_tz(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (s.size() < 11) throw GuardError("A timezone-aware reference instant is required");
    if (s[4] != '-' || s[7] != '-') throw GuardError("Invalid ISO-8601 timestamp");
    int64_t year = parse_fixed_digits(s, 0, 4);
    int month = parse_fixed_digits(s, 5, 2);
    int day = parse_fixed_digits(s, 8, 2);
    if (month < 1 || month > 12 || day < 1 || day > days_in_month(year, month)) {
        throw GuardError("Invalid calendar date in ISO-8601 timestamp");
    }
    size_t pos = 10;
    if (pos >= s.size() || (s[pos] != 'T' && s[pos] != 't' && s[pos] != ' ')) {
        throw GuardError("A timezone-aware reference instant is required");
    }
    ++pos;
    int hour = parse_fixed_digits(s, pos, 2);
    pos += 2;
    if (pos >= s.size() || s[pos] != ':') throw GuardError("Invalid ISO-8601 time");
    ++pos;
    int minute = parse_fixed_digits(s, pos, 2);
    pos += 2;
    int second = 0;
    if (pos < s.size() && s[pos] == ':') {
        ++pos;
        second = parse_fixed_digits(s, pos, 2);
        pos += 2;
        if (pos < s.size() && (s[pos] == '.' || s[pos] == ',')) {
            ++pos;
            size_t fstart = pos;
            while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            if (pos == fstart) throw GuardError("Invalid fractional seconds in ISO-8601 timestamp");
        }
    }
    if (hour > 23 || minute > 59 || second > 59) throw GuardError("Invalid time in ISO-8601");
    if (pos >= s.size()) throw GuardError("A timezone-aware reference instant is required");
    int64_t tz_offset = 0;
    if (s[pos] == 'Z' || s[pos] == 'z') {
        ++pos;
        if (pos != s.size()) throw GuardError("Trailing characters in ISO-8601 timestamp");
    } else if (s[pos] == '+' || s[pos] == '-') {
        int sign = (s[pos] == '+') ? 1 : -1;
        ++pos;
        int oh = parse_fixed_digits(s, pos, 2);
        pos += 2;
        int om = 0;
        int os = 0;
        if (pos < s.size()) {
            if (s[pos] == ':') ++pos;
            om = parse_fixed_digits(s, pos, 2);
            pos += 2;
            if (pos < s.size()) {
                if (s[pos] == ':') ++pos;
                os = parse_fixed_digits(s, pos, 2);
                pos += 2;
            }
        }
        if (pos != s.size() || oh > 23 || om > 59 || os > 59) {
            throw GuardError("Invalid timezone offset in ISO-8601 timestamp");
        }
        tz_offset = static_cast<int64_t>(sign) * (oh * 3600 + om * 60 + os);
    } else {
        throw GuardError("A timezone-aware reference instant is required");
    }
    int64_t days = days_from_civil(year, static_cast<unsigned>(month), static_cast<unsigned>(day));
    int64_t sec = days * 86400LL + hour * 3600LL + minute * 60LL + second;
    return sec - tz_offset;
}

static uint32_t read_be32(const uint8_t *p) {
    return (static_cast<uint32_t>(p[0]) << 24) | (static_cast<uint32_t>(p[1]) << 16) |
           (static_cast<uint32_t>(p[2]) << 8) | static_cast<uint32_t>(p[3]);
}

static int64_t read_be64s(const uint8_t *p) {
    uint64_t hi = read_be32(p);
    uint64_t lo = read_be32(p + 4);
    return static_cast<int64_t>((hi << 32) | lo);
}

static int64_t parse_posix_offset(std::string_view s, size_t &pos) {
    /* POSIX TZ offset has inverted sign: e.g. PST8 means UTC-8, KST-9 means UTC+9 */
    int sign = 1;
    if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
        sign = (s[pos] == '-') ? -1 : 1;
        ++pos;
    }
    auto read_num = [&]() -> int {
        int v = 0;
        while (pos < s.size() && is_ascii_digit(s[pos])) {
            v = v * 10 + (s[pos] - '0');
            ++pos;
        }
        return v;
    };
    int h = read_num();
    int m = 0, sec = 0;
    if (pos < s.size() && s[pos] == ':') {
        ++pos;
        m = read_num();
        if (pos < s.size() && s[pos] == ':') {
            ++pos;
            sec = read_num();
        }
    }
    return -static_cast<int64_t>(sign) * (h * 3600 + m * 60 + sec);
}

static void skip_posix_abbr(std::string_view s, size_t &pos) {
    if (pos < s.size() && s[pos] == '<') {
        ++pos;
        while (pos < s.size() && s[pos] != '>') ++pos;
        if (pos < s.size()) ++pos;
    } else {
        while (pos < s.size() && is_ascii_alpha(s[pos])) ++pos;
    }
}

static int64_t posix_rule_day(int64_t year, std::string_view rule, int64_t &time_sec) {
    time_sec = 7200;
    auto slash = rule.find('/');
    std::string_view dspec = (slash == std::string_view::npos) ? rule : rule.substr(0, slash);
    if (slash != std::string_view::npos) {
        size_t tp = 0;
        time_sec = -parse_posix_offset(rule.substr(slash + 1), tp);
    }
    if (!dspec.empty() && dspec[0] == 'M') {
        /* Mm.w.d */
        size_t p1 = dspec.find('.', 1);
        size_t p2 = (p1 == std::string_view::npos) ? std::string_view::npos : dspec.find('.', p1 + 1);
        if (p1 != std::string_view::npos && p2 != std::string_view::npos) {
            int month = std::stoi(std::string(dspec.substr(1, p1 - 1)));
            int week = std::stoi(std::string(dspec.substr(p1 + 1, p2 - p1 - 1)));
            int dow = std::stoi(std::string(dspec.substr(p2 + 1)));
            int dim = days_in_month(year, month);
            int64_t first_days = days_from_civil(year, static_cast<unsigned>(month), 1);
            int first_dow = static_cast<int>(((first_days + 4) % 7 + 7) % 7);
            int day = 1 + ((dow - first_dow + 7) % 7) + (week - 1) * 7;
            while (day > dim) day -= 7;
            return days_from_civil(year, static_cast<unsigned>(month), static_cast<unsigned>(day));
        }
    }
    return days_from_civil(year, 1, 1);
}

static std::optional<int64_t> eval_posix_tz_offset(std::string_view tz, int64_t epoch_sec) {
    std::string s = trim_ws(tz);
    if (s.empty()) return std::nullopt;
    size_t pos = 0;
    skip_posix_abbr(s, pos);
    if (pos >= s.size()) return std::nullopt;
    int64_t std_off = parse_posix_offset(s, pos);
    if (pos >= s.size()) return std_off;
    skip_posix_abbr(s, pos);
    int64_t dst_off = std_off + 3600;
    if (pos < s.size() && s[pos] != ',') {
        dst_off = parse_posix_offset(s, pos);
    }
    if (pos >= s.size() || s[pos] != ',') return std_off;
    ++pos;
    auto comma = s.find(',', pos);
    if (comma == std::string::npos) return std_off;
    std::string_view start_rule = std::string_view(s).substr(pos, comma - pos);
    std::string_view end_rule = std::string_view(s).substr(comma + 1);
    CivilDate approx = civil_from_days((epoch_sec >= 0 ? epoch_sec : epoch_sec - 86399) / 86400);
    int64_t st_time = 7200, en_time = 7200;
    int64_t st_day = posix_rule_day(approx.year, start_rule, st_time);
    int64_t en_day = posix_rule_day(approx.year, end_rule, en_time);
    int64_t st_utc = st_day * 86400LL + st_time - std_off;
    int64_t en_utc = en_day * 86400LL + en_time - dst_off;
    bool in_dst = (st_utc < en_utc) ? (epoch_sec >= st_utc && epoch_sec < en_utc)
                                    : (epoch_sec >= st_utc || epoch_sec < en_utc);
    return in_dst ? dst_off : std_off;
}

static int64_t tzif_utc_offset(std::string_view iana_zone, int64_t epoch_sec) {
    if (iana_zone == "UTC" || iana_zone == "Etc/UTC" || iana_zone == "GMT") return 0;
    if (iana_zone.empty() || iana_zone[0] == '/' || iana_zone.find("..") != std::string_view::npos) {
        throw GuardError("Invalid IANA timezone: " + std::string(iana_zone));
    }
    for (char c : iana_zone) {
        if (!(is_ascii_alnum(c) || c == '/' || c == '_' || c == '-' || c == '+' || c == '.')) {
            throw GuardError("Invalid IANA timezone: " + std::string(iana_zone));
        }
    }
    std::filesystem::path tz_path = std::filesystem::path("/usr/share/zoneinfo") / std::string(iana_zone);
    Bytes data = read_file_bounded(tz_path, 1u << 20);
    if (data.size() < 44 || std::memcmp(data.data(), "TZif", 4) != 0) {
        throw GuardError("Invalid TZif file for " + std::string(iana_zone));
    }
    char version = static_cast<char>(data[4]);
    auto parse_block = [&](size_t offset, bool is_64, size_t &next_off,
                           std::vector<int64_t> &trans, std::vector<uint8_t> &types,
                           std::vector<int32_t> &utoffs) {
        if (offset + 44 > data.size() || std::memcmp(data.data() + offset, "TZif", 4) != 0) {
            throw GuardError("Truncated TZif block");
        }
        uint32_t isutcnt = read_be32(data.data() + offset + 20);
        uint32_t isstdcnt = read_be32(data.data() + offset + 24);
        uint32_t leapcnt = read_be32(data.data() + offset + 28);
        uint32_t timecnt = read_be32(data.data() + offset + 32);
        uint32_t typecnt = read_be32(data.data() + offset + 36);
        uint32_t charcnt = read_be32(data.data() + offset + 40);
        size_t tsz = is_64 ? 8 : 4;
        size_t lsz = is_64 ? 12 : 8;
        size_t cur = offset + 44;
        size_t need = static_cast<size_t>(timecnt) * (tsz + 1) +
                      static_cast<size_t>(typecnt) * 6 + charcnt +
                      static_cast<size_t>(leapcnt) * lsz + isstdcnt + isutcnt;
        if (cur + need > data.size() || typecnt == 0) throw GuardError("Corrupt TZif block");
        trans.clear();
        trans.reserve(timecnt);
        for (uint32_t i = 0; i < timecnt; ++i) {
            if (is_64) trans.push_back(read_be64s(data.data() + cur + i * 8));
            else trans.push_back(static_cast<int32_t>(read_be32(data.data() + cur + i * 4)));
        }
        cur += static_cast<size_t>(timecnt) * tsz;
        types.assign(data.data() + cur, data.data() + cur + timecnt);
        cur += timecnt;
        utoffs.clear();
        utoffs.reserve(typecnt);
        for (uint32_t i = 0; i < typecnt; ++i) {
            utoffs.push_back(static_cast<int32_t>(read_be32(data.data() + cur + i * 6)));
        }
        cur += static_cast<size_t>(typecnt) * 6 + charcnt + static_cast<size_t>(leapcnt) * lsz +
               isstdcnt + isutcnt;
        next_off = cur;
    };

    std::vector<int64_t> trans;
    std::vector<uint8_t> types;
    std::vector<int32_t> utoffs;
    size_t next_off = 0;
    parse_block(0, false, next_off, trans, types, utoffs);
    std::string footer;
    if (version >= '2' && next_off < data.size()) {
        size_t end_v2 = 0;
        parse_block(next_off, true, end_v2, trans, types, utoffs);
        if (end_v2 + 2 <= data.size() && data[end_v2] == '\n') {
            size_t fend = end_v2 + 1;
            while (fend < data.size() && data[fend] != '\n') ++fend;
            footer.assign(reinterpret_cast<const char *>(data.data() + end_v2 + 1),
                          fend - (end_v2 + 1));
        }
    }
    if (trans.empty() || epoch_sec < trans.front()) {
        if (!footer.empty() && trans.empty()) {
            if (auto fo = eval_posix_tz_offset(footer, epoch_sec)) return *fo;
        }
        return utoffs[0];
    }
    if (epoch_sec >= trans.back() && !footer.empty()) {
        if (auto fo = eval_posix_tz_offset(footer, epoch_sec)) return *fo;
    }
    auto it = std::upper_bound(trans.begin(), trans.end(), epoch_sec);
    size_t idx = static_cast<size_t>(std::distance(trans.begin(), it)) - 1;
    uint8_t tid = types[idx];
    if (tid >= utoffs.size()) throw GuardError("Corrupt TZif type index");
    return utoffs[tid];
}

CivilDate iana_local_date(int64_t epoch_sec, std::string_view iana_zone) {
    int64_t local_sec = epoch_sec + tzif_utc_offset(iana_zone, epoch_sec);
    int64_t local_days = (local_sec >= 0) ? (local_sec / 86400LL)
                                          : ((local_sec - 86399LL) / 86400LL);
    return civil_from_days(local_days);
}

/* ==================== 38 Grounded DAG Operations Catalogue ==================== */

const std::vector<GroundedOpSig> &all_grounded_ops() {
    static const std::vector<GroundedOpSig> ops = {
        /* Core 30 GROUND_OPS (moc_grounded_ops.py) */
        {"bag_count", {}, "Count", true},
        {"retail_quote", {}, "Quote", true},
        {"unit_price", {"Quote"}, "Price", true},
        {"multiply_price", {"Price", "Count"}, "Subtotal", true},
        {"quote_receipt", {"Quote", "Count", "Subtotal"}, "Receipt", true},
        {"source_png", {}, "Image", true},
        {"read_ocr", {"Image"}, "OCR lines", true},
        {"oven_readout", {"OCR lines"}, "Display pair", true},
        {"equivalent_scales", {"Display pair"}, "Oven report", true},
        {"source_celsius", {}, "Celsius", true},
        {"scale_nine_fifths", {"Celsius"}, "Fahrenheit difference", true},
        {"plus_32", {"Fahrenheit difference"}, "Fahrenheit", true},
        {"worked_conversion", {"Celsius", "Fahrenheit"}, "Conversion", true},
        {"sketch_tabs", {"OCR lines"}, "Tab specification", true},
        {"render_tabs", {"Tab specification"}, "Tabbed page", true},
        {"reference_instant", {}, "Instant", true},
        {"request_zone", {}, "Zone", true},
        {"local_date", {"Instant", "Zone"}, "Local date", true},
        {"add_one_day", {"Local date"}, "Requested date", true},
        {"weekday", {"Requested date"}, "Weekday", true},
        {"svg_ticket", {"Zone", "Weekday"}, "Ticket", true},
        {"tuner_readouts", {"OCR lines"}, "Tuner pair", true},
        {"first_operand", {"Tuner pair"}, "Frequency", true},
        {"second_operand", {"Tuner pair"}, "Frequency", true},
        {"subtract_mhz", {"Frequency", "Frequency"}, "Difference", true},
        {"render_logger", {"Tuner pair", "Difference"}, "Radio script", true},
        {"source_fahrenheit", {}, "Fahrenheit", true},
        {"minus_32", {"Fahrenheit"}, "Fahrenheit difference", true},
        {"scale_five_ninths", {"Fahrenheit difference"}, "Celsius", true},
        {"worked_reverse_conversion", {"Fahrenheit", "Celsius"}, "Reverse conversion", true},
        /* 5 FACTOR_SIGNATURES (moc_linear_factor.py) */
        {"linear_coefficient", {}, "Integer", false},
        {"constant_term", {}, "Integer", false},
        {"integer_gcd", {"Integer", "Integer"}, "Integer", false},
        {"exact_quotient", {"Integer", "Integer"}, "Integer", false},
        {"factor_form", {"Integer", "Integer", "Integer"}, "Factor tuple", false},
        /* 3 CHOICE_SIGNATURES (moc_repeated_choices.py) */
        {"choices_per_position", {}, "Count", false},
        {"ordered_position_count", {}, "Count", false},
        {"integer_power", {"Count", "Count"}, "Count", false},
    };
    return ops;
}

const GroundedOpSig *find_grounded_op(std::string_view name, bool core_only) {
    for (const auto &op : all_grounded_ops()) {
        if (core_only && !op.in_core_30) continue;
        if (name == op.name) return &op;
    }
    return nullptr;
}

/* ==================== Temperature Grammar & Verifier (moc_temperature.py) ==================== */

static bool parse_temp_number(std::string_view s, size_t &pos, std::string &out) {
    /* [+-]?[0-9]{1,6}(?:\.[0-9]{1,6})? */
    size_t start = pos;
    if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) ++pos;
    size_t d0 = pos;
    while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
    size_t int_len = pos - d0;
    if (int_len < 1 || int_len > 6) {
        pos = start;
        return false;
    }
    if (pos < s.size() && s[pos] == '.') {
        size_t dot_pos = pos;
        ++pos;
        size_t f0 = pos;
        while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
        size_t frac_len = pos - f0;
        if (frac_len < 1 || frac_len > 6) {
            pos = dot_pos;
        }
    }
    out = std::string(s.substr(start, pos - start));
    return true;
}

static bool match_ci_prefix(std::string_view s, size_t &pos, std::string_view lit) {
    if (pos + lit.size() > s.size()) return false;
    for (size_t i = 0; i < lit.size(); ++i) {
        if (ascii_tolower_char(s[pos + i]) != ascii_tolower_char(lit[i])) return false;
    }
    pos += lit.size();
    return true;
}

static void skip_spaces(std::string_view s, size_t &pos) {
    while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
}

static bool parse_temp_unit(std::string_view s, size_t &pos, std::string &unit_out) {
    /* (?:degrees?\s+|°\s*)?(?:celsius|fahrenheit|[cf]) */
    size_t saved = pos;
    if (match_ci_prefix(s, pos, "degrees")) {
        size_t sp = pos;
        skip_spaces(s, pos);
        if (pos == sp) pos = saved;
    } else if (match_ci_prefix(s, pos, "degree")) {
        size_t sp = pos;
        skip_spaces(s, pos);
        if (pos == sp) pos = saved;
    } else if (pos + 1 < s.size() && static_cast<unsigned char>(s[pos]) == 0xc2 &&
               static_cast<unsigned char>(s[pos + 1]) == 0xb0) {
        pos += 2;
        skip_spaces(s, pos);
    }
    if (match_ci_prefix(s, pos, "celsius")) {
        unit_out = "C";
        return true;
    }
    if (match_ci_prefix(s, pos, "fahrenheit")) {
        unit_out = "F";
        return true;
    }
    if (pos < s.size() && (s[pos] == 'c' || s[pos] == 'C')) {
        ++pos;
        unit_out = "C";
        return true;
    }
    if (pos < s.size() && (s[pos] == 'f' || s[pos] == 'F')) {
        ++pos;
        unit_out = "F";
        return true;
    }
    pos = saved;
    return false;
}

static bool parse_temp_work_and_end(std::string_view s, size_t pos, bool &worked) {
    /* (?P<work>(?:\s*,?\s+and\s+|[.?!]\s+)(?:explain (?:how you converted it|the conversion)|show (?:your|the) (?:work|calculation)))?[.?!]?$ */
    worked = false;
    auto end_ok = [&](size_t p) {
        if (p == s.size()) return true;
        if (p + 1 == s.size() && (s[p] == '.' || s[p] == '?' || s[p] == '!')) return true;
        return false;
    };
    if (end_ok(pos)) return true;

    size_t cur = pos;
    bool sep_ok = false;
    if (cur < s.size() && (s[cur] == '.' || s[cur] == '?' || s[cur] == '!')) {
        ++cur;
        size_t sp = cur;
        skip_spaces(s, cur);
        if (cur > sp) sep_ok = true;
    } else {
        size_t p0 = cur;
        skip_spaces(s, cur);
        bool had_comma = false;
        if (cur < s.size() && s[cur] == ',') {
            had_comma = true;
            ++cur;
        }
        size_t sp1 = cur;
        skip_spaces(s, cur);
        bool space_ok = had_comma ? (cur > sp1) : (cur > p0);
        if (space_ok && match_ci_prefix(s, cur, "and")) {
            size_t sp2 = cur;
            skip_spaces(s, cur);
            if (cur > sp2) sep_ok = true;
        }
    }
    if (!sep_ok) return false;
    static constexpr const char *kWorkPhrases[] = {
        "explain how you converted it",
        "explain the conversion",
        "show your work",
        "show your calculation",
        "show the work",
        "show the calculation",
    };
    for (const char *phrase : kWorkPhrases) {
        size_t p = cur;
        if (match_ci_prefix(s, p, phrase) && end_ok(p)) {
            worked = true;
            return true;
        }
    }
    return false;
}

std::optional<json> temperature_bind_cpp(std::string_view prompt) {
    std::string text = collapse_ws(prompt);
    if (text.empty()) return std::nullopt;

    auto finish = [&](const std::string &num, const std::string &src, const std::string &dst,
                      bool worked) -> std::optional<json> {
        if (src == dst) return std::nullopt;
        return json{{"number", num},
                    {"source_unit", src},
                    {"target_unit", dst},
                    {"presentation", worked ? "worked" : "value"}};
    };

    /* Pattern 1: (?:the (?:dial|thermometer) reads|the temperature is)\s+<SOURCE>[.]\s+(?:give|tell me) the <TARGET> equivalent<WORK>[.?!]? */
    {
        size_t pos = 0;
        bool ok = match_ci_prefix(text, pos, "the dial reads") ||
                  match_ci_prefix(text, pos, "the thermometer reads") ||
                  match_ci_prefix(text, pos, "the temperature is");
        if (ok && pos < text.size() && is_ascii_space(text[pos])) {
            skip_spaces(text, pos);
            std::string num, src, dst;
            if (parse_temp_number(text, pos, num)) {
                skip_spaces(text, pos);
                if (parse_temp_unit(text, pos, src) && pos < text.size() && text[pos] == '.') {
                    ++pos;
                    size_t sp = pos;
                    skip_spaces(text, pos);
                    if (pos > sp && (match_ci_prefix(text, pos, "give the ") ||
                                     match_ci_prefix(text, pos, "tell me the "))) {
                        if (parse_temp_unit(text, pos, dst) &&
                            match_ci_prefix(text, pos, " equivalent")) {
                            bool worked = false;
                            if (parse_temp_work_and_end(text, pos, worked)) {
                                return finish(num, src, dst, worked);
                            }
                        }
                    }
                }
            }
        }
    }

    /* Pattern 2: (?:please\s+)?convert\s+<SOURCE>\s+(?:to|into)\s+<TARGET><WORK>[.?!]? */
    {
        size_t pos = 0;
        if (match_ci_prefix(text, pos, "please")) {
            size_t sp = pos;
            skip_spaces(text, pos);
            if (pos == sp) pos = 0;
        }
        if (match_ci_prefix(text, pos, "convert") && pos < text.size() && is_ascii_space(text[pos])) {
            skip_spaces(text, pos);
            std::string num, src, dst;
            if (parse_temp_number(text, pos, num)) {
                skip_spaces(text, pos);
                if (parse_temp_unit(text, pos, src) && pos < text.size() &&
                    is_ascii_space(text[pos])) {
                    skip_spaces(text, pos);
                    if ((match_ci_prefix(text, pos, "into") || match_ci_prefix(text, pos, "to")) &&
                        pos < text.size() && is_ascii_space(text[pos])) {
                        skip_spaces(text, pos);
                        if (parse_temp_unit(text, pos, dst)) {
                            bool worked = false;
                            if (parse_temp_work_and_end(text, pos, worked)) {
                                return finish(num, src, dst, worked);
                            }
                        }
                    }
                }
            }
        }
    }

    /* Pattern 3: what is\s+<SOURCE>\s+in\s+<TARGET><WORK>[.?!]? */
    {
        size_t pos = 0;
        if (match_ci_prefix(text, pos, "what is") && pos < text.size() &&
            is_ascii_space(text[pos])) {
            skip_spaces(text, pos);
            std::string num, src, dst;
            if (parse_temp_number(text, pos, num)) {
                skip_spaces(text, pos);
                if (parse_temp_unit(text, pos, src) && pos < text.size() &&
                    is_ascii_space(text[pos])) {
                    skip_spaces(text, pos);
                    if (match_ci_prefix(text, pos, "in") && pos < text.size() &&
                        is_ascii_space(text[pos])) {
                        skip_spaces(text, pos);
                        if (parse_temp_unit(text, pos, dst)) {
                            bool worked = false;
                            if (parse_temp_work_and_end(text, pos, worked)) {
                                return finish(num, src, dst, worked);
                            }
                        }
                    }
                }
            }
        }
    }
    return std::nullopt;
}

ExactRat temperature_oracle_cpp(std::string_view source_unit, const ExactRat &x) {
    if (source_unit == "C") {
        return ExactRat(32) + x * ExactRat(180, 100);
    }
    return (x - ExactRat(32)) * ExactRat(100, 180);
}

/* Exact port of moc_temperature.arithmetic */
namespace {
struct ArithParser {
    std::string_view s;
    size_t pos = 0;
    int nodes = 0;

    void skip() {
        while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
    }

    void bump(int n = 1) {
        nodes += n;
        if (nodes > 45) throw GuardError("Teacher expression exceeds the proof grammar");
    }

    ExactRat parse_expr() {
        ExactRat v = parse_term();
        while (true) {
            skip();
            if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
                char op = s[pos++];
                bump(2); /* BinOp + op */
                ExactRat rhs = parse_term();
                v = (op == '+') ? (v + rhs) : (v - rhs);
            } else {
                break;
            }
        }
        return v;
    }

    ExactRat parse_term() {
        ExactRat v = parse_unary();
        while (true) {
            skip();
            if (pos < s.size() && (s[pos] == '*' || s[pos] == '/')) {
                char op = s[pos++];
                bump(2);
                ExactRat rhs = parse_unary();
                v = (op == '*') ? (v * rhs) : (v / rhs);
            } else {
                break;
            }
        }
        return v;
    }

    ExactRat parse_unary() {
        skip();
        if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
            char op = s[pos++];
            bump(2);
            ExactRat v = parse_unary();
            return (op == '-') ? -v : v;
        }
        return parse_primary();
    }

    ExactRat parse_primary() {
        skip();
        if (pos >= s.size()) throw GuardError("Invalid arithmetic in teacher explanation");
        if (s[pos] == '(') {
            ++pos;
            ExactRat v = parse_expr();
            skip();
            if (pos >= s.size() || s[pos] != ')')
                throw GuardError("Invalid arithmetic in teacher explanation");
            ++pos;
            return v;
        }
        if (is_ascii_digit(s[pos]) || s[pos] == '.') {
            size_t start = pos;
            while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            if (pos < s.size() && s[pos] == '.') {
                ++pos;
                while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            }
            bump(1);
            return ExactDec::parse(s.substr(start, pos - start)).to_rat();
        }
        throw GuardError("Unsupported teacher arithmetic");
    }
};

ExactRat eval_teacher_arith(std::string_view raw) {
    if (raw.size() > 110) throw GuardError("Unrecognized expression in teacher explanation");
    for (char c : raw) {
        if (!(c == 'C' || c == 'F' || is_ascii_digit(c) || c == '+' || c == '-' || c == '*' ||
              c == '/' || c == '.' || c == '(' || c == ')' || is_ascii_space(c))) {
            throw GuardError("Unrecognized expression in teacher explanation");
        }
    }
    std::string trimmed = trim_ws(raw);
    if (trimmed.empty()) throw GuardError("Invalid arithmetic in teacher explanation");
    ArithParser p{trimmed, 0, 1};
    ExactRat v = p.parse_expr();
    p.skip();
    if (p.pos != trimmed.size()) throw GuardError("Invalid arithmetic in teacher explanation");
    return v;
}

bool match_temp_term_at(std::string_view s, size_t &pos, std::string &num_out, char &unit_out) {
    size_t saved = pos;
    std::string num;
    if (!parse_temp_number(s, pos, num)) {
        pos = saved;
        return false;
    }
    if (pos < s.size() && s[pos] == '/') {
        ++pos;
        size_t d0 = pos;
        while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
        if (pos == d0) {
            pos = saved;
            return false;
        }
        num += "/" + std::string(s.substr(d0, pos - d0));
    }
    skip_spaces(s, pos);
    if (pos + 1 < s.size() && static_cast<unsigned char>(s[pos]) == 0xc2 &&
        static_cast<unsigned char>(s[pos + 1]) == 0xb0) {
        pos += 2;
        skip_spaces(s, pos);
    }
    if (pos < s.size() && (s[pos] == 'C' || s[pos] == 'F')) {
        unit_out = s[pos++];
        num_out = std::move(num);
        return true;
    }
    pos = saved;
    return false;
}
} // namespace

static std::string replace_word_ci(std::string_view input, std::string_view word,
                                   std::string_view repl) {
    std::string low = ascii_lower(input);
    std::string w = ascii_lower(word);
    std::string out;
    out.reserve(input.size());
    size_t pos = 0;
    while (pos < input.size()) {
        size_t found = low.find(w, pos);
        if (found == std::string::npos) {
            out.append(input.substr(pos));
            break;
        }
        bool left_ok = (found == 0 || !is_word_char(low[found - 1]));
        size_t end = found + w.size();
        bool right_ok = (end == low.size() || !is_word_char(low[end]));
        if (left_ok && right_ok) {
            out.append(input.substr(pos, found - pos));
            out.append(repl);
            pos = end;
        } else {
            out.append(input.substr(pos, found - pos + 1));
            pos = found + 1;
        }
    }
    return out;
}

void temperature_check_teacher_cpp(std::string_view answer, const json &bindings,
                                   const ExactRat &expected) {
    std::string src = bindings.at("source_unit").get<std::string>();
    std::string dst = bindings.at("target_unit").get<std::string>();
    std::string num_str = bindings.at("number").get<std::string>();
    std::string pres = bindings.at("presentation").get<std::string>();
    ExactRat x = ExactRat::parse(num_str);

    std::string text = replace_all(answer, "**", "");
    text = replace_all(text, "\xc3\x97", "*");     /* × */
    text = replace_all(text, "\xc3\xb7", "/");     /* ÷ */
    text = replace_all(text, "\xe2\x88\x92", "-"); /* − */
    text = replace_word_ci(text, "celsius", "C");
    text = replace_word_ci(text, "fahrenheit", "F");

    /* Split on [;\n]+ or (?<!\.)\.(?=\s|$) */
    std::vector<std::string> parts;
    std::string cur;
    for (size_t i = 0; i < text.size(); ++i) {
        char c = text[i];
        if (c == ';' || c == '\n') {
            parts.push_back(cur);
            cur.clear();
        } else if (c == '.' && (i == 0 || text[i - 1] != '.') &&
                   (i + 1 == text.size() || is_ascii_space(text[i + 1]))) {
            parts.push_back(cur);
            cur.clear();
        } else {
            cur.push_back(c);
        }
    }
    parts.push_back(cur);

    bool target_seen = false;
    bool method_seen = false;
    const std::vector<std::string> methods =
        (src == "C")
            ? std::vector<std::string>{"C*9/5+32", "C*1.8+32", "9/5*C+32", "1.8*C+32"}
            : std::vector<std::string>{"(F-32)*5/9", "(F-32)/1.8"};

    for (std::string part : parts) {
        part = trim_ws(part);
        /* Strip leading conversion: / formula: / then\s+ */
        {
            size_t p = 0;
            if (match_ci_prefix(part, p, "conversion:") || match_ci_prefix(part, p, "formula:")) {
                part = trim_ws(std::string_view(part).substr(p));
            } else if (match_ci_prefix(part, p, "then") && p < part.size() &&
                       is_ascii_space(part[p])) {
                part = trim_ws(std::string_view(part).substr(p));
            }
        }
        if (part.empty()) continue;

        /* Check pair or solo term */
        {
            size_t p = 0;
            std::string n1, n2;
            char u1 = 0, u2 = 0;
            if (match_temp_term_at(part, p, n1, u1)) {
                if (p == part.size()) {
                    ExactRat want = (std::string(1, u1) == src) ? x : expected;
                    if (ExactRat::parse(n1) != want)
                        throw GuardError("Conflicting temperature in teacher answer");
                    if (std::string(1, u1) == dst) target_seen = true;
                    continue;
                }
                size_t p2 = p;
                skip_spaces(part, p2);
                if (p2 < part.size() && part[p2] == '=') {
                    ++p2;
                    skip_spaces(part, p2);
                    if (match_temp_term_at(part, p2, n2, u2) && p2 == part.size()) {
                        for (auto [ns, uc] :
                             std::array<std::pair<std::string, char>, 2>{{{n1, u1}, {n2, u2}}}) {
                            ExactRat want = (std::string(1, uc) == src) ? x : expected;
                            if (ExactRat::parse(ns) != want)
                                throw GuardError("Conflicting temperature in teacher answer");
                            if (std::string(1, uc) == dst) target_seen = true;
                        }
                        continue;
                    }
                }
            }
        }

        /* Split on '=' */
        std::vector<std::string> exprs;
        size_t start = 0;
        while (true) {
            size_t eq = part.find('=', start);
            if (eq == std::string::npos) {
                exprs.push_back(trim_ws(std::string_view(part).substr(start)));
                break;
            }
            exprs.push_back(trim_ws(std::string_view(part).substr(start, eq - start)));
            start = eq + 1;
        }
        if (exprs.size() < 2 ||
            std::any_of(exprs.begin(), exprs.end(), [](const std::string &e) { return e.empty(); })) {
            throw GuardError("Teacher explanation falls outside the equation verifier");
        }
        auto compact_ws = [](std::string_view sv) {
            std::string r;
            for (char c : sv)
                if (!is_ascii_space(c)) r.push_back(c);
            return r;
        };
        std::string compact =
            replace_all(compact_ws(exprs[1]), "(" + src + "*9/5)", src + "*9/5");
        if (exprs.size() == 2 && exprs[0] == dst &&
            std::find(methods.begin(), methods.end(), compact) != methods.end()) {
            method_seen = true;
            continue;
        }
        std::vector<ExactRat> results;
        for (const auto &e : exprs) results.push_back(eval_teacher_arith(e));
        for (size_t k = 1; k < results.size(); ++k) {
            if (results[k] != results[0])
                throw GuardError("Incorrect arithmetic in teacher explanation");
        }
        std::string decoded = compact_ws(exprs[0]);
        for (const auto &form : methods) {
            if (decoded == replace_all(form, src, num_str) && results[0] == expected) {
                method_seen = true;
            }
        }
    }
    if (!target_seen || (pres == "worked" && !method_seen)) {
        throw GuardError(
            "A verified target-unit result and any requested conversion method are required");
    }
}

/* ==================== Linear Factor (moc_linear_factor.py) ==================== */

static std::string clean_factor_text(std::string_view text) {
    std::string s(text);
    s = replace_all(s, "\\left", "");
    s = replace_all(s, "\\right", "");
    s = replace_all(s, "\\cdot", "*");
    s = replace_all(s, "\\,", " ");
    s = replace_all(s, "\xe2\x88\x92", "-"); /* − */
    s = replace_all(s, "\xc3\x97", "*");     /* × */
    s = replace_all(s, "$", "");
    return trim_ws(s);
}

static bool parse_polynomial(std::string_view s, size_t &pos, int64_t &a_out, std::string &x_out,
                             int64_t &b_out) {
    /* (?P<a>[+-]?(?:[1-9][0-9]{0,8})?)\s*\*?\s*(?P<x>[A-Za-z])\s*(?P<sign>[+-])\s*(?P<b>[1-9][0-9]{0,8}) */
    size_t saved = pos;
    int a_sign = 1;
    if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
        a_sign = (s[pos] == '-') ? -1 : 1;
        ++pos;
    }
    int64_t a_mag = 1;
    if (pos < s.size() && s[pos] >= '1' && s[pos] <= '9') {
        size_t d0 = pos;
        while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
        if (pos - d0 > 9) {
            pos = saved;
            return false;
        }
        a_mag = std::stoll(std::string(s.substr(d0, pos - d0)));
    }
    skip_spaces(s, pos);
    if (pos < s.size() && s[pos] == '*') {
        ++pos;
        skip_spaces(s, pos);
    }
    if (pos >= s.size() || !is_ascii_alpha(s[pos])) {
        pos = saved;
        return false;
    }
    std::string x(1, s[pos++]);
    skip_spaces(s, pos);
    if (pos >= s.size() || (s[pos] != '+' && s[pos] != '-')) {
        pos = saved;
        return false;
    }
    int b_sign = (s[pos++] == '+') ? 1 : -1;
    skip_spaces(s, pos);
    if (pos >= s.size() || !(s[pos] >= '1' && s[pos] <= '9')) {
        pos = saved;
        return false;
    }
    size_t b0 = pos;
    while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
    if (pos - b0 > 9) {
        pos = saved;
        return false;
    }
    int64_t b_mag = std::stoll(std::string(s.substr(b0, pos - b0)));
    a_out = a_sign * a_mag;
    x_out = x;
    b_out = b_sign * b_mag;
    return true;
}

std::optional<json> linear_factor_bind_cpp(std::string_view prompt) {
    if (prompt.size() > 320) return std::nullopt;
    std::string s = clean_factor_text(prompt);
    size_t pos = 0;
    /* PREFIX:
     * (?:factor(?:i[sz]e)?(?:\s+completely)?(?:\s+(?:the\s+)?(?:following\s+)?(?:expression|binomial|polynomial))?
     *  |(?:take|factor)\s+out\s+the\s+greatest\s+common\s+factor\s+(?:of|from))\s*:?\s*
     */
    bool matched_prefix = false;
    {
        size_t p = 0;
        if (match_ci_prefix(s, p, "take") || match_ci_prefix(s, p, "factor")) {
            size_t sp = p;
            skip_spaces(s, p);
            if (p > sp && match_ci_prefix(s, p, "out")) {
                auto req_word = [&](std::string_view w) {
                    size_t s0 = p;
                    skip_spaces(s, p);
                    return p > s0 && match_ci_prefix(s, p, w);
                };
                if (req_word("the") && req_word("greatest") && req_word("common") &&
                    req_word("factor")) {
                    size_t s0 = p;
                    skip_spaces(s, p);
                    if (p > s0 && (match_ci_prefix(s, p, "of") || match_ci_prefix(s, p, "from"))) {
                        pos = p;
                        matched_prefix = true;
                    }
                }
            }
        }
    }
    if (!matched_prefix) {
        size_t p = 0;
        if (match_ci_prefix(s, p, "factorise") || match_ci_prefix(s, p, "factorize") ||
            match_ci_prefix(s, p, "factor")) {
            size_t p_after_verb = p;
            auto try_word = [&](std::string_view w) {
                size_t saved = p;
                size_t sp = p;
                skip_spaces(s, p);
                if (p > sp && match_ci_prefix(s, p, w) &&
                    (p == s.size() || !is_ascii_alpha(s[p]))) {
                    return true;
                }
                p = saved;
                return false;
            };
            try_word("completely");
            size_t before_noun = p;
            try_word("the");
            try_word("following");
            if (!try_word("expression") && !try_word("binomial") && !try_word("polynomial")) {
                p = before_noun;
            }
            if (p >= p_after_verb) {
                pos = p;
                matched_prefix = true;
            }
        }
    }
    if (!matched_prefix) return std::nullopt;
    size_t sp0 = pos;
    skip_spaces(s, pos);
    bool has_colon = false;
    if (pos < s.size() && s[pos] == ':') {
        has_colon = true;
        ++pos;
        skip_spaces(s, pos);
    }
    if (!has_colon && pos == sp0) return std::nullopt;
    int64_t a = 0, b = 0;
    std::string x;
    if (!parse_polynomial(s, pos, a, x, b)) return std::nullopt;
    skip_spaces(s, pos);
    if (pos < s.size() && (s[pos] == '.' || s[pos] == '?')) ++pos;
    if (pos != s.size()) return std::nullopt;
    return json{{"domain", "basic_math"},
                {"operation", "factor_integer_linear_binomial"},
                {"prompt", std::string(prompt)},
                {"a", a},
                {"x", x},
                {"b", b},
                {"linear_coefficient", a},
                {"constant_term", b},
                {"symbol", x}};
}

json linear_factor_program_cpp(std::string_view divisor, std::string_view ordering) {
    if (divisor != "gcd(a,b)" || ordering != "(g,a/g,b/g)") {
        throw GuardError(
            "The divisor or quotient ordering cannot produce a primitive equivalent binomial.");
    }
    return json{{"schema", GROUNDED_SCHEMA},
                {"nodes",
                 json::array({{{"op", "linear_coefficient"}, {"inputs", json::array()}},
                              {{"op", "constant_term"}, {"inputs", json::array()}},
                              {{"op", "integer_gcd"}, {"inputs", json::array({0, 1})}},
                              {{"op", "exact_quotient"}, {"inputs", json::array({0, 2})}},
                              {{"op", "exact_quotient"}, {"inputs", json::array({1, 2})}},
                              {{"op", "factor_form"}, {"inputs", json::array({2, 3, 4})}}})},
                {"output", 5}};
}

std::string linear_factor_render_cpp(int64_t /*a*/, const std::string &x, int64_t /*b*/,
                                     int64_t g, int64_t left, int64_t right) {
    std::string term = (left == -1 ? "-" : (left == 1 ? "" : std::to_string(left))) + x;
    std::string inner = term + (right > 0 ? " + " : " - ") + std::to_string(std::llabs(right));
    return (g == 1) ? inner : (std::to_string(g) + "(" + inner + ")");
}

/* ==================== Repeated Choices (moc_repeated_choices.py) ==================== */

json repeated_choices_graph_cpp() {
    return json{{"schema", GROUNDED_SCHEMA},
                {"nodes",
                 json::array({{{"op", "choices_per_position"}, {"inputs", json::array()}},
                              {{"op", "ordered_position_count"}, {"inputs", json::array()}},
                              {{"op", "integer_power"}, {"inputs", json::array({0, 1})}}})},
                {"output", 2}};
}

static int parse_choice_word_num(std::string_view w) {
    static constexpr const char *kWords[13] = {"zero",  "one",   "two",    "three", "four",
                                               "five",  "six",   "seven",  "eight", "nine",
                                               "ten",   "eleven","twelve"};
    if (!w.empty() && w.size() <= 2 && std::all_of(w.begin(), w.end(), is_ascii_digit)) {
        return std::stoi(std::string(w));
    }
    for (int i = 0; i < 13; ++i) {
        if (w == kWords[i]) return i;
    }
    return -1;
}

std::optional<json> repeated_choices_bind_cpp(std::string_view prompt) {
    if (prompt.size() > 600) return std::nullopt;
    std::string text = ascii_lower(collapse_ws(prompt));
    /* Strip optional "in (the|a) game (of|called) <name>, " */
    if (text.rfind("in the game ", 0) == 0 || text.rfind("in a game ", 0) == 0) {
        size_t comma = text.find(',');
        if (comma != std::string::npos && comma < 60) {
            text = trim_ws(std::string_view(text).substr(comma + 1));
        }
    }
    /* Split into clauses on [.!?;,] and ' and ' before rule starters */
    std::vector<std::string> pieces;
    {
        std::string cur;
        for (size_t i = 0; i < text.size(); ++i) {
            char c = text[i];
            if (c == '.' || c == '!' || c == '?' || c == ';' || c == ',') {
                std::string t = trim_ws(cur);
                if (!t.empty()) pieces.push_back(t);
                cur.clear();
            } else {
                cur.push_back(c);
            }
        }
        std::string t = trim_ws(cur);
        if (!t.empty()) pieces.push_back(t);
    }
    if (pieces.size() < 2) return std::nullopt;
    std::string target = pieces.back();
    if (target.rfind("how many ", 0) != 0) return std::nullopt;

    static const std::set<std::string> kSymbols = {
        "color",     "colors",     "colour",    "colours",   "symbol",   "symbols",
        "letter",    "letters",    "digit",     "digits",    "choice",   "choices",
        "option",    "options",    "character", "characters"};
    static const std::set<std::string> kPlaces = {"position", "positions", "slot",
                                                  "slots",    "place",     "places"};
    static const std::set<std::string> kChoiceAdj = {"different", "distinct", "available",
                                                     "possible"};
    static const std::set<std::string> kPlaceAdj = {"ordered", "labeled", "labelled", "numbered"};

    std::vector<int> choices_list, slots_list;
    bool repeat = false, filled = false;

    /* Split any clause containing " and " before fill/repeat phrases */
    std::vector<std::string> clauses;
    for (size_t pi = 0; pi + 1 < pieces.size(); ++pi) {
        std::string c = pieces[pi];
        size_t pos = 0;
        while (true) {
            size_t idx = c.find(" and ", pos);
            if (idx == std::string::npos) {
                clauses.push_back(trim_ws(c.substr(pos)));
                break;
            }
            std::string_view rest = std::string_view(c).substr(idx + 5);
            if (rest.rfind("no ", 0) == 0 || rest.rfind("all ", 0) == 0 ||
                rest.rfind("each ", 0) == 0 || rest.rfind("every ", 0) == 0 ||
                rest.find(" may ") != std::string_view::npos ||
                rest.find(" can ") != std::string_view::npos) {
                clauses.push_back(trim_ws(c.substr(pos, idx - pos)));
                pos = idx + 5;
            } else {
                pos = idx + 5;
                if (pos >= c.size()) break;
                /* keep scanning from next ' and ' */
                size_t nxt = c.find(" and ", pos);
                if (nxt == std::string::npos) {
                    clauses.push_back(trim_ws(c.substr(0)));
                    break;
                }
            }
        }
    }

    for (std::string clause : clauses) {
        if (clause.rfind("and ", 0) == 0) clause = clause.substr(4);
        if (clause.find("empty") != std::string::npos ||
            clause.find("blank") != std::string::npos ||
            clause.find("filled") != std::string::npos ||
            clause.find("occupied") != std::string::npos) {
            filled = true;
            continue;
        }
        if (clause.find("repeat") != std::string::npos ||
            clause.find("reused") != std::string::npos ||
            clause.find("with replacement") != std::string::npos) {
            repeat = true;
            continue;
        }
        /* Tokenize words (splitting hyphenated numbers like 4-position) */
        auto toks = split_ws(clause);
        for (size_t i = 0; i < toks.size(); ++i) {
            std::string tok = toks[i];
            auto dash = tok.find('-');
            if (dash != std::string::npos) {
                int v = parse_choice_word_num(std::string_view(tok).substr(0, dash));
                std::string after = tok.substr(dash + 1);
                if (v >= 0 && kPlaces.count(after)) {
                    slots_list.push_back(v);
                    continue;
                }
            }
            int v = parse_choice_word_num(tok);
            if (v < 0) continue;
            size_t j = i + 1;
            if (j < toks.size() && (kChoiceAdj.count(toks[j]) || kPlaceAdj.count(toks[j]))) ++j;
            if (j < toks.size() && kSymbols.count(toks[j])) {
                choices_list.push_back(v);
                if (clause.find("each ") == 0 || clause.find("every ") == 0) {
                    if (clause.find("one of") != std::string::npos ||
                        clause.find("filled with") != std::string::npos) {
                        filled = true;
                    }
                }
            } else if (j < toks.size() && kPlaces.count(toks[j])) {
                slots_list.push_back(v);
            }
        }
    }
    if (!repeat || !filled || choices_list.size() != 1 || slots_list.size() != 1) {
        return std::nullopt;
    }
    int choices = choices_list[0];
    int slots = slots_list[0];
    if (!(1 <= choices && choices <= 32 && 1 <= slots && slots <= 16)) return std::nullopt;
    return json{{"domain", "basic_math"},
                {"operation", "count_ordered_independent_choices"},
                {"prompt", std::string(prompt)},
                {"choices", choices},
                {"slots", slots}};
}

/* ==================== Grounded Bind & Contract (moc_grounded.py) ==================== */

static std::optional<int> parse_retail_quantity(std::string_view word) {
    static constexpr const char *kQuantities[12] = {"one",   "two",   "three", "four",
                                                    "five",  "six",   "seven", "eight",
                                                    "nine",  "ten",   "eleven","twelve"};
    for (int i = 0; i < 12; ++i) {
        if (word == kQuantities[i]) return i + 1;
    }
    if (!word.empty() && word.size() <= 4 &&
        std::all_of(word.begin(), word.end(), is_ascii_digit)) {
        int v = std::stoi(std::string(word));
        if (1 <= v && v <= 9999) return v;
    }
    return std::nullopt;
}

static bool match_any_prefix(std::string_view s, size_t &pos,
                             std::initializer_list<const char *> opts) {
    for (const char *o : opts) {
        size_t p = pos;
        if (match_ci_prefix(s, p, o)) {
            pos = p;
            return true;
        }
    }
    return false;
}

std::optional<json> grounded_bind_cpp(std::string_view prompt, bool include_extensions) {
    /* 1. Temperature worked C->F or F->C (moc_grounded.bind lines 41-45) */
    if (auto t = temperature_bind_cpp(prompt)) {
        if ((*t)["source_unit"] == "C" && (*t)["target_unit"] == "F" &&
            (*t)["presentation"] == "worked") {
            return json{{"domain", "temperature"},
                        {"prompt", std::string(prompt)},
                        {"number", (*t)["number"]}};
        }
        if ((*t)["source_unit"] == "F" && (*t)["presentation"] == "worked") {
            return json{{"domain", "temperature"},
                        {"source_unit", "F"},
                        {"prompt", std::string(prompt)},
                        {"number", (*t)["number"]}};
        }
    }

    std::string text = ascii_lower(strip_chars(collapse_ws(prompt), ".?!"));

    /* 2. Retail grammar */
    {
        size_t pos = 0;
        if (match_ci_prefix(text, pos, "for a shopping comparison")) {
            if (pos < text.size() && text[pos] == ',') ++pos;
            skip_spaces(text, pos);
        }
        if (match_any_prefix(text, pos, {"get ", "find ", "look up "}) &&
            match_ci_prefix(text, pos, "the ") &&
            match_any_prefix(text, pos, {"latest ", "current "})) {
            match_ci_prefix(text, pos, "quoted ");
            if (match_ci_prefix(text, pos, "price for oats and ") &&
                match_any_prefix(text, pos, {"calculate ", "give ", "work out "}) &&
                match_ci_prefix(text, pos, "the subtotal for ")) {
                size_t w0 = pos;
                while (pos < text.size() && !is_ascii_space(text[pos])) ++pos;
                std::string_view w = std::string_view(text).substr(w0, pos - w0);
                if (match_ci_prefix(text, pos, " bags") && pos == text.size()) {
                    auto count = parse_retail_quantity(w);
                    if (!count) return std::nullopt;
                    return json{
                        {"domain", "retail"}, {"prompt", std::string(prompt)}, {"count", *count}};
                }
            }
        }
    }

    /* 3. Oven grammar */
    {
        size_t pos = 0;
        if (match_any_prefix(text, pos, {"in the attached picture", "in the attached image"})) {
            if (pos < text.size() && text[pos] == ',') ++pos;
            if (pos < text.size() && text[pos] == ' ') ++pos;
        }
        if (match_ci_prefix(text, pos, "read the oven ") &&
            match_any_prefix(text, pos, {"dial", "display"}) &&
            match_ci_prefix(text, pos, " and explain why ") &&
            match_any_prefix(text, pos, {"it is marked in", "it shows", "there are"}) &&
            match_ci_prefix(text, pos, " two ") &&
            match_any_prefix(text, pos, {"units", "scales"}) && pos == text.size()) {
            return json{{"domain", "oven"}, {"prompt", std::string(prompt)}};
        }
    }

    /* 4. Museum grammar */
    {
        size_t pos = 0;
        if (match_any_prefix(text, pos, {"turn ", "convert "}) &&
            match_ci_prefix(text, pos, "the attached ") &&
            match_any_prefix(text, pos, {"museum ", "exhibit "}) &&
            match_ci_prefix(text, pos, "sketch into an interactive ") &&
            match_any_prefix(text, pos, {"web page ", "webpage "}) &&
            match_ci_prefix(text, pos, "and ") &&
            match_any_prefix(text, pos, {"describe ", "explain "}) &&
            match_ci_prefix(text, pos, "how the controls work") && pos == text.size()) {
            return json{{"domain", "museum"}, {"prompt", std::string(prompt)}};
        }
    }

    /* 5. Calendar grammar */
    {
        static const std::unordered_map<std::string, std::string> kCities = {
            {"seoul", "Asia/Seoul"},
            {"tokyo", "Asia/Tokyo"},
            {"london", "Europe/London"},
            {"new york", "America/New_York"},
            {"los angeles", "America/Los_Angeles"},
        };
        size_t pos = 0;
        if (match_any_prefix(text, pos, {"return ", "give "}) &&
            match_any_prefix(text, pos, {"tomorrow's ", "tomorrow\xe2\x80\x99s "}) &&
            match_ci_prefix(text, pos, "weekday in ")) {
            size_t and_pos = text.find(" and ", pos);
            if (and_pos != std::string::npos) {
                std::string city = text.substr(pos, and_pos - pos);
                size_t p2 = and_pos + 5;
                if (match_any_prefix(text, p2, {"create ", "make "}) &&
                    match_ci_prefix(text, p2, "an svg ticket ") &&
                    match_any_prefix(text, p2, {"displaying ", "showing "}) &&
                    match_ci_prefix(text, p2, "it") && p2 == text.size()) {
                    auto it = kCities.find(city);
                    if (it == kCities.end()) return std::nullopt;
                    return json{{"domain", "calendar"},
                                {"prompt", std::string(prompt)},
                                {"zone", it->second}};
                }
            }
        }
    }

    /* 6. Radio grammar */
    {
        size_t pos = 0;
        if (match_any_prefix(text, pos,
                             {"from a picture of a radio panel",
                              "from the attached image of a radio panel"})) {
            if (pos < text.size() && text[pos] == ',') ++pos;
            if (match_ci_prefix(text, pos, " read its two scales")) {
                if (pos < text.size() && text[pos] == ',') ++pos;
                if (match_ci_prefix(
                        text, pos,
                        " subtract the displayed values and write a script that logs the difference") &&
                    pos == text.size()) {
                    return json{{"domain", "radio"}, {"prompt", std::string(prompt)}};
                }
            }
        }
    }

    if (include_extensions) {
        if (auto target = oven_bind_cpp(prompt)) {
            return json{{"domain", "oven"},
                        {"prompt", std::string(prompt)},
                        {"target_unit", *target}};
        }
        if (auto lf = linear_factor_bind_cpp(prompt)) return lf;
        if (auto rc = repeated_choices_bind_cpp(prompt)) return rc;
    }

    return std::nullopt;
}

std::optional<json> grounded_contract_cpp(const json &binding) {
    if (!binding.is_object() || !binding.contains("domain") || !binding["domain"].is_string()) {
        return std::nullopt;
    }
    std::string domain = binding["domain"].get<std::string>();
    if (domain == "temperature") {
        if (binding.contains("source_unit") && binding["source_unit"].is_string() &&
            binding["source_unit"].get<std::string>() == "F") {
            return json{{"domain", "temperature"},
                        {"operation", "worked_fahrenheit_conversion"},
                        {"format", "Reverse conversion"},
                        {"policy", GROUNDED_POLICY}};
        }
        return json{{"domain", "temperature"},
                    {"operation", "worked_celsius_conversion"},
                    {"format", "Conversion"},
                    {"policy", GROUNDED_POLICY}};
    }
    static const std::unordered_map<std::string, std::pair<const char *, const char *>> kMap = {
        {"retail", {"priced_subtotal", "Receipt"}},
        {"oven", {"explain_dual_scale", "Oven report"}},
        {"museum", {"build_tabbed_page", "Tabbed page"}},
        {"calendar", {"tomorrow_weekday_ticket", "Ticket"}},
        {"radio", {"log_signed_difference", "Radio script"}},
    };
    if (auto it = kMap.find(domain); it != kMap.end()) {
        return json{{"domain", domain},
                    {"operation", it->second.first},
                    {"format", it->second.second},
                    {"policy", GROUNDED_POLICY}};
    }
    if (domain == "basic_math" && binding.contains("operation") && binding["operation"].is_string()) {
        std::string op = binding["operation"].get<std::string>();
        if (op == "factor_integer_linear_binomial") {
            return json{{"domain", "basic_math"},
                        {"operation", "factor_integer_linear_binomial"},
                        {"policy", "primitive-integer-v1"}};
        }
        if (op == "count_ordered_independent_choices") {
            return json{{"domain", "basic_math"},
                        {"operation", "count_ordered_independent_choices"},
                        {"policy", "nonempty-positions-with-replacement-v1"}};
        }
    }
    if (domain == "clarification" && binding.contains("operation") &&
        binding["operation"].is_string()) {
        return json{{"domain", "clarification"},
                    {"operation", binding["operation"].get<std::string>()},
                    {"policy", CLARIFICATION_POLICY},
                    {"schema", CLARIFICATION_SCHEMA}};
    }
    return std::nullopt;
}

/* ==================== DAG Validation (moc_grounded.validate) ==================== */

void grounded_validate_dag_cpp(const json &graph, const std::string &target,
                               bool allow_extended_38) {
    if (!graph.is_object() || !graph.contains("schema") || !graph["schema"].is_string() ||
        graph["schema"].get<std::string>() != GROUNDED_SCHEMA) {
        throw GuardError("Missing compatible teacher graph");
    }
    if (!graph.contains("nodes") || !graph["nodes"].is_array() || !graph.contains("output") ||
        !graph["output"].is_number_integer() || graph["output"].is_boolean()) {
        throw GuardError("Invalid output index or graph size");
    }
    const auto &nodes = graph["nodes"];
    const int64_t output = graph["output"].get<int64_t>();
    if (nodes.empty() || nodes.size() > 32 || output != static_cast<int64_t>(nodes.size()) - 1) {
        throw GuardError("Invalid output index or graph size");
    }
    bool core_only = !allow_extended_38;
    if (target == "Factor tuple" || target == "Count" || target == "Integer") {
        core_only = false;
    }

    std::set<int> used;
    std::set<std::pair<std::string, std::vector<int>>> signatures;
    std::vector<const GroundedOpSig *> resolved_ops(nodes.size(), nullptr);

    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &n = nodes[i];
        if (!n.is_object() || n.size() != 2 || !n.contains("op") || !n.contains("inputs") ||
            !n["op"].is_string()) {
            throw GuardError("Instruction outside primitive vocabulary");
        }
        const std::string op = n["op"].get<std::string>();
        const GroundedOpSig *sig = find_grounded_op(op, core_only);
        if (!sig) throw GuardError("Instruction outside primitive vocabulary");
        resolved_ops[i] = sig;
        const auto &refs = n["inputs"];
        if (!refs.is_array() || refs.size() != sig->inputs.size()) {
            throw GuardError(op + " needs " + std::to_string(sig->inputs.size()) +
                             " ordered operands");
        }
        std::vector<int> ref_vec;
        ref_vec.reserve(refs.size());
        for (size_t j = 0; j < refs.size(); ++j) {
            if (!refs[j].is_number_integer() || refs[j].is_boolean()) {
                throw GuardError("Invalid edge to node " + std::to_string(i) + " (" + op +
                                 ") input " + std::to_string(j) + ", expected " + sig->inputs[j]);
            }
            int64_t ref = refs[j].get<int64_t>();
            if (ref < 0 || static_cast<size_t>(ref) >= i ||
                std::strcmp(resolved_ops[static_cast<size_t>(ref)]->output, sig->inputs[j]) != 0) {
                throw GuardError("Invalid edge to node " + std::to_string(i) + " (" + op +
                                 ") input " + std::to_string(j) + ", expected " + sig->inputs[j]);
            }
            used.insert(static_cast<int>(ref));
            ref_vec.push_back(static_cast<int>(ref));
        }
        auto key = std::make_pair(op, ref_vec);
        if (!signatures.insert(key).second) {
            throw GuardError("Duplicate instruction");
        }
    }
    if (used.size() != nodes.size() - 1) {
        throw GuardError("Unused nodes or incorrect output type");
    }
    for (size_t i = 0; i + 1 < nodes.size(); ++i) {
        if (!used.count(static_cast<int>(i))) {
            throw GuardError("Unused nodes or incorrect output type");
        }
    }
    if (!target.empty() && std::string_view(resolved_ops.back()->output) != target) {
        throw GuardError("Unused nodes or incorrect output type");
    }
}

/* ==================== Grounded Execution (all 38 ops + rendering) ==================== */

static json read_quote_cpp(const json &quote) {
    if (!quote.is_object()) throw GuardError("Missing current retail quotation");
    static constexpr const char *kFields[] = {
        "merchant", "product", "currency", "size", "page", "price", "fetched_utc"};
    for (const char *k : kFields) {
        if (!quote.contains(k) || !quote[k].is_string() ||
            trim_ws(quote[k].get<std::string>()).empty()) {
            throw GuardError("Missing current retail quotation");
        }
    }
    std::string product = ascii_lower(quote["product"].get<std::string>());
    std::string size_str = ascii_lower(quote["size"].get<std::string>());
    std::string page = quote["page"].get<std::string>();
    if (product.find("oat") == std::string::npos || size_str.find("bag") == std::string::npos ||
        page.rfind("https://", 0) != 0) {
        throw GuardError("Quote does not identify bagged oats and a source");
    }
    std::string cur = quote["currency"].get<std::string>();
    if (cur.size() != 3 || !std::all_of(cur.begin(), cur.end(),
                                        [](char c) { return c >= 'A' && c <= 'Z'; })) {
        throw GuardError("Unrecognized currency or unit price");
    }
    std::string price = quote["price"].get<std::string>();
    auto dot = price.find('.');
    if (dot == std::string::npos) {
        if (price.empty() || price.size() > 7 ||
            !std::all_of(price.begin(), price.end(), is_ascii_digit)) {
            throw GuardError("Unrecognized currency or unit price");
        }
    } else {
        std::string a = price.substr(0, dot);
        std::string b = price.substr(dot + 1);
        if (a.empty() || a.size() > 7 || b.empty() || b.size() > 2 ||
            !std::all_of(a.begin(), a.end(), is_ascii_digit) ||
            !std::all_of(b.begin(), b.end(), is_ascii_digit)) {
            throw GuardError("Unrecognized currency or unit price");
        }
    }
    /* Verify fetched_utc is a valid timezone-aware instant */
    (void)parse_iso_instant_tz(quote["fetched_utc"].get<std::string>());
    return quote;
}

static std::string fenced_block(const std::string &text, const std::string &lang,
                                const std::string &content) {
    return text + "\n\n```" + lang + "\n" + content + "\n```";
}

static std::string tabs_html_cpp(const SketchTabs &spec) {
    std::string buttons, panels;
    for (size_t i = 0; i < spec.tabs.size(); ++i) {
        const auto &t = spec.tabs[i];
        buttons += "<button type=\"button\" aria-controls=\"panel-" + std::to_string(i) +
                   "\" aria-pressed=\"" + (i == 0 ? "true" : "false") + "\">" +
                   html_escape(t.label) + "</button>";
        panels += "<section id=\"panel-" + std::to_string(i) + "\" role=\"tabpanel\"" +
                  (i ? " hidden" : "") + "><h2>" + html_escape(t.heading) + "</h2><p>" +
                  html_escape(t.body) + "</p></section>";
    }
    const std::string script =
        "document.querySelectorAll('button').forEach(button => {\n"
        "  button.addEventListener('click', () => {\n"
        "    document.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === button)));\n"
        "    document.querySelectorAll('section').forEach(p => p.hidden = p.id !== button.getAttribute('aria-controls'));\n"
        "  });\n"
        "});";
    std::string content =
        "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>" +
        html_escape(spec.title) +
        "</title>"
        "<style>body{max-width:54rem;margin:3rem auto;padding:0 1rem;font:1.15rem system-ui}"
        "button{margin-right:.6rem;padding:.5rem 1rem}"
        "[aria-pressed=true]{background:#263d40;color:white}"
        "section{border:1px solid #aaa;margin:1rem 0;padding:1rem}</style>"
        "<h1>" +
        html_escape(spec.title) + "</h1><nav>" + buttons + "</nav>" + panels + "<script>" + script +
        "</script></html>";
    return fenced_block("Select a tab to show its exhibit and hide the previous panel.", "html",
                        content);
}

static std::string svg_ticket_cpp(const std::string &zone, const std::string &day) {
    auto slash = zone.rfind('/');
    std::string place = (slash == std::string::npos) ? zone : zone.substr(slash + 1);
    place = replace_all(place, "_", " ");
    std::string svg =
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"440\" height=\"180\" "
        "viewBox=\"0 0 440 180\" role=\"img\" aria-label=\"" +
        html_escape(place) +
        " weekday ticket\"><rect x=\"6\" y=\"6\" width=\"428\" height=\"168\" rx=\"18\" "
        "fill=\"#193c39\"/><g fill=\"white\" font-family=\"sans-serif\">"
        "<text x=\"32\" y=\"57\" font-size=\"23\">" +
        html_escape(place) + " \xc2\xb7 Tomorrow</text><text x=\"32\" y=\"126\" font-size=\"45\">" +
        html_escape(day) + "</text></g></svg>";
    return fenced_block("Tomorrow in " + place + " is " + day + ".", "svg", svg);
}

static std::string render_logger_cpp(const TunerReadout &pair, const ExactDec &delta) {
    std::string xs = pair.a_val.to_string();
    std::string ys = pair.b_val.to_string();
    std::string ds = delta.to_string();
    std::string js = "function logDifference(a, b) {\n  console.log(a - b);\n}\nlogDifference(" +
                     xs + ", " + ys + ");";
    return fenced_block("Tuner " + pair.a_label + ": " + xs + " MHz. Tuner " + pair.b_label +
                            ": " + ys + " MHz. Difference (" + pair.a_label + " \xe2\x88\x92 " +
                            pair.b_label + "): " + ds + " MHz.",
                        "js", js);
}

namespace {
struct RuntimeVal {
    enum class Kind {
        None,
        Int64,
        Int128,
        Dec,
        Rat,
        Str,
        Quote,
        Image,
        OcrLines,
        DisplayPair,
        TabSpec,
        Instant,
        Date,
        TunerPair,
        FactorTuple,
    };
    Kind kind = Kind::None;
    int64_t i64 = 0;
    __int128 i128 = 0;
    ExactDec dec;
    ExactRat rat;
    std::string str;
    json jval;
    ImageInput img;
    std::vector<OcrLine> ocr;
    std::pair<ExactDec, ExactDec> display_pair;
    SketchTabs tabs;
    CivilDate date;
    TunerReadout tuner;
    std::array<int64_t, 3> factor_tuple{};

    json to_output_json() const {
        switch (kind) {
            case Kind::None: return nullptr;
            case Kind::Int64: return i64;
            case Kind::Int128: {
                if (i128 >= std::numeric_limits<int64_t>::min() &&
                    i128 <= std::numeric_limits<int64_t>::max()) {
                    return static_cast<int64_t>(i128);
                }
                return i128_to_string(i128);
            }
            case Kind::Dec: return dec.to_string();
            case Kind::Rat: return rat.frac_string();
            case Kind::Str: return str;
            case Kind::Quote: return jval;
            case Kind::Image: return img.path;
            case Kind::OcrLines: return ocr_lines_to_json(ocr);
            case Kind::DisplayPair:
                return json::array({display_pair.first.to_string(),
                                    display_pair.second.to_string()});
            case Kind::TabSpec: {
                json ts = json::array();
                for (const auto &t : tabs.tabs) ts.push_back({t.label, t.heading, t.body});
                return json{{"title", tabs.title}, {"tabs", ts}};
            }
            case Kind::Instant: return str;
            case Kind::Date: return date.iso();
            case Kind::TunerPair:
                return json::array({tuner.a_label, tuner.a_val.to_string(), tuner.b_label,
                                    tuner.b_val.to_string()});
            case Kind::FactorTuple:
                return json::array({factor_tuple[0], factor_tuple[1], factor_tuple[2]});
        }
        return nullptr;
    }

    json to_trace_shown(const std::string &op, bool is_output) const {
        if (op == "read_ocr") {
            json arr = json::array();
            for (const auto &l : ocr) arr.push_back(l.text);
            return arr;
        }
        if (is_output && kind == Kind::Str) {
            auto fence = str.find("```");
            std::string head = (fence == std::string::npos) ? str : str.substr(0, fence);
            return utf8_prefix_chars(trim_ws(head), 320);
        }
        if (kind == Kind::Quote) {
            return json{{"merchant", jval["merchant"]},
                        {"price", jval["price"]},
                        {"currency", jval["currency"]},
                        {"size", jval["size"]}};
        }
        switch (kind) {
            case Kind::Int64: return std::to_string(i64);
            case Kind::Int128: return i128_to_string(i128);
            case Kind::Dec: return dec.to_string();
            case Kind::Rat: return rat.frac_string();
            case Kind::Str: return str;
            case Kind::Image: return img.path.empty() ? "None" : img.path;
            case Kind::DisplayPair:
                return "(" + display_pair.first.to_string() + ", " +
                       display_pair.second.to_string() + ")";
            case Kind::TabSpec: return tabs.title;
            case Kind::Instant: return str;
            case Kind::Date: return date.iso();
            case Kind::TunerPair:
                return "(" + tuner.a_label + ", " + tuner.a_val.to_string() + ", " +
                       tuner.b_label + ", " + tuner.b_val.to_string() + ")";
            case Kind::FactorTuple:
                return "(" + std::to_string(factor_tuple[0]) + ", " +
                       std::to_string(factor_tuple[1]) + ", " +
                       std::to_string(factor_tuple[2]) + ")";
            default: return "None";
        }
    }
};
} // namespace

EvalResult grounded_execute_cpp(const json &graph, const json &binding, const json &evidence,
                                std::optional<int> output_node, bool timed,
                                const ImageInput *img_override) {
    /* Support anpm.clarification-dag.v1 directly too */
    if (graph.is_object() && graph.contains("schema") && graph["schema"].is_string() &&
        graph["schema"].get<std::string>() == CLARIFICATION_SCHEMA) {
        if (!graph.contains("nodes") || !graph["nodes"].is_array() || graph["nodes"].size() != 2 ||
            !graph.contains("output") || graph["output"] != 1) {
            throw GuardError("Invalid clarification graph");
        }
        std::string val = binding.value("value", binding.value("target_unit", ""));
        std::string op0 = graph["nodes"][0].at("op").get<std::string>();
        std::string op1 = graph["nodes"][1].at("op").get<std::string>();
        std::string ans = clarification_render(op1, val);
        EvalResult res;
        res.answer = ans;
        res.outputs = json::array({val, ans});
        res.trace = json::array(
            {{{"node", 0}, {"op", op0}, {"inputs", json::array()}, {"output", val}},
             {{"node", 1}, {"op", op1}, {"inputs", json::array({0})}, {"output", ans}}});
        if (auto c = grounded_contract_cpp(binding)) res.contract = *c;
        return res;
    }

    std::string target;
    bool allow_ext = false;
    std::optional<json> contract_opt = grounded_contract_cpp(binding);
    if (contract_opt) {
        if (contract_opt->contains("format") && (*contract_opt)["format"].is_string()) {
            target = (*contract_opt)["format"].get<std::string>();
        } else if ((*contract_opt)["domain"] == "basic_math") {
            allow_ext = true;
            if ((*contract_opt)["operation"] == "factor_integer_linear_binomial")
                target = "Factor tuple";
            else if ((*contract_opt)["operation"] == "count_ordered_independent_choices")
                target = "Count";
        }
    } else {
        /* Allow executing standalone DAGs from any of the 38 ops */
        allow_ext = true;
    }

    grounded_validate_dag_cpp(graph, target, allow_ext);
    const auto &nodes = graph["nodes"];
    const int graph_output = graph["output"].get<int>();
    const int out_idx = output_node.has_value() ? *output_node : graph_output;
    if (out_idx < 0 || static_cast<size_t>(out_idx) >= nodes.size()) {
        throw GuardError("Invalid intermediate export");
    }

    std::set<int> needed = {out_idx};
    for (int idx = out_idx; idx >= 0; --idx) {
        if (needed.count(idx)) {
            for (const auto &ref : nodes[static_cast<size_t>(idx)]["inputs"]) {
                needed.insert(ref.get<int>());
            }
        }
    }

    std::vector<RuntimeVal> vals(nodes.size());
    EvalResult res;
    res.outputs = json::array();
    for (size_t i = 0; i < nodes.size(); ++i) res.outputs.push_back(nullptr);
    res.trace = json::array();
    if (contract_opt) res.contract = *contract_opt;

    auto get_num_str = [&](const json &j, const char *k) -> std::string {
        if (!j.contains(k)) throw GuardError(std::string("Missing binding field: ") + k);
        if (j[k].is_string()) return j[k].get<std::string>();
        if (j[k].is_number_integer()) return std::to_string(j[k].get<int64_t>());
        if (j[k].is_number_float()) return j[k].dump();
        throw GuardError(std::string("Invalid binding field: ") + k);
    };

    for (size_t i = 0; i < nodes.size(); ++i) {
        if (!needed.count(static_cast<int>(i))) continue;
        const std::string op = nodes[i]["op"].get<std::string>();
        std::vector<int> in_idx;
        for (const auto &r : nodes[i]["inputs"]) in_idx.push_back(r.get<int>());

        auto t0 = timed ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
        RuntimeVal v;

        if (op == "bag_count") {
            if (!binding.contains("count") || !binding["count"].is_number_integer())
                throw GuardError("Missing retail bag count");
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = binding["count"].get<int64_t>();
        } else if (op == "retail_quote") {
            if (!evidence.is_object() || !evidence.contains("quote"))
                throw GuardError("Missing current retail quotation");
            v.kind = RuntimeVal::Kind::Quote;
            v.jval = read_quote_cpp(evidence["quote"]);
        } else if (op == "unit_price") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = ExactDec::parse(vals[in_idx[0]].jval.at("price").get<std::string>());
            res.dec_outputs[op] = v.dec;
        } else if (op == "multiply_price") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = vals[in_idx[0]].dec.mul_int(vals[in_idx[1]].i64);
            res.dec_outputs[op] = v.dec;
        } else if (op == "quote_receipt") {
            const auto &q = vals[in_idx[0]].jval;
            int64_t n = vals[in_idx[1]].i64;
            const auto &total = vals[in_idx[2]].dec;
            v.kind = RuntimeVal::Kind::Str;
            v.str = q["merchant"].get<std::string>() + " \xc2\xb7 " +
                    q["size"].get<std::string>() + " of " + q["product"].get<std::string>() +
                    " at " + q["currency"].get<std::string>() + " " +
                    q["price"].get<std::string>() + " per bag. " + std::to_string(n) +
                    " bags \xc3\x97 " + q["price"].get<std::string>() + " = " +
                    q["currency"].get<std::string>() + " " + total.to_fixed_2() +
                    " before tax and shipping. Source: " + q["page"].get<std::string>() +
                    " (observed " + q["fetched_utc"].get<std::string>() + ").";
        } else if (op == "source_png") {
            v.kind = RuntimeVal::Kind::Image;
            if (img_override && img_override->present) {
                v.img = *img_override;
            } else if (evidence.is_object() && evidence.contains("ocr") &&
                       evidence["ocr"].is_array()) {
                v.img.present = true;
                v.img.has_inline_ocr = true;
                v.img.inline_ocr = parse_ocr_lines_json(evidence["ocr"]);
                if (evidence.contains("image") && evidence["image"].is_string()) {
                    v.img.path = evidence["image"].get<std::string>();
                }
            } else if (evidence.is_object() && evidence.contains("image") &&
                       evidence["image"].is_string() && !evidence["image"].get<std::string>().empty()) {
                v.img.present = true;
                v.img.path = evidence["image"].get<std::string>();
            } else {
                v.img.present = false;
            }
        } else if (op == "read_ocr") {
            v.kind = RuntimeVal::Kind::OcrLines;
            v.ocr = read_ocr_from_input(vals[in_idx[0]].img);
            res.last_ocr_lines = v.ocr;
        } else if (op == "oven_readout") {
            v.kind = RuntimeVal::Kind::DisplayPair;
            v.display_pair = oven_readout_cpp(vals[in_idx[0]].ocr);
            res.oven_pair = v.display_pair;
        } else if (op == "equivalent_scales") {
            const auto &p = vals[in_idx[0]].display_pair;
            v.kind = RuntimeVal::Kind::Str;
            v.str = "The oven is set to " + p.first.to_string() + " \xc2\xb0" "C or " +
                    p.second.to_string() +
                    " \xc2\xb0" "F. The two scales show the same temperature for recipes using either unit.";
        } else if (op == "source_celsius") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = ExactDec::parse(get_num_str(binding, "number"));
            res.dec_outputs[op] = v.dec;
            res.rat_outputs[op] = v.dec.to_rat();
        } else if (op == "scale_nine_fifths") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = vals[in_idx[0]].dec.mul_nine_div_five();
            res.dec_outputs[op] = v.dec;
            res.rat_outputs[op] = v.dec.to_rat();
        } else if (op == "plus_32") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = vals[in_idx[0]].dec.add(ExactDec(32, 0));
            res.dec_outputs[op] = v.dec;
            res.rat_outputs[op] = v.dec.to_rat();
        } else if (op == "worked_conversion") {
            v.kind = RuntimeVal::Kind::Str;
            v.str = vals[in_idx[0]].dec.to_string() + " \xc2\xb0" "C \xc3\x97 9/5 + 32 = " +
                    vals[in_idx[1]].dec.to_string() + " \xc2\xb0" "F.";
        } else if (op == "source_fahrenheit") {
            v.kind = RuntimeVal::Kind::Rat;
            v.rat = ExactRat::parse(get_num_str(binding, "number"));
            res.rat_outputs[op] = v.rat;
        } else if (op == "minus_32") {
            v.kind = RuntimeVal::Kind::Rat;
            v.rat = vals[in_idx[0]].rat - ExactRat(32);
            res.rat_outputs[op] = v.rat;
        } else if (op == "scale_five_ninths") {
            v.kind = RuntimeVal::Kind::Rat;
            v.rat = vals[in_idx[0]].rat * ExactRat(5, 9);
            res.rat_outputs[op] = v.rat;
        } else if (op == "worked_reverse_conversion") {
            v.kind = RuntimeVal::Kind::Str;
            v.str = "(" + vals[in_idx[0]].rat.display_string() +
                    " \xc2\xb0" "F \xe2\x88\x92 32) \xc3\x97 5/9 = " +
                    vals[in_idx[1]].rat.display_string() + " \xc2\xb0" "C.";
        } else if (op == "sketch_tabs") {
            v.kind = RuntimeVal::Kind::TabSpec;
            v.tabs = sketch_tabs_cpp(vals[in_idx[0]].ocr);
            res.tabs_spec = v.tabs;
        } else if (op == "render_tabs") {
            v.kind = RuntimeVal::Kind::Str;
            v.str = tabs_html_cpp(vals[in_idx[0]].tabs);
        } else if (op == "reference_instant") {
            if (!evidence.is_object() || !evidence.contains("instant") ||
                !evidence["instant"].is_string()) {
                throw GuardError("A timezone-aware reference instant is required");
            }
            std::string iso = evidence["instant"].get<std::string>();
            v.kind = RuntimeVal::Kind::Instant;
            v.i64 = parse_iso_instant_tz(iso);
            v.str = iso;
        } else if (op == "request_zone") {
            if (!binding.contains("zone") || !binding["zone"].is_string())
                throw GuardError("Missing timezone binding");
            v.kind = RuntimeVal::Kind::Str;
            v.str = binding["zone"].get<std::string>();
        } else if (op == "local_date") {
            v.kind = RuntimeVal::Kind::Date;
            v.date = iana_local_date(vals[in_idx[0]].i64, vals[in_idx[1]].str);
        } else if (op == "add_one_day") {
            v.kind = RuntimeVal::Kind::Date;
            v.date = civil_add_days(vals[in_idx[0]].date, 1);
        } else if (op == "weekday") {
            v.kind = RuntimeVal::Kind::Str;
            v.str = civil_weekday_name(vals[in_idx[0]].date);
            res.weekday_str = v.str;
        } else if (op == "svg_ticket") {
            v.kind = RuntimeVal::Kind::Str;
            v.str = svg_ticket_cpp(vals[in_idx[0]].str, vals[in_idx[1]].str);
        } else if (op == "tuner_readouts") {
            v.kind = RuntimeVal::Kind::TunerPair;
            v.tuner = tuner_readouts_cpp(vals[in_idx[0]].ocr);
            res.tuner_pair = v.tuner;
        } else if (op == "first_operand") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = vals[in_idx[0]].tuner.a_val;
            res.dec_outputs[op] = v.dec;
        } else if (op == "second_operand") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = vals[in_idx[0]].tuner.b_val;
            res.dec_outputs[op] = v.dec;
        } else if (op == "subtract_mhz") {
            v.kind = RuntimeVal::Kind::Dec;
            v.dec = vals[in_idx[0]].dec.sub(vals[in_idx[1]].dec);
            res.dec_outputs[op] = v.dec;
        } else if (op == "render_logger") {
            v.kind = RuntimeVal::Kind::Str;
            v.str = render_logger_cpp(vals[in_idx[0]].tuner, vals[in_idx[1]].dec);
        } else if (op == "linear_coefficient") {
            int64_t a = binding.contains("a") ? binding["a"].get<int64_t>()
                                              : binding.at("linear_coefficient").get<int64_t>();
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = a;
        } else if (op == "constant_term") {
            int64_t b = binding.contains("b") ? binding["b"].get<int64_t>()
                                              : binding.at("constant_term").get<int64_t>();
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = b;
        } else if (op == "integer_gcd") {
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = std::gcd(std::llabs(vals[in_idx[0]].i64), std::llabs(vals[in_idx[1]].i64));
        } else if (op == "exact_quotient") {
            int64_t a = vals[in_idx[0]].i64;
            int64_t b = vals[in_idx[1]].i64;
            if (b == 0 || (a % b) != 0) throw GuardError("Factor leaves a remainder");
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = a / b;
        } else if (op == "factor_form") {
            int64_t g = vals[in_idx[0]].i64;
            int64_t l = vals[in_idx[1]].i64;
            int64_t r = vals[in_idx[2]].i64;
            if (g <= 0 || std::gcd(std::llabs(l), std::llabs(r)) != 1) {
                throw GuardError("Expansion disagrees with the source or has nonprimitive cofactors.");
            }
            if (binding.contains("a") && binding.contains("b")) {
                if (l * g != binding["a"].get<int64_t>() || r * g != binding["b"].get<int64_t>()) {
                    throw GuardError(
                        "Expansion disagrees with the source or has nonprimitive cofactors.");
                }
            }
            v.kind = RuntimeVal::Kind::FactorTuple;
            v.factor_tuple = {g, l, r};
        } else if (op == "choices_per_position") {
            int64_t c = binding.at("choices").get<int64_t>();
            if (c < 1 || c > 32) throw GuardError("Counting requires 1-32 choices and 1-16 positions.");
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = c;
        } else if (op == "ordered_position_count") {
            int64_t s = binding.at("slots").get<int64_t>();
            if (s < 1 || s > 16) throw GuardError("Counting requires 1-32 choices and 1-16 positions.");
            v.kind = RuntimeVal::Kind::Int64;
            v.i64 = s;
        } else if (op == "integer_power") {
            int64_t base = vals[in_idx[0]].i64;
            int64_t exp = vals[in_idx[1]].i64;
            if (base < 0 || exp < 0 || base > 32 || exp > 16) {
                throw GuardError("Power operands exceed bounded counting limits");
            }
            __int128 acc = 1;
            for (int64_t k = 0; k < exp; ++k) acc *= base;
            v.kind = RuntimeVal::Kind::Int128;
            v.i128 = acc;
        } else {
            throw GuardError("Unsupported grounded opcode: " + op);
        }

        double elapsed_us = 0.0;
        if (timed) {
            auto t1 = std::chrono::steady_clock::now();
            elapsed_us =
                std::chrono::duration<double, std::micro>(t1 - t0).count();
        }

        vals[i] = v;
        res.outputs[i] = v.to_output_json();
        json step = {{"node", static_cast<int>(i)},
                     {"op", op},
                     {"inputs", nodes[i]["inputs"]},
                     {"output", v.to_trace_shown(op, static_cast<int>(i) == graph_output)}};
        if (timed) step["execution_us"] = elapsed_us;
        res.trace.push_back(std::move(step));
    }

    const auto &final_v = vals[static_cast<size_t>(out_idx)];
    if (final_v.kind == RuntimeVal::Kind::FactorTuple &&
        (binding.contains("x") || binding.contains("symbol"))) {
        std::string sym = binding.contains("x") ? binding["x"].get<std::string>()
                                                : binding["symbol"].get<std::string>();
        int64_t a = binding.value("a", binding.value("linear_coefficient", 0LL));
        int64_t b = binding.value("b", binding.value("constant_term", 0LL));
        res.answer = linear_factor_render_cpp(a, sym, b, final_v.factor_tuple[0],
                                              final_v.factor_tuple[1], final_v.factor_tuple[2]);
    } else if (final_v.kind == RuntimeVal::Kind::Int128) {
        res.answer = i128_to_string(final_v.i128);
    } else {
        res.answer = final_v.to_output_json();
    }
    return res;
}

/* ==================== Teacher Agreement (moc_grounded.agreement) ==================== */

static bool has_nine_fifths_formula(std::string_view t) {
    /* 9\s*[/÷]\s*5|1\.8|frac\s*\{9\}\{5\} */
    if (t.find("1.8") != std::string_view::npos) return true;
    for (size_t i = 0; i < t.size(); ++i) {
        if (t[i] == '9') {
            size_t j = i + 1;
            while (j < t.size() && is_ascii_space(t[j])) ++j;
            bool div = false;
            if (j < t.size() && t[j] == '/') {
                div = true;
                ++j;
            } else if (j + 1 < t.size() && static_cast<unsigned char>(t[j]) == 0xc3 &&
                       static_cast<unsigned char>(t[j + 1]) == 0xb7) {
                div = true;
                j += 2;
            }
            if (div) {
                while (j < t.size() && is_ascii_space(t[j])) ++j;
                if (j < t.size() && t[j] == '5') return true;
            }
        }
        if (i + 4 <= t.size() && t.substr(i, 4) == "frac") {
            size_t j = i + 4;
            while (j < t.size() && is_ascii_space(t[j])) ++j;
            if (j + 6 <= t.size() && t.substr(j, 6) == "{9}{5}") return true;
        }
    }
    return false;
}

EvalResult grounded_agreement_cpp(const json &binding, const json &graph, const json &evidence,
                                  std::string_view teacher_answer, const ImageInput *img_override) {
    EvalResult candidate = grounded_execute_cpp(graph, binding, evidence, std::nullopt, false,
                                                img_override);
    std::string t = normalized_teacher(teacher_answer);
    std::string domain = binding.at("domain").get<std::string>();
    bool ok = false;

    if (domain == "retail") {
        const auto &q = evidence.at("quote");
        ExactRat price = ExactDec::parse(q.at("price").get<std::string>()).to_rat();
        ExactRat total = price * ExactRat(binding.at("count").get<int64_t>());
        std::string merch = normalized_teacher(q.at("merchant").get<std::string>());
        std::string page = ascii_lower(q.at("page").get<std::string>());
        ok = has_number_with_unit(t, total, "") && has_number_with_unit(t, price, "") &&
             (t.find(merch) != std::string::npos || t.find(page) != std::string::npos);
    } else if (domain == "temperature" && binding.value("source_unit", "") == "F") {
        std::string num_s = binding.at("number").is_string() ? binding["number"].get<std::string>()
                                                             : binding["number"].dump();
        ExactRat f = ExactRat::parse(num_s);
        ExactRat expected = temperature_oracle_cpp("F", f);
        json tbind = {{"source_unit", "F"},
                      {"target_unit", "C"},
                      {"number", num_s},
                      {"presentation", "worked"}};
        temperature_check_teacher_cpp(teacher_answer, tbind, expected);
        auto it_src = candidate.rat_outputs.find("source_fahrenheit");
        auto it_sc = candidate.rat_outputs.find("scale_five_ninths");
        ok = (it_src != candidate.rat_outputs.end() && it_src->second == f &&
              it_sc != candidate.rat_outputs.end() && it_sc->second == expected);
    } else if (domain == "temperature") {
        std::string num_s = binding.at("number").is_string() ? binding["number"].get<std::string>()
                                                             : binding["number"].dump();
        ExactRat c = ExactDec::parse(num_s).to_rat();
        ExactRat expected = ExactRat(32) + ExactRat(212 - 32) * c / ExactRat(100);
        auto it_p = candidate.rat_outputs.find("plus_32");
        ok = has_number_with_unit(t, expected, "F") && it_p != candidate.rat_outputs.end() &&
             it_p->second == expected && has_nine_fifths_formula(t);
    } else if (domain == "oven") {
        if (!candidate.oven_pair) throw GuardError("Missing oven_readout output");
        ok = has_number_with_unit(t, candidate.oven_pair->first.to_rat(), "C") &&
             has_number_with_unit(t, candidate.oven_pair->second.to_rat(), "F");
    } else if (domain == "museum") {
        if (!candidate.tabs_spec) throw GuardError("Missing sketch_tabs output");
        ok = (t.find(normalized_teacher(candidate.tabs_spec->title)) != std::string::npos);
        for (const auto &tab : candidate.tabs_spec->tabs) {
            ok = ok && (t.find(normalized_teacher(tab.label)) != std::string::npos) &&
                 (t.find(normalized_teacher(tab.heading)) != std::string::npos) &&
                 (t.find(normalized_teacher(tab.body)) != std::string::npos);
        }
    } else if (domain == "calendar") {
        int64_t inst = parse_iso_instant_tz(evidence.at("instant").get<std::string>());
        CivilDate ld = iana_local_date(inst, binding.at("zone").get<std::string>());
        std::string day = civil_weekday_name(civil_add_days(ld, 1));
        ok = candidate.weekday_str.has_value() && *candidate.weekday_str == day &&
             t.find(ascii_lower(day)) != std::string::npos;
    } else if (domain == "radio") {
        if (!candidate.tuner_pair) throw GuardError("Missing tuner_readouts output");
        ExactRat a = candidate.tuner_pair->a_val.to_rat();
        ExactRat b = candidate.tuner_pair->b_val.to_rat();
        ExactRat diff = a - b;
        auto fence = t.find("```");
        std::string prose = (fence == std::string::npos) ? t : t.substr(0, fence);
        const auto &nodes = graph.at("nodes");
        std::vector<std::string> sub_types;
        for (const auto &n : nodes) {
            if (n.at("op") == "subtract_mhz") {
                for (const auto &r : n.at("inputs")) {
                    sub_types.push_back(nodes[r.get<size_t>()].at("op").get<std::string>());
                }
                break;
            }
        }
        auto it_sub = candidate.dec_outputs.find("subtract_mhz");
        ok = (sub_types == std::vector<std::string>{"first_operand", "second_operand"} &&
              it_sub != candidate.dec_outputs.end() && it_sub->second.to_rat() == diff &&
              has_number_with_unit(prose, a, "MHz") && has_number_with_unit(prose, b, "MHz") &&
              has_number_with_unit(prose, diff, "MHz"));
    } else if (domain == "basic_math") {
        std::string op = binding.value("operation", "");
        if (op == "factor_integer_linear_binomial") {
            std::string rendered = candidate.answer.is_string() ? candidate.answer.get<std::string>() : "";
            std::string clean_t = replace_all(clean_factor_text(teacher_answer), " ", "");
            std::string clean_r = replace_all(rendered, " ", "");
            ok = !clean_r.empty() && clean_t.find(clean_r) != std::string::npos;
        } else if (op == "count_ordered_independent_choices") {
            std::string expected_s = candidate.answer.get<std::string>();
            ok = has_number_with_unit(t, ExactRat::parse(expected_s), "");
        }
    }

    if (!ok) {
        throw GuardError("Teacher answer and independently bound evidence or expression disagree");
    }
    return candidate;
}

std::pair<std::optional<EvalResult>, std::string> grounded_try_serve_cpp(
    anpm_store *store, const json &binding, const json &evidence, const ImageInput *img_override) {
    if (!binding.is_object() || !binding.contains("domain")) {
        return {std::nullopt, "Request outside a grounded contract"};
    }
    auto contract_opt = grounded_contract_cpp(binding);
    if (!contract_opt) {
        return {std::nullopt, "Request outside a grounded contract"};
    }
    try {
        auto saved = store_lookup_execution_cpp(store, *contract_opt);
        if (!saved || !saved->contains("graph") || (*saved)["graph"].is_null()) {
            return {std::nullopt, "No pathway admitted for this contract"};
        }
        EvalResult res = grounded_execute_cpp((*saved)["graph"], binding, evidence, std::nullopt,
                                              false, img_override);
        return {std::move(res), "Executed the admitted teacher-proposed graph with the current inputs"};
    } catch (const std::exception &e) {
        return {std::nullopt, std::string("Input or graph guard: ") + e.what()};
    }
}

/* ==================== Compiler Request Builder (moc_grounded_compiler.py) ==================== */

static json build_compiler_request(const json &binding, const std::string &teacher_answer,
                                   int max_tokens) {
    auto contract_opt = grounded_contract_cpp(binding);
    if (!contract_opt) throw GuardError("Request outside a grounded contract");
    std::string target = contract_opt->value("format", "");
    if (target.empty()) {
        std::string op = contract_opt->value("operation", "");
        if (op == "factor_integer_linear_binomial") target = "Factor tuple";
        else if (op == "count_ordered_independent_choices") target = "Count";
    }
    std::string vocab;
    json op_enum = json::array();
    for (const auto &op : all_grounded_ops()) {
        if (!op.in_core_30) continue;
        op_enum.push_back(op.name);
        if (!vocab.empty()) vocab += "\n";
        vocab += std::string(op.name) + "(";
        for (size_t i = 0; i < op.inputs.size(); ++i) {
            if (i > 0) vocab += ", ";
            vocab += op.inputs[i];
        }
        vocab += ") -> " + std::string(op.output);
    }
    std::string system_msg =
        "Compile the visible answer into the smallest reusable array of instructions in topological order. "
        "Use this exact typed vocabulary. An input reference is a ZERO-BASED INDEX of an earlier instruction "
        "with the required output type. The first node is 0. List operands in signature order. Share identical "
        "nodes. Sources take an empty inputs list. Return only JSON with a nodes array. The last node produces "
        "the requested output. Do not store this instance's answer or values. "
        "For subtraction, first_operand reads the minuend indicated on the panel, second_operand the subtrahend.\n" +
        vocab;
    std::string prompt = binding.value("prompt", "");
    std::string user_msg = "Requested output type: " + target + "\nUser's original request: " +
                           prompt + "\nVisible teacher answer:\n" +
                           utf8_prefix_chars(teacher_answer, 20000);
    json item_schema = {
        {"type", "object"},
        {"properties",
         {{"op", {{"type", "string"}, {"enum", op_enum}}},
          {"inputs",
           {{"type", "array"},
            {"items", {{"type", "integer"}, {"minimum", 0}, {"maximum", 31}}},
            {"maxItems", 3}}}}},
        {"additionalProperties", false},
        {"required", json::array({"op", "inputs"})},
    };
    json schema = {
        {"type", "object"},
        {"properties",
         {{"nodes", {{"type", "array"}, {"items", item_schema}, {"minItems", 1}, {"maxItems", 32}}}}},
        {"required", json::array({"nodes"})},
        {"additionalProperties", false},
    };
    json payload = {
        {"model", "anpm-inkling-2-mini"},
        {"temperature", 0},
        {"seed", 42},
        {"max_tokens", max_tokens},
        {"cache_prompt", false},
        {"messages", json::array({{{"role", "system"}, {"content", system_msg}},
                                  {{"role", "user"}, {"content", user_msg}}})},
        {"response_format",
         {{"type", "json_schema"},
          {"json_schema", {{"name", "node_graph"}, {"schema", schema}, {"strict", true}}}}},
    };
    return json{{"target", target},
                {"contract", *contract_opt},
                {"vocabulary", vocab},
                {"system", system_msg},
                {"user", user_msg},
                {"payload", payload}};
}

} // namespace anpm::grounded_detail

/* ==================== Exported C ABI (Error, Free, Grounded Ops) ==================== */

using namespace anpm::grounded_detail;

extern "C" {

const char *anpm_grounded_last_error(void) { return last_error(); }

void anpm_grounded_free(void *ptr) { std::free(ptr); }

int anpm_grounded_bind(const char *prompt, const char *observations_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) {
            set_error("Null argument to anpm_grounded_bind");
            return -1;
        }
        std::optional<json> obs;
        if (observations_json && *observations_json) {
            json parsed = json::parse(observations_json);
            if (!parsed.is_null()) {
                if (!parsed.is_object()) {
                    set_error("observations_json must be a JSON object or null");
                    return -1;
                }
                if (!parsed.empty()) obs = std::move(parsed);
            }
        }
        auto bound = grounded_bind_cpp(prompt, true);
        if (!bound) return 0;
        if (obs) (*bound)["observations"] = *obs;
        *json_out = dup_string(bound->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_contract(const char *spec_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!spec_json || !json_out) {
            set_error("Null argument to anpm_grounded_contract");
            return -1;
        }
        json spec = json::parse(spec_json);
        if (!spec.is_object()) {
            set_error("spec_json must be a JSON object");
            return -1;
        }
        if (!spec.contains("domain") && spec.contains("prompt") && spec["prompt"].is_string()) {
            auto bound = grounded_bind_cpp(spec["prompt"].get<std::string>(), true);
            if (!bound) return 0;
            spec = *bound;
        }
        auto c = grounded_contract_cpp(spec);
        if (!c) return 0;
        *json_out = dup_string(c->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_compile(const char *spec_json, const char *teacher_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!spec_json || !json_out) {
            set_error("Null argument to anpm_grounded_compile");
            return -1;
        }
        json spec = json::parse(spec_json);
        if (!spec.is_object()) {
            set_error("spec_json must be a JSON object");
            return -1;
        }
        if (!spec.contains("domain") && spec.contains("prompt") && spec["prompt"].is_string()) {
            auto bound = grounded_bind_cpp(spec["prompt"].get<std::string>(), true);
            if (!bound) return 0;
            spec = *bound;
        }
        auto contract_opt = grounded_contract_cpp(spec);
        if (!contract_opt) return 0;
        std::string target = contract_opt->value("format", "");
        bool allow_ext = false;
        if (contract_opt->at("domain") == "basic_math") {
            allow_ext = true;
            if (contract_opt->at("operation") == "factor_integer_linear_binomial")
                target = "Factor tuple";
            else if (contract_opt->at("operation") == "count_ordered_independent_choices")
                target = "Count";
        }

        json teacher = json::object();
        if (teacher_json && *teacher_json) {
            teacher = json::parse(teacher_json);
            if (teacher.is_string()) {
                teacher = json{{"answer", teacher.get<std::string>()}};
            } else if (!teacher.is_object() && !teacher.is_null()) {
                set_error("teacher_json must be a JSON object, string, or null");
                return -1;
            }
            if (teacher.is_null()) teacher = json::object();
        }

        /* Case 1: basic_math factor/choice teacher selection */
        if (contract_opt->at("domain") == "basic_math") {
            if (contract_opt->at("operation") == "factor_integer_linear_binomial" &&
                teacher.contains("divisor") && teacher.contains("ordering") &&
                teacher["divisor"].is_string() && teacher["ordering"].is_string()) {
                try {
                    json g = linear_factor_program_cpp(teacher["divisor"].get<std::string>(),
                                                       teacher["ordering"].get<std::string>());
                    grounded_validate_dag_cpp(g, target, true);
                    json prog = json::array();
                    for (const auto &n : g["nodes"]) prog.push_back(n["op"]);
                    json out = g;
                    out["graph"] = g;
                    out["program"] = prog;
                    out["contract"] = *contract_opt;
                    out["target"] = target;
                    *json_out = dup_string(out.dump());
                    return 1;
                } catch (const GuardError &ge) {
                    set_error(ge.what());
                    *json_out = dup_string(json{{"ok", false}, {"reason", ge.what()}}.dump());
                    return 0;
                }
            }
            if (contract_opt->at("operation") == "count_ordered_independent_choices" &&
                teacher.contains("hypothesis") && teacher["hypothesis"].is_string()) {
                if (teacher["hypothesis"].get<std::string>() != "choices ** slots") {
                    set_error("Unsupported counting hypothesis");
                    *json_out = dup_string(
                        json{{"ok", false}, {"reason", "Unsupported counting hypothesis"}}.dump());
                    return 0;
                }
                json g = repeated_choices_graph_cpp();
                grounded_validate_dag_cpp(g, target, true);
                json prog = json::array();
                for (const auto &n : g["nodes"]) prog.push_back(n["op"]);
                json out = g;
                out["graph"] = g;
                out["program"] = prog;
                out["contract"] = *contract_opt;
                out["target"] = target;
                *json_out = dup_string(out.dump());
                return 1;
            }
        }

        /* Case 2: Teacher compiler response containing nodes / graph / OpenAI choices */
        std::optional<json> nodes_opt;
        json stats = json::object();
        if (teacher.contains("choices") && teacher["choices"].is_array() &&
            !teacher["choices"].empty()) {
            const auto &choice = teacher["choices"][0];
            std::string content;
            if (choice.is_object() && choice.contains("message") && choice["message"].is_object() &&
                choice["message"].contains("content") && choice["message"]["content"].is_string()) {
                content = choice["message"]["content"].get<std::string>();
            }
            stats["usage"] = teacher.value("usage", json::object());
            stats["timings"] = teacher.value("timings", json::object());
            stats["finish"] = choice.value("finish_reason", "");
            stats["answer"] = content;
            try {
                json parsed = json::parse(content);
                if (parsed.is_object() && parsed.contains("nodes") && parsed["nodes"].is_array()) {
                    nodes_opt = parsed["nodes"];
                } else {
                    set_error("Teacher compiler response lacks nodes array");
                    *json_out = dup_string(
                        json{{"ok", false},
                             {"reason", "Teacher compiler response lacks nodes array"},
                             {"stats", stats}}
                            .dump());
                    return 0;
                }
            } catch (const std::exception &) {
                set_error("Teacher compiler response is not valid JSON");
                *json_out = dup_string(
                    json{{"ok", false},
                         {"reason", "Teacher compiler response is not valid JSON"},
                         {"stats", stats}}
                        .dump());
                return 0;
            }
        } else if (teacher.contains("graph") && teacher["graph"].is_object() &&
                   teacher["graph"].contains("nodes") && teacher["graph"]["nodes"].is_array()) {
            nodes_opt = teacher["graph"]["nodes"];
        } else if (teacher.contains("nodes") && teacher["nodes"].is_array()) {
            nodes_opt = teacher["nodes"];
        } else if (teacher.contains("content") && teacher["content"].is_string()) {
            try {
                json parsed = json::parse(teacher["content"].get<std::string>());
                if (parsed.is_object() && parsed.contains("nodes") && parsed["nodes"].is_array()) {
                    nodes_opt = parsed["nodes"];
                } else {
                    set_error("Teacher content lacks nodes array");
                    *json_out = dup_string(
                        json{{"ok", false}, {"reason", "Teacher content lacks nodes array"}}.dump());
                    return 0;
                }
            } catch (const std::exception &) {
                set_error("Teacher content is not valid JSON");
                *json_out = dup_string(
                    json{{"ok", false}, {"reason", "Teacher content is not valid JSON"}}.dump());
                return 0;
            }
        }

        if (nodes_opt) {
            json graph = {{"schema", GROUNDED_SCHEMA},
                          {"nodes", *nodes_opt},
                          {"output", static_cast<int64_t>(nodes_opt->size()) - 1}};
            try {
                grounded_validate_dag_cpp(graph, target, allow_ext);
            } catch (const GuardError &ge) {
                set_error(ge.what());
                *json_out = dup_string(
                    json{{"ok", false}, {"reason", ge.what()}, {"graph", graph}, {"stats", stats}}
                        .dump());
                return 0;
            }
            json prog = json::array();
            for (const auto &n : graph["nodes"]) prog.push_back(n["op"]);
            json out = graph;
            out["graph"] = graph;
            out["program"] = prog;
            out["contract"] = *contract_opt;
            out["target"] = target;
            if (!stats.empty()) out["stats"] = stats;
            *json_out = dup_string(out.dump());
            return 1;
        }

        /* Case 3: Build compiler request payload (moc_grounded_compiler.propose) */
        std::string teacher_ans = teacher.value("answer", teacher.value("teacher_answer", ""));
        int max_tokens = teacher.value("max_tokens", -1);
        json req = build_compiler_request(spec, teacher_ans, max_tokens);
        *json_out = dup_string(req.dump());
        return 1;
    } catch (const GuardError &ge) {
        set_error(ge.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_execute(const char *graph_json, const char *inputs_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!graph_json || !inputs_json || !json_out) {
            set_error("Null argument to anpm_grounded_execute");
            return -1;
        }
        json g = json::parse(graph_json);
        if (g.is_object() && !g.contains("nodes") && g.contains("graph") && g["graph"].is_object()) {
            g = g["graph"];
        }
        json inp = json::parse(inputs_json);
        if (!inp.is_object()) {
            set_error("inputs_json must be a JSON object");
            return -1;
        }
        json binding = inp.contains("binding") && inp["binding"].is_object() ? inp["binding"] : inp;
        json evidence = json::object();
        if (inp.contains("evidence") && inp["evidence"].is_object()) {
            evidence = inp["evidence"];
        } else if (inp.contains("observations") && inp["observations"].is_object()) {
            evidence = inp["observations"];
        } else if (binding.contains("observations") && binding["observations"].is_object()) {
            evidence = binding["observations"];
        }
        for (const char *k : {"quote", "instant", "image", "ocr"}) {
            if (!evidence.contains(k) && inp.contains(k)) evidence[k] = inp[k];
        }
        std::optional<int> out_node;
        if (inp.contains("output_node") && inp["output_node"].is_number_integer() &&
            !inp["output_node"].is_boolean()) {
            out_node = inp["output_node"].get<int>();
        }
        bool timed = inp.value("timed", false);

        try {
            EvalResult res = grounded_execute_cpp(g, binding, evidence, out_node, timed);
            json out = {
                {"answer", res.answer},
                {"outputs", res.outputs},
                {"trace", res.trace},
                {"nodes", res.trace},
            };
            if (!res.contract.is_null() && !res.contract.empty()) out["contract"] = res.contract;
            *json_out = dup_string(out.dump());
            return 1;
        } catch (const GuardError &ge) {
            set_error(ge.what());
            *json_out = dup_string(json{{"ok", false}, {"reason", ge.what()}}.dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_validate(const char *graph_json, const char *spec_json,
                           const char *teacher_json, char **evidence_json_out) {
    clear_error();
    if (evidence_json_out) *evidence_json_out = nullptr;
    try {
        if (!graph_json || !spec_json || !evidence_json_out) {
            set_error("Null argument to anpm_grounded_validate");
            return -1;
        }
        json g = json::parse(graph_json);
        if (g.is_object() && !g.contains("nodes") && g.contains("graph") && g["graph"].is_object()) {
            g = g["graph"];
        }
        json spec = json::parse(spec_json);

        std::string target;
        bool allow_ext = false;
        json binding = json::object();
        json evidence = json::object();
        std::optional<json> contract_opt;

        if (spec.is_string()) {
            target = spec.get<std::string>();
        } else if (spec.is_object()) {
            if (spec.contains("binding") && spec["binding"].is_object()) {
                binding = spec["binding"];
            } else {
                binding = spec;
            }
            if (spec.contains("evidence") && spec["evidence"].is_object()) {
                evidence = spec["evidence"];
            } else if (spec.contains("observations") && spec["observations"].is_object()) {
                evidence = spec["observations"];
            } else if (binding.contains("observations") && binding["observations"].is_object()) {
                evidence = binding["observations"];
            }
            for (const char *k : {"quote", "instant", "image", "ocr"}) {
                if (!evidence.contains(k) && spec.contains(k)) evidence[k] = spec[k];
            }
            if (spec.contains("target") && spec["target"].is_string()) {
                target = spec["target"].get<std::string>();
            } else if (spec.contains("format") && spec["format"].is_string()) {
                target = spec["format"].get<std::string>();
                contract_opt = spec;
            } else {
                contract_opt = grounded_contract_cpp(binding);
                if (contract_opt) {
                    if (contract_opt->contains("format") && (*contract_opt)["format"].is_string()) {
                        target = (*contract_opt)["format"].get<std::string>();
                    } else if ((*contract_opt)["domain"] == "basic_math") {
                        allow_ext = true;
                        if ((*contract_opt)["operation"] == "factor_integer_linear_binomial")
                            target = "Factor tuple";
                        else if ((*contract_opt)["operation"] == "count_ordered_independent_choices")
                            target = "Count";
                    }
                }
            }
        } else {
            set_error("spec_json must be a JSON object or string");
            return -1;
        }

        /* Step 1: Structural DAG validation */
        try {
            grounded_validate_dag_cpp(g, target, allow_ext);
        } catch (const GuardError &ge) {
            set_error(ge.what());
            json rej = {{"valid", false}, {"admitted", false}, {"reason", ge.what()}};
            if (contract_opt) rej["contract"] = *contract_opt;
            *evidence_json_out = dup_string(rej.dump());
            return 0;
        }

        json ops = json::array();
        for (const auto &n : g["nodes"]) ops.push_back(n["op"]);

        /* Step 2: Structural-only validation if no teacher_json provided */
        if (!teacher_json || !*teacher_json || std::strcmp(teacher_json, "null") == 0) {
            json out = {{"valid", true}, {"program", ops}, {"target", target}};
            if (contract_opt) out["contract"] = *contract_opt;
            *evidence_json_out = dup_string(out.dump());
            return 1;
        }

        /* Step 3: Full teacher agreement & provenance evidence */
        json tjson = json::parse(teacher_json);
        std::string teacher_answer;
        bool verified = true;
        if (tjson.is_string()) {
            teacher_answer = tjson.get<std::string>();
        } else if (tjson.is_object()) {
            if (tjson.contains("verified") && tjson["verified"].is_boolean()) {
                verified = tjson["verified"].get<bool>();
            }
            if (tjson.contains("answer") && tjson["answer"].is_string()) {
                teacher_answer = tjson["answer"].get<std::string>();
            } else if (tjson.contains("teacher_answer") && tjson["teacher_answer"].is_string()) {
                teacher_answer = tjson["teacher_answer"].get<std::string>();
            }
            if (tjson.contains("evidence") && tjson["evidence"].is_object()) {
                for (auto &[k, v] : tjson["evidence"].items()) evidence[k] = v;
            }
            for (const char *k : {"quote", "instant", "image", "ocr"}) {
                if (!evidence.contains(k) && tjson.contains(k)) evidence[k] = tjson[k];
            }
        } else {
            set_error("teacher_json must be a JSON string, object, or null");
            return -1;
        }

        if (!verified) {
            json rej = {{"valid", false},
                        {"admitted", false},
                        {"reason", "Teacher failed independent answer or artifact checks"}};
            if (contract_opt) rej["contract"] = *contract_opt;
            *evidence_json_out = dup_string(rej.dump());
            return 0;
        }

        try {
            EvalResult cand = grounded_agreement_cpp(binding, g, evidence, teacher_answer);
            std::string sha = to_hex(sha256_sv(teacher_answer));
            json prov = {
                {"source", "Inkling visible answer and teacher-proposed typed DAG"},
                {"teacher_sha256", sha},
                {"validation", "typed wires, external grade, source binding and teacher agreement"},
            };
            json out = {
                {"valid", true},
                {"admitted", true},
                {"reason", "Verified answer and accepted teacher-proposed operand graph"},
                {"contract", contract_opt ? *contract_opt : cand.contract},
                {"program", ops},
                {"graph", g},
                {"provenance", prov},
                {"candidate",
                 {{"answer", cand.answer}, {"nodes", cand.trace}, {"contract", cand.contract}}},
            };
            *evidence_json_out = dup_string(out.dump());
            return 1;
        } catch (const GuardError &ge) {
            set_error(ge.what());
            json rej = {{"valid", false}, {"admitted", false}, {"reason", ge.what()}};
            if (contract_opt) rej["contract"] = *contract_opt;
            *evidence_json_out = dup_string(rej.dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
