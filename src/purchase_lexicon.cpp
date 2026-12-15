#include "purchase_internal.hpp"

#include <openssl/sha.h>
#include <zlib.h>

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <fstream>
#include <limits>
#include <numeric>
#include <queue>
#include <regex>
#include <sstream>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

namespace anpm::purchase_detail {

namespace {

thread_local std::string g_last_error;

constexpr char kB85Alphabet[86] =
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";

constexpr uint8_t kClaimMagic[4] = {'A', 'T', 'C', '1'};
constexpr size_t kClaimHeaderSize = 13;
constexpr size_t kClaimEntrySize = 65;
constexpr size_t kClaimCrcSize = 4;
constexpr uint8_t kClaimLocal = 1;
constexpr uint8_t kClaimAccepted = 2;
constexpr uint8_t kClaimBroad = 1;

uint32_t read_u32le(const uint8_t *p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) |
           (uint32_t(p[3]) << 24);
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

using U128 = unsigned __int128;

constexpr __int128 kI128Max = static_cast<__int128>((~U128(0)) >> 1);
constexpr __int128 kI128Min = -kI128Max - 1;

U128 abs_i128(__int128 v) {
    return v < 0 ? U128(0) - static_cast<U128>(v) : static_cast<U128>(v);
}

U128 gcd_u128(U128 a, U128 b) {
    while (b != 0) {
        U128 r = a % b;
        a = b;
        b = r;
    }
    return a;
}

__int128 checked_add_i128(__int128 a, __int128 b) {
    if ((b > 0 && a > kI128Max - b) || (b < 0 && a < kI128Min - b))
        throw std::overflow_error("Rational integer overflow in addition");
    return a + b;
}

__int128 checked_mul_i128(__int128 a, __int128 b) {
    if (a == 0 || b == 0) return 0;
    bool neg = (a < 0) != (b < 0);
    U128 ua = abs_i128(a);
    U128 ub = abs_i128(b);
    U128 limit = neg ? (static_cast<U128>(kI128Max) + 1) : static_cast<U128>(kI128Max);
    if (ua > limit / ub)
        throw std::overflow_error("Rational integer overflow in multiplication");
    U128 prod = ua * ub;
    if (neg) {
        if (prod == static_cast<U128>(kI128Max) + 1) return kI128Min;
        return -static_cast<__int128>(prod);
    }
    return static_cast<__int128>(prod);
}

__int128 parse_i128_digits(std::string_view s) {
    if (s.empty()) throw std::invalid_argument("Empty integer literal");
    U128 acc = 0;
    const U128 limit = static_cast<U128>(kI128Max);
    for (char c : s) {
        if (c < '0' || c > '9') throw std::invalid_argument("Invalid digit in rational");
        U128 d = static_cast<U128>(c - '0');
        if (acc > (limit - d) / 10)
            throw std::overflow_error("Integer literal overflows 128-bit rational");
        acc = acc * 10 + d;
    }
    return static_cast<__int128>(acc);
}

__int128 pow10_i128(size_t n) {
    __int128 res = 1;
    for (size_t i = 0; i < n; ++i) res = checked_mul_i128(res, 10);
    return res;
}

void write_all_fd(int fd, const void *data, size_t len, const std::string &ctx) {
    const uint8_t *p = static_cast<const uint8_t *>(data);
    size_t done = 0;
    while (done < len) {
        ssize_t n = ::write(fd, p + done, len - done);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0)
            throw std::runtime_error("Failed writing " + ctx + ": " +
                                     std::strerror(n < 0 ? errno : EIO));
        done += static_cast<size_t>(n);
    }
}

/* Format JSON string with Python json.dumps escaping */
void append_py_json_string(std::string &out, std::string_view s, bool ensure_ascii) {
    out.push_back('"');
    auto u32 = utf8_to_u32(s);
    char buf[16];
    for (char32_t cp : u32) {
        switch (cp) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (cp < 0x20) {
                    std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(cp));
                    out += buf;
                } else if (cp < 0x80) {
                    out.push_back(static_cast<char>(cp));
                } else if (!ensure_ascii) {
                    std::u32string one(1, cp);
                    out += u32_to_utf8(one);
                } else if (cp <= 0xFFFF) {
                    std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(cp));
                    out += buf;
                } else {
                    uint32_t v = static_cast<uint32_t>(cp) - 0x10000u;
                    uint32_t hi = 0xD800u + (v >> 10);
                    uint32_t lo = 0xDC00u + (v & 0x3FFu);
                    std::snprintf(buf, sizeof(buf), "\\u%04x\\u%04x", hi, lo);
                    out += buf;
                }
                break;
        }
    }
    out.push_back('"');
}

void dump_py_json_impl(std::string &out, const json &j, bool compact, bool ensure_ascii) {
    if (j.is_null()) {
        out += "null";
    } else if (j.is_boolean()) {
        out += j.get<bool>() ? "true" : "false";
    } else if (j.is_number_integer()) {
        out += std::to_string(j.get<int64_t>());
    } else if (j.is_number_unsigned()) {
        out += std::to_string(j.get<uint64_t>());
    } else if (j.is_number_float()) {
        double d = j.get<double>();
        if (!std::isfinite(d))
            throw std::invalid_argument("Out of range float values are not JSON compliant");
        out += j.dump();
    } else if (j.is_string()) {
        append_py_json_string(out, j.get_ref<const std::string &>(), ensure_ascii);
    } else if (j.is_array()) {
        out.push_back('[');
        for (size_t i = 0; i < j.size(); ++i) {
            if (i > 0) out += compact ? "," : ", ";
            dump_py_json_impl(out, j[i], compact, ensure_ascii);
        }
        out.push_back(']');
    } else if (j.is_object()) {
        out.push_back('{');
        bool first = true;
        for (auto it = j.begin(); it != j.end(); ++it) {
            if (!first) out += compact ? "," : ", ";
            first = false;
            append_py_json_string(out, it.key(), ensure_ascii);
            out += compact ? ":" : ": ";
            dump_py_json_impl(out, it.value(), compact, ensure_ascii);
        }
        out.push_back('}');
    }
}

/* Induced program varint decoder (moc_induced_program.py) */
std::pair<int64_t, size_t> induced_read_uint(const Bytes &data, size_t pos) {
    constexpr int64_t kLimit = (1LL << 31) - 1;
    int64_t value = 0;
    for (int shift = 0; shift < 35; shift += 7) {
        if (pos == data.size()) break;
        uint8_t octet = data[pos++];
        value |= static_cast<int64_t>(octet & 127) << shift;
        if ((octet & 128) == 0) {
            if ((shift && octet == 0) || value > 2 * kLimit) break;
            return {value, pos};
        }
    }
    throw std::invalid_argument("Truncated or noncanonical integer in induced program");
}

int64_t induced_signed(int64_t v) {
    return (v & 1) ? -(v / 2) - 1 : (v / 2);
}

int64_t floor_div_py(int64_t a, int64_t b) {
    int64_t q = a / b;
    int64_t r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) --q;
    return q;
}

int64_t ceil_div_py(int64_t a, int64_t b) {
    return -floor_div_py(-a, b);
}

bool match_word_ci(const std::u32string &hay, size_t pos, const std::u32string &needle) {
    if (pos + needle.size() > hay.size()) return false;
    for (size_t i = 0; i < needle.size(); ++i) {
        char32_t a = hay[pos + i];
        char32_t b = needle[i];
        if (a >= 'A' && a <= 'Z') a += 32;
        if (b >= 'A' && b <= 'Z') b += 32;
        if (a != b) return false;
    }
    return true;
}

bool is_word_cp(char32_t c) {
    return is_unicode_alnum_cp(c) || c == '_';
}

} // namespace

/* ============================================================================
 * Error handling & allocation
 * ============================================================================ */

void clear_error() { g_last_error.clear(); }
void set_error(const std::string &msg) { g_last_error = msg; }
const char *last_error() { return g_last_error.c_str(); }

char *dup_string(std::string_view sv) {
    char *p = static_cast<char *>(std::malloc(sv.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!sv.empty()) std::memcpy(p, sv.data(), sv.size());
    p[sv.size()] = '\0';
    return p;
}

/* ============================================================================
 * UTF-8 / codepoint utilities
 * ============================================================================ */

std::u32string utf8_to_u32(std::string_view s) {
    std::u32string out;
    out.reserve(s.size());
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        char32_t cp = 0;
        size_t len = 1;
        if (c < 0x80) {
            cp = c;
            len = 1;
        } else if ((c & 0xE0) == 0xC0 && i + 1 < s.size()) {
            cp = ((c & 0x1Fu) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3Fu);
            len = 2;
        } else if ((c & 0xF0) == 0xE0 && i + 2 < s.size()) {
            cp = ((c & 0x0Fu) << 12) | ((static_cast<unsigned char>(s[i + 1]) & 0x3Fu) << 6) |
                 (static_cast<unsigned char>(s[i + 2]) & 0x3Fu);
            len = 3;
        } else if ((c & 0xF8) == 0xF0 && i + 3 < s.size()) {
            cp = ((c & 0x07u) << 18) | ((static_cast<unsigned char>(s[i + 1]) & 0x3Fu) << 12) |
                 ((static_cast<unsigned char>(s[i + 2]) & 0x3Fu) << 6) |
                 (static_cast<unsigned char>(s[i + 3]) & 0x3Fu);
            len = 4;
        } else {
            cp = 0xFFFD;
            len = 1;
        }
        out.push_back(cp);
        i += len;
    }
    return out;
}

std::string u32_to_utf8(std::u32string_view s) {
    std::string out;
    out.reserve(s.size());
    for (char32_t cp : s) {
        if (cp < 0x80) {
            out.push_back(static_cast<char>(cp));
        } else if (cp < 0x800) {
            out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        } else if (cp < 0x10000) {
            out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        } else {
            out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        }
    }
    return out;
}

std::vector<size_t> utf8_cp_offsets(std::string_view s) {
    std::vector<size_t> offsets;
    offsets.reserve(s.size() + 1);
    size_t i = 0;
    while (i < s.size()) {
        offsets.push_back(i);
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c < 0x80) i += 1;
        else if ((c & 0xE0) == 0xC0 && i + 1 < s.size()) i += 2;
        else if ((c & 0xF0) == 0xE0 && i + 2 < s.size()) i += 3;
        else if ((c & 0xF8) == 0xF0 && i + 3 < s.size()) i += 4;
        else i += 1;
    }
    offsets.push_back(s.size());
    return offsets;
}

int utf8_cp_len(std::string_view s) {
    return static_cast<int>(utf8_cp_offsets(s).size()) - 1;
}

std::string cp_slice(std::string_view s, const std::vector<size_t> &offsets,
                     int cp_start, int cp_end) {
    int n = static_cast<int>(offsets.size()) - 1;
    if (cp_start < 0) cp_start = 0;
    if (cp_end > n) cp_end = n;
    if (cp_start >= cp_end) return {};
    return std::string(s.substr(offsets[cp_start], offsets[cp_end] - offsets[cp_start]));
}

std::string cp_slice(std::string_view s, int cp_start, int cp_end) {
    auto offsets = utf8_cp_offsets(s);
    return cp_slice(s, offsets, cp_start, cp_end);
}

int byte_to_cp(const std::vector<size_t> &offsets, size_t byte_pos) {
    auto it = std::lower_bound(offsets.begin(), offsets.end(), byte_pos);
    return static_cast<int>(it - offsets.begin());
}

std::string ascii_lower(std::string_view s) {
    std::string out(s);
    for (char &c : out) {
        if (c >= 'A' && c <= 'Z') c = static_cast<char>(c + 32);
    }
    return out;
}

std::string utf8_casefold(std::string_view s) {
    auto u = utf8_to_u32(s);
    std::u32string out;
    out.reserve(u.size());
    for (char32_t c : u) {
        if (c >= 'A' && c <= 'Z') out.push_back(c + 32);
        else if (c == 0x00DF) { out.push_back('s'); out.push_back('s'); }
        else if ((c >= 0x00C0 && c <= 0x00D6) || (c >= 0x00D8 && c <= 0x00DE)) out.push_back(c + 32);
        else out.push_back(c);
    }
    return u32_to_utf8(out);
}

bool is_unicode_space_cp(char32_t c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v' ||
           c == 0x00A0 || (c >= 0x2000 && c <= 0x200A) || c == 0x202F || c == 0x205F || c == 0x3000;
}

bool is_unicode_alpha_cp(char32_t c) {
    if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')) return true;
    if ((c >= 0x00C0 && c <= 0x00D6) || (c >= 0x00D8 && c <= 0x00F6) ||
        (c >= 0x00F8 && c <= 0x024F))
        return true;
    return false;
}

bool is_unicode_alnum_cp(char32_t c) {
    return (c >= '0' && c <= '9') || is_unicode_alpha_cp(c);
}

bool is_ascii_str(std::string_view s) {
    for (unsigned char c : s) {
        if (c >= 0x80) return false;
    }
    return true;
}

bool is_ascii_alpha(std::string_view s) {
    if (s.empty()) return false;
    for (unsigned char c : s) {
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'))) return false;
    }
    return true;
}

bool is_ascii_digits(std::string_view s) {
    if (s.empty()) return false;
    for (unsigned char c : s) {
        if (!(c >= '0' && c <= '9')) return false;
    }
    return true;
}

bool is_unicode_alpha_str(std::string_view s) {
    auto u = utf8_to_u32(s);
    if (u.empty()) return false;
    for (char32_t c : u) {
        if (!is_unicode_alpha_cp(c)) return false;
    }
    return true;
}

std::string trim_ws(std::string_view s) {
    auto u = utf8_to_u32(s);
    size_t a = 0, b = u.size();
    while (a < b && is_unicode_space_cp(u[a])) ++a;
    while (b > a && is_unicode_space_cp(u[b - 1])) --b;
    return u32_to_utf8(std::u32string_view(u.data() + a, b - a));
}

std::string collapse_ws(std::string_view s) {
    auto parts = split_ws(s);
    return join_vec(parts, " ");
}

std::string strip_chars(std::string_view s, std::string_view chars) {
    size_t a = 0, b = s.size();
    while (a < b && chars.find(s[a]) != std::string_view::npos) ++a;
    while (b > a && chars.find(s[b - 1]) != std::string_view::npos) --b;
    return std::string(s.substr(a, b - a));
}

std::string rstrip_chars(std::string_view s, std::string_view chars) {
    size_t b = s.size();
    while (b > 0 && chars.find(s[b - 1]) != std::string_view::npos) --b;
    return std::string(s.substr(0, b));
}

std::string lstrip_chars(std::string_view s, std::string_view chars) {
    size_t a = 0;
    while (a < s.size() && chars.find(s[a]) != std::string_view::npos) ++a;
    return std::string(s.substr(a));
}

std::string capitalize_first(std::string_view s) {
    if (s.empty()) return {};
    std::string out = ascii_lower(s);
    if (out[0] >= 'a' && out[0] <= 'z') out[0] = static_cast<char>(out[0] - 32);
    return out;
}

std::vector<std::string> split_ws(std::string_view s) {
    auto u = utf8_to_u32(s);
    std::vector<std::string> out;
    size_t i = 0;
    while (i < u.size()) {
        while (i < u.size() && is_unicode_space_cp(u[i])) ++i;
        size_t start = i;
        while (i < u.size() && !is_unicode_space_cp(u[i])) ++i;
        if (i > start) out.push_back(u32_to_utf8(std::u32string_view(u.data() + start, i - start)));
    }
    return out;
}

std::string join_vec(const std::vector<std::string> &v, std::string_view sep) {
    std::string out;
    for (size_t i = 0; i < v.size(); ++i) {
        if (i > 0) out += sep;
        out += v[i];
    }
    return out;
}

std::string replace_all(std::string_view s, std::string_view from, std::string_view to) {
    if (from.empty()) return std::string(s);
    std::string out;
    size_t pos = 0;
    while (true) {
        size_t hit = s.find(from, pos);
        if (hit == std::string_view::npos) {
            out.append(s.substr(pos));
            break;
        }
        out.append(s.substr(pos, hit - pos));
        out.append(to);
        pos = hit + from.size();
    }
    return out;
}

std::string replace_quotes_ascii(std::string_view s) {
    std::string out = replace_all(s, "\xE2\x80\x99", "'");
    out = replace_all(out, "\xE2\x80\x98", "'");
    return out;
}

/* ============================================================================
 * Exact Rational Arithmetic
 * ============================================================================ */

std::string i128_to_string(__int128 v) {
    if (v == 0) return "0";
    bool neg = v < 0;
    U128 u = abs_i128(v);
    std::string s;
    while (u > 0) {
        s.push_back(static_cast<char>('0' + static_cast<int>(u % 10)));
        u /= 10;
    }
    if (neg) s.push_back('-');
    std::reverse(s.begin(), s.end());
    return s;
}

Rat::Rat(int64_t n) : num(n), den(1) {}

Rat::Rat(__int128 n, __int128 d) : num(n), den(d) { normalize(); }

void Rat::normalize() {
    if (den == 0) throw std::invalid_argument("Division by zero in Rational");
    if (num == 0) {
        den = 1;
        return;
    }
    if (den < 0) {
        if (num == kI128Min || den == kI128Min)
            throw std::overflow_error("Rational negation overflow");
        num = -num;
        den = -den;
    }
    U128 g = gcd_u128(abs_i128(num), static_cast<U128>(den));
    if (g > 1) {
        num /= static_cast<__int128>(g);
        den /= static_cast<__int128>(g);
    }
}

Rat Rat::parse(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (s.empty()) throw std::invalid_argument("Empty rational string");
    size_t slash = s.find('/');
    if (slash != std::string::npos) {
        Rat a = parse(std::string_view(s).substr(0, slash));
        Rat b = parse(std::string_view(s).substr(slash + 1));
        return a / b;
    }
    bool neg = false;
    size_t pos = 0;
    if (s[pos] == '+') {
        ++pos;
    } else if (s[pos] == '-') {
        neg = true;
        ++pos;
    }
    if (pos >= s.size()) throw std::invalid_argument("Invalid rational literal");
    std::string_view body(s.data() + pos, s.size() - pos);
    size_t dot = body.find('.');
    __int128 n = 0;
    __int128 d = 1;
    if (dot == std::string_view::npos) {
        n = parse_i128_digits(body);
    } else {
        std::string_view whole = body.substr(0, dot);
        std::string_view frac = body.substr(dot + 1);
        if (whole.empty() && frac.empty())
            throw std::invalid_argument("Invalid decimal rational");
        if (frac.find('.') != std::string_view::npos)
            throw std::invalid_argument("Multiple decimal points in rational");
        std::string combined;
        combined.reserve(whole.size() + frac.size());
        combined.append(whole);
        combined.append(frac);
        n = parse_i128_digits(combined);
        d = pow10_i128(frac.size());
    }
    if (neg) n = -n;
    return Rat(n, d);
}

Rat Rat::from_json(const json &v) {
    if (v.is_number_integer()) return Rat(v.get<int64_t>());
    if (v.is_number_unsigned()) {
        uint64_t u = v.get<uint64_t>();
        return Rat(static_cast<__int128>(u), 1);
    }
    if (v.is_number_float()) {
        double d = v.get<double>();
        if (!std::isfinite(d)) throw std::invalid_argument("Non-finite float in rational");
        char buf[64];
        std::snprintf(buf, sizeof(buf), "%.15g", d);
        return parse(buf);
    }
    if (v.is_string()) return parse(v.get_ref<const std::string &>());
    throw std::invalid_argument("Unsupported JSON type for Rational");
}

int64_t Rat::to_int64() const {
    if (den != 1) throw std::invalid_argument("Rational is not an integer");
    if (num < std::numeric_limits<int64_t>::min() || num > std::numeric_limits<int64_t>::max())
        throw std::overflow_error("Rational integer out of int64 range");
    return static_cast<int64_t>(num);
}

std::string Rat::num_str() const { return i128_to_string(num); }
std::string Rat::den_str() const { return i128_to_string(den); }

std::string Rat::to_string() const {
    if (den == 1) return num_str();
    return num_str() + "/" + den_str();
}

Rat Rat::operator-() const {
    if (num == kI128Min) throw std::overflow_error("Rational negation overflow");
    return Rat(-num, den);
}

Rat Rat::operator+(const Rat &o) const {
    U128 g = gcd_u128(static_cast<U128>(den), static_cast<U128>(o.den));
    __int128 d1 = den / static_cast<__int128>(g);
    __int128 d2 = o.den / static_cast<__int128>(g);
    __int128 n = checked_add_i128(checked_mul_i128(num, d2), checked_mul_i128(o.num, d1));
    __int128 d = checked_mul_i128(d1, o.den);
    return Rat(n, d);
}

Rat Rat::operator-(const Rat &o) const { return *this + (-o); }

Rat Rat::operator*(const Rat &o) const {
    if (num == 0 || o.num == 0) return Rat(0);
    U128 g1 = gcd_u128(abs_i128(num), static_cast<U128>(o.den));
    U128 g2 = gcd_u128(abs_i128(o.num), static_cast<U128>(den));
    __int128 n = checked_mul_i128(num / static_cast<__int128>(g1),
                                  o.num / static_cast<__int128>(g2));
    __int128 d = checked_mul_i128(den / static_cast<__int128>(g2),
                                  o.den / static_cast<__int128>(g1));
    return Rat(n, d);
}

Rat Rat::operator/(const Rat &o) const {
    if (o.num == 0) throw std::invalid_argument("Division by zero");
    return *this * Rat(o.den, o.num);
}

bool Rat::operator<(const Rat &o) const {
    if (den == o.den) return num < o.num;
    return checked_mul_i128(num, o.den) < checked_mul_i128(o.num, den);
}

/* ============================================================================
 * Hashing, JSON, Base85 (RFC 1924), Zlib
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len) {
    Digest out{};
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
        out.push_back(kDigits[data[i] & 0x0F]);
    }
    return out;
}

std::string sha256_hex(std::string_view sv) {
    auto d = sha256_bytes(sv.data(), sv.size());
    return to_hex(d.data(), d.size());
}

std::string sha256_hex_bytes(const Bytes &b) {
    auto d = sha256_bytes(b.data(), b.size());
    return to_hex(d.data(), d.size());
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
        int hi = nib(hex[i]);
        int lo = nib(hex[i + 1]);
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

std::string py_json_dumps(const json &j, bool compact, bool ensure_ascii) {
    check_finite_json(j);
    std::string out;
    dump_py_json_impl(out, j, compact, ensure_ascii);
    return out;
}

std::string contract_id_cpp(const json &contract) {
    std::string raw = canonical_json(contract);
    char hex[65]{};
    if (anpm_contract_id(raw.c_str(), hex) != 1) {
        return sha256_hex(raw);
    }
    return std::string(hex);
}

std::string b85_encode(const uint8_t *data, size_t len) {
    std::string out;
    if (len == 0) return out;
    out.reserve(((len + 3) / 4) * 5);
    size_t i = 0;
    while (i < len) {
        size_t rem = len - i;
        size_t chunk = std::min<size_t>(4, rem);
        uint32_t v = 0;
        for (size_t j = 0; j < 4; ++j) {
            v = (v << 8) | (j < chunk ? data[i + j] : 0u);
        }
        char enc[5];
        for (int k = 4; k >= 0; --k) {
            enc[k] = kB85Alphabet[v % 85u];
            v /= 85u;
        }
        size_t emit = (chunk == 4) ? 5 : (chunk + 1);
        out.append(enc, emit);
        i += chunk;
    }
    return out;
}

Bytes b85_decode(std::string_view s) {
    static const std::array<int8_t, 256> kMap = []() {
        std::array<int8_t, 256> m;
        m.fill(-1);
        for (int i = 0; i < 85; ++i) {
            m[static_cast<unsigned char>(kB85Alphabet[i])] = static_cast<int8_t>(i);
        }
        return m;
    }();
    if (s.empty()) return {};
    size_t rem = s.size() % 5;
    if (rem == 1) throw std::invalid_argument("Invalid base85 length");
    size_t padding = (5 - rem) % 5;
    std::string padded(s);
    padded.append(padding, '~');
    Bytes out;
    out.reserve((padded.size() / 5) * 4);
    for (size_t i = 0; i < padded.size(); i += 5) {
        uint64_t acc = 0;
        for (size_t j = 0; j < 5; ++j) {
            int8_t d = kMap[static_cast<unsigned char>(padded[i + j])];
            if (d < 0) throw std::invalid_argument("Invalid base85 character");
            acc = acc * 85u + static_cast<uint64_t>(d);
        }
        if (acc > 0xFFFFFFFFULL) throw std::invalid_argument("Base85 overflow");
        uint32_t v = static_cast<uint32_t>(acc);
        out.push_back(static_cast<uint8_t>((v >> 24) & 0xFF));
        out.push_back(static_cast<uint8_t>((v >> 16) & 0xFF));
        out.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
        out.push_back(static_cast<uint8_t>(v & 0xFF));
    }
    if (padding > 0) out.resize(out.size() - padding);
    return out;
}

Bytes zlib_compress_9(const uint8_t *data, size_t len) {
    uLongf dest_len = ::compressBound(static_cast<uLong>(len));
    Bytes out(dest_len);
    int rc = ::compress2(out.data(), &dest_len, data, static_cast<uLong>(len), 9);
    if (rc != Z_OK) throw std::runtime_error("zlib compress failed");
    out.resize(dest_len);
    return out;
}

Bytes zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_len) {
    z_stream strm{};
    if (::inflateInit(&strm) != Z_OK) throw std::runtime_error("zlib inflateInit failed");
    Bytes out;
    size_t cap = std::min<size_t>(std::max<size_t>(len * 4, 256), max_len);
    out.resize(cap);
    strm.next_in = const_cast<Bytef *>(reinterpret_cast<const Bytef *>(data));
    strm.avail_in = static_cast<uInt>(len);
    size_t total = 0;
    int rc = Z_OK;
    while (true) {
        if (total == out.size()) {
            if (out.size() >= max_len) {
                // Probe 1 extra byte to distinguish exact fit vs overflow
                uint8_t probe = 0;
                strm.next_out = &probe;
                strm.avail_out = 1;
                rc = ::inflate(&strm, Z_NO_FLUSH);
                ::inflateEnd(&strm);
                if (rc == Z_STREAM_END && strm.avail_out == 1 && strm.avail_in == 0) {
                    return out;
                }
                throw std::invalid_argument("Oversized or trailing zlib stream");
            }
            size_t next_cap = std::min<size_t>(max_len, out.size() * 2);
            out.resize(next_cap);
        }
        strm.next_out = out.data() + total;
        strm.avail_out = static_cast<uInt>(out.size() - total);
        rc = ::inflate(&strm, Z_NO_FLUSH);
        total = out.size() - strm.avail_out;
        if (rc == Z_STREAM_END) {
            bool trailing = (strm.avail_in != 0);
            ::inflateEnd(&strm);
            if (trailing) throw std::invalid_argument("Trailing unused data in zlib stream");
            out.resize(total);
            return out;
        }
        if (rc != Z_OK) {
            ::inflateEnd(&strm);
            throw std::invalid_argument("Corrupt or truncated zlib stream");
        }
    }
}

/* ============================================================================
 * Filesystem, Locking, Store, Teacher Client
 * ============================================================================ */

fs::path expand_and_resolve(std::string_view raw) {
    if (raw.empty()) throw std::invalid_argument("Empty path");
    std::string s(raw);
    if (s[0] == '~' && (s.size() == 1 || s[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home && *home) s = std::string(home) + s.substr(1);
    }
    std::error_code ec;
    fs::path abs = fs::absolute(fs::path(s), ec);
    if (ec) throw std::runtime_error("Cannot resolve path: " + ec.message());
    fs::path resolved = fs::weakly_canonical(abs, ec);
    if (ec) return abs;
    return resolved;
}

void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return;
    ::fsync(fd);
    ::close(fd);
}

void ensure_dir(const fs::path &dir) {
    if (dir.empty()) return;
    std::error_code ec;
    if (fs::is_directory(dir, ec)) return;
    fs::create_directories(dir, ec);
    if (ec && !fs::is_directory(dir))
        throw std::runtime_error("Cannot create directory " + dir.string() + ": " + ec.message());
}

void atomic_write_bytes(const fs::path &target, const uint8_t *data, size_t len) {
    ensure_dir(target.parent_path());
    std::string tmpl = (target.parent_path() / (target.filename().string() + ".tmp.XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkostemp(buf.data(), O_CLOEXEC);
    if (fd < 0)
        throw std::runtime_error("Cannot create temp file for " + target.string());
    fs::path tmp_path(buf.data());
    try {
        write_all_fd(fd, data, len, tmp_path.string());
        if (::fsync(fd) != 0) throw std::runtime_error("fsync failed for " + tmp_path.string());
        if (::close(fd) != 0) {
            fd = -1;
            throw std::runtime_error("close failed for " + tmp_path.string());
        }
        fd = -1;
        if (::rename(tmp_path.c_str(), target.c_str()) != 0)
            throw std::runtime_error("rename failed to " + target.string());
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
    atomic_write_bytes(target, reinterpret_cast<const uint8_t *>(text.data()), text.size());
}

Bytes read_file_bytes(const fs::path &p, bool &found) {
    int fd = ::open(p.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        if (errno == ENOENT) {
            found = false;
            return {};
        }
        throw std::runtime_error("Cannot open " + p.string() + ": " + std::strerror(errno));
    }
    found = true;
    struct stat st {};
    if (::fstat(fd, &st) != 0) {
        int e = errno;
        ::close(fd);
        throw std::runtime_error("Cannot stat " + p.string() + ": " + std::strerror(e));
    }
    Bytes out(static_cast<size_t>(st.st_size));
    size_t pos = 0;
    while (pos < out.size()) {
        ssize_t n = ::read(fd, out.data() + pos, out.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int e = n < 0 ? errno : EIO;
            ::close(fd);
            throw std::runtime_error("Read failed for " + p.string() + ": " + std::strerror(e));
        }
        pos += static_cast<size_t>(n);
    }
    ::close(fd);
    return out;
}

json read_json_file(const fs::path &p) {
    bool found = false;
    auto bytes = read_file_bytes(p, found);
    if (!found) throw std::runtime_error("File not found: " + p.string());
    return json::parse(bytes.begin(), bytes.end());
}

FileLock::FileLock(const fs::path &lock_path, bool blocking) {
    ensure_dir(lock_path.parent_path());
    fd = ::open(lock_path.c_str(), O_CREAT | O_APPEND | O_WRONLY | O_CLOEXEC, 0644);
    if (fd < 0) throw std::runtime_error("Cannot open lock " + lock_path.string());
    int op = LOCK_EX | (blocking ? 0 : LOCK_NB);
    while (::flock(fd, op) != 0) {
        if (errno == EINTR) continue;
        if (!blocking && errno == EWOULDBLOCK) {
            locked = false;
            return;
        }
        int e = errno;
        ::close(fd);
        fd = -1;
        throw std::runtime_error("Cannot lock " + lock_path.string() + ": " + std::strerror(e));
    }
    locked = true;
}

FileLock::~FileLock() {
    if (fd >= 0) {
        if (locked) ::flock(fd, LOCK_UN);
        ::close(fd);
    }
}

StoreGuard::StoreGuard(const fs::path &store_dir, uint64_t budget_bytes) : dir(store_dir) {
    handle = anpm_store_open(dir.c_str(), budget_bytes, "always", 16, nullptr, nullptr);
    if (!handle) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "Failed to open ANPM store");
    }
}

StoreGuard::~StoreGuard() {
    if (handle) anpm_store_close(handle);
}

std::optional<json> store_lookup_execution(anpm_store *store, const json &contract) {
    std::string raw = canonical_json(contract);
    char *out = nullptr;
    int rc = anpm_store_lookup_execution(store, raw.c_str(), &out);
    if (rc < 0) {
        const char *e = anpm_store_last_error();
        throw std::runtime_error(e && *e ? e : "store_lookup_execution failed");
    }
    if (rc == 0 || !out) return std::nullopt;
    std::string s(out);
    anpm_store_free(out);
    return json::parse(s);
}

std::optional<json> store_lookup_execution_id(anpm_store *store, const std::string &hex_id) {
    char *out = nullptr;
    int rc = anpm_store_lookup_execution_id(store, hex_id.c_str(), &out);
    if (rc < 0) {
        const char *e = anpm_store_last_error();
        throw std::runtime_error(e && *e ? e : "store_lookup_execution_id failed");
    }
    if (rc == 0 || !out) return std::nullopt;
    std::string s(out);
    anpm_store_free(out);
    return json::parse(s);
}

json store_records(anpm_store *store, bool include_evidence) {
    char *out = nullptr;
    int rc = anpm_store_records(store, include_evidence ? 1 : 0, &out);
    if (rc < 0 || !out) {
        const char *e = anpm_store_last_error();
        throw std::runtime_error(e && *e ? e : "store_records failed");
    }
    std::string s(out);
    anpm_store_free(out);
    return json::parse(s);
}

json store_admit(anpm_store *store, const json &contract, const json &program,
                 const json &evidence) {
    std::string c = canonical_json(contract);
    std::string p = canonical_json(program);
    std::string e = canonical_json(evidence);
    char *out = nullptr;
    int rc = anpm_store_admit(store, c.c_str(), p.c_str(), e.c_str(), nullptr, &out);
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "store_admit failed");
    }
    json res = json::object();
    if (out) {
        res = json::parse(out);
        anpm_store_free(out);
    }
    return res;
}

void link_remember(const fs::path &store_dir, const json &parent_contract,
                   const std::string &role, const json &target_contract,
                   const std::string &input_type, const std::string &output_type) {
    std::string pc = canonical_json(parent_contract);
    std::string tc = canonical_json(target_contract);
    char *out = nullptr;
    int rc = anpm_link_remember(store_dir.c_str(), pc.c_str(), role.c_str(), tc.c_str(),
                                input_type.c_str(), output_type.c_str(),
                                nullptr, nullptr, nullptr, &out);
    if (out) anpm_store_free(out);
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_link_remember failed");
    }
}

void require_headroom_cpp() {
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(10, 1, &out);
    std::string msg;
    if (out) {
        msg = out;
        anpm_store_free(out);
    }
    if (rc == 0) {
        throw std::runtime_error("Insufficient physical RAM headroom: " + msg);
    }
    if (rc < 0) {
        throw std::runtime_error("RAM headroom check failed: " + msg);
    }
}

bool teaching_claim_active(const fs::path &store_dir, const std::string &domain,
                           const std::string &relation, const std::string &source_id) {
    std::string claim_id = sha256_hex(canonical_json(json::array({domain, relation})));
    fs::path idx_path = store_dir / "teaching-v1" / "claims" / claim_id / "index.bin";
    bool found = false;
    auto payload = read_file_bytes(idx_path, found);
    if (!found) return false;
    if (payload.size() < kClaimHeaderSize + kClaimCrcSize) return false;
    if (std::memcmp(payload.data(), kClaimMagic, 4) != 0) return false;
    uint8_t flags = payload[4];
    uint32_t count = read_u32le(payload.data() + 5);
    uint32_t known = read_u32le(payload.data() + 9);
    uint64_t expected = static_cast<uint64_t>(kClaimHeaderSize) +
                        static_cast<uint64_t>(count) * kClaimEntrySize + kClaimCrcSize;
    if (flags > 2 || known > count || payload.size() != expected) return false;
    uint32_t stored_crc = read_u32le(payload.data() + payload.size() - kClaimCrcSize);
    if (stored_crc != crc32_bytes(payload.data(), payload.size() - kClaimCrcSize)) return false;

    Digest src_hash = sha256_bytes(canonical_json(json(source_id)).data(),
                                   canonical_json(json(source_id)).size());
    const uint8_t *entries = payload.data() + kClaimHeaderSize;
    uint32_t lo = 0, hi = count;
    while (lo < hi) {
        uint32_t mid = lo + (hi - lo) / 2;
        const uint8_t *e = entries + static_cast<size_t>(mid) * kClaimEntrySize;
        if (std::memcmp(e, src_hash.data(), 32) < 0) lo = mid + 1;
        else hi = mid;
    }
    if (lo < count) {
        const uint8_t *e = entries + static_cast<size_t>(lo) * kClaimEntrySize;
        if (std::memcmp(e, src_hash.data(), 32) == 0) {
            uint8_t outcome = e[32];
            return outcome == kClaimLocal || outcome == kClaimAccepted;
        }
    }
    return flags == kClaimBroad;
}

int64_t induced_program_evaluate(const Bytes &data, int64_t value) {
    constexpr int64_t kLimit = (1LL << 31) - 1;
    if (data.size() < 3 || data.size() > 18)
        throw std::invalid_argument("An induced program must be between 3 and 18 packed bytes");
    if ((data[0] >> 4) != 1)
        throw std::invalid_argument("Unsupported or damaged induced program");
    uint8_t opcode = data[0] & 7u;
    bool shifted = (data[0] & 8u) != 0;
    auto [low, pos1] = induced_read_uint(data, 1);
    auto [span, pos2] = induced_read_uint(data, pos1);
    size_t pos = pos2;
    int64_t high = low + span;
    if (low < 0 || high > kLimit || (high - low + 1) < 5 || (high - low + 1) > 4096)
        throw std::invalid_argument("Invalid induced program domain");
    int64_t factor = 1;
    int64_t offset = 0;
    int op_kind = 2; // AFFINE
    if (opcode == 0) { // IDENTITY
        op_kind = 2; factor = 1; offset = 0;
    } else if (opcode == 1) { // CONSTANT
        auto [val, np] = induced_read_uint(data, pos);
        pos = np;
        op_kind = 2; factor = 0; offset = val;
    } else if (opcode == 2 || opcode == 3 || opcode == 4) {
        auto [raw_f, np] = induced_read_uint(data, pos);
        pos = np;
        if (opcode == 2) {
            factor = induced_signed(raw_f);
            if (factor < -32 || factor > 32)
                throw std::invalid_argument("Invalid multiplier in induced program");
        } else {
            factor = raw_f;
            if (factor < 2 || factor > 32)
                throw std::invalid_argument("Invalid divisor in induced program");
        }
        if (shifted) {
            auto [raw_o, np2] = induced_read_uint(data, pos);
            pos = np2;
            offset = induced_signed(raw_o);
        }
        op_kind = opcode;
    } else {
        throw std::invalid_argument("Unknown induced opcode");
    }
    if (pos != data.size())
        throw std::invalid_argument("Noncanonical induced program length");
    auto apply = [&](int64_t x) -> int64_t {
        if (op_kind == 3) return floor_div_py(x, factor) + offset;
        if (op_kind == 4) return ceil_div_py(x, factor) + offset;
        return x * factor + offset;
    };
    int64_t y_lo = apply(low), y_hi = apply(high);
    if (y_lo < 0 || y_lo > kLimit || y_hi < 0 || y_hi > kLimit)
        throw std::invalid_argument("Out-of-range induced program");
    if (value < low || value > high)
        throw std::invalid_argument("Input outside the verified integer domain");
    return apply(value);
}

std::vector<json> induced_active_records(const fs::path &store_dir, anpm_store *store) {
    std::vector<json> records;
    fs::path cat_path = store_dir / "example-induction-v1" / "catalog.json";
    std::error_code ec;
    if (!fs::is_regular_file(cat_path, ec)) return records;
    json cat = read_json_file(cat_path);
    if (!cat.is_object() || !cat.contains("records") || !cat["records"].is_object()) return records;
    for (auto it = cat["records"].begin(); it != cat["records"].end(); ++it) {
        const std::string &graph_id = it.key();
        const json &meta = it.value();
        if (!meta.is_object()) continue;
        if (meta.value("verification", "") != "quoted-counts-v2") continue;
        auto binary = store_lookup_execution_id(store, graph_id);
        if (!binary.has_value() || !binary->contains("program") || !(*binary)["program"].is_array() ||
            (*binary)["program"].size() != 2)
            continue;
        std::string source_id = meta.value("source_id", "");
        if (!teaching_claim_active(store_dir, "verified-example-induction", graph_id, source_id))
            continue;
        std::string prog_src = (*binary)["program"][0].is_string()
                                   ? (*binary)["program"][0].get<std::string>()
                                   : "";
        std::string prog_hex = (*binary)["program"][1].is_string()
                                   ? (*binary)["program"][1].get<std::string>()
                                   : "";
        Bytes prog_bytes;
        if (prog_src != source_id || !from_hex(prog_hex, prog_bytes)) continue;
        if (sha256_hex_bytes(prog_bytes) != meta.value("code_sha256", "")) continue;
        json rec = meta;
        rec["id"] = graph_id;
        rec["program_hex"] = prog_hex;
        records.push_back(std::move(rec));
    }
    return records;
}

/* ============================================================================
 * TeacherClient
 * ============================================================================ */

json schema_string() { return json{{"type", "string"}}; }
json schema_integer() { return json{{"type", "integer"}}; }

json schema_enum(const std::vector<std::string> &values) {
    return json{{"type", "string"}, {"enum", values}};
}

json schema_obj(const std::vector<std::pair<std::string, json>> &props) {
    json p = json::object();
    json req = json::array();
    for (const auto &[k, v] : props) {
        p[k] = v;
        req.push_back(k);
    }
    return json{
        {"type", "object"},
        {"properties", std::move(p)},
        {"required", std::move(req)},
        {"additionalProperties", false},
    };
}

json TeacherClient::teacher_configuration() const {
    if (identity_override.has_value()) return *identity_override;
    if (cb) {
        json req = {{"kind", "config"}};
        char *resp = nullptr;
        char *err = nullptr;
        int rc = cb(ctx, req.dump().c_str(), &resp, &err);
        if (err) std::free(err);
        if (rc == 1 && resp) {
            std::string s(resp);
            std::free(resp);
            return json::parse(s);
        }
        if (resp) std::free(resp);
    }
    char *cfg = nullptr;
    if (anpm_teacher_configuration(&cfg) == 1 && cfg) {
        std::string s(cfg);
        anpm_transport_free(cfg);
        return json::parse(s);
    }
    if (cfg) anpm_transport_free(cfg);
    return json{{"adapter", "native"}, {"model", "default"}};
}

json TeacherClient::request_teacher(const json &messages, int max_tokens,
                                    const std::optional<json> &response_schema,
                                    const std::string &kind,
                                    const std::string &folder,
                                    const std::string &name) const {
    if (cb) {
        json req = {
            {"kind", kind},
            {"folder", folder},
            {"name", name},
            {"messages", messages},
            {"max_tokens", max_tokens},
            {"response_schema", response_schema.has_value() ? *response_schema : json(nullptr)},
        };
        char *resp = nullptr;
        char *err = nullptr;
        int rc = cb(ctx, req.dump().c_str(), &resp, &err);
        if (rc != 1 || !resp) {
            std::string msg = (err && *err) ? std::string(err) : "Teacher callback failed";
            if (err) std::free(err);
            if (resp) std::free(resp);
            throw std::runtime_error(msg);
        }
        if (err) std::free(err);
        std::string s(resp);
        std::free(resp);
        json parsed = json::parse(s);
        if (!parsed.contains("finish_reason")) parsed["finish_reason"] = "eos";
        if (!parsed.contains("teacher_identity")) parsed["teacher_identity"] = teacher_configuration();
        if (parsed.contains("structured") && !parsed.contains("answer")) {
            parsed["answer"] = parsed["structured"].dump();
        } else if (response_schema.has_value() && parsed.contains("answer") &&
                   parsed["answer"].is_string() && !parsed.contains("structured")) {
            parsed["structured"] = json::parse(parsed["answer"].get<std::string>());
        }
        if (!parsed.contains("usage")) parsed["usage"] = json::object();
        if (!parsed.contains("elapsed_ms")) parsed["elapsed_ms"] = 0;
        return parsed;
    }
    if (!skip_headroom) require_headroom_cpp();
    json req = {
        {"messages", messages},
        {"max_tokens", max_tokens},
        {"require_messages", true},
    };
    if (response_schema.has_value()) req["response_schema"] = *response_schema;
    char *resp = nullptr;
    char *inc = nullptr;
    int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp, &inc);
    if (rc == 1 && resp) {
        std::string s(resp);
        anpm_transport_free(resp);
        if (inc) anpm_transport_free(inc);
        return json::parse(s);
    }
    if (resp) anpm_transport_free(resp);
    if (inc) anpm_transport_free(inc);
    const char *e = anpm_transport_last_error();
    throw std::runtime_error(e && *e ? e : "anpm_teacher_complete failed");
}

std::pair<std::string, json> TeacherClient::guard_call(const fs::path &folder,
                                                       const std::string &name,
                                                       const std::string &instruction,
                                                       const std::string &prompt,
                                                       const json &schema) const {
    ensure_dir(folder);
    fs::path path = folder / (name + ".json");
    json receipt;
    std::error_code ec;
    if (fs::exists(path, ec)) {
        receipt = read_json_file(path);
        if (receipt.value("instruction", "") != instruction ||
            receipt.value("prompt", "") != prompt || receipt.value("schema", json()) != schema) {
            throw std::invalid_argument(
                "Guard training receipt belongs to a different prompt or schema.");
        }
    } else {
        if (!cb && !skip_headroom) require_headroom_cpp();
        json messages = json::array({
            {{"role", "system"}, {"content", instruction}},
            {{"role", "user"}, {"content", prompt}},
        });
        json answer = request_teacher(messages, 410, schema, "structured", folder.string(), name);
        if (answer.value("finish_reason", "") != "eos" ||
            !answer.contains("id") || !answer["id"].is_string() ||
            answer["id"].get<std::string>().empty()) {
            throw std::invalid_argument(answer.value("finish_reason", "incomplete"));
        }
        receipt = {
            {"instruction", instruction},
            {"prompt", prompt},
            {"schema", schema},
            {"native", answer},
        };
        save_json_atomic(path, receipt);
    }
    const json &a = receipt.at("native");
    json identity = a.value("teacher_identity", json::object());
    json required = teacher_configuration();
    if (required.is_object()) {
        for (auto it = required.begin(); it != required.end(); ++it) {
            if (!it.value().is_null() && identity.value(it.key(), json()) != it.value()) {
                throw std::invalid_argument("Cached guard statement belongs to a different teacher.");
            }
        }
    }
    std::string id = a.at("id").get<std::string>();
    json parsed = json::parse(a.at("answer").get<std::string>());
    return {id, parsed};
}

json TeacherClient::observe_structured(const fs::path &job, const std::string &name,
                                       const json &messages, const json &schema,
                                       const json &identity, bool existing_only) const {
    ensure_dir(job);
    json expected = {{"messages", messages}, {"schema", schema}};
    fs::path qpath = job / (name + "-query.json");
    fs::path rpath = job / (name + ".json");
    std::error_code ec;
    if (existing_only && !(fs::is_regular_file(qpath, ec) && fs::is_regular_file(rpath, ec))) {
        throw std::invalid_argument(
            "Offline requalification requires the original query and response");
    }
    if (fs::is_regular_file(qpath, ec)) {
        if (read_json_file(qpath) != expected)
            throw std::invalid_argument("A saved teaching query differs from the current attempt");
    } else {
        save_json_atomic(qpath, expected);
    }
    if (!fs::is_regular_file(rpath, ec)) {
        if (!cb && !skip_headroom) require_headroom_cpp();
        if (teacher_configuration() != identity)
            throw std::invalid_argument("The active teacher differs from the pinned discovery lesson");
        json raw = request_teacher(messages, 900, schema, "structured", job.string(), name);
        std::string fr = raw.value("finish_reason", "");
        if (raw.value("teacher_identity", json()) != identity || (fr != "eos" && fr != "stop")) {
            throw std::invalid_argument(
                "An incomplete or unpinned teacher response cannot supply evidence");
        }
        json observed = {
            {"id", raw.at("id")},
            {"teacher_identity", raw.at("teacher_identity")},
            {"answer", raw.at("answer")},
            {"structured", raw.at("structured")},
            {"usage", raw.value("usage", json::object())},
            {"elapsed_ms", raw.value("elapsed_ms", 0)},
            {"finish_reason", fr},
        };
        save_json_atomic(rpath, observed);
    }
    json observed = read_json_file(rpath);
    std::string fr = observed.value("finish_reason", "");
    if (observed.value("teacher_identity", json()) != identity || (fr != "eos" && fr != "stop") ||
        !observed.contains("id") || !observed["id"].is_string() ||
        observed["id"].get<std::string>().empty() ||
        json::parse(observed.at("answer").get<std::string>()) != observed.at("structured")) {
        throw std::invalid_argument("Stored observation differs from its teacher receipt");
    }
    int vrc = anpm_teacher_validate_structured(observed.at("structured").dump().c_str(),
                                               schema.dump().c_str());
    if (vrc != 1) {
        const char *e = anpm_transport_last_error();
        throw std::invalid_argument(e && *e ? e : "Structured observation failed schema validation");
    }
    return observed;
}

/* ============================================================================
 * Python difflib.SequenceMatcher(..., autojunk=False).get_matching_blocks()
 * ============================================================================ */

std::vector<MatchBlock> sequence_matching_blocks(const std::vector<std::string> &a,
                                                 const std::vector<std::string> &b) {
    std::unordered_map<std::string, std::vector<size_t>> b2j;
    for (size_t j = 0; j < b.size(); ++j) {
        b2j[b[j]].push_back(j);
    }
    auto find_longest_match = [&](size_t alo, size_t ahi, size_t blo, size_t bhi) -> MatchBlock {
        size_t besti = alo, bestj = blo, bestsize = 0;
        std::unordered_map<size_t, size_t> j2len;
        for (size_t i = alo; i < ahi; ++i) {
            std::unordered_map<size_t, size_t> newj2len;
            auto it = b2j.find(a[i]);
            if (it != b2j.end()) {
                for (size_t j : it->second) {
                    if (j < blo) continue;
                    if (j >= bhi) break;
                    size_t k = 1;
                    if (j > 0) {
                        auto prev = j2len.find(j - 1);
                        if (prev != j2len.end()) k = prev->second + 1;
                    }
                    newj2len[j] = k;
                    if (k > bestsize) {
                        besti = i + 1 - k;
                        bestj = j + 1 - k;
                        bestsize = k;
                    }
                }
            }
            j2len = std::move(newj2len);
        }
        return {besti, bestj, bestsize};
    };

    std::vector<std::tuple<size_t, size_t, size_t, size_t>> queue;
    queue.emplace_back(0, a.size(), 0, b.size());
    std::vector<MatchBlock> matching_blocks;
    while (!queue.empty()) {
        auto [alo, ahi, blo, bhi] = queue.back();
        queue.pop_back();
        auto m = find_longest_match(alo, ahi, blo, bhi);
        if (m.size > 0) {
            matching_blocks.push_back(m);
            if (alo < m.a && blo < m.b) queue.emplace_back(alo, m.a, blo, m.b);
            if (m.a + m.size < ahi && m.b + m.size < bhi)
                queue.emplace_back(m.a + m.size, ahi, m.b + m.size, bhi);
        }
    }
    std::sort(matching_blocks.begin(), matching_blocks.end(),
              [](const MatchBlock &x, const MatchBlock &y) {
                  if (x.a != y.a) return x.a < y.a;
                  if (x.b != y.b) return x.b < y.b;
                  return x.size < y.size;
              });
    std::vector<MatchBlock> non_adjacent;
    size_t i1 = 0, j1 = 0, k1 = 0;
    for (const auto &m : matching_blocks) {
        if (i1 + k1 == m.a && j1 + k1 == m.b) {
            k1 += m.size;
        } else {
            if (k1 > 0) non_adjacent.push_back({i1, j1, k1});
            i1 = m.a;
            j1 = m.b;
            k1 = m.size;
        }
    }
    if (k1 > 0) non_adjacent.push_back({i1, j1, k1});
    non_adjacent.push_back({a.size(), b.size(), 0});
    return non_adjacent;
}

/* ============================================================================
 * Python random.Random(uint32_t seed) exact MT19937 parity
 * ============================================================================ */

PyRandom::PyRandom(uint32_t seed) {
    // Python _randommodule.c: init_by_array(&key, 1) where key = seed (if seed==0, key={0})
    mt_[0] = 19650218UL;
    for (size_t i = 1; i < 624; ++i) {
        mt_[i] = 1812433253UL * (mt_[i - 1] ^ (mt_[i - 1] >> 30)) + static_cast<uint32_t>(i);
    }
    uint32_t key[1] = {seed};
    size_t key_len = 1;
    size_t i = 1, j = 0;
    size_t k = 624;
    for (; k > 0; --k) {
        mt_[i] = (mt_[i] ^ ((mt_[i - 1] ^ (mt_[i - 1] >> 30)) * 1664525UL)) + key[j] +
                 static_cast<uint32_t>(j);
        ++i;
        ++j;
        if (i >= 624) {
            mt_[0] = mt_[623];
            i = 1;
        }
        if (j >= key_len) j = 0;
    }
    for (k = 623; k > 0; --k) {
        mt_[i] = (mt_[i] ^ ((mt_[i - 1] ^ (mt_[i - 1] >> 30)) * 1566083941UL)) -
                 static_cast<uint32_t>(i);
        ++i;
        if (i >= 624) {
            mt_[0] = mt_[623];
            i = 1;
        }
    }
    mt_[0] = 0x80000000UL;
    idx_ = 624;
}

void PyRandom::twist() {
    static constexpr uint32_t kMag01[2] = {0x0UL, 0x9908b0dfUL};
    constexpr uint32_t kUpper = 0x80000000UL;
    constexpr uint32_t kLower = 0x7fffffffUL;
    for (size_t kk = 0; kk < 624 - 397; ++kk) {
        uint32_t y = (mt_[kk] & kUpper) | (mt_[kk + 1] & kLower);
        mt_[kk] = mt_[kk + 397] ^ (y >> 1) ^ kMag01[y & 1u];
    }
    for (size_t kk = 624 - 397; kk < 623; ++kk) {
        uint32_t y = (mt_[kk] & kUpper) | (mt_[kk + 1] & kLower);
        mt_[kk] = mt_[kk + (397 - 624)] ^ (y >> 1) ^ kMag01[y & 1u];
    }
    uint32_t y = (mt_[623] & kUpper) | (mt_[0] & kLower);
    mt_[623] = mt_[396] ^ (y >> 1) ^ kMag01[y & 1u];
    idx_ = 0;
}

uint32_t PyRandom::next_u32() {
    if (idx_ >= 624) twist();
    uint32_t y = mt_[idx_++];
    y ^= (y >> 11);
    y ^= (y << 7) & 0x9d2c5680UL;
    y ^= (y << 15) & 0xefc60000UL;
    y ^= (y >> 18);
    return y;
}

size_t PyRandom::randbelow(size_t n) {
    if (n <= 1) return 0;
    unsigned bits = 0;
    size_t v = n;
    while (v > 0) {
        ++bits;
        v >>= 1;
    }
    while (true) {
        // getrandbits(bits) for bits <= 32 takes upper bits of next_u32()
        uint32_t r = next_u32() >> (32 - bits);
        if (r < n) return r;
    }
}

/* ============================================================================
 * Word Inventories & Core Lexical Primitives
 * ============================================================================ */

const std::unordered_map<std::string, int64_t> &grounding_words_0_99() {
    static const std::unordered_map<std::string, int64_t> kWords = []() {
        static const char *kSmall[] = {
            "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
            "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
            "seventeen", "eighteen", "nineteen"};
        static const char *kTens[] = {
            "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"};
        std::unordered_map<std::string, int64_t> m;
        for (int i = 0; i < 20; ++i) m[kSmall[i]] = i;
        for (int t = 0; t < 8; ++t) {
            int tv = (t + 2) * 10;
            m[kTens[t]] = tv;
            for (int u = 1; u < 10; ++u) {
                m[std::string(kTens[t]) + " " + kSmall[u]] = tv + u;
            }
        }
        return m;
    }();
    return kWords;
}

const std::unordered_map<std::string, int64_t> &choice_role_words_0_39() {
    static const std::unordered_map<std::string, int64_t> kWords = []() {
        static const char *kSmall[] = {
            "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
            "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
            "seventeen", "eighteen", "nineteen"};
        std::unordered_map<std::string, int64_t> m;
        for (int i = 0; i < 20; ++i) m[kSmall[i]] = i;
        for (const auto &[tv, tw] : std::vector<std::pair<int, std::string>>{{20, "twenty"}, {30, "thirty"}}) {
            m[tw] = tv;
            for (int u = 1; u < 10; ++u) {
                m[tw + " " + kSmall[u]] = tv + u;
            }
        }
        return m;
    }();
    return kWords;
}

std::vector<Token> pr_tokens(std::string_view s) {
    // Matches: re.compile(r"[0-9]+(?:\.[0-9]+)?|[A-Za-z]+|[^\s]")
    // then .casefold().replace("’", "'")
    auto u = utf8_to_u32(s);
    std::vector<Token> out;
    size_t i = 0;
    const size_t n = u.size();
    while (i < n) {
        char32_t c = u[i];
        if (is_unicode_space_cp(c)) {
            ++i;
            continue;
        }
        size_t start = i;
        if (c >= '0' && c <= '9') {
            while (i < n && u[i] >= '0' && u[i] <= '9') ++i;
            if (i + 1 < n && u[i] == '.' && u[i + 1] >= '0' && u[i + 1] <= '9') {
                ++i;
                while (i < n && u[i] >= '0' && u[i] <= '9') ++i;
            }
        } else if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')) {
            while (i < n && ((u[i] >= 'A' && u[i] <= 'Z') || (u[i] >= 'a' && u[i] <= 'z'))) ++i;
        } else {
            ++i;
        }
        std::string raw = u32_to_utf8(std::u32string_view(u.data() + start, i - start));
        std::string folded = replace_all(utf8_casefold(raw), "\xE2\x80\x99", "'");
        out.push_back({std::move(folded), static_cast<int>(start), static_cast<int>(i)});
    }
    return out;
}

std::vector<std::string> pr_normalized(const std::vector<Token> &ts) {
    std::vector<std::string> out;
    out.reserve(ts.size());
    for (const auto &t : ts) out.push_back(t.text);
    return out;
}

std::string pr_stem(std::string_view w) {
    if (w.size() > 4 && w.ends_with("ies")) {
        return std::string(w.substr(0, w.size() - 3)) + "y";
    }
    if (w.ends_with("ches") || w.ends_with("shes") || w.ends_with("xes") ||
        w.ends_with("sses") || w.ends_with("zzes")) {
        return std::string(w.substr(0, w.size() - 2));
    }
    if (w.size() > 2 && w.ends_with("s") &&
        !w.ends_with("ss") && !w.ends_with("us") && !w.ends_with("is")) {
        return std::string(w.substr(0, w.size() - 1));
    }
    return std::string(w);
}

std::pair<int, int> pr_check_span(std::string_view text, const json &span) {
    if (!span.is_object() || !span.contains("start") || !span.contains("end") ||
        !span.contains("text") || !span["start"].is_number_integer() ||
        !span["end"].is_number_integer() || !span["text"].is_string() ||
        span["start"].is_boolean() || span["end"].is_boolean()) {
        throw std::invalid_argument("Teacher span does not identify the quoted text.");
    }
    int a = span["start"].get<int>();
    int b = span["end"].get<int>();
    int n = utf8_cp_len(text);
    if (!(0 <= a && a < b && b <= n) || cp_slice(text, a, b) != span["text"].get<std::string>()) {
        throw std::invalid_argument("Teacher span does not identify the quoted text.");
    }
    return {a, b};
}

std::vector<std::pair<std::vector<Token>, bool>> pr_chunks(const std::vector<Token> &ts) {
    std::vector<std::pair<std::vector<Token>, bool>> chunks;
    std::vector<Token> part;
    for (const auto &t : ts) {
        if (t.text == "." || t.text == "!" || t.text == "?" || t.text == ";") {
            if (!part.empty()) {
                chunks.emplace_back(std::move(part), t.text == "?");
                part.clear();
            }
        } else {
            part.push_back(t);
        }
    }
    if (!part.empty()) chunks.emplace_back(std::move(part), false);
    return chunks;
}

json pr_fragment(const std::vector<Token> &ts, std::string_view prompt,
                 const std::vector<size_t> &offsets) {
    int a = ts.front().start;
    int b = ts.back().end;
    return json{{"start", a}, {"end", b}, {"text", cp_slice(prompt, offsets, a, b)}};
}

json pr_fragment(const std::vector<Token> &ts, std::string_view prompt) {
    auto offsets = utf8_cp_offsets(prompt);
    return pr_fragment(ts, prompt, offsets);
}

NumVal pr_number_value(std::string_view raw, bool quantity) {
    std::string text = trim_ws(ascii_lower(raw));
    if (quantity) {
        std::string key = replace_all(text, "-", " ");
        const auto &words = grounding_words_0_99();
        auto it = words.find(key);
        if (it != words.end()) return {true, true, it->second, {}};
    }
    // Check \d{1,9}(?:\.\d{1,2})? (no decimal when quantity)
    size_t dot = text.find('.');
    if (quantity && dot != std::string::npos) return {};
    std::string_view whole = (dot == std::string::npos) ? std::string_view(text)
                                                        : std::string_view(text).substr(0, dot);
    if (whole.empty() || whole.size() > 9 || !is_ascii_digits(whole)) return {};
    if (dot != std::string::npos) {
        std::string_view frac = std::string_view(text).substr(dot + 1);
        if (frac.empty() || frac.size() > 2 || !is_ascii_digits(frac)) return {};
    }
    if (text.size() > 1 && text[0] == '0' && text[1] != '.') return {};
    if (quantity) return {true, true, std::stoll(text), {}};
    return {true, false, 0, text};
}

std::optional<json> pr_item_relation(std::string_view a, std::string_view b) {
    auto ta = pr_tokens(a);
    auto tb = pr_tokens(b);
    std::vector<std::string> ls, rs;
    for (const auto &t : ta) ls.push_back(pr_stem(t.text));
    for (const auto &t : tb) rs.push_back(pr_stem(t.text));
    if (ls == rs) return std::nullopt;
    std::vector<int> pairs;
    std::set<int> used;
    for (const auto &v : rs) {
        std::vector<int> idx;
        for (size_t i = 0; i < ls.size(); ++i) {
            if (ls[i] == v) idx.push_back(static_cast<int>(i));
        }
        if (idx.size() != 1) return std::nullopt;
        pairs.push_back(idx[0]);
        used.insert(idx[0]);
    }
    if (used.size() != rs.size()) return std::nullopt;
    json fixed = json::object();
    for (size_t i = 0; i < ls.size(); ++i) {
        if (!used.count(static_cast<int>(i))) {
            const auto &w = ls[i];
            if (w != "of" && w != "the" && w != "a" && w != "an") return std::nullopt;
            fixed[std::to_string(i)] = w;
        }
    }
    return json::array({static_cast<int>(ls.size()), pairs, fixed});
}

std::optional<json> pr_signed_head(const json &row, const std::string &kind,
                                   std::string_view a, std::string_view b) {
    auto ta = pr_tokens(a);
    auto tb = pr_tokens(b);
    std::vector<std::string> left, right;
    for (const auto &t : ta) left.push_back(pr_stem(t.text));
    for (const auto &t : tb) right.push_back(pr_stem(t.text));
    if (right.size() != 1 || left.size() < 2 || left.size() > 5) return std::nullopt;
    int h = -1;
    json fixed = json::object();
    auto of_it = std::find(left.begin(), left.end(), "of");
    if (of_it != left.end()) {
        h = static_cast<int>(of_it - left.begin()) - 1;
        if (h < 0) return std::nullopt;
        for (size_t i = 0; i < left.size(); ++i) {
            const auto &x = left[i];
            if (x == "of" || x == "the" || x == "a" || x == "an") fixed[std::to_string(i)] = x;
        }
    } else {
        h = static_cast<int>(left.size()) - 1;
    }
    if (right[0] != left[static_cast<size_t>(h)]) return std::nullopt;
    if (!row.is_object() || !row.contains("referents") || !row["referents"].is_array())
        return std::nullopt;
    for (const auto &r : row["referents"]) {
        if (!r.is_object()) continue;
        if (r.value("kind", "") != kind || r.value("relation", "") != "unique_head") continue;
        std::string src, dst;
        if (r.contains("source")) {
            if (r["source"].is_string()) src = r["source"].get<std::string>();
            else if (r["source"].is_object() && r["source"].contains("text") && r["source"]["text"].is_string())
                src = r["source"]["text"].get<std::string>();
        }
        if (r.contains("target")) {
            if (r["target"].is_string()) dst = r["target"].get<std::string>();
            else if (r["target"].is_object() && r["target"].contains("text") && r["target"]["text"].is_string())
                dst = r["target"]["text"].get<std::string>();
        }
        if (src.empty() || dst.empty()) continue;
        std::set<std::string> ev;
        if (r.contains("evidence") && r["evidence"].is_array()) {
            for (const auto &x : r["evidence"]) {
                if (x.is_string()) ev.insert(x.get<std::string>());
            }
        }
        if (utf8_casefold(src) == utf8_casefold(a) && utf8_casefold(dst) == utf8_casefold(b) &&
            ev.size() >= 2) {
            return json::array({static_cast<int>(left.size()), json::array({h}), fixed});
        }
    }
    return std::nullopt;
}

bool pr_same_name(std::string_view a, std::string_view b, const json &relations) {
    auto ta = pr_tokens(a);
    auto tb = pr_tokens(b);
    std::vector<std::string> ls, rs;
    for (const auto &t : ta) ls.push_back(pr_stem(t.text));
    for (const auto &t : tb) rs.push_back(pr_stem(t.text));
    if (ls == rs) return true;
    if (!relations.is_array()) return false;
    for (const auto &rel : relations) {
        if (!rel.is_array() || rel.size() != 3) continue;
        size_t size = static_cast<size_t>(rel[0].get<int>());
        if (ls.size() != size) continue;
        bool fixed_ok = true;
        for (auto it = rel[2].begin(); it != rel[2].end(); ++it) {
            size_t idx = static_cast<size_t>(std::stoi(it.key()));
            if (idx >= ls.size() || ls[idx] != it.value().get<std::string>()) {
                fixed_ok = false;
                break;
            }
        }
        if (!fixed_ok) continue;
        std::vector<std::string> proj;
        for (const auto &idx_j : rel[1]) {
            size_t idx = static_cast<size_t>(idx_j.get<int>());
            if (idx >= ls.size()) {
                fixed_ok = false;
                break;
            }
            proj.push_back(ls[idx]);
        }
        if (fixed_ok && proj == rs) return true;
    }
    return false;
}

std::vector<NumberSpan> choice_number_spans(std::string_view prompt) {
    // Exact port of moc_choice_role_forms.number_spans
    auto u = utf8_to_u32(prompt);
    if (u.size() > 1200) return {};
    static const std::vector<std::pair<std::u32string, int64_t>> kSortedWords = []() {
        std::vector<std::pair<std::string, int64_t>> items;
        for (const auto &[k, v] : choice_role_words_0_39()) {
            items.emplace_back(k, v);
            if (k.find(' ') != std::string::npos) {
                items.emplace_back(replace_all(k, " ", "-"), v);
            }
        }
        std::sort(items.begin(), items.end(), [](const auto &a, const auto &b) {
            if (a.first.size() != b.first.size()) return a.first.size() > b.first.size();
            return a.first < b.first;
        });
        std::vector<std::pair<std::u32string, int64_t>> out;
        for (const auto &[k, v] : items) out.emplace_back(utf8_to_u32(k), v);
        return out;
    }();

    std::vector<NumberSpan> result;
    size_t i = 0;
    const size_t n = u.size();
    while (i < n) {
        bool left_ok = (i == 0) || !is_word_cp(u[i - 1]);
        if (!left_ok) {
            ++i;
            continue;
        }
        if (u[i] >= '0' && u[i] <= '9') {
            size_t j = i;
            while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
            bool right_ok = (j == n) || !is_word_cp(u[j]);
            if (right_ok) {
                std::string raw = u32_to_utf8(std::u32string_view(u.data() + i, j - i));
                if (raw.size() > 2 || (raw.size() > 1 && raw[0] == '0')) return {};
                result.push_back({static_cast<int>(i), static_cast<int>(j), raw, std::stoll(raw)});
                if (result.size() > 12) return {};
                i = j;
                continue;
            }
            ++i;
            continue;
        }
        bool matched = false;
        for (const auto &[needle, val] : kSortedWords) {
            if (match_word_ci(u, i, needle)) {
                size_t j = i + needle.size();
                if (j == n || !is_word_cp(u[j])) {
                    std::string raw = u32_to_utf8(std::u32string_view(u.data() + i, j - i));
                    result.push_back({static_cast<int>(i), static_cast<int>(j), raw, val});
                    if (result.size() > 12) return {};
                    i = j;
                    matched = true;
                    break;
                }
            }
        }
        if (!matched) ++i;
    }
    return result;
}

std::string count_scope_lemma(std::string_view raw) {
    std::string w = utf8_casefold(raw);
    if (w.size() > 4 && w.ends_with("ies")) return w.substr(0, w.size() - 3) + "y";
    if (w.size() > 4 && (w.ends_with("xes") || w.ends_with("ches") || w.ends_with("shes")))
        return w.substr(0, w.size() - 2);
    if (w.size() > 3 && w.ends_with("s") && !w.ends_with("ss") && !w.ends_with("is") &&
        !w.ends_with("us"))
        return w.substr(0, w.size() - 1);
    return w;
}

/* ============================================================================
 * moc_purchase_units.py
 * ============================================================================ */

std::map<std::string, int> units_denominations(const json &row) {
    std::map<std::string, int> units;
    for (const char *name : {"total", "known_unit_price"}) {
        const json &port = row.at("ports").at(name);
        if (!port.contains("unit_scale")) continue;
        std::string expr = port.at("text").get<std::string>();
        if (!lstrip_chars(expr, " \t\n\r").empty() && lstrip_chars(expr, " \t\n\r")[0] == '$')
            continue;
        int scale = port.at("unit_scale").get<int>();
        static const std::regex kObs(R"(^(.+?)\s+([A-Za-z]{1,20})$)");
        std::smatch m;
        if ((scale != 1 && scale != 100) || !std::regex_match(expr, m, kObs))
            throw std::invalid_argument("Missing denomination or invalid currency scale.");
        NumVal amount = pr_number_value(m[1].str(), false);
        if (!amount.ok) amount = pr_number_value(m[1].str(), true);
        if (!amount.ok)
            throw std::invalid_argument("Currency literal disagrees with the signed dollars value.");
        Rat amt_r = amount.is_int ? Rat(amount.int_val) : Rat::parse(amount.str_val);
        Rat port_r = Rat::from_json(port.at("value"));
        if (amt_r / Rat(scale) != port_r)
            throw std::invalid_argument("Currency literal disagrees with the signed dollars value.");
        std::string unit = pr_stem(ascii_lower(m[2].str()));
        auto it = units.find(unit);
        if (it != units.end() && it->second != scale)
            throw std::invalid_argument("One currency name has conflicting scales.");
        units[unit] = scale;
    }
    return units;
}

std::string units_intervene_amount(const json &port, int64_t dollars) {
    std::string amount = port.at("text").get<std::string>();
    if (!amount.empty() && amount[0] == '$') return "$" + std::to_string(dollars);
    if (port.contains("unit_scale")) {
        int scale = port.at("unit_scale").get<int>();
        auto ws = split_ws(amount);
        return std::to_string(dollars * scale) + " " + (ws.empty() ? "" : ws.back());
    }
    return std::to_string(dollars);
}

std::vector<Token> units_normalize_money(const std::vector<Token> &ts,
                                         std::string_view text,
                                         const std::map<std::string, int> &units) {
    if (units.empty()) return ts;
    auto offsets = utf8_cp_offsets(text);
    std::vector<Token> result;
    size_t at = 0;
    while (at < ts.size()) {
        std::optional<size_t> last;
        if (result.empty() || result.back().text != "$") {
            size_t max_stop = std::min(at + 3, ts.size() - 1);
            for (size_t stop = max_stop; stop > at; --stop) {
                auto it = units.find(pr_stem(ts[stop].text));
                if (it == units.end() || it->second == 0) continue;
                if (ts[stop - 1].end == ts[stop].start) continue;
                std::string raw = cp_slice(text, offsets, ts[at].start, ts[stop - 1].end);
                NumVal amount = pr_number_value(raw, false);
                if (!amount.ok) amount = pr_number_value(raw, true);
                if (!amount.ok) continue;
                Rat amt_r = amount.is_int ? Rat(amount.int_val) : Rat::parse(amount.str_val);
                Rat cents = Rat(100) * amt_r / Rat(it->second);
                if (!cents.is_int() || !cents.is_pos()) continue;
                int64_t val = cents.to_int64();
                char buf[64];
                std::snprintf(buf, sizeof(buf), "%lld.%02lld",
                              static_cast<long long>(val / 100),
                              static_cast<long long>(val % 100));
                int start = ts[at].start;
                result.push_back({"$", start, start});
                result.push_back({std::string(buf), start, ts[stop].end});
                last = stop + 1;
                break;
            }
        }
        if (!last.has_value()) {
            result.push_back(ts[at]);
            ++at;
        } else {
            at = *last;
        }
    }
    return result;
}

std::vector<std::pair<std::string, json>> units_measures(const std::vector<Token> &ts,
                                                         std::string_view prompt) {
    auto offsets = utf8_cp_offsets(prompt);
    std::vector<std::pair<std::string, json>> out;
    size_t i = 0;
    while (i < ts.size()) {
        if (ts[i].text == "$") {
            if (i + 1 < ts.size()) {
                NumVal val = pr_number_value(ts[i + 1].text, false);
                if (val.ok && Rat::parse(val.str_val).is_pos()) {
                    std::vector<Token> sub(ts.begin() + static_cast<ptrdiff_t>(i),
                                           ts.begin() + static_cast<ptrdiff_t>(i + 2));
                    json frag = pr_fragment(sub, prompt, offsets);
                    frag["value"] = val.str_val;
                    out.emplace_back("money", std::move(frag));
                }
            }
            i += 2;
            continue;
        }
        bool matched = false;
        size_t max_n = std::min<size_t>(3, ts.size() - i);
        for (size_t n = max_n; n >= 1; --n) {
            std::vector<Token> sub(ts.begin() + static_cast<ptrdiff_t>(i),
                                   ts.begin() + static_cast<ptrdiff_t>(i + n));
            json span = pr_fragment(sub, prompt, offsets);
            NumVal v = pr_number_value(span["text"].get<std::string>(), true);
            if (v.ok && v.int_val > 0) {
                span["value"] = v.int_val;
                out.emplace_back("quantity", std::move(span));
                i += n;
                matched = true;
                break;
            }
        }
        if (!matched) ++i;
    }
    return out;
}

std::vector<std::string> units_lexical_atoms(
    std::string_view text, const std::unordered_map<std::string, std::string> &inflections) {
    std::vector<std::string> out;
    for (const auto &t : pr_tokens(text)) {
        auto it = inflections.find(t.text);
        const std::string &mapped = (it != inflections.end()) ? it->second : t.text;
        out.push_back(pr_stem(mapped));
    }
    return out;
}

std::optional<json> units_signed_reference(const json &row, const std::string &kind,
                                           std::string_view left, std::string_view right) {
    if (!row.is_object() || !row.contains("referents") || !row["referents"].is_array())
        return std::nullopt;
    for (const auto &item : row["referents"]) {
        if (!item.is_object()) continue;
        std::string origin, target;
        if (item.contains("source")) {
            if (item["source"].is_string()) origin = item["source"].get<std::string>();
            else if (item["source"].is_object() && item["source"].contains("text") &&
                     item["source"]["text"].is_string())
                origin = item["source"]["text"].get<std::string>();
        }
        if (item.contains("target")) {
            if (item["target"].is_string()) target = item["target"].get<std::string>();
            else if (item["target"].is_object() && item["target"].contains("text") &&
                     item["target"]["text"].is_string())
                target = item["target"]["text"].get<std::string>();
        }
        std::set<std::string> ev;
        if (item.contains("evidence") && item["evidence"].is_array()) {
            for (const auto &x : item["evidence"]) {
                if (x.is_string()) ev.insert(x.get<std::string>());
            }
        }
        if (item.value("kind", "") != kind || origin.empty() || target.empty() ||
            utf8_casefold(origin) != utf8_casefold(left) ||
            utf8_casefold(target) != utf8_casefold(right) || ev.size() < 2) {
            continue;
        }
        std::string rel = item.value("relation", "");
        if (rel == "inflection") {
            if (!is_ascii_alpha(left) || !is_ascii_alpha(right))
                throw std::invalid_argument("Inflection must identify two complete nouns.");
            return json{{"inflection", json::array({ascii_lower(left), ascii_lower(right)})}};
        }
        if (kind == "known" && rel == "container_content") {
            const json &unit = item.at("container");
            std::string prompt = row.at("prompt").get<std::string>();
            pr_check_span(prompt, unit);
            auto outer = units_lexical_atoms(unit.at("text").get<std::string>());
            auto inside = units_lexical_atoms(target);
            auto inventory = units_lexical_atoms(origin);
            if (outer.empty() || inside.empty() ||
                inventory.size() <= outer.size() + inside.size()) {
                throw std::invalid_argument("No separate packaging relationship was established.");
            }
            std::vector<std::string> link(inventory.begin() + static_cast<ptrdiff_t>(outer.size()),
                                          inventory.end() - static_cast<ptrdiff_t>(inside.size()));
            std::vector<std::string> rebuilt = outer;
            rebuilt.insert(rebuilt.end(), link.begin(), link.end());
            rebuilt.insert(rebuilt.end(), inside.begin(), inside.end());
            if (inventory != rebuilt || link.size() > 2) {
                throw std::invalid_argument(
                    "Price basis and content do not identify the counted group.");
            }
            auto occ = pr_tokens(prompt);
            std::set<int> starts, ends;
            for (const auto &t : occ) {
                starts.insert(t.start);
                ends.insert(t.end);
            }
            if (!starts.count(unit["start"].get<int>()) || !ends.count(unit["end"].get<int>())) {
                throw std::invalid_argument("Incomplete packaging span.");
            }
            return json{{"link", link}, {"container", unit}};
        }
    }
    return std::nullopt;
}

bool units_matches(std::string_view left, std::string_view right,
                   const std::optional<std::string> &container, const json &model) {
    std::unordered_map<std::string, std::string> mapping;
    if (model.contains("item_inflections") && model["item_inflections"].is_object()) {
        for (auto it = model["item_inflections"].begin(); it != model["item_inflections"].end();
             ++it) {
            if (it.value().is_string()) mapping[it.key()] = it.value().get<std::string>();
        }
    }
    if (!container.has_value()) {
        const json &rels = model.contains("relations") ? model["relations"] : json::array();
        if (pr_same_name(left, right, rels)) return true;
        if (mapping.empty()) return false;
        std::vector<std::string> lt, rt;
        for (const auto &t : pr_tokens(left)) {
            auto it = mapping.find(t.text);
            lt.push_back(it != mapping.end() ? it->second : t.text);
        }
        for (const auto &t : pr_tokens(right)) {
            auto it = mapping.find(t.text);
            rt.push_back(it != mapping.end() ? it->second : t.text);
        }
        return pr_same_name(join_vec(lt, " "), join_vec(rt, " "), rels);
    }
    auto inventory = units_lexical_atoms(left, mapping);
    auto packaging = units_lexical_atoms(*container, mapping);
    auto contents = units_lexical_atoms(right, mapping);
    if (!model.contains("container_links") || !model["container_links"].is_array()) return false;
    for (const auto &link_j : model["container_links"]) {
        if (!link_j.is_array()) continue;
        std::vector<std::string> cand = packaging;
        for (const auto &x : link_j) cand.push_back(x.get<std::string>());
        cand.insert(cand.end(), contents.begin(), contents.end());
        if (inventory == cand) return true;
    }
    return false;
}

/* ============================================================================
 * moc_purchase_types.py
 * ============================================================================ */

namespace {

const std::unordered_set<std::string> &type_determiners() {
    static const std::unordered_set<std::string> kDet = {
        "a", "an", "the", "my", "our", "your", "their", "his", "her", "its"};
    return kDet;
}

bool valid_type_name(std::string_view s) {
    if (s.empty() || s.size() > 40) return false;
    for (char c : s) {
        if (!((c >= 'a' && c <= 'z') || c == '_')) return false;
    }
    return true;
}

bool valid_nouns_table(std::string_view s) {
    if (s.size() < 3 || s.front() != ' ' || s.back() != ' ') return false;
    size_t count = 0;
    size_t i = 1;
    while (i < s.size()) {
        size_t start = i;
        while (i < s.size() && s[i] >= 'a' && s[i] <= 'z') ++i;
        size_t wlen = i - start;
        if (wlen < 1 || wlen > 28) return false;
        if (i >= s.size() || s[i] != ' ') return false;
        ++count;
        if (count > 2500) return false;
        ++i;
    }
    return count >= 1;
}

std::map<std::string, std::vector<std::string>> types_anchors(const std::vector<json> &rows,
                                                              const json &semantics) {
    std::map<std::string, std::set<std::string>> heads;
    auto scan = [&](const char *tag, const char *field) {
        if (!semantics.contains(field) || !semantics[field].is_array() ||
            !semantics.contains(tag) || !semantics[tag].is_string())
            return;
        std::string ev = semantics[tag].get<std::string>();
        for (const auto &rec : semantics[field]) {
            if (!rec.is_array() || rec.size() != 2) continue;
            std::string phrase = rec[0].get<std::string>();
            std::string role = rec[1].get<std::string>();
            if (role == "ACTOR" && is_unicode_alpha_str(phrase)) {
                heads[pr_stem(phrase)].insert(ev);
            }
        }
    };
    scan("evidence", "lexicon");
    scan("slot_evidence", "slots");
    for (const auto &row : rows) {
        if (!row.is_object() || !row.value("qualified", false)) continue;
        if (!row.contains("actors") || !row["actors"].is_array()) continue;
        std::string sid = row.value("source_id", "");
        for (const auto &buyer : row["actors"]) {
            if (!buyer.is_object() || buyer.value("kind", "") != "buyer") continue;
            auto words = split_ws(ascii_lower(buyer.value("text", "")));
            std::set<std::string> wits;
            if (buyer.contains("witnesses") && buyer["witnesses"].is_array()) {
                for (const auto &w : buyer["witnesses"]) {
                    if (w.is_string()) wits.insert(w.get<std::string>());
                }
            }
            if (words.size() >= 2 && words.size() <= 3 && type_determiners().count(words[0]) &&
                is_unicode_alpha_str(words.back()) && wits.size() >= 2) {
                heads[pr_stem(words.back())].insert(sid);
            }
        }
    }
    std::map<std::string, std::vector<std::string>> out;
    for (const auto &[k, s] : heads) {
        out[k] = std::vector<std::string>(s.begin(), s.end());
    }
    return out;
}

std::pair<std::unordered_map<std::string, int>,
          std::unordered_map<int, std::tuple<int, std::string, std::vector<int>>>>
load_wordnet(const fs::path &root) {
    std::unordered_map<std::string, int> words;
    {
        std::ifstream fp(root / "index.noun");
        if (!fp) throw std::runtime_error("Cannot open WordNet index.noun");
        std::string line;
        while (std::getline(fp, line)) {
            if (line.empty() || line[0] == ' ') continue;
            auto fields = split_ws(line);
            if (fields.size() < 7) continue;
            int p_cnt = std::stoi(fields[3]);
            size_t offset = static_cast<size_t>(6 + p_cnt);
            if (offset >= fields.size()) continue;
            if (is_ascii_alpha(fields[0]) && fields[0].size() <= 28 &&
                std::stoi(fields[offset - 1]) > 0) {
                words[fields[0]] = std::stoi(fields[offset]);
            }
        }
    }
    std::unordered_map<int, std::tuple<int, std::string, std::vector<int>>> nodes;
    {
        std::ifstream data(root / "data.noun", std::ios::binary);
        if (!data) throw std::runtime_error("Cannot open WordNet data.noun");
        std::vector<int> pending;
        {
            std::set<int> uniq;
            for (const auto &[_, pos] : words) uniq.insert(pos);
            pending.assign(uniq.begin(), uniq.end());
        }
        while (!pending.empty()) {
            int position = pending.back();
            pending.pop_back();
            if (nodes.count(position)) continue;
            data.clear();
            data.seekg(position, std::ios::beg);
            std::string line;
            if (!std::getline(data, line))
                throw std::invalid_argument("WordNet data and index disagree");
            auto fields = split_ws(line);
            if (fields.size() < 6 || std::stoi(fields[0]) != position)
                throw std::invalid_argument("WordNet data and index disagree");
            int w_cnt = std::stoi(fields[3], nullptr, 16);
            size_t n = static_cast<size_t>(4 + 2 * w_cnt);
            if (n >= fields.size()) throw std::invalid_argument("WordNet malformed synset");
            int ptr_cnt = std::stoi(fields[n]);
            std::vector<int> parents;
            for (int i = 0; i < ptr_cnt; ++i) {
                size_t j = n + 1 + static_cast<size_t>(4 * i);
                if (j + 2 < fields.size() && fields[j] == "@" && fields[j + 2] == "n") {
                    parents.push_back(std::stoi(fields[j + 1]));
                }
            }
            nodes[position] = {std::stoi(fields[1]), fields[4], parents};
            for (int p : parents) pending.push_back(p);
        }
    }
    return {std::move(words), std::move(nodes)};
}

} // namespace

json types_learn(
    const std::unordered_map<std::string, int> &words,
    const std::unordered_map<int, std::tuple<int, std::string, std::vector<int>>> &nodes,
    const std::vector<std::string> &anchors) {
    std::unordered_map<int, std::set<int>> anc_cache;
    std::function<const std::set<int> &(int)> ancestors = [&](int sense) -> const std::set<int> & {
        auto it = anc_cache.find(sense);
        if (it != anc_cache.end()) return it->second;
        std::set<int> res = {sense};
        for (int p : std::get<2>(nodes.at(sense))) {
            const auto &pa = ancestors(p);
            res.insert(pa.begin(), pa.end());
        }
        return anc_cache.emplace(sense, std::move(res)).first->second;
    };

    std::map<int, std::set<int>> groups;
    for (const auto &term : anchors) {
        auto it = words.find(term);
        if (it != words.end()) {
            int sense = it->second;
            groups[std::get<0>(nodes.at(sense))].insert(sense);
        }
    }
    json records = json::array();
    for (int kind : {kWordNetPerson, kWordNetGroup}) {
        const auto &seeds = groups[kind];
        if (seeds.size() < 2) continue;
        std::set<int> mutual;
        bool first = true;
        for (int s : seeds) {
            const auto &a = ancestors(s);
            if (first) {
                mutual = a;
                first = false;
            } else {
                std::set<int> next;
                std::set_intersection(mutual.begin(), mutual.end(), a.begin(), a.end(),
                                      std::inserter(next, next.begin()));
                mutual = std::move(next);
            }
        }
        std::set<int> closest;
        for (int s : mutual) {
            bool has_desc = false;
            for (int other : mutual) {
                if (other != s && ancestors(other).count(s)) {
                    has_desc = true;
                    break;
                }
            }
            if (!has_desc) closest.insert(s);
        }
        if (closest.size() != 1) continue;
        int root = *closest.begin();
        auto &[family, name, _] = nodes.at(root);
        bool root_nominated = false;
        for (const auto &w : anchors) {
            auto it = words.find(w);
            if (it != words.end() && it->second == root) {
                root_nominated = true;
                break;
            }
        }
        if (family != kind && !root_nominated) continue;
        json members = json::object();
        for (const auto &[word, first_sense] : words) {
            if (std::get<0>(nodes.at(first_sense)) != kind || !ancestors(first_sense).count(root))
                continue;
            std::vector<int> path = {first_sense};
            while (path.back() != root) {
                int cur = path.back();
                int nxt = -1;
                for (int p : std::get<2>(nodes.at(cur))) {
                    if (ancestors(p).count(root)) {
                        nxt = p;
                        break;
                    }
                }
                if (nxt < 0) break;
                path.push_back(nxt);
            }
            members[word] = path;
        }
        if (!members.empty() && members.size() <= 2500) {
            std::vector<std::string> seed_words;
            for (const auto &w : anchors) {
                auto it = words.find(w);
                if (it != words.end() && seeds.count(it->second)) seed_words.push_back(w);
            }
            records.push_back(json{
                {"root", root},
                {"name", name},
                {"kind", kind},
                {"members", std::move(members)},
                {"seeds", std::move(seed_words)},
            });
        }
    }
    return records;
}

std::optional<json> types_acquire(const fs::path &store_dir, const std::vector<json> &rows,
                                  const json &semantics) {
    if (!semantics.is_object() || !semantics.contains("slot_evidence") ||
        semantics["slot_evidence"].is_null() ||
        (semantics["slot_evidence"].is_string() && semantics["slot_evidence"].get<std::string>().empty()))
        return std::nullopt;
    auto anchors_map = types_anchors(rows, semantics);
    json anchors_json = json::object();
    std::vector<std::string> anchor_keys;
    for (const auto &[k, v] : anchors_map) {
        anchors_json[k] = v;
        anchor_keys.push_back(k);
    }
    std::string identity = sha256_hex(py_json_dumps(anchors_json, false, true));
    fs::path path = store_dir / "purchase-role-evidence" / kActorTypesVersion / identity;
    fs::path sealed = path / "membership.json";
    std::error_code ec;
    if (fs::is_regular_file(sealed, ec)) return read_json_file(sealed);
    const char *env_wn = std::getenv("ANPM_EXPLANATION_WORDNET");
    fs::path root = (env_wn && *env_wn)
                        ? fs::path(env_wn)
                        : expand_and_resolve("~/.local/share/anpm/explanation-wordnet/usr/share/wordnet");
    fs::path idx_f = root / "index.noun";
    fs::path dat_f = root / "data.noun";
    if (!fs::is_regular_file(idx_f, ec) || !fs::is_regular_file(dat_f, ec)) return std::nullopt;
    auto [words, nodes] = load_wordnet(root);
    json records = types_learn(words, nodes, anchor_keys);
    if (records.empty()) return std::nullopt;
    bool f1 = false, f2 = false;
    auto b1 = read_file_bytes(idx_f, f1);
    auto b2 = read_file_bytes(dat_f, f2);
    json sources = {{"index.noun", sha256_hex_bytes(b1)}, {"data.noun", sha256_hex_bytes(b2)}};
    ensure_dir(path);
    fs::path provenance = path / "ancestry.json";
    save_json_atomic(provenance, json{
                                     {"version", kActorTypesVersion},
                                     {"sources", sources},
                                     {"anchors", anchors_json},
                                     {"records", records},
                                 });
    bool fp = false;
    auto prov_bytes = read_file_bytes(provenance, fp);
    json classes = json::array();
    for (const auto &r : records) {
        std::vector<std::string> nouns;
        for (auto it = r["members"].begin(); it != r["members"].end(); ++it) nouns.push_back(it.key());
        std::sort(nouns.begin(), nouns.end());
        classes.push_back(json{
            {"name", r["name"]},
            {"root", r["root"]},
            {"nouns", " " + join_vec(nouns, " ") + " "},
        });
    }
    json result = {
        {"version", kActorTypesVersion},
        {"evidence", sha256_hex_bytes(prov_bytes)},
        {"classes", std::move(classes)},
    };
    save_json_atomic(sealed, result);
    return result;
}

BuyerTypes::BuyerTypes(const json &model) {
    if (!model.contains("buyer_types") || !model["buyer_types"].is_object())
        throw std::invalid_argument("Unsupported purchase actor types");
    const json &table = model["buyer_types"];
    if (table.value("version", "") != kActorTypesVersion ||
        !table.contains("classes") || !table["classes"].is_array() || table["classes"].size() > 2 ||
        !table.contains("evidence") || !table["evidence"].is_string() ||
        !is_hex64(table["evidence"].get<std::string>())) {
        throw std::invalid_argument("Unsupported purchase actor types");
    }
    evidence_ = table["evidence"].get<std::string>();
    for (const auto &cat : table["classes"]) {
        if (!cat.is_object() || !cat.contains("name") || !cat["name"].is_string() ||
            !valid_type_name(cat["name"].get<std::string>()) || !cat.contains("root") ||
            !cat["root"].is_number_integer() || cat["root"].is_boolean() ||
            cat["root"].get<int>() < 0 || !cat.contains("nouns") || !cat["nouns"].is_string() ||
            !valid_nouns_table(cat["nouns"].get<std::string>())) {
            throw std::invalid_argument("Invalid purchase actor membership");
        }
        classes_.push_back({cat["name"].get<std::string>(), cat["root"].get<int>(),
                            cat["nouns"].get<std::string>()});
    }
    std::map<std::vector<std::string>, std::string> seen;
    if (model.contains("sentences") && model["sentences"].is_array()) {
        for (const auto &row : model["sentences"]) {
            if (!row.is_array() || row.size() != 3 || !row[2].is_array()) continue;
            const json &seq = row[2];
            if (seq.empty() || seq[0].get<std::string>() != "@Sbuyer") continue;
            size_t first = seq.size();
            for (size_t i = 1; i < seq.size(); ++i) {
                std::string tok = seq[i].get<std::string>();
                if (!tok.empty() && tok[0] == '@') {
                    first = i;
                    break;
                }
            }
            if (first == seq.size()) continue;
            std::string marker = seq[first].get<std::string>();
            if (marker != "@Q0" && marker != "@T") continue;
            std::vector<std::string> verb;
            bool all_alpha = true;
            for (size_t i = 1; i < first; ++i) {
                std::string w = seq[i].get<std::string>();
                if (w == "$") continue;
                if (!is_unicode_alpha_str(w)) {
                    all_alpha = false;
                    break;
                }
                verb.push_back(std::move(w));
            }
            if (all_alpha && verb.size() >= 1 && verb.size() <= 3 && !seen.count(verb)) {
                std::string sid = row[0].get<std::string>();
                seen[verb] = sid;
                actions_.emplace_back(std::move(verb), std::move(sid));
            }
        }
    }
}

bool BuyerTypes::subjects_agree(
    const PurchaseReader &reader,
    const std::vector<std::pair<std::vector<Token>, bool>> &sections,
    std::string_view text) const {
    std::set<std::pair<std::string, std::string>> subjects;
    for (const auto &[clause, _] : sections) {
        auto words = pr_normalized(clause);
        if (words.size() < 4 || !type_determiners().count(words[0])) continue;
        std::vector<std::string> tail(words.begin() + 2, words.end());
        size_t max_len = 0;
        for (const auto &[verb, __] : actions_) {
            if (tail.size() >= verb.size() &&
                std::equal(verb.begin(), verb.end(), tail.begin())) {
                max_len = std::max(max_len, verb.size());
            }
        }
        if (max_len == 0) continue;
        if (tail.size() <= max_len) continue;
        const std::string &rem0 = tail[max_len];
        if (rem0 != "$" && !pr_number_value(rem0, true).ok) continue;
        std::vector<Token> actor(clause.begin(), clause.begin() + 2);
        bool named = (reader.semantics() != nullptr && reader.semantics()->actors.count(words[1]) > 0);
        if (!(named || reader.accept_actor(actor, text) || recognize(actor, tail, text).has_value()))
            return false;
        subjects.emplace(words[0], words[1]);
    }
    return subjects.size() <= 1;
}

std::optional<json> BuyerTypes::recognize(const std::vector<Token> &atoms,
                                          const std::vector<std::string> &following,
                                          std::string_view text) const {
    if (atoms.size() != 2 || following.empty()) return std::nullopt;
    auto offsets = utf8_cp_offsets(text);
    std::string lead = ascii_lower(cp_slice(text, offsets, atoms[0].start, atoms[0].end));
    std::string noun = ascii_lower(cp_slice(text, offsets, atoms[1].start, atoms[1].end));
    if (!type_determiners().count(lead) || !is_unicode_alpha_str(noun)) return std::nullopt;
    std::string source;
    for (const auto &[verb, sid] : actions_) {
        if (following.size() >= verb.size() &&
            std::equal(verb.begin(), verb.end(), following.begin())) {
            source = sid;
            break;
        }
    }
    if (source.empty()) return std::nullopt;
    std::string stemmed = pr_stem(noun);
    for (const auto &entry : classes_) {
        for (const auto &token : {noun, stemmed}) {
            std::string needle = " " + token + " ";
            if (entry.nouns.find(needle) != std::string::npos) {
                return json{
                    {"noun", token},
                    {"category", entry.name},
                    {"ancestor", entry.root},
                    {"evidence", evidence_},
                    {"action_source", source},
                };
            }
        }
    }
    return std::nullopt;
}

/* ============================================================================
 * moc_purchase_fact_chart.py & moc_purchase_local_facts.py
 * ============================================================================ */

const std::unordered_set<std::string> &fc_coord() {
    static const std::unordered_set<std::string> s = {"and", ",", ";", ":"};
    return s;
}
const std::unordered_set<std::string> &fc_articles() {
    static const std::unordered_set<std::string> s = {"a", "an", "the"};
    return s;
}
const std::unordered_set<std::string> &fc_copula() {
    static const std::unordered_set<std::string> s = {"is", "are", "was", "were"};
    return s;
}
const std::unordered_set<std::string> &fc_do() {
    static const std::unordered_set<std::string> s = {"do", "does", "did"};
    return s;
}
const std::unordered_set<std::string> &fc_boundary() {
    static const std::unordered_set<std::string> s = {
        "if", "whether", "or", "unless", "except", "instead", "but",
        "without", "not", "never", "only", "per"};
    return s;
}
const std::unordered_set<std::string> &lf_function() {
    static const std::unordered_set<std::string> s = []() {
        std::unordered_set<std::string> r = {
            "i", "me", "my", "we", "our", "us", "you", "your", "he", "she", "they",
            "their", "it", "its", "this", "that", "there", "can", "could", "would",
            "has", "have", "had", "of", "to", "at", "in", "on", "by", "with", "from",
            "as", "for"};
        for (const auto &x : fc_articles()) r.insert(x);
        for (const auto &x : fc_copula()) r.insert(x);
        for (const auto &x : fc_do()) r.insert(x);
        for (const auto &x : fc_coord()) r.insert(x);
        return r;
    }();
    return s;
}
const std::unordered_set<std::string> &lf_logic() {
    static const std::unordered_set<std::string> s = {
        "whether", "if", "unless", "except", "without", "nor", "neither", "never",
        "not", "only", "maybe", "approximately", "assuming", "before", "after",
        "refund", "excluding", "less", "greater", "more", "fewer", "additional",
        "extra", "another", "qualifying", "solely"};
    return s;
}

std::string fc_normalize(std::string_view x) {
    if (x == "a" || x == "an") return "~indefinite";
    if (fc_copula().count(std::string(x))) return "~be";
    if (fc_do().count(std::string(x))) return "~do";
    return std::string(x);
}

std::optional<std::set<std::string>> fc_facts(const std::vector<std::string> &seq) {
    std::set<std::string> tags;
    for (const auto &s : seq) {
        if (!s.empty() && s[0] == '@') tags.insert(s);
    }
    std::set<std::string> present;
    for (int i = 0; i < 2; ++i) {
        std::string qi = "@Q" + std::to_string(i);
        std::string ipref = "@I" + std::to_string(i);
        bool has_q = tags.count(qi) > 0;
        bool has_i = false;
        for (const auto &t : tags) {
            if (t.starts_with(ipref)) {
                has_i = true;
                break;
            }
        }
        if (has_q != has_i) return std::nullopt;
        if (has_q) present.insert("inventory" + std::to_string(i));
    }
    bool named = tags.count("@C") > 0;
    if (!named) {
        for (const auto &t : tags) {
            if (t.starts_with("@I") && !t.empty() && t.back() == 'C') {
                named = true;
                break;
            }
        }
    }
    bool has_p = tags.count("@P") > 0;
    bool has_e = tags.count("@E") > 0;
    if (named != has_p || (has_e && !named)) return std::nullopt;
    if (named) present.insert("unit");
    if (tags.count("@T")) present.insert("total");
    bool has_goal = tags.count("@D") > 0;
    if (!has_goal) {
        for (const auto &t : tags) {
            if (t.starts_with("@I") && !t.empty() && t.back() == 'D') {
                has_goal = true;
                break;
            }
        }
    }
    if (has_goal) present.insert("goal");
    if (present.empty()) return std::nullopt;
    return present;
}

std::vector<std::string> fc_localize(const std::vector<std::string> &seq) {
    std::map<char, int> order;
    std::vector<std::string> out;
    out.reserve(seq.size());
    for (std::string t : seq) {
        if ((t.starts_with("@Q") || t.starts_with("@I")) && t.size() >= 3) {
            char key = t[2];
            auto it = order.find(key);
            int n = 0;
            if (it == order.end()) {
                n = static_cast<int>(order.size());
                order[key] = n;
            } else {
                n = it->second;
            }
            t = t.substr(0, 2) + std::to_string(n) + t.substr(3);
        }
        out.push_back(fc_normalize(t));
    }
    return out;
}

std::vector<json> fc_fragments(const json &model) {
    std::vector<json> output;
    std::map<std::string, std::unordered_set<std::string>> strong;
    const auto &sentences = model.at("sentences");
    for (const auto &row : sentences) {
        std::vector<std::string> raw = row[2].get<std::vector<std::string>>();
        auto whole = fc_facts(raw);
        if (whole && whole->size() == 1) {
            const std::string &mode = *whole->begin();
            for (const auto &t : raw) {
                if (is_unicode_alpha_str(t) && !fc_articles().count(t) && !fc_copula().count(t) &&
                    !fc_do().count(t) && !fc_coord().count(t)) {
                    strong[mode].insert(t);
                }
            }
        }
    }
    static const std::unordered_set<std::string> kBadTrailing = {
        "for", "with", "at", "of", "by", "from", "to", "including"};
    for (const auto &row : sentences) {
        std::string sid = row[0].get<std::string>();
        std::vector<std::string> word = row[2].get<std::vector<std::string>>();
        auto total = fc_facts(word);
        if (!total) continue;
        size_t n = word.size();
        std::set<size_t> cuts = {0, n};
        for (size_t i = 1; i < n; ++i) {
            std::vector<std::string> lv(word.begin(), word.begin() + static_cast<ptrdiff_t>(i));
            std::vector<std::string> rv(word.begin() + static_cast<ptrdiff_t>(i), word.end());
            auto left = fc_facts(lv);
            auto right = fc_facts(rv);
            if (!left || !right) continue;
            bool overlap = false;
            for (const auto &x : *left) {
                if (right->count(x)) {
                    overlap = true;
                    break;
                }
            }
            if (overlap) continue;
            if (word[i - 1] == "$" || fc_boundary().count(word[i]) ||
                fc_boundary().count(word[i - 1]))
                continue;
            cuts.insert(i);
        }
        for (size_t a : cuts) {
            for (size_t b : cuts) {
                if (b <= a) continue;
                std::vector<std::string> seq(word.begin() + static_cast<ptrdiff_t>(a),
                                             word.begin() + static_cast<ptrdiff_t>(b));
                auto kinds = fc_facts(seq);
                if (!kinds) continue;
                bool has_bnd = false;
                for (const auto &t : seq) {
                    if (fc_boundary().count(t)) {
                        has_bnd = true;
                        break;
                    }
                }
                if (has_bnd) continue;
                if (*kinds == std::set<std::string>{"total"} && (a != 0 || b != n)) {
                    bool ok = false;
                    const auto &st = strong["total"];
                    for (const auto &w : seq) {
                        if (is_unicode_alpha_str(w) && (st.count(w) || w == "for")) {
                            ok = true;
                            break;
                        }
                    }
                    if (!ok) continue;
                }
                if ((kinds->count("unit") || kinds->count("goal")) && (a != 0 || b != n)) {
                    bool left_ok = (a == 0 || fc_coord().count(word[a - 1]));
                    bool right_ok = (b == n || fc_coord().count(word[b]));
                    if (!(left_ok && right_ok)) continue;
                }
                if (fc_coord().count(seq.front()) || fc_coord().count(seq.back())) continue;
                if (kBadTrailing.count(seq.back())) continue;
                output.push_back(json::array({sid, false, fc_localize(seq)}));
            }
        }
    }
    // Operators
    if (model.contains("operators") && model["operators"].is_array()) {
        static const std::map<std::string, std::map<std::string, std::string>> kMapping = {
            {"total", {{"total", "@T"}}},
            {"unit", {{"owner", "@C"}, {"known_unit_price", "@P"}}},
            {"goal", {{"target", "@D"}}},
        };
        for (const auto &rec : model["operators"]) {
            if (!rec.is_object() || !rec.contains("qualified") || !rec["qualified"].is_boolean() ||
                !rec["qualified"].get<bool>() || !rec.contains("evidence") ||
                !rec["evidence"].is_array() || rec["evidence"].empty())
                continue;
            std::string text = rec.value("text", "");
            std::string kind = rec.value("role", "");
            auto mit = kMapping.find(kind);
            if (mit == kMapping.end()) continue;
            std::string text_cf = utf8_casefold(text);
            auto text_u32 = utf8_to_u32(text_cf);
            auto offsets = utf8_cp_offsets(text);
            std::vector<std::tuple<int, int, std::string>> spans;
            const json &slots = rec.contains("slots") && rec["slots"].is_object()
                                    ? rec["slots"]
                                    : json::object();
            for (const auto &[k, marker] : mit->second) {
                std::string val;
                if (slots.contains(k)) {
                    if (slots[k].is_string()) val = slots[k].get<std::string>();
                    else if (slots[k].is_object() && slots[k].contains("text") &&
                             slots[k]["text"].is_string())
                        val = slots[k]["text"].get<std::string>();
                }
                if (val.empty()) break;
                auto val_u32 = utf8_to_u32(utf8_casefold(val));
                int count = 0;
                int hit_pos = -1;
                for (size_t pos = 0; pos + val_u32.size() <= text_u32.size(); ++pos) {
                    if (std::equal(val_u32.begin(), val_u32.end(),
                                   text_u32.begin() + static_cast<ptrdiff_t>(pos))) {
                        ++count;
                        hit_pos = static_cast<int>(pos);
                    }
                }
                if (count != 1) break;
                int a = hit_pos;
                int b = a + static_cast<int>(val_u32.size());
                if (!val.empty() && val[0] == '$') ++a;
                spans.emplace_back(a, b, marker);
            }
            if (spans.size() != mit->second.size()) continue;
            std::sort(spans.begin(), spans.end());
            std::vector<std::string> seq;
            int last = 0;
            bool ok = true;
            for (const auto &[a, b, m] : spans) {
                if (a < last) {
                    ok = false;
                    break;
                }
                for (const auto &t : pr_tokens(cp_slice(text, offsets, last, a)))
                    seq.push_back(t.text);
                seq.push_back(m);
                last = b;
            }
            if (ok) {
                for (const auto &t : pr_tokens(cp_slice(text, offsets, last, utf8_cp_len(text))))
                    seq.push_back(t.text);
                std::vector<std::string> cleaned;
                for (const auto &w : seq) {
                    if (w != "." && w != "?" && w != "!" && w != ";") cleaned.push_back(w);
                }
                if (fc_facts(cleaned).has_value()) {
                    output.push_back(
                        json::array({rec["evidence"][0].get<std::string>(), false, fc_localize(cleaned)}));
                }
            }
        }
    }
    return output;
}

std::string lf_lemma(std::string_view w) {
    std::string s(w);
    if (fc_copula().count(s)) return "@be";
    if (fc_do().count(s)) return "@do";
    if (s == "a" || s == "an") return "@indef";
    if (s.size() > 4 && s.ends_with("ied")) return s.substr(0, s.size() - 3) + "y";
    if (s.size() > 4 && s.ends_with("ed")) {
        char c3 = s[s.size() - 3];
        if (c3 == 'c' || c3 == 'g' || c3 == 's' || c3 == 'v') return s.substr(0, s.size() - 1);
        return s.substr(0, s.size() - 2);
    }
    return pr_stem(s);
}

std::set<std::string> lf_words(const std::vector<std::string> &seq) {
    std::set<std::string> out;
    for (const auto &x : seq) {
        if (is_unicode_alpha_str(x)) out.insert(lf_lemma(x));
    }
    return out;
}

LocalFacts::LocalFacts(const json &model) {
    json evidence = (model.contains("verified_price_terms") && model["verified_price_terms"].is_object())
                        ? model["verified_price_terms"]
                        : json::object();
    if (evidence.contains("selectors") && evidence["selectors"].is_array()) {
        for (const auto &t : evidence["selectors"]) {
            if (!t.contains("evidence") || !t["evidence"].is_array() || t["evidence"].empty())
                continue;
            std::vector<std::string> ind, col;
            for (const auto &w : split_ws(t.value("individual", ""))) ind.push_back(lf_lemma(w));
            for (const auto &w : split_ws(t.value("collective", ""))) col.push_back(lf_lemma(w));
            auto ev = t["evidence"].get<std::vector<std::string>>();
            for (const auto &w : ind) basis_.insert(w);
            selectors_.emplace_back(std::move(ind), std::move(ev));
            collectives_.push_back(std::move(col));
        }
    }
    if (evidence.contains("properties") && evidence["properties"].is_array()) {
        for (const auto &t : evidence["properties"]) {
            if (!t.contains("evidence") || !t["evidence"].is_array() || t["evidence"].empty())
                continue;
            properties_[lf_lemma(t.value("term", ""))] =
                t["evidence"].get<std::vector<std::string>>();
        }
    }
    if (model.contains("actors_exact") && model["actors_exact"].is_array()) {
        for (const auto &x : model["actors_exact"]) {
            if (x.is_string()) optional_actors_.insert(x.get<std::string>());
        }
    }
    if (model.contains("operators") && model["operators"].is_array()) {
        for (const auto &r : model["operators"]) {
            if (!r.value("qualified", false)) continue;
            std::string role = r.value("role", "");
            if (r.contains("anchors") && r["anchors"].is_array()) {
                for (const auto &a : r["anchors"]) {
                    std::vector<std::string> shape;
                    for (const auto &t : pr_tokens(a.get<std::string>()))
                        shape.push_back(lf_lemma(t.text));
                    if (!shape.empty()) operators_[role].insert(std::move(shape));
                }
            }
            auto lex = lf_words(pr_normalized(pr_tokens(r.value("text", ""))));
            allowed_[role].insert(lex.begin(), lex.end());
            terms_[role].insert(lex.begin(), lex.end());
        }
    }
    std::unordered_set<std::string> func_lem;
    for (const auto &w : lf_function()) func_lem.insert(lf_lemma(w));
    std::unordered_set<std::string> empty_set = func_lem;
    empty_set.insert(basis_.begin(), basis_.end());

    for (const auto &row : model.at("sentences")) {
        std::string sid = row[0].get<std::string>();
        std::vector<std::string> seq = row[2].get<std::vector<std::string>>();
        auto raw = fc_facts(seq);
        if (!raw) continue;
        std::set<std::string> kinds;
        for (const auto &x : *raw) {
            if (x == "total" || x == "unit" || x == "goal" || x.starts_with("inventory"))
                kinds.insert(x);
        }
        auto lex = lf_words(seq);
        std::string mode;
        if (kinds == std::set<std::string>{"goal"}) {
            mode = "goal";
            intents_.insert(lf_lemma(seq[0]));
            for (const auto &w : lex) proofs_["goal"].try_emplace(w, sid);
        } else if (kinds == std::set<std::string>{"unit"}) {
            mode = "unit";
        } else if (!kinds.count("goal") && !kinds.count("unit")) {
            bool has_inv = false;
            for (const auto &x : kinds) {
                if (x.starts_with("inventory")) {
                    has_inv = true;
                    break;
                }
            }
            mode = has_inv ? "basket" : "total";
            if (kinds.count("total")) {
                allowed_["total"].insert(lex.begin(), lex.end());
                if (kinds == std::set<std::string>{"total"}) {
                    terms_["total"].insert(lex.begin(), lex.end());
                    std::set<std::string> substantive;
                    for (const auto &w : lex) {
                        if (!empty_set.count(w)) substantive.insert(w);
                    }
                    if (substantive.size() >= 2) total_witnesses_.emplace_back(sid, std::move(substantive));
                }
            }
        } else {
            continue;
        }
        allowed_[mode].insert(lex.begin(), lex.end());
        terms_[mode].insert(lex.begin(), lex.end());
        for (const auto &w : lex) proofs_[mode].try_emplace(w, sid);
        if (mode == "basket") {
            std::vector<size_t> qpos, items;
            for (size_t i = 0; i < seq.size(); ++i) {
                if (seq[i].starts_with("@Q")) qpos.push_back(i);
                if (seq[i].starts_with("@I")) items.push_back(i);
            }
            if (qpos.size() == 2 && items.size() == 2) {
                size_t lo = std::max(qpos[0], items[0]);
                size_t hi = std::min(qpos[1], items[1]);
                std::vector<std::string> between;
                for (size_t i = lo + 1; i < hi; ++i) {
                    if (!seq[i].starts_with("@") && seq[i] != "$")
                        between.push_back(lf_lemma(seq[i]));
                }
                if (!between.empty() && between.size() <= 5) joins_.insert(std::move(between));
            }
        }
    }
    for (const auto &[k, _] : properties_) price_.insert(k);
    for (const auto &w : terms_["total"]) {
        if (!empty_set.count(w)) total_.insert(w);
    }
    function_ = std::move(func_lem);
    vocab_ = function_;
    vocab_.insert(allowed_["basket"].begin(), allowed_["basket"].end());
    vocab_.insert(allowed_["total"].begin(), allowed_["total"].end());
}

std::vector<FactCandidate> LocalFacts::goals(const std::vector<Token> &ts,
                                             std::string_view text,
                                             const PurchaseReader &partial) const {
    std::vector<FactCandidate> out;
    auto seq = pr_normalized(ts);
    int n = static_cast<int>(seq.size());
    if (n < 3 || n > 28 || !intents_.count(lf_lemma(seq[0]))) return out;
    for (const auto &w : seq) {
        if (lf_logic().count(w)) return out;
    }
    auto offsets = utf8_cp_offsets(text);
    for (int a = 0; a < n; ++a) {
        int bmax = std::min(n, a + 5);
        for (int b = a + 1; b <= bmax; ++b) {
            std::vector<Token> group(ts.begin() + a, ts.begin() + b);
            if (!partial.accept_item(group) || pr_stem(seq[b - 1]) != seq[b - 1]) continue;
            std::vector<std::string> remainder;
            remainder.insert(remainder.end(), seq.begin(), seq.begin() + a);
            remainder.insert(remainder.end(), seq.begin() + b, seq.end());
            bool bad_tok = false;
            for (const auto &w : remainder) {
                if (!is_unicode_alpha_str(w) && w != "'" && w != "-") {
                    bad_tok = true;
                    break;
                }
            }
            if (bad_tok) continue;
            auto lex = lf_words(remainder);
            std::vector<std::string> props;
            for (const auto &w : lex) {
                if (price_.count(w)) props.push_back(w);
            }
            if (props.empty()) continue;
            bool subset_ok = true;
            auto it_g = allowed_.find("goal");
            for (const auto &w : lex) {
                bool in_goal = (it_g != allowed_.end() && it_g->second.count(w) > 0);
                if (!in_goal && !function_.count(w)) {
                    subset_ok = false;
                    break;
                }
            }
            if (!subset_ok) continue;
            std::vector<std::string> prefix;
            for (int k = 0; k < a; ++k) prefix.push_back(lf_lemma(seq[k]));
            const std::vector<std::string> *singular = nullptr;
            for (const auto &[term, ids] : selectors_) {
                if (term.size() <= prefix.size() &&
                    std::equal(term.begin(), term.end(),
                               prefix.end() - static_cast<ptrdiff_t>(term.size()))) {
                    singular = &ids;
                    break;
                }
            }
            if (!singular) continue;
            auto it_tg = terms_.find("goal");
            bool total_conflict = false;
            for (const auto &w : lex) {
                if (total_.count(w) && !price_.count(w) &&
                    !(it_tg != terms_.end() && it_tg->second.count(w))) {
                    total_conflict = true;
                    break;
                }
            }
            if (total_conflict) continue;
            bool has_coord = false;
            for (const auto &w : remainder) {
                if (fc_coord().count(w)) {
                    has_coord = true;
                    break;
                }
            }
            if (has_coord) continue;
            auto it_pg = proofs_.find("goal");
            std::vector<std::string> wrong;
            bool wrong_ok = true;
            for (const auto &w : lex) {
                if (!function_.count(w) && !basis_.count(w) && !price_.count(w)) {
                    if (it_pg == proofs_.end() || !it_pg->second.count(w)) {
                        wrong_ok = false;
                        break;
                    }
                    wrong.push_back(w);
                }
            }
            if (!wrong_ok) continue;
            std::vector<std::string> proof = *singular;
            for (const auto &w : props) {
                const auto &rids = properties_.at(w);
                proof.insert(proof.end(), rids.begin(), rids.end());
            }
            for (const auto &w : wrong) {
                const auto &rid = it_pg->second.at(w);
                if (!rid.empty()) proof.push_back(rid);
            }
            if (!proof.empty()) {
                FactCandidate fc;
                fc.end = n;
                fc.fields["D"] = pr_fragment(group, text, offsets);
                fc.proofs = std::move(proof);
                out.push_back(std::move(fc));
            }
        }
    }
    return out;
}

std::vector<FactCandidate> LocalFacts::baskets(const std::vector<Token> &ts,
                                               std::string_view text,
                                               const PurchaseReader &partial) const {
    static const std::unordered_set<std::string> kBasketBan = {
        "may", "might", "could", "would", "can", "should", "must",
        "approximately", "perhaps", "roughly"};
    std::vector<FactCandidate> out;
    auto seq = pr_normalized(ts);
    int n = static_cast<int>(seq.size());
    if (n > 65) return out;
    for (const auto &w : seq) {
        if (lf_logic().count(w) || kBasketBan.count(w)) return out;
    }
    std::vector<int> markers;
    for (int i = 0; i + 1 < n; ++i) {
        if (seq[i] == "$" && pr_number_value(seq[i + 1], false).ok) markers.push_back(i);
    }
    if (markers.size() != 1) return out;
    int cash = markers[0];
    auto offsets = utf8_cp_offsets(text);
    std::vector<Token> tsub(ts.begin() + cash, ts.begin() + cash + 2);
    json tspan = pr_fragment(tsub, text, offsets);
    NumVal tval = pr_number_value(seq[cash + 1], false);
    tspan["value"] = tval.str_val;
    if (!Rat::parse(tval.str_val).is_pos()) return out;

    struct Opt {
        int a, b, e;
        int64_t v;
    };
    std::vector<Opt> options;
    for (int a = 0; a < n; ++a) {
        if (a == cash || a == cash + 1) continue;
        int bmax = std::min(n, a + 3);
        for (int b = a + 1; b <= bmax; ++b) {
            std::string raw = cp_slice(text, offsets, ts[a].start, ts[b - 1].end);
            NumVal v = pr_number_value(raw, true);
            if (!v.ok || v.int_val <= 0) continue;
            int emax = std::min(n, b + 5);
            for (int e = b + 1; e <= emax; ++e) {
                std::vector<Token> sub(ts.begin() + b, ts.begin() + e);
                if (!partial.accept_item(sub)) continue;
                options.push_back({a, b, e, v.int_val});
            }
        }
    }
    for (size_t i = 0; i < options.size(); ++i) {
        const auto &[a, b, e, k] = options[i];
        for (size_t j = i + 1; j < options.size(); ++j) {
            const auto &[f, g, h, u] = options[j];
            if (f < e) continue;
            std::vector<std::string> between;
            for (int idx = e; idx < f; ++idx) {
                if (is_unicode_alpha_str(seq[idx]) || fc_coord().count(seq[idx]))
                    between.push_back(lf_lemma(seq[idx]));
            }
            if (between.empty() || !joins_.count(between)) continue;
            std::vector<std::string> left;
            bool bad_left = false;
            bool has_rate_word = false;
            for (int idx = 0; idx < n; ++idx) {
                if ((idx >= a && idx < e) || (idx >= f && idx < h) || idx == cash ||
                    idx == cash + 1)
                    continue;
                const auto &w = seq[idx];
                if (!is_unicode_alpha_str(w) && !fc_coord().count(w)) {
                    bad_left = true;
                    break;
                }
                if (w == "each" || w == "apiece" || w == "per" || w == "both") {
                    has_rate_word = true;
                    break;
                }
                left.push_back(w);
            }
            if (bad_left || has_rate_word) continue;
            auto lex = lf_words(left);
            bool in_vocab = true;
            for (const auto &w : lex) {
                if (!vocab_.count(w)) {
                    in_vocab = false;
                    break;
                }
            }
            if (!in_vocab) continue;
            std::vector<std::string> signs;
            for (const auto &w : lex) {
                if (total_.count(w)) signs.push_back(w);
            }
            bool observed_link =
                (cash > h && (cash - h == 1) && seq[h] == "for") ||
                (cash + 2 < a && (a - (cash + 2) == 1) && seq[cash + 2] == "for");
            std::vector<std::string> relation;
            for (const auto &[sid, terms] : total_witnesses_) {
                bool sub_ok = true;
                for (const auto &t : terms) {
                    if (!lex.count(t)) {
                        sub_ok = false;
                        break;
                    }
                }
                if (sub_ok) relation.push_back(sid);
            }
            if (relation.empty() && !observed_link) continue;
            std::vector<std::string> ids = relation;
            auto it_pt = proofs_.find("total");
            auto it_pb = proofs_.find("basket");
            for (const auto &s : signs) {
                std::string rid;
                if (it_pt != proofs_.end() && it_pt->second.count(s)) rid = it_pt->second.at(s);
                else if (it_pb != proofs_.end() && it_pb->second.count(s)) rid = it_pb->second.at(s);
                if (!rid.empty()) ids.push_back(std::move(rid));
            }
            for (const auto &s : lex) {
                if (!function_.count(s) && it_pb != proofs_.end() && it_pb->second.count(s)) {
                    const auto &rid = it_pb->second.at(s);
                    if (!rid.empty()) ids.push_back(rid);
                }
            }
            if (ids.empty()) continue;
            FactCandidate fc;
            fc.end = n;
            json q0 = pr_fragment(std::vector<Token>(ts.begin() + a, ts.begin() + b), text, offsets);
            q0["value"] = k;
            json q1 = pr_fragment(std::vector<Token>(ts.begin() + f, ts.begin() + g), text, offsets);
            q1["value"] = u;
            fc.fields["Q0"] = std::move(q0);
            fc.fields["I0"] = pr_fragment(std::vector<Token>(ts.begin() + b, ts.begin() + e), text, offsets);
            fc.fields["Q1"] = std::move(q1);
            fc.fields["I1"] = pr_fragment(std::vector<Token>(ts.begin() + g, ts.begin() + h), text, offsets);
            fc.fields["T"] = tspan;
            fc.proofs = std::move(ids);
            out.push_back(std::move(fc));
        }
    }
    return out;
}

std::vector<FactCandidate> LocalFacts::events(const std::vector<Token> &ts,
                                              std::string_view text,
                                              const PurchaseReader &partial) const {
    auto res = baskets(ts, text, partial);
    auto g = goals(ts, text, partial);
    res.insert(res.end(), std::make_move_iterator(g.begin()), std::make_move_iterator(g.end()));
    return res;
}

GoalMatcher::GoalMatcher(const std::vector<json> &rules) {
    std::map<std::vector<std::string>, std::string> forms;
    std::vector<std::vector<std::string>> form_order;
    for (const auto &r : rules) {
        std::string ref = r[0].get<std::string>();
        std::vector<std::string> seq = r[2].get<std::vector<std::string>>();
        auto f = fc_facts(seq);
        if (f && *f == std::set<std::string>{"goal"}) {
            auto sk = skeleton(seq);
            if (!forms.count(sk)) form_order.push_back(sk);
            forms[sk] = ref;
        }
    }
    for (const auto &shape : form_order) {
        const std::string &ref = forms.at(shape);
        auto it = std::find(shape.begin(), shape.end(), "@D");
        if (it == shape.end() || it == shape.begin()) continue;
        size_t ix = static_cast<size_t>(it - shape.begin());
        std::vector<std::string> shorter;
        shorter.insert(shorter.end(), shape.begin(), shape.begin() + static_cast<ptrdiff_t>(ix - 1));
        shorter.insert(shorter.end(), shape.begin() + static_cast<ptrdiff_t>(ix), shape.end());
        auto sit = forms.find(shorter);
        if (sit != forms.end() && sit->second != ref) {
            optional_[shape[ix - 1]] = {ref, sit->second};
        }
    }
    for (const auto &shape : form_order) {
        keys_.try_emplace(reduce(shape), forms.at(shape));
    }
}

std::vector<std::string> GoalMatcher::skeleton(const std::vector<std::string> &seq) {
    std::vector<std::string> raw;
    for (const auto &x : seq) {
        if (x != "." && x != "?" && x != "!") raw.push_back(x);
    }
    std::vector<std::string> out;
    size_t i = 0;
    while (i < raw.size()) {
        const std::string &word = raw[i];
        if (i + 1 < raw.size() && raw[i] == "how" && raw[i + 1] == "much") {
            out.push_back("~amount-question");
            i += 2;
            continue;
        }
        if (word == "what") {
            out.push_back("~what");
            ++i;
            continue;
        }
        if (fc_articles().count(word) || fc_copula().count(word) || fc_do().count(word) ||
            word == "~article" || word == "~indefinite" || word == "~be" || word == "~do") {
            ++i;
            continue;
        }
        if ((word == "can" || word == "could" || word == "would") &&
            i + 1 < raw.size() && raw[i + 1] == "you") {
            out.push_back("~request");
            i += 2;
            continue;
        }
        out.push_back(word);
        ++i;
    }
    for (size_t j = 0; j + 3 < out.size(); ++j) {
        if (out[j] == "@D" && out[j + 1] == "'" && out[j + 2] == "s") {
            std::string prop = out[j + 3];
            out[j] = prop;
            out[j + 1] = "of";
            out[j + 2] = "@D";
            out.erase(out.begin() + static_cast<ptrdiff_t>(j + 3));
            break;
        }
    }
    return out;
}

std::vector<std::string> GoalMatcher::reduce(const std::vector<std::string> &shape) const {
    auto it = std::find(shape.begin(), shape.end(), "@D");
    if (it != shape.end() && it != shape.begin()) {
        size_t ix = static_cast<size_t>(it - shape.begin());
        if (optional_.count(shape[ix - 1])) {
            std::vector<std::string> out;
            out.insert(out.end(), shape.begin(), shape.begin() + static_cast<ptrdiff_t>(ix - 1));
            out.insert(out.end(), shape.begin() + static_cast<ptrdiff_t>(ix), shape.end());
            return out;
        }
    }
    return shape;
}

std::vector<FactCandidate> GoalMatcher::match(const std::vector<Token> &ts,
                                              std::string_view text,
                                              const PurchaseReader &partial) const {
    std::vector<FactCandidate> out;
    auto words = pr_normalized(ts);
    auto offsets = utf8_cp_offsets(text);
    int n = static_cast<int>(ts.size());
    for (int a = 0; a < n; ++a) {
        int bmax = std::min(n, a + 5);
        for (int b = a + 1; b <= bmax; ++b) {
            std::vector<Token> atom(ts.begin() + a, ts.begin() + b);
            if (!partial.accept_item(atom)) continue;
            if (pr_stem(atom.back().text) != atom.back().text) continue;
            std::vector<std::string> seq;
            seq.insert(seq.end(), words.begin(), words.begin() + a);
            seq.push_back("@D");
            seq.insert(seq.end(), words.begin() + b, words.end());
            auto shape = skeleton(seq);
            auto key = reduce(shape);
            auto kit = keys_.find(key);
            if (kit != keys_.end()) {
                std::vector<std::string> refs = {kit->second};
                if (key != shape) {
                    auto dit = std::find(shape.begin(), shape.end(), "@D");
                    const auto &opt_pair = optional_.at(*(dit - 1));
                    refs.push_back(opt_pair.first);
                    refs.push_back(opt_pair.second);
                }
                FactCandidate fc;
                fc.end = n;
                fc.fields["D"] = pr_fragment(atom, text, offsets);
                fc.proofs = std::move(refs);
                out.push_back(std::move(fc));
            }
        }
    }
    return out;
}

FactChart::FactChart(const json &model) {
    json m = model;
    m.erase("fact_chart");
    m.erase("semantics");
    auto rules = fc_fragments(model);
    // Python dict deduplication preserving first-seen key order and last value
    std::map<std::pair<bool, std::vector<std::string>>, size_t> key_to_idx;
    std::vector<json> dedup_rules;
    for (const auto &r : rules) {
        auto key = std::make_pair(r[1].get<bool>(), r[2].get<std::vector<std::string>>());
        auto it = key_to_idx.find(key);
        if (it == key_to_idx.end()) {
            key_to_idx[key] = dedup_rules.size();
            dedup_rules.push_back(r);
        } else {
            dedup_rules[it->second] = r;
        }
    }
    m["sentences"] = dedup_rules;
    partial_ = std::make_unique<PurchaseReader>(m);
    goals_ = std::make_unique<GoalMatcher>(rules);
    if (model.value("local_fact_scope", false)) {
        local_ = std::make_unique<LocalFacts>(model);
    }
    // Price conditions
    if (model.value("qualified_subclauses", false)) {
        std::map<std::vector<std::string>, std::string> units_map;
        for (const auto &r : rules) {
            auto w = r[2].get<std::vector<std::string>>();
            auto f = fc_facts(w);
            if (f && *f == std::set<std::string>{"unit"}) {
                units_map[w] = r[0].get<std::string>();
            }
        }
        for (const auto &row : model.at("sentences")) {
            std::string identity = row[0].get<std::string>();
            auto raw = row[2].get<std::vector<std::string>>();
            if (std::count(raw.begin(), raw.end(), ",") != 1) continue;
            auto rf = fc_facts(raw);
            if (!rf || *rf != std::set<std::string>{"unit", "goal"}) continue;
            size_t stop = static_cast<size_t>(std::find(raw.begin(), raw.end(), ",") - raw.begin());
            std::vector<std::string> after(raw.begin() + static_cast<ptrdiff_t>(stop + 1), raw.end());
            auto af = fc_facts(after);
            if (!af || *af != std::set<std::string>{"goal"} || !is_unicode_alpha_str(raw[0]))
                continue;
            std::vector<std::string> mid(raw.begin() + 1, raw.begin() + static_cast<ptrdiff_t>(stop));
            auto shape = fc_localize(mid);
            auto uit = units_map.find(shape);
            if (uit != units_map.end() && uit->second != identity) {
                price_conditions_[raw[0]] = {identity, uit->second};
            }
        }
    }
}

FactChart::~FactChart() = default;

std::vector<SentenceParse> FactChart::parse(const std::vector<Token> &ts,
                                            bool is_question,
                                            std::string_view text) const {
    if (!ts.empty()) {
        auto pit = price_conditions_.find(ts[0].text);
        if (pit != price_conditions_.end()) {
            std::vector<size_t> splits;
            for (size_t i = 0; i < ts.size(); ++i) {
                if (ts[i].text == ",") splits.push_back(i);
            }
            if (splits.size() != 1) return {};
            size_t j = splits[0];
            if (j < 2 || j >= ts.size() - 1) return {};
            std::vector<Token> lts(ts.begin() + 1, ts.begin() + static_cast<ptrdiff_t>(j));
            std::vector<Token> rts(ts.begin() + static_cast<ptrdiff_t>(j + 1), ts.end());
            auto left = parse_inner(lts, false, text);
            auto right = parse_inner(rts, is_question, text);
            std::vector<SentenceParse> matches;
            for (const auto &lp : left) {
                std::set<std::string> keys;
                for (const auto &[k, _] : lp.fields) {
                    if (k != "E") keys.insert(k);
                }
                if (keys != std::set<std::string>{"P", "C"}) continue;
                for (const auto &rp : right) {
                    if (rp.fields.size() != 1 || !rp.fields.count("D")) continue;
                    SentenceParse sp;
                    sp.fields = lp.fields;
                    sp.fields["D"] = rp.fields.at("D");
                    sp.proofs = lp.proofs;
                    sp.proofs.insert(sp.proofs.end(), rp.proofs.begin(), rp.proofs.end());
                    sp.proofs.insert(sp.proofs.end(), pit->second.begin(), pit->second.end());
                    matches.push_back(std::move(sp));
                }
            }
            return matches;
        }
    }
    return parse_inner(ts, is_question, text);
}

std::vector<SentenceParse> FactChart::parse_inner(const std::vector<Token> &ts,
                                                  bool is_question,
                                                  std::string_view text) const {
    std::vector<Token> norm;
    norm.reserve(ts.size());
    for (const auto &t : ts) norm.push_back({fc_normalize(t.text), t.start, t.end});
    int n = static_cast<int>(norm.size());

    struct State {
        std::map<std::string, json> fs;
        std::vector<std::pair<json, json>> ls;
        std::vector<std::string> ev;
        std::map<std::string, json> actors;
    };
    using Sig = std::tuple<std::vector<std::pair<std::string, int>>, std::vector<int>,
                           std::vector<std::pair<std::string, int>>>;

    std::map<int, std::vector<State>> reachable;
    reachable[0].push_back(State{});
    std::map<int, std::set<Sig>> dedup;
    std::vector<SentenceParse> complete;

    for (int i = 0; i < n; ++i) {
        auto rit = reachable.find(i);
        if (rit == reachable.end() || rit->second.empty()) continue;
        for (const auto &[_, vec] : reachable) {
            if (vec.size() > 256) return {};
        }
        int start = i;
        if (fc_coord().count(norm[i].text)) {
            if (i == 0) continue;
            ++start;
            if (start >= n) continue;
        }
        std::vector<Token> sub_norm(norm.begin() + start, norm.end());
        auto candidates = partial_->parse_sentence_prefix(sub_norm, false, text);
        std::vector<int> goal_ends = {n};
        for (int j = start + 2; j < n; ++j) {
            if (fc_coord().count(norm[j].text)) goal_ends.push_back(j);
        }
        for (int end : goal_ends) {
            auto gm = goals_->match(std::vector<Token>(norm.begin() + start, norm.begin() + end),
                                    text, *partial_);
            candidates.insert(candidates.end(), std::make_move_iterator(gm.begin()),
                              std::make_move_iterator(gm.end()));
            if (local_) {
                auto lm = local_->events(std::vector<Token>(ts.begin() + start, ts.begin() + end),
                                         text, *partial_);
                candidates.insert(candidates.end(), std::make_move_iterator(lm.begin()),
                                  std::make_move_iterator(lm.end()));
            }
        }
        const auto prev_copy = rit->second;
        for (const auto &cand : candidates) {
            if (cand.end == 0) continue;
            std::map<std::string, json> bare;
            for (const char *k : {"T", "P", "C", "D", "E"}) {
                auto it = cand.fields.find(k);
                if (it != cand.fields.end()) bare[k] = it->second;
            }
            std::vector<std::pair<json, json>> pairs;
            for (int j = 0; j < 2; ++j) {
                std::string qk = "Q" + std::to_string(j);
                std::string ik = "I" + std::to_string(j);
                auto qit = cand.fields.find(qk);
                auto iit = cand.fields.find(ik);
                if (qit != cand.fields.end() && iit != cand.fields.end()) {
                    pairs.emplace_back(qit->second, iit->second);
                }
            }
            std::map<std::string, json> subjects;
            for (const auto &[k, v] : cand.fields) {
                if (!k.empty() && k[0] == 'S') subjects[k] = v;
            }
            for (const auto &st : prev_copy) {
                bool clash = false;
                for (const auto &[k, _] : bare) {
                    if (st.fs.count(k)) {
                        clash = true;
                        break;
                    }
                }
                if (clash || st.ls.size() + pairs.size() > 2) continue;
                bool actor_clash = false;
                for (const auto &[k, v] : subjects) {
                    auto ait = st.actors.find(k);
                    if (ait != st.actors.end() &&
                        utf8_casefold(v["text"].get<std::string>()) !=
                            utf8_casefold(ait->second["text"].get<std::string>())) {
                        actor_clash = true;
                        break;
                    }
                }
                if (actor_clash) continue;
                State nxt = st;
                for (const auto &[k, v] : bare) nxt.fs[k] = v;
                nxt.ls.insert(nxt.ls.end(), pairs.begin(), pairs.end());
                nxt.ev.insert(nxt.ev.end(), cand.proofs.begin(), cand.proofs.end());
                for (const auto &[k, v] : subjects) nxt.actors[k] = v;
                int pos = cand.end + start;
                if (pos == n) {
                    if (is_question && !nxt.fs.count("D")) continue;
                    SentenceParse sp;
                    sp.fields = nxt.fs;
                    for (const auto &[k, v] : nxt.actors) sp.fields[k] = v;
                    for (size_t j = 0; j < nxt.ls.size(); ++j) {
                        sp.fields["Q" + std::to_string(j)] = nxt.ls[j].first;
                        sp.fields["I" + std::to_string(j)] = nxt.ls[j].second;
                    }
                    sp.proofs = std::move(nxt.ev);
                    complete.push_back(std::move(sp));
                } else {
                    Sig sig;
                    for (const auto &[k, v] : nxt.fs)
                        std::get<0>(sig).emplace_back(k, v["start"].get<int>());
                    for (const auto &pr : nxt.ls)
                        std::get<1>(sig).push_back(pr.first["start"].get<int>());
                    for (const auto &[k, v] : nxt.actors)
                        std::get<2>(sig).emplace_back(k, v["start"].get<int>());
                    auto &seen = dedup[pos];
                    if (seen.insert(sig).second) {
                        reachable[pos].push_back(std::move(nxt));
                    }
                }
            }
        }
    }
    return complete;
}

/* ============================================================================
 * moc_purchase_actors.py
 * ============================================================================ */

namespace {

json actors_probe(const fs::path &folder, const json &row, const TeacherClient &tc) {
    std::string q = row.at("prompt").get<std::string>();
    auto [uid, x] = tc.guard_call(
        folder, "identify",
        "Identify the one explicitly named customer as the grammatical subject of a purchase or "
        "payment verb. Copy the complete exact subject including article or pronoun. If none "
        "exists or the sentence mentions more than one buyer, return NONE. Suggest two different "
        "proper names of people as hypothetical substitute purchasers, one first name for each. "
        "No item name can be a purchaser here.",
        q,
        schema_obj({{"subject", schema_string()},
                    {"replacement1", schema_string()},
                    {"replacement2", schema_string()}}));
    std::string name = trim_ws(x.value("subject", ""));
    std::vector<std::string> alternates = {
        trim_ws(x.value("replacement1", "")),
        trim_ws(x.value("replacement2", "")),
    };
    static const std::regex kNameRe(R"(^[A-Za-z]+(?: [A-Za-z]+){0,2}$)");
    static const std::regex kAltRe(R"(^[A-Z][a-z]{1,18}$)");
    std::set<std::string> uniq_cf = {utf8_casefold(name), utf8_casefold(alternates[0]),
                                     utf8_casefold(alternates[1])};
    if (utf8_casefold(name) == "none" || !std::regex_match(name, kNameRe) || uniq_cf.size() != 3)
        return json::array();
    for (const auto &alt : alternates) {
        if (!std::regex_match(alt, kAltRe)) return json::array();
    }
    // Find word-boundary case-insensitive spans in q (in codepoint offsets)
    auto u_q = utf8_to_u32(q);
    auto u_name = utf8_to_u32(name);
    auto offsets = utf8_cp_offsets(q);
    std::vector<std::pair<int, int>> spans;
    for (size_t i = 0; i + u_name.size() <= u_q.size(); ++i) {
        if (!match_word_ci(u_q, i, u_name)) continue;
        bool l_ok = (i == 0) || !is_word_cp(u_q[i - 1]);
        bool r_ok = (i + u_name.size() == u_q.size()) || !is_word_cp(u_q[i + u_name.size()]);
        if (l_ok && r_ok) {
            spans.emplace_back(static_cast<int>(i), static_cast<int>(i + u_name.size()));
            i += u_name.size() - 1;
        }
    }
    if (spans.empty()) return json::array();
    std::vector<std::pair<int, int>> prot;
    for (auto git = row.at("items").begin(); git != row.at("items").end(); ++git) {
        for (auto sit = git.value().begin(); sit != git.value().end(); ++sit) {
            prot.emplace_back(sit.value().at("start").get<int>(), sit.value().at("end").get<int>());
        }
    }
    for (const auto &[a, b] : spans) {
        for (const auto &[i, j] : prot) {
            if (a < j && i < b) return json::array();
        }
    }
    std::vector<std::string> evidence = {uid};
    int64_t expected_cents = row.at("cents").get<int64_t>();
    for (size_t idx = 0; idx < alternates.size(); ++idx) {
        std::string txt = q;
        for (auto it = spans.rbegin(); it != spans.rend(); ++it) {
            auto cur_off = utf8_cp_offsets(txt);
            txt = txt.substr(0, cur_off[it->first]) + alternates[idx] + txt.substr(cur_off[it->second]);
        }
        auto [rid, cents] = receipt_money(folder, "counter" + std::to_string(idx), txt, tc);
        if (!cents.has_value() || *cents != expected_cents || !rid.has_value()) return json::array();
        evidence.push_back(*rid);
    }
    json out = json::array();
    for (const auto &[a, b] : spans) {
        out.push_back(json{
            {"start", a},
            {"end", b},
            {"text", cp_slice(q, offsets, a, b)},
            {"kind", "buyer"},
            {"witnesses", evidence},
            {"alternates", alternates},
        });
    }
    return out;
}

} // namespace

std::vector<json> actors_annotated(const fs::path &store_dir, const std::vector<json> &rows,
                                   const TeacherClient &tc, int limit) {
    fs::path root = curriculum_folder(store_dir, tc) / "buyer-references";
    ensure_dir(root);
    std::vector<json> result;
    int probed = 0;
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) {
            result.push_back(row);
            continue;
        }
        fs::path folder = root / row.at("source_id").get<std::string>();
        ensure_dir(folder);
        json actors = json::array();
        {
            FileLock lk(folder / "buyer.lock");
            fs::path dest = folder / "verified.json";
            std::error_code ec;
            if (fs::exists(dest, ec)) {
                actors = read_json_file(dest);
            } else if (probed < limit) {
                actors = actors_probe(folder, row, tc);
                ++probed;
                save_json_atomic(dest, actors);
            }
        }
        if (!actors.empty()) {
            json copy = row;
            copy["actors"] = std::move(actors);
            result.push_back(std::move(copy));
        } else {
            result.push_back(row);
        }
    }
    return result;
}

/* ============================================================================
 * moc_purchase_denominations.py
 * ============================================================================ */

fs::path denominations_folder(const fs::path &store_dir, const TeacherClient &tc) {
    return store_dir / "purchase-role-evidence" / "purchase-currency-notation.v1" /
           contract_id_cpp(tc.teacher_configuration());
}

json denominations_acquire(const fs::path &store_dir, const TeacherClient &tc) {
    fs::path dir = denominations_folder(store_dir, tc);
    ensure_dir(dir);
    FileLock lk(dir / "training.lock");
    fs::path path = dir / "verified.json";
    std::error_code ec;
    if (fs::exists(path, ec)) return read_json_file(path);
    json names = schema_obj({{"singular", schema_string()}, {"plural", schema_string()}});
    std::string instruction =
        "Give the official American English currency words for one major USD accounting unit and "
        "one hundredth of it. Return the singular and plural of each as one ordinary lowercase noun.";
    auto [author, forms] = tc.guard_call(
        dir, "candidate", instruction, "USD prices on an ordinary shop receipt.",
        schema_obj({{"major", names}, {"minor", names}}));
    json result = json::object();
    json scalar = schema_obj({{"value", schema_integer()}});
    static const std::regex kWordRe(R"(^[a-z]{2,20}$)");
    for (const auto &[group, scale] : std::vector<std::pair<std::string, int>>{{"major", 1}, {"minor", 100}}) {
        const json &terms = forms.at(group);
        std::string singular = terms.value("singular", "");
        std::string plural = terms.value("plural", "");
        if (!std::regex_match(singular, kWordRe) || !std::regex_match(plural, kWordRe)) continue;
        std::vector<std::pair<std::string, int>> cases = {
            {"Each of 4 cups costs one " + singular + ". Find the total price in US cents.", 400 / scale},
            {"I paid forty-seven " + plural +
                 " for a pack of twelve coasters. What is the price of the entire pack in US cents?",
             4700 / scale},
            {"Two notepads cost 18 " + plural +
                 " each. What is the cost of the two together in US cents?",
             3600 / scale},
        };
        std::vector<std::string> evidence = {author};
        bool all_ok = true;
        for (const auto &[prompt, expected] : cases) {
            auto [rid, answer] = tc.guard_call(
                dir, sha256_hex(prompt).substr(0, 16),
                "Read the given amounts as printed in US currency and solve this exact question. "
                "Return -1 if the units, number of items or question are unclear.",
                prompt, scalar);
            evidence.push_back(rid);
            if (!answer.contains("value") || !answer["value"].is_number_integer() ||
                answer["value"].get<int>() != expected) {
                all_ok = false;
                break;
            }
        }
        if (all_ok) {
            for (const auto &w : {singular, plural}) {
                std::string term = pr_stem(w);
                if (result.contains(term) && result[term]["scale"].get<int>() != scale)
                    throw std::invalid_argument("Conflicting denomination evidence.");
                result[term] = json{{"scale", scale}, {"evidence", evidence}};
            }
        }
    }
    save_json_atomic(path, result);
    return result;
}

/* ============================================================================
 * moc_purchase_selectors.py
 * ============================================================================ */

fs::path selectors_folder(const fs::path &store_dir, const TeacherClient &tc) {
    return store_dir / "purchase-role-evidence" / "purchase-selector-meaning.v1" /
           contract_id_cpp(tc.teacher_configuration());
}

json selectors_acquire(const fs::path &store_dir, const TeacherClient &tc) {
    fs::path dir = selectors_folder(store_dir, tc);
    ensure_dir(dir);
    FileLock lk(dir / "train.lock");
    fs::path target = dir / "verified.json";
    std::error_code ec;
    if (fs::exists(target, ec)) return read_json_file(target);
    json accepted = json::array();
    json paid = json::array();
    static const std::regex kSelRe(R"(^[a-z]+(?: [a-z]+){0,3}$)");
    static const std::regex kPropRe(R"(^[a-z]{2,15}$)");
    json pair_schema = schema_obj({{"single", schema_string()}, {"group", schema_string()}});
    json families_schema = schema_obj({{"a", pair_schema}, {"b", pair_schema}, {"c", pair_schema}, {"d", pair_schema}});
    for (const std::string &family : {
             std::string("unstressed articles and numerals"),
             std::string("distribution and per-unit selection"),
             std::string("explicit single-item nouns or adjectives")}) {
        std::string tag = sha256_hex(family).substr(0, 8);
        auto [author, res] = tc.guard_call(
            dir, tag + "-author",
            "Produce four pairs of English determiner phrases. The first must explicitly refer to "
            "ONE of several kites; the second to ALL the kites together. Each entry is the words "
            "that go before the noun 'kite' or 'kites', without that noun. Keep it short and "
            "grammatical in 'What is the price of ...?'. The two categories must have different "
            "numerical consequences.",
            family, families_schema);
        for (const char *k : {"a", "b", "c", "d"}) {
            if (!res.contains(k)) continue;
            const json &pair = res[k];
            std::string a = trim_ws(ascii_lower(pair.value("single", "")));
            std::string b = trim_ws(ascii_lower(pair.value("group", "")));
            if (a == b || !std::regex_match(a, kSelRe) || !std::regex_match(b, kSelRe)) continue;
            std::string name = "pair-" + sha256_hex(a + "|" + b).substr(0, 12);
            std::vector<std::string> witness = {author};
            struct Case { std::string expr, noun; int n, total, wanted; };
            std::vector<Case> cases = {
                {a, "kite", 3, 21, 7},
                {a, "kite", 5, 65, 13},
                {b, "kites", 3, 21, 21},
                {b, "kites", 5, 65, 65},
            };
            bool ok = true;
            for (size_t i = 0; i < cases.size(); ++i) {
                const auto &c = cases[i];
                std::string q = "All the kites cost the same. I bought " + std::to_string(c.n) +
                                " kites for a total of " + std::to_string(c.total) +
                                " dollars. What is the price of " + c.expr + " " + c.noun + "?";
                auto [rid, ans] = tc.guard_call(
                    dir, name + "-" + std::to_string(i),
                    "Solve the exact requested price in dollars. If the request is grammatically "
                    "incoherent or its quantity is unspecified, return -1. Do not guess the "
                    "intended number.",
                    q, schema_obj({{"dollars", schema_integer()}}));
                witness.push_back(rid);
                if (!ans.contains("dollars") || !ans["dollars"].is_number_integer() ||
                    ans["dollars"].get<int>() != c.wanted) {
                    ok = false;
                    break;
                }
            }
            if (ok) {
                bool dup = false;
                for (const auto &r : accepted) {
                    if (r["individual"] == a && r["collective"] == b) {
                        dup = true;
                        break;
                    }
                }
                if (!dup) {
                    accepted.push_back(json{
                        {"individual", a}, {"collective", b}, {"evidence", witness}});
                }
            }
        }
    }
    auto [ref, labels] = tc.guard_call(
        dir, "properties",
        "List four simple common English nouns or verbs that refer to the monetary amount a "
        "shopper pays for a single item, excluding its weight, quantity or a unit of measurement. "
        "Give a single word per field.",
        "Varied terminology used in ordinary price questions.",
        schema_obj({{"a", schema_string()}, {"b", schema_string()}, {"c", schema_string()}, {"d", schema_string()}}));
    std::set<std::string> uniq_words;
    for (auto it = labels.begin(); it != labels.end(); ++it) {
        if (it.value().is_string()) uniq_words.insert(trim_ws(ascii_lower(it.value().get<std::string>())));
    }
    for (const auto &word : uniq_words) {
        if (!std::regex_match(word, kPropRe)) continue;
        std::vector<std::string> evidence = {ref};
        bool ok = true;
        std::vector<std::tuple<int, int, int>> tests = {{5, 9, 3}, {8, 4, 6}};
        for (size_t i = 0; i < tests.size(); ++i) {
            auto [n, v, w] = tests[i];
            std::string q = std::to_string(n) + " identical widgets weigh " + std::to_string(w) +
                            " ounces apiece and retail for " + std::to_string(v) +
                            " dollars apiece. The requested property of one widget is '" + word + "'.";
            auto [rid, a] = tc.guard_call(
                dir, "property-" + word + std::to_string(i),
                "Select the measurement named by the supplied English term in its ordinary "
                "shopping sense. Return the measurement's NUMBER as printed, or -1 if none matches "
                "the term.",
                q, schema_obj({{"value", schema_integer()}}));
            evidence.push_back(rid);
            if (!a.contains("value") || !a["value"].is_number_integer() ||
                a["value"].get<int>() != v) {
                ok = false;
                break;
            }
        }
        if (ok) paid.push_back(json{{"term", word}, {"evidence", evidence}});
    }
    json result = {{"selectors", std::move(accepted)}, {"properties", std::move(paid)}};
    save_json_atomic(target, result);
    return result;
}

/* ============================================================================
 * moc_purchase_utterances.py
 * ============================================================================ */

fs::path utterances_folder(const fs::path &store_dir, const TeacherClient &tc) {
    return store_dir / "purchase-role-evidence" / "purchase-utterances.v1" /
           contract_id_cpp(tc.teacher_configuration());
}

std::vector<json> utterances_prepare(const fs::path &store_dir, const TeacherClient &tc, int limit) {
    struct TypeSpec {
        std::string kind;
        std::string notion;
        std::vector<std::string> slots;
    };
    static const std::vector<TypeSpec> kTypes = {
        {"basket", "4 plates and 2 cups were bought. No other fact.", {"known_quantity", "unknown_quantity"}},
        {"total", "The bill for all the goods is $44. Use no item names or quantities.", {"total"}},
        {"unit", "A plate is priced at $5 for one unit. Use the item name exactly once. Do not mention cups.", {"known_unit_price"}},
        {"ask", "Ask for the price of one cup. Do not mention plates or any amounts. Use exactly one question mark.", {"goal"}},
        {"left", "The purchase includes 4 plates. Do not mention any other fact.", {"known_quantity"}},
        {"right", "The purchase includes 2 cups. Do not mention any other fact.", {"unknown_quantity"}},
        {"line", "4 plates were bought at $5 apiece. Say the item name only once and the fact that $5 is a unit price.", {"known_quantity", "known_unit_price"}},
        {"paid", "Two types of goods were bought together for $44: 4 plates and 2 cups. State only these facts, without changing the numbers. No other amount.", {"total", "known_quantity", "unknown_quantity"}},
    };
    static const std::vector<std::vector<std::string>> kLayouts = {
        {"basket", "unit", "total", "ask"},
        {"paid", "unit", "ask"},
        {"total", "basket", "unit", "ask"},
        {"line", "right", "total", "ask"},
        {"total", "left", "unit", "right", "ask"},
        {"right", "line", "total", "ask"},
    };
    static const std::vector<std::string> kRegisters = {
        "a customer speaking informally in the first person",
        "a short ordinary school arithmetic problem in the third person",
    };
    static const std::map<std::string, std::string> kSlotLit = {
        {"known_quantity", "4"},
        {"unknown_quantity", "2"},
        {"total", "$44"},
        {"known_unit_price", "$5"},
    };
    static const std::regex kNumRe(R"(\$?\d+(?:\.\d+)?)");

    fs::path root = utterances_folder(store_dir, tc);
    ensure_dir(root);
    FileLock lk(root / "compose.lock");
    std::map<std::string, std::vector<std::pair<std::string, std::string>>> pools;
    json schema6 = schema_obj({{"a", schema_string()}, {"b", schema_string()}, {"c", schema_string()},
                               {"d", schema_string()}, {"e", schema_string()}, {"f", schema_string()}});
    for (const auto &ts : kTypes) {
        std::vector<std::pair<std::string, std::string>> options;
        std::set<std::pair<std::string, std::string>> seen_opt;
        std::string mode = (ts.kind == "ask") ? "questions" : "statements";
        std::string sys =
            "Write six short natural English " + mode +
            " that each independently express exactly the same supplied fact. Vary grammar, order "
            "and vocabulary. Each must be one complete sentence that could appear verbatim in a "
            "shopping problem, with sentence punctuation. Respond with the six sentences only, "
            "each in its own required field.";
        std::set<std::string> expected_nums;
        for (const auto &r : ts.slots) {
            if (r != "goal") expected_nums.insert(kSlotLit.at(r));
        }
        for (size_t v = 0; v < kRegisters.size(); ++v) {
            std::string prompt = "Voice: " + kRegisters[v] + ". Fact: " + ts.notion +
                                 " Keep digits and dollar signs whenever a numeral is supplied.";
            auto [pid, raw] = tc.guard_call(
                root, ts.kind + "-phrases-" + std::to_string(v), sys, prompt, schema6);
            std::vector<std::pair<std::string, std::string>> out;
            std::set<std::string> seen_s;
            for (const char *id_k : {"a", "b", "c", "d", "e", "f"}) {
                if (!raw.contains(id_k) || !raw[id_k].is_string()) continue;
                std::string s = trim_ws(strip_chars(trim_ws(raw[id_k].get<std::string>()), "\""));
                int cp_len = utf8_cp_len(s);
                if (cp_len < 8 || cp_len > 145 || seen_s.count(s)) continue;
                if (mode == "questions" && (std::count(s.begin(), s.end(), '?') != 1 || s.back() != '?'))
                    continue;
                if (mode == "statements" && (s.find('?') != std::string::npos || s.back() != '.'))
                    continue;
                int punct_ends = 0;
                for (size_t i = 0; i < s.size(); ++i) {
                    if ((s[i] == '.' || s[i] == '!' || s[i] == '?') &&
                        (i + 1 == s.size() || std::isspace(static_cast<unsigned char>(s[i + 1])))) {
                        ++punct_ends;
                    }
                }
                if (punct_ends != 1) continue;
                std::set<std::string> found_nums;
                for (std::sregex_iterator it(s.begin(), s.end(), kNumRe), end; it != end; ++it) {
                    found_nums.insert((*it)[0].str());
                }
                if (found_nums != expected_nums) continue;
                seen_s.insert(s);
                out.emplace_back(s, pid);
            }
            std::sort(out.begin(), out.end());
            for (const auto &pr : out) {
                if (seen_opt.insert(pr).second) options.push_back(pr);
            }
        }
        pools[ts.kind] = std::move(options);
    }
    json inv = json::object();
    for (const auto &[k, v] : pools) {
        json arr = json::array();
        for (const auto &[s, pid] : v) arr.push_back(json::array({s, pid}));
        inv[k] = std::move(arr);
    }
    save_json_atomic(root / "inventory.json", inv);
    std::vector<json> accepted;
    for (int i = 0; i < limit; ++i) {
        char fname[32];
        std::snprintf(fname, sizeof(fname), "receipt-%02d.json", i);
        fs::path p = root / fname;
        json trial;
        std::error_code ec;
        if (fs::exists(p, ec)) {
            trial = read_json_file(p);
        } else {
            const auto &shape = kLayouts[static_cast<size_t>(i) % kLayouts.size()];
            bool any_empty = false;
            for (const auto &k : shape) {
                if (pools[k].empty()) {
                    any_empty = true;
                    break;
                }
            }
            if (any_empty) continue;
            std::vector<std::string> texts;
            std::vector<std::string> witnesses;
            std::set<std::string> wit_seen;
            for (const auto &k : shape) {
                const auto &rows = pools[k];
                std::string seed = std::to_string(i) + "/" + k;
                uint64_t h = std::stoull(sha256_hex(seed).substr(0, 12), nullptr, 16);
                const auto &pick = rows[h % rows.size()];
                texts.push_back(pick.first);
                if (wit_seen.insert(pick.second).second) witnesses.push_back(pick.second);
            }
            std::string text = join_vec(texts, " ");
            auto row_opt = curriculum_ground(witnesses[0], "plate", "cup", text, 100 + i, tc, false);
            bool passed = false;
            if (row_opt.has_value()) {
                (*row_opt)["source_kind"] =
                    "Composition of native-authored complete purchase assertions";
                (*row_opt)["phrase_ids"] = witnesses;
                (*row_opt)["evidence"] = witnesses;
                passed = curriculum_verify(root, *row_opt, tc);
            }
            trial = {
                {"decision", passed ? "qualified" : "withheld"},
                {"lesson", row_opt.has_value() ? *row_opt : json(nullptr)},
                {"text", text},
            };
            save_json_atomic(p, trial);
        }
        if (trial.value("decision", "") == "qualified") accepted.push_back(trial.at("lesson"));
    }
    return accepted;
}

/* ============================================================================
 * moc_purchase_variation.py
 * ============================================================================ */

namespace {

const std::vector<std::string> &var_subjects() {
    static const std::vector<std::string> v = {
        "A named person is the grammatical subject.",
        "The two types of goods are the grammatical subject. No buyer name.",
        "The purchase document is the grammatical subject.",
        "A business is the grammatical subject. Give it a short name.",
        "The speaker reports their own shopping.",
        "Start with the total money and then describe what it paid for.",
    };
    return v;
}

const std::vector<std::string> &var_goals() {
    static const std::vector<std::string> v = {
        "Finish with a direct question.",
        "Finish with a short instruction in the imperative, ending in a period.",
        "Use a conversational question in the last sentence.",
    };
    return v;
}

const std::vector<std::pair<std::string, std::string>> &var_goods() {
    static const std::vector<std::pair<std::string, std::string>> v = {
        {"book", "hat"}, {"mug", "pen"}, {"button", "plate"}, {"trivet", "saucer"}};
    return v;
}

json variation_repair(const fs::path &folder, int index, const json &draft, const TeacherClient &tc) {
    fs::path out = folder / "repair-qualification.json";
    std::error_code ec;
    if (fs::exists(out, ec)) return read_json_file(out);
    const auto &[known, other] = var_goods()[static_cast<size_t>(index) % var_goods().size()];
    std::string instruction =
        "Repair this incomplete arithmetic question for a human reader. "
        "Return only the complete revised word problem, with no answer or commentary. "
        "The figures and ownership must be understandable from reading your prose alone.";
    std::string request =
        "The previous draft was: " + draft.value("text", "") + "\n" +
        "Facts: total $44; 4 " + known + "s, 2 " + other + "s; $5 per " + known +
        "; wanted price of one " + other + ". " +
        "Mention the known price in a complete sentence that names its item. "
        "Use short sentences, digit quantities and dollar signs. " +
        var_subjects()[static_cast<size_t>(index) % var_subjects().size()] + " " +
        var_goals()[static_cast<size_t>(index) / var_subjects().size()];
    fs::path raw = folder / "repair-writer.json";
    json answer;
    if (fs::exists(raw, ec)) {
        json receipt = read_json_file(raw);
        if (receipt.value("system", "") != instruction || receipt.value("user", "") != request)
            throw std::invalid_argument("Repair evidence belongs to a different request");
        answer = receipt.at("native");
    } else {
        if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
        answer = tc.request_teacher(
            json::array({{{"role", "system"}, {"content", instruction}},
                         {{"role", "user"}, {"content", request}}}),
            1200, std::nullopt, "text", folder.string(), "repair-writer");
        save_json_atomic(raw, json{{"system", instruction}, {"user", request}, {"native", answer}});
    }
    std::string text = strip_chars(collapse_ws(answer.value("answer", "")), "\" ");
    std::optional<json> row;
    if (answer.value("finish_reason", "") == "eos" &&
        answer.value("teacher_identity", json()) == tc.teacher_configuration()) {
        row = curriculum_ground(answer.value("id", ""), known, other, text, index, tc, true);
    }
    if (row.has_value()) (*row)["source_kind"] = "Native repair of an incomplete predicate proposal";
    fs::path dest = folder / "repaired";
    ensure_dir(dest);
    bool valid = row.has_value() && curriculum_verify(dest, *row, tc);
    json result = {
        {"decision", valid ? "qualified" : "withheld"},
        {"lesson", row.has_value() ? *row : json(nullptr)},
        {"text", text},
    };
    save_json_atomic(out, result);
    return result;
}

} // namespace

std::vector<json> variation_vary(const fs::path &store_dir, const TeacherClient &tc) {
    fs::path root = store_dir / "purchase-role-evidence" / "purchase-predicate-variation.v1" /
                    contract_id_cpp(tc.teacher_configuration());
    ensure_dir(root);
    std::vector<json> accepted;
    const size_t total = var_subjects().size() * var_goals().size();
    for (size_t index = 0; index < total; ++index) {
        fs::path folder = root / std::to_string(index);
        ensure_dir(folder);
        FileLock lk(folder / "variant.lock");
        fs::path res_path = folder / "qualification.json";
        json decision;
        std::error_code ec;
        if (fs::exists(res_path, ec)) {
            decision = read_json_file(res_path);
        } else {
            const auto &[known, other] = var_goods()[index % var_goods().size()];
            std::string prompt =
                "Write an everyday purchase problem for a person to solve. Use the actual item "
                "names and digits: the entire purchase of 4 " + known + "s and 2 " + other +
                "s cost $44. The unit price of a " + known +
                " was $5. The customer needs the unit price of a " + other +
                ". No other goods, costs or tasks. " +
                var_subjects()[index % var_subjects().size()] + " " +
                var_goals()[index / var_subjects().size()];
            std::string instruction =
                "Write the actual three short sentences as they would appear on the page. "
                "The first states the entire transaction, the second tells the known unit price, "
                "the last requests the other unit price. Mention the second product by name in "
                "the request. Choose your own English vocabulary. Do not write about writing a "
                "problem or describe a style. Use each numeric figure once, dollar signs on "
                "money, and no calculations.";
            auto [rid, fields] = tc.guard_call(
                folder, "author", instruction, prompt,
                schema_obj({{"purchase", schema_string()},
                            {"price", schema_string()},
                            {"goal", schema_string()}}));
            std::string text = trim_ws(fields.value("purchase", "")) + " " +
                               trim_ws(fields.value("price", "")) + " " +
                               trim_ws(fields.value("goal", ""));
            auto row = curriculum_ground(rid, known, other, text, static_cast<int>(index), tc, true);
            if (row.has_value()) (*row)["source_kind"] = "Native subject and question construction";
            bool verified = row.has_value() && curriculum_verify(folder, *row, tc);
            decision = {
                {"decision", verified ? "qualified" : "withheld"},
                {"lesson", row.has_value() ? *row : json(nullptr)},
                {"text", text},
            };
            save_json_atomic(res_path, decision);
        }
        if (decision.value("decision", "") == "withheld" && decision.value("lesson", json()).is_null()) {
            decision = variation_repair(folder, static_cast<int>(index), decision, tc);
        }
        if (decision.value("decision", "") == "qualified") {
            accepted.push_back(decision.at("lesson"));
        }
    }
    return accepted;
}

} // namespace anpm::purchase_detail

/* ============================================================================
 * C ABI Exports (Error, Memory, Fact Chart, Units, Types)
 * ============================================================================ */

using namespace anpm::purchase_detail;

extern "C" {

const char *anpm_purchase_last_error(void) { return last_error(); }
void anpm_purchase_free(void *ptr) { std::free(ptr); }

int anpm_purchase_fact_chart(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        std::string_view sv(prompt);
        std::string trimmed = trim_ws(sv);
        if (!trimmed.empty() && trimmed.front() == '{') {
            json req = json::parse(trimmed);
            if (req.is_object() && (req.contains("model") || req.contains("store_path"))) {
                json model;
                if (req.contains("model")) {
                    model = req["model"];
                } else {
                    fs::path sd = expand_and_resolve(req.at("store_path").get<std::string>());
                    StoreGuard sg(sd);
                    auto active = purchase_roles_latest(sg.handle);
                    if (!active.has_value()) return 0;
                    model = purchase_roles_decode(active->second)->model();
                }
                FactChart chart(model);
                json out = {
                    {"fragments", fc_fragments(model)},
                    {"price_conditions", chart.price_conditions()},
                };
                if (req.contains("prompt") && req["prompt"].is_string()) {
                    std::string p = req["prompt"].get<std::string>();
                    PurchaseReader rdr(model);
                    auto ts = rdr.tokenize(p);
                    auto secs = pr_chunks(ts);
                    json parsed_secs = json::array();
                    bool all_hit = !secs.empty();
                    for (const auto &[sent, flag] : secs) {
                        auto parses = chart.parse(sent, flag, p);
                        if (parses.empty()) all_hit = false;
                        json arr = json::array();
                        for (const auto &sp : parses) {
                            arr.push_back(json{{"fields", sp.fields}, {"proofs", sp.proofs}});
                        }
                        parsed_secs.push_back(std::move(arr));
                    }
                    out["sections"] = std::move(parsed_secs);
                    out["all_matched"] = all_hit;
                    *json_out = dup_string(out.dump());
                    return all_hit ? 1 : 0;
                }
                *json_out = dup_string(out.dump());
                return 1;
            }
        }
        // Plain prompt fact-chart lexical analysis
        auto ts = pr_tokens(sv);
        auto secs = pr_chunks(ts);
        auto meas = units_measures(ts, sv);
        json chunks_json = json::array();
        for (const auto &[sent, is_q] : secs) {
            auto raw_w = pr_normalized(sent);
            std::vector<std::string> norm_w;
            for (const auto &w : raw_w) norm_w.push_back(fc_normalize(w));
            chunks_json.push_back(json{
                {"tokens", raw_w},
                {"normalized", norm_w},
                {"is_question", is_q},
                {"skeleton", GoalMatcher::skeleton(norm_w)},
            });
        }
        json meas_json = json::array();
        for (const auto &[k, sp] : meas) meas_json.push_back(json{{"kind", k}, {"span", sp}});
        json out = {{"chunks", std::move(chunks_json)}, {"measures", std::move(meas_json)}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_units_eval(const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        std::string action = req.at("action").get<std::string>();
        json out;
        if (action == "denominations") {
            out = units_denominations(req.at("row"));
        } else if (action == "intervene_amount") {
            out = units_intervene_amount(req.at("port"), req.at("dollars").get<int64_t>());
        } else if (action == "measures") {
            std::string prompt = req.at("prompt").get<std::string>();
            std::map<std::string, int> denoms;
            if (req.contains("denominations") && req["denominations"].is_object()) {
                for (auto it = req["denominations"].begin(); it != req["denominations"].end(); ++it)
                    denoms[it.key()] = it.value().get<int>();
            }
            auto ts = units_normalize_money(pr_tokens(prompt), prompt, denoms);
            auto ms = units_measures(ts, prompt);
            out = json::array();
            for (const auto &[k, sp] : ms) out.push_back(json::array({k, sp}));
        } else if (action == "signed_reference") {
            auto r = units_signed_reference(req.at("row"), req.at("kind").get<std::string>(),
                                            req.at("left").get<std::string>(),
                                            req.at("right").get<std::string>());
            out = r.has_value() ? *r : json(nullptr);
        } else if (action == "matches") {
            std::optional<std::string> cont;
            if (req.contains("container") && req["container"].is_string())
                cont = req["container"].get<std::string>();
            out = units_matches(req.at("left").get<std::string>(),
                                req.at("right").get<std::string>(), cont, req.at("model"));
        } else {
            throw std::invalid_argument("Unknown units action: " + action);
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_purchase_types_learn(const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        std::string action = req.value("action", "learn");
        json out;
        if (action == "learn") {
            std::unordered_map<std::string, int> words;
            for (auto it = req.at("words").begin(); it != req.at("words").end(); ++it)
                words[it.key()] = it.value().get<int>();
            std::unordered_map<int, std::tuple<int, std::string, std::vector<int>>> nodes;
            for (auto it = req.at("nodes").begin(); it != req.at("nodes").end(); ++it) {
                int id = std::stoi(it.key());
                const auto &arr = it.value();
                nodes[id] = {arr[0].get<int>(), arr[1].get<std::string>(),
                             arr[2].get<std::vector<int>>()};
            }
            out = types_learn(words, nodes, req.at("anchors").get<std::vector<std::string>>());
        } else if (action == "recognize") {
            BuyerTypes bt(req.at("model"));
            std::string text = req.at("text").get<std::string>();
            auto atoms = pr_tokens(text);
            auto following = req.at("following").get<std::vector<std::string>>();
            auto res = bt.recognize(atoms, following, text);
            out = res.has_value() ? *res : json(nullptr);
        } else {
            throw std::invalid_argument("Unknown types action: " + action);
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
