#include "science_internal.hpp"

#include <openssl/sha.h>
#include <zlib.h>

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <limits>
#include <numeric>
#include <regex>
#include <sstream>

namespace anpm::science_detail {

namespace {

thread_local std::string g_last_error;
thread_local TeacherHookState g_teacher_hook;

} // namespace

/* ============================================================================
 * Error handling, allocation & teacher hook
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

int emit_json(const json &j, char **out) {
    if (out) *out = dup_string(j.dump());
    return 1;
}

int emit_string(std::string_view sv, char **out) {
    if (out) *out = dup_string(sv);
    return 1;
}

TeacherHookState &teacher_hook() { return g_teacher_hook; }

/* ============================================================================
 * String / UTF-8 / English count-noun utilities
 * ============================================================================ */

bool is_ascii_alpha_ch(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}
bool is_ascii_digit_ch(char c) { return c >= '0' && c <= '9'; }
bool is_ascii_alnum_ch(char c) { return is_ascii_alpha_ch(c) || is_ascii_digit_ch(c); }
bool is_ascii_space_ch(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v';
}
bool is_ascii_word_ch(char c) { return is_ascii_alnum_ch(c) || c == '_'; }

std::string ascii_lower(std::string_view s) {
    std::string out(s);
    for (char &c : out) {
        if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
    }
    return out;
}

std::string ascii_upper(std::string_view s) {
    std::string out(s);
    for (char &c : out) {
        if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
    }
    return out;
}

std::string ltrim_ws(std::string_view s) {
    size_t i = 0;
    while (i < s.size() && is_ascii_space_ch(s[i])) ++i;
    return std::string(s.substr(i));
}

std::string rtrim_ws(std::string_view s) {
    size_t n = s.size();
    while (n > 0 && is_ascii_space_ch(s[n - 1])) --n;
    return std::string(s.substr(0, n));
}

std::string trim_ws(std::string_view s) {
    size_t i = 0;
    while (i < s.size() && is_ascii_space_ch(s[i])) ++i;
    size_t n = s.size();
    while (n > i && is_ascii_space_ch(s[n - 1])) --n;
    return std::string(s.substr(i, n - i));
}

std::string collapse_ws(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    bool in_ws = true;
    for (char c : s) {
        if (is_ascii_space_ch(c)) {
            if (!in_ws) {
                out.push_back(' ');
                in_ws = true;
            }
        } else {
            out.push_back(c);
            in_ws = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

std::string lstrip_chars(std::string_view s, std::string_view chars) {
    size_t i = 0;
    while (i < s.size() && chars.find(s[i]) != std::string_view::npos) ++i;
    return std::string(s.substr(i));
}

std::string rstrip_chars(std::string_view s, std::string_view chars) {
    size_t n = s.size();
    while (n > 0 && chars.find(s[n - 1]) != std::string_view::npos) --n;
    return std::string(s.substr(0, n));
}

std::string strip_chars(std::string_view s, std::string_view chars) {
    size_t i = 0;
    while (i < s.size() && chars.find(s[i]) != std::string_view::npos) ++i;
    size_t n = s.size();
    while (n > i && chars.find(s[n - 1]) != std::string_view::npos) --n;
    return std::string(s.substr(i, n - i));
}

std::string capitalize_first(std::string_view s) {
    std::string out(s);
    if (!out.empty() && out[0] >= 'a' && out[0] <= 'z') {
        out[0] = static_cast<char>(out[0] - 'a' + 'A');
    }
    return out;
}

std::vector<std::string> split_ws(std::string_view s) {
    std::vector<std::string> out;
    size_t i = 0;
    while (i < s.size()) {
        while (i < s.size() && is_ascii_space_ch(s[i])) ++i;
        size_t j = i;
        while (j < s.size() && !is_ascii_space_ch(s[j])) ++j;
        if (j > i) out.emplace_back(s.substr(i, j - i));
        i = j;
    }
    return out;
}

std::string join_vec(const std::vector<std::string> &v, std::string_view sep) {
    std::string out;
    for (size_t i = 0; i < v.size(); ++i) {
        if (i > 0) out.append(sep);
        out.append(v[i]);
    }
    return out;
}

std::string replace_all(std::string_view s, std::string_view from, std::string_view to) {
    if (from.empty()) return std::string(s);
    std::string out;
    size_t pos = 0;
    while (true) {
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

bool starts_with_icase(std::string_view s, std::string_view prefix) {
    if (s.size() < prefix.size()) return false;
    for (size_t i = 0; i < prefix.size(); ++i) {
        if (std::tolower(static_cast<unsigned char>(s[i])) !=
            std::tolower(static_cast<unsigned char>(prefix[i])))
            return false;
    }
    return true;
}

bool ends_with_icase(std::string_view s, std::string_view suffix) {
    if (s.size() < suffix.size()) return false;
    size_t off = s.size() - suffix.size();
    for (size_t i = 0; i < suffix.size(); ++i) {
        if (std::tolower(static_cast<unsigned char>(s[off + i])) !=
            std::tolower(static_cast<unsigned char>(suffix[i])))
            return false;
    }
    return true;
}

bool equals_icase(std::string_view a, std::string_view b) {
    return a.size() == b.size() && starts_with_icase(a, b);
}

bool is_all_ascii_lower(std::string_view s) {
    if (s.empty()) return false;
    bool has_alpha = false;
    for (char c : s) {
        if (c >= 'A' && c <= 'Z') return false;
        if (c >= 'a' && c <= 'z') has_alpha = true;
    }
    return has_alpha;
}

bool is_all_ascii_upper(std::string_view s) {
    if (s.empty()) return false;
    bool has_alpha = false;
    for (char c : s) {
        if (c >= 'a' && c <= 'z') return false;
        if (c >= 'A' && c <= 'Z') has_alpha = true;
    }
    return has_alpha;
}

bool is_all_ascii_alpha(std::string_view s) {
    if (s.empty()) return false;
    for (char c : s) {
        if (!is_ascii_alpha_ch(c)) return false;
    }
    return true;
}

bool is_all_ascii_digits(std::string_view s) {
    if (s.empty()) return false;
    for (char c : s) {
        if (!is_ascii_digit_ch(c)) return false;
    }
    return true;
}

std::vector<size_t> utf8_cp_offsets(std::string_view s) {
    std::vector<size_t> offsets;
    size_t i = 0;
    while (i < s.size()) {
        offsets.push_back(i);
        unsigned char c = static_cast<unsigned char>(s[i]);
        size_t adv = 1;
        if ((c & 0x80) == 0) adv = 1;
        else if ((c & 0xE0) == 0xC0) adv = 2;
        else if ((c & 0xF0) == 0xE0) adv = 3;
        else if ((c & 0xF8) == 0xF0) adv = 4;
        i = std::min(s.size(), i + adv);
    }
    offsets.push_back(s.size());
    return offsets;
}

int utf8_cp_len(std::string_view s) {
    return static_cast<int>(utf8_cp_offsets(s).size()) - 1;
}

int byte_to_cp(const std::vector<size_t> &offsets, size_t byte_pos) {
    auto it = std::lower_bound(offsets.begin(), offsets.end(), byte_pos);
    return static_cast<int>(it - offsets.begin());
}

std::string cp_slice(std::string_view s, const std::vector<size_t> &offsets,
                     int cp_start, int cp_end) {
    int n = static_cast<int>(offsets.size()) - 1;
    cp_start = std::clamp(cp_start, 0, n);
    cp_end = std::clamp(cp_end, cp_start, n);
    return std::string(s.substr(offsets[cp_start], offsets[cp_end] - offsets[cp_start]));
}

std::string normalize_smart_quotes(std::string_view s) {
    return replace_all(s, "\xe2\x80\x99", "'");
}

std::string normalize_unicode_minus(std::string_view s) {
    return replace_all(s, "\xe2\x88\x92", "-");
}

std::pair<std::string, std::string> unit_forms(std::string_view word_sv) {
    std::string word(word_sv);
    static const std::unordered_set<std::string> kInvariant = {
        "fish", "sheep", "deer", "species", "series", "aircraft", "means", "news",
        "kg", "g", "mg", "km", "m", "cm", "mm", "l", "ml", "hz", "khz", "mhz"
    };
    static const std::vector<std::pair<std::string, std::string>> kIrregular = {
        {"people", "person"}, {"children", "child"}, {"teeth", "tooth"},
        {"feet", "foot"}, {"mice", "mouse"}, {"geese", "goose"},
        {"men", "man"}, {"women", "woman"}
    };
    static const std::unordered_set<std::string> kIeNouns = {
        "cookies", "pies", "ties", "brownies", "movies"
    };
    if (word.empty() || kInvariant.count(word)) return {word, word};
    for (const auto &[plural, singular] : kIrregular) {
        if (word == plural || word == singular) return {singular, plural};
    }
    auto ends = [&](std::string_view suf) {
        return word.size() >= suf.size() &&
               word.compare(word.size() - suf.size(), suf.size(), suf) == 0;
    };
    if (ends("ies") && word.size() > 3) {
        std::string singular = kIeNouns.count(word)
            ? word.substr(0, word.size() - 1)
            : word.substr(0, word.size() - 3) + "y";
        return {singular, word};
    }
    if (ends("ches") || ends("shes") || ends("sses") || ends("xes") || ends("zzes") ||
        word == "buses" || word == "statuses") {
        return {word.substr(0, word.size() - 2), word};
    }
    if (ends("s") && !ends("ss") && !ends("us") && !ends("is")) {
        return {word.substr(0, word.size() - 1), word};
    }
    if (word.size() > 1 && word.back() == 'y') {
        char prev = word[word.size() - 2];
        if (prev != 'a' && prev != 'e' && prev != 'i' && prev != 'o' && prev != 'u') {
            return {word, word.substr(0, word.size() - 1) + "ies"};
        }
    }
    if (ends("ch") || ends("sh") || ends("s") || ends("x") || ends("z")) {
        return {word, word + "es"};
    }
    return {word, word + "s"};
}

bool contains_word_icase(std::string_view text, std::string_view word) {
    if (word.empty()) return false;
    std::string lt = ascii_lower(text);
    std::string lw = ascii_lower(word);
    size_t pos = 0;
    while ((pos = lt.find(lw, pos)) != std::string::npos) {
        bool left_ok = (pos == 0) || !is_ascii_word_ch(lt[pos - 1]);
        bool right_ok = (pos + lw.size() == lt.size()) || !is_ascii_word_ch(lt[pos + lw.size()]);
        if (left_ok && right_ok) return true;
        ++pos;
    }
    return false;
}

bool contains_phrase_icase(std::string_view text, std::string_view phrase) {
    return contains_word_icase(text, phrase);
}

/* ============================================================================
 * Exact Rational Arithmetic (__int128)
 * ============================================================================ */

namespace {

__int128 i128_abs(__int128 v) { return v < 0 ? -v : v; }

__int128 i128_gcd(__int128 a, __int128 b) {
    a = i128_abs(a);
    b = i128_abs(b);
    while (b != 0) {
        __int128 t = a % b;
        a = b;
        b = t;
    }
    return a == 0 ? 1 : a;
}

__int128 checked_mul(__int128 a, __int128 b) {
    __int128 res = 0;
    if (__builtin_mul_overflow(a, b, &res)) {
        throw std::overflow_error("Rational multiplication overflow");
    }
    return res;
}

__int128 checked_add(__int128 a, __int128 b) {
    __int128 res = 0;
    if (__builtin_add_overflow(a, b, &res)) {
        throw std::overflow_error("Rational addition overflow");
    }
    return res;
}

__int128 parse_i128_digits(std::string_view s) {
    if (s.empty()) throw std::invalid_argument("Empty integer");
    __int128 v = 0;
    for (char c : s) {
        if (!is_ascii_digit_ch(c)) throw std::invalid_argument("Non-digit in integer");
        v = checked_add(checked_mul(v, 10), c - '0');
    }
    return v;
}

} // namespace

std::string i128_to_string(__int128 v) {
    if (v == 0) return "0";
    bool neg = v < 0;
    unsigned __int128 u = neg ? static_cast<unsigned __int128>(-(v + 1)) + 1 : static_cast<unsigned __int128>(v);
    std::string out;
    while (u > 0) {
        out.push_back(static_cast<char>('0' + (u % 10)));
        u /= 10;
    }
    if (neg) out.push_back('-');
    std::reverse(out.begin(), out.end());
    return out;
}

uint64_t mod_pow_u64(uint64_t base, uint64_t exp, uint64_t mod) {
    if (mod == 1) return 0;
    unsigned __int128 result = 1;
    unsigned __int128 b = base % mod;
    while (exp > 0) {
        if (exp & 1ULL) result = (result * b) % mod;
        b = (b * b) % mod;
        exp >>= 1;
    }
    return static_cast<uint64_t>(result);
}

Rat::Rat(__int128 n, __int128 d) : num(n), den(d) { normalize(); }

void Rat::normalize() {
    if (den == 0) throw std::invalid_argument("Zero denominator");
    if (den < 0) {
        num = -num;
        den = -den;
    }
    if (num == 0) {
        den = 1;
        return;
    }
    __int128 g = i128_gcd(num, den);
    num /= g;
    den /= g;
}

Rat Rat::parse(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (s.empty()) throw std::invalid_argument("Empty rational");
    bool neg = false;
    size_t idx = 0;
    if (s[idx] == '+' || s[idx] == '-') {
        neg = (s[idx] == '-');
        ++idx;
    }
    std::string body = s.substr(idx);
    if (body.empty()) throw std::invalid_argument("Invalid rational");
    auto slash = body.find('/');
    if (slash != std::string::npos) {
        std::string lhs = trim_ws(body.substr(0, slash));
        std::string rhs = trim_ws(body.substr(slash + 1));
        if (lhs.empty() || rhs.empty() || rhs.find('/') != std::string::npos) {
            throw std::invalid_argument("Invalid fraction");
        }
        bool rneg = false;
        if (!rhs.empty() && (rhs[0] == '+' || rhs[0] == '-')) {
            rneg = (rhs[0] == '-');
            rhs.erase(0, 1);
        }
        __int128 n = parse_i128_digits(lhs);
        __int128 d = parse_i128_digits(rhs);
        if (d == 0) throw std::invalid_argument("Division by zero");
        if (neg ^ rneg) n = -n;
        return Rat(n, d);
    }
    auto dot = body.find('.');
    if (dot != std::string::npos) {
        std::string int_part = body.substr(0, dot);
        std::string frac_part = body.substr(dot + 1);
        if (frac_part.find('.') != std::string::npos) {
            throw std::invalid_argument("Invalid decimal");
        }
        if (int_part.empty() && frac_part.empty()) {
            throw std::invalid_argument("Invalid decimal");
        }
        __int128 d = 1;
        for (size_t i = 0; i < frac_part.size(); ++i) d = checked_mul(d, 10);
        __int128 whole = int_part.empty() ? 0 : parse_i128_digits(int_part);
        __int128 frac = frac_part.empty() ? 0 : parse_i128_digits(frac_part);
        __int128 n = checked_add(checked_mul(whole, d), frac);
        if (neg) n = -n;
        return Rat(n, d);
    }
    __int128 n = parse_i128_digits(body);
    if (neg) n = -n;
    return Rat(n, 1);
}

Rat Rat::from_json(const json &v) {
    if (v.is_number_integer()) return Rat(v.get<int64_t>());
    if (v.is_number_unsigned()) return Rat(static_cast<__int128>(v.get<uint64_t>()), 1);
    if (v.is_string()) return Rat::parse(v.get<std::string>());
    if (v.is_number_float()) {
        std::ostringstream oss;
        oss.precision(17);
        oss << v.get<double>();
        return Rat::parse(oss.str());
    }
    throw std::invalid_argument("Expected numeric or string rational");
}

int64_t Rat::to_int64() const {
    if (den != 1) throw std::invalid_argument("Non-integer rational");
    if (num < std::numeric_limits<int64_t>::min() || num > std::numeric_limits<int64_t>::max()) {
        throw std::overflow_error("Rational out of int64 range");
    }
    return static_cast<int64_t>(num);
}

std::string Rat::to_string() const {
    if (den == 1) return i128_to_string(num);
    return i128_to_string(num) + "/" + i128_to_string(den);
}

std::string Rat::to_decimal_string(int prec) const {
    if (den == 1) return i128_to_string(num);
    bool neg = num < 0;
    unsigned __int128 n = neg ? static_cast<unsigned __int128>(-num) : static_cast<unsigned __int128>(num);
    unsigned __int128 d = static_cast<unsigned __int128>(den);
    unsigned __int128 int_part = n / d;
    unsigned __int128 rem = n % d;
    std::string int_str = i128_to_string(static_cast<__int128>(int_part));
    if (rem == 0) return (neg ? "-" : "") + int_str;
    std::string frac;
    int max_frac = std::max(prec, 80);
    for (int i = 0; i < max_frac && rem != 0; ++i) {
        // Compute (rem * 10) / d safely without overflowing uint128 when d is large
        // Here d <= 1024^4 * 10^6 < 1.1e18 so rem * 10 < 1.1e19 << 3.4e38
        rem *= 10;
        unsigned __int128 digit = rem / d;
        rem %= d;
        frac.push_back(static_cast<char>('0' + static_cast<int>(digit)));
    }
    while (!frac.empty() && frac.back() == '0') frac.pop_back();
    if (frac.empty()) return (neg ? "-" : "") + int_str;
    return (neg ? "-" : "") + int_str + "." + frac;
}

Rat Rat::operator+(const Rat &o) const {
    __int128 g = i128_gcd(den, o.den);
    __int128 d1 = den / g;
    __int128 d2 = o.den / g;
    __int128 n = checked_add(checked_mul(num, d2), checked_mul(o.num, d1));
    __int128 d = checked_mul(d1, o.den);
    return Rat(n, d);
}

Rat Rat::operator-(const Rat &o) const { return *this + (-o); }

Rat Rat::operator*(const Rat &o) const {
    __int128 g1 = i128_gcd(num, o.den);
    __int128 g2 = i128_gcd(o.num, den);
    __int128 n = checked_mul(num / g1, o.num / g2);
    __int128 d = checked_mul(den / g2, o.den / g1);
    return Rat(n, d);
}

Rat Rat::operator/(const Rat &o) const {
    if (o.num == 0) throw std::invalid_argument("Division by zero");
    return *this * Rat(o.den, o.num);
}

bool Rat::operator<(const Rat &o) const {
    __int128 g = i128_gcd(den, o.den);
    return checked_mul(num, o.den / g) < checked_mul(o.num, den / g);
}

Rat eval_postfix_rat(const Bytes &code, const std::vector<Rat> &values) {
    std::vector<Rat> stk;
    for (uint8_t n : code) {
        if (n < values.size()) {
            stk.push_back(values[n]);
        } else if (n == 16 || n == 17) {
            stk.push_back(Rat(static_cast<int64_t>(n - 16)));
        } else if (n >= 32 && n < 36 && stk.size() >= 2) {
            Rat b = stk.back();
            stk.pop_back();
            Rat a = stk.back();
            stk.pop_back();
            if (n == 32) stk.push_back(a + b);
            else if (n == 33) stk.push_back(a - b);
            else if (n == 34) stk.push_back(a * b);
            else stk.push_back(a / b);
        } else {
            throw std::invalid_argument("Invalid or unbound packed operand");
        }
    }
    if (stk.size() != 1) throw std::invalid_argument("Invalid packed result");
    return stk[0];
}

/* ============================================================================
 * Hashing, Canonical JSON, Base85, Zlib, CRC32
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    SHA256(static_cast<const unsigned char *>(data), len, d.data());
    return d;
}

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(kHex[data[i] >> 4]);
        out.push_back(kHex[data[i] & 0x0F]);
    }
    return out;
}

bool from_hex(std::string_view hex, Bytes &out) {
    if (hex.size() % 2 != 0) return false;
    out.clear();
    out.reserve(hex.size() / 2);
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
        if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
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

std::string sha256_hex(std::string_view sv) {
    auto d = sha256_bytes(sv.data(), sv.size());
    return to_hex(d.data(), d.size());
}

std::string sha256_hex_bytes(const Bytes &b) {
    auto d = sha256_bytes(b.data(), b.size());
    return to_hex(d.data(), d.size());
}

uint32_t crc32_calc(const uint8_t *data, size_t len) {
    uLong c = ::crc32(0L, Z_NULL, 0);
    if (len > 0) c = ::crc32(c, data, static_cast<uInt>(len));
    return static_cast<uint32_t>(c);
}

std::string canonical_json(const json &j) {
    std::string raw = j.dump();
    char *out = nullptr;
    if (anpm_canonical_json(raw.c_str(), &out) != 1 || !out) {
        throw std::runtime_error("anpm_canonical_json failed");
    }
    std::string res(out);
    anpm_store_free(out);
    return res;
}

namespace {

void py_escape_ascii(std::string_view s, std::string &out) {
    out.push_back('"');
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c == '"') { out.append("\\\""); ++i; }
        else if (c == '\\') { out.append("\\\\"); ++i; }
        else if (c == '\b') { out.append("\\b"); ++i; }
        else if (c == '\f') { out.append("\\f"); ++i; }
        else if (c == '\n') { out.append("\\n"); ++i; }
        else if (c == '\r') { out.append("\\r"); ++i; }
        else if (c == '\t') { out.append("\\t"); ++i; }
        else if (c < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof(buf), "\\u%04x", c);
            out.append(buf);
            ++i;
        } else if (c < 0x80) {
            out.push_back(static_cast<char>(c));
            ++i;
        } else {
            uint32_t cp = 0;
            size_t len = 1;
            if ((c & 0xE0) == 0xC0 && i + 1 < s.size()) {
                cp = ((c & 0x1F) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3F);
                len = 2;
            } else if ((c & 0xF0) == 0xE0 && i + 2 < s.size()) {
                cp = ((c & 0x0F) << 12) |
                     ((static_cast<unsigned char>(s[i + 1]) & 0x3F) << 6) |
                     (static_cast<unsigned char>(s[i + 2]) & 0x3F);
                len = 3;
            } else if ((c & 0xF8) == 0xF0 && i + 3 < s.size()) {
                cp = ((c & 0x07) << 18) |
                     ((static_cast<unsigned char>(s[i + 1]) & 0x3F) << 12) |
                     ((static_cast<unsigned char>(s[i + 2]) & 0x3F) << 6) |
                     (static_cast<unsigned char>(s[i + 3]) & 0x3F);
                len = 4;
            }
            if (cp <= 0xFFFF) {
                char buf[8];
                std::snprintf(buf, sizeof(buf), "\\u%04x", cp);
                out.append(buf);
            } else {
                cp -= 0x10000;
                uint32_t hi = 0xD800 + (cp >> 10);
                uint32_t lo = 0xDC00 + (cp & 0x3FF);
                char buf[16];
                std::snprintf(buf, sizeof(buf), "\\u%04x\\u%04x", hi, lo);
                out.append(buf);
            }
            i += len;
        }
    }
    out.push_back('"');
}

void py_dump_sorted_impl(const json &j, std::string &out) {
    if (j.is_null()) {
        out.append("null");
    } else if (j.is_boolean()) {
        out.append(j.get<bool>() ? "true" : "false");
    } else if (j.is_number_integer() || j.is_number_unsigned() || j.is_number_float()) {
        out.append(j.dump());
    } else if (j.is_string()) {
        py_escape_ascii(j.get<std::string>(), out);
    } else if (j.is_array()) {
        out.push_back('[');
        for (size_t i = 0; i < j.size(); ++i) {
            if (i > 0) out.append(", ");
            py_dump_sorted_impl(j[i], out);
        }
        out.push_back(']');
    } else if (j.is_object()) {
        out.push_back('{');
        bool first = true;
        for (auto it = j.begin(); it != j.end(); ++it) {
            if (!first) out.append(", ");
            first = false;
            py_escape_ascii(it.key(), out);
            out.append(": ");
            py_dump_sorted_impl(it.value(), out);
        }
        out.push_back('}');
    }
}

} // namespace

std::string py_json_dumps_sorted(const json &j) {
    std::string out;
    py_dump_sorted_impl(j, out);
    return out;
}

std::string contract_id_cpp(const json &contract) {
    std::string raw = contract.dump();
    char hex[65] = {};
    if (anpm_contract_id(raw.c_str(), hex) != 1) {
        throw std::runtime_error("anpm_contract_id failed");
    }
    return std::string(hex, 64);
}

namespace {

constexpr char kB85Alphabet[] =
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";

const std::array<int8_t, 256> &b85_dec_table() {
    static const std::array<int8_t, 256> tbl = [] {
        std::array<int8_t, 256> t{};
        t.fill(-1);
        for (int i = 0; i < 85; ++i) {
            t[static_cast<unsigned char>(kB85Alphabet[i])] = static_cast<int8_t>(i);
        }
        return t;
    }();
    return tbl;
}

} // namespace

std::string b85_encode(const uint8_t *data, size_t len) {
    std::string out;
    out.reserve((len * 5 + 3) / 4);
    size_t i = 0;
    while (i < len) {
        size_t rem = len - i;
        size_t take = std::min<size_t>(4, rem);
        uint32_t val = 0;
        for (size_t k = 0; k < 4; ++k) {
            val = (val << 8) | (k < take ? data[i + k] : 0);
        }
        char chunk[5];
        for (int k = 4; k >= 0; --k) {
            chunk[k] = kB85Alphabet[val % 85];
            val /= 85;
        }
        size_t emit = (take == 4) ? 5 : (take + 1);
        out.append(chunk, emit);
        i += take;
    }
    return out;
}

Bytes b85_decode(std::string_view s) {
    const auto &tbl = b85_dec_table();
    if (s.size() % 5 == 1) throw std::invalid_argument("Invalid base85 length");
    Bytes out;
    out.reserve((s.size() / 5) * 4 + 4);
    size_t i = 0;
    while (i < s.size()) {
        size_t rem = s.size() - i;
        size_t take = std::min<size_t>(5, rem);
        uint64_t val = 0;
        for (size_t k = 0; k < 5; ++k) {
            int8_t d = (k < take) ? tbl[static_cast<unsigned char>(s[i + k])] : 84;
            if (d < 0) throw std::invalid_argument("Invalid base85 character");
            val = val * 85 + static_cast<uint64_t>(d);
        }
        if (val > 0xFFFFFFFFULL) throw std::invalid_argument("Base85 overflow");
        uint32_t u = static_cast<uint32_t>(val);
        size_t emit = (take == 5) ? 4 : (take - 1);
        uint8_t bytes[4] = {
            static_cast<uint8_t>((u >> 24) & 0xFF),
            static_cast<uint8_t>((u >> 16) & 0xFF),
            static_cast<uint8_t>((u >> 8) & 0xFF),
            static_cast<uint8_t>(u & 0xFF)
        };
        out.insert(out.end(), bytes, bytes + emit);
        i += take;
    }
    return out;
}

Bytes zlib_compress_9(const uint8_t *data, size_t len) {
    uLongf dest_len = compressBound(static_cast<uLong>(len));
    Bytes out(dest_len);
    int rc = compress2(out.data(), &dest_len, data, static_cast<uLong>(len), 9);
    if (rc != Z_OK) throw std::runtime_error("zlib compress2 failed");
    out.resize(dest_len);
    return out;
}

Bytes zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_len) {
    z_stream strm{};
    strm.next_in = const_cast<Bytef *>(reinterpret_cast<const Bytef *>(data));
    strm.avail_in = static_cast<uInt>(len);
    if (inflateInit(&strm) != Z_OK) throw std::runtime_error("zlib inflateInit failed");
    Bytes out;
    uint8_t buf[16384];
    int rc = Z_OK;
    while (rc == Z_OK) {
        strm.next_out = buf;
        strm.avail_out = sizeof(buf);
        rc = inflate(&strm, Z_NO_FLUSH);
        if (rc != Z_OK && rc != Z_STREAM_END) {
            inflateEnd(&strm);
            throw std::invalid_argument("Invalid compressed stream");
        }
        size_t got = sizeof(buf) - strm.avail_out;
        if (out.size() + got > max_len) {
            inflateEnd(&strm);
            throw std::invalid_argument("Decompressed payload exceeds limit");
        }
        out.insert(out.end(), buf, buf + got);
    }
    bool trailing = (strm.avail_in != 0);
    inflateEnd(&strm);
    if (rc != Z_STREAM_END || trailing) {
        throw std::invalid_argument("Truncated or trailing data in zlib stream");
    }
    return out;
}

/* ============================================================================
 * Apple Binary Plist (bplist00) & ARTR1 router bank reader
 * ============================================================================ */

namespace {

uint64_t read_be_uint(const uint8_t *p, size_t n) {
    uint64_t v = 0;
    for (size_t i = 0; i < n; ++i) v = (v << 8) | p[i];
    return v;
}

struct BplistParser {
    const uint8_t *data = nullptr;
    size_t len = 0;
    size_t offset_size = 0;
    size_t object_ref_size = 0;
    uint64_t num_objects = 0;
    uint64_t offset_table_offset = 0;
    std::vector<uint64_t> offsets;

    uint64_t read_sized_len(size_t &pos, uint8_t low) const {
        if (low != 0x0F) return low;
        if (pos >= len) throw std::invalid_argument("Truncated bplist length");
        uint8_t m = data[pos++];
        if ((m & 0xF0) != 0x10) throw std::invalid_argument("Invalid bplist length marker");
        size_t byte_count = 1ULL << (m & 0x0F);
        if (byte_count > 8 || pos + byte_count > len) {
            throw std::invalid_argument("Invalid bplist length width");
        }
        uint64_t val = read_be_uint(data + pos, byte_count);
        pos += byte_count;
        return val;
    }

    json read_object(uint64_t obj_idx, int depth) const {
        if (depth > 64) throw std::invalid_argument("bplist depth limit");
        if (obj_idx >= num_objects) throw std::invalid_argument("bplist object index out of range");
        size_t pos = static_cast<size_t>(offsets[obj_idx]);
        if (pos >= len) throw std::invalid_argument("bplist offset out of range");
        uint8_t marker = data[pos++];
        uint8_t hi = marker & 0xF0;
        uint8_t lo = marker & 0x0F;

        if (marker == 0x00) return nullptr;
        if (marker == 0x08) return false;
        if (marker == 0x09) return true;
        if (hi == 0x10) {
            size_t bc = 1ULL << lo;
            if (bc > 16 || pos + bc > len) throw std::invalid_argument("bplist int out of range");
            if (bc == 16) {
                uint64_t hi64 = read_be_uint(data + pos, 8);
                uint64_t lo64 = read_be_uint(data + pos + 8, 8);
                if (hi64 == 0xFFFFFFFFFFFFFFFFULL && (lo64 & (1ULL << 63))) {
                    return static_cast<int64_t>(lo64);
                }
                if (hi64 == 0) return lo64;
                throw std::invalid_argument("bplist 128-bit int out of range");
            }
            if (bc == 8) {
                return static_cast<int64_t>(read_be_uint(data + pos, 8));
            }
            return read_be_uint(data + pos, bc);
        }
        if (hi == 0x20) {
            size_t bc = 1ULL << lo;
            if ((bc != 4 && bc != 8) || pos + bc > len) throw std::invalid_argument("bplist real invalid");
            if (bc == 4) {
                uint32_t u = static_cast<uint32_t>(read_be_uint(data + pos, 4));
                float f = 0.0f;
                std::memcpy(&f, &u, 4);
                return static_cast<double>(f);
            }
            uint64_t u = read_be_uint(data + pos, 8);
            double d = 0.0;
            std::memcpy(&d, &u, 8);
            return d;
        }
        if (hi == 0x40) {
            uint64_t count = read_sized_len(pos, lo);
            if (pos + count > len) throw std::invalid_argument("bplist data out of range");
            return to_hex(data + pos, static_cast<size_t>(count));
        }
        if (hi == 0x50) {
            uint64_t count = read_sized_len(pos, lo);
            if (pos + count > len) throw std::invalid_argument("bplist ascii string out of range");
            return std::string(reinterpret_cast<const char *>(data + pos), static_cast<size_t>(count));
        }
        if (hi == 0x60) {
            uint64_t count = read_sized_len(pos, lo);
            if (count > (len - pos) / 2) throw std::invalid_argument("bplist utf16 string out of range");
            std::string utf8;
            for (uint64_t i = 0; i < count; ++i) {
                uint32_t u16 = static_cast<uint32_t>(read_be_uint(data + pos + 2 * i, 2));
                uint32_t cp = u16;
                if (u16 >= 0xD800 && u16 <= 0xDBFF && i + 1 < count) {
                    uint32_t u16_lo = static_cast<uint32_t>(read_be_uint(data + pos + 2 * (i + 1), 2));
                    if (u16_lo >= 0xDC00 && u16_lo <= 0xDFFF) {
                        cp = 0x10000 + (((u16 - 0xD800) << 10) | (u16_lo - 0xDC00));
                        ++i;
                    }
                }
                if (cp < 0x80) {
                    utf8.push_back(static_cast<char>(cp));
                } else if (cp < 0x800) {
                    utf8.push_back(static_cast<char>(0xC0 | (cp >> 6)));
                    utf8.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                } else if (cp < 0x10000) {
                    utf8.push_back(static_cast<char>(0xE0 | (cp >> 12)));
                    utf8.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
                    utf8.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                } else {
                    utf8.push_back(static_cast<char>(0xF0 | (cp >> 18)));
                    utf8.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
                    utf8.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
                    utf8.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                }
            }
            return utf8;
        }
        if (hi == 0xA0 || hi == 0xC0) {
            uint64_t count = read_sized_len(pos, lo);
            if (count > (len - pos) / object_ref_size) throw std::invalid_argument("bplist array out of range");
            json arr = json::array();
            for (uint64_t i = 0; i < count; ++i) {
                uint64_t ref = read_be_uint(data + pos + i * object_ref_size, object_ref_size);
                arr.push_back(read_object(ref, depth + 1));
            }
            return arr;
        }
        if (hi == 0xD0) {
            uint64_t count = read_sized_len(pos, lo);
            if (count > (len - pos) / (2 * object_ref_size)) throw std::invalid_argument("bplist dict out of range");
            json obj = json::object();
            size_t vals_pos = pos + static_cast<size_t>(count * object_ref_size);
            for (uint64_t i = 0; i < count; ++i) {
                uint64_t kref = read_be_uint(data + pos + i * object_ref_size, object_ref_size);
                uint64_t vref = read_be_uint(data + vals_pos + i * object_ref_size, object_ref_size);
                json k = read_object(kref, depth + 1);
                if (!k.is_string()) throw std::invalid_argument("bplist non-string dict key");
                obj[k.get<std::string>()] = read_object(vref, depth + 1);
            }
            return obj;
        }
        throw std::invalid_argument("Unsupported bplist object marker");
    }
};

} // namespace

json parse_bplist(const uint8_t *data, size_t len) {
    if (len < 40 || std::memcmp(data, "bplist00", 8) != 0) {
        throw std::invalid_argument("Invalid bplist00 header");
    }
    const uint8_t *tr = data + (len - 32);
    BplistParser p;
    p.data = data;
    p.len = len - 32;
    p.offset_size = tr[6];
    p.object_ref_size = tr[7];
    p.num_objects = read_be_uint(tr + 8, 8);
    uint64_t top_object = read_be_uint(tr + 16, 8);
    p.offset_table_offset = read_be_uint(tr + 24, 8);
    if (p.offset_size == 0 || p.offset_size > 8 ||
        p.object_ref_size == 0 || p.object_ref_size > 8 ||
        p.num_objects == 0 || p.num_objects > 1000000 ||
        p.offset_table_offset >= p.len ||
        p.offset_table_offset + p.num_objects * p.offset_size > p.len) {
        throw std::invalid_argument("Invalid bplist00 trailer");
    }
    p.offsets.resize(static_cast<size_t>(p.num_objects));
    for (uint64_t i = 0; i < p.num_objects; ++i) {
        p.offsets[i] = read_be_uint(
            data + p.offset_table_offset + i * p.offset_size, p.offset_size);
    }
    return p.read_object(top_object, 0);
}

json load_router_active_model(const fs::path &store_dir) {
    auto empty = []() {
        return json{{"schema", "anpm.router.rules.v1"}, {"generation", 0},
                    {"rules", json::array()}, {"conflicts", json::array()}};
    };
    const char *env_mode = std::getenv("ANPM_ROUTER_TEACHING");
    std::string mode = env_mode ? std::string(env_mode) : "auto";
    if (mode == "off") return empty();
    if (mode == "auto") {
        const char *cp_env = std::getenv("ANPM_CHECKPOINT_DIR");
        fs::path personal;
        if (cp_env && *cp_env) {
            personal = expand_and_resolve(cp_env);
        } else {
            const char *xdg = std::getenv("XDG_STATE_HOME");
            if (xdg && *xdg) {
                personal = expand_and_resolve(std::string(xdg) + "/anpm/pathways");
            } else {
                const char *home = std::getenv("HOME");
                personal = expand_and_resolve(std::string(home ? home : "") + "/.local/state/anpm/pathways");
            }
        }
        if (expand_and_resolve(store_dir.string()) != personal) return empty();
    }
    fs::path bank_path = expand_and_resolve(store_dir.string()) / "router-teaching-v1" / "model.bin";
    bool found = false;
    Bytes blob = read_file_bytes(bank_path, found);
    if (!found) return empty();
    constexpr size_t kMaxBank = 64 * 1024 * 1024;
    if (blob.size() < 38 || blob.size() > kMaxBank ||
        std::memcmp(blob.data(), "ARTR1", 5) != 0) {
        json e = empty();
        e["error"] = "Invalid router bank size or format";
        return e;
    }
    Digest expected = sha256_bytes(blob.data(), blob.size() - 32);
    if (std::memcmp(expected.data(), blob.data() + blob.size() - 32, 32) != 0) {
        json e = empty();
        e["error"] = "Router bank checksum mismatch";
        return e;
    }
    try {
        Bytes raw = zlib_decompress_exact(blob.data() + 5, blob.size() - 37, kMaxBank);
        json val = parse_bplist(raw.data(), raw.size());
        if (!val.is_object() || val.value("schema", "") != "anpm.router.rules.v1" ||
            !val.contains("rules") || !val["rules"].is_array() ||
            !val.contains("conflicts") || !val["conflicts"].is_array() ||
            !val.contains("generation") || !val["generation"].is_number_integer()) {
            json e = empty();
            e["error"] = "Incompatible learned-router generation";
            return e;
        }
        return val;
    } catch (const std::exception &ex) {
        json e = empty();
        e["error"] = std::string("Damaged router bank: ") + ex.what();
        return e;
    }
}

/* ============================================================================
 * Filesystem, Locking, StoreHandle, TeachingClaims & Teacher Transport
 * ============================================================================ */

fs::path expand_and_resolve(std::string_view raw) {
    std::string s(raw);
    if (!s.empty() && s[0] == '~' && (s.size() == 1 || s[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home) s = std::string(home) + s.substr(1);
    }
    fs::path p(s);
    std::error_code ec;
    fs::path can = fs::weakly_canonical(p, ec);
    return ec ? fs::absolute(p) : can;
}

fs::path repo_root_path() {
    if (const char *env = std::getenv("ANPM_REPO_ROOT"); env && *env) {
        return expand_and_resolve(env);
    }
    fs::path src_file(__FILE__);
    fs::path cand = src_file.parent_path().parent_path();
    if (fs::exists(cand / "benchmarks" / "moc-task-spans-v2.json")) return cand;
    fs::path cwd = fs::current_path();
    if (fs::exists(cwd / "benchmarks" / "moc-task-spans-v2.json")) return cwd;
    return fs::path("/home/david/projects/anpm");
}

void ensure_dir(const fs::path &dir) {
    std::error_code ec;
    fs::create_directories(dir, ec);
    if (ec) throw std::runtime_error("Cannot create directory " + dir.string() + ": " + ec.message());
}

void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY);
    if (fd >= 0) {
        (void)::fsync(fd);
        ::close(fd);
    }
}

void atomic_write_bytes(const fs::path &target, const uint8_t *data, size_t len) {
    ensure_dir(target.parent_path());
    std::string tmpl = (target.parent_path() / (".writing-" + target.filename().string() + "-XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) throw std::runtime_error("mkstemp failed: " + std::string(std::strerror(errno)));
    fs::path tmp_path(buf.data());
    try {
        size_t off = 0;
        while (off < len) {
            ssize_t w = ::write(fd, data + off, len - off);
            if (w < 0) {
                if (errno == EINTR) continue;
                throw std::runtime_error("write failed: " + std::string(std::strerror(errno)));
            }
            off += static_cast<size_t>(w);
        }
        if (::fsync(fd) != 0) {
            throw std::runtime_error("fsync failed: " + std::string(std::strerror(errno)));
        }
        ::close(fd);
        fd = -1;
        if (::rename(tmp_path.c_str(), target.c_str()) != 0) {
            throw std::runtime_error("rename failed: " + std::string(std::strerror(errno)));
        }
        fsync_dir(target.parent_path());
    } catch (...) {
        if (fd >= 0) ::close(fd);
        std::error_code ec;
        fs::remove(tmp_path, ec);
        throw;
    }
}

void publish_crc_bytes(const fs::path &target, const Bytes &payload) {
    Bytes out = payload;
    uint32_t crc = crc32_calc(payload.data(), payload.size());
    out.push_back(static_cast<uint8_t>(crc & 0xFF));
    out.push_back(static_cast<uint8_t>((crc >> 8) & 0xFF));
    out.push_back(static_cast<uint8_t>((crc >> 16) & 0xFF));
    out.push_back(static_cast<uint8_t>((crc >> 24) & 0xFF));
    atomic_write_bytes(target, out.data(), out.size());
}

void save_json_atomic(const fs::path &target, const json &obj) {
    std::string s = obj.dump(2) + "\n";
    atomic_write_bytes(target, reinterpret_cast<const uint8_t *>(s.data()), s.size());
}

Bytes read_file_bytes(const fs::path &p, bool &found) {
    std::ifstream ifs(p, std::ios::binary | std::ios::ate);
    if (!ifs) {
        found = false;
        return {};
    }
    found = true;
    auto sz = ifs.tellg();
    if (sz <= 0) return {};
    Bytes out(static_cast<size_t>(sz));
    ifs.seekg(0, std::ios::beg);
    if (!ifs.read(reinterpret_cast<char *>(out.data()), sz)) {
        throw std::runtime_error("Failed to read file " + p.string());
    }
    return out;
}

json read_json_file(const fs::path &p) {
    bool found = false;
    Bytes b = read_file_bytes(p, found);
    if (!found) throw std::runtime_error("File not found: " + p.string());
    return json::parse(b.begin(), b.end());
}

FileLock::FileLock(const fs::path &lock_path, bool blocking) {
    ensure_dir(lock_path.parent_path());
    fd = ::open(lock_path.c_str(), O_CREAT | O_WRONLY | O_APPEND, 0644);
    if (fd < 0) throw std::runtime_error("open lock failed: " + std::string(std::strerror(errno)));
    int op = LOCK_EX | (blocking ? 0 : LOCK_NB);
    while (::flock(fd, op) != 0) {
        if (errno == EINTR) continue;
        if (!blocking && errno == EWOULDBLOCK) {
            locked = false;
            return;
        }
        ::close(fd);
        fd = -1;
        throw std::runtime_error("flock failed: " + std::string(std::strerror(errno)));
    }
    locked = true;
}

FileLock::~FileLock() {
    if (fd >= 0) {
        if (locked) ::flock(fd, LOCK_UN);
        ::close(fd);
    }
}

StoreHandle::StoreHandle(const fs::path &directory) : dir(expand_and_resolve(directory.string())) {
    raw = anpm_store_open(dir.c_str(), 64ULL * 1024 * 1024, "always", 1, nullptr, nullptr);
    if (!raw) throw std::runtime_error("Failed to open ANPM store at " + dir.string());
}

StoreHandle::~StoreHandle() {
    if (raw) anpm_store_close(raw);
}

std::optional<json> StoreHandle::lookup(const json &contract) {
    char *out = nullptr;
    std::string c = contract.dump();
    int rc = anpm_store_lookup(raw, c.c_str(), &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error("anpm_store_lookup failed");
    }
    if (rc == 0 || !out) {
        if (out) anpm_store_free(out);
        return std::nullopt;
    }
    json parsed = json::parse(out);
    anpm_store_free(out);
    return parsed;
}

std::optional<json> StoreHandle::lookup_execution(const json &contract) {
    char *out = nullptr;
    std::string c = contract.dump();
    int rc = anpm_store_lookup_execution(raw, c.c_str(), &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error("anpm_store_lookup_execution failed");
    }
    if (rc == 0 || !out) {
        if (out) anpm_store_free(out);
        return std::nullopt;
    }
    json parsed = json::parse(out);
    anpm_store_free(out);
    return parsed;
}

std::optional<json> StoreHandle::lookup_execution_id(const std::string &hex_digest) {
    char *out = nullptr;
    int rc = anpm_store_lookup_execution_id(raw, hex_digest.c_str(), &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error("anpm_store_lookup_execution_id failed");
    }
    if (rc == 0 || !out) {
        if (out) anpm_store_free(out);
        return std::nullopt;
    }
    json parsed = json::parse(out);
    anpm_store_free(out);
    return parsed;
}

json StoreHandle::admit(const json &contract, const json &program, const json &evidence,
                        const std::optional<json> &graph) {
    char *out = nullptr;
    std::string c = contract.dump();
    std::string p = program.dump();
    std::string e = evidence.dump();
    std::string g = graph ? graph->dump() : "";
    int rc = anpm_store_admit(raw, c.c_str(), p.c_str(), e.c_str(),
                              graph ? g.c_str() : nullptr, &out);
    if (rc != 1) {
        if (out) anpm_store_free(out);
        throw std::invalid_argument("anpm_store_admit rejected or failed");
    }
    json parsed = out ? json::parse(out) : json::object();
    if (out) anpm_store_free(out);
    return parsed;
}

bool StoreHandle::aux_get(const std::string &category, const Digest &id, Bytes &out) {
    uint8_t *buf = nullptr;
    size_t len = 0;
    int rc = anpm_store_aux_get(raw, category.c_str(), id.data(), &buf, &len);
    if (rc == 1 && buf) {
        out.assign(buf, buf + len);
        anpm_store_free(buf);
        return true;
    }
    if (buf) anpm_store_free(buf);
    return false;
}

void StoreHandle::aux_put(const std::string &category, const Digest &id,
                          const Bytes &data, bool single_version) {
    (void)anpm_store_aux_put(raw, category.c_str(), id.data(), data.data(),
                             data.size(), single_version ? 1 : 0);
}

void StoreHandle::remember_link(const json &parent_contract, const std::string &role,
                                const json &target_contract, const std::string &input_type,
                                const std::string &output_type) {
    std::string pc = parent_contract.dump();
    std::string tc = target_contract.dump();
    char *out = nullptr;
    int rc = anpm_link_remember(dir.c_str(), pc.c_str(), role.c_str(), tc.c_str(),
                                input_type.c_str(), output_type.c_str(),
                                nullptr, nullptr, nullptr, &out);
    if (out) anpm_store_free(out);
    if (rc != 1) throw std::runtime_error("anpm_link_remember failed");
}

json claims_status(const fs::path &store_dir, const std::string &domain,
                   const std::string &relation, const std::string &source_id) {
    char *out = nullptr;
    fs::path root = expand_and_resolve(store_dir.string());
    if (anpm_claims_status(root.c_str(), domain.c_str(), relation.c_str(),
                           source_id.c_str(), &out) != 1 || !out) {
        if (out) anpm_claims_free(out);
        throw std::runtime_error(std::string("anpm_claims_status failed: ") + anpm_claims_last_error());
    }
    json j = json::parse(out);
    anpm_claims_free(out);
    return j;
}

std::string claims_freeze_challenge(const fs::path &store_dir, const std::string &domain,
                                    const std::string &relation, const std::string &source_id,
                                    const json &prediction) {
    char *out = nullptr;
    fs::path root = expand_and_resolve(store_dir.string());
    std::string pred = prediction.dump();
    if (anpm_claims_freeze_challenge(root.c_str(), domain.c_str(), relation.c_str(),
                                     source_id.c_str(), pred.c_str(), &out) != 1 || !out) {
        if (out) anpm_claims_free(out);
        throw std::runtime_error(std::string("anpm_claims_freeze_challenge failed: ") + anpm_claims_last_error());
    }
    std::string s(out);
    anpm_claims_free(out);
    return s;
}

json claims_record_trial(const fs::path &store_dir, const std::string &domain,
                         const std::string &relation, const std::string &source_id,
                         const std::string &teacher_id, const json &checks,
                         const std::optional<std::string> &challenge,
                         const std::optional<json> &evidence) {
    json payload = {
        {"domain", domain},
        {"relation", relation},
        {"source_id", source_id},
        {"teacher_id", teacher_id},
        {"checks", checks},
        {"challenge", challenge ? json(*challenge) : json(nullptr)},
        {"evidence", evidence ? *evidence : json(nullptr)},
    };
    char *out = nullptr;
    fs::path root = expand_and_resolve(store_dir.string());
    std::string raw = payload.dump();
    if (anpm_claims_record_trial(root.c_str(), raw.c_str(), &out) != 1 || !out) {
        if (out) anpm_claims_free(out);
        throw std::runtime_error(std::string("anpm_claims_record_trial failed: ") + anpm_claims_last_error());
    }
    json j = json::parse(out);
    anpm_claims_free(out);
    return j;
}

void require_ram_headroom(int floor_percent) {
    if (teacher_hook().cb) return; // Offline test hook bypasses host RAM probe
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(floor_percent, 0, &out);
    std::string msg = out ? std::string(out) : "";
    if (out) anpm_store_free(out);
    if (rc != 1) {
        throw std::runtime_error("Insufficient RAM headroom: " + msg);
    }
}

bool teacher_valid_meter(const json &receipt) {
    std::string raw = receipt.dump();
    return anpm_teacher_valid_meter(raw.c_str()) == 1;
}

std::optional<std::string> check_completion_issue(const json &receipt) {
    char *issue = nullptr;
    std::string raw = receipt.dump();
    int rc = anpm_unanswered_completion_issue(raw.c_str(), &issue);
    if (rc == 0) {
        if (issue) anpm_transport_free(issue);
        return std::nullopt;
    }
    std::string msg = issue ? std::string(issue) : std::string(anpm_transport_last_error());
    if (issue) anpm_transport_free(issue);
    return msg.empty() ? "Invalid teacher completion" : msg;
}

json teacher_config() {
    if (teacher_hook().cb) {
        json req = {{"kind", "config"}};
        std::string r = req.dump();
        char *resp = nullptr;
        char *err = nullptr;
        int rc = teacher_hook().cb(teacher_hook().ctx, r.c_str(), &resp, &err);
        if (rc == 1 && resp) {
            json out = json::parse(resp);
            std::free(resp);
            if (err) std::free(err);
            return out;
        }
        if (resp) std::free(resp);
        if (err) std::free(err);
    }
    char *out = nullptr;
    if (anpm_teacher_configuration(&out) == 1 && out) {
        json j = json::parse(out);
        anpm_transport_free(out);
        return j;
    }
    if (out) anpm_transport_free(out);
    return json{{"adapter", "native"}, {"model", "Inkling 2 Mini"}};
}

json teacher_request_complete(const json &messages, int max_tokens,
                              const std::optional<json> &response_schema,
                              const std::vector<std::string> &choices,
                              const std::string &kind,
                              const std::string &name,
                              const std::string &folder) {
    json req = {
        {"kind", kind},
        {"messages", messages},
        {"max_tokens", max_tokens},
        {"require_messages", true},
    };
    if (response_schema) req["response_schema"] = *response_schema;
    if (!choices.empty()) req["choices"] = choices;
    if (!name.empty()) req["name"] = name;
    if (!folder.empty()) req["folder"] = folder;

    if (teacher_hook().cb) {
        std::string r = req.dump();
        char *resp = nullptr;
        char *err = nullptr;
        int rc = teacher_hook().cb(teacher_hook().ctx, r.c_str(), &resp, &err);
        if (rc != 1 || !resp) {
            std::string em = err ? std::string(err) : "Teacher hook failed";
            if (resp) std::free(resp);
            if (err) std::free(err);
            throw std::runtime_error(em);
        }
        json j = json::parse(resp);
        std::free(resp);
        if (err) std::free(err);
        return j;
    }

    char *resp = nullptr;
    char *incomplete = nullptr;
    std::string r = req.dump();
    int rc = anpm_teacher_complete(r.c_str(), nullptr, nullptr, &resp, &incomplete);
    if (rc != 1 || !resp) {
        std::string em = anpm_transport_last_error();
        if (resp) anpm_transport_free(resp);
        if (incomplete) anpm_transport_free(incomplete);
        throw std::runtime_error(em.empty() ? "anpm_teacher_complete failed" : em);
    }
    json j = json::parse(resp);
    anpm_transport_free(resp);
    if (incomplete) anpm_transport_free(incomplete);
    return j;
}

json schema_obj(const std::vector<std::pair<std::string, json>> &props) {
    json properties = json::object();
    json required = json::array();
    for (const auto &[k, v] : props) {
        properties[k] = v;
        required.push_back(k);
    }
    return json{{"type", "object"}, {"properties", properties},
                {"required", required}, {"additionalProperties", false}};
}

std::pair<std::string, json> cached_guard_call(const fs::path &folder,
                                               const std::string &name,
                                               const std::string &instruction,
                                               const std::string &prompt,
                                               const json &schema,
                                               int max_tokens) {
    fs::path path = folder / (name + ".json");
    json receipt;
    if (fs::is_regular_file(path)) {
        receipt = read_json_file(path);
        if (receipt.value("instruction", "") != instruction ||
            receipt.value("prompt", "") != prompt ||
            receipt.value("schema", json()) != schema) {
            throw std::invalid_argument("Guard training receipt belongs to a different prompt or schema.");
        }
    } else {
        require_ram_headroom(10);
        json msgs = json::array({
            {{"role", "system"}, {"content", instruction}},
            {{"role", "user"}, {"content", prompt}}
        });
        json answer = teacher_request_complete(msgs, max_tokens, schema, {}, "structured", name, folder.string());
        if (answer.value("finish_reason", "") != "eos" || answer.value("id", "").empty()) {
            throw std::invalid_argument(answer.value("finish_reason", "incomplete"));
        }
        receipt = {{"instruction", instruction}, {"prompt", prompt}, {"schema", schema}, {"native", answer}};
        save_json_atomic(path, receipt);
    }
    const json &a = receipt["native"];
    json identity = a.contains("teacher_identity") && a["teacher_identity"].is_object()
                        ? a["teacher_identity"] : json::object();
    json required = teacher_config();
    for (auto it = required.begin(); it != required.end(); ++it) {
        if (!it.value().is_null() && identity.value(it.key(), json()) != it.value()) {
            throw std::invalid_argument("Cached guard statement belongs to a different teacher.");
        }
    }
    json parsed = a.contains("structured") && !a["structured"].is_null()
                      ? a["structured"]
                      : json::parse(a.at("answer").get<std::string>());
    return {a.at("id").get<std::string>(), parsed};
}

/* ============================================================================
 * 1. TWO-PORT FRAMES & TEACHER (moc_two_port_frames.py, moc_two_port_teacher.py)
 * ============================================================================ */

namespace two_port {

constexpr const char *kVersion = "typed-two-port.v1";
constexpr const char *kDiscreteVersion = "discrete-integer-language.v1";

json both_key() {
    return json{{"domain", "basic_economics"},
                {"operation", "total_of_related_prices"},
                {"policy", kVersion}};
}

json discrete_key(const std::string &family) {
    return json{{"domain", "integer_expression"},
                {"policy", kDiscreteVersion},
                {"operation", family}};
}

json money_graph() {
    return json{
        {"schema", "anpm.expression-dag.v1"},
        {"nodes", json::array({
            {{"op", "base"}, {"inputs", json::array()}},
            {{"op", "rate"}, {"inputs", json::array()}},
            {{"op", "multiply"}, {"inputs", json::array({0, 1})}},
            {{"op", "add"}, {"inputs", json::array({0, 2})}}
        })},
        {"output", 3}
    };
}

const std::array<std::string, 3> kFamilies = {"multiple", "power_digit", "BOTH"};

std::string ordinal_suffix(int64_t n) {
    int64_t m100 = n % 100;
    if (m100 >= 11 && m100 <= 13) return "th";
    int64_t m10 = n % 10;
    if (m10 == 1) return "st";
    if (m10 == 2) return "nd";
    if (m10 == 3) return "rd";
    return "th";
}

struct Slot {
    size_t start = 0;
    size_t end = 0;
    std::string raw;
    int64_t value = 0;
    bool ordinal = false;
};

struct Parsed {
    json guard;
    std::vector<Slot> slots;
    bool money = false;
    std::string prompt;
};

bool is_allowed_two_port_char(char c) {
    if (is_ascii_alnum_ch(c) || is_ascii_space_ch(c)) return true;
    return c == '.' || c == '?' || c == ',' || c == '\'' || c == '$' ||
           c == '^' || c == '{' || c == '}';
}

int count_digit_runs(std::string_view q) {
    int runs = 0;
    bool in_num = false;
    for (char c : q) {
        if (is_ascii_digit_ch(c)) {
            if (!in_num) {
                ++runs;
                in_num = true;
            }
        } else {
            in_num = false;
        }
    }
    return runs;
}

std::optional<Parsed> parse(std::string_view q) {
    if (utf8_cp_len(q) > 380 || count_digit_runs(q) != 2) return std::nullopt;
    int dollar_cnt = 0;
    int qmark_cnt = 0;
    for (char c : q) {
        if (!is_allowed_two_port_char(c)) return std::nullopt;
        if (c == '$') ++dollar_cnt;
        if (c == '?') ++qmark_cnt;
    }
    bool money = (dollar_cnt == 1);
    if ((dollar_cnt > 0 && !money) || qmark_cnt > 1) return std::nullopt;

    // Exact scan of NUM: (?<![a-z0-9+.-])(?:0|[1-9][0-9]{0,8})(?:st|nd|rd|th)?(?![a-z0-9]|\.[0-9])
    std::vector<Slot> slots;
    size_t i = 0;
    while (i < q.size()) {
        if (!is_ascii_digit_ch(q[i])) {
            ++i;
            continue;
        }
        bool prev_bad = false;
        if (i > 0) {
            char p = q[i - 1];
            if (is_ascii_alnum_ch(p) || p == '+' || p == '.' || p == '-') prev_bad = true;
        }
        size_t j = i;
        if (q[j] == '0') {
            ++j;
        } else {
            size_t limit = std::min(q.size(), i + 9);
            while (j < limit && is_ascii_digit_ch(q[j])) ++j;
        }
        // Check if more digits immediately follow (which would fail lookahead (?![a-z0-9]))
        bool ord = false;
        size_t end_pos = j;
        if (j + 2 <= q.size()) {
            std::string suf = ascii_lower(q.substr(j, 2));
            if (suf == "st" || suf == "nd" || suf == "rd" || suf == "th") {
                ord = true;
                end_pos = j + 2;
            }
        }
        bool next_bad = false;
        if (end_pos < q.size()) {
            char nx = q[end_pos];
            if (is_ascii_alnum_ch(nx)) next_bad = true;
            else if (nx == '.' && end_pos + 1 < q.size() && is_ascii_digit_ch(q[end_pos + 1])) next_bad = true;
        }
        if (!prev_bad && !next_bad) {
            int64_t val = std::stoll(std::string(q.substr(i, j - i)));
            if (ord) {
                std::string suf = ascii_lower(q.substr(j, 2));
                if (suf != ordinal_suffix(val)) return std::nullopt;
            }
            Slot s;
            s.start = i;
            s.end = end_pos;
            s.raw = std::string(q.substr(i, end_pos - i));
            s.value = val;
            s.ordinal = ord;
            slots.push_back(std::move(s));
            i = end_pos;
        } else {
            // Advance past this digit sequence
            while (i < q.size() && is_ascii_digit_ch(q[i])) ++i;
        }
    }
    if (slots.size() != 2) return std::nullopt;

    std::string shaped;
    size_t cursor = 0;
    for (const auto &s : slots) {
        shaped.append(q.substr(cursor, s.start - cursor));
        shaped.append(s.ordinal ? "@o" : "@n");
        cursor = s.end;
    }
    shaped.append(q.substr(cursor));
    if (money && shaped.find("$@n") == std::string::npos) return std::nullopt;

    std::string sig = sha256_hex(collapse_ws(ascii_lower(shaped)));
    json guard = {
        {"domain", money ? "basic_economics" : "integer_expression"},
        {"policy", kVersion},
        {"operation", "bind_pair"},
        {"shape", sig}
    };
    return Parsed{guard, std::move(slots), money, std::string(q)};
}

std::string replace_slots(const std::string &q, const std::vector<Slot> &slots,
                          std::pair<int64_t, int64_t> pair) {
    struct Edit { size_t start; size_t end; int64_t n; bool ord; };
    std::vector<Edit> edits = {
        {slots[0].start, slots[0].end, pair.first, slots[0].ordinal},
        {slots[1].start, slots[1].end, pair.second, slots[1].ordinal}
    };
    std::sort(edits.begin(), edits.end(), [](const Edit &a, const Edit &b) {
        return a.start > b.start;
    });
    std::string out = q;
    for (const auto &e : edits) {
        std::string rep = std::to_string(e.n) + (e.ord ? ordinal_suffix(e.n) : "");
        out.replace(e.start, e.end - e.start, rep);
    }
    return out;
}

std::pair<std::vector<Slot>, std::pair<int64_t, int64_t>>
extract_inputs(const Parsed &parsed, const std::string &family, bool reverse) {
    if ((family == "BOTH") != parsed.money) {
        throw std::invalid_argument("Currency mismatch.");
    }
    std::vector<Slot> slots = parsed.slots;
    if (reverse) std::reverse(slots.begin(), slots.end());
    int64_t a = slots[0].value;
    int64_t b = slots[1].value;
    bool ao = slots[0].ordinal;
    bool bo = slots[1].ordinal;
    bool money_prefix_ok = !parsed.money ||
        (slots[0].start > 0 && parsed.prompt[slots[0].start - 1] == '$');
    if (ao || (bo && family != "power_digit") || !money_prefix_ok) {
        throw std::invalid_argument("Port types mismatch.");
    }
    if (parsed.money && !(0 < a && a < 1000000 && 1 < b && b < 100)) {
        throw std::invalid_argument("Unsupported price or factor.");
    }
    return {slots, {a, b}};
}

json graph_key(const std::string &family) {
    return (family == "BOTH") ? both_key() : discrete_key(family);
}

void validate_discrete_unpack(const std::string &family, const json &program) {
    std::string expected_hex = (family == "multiple") ? "01020400050006" : "00010307";
    if (!program.is_array() || program.size() != 3 ||
        !program[0].is_string() || program[0].get<std::string>() != kDiscreteVersion ||
        !program[1].is_string() || program[1].get<std::string>() != expected_hex ||
        !program[2].is_string() || program[2].get<std::string>().size() > 16384) {
        throw std::invalid_argument("Unsupported integer reader.");
    }
    Bytes comp = b85_decode(program[2].get<std::string>());
    Bytes plain = zlib_decompress_exact(comp.data(), comp.size(), 32768);
    json vocab = json::parse(plain.begin(), plain.end());
    if (!vocab.is_object()) throw std::invalid_argument("Incomplete integer reader.");
    std::set<std::string> req = (family == "multiple")
        ? std::set<std::string>{"MAX", "LIMIT", "STEP"}
        : std::set<std::string>{"DIGIT", "POSITION", "POWER"};
    std::set<std::string> got;
    for (auto it = vocab.begin(); it != vocab.end(); ++it) got.insert(it.key());
    if (got != req) throw std::invalid_argument("Incomplete integer reader.");
    for (auto it = vocab.begin(); it != vocab.end(); ++it) {
        if (!it.value().is_array() || it.value().size() > 120) {
            throw std::invalid_argument("Invalid reader terms.");
        }
        for (const auto &t : it.value()) {
            if (!t.is_string()) throw std::invalid_argument("Invalid reader terms.");
            std::string s = t.get<std::string>();
            auto parts = split_ws(s);
            if (parts.empty() || parts.size() > 7 || join_vec(parts, " ") != s) {
                throw std::invalid_argument("Invalid reader terms.");
            }
            for (const auto &w : parts) {
                for (char c : w) {
                    if (!(c >= 'a' && c <= 'z')) throw std::invalid_argument("Invalid reader terms.");
                }
            }
        }
    }
}

int64_t eval_discrete(const std::string &family, int64_t a, int64_t b) {
    if (!(0 <= a && a < 1000000000LL && 0 < b && b < 1000000000LL)) {
        throw std::invalid_argument("Unsupported operands or operation.");
    }
    if (family == "multiple") {
        if (!(0 < a && a < b)) throw std::invalid_argument("Unsupported operands or operation.");
        return ((b - 1) / a) * a;
    }
    if (family == "power_digit") {
        return static_cast<int64_t>(mod_pow_u64(static_cast<uint64_t>(a), static_cast<uint64_t>(b), 10));
    }
    throw std::invalid_argument("Unsupported discrete family.");
}

std::pair<int64_t, json> calculate(const std::string &family, int64_t a, int64_t b, StoreHandle &store) {
    auto proof = store.lookup_execution(graph_key(family));
    if (!proof) throw std::invalid_argument("Missing numerical pathway.");
    if (family == "BOTH") {
        if (!proof->contains("graph") || (*proof)["graph"] != money_graph()) {
            throw std::invalid_argument("Incompatible numerical graph.");
        }
        return {a + a * b, (*proof)["program"]};
    }
    validate_discrete_unpack(family, (*proof)["program"]);
    json p2 = json::array({(*proof)["program"][0], (*proof)["program"][1]});
    return {eval_discrete(family, a, b), p2};
}

std::map<std::string, int64_t> discrete_outcomes(const std::string &family, int64_t a, int64_t b) {
    std::map<std::string, int64_t> m;
    m[family] = eval_discrete(family, a, b);
    if (family == "multiple") {
        m["inclusive"] = (b / a) * a;
        m["above"] = (b / a + 1) * a;
        m["remainder"] = b % a;
        m["quotient"] = b / a;
    } else {
        m["tens"] = static_cast<int64_t>(mod_pow_u64(static_cast<uint64_t>(a), static_cast<uint64_t>(b), 100) / 10);
        m["last_two"] = static_cast<int64_t>(mod_pow_u64(static_cast<uint64_t>(a), static_cast<uint64_t>(b), 100));
        m["swapped"] = static_cast<int64_t>(mod_pow_u64(static_cast<uint64_t>(b), static_cast<uint64_t>(a), 10));
    }
    return m;
}

std::optional<int64_t> visible_claim(const std::string &text, bool money) {
    std::string clean = trim_ws(replace_all(text, "**", ""));
    if (clean.empty()) return std::nullopt;
    if (money) {
        std::vector<std::string> amounts;
        static const std::regex bold_re(R"(\*\*\$([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8})(?:\.00)?\*\*)");
        for (auto it = std::sregex_iterator(text.begin(), text.end(), bold_re); it != std::sregex_iterator(); ++it) {
            amounts.push_back((*it)[1].str());
        }
        if (amounts.empty()) {
            static const std::regex end_re(R"((?:^|\s)\$([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8})(?:\.00)?\.?$)");
            std::smatch m;
            if (std::regex_search(clean, m, end_re)) amounts.push_back(m[1].str());
        }
        if (amounts.empty()) {
            // Split lines
            std::vector<std::string> lines;
            std::istringstream iss(clean);
            std::string ln;
            while (std::getline(iss, ln)) lines.push_back(ln);
            if (!lines.empty()) {
                auto find_money_vals = [](const std::string &src, bool need_eq) {
                    std::vector<std::string> found;
                    static const std::regex mv(R"(\$([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,8})(?:\.00)?)");
                    for (auto it = std::sregex_iterator(src.begin(), src.end(), mv); it != std::sregex_iterator(); ++it) {
                        size_t m_start = static_cast<size_t>(it->position());
                        size_t m_end = m_start + static_cast<size_t>(it->length());
                        // Negative lookahead (?![,\d]|\.\d)
                        if (m_end < src.size()) {
                            char nx = src[m_end];
                            if (nx == ',' || is_ascii_digit_ch(nx)) continue;
                            if (nx == '.' && m_end + 1 < src.size() && is_ascii_digit_ch(src[m_end + 1])) continue;
                        }
                        if (need_eq) {
                            size_t k = m_start;
                            while (k > 0 && is_ascii_space_ch(src[k - 1])) --k;
                            if (k == 0 || src[k - 1] != '=') continue;
                        }
                        found.push_back((*it)[1].str());
                    }
                    return found;
                };
                auto final_vals = find_money_vals(lines.back(), false);
                std::string prev;
                for (size_t i = 0; i + 1 < lines.size(); ++i) {
                    if (i > 0) prev.push_back('\n');
                    prev.append(lines[i]);
                }
                auto comp_vals = find_money_vals(prev, true);
                if (final_vals.size() == 1 &&
                    std::find(comp_vals.begin(), comp_vals.end(), final_vals[0]) != comp_vals.end()) {
                    amounts = final_vals;
                }
            }
        }
        std::set<int64_t> vals;
        for (const auto &a : amounts) {
            vals.insert(std::stoll(replace_all(a, ",", "")));
        }
        if (vals.size() == 1) return *vals.begin();
        return std::nullopt;
    } else {
        std::vector<std::string> lines;
        std::istringstream iss(clean);
        std::string ln;
        while (std::getline(iss, ln)) lines.push_back(ln);
        if (lines.empty()) return std::nullopt;
        static const std::regex tail_re(R"((?:^|\bis |\bin |= *)([0-9]{1,9})\.?$)");
        std::set<int64_t> vals;
        for (const std::string &line : {lines.front(), lines.back()}) {
            std::string trimmed = trim_ws(line);
            std::smatch m;
            if (std::regex_search(trimmed, m, tail_re)) {
                vals.insert(std::stoll(m[1].str()));
            }
        }
        if (vals.size() == 1) return *vals.begin();
        return std::nullopt;
    }
}

std::pair<json, int64_t> teacher_worked(const fs::path &folder, const std::string &name,
                                        const std::string &q) {
    const std::string instruction =
        "Solve the following question carefully. Explain your reasoning briefly. "
        "If any detail is unclear, give no answer. If there is one definite answer, "
        "on a separate final line write 'RESULT = n' with a single integer in place of n.";
    fs::path path = folder / (name + ".json");
    json n;
    if (fs::is_regular_file(path)) {
        json receipt = read_json_file(path);
        if (receipt.value("prompt", "") != q || receipt.value("instruction", "") != instruction) {
            throw std::invalid_argument("Changed exercise.");
        }
        n = receipt["native"];
    } else {
        require_ram_headroom(10);
        json msgs = json::array({
            {{"role", "system"}, {"content", instruction}},
            {{"role", "user"}, {"content", q}}
        });
        n = teacher_request_complete(msgs, 1400, std::nullopt, {}, "worked", name, folder.string());
        save_json_atomic(path, {{"prompt", q}, {"instruction", instruction}, {"native", n}});
    }
    if (n.value("teacher_identity", json()) != teacher_config() ||
        n.value("finish_reason", "") != "eos" || !teacher_valid_meter(n)) {
        throw std::invalid_argument("No complete, metered worked exercise.");
    }
    std::string text = trim_ws(replace_all(n.at("answer").get<std::string>(), "**", ""));
    std::vector<std::string> matches;
    std::istringstream iss(text);
    std::string ln, last_line;
    static const std::regex line_re(R"(^\s*RESULT\s*=\s*([0-9]{1,9})\.?\s*$)", std::regex::icase);
    while (std::getline(iss, ln)) {
        last_line = ln;
        std::smatch m;
        if (std::regex_match(ln, m, line_re)) matches.push_back(m[1].str());
    }
    std::smatch term_m;
    std::string trimmed_last = trim_ws(last_line);
    bool terminal = std::regex_match(trimmed_last, term_m, line_re);
    std::set<std::string> uniq(matches.begin(), matches.end());
    if (matches.empty() || (!terminal && uniq.size() > 1)) {
        throw std::invalid_argument("Teacher did not state a unique final integer.");
    }
    if (uniq.size() > 1 || !terminal) {
        json resolve_schema = schema_obj({{"reason", {{"type", "string"}}}, {"value", {{"type", "integer"}}}});
        auto [uid, check] = cached_guard_call(
            folder, name + "-resolve",
            "Work out the calculation before giving a single integer. "
            "Take special care with exact equality, decimal positions and the requested quantity.",
            q, resolve_schema, 410);
        int64_t v = check.at("value").get<int64_t>();
        if (v != std::stoll(matches.back())) throw std::invalid_argument("Conflicting teacher results.");
        return {json::array({n.at("id"), uid}), v};
    }
    return {n.at("id"), std::stoll(matches.back())};
}

std::pair<std::string, json> teacher_propose(const fs::path &folder, const std::string &q, bool money) {
    if (!money) {
        return cached_guard_call(
            folder, "family",
            "Identify the complete requested output. multiple means the greatest integer divisible by one "
            "number and STRICTLY LESS than a second number. power_digit means the SINGLE rightmost "
            "base-ten digit of one integer raised to another integer. Other questions, additional constraints, "
            "ambiguity or missing operands require OTHER. Give the first input (divisor or base) "
            "and second input (exclusive limit or exponent) in mathematical order. No solution.",
            q,
            schema_obj({
                {"task", {{"type", "string"}, {"enum", json::array({"multiple", "power_digit", "OTHER"})}}},
                {"first", {{"type", "string"}}},
                {"second", {{"type", "string"}}}
            }));
    }
    return cached_guard_call(
        folder, "identify",
        "Identify the problem. BOTH means there are just two distinct objects. One exact price is given. "
        "The other costs exactly a given multiplier times that price. The question asks "
        "for the sum for one of each. Quantity of identical copies, a comparison asking for the difference, "
        "additional conditions or any uncertainty require OTHER. Give the exact known price in dollars then the "
        "multiplier as bare numerical strings.",
        q,
        schema_obj({
            {"task", {{"type", "string"}, {"enum", json::array({"BOTH", "OTHER"})}}},
            {"first", {{"type", "string"}}},
            {"second", {{"type", "string"}}}
        }));
}

json run_exercise(const fs::path &folder, const std::string &family,
                  const std::string &q, const std::vector<Slot> &slots) {
    static const std::map<std::string, std::vector<std::pair<int64_t, int64_t>>> kExercises = {
        {"multiple", {{4, 20}, {7, 20}, {7, 25}}},
        {"power_digit", {{3, 6}, {7, 6}, {7, 3}}},
        {"BOTH", {{23, 4}, {31, 4}, {31, 2}}}
    };
    static const std::map<std::string, std::pair<std::string, int64_t>> kContrast = {
        {"multiple", {"Give the largest multiple of 8 less than or equal to 32.", 32}},
        {"power_digit", {"Which digit occupies the tens column of 8 raised to 5?", 6}},
        {"BOTH", {"One item costs $11. A second costs 5 times as much. How much will the second alone cost?", 55}}
    };
    json proofs = json::array();
    std::optional<std::set<std::string>> ok;
    auto base_parsed = parse(q);
    const auto &exs = kExercises.at(family);
    for (size_t i = 0; i < exs.size(); ++i) {
        auto [a, b] = exs[i];
        std::string changed = replace_slots(q, slots, {a, b});
        auto cp = parse(changed);
        if (!cp || !base_parsed || cp->guard != base_parsed->guard) {
            throw std::invalid_argument("Replacement changed frame guard.");
        }
        auto [uid, y] = teacher_worked(folder, "worked-" + std::to_string(i), changed);
        std::map<std::string, int64_t> preds;
        if (family == "BOTH") {
            preds = {
                {"BOTH", a + a * b}, {"second", a * b}, {"difference", a * b - a},
                {"first", a}, {"add", a + b}, {"extra", a * (b + 2)}, {"reversed", b * (a + 1)}
            };
        } else {
            preds = discrete_outcomes(family, a, b);
        }
        json pj = json::object();
        std::set<std::string> hit;
        for (const auto &[k, v] : preds) {
            pj[k] = v;
            if (v == y) hit.insert(k);
        }
        if (!ok) ok = hit;
        else {
            std::set<std::string> inter;
            for (const auto &k : *ok) if (hit.count(k)) inter.insert(k);
            *ok = std::move(inter);
        }
        proofs.push_back({{"question", changed}, {"predictions", pj}, {"observed", y}, {"uid", uid}});
    }
    if (!ok || ok->size() != 1 || !ok->count(family)) {
        throw std::invalid_argument("Interventions did not distinguish the requested result.");
    }
    fs::path opposite = folder.parent_path() / ("opposite-" + family);
    ensure_dir(opposite);
    const auto &[c_q, c_expected] = kContrast.at(family);
    auto [cid, result] = teacher_worked(opposite, "counterexample", c_q);
    if (result != c_expected) {
        throw std::invalid_argument("Teacher failed the different-result contrast.");
    }
    return json{{"checks", proofs}, {"contrast", cid}};
}

std::optional<json> serve(const fs::path &store_dir, const std::string &q) {
    auto parsed = parse(q);
    if (!parsed) return std::nullopt;
    StoreHandle store(store_dir);
    auto reader = store.lookup_execution(parsed->guard);
    if (!reader) return std::nullopt;
    try {
        const json &prog = reader->at("program");
        if (!prog.is_array() || prog.size() != 2 ||
            !prog[0].is_string() || prog[0].get<std::string>() != kVersion ||
            !prog[1].is_string()) {
            return std::nullopt;
        }
        std::string code = prog[1].get<std::string>();
        if (code.size() != 2 || code[0] != '0' || code[1] < '0' || code[1] > '5') {
            return std::nullopt;
        }
        int n = code[1] - '0';
        std::string family = kFamilies[static_cast<size_t>(n / 2)];
        bool reverse = (n % 2) != 0;
        auto [slots, ab] = extract_inputs(*parsed, family, reverse);
        auto [value, graph_prog] = calculate(family, ab.first, ab.second, store);
        std::string target = contract_id_cpp(graph_key(family));
        std::string origin = contract_id_cpp(parsed->guard);
        bool money = (family == "BOTH");
        json roles = json::object();
        if (money) {
            roles["known_price"] = ab.first;
            roles["multiplier"] = ab.second;
        } else if (family == "multiple") {
            roles["divisor"] = ab.first;
            roles["exclusive_limit"] = ab.second;
        } else {
            roles["base"] = ab.first;
            roles["exponent"] = ab.second;
        }
        json locs = json::array({
            json::array({slots[0].start, slots[0].end}),
            json::array({slots[1].start, slots[1].end})
        });
        json stage_detail = {
            {"roles", roles},
            {"locations", locs},
            {"graph_contract_id", target},
            {"reader_contract_id", origin},
            {"output", value}
        };
        if (money) {
            stage_detail["result_cents"] = 100 * value;
            stage_detail["second_price"] = ab.second * ab.first;
        } else {
            stage_detail["postfix"] = graph_prog[1];
        }
        return json{
            {"route", "moc"},
            {"accepted", true},
            {"variant", "learned_port_binding"},
            {"answer", money ? ("$" + std::to_string(value) + ".00") : std::to_string(value)},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"bindings", roles},
            {"program", graph_prog},
            {"contract_id", origin},
            {"admission", {
                {"decision", "hit"},
                {"label", "Use a verified connection from wording to ordered graph inputs"},
                {"status", "ok"},
                {"contract", parsed->guard},
                {"receipt_contract_id", origin}
            }},
            {"stage", {
                {"name", money ? "relative_price" : "discrete_equation"},
                {"label", "Calculate with two new quantities on the shared pathway"},
                {"status", "ok"},
                {"detail", stage_detail}
            }}
        };
    } catch (...) {
        return std::nullopt;
    }
}

std::optional<json> qualify(const fs::path &store_dir, const json &item, const std::string &guess) {
    static const std::set<std::string> kAllowedGuess = {
        "basic_math", "basic_economics", "integer_expression", "retail"
    };
    if (item.value("image_present", false) ||
        item.value("teacher_finish", "") != "eos" ||
        item.value("teacher_id", "").empty() ||
        !kAllowedGuess.count(guess)) {
        return std::nullopt;
    }
    std::string q = item.value("prompt", "");
    auto parsed = parse(q);
    if (!parsed) return std::nullopt;
    StoreHandle store(store_dir);
    if (store.lookup_execution(parsed->guard)) return std::nullopt;

    static const std::regex veto_re(
        R"(\b(?:not|never|excluding|discount|fee|except|tax|only|unless|equal|even|odd|inclusive|more than|times more|roughly|about|explain|prove|example|approximately)\b)",
        std::regex::icase);
    if (std::regex_search(q, veto_re)) return std::nullopt;

    json conf = teacher_config();
    std::string conf_adapter = conf.value("adapter", "");
    if (item.value("teacher_adapter", conf_adapter) != conf_adapter) return std::nullopt;
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != conf) {
        return std::nullopt;
    }
    auto y_opt = visible_claim(item.value("teacher_answer", ""), parsed->money);
    if (!y_opt) return std::nullopt;
    int64_t y = *y_opt;

    std::map<std::tuple<std::string, std::string, std::string>, int> candidates;
    std::vector<std::string> fams = parsed->money
        ? std::vector<std::string>{"BOTH"}
        : std::vector<std::string>{"multiple", "power_digit"};
    for (const auto &family : fams) {
        if (family != "BOTH" && !store.lookup_execution(graph_key(family))) continue;
        for (int rev = 0; rev <= 1; ++rev) {
            try {
                auto [slots, ab] = extract_inputs(*parsed, family, rev != 0);
                int64_t res = (family == "BOTH")
                    ? (ab.first + ab.first * ab.second)
                    : calculate(family, ab.first, ab.second, store).first;
                if (res == y && ab.first != ab.second) {
                    candidates[{family, std::to_string(ab.first), std::to_string(ab.second)}] = rev;
                }
            } catch (...) {
                continue;
            }
        }
    }
    if (candidates.empty()) return std::nullopt;

    fs::path folder = store.dir / kVersion / contract_id_cpp(conf) / sha256_hex(q);
    ensure_dir(folder);
    FileLock lock(folder.parent_path() / "qualify.lock", true);
    if (store.lookup_execution(parsed->guard)) return std::nullopt;
    try {
        auto [uid, p] = teacher_propose(folder, q, parsed->money);
        std::string family = p.at("task").get<std::string>();
        auto sig = std::make_tuple(family, p.at("first").get<std::string>(), p.at("second").get<std::string>());
        auto it = candidates.find(sig);
        if (it == candidates.end()) return std::nullopt;
        int reverse = it->second;
        auto [slots, ab] = extract_inputs(*parsed, family, reverse != 0);
        json proof = run_exercise(folder, family, q, slots);
        proof["source"] = q;
        proof["source_value"] = y;
        proof["shape"] = parsed->guard["shape"];
        proof["question_uid"] = item.at("teacher_id");
        proof["plan_uid"] = uid;
        proof["plan"] = p;
        proof["teacher"] = conf;
        save_json_atomic(folder / "qualification.json", proof);

        json graph = graph_key(family);
        std::string rel = fs::relative(folder, store.dir).string();
        json evidence = {
            {"teacher_request_id", item.at("teacher_id")},
            {"source", kVersion},
            {"proof", contract_id_cpp(proof)},
            {"teacher_answer_sha256", sha256_hex(item.value("teacher_answer", ""))},
            {"source_path", rel},
            {"graph_contract_id", contract_id_cpp(graph)}
        };
        if (family == "BOTH" && !store.lookup_execution(graph)) {
            json mg = money_graph();
            json ops = json::array();
            for (const auto &node : mg["nodes"]) ops.push_back(node["op"]);
            store.admit(graph, ops, evidence, mg);
        }
        if (calculate(family, ab.first, ab.second, store).first != y) {
            throw std::invalid_argument("Incompatible component.");
        }
        store.remember_link(parsed->guard, "evaluate", graph,
                            parsed->money ? "price,factor" : "integer,integer",
                            parsed->money ? "dollars" : "integer");
        int fam_idx = (family == "multiple") ? 0 : (family == "power_digit") ? 1 : 2;
        uint8_t byte_code = static_cast<uint8_t>(2 * fam_idx + reverse);
        store.admit(parsed->guard, json::array({kVersion, to_hex(&byte_code, 1)}), evidence);
        return json{
            {"decision", "admitted"},
            {"rules", json::array()},
            {"proposed_domain", guess},
            {"contract_id", contract_id_cpp(parsed->guard)},
            {"component", contract_id_cpp(graph)},
            {"reason", "Verified a new arrangement of two numerical inputs and tested the opposing question."}
        };
    } catch (const std::exception &exc) {
        return json{
            {"decision", "withheld"},
            {"rules", json::array()},
            {"reason", exc.what()},
            {"proposed_domain", guess}
        };
    }
}

} // namespace two_port

/* ============================================================================
 * 2. THREE-PORT CALCULUS, TEACHER & INDUCTION
 *    (moc_three_port_calculus.py, moc_three_port_teacher.py, moc_three_port_induction.py)
 * ============================================================================ */

namespace three_port {

constexpr const char *kVersion = "three-port-expression.v1";

json graph_base() {
    return json{{"domain", "basic_math"}, {"operation", "three_port_expression"}, {"policy", kVersion}};
}

json frame_base() {
    return json{{"domain", "basic_math"}, {"operation", "three_port_binding"}, {"policy", kVersion}};
}

struct Port {
    size_t start = 0;
    size_t end = 0;
    int64_t value = 0;
    std::string unit;
    std::string base;
    size_t base_end = 0;
    // Extra fields used by rate_alias
    std::string literal;
    size_t unit_start = 0;
    size_t unit_end = 0;
    bool inherited = false;
};

struct Parsed {
    json key;
    std::vector<Port> ports;
    std::array<int, 3> order{0, 1, 2};
    std::pair<std::string, std::string> forms;
};

bool valid_alphabet(std::string_view q) {
    if (q.size() < 25 || q.size() > 700) return false;
    for (char c : q) {
        if (is_ascii_alnum_ch(c) || c == ' ' || c == '.' || c == ',' || c == '\'' ||
            c == '?' || c == '/' || c == ':' || c == '!' || c == '-' || c == '\n') {
            continue;
        }
        return false;
    }
    return true;
}

bool valid_label(std::string_view w) {
    if (w.empty() || w.size() > 40 || !is_ascii_alpha_ch(w[0])) return false;
    for (size_t i = 1; i < w.size(); ++i) {
        char c = w[i];
        if (!is_ascii_alpha_ch(c) && c != ' ' && c != '\'') return false;
    }
    return true;
}

bool labels_ok(const std::vector<std::string> &words) {
    if (words.size() != 3) return false;
    std::set<std::string> seen;
    for (const auto &w : words) {
        if (!valid_label(w)) return false;
        seen.insert(ascii_lower(w));
    }
    return seen.size() == 3;
}

bool has_bad_prefix_punct(std::string_view q, size_t pos) {
    size_t k = pos;
    while (k > 0 && is_ascii_space_ch(q[k - 1])) --k;
    if (k == 0) return false;
    char p = q[k - 1];
    return p == '-' || p == '/' || p == '+' || p == '.';
}

std::optional<Parsed> parse(std::string_view question) {
    if (question.empty()) return std::nullopt;
    std::string trimmed = trim_ws(question);
    if (trimmed.empty() || trimmed.back() != '?') return std::nullopt;
    if (std::count(question.begin(), question.end(), '?') != 1) return std::nullopt;
    if (!valid_alphabet(question)) return std::nullopt;
    if (two_port::count_digit_runs(question) != 3) return std::nullopt;

    // Exact match of TERM: \b([1-9][0-9]{0,5}) +([a-z]{2,20})(?:(?: +per +|/)([a-z]{2,20}))?\b
    static const std::regex term_re(
        R"(\b([1-9][0-9]{0,5}) +([a-z]{2,20})(?:(?: +per +|/)([a-z]{2,20}))?\b)");
    std::string qstr(question);
    std::vector<Port> ports;
    struct RateInfo { int idx; std::string u; std::string d; };
    struct ScalarInfo { int idx; std::string u; };
    std::vector<RateInfo> rates;
    std::vector<ScalarInfo> scalars;
    size_t first = 0;
    std::string built;

    int idx = 0;
    for (auto it = std::sregex_iterator(qstr.begin(), qstr.end(), term_re);
         it != std::sregex_iterator(); ++it, ++idx) {
        const auto &m = *it;
        size_t m_start = static_cast<size_t>(m.position());
        if (has_bad_prefix_punct(qstr, m_start)) return std::nullopt;
        std::string amount = m[1].str();
        std::string num_unit = m[2].str();
        std::string denom = m[3].matched ? m[3].str() : "";
        std::string u = unit_forms(num_unit).first;
        if (!denom.empty()) {
            std::string d = unit_forms(denom).first;
            rates.push_back({idx, u, d});
        } else {
            scalars.push_back({idx, u});
        }
        Port p;
        p.start = static_cast<size_t>(m.position(1));
        p.end = p.start + static_cast<size_t>(m.length(1));
        p.value = std::stoll(amount);
        size_t u_start = static_cast<size_t>(m.position(2));
        size_t m_end = m_start + static_cast<size_t>(m.length());
        p.unit = qstr.substr(u_start, m_end - u_start);
        p.base = num_unit;
        p.base_end = u_start + static_cast<size_t>(m.length(2));
        ports.push_back(std::move(p));
        built.append(qstr.substr(first, m_start - first));
        built.push_back('#');
        built.append(u);
        first = u_start + static_cast<size_t>(m.length(2));
    }
    if (rates.size() != 2 || scalars.size() != 1) return std::nullopt;
    const auto &[a, u, d] = rates[0];
    const auto &[b, v, e] = rates[1];
    const auto &[c, w] = scalars[0];
    if (u == d || u != v || d != e || d != w) return std::nullopt;
    built.append(qstr.substr(first));
    std::string surface = collapse_ws(built);
    json key = frame_base();
    key["form"] = sha256_hex(surface);
    return Parsed{key, std::move(ports), {a, b, c}, unit_forms(u)};
}

std::string substitute(const std::string &question, const std::array<int64_t, 3> &values) {
    auto parsed = parse(question);
    if (!parsed) throw std::invalid_argument("No typed inputs.");
    std::array<int64_t, 3> assigned{};
    for (int k = 0; k < 3; ++k) assigned[parsed->order[k]] = values[k];
    std::string out = question;
    for (int i = 2; i >= 0; --i) {
        const auto &port = parsed->ports[i];
        int64_t num = assigned[i];
        auto forms = unit_forms(port.base);
        const std::string &unit = (num != 1) ? forms.second : forms.first;
        out.replace(port.start, port.base_end - port.start, std::to_string(num) + " " + unit);
    }
    auto changed = parse(out);
    if (!changed || changed->key != parsed->key) {
        throw std::invalid_argument("Could not preserve the source frame.");
    }
    return out;
}

std::vector<Bytes> programs(const std::array<int, 3> &order) {
    uint8_t a = static_cast<uint8_t>(order[0]);
    uint8_t b = static_cast<uint8_t>(order[1]);
    uint8_t c = static_cast<uint8_t>(order[2]);
    return {
        {a, b, 32, c, 34},
        {a, b, 33, c, 34},
        {b, a, 33, c, 34},
        {a, b, 36, c, 34}
    };
}

bool supported_code(const Bytes &code) {
    if (code.size() != 5) return false;
    std::set<uint8_t> s{code[0], code[1], code[3]};
    if (s != std::set<uint8_t>{0, 1, 2}) return false;
    if (code[2] != 32 && code[2] != 33 && code[2] != 36) return false;
    return code[4] == 34;
}

json graph_key(const Bytes &code) {
    if (!supported_code(code)) throw std::invalid_argument("Invalid three-argument program.");
    json g = graph_base();
    g["postfix"] = to_hex(code.data(), code.size());
    return g;
}

int64_t evaluate_vals(const Bytes &code, const std::vector<int64_t> &vals) {
    if (!supported_code(code)) throw std::invalid_argument("Invalid three-argument program.");
    if (vals.size() != 3) throw std::invalid_argument("Out-of-domain integer.");
    for (int64_t v : vals) {
        if (v < 1 || v > 999999) throw std::invalid_argument("Out-of-domain integer.");
    }
    std::vector<Rat> rv;
    for (int64_t v : vals) rv.emplace_back(v);
    if (code[2] == 36) {
        Bytes sub_code = code;
        sub_code[2] = 33;
        int64_t v = eval_postfix_rat(sub_code, rv).to_int64();
        return v < 0 ? -v : v;
    }
    return eval_postfix_rat(code, rv).to_int64();
}

int64_t evaluate_ports(const Bytes &code, const std::vector<Port> &ports) {
    std::vector<int64_t> vals;
    vals.reserve(ports.size());
    for (const auto &p : ports) vals.push_back(p.value);
    return evaluate_vals(code, vals);
}

std::vector<Bytes> infer(const std::array<int, 3> &order, const json &probes) {
    std::vector<Bytes> out;
    for (const auto &code : programs(order)) {
        bool ok = true;
        for (const auto &pr : probes) {
            auto parsed = parse(pr.at("prompt").get<std::string>());
            if (!parsed || evaluate_ports(code, parsed->ports) != pr.at("value").get<int64_t>()) {
                ok = false;
                break;
            }
        }
        if (ok) out.push_back(code);
    }
    return out;
}

fs::path teacher_dir(const fs::path &store_dir, const std::string &question) {
    std::string identity = sha256_hex(py_json_dumps_sorted(teacher_config()));
    return expand_and_resolve(store_dir.string()) / "three-port-lessons.v1" / identity / sha256_hex(question);
}

std::pair<std::string, json> teacher_call(const fs::path &folder, const std::string &name,
                                          const std::string &instruction, const std::string &prompt,
                                          const std::optional<json> &schema = std::nullopt) {
    json record = {{"instruction", instruction}, {"prompt", prompt},
                   {"schema", schema ? *schema : json(nullptr)}};
    fs::path path = folder / (name + ".json");
    json native;
    if (!fs::is_regular_file(path)) {
        require_ram_headroom(10);
        json msgs = json::array({
            {{"role", "system"}, {"content", instruction}},
            {{"role", "user"}, {"content", prompt}}
        });
        native = teacher_request_complete(msgs, 1700, schema, {}, schema ? "structured" : "text", name, folder.string());
        json to_save = record;
        to_save["native"] = native;
        save_json_atomic(path, to_save);
    } else {
        json payload = read_json_file(path);
        native = payload.at("native");
        payload.erase("native");
        if (payload != record) {
            throw std::invalid_argument("The saved exercise belongs to another question.");
        }
    }
    std::string fin = native.value("finish_reason", "");
    if (native.value("id", "").empty() || !teacher_valid_meter(native) ||
        native.value("teacher_identity", json()) != teacher_config() ||
        (fin != "eos" && fin != "stop")) {
        throw std::invalid_argument("Missing complete, metered evidence for " + name);
    }
    json val = schema
        ? (native.contains("structured") && !native["structured"].is_null()
               ? native["structured"]
               : json::parse(native.at("answer").get<std::string>()))
        : native.at("answer");
    return {native.at("id").get<std::string>(), val};
}

std::pair<std::string, json> annotate(const fs::path &folder, const std::string &question) {
    const std::string instruction =
        "Read the whole question. Identify the precise roles of its three numerical "
        "inputs in order of appearance. Give each a distinct short descriptive label "
        "using only letters and spaces. Include names when needed. "
        "Give the requested physical unit as a single word. "
        "Verbatim quote a short decisive condition that changes the calculation "
        "if reversed. Supply its opposite as a short natural replacement clause. "
        "Report unclear if the goal, scope, assumptions or meanings are ambiguous.";
    json s = schema_obj({
        {"first", {{"type", "string"}}},
        {"second", {{"type", "string"}}},
        {"third", {{"type", "string"}}},
        {"unit", {{"type", "string"}}},
        {"condition", {{"type", "string"}}},
        {"opposite", {{"type", "string"}}},
        {"judgment", {{"type", "string"}, {"enum", json::array({"clear", "unclear"})}}}
    });
    return teacher_call(folder, "annotation", instruction, question, s);
}

json parse_solve_answer(const std::string &uid, const std::string &tag,
                        const std::string &text, const std::string &raw_answer) {
    std::string cleaned = trim_ws(replace_all(raw_answer, "**", ""));
    // Collapse exact repeated terminal marker: (RESULT = -?[0-9]{1,13} [a-z]+)\s*\1$
    {
        static const std::regex rep_re(R"((RESULT = -?[0-9]{1,13} [a-z]+)\s*\1$)");
        cleaned = std::regex_replace(cleaned, rep_re, "$1");
    }
    // rstrip each line
    {
        std::vector<std::string> lines;
        std::istringstream iss(cleaned);
        std::string ln;
        while (std::getline(iss, ln)) lines.push_back(rtrim_ws(ln));
        cleaned = join_vec(lines, "\n");
    }
    if (cleaned.size() % 2 == 0) {
        size_t mid = cleaned.size() / 2;
        if (cleaned.substr(0, mid) == cleaned.substr(mid)) {
            cleaned = cleaned.substr(0, mid);
        }
    }
    if (tag == "ambiguous") {
        static const std::regex split_re(R"(\bRESULT\s*=\s*)");
        std::vector<std::string> parts;
        std::sregex_token_iterator it(cleaned.begin(), cleaned.end(), split_re, -1), end;
        for (; it != end; ++it) parts.push_back(it->str());
        if (parts.size() == 2) {
            static const std::regex alt_re(R"(^(-?[0-9]{1,13}) ([a-z]+) or (-?[0-9]{1,13}) ([a-z]+)\.?$)");
            std::smatch m;
            if (std::regex_match(parts[1], m, alt_re)) {
                return json{
                    {"id", uid},
                    {"prompt", text},
                    {"value", nullptr},
                    {"unit", nullptr},
                    {"alternatives", json::array({
                        json::array({std::stoll(m[1].str()), m[2].str()}),
                        json::array({std::stoll(m[3].str()), m[4].str()})
                    })}
                };
            }
        }
    }
    static const std::regex last_re(
        R"((?:^|\n)\s*RESULT\s*=\s*(?:(-?[0-9]{1,13})\s+([A-Za-z]+)|UNSPECIFIED)\.?\s*$)",
        std::regex::icase);
    static const std::regex count_re(R"(\bRESULT\s*=)", std::regex::icase);
    int res_count = static_cast<int>(std::distance(
        std::sregex_iterator(cleaned.begin(), cleaned.end(), count_re),
        std::sregex_iterator()));
    std::smatch m;
    if (!std::regex_search(cleaned, m, last_re) || res_count != 1) {
        throw std::invalid_argument("The independent answer did not end in one result for " + tag);
    }
    if (!m[1].matched) {
        return json{{"id", uid}, {"prompt", text}, {"unit", nullptr}, {"value", nullptr}};
    }
    return json{{"id", uid}, {"prompt", text}, {"unit", ascii_lower(m[2].str())}, {"value", std::stoll(m[1].str())}};
}

json solve(const fs::path &folder, const std::string &tag, const std::string &text) {
    const std::string instruction =
        "Solve the whole question independently. Show a short calculation. End with "
        "a separate line RESULT = <integer> <unit> if all information suffices "
        "for one exact answer. If information is missing or incompatible, end "
        "with RESULT = UNSPECIFIED. Never assume omitted conditions.";
    auto [uid, ans] = teacher_call(folder, tag, instruction, text);
    return parse_solve_answer(uid, tag, text, ans.get<std::string>());
}

std::pair<std::string, std::string> polarity(const std::string &question, const json &proposal) {
    static const std::regex cond_re(R"(^[A-Za-z][A-Za-z ,'-]{2,79}$)");
    std::string c1 = proposal.at("condition").get<std::string>();
    std::string c2 = proposal.at("opposite").get<std::string>();
    if (!std::regex_match(c1, cond_re) || !std::regex_match(c2, cond_re)) {
        throw std::invalid_argument("Unsupported condition label.");
    }
    auto count_sub = [](const std::string &s, const std::string &sub) {
        int cnt = 0;
        size_t pos = 0;
        while ((pos = s.find(sub, pos)) != std::string::npos) {
            ++cnt;
            pos += sub.size();
        }
        return cnt;
    };
    std::string yes = c1, no = c2;
    if (count_sub(question, yes) == 0) std::swap(yes, no);
    if (count_sub(question, yes) != 1 || count_sub(question, no) != 0) {
        throw std::invalid_argument("Condition is not grounded uniquely.");
    }
    return {yes, no};
}

std::pair<std::string, std::pair<std::string, std::string>>
goal_pair(const fs::path &folder, const std::string &prompt) {
    const std::string system =
        "Rewrite JUST this final question. If it requests a SUM, ask for the "
        "ABSOLUTE DIFFERENCE instead. If it requests the DIFFERENCE, ask for "
        "the SUM instead. Change as few words as possible. Preserve all "
        "subjects and numbers. Do not answer.";
    size_t dot = prompt.rfind('.');
    std::string end = trim_ws(dot == std::string::npos ? prompt : prompt.substr(dot + 1));
    if (end.empty() || end.size() > 240) {
        throw std::invalid_argument("No short goal anchored in the prompt.");
    }
    auto [uid, ans] = teacher_call(folder, "goal-revision", system, end,
                                   schema_obj({{"question", {{"type", "string"}}}}));
    auto left = split_ws(end);
    auto right = split_ws(ans.at("question").get<std::string>());
    while (!left.empty() && !right.empty() && left.back() == right.back()) {
        left.pop_back();
        right.pop_back();
    }
    size_t pref = 0;
    while (pref < left.size() && pref < right.size() && left[pref] == right[pref]) ++pref;
    left.erase(left.begin(), left.begin() + static_cast<std::ptrdiff_t>(pref));
    right.erase(right.begin(), right.begin() + static_cast<std::ptrdiff_t>(pref));
    return {uid, polarity(prompt, {{"condition", join_vec(left, " ")}, {"opposite", join_vec(right, " ")}})};
}

json contrast(const fs::path &folder, const std::string &question,
              const std::string &yes, const std::string &no) {
    std::string unknown = replace_all(question, yes, yes + " or " + no + " (which one is unknown)");
    return solve(folder, "ambiguous", unknown);
}

bool foreground(int64_t value, const std::set<std::string> &unit_set, const std::string &answer) {
    std::string written = normalize_unicode_minus(replace_all(answer, "**", ""));
    std::optional<int64_t> last_val;
    // Scan (-?[0-9]{1,13})\s+(unit)\b with lookbehind (?<![\d.])
    size_t i = 0;
    while (i < written.size()) {
        bool neg = false;
        size_t start = i;
        if (written[i] == '-' && i + 1 < written.size() && is_ascii_digit_ch(written[i + 1])) {
            neg = true;
            ++i;
        }
        if (is_ascii_digit_ch(written[i])) {
            bool prev_bad = (start > 0 && (is_ascii_digit_ch(written[start - 1]) || written[start - 1] == '.'));
            size_t d_start = i;
            while (i < written.size() && is_ascii_digit_ch(written[i])) ++i;
            size_t d_len = i - d_start;
            if (!prev_bad && d_len >= 1 && d_len <= 13) {
                size_t ws = i;
                while (ws < written.size() && is_ascii_space_ch(written[ws])) ++ws;
                if (ws > i) {
                    for (const auto &u : unit_set) {
                        if (written.compare(ws, u.size(), u) == 0) {
                            size_t after = ws + u.size();
                            if (after == written.size() || !is_ascii_word_ch(written[after])) {
                                int64_t v = std::stoll(written.substr(start, i - start));
                                last_val = v;
                                break;
                            }
                        }
                    }
                }
            }
            (void)neg;
        } else {
            ++i;
        }
    }
    return last_val.has_value() && *last_val == value;
}

constexpr std::array<std::array<int64_t, 3>, 6> kWitnesses = {{
    {8, 3, 2}, {2, 3, 2}, {8, 6, 2}, {8, 3, 5}, {7, 7, 3}, {1, 9, 4}
}};

json verify_frame(const fs::path &store_dir, const std::string &question, bool change_goal) {
    auto parsed = parse(question);
    if (!parsed) throw std::invalid_argument("Unparseable three-port question.");
    fs::path folder = teacher_dir(store_dir, question);
    ensure_dir(folder);
    auto [uid, a] = annotate(folder, question);
    std::vector<std::string> labels = {
        a.at("first").get<std::string>(),
        a.at("second").get<std::string>(),
        a.at("third").get<std::string>()
    };
    std::string unit = a.at("unit").get<std::string>();
    bool unit_ok = (unit == parsed->forms.first || unit == parsed->forms.second);
    if (a.value("judgment", "") != "clear" || !labels_ok(labels) || !unit_ok) {
        throw std::invalid_argument("No distinct, ordered roles and unit.");
    }
    json goal_id = nullptr;
    std::string condition, opposite;
    if (change_goal) {
        auto [gid, pair] = goal_pair(folder, question);
        goal_id = gid;
        condition = pair.first;
        opposite = pair.second;
    } else {
        auto pair = polarity(question, a);
        condition = pair.first;
        opposite = pair.second;
    }
    std::vector<std::pair<std::string, std::string>> exercises = {{"independent", question}};
    for (size_t i = 0; i < kWitnesses.size(); ++i) {
        exercises.push_back({"probe" + std::to_string(i), substitute(question, kWitnesses[i])});
    }
    json tests = json::array();
    for (const auto &[tag, text] : exercises) {
        json ans = solve(folder, tag, text);
        auto tp = parse(text);
        std::string au = ans.contains("unit") && ans["unit"].is_string() ? ans["unit"].get<std::string>() : "";
        if (!tp || tp->key != parsed->key || (au != parsed->forms.first && au != parsed->forms.second)) {
            throw std::invalid_argument("Unit or context mismatch in " + tag);
        }
        tests.push_back(ans);
    }
    json fit_probes = json::array();
    for (size_t i = 0; i + 1 < tests.size(); ++i) fit_probes.push_back(tests[i]);
    auto cands = infer(parsed->order, fit_probes);
    if (cands.size() != 1) {
        throw std::invalid_argument("The independent observations do not identify one procedure.");
    }
    const Bytes &code = cands[0];
    auto last_p = parse(tests.back().at("prompt").get<std::string>());
    if (!last_p || evaluate_ports(code, last_p->ports) != tests.back().at("value").get<int64_t>()) {
        throw std::invalid_argument("The unused numerical challenge disagrees.");
    }
    return json{
        {"prompt", question},
        {"annotation", uid},
        {"condition", condition},
        {"opposite", opposite},
        {"goal_id", goal_id},
        {"contract", parsed->key},
        {"unit", parsed->forms.first},
        {"labels", labels},
        {"code", to_hex(code.data(), code.size())},
        {"tests", tests}
    };
}

bool same_labels(const json &first, const json &second, const Parsed &parsed) {
    const auto &l1 = first.at("labels");
    const auto &l2 = second.at("labels");
    for (int i = 0; i < 3; ++i) {
        std::string left = l1[i].get<std::string>();
        std::string right = l2[i].get<std::string>();
        if (left == right) continue;
        std::string lit = parsed.ports[i].unit;
        auto wl = split_ws(left);
        auto wr = split_ws(right);
        if (i != parsed.order[2] ||
            std::find(wl.begin(), wl.end(), lit) == wl.end() ||
            std::find(wr.begin(), wr.end(), lit) == wr.end()) {
            return false;
        }
    }
    return true;
}

std::optional<json> serve(const fs::path &store_dir, const std::string &prompt) {
    auto candidate = parse(prompt);
    if (!candidate) return std::nullopt;
    StoreHandle store(store_dir);
    auto rec = store.lookup_execution(candidate->key);
    if (!rec || !rec->contains("program") || !(*rec)["program"].is_array()) return std::nullopt;
    const json &lang = (*rec)["program"];
    if (lang.size() != 6 || lang[0] != kVersion || lang[2] != candidate->forms.first) {
        return std::nullopt;
    }
    std::vector<std::string> labels;
    for (int i = 3; i < 6; ++i) {
        if (!lang[i].is_string()) return std::nullopt;
        labels.push_back(lang[i].get<std::string>());
    }
    if (!labels_ok(labels)) return std::nullopt;
    try {
        Bytes code;
        if (!lang[1].is_string() || !from_hex(lang[1].get<std::string>(), code)) return std::nullopt;
        auto progs = programs(candidate->order);
        if (std::find(progs.begin(), progs.end(), code) == progs.end()) return std::nullopt;
        json dest = graph_key(code);
        auto proc_rec = store.lookup_execution(dest);
        if (!proc_rec || !proc_rec->contains("program")) return std::nullopt;
        json expected_proc = json::array({kVersion, to_hex(code.data(), code.size())});
        if ((*proc_rec)["program"] != expected_proc) return std::nullopt;
        int64_t output = evaluate_ports(code, candidate->ports);
        json roles = json::object();
        const char letters[3] = {'a', 'b', 'c'};
        for (int i = 0; i < 3; ++i) {
            roles[std::string(1, letters[i])] = {
                {"label", labels[i]},
                {"start", candidate->ports[i].start},
                {"end", candidate->ports[i].end},
                {"value", candidate->ports[i].value},
                {"unit", candidate->ports[i].unit}
            };
        }
        std::string unit = (std::llabs(output) != 1) ? candidate->forms.second : candidate->forms.first;
        std::string key_cid = contract_id_cpp(candidate->key);
        return json{
            {"route", "moc"},
            {"accepted", true},
            {"variant", "three_port_expression"},
            {"answer", std::to_string(output) + " " + unit},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"program", expected_proc},
            {"bindings", roles},
            {"contract_id", key_cid},
            {"admission", {
                {"decision", "hit"},
                {"label", "Three inputs match an independently checked reading"},
                {"status", "ok"},
                {"contract", candidate->key},
                {"receipt_contract_id", key_cid}
            }},
            {"stage", {
                {"name", "three_port_expression"},
                {"label", "Read three quantities and evaluate the learned equation"},
                {"status", "ok"},
                {"detail", {
                    {"roles", roles},
                    {"output", output},
                    {"unit", unit},
                    {"postfix", to_hex(code.data(), code.size())},
                    {"graph_contract_id", contract_id_cpp(dest)}
                }}
            }}
        };
    } catch (...) {
        return std::nullopt;
    }
}

std::optional<json> qualify(const fs::path &store_dir, const json &item, const std::string &guess) {
    std::string source = item.value("prompt", "");
    auto parsed = parse(source);
    std::string fin = item.value("teacher_finish", "");
    if (!parsed || item.value("image_present", false) || item.value("teacher_id", "").empty() ||
        (fin != "eos" && fin != "stop")) {
        return std::nullopt;
    }
    StoreHandle store(store_dir);
    if (store.lookup_execution(parsed->key)) return std::nullopt;
    json config = teacher_config();
    std::string cfg_adapter = config.value("adapter", "");
    if (item.value("teacher_adapter", cfg_adapter) != cfg_adapter) return std::nullopt;
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != config) {
        return std::nullopt;
    }
    fs::path folder = teacher_dir(store.dir, source);
    ensure_dir(folder);
    FileLock lock(folder.parent_path() / "acquisition.lock", true);

    std::vector<json> frames;
    json unclear;
    struct Plan { json dest; json numeric; json key; json lang; };
    std::vector<Plan> plans;
    try {
        auto [_, proposal] = annotate(folder, source);
        bool change_goal = false;
        std::string yes, no;
        try {
            auto p = polarity(source, proposal);
            yes = p.first;
            no = p.second;
        } catch (...) {
            auto [__, p] = goal_pair(folder, source);
            yes = p.first;
            no = p.second;
            change_goal = true;
        }
        std::string other = replace_all(source, yes, no);
        auto rev = parse(other);
        if (!rev || parsed->key == rev->key || parsed->order != rev->order || parsed->forms != rev->forms) {
            throw std::invalid_argument("The counterfactual changed the inputs instead of the condition.");
        }
        json first = verify_frame(store.dir, source, change_goal);
        int64_t y = first["tests"][0].at("value").get<int64_t>();
        std::set<std::string> form_set{parsed->forms.first, parsed->forms.second};
        if (!foreground(y, form_set, item.value("teacher_answer", ""))) {
            throw std::invalid_argument("The displayed answer did not confirm the independent result.");
        }
        json second = verify_frame(store.dir, other, change_goal);
        if (first["code"] == second["code"] || !same_labels(first, second, *parsed)) {
            throw std::invalid_argument("The changed premise did not isolate one alternative.");
        }
        if (second["condition"] != no || second["opposite"] != yes) {
            throw std::invalid_argument("The teacher did not independently confirm the inverse premise.");
        }
        int64_t z = second["tests"][0].at("value").get<int64_t>();
        if (y == z) throw std::invalid_argument("The original quantities do not separate the conditions.");
        unclear = contrast(folder, source, yes, no);
        if (!unclear["value"].is_null()) {
            throw std::invalid_argument("A missing condition produced a definite answer.");
        }
        if (unclear.contains("alternatives") && unclear["alternatives"].is_array() && !unclear["alternatives"].empty()) {
            std::set<int64_t> alt_vals;
            bool units_ok = true;
            for (const auto &pair : unclear["alternatives"]) {
                alt_vals.insert(pair[0].get<int64_t>());
                if (!form_set.count(pair[1].get<std::string>())) units_ok = false;
            }
            if (alt_vals != std::set<int64_t>{y, z} || !units_ok) {
                throw std::invalid_argument("The alternatives do not agree with the two readings.");
            }
        }
        frames = {first, second};
        for (const auto &frame : frames) {
            Bytes code;
            from_hex(frame["code"].get<std::string>(), code);
            json dest = graph_key(code);
            json lang = json::array({kVersion, frame["code"], frame["unit"]});
            for (const auto &lbl : frame["labels"]) lang.push_back(lbl);
            json num = json::array({kVersion, frame["code"]});
            plans.push_back({dest, num, frame["contract"], lang});
            for (const auto &[k, expected] : std::vector<std::pair<json, json>>{{dest, num}, {frame["contract"], lang}}) {
                auto cur = store.lookup_execution(k);
                if (cur && (*cur)["program"] != expected) {
                    throw std::invalid_argument("A lesson conflicts with an earlier record.");
                }
            }
        }
    } catch (const std::exception &err) {
        return json{{"decision", "withheld"}, {"proposed_domain", guess}, {"rules", json::array()}, {"reason", err.what()}};
    }
    json evidence = {
        {"teacher_request_id", item.at("teacher_id")},
        {"evidence", folder.filename().string()},
        {"validation", "dimensional compatibility, swapped premise, independent input changes and ambiguity"}
    };
    save_json_atomic(folder / "lesson.json", {
        {"origin", evidence}, {"teacher", config}, {"frames", frames},
        {"ambiguous", unclear}, {"original_visible_answer", item.value("teacher_answer", "")}
    });
    for (auto it = plans.rbegin(); it != plans.rend(); ++it) {
        if (!store.lookup_execution(it->dest)) store.admit(it->dest, it->numeric, evidence);
        store.remember_link(it->key, "evaluate", it->dest, "a,b,c", "quantity");
        if (!store.lookup_execution(it->key)) store.admit(it->key, it->lang, evidence);
    }
    return json{
        {"decision", "admitted"},
        {"proposed_domain", guess},
        {"rules", json::array()},
        {"frames", frames.size()},
        {"contract_id", contract_id_cpp(plans[0].key)},
        {"component", contract_id_cpp(plans[0].dest)},
        {"reason", "Learned two distinct three-input relations and checked the ambiguous reading."}
    };
}

} // namespace three_port

/* ============================================================================
 * 3. RATE ALIAS (moc_rate_alias.py)
 * ============================================================================ */

namespace rate_alias {

constexpr const char *kSchema = "common-rate-alias.v1";

struct Shaped {
    json key;
    std::vector<three_port::Port> ports;
    std::array<int, 3> order{0, 1, 2};
    std::string base;
};

std::optional<Shaped> shape(const std::string &prompt) {
    if (prompt.empty()) return std::nullopt;
    std::string rtrimmed = rtrim_ws(prompt);
    if (rtrimmed.empty() || rtrimmed.back() != '?') return std::nullopt;
    if (std::count(prompt.begin(), prompt.end(), '?') != 1) return std::nullopt;
    if (!three_port::valid_alphabet(prompt)) return std::nullopt;
    if (two_port::count_digit_runs(prompt) != 3) return std::nullopt;
    if (three_port::parse(prompt).has_value()) return std::nullopt;

    static const std::regex expr_re(
        R"(\b([1-9][0-9]{0,5}) +([a-z]{1,20}(?:(?: +per +|/)[a-z]{1,20})?)\b)");
    struct Tok { size_t m_start; size_t num_start; size_t num_end; size_t u_start; size_t u_end; std::string num; std::string u; };
    std::vector<Tok> toks;
    for (auto it = std::sregex_iterator(prompt.begin(), prompt.end(), expr_re);
         it != std::sregex_iterator(); ++it) {
        const auto &m = *it;
        size_t ms = static_cast<size_t>(m.position());
        if (three_port::has_bad_prefix_punct(prompt, ms)) return std::nullopt;
        toks.push_back({
            ms,
            static_cast<size_t>(m.position(1)),
            static_cast<size_t>(m.position(1) + m.length(1)),
            static_cast<size_t>(m.position(2)),
            static_cast<size_t>(m.position(2) + m.length(2)),
            m[1].str(),
            m[2].str()
        });
    }
    if (toks.size() != 3) return std::nullopt;

    std::vector<three_port::Port> ports;
    std::vector<std::string> words;
    for (int i = 0; i < 3; ++i) {
        bool inherited = (i < 2) &&
            (trim_ws(std::string_view(prompt).substr(toks[i].num_end, toks[i + 1].m_start - toks[i].num_end)) == "and");
        std::string unit = inherited ? toks[i + 1].u : toks[i].u;
        three_port::Port p;
        p.start = toks[i].num_start;
        p.end = toks[i].num_end;
        p.value = std::stoll(toks[i].num);
        p.unit = unit;
        p.literal = toks[i].u;
        p.unit_start = toks[i].u_start;
        p.unit_end = toks[i].u_end;
        p.inherited = inherited;
        ports.push_back(p);
        words.push_back(unit);
    }
    std::set<std::string> uniq(words.begin(), words.end());
    if (uniq.size() != 2) return std::nullopt;
    int scalar = -1;
    for (int i = 0; i < 3; ++i) {
        if (std::count(words.begin(), words.end(), words[i]) == 1) {
            scalar = i;
            break;
        }
    }
    if (scalar < 0) return std::nullopt;
    std::vector<int> rates;
    for (int i = 0; i < 3; ++i) if (i != scalar) rates.push_back(i);
    const std::string &coeff = words[rates[0]];
    if (coeff.size() > 5 && coeff.find('/') == std::string::npos && coeff.find(" per ") == std::string::npos) {
        return std::nullopt;
    }
    const std::string &t = words[scalar];
    if (!is_all_ascii_alpha(t) || t.size() < 2) return std::nullopt;
    std::string base = unit_forms(t).first;
    std::array<int, 3> order = {rates[0], rates[1], scalar};
    std::string layout = prompt;
    for (int i = 2; i >= 0; --i) {
        const auto &col = ports[i];
        size_t extent = col.end;
        std::string rep = "#";
        if (i == scalar) {
            extent = col.unit_end;
            rep += " " + base;
        }
        layout.replace(col.start, extent - col.start, rep);
    }
    json key = three_port::frame_base();
    key["scope"] = kSchema;
    key["form"] = sha256_hex(collapse_ws(layout));
    return Shaped{key, std::move(ports), order, base};
}

std::string change(const std::string &text, const std::array<int64_t, 3> &vec) {
    auto s = shape(text);
    if (!s) throw std::invalid_argument("Unshaped rate alias prompt.");
    std::string out = text;
    for (int idx = 2; idx >= 0; --idx) {
        const auto &col = s->ports[idx];
        int ord_pos = (s->order[0] == idx) ? 0 : (s->order[1] == idx ? 1 : 2);
        int64_t v = vec[ord_pos];
        std::string num = std::to_string(v);
        size_t end = col.end;
        if (idx == s->order[2]) {
            auto f = unit_forms(s->base);
            num += " " + (v != 1 ? f.second : f.first);
            end = col.unit_end;
        }
        out.replace(col.start, end - col.start, num);
    }
    auto check = shape(out);
    if (!check || check->key != s->key) {
        throw std::invalid_argument("Input mutation left the original context.");
    }
    return out;
}

std::string explicit_question(const std::string &text, const std::vector<three_port::Port> &ports,
                              const std::array<int, 3> &order, const std::string &numerator,
                              const std::string &denominator) {
    std::string out = text;
    std::array<int, 2> r_idxs = {order[1], order[0]};
    for (int i : r_idxs) {
        const auto &port = ports[i];
        auto f = unit_forms(numerator);
        std::string lit = (port.value != 1 ? f.second : f.first) + " per " + denominator;
        if (port.inherited) {
            out.insert(port.end, " " + lit);
        } else {
            out.replace(port.unit_start, port.unit_end - port.unit_start, lit);
        }
    }
    return out;
}

std::pair<std::string, json> checked_call(const fs::path &folder, const std::string &tag, const std::string &q) {
    return three_port::teacher_call(
        folder, tag,
        "Answer using the supplied facts alone. If there is a unique "
        "numeric answer, give its exact integer and physical unit. If not, put unknown "
        "for both fields.",
        q, schema_obj({{"value", {{"type", "string"}}}, {"unit", {{"type", "string"}}}}));
}

std::optional<json> serve(const fs::path &store_dir, const std::string &prompt) {
    auto parsed = shape(prompt);
    if (!parsed) return std::nullopt;
    StoreHandle store(store_dir);
    auto rec = store.lookup_execution(parsed->key);
    if (!rec || !rec->contains("program") || !(*rec)["program"].is_array()) return std::nullopt;
    const json &lang = (*rec)["program"];
    if (lang.size() != 6 || lang[0] != three_port::kVersion || !lang[2].is_string()) return std::nullopt;
    std::string num_unit = lang[2].get<std::string>();
    if (num_unit.size() < 2 || num_unit.size() > 20 || !is_all_ascii_lower(num_unit) ||
        !is_all_ascii_alpha(num_unit) || num_unit == parsed->base) {
        return std::nullopt;
    }
    std::vector<std::string> labels;
    for (int i = 3; i < 6; ++i) {
        if (!lang[i].is_string()) return std::nullopt;
        labels.push_back(lang[i].get<std::string>());
    }
    if (!three_port::labels_ok(labels)) return std::nullopt;
    try {
        Bytes code;
        if (!lang[1].is_string() || !from_hex(lang[1].get<std::string>(), code)) return std::nullopt;
        auto progs = three_port::programs(parsed->order);
        if (std::find(progs.begin(), progs.end(), code) == progs.end()) return std::nullopt;
        json target = three_port::graph_key(code);
        auto proc_rec = store.lookup_execution(target);
        json expected_proc = json::array({three_port::kVersion, to_hex(code.data(), code.size())});
        if (!proc_rec || (*proc_rec)["program"] != expected_proc) return std::nullopt;
        int64_t y = three_port::evaluate_ports(code, parsed->ports);
        json roles = json::object();
        const char letters[3] = {'a', 'b', 'c'};
        for (int i = 0; i < 3; ++i) {
            const auto &p = parsed->ports[i];
            roles[std::string(1, letters[i])] = {
                {"label", labels[i]}, {"start", p.start}, {"end", p.end},
                {"value", p.value}, {"unit", p.unit}, {"literal", p.literal},
                {"unit_start", p.unit_start}, {"unit_end", p.unit_end}, {"inherited", p.inherited}
            };
        }
        auto forms = unit_forms(num_unit);
        std::string ans_unit = (std::llabs(y) != 1) ? forms.second : forms.first;
        std::string key_cid = contract_id_cpp(parsed->key);
        return json{
            {"route", "moc"},
            {"accepted", true},
            {"variant", "three_port_expression"},
            {"answer", std::to_string(y) + " " + ans_unit},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"program", expected_proc},
            {"bindings", roles},
            {"contract_id", key_cid},
            {"admission", {
                {"decision", "hit"},
                {"label", "Verified quantity roles and rate units"},
                {"status", "ok"},
                {"contract", parsed->key},
                {"receipt_contract_id", key_cid}
            }},
            {"stage", {
                {"name", "three_port_expression"},
                {"label", "Apply an existing graph through newly taught unit notation"},
                {"status", "ok"},
                {"detail", {
                    {"roles", roles}, {"output", y}, {"unit", ans_unit},
                    {"postfix", to_hex(code.data(), code.size())},
                    {"graph_contract_id", contract_id_cpp(target)}
                }}
            }}
        };
    } catch (...) {
        return std::nullopt;
    }
}

std::optional<json> qualify(const fs::path &store_dir, const json &item, const std::string &guess) {
    std::string q = item.value("prompt", "");
    auto parsed = shape(q);
    std::string fin = item.value("teacher_finish", "");
    if (!parsed || item.value("image_present", false) || item.value("teacher_id", "").empty() ||
        (fin != "eos" && fin != "stop")) {
        return std::nullopt;
    }
    StoreHandle store(store_dir);
    if (store.lookup_execution(parsed->key)) return std::nullopt;
    bool has_any_graph = false;
    for (const auto &code : three_port::programs(parsed->order)) {
        if (store.lookup_execution(three_port::graph_key(code))) {
            has_any_graph = true;
            break;
        }
    }
    if (!has_any_graph) return std::nullopt;
    json config = teacher_config();
    std::string cfg_adapter = config.value("adapter", "");
    if (item.value("teacher_adapter", cfg_adapter) != cfg_adapter) return std::nullopt;
    if (item.contains("teacher_identity") && item["teacher_identity"] != config) return std::nullopt;

    fs::path folder = three_port::teacher_dir(store.dir, q);
    ensure_dir(folder);
    FileLock lock(folder.parent_path() / "acquisition.lock", true);
    try {
        std::string expression = parsed->ports[parsed->order[1]].unit;
        json votes = json::object();
        auto [a_id, a] = three_port::annotate(folder, q);
        votes["annotation"] = a_id;
        auto [d_id, scope] = three_port::teacher_call(
            folder, "dimensions",
            "Review the complete question independently. Is this a single scalar result from "
            "two quantities with equally dimensioned rates applied over exactly the same "
            "complete interval? Reject if a start offset, missing condition, exceptional "
            "value, further conversion, explanation request, or unknown initial state matters. "
            "Give the full unabridged unit shared by both numerators, its common abbreviation, "
            "and the full shared denominator unit. Give the decisive words from the source.",
            q,
            schema_obj({
                {"result", {{"type", "string"}, {"enum", json::array({"yes", "no"})}}},
                {"numerator", {{"type", "string"}}},
                {"abbreviation", {{"type", "string"}}},
                {"denominator", {{"type", "string"}}},
                {"decisive", {{"type", "string"}}}
            }));
        votes["context"] = d_id;
        std::string decisive = scope.value("decisive", "");
        auto count_sub = [](const std::string &s, const std::string &sub) {
            if (sub.empty()) return 0;
            int cnt = 0;
            size_t pos = 0;
            while ((pos = s.find(sub, pos)) != std::string::npos) { ++cnt; pos += sub.size(); }
            return cnt;
        };
        if (scope.value("result", "") != "yes" || a.value("judgment", "") != "clear" ||
            decisive.empty() || count_sub(q, decisive) != 1) {
            throw std::invalid_argument("Missing or incomplete relationship.");
        }
        auto [u_id, expanded] = three_port::teacher_call(
            folder, "unit-expansion",
            "Write out the units of this rate in full (DO NOT convert anything). "
            "Which full unit comes BEFORE 'per'? Which full unit comes AFTER 'per'? "
            "What is the one-word abbreviation of just the unit BEFORE 'per'?",
            expression,
            schema_obj({{"before", {{"type", "string"}}}, {"after", {{"type", "string"}}}, {"symbol", {{"type", "string"}}}}));
        votes["unit"] = u_id;
        std::string ub = expanded.value("before", "");
        std::string ua = expanded.value("after", "");
        auto ok_unit = [](const std::string &u) {
            return u.size() >= 2 && u.size() <= 20 && is_all_ascii_alpha(u) && is_all_ascii_lower(u);
        };
        if (!ok_unit(ub) || !ok_unit(ua)) throw std::invalid_argument("Unresolved physical unit.");
        auto names = unit_forms(ub);
        if (names.first == parsed->base || unit_forms(ua).first != parsed->base) {
            throw std::invalid_argument("Incompatible denominator.");
        }
        std::vector<std::string> labels = {
            a.at("first").get<std::string>(), a.at("second").get<std::string>(), a.at("third").get<std::string>()
        };
        if (labels[parsed->order[0]] == labels[parsed->order[1]]) {
            const char tag[3] = {'A', 'B', 'C'};
            labels[parsed->order[0]] += std::string(" ") + tag[parsed->order[0]];
            labels[parsed->order[1]] += std::string(" ") + tag[parsed->order[1]];
        }
        if (!three_port::labels_ok(labels)) throw std::invalid_argument("Unusable role names.");
        std::set<std::string> aliases{names.first, names.second};
        auto slash = expression.find('/');
        if (slash != std::string::npos) aliases.insert(expression.substr(0, slash));
        if (!aliases.count(a.value("unit", ""))) throw std::invalid_argument("Output and numerator units disagree.");
        std::string expanded_q = explicit_question(q, parsed->ports, parsed->order, names.first, parsed->base);
        auto ready = three_port::parse(expanded_q);
        if (!ready || ready->order != parsed->order || ready->forms != names) {
            throw std::invalid_argument("Explicit units do not pass dimensional analysis.");
        }
        auto get_result = [&](const std::string &name, const std::string &text) -> int64_t {
            auto [cid, ans] = checked_call(folder, name, text);
            votes[name] = cid;
            std::string vs = ans.value("value", "");
            std::string us = ans.value("unit", "");
            static const std::regex int_re(R"(^-?[0-9]{1,13}$)");
            if (!std::regex_match(vs, int_re) || !aliases.count(us)) {
                throw std::invalid_argument("Output or unit disagreed in " + name);
            }
            return std::stoll(vs);
        };
        int64_t y = get_result("amount", q);
        if (!three_port::foreground(y, aliases, item.value("teacher_answer", ""))) {
            throw std::invalid_argument("No agreement with the actual visible answer.");
        }
        if (get_result("expanded", expanded_q) != y) {
            throw std::invalid_argument("Expanding abbreviated or inherited units changed the result.");
        }
        std::string bq = "Correction to the story below. It is unknown whether both rates applied throughout the whole interval.\n" + q;
        auto [p_id, unres] = checked_call(folder, "partial", bq);
        votes["partial"] = p_id;
        if (unres != json{{"value", "unknown"}, {"unit", "unknown"}}) {
            throw std::invalid_argument("A missing exposure condition was ignored.");
        }
        std::vector<Bytes> cands;
        for (const auto &code : three_port::programs(parsed->order)) {
            if (three_port::evaluate_ports(code, parsed->ports) == y) cands.push_back(code);
        }
        for (size_t i = 0; i < three_port::kWitnesses.size(); ++i) {
            std::string text = change(q, three_port::kWitnesses[i]);
            int64_t alt = get_result("contrast" + std::to_string(i), text);
            if (i == three_port::kWitnesses.size() - 1 && cands.size() != 1) {
                throw std::invalid_argument("Ambiguous program before final trial.");
            }
            auto sh = shape(text);
            std::vector<Bytes> next_cands;
            for (const auto &code : cands) {
                if (sh && three_port::evaluate_ports(code, sh->ports) == alt) next_cands.push_back(code);
            }
            cands = std::move(next_cands);
            if (cands.empty()) throw std::invalid_argument("Contradictory worked examples.");
        }
        Bytes code = cands[0];
        json target = three_port::graph_key(code);
        auto saved = store.lookup_execution(target);
        json expected_prog = json::array({three_port::kVersion, to_hex(code.data(), code.size())});
        if (!saved || (*saved)["program"] != expected_prog) {
            throw std::invalid_argument("No corresponding signed numerical graph.");
        }
        json statement = json::array({three_port::kVersion, to_hex(code.data(), code.size()),
                                      names.first, labels[0], labels[1], labels[2]});
        json evidence = {
            {"teacher_request_id", item.at("teacher_id")},
            {"evidence", folder.filename().string()},
            {"validation", "verified unit expansion, rate sensitivity, tie, reversal and unknown applicability"}
        };
        save_json_atomic(folder / "alias-proof.json", {
            {"teacher", config}, {"receipt", evidence}, {"contract", parsed->key},
            {"graph", contract_id_cpp(target)}, {"program", statement}, {"votes", votes}
        });
        store.remember_link(parsed->key, "evaluate", target, "a,b,c", "quantity");
        store.admit(parsed->key, statement, evidence);
        return json{
            {"decision", "admitted"}, {"proposed_domain", guess}, {"rules", json::array()},
            {"frames", 1}, {"component", contract_id_cpp(target)},
            {"contract_id", contract_id_cpp(parsed->key)},
            {"reason", "Linked the new quantity wording to an existing three-input procedure."}
        };
    } catch (const std::exception &err) {
        return json{{"decision", "withheld"}, {"proposed_domain", guess}, {"rules", json::array()}, {"reason", err.what()}};
    }
}

} // namespace rate_alias

/* ============================================================================
 * 4. RATE COMPOSITION (moc_rate_composition.py)
 * ============================================================================ */

namespace rate_comp {

constexpr const char *kVersion = "typed-rate-clause-set.v1";
const std::array<std::string, 2> kPostfix = {"0001200222", "0001240222"};
constexpr size_t kMaxGroups = 8;
constexpr size_t kMaxRows = 24;
constexpr size_t kMaxBytes = 200000;
const std::array<std::string, 5> kKeys = {"claim", "goal", "duration", "basis", "unit"};

json comp_key(int generation) {
    return json{
        {"domain", "basic_math"},
        {"operation", "compose_rate_claims"},
        {"policy", kVersion},
        {"generation", generation}
    };
}

std::string normalize_rate(const std::string &surface) {
    auto pos = surface.find(" per ");
    if (pos != std::string::npos) {
        std::string a = surface.substr(0, pos);
        std::string b = surface.substr(pos + 5);
        return unit_forms(a).first + " per " + unit_forms(b).first;
    }
    return surface;
}

struct FramePieces {
    json key;
    std::string claim;
    std::string goal;
    std::string basis;
    std::string duration;
    std::vector<three_port::Port> ports;
};

std::optional<FramePieces> pieces(const std::string &text) {
    json key;
    std::vector<three_port::Port> ports;
    std::array<int, 3> order{};
    if (auto tp = three_port::parse(text)) {
        key = tp->key;
        ports = std::move(tp->ports);
        order = tp->order;
    } else if (auto ra = rate_alias::shape(text)) {
        key = ra->key;
        ports = std::move(ra->ports);
        order = ra->order;
    } else {
        return std::nullopt;
    }
    if (order != std::array<int, 3>{0, 1, 2}) return std::nullopt;
    if (normalize_rate(ports[0].unit) != normalize_rate(ports[1].unit)) return std::nullopt;
    std::string base = unit_forms(ports[2].unit).first;
    std::string normalized = text;
    for (int i = 2; i >= 0; --i) {
        const auto &p = ports[i];
        size_t end = p.end;
        if (!p.inherited) {
            size_t ws = end;
            while (ws < text.size() && text[ws] == ' ') ++ws;
            if (ws == end || text.compare(ws, p.unit.size(), p.unit) != 0) return std::nullopt;
            end = ws + p.unit.size();
        }
        normalized.replace(p.start, end - p.start, "{" + std::to_string(i) + "}");
    }
    if (normalized.find('.') == std::string::npos) return std::nullopt;
    std::string collapsed = collapse_ws(normalized);
    auto dot = collapsed.rfind('.');
    if (dot == std::string::npos) return std::nullopt;
    std::string claim = collapsed.substr(0, dot);
    std::string goal = trim_ws(collapsed.substr(dot + 1));
    if (claim.find("{0}") == std::string::npos || claim.find("{1}") == std::string::npos ||
        goal.find("{2}") == std::string::npos) {
        return std::nullopt;
    }
    return FramePieces{key, claim, goal, normalize_rate(ports[0].unit), base, std::move(ports)};
}

bool safe_question(const json &row, const json &cohort) {
    std::string text = row.at("goal").get<std::string>();
    std::vector<std::string> words;
    size_t i = 0;
    while (i < text.size()) {
        if (is_ascii_alpha_ch(text[i])) {
            size_t j = i;
            while (j < text.size() && is_ascii_alpha_ch(text[j])) ++j;
            words.push_back(text.substr(i, j - i));
            i = j;
        } else {
            ++i;
        }
    }
    if (words.size() > 16) return false;
    bool has_plural = false;
    static const std::set<std::string> kForbidden = {
        "his", "her", "he", "she", "one", "former", "latter", "first", "second", "last"
    };
    for (size_t idx = 0; idx < words.size(); ++idx) {
        const auto &w = words[idx];
        if (w == "they" || w == "them") has_plural = true;
        if (idx > 0 && w != ascii_lower(w)) return false;
        if (kForbidden.count(w)) return false;
    }
    if (!has_plural) return false;
    std::set<std::string> blocked;
    for (const auto &peer : cohort) {
        const auto &names = peer.at("names");
        for (int k = 0; k < 2 && k < static_cast<int>(names.size()); ++k) {
            for (const auto &w : split_ws(names[k].get<std::string>())) {
                if (w.size() > 1) blocked.insert(ascii_lower(w));
            }
        }
        auto uf = unit_forms(peer.at("unit").get<std::string>());
        blocked.insert(uf.first);
        blocked.insert(uf.second);
        auto df = unit_forms(peer.at("duration").get<std::string>());
        blocked.insert(df.first);
        blocked.insert(df.second);
        std::string basis = peer.at("basis").get<std::string>();
        auto sl = basis.find('/');
        blocked.insert(sl == std::string::npos ? basis : basis.substr(0, sl));
    }
    for (const auto &w : words) {
        if (blocked.count(ascii_lower(w))) return false;
    }
    return true;
}

bool validate_group(const json &group) {
    if (!group.is_array() || group.size() < 3 || group.size() > kMaxRows) return false;
    std::set<std::string> seed_codes;
    seed_codes.insert(group[0].value("code", ""));
    seed_codes.insert(group[1].value("code", ""));
    if (seed_codes != std::set<std::string>{kPostfix[0], kPostfix[1]} ||
        group[0].value("goal", "") != group[1].value("goal", "")) {
        return false;
    }
    std::set<std::string> durations;
    std::set<std::string> sources;
    for (const auto &r : group) {
        durations.insert(r.value("duration", ""));
        sources.insert(r.value("source", ""));
    }
    if (durations.size() != 1 || sources.size() != group.size()) return false;
    auto ok_u = [](const std::string &u) {
        return u.size() >= 2 && u.size() <= 20 && is_all_ascii_alpha(u) && is_all_ascii_lower(u);
    };
    for (const auto &row : group) {
        std::string code = row.value("code", "");
        if (code != kPostfix[0] && code != kPostfix[1]) return false;
        if (!row.contains("names") || !row["names"].is_array() || row["names"].size() != 3) return false;
        std::vector<std::string> names;
        for (const auto &n : row["names"]) {
            if (!n.is_string()) return false;
            names.push_back(n.get<std::string>());
        }
        if (!three_port::labels_ok(names)) return false;
        if (!safe_question(row, group)) return false;
        std::string claim = row.value("claim", "");
        std::string goal = row.value("goal", "");
        static const std::regex ph_re(R"(\{[01]\})");
        int ph_cnt = static_cast<int>(std::distance(
            std::sregex_iterator(claim.begin(), claim.end(), ph_re), std::sregex_iterator()));
        int g_cnt = 0;
        for (size_t p = 0; (p = goal.find("{2}", p)) != std::string::npos; p += 3) ++g_cnt;
        if (ph_cnt != 2 || g_cnt != 1) return false;
        std::string unit = row.value("unit", "");
        std::string dur = row.value("duration", "");
        if (!ok_u(unit) || !ok_u(dur) || unit == dur) return false;
        for (const auto &peer : group) {
            if (peer.value("basis", "") == row.value("basis", "") && peer.value("unit", "") != unit) {
                return false;
            }
            if (peer.value("claim", "") == claim &&
                (peer.value("code", "") != code || peer.at("names") != row.at("names"))) {
                return false;
            }
        }
    }
    return true;
}

std::string encode_groups(const json &groups) {
    if (!groups.is_array() || groups.empty() || groups.size() > kMaxGroups) {
        throw std::invalid_argument("Unsupported rate groups.");
    }
    Bytes out;
    out.push_back(static_cast<uint8_t>(groups.size()));
    for (const auto &group : groups) {
        if (!validate_group(group)) throw std::invalid_argument("Invalid clause group.");
        out.push_back(static_cast<uint8_t>(group.size()));
        for (const auto &row : group) {
            Bytes src, code;
            if (!from_hex(row.at("source").get<std::string>(), src) || src.size() != 32) {
                throw std::invalid_argument("Invalid contract ID.");
            }
            if (!from_hex(row.at("code").get<std::string>(), code) || code.size() != 5) {
                throw std::invalid_argument("Invalid code.");
            }
            out.insert(out.end(), src.begin(), src.end());
            out.insert(out.end(), code.begin(), code.end());
            std::vector<std::string> fields;
            for (const auto &k : kKeys) fields.push_back(row.at(k).get<std::string>());
            for (const auto &n : row.at("names")) fields.push_back(n.get<std::string>());
            for (const auto &v : fields) {
                if (v.empty() || v.size() > 768) throw std::invalid_argument("Invalid clause length.");
                for (unsigned char c : v) {
                    if (c >= 0x80) throw std::invalid_argument("Non-ASCII clause.");
                }
                uint16_t len = static_cast<uint16_t>(v.size());
                out.push_back(static_cast<uint8_t>(len & 0xFF));
                out.push_back(static_cast<uint8_t>((len >> 8) & 0xFF));
                out.insert(out.end(), v.begin(), v.end());
            }
        }
    }
    if (out.size() > kMaxBytes) throw std::invalid_argument("Certificate exceeds the size budget.");
    Bytes comp = zlib_compress_9(out.data(), out.size());
    return b85_encode(comp.data(), comp.size());
}

json decode_groups(const std::string &text) {
    if (text.empty() || text.size() > kMaxBytes * 2) {
        throw std::invalid_argument("Invalid rate certificate.");
    }
    Bytes comp = b85_decode(text);
    Bytes raw = zlib_decompress_exact(comp.data(), comp.size(), kMaxBytes);
    size_t i = 0;
    auto take = [&](size_t n) -> const uint8_t * {
        if (i + n > raw.size()) throw std::invalid_argument("Incomplete certificate.");
        const uint8_t *p = raw.data() + i;
        i += n;
        return p;
    };
    auto read_str = [&]() -> std::string {
        const uint8_t *lp = take(2);
        uint16_t n = static_cast<uint16_t>(lp[0] | (static_cast<uint16_t>(lp[1]) << 8));
        if (n == 0 || n > 768) throw std::invalid_argument("Invalid clause length.");
        const uint8_t *sp = take(n);
        for (uint16_t k = 0; k < n; ++k) {
            if (sp[k] >= 0x80) throw std::invalid_argument("Invalid ASCII clause.");
        }
        return std::string(reinterpret_cast<const char *>(sp), n);
    };
    uint8_t size = take(1)[0];
    if (size < 1 || size > kMaxGroups) throw std::invalid_argument("Invalid group count.");
    json groups = json::array();
    for (uint8_t g = 0; g < size; ++g) {
        uint8_t length = take(1)[0];
        if (length < 3 || length > kMaxRows) throw std::invalid_argument("Invalid clause count.");
        json rows = json::array();
        for (uint8_t r = 0; r < length; ++r) {
            const uint8_t *hdr = take(37);
            std::string src = to_hex(hdr, 32);
            std::string code = to_hex(hdr + 32, 5);
            json row = json::object();
            for (const auto &k : kKeys) row[k] = read_str();
            row["source"] = src;
            row["code"] = code;
            row["names"] = json::array({read_str(), read_str(), read_str()});
            rows.push_back(std::move(row));
        }
        if (!validate_group(rows)) throw std::invalid_argument("Incompatible clauses.");
        groups.push_back(std::move(rows));
    }
    if (i != raw.size()) throw std::invalid_argument("Extra data.");
    return groups;
}

bool live_row(StoreHandle &store, const json &row) {
    std::string code_hex = row.value("code", "");
    if (code_hex != kPostfix[0] && code_hex != kPostfix[1]) return false;
    std::vector<std::string> names;
    if (!row.contains("names") || !row["names"].is_array() || row["names"].size() != 3) return false;
    for (const auto &n : row["names"]) names.push_back(n.get<std::string>());
    if (!three_port::labels_ok(names)) return false;
    Bytes code;
    if (!from_hex(code_hex, code)) return false;
    auto proc = store.lookup_execution(three_port::graph_key(code));
    auto rec = store.lookup_execution_id(row.at("source").get<std::string>());
    json exp_proc = json::array({three_port::kVersion, code_hex});
    json exp_rec = json::array({three_port::kVersion, code_hex, row.at("unit"), names[0], names[1], names[2]});
    return proc && (*proc)["program"] == exp_proc && rec && (*rec)["program"] == exp_rec;
}

std::optional<std::pair<json, json>> latest(StoreHandle &store) {
    std::optional<std::pair<json, json>> res;
    for (int gen = 0; gen < 65; ++gen) {
        json ctx = comp_key(gen);
        auto row = store.lookup_execution(ctx);
        if (!row) return res;
        const json &prog = row->at("program");
        if (!prog.is_array() || prog.size() != 2 || prog[0] != kVersion) {
            throw std::invalid_argument("Invalid rate certificate generation.");
        }
        res = {ctx, prog};
    }
    throw std::invalid_argument("Rate certificate generation limit reached.");
}

struct MatchTriple { json statement; json question; json measurement; };

std::optional<MatchTriple> match_groups(StoreHandle &store, const json &groups, const FramePieces &frame) {
    std::vector<MatchTriple> matches;
    for (const auto &rows : groups) {
        if (rows[0].value("duration", "") != frame.duration) continue;
        json readings = json::array(), goals = json::array(), units = json::array();
        for (const auto &r : rows) {
            if (r.value("claim", "") == frame.claim) readings.push_back(r);
            if (r.value("goal", "") == frame.goal) goals.push_back(r);
            if (r.value("basis", "") == frame.basis) units.push_back(r);
        }
        if (readings.empty() || goals.empty() || units.empty()) continue;
        for (const auto &r : rows) {
            if (!live_row(store, r)) return std::nullopt;
        }
        matches.push_back({readings[0], goals[0], units[0]});
    }
    if (matches.size() != 1) return std::nullopt;
    return matches[0];
}

std::optional<json> ground_row(StoreHandle &store, const std::string &text,
                               const json &contract, const json &receipt, const json &expected) {
    auto f = pieces(text);
    if (!f || f->key != contract) return std::nullopt;
    json row = {
        {"claim", f->claim}, {"goal", f->goal}, {"basis", f->basis}, {"duration", f->duration},
        {"source", contract_id_cpp(contract)}, {"code", expected[1]}, {"unit", expected[2]},
        {"names", json::array({expected[3], expected[4], expected[5]})}
    };
    if (!live_row(store, row)) return std::nullopt;
    auto rec = store.lookup(contract);
    if (!rec || (*rec)["program"] != expected || (*rec)["provenance"] != receipt) return std::nullopt;
    return row;
}

json publish(const fs::path &store_dir) {
    StoreHandle store(store_dir);
    fs::path folder = store.dir / kVersion;
    ensure_dir(folder);
    FileLock lock(folder / "release.lock", true);

    fs::path lesson_root = three_port::teacher_dir(store.dir, "").parent_path();
    fs::path evidence_dir = store.dir / kVersion / lesson_root.filename();
    ensure_dir(evidence_dir);

    struct Seed { json rows; std::map<std::string, std::string> cues; json origin; };
    std::vector<Seed> seeds;
    std::vector<json> aliases;
    if (fs::is_directory(lesson_root)) {
        std::vector<fs::path> dirs;
        for (const auto &ent : fs::directory_iterator(lesson_root)) {
            if (ent.is_directory()) dirs.push_back(ent.path());
        }
        std::sort(dirs.begin(), dirs.end());
        for (const auto &d : dirs) {
            fs::path lp = d / "lesson.json";
            if (fs::is_regular_file(lp)) {
                json proof = read_json_file(lp);
                json rows = json::array();
                std::vector<std::string> cues;
                for (const auto &frame : proof.at("frames")) {
                    json exp = json::array({three_port::kVersion, frame["code"], frame["unit"]});
                    for (const auto &lbl : frame["labels"]) exp.push_back(lbl);
                    auto r = ground_row(store, frame["prompt"].get<std::string>(), frame["contract"], proof["origin"], exp);
                    if (r) {
                        rows.push_back(*r);
                        cues.push_back(frame["condition"].get<std::string>());
                    }
                }
                if (rows.size() == 2 && cues[0] != cues[1] &&
                    std::set<std::string>{rows[0]["code"], rows[1]["code"]} == std::set<std::string>{kPostfix[0], kPostfix[1]}) {
                    std::string c0 = rows[0]["claim"].get<std::string>();
                    std::string c1 = rows[1]["claim"].get<std::string>();
                    auto cnt = [](const std::string &s, const std::string &sub) {
                        int n = 0; size_t p = 0;
                        while ((p = s.find(sub, p)) != std::string::npos) { ++n; p += sub.size(); }
                        return n;
                    };
                    if (rows[0]["goal"] == rows[1]["goal"] &&
                        cnt(c0, cues[0]) == 1 && cnt(c1, cues[1]) == 1 &&
                        replace_all(c0, cues[0], cues[1]) == c1) {
                        seeds.push_back({rows, {{cues[0], rows[0]["code"]}, {cues[1], rows[1]["code"]}}, proof["origin"]});
                    }
                }
            }
            fs::path ap = d / "alias-proof.json";
            if (fs::is_regular_file(ap)) {
                json proof = read_json_file(ap);
                json witness = read_json_file(d / "amount.json");
                if (proof["votes"]["amount"] != witness["native"]["id"]) continue;
                auto r = ground_row(store, witness["prompt"].get<std::string>(), proof["contract"], proof["receipt"], proof["program"]);
                if (r) aliases.push_back(*r);
            }
        }
    }
    if (seeds.size() > kMaxGroups) throw std::invalid_argument("Too many incompatible groups.");
    json groups = json::array();
    json checks = json::object();
    std::string teacher;
    for (const auto &seed : seeds) {
        std::set<std::string> units{seed.rows[0]["unit"].get<std::string>(), seed.rows[1]["unit"].get<std::string>()};
        json rows = seed.rows;
        std::vector<json> goals = aliases;
        std::string seed_goal = seed.rows[0]["goal"].get<std::string>();
        std::sort(goals.begin(), goals.end(), [&](const json &a, const json &b) {
            bool da = (a["goal"].get<std::string>() != seed_goal);
            bool db = (b["goal"].get<std::string>() != seed_goal);
            if (da != db) return da < db;
            return a["source"].get<std::string>() < b["source"].get<std::string>();
        });
        for (const auto &row : goals) {
            if (rows.size() == kMaxRows) break;
            if (!live_row(store, row)) throw std::invalid_argument("A supporting contract changed.");
            json trial_cohort = rows;
            trial_cohort.push_back(row);
            if (row["duration"] != seed.rows[0]["duration"] || !safe_question(row, trial_cohort)) continue;
            std::vector<std::string> signs;
            for (const auto &[cue, sign] : seed.cues) {
                if (contains_word_icase(row["claim"].get<std::string>(), cue)) signs.push_back(sign);
            }
            if (!signs.empty() && (signs.size() != 1 || signs[0] != row["code"].get<std::string>())) continue;
            if (row["goal"].get<std::string>() != seed_goal &&
                (signs.empty() || !units.count(row["unit"].get<std::string>()))) continue;
            // Run probes
            std::string amount = unit_forms(row["duration"].get<std::string>()).second;
            std::string rate_text = row["basis"].get<std::string>();
            auto pp = rate_text.find(" per ");
            if (pp != std::string::npos) {
                rate_text = unit_forms(rate_text.substr(0, pp)).second + " per " + rate_text.substr(pp + 5);
            }
            json ids = json::array();
            for (const auto &srow : seed.rows) {
                std::string form = srow["claim"].get<std::string>() + ". " + row["goal"].get<std::string>();
                std::string prompt = replace_all(replace_all(replace_all(form, "{0}", "4 " + rate_text),
                                                             "{1}", "11 " + rate_text),
                                                 "{2}", "5 " + amount);
                auto src = pieces(prompt);
                if (!src) throw std::invalid_argument("Unrecognized cross-check.");
                Bytes scode;
                from_hex(srow["code"].get<std::string>(), scode);
                int64_t expected = three_port::evaluate_ports(scode, src->ports);
                auto [uid, reply] = rate_alias::checked_call(evidence_dir, sha256_hex(prompt), prompt);
                auto uf = unit_forms(row["unit"].get<std::string>());
                std::set<std::string> acc{uf.first, uf.second};
                std::string bs = row["basis"].get<std::string>();
                auto sl = bs.find('/');
                if (sl != std::string::npos) acc.insert(bs.substr(0, sl));
                if (!acc.count(reply.value("unit", "")) || reply.value("value", "") != std::to_string(expected)) {
                    throw std::invalid_argument("Teacher disagreed on a borrowed goal or rate.");
                }
                ids.push_back(uid);
            }
            checks[row["source"].get<std::string>()] = ids;
            units.insert(row["unit"].get<std::string>());
            rows.push_back(row);
        }
        if (rows.size() <= 2) continue;
        if (!validate_group(rows)) throw std::invalid_argument("Incompatible or actor-specific clauses.");
        teacher = seed.origin.at("teacher_request_id").get<std::string>();
        groups.push_back(rows);
    }
    if (groups.empty()) {
        return json{{"decision", "withheld"}, {"reason", "No related, verified statements."}};
    }
    std::string text = encode_groups(groups);
    if (decode_groups(text) != groups) throw std::invalid_argument("Packed rate claims did not round-trip.");
    auto prior = latest(store);
    if (prior) {
        if (text == prior->second[1].get<std::string>()) {
            return json{{"decision", "verified"}, {"contract_id", contract_id_cpp(prior->first)}};
        }
        json old = decode_groups(prior->second[1].get<std::string>());
        for (const auto &p : old) {
            bool covered = false;
            for (const auto &g : groups) {
                bool all_in = true;
                for (const auto &x : p) {
                    bool found = false;
                    for (const auto &gx : g) if (gx == x) { found = true; break; }
                    if (!found) { all_in = false; break; }
                }
                if (all_in) { covered = true; break; }
            }
            if (!covered) throw std::invalid_argument("The new cohort would discard earlier evidence.");
        }
    }
    int generation = prior ? (prior->first["generation"].get<int>() + 1) : 0;
    if (generation > 63) throw std::invalid_argument("Automatic rate certificate budget reached.");
    json contract = comp_key(generation);
    json proof = {
        {"teacher_request_id", teacher},
        {"check_count", static_cast<int>(checks.size()) * 2},
        {"group_count", static_cast<int>(groups.size())},
        {"validation", "Common units and numerical outcomes with the same question applied under opposing conditions."}
    };
    save_json_atomic(folder / ("group-" + std::to_string(generation) + ".json"),
                     {{"groups", groups}, {"checks", checks}, {"proof", proof}});
    for (const auto &term : kPostfix) {
        Bytes bc;
        from_hex(term, bc);
        store.remember_link(contract, "evaluate", three_port::graph_key(bc), "a,b,c", "quantity");
    }
    store.admit(contract, json::array({kVersion, text}), proof);
    return json{
        {"decision", "admitted"},
        {"certificate_bytes", b85_decode(text).size()},
        {"checks", checks},
        {"contract_id", contract_id_cpp(contract)},
        {"generation", generation}
    };
}

std::optional<json> serve(const fs::path &store_dir, const std::string &prompt) {
    auto frame = pieces(prompt);
    if (!frame) return std::nullopt;
    try {
        StoreHandle store(store_dir);
        auto selected = latest(store);
        if (!selected) return std::nullopt;
        const auto &[context, program] = *selected;
        auto groups = decode_groups(program[1].get<std::string>());
        auto matched = match_groups(store, groups, *frame);
        if (!matched) return std::nullopt;
        Bytes code;
        from_hex(matched->statement.at("code").get<std::string>(), code);
        json target = three_port::graph_key(code);
        int64_t output = three_port::evaluate_ports(code, frame->ports);
        auto uf = unit_forms(matched->measurement.at("unit").get<std::string>());
        std::string unit = (output != 1) ? uf.second : uf.first;
        json roles = json::object();
        const char tags[3] = {'a', 'b', 'c'};
        for (int i = 0; i < 3; ++i) {
            const auto &p = frame->ports[i];
            roles[std::string(1, tags[i])] = {
                {"label", matched->statement["names"][i]},
                {"start", p.start}, {"end", p.end}, {"value", p.value}, {"unit", p.unit}
            };
        }
        std::string ctx_cid = contract_id_cpp(context);
        return json{
            {"route", "moc"},
            {"accepted", true},
            {"variant", "three_port_expression"},
            {"answer", std::to_string(output) + " " + unit},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"program", json::array({three_port::kVersion, to_hex(code.data(), code.size())})},
            {"bindings", roles},
            {"contract_id", ctx_cid},
            {"admission", {
                {"decision", "hit"},
                {"label", "Matched complete statement, checked question and rate units"},
                {"status", "ok"},
                {"contract", context},
                {"receipt_contract_id", ctx_cid}
            }},
            {"stage", {
                {"name", "three_port_expression"},
                {"label", "Compose a verified statement, question and unit"},
                {"status", "ok"},
                {"detail", {
                    {"roles", roles}, {"output", output}, {"unit", unit},
                    {"postfix", to_hex(code.data(), code.size())},
                    {"graph_contract_id", contract_id_cpp(target)},
                    {"grounds", {
                        {"claim", matched->statement["source"]},
                        {"goal", matched->question["source"]},
                        {"rate_units", matched->measurement["source"]}
                    }}
                }}
            }}
        };
    } catch (...) {
        return std::nullopt;
    }
}

} // namespace rate_comp

/* ============================================================================
 * 5. INTERVAL BINDING & INDUCTION (moc_interval_binding.py, moc_interval_induction.py)
 * ============================================================================ */

namespace interval {

constexpr const char *kVersion = "duration-remainder.v1";

json graph_key() {
    return json{{"domain", "basic_math"}, {"operation", "two_period_remainder"}, {"policy", kVersion}};
}

json frame_base() {
    return json{{"domain", "basic_math"}, {"operation", "duration_roles"}, {"policy", kVersion}};
}

struct Slot {
    size_t start = 0;
    size_t end = 0;
    int64_t value = 0;
    std::string unit;
    bool implied = false;
    std::string tail;
    std::string phrase;
    size_t tail_end = 0;
    bool hyphen = false;
};

struct Bound {
    json key;
    std::vector<Slot> slots;
    std::pair<std::string, std::string> forms;
    bool elliptical = false;
};

bool valid_alphabet(std::string_view q) {
    if (q.size() < 30 || q.size() > 650) return false;
    for (char c : q) {
        if (is_ascii_alnum_ch(c) || is_ascii_space_ch(c) || c == '.' || c == ',' ||
            c == '?' || c == '\'' || c == '!' || c == '-') {
            continue;
        }
        return false;
    }
    return true;
}

struct TermMatch {
    size_t full_start;
    size_t full_end;
    size_t num_start;
    size_t num_end;
    int64_t value;
    std::string unit_raw;
    bool hyphen;
};

std::vector<TermMatch> scan_terms(std::string_view q) {
    // Exact scan of (?<![\w.\-+])(0|[1-9][0-9]{0,5})(?:-| +)([a-z]{2,20})\b (ASCII icase)
    std::vector<TermMatch> out;
    size_t i = 0;
    while (i < q.size()) {
        if (!is_ascii_digit_ch(q[i])) { ++i; continue; }
        bool prev_bad = false;
        if (i > 0) {
            char p = q[i - 1];
            if (is_ascii_word_ch(p) || p == '.' || p == '-' || p == '+') prev_bad = true;
        }
        size_t j = i;
        if (q[j] == '0') {
            ++j;
        } else {
            size_t lim = std::min(q.size(), i + 6);
            while (j < lim && is_ascii_digit_ch(q[j])) ++j;
        }
        if (prev_bad || (j < q.size() && is_ascii_digit_ch(q[j]))) {
            while (i < q.size() && is_ascii_digit_ch(q[i])) ++i;
            continue;
        }
        size_t sep = j;
        bool hyphen = false;
        if (sep < q.size() && q[sep] == '-') {
            hyphen = true;
            ++sep;
        } else if (sep < q.size() && q[sep] == ' ') {
            while (sep < q.size() && q[sep] == ' ') ++sep;
        } else {
            i = j;
            continue;
        }
        size_t u_start = sep;
        while (sep < q.size() && is_ascii_alpha_ch(q[sep])) ++sep;
        size_t u_len = sep - u_start;
        bool boundary_ok = (sep == q.size() || !is_ascii_word_ch(q[sep]));
        if (u_len >= 2 && u_len <= 20 && boundary_ok) {
            out.push_back({
                i, sep, i, j,
                std::stoll(std::string(q.substr(i, j - i))),
                std::string(q.substr(u_start, u_len)),
                hyphen
            });
            i = sep;
        } else {
            i = j;
        }
    }
    return out;
}

bool preceded_by_hyphen(std::string_view q, size_t pos) {
    size_t k = pos;
    while (k > 0 && is_ascii_space_ch(q[k - 1])) --k;
    return k > 0 && q[k - 1] == '-';
}

std::optional<Bound> frame(std::string_view q) {
    std::string tr = trim_ws(q);
    if (tr.empty() || tr.back() != '?' || std::count(q.begin(), q.end(), '?') != 1) return std::nullopt;
    if (!valid_alphabet(q) || two_port::count_digit_runs(q) != 3) return std::nullopt;
    auto mentions = scan_terms(q);
    if (mentions.size() != 3) return std::nullopt;
    for (const auto &m : mentions) {
        if (preceded_by_hyphen(q, m.full_start)) return std::nullopt;
    }
    std::set<std::pair<std::string, std::string>> names;
    for (const auto &m : mentions) names.insert(unit_forms(ascii_lower(m.unit_raw)));
    if (names.size() != 1) return std::nullopt;
    auto forms = *names.begin();
    std::string surface;
    size_t cur = 0;
    std::vector<Slot> slots;
    for (const auto &m : mentions) {
        surface.append(q.substr(cur, m.full_start - cur));
        surface.push_back('#');
        surface.push_back(m.hyphen ? '-' : ' ');
        surface.append(forms.first);
        cur = m.full_end;
        Slot s;
        s.start = m.num_start;
        s.end = m.num_end;
        s.value = m.value;
        s.unit = ascii_lower(m.unit_raw);
        s.hyphen = m.hyphen;
        slots.push_back(std::move(s));
    }
    surface.append(q.substr(cur));
    std::string slug = collapse_ws(ascii_lower(surface));
    json key = frame_base();
    key["form"] = sha256_hex(slug);
    key["unit"] = forms.first;
    return Bound{key, std::move(slots), forms, false};
}

std::optional<Bound> shape(std::string_view q) {
    if (auto f = frame(q)) return f;
    std::string tr = trim_ws(q);
    if (tr.empty() || tr.back() != '?' || std::count(q.begin(), q.end(), '?') != 1) return std::nullopt;
    if (!valid_alphabet(q) || two_port::count_digit_runs(q) != 3) return std::nullopt;
    auto mentions = scan_terms(q);
    if (mentions.size() != 3) return std::nullopt;
    for (const auto &m : mentions) {
        if (preceded_by_hyphen(q, m.full_start)) return std::nullopt;
    }
    std::vector<std::pair<std::string, std::string>> units;
    std::map<std::pair<std::string, std::string>, int> counts;
    for (const auto &m : mentions) {
        auto u = unit_forms(ascii_lower(m.unit_raw));
        units.push_back(u);
        counts[u]++;
    }
    if (counts.size() != 2) return std::nullopt;
    std::pair<std::string, std::string> forms;
    for (const auto &[u, c] : counts) {
        if (c == 2) { forms = u; break; }
    }
    if (forms.first.empty()) return std::nullopt;
    std::vector<Slot> slots(3);
    std::string key_text(q);
    for (int i = 2; i >= 0; --i) {
        const auto &m = mentions[i];
        Slot s;
        s.start = m.num_start;
        s.end = m.num_end;
        s.value = m.value;
        s.unit = ascii_lower(m.unit_raw);
        if (units[i] != forms) {
            if (m.hyphen) return std::nullopt;
            s.unit = forms.second;
            s.implied = true;
            s.tail = m.unit_raw;
            s.phrase = std::string(q.substr(m.full_start, m.full_end - m.full_start));
            s.tail_end = m.full_end;
        }
        slots[i] = std::move(s);
        key_text.replace(m.num_start, m.num_end - m.num_start, "#");
    }
    json key = frame_base();
    key["scope"] = "elliptical-unit.v1";
    key["unit"] = forms.first;
    key["form"] = sha256_hex(collapse_ws(ascii_lower(key_text)));
    return Bound{key, std::move(slots), forms, true};
}

std::string substitute(const std::string &prompt, const std::array<int64_t, 3> &values) {
    auto s = shape(prompt);
    if (!s) throw std::invalid_argument("Unbound duration prompt.");
    std::string out = prompt;
    for (int i = 2; i >= 0; --i) {
        out.replace(s->slots[i].start, s->slots[i].end - s->slots[i].start, std::to_string(values[i]));
    }
    return out;
}

bool supported_code(const Bytes &code) {
    if (code.size() != 5) return false;
    std::vector<uint8_t> leaves;
    for (uint8_t k : code) {
        if (k < 32) leaves.push_back(k);
        if (k != 0 && k != 1 && k != 2 && k != 32 && k != 33) return false;
    }
    std::sort(leaves.begin(), leaves.end());
    if (leaves != std::vector<uint8_t>{0, 1, 2}) return false;
    try {
        std::vector<int64_t> coeffs;
        for (int j = 0; j < 3; ++j) {
            std::vector<Rat> e = {Rat(j == 0 ? 1 : 0), Rat(j == 1 ? 1 : 0), Rat(j == 2 ? 1 : 0)};
            coeffs.push_back(eval_postfix_rat(code, e).to_int64());
        }
        return coeffs == std::vector<int64_t>{1, -1, -1};
    } catch (...) {
        return false;
    }
}

std::optional<int64_t> apply_code(const Bytes &code, const std::array<int, 3> &perm,
                                  const std::vector<Slot> &slots) {
    std::array<int, 3> sorted = perm;
    std::sort(sorted.begin(), sorted.end());
    if (sorted != std::array<int, 3>{0, 1, 2} || !supported_code(code)) return std::nullopt;
    std::vector<Rat> vals = {Rat(slots[perm[0]].value), Rat(slots[perm[1]].value), Rat(slots[perm[2]].value)};
    if (vals[0] <= Rat(0) || vals[1] <= Rat(0) || vals[2] <= Rat(0) || vals[0] < vals[1] + vals[2]) {
        return std::nullopt;
    }
    return eval_postfix_rat(code, vals).to_int64();
}

struct LiteralResult {
    Bytes code;
    std::array<int, 3> perm;
    int64_t value;
};

std::optional<LiteralResult> parse_literal(const std::string &source, const std::string &prompt) {
    auto parsed = frame(prompt);
    if (!parsed || source.size() > 4000) return std::nullopt;
    std::string written = replace_all(normalize_unicode_minus(source), "**", "");

    struct EqMatch { size_t start; size_t end; int kind; int64_t a, b, c, y; };
    std::vector<EqMatch> matches;
    static const std::regex eq_re(R"((\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*=\s*(\d+))");
    static const std::regex sum_re(R"((\d+)\s*-\s*\(\s*(\d+)\s*\+\s*(\d+)\s*\)\s*=\s*(\d+))");
    auto collect = [&](const std::regex &re, int kind) {
        for (auto it = std::sregex_iterator(written.begin(), written.end(), re);
             it != std::sregex_iterator(); ++it) {
            size_t st = static_cast<size_t>(it->position());
            size_t en = st + static_cast<size_t>(it->length());
            if (st > 0) {
                char p = written[st - 1];
                if (is_ascii_word_ch(p) || p == '.' || p == '-' || p == '+' || p == '*' || p == '/') continue;
            }
            if (en < written.size()) {
                char nx = written[en];
                if (is_ascii_word_ch(nx)) continue;
                if (nx == '.' && en + 1 < written.size() && is_ascii_digit_ch(written[en + 1])) continue;
            }
            matches.push_back({st, en, kind,
                std::stoll((*it)[1].str()), std::stoll((*it)[2].str()),
                std::stoll((*it)[3].str()), std::stoll((*it)[4].str())});
        }
    };
    collect(eq_re, 0);
    collect(sum_re, 1);
    if (matches.size() != 1) return std::nullopt;
    const auto &m = matches[0];
    std::string before = rtrim_ws(std::string_view(written).substr(0, m.start));
    std::string after = ltrim_ws(std::string_view(written).substr(m.end));
    auto is_op = [](char c) {
        return c == '-' || c == '+' || c == '/' || c == '*' || c == '=' || c == '^';
    };
    if ((!before.empty() && is_op(before.back())) || (!after.empty() && is_op(after.front()))) {
        return std::nullopt;
    }
    std::array<int64_t, 3> vals = {parsed->slots[0].value, parsed->slots[1].value, parsed->slots[2].value};
    std::array<int64_t, 3> s_vals = vals;
    std::array<int64_t, 3> s_eq = {m.a, m.b, m.c};
    std::sort(s_vals.begin(), s_vals.end());
    std::sort(s_eq.begin(), s_eq.end());
    if (std::min({m.a, m.b, m.c}) <= 0 || s_vals != s_eq || m.y < 0 || m.a - m.b - m.c != m.y) {
        return std::nullopt;
    }
    auto mentions = scan_terms(written);
    std::vector<int64_t> conclusions;
    for (const auto &tm : mentions) {
        std::string lu = ascii_lower(tm.unit_raw);
        if (lu == parsed->forms.first || lu == parsed->forms.second) conclusions.push_back(tm.value);
    }
    if (conclusions.empty() || conclusions.back() != m.y) return std::nullopt;

    std::array<int, 3> perm = {0, 1, 2};
    std::vector<std::array<int, 3>> possible;
    do {
        if (vals[perm[0]] == m.a && vals[perm[1]] == m.b && vals[perm[2]] == m.c) {
            possible.push_back(perm);
        }
    } while (std::next_permutation(perm.begin(), perm.end()));
    if (possible.empty()) return std::nullopt;
    std::set<int> firsts;
    for (const auto &p : possible) firsts.insert(p[0]);
    if (firsts.size() != 1) return std::nullopt;
    // kind 0: (v0 - v1) - v2 => [0, 1, 33, 2, 33]
    // kind 1: v0 - (v1 + v2) => [0, 1, 2, 32, 33]
    Bytes code = (m.kind == 1) ? Bytes{0, 1, 2, 32, 33} : Bytes{0, 1, 33, 2, 33};
    return LiteralResult{code, possible[0], m.y};
}

fs::path teacher_dir(const fs::path &store_dir, const std::string &prompt) {
    std::string identity = sha256_hex(py_json_dumps_sorted(teacher_config()));
    return expand_and_resolve(store_dir.string()) / "duration-teaching-v1" / identity / sha256_hex(prompt);
}

std::pair<int64_t, std::string> worked(const fs::path &folder, const std::string &label,
                                       const std::string &q) {
    const std::string instruction =
        "Solve this problem carefully. Show the calculation. If there is insufficient information, "
        "say so. If there is one answer, end on the separate line RESULT = <integer>.";
    fs::path path = folder / (label + ".json");
    json out;
    if (fs::is_regular_file(path)) {
        json saved = read_json_file(path);
        if (saved.value("instruction", "") != instruction || saved.value("prompt", "") != q) {
            throw std::invalid_argument("Probe changed.");
        }
        out = saved["native"];
    } else {
        require_ram_headroom(10);
        json msgs = json::array({
            {{"role", "system"}, {"content", instruction}},
            {{"role", "user"}, {"content", q}}
        });
        out = teacher_request_complete(msgs, 1300, std::nullopt, {}, "worked", label, folder.string());
        save_json_atomic(path, {{"instruction", instruction}, {"prompt", q}, {"native", out}});
    }
    if (out.value("teacher_identity", json()) != teacher_config() ||
        !teacher_valid_meter(out) || out.value("finish_reason", "") != "eos" ||
        out.value("id", "").empty()) {
        throw std::invalid_argument("No complete metered teacher proof for " + label);
    }
    std::string answer = replace_all(out.at("answer").get<std::string>(), "**", "");
    // Split concatenated digit + RESULT =
    std::string split_ans;
    for (size_t i = 0; i < answer.size(); ++i) {
        if (i > 0 && is_ascii_digit_ch(answer[i - 1]) &&
            starts_with_icase(std::string_view(answer).substr(i), "RESULT")) {
            size_t k = i + 6;
            while (k < answer.size() && is_ascii_space_ch(answer[k])) ++k;
            if (k < answer.size() && answer[k] == '=') split_ans.push_back('\n');
        }
        split_ans.push_back(answer[i]);
    }
    static const std::regex end_re(R"((?:^|\n)\s*RESULT\s*=\s*([0-9]{1,6})\s*[.]?\s*$)", std::regex::icase);
    std::smatch rm;
    if (!std::regex_search(split_ans, rm, end_re)) {
        throw std::invalid_argument("No unambiguous final integer for " + label);
    }
    std::string expected = rm[1].str();
    static const std::regex line_re(R"(^\s*RESULT\s*=\s*([0-9]+)\s*\.?\s*$)", std::regex::icase);
    std::istringstream iss(split_ans);
    std::string ln;
    while (std::getline(iss, ln)) {
        std::smatch lm;
        if (std::regex_match(ln, lm, line_re)) {
            if (lm[1].str() != expected) {
                throw std::invalid_argument("No unambiguous final integer for " + label);
            }
        }
    }
    return {std::stoll(expected), out.at("id").get<std::string>()};
}

json verify(const fs::path &folder, const std::string &prefix, const std::string &q,
            const Bytes &code, const std::array<int, 3> &perm, bool original) {
    json goal_enum = json::array({
        "time outside both periods", "combined duration of both periods",
        "whole duration", "individual period", "not a duration", "unclear"
    });
    json rel_enum = json::array({
        "successive, disjoint durations", "overlapping durations", "unknown", "other"
    });
    auto [audit_id, a] = cached_guard_call(
        folder, prefix + "-roles",
        "Read the whole question. Identify only the quantity being ASKED and the relationship "
        "between the two smaller time periods. For an ambiguous or incomplete problem use unclear.",
        q,
        schema_obj({
            {"goal", {{"type", "string"}, {"enum", goal_enum}}},
            {"periods", {{"type", "string"}, {"enum", rel_enum}}}
        }));
    if (a != json{{"goal", "time outside both periods"}, {"periods", "successive, disjoint durations"}}) {
        throw std::invalid_argument("The source question or relationship is unsupported: " + a.dump());
    }
    std::vector<std::array<int64_t, 3>> witnesses = original
        ? std::vector<std::array<int64_t, 3>>{{84, 18, 27}, {95, 18, 27}, {84, 26, 27}, {84, 18, 21}, {52, 26, 26}}
        : std::vector<std::array<int64_t, 3>>{{61, 13, 25}, {76, 24, 17}};
    bool positive = (prefix == "link");
    if (positive) witnesses.back() = {71, 26, 26};
    json checks = json::array();
    for (size_t i = 0; i < witnesses.size(); ++i) {
        auto [whole, left, right] = witnesses[i];
        std::array<int64_t, 3> values{};
        values[perm[0]] = whole;
        values[perm[1]] = left;
        values[perm[2]] = right;
        std::string prompt = substitute(q, values);
        int64_t expected = whole - left - right;
        auto sh = shape(prompt);
        auto got = sh ? apply_code(code, perm, sh->slots) : std::nullopt;
        if (!got || *got != expected) {
            throw std::invalid_argument("The program disagrees with the duration partition.");
        }
        std::string suf = (positive && i == 4) ? "-positive" : "";
        auto [actual, uid] = worked(folder, prefix + "-worked" + std::to_string(i) + suf, prompt);
        if (actual != expected) {
            throw std::invalid_argument("Teacher disagreed on changed operands at " + std::to_string(i));
        }
        checks.push_back({{"id", uid}, {"prompt", prompt}, {"result", actual}});
    }
    std::string opposite = checks[0]["prompt"].get<std::string>() +
        " Instead, what is the combined duration of the two specified periods?";
    auto [res, uid] = worked(folder, prefix + "-opposite", opposite);
    if (res != witnesses[0][1] + witnesses[0][2] || res == checks[0]["result"].get<int64_t>() || frame(opposite).has_value()) {
        throw std::invalid_argument("Opposite goal did not separate.");
    }
    return json{{"audit_id", audit_id}, {"checks", checks},
                {"opposite", {{"id", uid}, {"prompt", opposite}, {"result", res}}}};
}

json same_unit_proof(const fs::path &folder, const std::string &q,
                     const std::vector<Slot> &terms,
                     const std::pair<std::string, std::string> &forms) {
    std::vector<Slot> odd;
    for (const auto &s : terms) if (s.implied) odd.push_back(s);
    if (odd.empty()) return json::object();
    const Slot &port = odd[0];
    int occ = 0;
    for (size_t p = 0; (p = q.find(port.phrase, p)) != std::string::npos; p += port.phrase.size()) ++occ;
    if (occ != 1) throw std::invalid_argument("Unit antecedent not unique.");

    const std::string system =
        "Look at the occurrence OF THE QUOTED FRAGMENT in context. Does it state "
        "a physical unit explicitly, implicitly inherit the same stated unit as the "
        "other two durations, or leave its unit unclear? Return just that unit and reading.";
    json schema = schema_obj({
        {"unit", {{"type", "string"}}},
        {"reading", {{"type", "string"}, {"enum", json::array({"explicit", "inherited", "unclear"})}}}
    });
    std::string contrary = (forms.first != "seconds" && forms.second != "seconds") ? "seconds" : "minutes";
    std::string fragment = std::to_string(port.value) + " " + contrary;
    std::string reverse = q.substr(0, port.start) + fragment + q.substr(port.tail_end);
    auto cforms = unit_forms(contrary);

    struct Pair { std::string tag; std::string text; std::string quote; std::pair<std::string, std::string> names; };
    std::vector<Pair> pairs = {
        {"inherited", q, port.phrase, forms},
        {"explicit", reverse, fragment, cforms}
    };
    json evidence = json::object();
    for (const auto &pr : pairs) {
        std::string question = pr.text + "\nFragment: \"" + pr.quote + "\"";
        auto [uid, read] = cached_guard_call(folder, "unit-" + pr.tag, system, question, schema);
        auto qw = split_ws(pr.quote);
        std::string last_w = qw.empty() ? "" : ascii_lower(qw.back());
        bool present = (last_w == pr.names.first || last_w == pr.names.second);
        std::string ru = ascii_lower(trim_ws(read.value("unit", "")));
        bool unit_in = (ru == pr.names.first || ru == pr.names.second);
        if (present != (pr.tag == "explicit") || read.value("reading", "") == "unclear" || !unit_in) {
            throw std::invalid_argument(
                "Could not distinguish the inherited unit from a different, explicitly stated unit.");
        }
        evidence[pr.tag] = {{"id", uid}, {"read", read}, {"literal", present}};
    }
    std::string isolated = q.substr(0, port.start) + std::to_string(port.value) + " " + forms.second + q.substr(port.tail_end);
    if (!frame(isolated)) throw std::invalid_argument("Cannot explicitly bind the inherited unit.");
    std::array<int64_t, 3> values = {terms[0].value, terms[1].value, terms[2].value};
    int max_i = (values[1] > values[0]) ? 1 : 0;
    if (values[2] > values[max_i]) max_i = 2;
    values[max_i] += 7;
    std::string prompt = substitute(isolated, values);
    auto [actual, uid] = worked(folder, "unit-expanded", prompt);
    int64_t expected = 2 * values[max_i] - (values[0] + values[1] + values[2]);
    if (actual != expected) throw std::invalid_argument("Unit expansion changed the requested duration.");
    evidence["expanded"] = {{"id", uid}, {"prompt", prompt}, {"value", actual}};
    return evidence;
}

std::optional<json> reuse(const json &item, StoreHandle &store, const std::string &guess) {
    std::string q = item.value("prompt", "");
    auto parsed = shape(q);
    if (!parsed) return std::nullopt;
    if (store.lookup_execution(parsed->key)) return std::nullopt;
    auto num_rec = store.lookup_execution(graph_key());
    if (!num_rec || !num_rec->contains("program") || !(*num_rec)["program"].is_array() ||
        (*num_rec)["program"].size() != 2 || (*num_rec)["program"][0] != kVersion) {
        return std::nullopt;
    }
    Bytes code;
    if (!from_hex((*num_rec)["program"][1].get<std::string>(), code) || !supported_code(code)) {
        return std::nullopt;
    }
    int total = 0;
    for (int i = 1; i < 3; ++i) {
        if (parsed->slots[i].value > parsed->slots[total].value) total = i;
    }
    std::array<int, 3> order{};
    order[0] = total;
    int pos = 1;
    for (int i = 0; i < 3; ++i) if (i != total) order[pos++] = i;
    auto y_opt = apply_code(code, order, parsed->slots);
    if (!y_opt || *y_opt == 0) return std::nullopt;
    int64_t y = *y_opt;
    std::string answer = replace_all(item.value("teacher_answer", ""), "**", "");
    std::vector<int64_t> reported;
    for (const auto &tm : scan_terms(answer)) {
        std::string lu = ascii_lower(tm.unit_raw);
        if (lu == parsed->forms.first || lu == parsed->forms.second) reported.push_back(tm.value);
    }
    if ((!reported.empty() && reported.back() != y) ||
        (reported.empty() && rstrip_chars(trim_ws(answer), ".") != std::to_string(y))) {
        return std::nullopt;
    }
    fs::path folder = teacher_dir(store.dir, q);
    ensure_dir(folder);
    FileLock lock(folder / "learner.lock", true);
    try {
        json unit = same_unit_proof(folder, q, parsed->slots, parsed->forms);
        json proof = verify(folder, "link", q, code, order, true);
        json receipt = {
            {"teacher_request_id", item.at("teacher_id")},
            {"evidence", folder.filename().string()},
            {"validation", "single-unit agreement, independent substitutions and opposite goal"}
        };
        save_json_atomic(folder / "binding.json", {
            {"prompt", q}, {"teacher", item.at("teacher_id")}, {"proof", proof},
            {"unit", unit}, {"contract", parsed->key}, {"graph", contract_id_cpp(graph_key())},
            {"ports", json::array({order[0], order[1], order[2]})}
        });
        store.remember_link(parsed->key, "evaluate", graph_key(), "whole,used_a,used_b", "duration");
        Bytes perm_bytes = {
            static_cast<uint8_t>(order[0]), static_cast<uint8_t>(order[1]),
            static_cast<uint8_t>(order[2]), 1
        };
        store.admit(parsed->key, json::array({kVersion, to_hex(perm_bytes.data(), perm_bytes.size())}), receipt);
        return json{
            {"decision", "admitted"}, {"rules", json::array()}, {"proposed_domain", guess},
            {"contract_id", contract_id_cpp(parsed->key)},
            {"component", contract_id_cpp(graph_key())},
            {"frames", 1},
            {"reason", "Verified a new complete duration binding to the existing numerical graph."}
        };
    } catch (const std::exception &e) {
        return json{{"decision", "withheld"}, {"rules", json::array()}, {"reason", e.what()}, {"proposed_domain", guess}};
    }
}

std::pair<std::string, std::map<std::string, std::string>> variants(const fs::path &folder, const std::string &q) {
    auto [uid, data_json] = cached_guard_call(
        folder, "variants",
        "Rewrite the problem three ways. Use natural and different phrasing. Preserve exactly "
        "the three durations as digits followed immediately by their unit in EACH question. "
        "Keep the same goal and subject. Do not give any answer or additional numbers.",
        q,
        schema_obj({{"short", {{"type", "string"}}}, {"plain", {{"type", "string"}}}, {"reordered", {{"type", "string"}}}}));
    std::map<std::string, std::string> data;
    for (auto it = data_json.begin(); it != data_json.end(); ++it) {
        if (it.value().is_string()) data[it.key()] = it.value().get<std::string>();
    }
    auto base_f = frame(q);
    bool all_bad = true;
    for (const auto &[_, text] : data) {
        auto tf = frame(text);
        if (tf && base_f && tf->key != base_f->key) { all_bad = false; break; }
    }
    if (all_bad) {
        const std::string system =
            "Create two NEW, SHORT story problems inspired by this one. "
            "Use different sentence structures. Change the activity and the person. "
            "Use exactly the same three numbers written as digits, explicitly naming the unit "
            "after every number. Keep the same calculation and ask ONE question per problem. "
            "Do not solve them. Give two lines labeled Q1: and Q2:.";
        fs::path f = folder / "alternate-author.json";
        json n;
        if (fs::is_regular_file(f)) {
            json raw = read_json_file(f);
            if (raw.value("prompt", "") != q || raw.value("instruction", "") != system) {
                throw std::invalid_argument("Changed alternate author.");
            }
            n = raw["native"];
        } else {
            require_ram_headroom(10);
            json msgs = json::array({
                {{"role", "system"}, {"content", system}},
                {{"role", "user"}, {"content", q}}
            });
            n = teacher_request_complete(msgs, 1400, std::nullopt, {}, "text", "alternate-author", folder.string());
            save_json_atomic(f, {{"prompt", q}, {"instruction", system}, {"native", n}});
        }
        if (n.value("teacher_identity", json()) != teacher_config() ||
            !teacher_valid_meter(n) || n.value("finish_reason", "") != "eos") {
            throw std::invalid_argument("No complete authoring response.");
        }
        uid = n.at("id").get<std::string>();
        std::string ans = replace_all(n.at("answer").get<std::string>(), "**", "");
        std::istringstream iss(ans);
        std::string ln;
        static const std::regex q_re(R"(^\s*Q([12]):\s*(.+)$)");
        while (std::getline(iss, ln)) {
            std::smatch m;
            if (std::regex_match(ln, m, q_re)) {
                data["neutral" + m[1].str()] = m[2].str();
            }
        }
    }
    return {uid, data};
}

std::optional<json> serve(const fs::path &store_dir, const std::string &prompt) {
    auto parsed = shape(prompt);
    if (!parsed) return std::nullopt;
    try {
        StoreHandle store(store_dir);
        auto b_rec = store.lookup_execution(parsed->key);
        if (!b_rec || !b_rec->contains("program") || !(*b_rec)["program"].is_array() ||
            (*b_rec)["program"].size() != 2 || (*b_rec)["program"][0] != kVersion) {
            return std::nullopt;
        }
        auto n_rec = store.lookup_execution(graph_key());
        if (!n_rec || !n_rec->contains("program") || !(*n_rec)["program"].is_array() ||
            (*n_rec)["program"].size() != 2 || (*n_rec)["program"][0] != kVersion) {
            return std::nullopt;
        }
        Bytes perm_bytes, code;
        if (!from_hex((*b_rec)["program"][1].get<std::string>(), perm_bytes) ||
            !from_hex((*n_rec)["program"][1].get<std::string>(), code)) {
            return std::nullopt;
        }
        bool positive = (perm_bytes.size() == 4 && perm_bytes[3] == 1);
        if (!positive && perm_bytes.size() != 3) return std::nullopt;
        std::array<int, 3> perm = {perm_bytes[0], perm_bytes[1], perm_bytes[2]};
        auto num = apply_code(code, perm, parsed->slots);
        if (!num || (positive && *num == 0)) return std::nullopt;
        int64_t number = *num;
        const char *role_names[3] = {"whole", "used_a", "used_b"};
        json roles = json::object();
        for (int k = 0; k < 3; ++k) {
            const auto &sl = parsed->slots[perm[k]];
            json sj = {{"start", sl.start}, {"end", sl.end}, {"value", sl.value}, {"unit", sl.unit}};
            if (sl.implied) {
                sj["implied"] = true;
                sj["tail"] = sl.tail;
                sj["phrase"] = sl.phrase;
                sj["tail_end"] = sl.tail_end;
            }
            roles[role_names[k]] = sj;
        }
        std::string unit = (number == 1) ? parsed->forms.first : parsed->forms.second;
        std::string key_cid = contract_id_cpp(parsed->key);
        return json{
            {"route", "moc"},
            {"accepted", true},
            {"variant", "learned_interval"},
            {"answer", std::to_string(number) + " " + unit},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"program", (*n_rec)["program"]},
            {"bindings", roles},
            {"contract_id", key_cid},
            {"admission", {
                {"decision", "hit"},
                {"label", "Bind a whole duration and two disjoint intervals"},
                {"status", "ok"},
                {"contract", parsed->key},
                {"receipt_contract_id", key_cid}
            }},
            {"stage", {
                {"name", "duration_equation"},
                {"label", "Use the shared numerical graph on the three bound durations"},
                {"status", "ok"},
                {"detail", {
                    {"roles", roles}, {"postfix", to_hex(code.data(), code.size())},
                    {"output", number}, {"unit", unit},
                    {"graph_contract_id", contract_id_cpp(graph_key())}
                }}
            }}
        };
    } catch (...) {
        return std::nullopt;
    }
}

std::optional<json> qualify(const fs::path &store_dir, const json &item, const std::string &guess) {
    std::string fin = item.value("teacher_finish", "");
    if (item.value("image_present", false) || item.value("teacher_id", "").empty() ||
        (fin != "eos" && fin != "stop")) {
        return std::nullopt;
    }
    std::string q = item.value("prompt", "");
    if (!shape(q)) return std::nullopt;
    json config = teacher_config();
    std::string cfg_adapter = config.value("adapter", "");
    if (item.value("teacher_adapter", cfg_adapter) != cfg_adapter) return std::nullopt;
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != config) {
        return std::nullopt;
    }
    StoreHandle store(store_dir);
    if (auto linked = reuse(item, store, guess)) return linked;
    auto lit = parse_literal(item.value("teacher_answer", ""), q);
    if (!lit) return std::nullopt;
    auto parsed = frame(q);
    if (!parsed || store.lookup_execution(parsed->key)) return std::nullopt;

    fs::path folder = teacher_dir(store.dir, q);
    ensure_dir(folder);
    FileLock lock(folder / "learner.lock", true);
    json initial;
    try {
        initial = verify(folder, "source", q, lit->code, lit->perm, true);
    } catch (const std::exception &e) {
        return json{{"decision", "withheld"}, {"rules", json::array()}, {"reason", e.what()}, {"proposed_domain", guess}};
    }

    struct FrameRec { std::string prompt; json contract; std::array<int, 3> perm; json proof; };
    std::vector<FrameRec> frames = {{q, parsed->key, lit->perm, initial}};
    json declines = json::object();
    json author = nullptr;
    std::map<std::string, std::string> drafts;
    try {
        auto [au, dr] = variants(folder, q);
        author = au;
        drafts = std::move(dr);
    } catch (const std::exception &e) {
        declines["author"] = e.what();
    }
    std::array<int64_t, 3> values = {parsed->slots[0].value, parsed->slots[1].value, parsed->slots[2].value};
    std::array<int64_t, 3> target_ordered = {values[lit->perm[0]], values[lit->perm[1]], values[lit->perm[2]]};
    for (const auto &[name, text] : drafts) {
        auto other = frame(text);
        bool dup = false;
        if (other) {
            for (const auto &fr : frames) if (fr.contract == other->key) { dup = true; break; }
        }
        if (!other || other->forms != parsed->forms || dup) {
            declines[name] = "Duplicate frame or no complete set of same-unit durations.";
            continue;
        }
        std::array<int64_t, 3> assigned = {other->slots[0].value, other->slots[1].value, other->slots[2].value};
        std::optional<std::array<int, 3>> cand;
        std::array<int, 3> p = {0, 1, 2};
        do {
            if (assigned[p[0]] == target_ordered[0] && assigned[p[1]] == target_ordered[1] &&
                assigned[p[2]] == target_ordered[2]) {
                cand = p;
                break;
            }
        } while (std::next_permutation(p.begin(), p.end()));
        if (!cand || apply_code(lit->code, *cand, other->slots) != lit->value) {
            declines[name] = "The quantities changed.";
            continue;
        }
        try {
            json pr = verify(folder, name, text, lit->code, *cand, false);
            frames.push_back({text, other->key, *cand, pr});
        } catch (const std::exception &e) {
            declines[name] = e.what();
        }
    }
    json frames_json = json::array();
    for (const auto &fr : frames) {
        frames_json.push_back({
            {"prompt", fr.prompt}, {"contract", fr.contract},
            {"perm", json::array({fr.perm[0], fr.perm[1], fr.perm[2]})},
            {"proof", fr.proof}
        });
    }
    save_json_atomic(folder / "proof.json", {
        {"teacher_id", item.at("teacher_id")},
        {"teacher_identity", config},
        {"source_equation", item.value("teacher_answer", "")},
        {"postfix", to_hex(lit->code.data(), lit->code.size())},
        {"rewrite_author", author},
        {"frames", frames_json},
        {"withheld", declines}
    });
    json receipt = {
        {"teacher_request_id", item.at("teacher_id")},
        {"evidence", folder.filename().string()},
        {"validation", "visible equation, signed roles, substitutions and opposite goal"}
    };
    auto old_g = store.lookup_execution(graph_key());
    if (old_g) {
        const json &prev = (*old_g)["program"];
        Bytes prev_code;
        if (!prev.is_array() || prev.size() != 2 || prev[0] != kVersion ||
            !from_hex(prev[1].get<std::string>(), prev_code) || !supported_code(prev_code)) {
            throw std::invalid_argument("Incompatible numerical graph.");
        }
    } else {
        store.admit(graph_key(), json::array({kVersion, to_hex(lit->code.data(), lit->code.size())}), receipt);
    }
    for (auto it = frames.rbegin(); it != frames.rend(); ++it) {
        Bytes pb = {static_cast<uint8_t>(it->perm[0]), static_cast<uint8_t>(it->perm[1]), static_cast<uint8_t>(it->perm[2])};
        json prog = json::array({kVersion, to_hex(pb.data(), pb.size())});
        auto old_l = store.lookup_execution(it->contract);
        if (old_l && (*old_l)["program"] != prog) {
            throw std::invalid_argument("A teacher proposal conflicts with an earlier duration binding.");
        }
        store.remember_link(it->contract, "evaluate", graph_key(), "whole,used_a,used_b", "duration");
        if (!old_l) store.admit(it->contract, prog, receipt);
    }
    return json{
        {"decision", "admitted"}, {"rules", json::array()}, {"proposed_domain", guess},
        {"contract_id", contract_id_cpp(parsed->key)},
        {"component", contract_id_cpp(graph_key())},
        {"frames", frames.size()}, {"withheld", declines},
        {"reason", "Verified a duration remainder with ordered operands and the opposite goal."}
    };
}

} // namespace interval

} // namespace anpm::science_detail

/* ============================================================================
 * C ABI Exports (Multi-Port, Rates & Intervals)
 * ============================================================================ */

using namespace anpm::science_detail;

extern "C" {

const char *anpm_science_last_error(void) { return last_error(); }
void anpm_science_free(void *ptr) { std::free(ptr); }

void anpm_science_set_teacher_hook(anpm_science_teacher_cb cb, void *ctx) {
    teacher_hook().cb = cb;
    teacher_hook().ctx = ctx;
}

int anpm_two_port_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto res = two_port::serve(store_path, prompt);
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_two_port_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");
        if (action == "parse") {
            auto p = two_port::parse(req.at("prompt").get<std::string>());
            if (!p) return 0;
            json slots = json::array();
            for (const auto &s : p->slots) {
                slots.push_back({{"start", s.start}, {"end", s.end}, {"raw", s.raw},
                                 {"value", s.value}, {"ordinal", s.ordinal}});
            }
            return emit_json({{"guard", p->guard}, {"slots", slots}, {"money", p->money}}, json_out);
        }
        if (action == "replace") {
            auto p = two_port::parse(req.at("prompt").get<std::string>());
            if (!p) return 0;
            auto pair = std::make_pair(req.at("pair")[0].get<int64_t>(), req.at("pair")[1].get<int64_t>());
            return emit_json({{"prompt", two_port::replace_slots(p->prompt, p->slots, pair)}}, json_out);
        }
        if (action == "inputs") {
            auto p = two_port::parse(req.at("prompt").get<std::string>());
            if (!p) return 0;
            auto [slots, ab] = two_port::extract_inputs(*p, req.at("family").get<std::string>(),
                                                        req.value("reverse", false));
            return emit_json({{"inputs", json::array({ab.first, ab.second})}}, json_out);
        }
        if (action == "claim") {
            auto c = two_port::visible_claim(req.at("text").get<std::string>(), req.at("money").get<bool>());
            if (!c) return 0;
            return emit_json({{"value", *c}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        auto res = two_port::qualify(store_path, req.at("item"), req.value("guess", "basic_math"));
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_three_port_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto res = three_port::serve(store_path, prompt);
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_three_port_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");
        if (action == "polarity") {
            auto [y, n] = three_port::polarity(req.at("question").get<std::string>(), req.at("proposal"));
            return emit_json({{"condition", y}, {"opposite", n}}, json_out);
        }
        if (action == "solve_parse") {
            json r = three_port::parse_solve_answer(
                req.value("id", "id"), req.value("tag", "independent"),
                req.value("prompt", ""), req.at("answer").get<std::string>());
            return emit_json(r, json_out);
        }
        if (action == "foreground") {
            std::set<std::string> u;
            for (const auto &s : req.at("unit_forms")) u.insert(s.get<std::string>());
            bool ok = three_port::foreground(req.at("value").get<int64_t>(), u, req.at("answer").get<std::string>());
            return emit_json({{"match", ok}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        auto res = three_port::qualify(store_path, req.at("item"), req.value("guess", "basic_math"));
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_three_port_calculus_eval(const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "");
        if (action.empty()) {
            if (req.contains("code")) action = "evaluate";
            else if (req.contains("prompt")) action = "parse";
        }
        if (action == "parse") {
            auto p = three_port::parse(req.at("prompt").get<std::string>());
            if (!p) return 0;
            json ports = json::array();
            for (const auto &pt : p->ports) {
                ports.push_back({{"start", pt.start}, {"end", pt.end}, {"value", pt.value},
                                 {"unit", pt.unit}, {"base", pt.base}, {"base_end", pt.base_end}});
            }
            return emit_json({
                {"contract", p->key}, {"ports", ports},
                {"order", json::array({p->order[0], p->order[1], p->order[2]})},
                {"forms", json::array({p->forms.first, p->forms.second})}
            }, json_out);
        }
        if (action == "substitute") {
            const auto &v = req.at("values");
            std::array<int64_t, 3> arr = {v[0].get<int64_t>(), v[1].get<int64_t>(), v[2].get<int64_t>()};
            return emit_json({{"prompt", three_port::substitute(req.at("prompt").get<std::string>(), arr)}}, json_out);
        }
        if (action == "programs") {
            const auto &o = req.at("order");
            std::array<int, 3> arr = {o[0].get<int>(), o[1].get<int>(), o[2].get<int>()};
            json out = json::array();
            for (const auto &c : three_port::programs(arr)) out.push_back(to_hex(c.data(), c.size()));
            return emit_json({{"programs", out}}, json_out);
        }
        if (action == "supported_code") {
            Bytes code;
            bool ok = from_hex(req.at("code").get<std::string>(), code) && three_port::supported_code(code);
            return emit_json({{"supported", ok}}, json_out);
        }
        if (action == "graph") {
            Bytes code;
            if (!from_hex(req.at("code").get<std::string>(), code)) throw std::invalid_argument("Invalid hex");
            return emit_json(three_port::graph_key(code), json_out);
        }
        if (action == "evaluate") {
            Bytes code;
            if (!from_hex(req.at("code").get<std::string>(), code)) throw std::invalid_argument("Invalid hex");
            std::vector<int64_t> vals;
            for (const auto &p : req.at("ports")) {
                vals.push_back(p.is_object() ? p.at("value").get<int64_t>() : p.get<int64_t>());
            }
            return emit_json({{"value", three_port::evaluate_vals(code, vals)}}, json_out);
        }
        if (action == "infer") {
            const auto &o = req.at("order");
            std::array<int, 3> arr = {o[0].get<int>(), o[1].get<int>(), o[2].get<int>()};
            json out = json::array();
            for (const auto &c : three_port::infer(arr, req.at("probes"))) out.push_back(to_hex(c.data(), c.size()));
            return emit_json({{"codes", out}}, json_out);
        }
        throw std::invalid_argument("Unknown calculus action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_rate_alias_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto res = rate_alias::serve(store_path, prompt);
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_rate_alias_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");
        if (action == "shape") {
            auto s = rate_alias::shape(req.at("prompt").get<std::string>());
            if (!s) return 0;
            json ports = json::array();
            for (const auto &p : s->ports) {
                ports.push_back({{"start", p.start}, {"end", p.end}, {"value", p.value}, {"unit", p.unit},
                                 {"literal", p.literal}, {"unit_start", p.unit_start}, {"unit_end", p.unit_end},
                                 {"inherited", p.inherited}});
            }
            return emit_json({
                {"contract", s->key}, {"ports", ports},
                {"order", json::array({s->order[0], s->order[1], s->order[2]})},
                {"base", s->base}
            }, json_out);
        }
        if (action == "change") {
            const auto &v = req.at("vector");
            std::array<int64_t, 3> arr = {v[0].get<int64_t>(), v[1].get<int64_t>(), v[2].get<int64_t>()};
            return emit_json({{"prompt", rate_alias::change(req.at("prompt").get<std::string>(), arr)}}, json_out);
        }
        if (action == "explicit_question") {
            auto s = rate_alias::shape(req.at("prompt").get<std::string>());
            if (!s) return 0;
            std::string exp = rate_alias::explicit_question(
                req.at("prompt").get<std::string>(), s->ports, s->order,
                req.at("numerator").get<std::string>(), req.at("denominator").get<std::string>());
            return emit_json({{"prompt", exp}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        auto res = rate_alias::qualify(store_path, req.at("item"), req.value("guess", "basic_math"));
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_rate_composition_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto res = rate_comp::serve(store_path, prompt);
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_rate_composition_publish(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        json req = (req_json && *req_json) ? json::parse(req_json) : json::object();
        std::string action = req.value("action", "publish");
        if (action == "pieces") {
            auto f = rate_comp::pieces(req.at("prompt").get<std::string>());
            if (!f) return 0;
            json ports = json::array();
            for (const auto &p : f->ports) {
                ports.push_back({{"start", p.start}, {"end", p.end}, {"value", p.value}, {"unit", p.unit}});
            }
            return emit_json({{"key", f->key}, {"claim", f->claim}, {"goal", f->goal},
                              {"basis", f->basis}, {"duration", f->duration}, {"ports", ports}}, json_out);
        }
        if (action == "encode") {
            return emit_json({{"encoded", rate_comp::encode_groups(req.at("groups"))}}, json_out);
        }
        if (action == "decode") {
            return emit_json({{"groups", rate_comp::decode_groups(req.at("text").get<std::string>())}}, json_out);
        }
        if (action == "validate") {
            return emit_json({{"valid", rate_comp::validate_group(req.at("group"))}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        if (action == "extend") {
            json lesson = req.at("lesson");
            if (lesson.value("decision", "") != "admitted") return emit_json(lesson, json_out);
            json status;
            try { status = rate_comp::publish(store_path); }
            catch (const std::exception &ex) { status = {{"decision", "withheld"}, {"reason", ex.what()}}; }
            lesson["composition_reader"] = status;
            return emit_json(lesson, json_out);
        }
        return emit_json(rate_comp::publish(store_path), json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_interval_bind(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt) throw std::invalid_argument("Null prompt");
        auto b = interval::shape(prompt);
        if (!b) return 0;
        json slots = json::array();
        for (const auto &s : b->slots) {
            json sj = {{"start", s.start}, {"end", s.end}, {"value", s.value}, {"unit", s.unit}};
            if (s.implied) {
                sj["implied"] = true;
                sj["tail"] = s.tail;
                sj["phrase"] = s.phrase;
                sj["tail_end"] = s.tail_end;
            }
            slots.push_back(sj);
        }
        return emit_json({
            {"contract", b->key},
            {"slots", slots},
            {"forms", json::array({b->forms.first, b->forms.second})},
            {"elliptical", b->elliptical}
        }, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_interval_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto res = interval::serve(store_path, prompt);
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_interval_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");
        if (action == "literal") {
            auto lit = interval::parse_literal(req.at("source").get<std::string>(), req.at("prompt").get<std::string>());
            if (!lit) return 0;
            return emit_json({
                {"code", to_hex(lit->code.data(), lit->code.size())},
                {"perm", json::array({lit->perm[0], lit->perm[1], lit->perm[2]})},
                {"value", lit->value}
            }, json_out);
        }
        if (action == "substitute") {
            const auto &v = req.at("values");
            std::array<int64_t, 3> arr = {v[0].get<int64_t>(), v[1].get<int64_t>(), v[2].get<int64_t>()};
            return emit_json({{"prompt", interval::substitute(req.at("prompt").get<std::string>(), arr)}}, json_out);
        }
        if (action == "supported_code") {
            Bytes c;
            bool ok = from_hex(req.at("code").get<std::string>(), c) && interval::supported_code(c);
            return emit_json({{"supported", ok}}, json_out);
        }
        if (action == "apply") {
            Bytes code;
            if (!from_hex(req.at("code").get<std::string>(), code)) throw std::invalid_argument("Invalid hex");
            const auto &pm = req.at("perm");
            std::array<int, 3> perm = {pm[0].get<int>(), pm[1].get<int>(), pm[2].get<int>()};
            std::vector<interval::Slot> slots;
            for (const auto &s : req.at("slots")) {
                interval::Slot sl;
                sl.value = s.is_object() ? s.at("value").get<int64_t>() : s.get<int64_t>();
                slots.push_back(sl);
            }
            auto v = interval::apply_code(code, perm, slots);
            if (!v) return 0;
            return emit_json({{"value", *v}}, json_out);
        }
        if (action == "worked") {
            fs::path folder = expand_and_resolve(req.at("folder").get<std::string>());
            ensure_dir(folder);
            auto [val, uid] = interval::worked(folder, req.at("label").get<std::string>(), req.at("prompt").get<std::string>());
            return emit_json({{"value", val}, {"id", uid}}, json_out);
        }
        if (action == "same_unit_proof") {
            fs::path folder = expand_and_resolve(req.at("folder").get<std::string>());
            ensure_dir(folder);
            std::string q = req.at("prompt").get<std::string>();
            auto s = interval::shape(q);
            if (!s) return 0;
            return emit_json(interval::same_unit_proof(folder, q, s->slots, s->forms), json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        auto res = interval::qualify(store_path, req.at("item"), req.value("guess", "basic_math"));
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
