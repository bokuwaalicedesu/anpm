#pragma once

#include "anpm/counting.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"
#include "anpm/transport.h"

#include <nlohmann/json.hpp>

#include <openssl/sha.h>
#include <zlib.h>

#include <dlfcn.h>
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
#include <functional>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace anpm::counting {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
namespace fs = std::filesystem;

/* ============================================================================
 * Error & Memory Helpers (defined in src/count_clarification.cpp)
 * ============================================================================ */

void clear_error();
void set_error(const std::string &msg);
const char *last_error_cstr();
char *dup_string(std::string_view s);

struct ValueError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct UnfinishedRoleProbe : ValueError {
    using ValueError::ValueError;
};

/* ============================================================================
 * 128-bit Exact Arithmetic (supports up to 32^16 = 2^80 with zero overflow)
 * ============================================================================ */

using u128 = unsigned __int128;

inline std::string u128_to_string(u128 v) {
    if (v == 0) return "0";
    std::string s;
    while (v > 0) {
        s.push_back(static_cast<char>('0' + static_cast<unsigned>(v % 10)));
        v /= 10;
    }
    std::reverse(s.begin(), s.end());
    return s;
}

inline u128 ipow128(int base, int exp) {
    u128 r = 1;
    u128 b = static_cast<u128>(base);
    int e = exp;
    while (e > 0) {
        if (e & 1) r *= b;
        b *= b;
        e >>= 1;
    }
    return r;
}

inline u128 iperm128(int n, int k) {
    if (k < 0 || n < 0 || k > n) return 0;
    u128 r = 1;
    for (int i = 0; i < k; ++i) r *= static_cast<u128>(n - i);
    return r;
}

inline u128 icomb128(int n, int k) {
    if (k < 0 || n < 0 || k > n) return 0;
    if (k > n - k) k = n - k;
    u128 r = 1;
    for (int i = 1; i <= k; ++i) {
        r = (r * static_cast<u128>(n - k + i)) / static_cast<u128>(i);
    }
    return r;
}

inline bool parse_u128(std::string_view s, u128 &out) {
    if (s.empty()) return false;
    u128 acc = 0;
    for (char c : s) {
        if (c < '0' || c > '9') return false;
        u128 d = static_cast<u128>(c - '0');
        if (acc > (std::numeric_limits<u128>::max() - d) / 10) return false;
        acc = acc * 10 + d;
    }
    out = acc;
    return true;
}

inline json u128_to_json(u128 v) {
    if (v <= static_cast<u128>(std::numeric_limits<uint64_t>::max())) {
        return static_cast<uint64_t>(v);
    }
    return u128_to_string(v);
}

/* ============================================================================
 * ASCII & UTF-8 Text Helpers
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

inline bool is_all_ascii_alpha(std::string_view s) {
    if (s.empty()) return false;
    for (char c : s) {
        if (!is_ascii_alpha(c)) return false;
    }
    return true;
}

inline bool is_all_ascii_digits(std::string_view s) {
    if (s.empty()) return false;
    for (char c : s) {
        if (!is_ascii_digit(c)) return false;
    }
    return true;
}

inline bool is_all_ascii(std::string_view s) {
    for (unsigned char c : s) {
        if (c >= 128) return false;
    }
    return true;
}

inline std::string trim_ws(std::string_view s) {
    size_t b = 0, e = s.size();
    while (b < e && is_ascii_space(s[b])) ++b;
    while (e > b && is_ascii_space(s[e - 1])) --e;
    return std::string(s.substr(b, e - b));
}

inline std::string ltrim_chars(std::string_view s, std::string_view chars) {
    size_t b = 0;
    while (b < s.size() && chars.find(s[b]) != std::string_view::npos) ++b;
    return std::string(s.substr(b));
}

inline std::string rtrim_chars(std::string_view s, std::string_view chars) {
    size_t e = s.size();
    while (e > 0 && chars.find(s[e - 1]) != std::string_view::npos) --e;
    return std::string(s.substr(0, e));
}

inline std::string strip_chars(std::string_view s, std::string_view chars) {
    size_t b = 0, e = s.size();
    while (b < e && chars.find(s[b]) != std::string_view::npos) ++b;
    while (e > b && chars.find(s[e - 1]) != std::string_view::npos) --e;
    return std::string(s.substr(b, e - b));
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

inline std::vector<std::string> split_ws(std::string_view s) {
    std::vector<std::string> out;
    size_t i = 0, n = s.size();
    while (i < n) {
        while (i < n && is_ascii_space(s[i])) ++i;
        if (i >= n) break;
        size_t j = i;
        while (j < n && !is_ascii_space(s[j])) ++j;
        out.emplace_back(s.substr(i, j - i));
        i = j;
    }
    return out;
}

inline std::string join_strings(const std::vector<std::string> &v, std::string_view sep) {
    std::string out;
    for (size_t i = 0; i < v.size(); ++i) {
        if (i) out.append(sep);
        out.append(v[i]);
    }
    return out;
}

inline std::string replace_all(std::string_view s, std::string_view from, std::string_view to) {
    if (from.empty()) return std::string(s);
    std::string out;
    out.reserve(s.size());
    size_t pos = 0;
    while (pos < s.size()) {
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

inline bool starts_with(std::string_view s, std::string_view pfx) {
    return s.size() >= pfx.size() && s.substr(0, pfx.size()) == pfx;
}

inline bool ends_with(std::string_view s, std::string_view sfx) {
    return s.size() >= sfx.size() && s.substr(s.size() - sfx.size()) == sfx;
}

inline std::string regex_escape(std::string_view s) {
    static constexpr std::string_view kMeta = R"(\.^$|()[]{}*+?)";
    std::string out;
    out.reserve(s.size() * 2);
    for (char c : s) {
        if (kMeta.find(c) != std::string_view::npos) out.push_back('\\');
        out.push_back(c);
    }
    return out;
}

/* UTF-8 decoding with exact Python codepoint indexing */
struct Utf8Index {
    std::vector<uint32_t> cps;
    std::vector<size_t> byte_offsets; // size == cps.size() + 1

    static Utf8Index build(std::string_view s) {
        Utf8Index idx;
        idx.cps.reserve(s.size());
        idx.byte_offsets.reserve(s.size() + 1);
        size_t i = 0;
        while (i < s.size()) {
            idx.byte_offsets.push_back(i);
            unsigned char b0 = static_cast<unsigned char>(s[i]);
            uint32_t cp = b0;
            size_t len = 1;
            if ((b0 & 0x80) == 0) {
                cp = b0;
                len = 1;
            } else if ((b0 & 0xE0) == 0xC0 && i + 1 < s.size()) {
                cp = ((b0 & 0x1Fu) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3Fu);
                len = 2;
            } else if ((b0 & 0xF0) == 0xE0 && i + 2 < s.size()) {
                cp = ((b0 & 0x0Fu) << 12) |
                     ((static_cast<unsigned char>(s[i + 1]) & 0x3Fu) << 6) |
                     (static_cast<unsigned char>(s[i + 2]) & 0x3Fu);
                len = 3;
            } else if ((b0 & 0xF8) == 0xF0 && i + 3 < s.size()) {
                cp = ((b0 & 0x07u) << 18) |
                     ((static_cast<unsigned char>(s[i + 1]) & 0x3Fu) << 12) |
                     ((static_cast<unsigned char>(s[i + 2]) & 0x3Fu) << 6) |
                     (static_cast<unsigned char>(s[i + 3]) & 0x3Fu);
                len = 4;
            }
            idx.cps.push_back(cp);
            i += len;
        }
        idx.byte_offsets.push_back(s.size());
        return idx;
    }

    size_t cp_len() const { return cps.size(); }

    std::string slice(std::string_view s, size_t cp_start, size_t cp_end) const {
        if (cp_start > cp_end || cp_end > cps.size()) return {};
        size_t b0 = byte_offsets[cp_start];
        size_t b1 = byte_offsets[cp_end];
        return std::string(s.substr(b0, b1 - b0));
    }

    size_t byte_to_cp(size_t b) const {
        auto it = std::lower_bound(byte_offsets.begin(), byte_offsets.end(), b);
        return static_cast<size_t>(it - byte_offsets.begin());
    }
};

inline void utf8_append(std::string &out, uint32_t cp) {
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

inline bool is_unicode_space(uint32_t cp) {
    return cp == ' ' || cp == '\t' || cp == '\n' || cp == '\r' || cp == '\f' || cp == '\v' ||
           cp == 0x00A0 || cp == 0x1680 || (cp >= 0x2000 && cp <= 0x200A) ||
           cp == 0x2028 || cp == 0x2029 || cp == 0x202F || cp == 0x205F || cp == 0x3000;
}

inline bool is_unicode_digit(uint32_t cp) { return cp >= '0' && cp <= '9'; }

inline bool is_unicode_letter(uint32_t cp) {
    if ((cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z')) return true;
    if (cp >= 0x00C0 && cp <= 0x024F && cp != 0x00D7 && cp != 0x00F7) return true;
    if (cp >= 0x0370 && cp <= 0x052F) return true;
    return false;
}

inline bool is_unicode_word(uint32_t cp) {
    return is_unicode_letter(cp) || is_unicode_digit(cp) || cp == '_';
}

inline uint32_t casefold_cp(uint32_t cp) {
    if (cp >= 'A' && cp <= 'Z') return cp + ('a' - 'A');
    if (cp >= 0x00C0 && cp <= 0x00D6) return cp + 0x20;
    if (cp >= 0x00D8 && cp <= 0x00DE) return cp + 0x20;
    return cp;
}

inline std::string utf8_casefold(std::string_view s) {
    auto idx = Utf8Index::build(s);
    std::string out;
    out.reserve(s.size());
    for (uint32_t cp : idx.cps) utf8_append(out, casefold_cp(cp));
    return out;
}

inline std::string utf8_slice(std::string_view s, size_t cp_start, size_t cp_end) {
    auto idx = Utf8Index::build(s);
    return idx.slice(s, cp_start, cp_end);
}

inline std::string utf8_replace_span(std::string_view s, size_t cp_start, size_t cp_end,
                                     std::string_view repl) {
    auto idx = Utf8Index::build(s);
    if (cp_start > cp_end || cp_end > idx.cp_len()) return std::string(s);
    size_t b0 = idx.byte_offsets[cp_start];
    size_t b1 = idx.byte_offsets[cp_end];
    std::string out;
    out.reserve(s.size() - (b1 - b0) + repl.size());
    out.append(s.substr(0, b0));
    out.append(repl);
    out.append(s.substr(b1));
    return out;
}

/* ============================================================================
 * Hashing, Base85 (RFC 1924 / Python base64.b85*), Zlib & Canonical JSON
 * ============================================================================ */

inline std::string bytes_to_hex(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.resize(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out[2 * i] = kHex[data[i] >> 4];
        out[2 * i + 1] = kHex[data[i] & 0xF];
    }
    return out;
}

inline bool hex_to_bytes(std::string_view hex, Bytes &out) {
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

inline std::array<uint8_t, 32> sha256_bytes(std::string_view s) {
    std::array<uint8_t, 32> digest{};
    SHA256(reinterpret_cast<const unsigned char *>(s.data()), s.size(), digest.data());
    return digest;
}

inline std::array<uint8_t, 32> sha256_bytes(const Bytes &b) {
    std::array<uint8_t, 32> digest{};
    SHA256(b.data(), b.size(), digest.data());
    return digest;
}

inline std::string sha256_hex(std::string_view s) {
    auto d = sha256_bytes(s);
    return bytes_to_hex(d.data(), d.size());
}

inline std::string sha256_hex(const Bytes &b) {
    auto d = sha256_bytes(b);
    return bytes_to_hex(d.data(), d.size());
}

/* Matches Python moc_ram.to_json_bytes: ensure_ascii=True, sort_keys=True, separators=(',',':') */
inline std::string to_json_ascii(const json &v) {
    return v.dump(-1, ' ', /*ensure_ascii=*/true);
}

/* Matches Python json.dumps(v, sort_keys=True, separators=(',',':'), ensure_ascii=False) */
inline std::string to_json_compact(const json &v) {
    return v.dump(-1, ' ', /*ensure_ascii=*/false);
}

/* Exact anpm_contract_id via libanpm_store.so */
inline std::string contract_id_str(const json &contract) {
    char hex[65]{};
    std::string raw = to_json_ascii(contract);
    if (anpm_contract_id(raw.c_str(), hex) != 1) {
        const char *e = anpm_store_last_error();
        throw ValueError(e && *e ? e : "anpm_contract_id failed");
    }
    return std::string(hex);
}

inline std::string b85_encode(const uint8_t *data, size_t len) {
    static constexpr char kAlpha[86] =
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";
    std::string out;
    out.reserve((len * 5 + 3) / 4);
    size_t i = 0;
    while (i < len) {
        size_t chunk = std::min<size_t>(4, len - i);
        uint32_t v = 0;
        for (size_t j = 0; j < 4; ++j) {
            v <<= 8;
            if (j < chunk) v |= data[i + j];
        }
        char buf[5];
        for (int k = 4; k >= 0; --k) {
            buf[k] = kAlpha[v % 85];
            v /= 85;
        }
        size_t emit = (chunk == 4) ? 5 : (chunk + 1);
        out.append(buf, emit);
        i += chunk;
    }
    return out;
}

inline std::string b85_encode(const Bytes &b) { return b85_encode(b.data(), b.size()); }

inline Bytes b85_decode(std::string_view s) {
    static const std::array<int8_t, 256> kMap = []() {
        std::array<int8_t, 256> m{};
        m.fill(-1);
        const char *alpha =
            "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";
        for (int i = 0; i < 85; ++i) m[static_cast<unsigned char>(alpha[i])] = static_cast<int8_t>(i);
        return m;
    }();
    Bytes out;
    out.reserve((s.size() * 4) / 5 + 4);
    size_t i = 0;
    while (i < s.size()) {
        size_t chunk = std::min<size_t>(5, s.size() - i);
        if (chunk == 1) throw ValueError("Invalid base85 length");
        uint64_t v = 0;
        for (size_t j = 0; j < 5; ++j) {
            int8_t d = (j < chunk) ? kMap[static_cast<unsigned char>(s[i + j])] : 84;
            if (d < 0) throw ValueError("Invalid base85 character");
            v = v * 85 + static_cast<uint64_t>(d);
        }
        if (v > 0xFFFFFFFFULL) throw ValueError("Base85 overflow");
        uint32_t w = static_cast<uint32_t>(v);
        size_t emit = (chunk == 5) ? 4 : (chunk - 1);
        for (size_t j = 0; j < emit; ++j) {
            out.push_back(static_cast<uint8_t>((w >> (24 - 8 * j)) & 0xFF));
        }
        i += chunk;
    }
    return out;
}

inline Bytes zlib_compress_bytes(const uint8_t *data, size_t len, int level = 9) {
    uLongf bound = compressBound(static_cast<uLong>(len));
    Bytes out(bound);
    int rc = compress2(out.data(), &bound, data, static_cast<uLong>(len), level);
    if (rc != Z_OK) throw ValueError("zlib compress failed");
    out.resize(bound);
    return out;
}

inline Bytes zlib_compress_str(std::string_view s, int level = 9) {
    return zlib_compress_bytes(reinterpret_cast<const uint8_t *>(s.data()), s.size(), level);
}

inline Bytes zlib_decompress_bounded(const uint8_t *data, size_t len, size_t max_bytes) {
    z_stream strm{};
    strm.next_in = const_cast<Bytef *>(data);
    strm.avail_in = static_cast<uInt>(len);
    if (inflateInit(&strm) != Z_OK) throw ValueError("zlib inflateInit failed");
    struct Guard {
        z_stream *p;
        ~Guard() { inflateEnd(p); }
    } g{&strm};
    Bytes out;
    std::array<uint8_t, 16384> buf{};
    int rc = Z_OK;
    while (rc == Z_OK) {
        strm.next_out = buf.data();
        strm.avail_out = static_cast<uInt>(buf.size());
        rc = inflate(&strm, Z_NO_FLUSH);
        size_t produced = buf.size() - strm.avail_out;
        if (out.size() + produced > max_bytes) {
            throw ValueError("Decompressed payload exceeds size limit");
        }
        out.insert(out.end(), buf.data(), buf.data() + produced);
    }
    if (rc != Z_STREAM_END || strm.avail_in != 0) {
        throw ValueError("Corrupt or trailing zlib stream");
    }
    return out;
}

inline json decode_b85_zlib_json(std::string_view encoded, size_t max_bytes = 8000000) {
    Bytes comp = b85_decode(encoded);
    Bytes raw = zlib_decompress_bounded(comp.data(), comp.size(), max_bytes);
    return json::parse(raw.begin(), raw.end());
}

inline std::string encode_b85_zlib_json(const json &v, size_t *compressed_bytes_out = nullptr) {
    std::string raw = to_json_compact(v);
    Bytes comp = zlib_compress_str(raw, 9);
    if (compressed_bytes_out) *compressed_bytes_out = comp.size();
    return b85_encode(comp);
}

/* ============================================================================
 * Durable File I/O, Locking & Store Guard
 * ============================================================================ */

inline void fsync_dir_path(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd >= 0) {
        ::fsync(fd);
        ::close(fd);
    }
}

inline void save_json_atomic(const fs::path &path, const json &v) {
    if (path.has_parent_path()) fs::create_directories(path.parent_path());
    fs::path tmp = path;
    tmp += ".tmp." + std::to_string(::getpid());
    std::string data = v.dump(2) + "\n";
    int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (fd < 0) throw std::runtime_error("Cannot create temp file: " + tmp.string());
    size_t written = 0;
    while (written < data.size()) {
        ssize_t n = ::write(fd, data.data() + written, data.size() - written);
        if (n < 0) {
            if (errno == EINTR) continue;
            ::close(fd);
            ::unlink(tmp.c_str());
            throw std::runtime_error("Write failed: " + tmp.string());
        }
        written += static_cast<size_t>(n);
    }
    ::fsync(fd);
    ::close(fd);
    if (::rename(tmp.c_str(), path.c_str()) != 0) {
        ::unlink(tmp.c_str());
        throw std::runtime_error("Rename failed: " + path.string());
    }
    if (path.has_parent_path()) fsync_dir_path(path.parent_path());
}

inline json read_json_file(const fs::path &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("Cannot open file: " + path.string());
    std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    return json::parse(content);
}

struct FileLockGuard {
    int fd = -1;
    explicit FileLockGuard(const fs::path &lock_path) {
        if (lock_path.has_parent_path()) fs::create_directories(lock_path.parent_path());
        fd = ::open(lock_path.c_str(), O_CREAT | O_WRONLY | O_APPEND | O_CLOEXEC, 0644);
        if (fd >= 0) {
            while (::flock(fd, LOCK_EX) != 0 && errno == EINTR) {}
        }
    }
    ~FileLockGuard() {
        if (fd >= 0) {
            ::flock(fd, LOCK_UN);
            ::close(fd);
        }
    }
    FileLockGuard(const FileLockGuard &) = delete;
    FileLockGuard &operator=(const FileLockGuard &) = delete;
};

struct StoreGuard {
    anpm_store *handle = nullptr;
    fs::path dir;

    explicit StoreGuard(const char *store_path) {
        if (!store_path || !*store_path) throw ValueError("store_path must be non-empty");
        dir = fs::path(store_path);
        handle = anpm_store_open(store_path, 64ULL << 20, "always", 16, nullptr, nullptr);
        if (!handle) {
            const char *e = anpm_store_last_error();
            throw std::runtime_error(e && *e ? e : "anpm_store_open failed");
        }
    }
    ~StoreGuard() {
        if (handle) anpm_store_close(handle);
    }
    StoreGuard(const StoreGuard &) = delete;
    StoreGuard &operator=(const StoreGuard &) = delete;

    std::optional<json> lookup_execution(const json &contract) const {
        char *out = nullptr;
        std::string key = to_json_ascii(contract);
        int rc = anpm_store_lookup_execution(handle, key.c_str(), &out);
        if (rc < 0) {
            const char *e = anpm_store_last_error();
            throw std::runtime_error(e && *e ? e : "anpm_store_lookup_execution failed");
        }
        if (rc == 0 || !out) {
            if (out) anpm_store_free(out);
            return std::nullopt;
        }
        json parsed = json::parse(out);
        anpm_store_free(out);
        return parsed;
    }

    json admit(const json &contract, const json &program, const json &evidence,
               const std::optional<json> &graph = std::nullopt) const {
        char *out = nullptr;
        std::string c = to_json_ascii(contract);
        std::string p = to_json_ascii(program);
        std::string ev = to_json_ascii(evidence);
        std::string g = graph ? to_json_ascii(*graph) : "";
        int rc = anpm_store_admit(handle, c.c_str(), p.c_str(), ev.c_str(),
                                  graph ? g.c_str() : nullptr, &out);
        if (rc < 0) {
            const char *e = anpm_store_last_error();
            if (out) anpm_store_free(out);
            throw std::runtime_error(e && *e ? e : "anpm_store_admit failed");
        }
        json res = out ? json::parse(out) : json::object();
        if (out) anpm_store_free(out);
        return res;
    }
};

/* ============================================================================
 * Teacher Adapter (callback or libanpm_transport.so fallback)
 * ============================================================================ */

struct TeacherClient {
    anpm_count_teacher_cb cb = nullptr;
    void *ctx = nullptr;

    json teacher_configuration() const {
        if (cb) {
            json req = {{"kind", "config"}};
            char *resp = nullptr;
            char *err = nullptr;
            int rc = cb(ctx, req.dump().c_str(), &resp, &err);
            if (rc == 1 && resp) {
                json parsed = json::parse(resp);
                std::free(resp);
                if (err) std::free(err);
                return parsed;
            }
            if (resp) std::free(resp);
            if (err) std::free(err);
        }
        char *out = nullptr;
        if (anpm_teacher_configuration(&out) == 1 && out) {
            json parsed = json::parse(out);
            anpm_transport_free(out);
            return parsed;
        }
        if (out) anpm_transport_free(out);
        return json{{"adapter", "native"}, {"model", "inkling"}};
    }

    /* Matches moc_count_guard_language.call(folder, name, instruction, prompt, schema) -> (id, obj) */
    std::pair<std::string, json> call_structured(const fs::path &folder, const std::string &name,
                                                 const std::string &instruction,
                                                 const std::string &prompt,
                                                 const json &schema,
                                                 int max_tokens = 410) const {
        fs::path path = folder / (name + ".json");
        json receipt;
        if (!folder.empty() && fs::exists(path)) {
            receipt = read_json_file(path);
            if (receipt.value("instruction", "") != instruction ||
                receipt.value("prompt", "") != prompt || receipt.at("schema") != schema) {
                throw ValueError("Guard training receipt belongs to a different prompt or schema.");
            }
        } else {
            json messages = json::array(
                {{{"role", "system"}, {"content", instruction}},
                 {{"role", "user"}, {"content", prompt}}});
            json answer;
            if (cb) {
                json req = {{"kind", "structured"},
                            {"folder", folder.string()},
                            {"name", name},
                            {"instruction", instruction},
                            {"prompt", prompt},
                            {"messages", messages},
                            {"max_tokens", max_tokens},
                            {"response_schema", schema}};
                char *resp = nullptr;
                char *err = nullptr;
                int rc = cb(ctx, req.dump().c_str(), &resp, &err);
                if (rc != 1 || !resp) {
                    std::string emsg = err ? std::string(err) : "Teacher callback failed";
                    if (resp) std::free(resp);
                    if (err) std::free(err);
                    throw ValueError(emsg);
                }
                answer = json::parse(resp);
                std::free(resp);
                if (err) std::free(err);
                // Allow shorthand test callbacks returning {"id": "...", "structured": {...}}
                if (answer.contains("structured") && !answer.contains("answer")) {
                    answer["answer"] = answer["structured"].dump();
                }
                if (!answer.contains("finish_reason")) answer["finish_reason"] = "eos";
            } else {
                char *hjson = nullptr;
                int hrc = anpm_ram_require_headroom(10, 1, &hjson);
                if (hjson) anpm_store_free(hjson);
                if (hrc == 0) throw ValueError("Insufficient RAM headroom");
                json treq = {{"messages", messages},
                             {"max_tokens", max_tokens},
                             {"response_schema", schema},
                             {"require_messages", true}};
                char *resp = nullptr;
                char *inc = nullptr;
                int rc = anpm_teacher_complete(treq.dump().c_str(), nullptr, nullptr, &resp, &inc);
                if (inc) anpm_transport_free(inc);
                if (rc != 1 || !resp) {
                    const char *e = anpm_transport_last_error();
                    if (resp) anpm_transport_free(resp);
                    throw ValueError(e && *e ? e : "anpm_teacher_complete failed");
                }
                answer = json::parse(resp);
                anpm_transport_free(resp);
            }
            if (answer.value("finish_reason", "") != "eos" || answer.value("id", "").empty()) {
                throw ValueError(answer.value("finish_reason", "incomplete"));
            }
            receipt = {{"instruction", instruction},
                       {"prompt", prompt},
                       {"schema", schema},
                       {"native", answer}};
            if (!folder.empty()) save_json_atomic(path, receipt);
        }
        const auto &a = receipt.at("native");
        if (!cb) {
            json identity = a.value("teacher_identity", json::object());
            json required = teacher_configuration();
            for (auto &[k, v] : required.items()) {
                if (!v.is_null() && identity.value(k, json()) != v) {
                    throw ValueError("Cached guard statement belongs to a different teacher.");
                }
            }
        }
        json parsed = a.contains("structured") && a["structured"].is_object()
                          ? a["structured"]
                          : json::parse(a.at("answer").get<std::string>());
        return {a.at("id").get<std::string>(), parsed};
    }

    /* Matches moc_choice_role_teaching._read_or_ask(item, messages, schema, cache) */
    json read_or_ask(const json &item, const json &messages, const json &schema,
                     std::vector<json> &cache, int budget = 440) const {
        json packet = {{"messages", messages}, {"schema", schema}, {"budget", budget}};
        if (cb) {
            json req = {{"kind", "role_probe"},
                        {"item", item},
                        {"messages", messages},
                        {"response_schema", schema},
                        {"max_tokens", budget},
                        {"cache_len", cache.size()}};
            char *resp = nullptr;
            char *err = nullptr;
            int rc = cb(ctx, req.dump().c_str(), &resp, &err);
            if (rc != 1 || !resp) {
                std::string emsg = err ? std::string(err) : "Role probe callback failed";
                if (resp) std::free(resp);
                if (err) std::free(err);
                throw ValueError(emsg);
            }
            json row = json::parse(resp);
            std::free(resp);
            if (err) std::free(err);
            if (!row.contains("structured") && row.contains("answer") && row["answer"].is_string()) {
                row["structured"] = json::parse(row["answer"].get<std::string>());
            }
            cache.push_back(row);
            return row;
        }
        std::string digest = sha256_hex(to_json_compact(packet));
        std::string tid = item.value("teacher_id", "");
        std::string tkey = (tid.size() >= 32 && tid.size() <= 64 &&
                            std::all_of(tid.begin(), tid.end(), [](char c) {
                                return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f');
                            }))
                               ? tid
                               : sha256_hex(tid);
        fs::path root = fs::path(item.at("store").get<std::string>()) / "router-teaching-v1" /
                        "role-probes" / tkey;
        fs::path file = root / (digest + ".json");
        json receipt;
        if (fs::is_regular_file(file)) {
            receipt = read_json_file(file);
            if (receipt.at("request") != packet) {
                throw ValueError("Choice-role receipt does not belong to this question.");
            }
        } else {
            char *hjson = nullptr;
            int hrc = anpm_ram_require_headroom(10, 1, &hjson);
            if (hjson) anpm_store_free(hjson);
            if (hrc == 0) throw ValueError("Insufficient RAM headroom");
            json treq = {{"messages", messages},
                         {"max_tokens", budget},
                         {"response_schema", schema},
                         {"require_messages", true}};
            char *resp = nullptr;
            char *inc = nullptr;
            int rc = anpm_teacher_complete(treq.dump().c_str(), nullptr, nullptr, &resp, &inc);
            if (rc == -2) {
                if (inc) anpm_transport_free(inc);
                if (resp) anpm_transport_free(resp);
                treq["max_tokens"] = budget * 2;
                rc = anpm_teacher_complete(treq.dump().c_str(), nullptr, nullptr, &resp, &inc);
            }
            if (inc) anpm_transport_free(inc);
            if (rc == -2) {
                if (resp) anpm_transport_free(resp);
                throw UnfinishedRoleProbe(
                    "The structured role probe did not complete within either budget.");
            }
            if (rc != 1 || !resp) {
                const char *e = anpm_transport_last_error();
                if (resp) anpm_transport_free(resp);
                throw ValueError(e && *e ? e : "anpm_teacher_complete failed");
            }
            receipt = json::parse(resp);
            anpm_transport_free(resp);
            receipt["request"] = packet;
            if (!receipt.contains("structured") && receipt.contains("answer")) {
                receipt["structured"] = json::parse(receipt["answer"].get<std::string>());
            }
            save_json_atomic(file, receipt);
        }
        cache.push_back(receipt);
        return receipt;
    }

    /* Native text completion (used by moc_count_lesson & moc_count_narrative_teacher) */
    json ask_native(const std::string &prompt, int max_tokens = 256,
                    const std::optional<json> &messages = std::nullopt) const {
        if (cb) {
            json req = {{"kind", "native"}, {"prompt", prompt}, {"max_tokens", max_tokens}};
            if (messages) req["messages"] = *messages;
            char *resp = nullptr;
            char *err = nullptr;
            int rc = cb(ctx, req.dump().c_str(), &resp, &err);
            if (rc != 1 || !resp) {
                std::string emsg = err ? std::string(err) : "Native teacher callback failed";
                if (resp) std::free(resp);
                if (err) std::free(err);
                throw std::runtime_error(emsg);
            }
            json parsed = json::parse(resp);
            std::free(resp);
            if (err) std::free(err);
            return parsed;
        }
        json nreq = {{"prompt", prompt}, {"save", false}, {"max_tokens", max_tokens}};
        if (messages) nreq["messages"] = *messages;
        char *out = nullptr;
        int rc = anpm_native_ask(nreq.dump().c_str(), nullptr, nullptr, &out);
        if (rc != 1 || !out) {
            const char *e = anpm_transport_last_error();
            if (out) anpm_transport_free(out);
            throw std::runtime_error(e && *e ? e : "anpm_native_ask failed");
        }
        json parsed = json::parse(out);
        anpm_transport_free(out);
        return parsed;
    }
};

/* ============================================================================
 * Shared Domain Structures & Primitives
 * ============================================================================ */

struct Dimensions {
    int choices = 0;
    int slots = 0;

    Dimensions() = default;
    Dimensions(int c, int s) : choices(c), slots(s) {
        if (!(1 <= c && c <= 32 && 1 <= s && s <= 16)) {
            throw ValueError("Counting requires 1-32 choices and 1-16 positions.");
        }
    }
    bool operator==(const Dimensions &o) const { return choices == o.choices && slots == o.slots; }
    bool operator<(const Dimensions &o) const {
        return choices < o.choices || (choices == o.choices && slots < o.slots);
    }
};

struct NumberSpan {
    size_t start = 0; // UTF-8 codepoint index
    size_t end = 0;   // UTF-8 codepoint index
    std::string text;
    int value = 0;

    json to_json() const {
        return {{"start", start}, {"end", end}, {"text", text}, {"value", value}};
    }
    static NumberSpan from_json(const json &j) {
        NumberSpan s;
        s.start = j.at("start").get<size_t>();
        s.end = j.at("end").get<size_t>();
        s.text = j.value("text", "");
        s.value = j.at("value").get<int>();
        return s;
    }
};

struct WordTok {
    std::string text;
    size_t start = 0;
    size_t end = 0;
};

struct ChoiceToken {
    std::string key;
    size_t start = 0;
    size_t end = 0;
    std::optional<int> value;
};

struct ConcreteWords {
    std::unordered_set<std::string> concrete;
    std::unordered_set<std::string> action;
};

/* Shared constants matching Python modules */
inline json repeated_choices_contract() {
    return {{"domain", "basic_math"},
            {"operation", "count_ordered_independent_choices"},
            {"policy", "nonempty-positions-with-replacement-v1"}};
}

inline json repeated_choices_graph() {
    return {{"schema", "anpm.grounded-dag.v1"},
            {"nodes",
             json::array({{{"op", "choices_per_position"}, {"inputs", json::array()}},
                          {{"op", "ordered_position_count"}, {"inputs", json::array()}},
                          {{"op", "integer_power"}, {"inputs", json::array({0, 1})}}})},
            {"output", 2}};
}

inline json json_schema_obj(const json &props) {
    json req = json::array();
    for (auto &[k, _] : props.items()) req.push_back(k);
    return {{"type", "object"},
            {"properties", props},
            {"required", req},
            {"additionalProperties", false}};
}

inline json teacher_messages(const std::string &system_prompt, const std::string &user_prompt) {
    return json::array({{{"role", "system"}, {"content", system_prompt}},
                        {{"role", "user"}, {"content", user_prompt}}});
}

/* ============================================================================
 * Shared Core Functions (implemented across count_*.cpp)
 * ============================================================================ */

/* Data file loader (implemented in count_meaning.cpp) */
fs::path find_scripts_data_dir();
const ConcreteWords &concrete_words();
const std::unordered_map<std::string, std::vector<std::string>> &noun_candidates();
const std::unordered_map<std::string, std::vector<std::string>> &transparent_noun_parents();
const std::unordered_map<std::string, uint32_t> &scene_colors();

/* Choice-role forms & repeated choices (implemented in count_clarification.cpp) */
std::vector<NumberSpan> number_spans(std::string_view prompt);
std::optional<std::pair<std::vector<ChoiceToken>, json>> choice_role_frame(std::string_view prompt);
std::optional<Dimensions> repeated_choices_bind(std::string_view prompt);
u128 repeated_choices_execute(const json &record, const Dimensions &dims,
                              json *stages_out = nullptr);
bool repeated_choices_handle(const StoreGuard &store, const std::string &prompt, json &run);
std::optional<u128> visible_count_from_text(std::string_view text);

/* Lexicon & bounded-regex helpers (implemented in count_lexicon.cpp) */
std::string lexicon_terms_regex(const std::vector<std::string> &terms, bool nouns = false);
std::optional<std::vector<std::string>> char_atoms(std::string_view text);
struct PopulationHit {
    size_t start = 0;
    size_t end = 0;
    std::vector<std::string> members;
    std::string kind;
};
std::optional<PopulationHit> char_population(std::string_view prompt,
                                             const std::set<std::string> &verified);

/* FiniteLanguage (moc_count_math_language.py) */
std::optional<std::pair<Dimensions, json>> math_language_read(const json &model,
                                                              const std::string &prompt);
std::optional<std::pair<Dimensions, json>> math_language_lookup(const StoreGuard &store,
                                                                const std::string &prompt);
json math_language_acquire_vocabulary(const StoreGuard &store, const TeacherClient &tc);
json math_language_acquire_slots(const StoreGuard &store, const TeacherClient &tc);
json math_language_acquire_examples(const StoreGuard &store, const TeacherClient &tc);
json math_language_written_marks(const StoreGuard &store, const TeacherClient &tc);
json math_language_refresh(const StoreGuard &store, const json &rows, const json &calibration,
                           const TeacherClient &tc);

/* SetReader (moc_count_set_language.py) */
std::optional<std::pair<Dimensions, json>> set_language_read(const json &model,
                                                             const std::string &prompt);
std::optional<std::pair<Dimensions, json>> set_language_lookup(const StoreGuard &store,
                                                               const std::string &prompt);
json set_language_teach(const StoreGuard &store, const json &rows, const json &calibration,
                        const TeacherClient &tc);
json set_language_teach_system(const StoreGuard &store, const json &rows, const json &calibration,
                               const TeacherClient &tc);

/* Character sets (moc_count_character_sets.py) */
json character_sets_acquire(const StoreGuard &store, const TeacherClient &tc);
json character_sets_arities(const StoreGuard &store, const TeacherClient &tc);
json character_sets_coordinate_types(const StoreGuard &store, const TeacherClient &tc);
json character_sets_typed_letters(const StoreGuard &store, const TeacherClient &tc);
json character_sets_number_systems(const StoreGuard &store, const TeacherClient &tc);

/* Tiles (moc_count_tiles.py) */
std::vector<std::string> tiles_tokens(std::string_view s);
std::vector<std::string> tiles_template(std::string_view s, std::string_view k);
std::vector<std::string> tiles_canonical(const std::vector<std::string> &seq);
json tiles_from_sources(const json &rows, const json &acquired);
std::optional<std::pair<Dimensions, json>> tiles_read(const json &model,
                                                      const std::string &prompt);
std::optional<std::pair<Dimensions, json>> tiles_lookup(const StoreGuard &store,
                                                        const std::string &prompt);
json tiles_persist(const StoreGuard &store, const json &model, const json &evidence);
json tiles_acquire(const fs::path &folder, const std::string &style, const TeacherClient &tc);
json tiles_refresh(const StoreGuard &store, const json &rows, const json &calibration,
                   const TeacherClient &tc);

/* Lexicon acquisition modules (implemented in count_lexicon.cpp) */
json guard_language_acquire(const fs::path &folder, const TeacherClient &tc);
json actions_acquire(const StoreGuard &store, const TeacherClient &tc);
json assertion_operators_acquire(const fs::path &folder, const json &rows, const TeacherClient &tc);
json concepts_acquire(const StoreGuard &store, const json &rows, const TeacherClient &tc);
json goal_verbs_acquire(const StoreGuard &store, const json &rows, const TeacherClient &tc);
json goal_verbs_confirm_submissions(const StoreGuard &store, const TeacherClient &tc);
json modal_words_acquire(const StoreGuard &store, const TeacherClient &tc);
json modal_recheck_acquire(const StoreGuard &store, const TeacherClient &tc);
json result_types_propose(const json &rows);
json result_types_acquire(const StoreGuard &store, const json &rows, const TeacherClient &tc);
json typed_width_acquire(const StoreGuard &store, const TeacherClient &tc);

/* Scope & Classifier & Stores (implemented in count_scope.cpp) */
std::string scope_lemma(std::string_view word);
std::vector<WordTok> scope_words(std::string_view text);
std::vector<std::pair<std::vector<WordTok>, bool>> scope_parts(const std::vector<WordTok> &tokens);
std::optional<std::pair<size_t, size_t>> scope_literal(std::string_view prompt,
                                                       std::string_view quote);
std::optional<std::pair<size_t, size_t>> scope_list(std::string_view prompt,
                                                    const json &annotation);
std::vector<std::string> scope_marked(const std::vector<WordTok> &tokens, std::string_view source,
                                      const json &spans, const json &fixed,
                                      const std::map<std::string, std::string> &nouns);
bool scope_positive(const json &row, std::map<std::string, std::string> &typed_out,
                    json &patterns_out, json &guards_out);
bool unresolved_alternative(std::string_view text);
json enforce_asserted_scope(const json &row);
json scope_build_model(const json &rows);
std::optional<std::pair<Dimensions, json>> scope_model_predict(const json &model,
                                                               const std::string &prompt);
bool scope_model_permits_new_reading(const json &model, const std::string &prompt);
bool scope_model_consistent_cardinal(const json &model, const Dimensions &dims,
                                     const std::string &prompt);
std::optional<std::pair<std::optional<Dimensions>, json>> inspect_scope(const StoreGuard &store,
                                                                        const std::string &prompt);
std::optional<std::pair<Dimensions, json>> bind_scope(const StoreGuard &store,
                                                      const std::string &prompt);
json scope_publish(const StoreGuard &store, const json &rows, const json &validation,
                   const json &hints, const json &role_records, const json &cardinals);
bool formula_matches(std::string_view expression, int c, int s);
json scope_recheck(const StoreGuard *store, const json &item, const json &event,
                   const TeacherClient &tc);
json scope_resolve_referents(const StoreGuard *store, const json &item, const json &event,
                             const TeacherClient &tc);
std::optional<json> scope_enqueue(const StoreGuard &store, const json &item, const json &decision);
json scope_background(const StoreGuard &store, const json &item, const TeacherClient &tc);

/* LexicalScope classifier (count_scope.cpp) */
std::vector<std::string> classifier_literals(std::string_view text);
json lexical_scope_build(const json &rows, const json &hints, const json &role_records);
std::optional<std::pair<Dimensions, json>> lexical_scope_predict(const json &data,
                                                                 const std::string &prompt);
std::pair<std::optional<json>, json> lexical_qualification(const json &rows, const json &hints,
                                                           const json &role_records,
                                                           const json &validation);

/* Predicate & Relational Stores (count_scope.cpp) */
json predicate_store_compile_model(const json &rows, const json &hints, const json &lex);
std::pair<std::optional<Dimensions>, json> predicate_store_read(const json &model,
                                                                const std::string &prompt);
std::optional<std::pair<Dimensions, json>> predicate_store_lookup(const StoreGuard &store,
                                                                  const std::string &prompt);
std::pair<std::vector<std::string>, json> predicate_store_grade(const json &model,
                                                                const json &rows);
std::pair<json, json> predicate_store_prepare(const json &rows, const json &hints, const json &lex,
                                              const json &calibration);
json predicate_store_publish(const StoreGuard &store, const json &rows, const json &hints,
                             const json &lex, const json &calibration);
json predicate_store_update(const StoreGuard &store, const json &rows, const json &hints,
                            const json &calibration, const TeacherClient &tc);
json predicate_contrast_acquire(const StoreGuard &store, const TeacherClient &tc);

json relational_scope_learn(const json &rows, const json &operator_bank, const json &contrasts,
                            const json &actions, const json &widths);
std::pair<std::optional<Dimensions>, json> relational_scope_read(
    const json &base_model, const json &extra, const std::string &prompt,
    const std::optional<std::pair<Dimensions, json>> &roles);
json relational_store_compile_data(const json &rows, const json &role_examples, const json &hints,
                                   const json &lex, const json &ops, const json &contrasts,
                                   const json &actions, const json &widths);
std::pair<std::optional<Dimensions>, json> relational_store_read(const json &data,
                                                                 const std::string &prompt);
std::optional<std::pair<Dimensions, json>> relational_store_lookup(const StoreGuard &store,
                                                                   const std::string &prompt);
std::pair<json, json> relational_store_prepare(const json &rows, const json &role_examples,
                                               const json &hints, const json &lex, const json &ops,
                                               const json &contrasts, const json &actions,
                                               const json &widths, const json &calibration);
json relational_store_publish(const StoreGuard &store, const json &rows, const json &role_examples,
                              const json &hints, const json &lex, const json &ops,
                              const json &contrasts, const json &actions, const json &widths,
                              const json &calibration);

/* Meaning, Correspondence, Equivalence, Constructors, Code Domain,
 * Finite Relations, Narratives & Sequences (implemented in count_meaning.cpp) */
std::string meaning_stem(std::string_view raw);
std::vector<WordTok> meaning_tokenize(std::string_view text);
std::vector<std::vector<WordTok>> meaning_spans(const std::vector<WordTok> &seq);
std::vector<std::string> meaning_tokens_only(std::string_view text);
std::vector<std::string> meaning_normalize(const std::vector<std::string> &seq,
                                           const std::map<std::string, std::set<std::string>> &names);
std::vector<std::string> meaning_grammatical(const std::vector<std::string> &seq);
bool seq_contained(const std::vector<std::string> &source, const std::vector<std::string> &pat);
json meaning_build(const json &rows, const json &hints, const json &lexicon);
std::pair<std::optional<Dimensions>, json> meaning_inspect(
    const json &model, const std::string &text,
    const std::optional<std::pair<Dimensions, json>> &roles = std::nullopt);
std::optional<std::pair<Dimensions, json>> meaning_numeric(const json &model,
                                                           const std::string &text);
std::optional<std::pair<Dimensions, json>> meaning_enumeration(const json &model,
                                                               const std::string &text);
std::map<std::string, std::set<std::string>> meaning_identities(const json &model,
                                                                const std::vector<WordTok> &seq,
                                                                const json &bound);
void meaning_evidence(const json &model, const std::vector<WordTok> &seg,
                      const std::map<std::string, std::set<std::string>> &names,
                      std::vector<std::string> &norm_out,
                      std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>> &facts_out);

json meaning_words_acquire(const fs::path &folder, const TeacherClient &tc);
json meaning_words_countercheck(const fs::path &folder, const json &rows, const json &lexicon,
                                const TeacherClient &tc);
json meaning_examples_train(const fs::path &dir, const TeacherClient &tc);
std::pair<json, json> meaning_curriculum_qualification(const fs::path &folder, int c, int s,
                                                       const std::string &topic,
                                                       const TeacherClient &tc);
json meaning_curriculum_acquire(const fs::path &folder, const TeacherClient &tc);

/* Correspondence & Equivalence (count_meaning.cpp) */
json correspondence_contract(std::string_view q, const NumberSpan &slot);
std::optional<json> correspondence_lookup(const StoreGuard &store, std::string_view prompt);
bool correspondence_handle(const StoreGuard &store, const std::string &prompt, json &run);
std::pair<std::optional<std::string>, std::optional<json>> correspondence_reply(
    const std::string &source, const json &binding, const std::string &text);
bool correspondence_missing(const json &binding, json &run);
json correspondence_teach(const StoreGuard &store, const json &item, const json &row,
                          const TeacherClient &tc);

json equivalence_key(std::string_view prompt);
std::optional<json> equivalence_lookup(const StoreGuard &store, std::string_view prompt);
bool equivalence_handle(const StoreGuard &store, const std::string &prompt,
                        const std::optional<json> &selected, json &run);
std::pair<std::optional<std::string>, std::optional<json>> equivalence_reply(
    const std::string &source, const json &binding, const std::string &text);
json equivalence_teach(const StoreGuard &store, const json &item, const TeacherClient &tc);

/* Code Domain / CredentialReader (count_meaning.cpp) */
std::optional<PopulationHit> code_domain_set_population(std::string_view prompt,
                                                        const json &knowledge);
std::optional<std::pair<Dimensions, json>> code_domain_read(const json &model,
                                                            const std::string &prompt);
std::optional<std::pair<Dimensions, json>> code_domain_lookup(const StoreGuard &store,
                                                              const std::string &prompt);
json code_domain_acquire(const StoreGuard &store, const TeacherClient &tc);
json code_domain_additional_types(const StoreGuard &store, const TeacherClient &tc);
json code_domain_scope_memberships(const StoreGuard &store, const TeacherClient &tc);
json code_domain_resolve_width_probe(const StoreGuard &store, const TeacherClient &tc);
json code_domain_refresh(const StoreGuard &store, const json &rows, const json &calibration,
                         const TeacherClient &tc);

/* Constructors (count_meaning.cpp) */
json constructors_acquire(const StoreGuard &store, const TeacherClient &tc);
json constructors_load(const StoreGuard &store, const TeacherClient &tc);
json constructors_verified_types(const StoreGuard &store, const TeacherClient &tc);
json constructors_mathematical_types(const StoreGuard &store, const TeacherClient &tc);

/* Finite relations & teacher (count_meaning.cpp) */
json finite_relations_build(const json &rows, const json &change, const json &relations,
                            const json &selection);
std::optional<std::pair<Dimensions, json>> finite_relations_match(const json &model,
                                                                  const std::string &prompt);
std::optional<std::pair<Dimensions, json>> finite_relations_lookup(const StoreGuard &store,
                                                                   const std::string &prompt);
json finite_relations_admit(const StoreGuard &store, const json &model, const json &rows,
                            const json &negative);
json finite_teacher_grade_interventions(const json &spec, const fs::path &folder,
                                        const TeacherClient &tc);
json finite_teacher_teach(const StoreGuard &store, const json &rows, const json &calibration,
                          const TeacherClient &tc);

/* Sequence & teacher (count_meaning.cpp) */
std::optional<std::pair<Dimensions, json>> sequence_read(const json &model,
                                                         const std::string &prompt);
std::optional<std::pair<Dimensions, json>> sequence_lookup(const StoreGuard &store,
                                                           const std::string &prompt);
json sequence_teacher_teach(const StoreGuard &store, const json &rows, const json &calibration,
                            const TeacherClient &tc);

/* Narratives & teacher (count_meaning.cpp) */
json narratives_compile_model(const json &stories);
json narratives_atom_patterns(const json &rows, const json &atoms);
std::optional<std::pair<Dimensions, json>> narratives_read(const json &model,
                                                           const std::string &prompt);
std::vector<std::pair<std::string, std::pair<std::string, std::string>>> narratives_variants(
    const json &model, const std::string &prompt);
std::optional<std::pair<Dimensions, json>> narratives_lookup(
    const StoreGuard &store, const std::string &prompt,
    const std::optional<json> &scope_model = std::nullopt);
json narratives_admit(const StoreGuard &store, const json &stories, const json &controls,
                      const json &rows, const json &atoms);
std::optional<std::string> narrative_reverse_permission(const std::string &question);
json narrative_teacher_teach(const StoreGuard &store, const json &rows, const json &calibration,
                             const TeacherClient &tc);

/* Operands & Slot Interventions (implemented in count_operands.cpp) */
json operand_context_build(const json &rows);
std::optional<std::pair<Dimensions, json>> operand_context_predict(const json &model,
                                                                   const std::string &prompt);
json operand_relations_train(const json &rows);
std::optional<std::pair<Dimensions, json>> operand_relations_rank(const json &model,
                                                                  const std::string &q);
json operand_relations_learn_anchors(const json &rows);
std::optional<std::pair<Dimensions, json>> operand_relations_anchored(const json &anchors,
                                                                      const std::string &prompt);
json operand_lessons_acquire(const fs::path &folder, const TeacherClient &tc);
std::pair<json, json> slot_interventions_acquire(const StoreGuard &store, const json &rows,
                                                 const TeacherClient &tc);
json slot_interventions_confirm_identity(const StoreGuard &store, const json &rows,
                                         const TeacherClient &tc);

/* Clarification & Lesson helpers (implemented in count_clarification.cpp) */
std::optional<json> clarification_lookup(const StoreGuard &store, std::string_view prompt);
std::pair<std::optional<std::string>, std::optional<json>> clarification_resolve_reply(
    const std::optional<std::pair<std::string, json>> &pending, const std::string &reply);
bool clarification_numerical_handoff(const StoreGuard &store, const std::string &prompt,
                                     const std::optional<json> &selected, json &run);
bool clarification_handle(const StoreGuard &store, const std::string &prompt,
                          const std::optional<json> &selected, json &run);
std::optional<json> clarification_qualify(const StoreGuard &store, const json &item,
                                          const std::string &guess, const TeacherClient &tc);

/* Shared helper to check if a raw C string looks like a JSON object */
inline bool looks_like_json_object(const char *s) {
    if (!s) return false;
    while (*s && is_ascii_space(*s)) ++s;
    return *s == '{';
}

} // namespace anpm::counting
