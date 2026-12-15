#pragma once

#include "anpm/arena.h"
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/ram_guard.h"
#include "anpm/retail.h"
#include "anpm/store.h"
#include "anpm/transport.h"

#include <nlohmann/json.hpp>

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
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace anpm::retail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
namespace fs = std::filesystem;

/* ============================================================================
 * Error & Allocation Helpers (defined in src/money_order.cpp)
 * ============================================================================ */

void clear_error();
void set_error(const std::string &msg);
const char *last_error_cstr();
char *dup_string(std::string_view s);

struct ValueError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

/* ============================================================================
 * Text & ASCII / UTF-8 Helpers
 * ============================================================================ */

inline bool is_ascii_alpha(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return (u >= 'a' && u <= 'z') || (u >= 'A' && u <= 'Z');
}

inline bool is_ascii_digit(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return u >= '0' && u <= '9';
}

inline bool is_ascii_alnum(char c) { return is_ascii_alpha(c) || is_ascii_digit(c); }
inline bool is_ascii_word(char c) { return is_ascii_alnum(c) || c == '_'; }

inline bool is_ascii_space(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v';
}

inline char ascii_tolower_char(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return (u >= 'A' && u <= 'Z') ? static_cast<char>(u + ('a' - 'A')) : c;
}

inline char ascii_toupper_char(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return (u >= 'a' && u <= 'z') ? static_cast<char>(u - ('a' - 'A')) : c;
}

inline std::string ascii_tolower(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    for (char c : s) out.push_back(ascii_tolower_char(c));
    return out;
}

inline std::string ascii_toupper(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    for (char c : s) out.push_back(ascii_toupper_char(c));
    return out;
}

inline bool iequals_ascii(std::string_view a, std::string_view b) {
    if (a.size() != b.size()) return false;
    for (size_t i = 0; i < a.size(); ++i) {
        if (ascii_tolower_char(a[i]) != ascii_tolower_char(b[i])) return false;
    }
    return true;
}

inline bool starts_with(std::string_view s, std::string_view pfx) {
    return s.size() >= pfx.size() && s.substr(0, pfx.size()) == pfx;
}

inline bool ends_with(std::string_view s, std::string_view sfx) {
    return s.size() >= sfx.size() && s.substr(s.size() - sfx.size()) == sfx;
}

inline std::string replace_all(std::string_view s, std::string_view from, std::string_view to) {
    if (from.empty()) return std::string(s);
    std::string out;
    out.reserve(s.size());
    size_t pos = 0;
    while (pos < s.size()) {
        size_t f = s.find(from, pos);
        if (f == std::string_view::npos) {
            out.append(s.substr(pos));
            break;
        }
        out.append(s.substr(pos, f - pos));
        out.append(to);
        pos = f + from.size();
    }
    return out;
}

inline std::string trim_ws(std::string_view s) {
    size_t a = 0, b = s.size();
    while (a < b && is_ascii_space(s[a])) ++a;
    while (b > a && is_ascii_space(s[b - 1])) --b;
    return std::string(s.substr(a, b - a));
}

inline std::string ltrim_ws(std::string_view s) {
    size_t a = 0;
    while (a < s.size() && is_ascii_space(s[a])) ++a;
    return std::string(s.substr(a));
}

inline std::string rtrim_ws(std::string_view s) {
    size_t b = s.size();
    while (b > 0 && is_ascii_space(s[b - 1])) --b;
    return std::string(s.substr(0, b));
}

inline std::string collapse_ws(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    bool in_ws = true;
    for (char c : s) {
        if (is_ascii_space(c)) {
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

inline std::string strip_chars(std::string_view s, std::string_view chars) {
    size_t a = 0, b = s.size();
    while (a < b && chars.find(s[a]) != std::string_view::npos) ++a;
    while (b > a && chars.find(s[b - 1]) != std::string_view::npos) --b;
    return std::string(s.substr(a, b - a));
}

inline std::string rstrip_chars(std::string_view s, std::string_view chars) {
    size_t b = s.size();
    while (b > 0 && chars.find(s[b - 1]) != std::string_view::npos) --b;
    return std::string(s.substr(0, b));
}

inline std::vector<std::string> split_ws(std::string_view s) {
    std::vector<std::string> out;
    size_t i = 0;
    while (i < s.size()) {
        while (i < s.size() && is_ascii_space(s[i])) ++i;
        size_t start = i;
        while (i < s.size() && !is_ascii_space(s[i])) ++i;
        if (i > start) out.emplace_back(s.substr(start, i - start));
    }
    return out;
}

inline std::vector<std::string> split_lines(std::string_view s) {
    std::vector<std::string> out;
    size_t i = 0;
    while (i < s.size()) {
        size_t nl = s.find('\n', i);
        if (nl == std::string_view::npos) {
            std::string_view line = s.substr(i);
            if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
            out.emplace_back(line);
            break;
        }
        std::string_view line = s.substr(i, nl - i);
        if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
        out.emplace_back(line);
        i = nl + 1;
    }
    return out;
}

/* Case-insensitive substring search with ASCII word boundaries on both ends. */
inline bool has_word_ci(std::string_view text, std::string_view phrase) {
    if (phrase.empty() || text.size() < phrase.size()) return false;
    for (size_t i = 0; i + phrase.size() <= text.size(); ++i) {
        if (iequals_ascii(text.substr(i, phrase.size()), phrase)) {
            bool left_ok = (i == 0) || !is_ascii_word(text[i - 1]);
            bool right_ok = (i + phrase.size() == text.size()) || !is_ascii_word(text[i + phrase.size()]);
            if (left_ok && right_ok) return true;
        }
    }
    return false;
}

/* Case-insensitive search where prefix starts on word boundary (e.g. "exempt\w*"). */
inline bool has_word_prefix_ci(std::string_view text, std::string_view prefix) {
    if (prefix.empty() || text.size() < prefix.size()) return false;
    for (size_t i = 0; i + prefix.size() <= text.size(); ++i) {
        if (iequals_ascii(text.substr(i, prefix.size()), prefix)) {
            bool left_ok = (i == 0) || !is_ascii_word(text[i - 1]);
            if (left_ok) return true;
        }
    }
    return false;
}

/* Count UTF-8 codepoints (matches Python len(str) for length limits). */
inline size_t utf8_length(std::string_view s) {
    size_t n = 0;
    for (unsigned char c : s) {
        if ((c & 0xC0) != 0x80) ++n;
    }
    return n;
}

/* ============================================================================
 * Arbitrary-Precision Signed Integer (BigInt, base 10^9) & Exact Rational (BigRat)
 * ============================================================================ */

class BigInt {
public:
    static constexpr uint32_t BASE = 1000000000U;
    bool neg = false;
    std::vector<uint32_t> d; // little-endian limbs; empty iff zero

    BigInt() = default;

    BigInt(int64_t v) {
        if (v < 0) {
            neg = true;
            uint64_t u = (v == std::numeric_limits<int64_t>::min())
                             ? (static_cast<uint64_t>(1) << 63)
                             : static_cast<uint64_t>(-v);
            while (u > 0) {
                d.push_back(static_cast<uint32_t>(u % BASE));
                u /= BASE;
            }
        } else if (v > 0) {
            uint64_t u = static_cast<uint64_t>(v);
            while (u > 0) {
                d.push_back(static_cast<uint32_t>(u % BASE));
                u /= BASE;
            }
        }
    }

    static BigInt from_u64(uint64_t u) {
        BigInt r;
        while (u > 0) {
            r.d.push_back(static_cast<uint32_t>(u % BASE));
            u /= BASE;
        }
        return r;
    }

    static BigInt from_string(std::string_view s) {
        if (s.empty()) throw ValueError("Empty integer");
        size_t i = 0;
        bool is_neg = false;
        if (s[i] == '+' || s[i] == '-') {
            is_neg = (s[i] == '-');
            ++i;
        }
        if (i >= s.size()) throw ValueError("Invalid integer");
        BigInt r;
        for (; i < s.size(); ++i) {
            if (!is_ascii_digit(s[i])) throw ValueError("Invalid digit in integer");
            r.mul_add_u32(10, static_cast<uint32_t>(s[i] - '0'));
        }
        r.neg = is_neg && !r.d.empty();
        return r;
    }

    static BigInt pow10(size_t n) {
        BigInt r(1);
        size_t zero_limbs = n / 9;
        size_t rem = n % 9;
        uint32_t top = 1;
        for (size_t i = 0; i < rem; ++i) top *= 10;
        r.d.assign(zero_limbs, 0);
        r.d.push_back(top);
        return r;
    }

    void trim() {
        while (!d.empty() && d.back() == 0) d.pop_back();
        if (d.empty()) neg = false;
    }

    bool is_zero() const { return d.empty(); }

    BigInt abs() const {
        BigInt r = *this;
        r.neg = false;
        return r;
    }

    BigInt operator-() const {
        BigInt r = *this;
        if (!r.d.empty()) r.neg = !r.neg;
        return r;
    }

    static int cmp_abs(const BigInt &a, const BigInt &b) {
        if (a.d.size() != b.d.size()) return a.d.size() < b.d.size() ? -1 : 1;
        for (size_t i = a.d.size(); i-- > 0;) {
            if (a.d[i] != b.d[i]) return a.d[i] < b.d[i] ? -1 : 1;
        }
        return 0;
    }

    static int cmp(const BigInt &a, const BigInt &b) {
        if (a.neg != b.neg) return a.neg ? -1 : 1;
        int c = cmp_abs(a, b);
        return a.neg ? -c : c;
    }

    bool operator==(const BigInt &o) const { return neg == o.neg && d == o.d; }
    bool operator!=(const BigInt &o) const { return !(*this == o); }
    bool operator<(const BigInt &o) const { return cmp(*this, o) < 0; }
    bool operator<=(const BigInt &o) const { return cmp(*this, o) <= 0; }
    bool operator>(const BigInt &o) const { return cmp(*this, o) > 0; }
    bool operator>=(const BigInt &o) const { return cmp(*this, o) >= 0; }

    void mul_add_u32(uint32_t m, uint32_t add) {
        uint64_t carry = add;
        for (size_t i = 0; i < d.size(); ++i) {
            uint64_t cur = static_cast<uint64_t>(d[i]) * m + carry;
            d[i] = static_cast<uint32_t>(cur % BASE);
            carry = cur / BASE;
        }
        while (carry > 0) {
            d.push_back(static_cast<uint32_t>(carry % BASE));
            carry /= BASE;
        }
        trim();
    }

    static BigInt add_abs(const BigInt &a, const BigInt &b) {
        BigInt r;
        size_t n = std::max(a.d.size(), b.d.size());
        r.d.resize(n);
        uint64_t carry = 0;
        for (size_t i = 0; i < n; ++i) {
            uint64_t cur = carry + (i < a.d.size() ? a.d[i] : 0) + (i < b.d.size() ? b.d[i] : 0);
            r.d[i] = static_cast<uint32_t>(cur % BASE);
            carry = cur / BASE;
        }
        if (carry) r.d.push_back(static_cast<uint32_t>(carry));
        r.trim();
        return r;
    }

    static BigInt sub_abs(const BigInt &a, const BigInt &b) {
        BigInt r;
        r.d.resize(a.d.size());
        int64_t borrow = 0;
        for (size_t i = 0; i < a.d.size(); ++i) {
            int64_t cur = static_cast<int64_t>(a.d[i]) - (i < b.d.size() ? b.d[i] : 0) - borrow;
            if (cur < 0) {
                cur += BASE;
                borrow = 1;
            } else {
                borrow = 0;
            }
            r.d[i] = static_cast<uint32_t>(cur);
        }
        r.trim();
        return r;
    }

    BigInt operator+(const BigInt &o) const {
        if (neg == o.neg) {
            BigInt r = add_abs(*this, o);
            r.neg = neg && !r.d.empty();
            return r;
        }
        int c = cmp_abs(*this, o);
        if (c == 0) return BigInt(0);
        if (c > 0) {
            BigInt r = sub_abs(*this, o);
            r.neg = neg;
            return r;
        }
        BigInt r = sub_abs(o, *this);
        r.neg = o.neg;
        return r;
    }

    BigInt operator-(const BigInt &o) const { return *this + (-o); }

    BigInt operator*(const BigInt &o) const {
        if (is_zero() || o.is_zero()) return BigInt(0);
        BigInt r;
        r.d.assign(d.size() + o.d.size(), 0);
        for (size_t i = 0; i < d.size(); ++i) {
            uint64_t carry = 0;
            for (size_t j = 0; j < o.d.size() || carry; ++j) {
                uint64_t cur = r.d[i + j] + carry +
                               static_cast<uint64_t>(d[i]) * (j < o.d.size() ? o.d[j] : 0);
                r.d[i + j] = static_cast<uint32_t>(cur % BASE);
                carry = cur / BASE;
            }
        }
        r.neg = (neg != o.neg);
        r.trim();
        return r;
    }

    static BigInt mul_u32(const BigInt &a, uint32_t m) {
        if (a.is_zero() || m == 0) return BigInt(0);
        BigInt r;
        r.d.resize(a.d.size());
        uint64_t carry = 0;
        for (size_t i = 0; i < a.d.size(); ++i) {
            uint64_t cur = static_cast<uint64_t>(a.d[i]) * m + carry;
            r.d[i] = static_cast<uint32_t>(cur % BASE);
            carry = cur / BASE;
        }
        if (carry) r.d.push_back(static_cast<uint32_t>(carry));
        r.trim();
        return r;
    }

    static std::pair<BigInt, BigInt> divmod_abs(const BigInt &a, const BigInt &b) {
        if (b.is_zero()) throw std::domain_error("Division by zero");
        int c = cmp_abs(a, b);
        if (c < 0) return {BigInt(0), a.abs()};
        if (c == 0) return {BigInt(1), BigInt(0)};
        if (b.d.size() == 1) {
            uint32_t bv = b.d[0];
            BigInt q;
            q.d.resize(a.d.size(), 0);
            uint64_t rem = 0;
            for (size_t i = a.d.size(); i-- > 0;) {
                uint64_t cur = rem * BASE + a.d[i];
                q.d[i] = static_cast<uint32_t>(cur / bv);
                rem = cur % bv;
            }
            q.trim();
            return {q, BigInt::from_u64(rem)};
        }
        BigInt q;
        q.d.assign(a.d.size(), 0);
        BigInt rem;
        for (size_t i = a.d.size(); i-- > 0;) {
            if (!rem.d.empty() || a.d[i] != 0) {
                rem.d.insert(rem.d.begin(), a.d[i]);
            }
            if (cmp_abs(rem, b) < 0) continue;
            uint32_t lo = 1, hi = BASE - 1, best = 1;
            while (lo <= hi) {
                uint32_t mid = lo + (hi - lo) / 2;
                BigInt prod = mul_u32(b, mid);
                int cmp_p = cmp_abs(prod, rem);
                if (cmp_p <= 0) {
                    best = mid;
                    lo = mid + 1;
                } else {
                    hi = mid - 1;
                }
            }
            q.d[i] = best;
            rem = sub_abs(rem, mul_u32(b, best));
        }
        q.trim();
        rem.trim();
        return {q, rem};
    }

    /* Python floor division & modulo (denominator > 0). */
    static std::pair<BigInt, BigInt> floordiv_mod_pos(const BigInt &a, const BigInt &b) {
        if (b.is_zero() || b.neg) throw std::domain_error("Positive divisor required");
        auto [q, r] = divmod_abs(a, b);
        if (!a.neg) {
            return {q, r};
        }
        if (r.is_zero()) {
            q.neg = !q.is_zero();
            return {q, BigInt(0)};
        }
        q = q + BigInt(1);
        q.neg = true;
        return {q, sub_abs(b, r)};
    }

    uint32_t mod_u32(uint32_t m) const {
        uint64_t rem = 0;
        for (size_t i = d.size(); i-- > 0;) {
            rem = (rem * BASE + d[i]) % m;
        }
        return static_cast<uint32_t>(rem);
    }

    BigInt div_u32_exact(uint32_t m) const {
        BigInt q;
        q.d.resize(d.size(), 0);
        uint64_t rem = 0;
        for (size_t i = d.size(); i-- > 0;) {
            uint64_t cur = rem * BASE + d[i];
            q.d[i] = static_cast<uint32_t>(cur / m);
            rem = cur % m;
        }
        q.neg = neg;
        q.trim();
        return q;
    }

    BigInt operator/(const BigInt &o) const {
        auto [q, _] = divmod_abs(*this, o);
        q.neg = (neg != o.neg) && !q.is_zero();
        return q;
    }

    BigInt operator%(const BigInt &o) const {
        auto [_, r] = divmod_abs(*this, o);
        r.neg = neg && !r.is_zero();
        return r;
    }

    static BigInt gcd(BigInt a, BigInt b) {
        a.neg = false;
        b.neg = false;
        while (!b.is_zero()) {
            auto [_, r] = divmod_abs(a, b);
            a = std::move(b);
            b = std::move(r);
        }
        return a;
    }

    static BigInt lcm(const BigInt &a, const BigInt &b) {
        if (a.is_zero() || b.is_zero()) return BigInt(0);
        BigInt g = gcd(a, b);
        return (a.abs() / g) * b.abs();
    }

    bool fits_i64() const {
        if (d.size() > 3) return false;
        if (is_zero()) return true;
        unsigned __int128 u = 0;
        for (size_t i = d.size(); i-- > 0;) u = u * BASE + d[i];
        if (neg) return u <= (static_cast<unsigned __int128>(1) << 63);
        return u <= static_cast<unsigned __int128>(std::numeric_limits<int64_t>::max());
    }

    int64_t to_i64() const {
        if (!fits_i64()) throw std::overflow_error("BigInt exceeds int64_t");
        unsigned __int128 u = 0;
        for (size_t i = d.size(); i-- > 0;) u = u * BASE + d[i];
        if (neg) {
            if (u == (static_cast<unsigned __int128>(1) << 63))
                return std::numeric_limits<int64_t>::min();
            return -static_cast<int64_t>(u);
        }
        return static_cast<int64_t>(u);
    }

    std::string to_string() const {
        if (is_zero()) return "0";
        std::string out;
        if (neg) out.push_back('-');
        out += std::to_string(d.back());
        char buf[16];
        for (size_t i = d.size() - 1; i-- > 0;) {
            std::snprintf(buf, sizeof(buf), "%09u", d[i]);
            out.append(buf, 9);
        }
        return out;
    }
};

class BigRat {
public:
    BigInt num;
    BigInt den; // always > 0

    BigRat() : num(0), den(1) {}
    BigRat(int64_t n) : num(n), den(1) {}
    BigRat(BigInt n, BigInt d) : num(std::move(n)), den(std::move(d)) { normalize(); }

    void normalize() {
        if (den.is_zero()) throw std::domain_error("Zero denominator");
        if (num.is_zero()) {
            den = BigInt(1);
            return;
        }
        if (den.neg) {
            num = -num;
            den = -den;
        }
        if (den != BigInt(1)) {
            BigInt g = BigInt::gcd(num, den);
            if (g != BigInt(1)) {
                num = num / g;
                den = den / g;
            }
        }
    }

    static BigRat parse(std::string_view raw) {
        std::string s = trim_ws(raw);
        if (s.empty()) throw ValueError("Empty rational");
        size_t slash = s.find('/');
        if (slash != std::string::npos) {
            if (s.find('/', slash + 1) != std::string::npos)
                throw ValueError("Multiple slashes in rational");
            BigInt n = BigInt::from_string(trim_ws(std::string_view(s).substr(0, slash)));
            BigInt d = BigInt::from_string(trim_ws(std::string_view(s).substr(slash + 1)));
            return BigRat(std::move(n), std::move(d));
        }
        size_t i = 0;
        bool is_neg = false;
        if (s[i] == '+' || s[i] == '-') {
            is_neg = (s[i] == '-');
            ++i;
        }
        size_t dot = s.find('.', i);
        if (dot == std::string::npos) {
            BigInt n = BigInt::from_string(s);
            return BigRat(std::move(n), BigInt(1));
        }
        if (s.find('.', dot + 1) != std::string::npos)
            throw ValueError("Multiple dots in decimal");
        std::string_view int_part = std::string_view(s).substr(i, dot - i);
        std::string_view frac_part = std::string_view(s).substr(dot + 1);
        if (int_part.empty() && frac_part.empty()) throw ValueError("Empty decimal digits");
        std::string combined;
        if (is_neg) combined.push_back('-');
        combined.append(int_part);
        combined.append(frac_part);
        for (char c : int_part)
            if (!is_ascii_digit(c)) throw ValueError("Invalid decimal");
        for (char c : frac_part)
            if (!is_ascii_digit(c)) throw ValueError("Invalid decimal");
        BigInt n = BigInt::from_string(combined);
        BigInt d = BigInt::pow10(frac_part.size());
        return BigRat(std::move(n), std::move(d));
    }

    bool is_zero() const { return num.is_zero(); }
    bool is_integer() const { return den == BigInt(1); }
    bool fits_i64() const { return num.fits_i64() && den.fits_i64(); }

    BigRat operator-() const { return BigRat(-num, den); }
    BigRat operator+(const BigRat &o) const { return BigRat(num * o.den + o.num * den, den * o.den); }
    BigRat operator-(const BigRat &o) const { return BigRat(num * o.den - o.num * den, den * o.den); }
    BigRat operator*(const BigRat &o) const { return BigRat(num * o.num, den * o.den); }
    BigRat operator/(const BigRat &o) const {
        if (o.is_zero()) throw std::domain_error("Division by zero");
        return BigRat(num * o.den, den * o.num);
    }

    bool operator==(const BigRat &o) const { return num == o.num && den == o.den; }
    bool operator!=(const BigRat &o) const { return !(*this == o); }
    bool operator<(const BigRat &o) const { return num * o.den < o.num * den; }
    bool operator<=(const BigRat &o) const { return num * o.den <= o.num * den; }
    bool operator>(const BigRat &o) const { return num * o.den > o.num * den; }
    bool operator>=(const BigRat &o) const { return num * o.den >= o.num * den; }

    std::string to_fraction_string() const {
        if (den == BigInt(1)) return num.to_string();
        return num.to_string() + "/" + den.to_string();
    }

    /* Exact port of moc_temperature.display(value). */
    std::string display() const {
        BigInt d = den;
        size_t count2 = 0;
        while (d.mod_u32(2) == 0) {
            d = d.div_u32_exact(2);
            ++count2;
        }
        size_t count5 = 0;
        while (d.mod_u32(5) == 0) {
            d = d.div_u32_exact(5);
            ++count5;
        }
        if (d != BigInt(1)) return to_fraction_string();
        size_t places = std::max(count2, count5);
        std::string sign = num.neg ? "-" : "";
        BigInt scaled = (num.abs() * BigInt::pow10(places)) / den;
        std::string digits = scaled.to_string();
        if (digits.size() < places + 1) {
            digits.insert(0, (places + 1) - digits.size(), '0');
        }
        if (places == 0) return sign + digits;
        size_t split = digits.size() - places;
        return sign + digits.substr(0, split) + "." + digits.substr(split);
    }

    /* Exact port of moc_money_learning.cents(value): round half up to cents. */
    std::string cents() const {
        BigRat pennies = (*this) * BigRat(100) + BigRat(BigInt(1), BigInt(2));
        auto [units, _rem] = BigInt::floordiv_mod_pos(pennies.num, pennies.den);
        auto [dollars, rem_cents] = BigInt::floordiv_mod_pos(units, BigInt(100));
        char cbuf[8];
        std::snprintf(cbuf, sizeof(cbuf), "%02u", static_cast<unsigned>(rem_cents.to_i64()));
        return dollars.to_string() + "." + cbuf;
    }
};

/* ============================================================================
 * Crypto, Checksum, Hex & JSON Serialization Helpers
 * ============================================================================ */

inline Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    SHA256(static_cast<const unsigned char *>(data), len, d.data());
    return d;
}

inline std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.resize(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out[2 * i] = kHex[(data[i] >> 4) & 0xF];
        out[2 * i + 1] = kHex[data[i] & 0xF];
    }
    return out;
}

inline std::string to_hex(const Digest &d) { return to_hex(d.data(), d.size()); }

inline std::string sha256_hex(std::string_view sv) {
    return to_hex(sha256_bytes(sv.data(), sv.size()));
}

inline std::string sha256_hex(const void *data, size_t len) {
    return to_hex(sha256_bytes(data, len));
}

inline uint32_t crc32_bytes(const uint8_t *data, size_t len) {
    uLong c = ::crc32(0L, Z_NULL, 0);
    if (len > 0) c = ::crc32(c, data, static_cast<uInt>(len));
    return static_cast<uint32_t>(c & 0xFFFFFFFFUL);
}

inline int hex_nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

inline bool is_hex64(std::string_view s) {
    if (s.size() != 64) return false;
    for (char c : s) {
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    return true;
}

inline bool from_hex(std::string_view hex, Bytes &out) {
    if (hex.size() % 2 != 0) return false;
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

inline bool from_hex32(std::string_view hex, Digest &out) {
    if (hex.size() != 64) return false;
    for (size_t i = 0; i < 32; ++i) {
        int hi = hex_nibble(hex[2 * i]);
        int lo = hex_nibble(hex[2 * i + 1]);
        if (hi < 0 || lo < 0) return false;
        out[i] = static_cast<uint8_t>((hi << 4) | lo);
    }
    return true;
}

/* Exact Python `json.dumps(val, sort_keys=True)` with default (", ", ": ") separators
 * and ensure_ascii=True (used by moc_learned_order.py for model version SHA-256). */
inline void write_py_json_escaped(std::string &out, std::string_view s) {
    out.push_back('"');
    for (size_t i = 0; i < s.size();) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c == '"') { out += "\\\""; ++i; }
        else if (c == '\\') { out += "\\\\"; ++i; }
        else if (c == '\b') { out += "\\b"; ++i; }
        else if (c == '\f') { out += "\\f"; ++i; }
        else if (c == '\n') { out += "\\n"; ++i; }
        else if (c == '\r') { out += "\\r"; ++i; }
        else if (c == '\t') { out += "\\t"; ++i; }
        else if (c < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof(buf), "\\u%04x", c);
            out += buf;
            ++i;
        } else if (c < 0x80) {
            out.push_back(static_cast<char>(c));
            ++i;
        } else {
            uint32_t cp = 0;
            if ((c & 0xE0) == 0xC0 && i + 1 < s.size()) {
                cp = ((c & 0x1F) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3F);
                i += 2;
            } else if ((c & 0xF0) == 0xE0 && i + 2 < s.size()) {
                cp = ((c & 0x0F) << 12) | ((static_cast<unsigned char>(s[i + 1]) & 0x3F) << 6) |
                     (static_cast<unsigned char>(s[i + 2]) & 0x3F);
                i += 3;
            } else if ((c & 0xF8) == 0xF0 && i + 3 < s.size()) {
                cp = ((c & 0x07) << 18) | ((static_cast<unsigned char>(s[i + 1]) & 0x3F) << 12) |
                     ((static_cast<unsigned char>(s[i + 2]) & 0x3F) << 6) |
                     (static_cast<unsigned char>(s[i + 3]) & 0x3F);
                i += 4;
            } else {
                cp = c;
                ++i;
            }
            if (cp <= 0xFFFF) {
                char buf[8];
                std::snprintf(buf, sizeof(buf), "\\u%04x", cp);
                out += buf;
            } else {
                cp -= 0x10000;
                uint32_t hi = 0xD800 + (cp >> 10);
                uint32_t lo = 0xDC00 + (cp & 0x3FF);
                char buf[16];
                std::snprintf(buf, sizeof(buf), "\\u%04x\\u%04x", hi, lo);
                out += buf;
            }
        }
    }
    out.push_back('"');
}

inline void dump_py_json_sorted(std::string &out, const json &j) {
    if (j.is_null()) {
        out += "null";
    } else if (j.is_boolean()) {
        out += j.get<bool>() ? "true" : "false";
    } else if (j.is_number_integer()) {
        out += std::to_string(j.get<int64_t>());
    } else if (j.is_number_unsigned()) {
        out += std::to_string(j.get<uint64_t>());
    } else if (j.is_number_float()) {
        out += j.dump();
    } else if (j.is_string()) {
        write_py_json_escaped(out, j.get_ref<const std::string &>());
    } else if (j.is_array()) {
        out.push_back('[');
        for (size_t i = 0; i < j.size(); ++i) {
            if (i > 0) out += ", ";
            dump_py_json_sorted(out, j[i]);
        }
        out.push_back(']');
    } else if (j.is_object()) {
        out.push_back('{');
        bool first = true;
        for (auto it = j.begin(); it != j.end(); ++it) {
            if (!first) out += ", ";
            first = false;
            write_py_json_escaped(out, it.key());
            out += ": ";
            dump_py_json_sorted(out, it.value());
        }
        out.push_back('}');
    }
}

inline std::string python_default_json_sorted(const json &j) {
    std::string out;
    dump_py_json_sorted(out, j);
    return out;
}

/* ============================================================================
 * RAII Wrappers for libanpm_store.so & libanpm_transport.so
 * ============================================================================ */

struct StoreStr {
    char *p = nullptr;
    StoreStr() = default;
    ~StoreStr() { if (p) anpm_store_free(p); }
    StoreStr(const StoreStr &) = delete;
    StoreStr &operator=(const StoreStr &) = delete;
    char **out() {
        if (p) { anpm_store_free(p); p = nullptr; }
        return &p;
    }
    std::string_view sv() const { return p ? std::string_view(p) : std::string_view{}; }
};

struct TransportStr {
    char *p = nullptr;
    TransportStr() = default;
    ~TransportStr() { if (p) anpm_transport_free(p); }
    TransportStr(const TransportStr &) = delete;
    TransportStr &operator=(const TransportStr &) = delete;
    char **out() {
        if (p) { anpm_transport_free(p); p = nullptr; }
        return &p;
    }
    std::string_view sv() const { return p ? std::string_view(p) : std::string_view{}; }
};

struct StoreHandle {
    anpm_store *handle = nullptr;
    fs::path dir;
    explicit StoreHandle(const char *store_path) {
        if (!store_path || !*store_path) {
            throw std::runtime_error("Empty store_path");
        }
        dir = fs::path(store_path);
        handle = anpm_store_open(store_path, 64ULL * 1024ULL * 1024ULL, "always", 16, nullptr, nullptr);
        if (!handle) {
            const char *err = anpm_store_last_error();
            throw std::runtime_error(err && *err ? err : "Failed to open ANPM store");
        }
    }
    ~StoreHandle() {
        if (handle) anpm_store_close(handle);
    }
    StoreHandle(const StoreHandle &) = delete;
    StoreHandle &operator=(const StoreHandle &) = delete;
};

inline std::string canonical_json_str(const json &j) {
    std::string raw = j.dump();
    StoreStr out;
    if (anpm_canonical_json(raw.c_str(), out.out()) != 1 || !out.p) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_canonical_json failed");
    }
    return std::string(out.sv());
}

inline std::string contract_id_hex(const json &contract) {
    std::string raw = contract.dump();
    char hex[65]{};
    if (anpm_contract_id(raw.c_str(), hex) != 1) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_contract_id failed");
    }
    return std::string(hex, 64);
}

inline std::optional<json> store_lookup_execution(anpm_store *store, const json &contract) {
    std::string c = contract.dump();
    StoreStr out;
    int rc = anpm_store_lookup_execution(store, c.c_str(), out.out());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_lookup_execution failed");
    }
    if (rc == 0 || !out.p) return std::nullopt;
    return json::parse(out.sv());
}

inline std::optional<json> store_lookup_full(anpm_store *store, const json &contract) {
    std::string c = contract.dump();
    StoreStr out;
    int rc = anpm_store_lookup(store, c.c_str(), out.out());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_lookup failed");
    }
    if (rc == 0 || !out.p) return std::nullopt;
    return json::parse(out.sv());
}

inline json store_admit(anpm_store *store, const json &contract, const json &program,
                        const json &evidence, const json *graph_or_null) {
    std::string c = contract.dump();
    std::string p = program.dump();
    std::string e = evidence.dump();
    std::string g;
    const char *gp = nullptr;
    if (graph_or_null) {
        g = graph_or_null->dump();
        gp = g.c_str();
    }
    StoreStr out;
    int rc = anpm_store_admit(store, c.c_str(), p.c_str(), e.c_str(), gp, out.out());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_admit failed");
    }
    return out.p ? json::parse(out.sv()) : json::object();
}

inline bool link_resolve(const std::string &store_dir, const json &parent,
                         const std::string &role, const json &target,
                         const std::string &input_type, const std::string &output_type) {
    std::string p = parent.dump();
    std::string t = target.dump();
    int rc = anpm_link_resolve(store_dir.c_str(), p.c_str(), role.c_str(),
                               t.c_str(), input_type.c_str(), output_type.c_str());
    return rc == 1;
}

inline json link_remember(const std::string &store_dir, const json &parent,
                          const std::string &role, const json &target,
                          const std::string &input_type, const std::string &output_type) {
    std::string p = parent.dump();
    std::string t = target.dump();
    StoreStr out;
    int rc = anpm_link_remember(store_dir.c_str(), p.c_str(), role.c_str(),
                                t.c_str(), input_type.c_str(), output_type.c_str(),
                                nullptr, nullptr, nullptr, out.out());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_link_remember failed");
    }
    return out.p ? json::parse(out.sv()) : json::object();
}

/* ============================================================================
 * Durable Filesystem & Locking Helpers
 * ============================================================================ */

inline void fsync_dir_path(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY);
    if (fd < 0) throw std::runtime_error("Cannot open directory for fsync: " + dir.string());
    int rc = ::fsync(fd);
    int saved = errno;
    ::close(fd);
    if (rc != 0) throw std::runtime_error("fsync directory failed: " + std::string(std::strerror(saved)));
}

inline void ensure_dir_synced(const fs::path &dir) {
    std::error_code ec;
    if (fs::is_directory(dir, ec)) return;
    if (dir.has_parent_path() && dir.parent_path() != dir) {
        ensure_dir_synced(dir.parent_path());
    }
    fs::create_directory(dir, ec);
    if (ec && !fs::is_directory(dir)) {
        throw std::runtime_error("Failed to create directory: " + dir.string() + ": " + ec.message());
    }
    if (dir.has_parent_path() && dir.parent_path() != dir) {
        fsync_dir_path(dir.parent_path());
    }
}

struct FileLock {
    int fd = -1;
    explicit FileLock(const fs::path &lock_path) {
        if (lock_path.has_parent_path()) {
            std::error_code ec;
            fs::create_directories(lock_path.parent_path(), ec);
        }
        fd = ::open(lock_path.c_str(), O_CREAT | O_RDWR, 0644);
        if (fd < 0) throw std::runtime_error("Cannot open lock file: " + lock_path.string());
        if (::flock(fd, LOCK_EX) != 0) {
            int saved = errno;
            ::close(fd);
            fd = -1;
            throw std::runtime_error("flock failed: " + std::string(std::strerror(saved)));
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

inline void atomic_write_bytes(const fs::path &target, const uint8_t *data, size_t len) {
    ensure_dir_synced(target.parent_path());
    std::string tmpl = (target.parent_path() / (target.filename().string() + ".tmpXXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) {
        throw std::runtime_error("mkstemp failed for " + target.string() + ": " + std::strerror(errno));
    }
    std::string tmp_path(buf.data());
    try {
        size_t written = 0;
        while (written < len) {
            ssize_t n = ::write(fd, data + written, len - written);
            if (n < 0) {
                if (errno == EINTR) continue;
                throw std::runtime_error("write failed: " + std::string(std::strerror(errno)));
            }
            written += static_cast<size_t>(n);
        }
        if (::fsync(fd) != 0) {
            throw std::runtime_error("fsync failed: " + std::string(std::strerror(errno)));
        }
        ::close(fd);
        fd = -1;
        if (::rename(tmp_path.c_str(), target.c_str()) != 0) {
            throw std::runtime_error("rename failed: " + std::string(std::strerror(errno)));
        }
        fsync_dir_path(target.parent_path());
    } catch (...) {
        if (fd >= 0) ::close(fd);
        ::unlink(tmp_path.c_str());
        throw;
    }
}

inline void write_durable_json(const fs::path &target, const json &val) {
    std::string text = val.dump(2) + "\n";
    atomic_write_bytes(target, reinterpret_cast<const uint8_t *>(text.data()), text.size());
}

inline Bytes read_file_bytes(const fs::path &p) {
    std::ifstream ifs(p, std::ios::binary);
    if (!ifs) throw std::runtime_error("Cannot open file: " + p.string());
    ifs.seekg(0, std::ios::end);
    std::streamoff sz = ifs.tellg();
    if (sz < 0) throw std::runtime_error("Cannot stat file size: " + p.string());
    ifs.seekg(0, std::ios::beg);
    Bytes out(static_cast<size_t>(sz));
    if (sz > 0 && !ifs.read(reinterpret_cast<char *>(out.data()), sz)) {
        throw std::runtime_error("Failed to read file: " + p.string());
    }
    return out;
}

inline std::optional<fs::path> find_repo_file(std::string_view rel_path) {
    std::error_code ec;
    fs::path cur = fs::current_path(ec);
    for (int depth = 0; depth < 8 && !cur.empty(); ++depth) {
        fs::path cand = cur / rel_path;
        if (fs::is_regular_file(cand, ec)) return cand;
        if (!cur.has_parent_path() || cur.parent_path() == cur) break;
        cur = cur.parent_path();
    }
    fs::path fallback = fs::path("/home/david/projects/anpm") / rel_path;
    if (fs::is_regular_file(fallback, ec)) return fallback;
    return std::nullopt;
}

/* ============================================================================
 * Shared Backtracking Phrase Combinator (stack-safe replacement for Python re)
 * ============================================================================ */

using Positions = std::vector<size_t>;

inline void dedup_pos(Positions &ps) {
    if (ps.size() <= 1) return;
    std::sort(ps.begin(), ps.end());
    ps.erase(std::unique(ps.begin(), ps.end()), ps.end());
}

inline Positions m_lit(std::string_view s, const Positions &in, std::string_view lit) {
    Positions out;
    for (size_t p : in) {
        if (p + lit.size() <= s.size() && s.substr(p, lit.size()) == lit) {
            out.push_back(p + lit.size());
        }
    }
    return out;
}

inline Positions m_opt_lit(std::string_view s, const Positions &in, std::string_view lit) {
    Positions out = in;
    for (size_t p : in) {
        if (p + lit.size() <= s.size() && s.substr(p, lit.size()) == lit) {
            out.push_back(p + lit.size());
        }
    }
    dedup_pos(out);
    return out;
}

inline Positions m_any(std::string_view s, const Positions &in,
                       const std::initializer_list<std::string_view> &alts) {
    Positions out;
    for (size_t p : in) {
        for (auto a : alts) {
            if (p + a.size() <= s.size() && s.substr(p, a.size()) == a) {
                out.push_back(p + a.size());
            }
        }
    }
    dedup_pos(out);
    return out;
}

inline Positions m_opt_any(std::string_view s, const Positions &in,
                           const std::initializer_list<std::string_view> &alts) {
    Positions out = in;
    for (size_t p : in) {
        for (auto a : alts) {
            if (p + a.size() <= s.size() && s.substr(p, a.size()) == a) {
                out.push_back(p + a.size());
            }
        }
    }
    dedup_pos(out);
    return out;
}

inline Positions m_union(Positions a, const Positions &b) {
    a.insert(a.end(), b.begin(), b.end());
    dedup_pos(a);
    return a;
}

inline bool has_end(const Positions &ps, size_t len) {
    return std::find(ps.begin(), ps.end(), len) != ps.end();
}

/* ============================================================================
 * Shared Symbolic Expression Tree, Polynomial, Teacher Graph & Public Slots
 * (implemented in src/money_order.cpp and src/retail_context.cpp)
 * ============================================================================ */

constexpr const char *kExprDagSchema = "anpm.expression-dag.v1";
constexpr const char *kPctEquationPolicy = "percentage-equation-v1";
constexpr const char *kPctBankDigest =
    "149c39d5ac16d8af7349cbe2a3a8730c7369b055bcffffc69c9d089133979cef";

struct SymTree {
    std::string op;    // "base", "rate", "constant", "add", "subtract", "multiply", "divide"
    std::string value; // for "constant": "1" or "100"
    std::shared_ptr<const SymTree> left;
    std::shared_ptr<const SymTree> right;

    bool operator==(const SymTree &o) const {
        if (op != o.op || value != o.value) return false;
        if (static_cast<bool>(left) != static_cast<bool>(o.left)) return false;
        if (static_cast<bool>(right) != static_cast<bool>(o.right)) return false;
        if (left && !(*left == *o.left)) return false;
        if (right && !(*right == *o.right)) return false;
        return true;
    }

    bool operator<(const SymTree &o) const {
        if (op != o.op) return op < o.op;
        if (value != o.value) return value < o.value;
        if (static_cast<bool>(left) != static_cast<bool>(o.left))
            return static_cast<bool>(left) < static_cast<bool>(o.left);
        if (left) {
            if (*left < *o.left) return true;
            if (*o.left < *left) return false;
        }
        if (static_cast<bool>(right) != static_cast<bool>(o.right))
            return static_cast<bool>(right) < static_cast<bool>(o.right);
        if (right) return *right < *o.right;
        return false;
    }
};

using SymPtr = std::shared_ptr<const SymTree>;
using Poly = std::map<std::pair<int, int>, BigRat>;

SymPtr make_leaf(std::string op, std::string value = "");
SymPtr make_bin(std::string op, SymPtr lhs, SymPtr rhs);
Poly compute_polynomial(const SymTree &tree);
json pack_sym_tree(const SymTree &tree, bool rename_rate_to_parameter = false);

/* Execute an anpm.expression-dag.v1 graph using moc_teacher_graph.execute semantics.
 * Returns {answer_string, numeric_value}. Optional node_trace appends trace objects. */
std::pair<std::string, BigRat> execute_teacher_graph(const json &graph, const json &bindings,
                                                     json *node_trace_out = nullptr,
                                                     std::string_view target_id_for_trace = "");

/* Public binding slots() exact parity with moc_public_binding.slots(prompt). */
struct PublicSlotsResult {
    json bindings; // {"base": b, "rate": r, "unit": canonical_unit}
    std::pair<size_t, size_t> base_span;
    std::pair<size_t, size_t> rate_span;
    std::string raw_unit;
};
PublicSlotsResult public_binding_slots(std::string_view prompt);

} // namespace anpm::retail
