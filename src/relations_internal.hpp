#pragma once

#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/race.h"
#include "anpm/race_report_teacher.h"
#include "anpm/race_store.h"
#include "anpm/ram_guard.h"
#include "anpm/relations.h"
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
#include <bit>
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
#include <mutex>
#include <numeric>
#include <optional>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace anpm::rel {

using json = nlohmann::json;
using ojson = nlohmann::ordered_json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
namespace fs = std::filesystem;

/* ============================================================================
 * Error & Heap Allocation Helpers (defined in src/role_projection.cpp)
 * ============================================================================ */

void clear_error();
void set_error(const std::string &msg);
const char *last_error_cstr();
char *dup_string(std::string_view s);

struct ValueError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct TransportError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

/* ============================================================================
 * Shared Closed-Class Word Lists (moc_role_projection.py)
 * ============================================================================ */

const std::unordered_set<std::string> &role_block_words();
const std::unordered_set<std::string> &role_pronoun_words();
const std::unordered_set<std::string> &role_prefix_words();

/* ============================================================================
 * String & ASCII Helpers
 * ============================================================================ */

inline bool is_ascii_alpha(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return (u >= 'a' && u <= 'z') || (u >= 'A' && u <= 'Z');
}

inline bool is_ascii_lower(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return u >= 'a' && u <= 'z';
}

inline bool is_ascii_upper(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return u >= 'A' && u <= 'Z';
}

inline bool is_ascii_digit(char c) {
    unsigned char u = static_cast<unsigned char>(c);
    return u >= '0' && u <= '9';
}

inline bool is_ascii_alnum(char c) { return is_ascii_alpha(c) || is_ascii_digit(c); }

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

inline bool is_all_ascii_lower(std::string_view s) {
    bool has_cased = false;
    for (char c : s) {
        if (is_ascii_upper(c)) return false;
        if (is_ascii_lower(c)) has_cased = true;
    }
    return has_cased;
}

inline std::string capitalize_ascii(std::string_view s) {
    if (s.empty()) return {};
    std::string out = ascii_tolower(s);
    out[0] = ascii_toupper_char(out[0]);
    return out;
}

inline std::string capitalize_first_only(std::string_view s) {
    if (s.empty()) return {};
    std::string out(s);
    out[0] = ascii_toupper_char(out[0]);
    return out;
}

inline bool starts_with(std::string_view s, std::string_view pfx) {
    return s.size() >= pfx.size() && s.substr(0, pfx.size()) == pfx;
}

inline bool ends_with(std::string_view s, std::string_view sfx) {
    return s.size() >= sfx.size() && s.substr(s.size() - sfx.size()) == sfx;
}

inline std::string_view strip_prefix(std::string_view s, std::string_view pfx) {
    return starts_with(s, pfx) ? s.substr(pfx.size()) : s;
}

inline std::string_view strip_suffix(std::string_view s, std::string_view sfx) {
    return ends_with(s, sfx) ? s.substr(0, s.size() - sfx.size()) : s;
}

inline std::string trim_ws(std::string_view s) {
    size_t a = 0, b = s.size();
    while (a < b && is_ascii_space(s[a])) ++a;
    while (b > a && is_ascii_space(s[b - 1])) --b;
    return std::string(s.substr(a, b - a));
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

inline std::string join_words(const std::vector<std::string> &words, std::string_view sep = " ") {
    std::string out;
    for (size_t i = 0; i < words.size(); ++i) {
        if (i) out.append(sep);
        out.append(words[i]);
    }
    return out;
}

inline std::string normalized_ws_lower(std::string_view s) {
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
            out.push_back(ascii_tolower_char(c));
            in_ws = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

inline std::string replace_all(std::string s, std::string_view from, std::string_view to) {
    if (from.empty()) return s;
    size_t pos = 0;
    while ((pos = s.find(from, pos)) != std::string::npos) {
        s.replace(pos, from.size(), to);
        pos += to.size();
    }
    return s;
}

inline bool has_whole_word_ci(std::string_view haystack, std::string_view needle) {
    if (needle.empty() || haystack.size() < needle.size()) return false;
    std::string h = ascii_tolower(haystack);
    std::string n = ascii_tolower(needle);
    size_t pos = 0;
    while ((pos = h.find(n, pos)) != std::string::npos) {
        bool left_ok = (pos == 0) || !(is_ascii_alnum(h[pos - 1]) || h[pos - 1] == '_');
        size_t end = pos + n.size();
        bool right_ok = (end == h.size()) || !(is_ascii_alnum(h[end]) || h[end] == '_');
        if (left_ok && right_ok) return true;
        ++pos;
    }
    return false;
}

inline bool has_whole_word_cs(std::string_view haystack, std::string_view needle) {
    if (needle.empty() || haystack.size() < needle.size()) return false;
    size_t pos = 0;
    while ((pos = haystack.find(needle, pos)) != std::string::npos) {
        bool left_ok = (pos == 0) || !(is_ascii_alnum(haystack[pos - 1]) || haystack[pos - 1] == '_');
        size_t end = pos + needle.size();
        bool right_ok = (end == haystack.size()) || !(is_ascii_alnum(haystack[end]) || haystack[end] == '_');
        if (left_ok && right_ok) return true;
        ++pos;
    }
    return false;
}

inline size_t count_whole_word_ci(std::string_view haystack, std::string_view needle) {
    if (needle.empty() || haystack.size() < needle.size()) return 0;
    std::string h = ascii_tolower(haystack);
    std::string n = ascii_tolower(needle);
    size_t count = 0;
    size_t pos = 0;
    while ((pos = h.find(n, pos)) != std::string::npos) {
        bool left_ok = (pos == 0) || !(is_ascii_alnum(h[pos - 1]) || h[pos - 1] == '_');
        size_t end = pos + n.size();
        bool right_ok = (end == h.size()) || !(is_ascii_alnum(h[end]) || h[end] == '_');
        if (left_ok && right_ok) {
            ++count;
            pos = end;
        } else {
            ++pos;
        }
    }
    return count;
}

inline bool is_json_strict_int(const json &v) {
    return !v.is_boolean() && v.is_number_integer();
}

/* ============================================================================
 * SHA-256, Canonical JSON, Base85 (RFC 1924 / Python b85), Zlib
 * ============================================================================ */

inline Digest sha256_bytes(std::string_view data) {
    Digest d{};
    if (!SHA256(reinterpret_cast<const unsigned char *>(data.data()), data.size(), d.data()))
        throw std::runtime_error("SHA-256 failure");
    return d;
}

inline std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char digits[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(digits[data[i] >> 4]);
        out.push_back(digits[data[i] & 0x0f]);
    }
    return out;
}

inline std::string sha256_hex(std::string_view data) {
    auto d = sha256_bytes(data);
    return to_hex(d.data(), d.size());
}

inline Bytes hex_to_bytes(std::string_view hex) {
    if (hex.size() % 2 != 0) throw ValueError("Invalid hex string");
    Bytes out;
    out.reserve(hex.size() / 2);
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    for (size_t i = 0; i < hex.size(); i += 2) {
        int hi = nib(hex[i]), lo = nib(hex[i + 1]);
        if (hi < 0 || lo < 0) throw ValueError("Invalid hex digit");
        out.push_back(static_cast<uint8_t>((hi << 4) | lo));
    }
    return out;
}

inline std::string canonical_json(const json &j) {
    return j.dump(-1, ' ', true);
}

inline std::string contract_id_of(const json &j) {
    return sha256_hex(canonical_json(j));
}

/* Python-compatible `json.dumps(val, ensure_ascii=False)` with ", " and ": " separators */
inline void py_json_append(std::string &out, const json &j, bool ensure_ascii = false) {
    if (j.is_object()) {
        out.push_back('{');
        bool first = true;
        for (auto it = j.begin(); it != j.end(); ++it) {
            if (!first) out.append(", ");
            first = false;
            out.append(json(it.key()).dump(-1, ' ', ensure_ascii));
            out.append(": ");
            py_json_append(out, it.value(), ensure_ascii);
        }
        out.push_back('}');
    } else if (j.is_array()) {
        out.push_back('[');
        for (size_t i = 0; i < j.size(); ++i) {
            if (i) out.append(", ");
            py_json_append(out, j[i], ensure_ascii);
        }
        out.push_back(']');
    } else {
        out.append(j.dump(-1, ' ', ensure_ascii));
    }
}

inline std::string py_json_dumps(const json &j, bool ensure_ascii = false) {
    std::string out;
    py_json_append(out, j, ensure_ascii);
    return out;
}

inline constexpr std::string_view B85_ALPHABET =
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~";

inline std::string b85_encode(const uint8_t *data, size_t len) {
    std::string out;
    out.reserve(((len + 3) / 4) * 5);
    for (size_t offset = 0; offset < len; offset += 4) {
        size_t n = std::min<size_t>(4, len - offset);
        uint32_t word = 0;
        for (size_t i = 0; i < 4; ++i) {
            word = (word << 8) | (i < n ? static_cast<uint32_t>(data[offset + i]) : 0u);
        }
        char grp[5];
        for (int i = 4; i >= 0; --i) {
            grp[i] = B85_ALPHABET[word % 85u];
            word /= 85u;
        }
        out.append(grp, n + 1);
    }
    return out;
}

inline Bytes b85_decode(std::string_view encoded) {
    if (encoded.size() % 5 == 1) throw ValueError("Invalid base85 length");
    static const std::array<int8_t, 256> lut = [] {
        std::array<int8_t, 256> t{};
        t.fill(-1);
        for (size_t i = 0; i < B85_ALPHABET.size(); ++i) {
            t[static_cast<unsigned char>(B85_ALPHABET[i])] = static_cast<int8_t>(i);
        }
        return t;
    }();
    Bytes out;
    out.reserve((encoded.size() / 5) * 4 + 4);
    for (size_t at = 0; at < encoded.size(); at += 5) {
        size_t n = std::min<size_t>(5, encoded.size() - at);
        uint64_t word = 0;
        for (size_t i = 0; i < 5; ++i) {
            int8_t d = (i < n) ? lut[static_cast<unsigned char>(encoded[at + i])] : 84;
            if (d < 0) throw ValueError("Invalid base85 character");
            word = word * 85u + static_cast<uint64_t>(d);
        }
        if (word > 0xffffffffULL) throw ValueError("Base85 overflow");
        for (size_t i = 0; i < n - 1; ++i) {
            out.push_back(static_cast<uint8_t>((word >> (24u - 8u * i)) & 0xffu));
        }
    }
    return out;
}

inline Bytes zlib_compress_level(std::string_view data, int level = 9) {
    uLongf bound = ::compressBound(static_cast<uLong>(data.size()));
    Bytes out(bound);
    int rc = ::compress2(out.data(), &bound, reinterpret_cast<const Bytef *>(data.data()),
                         static_cast<uLong>(data.size()), level);
    if (rc != Z_OK) throw ValueError("Zlib compression failed");
    out.resize(bound);
    return out;
}

inline std::string zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_out) {
    z_stream zs{};
    if (::inflateInit(&zs) != Z_OK) throw ValueError("Zlib init failed");
    struct Guard {
        z_stream *p;
        ~Guard() { ::inflateEnd(p); }
    } guard{&zs};
    zs.next_in = const_cast<Bytef *>(reinterpret_cast<const Bytef *>(data));
    zs.avail_in = static_cast<uInt>(len);
    std::string out(max_out + 1, '\0');
    zs.next_out = reinterpret_cast<Bytef *>(out.data());
    zs.avail_out = static_cast<uInt>(out.size());
    int rc = ::inflate(&zs, Z_FINISH);
    if (rc != Z_STREAM_END || zs.avail_in != 0 || zs.total_out > max_out) {
        throw ValueError("Corrupt or oversized zlib stream");
    }
    out.resize(zs.total_out);
    return out;
}

inline std::string pack_b85_json(const json &v) {
    std::string raw = canonical_json(v);
    Bytes comp = zlib_compress_level(raw, 9);
    return b85_encode(comp.data(), comp.size());
}

inline json unpack_b85_json(std::string_view b85, size_t max_b85, size_t max_uncompressed) {
    if (b85.size() > max_b85) throw ValueError("Oversized base85 payload");
    Bytes comp = b85_decode(b85);
    std::string raw = zlib_decompress_exact(comp.data(), comp.size(), max_uncompressed);
    try {
        return json::parse(raw);
    } catch (const std::exception &e) {
        throw ValueError(std::string("Corrupt JSON payload: ") + e.what());
    }
}

/* ============================================================================
 * CPython-exact MT19937 PRNG for deterministic batch shuffling parity
 * ============================================================================ */

class PyRandom {
public:
    explicit PyRandom(uint64_t seed) {
        std::vector<uint32_t> key;
        if (seed == 0) {
            key.push_back(0);
        } else {
            uint64_t x = seed;
            while (x > 0) {
                key.push_back(static_cast<uint32_t>(x & 0xffffffffULL));
                x >>= 32;
            }
        }
        init_by_array(key);
    }

    uint32_t next_u32() {
        uint32_t y;
        static constexpr uint32_t mag01[2] = {0x0U, 0x9908b0dfU};
        if (mti_ >= N) {
            int kk;
            for (kk = 0; kk < N - M; ++kk) {
                y = (mt_[kk] & UPPER_MASK) | (mt_[kk + 1] & LOWER_MASK);
                mt_[kk] = mt_[kk + M] ^ (y >> 1) ^ mag01[y & 0x1U];
            }
            for (; kk < N - 1; ++kk) {
                y = (mt_[kk] & UPPER_MASK) | (mt_[kk + 1] & LOWER_MASK);
                mt_[kk] = mt_[kk + (M - N)] ^ (y >> 1) ^ mag01[y & 0x1U];
            }
            y = (mt_[N - 1] & UPPER_MASK) | (mt_[0] & LOWER_MASK);
            mt_[N - 1] = mt_[M - 1] ^ (y >> 1) ^ mag01[y & 0x1U];
            mti_ = 0;
        }
        y = mt_[mti_++];
        y ^= (y >> 11);
        y ^= (y << 7) & 0x9d2c5680U;
        y ^= (y << 15) & 0xefc60000U;
        y ^= (y >> 18);
        return y;
    }

    uint32_t getrandbits(unsigned k) {
        if (k == 0) return 0;
        return next_u32() >> (32u - k);
    }

    size_t randbelow(size_t n) {
        if (n <= 1) return 0;
        unsigned k = static_cast<unsigned>(std::bit_width(static_cast<uint64_t>(n)));
        uint32_t r = getrandbits(k);
        while (r >= n) r = getrandbits(k);
        return static_cast<size_t>(r);
    }

    template <typename T>
    void shuffle(std::vector<T> &vec) {
        if (vec.size() < 2) return;
        for (size_t i = vec.size() - 1; i >= 1; --i) {
            size_t j = randbelow(i + 1);
            std::swap(vec[i], vec[j]);
        }
    }

private:
    static constexpr int N = 624;
    static constexpr int M = 397;
    static constexpr uint32_t UPPER_MASK = 0x80000000U;
    static constexpr uint32_t LOWER_MASK = 0x7fffffffU;
    std::array<uint32_t, N> mt_{};
    int mti_ = N + 1;

    void init_genrand(uint32_t s) {
        mt_[0] = s;
        for (mti_ = 1; mti_ < N; ++mti_) {
            mt_[mti_] = 1812433253U * (mt_[mti_ - 1] ^ (mt_[mti_ - 1] >> 30)) +
                        static_cast<uint32_t>(mti_);
        }
    }

    void init_by_array(const std::vector<uint32_t> &key) {
        init_genrand(19650218U);
        size_t i = 1, j = 0;
        size_t k = std::max<size_t>(N, key.size());
        for (; k > 0; --k) {
            mt_[i] = (mt_[i] ^ ((mt_[i - 1] ^ (mt_[i - 1] >> 30)) * 1664525U)) + key[j] +
                     static_cast<uint32_t>(j);
            ++i;
            ++j;
            if (i >= N) {
                mt_[0] = mt_[N - 1];
                i = 1;
            }
            if (j >= key.size()) j = 0;
        }
        for (k = N - 1; k > 0; --k) {
            mt_[i] = (mt_[i] ^ ((mt_[i - 1] ^ (mt_[i - 1] >> 30)) * 1566083941U)) -
                     static_cast<uint32_t>(i);
            ++i;
            if (i >= N) {
                mt_[0] = mt_[N - 1];
                i = 1;
            }
        }
        mt_[0] = 0x80000000U;
    }
};

/* ============================================================================
 * POSIX File Locking & Atomic JSON Persistence
 * ============================================================================ */

inline void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd >= 0) {
        (void)::fsync(fd);
        ::close(fd);
    }
}

class FileLock {
public:
    explicit FileLock(const fs::path &lock_path, bool blocking = true) {
        std::error_code ec;
        if (lock_path.has_parent_path()) fs::create_directories(lock_path.parent_path(), ec);
        fd_ = ::open(lock_path.c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0644);
        if (fd_ < 0) {
            throw std::runtime_error("Cannot open lock file: " + lock_path.string());
        }
        int flags = LOCK_EX | (blocking ? 0 : LOCK_NB);
        while (::flock(fd_, flags) != 0) {
            if (errno == EINTR) continue;
            if (!blocking && errno == EWOULDBLOCK) {
                locked_ = false;
                return;
            }
            int e = errno;
            ::close(fd_);
            fd_ = -1;
            throw std::runtime_error("Cannot lock " + lock_path.string() + ": " + std::strerror(e));
        }
        locked_ = true;
    }
    ~FileLock() {
        if (fd_ >= 0) ::close(fd_);
    }
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
    bool locked() const { return locked_; }

private:
    int fd_ = -1;
    bool locked_ = false;
};

inline void atomic_save_json(const fs::path &path, const json &obj) {
    std::error_code ec;
    if (path.has_parent_path()) fs::create_directories(path.parent_path(), ec);
    std::string payload = obj.dump(2) + "\n";
    std::string tmpl = (path.parent_path() / (".tmp-" + path.filename().string() + "-XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) throw std::runtime_error("Cannot create temp file for " + path.string());
    std::string tmp_path(buf.data());
    size_t off = 0;
    while (off < payload.size()) {
        ssize_t n = ::write(fd, payload.data() + off, payload.size() - off);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            ::close(fd);
            ::unlink(tmp_path.c_str());
            throw std::runtime_error("Write failed for " + path.string());
        }
        off += static_cast<size_t>(n);
    }
    (void)::fsync(fd);
    ::close(fd);
    if (::rename(tmp_path.c_str(), path.c_str()) != 0) {
        int e = errno;
        ::unlink(tmp_path.c_str());
        throw std::runtime_error("Rename failed for " + path.string() + ": " + std::strerror(e));
    }
    if (path.has_parent_path()) fsync_dir(path.parent_path());
}

inline json read_json_file(const fs::path &path) {
    std::ifstream ifs(path, std::ios::binary);
    if (!ifs) throw std::runtime_error("Cannot read " + path.string());
    std::ostringstream ss;
    ss << ifs.rdbuf();
    return json::parse(ss.str());
}

/* ============================================================================
 * Store & Context Links RAII Wrapper (libanpm_store.so)
 * ============================================================================ */

class StoreHandle {
public:
    explicit StoreHandle(const fs::path &dir) : path_(dir) {
        std::error_code ec;
        fs::create_directories(dir, ec);
        ptr_ = anpm_store_open(dir.c_str(), 64ULL << 20, "always", 1, nullptr, nullptr);
        if (!ptr_) {
            const char *err = anpm_store_last_error();
            throw std::runtime_error(err && *err ? err : "Failed to open ANPM store");
        }
    }
    ~StoreHandle() {
        if (ptr_) anpm_store_close(ptr_);
    }
    StoreHandle(const StoreHandle &) = delete;
    StoreHandle &operator=(const StoreHandle &) = delete;

    const fs::path &path() const { return path_; }

    std::optional<json> lookup_execution(const json &contract) const {
        char *out = nullptr;
        std::string c = canonical_json(contract);
        int rc = anpm_store_lookup_execution(ptr_, c.c_str(), &out);
        if (rc < 0) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "Store lookup_execution failed");
        }
        if (rc == 0 || !out) return std::nullopt;
        json parsed = json::parse(out);
        anpm_store_free(out);
        return parsed;
    }

    std::optional<json> lookup(const json &contract) const {
        char *out = nullptr;
        std::string c = canonical_json(contract);
        int rc = anpm_store_lookup(ptr_, c.c_str(), &out);
        if (rc < 0) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "Store lookup failed");
        }
        if (rc == 0 || !out) return std::nullopt;
        json parsed = json::parse(out);
        anpm_store_free(out);
        return parsed;
    }

    std::optional<json> lookup_id(const std::string &hex_digest, bool include_evidence = true) const {
        char *out = nullptr;
        int rc = anpm_store_lookup_id(ptr_, hex_digest.c_str(), include_evidence ? 1 : 0, &out);
        if (rc < 0) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "Store lookup_id failed");
        }
        if (rc == 0 || !out) return std::nullopt;
        json parsed = json::parse(out);
        anpm_store_free(out);
        return parsed;
    }

    std::optional<json> lookup_execution_id(const std::string &hex_digest) const {
        char *out = nullptr;
        int rc = anpm_store_lookup_execution_id(ptr_, hex_digest.c_str(), &out);
        if (rc < 0) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "Store lookup_execution_id failed");
        }
        if (rc == 0 || !out) return std::nullopt;
        json parsed = json::parse(out);
        anpm_store_free(out);
        return parsed;
    }

    json admit(const json &contract, const json &program, const json &evidence,
               const json *graph = nullptr) const {
        char *out = nullptr;
        std::string c = canonical_json(contract);
        std::string p = canonical_json(program);
        std::string e = canonical_json(evidence);
        std::string g;
        const char *g_ptr = nullptr;
        if (graph && !graph->is_null()) {
            g = canonical_json(*graph);
            g_ptr = g.c_str();
        }
        int rc = anpm_store_admit(ptr_, c.c_str(), p.c_str(), e.c_str(), g_ptr, &out);
        if (rc < 0) {
            const char *err = anpm_store_last_error();
            throw ValueError(err && *err ? err : "Store admit failed");
        }
        json parsed = out ? json::parse(out) : json::object();
        if (out) anpm_store_free(out);
        return parsed;
    }

    void flush(const json *contract = nullptr) const {
        std::string c;
        const char *c_ptr = nullptr;
        if (contract) {
            c = canonical_json(*contract);
            c_ptr = c.c_str();
        }
        int flushed = 0;
        int rc = anpm_store_flush(ptr_, c_ptr, &flushed);
        if (rc < 0) {
            const char *err = anpm_store_last_error();
            throw std::runtime_error(err && *err ? err : "Store flush failed");
        }
    }

private:
    fs::path path_;
    anpm_store *ptr_ = nullptr;
};

inline json link_remember(const fs::path &store_dir, const json &parent, const std::string &role,
                          const json &target, const std::string &input_type,
                          const std::string &output_type) {
    char *out = nullptr;
    std::string p = canonical_json(parent);
    std::string t = canonical_json(target);
    int rc = anpm_link_remember(store_dir.c_str(), p.c_str(), role.c_str(), t.c_str(),
                                input_type.c_str(), output_type.c_str(), nullptr, nullptr, nullptr,
                                &out);
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "Failed to persist context link");
    }
    json res = out ? json::parse(out) : json::object();
    if (out) anpm_store_free(out);
    return res;
}

inline bool link_resolve(const fs::path &store_dir, const json &parent, const std::string &role,
                         const json &target, const std::string &input_type,
                         const std::string &output_type) {
    std::string p = canonical_json(parent);
    std::string t = canonical_json(target);
    int rc = anpm_link_resolve(store_dir.c_str(), p.c_str(), role.c_str(), t.c_str(),
                               input_type.c_str(), output_type.c_str());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw ValueError(err && *err ? err : "Failed to resolve context link");
    }
    return rc == 1;
}

inline std::vector<std::string> link_matching_targets(const fs::path &store_dir, const json &parent,
                                                      const std::string &role,
                                                      const std::string &input_type,
                                                      const std::string &output_type) {
    char *out = nullptr;
    std::string p = canonical_json(parent);
    int rc = anpm_link_matching_targets(store_dir.c_str(), p.c_str(), role.c_str(),
                                        input_type.c_str(), output_type.c_str(), &out);
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw ValueError(err && *err ? err : "Failed to list matching link targets");
    }
    std::vector<std::string> res;
    if (out) {
        json arr = json::parse(out);
        anpm_store_free(out);
        if (arr.is_array()) {
            for (const auto &v : arr) {
                if (v.is_string()) res.push_back(v.get<std::string>());
            }
        }
    }
    std::sort(res.begin(), res.end());
    return res;
}

/* ============================================================================
 * JSON Schema Builders & Teacher Bridge
 * ============================================================================ */

inline json string_schema() { return json{{"type", "string"}}; }

inline json enum_schema(const std::vector<std::string> &options) {
    return json{{"type", "string"}, {"enum", options}};
}

inline json obj_schema(const json &props) {
    std::vector<std::string> req;
    req.reserve(props.size());
    for (auto it = props.begin(); it != props.end(); ++it) req.push_back(it.key());
    return json{{"type", "object"},
                {"properties", props},
                {"required", req},
                {"additionalProperties", false}};
}

inline json strings_schema(int count) {
    json props = json::object();
    for (int i = 0; i < count; ++i) props[std::to_string(i)] = string_schema();
    return obj_schema(props);
}

class TeacherBridge {
public:
    TeacherBridge(anpm_relations_teacher_cb cb, void *ctx,
                  std::optional<json> override_identity = std::nullopt)
        : cb_(cb), ctx_(ctx), override_identity_(std::move(override_identity)) {}

    json configuration() const {
        if (override_identity_) return *override_identity_;
        if (cb_) {
            char *out = nullptr;
            char *err = nullptr;
            json req = {{"kind", "config"}};
            int rc = cb_(ctx_, req.dump().c_str(), &out, &err);
            if (err) std::free(err);
            if (rc == 1 && out) {
                json cfg = json::parse(out);
                std::free(out);
                return cfg;
            }
            if (out) std::free(out);
        }
        char *out = nullptr;
        if (anpm_teacher_configuration(&out) == 1 && out) {
            json cfg = json::parse(out);
            anpm_transport_free(out);
            return cfg;
        }
        if (out) anpm_transport_free(out);
        const char *err = anpm_transport_last_error();
        throw TransportError(err && *err ? err : "Failed to read teacher configuration");
    }

    static bool valid_meter(const json &n) {
        int rc = anpm_teacher_valid_meter(n.dump().c_str());
        return rc == 1;
    }

    static void require_headroom() {
        char *out = nullptr;
        int rc = anpm_ram_require_headroom(10, 1, &out);
        std::string msg = out ? std::string(out) : "";
        if (out) anpm_store_free(out);
        if (rc != 1) {
            throw TransportError(msg.empty() ? "Insufficient RAM headroom for teacher call" : msg);
        }
    }

    json request_structured(const fs::path &folder, const std::string &name,
                            const std::string &system, const std::string &user, const json &schema,
                            int max_tokens) const {
        json messages = json::array(
            {{{"role", "system"}, {"content", system}}, {{"role", "user"}, {"content", user}}});
        if (cb_) {
            json req = {{"kind", "structured"},
                        {"folder", folder.string()},
                        {"name", name},
                        {"system", system},
                        {"user", user},
                        {"messages", messages},
                        {"response_schema", schema},
                        {"max_tokens", max_tokens}};
            char *out = nullptr;
            char *err = nullptr;
            int rc = cb_(ctx_, req.dump().c_str(), &out, &err);
            std::string emsg = err ? std::string(err) : "";
            if (err) std::free(err);
            if (rc != 1 || !out) {
                if (out) std::free(out);
                throw TransportError(emsg.empty() ? "Teacher callback failed" : emsg);
            }
            json resp = json::parse(out);
            std::free(out);
            return resp;
        }
        require_headroom();
        json req = {{"messages", messages},
                    {"max_tokens", max_tokens},
                    {"response_schema", schema},
                    {"require_messages", true}};
        char *out = nullptr;
        char *inc = nullptr;
        int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &out, &inc);
        if (rc == 1 && out) {
            json resp = json::parse(out);
            anpm_transport_free(out);
            if (inc) anpm_transport_free(inc);
            return resp;
        }
        if (out) anpm_transport_free(out);
        std::string emsg;
        if (inc) {
            emsg = std::string("Incomplete structured teacher response: ") + inc;
            anpm_transport_free(inc);
        } else {
            const char *te = anpm_transport_last_error();
            emsg = (te && *te) ? te : "Teacher completion failed";
        }
        throw TransportError(emsg);
    }

    /* Port of moc_role_teacher.call(folder, name, system, data, schema) */
    std::pair<std::string, json> role_call(const fs::path &folder, const std::string &name,
                                           const std::string &system, const json &data,
                                           const json &schema) const {
        std::string user = py_json_dumps(data, false);
        fs::path file = folder / (name + ".json");
        json n;
        if (!folder.empty() && fs::is_regular_file(file)) {
            json saved = read_json_file(file);
            if (!saved.is_object() || saved.value("system", "") != system ||
                saved.value("user", "") != user || saved.value("schema", json()) != schema) {
                throw ValueError("Changed actor-relationship exercise.");
            }
            n = saved.at("native");
        } else {
            n = request_structured(folder, name, system, user, schema, 690);
            if (!folder.empty()) {
                atomic_save_json(
                    file, json{{"native", n}, {"system", system}, {"user", user}, {"schema", schema}});
            }
        }
        json conf = configuration();
        if (!n.is_object() || n.value("finish_reason", "") != "eos" ||
            !n.contains("id") || !n["id"].is_string() || n["id"].get<std::string>().empty() ||
            !valid_meter(n) || !n.contains("teacher_identity") || n["teacher_identity"] != conf) {
            throw ValueError("Incomplete or wrong actor-relationship teacher.");
        }
        return {n["id"].get<std::string>(), json::parse(n.at("answer").get<std::string>())};
    }

    /* Port of moc_count_guard_language.call(folder, name, instruction, prompt, schema) */
    std::pair<std::string, json> guard_call(const fs::path &folder, const std::string &name,
                                            const std::string &instruction,
                                            const std::string &prompt, const json &schema) const {
        fs::path file = folder / (name + ".json");
        json receipt;
        if (!folder.empty() && fs::is_regular_file(file)) {
            receipt = read_json_file(file);
            if (!receipt.is_object() || receipt.value("instruction", "") != instruction ||
                receipt.value("prompt", "") != prompt || receipt.value("schema", json()) != schema) {
                throw ValueError(
                    "Guard training receipt belongs to a different prompt or schema.");
            }
        } else {
            json answer = request_structured(folder, name, instruction, prompt, schema, 410);
            if (!answer.is_object() || answer.value("finish_reason", "") != "eos" ||
                !answer.contains("id") || !answer["id"].is_string() ||
                answer["id"].get<std::string>().empty()) {
                throw ValueError(answer.is_object() ? answer.value("finish_reason", "error")
                                                    : std::string("error"));
            }
            receipt = json{{"instruction", instruction},
                           {"prompt", prompt},
                           {"schema", schema},
                           {"native", answer}};
            if (!folder.empty()) atomic_save_json(file, receipt);
        }
        const json &a = receipt.at("native");
        json identity = a.contains("teacher_identity") && a["teacher_identity"].is_object()
                            ? a["teacher_identity"]
                            : json::object();
        json required = configuration();
        if (required.is_object()) {
            for (auto it = required.begin(); it != required.end(); ++it) {
                if (!it.value().is_null()) {
                    if (!identity.contains(it.key()) || identity[it.key()] != it.value()) {
                        throw ValueError("Cached guard statement belongs to a different teacher.");
                    }
                }
            }
        }
        return {a.at("id").get<std::string>(), json::parse(a.at("answer").get<std::string>())};
    }

    std::string nominate(const std::string &prompt, const std::vector<std::string> &choices) const {
        if (cb_) {
            json req = {{"kind", "nominate"}, {"prompt", prompt}, {"choices", choices}};
            char *out = nullptr;
            char *err = nullptr;
            int rc = cb_(ctx_, req.dump().c_str(), &out, &err);
            std::string emsg = err ? std::string(err) : "";
            if (err) std::free(err);
            if (rc != 1 || !out) {
                if (out) std::free(out);
                throw TransportError(emsg.empty() ? "Nomination callback failed" : emsg);
            }
            json resp = json::parse(out);
            std::free(out);
            if (resp.is_string()) return resp.get<std::string>();
            if (resp.is_object() && resp.contains("choice") && resp["choice"].is_string())
                return resp["choice"].get<std::string>();
            if (resp.is_object() && resp.contains("answer") && resp["answer"].is_string())
                return resp["answer"].get<std::string>();
            throw ValueError("Invalid nomination response");
        }
        require_headroom();
        json req = {
            {"messages", json::array({{{"role", "user"}, {"content", prompt}}})},
            {"max_tokens", 64},
            {"choices", choices},
            {"require_messages", true},
        };
        char *out = nullptr;
        char *inc = nullptr;
        int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &out, &inc);
        if (rc == 1 && out) {
            json resp = json::parse(out);
            anpm_transport_free(out);
            if (inc) anpm_transport_free(inc);
            return trim_ws(resp.value("answer", ""));
        }
        if (out) anpm_transport_free(out);
        if (inc) anpm_transport_free(inc);
        const char *te = anpm_transport_last_error();
        throw TransportError(te && *te ? te : "Teacher nomination failed");
    }

    json worked_probe(const std::string &prompt, const std::string &mode = "number") const {
        if (cb_) {
            json req = {{"kind", "worked_probe"}, {"prompt", prompt}, {"mode", mode}};
            char *out = nullptr;
            char *err = nullptr;
            int rc = cb_(ctx_, req.dump().c_str(), &out, &err);
            std::string emsg = err ? std::string(err) : "";
            if (err) std::free(err);
            if (rc != 1 || !out) {
                if (out) std::free(out);
                throw TransportError(emsg.empty() ? "Worked probe callback failed" : emsg);
            }
            json resp = json::parse(out);
            std::free(out);
            return resp;
        }
        require_headroom();
        json req = {
            {"messages",
             json::array(
                 {{{"role", "system"},
                   {"content",
                    "Solve the question. Give a short calculation in ordinary text. "
                    "End with RESULT = <number> using the actual numeric answer."}},
                  {{"role", "user"}, {"content", prompt}}})},
            {"max_tokens", 1024},
            {"require_messages", true},
        };
        char *out = nullptr;
        char *inc = nullptr;
        int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &out, &inc);
        if (rc == 1 && out) {
            json reply = json::parse(out);
            anpm_transport_free(out);
            if (inc) anpm_transport_free(inc);
            json res = {{"prompt", prompt}};
            for (const char *k : {"id", "teacher_adapter", "teacher_identity", "teacher_provider",
                                  "answer", "finish_reason", "prompt_rows", "decode_rows",
                                  "elapsed_ms", "usage"}) {
                if (reply.contains(k)) res[k] = reply[k];
            }
            return res;
        }
        if (out) anpm_transport_free(out);
        if (inc) anpm_transport_free(inc);
        const char *te = anpm_transport_last_error();
        throw TransportError(te && *te ? te : "Worked probe failed");
    }

    json split_probe(const std::string &prompt) const {
        if (cb_) {
            json req = {{"kind", "split_probe"}, {"prompt", prompt}};
            char *out = nullptr;
            char *err = nullptr;
            int rc = cb_(ctx_, req.dump().c_str(), &out, &err);
            std::string emsg = err ? std::string(err) : "";
            if (err) std::free(err);
            if (rc != 1 || !out) {
                if (out) std::free(out);
                throw TransportError(emsg.empty() ? "Split probe callback failed" : emsg);
            }
            json resp = json::parse(out);
            std::free(out);
            return resp;
        }
        require_headroom();
        json props = json::object();
        for (const char *k : {"total_change", "daily_additions", "per_addition"}) {
            props[k] = json{{"type", "integer"}, {"minimum", 0}};
        }
        json schema = {{"type", "object"},
                       {"additionalProperties", false},
                       {"required", json::array({"total_change", "daily_additions", "per_addition"})},
                       {"properties", props}};
        json req = {
            {"messages",
             json::array(
                 {{{"role", "system"},
                   {"content",
                    "Solve the full problem independently. Give the difference between the ending "
                    "and initial totals, how many daily additions occur, and how many units are "
                    "added on each occasion. Use the JSON fields."}},
                  {{"role", "user"}, {"content", prompt}}})},
            {"max_tokens", 768},
            {"response_schema", schema},
            {"require_messages", true},
        };
        char *out = nullptr;
        char *inc = nullptr;
        int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &out, &inc);
        if (rc == 1 && out) {
            json r = json::parse(out);
            anpm_transport_free(out);
            if (inc) anpm_transport_free(inc);
            json res = {{"prompt", prompt}};
            for (const char *k : {"id", "teacher_adapter", "teacher_provider", "teacher_identity",
                                  "finish_reason", "prompt_rows", "decode_rows", "elapsed_ms",
                                  "usage", "structured", "answer"}) {
                if (r.contains(k)) res[k] = r[k];
            }
            if (!res.contains("structured") && r.contains("answer") && r["answer"].is_string()) {
                try {
                    res["structured"] = json::parse(r["answer"].get<std::string>());
                } catch (...) {
                }
            }
            return res;
        }
        if (out) anpm_transport_free(out);
        if (inc) anpm_transport_free(inc);
        const char *te = anpm_transport_last_error();
        throw TransportError(te && *te ? te : "Split probe failed");
    }

private:
    anpm_relations_teacher_cb cb_ = nullptr;
    void *ctx_ = nullptr;
    std::optional<json> override_identity_;
};

/* ============================================================================
 * Exact 128-bit Rational Arithmetic (Fraction parity for scalar_relation)
 * ============================================================================ */

struct Frac {
    __int128 num = 0;
    __int128 den = 1;

    static __int128 abs128(__int128 x) { return x < 0 ? -x : x; }
    static __int128 gcd128(__int128 a, __int128 b) {
        a = abs128(a);
        b = abs128(b);
        while (b != 0) {
            __int128 t = a % b;
            a = b;
            b = t;
        }
        return a == 0 ? 1 : a;
    }

    Frac() = default;
    Frac(__int128 n, __int128 d = 1) {
        if (d == 0) throw ValueError("Division by zero");
        if (d < 0) {
            n = -n;
            d = -d;
        }
        __int128 g = gcd128(n, d);
        num = n / g;
        den = d / g;
    }

    bool operator==(const Frac &o) const { return num == o.num && den == o.den; }
    bool operator!=(const Frac &o) const { return !(*this == o); }
    bool operator<(const Frac &o) const { return num * o.den < o.num * den; }
    Frac operator+(const Frac &o) const { return Frac(num * o.den + o.num * den, den * o.den); }
    Frac operator-(const Frac &o) const { return Frac(num * o.den - o.num * den, den * o.den); }
    Frac operator*(const Frac &o) const { return Frac(num * o.num, den * o.den); }
    Frac operator/(const Frac &o) const { return Frac(num * o.den, den * o.num); }
};

inline std::string i128_to_string(__int128 x) {
    if (x == 0) return "0";
    bool neg = x < 0;
    unsigned __int128 u = neg ? static_cast<unsigned __int128>(-x)
                              : static_cast<unsigned __int128>(x);
    std::string s;
    while (u > 0) {
        s.push_back(static_cast<char>('0' + (u % 10)));
        u /= 10;
    }
    if (neg) s.push_back('-');
    std::reverse(s.begin(), s.end());
    return s;
}

inline Frac parse_frac(std::string_view s) {
    std::string t = trim_ws(s);
    if (t.empty()) throw ValueError("Empty number");
    auto slash = t.find('/');
    if (slash != std::string::npos) {
        Frac a = parse_frac(std::string_view(t).substr(0, slash));
        Frac b = parse_frac(std::string_view(t).substr(slash + 1));
        return a / b;
    }
    bool neg = false;
    size_t i = 0;
    if (t[i] == '-') {
        neg = true;
        ++i;
    } else if (t[i] == '+') {
        ++i;
    }
    if (i >= t.size()) throw ValueError("Invalid number");
    __int128 n = 0;
    __int128 d = 1;
    bool seen_dot = false;
    bool seen_digit = false;
    for (; i < t.size(); ++i) {
        char c = t[i];
        if (c == '.') {
            if (seen_dot) throw ValueError("Invalid decimal");
            seen_dot = true;
        } else if (is_ascii_digit(c)) {
            seen_digit = true;
            n = n * 10 + (c - '0');
            if (seen_dot) d *= 10;
        } else {
            throw ValueError("Invalid number character");
        }
    }
    if (!seen_digit) throw ValueError("Missing digits");
    if (neg) n = -n;
    return Frac(n, d);
}

/* Exact port of moc_temperature.display(Fraction) */
inline std::string display_frac(const Frac &value) {
    __int128 d = value.den;
    int places = 0;
    for (__int128 base : {__int128(2), __int128(5)}) {
        int count = 0;
        while (d % base == 0) {
            d /= base;
            ++count;
        }
        places = std::max(places, count);
    }
    if (d != 1) {
        return i128_to_string(value.num) + "/" + i128_to_string(value.den);
    }
    std::string sign = value.num < 0 ? "-" : "";
    __int128 scale = 1;
    for (int i = 0; i < places; ++i) scale *= 10;
    __int128 scaled = (Frac::abs128(value.num) * scale) / value.den;
    std::string digits = i128_to_string(scaled);
    if (static_cast<int>(digits.size()) < places + 1) {
        digits.insert(digits.begin(), static_cast<size_t>(places + 1 - digits.size()), '0');
    }
    if (places > 0) {
        return sign + digits.substr(0, digits.size() - static_cast<size_t>(places)) + "." +
               digits.substr(digits.size() - static_cast<size_t>(places));
    }
    return sign + digits;
}

} // namespace anpm::rel
