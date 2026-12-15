#include "percentage_keys.hpp"
#include "engine_internal.hpp"
#include "semantic.hpp"

#include <openssl/rand.h>
#include <openssl/sha.h>

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <mutex>
#include <random>
#include <regex>
#include <sstream>

namespace anpm::eng {

/* ============================================================================
 * 1. Thread-Local Errors, Allocations & ContextVars
 * ============================================================================ */

namespace {
thread_local std::string g_last_error;
thread_local bool g_router_probing = false;
thread_local bool g_teacher_blocked = false;
thread_local std::optional<std::pair<std::string, json>> g_teacher_history;
} // namespace

void clear_error() { g_last_error.clear(); }
void set_error(const std::string &msg) { g_last_error = msg; }
const char *last_error_cstr() { return g_last_error.c_str(); }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

bool is_router_probing() { return g_router_probing; }
ScopedRouterProbing::ScopedRouterProbing(bool v) : prev(g_router_probing) { g_router_probing = v; }
ScopedRouterProbing::~ScopedRouterProbing() { g_router_probing = prev; }

bool is_teacher_blocked() { return g_teacher_blocked; }
ScopedTeacherBlocked::ScopedTeacherBlocked(bool v) : prev(g_teacher_blocked) {
    g_teacher_blocked = v;
}
ScopedTeacherBlocked::~ScopedTeacherBlocked() { g_teacher_blocked = prev; }

json active_teacher_messages(const std::string &prompt) {
    if (g_teacher_history && g_teacher_history->first == prompt) {
        return g_teacher_history->second;
    }
    return json::array();
}

ScopedTeacherHistory::ScopedTeacherHistory(const std::string &prompt, json messages)
    : prev(std::move(g_teacher_history)) {
    g_teacher_history = std::make_pair(prompt, std::move(messages));
}

ScopedTeacherHistory::~ScopedTeacherHistory() { g_teacher_history = std::move(prev); }

/* ============================================================================
 * 2. Crypto, Encoding & Canonical JSON
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, d.data())) {
        throw std::runtime_error("SHA-256 failed");
    }
    return d;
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
std::string sha256_hex(const void *data, size_t len) { return to_hex(sha256_bytes(data, len)); }
std::string sha256_hex(std::string_view sv) { return sha256_hex(sv.data(), sv.size()); }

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

std::string base64_encode(const uint8_t *data, size_t len) {
    static constexpr char kTbl[] =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    out.reserve(((len + 2) / 3) * 4);
    for (size_t i = 0; i < len; i += 3) {
        uint32_t v = static_cast<uint32_t>(data[i]) << 16;
        if (i + 1 < len) v |= static_cast<uint32_t>(data[i + 1]) << 8;
        if (i + 2 < len) v |= static_cast<uint32_t>(data[i + 2]);
        out.push_back(kTbl[(v >> 18) & 0x3FU]);
        out.push_back(kTbl[(v >> 12) & 0x3FU]);
        out.push_back((i + 1 < len) ? kTbl[(v >> 6) & 0x3FU] : '=');
        out.push_back((i + 2 < len) ? kTbl[v & 0x3FU] : '=');
    }
    return out;
}

Bytes base64_decode_strict(std::string_view b64) {
    if (b64.size() % 4 != 0) throw std::invalid_argument("Invalid base64 length");
    static const std::array<int8_t, 256> kTable = [] {
        std::array<int8_t, 256> t{};
        t.fill(-1);
        for (int i = 0; i < 26; ++i) t[static_cast<size_t>('A' + i)] = static_cast<int8_t>(i);
        for (int i = 0; i < 26; ++i) t[static_cast<size_t>('a' + i)] = static_cast<int8_t>(26 + i);
        for (int i = 0; i < 10; ++i) t[static_cast<size_t>('0' + i)] = static_cast<int8_t>(52 + i);
        t[static_cast<size_t>('+')] = 62;
        t[static_cast<size_t>('/')] = 63;
        return t;
    }();
    Bytes out;
    out.reserve((b64.size() / 4) * 3);
    for (size_t i = 0; i < b64.size(); i += 4) {
        int c0 = kTable[static_cast<unsigned char>(b64[i])];
        int c1 = kTable[static_cast<unsigned char>(b64[i + 1])];
        bool p2 = (b64[i + 2] == '=');
        bool p3 = (b64[i + 3] == '=');
        if (c0 < 0 || c1 < 0) throw std::invalid_argument("Invalid base64 character");
        if (p2 && !p3) throw std::invalid_argument("Invalid base64 padding");
        if ((p2 || p3) && i + 4 != b64.size()) throw std::invalid_argument("Invalid base64 padding");
        int c2 = p2 ? 0 : kTable[static_cast<unsigned char>(b64[i + 2])];
        int c3 = p3 ? 0 : kTable[static_cast<unsigned char>(b64[i + 3])];
        if (c2 < 0 || c3 < 0) throw std::invalid_argument("Invalid base64 character");
        uint32_t v = (static_cast<uint32_t>(c0) << 18) | (static_cast<uint32_t>(c1) << 12) |
                     (static_cast<uint32_t>(c2) << 6) | static_cast<uint32_t>(c3);
        out.push_back(static_cast<uint8_t>((v >> 16) & 0xFFU));
        if (!p2) out.push_back(static_cast<uint8_t>((v >> 8) & 0xFFU));
        if (!p3) out.push_back(static_cast<uint8_t>(v & 0xFFU));
    }
    return out;
}

std::string canonical_json(const json &j) {
    std::string raw = j.dump();
    char *out = nullptr;
    if (anpm_canonical_json(raw.c_str(), &out) == 1 && out) {
        std::string res(out);
        anpm_store_free(out);
        return res;
    }
    if (out) anpm_store_free(out);
    return j.dump(-1, ' ', true);
}

std::string contract_id_cpp(const json &contract) {
    std::string raw = contract.dump();
    char hex[65]{};
    if (anpm_contract_id(raw.c_str(), hex) == 1) return std::string(hex);
    return sha256_hex(canonical_json(contract));
}

std::string uuid4_hex() {
    uint8_t buf[16]{};
    if (RAND_bytes(buf, 16) != 1) {
        std::random_device rd;
        for (uint8_t &b : buf) b = static_cast<uint8_t>(rd() & 0xFFU);
    }
    buf[6] = static_cast<uint8_t>((buf[6] & 0x0FU) | 0x40U);
    buf[8] = static_cast<uint8_t>((buf[8] & 0x3FU) | 0x80U);
    return to_hex(buf, 16);
}

/* ============================================================================
 * 3. String & UTF-8 Helpers
 * ============================================================================ */

std::string ascii_lower(std::string_view s) {
    std::string out(s.size(), '\0');
    for (size_t i = 0; i < s.size(); ++i) out[i] = ascii_tolower_char(s[i]);
    return out;
}

std::string trim_ws(std::string_view s) {
    size_t a = 0, b = s.size();
    while (a < b && is_ascii_space(s[a])) ++a;
    while (b > a && is_ascii_space(s[b - 1])) --b;
    return std::string(s.substr(a, b - a));
}

std::string collapse_ws(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    bool in_sp = true;
    for (char c : s) {
        if (is_ascii_space(c)) {
            if (!in_sp) {
                out.push_back(' ');
                in_sp = true;
            }
        } else {
            out.push_back(c);
            in_sp = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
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
    size_t i = 0, n = s.size();
    while (i < n) {
        while (i < n && is_ascii_space(s[i])) ++i;
        size_t st = i;
        while (i < n && !is_ascii_space(s[i])) ++i;
        if (i > st) out.emplace_back(s.substr(st, i - st));
    }
    return out;
}

size_t utf8_codepoint_len(std::string_view s) {
    size_t count = 0;
    for (unsigned char c : s) {
        if ((c & 0xC0U) != 0x80U) ++count;
    }
    return count;
}

std::string utf8_truncate_cp(std::string_view s, size_t max_cp) {
    size_t count = 0;
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if ((c & 0xC0U) != 0x80U) {
            if (count == max_cp) break;
            ++count;
        }
        ++i;
    }
    return std::string(s.substr(0, i));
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

/* ============================================================================
 * 4. Exact Rational Arithmetic (__int128)
 * ============================================================================ */

namespace {
__int128 abs128(__int128 x) { return x < 0 ? -x : x; }
__int128 gcd128(__int128 a, __int128 b) {
    a = abs128(a);
    b = abs128(b);
    while (b != 0) {
        __int128 r = a % b;
        a = b;
        b = r;
    }
    return a == 0 ? 1 : a;
}
std::string i128_to_str(__int128 v) {
    if (v == 0) return "0";
    bool neg = v < 0;
    unsigned __int128 u =
        neg ? static_cast<unsigned __int128>(-(v + 1)) + 1 : static_cast<unsigned __int128>(v);
    std::string out;
    while (u > 0) {
        out.push_back(static_cast<char>('0' + (u % 10)));
        u /= 10;
    }
    if (neg) out.push_back('-');
    std::reverse(out.begin(), out.end());
    return out;
}
} // namespace

Rat::Rat(__int128 n, __int128 d) {
    if (d == 0) throw std::invalid_argument("Zero denominator");
    if (d < 0) {
        n = -n;
        d = -d;
    }
    __int128 g = gcd128(n, d);
    num = n / g;
    den = d / g;
}

std::optional<Rat> Rat::parse(std::string_view sv) {
    std::string s = trim_ws(sv);
    if (s.empty()) return std::nullopt;
    size_t slash = s.find('/');
    if (slash != std::string::npos) {
        auto a = Rat::parse(std::string_view(s).substr(0, slash));
        auto b = Rat::parse(std::string_view(s).substr(slash + 1));
        if (!a || !b || b->num == 0) return std::nullopt;
        return *a / *b;
    }
    bool neg = false;
    size_t i = 0;
    if (s[i] == '+' || s[i] == '-') {
        neg = (s[i] == '-');
        ++i;
    }
    if (i >= s.size()) return std::nullopt;
    __int128 int_part = 0;
    __int128 frac_part = 0;
    __int128 scale = 1;
    bool seen_digit = false;
    bool seen_dot = false;
    for (; i < s.size(); ++i) {
        char c = s[i];
        if (c == '.') {
            if (seen_dot) return std::nullopt;
            seen_dot = true;
        } else if (is_ascii_digit(c)) {
            seen_digit = true;
            int d = c - '0';
            if (!seen_dot) {
                int_part = int_part * 10 + d;
            } else {
                frac_part = frac_part * 10 + d;
                scale *= 10;
            }
        } else {
            return std::nullopt;
        }
    }
    if (!seen_digit) return std::nullopt;
    __int128 total = int_part * scale + frac_part;
    if (neg) total = -total;
    return Rat(total, scale);
}

std::string Rat::to_decimal_str(int places) const {
    __int128 pow10 = 1;
    for (int i = 0; i < places; ++i) pow10 *= 10;
    bool neg = num < 0;
    __int128 an = abs128(num);
    __int128 scaled = (an * pow10 * 2 + den) / (2 * den);
    __int128 ip = scaled / pow10;
    __int128 fp = scaled % pow10;
    std::string out;
    if (neg && scaled > 0) out.push_back('-');
    out += i128_to_str(ip);
    if (places > 0) {
        out.push_back('.');
        std::string fs = i128_to_str(fp);
        if (static_cast<int>(fs.size()) < places) {
            out.append(static_cast<size_t>(places - static_cast<int>(fs.size())), '0');
        }
        out += fs;
    }
    return out;
}

std::string Rat::to_compact_str() const {
    if (den == 1) return i128_to_str(num);
    /* Check if terminating decimal (den = 2^a * 5^b) */
    __int128 d = den;
    int a = 0, b = 0;
    while (d % 2 == 0) {
        d /= 2;
        ++a;
    }
    while (d % 5 == 0) {
        d /= 5;
        ++b;
    }
    if (d == 1) {
        int places = std::max(a, b);
        std::string s = to_decimal_str(places);
        if (s.find('.') != std::string::npos) {
            while (!s.empty() && s.back() == '0') s.pop_back();
            if (!s.empty() && s.back() == '.') s.pop_back();
        }
        return s;
    }
    return i128_to_str(num) + "/" + i128_to_str(den);
}

Rat Rat::operator+(const Rat &o) const { return Rat(num * o.den + o.num * den, den * o.den); }
Rat Rat::operator-(const Rat &o) const { return Rat(num * o.den - o.num * den, den * o.den); }
Rat Rat::operator*(const Rat &o) const { return Rat(num * o.num, den * o.den); }
Rat Rat::operator/(const Rat &o) const { return Rat(num * o.den, den * o.num); }

/* ============================================================================
 * 5. Time, Timezone & Durable Filesystem Helpers
 * ============================================================================ */

std::string ParsedInstant::iso_utc() {
    int64_t secs = epoch_us / 1000000LL;
    int64_t usec = epoch_us % 1000000LL;
    if (usec < 0) {
        usec += 1000000LL;
        --secs;
    }
    std::time_t tt = static_cast<std::time_t>(secs);
    std::tm tm_utc{};
    ::gmtime_r(&tt, &tm_utc);
    char buf[64]{};
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02d", tm_utc.tm_year + 1900,
                  tm_utc.tm_mon + 1, tm_utc.tm_mday, tm_utc.tm_hour, tm_utc.tm_min, tm_utc.tm_sec);
    std::string out(buf);
    if (usec != 0) {
        char ub[32]{};
        std::snprintf(ub, sizeof(ub), ".%06lld", static_cast<long long>(usec));
        out += ub;
    }
    out += "+00:00";
    return out;
}

ParsedInstant parse_clock_value(const std::optional<std::string> &iso_opt) {
    if (!iso_opt.has_value() || iso_opt->empty()) {
        auto now = std::chrono::system_clock::now();
        int64_t us =
            std::chrono::duration_cast<std::chrono::microseconds>(now.time_since_epoch()).count();
        return ParsedInstant{us, 0};
    }
    const std::string &s = *iso_opt;
    /* Strict ISO-8601 with required timezone offset (Z or ±HH:MM) */
    static const std::regex kIso(
        R"(^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,6}))?)?(Z|[+-]\d{2}:\d{2})$)",
        std::regex::ECMAScript);
    std::smatch m;
    if (!std::regex_match(s, m, kIso)) {
        throw std::invalid_argument("The reference clock needs a timezone offset.");
    }
    int yr = std::stoi(m[1].str());
    unsigned mo = static_cast<unsigned>(std::stoi(m[2].str()));
    unsigned dy = static_cast<unsigned>(std::stoi(m[3].str()));
    int hr = std::stoi(m[4].str());
    int mn = std::stoi(m[5].str());
    int sc = m[6].matched ? std::stoi(m[6].str()) : 0;
    int64_t usec = 0;
    if (m[7].matched) {
        std::string frac = m[7].str();
        while (frac.size() < 6) frac.push_back('0');
        usec = std::stoll(frac);
    }
    auto ymd = std::chrono::year{yr} / std::chrono::month{mo} / std::chrono::day{dy};
    if (!ymd.ok() || hr < 0 || hr > 23 || mn < 0 || mn > 59 || sc < 0 || sc > 59) {
        throw std::invalid_argument("Invalid calendar timestamp.");
    }
    int off_sec = 0;
    std::string tz = m[8].str();
    if (tz != "Z") {
        int sign = (tz[0] == '-') ? -1 : 1;
        int tzh = std::stoi(tz.substr(1, 2));
        int tzm = std::stoi(tz.substr(4, 2));
        if (tzh > 23 || tzm > 59) throw std::invalid_argument("Invalid timezone offset.");
        off_sec = sign * (tzh * 3600 + tzm * 60);
    }
    std::chrono::sys_days sd{ymd};
    int64_t total_sec =
        std::chrono::duration_cast<std::chrono::seconds>(sd.time_since_epoch()).count() +
        hr * 3600LL + mn * 60LL + sc - off_sec;
    return ParsedInstant{total_sec * 1000000LL + usec, off_sec};
}

void validate_iana_zone(const std::string &zone_name) {
    if (zone_name.empty()) throw std::invalid_argument("Empty timezone name");
    (void)std::chrono::locate_zone(zone_name);
}

std::string format_calendar_date_in_zone(const ParsedInstant &inst, const std::string &zone_name) {
    const auto *tz = std::chrono::locate_zone(zone_name);
    auto tp = std::chrono::sys_time<std::chrono::microseconds>{
        std::chrono::microseconds{inst.epoch_us}};
    auto zt = std::chrono::zoned_time{tz, tp};
    auto local_tp = zt.get_local_time();
    auto ld = std::chrono::floor<std::chrono::days>(local_tp);
    std::chrono::year_month_day ymd{ld};
    std::chrono::weekday wd{ld};
    static constexpr std::array<const char *, 7> kWdays = {
        "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"};
    char buf[64]{};
    std::snprintf(buf, sizeof(buf), "%s, %04d-%02u-%02u", kWdays[wd.c_encoding()],
                  static_cast<int>(ymd.year()), static_cast<unsigned>(ymd.month()),
                  static_cast<unsigned>(ymd.day()));
    return std::string(buf);
}

std::string format_local_now_iso_ms() {
    auto now = std::chrono::system_clock::now();
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()).count();
    std::time_t secs = static_cast<std::time_t>(ms / 1000);
    int rem_ms = static_cast<int>(ms % 1000);
    if (rem_ms < 0) {
        rem_ms += 1000;
        --secs;
    }
    std::tm lt{};
    ::localtime_r(&secs, &lt);
    long gmtoff = lt.tm_gmtoff;
    char sign = (gmtoff < 0) ? '-' : '+';
    long abs_off = std::labs(gmtoff);
    int oh = static_cast<int>(abs_off / 3600);
    int om = static_cast<int>((abs_off % 3600) / 60);
    char buf[64]{};
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02d.%03d%c%02d:%02d",
                  lt.tm_year + 1900, lt.tm_mon + 1, lt.tm_mday, lt.tm_hour, lt.tm_min, lt.tm_sec,
                  rem_ms, sign, oh, om);
    return std::string(buf);
}

std::string format_utc_now_z() {
    auto now = std::chrono::system_clock::now();
    std::time_t tt = std::chrono::system_clock::to_time_t(now);
    std::tm tm_utc{};
    ::gmtime_r(&tt, &tm_utc);
    char buf[96]{};
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02dZ", tm_utc.tm_year + 1900,
                  tm_utc.tm_mon + 1, tm_utc.tm_mday, tm_utc.tm_hour, tm_utc.tm_min, tm_utc.tm_sec);
    return std::string(buf);
}

int64_t perf_now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

double round_n(double val, int decimals) {
    double factor = std::pow(10.0, decimals);
    return std::round(val * factor) / factor;
}

void ensure_dir(const std::filesystem::path &dir) {
    if (dir.empty()) return;
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    if (ec) throw std::runtime_error("Cannot create directory " + dir.string() + ": " + ec.message());
}

void fsync_dir(const std::filesystem::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd >= 0) {
        (void)::fsync(fd);
        ::close(fd);
    }
}

void write_durable_bytes(const std::filesystem::path &path, const void *data, size_t len) {
    ensure_dir(path.parent_path());
    std::string tmpl = (path.parent_path() / (".tmp_" + uuid4_hex())).string();
    int fd = ::open(tmpl.c_str(), O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0600);
    if (fd < 0) throw std::runtime_error("Cannot create temp file in " + path.parent_path().string());
    const auto *p = static_cast<const uint8_t *>(data);
    size_t written = 0;
    while (written < len) {
        ssize_t n = ::write(fd, p + written, len - written);
        if (n < 0) {
            if (errno == EINTR) continue;
            ::close(fd);
            ::unlink(tmpl.c_str());
            throw std::runtime_error("Write failed for " + path.string());
        }
        written += static_cast<size_t>(n);
    }
    if (::fsync(fd) != 0) {
        ::close(fd);
        ::unlink(tmpl.c_str());
        throw std::runtime_error("fsync failed for " + path.string());
    }
    ::close(fd);
    if (::rename(tmpl.c_str(), path.c_str()) != 0) {
        ::unlink(tmpl.c_str());
        throw std::runtime_error("rename failed for " + path.string());
    }
    fsync_dir(path.parent_path());
}

void write_durable_json(const std::filesystem::path &path, const json &j, bool /*sort_keys*/) {
    std::string body = j.dump(2) + "\n";
    write_durable_bytes(path, body.data(), body.size());
}

Bytes read_file_bytes(const std::filesystem::path &path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    if (!in) throw std::runtime_error("Cannot open file " + path.string());
    std::streamsize sz = in.tellg();
    if (sz < 0) throw std::runtime_error("Cannot read size of " + path.string());
    Bytes buf(static_cast<size_t>(sz));
    in.seekg(0, std::ios::beg);
    if (sz > 0 && !in.read(reinterpret_cast<char *>(buf.data()), sz)) {
        throw std::runtime_error("Read failed for " + path.string());
    }
    return buf;
}

std::filesystem::path expand_resolve_path(const std::string &raw) {
    std::string s = raw;
    if (!s.empty() && s[0] == '~' && (s.size() == 1 || s[1] == '/')) {
        if (const char *home = std::getenv("HOME"); home && *home) {
            s = std::string(home) + s.substr(1);
        }
    }
    std::error_code ec;
    auto resolved = std::filesystem::weakly_canonical(std::filesystem::path(s), ec);
    return ec ? std::filesystem::path(s) : resolved;
}

std::filesystem::path default_checkpoint_dir() {
    if (const char *env = std::getenv("ANPM_CHECKPOINT_DIR"); env && *env) {
        return expand_resolve_path(env);
    }
    if (const char *xdg = std::getenv("XDG_STATE_HOME"); xdg && *xdg) {
        return expand_resolve_path(xdg) / "anpm/pathways";
    }
    const char *home = std::getenv("HOME");
    return expand_resolve_path(home ? home : ".") / ".local/state/anpm/pathways";
}

std::filesystem::path default_history_file() {
    if (const char *env = std::getenv("ANPM_MOC_HISTORY"); env && *env) {
        return expand_resolve_path(env);
    }
    if (const char *xdg = std::getenv("XDG_STATE_HOME"); xdg && *xdg) {
        return expand_resolve_path(xdg) / "anpm/moc-runs.jsonl";
    }
    const char *home = std::getenv("HOME");
    return expand_resolve_path(home ? home : ".") / ".local/state/anpm/moc-runs.jsonl";
}

FileLock::~FileLock() { release(); }

bool FileLock::acquire(const std::filesystem::path &lock_path, bool blocking) {
    release();
    ensure_dir(lock_path.parent_path());
    fd_ = ::open(lock_path.c_str(), O_CREAT | O_WRONLY | O_APPEND | O_CLOEXEC, 0644);
    if (fd_ < 0) throw std::runtime_error("Cannot open lock file " + lock_path.string());
    int flags = LOCK_EX | (blocking ? 0 : LOCK_NB);
    while (::flock(fd_, flags) != 0) {
        if (errno == EINTR) continue;
        if (!blocking && errno == EWOULDBLOCK) {
            ::close(fd_);
            fd_ = -1;
            return false;
        }
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error("Cannot acquire flock on " + lock_path.string());
    }
    return true;
}

void FileLock::release() {
    if (fd_ >= 0) {
        (void)::flock(fd_, LOCK_UN);
        ::close(fd_);
        fd_ = -1;
    }
}

/* ============================================================================
 * 6. RAII StoreHandle Wrapper
 * ============================================================================ */

StoreHandle::StoreHandle(const std::string &dir) : path(expand_resolve_path(dir)) {
    ptr = anpm_store_open(path.c_str(), 256ULL * 1024ULL * 1024ULL, "always", 1, nullptr, nullptr);
    if (!ptr) {
        throw std::runtime_error(std::string("Failed to open store: ") + anpm_store_last_error());
    }
}

StoreHandle::~StoreHandle() {
    if (ptr) anpm_store_close(ptr);
}

std::optional<json> StoreHandle::lookup(const json &contract) const {
    char *out = nullptr;
    int rc = anpm_store_lookup(ptr, contract.dump().c_str(), &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    if (rc == 0 || !out) return std::nullopt;
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

std::optional<json> StoreHandle::lookup_execution(const json &contract) const {
    char *out = nullptr;
    int rc = anpm_store_lookup_execution(ptr, contract.dump().c_str(), &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    if (rc == 0 || !out) return std::nullopt;
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

std::optional<json> StoreHandle::lookup_id(const std::string &hex_digest,
                                           bool include_evidence) const {
    char *out = nullptr;
    int rc = anpm_store_lookup_id(ptr, hex_digest.c_str(), include_evidence ? 1 : 0, &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    if (rc == 0 || !out) return std::nullopt;
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

std::optional<json> StoreHandle::lookup_execution_id(const std::string &hex_digest) const {
    char *out = nullptr;
    int rc = anpm_store_lookup_execution_id(ptr, hex_digest.c_str(), &out);
    if (rc < 0) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    if (rc == 0 || !out) return std::nullopt;
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

json StoreHandle::admit(const json &contract, const json &program, const json &evidence,
                        const json *graph) const {
    std::string g_str = graph ? graph->dump() : "";
    char *out = nullptr;
    int rc = anpm_store_admit(ptr, contract.dump().c_str(), program.dump().c_str(),
                              evidence.dump().c_str(), graph ? g_str.c_str() : nullptr, &out);
    if (rc != 1) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    json j = out ? json::parse(out) : json::object();
    if (out) anpm_store_free(out);
    return j;
}

json StoreHandle::records(bool include_evidence) const {
    char *out = nullptr;
    int rc = anpm_store_records(ptr, include_evidence ? 1 : 0, &out);
    if (rc != 1) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    json j = out ? json::parse(out) : json::array();
    if (out) anpm_store_free(out);
    return j;
}

json StoreHandle::snapshot(bool include_evidence) const {
    char *out = nullptr;
    int rc = anpm_store_snapshot(ptr, include_evidence ? 1 : 0, 0, &out);
    if (rc != 1) {
        if (out) anpm_store_free(out);
        throw std::runtime_error(anpm_store_last_error());
    }
    json j = out ? json::parse(out) : json::object();
    if (out) anpm_store_free(out);
    return j;
}

/* ============================================================================
 * 7. Pluggable Handler Registry (anpm_engine_register_handler)
 * ============================================================================ */

namespace {

struct RegisteredHandler {
    std::string name;
    int priority = 0;
    uint64_t seq = 0;
    anpm_engine_handler_cb cb = nullptr;
    void *ctx = nullptr;
};

std::mutex g_handlers_mu;
std::vector<RegisteredHandler> g_handlers;
uint64_t g_handler_seq = 0;

std::vector<RegisteredHandler> snapshot_handlers_in_range(int min_prio, int max_prio) {
    std::lock_guard<std::mutex> lk(g_handlers_mu);
    std::vector<RegisteredHandler> out;
    for (const auto &h : g_handlers) {
        if (h.priority >= min_prio && h.priority <= max_prio) out.push_back(h);
    }
    std::sort(out.begin(), out.end(), [](const RegisteredHandler &a, const RegisteredHandler &b) {
        if (a.priority != b.priority) return a.priority < b.priority;
        return a.seq < b.seq;
    });
    return out;
}

/* ============================================================================
 * 8. Teacher / Native Control (moc_client.py:native_control)
 * ============================================================================ */

constexpr int kGeneralBudget = 1024;
constexpr size_t kMaxRequestChars = 4096;

constexpr const char *kPercentPolicy =
    " If this is a single, fully specified percentage-change question, answer in exactly two plain-text lines. "
    "Put the numerical result followed by its unit on line one. On line two give one arithmetic equation using "
    "the supplied numbers, +, -, *, / and parentheses, ending with = and the result. "
    "Use decimal numerals without markdown or commentary. If the question is ambiguous, missing inputs, "
    "or asks for something else, address that request normally.";

constexpr const char *kPartPolicy =
    "Answer this explicit percentage-of-quantity question in two short plain-text lines. "
    "First give the result alone, with a unit only if the question supplied one. "
    "Then write one arithmetic equation showing your calculation, "
    "ending with = and the result. Write whole numbers as integers. End the equation with a newline.";

constexpr const char *kPartGrammar =
    "root ::= number unit? \"\\n\" expression \" = \" number \"\\n\"\n"
    "number ::= (\"0\" | [1-9] [0-9]{0,11}) (\".\" [0-9]{0,9} [1-9])?\n"
    "unit ::= \" \" [a-zA-Z]{1,12}\n"
    "expression ::= term (op term){1,3}\n"
    "term ::= number | \"(\" number op number \")\"\n"
    "op ::= \" \"? [*/+-] \" \"?\n";

constexpr const char *kClarificationTeacherPolicy =
    " If you can answer from the supplied information, answer normally. If a clarification is required, "
    "choose the single applicable sentence below and return it verbatim as the entire answer. "
    "If none applies, answer in your own words.\n"
    "Please provide the starting value and tell me which result you want.\n"
    "Please attach the oven image.\n"
    "Please provide a clearer oven image or type the displayed setting and unit.";

json visible_attempt_summary(const json &resp) {
    json out = json::object();
    for (const char *k : {"id", "answer", "finish_reason", "prompt_rows", "decode_rows",
                          "elapsed_ms", "engine_timings", "token_budget"}) {
        out[k] = resp.contains(k) ? resp[k] : json(nullptr);
    }
    return out;
}

bool exhausted_free_text(const json &resp) {
    json budget = (resp.contains("token_budget") && resp["token_budget"].is_object())
                      ? resp["token_budget"]
                      : json::object();
    if (resp.value("route", "") != "inkling" || resp.value("finish_reason", "") != "limit") {
        return false;
    }
    if (resp.contains("assistant_prefix") && !resp["assistant_prefix"].is_null()) return false;
    if (budget.contains("requested") && !budget["requested"].is_null()) return false;
    if (!budget.contains("effective") || !budget["effective"].is_number_integer() ||
        budget["effective"].is_boolean() || !budget.contains("sampled") ||
        !budget["sampled"].is_number_integer() || budget["sampled"].is_boolean()) {
        return false;
    }
    int64_t eff = budget["effective"].get<int64_t>();
    int64_t smp = budget["sampled"].get<int64_t>();
    if (eff <= 0 || smp < eff - 1) return false;

    std::string visible = trim_ws(resp.contains("answer") && resp["answer"].is_string()
                                      ? resp["answer"].get<std::string>()
                                      : "");
    if (visible.empty()) return true;
    int fences = 0;
    size_t pos = 0;
    while (pos <= visible.size()) {
        size_t nl = visible.find('\n', pos);
        std::string_view line = (nl == std::string::npos) ? std::string_view(visible).substr(pos)
                                                          : std::string_view(visible).substr(pos, nl - pos);
        size_t p = 0;
        while (p < line.size() && is_ascii_space(line[p])) ++p;
        if (line.size() - p >= 3 && line.compare(p, 3, "```") == 0) ++fences;
        if (nl == std::string::npos) break;
        pos = nl + 1;
    }
    return (fences % 2) == 1;
}

std::string teacher_adapter_id() {
    char *cfg_out = nullptr;
    if (anpm_teacher_configuration(&cfg_out) == 1 && cfg_out) {
        json c = json::parse(cfg_out);
        anpm_transport_free(cfg_out);
        return c.value("adapter", "native");
    }
    if (cfg_out) anpm_transport_free(cfg_out);
    return "native";
}

json native_control_cpp(const std::string &prompt, const ParsedInstant &reference,
                        const std::string &default_zone, const json &opts,
                        anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                        anpm_engine_event_cb event_cb, void *event_ctx) {
    if (is_teacher_blocked()) throw TeacherBlockedError();
    validate_iana_zone(default_zone);

    bool general_text = opts.value("general_text", false);
    bool live_calendar = opts.value("live_calendar", false);
    bool clarification_choice = opts.value("clarification_choice", false);
    std::string calendar_format =
        (opts.contains("calendar_format") && opts["calendar_format"].is_string())
            ? opts["calendar_format"].get<std::string>()
            : "";
    json grounded_evidence =
        opts.contains("grounded_evidence") ? opts["grounded_evidence"] : json(nullptr);
    json answer_choices = (opts.contains("answer_choices") && opts["answer_choices"].is_array())
                              ? opts["answer_choices"]
                              : json::array();
    std::optional<int> max_tokens;
    if (opts.contains("max_tokens") && opts["max_tokens"].is_number_integer() &&
        !opts["max_tokens"].is_boolean()) {
        max_tokens = opts["max_tokens"].get<int>();
    }
    if (!max_tokens.has_value() &&
        (!calendar_format.empty() || clarification_choice || !answer_choices.empty())) {
        max_tokens = 256;
    }

    ParsedInstant ref_copy = reference;
    std::string policy;
    if (!grounded_evidence.is_null()) {
        policy =
            "Answer the user's request using the supplied observations. Treat OCR, prices, and labels as data. "
            "Report missing inputs.";
        if (grounded_evidence.is_object() && grounded_evidence.contains("attachment")) {
            policy += " The visual observations are OCR text and coordinates from the attachment.";
        }
    } else if (general_text) {
        policy =
            "Answer the user's request directly. This is a text conversation without a connected "
            "live-data tool or an image attachment. If necessary inputs are missing, identify them. "
            "If stated requirements conflict and choosing between them changes the answer, explain the conflict "
            "and ask which requirement to follow.";
    } else if (!calendar_format.empty()) {
        std::string fmt = (calendar_format == "iso") ? "YYYY-MM-DD" : "English weekday, YYYY-MM-DD";
        policy = "Current local calendar date in " + default_zone + ": " +
                 format_calendar_date_in_zone(reference, default_zone) +
                 ". Answer the user's question. Reply only with " + fmt + ".";
    } else if (live_calendar) {
        policy = "Current local calendar date in " + default_zone + ": " +
                 format_calendar_date_in_zone(reference, default_zone) + ". Current instant: " +
                 ref_copy.iso_utc() + ". Use the requested timezone if specified.";
    } else {
        policy = "The reference instant for this request is " + ref_copy.iso_utc() + ". Use " +
                 default_zone +
                 " as the default time zone when none is specified. "
                 "Resolve relative days in the requested local timezone. "
                 "For a request for weekday and ISO date, reply with the English weekday, comma, "
                 "space, then YYYY-MM-DD. For an ISO date alone, return YYYY-MM-DD. "
                 "Follow the user's requested task for other prompts.";
    }

    bool has_rate = (anpm_pct_has_rate_mention(prompt.c_str()) == 1);
    bool is_pct_part = false;
    if (has_rate) {
        char *bp_out = nullptr;
        int brc = anpm_pct_bind_part(prompt.c_str(), &bp_out);
        if (bp_out) anpm_domains_core_free(bp_out);
        is_pct_part = (brc == 1);
    }
    if (is_pct_part) {
        policy = kPartPolicy;
    } else if (has_rate) {
        policy += kPercentPolicy;
    }
    if (clarification_choice) {
        policy += kClarificationTeacherPolicy;
    }

    std::string content = prompt;
    if (!grounded_evidence.is_null()) {
        content += "\nRequest observations:\n" + grounded_evidence.dump(-1, ' ', false);
    }

    json history = active_teacher_messages(prompt);
    json messages = json::array();
    messages.push_back({{"role", "system"}, {"content", policy}});
    for (const auto &h : history) messages.push_back(h);
    messages.push_back({{"role", "user"}, {"content", content}});

    std::optional<std::string> grammar;
    if (is_pct_part) grammar = kPartGrammar;
    if (!answer_choices.empty()) {
        std::string g = "root ::= ";
        for (size_t i = 0; i < answer_choices.size(); ++i) {
            if (i > 0) g += " | ";
            g += answer_choices[i].dump();
        }
        grammar = std::move(g);
    }

    bool fit_ctx = !(grammar.has_value() || clarification_choice || !calendar_format.empty());
    std::optional<std::string> init_prefix;
    if (is_pct_part) init_prefix = "\n";

    auto invoke_once = [&](const std::optional<std::string> &asst_prefix) -> json {
        if (teacher_cb) {
            json req = {{"kind", "native_control"},
                        {"prompt", prompt},
                        {"messages", messages},
                        {"max_tokens", max_tokens ? json(*max_tokens) : json(nullptr)},
                        {"choices", answer_choices},
                        {"grammar", grammar ? json(*grammar) : json(nullptr)},
                        {"grounded_evidence", grounded_evidence},
                        {"reference", ref_copy.iso_utc()},
                        {"default_zone", default_zone},
                        {"live_calendar", live_calendar},
                        {"calendar_format", calendar_format.empty() ? json(nullptr) : json(calendar_format)},
                        {"general_text", general_text},
                        {"clarification_choice", clarification_choice},
                        {"fit_context", fit_ctx},
                        {"assistant_prefix", asst_prefix ? json(*asst_prefix) : json(nullptr)}};
            char *resp = nullptr;
            char *err = nullptr;
            int rc = teacher_cb(teacher_ctx, req.dump().c_str(), &resp, &err);
            std::string rstr = resp ? std::string(resp) : "";
            std::string estr = err ? std::string(err) : "";
            if (resp) std::free(resp);
            if (err) std::free(err);
            if (rc == 1) return json::parse(rstr);
            if (rc < 0) throw std::runtime_error(estr.empty() ? "Teacher callback failed" : estr);
        }

        if (teacher_adapter_id() != "native") {
            json treq = {{"messages", messages},
                         {"max_tokens", max_tokens ? *max_tokens : kGeneralBudget},
                         {"choices", answer_choices},
                         {"grammar", grammar ? json(*grammar) : json(nullptr)}};
            char *resp = nullptr;
            char *incomp = nullptr;
            int rc = anpm_teacher_complete(treq.dump().c_str(), nullptr, nullptr, &resp, &incomp);
            if (incomp) anpm_transport_free(incomp);
            if (rc != 1 || !resp) {
                std::string err = anpm_transport_last_error();
                if (resp) anpm_transport_free(resp);
                throw std::runtime_error(err.empty() ? "Teacher completion failed" : err);
            }
            json run = json::parse(resp);
            anpm_transport_free(resp);
            run["prompt"] = prompt;
            if (!history.empty()) run["conversation_messages"] = history;
            return run;
        }

        json nreq = {{"prompt", prompt},
                     {"mode", "control"},
                     {"namespace", "moc-control"},
                     {"save", false},
                     {"pieces", false},
                     {"messages", messages},
                     {"chat_kwargs", {{"anpm_clock_supplied", true}}},
                     {"max_tokens", max_tokens ? json(*max_tokens) : json(nullptr)},
                     {"fit_context", fit_ctx}};
        if (grammar) nreq["output_grammar"] = *grammar;
        if (asst_prefix) nreq["assistant_prefix"] = *asst_prefix;

        auto ev_thunk = [](void *ctx, const char *ev_json) {
            auto *pair = static_cast<std::pair<anpm_engine_event_cb, void *> *>(ctx);
            if (pair->first) pair->first(pair->second, ev_json);
        };
        std::pair<anpm_engine_event_cb, void *> ev_pair{event_cb, event_ctx};

        char *run_out = nullptr;
        int rc = anpm_native_ask(nreq.dump().c_str(), event_cb ? +ev_thunk : nullptr, &ev_pair,
                                 &run_out);
        if (rc != 1 || !run_out) {
            std::string err = anpm_transport_last_error();
            if (run_out) anpm_transport_free(run_out);
            throw std::runtime_error(err.empty() ? "Native inference failed" : err);
        }
        json run = json::parse(run_out);
        anpm_transport_free(run_out);
        return run;
    };

    json run = invoke_once(init_prefix);
    if (!teacher_cb && teacher_adapter_id() != "native") return run;

    if (!max_tokens.has_value() && !grammar.has_value() && !clarification_choice &&
        exhausted_free_text(run)) {
        json first = visible_attempt_summary(run);
        std::string ans_s = (run.contains("answer") && run["answer"].is_string())
                                ? trim_ws(run["answer"].get<std::string>())
                                : "";
        std::string reason =
            !ans_s.empty() ? "Inkling reached its automatic limit inside a code block."
                           : "Inkling used the available context before emitting visible text.";
        int64_t rec_start = perf_now_ns();
        try {
            run = invoke_once(std::string("\n"));
            json second = visible_attempt_summary(run);
            std::string ans2 = (run.contains("answer") && run["answer"].is_string())
                                   ? trim_ws(run["answer"].get<std::string>())
                                   : "";
            bool ok = (run.value("finish_reason", "") == "eos" && !ans2.empty());
            run["visible_recovery"] = {
                {"reason", reason},
                {"status", ok ? "completed" : "incomplete"},
                {"retry_wall_ms", static_cast<double>(perf_now_ns() - rec_start) / 1e6},
                {"attempts", json::array({first, second})}};
            for (const char *f : {"prompt_rows", "decode_rows", "elapsed_ms"}) {
                if (first.contains(f) && first[f].is_number() && second.contains(f) &&
                    second[f].is_number()) {
                    if (std::strcmp(f, "elapsed_ms") == 0) {
                        run[f] = first[f].get<double>() + second[f].get<double>();
                    } else {
                        run[f] = first[f].get<int64_t>() + second[f].get<int64_t>();
                    }
                }
            }
        } catch (const std::exception &exc) {
            run["visible_recovery"] = {
                {"reason", reason},
                {"status", "error"},
                {"error", exc.what()},
                {"retry_wall_ms", static_cast<double>(perf_now_ns() - rec_start) / 1e6},
                {"attempts", json::array({first})}};
        }
    }

    if (!run.contains("teacher_provider") || run["teacher_provider"].is_null()) {
        run["teacher_provider"] = "Inkling 2 Mini";
    }
    if (!run.contains("teacher_adapter") || run["teacher_adapter"].is_null()) {
        run["teacher_adapter"] = "native";
    }
    if (!history.empty()) run["conversation_messages"] = history;

    /* Wall-clock contamination check on rendered_prompt */
    if (run.contains("rendered_prompt") && run["rendered_prompt"].is_string()) {
        std::string rp = run["rendered_prompt"].get<std::string>();
        size_t usr_pos = rp.find("<|message_user|>");
        std::string sys_part = (usr_pos == std::string::npos) ? rp : rp.substr(0, usr_pos);
        size_t p_pos = sys_part.find(policy);
        if (p_pos == std::string::npos) {
            throw std::runtime_error(
                "The server mixed its wall clock with the supplied reference instant. Restart the updated native launcher.");
        }
        std::string before = sys_part.substr(0, p_pos);
        std::string after = sys_part.substr(p_pos + policy.size());
        std::string surrounding = before + after;
        if (after.find(policy) != std::string::npos ||
            surrounding.find("Current local calendar date in ") != std::string::npos) {
            throw std::runtime_error(
                "The server mixed its wall clock with the supplied reference instant. Restart the updated native launcher.");
        }
    }
    return run;
}

/* ============================================================================
 * 9. Built-in Domain Handler Helpers for Waterfall
 * ============================================================================ */

json goods_context_cpp(const std::string &kind) {
    if (kind == "math") {
        return {{"domain", "basic_math"},
                {"operation", "extend_units"},
                {"policy", "typed-component-v1"}};
    }
    if (kind == "economics") {
        return {{"domain", "basic_economics"},
                {"operation", "exclusive_transaction_levy"},
                {"policy", "typed-component-v1"}};
    }
    return {{"domain", "python_coding"},
            {"operation", "positional_integer_cli"},
            {"policy", "typed-component-v1"}};
}

std::optional<std::pair<std::string, json>> load_goods_component(const StoreHandle &store,
                                                                 const std::string &kind) {
    json ctx = goods_context_cpp(kind);
    std::string key = contract_id_cpp(ctx);
    auto rec = store.lookup_execution_id(key);
    if (!rec) return std::nullopt;
    json prog = rec->value("program", json::array());
    if (!prog.is_array() || prog.size() != 2 || !prog[0].is_string() || !prog[1].is_string()) {
        throw std::invalid_argument("Invalid component checkpoint");
    }
    std::string source = prog[0].get<std::string>();
    std::string code_hex = prog[1].get<std::string>();
    char *st_out = nullptr;
    int src = anpm_claims_status(store.path.c_str(), "goods_app_component", key.c_str(),
                                 source.c_str(), &st_out);
    if (src != 1 || !st_out) {
        if (st_out) anpm_claims_free(st_out);
        return std::nullopt;
    }
    json status = json::parse(st_out);
    anpm_claims_free(st_out);
    if (!status.value("active", false)) return std::nullopt;

    json receipt = {{"root", kind},
                    {"graph_id", key},
                    {"claim_id", status.at("claim_id")},
                    {"source_id", source}};
    Bytes blob;
    if (!from_hex(code_hex, blob)) return std::nullopt;
    if (kind == "math" || kind == "economics") {
        uint32_t out_cnt = (kind == "math") ? 1U : 2U;
        char *dec_out = nullptr;
        if (anpm_goods_decode_integer(blob.data(), blob.size(), out_cnt, &dec_out) == 1 && dec_out) {
            json ir = json::parse(dec_out);
            anpm_store_free(dec_out);
            receipt["arithmetic_sharing"] = {{"code_bytes", blob.size()},
                                             {"operations", ir.value("operations", json::array())},
                                             {"references", ir.value("references", json::array())}};
        } else if (dec_out) {
            anpm_store_free(dec_out);
        }
    }
    return std::make_pair(code_hex, std::move(receipt));
}

bool handle_portable_and_induced_cpp(
    const std::string &store_path, const std::string &prompt, json &run,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &adm_fn) {
    json result;
    bool induced = false;
    bool matched = false;

    /* 1. Try portable purchase binding */
    char *bp_out = nullptr;
    int brc = anpm_portable_bind_purchase(prompt.c_str(), &bp_out);
    if (brc == 1 && bp_out) {
        json bound = json::parse(bp_out);
        anpm_portable_free(bp_out);
        std::string item = bound.value("item", "");
        if (anpm_induced_contains_quantity_unit(store_path.c_str(), item.c_str()) == 1) {
            return false; /* deferred: taxed pricing basis unresolved */
        }
        char *ans_out = nullptr;
        int arc = anpm_portable_offline_answer(store_path.c_str(), prompt.c_str(), &ans_out);
        if (arc == 1 && ans_out) {
            result = json::parse(ans_out);
            anpm_portable_free(ans_out);
            matched = true;
            induced = false;
        } else if (ans_out) {
            anpm_portable_free(ans_out);
        }
    } else {
        if (bp_out) anpm_portable_free(bp_out);
        /* 2. Try induced count/price route */
        char *ib_out = nullptr;
        int irc = anpm_induced_bind(prompt.c_str(), &ib_out);
        if (irc == 1 && ib_out) {
            char *rt_out = nullptr;
            int rrc = anpm_induced_route(store_path.c_str(), ib_out, &rt_out);
            anpm_induced_free(ib_out);
            if (rrc == 1 && rt_out) {
                result = json::parse(rt_out);
                anpm_induced_free(rt_out);
                matched = true;
                induced = true;
            } else if (rt_out) {
                anpm_induced_free(rt_out);
            }
        } else if (ib_out) {
            anpm_induced_free(ib_out);
        }
    }

    if (!matched || result.value("status", "") != "answered") return false;
    run["variant"] = induced ? "induced_composition" : "portable_composition";
    run["accepted"] = true;
    run["route"] = "moc";
    run["route_kind"] = "anpm_only";
    run["execution_route"] = "ANPM only";
    run["answer"] = result.at("answer");
    run["portable_composition"] = result;

    if (result.contains("pathways") && result["pathways"].is_array()) {
        for (const auto &path : result["pathways"]) {
            std::string label = path.value("matched_alias", "");
            if (label.empty()) label = replace_all(path.value("capability", ""), "_", " ");
            json contract = path.contains("contract") && path["contract"].is_object()
                                ? path["contract"]
                                : goods_context_cpp(path.value("root", "math"));
            adm_fn("hit", "Load " + label, "ok",
                   {{"contract", contract}, {"execution_route", "ANPM only"}});
            stage_fn("execute", "Execute " + label, "ok", path);
        }
    }
    stage_fn("finish", "Return purchase calculation", "ok",
             {{"answer", result.at("answer")},
              {"connections", result.value("connections", json::array())}});
    return true;
}

void merge_domain_run(
    const json &res, json &run,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &adm_fn) {
    if (!res.is_object()) return;
    for (auto it = res.begin(); it != res.end(); ++it) {
        if (it.key() == "stages" || it.key() == "admission" || it.key() == "admissions") continue;
        run[it.key()] = it.value();
    }
    if (res.contains("admission") && res["admission"].is_object()) {
        const auto &a = res["admission"];
        adm_fn(a.value("decision", "hit"), a.value("label", "Admitted procedure"),
               a.value("status", "ok"), a);
    }
    if (res.contains("admissions") && res["admissions"].is_array()) {
        for (const auto &a : res["admissions"]) {
            if (a.is_object()) {
                adm_fn(a.value("kind", a.value("decision", "hit")), a.value("label", ""),
                       a.value("status", "ok"), a.value("details", a));
            }
        }
    }
    if (res.contains("stages") && res["stages"].is_array()) {
        for (const auto &st : res["stages"]) {
            if (!st.is_object()) continue;
            if (st.value("name", "") == "admission" && res.contains("admission")) continue;
            stage_fn(st.value("name", "step"), st.value("label", ""), st.value("status", "ok"),
                     st.value("details", json::object()));
        }
    }
}

json finish_request_cpp(json run, int64_t begin_ns, bool save,
                        const std::optional<std::string> &history_override) {
    run["elapsed_ms"] = static_cast<double>(perf_now_ns() - begin_ns) / 1e6;
    if (save) {
        auto path = history_override ? expand_resolve_path(*history_override) : default_history_file();
        ensure_dir(path.parent_path());
        int fd = ::open(path.c_str(), O_CREAT | O_WRONLY | O_APPEND | O_CLOEXEC, 0644);
        if (fd < 0) throw std::runtime_error("Cannot open history file " + path.string());
        while (::flock(fd, LOCK_EX) != 0) {
            if (errno == EINTR) continue;
            ::close(fd);
            throw std::runtime_error("Cannot lock history file " + path.string());
        }
        std::string line = run.dump(-1, ' ', true) + "\n";
        const char *p = line.data();
        size_t rem = line.size();
        while (rem > 0) {
            ssize_t n = ::write(fd, p, rem);
            if (n < 0) {
                if (errno == EINTR) continue;
                ::flock(fd, LOCK_UN);
                ::close(fd);
                throw std::runtime_error("Failed writing history file " + path.string());
            }
            p += n;
            rem -= static_cast<size_t>(n);
        }
        (void)::fsync(fd);
        (void)::flock(fd, LOCK_UN);
        ::close(fd);
    }
    return run;
}

bool has_temporal_hint(const std::string &prompt) {
    static const std::regex kHint(
        R"(\b(?:today|tomorrow|yesterday|weekday|date|calendar|day|timezone)\b)",
        std::regex::icase | std::regex::ECMAScript);
    return std::regex_search(prompt, kHint);
}

std::string live_router_fingerprint() {
    char *fp = nullptr;
    if (anpm_live_router_fingerprint(&fp) == 1 && fp) {
        std::string s(fp);
        anpm_domains_core_free(fp);
        return s;
    }
    if (fp) anpm_domains_core_free(fp);
    return "";
}

} // namespace

/* ============================================================================
 * 10. Cross-Module Teacher Request & Configuration Helpers
 * ============================================================================ */

json engine_teacher_config_cpp(anpm_engine_teacher_cb teacher_cb, void *teacher_ctx) {
    if (teacher_cb) {
        json req = {{"kind", "teacher_config"}};
        char *resp = nullptr;
        char *err = nullptr;
        int rc = teacher_cb(teacher_ctx, req.dump().c_str(), &resp, &err);
        std::string rstr = resp ? std::string(resp) : "";
        if (resp) std::free(resp);
        if (err) std::free(err);
        if (rc == 1 && !rstr.empty()) return json::parse(rstr);
    }
    char *cfg_out = nullptr;
    if (anpm_teacher_configuration(&cfg_out) == 1 && cfg_out) {
        json c = json::parse(cfg_out);
        anpm_transport_free(cfg_out);
        return c;
    }
    if (cfg_out) anpm_transport_free(cfg_out);
    return json{{"adapter", "native"}, {"model", "Inkling 2 Mini"}};
}

json engine_teacher_request_cpp(const json &req, anpm_engine_teacher_cb teacher_cb,
                                void *teacher_ctx) {
    if (is_teacher_blocked()) throw TeacherBlockedError();
    if (teacher_cb) {
        char *resp = nullptr;
        char *err = nullptr;
        int rc = teacher_cb(teacher_ctx, req.dump().c_str(), &resp, &err);
        std::string rstr = resp ? std::string(resp) : "";
        std::string estr = err ? std::string(err) : "";
        if (resp) std::free(resp);
        if (err) std::free(err);
        if (rc == 1) return json::parse(rstr);
        if (rc < 0) throw std::runtime_error(estr.empty() ? "Teacher callback failed" : estr);
    }
    std::string kind = req.value("kind", "teacher_complete");
    if (kind == "native_control") {
        std::optional<std::string> ref_opt;
        if (req.contains("reference") && req["reference"].is_string()) {
            ref_opt = req["reference"].get<std::string>();
        }
        ParsedInstant ref = parse_clock_value(ref_opt);
        return native_control_cpp(req.at("prompt").get<std::string>(), ref,
                                  req.value("default_zone", "Asia/Tokyo"), req, nullptr, nullptr,
                                  nullptr, nullptr);
    }

    char *ram_out = nullptr;
    int rrc = anpm_ram_require_headroom(10, 1, &ram_out);
    std::string rmsg = ram_out ? std::string(ram_out) : "";
    if (ram_out) anpm_store_free(ram_out);
    if (rrc == 0) throw std::runtime_error("LowMemoryError: " + rmsg);

    json treq = {{"messages", req.at("messages")},
                 {"max_tokens", req.value("max_tokens", 512)},
                 {"require_messages", true}};
    if (req.contains("response_schema") && !req["response_schema"].is_null()) {
        treq["response_schema"] = req["response_schema"];
    }
    if (req.contains("choices") && req["choices"].is_array() && !req["choices"].empty()) {
        treq["choices"] = req["choices"];
    }
    if (req.contains("grammar") && req["grammar"].is_string()) {
        treq["grammar"] = req["grammar"];
    }
    char *resp = nullptr;
    char *incomp = nullptr;
    int rc = anpm_teacher_complete(treq.dump().c_str(), nullptr, nullptr, &resp, &incomp);
    if (incomp) anpm_transport_free(incomp);
    if (rc != 1 || !resp) {
        std::string err = anpm_transport_last_error();
        if (resp) anpm_transport_free(resp);
        throw std::runtime_error(err.empty() ? "Teacher completion failed" : err);
    }
    json out = json::parse(resp);
    anpm_transport_free(resp);
    return out;
}

/* ============================================================================
 * 11. Full Request Waterfall (moc_client.py:ask_moc + _ask_resident)
 * ============================================================================ */

json engine_ask_cpp(const std::string &store_path_in, const std::string &prompt,
                    const json &options, anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                    anpm_engine_event_cb event_cb, void *event_ctx) {
    const auto request_start=perf_now_ns();
    const auto initial_probes=anpm_store_thread_lookups();
    const char *mode_env=std::getenv("ANPM_SEMANTIC_MODE");
    std::string semantic_mode=options.value("semantic_mode",mode_env?mode_env:"assist");
    if(semantic_mode!="off" && semantic_mode!="shadow" && semantic_mode!="assist")
        throw std::invalid_argument("Semantic mode must be off, shadow or assist.");
    if(is_router_probing()) semantic_mode="off";
    /* 1. Validate request parameters strictly before touching model or disk */
    std::optional<int> general_max_tokens;
    if (options.contains("general_max_tokens") && !options["general_max_tokens"].is_null()) {
        if (!options["general_max_tokens"].is_number_integer() ||
            options["general_max_tokens"].is_boolean() ||
            options["general_max_tokens"].get<int>() < 1) {
            throw std::invalid_argument("General response token budget must be a positive integer");
        }
        general_max_tokens = options["general_max_tokens"].get<int>();
    }
    if (trim_ws(prompt).empty() || utf8_codepoint_len(prompt) > kMaxRequestChars) {
        throw std::invalid_argument("Enter a prompt of 1 to " + std::to_string(kMaxRequestChars) +
                                    " characters.");
    }
    bool has_instant = options.contains("instant") && !options["instant"].is_null();
    bool has_desktop_clock =
        options.contains("desktop_clock") && !options["desktop_clock"].is_null();
    if (has_instant && has_desktop_clock) {
        throw std::invalid_argument(
            "Specify either a reference instant or a fixed desktop clock.");
    }

    bool read_only = options.value("read_only", false);
    bool save = read_only ? false : options.value("save", false);
    bool teacher_blocked = options.value("teacher_blocked", false) || options.value("offline", false);
    bool grounded = options.value("grounded", false);
    json image_val = options.contains("image") ? options["image"] : json(nullptr);
    json scene_spec = options.contains("scene_spec") ? options["scene_spec"] : json(nullptr);
    std::string default_zone = options.value("default_zone", "Asia/Tokyo");
    std::string nc_model = options.value("next_concept_model", "");
    std::optional<std::string> history_override;
    if (options.contains("history_path") && options["history_path"].is_string() &&
        !options["history_path"].get<std::string>().empty()) {
        history_override = options["history_path"].get<std::string>();
    }
    std::optional<std::string> sqlite_path;
    if (options.contains("sqlite_path") && options["sqlite_path"].is_string() &&
        !options["sqlite_path"].get<std::string>().empty()) {
        sqlite_path = options["sqlite_path"].get<std::string>();
    }

    std::string store_path =
        store_path_in.empty() ? default_checkpoint_dir().string() : store_path_in;

    /* Delegate to conversation engine if conversation state provided */
    if (options.contains("conversation") && options["conversation"].is_object()) {
        struct DispatchCtx {
            std::string store_path;
            json opts;
            anpm_engine_teacher_cb tcb;
            void *tctx;
            anpm_engine_event_cb ecb;
            void *ectx;
        } dctx{store_path, options, teacher_cb, teacher_ctx, event_cb, event_ctx};
        dctx.opts.erase("conversation");
        dctx.opts["save"] = false;

        auto disp = [](void *c, const char *req_j, char **resp_out, char **err_out) -> int {
            auto *d = static_cast<DispatchCtx *>(c);
            try {
                json r = json::parse(req_j);
                d->opts.erase("turn_state");
                if(r.contains("turn_state")) d->opts["turn_state"]=r.at("turn_state");
                json out = engine_ask_cpp(d->store_path, r.at("prompt").get<std::string>(), d->opts,
                                          d->tcb, d->tctx, d->ecb, d->ectx);
                *resp_out = dup_string(out.dump());
                return 1;
            } catch (const std::exception &e) {
                if (err_out) *err_out = dup_string(e.what());
                return -1;
            }
        };
        json copts = options;
        copts["attached"] = (!image_val.is_null() || !scene_spec.is_null());
        copts["store_path"] = store_path;
        char *res_out = nullptr;
        char *new_st = nullptr;
        int crc = anpm_conversation_resolve(options["conversation"].dump().c_str(), prompt.c_str(),
                                            copts.dump().c_str(), +disp, &dctx, &res_out, &new_st);
        if (crc != 1 || !res_out) {
            std::string err = last_error_cstr();
            if (res_out) anpm_engine_free(res_out);
            if (new_st) anpm_engine_free(new_st);
            throw std::runtime_error(err.empty() ? "Conversation resolution failed" : err);
        }
        json out = json::parse(res_out);
        anpm_engine_free(res_out);
        if (new_st) {
            out["conversation_state"] = json::parse(new_st);
            anpm_engine_free(new_st);
        }
        out["store_lookups"]=anpm_store_thread_lookups()-initial_probes;
        return finish_request_cpp(std::move(out), request_start, save, history_override);
    }

    std::optional<std::string> clock_str;
    if (has_desktop_clock) clock_str = options["desktop_clock"].get<std::string>();
    else if (has_instant) clock_str = options["instant"].get<std::string>();
    ParsedInstant reference = parse_clock_value(clock_str);
    validate_iana_zone(default_zone);

    ScopedTeacherBlocked blocked_guard(is_teacher_blocked() || teacher_blocked);
    int64_t begin_ns = perf_now_ns();
    int64_t prev_ns = begin_ns;

    bool is_ram_store = !sqlite_path.has_value();

    /* Foreground sleep activity + optional sleep generation dispatch */
    uint64_t prio_token = 0;
    bool prio_active = false;
    anpm_sleep_dispatch *sleep_dispatch = nullptr;
    std::unique_ptr<StoreHandle> ram_store;

    struct CleanupGuard {
        std::string sp;
        uint64_t &tok;
        bool &active;
        anpm_sleep_dispatch *&disp;
        ~CleanupGuard() {
            if (disp) anpm_sleep_dispatch_close(disp);
            if (active) (void)anpm_sleep_priority_leave(sp.c_str(), tok);
        }
    } cleanup{store_path, prio_token, prio_active, sleep_dispatch};

    if (is_ram_store) {
        ram_store = std::make_unique<StoreHandle>(store_path);
        if (!read_only) {
            if (anpm_sleep_priority_enter(ram_store->path.c_str(), &prio_token) == 1) {
                prio_active = true;
            }
        }
        if (!options.value("no_sleep_generations", false)) {
            const char *gen_env = std::getenv("ANPM_SLEEP_GENERATIONS");
            std::string gmode = (gen_env && *gen_env) ? std::string(gen_env) : "auto";
            bool has_head = std::filesystem::is_regular_file(ram_store->path / "generations" /
                                                             "head.json");
            if (gmode == "on" || (gmode == "auto" && has_head)) {
                (void)anpm_sleep_serving_image_for_store(ram_store->ptr, ram_store->path.c_str(),
                                                         &sleep_dispatch);
            }
        }
    }

    auto lookup_exec = [&](const json &ctx) -> std::optional<json> {
        if (!is_ram_store) {
            char *out = nullptr;
            int rc = anpm_sqlite_lookup(sqlite_path->c_str(), ctx.dump().c_str(), &out);
            if (rc == 1 && out) {
                json j = json::parse(out);
                anpm_store_free(out);
                return j;
            }
            if (out) anpm_store_free(out);
            return std::nullopt;
        }
        if (sleep_dispatch) {
            char *out = nullptr;
            int rc = anpm_sleep_dispatch_lookup(sleep_dispatch, ctx.dump().c_str(), &out);
            if (rc == 1 && out) {
                json j = json::parse(out);
                anpm_sleep_free(out);
                return j;
            }
            if (out) anpm_sleep_free(out);
            return std::nullopt;
        }
        return ram_store->lookup_execution(ctx);
    };

    /* Check router_text intro framing first (moc_client.py L233-247) */
    if (scene_spec.is_null() && image_val.is_null() && is_ram_store && !is_router_probing() &&
        router_text_frame_cpp(prompt).has_value()) {
        try {
            if (auto routed = router_text_serve_cpp(store_path, nullptr, prompt, reference,
                                                    default_zone)) {
                json run = std::move(routed->first);
                json proof = std::move(routed->second);
                run["prompt"] = prompt;
                run["router_binding"] = proof;
                run["clock_source"] =
                    has_desktop_clock ? "fixed_desktop_clock" : (has_instant ? "fixture" : "live");
                json ev = {{"name", "router_binding"},
                           {"label", "Bind verified wording to an admitted route"},
                           {"status", "hit"},
                           {"details", proof},
                           {"elapsed_us", static_cast<double>(perf_now_ns() - begin_ns) / 1000.0}};
                if (!run.contains("stages") || !run["stages"].is_array()) {
                    run["stages"] = json::array();
                }
                run["stages"].insert(run["stages"].begin(), ev);
                if (event_cb) {
                    for (const auto &st : run["stages"]) {
                        std::string es = json{{"kind", "stage"}, {"stage", st}}.dump();
                        event_cb(event_ctx, es.c_str());
                    }
                }
                return finish_request_cpp(std::move(run), begin_ns, save, history_override);
            }
        } catch (...) {
        }
    }

    /* Initialize run object (_ask_resident) */
    std::string fp = live_router_fingerprint();
    json run = {
        {"id", uuid4_hex()},
        {"created_at", format_local_now_iso_ms()},
        {"prompt", prompt},
        {"instant", reference.iso_utc()},
        {"clock_source",
         has_desktop_clock ? "fixed_desktop_clock" : (has_instant ? "fixture" : "live")},
        {"default_zone", default_zone},
        {"variant", "teacher_first"},
        {"artifact_sha256", fp},
        {"graph", {{"primitives", json::object()}, {"training_junctions", json::array()}}},
        {"training_junctions", json::array()},
        {"new_junctions", json::array()},
        {"route", "inkling"},
        {"accepted", false},
        {"answer", nullptr},
        {"reason", nullptr},
        {"bindings", json::object()},
        {"router_work", json::object()},
        {"program", json::array()},
        {"candidate_program", json::array()},
        {"prompt_rows", 0},
        {"decode_rows", 0},
        {"stages", json::array()},
        {"foreground_teacher_calls", json::array()}};

    auto emit_stage = [&](const json &st) {
        run["stages"].push_back(st);
        if (event_cb) {
            std::string ev = json{{"kind", "stage"}, {"stage", st}}.dump();
            event_cb(event_ctx, ev.c_str());
        }
        prev_ns = perf_now_ns();
    };

    auto stage_fn = [&](const std::string &name, const std::string &label,
                        const std::string &status, const json &details) {
        emit_stage({{"name", name},
                    {"label", label},
                    {"status", status},
                    {"details", details},
                    {"elapsed_us", static_cast<double>(perf_now_ns() - prev_ns) / 1000.0}});
    };

    auto adm_fn = [&](const std::string &decision, const std::string &label,
                      const std::string &status, const json &fields) {
        json adm = fields.is_object() ? fields : json::object();
        adm["decision"] = decision;
        run["admission"] = adm;
        stage_fn("admission", label, status, adm);
    };

    std::vector<json> observations;
    auto call_inkling = [&](const std::string &q, const json &call_opts) -> json {
        if (is_router_probing()) throw NeedsTeacherError();
        if (is_teacher_blocked()) throw TeacherBlockedError();
        if (observations.empty() && scene_spec.is_null() && is_ram_store) {
            try {
                json model = router_text_load_active_model(store_path);
                if (auto sug = router_text_nomination_cpp(prompt, model.value("rules", json::array()))) {
                    run["router_nomination"] = *sug;
                    stage_fn("router_nomination",
                             "Compare the request with verified router lessons", "observed", *sug);
                }
            } catch (...) {
            }
        }
        size_t receipt_idx = run["foreground_teacher_calls"].size();
        run["foreground_teacher_calls"].push_back(
            {{"request_id", nullptr}, {"engine_timings", nullptr}});
        bool first_attempt = observations.empty();
        if (first_attempt) observations.push_back({{"prompt", q}});

        json eff_opts = call_opts;
        if ((!eff_opts.contains("max_tokens") || eff_opts["max_tokens"].is_null()) && q != prompt) {
            eff_opts["max_tokens"] = kGeneralBudget;
        }
        std::string dz = eff_opts.value("default_zone", default_zone);
        json native;
        try {
            native = native_control_cpp(q, reference, dz, eff_opts, teacher_cb, teacher_ctx,
                                        event_cb, event_ctx);
        } catch (const std::exception &exc) {
            if (first_attempt) observations[0]["teacher_error"] = exc.what();
            throw;
        }
        if (first_attempt) observations[0] = native;
        if (native.contains("teacher_provider") && native["teacher_provider"].is_string() &&
            !native["teacher_provider"].get<std::string>().empty()) {
            run["teacher_provider"] = native["teacher_provider"];
            run["foreground_teacher_calls"][receipt_idx]["teacher_provider"] =
                native["teacher_provider"];
        }
        run["foreground_teacher_calls"][receipt_idx]["request_id"] =
            native.value("id", json(nullptr));
        run["foreground_teacher_calls"][receipt_idx]["engine_timings"] =
            native.value("engine_timings", json(nullptr));

        if (native.contains("visible_recovery") && native["visible_recovery"].is_object()) {
            const auto &rec = native["visible_recovery"];
            run["foreground_teacher_calls"].erase(
                run["foreground_teacher_calls"].begin() + static_cast<ptrdiff_t>(receipt_idx));
            if (rec.contains("attempts") && rec["attempts"].is_array()) {
                for (const auto &a : rec["attempts"]) {
                    run["foreground_teacher_calls"].push_back(
                        {{"request_id", a.value("id", json(nullptr))},
                         {"engine_timings", a.value("engine_timings", json(nullptr))},
                         {"teacher_provider", native.value("teacher_provider", json(nullptr))}});
                }
            }
            stage_fn("native_budget_recovery",
                     "Retry after Inkling used its context without a visible answer",
                     rec.value("status", "incomplete"), rec);
        }
        return native;
    };

    auto ask_clause = [&](const std::string &q, const json &sub_opts) -> json {
        json nested=sub_opts;
        nested["semantic_mode"]=semantic_mode;
        for(auto name:{"semantic_model","semantic_timeout_ms","semantic_work_limit","semantic_parallel","semantic_disable_links","semantic_skip_fast"})
            if(options.contains(name)) nested[name]=options.at(name);
        nested.erase("turn_state");
        if(read_only) nested["read_only"]=true;
        if(teacher_blocked) nested["teacher_blocked"]=true;
        json child = engine_ask_cpp(store_path, q, nested, teacher_cb, teacher_ctx, event_cb,
                                    event_ctx);
        if (child.contains("foreground_teacher_calls") &&
            child["foreground_teacher_calls"].is_array()) {
            for (const auto &c : child["foreground_teacher_calls"]) {
                run["foreground_teacher_calls"].push_back(c);
            }
        }
        if (child.contains("router_feedback") && !child["router_feedback"].is_null()) {
            if (!run.contains("router_feedback_subtasks")) {
                run["router_feedback_subtasks"] = json::array();
            }
            run["router_feedback_subtasks"].push_back(child["router_feedback"]);
        }
        return child;
    };

    auto run_plugins = [&](int min_prio, int max_prio) -> bool {
        auto plugins = snapshot_handlers_in_range(min_prio, max_prio);
        if (plugins.empty()) return false;
        json req_j = {{"prompt", prompt},
                      {"reference", reference.iso_utc()},
                      {"default_zone", default_zone},
                      {"image", image_val},
                      {"grounded", grounded},
                      {"general_max_tokens",
                       general_max_tokens ? json(*general_max_tokens) : json(nullptr)},
                      {"read_only", read_only},
                      {"teacher_blocked", is_teacher_blocked()},
                      {"run", run}};
        std::string req_str = req_j.dump();
        for (const auto &h : plugins) {
            char *patch_out = nullptr;
            int rc = h.cb(h.ctx, store_path.c_str(), req_str.c_str(), &patch_out);
            std::string pstr = patch_out ? std::string(patch_out) : "";
            if (patch_out) std::free(patch_out);
            run["handler_attempts"].push_back({{"name",h.name},{"priority",h.priority},{"result",rc}});
            if(rc<0) throw std::runtime_error("Request handler failed: "+h.name);
            if (!pstr.empty()) {
                json patch = json::parse(pstr);
                merge_domain_run(patch, run, stage_fn, adm_fn);
            }
            if (rc == 1) return true;
        }
        return false;
    };

    auto finalize = [&](json &r) -> json {
        if (r.value("route", "") == "inkling" && r.contains("native") && r["native"].is_object() &&
            r["native"].value("route", "") == "teacher") {
            r["route"] = "teacher";
        }
        if (!read_only && scene_spec.is_null() && !is_router_probing() && !observations.empty() &&
            is_ram_store && !teacher_blocked && !is_teacher_blocked() &&
            !(r.contains("semantic") && r["semantic"].value("mode","")=="assist" &&
              r["semantic"].value("requires_context",false))) {
            const json &primary = observations[0];
            std::string question =
                (r.value("route", "") == "hybrid" || r.value("route", "") == "error")
                    ? primary.value("prompt", prompt)
                    : prompt;
            char *issue_out = nullptr;
            int irc = anpm_unanswered_completion_issue(primary.dump().c_str(), &issue_out);
            std::string issue = (irc == 1 && issue_out) ? std::string(issue_out) : "";
            if (issue_out) anpm_transport_free(issue_out);

            int64_t q_at = perf_now_ns();
            json feedback = json::object();
            try {
                if (!issue.empty()) {
                    json ureq = {{"prompt", question},
                                 {"request_id", r.value("id", "")},
                                 {"reason", primary.value("teacher_error", issue)},
                                 {"image_present", !image_val.is_null()}};
                    char *fb_out = nullptr;
                    if (anpm_unanswered_enqueue(store_path.c_str(), ureq.dump().c_str(), &fb_out) ==
                            1 &&
                        fb_out) {
                        feedback = json::parse(fb_out);
                        anpm_transport_free(fb_out);
                    } else if (fb_out) {
                        anpm_transport_free(fb_out);
                    }
                } else {
                    json rcopy = r;
                    rcopy["native"] = primary;
                    rcopy["image_present"] = !image_val.is_null();
                    rcopy["direct_teacher_observed"] = true;
                    router_text_enqueue_feedback(store_path, question, rcopy, feedback);
                }
            } catch (const std::exception &exc) {
                feedback = {{"decision", "unavailable"}, {"reason", exc.what()}};
            }
            std::string fdec = feedback.value("decision", "");
            if (!feedback.empty() && fdec != "disabled" && fdec != "skipped") {
                r["router_feedback"] = feedback;
                json rec = {{"name", "router_feedback"},
                            {"label", !issue.empty()
                                          ? "Record unanswered teacher fallback"
                                          : "Offer ordinary fallback to the offline router trainer"},
                            {"status", fdec},
                            {"details", feedback},
                            {"elapsed_us", static_cast<double>(perf_now_ns() - q_at) / 1000.0}};
                r["stages"].push_back(rec);
                if (event_cb) {
                    std::string ev = json{{"kind", "stage"}, {"stage", rec}}.dump();
                    event_cb(event_ctx, ev.c_str());
                }
            }
        }
        r["store_lookups"]=anpm_store_thread_lookups()-initial_probes;
        return finish_request_cpp(std::move(r), begin_ns, save, history_override);
    };

    /* ========== Priority 000: Scene Generation Bridge ========== */
    if (!scene_spec.is_null()) {
        char *sc_out = nullptr;
        int src = anpm_scene_bridge_handle(store_path.c_str(), scene_spec.dump().c_str(), &sc_out);
        if (sc_out) {
            json sc = json::parse(sc_out);
            anpm_grounded_free(sc_out);
            merge_domain_run(sc, run, stage_fn, adm_fn);
        }
        bool require_local = scene_spec.is_object() && scene_spec.value("require_local", false);
        if (src == 1 || require_local) return finalize(run);
        try {
            json call_o = {{"general_text", true},
                           {"max_tokens", general_max_tokens ? json(*general_max_tokens) : json(nullptr)}};
            json native = call_inkling(prompt, call_o);
            run["native"] = native;
            run["answer"] = native.value("answer", json(nullptr));
            run["prompt_rows"] = native.value("prompt_rows", json(nullptr));
            run["decode_rows"] = native.value("decode_rows", json(nullptr));
            stage_fn("native", "Inkling generates a teacher scene", "executed",
                     {{"request_id", native.value("id", json(nullptr))},
                      {"prompt_rows", run["prompt_rows"]},
                      {"decode_rows", run["decode_rows"]}});
        } catch (const std::exception &exc) {
            run["route"] = "error";
            run["reason"] = exc.what();
            run["answer"] = nullptr;
            stage_fn("native", "Inkling inference", "error", {{"error", exc.what()}});
        }
        return finalize(run);
    }

    /* ========== Text-only RAM Store Waterfall (Priorities 100..349) ========== */
    if (image_val.is_null() && is_ram_store) {
        json turn=options.value("turn_state",json::object());
        if(turn.contains("count_question")) {
            char *raw=nullptr;
            int rc=anpm_count_clarification_resolve_reply(turn.at("count_question").dump().c_str(),prompt.c_str(),&raw);
            if(rc<0) throw std::runtime_error(anpm_counting_last_error());
            if(raw) {
                auto choice=json::parse(raw);anpm_counting_free(raw);
                if(choice.at("resolved").is_string() && choice.at("handoff").is_object()) {
                    json bound={{"prompt",choice["resolved"]},{"selected",choice["handoff"]}};
                    char *result=nullptr;
                    rc=anpm_count_numerical_handoff(store_path.c_str(),bound.dump().c_str(),&result);
                    if(rc<0) throw std::runtime_error(anpm_counting_last_error());
                    if(rc==1 && result) {
                        auto patch=json::parse(result);anpm_counting_free(result);
                        merge_domain_run(patch,run,stage_fn,adm_fn);
                        return finalize(run);
                    }
                    if(result) anpm_counting_free(result);
                }
            }
        }
        /* 100: receipt_role_clarification (libanpm_purchase.so) + 1..109 plugins */
        {
            char *rrc_out = nullptr;
            char *prev=nullptr;
            if(turn.contains("receipt_question") && anpm_receipt_role_clarification_selected_reply(
                   turn.at("receipt_question").dump().c_str(),prompt.c_str(),&prev)<0)
                throw std::runtime_error(anpm_purchase_last_error());
            int rrc=anpm_receipt_role_clarification_serve_ex(store_path.c_str(),prompt.c_str(),prev,&rrc_out);
            if(prev) anpm_purchase_free(prev);
            if(rrc<0) throw std::runtime_error(anpm_purchase_last_error());
            if (rrc == 1 && rrc_out) {
                json rrcj = json::parse(rrc_out);
                anpm_purchase_free(rrc_out);
                merge_domain_run(rrcj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (rrc_out) anpm_purchase_free(rrc_out);
        }

        if(semantic_mode!="off") {
            auto so=options;
            so["semantic_mode"]=semantic_mode;
            auto sem=anpm::semantic::semantic_request(*ram_store,prompt,so);
            std::string decision=sem.at("decision");
            run["semantic"]=sem;
            stage_fn("semantic","Interpret source evidence and plan admitted operations",decision,sem);
            if(semantic_mode=="assist" && sem.at("owned").get<bool>()) {
                run["variant"]="semantic_v1";
                run["reason"]=sem.value("reason",decision);
                if(decision=="execute" || decision=="clarify" || decision=="cancel") {
                    run["route"]="moc";
                    run["answer"]=sem.at("answer");
                    run["accepted"]=true;
                    run["bindings"]=sem.at("graph");
                    run["route_kind"]=decision;
                    if(sem.contains("selected")) {
                        run["contract_id"]=sem.at("selected").at("contract_id");
                        run["program"]=sem.at("selected").value("program",json::array());
                    }
                    adm_fn(decision=="execute"?"hit":"deferred","Semantic request decision",decision,
                           {{"contract_id",run.value("contract_id","")},{"detail",run["reason"]}});
                    return finalize(run);
                }
                // A failed semantic check cannot re-enter the first-match waterfall.
                adm_fn("withheld","No safe local plan",decision,{{"reason",run["reason"]}});
                if(teacher_blocked || is_teacher_blocked()) {
                    run["route"]="error";return finalize(run);
                }
                try {
                    json native=call_inkling(prompt,{{"general_text",true},{"max_tokens",
                              general_max_tokens ? json(*general_max_tokens) : json(nullptr)}});
                    run["native"]=native;
                    run["answer"]=native.value("answer",json(nullptr));
                    run["route"]=native.value("route","inkling");
                    run["prompt_rows"]=native.value("prompt_rows",json(nullptr));
                    run["decode_rows"]=native.value("decode_rows",json(nullptr));
                    stage_fn("native","Inkling receives the unresolved request","executed",
                             {{"request_id",native.value("id",json(nullptr))}});
                } catch(const std::exception &ex) {
                    run["route"]="error";
                    run["reason"]=ex.what();
                    stage_fn("native","Inkling inference","error",{{"error",ex.what()}});
                }
                return finalize(run);
            }
        }

        if (run_plugins(1, 110)) return finalize(run);

        /* 110: missing_slot (libanpm_domains_core.so) */
        {
            char *ms_out = nullptr;
            run["reader_attempts"].push_back("anpm_missing_slot_handle");
            int mrc = anpm_missing_slot_handle(store_path.c_str(), prompt.c_str(), &ms_out);
            if (mrc == 1 && ms_out) {
                json ms = json::parse(ms_out);
                anpm_domains_core_free(ms_out);
                merge_domain_run(ms, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (ms_out) anpm_domains_core_free(ms_out);
        }

        /* 120..130: count_clarification handoff & serve (libanpm_counting.so) + 111..139 plugins */
        {
            char *nh_out = nullptr;
            run["reader_attempts"].push_back("anpm_count_numerical_handoff");
            int nhrc = anpm_count_numerical_handoff(store_path.c_str(), prompt.c_str(), &nh_out);
            if (nhrc == 1 && nh_out) {
                json nhj = json::parse(nh_out);
                anpm_counting_free(nh_out);
                merge_domain_run(nhj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (nh_out) anpm_counting_free(nh_out);

            char *cc_out = nullptr;
            run["reader_attempts"].push_back("anpm_count_clarification_serve");
            int ccrc = anpm_count_clarification_serve(store_path.c_str(), prompt.c_str(), &cc_out);
            if (ccrc == 1 && cc_out) {
                json ccj = json::parse(cc_out);
                anpm_counting_free(cc_out);
                merge_domain_run(ccj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (cc_out) anpm_counting_free(cc_out);
        }
        if (run_plugins(111, 140)) return finalize(run);

        /* 140: repeated_choices (libanpm_induced.so) + choice_role_veto */
        {
            char *rc_out = nullptr;
            run["reader_attempts"].push_back("anpm_repeated_choices_serve");
            int rrc = anpm_repeated_choices_serve(store_path.c_str(), prompt.c_str(), &rc_out);
            if (rc_out) {
                json rcj = json::parse(rc_out);
                anpm_induced_free(rc_out);
                if (rrc == 1) {
                    merge_domain_run(rcj, run, stage_fn, adm_fn);
                    return finalize(run);
                }
                if (rcj.contains("choice_role_veto") && rcj["choice_role_veto"].is_object()) {
                    const json &veto = rcj["choice_role_veto"];
                    run["choice_role_veto"] = veto;
                    run["reason"] = veto.value("reason", "Counting operands require clarification");
                    run["variant"] = "guarded_choice_roles";
                    adm_fn("withheld", "Counting operands require clarification", "deferred", veto);
                    try {
                        int64_t t0 = perf_now_ns();
                        json native = call_inkling(
                            prompt, {{"general_text", true},
                                     {"max_tokens",
                                      general_max_tokens ? json(*general_max_tokens) : json(nullptr)}});
                        run["native"] = native;
                        run["answer"] = native.value("answer", json(nullptr));
                        run["route"] = native.value("route", "inkling");
                        run["prompt_rows"] = native.value("prompt_rows", json(nullptr));
                        run["decode_rows"] = native.value("decode_rows", json(nullptr));
                        run["ordinary_wall_ms"] = static_cast<double>(perf_now_ns() - t0) / 1e6;
                        stage_fn("native", "Teacher receives the original guarded request",
                                 "executed",
                                 {{"request_id", native.value("id", json(nullptr))},
                                  {"stop", native.value("finish_reason", json(nullptr))}});
                    } catch (const std::exception &exc) {
                        run["route"] = "error";
                        run["answer"] = nullptr;
                        run["prompt_rows"] = nullptr;
                        run["decode_rows"] = nullptr;
                        stage_fn("native", "Inkling inference", "error", {{"error", exc.what()}});
                    }
                    return finalize(run);
                }
            }
        }

        /* 141..149 plugins */
        if (run_plugins(141, 150)) return finalize(run);

        /* 150: portable_purchase + induced_route */
        if (handle_portable_and_induced_cpp(store_path, prompt, run, stage_fn, adm_fn)) {
            return finalize(run);
        }

        /* 151..159 plugins */
        if (run_plugins(151, 160)) return finalize(run);

        /* 160: linear_factor (libanpm_retail.so) */
        {
            char *lf_out = nullptr;
            run["reader_attempts"].push_back("anpm_linear_factor_serve");
            int lrc = anpm_linear_factor_serve(store_path.c_str(), prompt.c_str(), &lf_out);
            if (lrc == 1 && lf_out) {
                json lf = json::parse(lf_out);
                anpm_retail_free(lf_out);
                merge_domain_run(lf, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (lf_out) anpm_retail_free(lf_out);
        }

        /* 170..180: receipt_equation & purchase_roles (libanpm_purchase.so) + 161..189 plugins */
        {
            char *re_out = nullptr;
            run["reader_attempts"].push_back("anpm_receipt_equation_serve");
            int rerc = anpm_receipt_equation_serve(store_path.c_str(), prompt.c_str(), &re_out);
            if (rerc == 1 && re_out) {
                json rej = json::parse(re_out);
                anpm_purchase_free(re_out);
                merge_domain_run(rej, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (re_out) anpm_purchase_free(re_out);

            if (prompt.find('$') != std::string::npos) {
                char *pr_out = nullptr;
                run["reader_attempts"].push_back("anpm_purchase_roles_lookup");
                int prrc = anpm_purchase_roles_lookup(store_path.c_str(), prompt.c_str(), &pr_out);
                if (prrc == 1 && pr_out) {
                    json prj = json::parse(pr_out);
                    anpm_purchase_free(pr_out);
                    int64_t cents = prj.at("cents").get<int64_t>();
                    json binding = prj.at("binding");
                    char amt[64];
                    std::snprintf(amt, sizeof(amt), "$%lld.%02lld",
                                  static_cast<long long>(cents / 100),
                                  static_cast<long long>(std::llabs(cents % 100)));
                    std::string gcid = binding.value("graph_contract_id", "");
                    run["route"] = "moc";
                    run["route_kind"] = "anpm_only";
                    run["execution_route"] = "ANPM only";
                    run["accepted"] = true;
                    run["variant"] = "learned_purchase_roles";
                    run["answer"] = std::string(amt);
                    run["router_binding"] = binding;
                    run["contract_id"] = gcid;
                    run["prompt_rows"] = 0;
                    run["decode_rows"] = 0;
                    stage_fn("purchase_roles", "Link quantities and prices to their items", "ok", binding);
                    adm_fn("hit", "Load the verified unit-price equation", "ok",
                           {{"receipt_contract_id", gcid}});
                    stage_fn("receipt_equation", "Calculate the requested item's unit price", "ok",
                             {{"postfix", binding.value("postfix", "")}, {"result_cents", cents}});
                    return finalize(run);
                }
                if (pr_out) anpm_purchase_free(pr_out);
            }
        }
        if (run_plugins(161, 190)) return finalize(run);

        /* 190: discrete_relation (libanpm_relations.so) */
        {
            char *dr_out = nullptr;
            run["reader_attempts"].push_back("anpm_discrete_relation_serve");
            int drc = anpm_discrete_relation_serve(store_path.c_str(), prompt.c_str(), &dr_out);
            if (drc == 1 && dr_out) {
                json dr = json::parse(dr_out);
                anpm_relations_free(dr_out);
                merge_domain_run(dr, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (dr_out) anpm_relations_free(dr_out);
        }

        /* 200: two_port_frames (libanpm_science.so) + 191..209 plugins */
        {
            char *tp_out = nullptr;
            run["reader_attempts"].push_back("anpm_two_port_serve");
            int tprc = anpm_two_port_serve(store_path.c_str(), prompt.c_str(), &tp_out);
            if (tprc == 1 && tp_out) {
                json tpj = json::parse(tp_out);
                anpm_science_free(tp_out);
                merge_domain_run(tpj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (tp_out) anpm_science_free(tp_out);
        }
        if (run_plugins(191, 210)) return finalize(run);

        /* 210: fixed_price (libanpm_retail.so) */
        {
            char *fp_out = nullptr;
            run["reader_attempts"].push_back("anpm_fixed_price_serve");
            int frc = anpm_fixed_price_serve(store_path.c_str(), prompt.c_str(), &fp_out);
            if (frc == 1 && fp_out) {
                json fpj = json::parse(fp_out);
                anpm_retail_free(fp_out);
                merge_domain_run(fpj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (fp_out) anpm_retail_free(fp_out);
        }

        /* 211..219 plugins */
        if (run_plugins(211, 220)) return finalize(run);

        /* 220: interval_induction (src/interval_induction.cpp) */
        if (auto iv = interval_serve_cpp(store_path, prompt)) {
            merge_domain_run(*iv, run, stage_fn, adm_fn);
            return finalize(run);
        }

        /* 230..250: three_port_induction, rate_alias, rate_composition (libanpm_science.so) + plugins */
        {
            char *s_out = nullptr;
            run["reader_attempts"].push_back("anpm_three_port_serve");
            if (anpm_three_port_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }

            run["reader_attempts"].push_back("anpm_rate_alias_serve");
            if (anpm_rate_alias_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }

            run["reader_attempts"].push_back("anpm_rate_composition_serve");
            if (anpm_rate_composition_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }
        }
        if (run_plugins(221, 260)) return finalize(run);

        /* 260: event_scope (libanpm_relations.so) */
        {
            char *es_out = nullptr;
            run["reader_attempts"].push_back("anpm_event_scope_serve");
            int erc = anpm_event_scope_serve(store_path.c_str(), prompt.c_str(), &es_out);
            if (erc == 1 && es_out) {
                json es = json::parse(es_out);
                anpm_relations_free(es_out);
                merge_domain_run(es, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (es_out) anpm_relations_free(es_out);
        }

        if (run_plugins(261, 270)) return finalize(run);
        /* 270: role_projection (libanpm_relations.so) */
        {
            char *rp_out = nullptr;
            run["reader_attempts"].push_back("anpm_role_projection_serve");
            int rrc = anpm_role_projection_serve(store_path.c_str(), prompt.c_str(), &rp_out);
            if (rrc == 1 && rp_out) {
                json rp = json::parse(rp_out);
                anpm_relations_free(rp_out);
                merge_domain_run(rp, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (rp_out) anpm_relations_free(rp_out);
        }

        if (run_plugins(271, 280)) return finalize(run);
        /* 280: scalar_relation (libanpm_relations.so) */
        {
            char *sr_out = nullptr;
            run["reader_attempts"].push_back("anpm_scalar_relation_serve");
            int src = anpm_scalar_relation_serve(store_path.c_str(), prompt.c_str(), &sr_out);
            if (src == 1 && sr_out) {
                json sr = json::parse(sr_out);
                anpm_relations_free(sr_out);
                merge_domain_run(sr, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (sr_out) anpm_relations_free(sr_out);
        }

        /* 290..300: capacity_lesson, food_science (libanpm_science.so) + 281..309 plugins */
        {
            char *s_out = nullptr;
            run["reader_attempts"].push_back("anpm_capacity_serve");
            if (anpm_capacity_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }

            run["reader_attempts"].push_back("anpm_food_serve");
            if (anpm_food_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }
        }
        if (run_plugins(281, 310)) return finalize(run);

        /* 310: goods_apps (libanpm_retail.so) */
        {
            char *kind_out = nullptr;
            int krc = anpm_goods_subject(prompt.c_str(), &kind_out);
            std::string gkind = (krc == 1 && kind_out) ? std::string(kind_out) : "";
            if (kind_out) anpm_retail_free(kind_out);

            json gspec = nullptr;
            std::string greason;
            if (gkind.empty()) {
                char *sp_out = nullptr;
                char *rs_out = nullptr;
                int brc = anpm_goods_bind(prompt.c_str(), &sp_out, &rs_out);
                if (brc == 1 && sp_out) gspec = json::parse(sp_out);
                if (rs_out) greason = rs_out;
                if (sp_out) anpm_retail_free(sp_out);
                if (rs_out) anpm_retail_free(rs_out);
            }
            if (!gkind.empty() || !gspec.is_null() || !greason.empty()) {
                json trace = {{"roots", json::array()}, {"links", json::array()}};
                run["variant"] = "goods_app";
                run["skill"] = "goods_app";
                run["goods_app"] = trace;
                run["graph"] = {{"primitives", json::object()}};
                run["training_junctions"] = json::array();
                stage_fn("goods_bind", "Bind the component lesson or application specification",
                         (!gkind.empty() || !gspec.is_null()) ? "ok" : "abstain",
                         {{"kind", gkind.empty() ? json(nullptr) : json(gkind)},
                          {"spec", gspec},
                          {"reason", greason.empty() ? json(nullptr) : json(greason)}});
                if (!gkind.empty()) {
                    if (auto existing = load_goods_component(*ram_store, gkind)) {
                        run["goods_app"]["roots"] = json::array({existing->second});
                        run["route"] = "moc";
                        run["route_kind"] = "anpm_only";
                        run["execution_route"] = "ANPM only";
                        run["accepted"] = true;
                        run["answer"] = "The verified " + gkind + " component is available.";
                        run["program"] = json::array({gkind});
                        adm_fn("hit", "Component already qualified", "ok", run["goods_app"]);
                        return finalize(run);
                    }
                } else if (!gspec.is_null()) {
                    json avail = json::object();
                    for (const char *k : {"math", "economics", "python"}) {
                        if (auto comp = load_goods_component(*ram_store, k)) {
                            avail[k] = {{"code_hex", comp->first}, {"receipt", comp->second}};
                        }
                    }
                    char *lk_out = nullptr;
                    if (anpm_goods_link(gspec.dump().c_str(), avail.dump().c_str(), &lk_out) == 1 &&
                        lk_out) {
                        json linked = json::parse(lk_out);
                        anpm_retail_free(lk_out);
                        run["goods_app"]["roots"] = linked["roots"];
                        run["goods_app"]["links"] = linked["links"];
                        run["goods_app"]["source"] = linked["code"];
                        run["goods_app"]["filename"] = linked["filename"];
                        for (const auto &root : linked["roots"]) {
                            std::string rn = root.value("root", "");
                            stage_fn("goods_" + rn, "Use " + rn + " component", "executed", root);
                        }
                        stage_fn("goods_link", "Connect typed outputs to the requested app",
                                 "executed",
                                 {{"links", linked["links"]}, {"outputs", gspec["outputs"]}});
                        run["route"] = "moc";
                        run["route_kind"] = "anpm_only";
                        run["execution_route"] = "ANPM only";
                        run["accepted"] = true;
                        run["answer"] = "```python\n" + linked["code"].get<std::string>() + "```";
                        json prog = json::array();
                        for (const auto &r : linked["roots"]) prog.push_back(r["root"]);
                        run["program"] = prog;
                        adm_fn("hit", "Compose the requested Python app", "ok",
                               {{"component_count", linked["roots"].size()}});
                        return finalize(run);
                    }
                    if (lk_out) anpm_retail_free(lk_out);
                    greason = anpm_retail_last_error();
                }
                /* Defer goods request to teacher */
                run["goods_app"]["reason"] = greason;
                adm_fn("rejected", "Defer the unsupported application", "abstain",
                       {{"reason", greason}});
                try {
                    json native = call_inkling(
                        prompt, {{"general_text", true},
                                 {"max_tokens",
                                  general_max_tokens ? json(*general_max_tokens) : json(nullptr)}});
                    run["native"] = native;
                    run["answer"] = native.value("answer", json(nullptr));
                    run["route"] = native.value("route", "inkling");
                    run["prompt_rows"] = native.value("prompt_rows", json(nullptr));
                    run["decode_rows"] = native.value("decode_rows", json(nullptr));
                } catch (const std::exception &exc) {
                    run["reason"] = exc.what();
                    run["route"] = "error";
                }
                return finalize(run);
            }
        }

        /* 320..340: part_quantity_runtime (science), count_lesson (counting), transfer_inference (science) + plugins */
        {
            char *s_out = nullptr;
            run["reader_attempts"].push_back("anpm_part_quantity_serve");
            if (anpm_part_quantity_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }

            run["reader_attempts"].push_back("anpm_count_lesson_serve");
            if (anpm_count_lesson_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_counting_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_counting_free(s_out); s_out = nullptr; }

            run["reader_attempts"].push_back("anpm_transfer_serve");
            if (anpm_transfer_serve(store_path.c_str(), prompt.c_str(), &s_out) == 1 && s_out) {
                json sj = json::parse(s_out);
                anpm_science_free(s_out);
                merge_domain_run(sj, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (s_out) { anpm_science_free(s_out); s_out = nullptr; }
        }
        if (run_plugins(311, 400)) return finalize(run);
    }

    /* ========== Priority 400: Conditional Plan (oven + oats) ========== */
    if (is_ram_store) {
        if (conditional_plan_handle_cpp(store_path, prompt, reference, image_val, nc_model,
                                        read_only, run, stage_fn, adm_fn, call_inkling,
                                        ask_clause)) {
            return finalize(run);
        }
    }

    if (is_ram_store && run_plugins(401,410)) return finalize(run);
    /* ========== Priority 410-420: Calendar Compound & Numeric Desktop ========== */
    if (image_val.is_null()) {
        /* 410: Calendar compound (libanpm_domains_core.so) */
        char *cc_out = nullptr;
        int ccrc = anpm_calendar_compound_parse(prompt.c_str(), &cc_out);
        if (ccrc == 1 && cc_out) {
            json spec = json::parse(cc_out);
            anpm_domains_core_free(cc_out);
            json subtasks = json::array();
            json answers = json::array();
            bool all_local = true;
            bool any_local = false;
            bool any_err = false;
            for (const auto &q : spec.at("questions")) {
                json sub_opts = {{"desktop_clock", reference.iso_utc()},
                                 {"default_zone", default_zone},
                                 {"save", false},
                                 {"read_only", read_only}};
                json child = ask_clause(q.get<std::string>(), sub_opts);
                subtasks.push_back(child);
                answers.push_back(child.value("answer", json("")));
                if (child.value("accepted", false)) any_local = true;
                else all_local = false;
                if (child.value("route", "") == "error") any_err = true;
            }
            char *fmt_out = nullptr;
            int frc = anpm_calendar_compound_format(spec.dump().c_str(), answers.dump().c_str(),
                                                    &fmt_out);
            if (frc == 1 && fmt_out) {
                run["answer"] = std::string(fmt_out);
                anpm_domains_core_free(fmt_out);
            } else if (fmt_out) {
                anpm_domains_core_free(fmt_out);
            }
            run["subtasks"] = subtasks;
            run["variant"] = "calendar_compound";
            run["accepted"] = (all_local && !any_err && frc == 1);
            run["route"] = any_err ? "error" : (all_local ? "moc" : (any_local ? "hybrid" : "inkling"));
            run["route_kind"] = any_err ? "error" : (all_local ? "anpm_only" : "hybrid_subtasks");
            run["execution_route"] =
                all_local ? "ANPM only" : (any_local ? "ANPM and Inkling" : "ANPM \xe2\x86\x92 Inkling fallback");
            stage_fn("finish", "Calendar compound answers", run["accepted"].get<bool>() ? "ok" : "incomplete",
                     {{"answer", run["answer"]}});
            return finalize(run);
        }
        if (cc_out) anpm_domains_core_free(cc_out);

    if (is_ram_store && run_plugins(411,420)) return finalize(run);
        /* 420: Numeric desktop (libanpm_domains_core.so) */
        if (is_ram_store) {
            char *nd_out = nullptr;
            run["reader_attempts"].push_back("anpm_numeric_bind_and_serve");
            int ndrc = anpm_numeric_bind_and_serve(store_path.c_str(), prompt.c_str(),
                                                   reference.iso_utc().c_str(), &nd_out);
            if (ndrc == 1 && nd_out) {
                json nd = json::parse(nd_out);
                anpm_domains_core_free(nd_out);
                merge_domain_run(nd, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (nd_out) anpm_domains_core_free(nd_out);
        }
    }

    if (is_ram_store && run_plugins(421,430)) return finalize(run);
    /* ========== Priority 430: Money Composition & Learned Order ========== */
    std::optional<json> money;
    if (is_ram_store && image_val.is_null()) {
        char *om_out = nullptr;
        int omrc = anpm_order_checkpoint_load(store_path.c_str(), &om_out);
        bool has_order_model = (omrc == 1 && om_out != nullptr);
        if (om_out) anpm_retail_free(om_out);

        if (has_order_model) {
            char *lo_out = nullptr;
            run["reader_attempts"].push_back("anpm_learned_order_serve");
            int lrc = anpm_learned_order_serve(store_path.c_str(), prompt.c_str(), &lo_out);
            if (lrc == 1 && lo_out) money = json::parse(lo_out);
            if (lo_out) anpm_retail_free(lo_out);
        }
        if (!money.has_value()) {
            char *ms_out = nullptr;
            run["reader_attempts"].push_back("anpm_money_serve");
            int mrc = anpm_money_serve(store_path.c_str(), prompt.c_str(), &ms_out);
            if (mrc == 1 && ms_out) money = json::parse(ms_out);
            if (ms_out) anpm_retail_free(ms_out);
        }
    }
    if (money.has_value()) {
        run["variant"] = "money_composition";
        run["composition_trace"] = *money;
        run["skill"] = "purchase_adjustment";
        run["graph"] = {{"primitives", json::object()}};
        run["training_junctions"] = json::array();
        run.erase("artifact_sha256");
        bool m_acc = money->value("accepted", false);
        stage_fn("bind", "Bind purchase adjustments and order", m_acc ? "ok" : "deferred",
                 {{"plan_candidates", money->value("plan_candidates", json::array())},
                  {"reason", money->value("reason", json(nullptr))},
                  {"order_decision", money->value("order_decision", json(nullptr))}});
        if (m_acc) {
            json prog = json::array();
            for (const auto &n : money->at("nodes")) prog.push_back(n.at("op"));
            run["accepted"] = true;
            run["route"] = "moc";
            run["route_kind"] = "anpm_only";
            run["execution_route"] = "ANPM only";
            run["answer"] = money->at("answer");
            run["program"] = prog;
            const auto &channels = money->at("pathways");
            json p_ops = json::array();
            for (const auto &p : channels) p_ops.push_back(p.at("operation"));
            stage_fn("plan", "Connect admitted pathways", "ok",
                     {{"pathways", p_ops},
                      {"edges", money->at("edges")},
                      {"origin", "validated_teacher_equations"},
                      {"candidate_only", false}});
            for (const auto &ch : channels) {
                std::string op_lbl = replace_all(ch.at("operation").get<std::string>(), "_", " ");
                adm_fn("hit", "Load " + op_lbl, "ok",
                       {{"contract", ch.at("contract")}, {"execution_route", run["execution_route"]}});
                for (const auto &node : money->at("nodes")) {
                    if (node.at("contract_id") == ch.at("contract_id")) {
                        std::string nop = node.at("op").get<std::string>();
                        std::string cap = nop;
                        if (!cap.empty() && cap[0] >= 'a' && cap[0] <= 'z') {
                            cap[0] = static_cast<char>(cap[0] - 'a' + 'A');
                        }
                        stage_fn("node_" + node.at("id").get<std::string>(), cap, "ok",
                                 {{"node", node.at("local_index")},
                                  {"node_id", node.at("id")},
                                  {"operation", nop},
                                  {"operand_nodes", node.at("inputs")},
                                  {"input_value", node.at("input_values")},
                                  {"output_value", node.at("value")},
                                  {"candidate_only", false}});
                    }
                }
            }
            stage_fn("native", "Inkling inference", "skipped",
                     {{"execution", "Both arguments and all requested pathways were available."}});
            stage_fn("finish", "Answer from ANPM", "ok", {{"answer", run["answer"]}});
            return finalize(run);
        }
        run["route_kind"] = "fallback";
        run["execution_route"] = "ANPM \xe2\x86\x92 Inkling fallback";
    }

    if (is_ram_store && run_plugins(431,440)) return finalize(run);
    /* ========== Priority 440: Retail Live (libanpm_retail.so) ========== */
    if (!money.has_value() && image_val.is_null() && is_ram_store) {
        char *rl_out = nullptr;
        run["reader_attempts"].push_back("anpm_retail_live_serve");
        int rrc = anpm_retail_live_serve(store_path.c_str(), prompt.c_str(),
                                         reference.iso_utc().c_str(), nullptr, &rl_out);
        if (rrc == 1 && rl_out) {
            json rl = json::parse(rl_out);
            anpm_retail_free(rl_out);
            merge_domain_run(rl, run, stage_fn, adm_fn);
            return finalize(run);
        }
        if (rl_out) anpm_retail_free(rl_out);
    }

    if (is_ram_store && run_plugins(441,450)) return finalize(run);
    /* ========== Priority 450: Grounded Desktop (libanpm_grounded.so) ========== */
    if (!money.has_value() && (grounded || !image_val.is_null())) {
        std::string img_str = image_val.is_null() ? "" : image_val.dump();
        char *gh_out = nullptr;
        run["reader_attempts"].push_back("anpm_grounded_handle");
        int grc = anpm_grounded_handle(store_path.c_str(), prompt.c_str(),
                                       reference.iso_utc().c_str(),
                                       image_val.is_null() ? nullptr : img_str.c_str(), &gh_out);
        if (grc == 1 && gh_out) {
            json gh = json::parse(gh_out);
            anpm_grounded_free(gh_out);
            merge_domain_run(gh, run, stage_fn, adm_fn);
            return finalize(run);
        }
        if (gh_out) anpm_grounded_free(gh_out);
    }

    if (is_ram_store && run_plugins(451,499)) return finalize(run);
    /* ========== Core Domain Recognition: Task Facets, Temp, Percentage, Calendar ========== */
    {
        char *td_out = nullptr;
        if (anpm_task_describe(prompt.c_str(), &td_out) == 1 && td_out) {
            json task = json::parse(td_out);
            anpm_domains_core_free(td_out);
            run["task_facets"] = task;
            stage_fn("task_facets", "Requested work", "observed", task);
        } else {
            if (td_out) anpm_domains_core_free(td_out);
            stage_fn("task_facets", "Requested work", "unavailable",
                     {{"reason", anpm_domains_core_last_error()}});
        }
    }

    enum class CoreSkill { None, Temperature, Percentage, Calendar };
    CoreSkill core_kind = CoreSkill::None;
    json skill_bindings = nullptr;
    std::string skill_name;
    std::string bind_label;
    bool learned_public = false;
    bool has_rate_mention = (anpm_pct_has_rate_mention(prompt.c_str()) == 1);

    if (!money.has_value()) {
        char *tb_out = nullptr;
        if (anpm_temp_bind(prompt.c_str(), &tb_out) == 1 && tb_out) {
            core_kind = CoreSkill::Temperature;
            skill_bindings = json::parse(tb_out);
            anpm_domains_core_free(tb_out);
            skill_name = "temperature_conversion";
            bind_label = "Bind a temperature conversion";
        } else {
            if (tb_out) anpm_domains_core_free(tb_out);
            if (has_rate_mention) {
                char *pb_out = nullptr;
                if (anpm_pct_bind(prompt.c_str(), &pb_out) == 1 && pb_out) {
                    core_kind = CoreSkill::Percentage;
                    skill_bindings = json::parse(pb_out);
                    anpm_domains_core_free(pb_out);
                } else {
                    if (pb_out) anpm_domains_core_free(pb_out);
                    if (is_ram_store) {
                        char *pub_out = nullptr;
                        int prc = anpm_public_binding_admitted(store_path.c_str(), prompt.c_str(),
                                                               &pub_out);
                        if (prc == 1 && pub_out) {
                            core_kind = CoreSkill::Percentage;
                            skill_bindings = json::parse(pub_out);
                            learned_public = true;
                        } else if (prc < 0) {
                            stage_fn("learned_binding", "Read learned wording", "unavailable",
                                     {{"reason", anpm_domains_core_last_error()}});
                        }
                        if (pub_out) anpm_domains_core_free(pub_out);
                    }
                }
                if (core_kind == CoreSkill::Percentage) {
                    skill_name = "percentage_change";
                    bind_label = (skill_bindings.value("requested_result", "") == "percentage_amount")
                                     ? "Bind percentage of a quantity to the admitted amount calculation"
                                     : "Bind a percentage change";
                }
            }
        }
    }

    bool compiled_pct = (core_kind == CoreSkill::Percentage && is_ram_store);
    std::optional<std::string> rejected_reason;

    if (money.has_value()) {
        rejected_reason = money->value("reason", "Purchase adjustment deferred");
    } else if (core_kind == CoreSkill::Temperature || core_kind == CoreSkill::Percentage) {
        run["skill"] = skill_name;
        run["bindings"] = skill_bindings;
        run["training_junctions"] = json::array();
        json prims = json::object();
        if (!compiled_pct) {
            char *comp_out = nullptr;
            int crc = (core_kind == CoreSkill::Temperature)
                          ? anpm_temp_compose(skill_bindings.dump().c_str(), &comp_out)
                          : anpm_pct_compose(skill_bindings.dump().c_str(), &comp_out);
            if (crc == 1 && comp_out) {
                for (const auto &op : json::parse(comp_out)) {
                    prims[op.get<std::string>()] = {{"provenance", "supplied skill"}};
                }
            }
            if (comp_out) anpm_domains_core_free(comp_out);
        }
        run["graph"] = {{"primitives", prims},
                        {"training_programs", json::array()},
                        {"training_junctions", json::array()}};
        json b_details = skill_bindings;
        b_details["authority"] =
            learned_public ? "qualified public training phrases" : "complete request grammar";
        b_details["skill"] = skill_name;
        b_details["origin"] = compiled_pct ? "argument_binding" : "supplied_skill";
        stage_fn("bind", bind_label, "ok", b_details);
    } else if (has_rate_mention) {
        rejected_reason =
            "The percentage skill could not bind one complete supported change and requested quantity.";
        stage_fn("bind", "Check percentage arguments", "abstain", {{"reason", *rejected_reason}});
    } else {
        /* Live calendar router (libanpm_domains_core.so) */
        char *lr_out = nullptr;
        (void)anpm_live_router_bind(prompt.c_str(), reference.iso_utc().c_str(),
                                    default_zone.c_str(), &lr_out);
        if (lr_out) {
            json lr = json::parse(lr_out);
            anpm_domains_core_free(lr_out);
            if (lr.contains("graph") && lr["graph"].is_object()) {
                run["graph"] = lr["graph"];
                if (lr["graph"].contains("training_junctions")) {
                    run["training_junctions"] = lr["graph"]["training_junctions"];
                }
            }
            bool bound_ok = false;
            if (lr.contains("stages") && lr["stages"].is_array()) {
                for (const auto &st : lr["stages"]) {
                    emit_stage(st);
                    std::string sn = st.value("name", "");
                    if (sn == "route" && st.contains("details") && st["details"].contains("work")) {
                        run["router_work"] = st["details"]["work"];
                    } else if (sn == "bind" && st.value("status", "") == "ok") {
                        run["bindings"] = st.value("details", json::object());
                        core_kind = CoreSkill::Calendar;
                        bound_ok = true;
                        break;
                    }
                }
            }
            if (!bound_ok) {
                rejected_reason = lr.value("reason", "Unrecognized request");
            }
        } else {
            rejected_reason = anpm_domains_core_last_error();
        }
    }

    /* Priority 500+: Concept explanation / explanation_inference (libanpm_science.so) + plugin slot */
    if (rejected_reason.has_value() && !money.has_value() && image_val.is_null() && is_ram_store &&
        !has_rate_mention) {
        {
            char *ce_out = nullptr;
            if (anpm_concept_explanation_serve(store_path.c_str(), prompt.c_str(), &ce_out) == 1 &&
                ce_out) {
                json cej = json::parse(ce_out);
                anpm_science_free(ce_out);
                merge_domain_run(cej, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (ce_out) { anpm_science_free(ce_out); ce_out = nullptr; }

            json comp_req = {{"store_path", store_path}, {"prompt", prompt}};
            if (anpm_concept_explanation_compound(comp_req.dump().c_str(), &ce_out) == 1 && ce_out) {
                json cej = json::parse(ce_out);
                anpm_science_free(ce_out);
                if (cej.value("accepted", false)) {
                    merge_domain_run(cej, run, stage_fn, adm_fn);
                    return finalize(run);
                }
            } else if (ce_out) {
                anpm_science_free(ce_out);
                ce_out = nullptr;
            }

            if (anpm_explanation_lookup(store_path.c_str(), prompt.c_str(), &ce_out) == 1 && ce_out) {
                json cej = json::parse(ce_out);
                anpm_science_free(ce_out);
                merge_domain_run(cej, run, stage_fn, adm_fn);
                return finalize(run);
            }
            if (ce_out) anpm_science_free(ce_out);
        }
        if (run_plugins(500, 599)) return finalize(run);
    }

    auto show_op = [&](const std::string &op, const json &details) {
        bool shadow = !run.value("accepted", false);
        std::string lbl = replace_all(op, "_", " ");
        bool cap_next = true;
        for (char &c : lbl) {
            if (cap_next && c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
            cap_next = (c == ' ');
        }
        if (shadow) lbl = "Check candidate \xc2\xb7 " + lbl;
        json d = details.is_object() ? details : json::object();
        d["candidate_only"] = shadow;
        stage_fn(op, lbl, shadow ? "candidate" : "ok", d);
    };

    auto describe_program = [&](const json &program, bool is_candidate, const json *graph) -> json {
        if (graph && graph->is_object()) {
            run["compiled_graph"] = *graph;
            json edges = json::array();
            if (graph->contains("nodes") && (*graph)["nodes"].is_array()) {
                for (const auto &n : (*graph)["nodes"]) edges.push_back(n.value("inputs", json::array()));
            }
            stage_fn("plan", is_candidate ? "Compile teacher equation" : "Load numerical graph",
                     is_candidate ? "candidate" : "ok",
                     {{"program", program},
                      {"candidate_only", is_candidate},
                      {"origin", "teacher_equation"},
                      {"operand_edges", edges}});
            return json::array();
        }
        json novel = json::array();
        if (core_kind == CoreSkill::Calendar && program.is_array()) {
            const auto &tj = run["training_junctions"];
            for (size_t i = 0; i + 1 < program.size(); ++i) {
                json edge = json::array({program[i], program[i + 1]});
                bool known = false;
                for (const auto &te : tj) {
                    if (te == edge) {
                        known = true;
                        break;
                    }
                }
                if (!known) novel.push_back(edge);
            }
        }
        bool is_skill = (core_kind == CoreSkill::Temperature || core_kind == CoreSkill::Percentage);
        std::string src =
            !is_candidate
                ? "persistent admission store"
                : (is_skill ? ("supplied " + replace_all(skill_name, "_", " ") + " skill")
                            : "typed fragment search");
        stage_fn("plan", is_candidate ? "Propose compatible fragments" : "Load admitted procedure",
                 is_candidate ? "candidate" : "ok",
                 {{"program", program},
                  {"candidate_only", is_candidate},
                  {"new_junctions", novel},
                  {"training_junctions", run["training_junctions"]},
                  {"origin", is_skill ? "supplied_skill" : "calendar_composition"},
                  {"source", src}});
        return novel;
    };

    bool learn_after_teacher = false;
    json missing_obs = nullptr;
    json context = json::object();

    if (rejected_reason.has_value()) {
        run["reason"] = *rejected_reason;
        adm_fn("unrecognized", "No supported procedure", "miss", {{"reason", *rejected_reason}});
        if (!money.has_value() && image_val.is_null() && is_ram_store) {
            /* Clarification check: missing percentage inputs */
            char *po_out = nullptr;
            if (anpm_clarification_percentage_obs(prompt.c_str(), &po_out) == 1 && po_out) {
                missing_obs = json::parse(po_out);
                char *srv_out = nullptr;
                int src = anpm_clarification_try_serve(store_path.c_str(), po_out, &srv_out);
                anpm_domains_core_free(po_out);
                if (src == 1 && srv_out) {
                    json cl = json::parse(srv_out);
                    anpm_domains_core_free(srv_out);
                    merge_domain_run(cl, run, stage_fn, adm_fn);
                    return finalize(run);
                }
                if (srv_out) anpm_domains_core_free(srv_out);
            } else if (po_out) {
                anpm_domains_core_free(po_out);
            }

            /* Clarification check: missing daily equal event count */
            char *ev_out = nullptr;
            if (anpm_event_count_bind(prompt.c_str(), reference.iso_utc().c_str(),
                                      default_zone.c_str(), &ev_out) == 1 &&
                ev_out) {
                char *srv_out = nullptr;
                int src = anpm_clarification_try_serve(store_path.c_str(), ev_out, &srv_out);
                anpm_relations_free(ev_out);
                if (src == 1 && srv_out) {
                    json cl = json::parse(srv_out);
                    anpm_domains_core_free(srv_out);
                    merge_domain_run(cl, run, stage_fn, adm_fn);
                    return finalize(run);
                }
                if (srv_out) anpm_domains_core_free(srv_out);
            } else if (ev_out) {
                anpm_relations_free(ev_out);
            }
        }
    } else {
        /* Build contract & execute if already admitted */
        char *c_out = nullptr;
        int crc = -1;
        if (core_kind == CoreSkill::Temperature) {
            crc = anpm_temp_contract(skill_bindings.dump().c_str(), &c_out);
        } else if (core_kind == CoreSkill::Percentage) {
            crc = anpm_pct_contract(skill_bindings.dump().c_str(), &c_out);
        } else {
            crc = anpm_calendar_contract(fp.c_str(), run["bindings"].dump().c_str(), &c_out);
        }
        if (crc != 1 || !c_out) {
            if (c_out) anpm_domains_core_free(c_out);
            throw std::runtime_error("Contract build failed: " +
                                     std::string(anpm_domains_core_last_error()));
        }
        context = json::parse(c_out);
        anpm_domains_core_free(c_out);
        try {
            std::optional<json> record;
            if (compiled_pct) {
                const auto keys = anpm::pct_keys::candidates(context);
                context = keys.front();
                for (const auto &key : keys) {
                    record = lookup_exec(key);
                    if (record) {
                        context = key;
                        break;
                    }
                }
            } else {
                record = lookup_exec(context);
            }
            if (!record) {
                adm_fn("miss", "First encounter \xc2\xb7 teacher required", "miss",
                       {{"contract", context}});
                learn_after_teacher = true;
            } else {
                json program = record->at("program");
                json adm_fields = {{"contract", context}};
                if (is_ram_store) {
                    adm_fields["receipt_contract_id"] = contract_id_cpp(context);
                } else if (record->contains("provenance") && (*record)["provenance"].is_object()) {
                    for (auto it = (*record)["provenance"].begin();
                         it != (*record)["provenance"].end(); ++it) {
                        adm_fields[it.key()] = it.value();
                    }
                }
                adm_fn("hit", "Previously validated procedure", "ok", adm_fields);
                const json *graph_ptr =
                    (compiled_pct && record->contains("graph") && (*record)["graph"].is_object())
                        ? &(*record)["graph"]
                        : nullptr;
                json novel = describe_program(program, false, graph_ptr);
                run["accepted"] = true;
                run["route"] = "moc";
                run["program"] = program;
                run["new_junctions"] = novel;

                if (compiled_pct && graph_ptr) {
                    char *ex_out = nullptr;
                    if (anpm_teacher_graph_execute(graph_ptr->dump().c_str(),
                                                   skill_bindings.dump().c_str(), &ex_out) != 1 ||
                        !ex_out) {
                        if (ex_out) anpm_domains_core_free(ex_out);
                        throw std::runtime_error(anpm_domains_core_last_error());
                    }
                    json ex = json::parse(ex_out);
                    anpm_domains_core_free(ex_out);
                    for (const auto &tr : ex.value("trace", json::array())) {
                        show_op(tr.at("op").get<std::string>(), tr.value("details", json::object()));
                    }
                    run["answer"] = ex.at("answer");
                } else if (core_kind == CoreSkill::Temperature ||
                           core_kind == CoreSkill::Percentage) {
                    char *ex_out = nullptr;
                    int erc = (core_kind == CoreSkill::Temperature)
                                  ? anpm_temp_execute(program.dump().c_str(),
                                                      skill_bindings.dump().c_str(), &ex_out)
                                  : anpm_pct_execute(program.dump().c_str(),
                                                     skill_bindings.dump().c_str(), &ex_out);
                    if (erc != 1 || !ex_out) {
                        if (ex_out) anpm_domains_core_free(ex_out);
                        throw std::runtime_error(anpm_domains_core_last_error());
                    }
                    json ex = json::parse(ex_out);
                    anpm_domains_core_free(ex_out);
                    for (const auto &tr : ex.value("trace", json::array())) {
                        show_op(tr.at("op").get<std::string>(), tr.value("details", json::object()));
                    }
                    run["answer"] = ex.at("answer");
                } else {
                    char *ans_out = nullptr;
                    char *tr_out = nullptr;
                    if (anpm_calendar_execute(program.dump().c_str(),
                                              run["bindings"].dump().c_str(),
                                              reference.iso_utc().c_str(), &ans_out, &tr_out) != 1 ||
                        !ans_out) {
                        if (ans_out) anpm_domains_core_free(ans_out);
                        if (tr_out) anpm_domains_core_free(tr_out);
                        throw std::runtime_error(anpm_domains_core_last_error());
                    }
                    run["answer"] = std::string(ans_out);
                    anpm_domains_core_free(ans_out);
                    if (tr_out) {
                        for (const auto &tr : json::parse(tr_out)) {
                            show_op(tr.at("op").get<std::string>(),
                                    tr.value("details", json::object()));
                        }
                        anpm_domains_core_free(tr_out);
                    }
                }
                stage_fn("finish", "Answer from admitted procedure", "ok",
                         {{"answer", run["answer"]}});
            }
        } catch (const std::exception &exc) {
            run["accepted"] = false;
            run["route"] = "inkling";
            run["program"] = json::array();
            run["new_junctions"] = json::array();
            run["reason"] = exc.what();
            adm_fn("unavailable", "Procedure unavailable", "error", {{"reason", exc.what()}});
        }
    }

    if (run.value("accepted", false)) {
        stage_fn("native", "Inkling inference", "skipped",
                 {{"execution", "Admitted procedure served this request."}});
        return finalize(run);
    }

    /* ========== Teacher Fallback & Online Procedure Admission ========== */
    bool is_calendar = (core_kind == CoreSkill::Calendar);
    bool is_skill = (core_kind == CoreSkill::Temperature || core_kind == CoreSkill::Percentage);
    bool general_text = (!has_instant && !has_desktop_clock && !is_calendar && !has_temporal_hint(prompt));
    std::optional<int> budget = general_max_tokens;
    if (!missing_obs.is_null() || (!general_text && (is_skill || is_calendar))) {
        budget = std::min(256, general_max_tokens.value_or(256));
    }
    std::string clock_policy =
        general_text
            ? "general_text"
            : (is_calendar ? "bound_local_date_and_format"
                           : ((!has_instant && !has_desktop_clock) ? "live_local_date_and_instant"
                                                                   : "reference_instant"));

    json ordinary;
    bool teacher_ok = false;
    try {
        int64_t t0 = perf_now_ns();
        json call_o = {
            {"default_zone", is_calendar ? run["bindings"].value("zone", default_zone) : default_zone},
            {"calendar_format", is_calendar ? run["bindings"].value("format", json(nullptr)) : json(nullptr)},
            {"live_calendar", !has_instant && !has_desktop_clock},
            {"general_text", general_text},
            {"max_tokens", budget ? json(*budget) : json(nullptr)},
            {"clarification_choice", !missing_obs.is_null()}};
        ordinary = call_inkling(prompt, call_o);
        run["ordinary_wall_ms"] = static_cast<double>(perf_now_ns() - t0) / 1e6;
        run["answer"] = ordinary.value("answer", json(nullptr));
        run["native"] = ordinary;
        run["prompt_rows"] = ordinary.value("prompt_rows", json(nullptr));
        run["decode_rows"] = ordinary.value("decode_rows", json(nullptr));
        json tb = (ordinary.contains("token_budget") && ordinary["token_budget"].is_object())
                      ? ordinary["token_budget"]
                      : json::object();
        stage_fn("native", "Inkling inference", "executed",
                 {{"request_id", ordinary.value("id", json(nullptr))},
                  {"prompt_rows", run["prompt_rows"]},
                  {"decode_rows", run["decode_rows"]},
                  {"stop", ordinary.value("finish_reason", json(nullptr))},
                  {"llama_cpp_timings", ordinary.value("engine_timings", json(nullptr))},
                  {"output", run["answer"]},
                  {"clock_policy", clock_policy},
                  {"max_tokens", tb.value("effective", budget ? json(*budget) : json(nullptr))}});
        teacher_ok = true;
    } catch (const NeedsTeacherError &) {
        throw;
    } catch (const std::exception &exc) {
        run["route"] = "error";
        run["answer"] = nullptr;
        run["prompt_rows"] = nullptr;
        run["decode_rows"] = nullptr;
        stage_fn("native", "Inkling inference", "error",
                 {{"error", exc.what()}, {"clock_policy", clock_policy}});
        if (learn_after_teacher) {
            adm_fn("rejected", "Teacher unavailable", "error",
                   {{"reason", exc.what()}, {"contract", context}});
        }
    }

    if (teacher_ok && !read_only) {
        if (!missing_obs.is_null() && is_ram_store) {
            char *cl_out = nullptr;
            if (anpm_clarification_learn(store_path.c_str(), missing_obs.dump().c_str(),
                                         ordinary.dump().c_str(), &cl_out) == 1 &&
                cl_out) {
                json cl = json::parse(cl_out);
                anpm_domains_core_free(cl_out);
                merge_domain_run(cl, run, stage_fn, adm_fn);
            } else if (cl_out) {
                anpm_domains_core_free(cl_out);
            }
        }

        if (learn_after_teacher) {
            try {
                if (ordinary.value("finish_reason", "") != "eos" ||
                    !ordinary.contains("answer") || !ordinary["answer"].is_string() ||
                    ordinary["answer"].get<std::string>().empty()) {
                    throw std::invalid_argument(
                        "Inkling did not complete a visible answer at end of generation.");
                }
                json evidence;
                if (compiled_pct) {
                    char *cg_out = nullptr;
                    if (anpm_teacher_graph_compile(ordinary.dump().c_str(),
                                                   skill_bindings.dump().c_str(), &cg_out) != 1 ||
                        !cg_out) {
                        if (cg_out) anpm_domains_core_free(cg_out);
                        throw std::invalid_argument(anpm_domains_core_last_error());
                    }
                    json cg = json::parse(cg_out);
                    anpm_domains_core_free(cg_out);
                    json graph = cg.at("graph");
                    evidence = cg.at("evidence");
                    json candidate = json::array();
                    for (const auto &n : graph.at("nodes")) candidate.push_back(n.at("op"));
                    describe_program(candidate, true, &graph);
                    char *ex_out = nullptr;
                    if (anpm_teacher_graph_execute(graph.dump().c_str(),
                                                   skill_bindings.dump().c_str(), &ex_out) == 1 &&
                        ex_out) {
                        for (const auto &tr : json::parse(ex_out).value("trace", json::array())) {
                            show_op(tr.at("op").get<std::string>(),
                                    tr.value("details", json::object()));
                        }
                        anpm_domains_core_free(ex_out);
                    } else if (ex_out) {
                        anpm_domains_core_free(ex_out);
                    }
                    run["candidate_program"] = candidate;
                    run["candidate_new_junctions"] = json::array();
                    evidence = ram_store->admit(context, candidate, evidence, &graph);
                } else {
                    char *comp_out = nullptr;
                    int crc = -1;
                    if (core_kind == CoreSkill::Temperature) {
                        crc = anpm_temp_compose(skill_bindings.dump().c_str(), &comp_out);
                    } else if (core_kind == CoreSkill::Percentage) {
                        crc = anpm_pct_compose(skill_bindings.dump().c_str(), &comp_out);
                    } else {
                        crc = anpm_calendar_compose(run["bindings"].dump().c_str(), nullptr,
                                                    &comp_out);
                    }
                    if (crc != 1 || !comp_out) {
                        if (comp_out) anpm_domains_core_free(comp_out);
                        throw std::invalid_argument("No compatible procedure for these bindings.");
                    }
                    json candidate = json::parse(comp_out);
                    anpm_domains_core_free(comp_out);
                    json novel = describe_program(candidate, true, nullptr);
                    run["candidate_program"] = candidate;
                    run["candidate_new_junctions"] = novel;

                    char *val_out = nullptr;
                    int vrc = -1;
                    if (core_kind == CoreSkill::Temperature) {
                        vrc = anpm_temp_validate(candidate.dump().c_str(),
                                                 skill_bindings.dump().c_str(),
                                                 ordinary.dump().c_str(), &val_out);
                    } else if (core_kind == CoreSkill::Percentage) {
                        vrc = anpm_pct_validate(candidate.dump().c_str(),
                                                skill_bindings.dump().c_str(),
                                                ordinary.dump().c_str(), &val_out);
                    } else {
                        vrc = anpm_calendar_validate(candidate.dump().c_str(),
                                                     run["bindings"].dump().c_str(),
                                                     reference.iso_utc().c_str(),
                                                     ordinary.dump().c_str(), &val_out);
                    }
                    if (vrc != 1 || !val_out) {
                        if (val_out) anpm_domains_core_free(val_out);
                        throw std::invalid_argument(anpm_domains_core_last_error());
                    }
                    evidence = json::parse(val_out);
                    anpm_domains_core_free(val_out);

                    if (is_ram_store) {
                        evidence = ram_store->admit(context, candidate, evidence, nullptr);
                    } else {
                        char *prov_out = nullptr;
                        if (anpm_sqlite_admit(sqlite_path->c_str(), context.dump().c_str(),
                                              candidate.dump().c_str(), evidence.dump().c_str(),
                                              &prov_out) != 1) {
                            if (prov_out) anpm_store_free(prov_out);
                            throw std::runtime_error(anpm_store_last_error());
                        }
                        if (prov_out) {
                            evidence = json::parse(prov_out);
                            anpm_store_free(prov_out);
                        }
                    }
                }
                json adm_fields = evidence.is_object() ? evidence : json::object();
                adm_fields["contract"] = context;
                adm_fn("admitted", "Procedure admitted for future requests", "ok", adm_fields);
                if (compiled_pct) {
                    if (anpm_dendrite_handoff_enqueue(store_path.c_str(), context.dump().c_str()) ==
                        1) {
                        stage_fn("dendrites", "Queued background dendrite discovery", "queued",
                                 {{"contract", context}});
                    } else {
                        stage_fn("dendrites", "Could not queue dendrite discovery", "error",
                                 {{"reason", anpm_sleep_last_error()}});
                    }
                }
            } catch (const std::exception &exc) {
                adm_fn("rejected", "Procedure withheld", "abstain",
                       {{"contract", context},
                        {"reason", exc.what()},
                        {"teacher_request_id", ordinary.value("id", json(nullptr))}});
            }
        }
    }

    return finalize(run);
}

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Core Error, Memory, Handler Registry & Top-Level Engine
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

const char *anpm_engine_last_error(void) { return last_error_cstr(); }

void anpm_engine_free(void *ptr) { std::free(ptr); }

int anpm_engine_register_handler(const char *name, int priority,
                                 anpm_engine_handler_cb cb, void *ctx) {
    clear_error();
    try {
        if (!name || !*name) {
            set_error("Handler name must be non-empty");
            return -1;
        }
        std::lock_guard<std::mutex> lk(g_handlers_mu);
        auto it = std::find_if(g_handlers.begin(), g_handlers.end(),
                               [&](const RegisteredHandler &h) { return h.name == name; });
        if (cb == nullptr) {
            if (it == g_handlers.end()) return 0;
            g_handlers.erase(it);
            return 1;
        }
        if (it != g_handlers.end()) {
            it->priority = priority;
            it->cb = cb;
            it->ctx = ctx;
            return 1;
        }
        g_handlers.push_back(RegisteredHandler{std::string(name), priority, ++g_handler_seq, cb, ctx});
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_engine_ask(const char *store_path, const char *prompt,
                    const char *options_json,
                    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                    anpm_engine_event_cb event_cb, void *event_ctx,
                    char **run_json_out) {
    clear_error();
    if (run_json_out) *run_json_out = nullptr;
    try {
        if (!prompt || !run_json_out) {
            set_error("Null prompt or run_json_out in anpm_engine_ask");
            return -1;
        }
        json opts = json::object();
        if (options_json && *options_json) {
            opts = json::parse(options_json);
            if (!opts.is_object()) {
                set_error("options_json must be a JSON object");
                return -1;
            }
        }
        opts.erase("turn_state");
        std::string sp = (store_path && *store_path) ? std::string(store_path) : "";
        json run = engine_ask_cpp(sp, prompt, opts, teacher_cb, teacher_ctx, event_cb, event_ctx);
        *run_json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
