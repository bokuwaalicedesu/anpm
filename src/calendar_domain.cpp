#include "domains_core_internal.hpp"

#include <openssl/sha.h>
#include <zlib.h>

#include <chrono>
#include <cstdio>
#include <ctime>
#include <dlfcn.h>
#include <fcntl.h>
#include <mutex>
#include <queue>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

namespace anpm::domains {

/* ============================================================================
 * Thread-local error state & allocation helpers
 * ============================================================================ */

namespace {
thread_local std::string g_last_error;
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

/* ============================================================================
 * Crypto, Checksum, Base64, Canonical JSON, Time & Path Helpers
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

uint32_t crc32_bytes(const void *data, size_t len) {
    uLong crc = ::crc32(0L, Z_NULL, 0);
    if (len > 0) {
        crc = ::crc32(crc, static_cast<const Bytef *>(data), static_cast<uInt>(len));
    }
    return static_cast<uint32_t>(crc);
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

bool from_hex_digest(std::string_view hex, Digest &out) {
    if (hex.size() != 64) return false;
    Bytes tmp;
    if (!from_hex(hex, tmp) || tmp.size() != 32) return false;
    std::memcpy(out.data(), tmp.data(), 32);
    return true;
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
        int v0 = kTable[static_cast<unsigned char>(b64[i])];
        int v1 = kTable[static_cast<unsigned char>(b64[i + 1])];
        bool pad2 = (b64[i + 2] == '=');
        bool pad3 = (b64[i + 3] == '=');
        if (v0 < 0 || v1 < 0) throw std::invalid_argument("Invalid base64 character");
        if (pad2 && !pad3) throw std::invalid_argument("Invalid base64 padding");
        if ((pad2 || pad3) && i + 4 != b64.size())
            throw std::invalid_argument("Non-trailing base64 padding");
        int v2 = pad2 ? 0 : kTable[static_cast<unsigned char>(b64[i + 2])];
        int v3 = pad3 ? 0 : kTable[static_cast<unsigned char>(b64[i + 3])];
        if (v2 < 0 || v3 < 0) throw std::invalid_argument("Invalid base64 character");
        uint32_t triple = (static_cast<uint32_t>(v0) << 18) | (static_cast<uint32_t>(v1) << 12) |
                          (static_cast<uint32_t>(v2) << 6) | static_cast<uint32_t>(v3);
        out.push_back(static_cast<uint8_t>((triple >> 16) & 0xFF));
        if (!pad2) out.push_back(static_cast<uint8_t>((triple >> 8) & 0xFF));
        if (!pad3) out.push_back(static_cast<uint8_t>(triple & 0xFF));
    }
    return out;
}

std::string canonical_json_ascii(const json &j) {
    return j.dump(-1, ' ', true, json::error_handler_t::strict);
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

namespace {
void anchor_symbol() {}
} // namespace

std::filesystem::path find_repo_file(std::string_view rel_path) {
    namespace fs = std::filesystem;
    std::vector<fs::path> roots;
    if (const char *env_root = std::getenv("ANPM_REPO_ROOT"); env_root && *env_root) {
        roots.emplace_back(env_root);
    }
    std::error_code ec;
    fs::path cwd = fs::current_path(ec);
    if (!ec) {
        fs::path cur = cwd;
        for (int i = 0; i < 6; ++i) {
            roots.push_back(cur);
            if (!cur.has_parent_path() || cur.parent_path() == cur) break;
            cur = cur.parent_path();
        }
    }
    Dl_info info{};
    if (::dladdr(reinterpret_cast<const void *>(&anchor_symbol), &info) && info.dli_fname) {
        fs::path cur = fs::path(info.dli_fname).parent_path();
        for (int i = 0; i < 6; ++i) {
            roots.push_back(cur);
            if (!cur.has_parent_path() || cur.parent_path() == cur) break;
            cur = cur.parent_path();
        }
    }
    fs::path src_root = fs::path(__FILE__).parent_path().parent_path();
    roots.push_back(src_root);

    for (const auto &root : roots) {
        fs::path candidate = root / rel_path;
        if (fs::is_regular_file(candidate, ec)) return candidate;
    }
    return {};
}

Bytes read_file_bytes(const std::filesystem::path &p) {
    std::ifstream in(p, std::ios::binary | std::ios::ate);
    if (!in) throw std::runtime_error("Cannot open file: " + p.string());
    std::streamsize sz = in.tellg();
    if (sz < 0) throw std::runtime_error("Cannot stat file: " + p.string());
    Bytes buf(static_cast<size_t>(sz));
    in.seekg(0, std::ios::beg);
    if (sz > 0 && !in.read(reinterpret_cast<char *>(buf.data()), sz)) {
        throw std::runtime_error("Failed reading file: " + p.string());
    }
    return buf;
}

/* ============================================================================
 * Store RAII Helpers
 * ============================================================================ */

StoreHandle::StoreHandle(const char *store_path) {
    if (!store_path || !*store_path) throw std::invalid_argument("Empty store_path");
    handle = anpm_store_open(store_path, 64ULL * 1024ULL * 1024ULL, "always", 16, nullptr, nullptr);
    if (!handle) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_open failed");
    }
}

StoreHandle::~StoreHandle() {
    if (handle) anpm_store_close(handle);
}

std::string store_contract_id(const json &contract) {
    char hex[65] = {};
    std::string raw = canonical_json_ascii(contract);
    if (anpm_contract_id(raw.c_str(), hex) < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_contract_id failed");
    }
    return std::string(hex);
}

std::optional<json> store_lookup_execution(anpm_store *store, const json &contract) {
    StoreStr out;
    std::string raw = canonical_json_ascii(contract);
    int rc = anpm_store_lookup_execution(store, raw.c_str(), out.out());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_lookup_execution failed");
    }
    if (rc == 0) return std::nullopt;
    return json::parse(out.sv());
}

std::optional<json> store_lookup_execution(const char *store_path, const json &contract) {
    StoreHandle sh(store_path);
    return store_lookup_execution(sh.handle, contract);
}

json store_admit(const char *store_path, const json &contract, const json &program,
                 const json &evidence, const json *graph_or_null) {
    StoreHandle sh(store_path);
    StoreStr out;
    std::string c_s = canonical_json_ascii(contract);
    std::string p_s = canonical_json_ascii(program);
    std::string e_s = canonical_json_ascii(evidence);
    std::string g_s = graph_or_null ? canonical_json_ascii(*graph_or_null) : std::string();
    int rc = anpm_store_admit(sh.handle, c_s.c_str(), p_s.c_str(), e_s.c_str(),
                              graph_or_null ? g_s.c_str() : nullptr, out.out());
    if (rc < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_admit failed");
    }
    return json::parse(out.sv());
}

json store_records(const char *store_path, bool include_evidence) {
    StoreHandle sh(store_path);
    StoreStr out;
    if (anpm_store_records(sh.handle, include_evidence ? 1 : 0, out.out()) < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_store_records failed");
    }
    return json::parse(out.sv());
}

/* ============================================================================
 * 1A. Task Router (port of scripts/moc_task_router.py)
 * ============================================================================ */

namespace {

constexpr size_t MAX_REQUEST_CHARS = 4096;
constexpr std::array<const char *, 6> kTaskFacets = {
    "explain", "compute", "current_lookup", "create_artifact", "inspect_image", "calendar"
};

const std::unordered_set<std::string> &task_function_words() {
    static const std::unordered_set<std::string> kWords = {
        "a", "an", "the", "this", "these", "that", "those", "some", "any", "both", "your", "our",
        "my", "their", "its", "it", "them", "me", "us", "of", "for", "in", "with", "from", "at",
        "on", "to", "as", "by", "into", "per", "is", "are", "was", "were", "be", "been", "will",
        "would", "has", "have", "had", "can", "could", "do", "does", "did", "s", "please"
    };
    return kWords;
}

inline bool is_cp_space(uint32_t cp) {
    return cp == ' ' || cp == '\t' || cp == '\n' || cp == '\r' || cp == '\f' || cp == '\v' ||
           cp == 0x00A0 || cp == 0x2000 || cp == 0x2001 || cp == 0x2002 || cp == 0x2003 ||
           cp == 0x2009 || cp == 0x202F || cp == 0x3000;
}

inline bool is_cp_digit(uint32_t cp) { return cp >= '0' && cp <= '9'; }

inline uint32_t cp_ascii_lower(uint32_t cp) {
    return (cp >= 'A' && cp <= 'Z') ? (cp + ('a' - 'A')) : cp;
}

inline bool is_word_cp_unicode(uint32_t cp) {
    // Python \w matches ASCII [a-zA-Z0-9_] plus Unicode letters/digits
    if (is_word_cp(cp)) return true;
    return cp >= 0xC0 && cp != 0x2018 && cp != 0x2019 && cp != 0x201C && cp != 0x201D &&
           cp != 0x2013 && cp != 0x2014 && cp != 0x00D7 && cp != 0x00F7 && cp != 0x2212 &&
           cp != 0x00B0 && cp != 0x20AC;
}

bool match_ci_word_at(const std::vector<uint32_t> &s, size_t pos, std::string_view word) {
    if (pos + word.size() > s.size()) return false;
    if (pos > 0 && is_word_cp_unicode(s[pos - 1])) return false;
    for (size_t i = 0; i < word.size(); ++i) {
        if (cp_ascii_lower(s[pos + i]) != static_cast<uint32_t>(word[i])) return false;
    }
    size_t end = pos + word.size();
    if (end < s.size() && is_word_cp_unicode(s[end])) return false;
    return true;
}

struct ActionSpan {
    size_t start; // codepoint index
    size_t end;   // codepoint index
    std::string masked_text;
    std::string orig_text;
};

std::string utf8_slice_cps(const std::vector<Utf8Cp> &cps, std::string_view src, size_t start,
                           size_t end) {
    if (start >= end || start >= cps.size()) return {};
    size_t b0 = cps[start].byte_start;
    size_t b1 = cps[end - 1].byte_end;
    return std::string(src.substr(b0, b1 - b0));
}

std::string cps_to_ascii_lower_str(const std::vector<uint32_t> &v, size_t start, size_t end) {
    std::string out;
    out.reserve(end - start);
    for (size_t i = start; i < end; ++i) {
        uint32_t cp = v[i];
        if (cp < 128) {
            out.push_back(ascii_tolower_char(static_cast<char>(cp)));
        } else {
            out.push_back(' ');
        }
    }
    return out;
}

std::vector<std::string> extract_ascii_words_or_nums(std::string_view lower_text) {
    std::vector<std::string> out;
    size_t i = 0;
    while (i < lower_text.size()) {
        char c = lower_text[i];
        if (c >= 'a' && c <= 'z') {
            size_t s = i;
            while (i < lower_text.size() && lower_text[i] >= 'a' && lower_text[i] <= 'z') ++i;
            out.emplace_back(lower_text.substr(s, i - s));
        } else if (is_ascii_digit(c)) {
            size_t s = i;
            while (i < lower_text.size() && is_ascii_digit(lower_text[i])) ++i;
            if (i + 1 < lower_text.size() && lower_text[i] == '.' &&
                is_ascii_digit(lower_text[i + 1])) {
                ++i;
                while (i < lower_text.size() && is_ascii_digit(lower_text[i])) ++i;
            }
            out.emplace_back(lower_text.substr(s, i - s));
        } else {
            ++i;
        }
    }
    return out;
}

std::vector<ActionSpan> task_action_spans(std::string_view prompt, bool &truncated_out) {
    auto cps = decode_utf8(prompt);
    truncated_out = cps.size() > MAX_REQUEST_CHARS;
    size_t n = std::min(cps.size(), MAX_REQUEST_CHARS);
    std::vector<uint32_t> masked(n);
    for (size_t i = 0; i < n; ++i) masked[i] = cps[i].cp;

    // Mask QUOTED: "[^"\n]*"|“[^”\n]*”|(?<!\w)'[^'\n]+'(?!\w)|(?<!\w)‘[^’\n]+’
    for (size_t i = 0; i < n;) {
        uint32_t c = masked[i];
        if (c == '"' || c == 0x201C) {
            uint32_t close = (c == '"') ? '"' : 0x201D;
            size_t j = i + 1;
            while (j < n && masked[j] != close && masked[j] != '\n') ++j;
            if (j < n && masked[j] == close) {
                for (size_t k = i; k <= j; ++k) masked[k] = ' ';
                i = j + 1;
                continue;
            }
        } else if (c == '\'' && (i == 0 || !is_word_cp_unicode(masked[i - 1]))) {
            size_t j = i + 1;
            while (j < n && masked[j] != '\'' && masked[j] != '\n') ++j;
            if (j < n && j > i + 1 && masked[j] == '\'' &&
                (j + 1 == n || !is_word_cp_unicode(masked[j + 1]))) {
                for (size_t k = i; k <= j; ++k) masked[k] = ' ';
                i = j + 1;
                continue;
            }
        } else if (c == 0x2018 && (i == 0 || !is_word_cp_unicode(masked[i - 1]))) {
            size_t j = i + 1;
            while (j < n && masked[j] != 0x2019 && masked[j] != '\n') ++j;
            if (j < n && j > i + 1 && masked[j] == 0x2019) {
                for (size_t k = i; k <= j; ++k) masked[k] = ' ';
                i = j + 1;
                continue;
            }
        }
        ++i;
    }

    // Find BOUNDARY matches: (?:[;!?\n]+|(?<!\d)[.,]|[.,](?!\d)|\b(?:and|then|also)\b)
    std::vector<std::pair<size_t, size_t>> bounds;
    for (size_t i = 0; i < n;) {
        uint32_t c = masked[i];
        if (c == ';' || c == '!' || c == '?' || c == '\n') {
            size_t s = i;
            while (i < n && (masked[i] == ';' || masked[i] == '!' || masked[i] == '?' ||
                             masked[i] == '\n')) {
                ++i;
            }
            bounds.emplace_back(s, i);
        } else if (c == '.' || c == ',') {
            bool left_digit = (i > 0 && is_cp_digit(masked[i - 1]));
            bool right_digit = (i + 1 < n && is_cp_digit(masked[i + 1]));
            if (!left_digit || !right_digit) {
                bounds.emplace_back(i, i + 1);
            }
            ++i;
        } else if (match_ci_word_at(masked, i, "and")) {
            bounds.emplace_back(i, i + 3);
            i += 3;
        } else if (match_ci_word_at(masked, i, "then")) {
            bounds.emplace_back(i, i + 4);
            i += 4;
        } else if (match_ci_word_at(masked, i, "also")) {
            bounds.emplace_back(i, i + 4);
            i += 4;
        } else {
            ++i;
        }
    }
    bounds.emplace_back(n, n);

    std::vector<ActionSpan> out;
    size_t left = 0;
    for (auto [end, following] : bounds) {
        size_t s = left;
        while (s < end && is_cp_space(masked[s])) ++s;
        size_t e = end;
        while (e > s && is_cp_space(masked[e - 1])) --e;
        if (e > s) {
            std::string lower_masked = cps_to_ascii_lower_str(masked, s, e);
            if (!extract_ascii_words_or_nums(lower_masked).empty()) {
                out.push_back({s, e, std::move(lower_masked), utf8_slice_cps(cps, prompt, s, e)});
            }
        }
        left = following;
    }
    return out;
}

std::set<std::string> task_span_features(std::string_view lower_clause) {
    auto raw_terms = extract_ascii_words_or_nums(lower_clause);
    const auto &fn_words = task_function_words();
    std::vector<std::string> words;
    words.reserve(raw_terms.size());
    for (auto &w : raw_terms) {
        if (!w.empty() && is_ascii_digit(w[0])) {
            words.emplace_back("#");
        } else if (!fn_words.count(w)) {
            if (w.size() > 4 && w.back() == 's' && !(w.ends_with("ss") || w.ends_with("us") || w.ends_with("is"))) {
                w.pop_back();
            }
            words.push_back(std::move(w));
        }
    }
    std::set<std::string> result;
    if (words.empty()) return result;
    for (const auto &w : words) result.insert(w);
    for (size_t i = 0; i + 1 < words.size(); ++i) result.insert(words[i] + " " + words[i + 1]);
    result.insert("^" + words[0]);
    if (words.size() > 1) result.insert("^" + words[0] + " " + words[1]);
    return result;
}

double round6(double v) { return std::round(v * 1e6) / 1e6; }

class SpanRouterModel {
public:
    std::string digest;
    std::unordered_map<std::string, size_t> ids;
    double threshold = 0.55;
    std::array<double, 6> scale{};
    std::array<double, 6> bias{};
    std::vector<int8_t> weights;

    explicit SpanRouterModel(const Bytes &raw_data) {
        digest = sha256_hex(raw_data.data(), raw_data.size());
        json model = json::parse(raw_data.begin(), raw_data.end());
        if (model.value("schema", "") != "moc-task-spans-v2")
            throw std::runtime_error("Incompatible task span bank");
        auto facets = model.at("facets").get<std::vector<std::string>>();
        if (facets.size() != 6) throw std::runtime_error("Incompatible task span bank");
        for (size_t i = 0; i < 6; ++i) {
            if (facets[i] != kTaskFacets[i]) throw std::runtime_error("Incompatible task span bank");
        }
        auto vocab = model.at("vocab").get<std::vector<std::string>>();
        ids.reserve(vocab.size() * 2);
        for (size_t i = 0; i < vocab.size(); ++i) ids.emplace(vocab[i], i);
        threshold = model.at("threshold").get<double>();
        for (size_t i = 0; i < 6; ++i) {
            scale[i] = model.at("scales").at(i).get<double>();
            bias[i] = model.at("bias").at(i).get<double>();
        }
        Bytes raw_w = base64_decode_strict(model.at("weights").get<std::string>());
        if (raw_w.size() != vocab.size() * 6)
            throw std::runtime_error("Invalid task span weight layout");
        weights.resize(raw_w.size());
        for (size_t i = 0; i < raw_w.size(); ++i) {
            weights[i] = static_cast<int8_t>(raw_w[i]);
        }
    }

    json describe(std::string_view prompt) const {
        std::array<double, 6> best = {0.0, 0.0, 0.0, 0.0, 0.0, 0.0};
        json evidence = json::object();
        json spans_json = json::array();
        bool truncated = false;
        const size_t vocab_size = ids.size();

        for (const auto &sp : task_action_spans(prompt, truncated)) {
            auto feats = task_span_features(sp.masked_text);
            std::vector<std::pair<size_t, std::string>> active;
            for (const auto &f : feats) {
                auto it = ids.find(f);
                if (it != ids.end()) active.emplace_back(it->second, f);
            }
            // feats is already sorted ascending (std::set)
            json values = json::object();
            json passed = json::array();
            for (size_t head = 0; head < 6; ++head) {
                const char *label = kTaskFacets[head];
                size_t offset = head * vocab_size;
                int64_t sum_w = 0;
                for (const auto &[id, _] : active) sum_w += weights[offset + id];
                double logit = bias[head] + scale[head] * static_cast<double>(sum_w);
                double score = 1.0 / (1.0 + std::exp(-logit));
                values[label] = round6(score);
                if (score >= threshold) {
                    passed.push_back(label);
                    if (score > best[head]) {
                        auto ranked = active;
                        std::stable_sort(ranked.begin(), ranked.end(),
                                         [&](const auto &a, const auto &b) {
                                             return weights[offset + a.first] >
                                                    weights[offset + b.first];
                                         });
                        json ev_words = json::array();
                        for (size_t k = 0; k < ranked.size() && k < 3; ++k) {
                            if (weights[offset + ranked[k].first] > 0) {
                                ev_words.push_back(ranked[k].second);
                            }
                        }
                        evidence[label] = std::move(ev_words);
                    }
                }
                if (score > best[head]) best[head] = score;
            }
            spans_json.push_back(json{
                {"start", sp.start},
                {"end", sp.end},
                {"text", sp.orig_text},
                {"facets", std::move(passed)},
                {"scores", std::move(values)},
            });
        }

        json facets_out = json::array();
        json scores_out = json::object();
        for (size_t head = 0; head < 6; ++head) {
            const char *label = kTaskFacets[head];
            if (evidence.contains(label)) facets_out.push_back(label);
            scores_out[label] = round6(best[head]);
        }

        return json{
            {"facets", std::move(facets_out)},
            {"scores", std::move(scores_out)},
            {"threshold", threshold},
            {"abstained", evidence.empty()},
            {"evidence", std::move(evidence)},
            {"spans", std::move(spans_json)},
            {"truncated", truncated},
            {"model_sha256", digest},
            {"source", "offline supervised action clauses v2 \xc2\xb7 int8"},
            {"scope", "Observed task requirements. Serving eligibility is decided independently."},
        };
    }
};

const SpanRouterModel &get_task_router() {
    static std::mutex mu;
    static std::unique_ptr<SpanRouterModel> model;
    std::lock_guard g(mu);
    if (!model) {
        auto path = find_repo_file("benchmarks/moc-task-spans-v2.json");
        if (path.empty()) throw std::runtime_error("Cannot locate benchmarks/moc-task-spans-v2.json");
        model = std::make_unique<SpanRouterModel>(read_file_bytes(path));
    }
    return *model;
}

/* ============================================================================
 * 1B. Calendar Core Engine, Live Router, Admission & Compound Calendar
 *     (ports of moc_core.py, moc_live_router.py, moc_admission.py,
 *      moc_calendar_compound.py)
 * ============================================================================ */

constexpr const char *CALENDAR_POLICY = "calendar-teacher-v1";
constexpr const char *LIVE_CALENDAR_SCHEMA = "anpm.calendar.live.v2";

constexpr std::array<const char *, 7> kWeekdays = {
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"
};

const std::vector<std::pair<std::string, std::string>> &zone_table_desc() {
    // Sorted by key length descending (matching ZONE_RE)
    static const std::vector<std::pair<std::string, std::string>> kZones = {
        {"america/los_angeles", "America/Los_Angeles"},
        {"america/new_york", "America/New_York"},
        {"europe/london", "Europe/London"},
        {"los angeles", "America/Los_Angeles"},
        {"asia/tokyo", "Asia/Tokyo"},
        {"new york", "America/New_York"},
        {"etc/utc", "UTC"},
        {"london", "Europe/London"},
        {"tokyo", "Asia/Tokyo"},
        {"japan", "Asia/Tokyo"},
        {"utc", "UTC"},
    };
    return kZones;
}

inline bool is_zone_boundary_char(char c) { return is_ascii_word(c) || c == '/'; }

struct SpanMatch {
    size_t start;
    size_t end;
    std::string text;
    std::string mapped;
};

std::vector<SpanMatch> find_zone_matches(std::string_view s) {
    std::vector<SpanMatch> out;
    const auto &zones = zone_table_desc();
    size_t i = 0;
    while (i < s.size()) {
        if (i > 0 && is_zone_boundary_char(s[i - 1])) {
            ++i;
            continue;
        }
        bool matched = false;
        for (const auto &[pat, iana] : zones) {
            if (i + pat.size() <= s.size() && iequals_ascii(s.substr(i, pat.size()), pat)) {
                size_t end = i + pat.size();
                if (end == s.size() || !is_zone_boundary_char(s[end])) {
                    out.push_back({i, end, std::string(s.substr(i, pat.size())), iana});
                    i = end;
                    matched = true;
                    break;
                }
            }
        }
        if (!matched) ++i;
    }
    return out;
}

std::string replace_zone_matches(std::string_view s, std::string_view replacement) {
    auto matches = find_zone_matches(s);
    if (matches.empty()) return std::string(s);
    std::string out;
    out.reserve(s.size() + matches.size() * replacement.size());
    size_t pos = 0;
    for (const auto &m : matches) {
        out.append(s.substr(pos, m.start - pos));
        out.append(replacement);
        pos = m.end;
    }
    out.append(s.substr(pos));
    return out;
}

inline bool is_date_boundary_char(char c) { return is_ascii_word(c) || c == '-'; }

std::vector<SpanMatch> find_date_matches(std::string_view s) {
    std::vector<SpanMatch> out;
    for (size_t i = 0; i + 10 <= s.size();) {
        if ((i == 0 || !is_date_boundary_char(s[i - 1])) &&
            is_ascii_digit(s[i]) && is_ascii_digit(s[i + 1]) && is_ascii_digit(s[i + 2]) &&
            is_ascii_digit(s[i + 3]) && s[i + 4] == '-' && is_ascii_digit(s[i + 5]) &&
            is_ascii_digit(s[i + 6]) && s[i + 7] == '-' && is_ascii_digit(s[i + 8]) &&
            is_ascii_digit(s[i + 9]) &&
            (i + 10 == s.size() || !is_date_boundary_char(s[i + 10]))) {
            out.push_back({i, i + 10, std::string(s.substr(i, 10)), {}});
            i += 10;
        } else {
            ++i;
        }
    }
    return out;
}

std::string replace_date_matches(std::string_view s, std::string_view replacement) {
    auto matches = find_date_matches(s);
    if (matches.empty()) return std::string(s);
    std::string out;
    out.reserve(s.size() + matches.size() * replacement.size());
    size_t pos = 0;
    for (const auto &m : matches) {
        out.append(s.substr(pos, m.start - pos));
        out.append(replacement);
        pos = m.end;
    }
    out.append(s.substr(pos));
    return out;
}

std::string calendar_normalize_text(std::string_view text) {
    std::string s = ascii_tolower(normalize_unicode_apostrophe(text));
    s = replace_date_matches(s, " literaldate ");
    s = replace_zone_matches(s, " zone ");
    // Extract [a-z]+(?:-[a-z]+)*|\d+
    std::string out;
    out.reserve(s.size());
    size_t i = 0;
    while (i < s.size()) {
        if (s[i] >= 'a' && s[i] <= 'z') {
            size_t start = i;
            while (i < s.size() && s[i] >= 'a' && s[i] <= 'z') ++i;
            while (i + 1 < s.size() && s[i] == '-' && s[i + 1] >= 'a' && s[i + 1] <= 'z') {
                ++i;
                while (i < s.size() && s[i] >= 'a' && s[i] <= 'z') ++i;
            }
            if (!out.empty()) out.push_back(' ');
            out.append(s.data() + start, i - start);
        } else if (is_ascii_digit(s[i])) {
            size_t start = i;
            while (i < s.size() && is_ascii_digit(s[i])) ++i;
            if (!out.empty()) out.push_back(' ');
            out.append(s.data() + start, i - start);
        } else {
            ++i;
        }
    }
    return out;
}

std::set<std::string> calendar_features(std::string_view normalized) {
    auto words = split_ws(normalized);
    std::set<std::string> out(words.begin(), words.end());
    for (size_t i = 0; i + 1 < words.size(); ++i) {
        out.insert(words[i] + " " + words[i + 1]);
    }
    return out;
}

std::set<std::string> calendar_head_features(std::string_view normalized, std::string_view head) {
    if (head == "domain") {
        auto words = split_ws(normalized);
        std::set<std::string> out;
        for (auto &w : words) {
            if (w != "zone" && w != "literaldate") out.insert(std::move(w));
        }
        return out;
    }
    return calendar_features(normalized);
}

const std::unordered_map<std::string, int> &calendar_offsets() {
    static const std::unordered_map<std::string, int> kOff = {
        {"today", 0}, {"tomorrow", 1}, {"yesterday", -1}, {"explicit", 0}
    };
    return kOff;
}

const std::unordered_map<std::string, std::pair<std::string, std::string>> &calendar_types() {
    static const std::unordered_map<std::string, std::pair<std::string, std::string>> kTypes = {
        {"local_date", {"frame", "date"}},
        {"explicit_date", {"frame", "date"}},
        {"shift_days", {"date", "date"}},
        {"iso", {"date", "text"}},
        {"weekday_iso", {"date", "text"}},
    };
    return kTypes;
}

const std::unordered_set<std::string> &calendar_guard_words() {
    static const std::unordered_set<std::string> kWords = [] {
        std::unordered_set<std::string> s;
        for (const auto &w : split_ws(
                 "a after along an and answer as at before both by calendar can city clock current "
                 "currently date dated day days display do does for formatted from full give i in "
                 "include including in the into is iso it its just kindly local locally me month "
                 "name named need next now of on one only or output please present print provide "
                 "report return s show state tell that the then this to today tomorrow using want "
                 "what which will with would write year yesterday you your zone timezone "
                 "literaldate yyyy-mm-dd following previous weekday week dayname numeric format "
                 "formatted number notation written look like will be world exactly and also say "
                 "list get")) {
            s.insert(w);
        }
        return s;
    }();
    return kWords;
}

bool contains_word_ci(std::string_view text, std::string_view word) {
    if (word.empty() || text.size() < word.size()) return false;
    for (size_t i = 0; i + word.size() <= text.size(); ++i) {
        if ((i == 0 || !is_ascii_word(text[i - 1])) &&
            iequals_ascii(text.substr(i, word.size()), word) &&
            (i + word.size() == text.size() || !is_ascii_word(text[i + word.size()]))) {
            return true;
        }
    }
    return false;
}

bool contains_phrase_word_bounds(std::string_view normalized, std::string_view phrase) {
    if (phrase.empty() || normalized.size() < phrase.size()) return false;
    size_t pos = 0;
    while (pos + phrase.size() <= normalized.size()) {
        size_t f = normalized.find(phrase, pos);
        if (f == std::string_view::npos) return false;
        bool left_ok = (f == 0 || !is_ascii_word(normalized[f - 1]));
        bool right_ok = (f + phrase.size() == normalized.size() ||
                         !is_ascii_word(normalized[f + phrase.size()]));
        if (left_ok && right_ok) return true;
        pos = f + 1;
    }
    return false;
}

bool calendar_fmt_week(std::string_view normalized) {
    static constexpr std::array<std::string_view, 7> kPhrases = {
        "weekday", "day of the week", "day of week", "day name", "dayname",
        "name of the day", "name of day"
    };
    for (auto p : kPhrases) {
        if (contains_phrase_word_bounds(normalized, p)) return true;
    }
    return false;
}

bool calendar_fmt_iso(std::string_view normalized) {
    return contains_phrase_word_bounds(normalized, "iso") ||
           contains_phrase_word_bounds(normalized, "yyyy-mm-dd");
}

bool calendar_blocked(std::string_view prompt) {
    static constexpr std::array<std::string_view, 23> kBlockedWords = {
        "not", "never", "unless", "except", "without", "translate", "translation",
        "quote", "meeting", "appointment", "weather", "holiday", "business", "flight",
        "last", "previously", "instead", "if", "why", "code", "example", "explain", "or"
    };
    for (auto w : kBlockedWords) {
        if (contains_word_ci(prompt, w)) return true;
    }
    // translat\w*
    for (size_t i = 0; i + 8 <= prompt.size(); ++i) {
        if ((i == 0 || !is_ascii_word(prompt[i - 1])) &&
            iequals_ascii(prompt.substr(i, 8), "translat")) {
            return true;
        }
    }
    // \bdoes .*mean\b (on same line)
    for (size_t i = 0; i + 5 <= prompt.size(); ++i) {
        if ((i == 0 || !is_ascii_word(prompt[i - 1])) &&
            iequals_ascii(prompt.substr(i, 4), "does") &&
            (i + 4 < prompt.size() && prompt[i + 4] == ' ')) {
            size_t j = i + 5;
            while (j < prompt.size() && prompt[j] != '\n') {
                if (j + 4 <= prompt.size() && iequals_ascii(prompt.substr(j, 4), "mean") &&
                    (j + 4 == prompt.size() || !is_ascii_word(prompt[j + 4]))) {
                    return true;
                }
                ++j;
            }
        }
    }
    return false;
}

bool has_forbidden_punct(std::string_view prompt) {
    auto cps = decode_utf8(prompt);
    for (size_t i = 0; i < cps.size(); ++i) {
        uint32_t c = cps[i].cp;
        if (c == '"' || c == 0x201C || c == 0x201D || c == ';' || c == ':' || c == '=' ||
            c == '+' || c == '<' || c == '>') {
            return true;
        }
        if ((c == '!' || c == '?') && i + 1 < cps.size()) {
            uint32_t nxt = cps[i + 1].cp;
            if (nxt == '!' || nxt == '?' || nxt == '"' || nxt == 0x201C || nxt == 0x201D) {
                return true;
            }
        }
    }
    return false;
}

std::set<std::string> calendar_anchors(std::string_view normalized) {
    static const std::vector<std::pair<std::string, std::string>> kRefTerms = {
        {"the current local day", "today"},
        {"the current date", "today"},
        {"this day", "today"},
        {"today", "today"},
        {"now", "today"},
        {"the day after today", "tomorrow"},
        {"one day from today", "tomorrow"},
        {"the following day", "tomorrow"},
        {"the next day", "tomorrow"},
        {"tomorrow", "tomorrow"},
        {"the day before today", "yesterday"},
        {"one day before today", "yesterday"},
        {"the previous day", "yesterday"},
        {"yesterday", "yesterday"},
        {"literaldate", "explicit"},
    };
    struct Hit {
        size_t a, b;
        std::string ref;
    };
    std::vector<Hit> hits;
    for (const auto &[term, ref] : kRefTerms) {
        size_t pos = 0;
        while (pos + term.size() <= normalized.size()) {
            size_t f = normalized.find(term, pos);
            if (f == std::string_view::npos) break;
            bool left_ok = (f == 0 || !is_ascii_word(normalized[f - 1]));
            bool right_ok = (f + term.size() == normalized.size() ||
                             !is_ascii_word(normalized[f + term.size()]));
            if (left_ok && right_ok) hits.push_back({f, f + term.size(), ref});
            pos = f + 1;
        }
    }
    std::stable_sort(hits.begin(), hits.end(), [](const Hit &x, const Hit &y) {
        return (x.b - x.a) > (y.b - y.a);
    });
    std::vector<Hit> kept;
    for (const auto &h : hits) {
        bool ok = true;
        for (const auto &k : kept) {
            if (!(h.b <= k.a || h.a >= k.b)) {
                ok = false;
                break;
            }
        }
        if (ok) kept.push_back(h);
    }
    std::set<std::string> out;
    for (const auto &k : kept) out.insert(k.ref);
    return out;
}

bool parse_ymd_strict(std::string_view iso, std::chrono::year_month_day &out) {
    if (iso.size() != 10 || iso[4] != '-' || iso[7] != '-') return false;
    for (size_t idx : {0u, 1u, 2u, 3u, 5u, 6u, 8u, 9u}) {
        if (!is_ascii_digit(iso[idx])) return false;
    }
    int y = std::stoi(std::string(iso.substr(0, 4)));
    unsigned m = static_cast<unsigned>(std::stoi(std::string(iso.substr(5, 2))));
    unsigned d = static_cast<unsigned>(std::stoi(std::string(iso.substr(8, 2))));
    if (y < 1 || y > 9999) return false;
    std::chrono::year_month_day ymd{std::chrono::year{y}, std::chrono::month{m},
                                    std::chrono::day{d}};
    if (!ymd.ok()) return false;
    out = ymd;
    return true;
}

std::string format_ymd(const std::chrono::year_month_day &ymd) {
    char buf[16];
    std::snprintf(buf, sizeof(buf), "%04d-%02u-%02u", static_cast<int>(ymd.year()),
                  static_cast<unsigned>(ymd.month()), static_cast<unsigned>(ymd.day()));
    return std::string(buf);
}

struct ParsedInstant {
    std::chrono::sys_time<std::chrono::microseconds> tp;
    int offset_minutes = 0;
    int frac_digits = 0; // 0 or 6
    std::string isoformat() const {
        auto local_tp = tp + std::chrono::minutes{offset_minutes};
        auto dp = std::chrono::floor<std::chrono::days>(local_tp);
        std::chrono::year_month_day ymd{dp};
        std::chrono::hh_mm_ss hms{local_tp - dp};
        char base[64];
        if (frac_digits > 0 || hms.subseconds().count() != 0) {
            std::snprintf(base, sizeof(base), "%04d-%02u-%02uT%02lld:%02lld:%02lld.%06lld",
                          static_cast<int>(ymd.year()), static_cast<unsigned>(ymd.month()),
                          static_cast<unsigned>(ymd.day()),
                          static_cast<long long>(hms.hours().count()),
                          static_cast<long long>(hms.minutes().count()),
                          static_cast<long long>(hms.seconds().count()),
                          static_cast<long long>(hms.subseconds().count()));
        } else {
            std::snprintf(base, sizeof(base), "%04d-%02u-%02uT%02lld:%02lld:%02lld",
                          static_cast<int>(ymd.year()), static_cast<unsigned>(ymd.month()),
                          static_cast<unsigned>(ymd.day()),
                          static_cast<long long>(hms.hours().count()),
                          static_cast<long long>(hms.minutes().count()),
                          static_cast<long long>(hms.seconds().count()));
        }
        int abs_off = std::abs(offset_minutes);
        char tzbuf[16];
        std::snprintf(tzbuf, sizeof(tzbuf), "%c%02d:%02d", offset_minutes >= 0 ? '+' : '-',
                      abs_off / 60, abs_off % 60);
        return std::string(base) + tzbuf;
    }
};

ParsedInstant parse_iso_instant(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (s.size() < 16) throw std::invalid_argument("Calendar input requires a timezone-aware datetime");
    std::chrono::year_month_day ymd{};
    if (!parse_ymd_strict(std::string_view(s).substr(0, 10), ymd))
        throw std::invalid_argument("Invalid ISO date in instant");
    if (s[10] != 'T' && s[10] != 't' && s[10] != ' ')
        throw std::invalid_argument("Invalid ISO datetime separator");
    size_t i = 11;
    auto read2 = [&](int lo, int hi) -> int {
        if (i + 2 > s.size() || !is_ascii_digit(s[i]) || !is_ascii_digit(s[i + 1]))
            throw std::invalid_argument("Invalid time component");
        int v = (s[i] - '0') * 10 + (s[i + 1] - '0');
        i += 2;
        if (v < lo || v > hi) throw std::invalid_argument("Time component out of range");
        return v;
    };
    int hh = read2(0, 23);
    if (i >= s.size() || s[i] != ':') throw std::invalid_argument("Expected ':'");
    ++i;
    int mm = read2(0, 59);
    int ss = 0;
    if (i < s.size() && s[i] == ':') {
        ++i;
        ss = read2(0, 59);
    }
    int64_t us = 0;
    int frac_digits = 0;
    if (i < s.size() && s[i] == '.') {
        ++i;
        size_t fstart = i;
        while (i < s.size() && is_ascii_digit(s[i])) ++i;
        if (i == fstart) throw std::invalid_argument("Empty fractional seconds");
        std::string frac(s.substr(fstart, i - fstart));
        while (frac.size() < 6) frac.push_back('0');
        if (frac.size() > 6) frac.resize(6);
        us = std::stoll(frac);
        frac_digits = 6;
    }
    if (i >= s.size()) {
        throw std::invalid_argument("Calendar input requires a timezone-aware datetime");
    }
    int offset_minutes = 0;
    if (s[i] == 'Z' || s[i] == 'z') {
        ++i;
        if (i != s.size()) throw std::invalid_argument("Trailing characters after Z");
    } else if (s[i] == '+' || s[i] == '-') {
        int sign = (s[i] == '+') ? 1 : -1;
        ++i;
        int oh = read2(0, 23);
        if (i < s.size() && s[i] == ':') ++i;
        int om = read2(0, 59);
        if (i != s.size()) throw std::invalid_argument("Trailing characters in timezone offset");
        offset_minutes = sign * (oh * 60 + om);
    } else {
        throw std::invalid_argument("Calendar input requires a timezone-aware datetime");
    }
    std::chrono::sys_days sd{ymd};
    auto local_tp = std::chrono::sys_time<std::chrono::microseconds>(sd) +
                    std::chrono::hours{hh} + std::chrono::minutes{mm} +
                    std::chrono::seconds{ss} + std::chrono::microseconds{us};
    auto utc_tp = local_tp - std::chrono::minutes{offset_minutes};
    return ParsedInstant{utc_tp, offset_minutes, frac_digits};
}

ParsedInstant current_utc_instant() {
    auto now = std::chrono::system_clock::now();
    auto tp = std::chrono::time_point_cast<std::chrono::microseconds>(now);
    return ParsedInstant{tp, 0, 6};
}

std::vector<std::string> calendar_compose_cpp(const json &bindings,
                                              const std::vector<std::string> &primitives) {
    std::string ref = bindings.at("reference").get<std::string>();
    int offset_days = bindings.at("offset_days").get<int>();
    std::string fmt = bindings.at("format").get<std::string>();
    std::string source = (ref == "explicit") ? "literal" : "local";
    bool shift = (offset_days != 0);

    struct State {
        std::string kind;
        bool shifted;
        bool operator<(const State &o) const {
            if (kind != o.kind) return kind < o.kind;
            return shifted < o.shifted;
        }
    };
    const auto &types = calendar_types();
    State initial{"frame", false};
    std::queue<std::pair<State, std::vector<std::string>>> q;
    std::set<State> seen;
    q.push({initial, {}});
    seen.insert(initial);

    while (!q.empty()) {
        auto [st, plan] = std::move(q.front());
        q.pop();
        if (st.kind == "text") return plan;
        for (const auto &op : primitives) {
            auto it = types.find(op);
            if (it == types.end()) continue;
            const auto &[required, emitted] = it->second;
            if (required != st.kind) continue;
            if ((op == "explicit_date" || op == "local_date") &&
                ((op == "explicit_date") != (source == "literal")))
                continue;
            if (op == "shift_days" && (st.shifted || !shift)) continue;
            if (emitted == "text" && (shift != st.shifted || op != fmt)) continue;
            State after{emitted, st.shifted || op == "shift_days"};
            if (!seen.count(after)) {
                seen.insert(after);
                auto next_plan = plan;
                next_plan.push_back(op);
                q.push({after, std::move(next_plan)});
            }
        }
    }
    return {};
}

struct CalVal {
    enum class Kind { Instant, Date, Text } kind = Kind::Instant;
    ParsedInstant instant{};
    std::chrono::year_month_day ymd{};
    std::string text;

    std::string display() const {
        if (kind == Kind::Instant) return instant.isoformat();
        if (kind == Kind::Date) return format_ymd(ymd);
        return text;
    }
};

CalVal calendar_apply_op(const std::string &op, const CalVal &val, const json &bindings) {
    if (op == "local_date") {
        if (val.kind != CalVal::Kind::Instant)
            throw std::invalid_argument("local_date expects instant");
        std::string zone = bindings.at("zone").get<std::string>();
        const std::chrono::time_zone *tz = std::chrono::locate_zone(zone);
        std::chrono::zoned_time zt{tz, val.instant.tp};
        auto ld = std::chrono::floor<std::chrono::days>(zt.get_local_time());
        CalVal out;
        out.kind = CalVal::Kind::Date;
        out.ymd = std::chrono::year_month_day{ld};
        if (!out.ymd.ok()) throw std::overflow_error("Invalid local date");
        return out;
    }
    if (op == "explicit_date") {
        if (!bindings.contains("literal_date") || bindings["literal_date"].is_null())
            throw std::invalid_argument("Missing literal_date");
        CalVal out;
        out.kind = CalVal::Kind::Date;
        if (!parse_ymd_strict(bindings["literal_date"].get<std::string>(), out.ymd))
            throw std::invalid_argument("Invalid literal_date");
        return out;
    }
    if (op == "shift_days") {
        if (val.kind != CalVal::Kind::Date)
            throw std::invalid_argument("shift_days expects date");
        int offset = bindings.at("offset_days").get<int>();
        std::chrono::sys_days sd{val.ymd};
        sd += std::chrono::days{offset};
        std::chrono::year_month_day nxt{sd};
        int y = static_cast<int>(nxt.year());
        if (!nxt.ok() || y < 1 || y > 9999)
            throw std::overflow_error("date value out of range");
        CalVal out;
        out.kind = CalVal::Kind::Date;
        out.ymd = nxt;
        return out;
    }
    if (op == "iso") {
        if (val.kind != CalVal::Kind::Date) throw std::invalid_argument("iso expects date");
        CalVal out;
        out.kind = CalVal::Kind::Text;
        out.text = format_ymd(val.ymd);
        return out;
    }
    if (op == "weekday_iso") {
        if (val.kind != CalVal::Kind::Date)
            throw std::invalid_argument("weekday_iso expects date");
        std::chrono::weekday wd{std::chrono::sys_days{val.ymd}};
        unsigned idx = wd.iso_encoding() - 1;
        CalVal out;
        out.kind = CalVal::Kind::Text;
        out.text = std::string(kWeekdays[idx]) + ", " + format_ymd(val.ymd);
        return out;
    }
    throw std::invalid_argument("Unregistered primitive: " + op);
}

std::string calendar_direct_cpp(const ParsedInstant &instant, const json &bindings) {
    CalVal v;
    v.kind = CalVal::Kind::Instant;
    v.instant = instant;
    std::string ref = bindings.at("reference").get<std::string>();
    v = calendar_apply_op(ref == "explicit" ? "explicit_date" : "local_date", v, bindings);
    if (bindings.at("offset_days").get<int>() != 0) {
        v = calendar_apply_op("shift_days", v, bindings);
    }
    std::string fmt = bindings.at("format").get<std::string>();
    v = calendar_apply_op(fmt == "weekday_iso" ? "weekday_iso" : "iso", v, bindings);
    return v.text;
}

std::string calendar_execute_cpp(const std::vector<std::string> &program, const json &bindings,
                                 const ParsedInstant &instant, json *trace_out) {
    CalVal val;
    val.kind = CalVal::Kind::Instant;
    val.instant = instant;
    const auto &types = calendar_types();
    if (trace_out) *trace_out = json::array();
    for (const auto &op : program) {
        json prior;
        if (trace_out) {
            if (op == "local_date") {
                prior = json{{"instant", instant.isoformat()}, {"zone", bindings.at("zone")}};
            } else if (op == "explicit_date") {
                prior = bindings.at("literal_date");
            } else if (op == "shift_days") {
                prior = json{{"date", val.display()}, {"offset_days", bindings.at("offset_days")}};
            } else {
                prior = val.display();
            }
        }
        val = calendar_apply_op(op, val, bindings);
        if (trace_out) {
            const auto &t = types.at(op);
            trace_out->push_back(json{
                {"op", op},
                {"details",
                 {{"primitive", op},
                  {"source", "supplied calendar primitive"},
                  {"input_type", t.first},
                  {"input_value", prior},
                  {"output_type", t.second},
                  {"output_value", val.display()}}},
            });
        }
    }
    if (val.kind != CalVal::Kind::Text) return val.display();
    return val.text;
}

std::string run_gnu_date(const std::string &spec, const std::string &fmt, const std::string &zone) {
    const char *date_bin = (::access("/bin/date", X_OK) == 0) ? "/bin/date" : "/usr/bin/date";
    int pipefd[2];
    if (::pipe(pipefd) != 0) throw std::runtime_error("pipe() failed for GNU date oracle");

    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_addclose(&actions, pipefd[0]);
    posix_spawn_file_actions_adddup2(&actions, pipefd[1], STDOUT_FILENO);
    posix_spawn_file_actions_addclose(&actions, pipefd[1]);

    std::string arg0 = date_bin;
    std::string arg1 = "--date";
    std::string arg2 = spec;
    std::string arg3 = fmt;
    char *argv[] = {arg0.data(), arg1.data(), arg2.data(), arg3.data(), nullptr};

    std::vector<std::string> env_storage;
    if (environ) {
        for (char **e = environ; *e; ++e) {
            std::string_view sv(*e);
            if (sv.rfind("LC_ALL=", 0) == 0 || sv.rfind("TZ=", 0) == 0) continue;
            env_storage.emplace_back(sv);
        }
    }
    env_storage.push_back("LC_ALL=C");
    env_storage.push_back("TZ=" + zone);
    std::vector<char *> envp;
    envp.reserve(env_storage.size() + 1);
    for (auto &s : env_storage) envp.push_back(s.data());
    envp.push_back(nullptr);

    pid_t pid = -1;
    int rc = ::posix_spawn(&pid, date_bin, &actions, nullptr, argv, envp.data());
    posix_spawn_file_actions_destroy(&actions);
    ::close(pipefd[1]);
    if (rc != 0) {
        ::close(pipefd[0]);
        throw std::runtime_error("posix_spawn failed for GNU date oracle");
    }

    std::string output;
    char buf[256];
    for (;;) {
        ssize_t n = ::read(pipefd[0], buf, sizeof(buf));
        if (n > 0) {
            output.append(buf, static_cast<size_t>(n));
        } else if (n == 0) {
            break;
        } else if (errno != EINTR) {
            break;
        }
    }
    ::close(pipefd[0]);

    int status = 0;
    while (::waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        throw std::runtime_error("GNU date oracle exited with error");
    }
    return trim_ws(output);
}

std::string calendar_oracle_gnu(const ParsedInstant &instant, const json &bindings) {
    std::string ref = bindings.at("reference").get<std::string>();
    std::string spec;
    if (ref == "explicit") {
        spec = bindings.at("literal_date").get<std::string>();
    } else {
        std::string day = run_gnu_date(instant.isoformat(), "+%F", bindings.at("zone").get<std::string>());
        int off = bindings.at("offset_days").get<int>();
        char offbuf[32];
        std::snprintf(offbuf, sizeof(offbuf), "%+d day", off);
        spec = day + " " + offbuf;
    }
    std::string fmt = (bindings.at("format").get<std::string>() == "weekday_iso") ? "+%A, %F" : "+%F";
    return run_gnu_date(spec, fmt, "UTC");
}

struct BindingResult {
    bool ok = false;
    json bindings;
    std::string error;
};

BindingResult calendar_binding_error(std::string_view prompt, std::string_view normalized,
                                     const std::map<std::string, std::string> &winners,
                                     const std::string &default_zone) {
    if (winners.at("domain") != "calendar") {
        return {false, {}, "Router selected a non-calendar request"};
    }
    if (normalized.empty() || calendar_blocked(prompt) || has_forbidden_punct(prompt)) {
        return {false, {}, "Unsupported instruction, quotation or condition"};
    }
    for (const auto &cp : decode_utf8(prompt)) {
        if (cp.cp > 127 && cp.cp != 0x2019 && cp.cp != 0x2013 && cp.cp != 0x2014) {
            return {false, {}, "English single-turn calendar wording required"};
        }
    }
    const auto &guard = calendar_guard_words();
    std::set<std::string> unknown;
    for (const auto &w : split_ws(normalized)) {
        if (!guard.count(w) && w != "iso" && w != "yyyy-mm-dd") unknown.insert(w);
    }
    if (!unknown.empty()) {
        std::string msg = "Unsupported words or unresolved bindings: ";
        size_t cnt = 0;
        for (const auto &w : unknown) {
            if (cnt >= 6) break;
            if (cnt++) msg += ", ";
            msg += w;
        }
        return {false, {}, msg};
    }
    std::string stripped = replace_all(replace_all(normalized, "day of the week", ""), "day of week", "");
    static constexpr std::array<std::string_view, 11> kUnits = {
        "year", "years", "month", "months", "hour", "hours",
        "minute", "minutes", "week", "weeks", "days"
    };
    for (auto u : kUnits) {
        if (contains_phrase_word_bounds(stripped, u)) {
            return {false, {}, "Unsupported calendar unit or interval"};
        }
    }
    // Count \bzone\b in normalized
    size_t zone_count = 0;
    for (const auto &w : split_ws(normalized)) {
        if (w == "zone") ++zone_count;
    }
    if (zone_count > 1) {
        return {false, {}, "Multiple zones in one calendar request"};
    }
    std::string ref = winners.at("reference");
    auto anchors = calendar_anchors(normalized);
    if (anchors.size() != 1 || *anchors.begin() != ref) {
        return {false, {}, "Reference words and predicted reference do not agree uniquely"};
    }
    // \b(?:in|for)\s+(?:the\s+)?(?:city|time\s*zone)\s*$
    {
        auto words = split_ws(normalized);
        auto check_trailing_missing_tz = [&]() -> bool {
            if (words.size() < 2) return false;
            size_t n = words.size();
            // ends with "city" or "timezone" or "time zone"
            size_t before_noun = 0;
            if (words[n - 1] == "city" || words[n - 1] == "timezone") {
                before_noun = n - 1;
            } else if (n >= 3 && words[n - 2] == "time" && words[n - 1] == "zone") {
                before_noun = n - 2;
            } else {
                return false;
            }
            if (before_noun == 0) return false;
            if (words[before_noun - 1] == "the") {
                if (before_noun < 2) return false;
                before_noun -= 1;
            }
            return words[before_noun - 1] == "in" || words[before_noun - 1] == "for";
        };
        if (check_trailing_missing_tz()) {
            return {false, {}, "Missing timezone binding"};
        }
    }
    auto dates = find_date_matches(prompt);
    if (dates.size() != (ref == "explicit" ? 1u : 0u)) {
        return {false, {}, "Conflicting or missing literal date"};
    }
    if (!dates.empty()) {
        std::chrono::year_month_day ymd{};
        if (!parse_ymd_strict(dates[0].text, ymd)) {
            return {false, {}, "Invalid calendar date"};
        }
    }
    bool has_week = calendar_fmt_week(normalized);
    if (!calendar_fmt_iso(normalized)) {
        return {false, {}, "This experiment requires an explicit ISO date output"};
    }
    std::string fmt = has_week ? "weekday_iso" : "iso";
    if (winners.at("format") != fmt) {
        return {false, {}, "Requested fields and predicted format disagree"};
    }
    auto zones = find_zone_matches(prompt);
    std::string zone = zones.empty() ? default_zone : zones[0].mapped;
    try {
        (void)std::chrono::locate_zone(zone);
    } catch (...) {
        return {false, {}, "Unrecognized timezone"};
    }
    json b = {
        {"reference", ref},
        {"zone", zone},
        {"offset_days", calendar_offsets().at(ref)},
        {"format", fmt},
        {"literal_date", dates.empty() ? json(nullptr) : json(dates[0].text)},
    };
    return {true, std::move(b), {}};
}

class CalendarEngine {
public:
    static constexpr std::array<const char *, 3> kHeads = {"domain", "reference", "format"};
    size_t max_prompt_chars = 512;
    std::map<std::string, std::vector<std::string>> labels = {
        {"domain", {"calendar", "other"}},
        {"reference", {"today", "tomorrow", "yesterday", "explicit"}},
        {"format", {"iso", "weekday_iso"}},
    };
    std::map<std::string, double> min_scores = {{"domain", 0.52}, {"reference", 0.5}, {"format", 0.54}};
    std::map<std::string, double> min_margins = {{"domain", 0.05}, {"reference", 0.08}, {"format", 0.06}};
    // head -> feature -> class weights
    std::map<std::string, std::map<std::string, std::vector<double>>> weights;
    std::map<std::tuple<std::string, bool, std::string>, std::vector<std::string>> whole_programs;
    std::vector<std::vector<std::string>> programs;
    std::vector<std::string> primitives;
    std::set<std::pair<std::string, std::string>> junctions;
    json graph;
    json training_rows_json;
    std::string fingerprint;

    static json default_training_rows() {
        const std::vector<std::pair<std::string, std::vector<std::string>>> forms = {
            {"today", {"today", "this day", "the current date", "the current local day"}},
            {"tomorrow", {"tomorrow", "the next day", "the day after today", "one day from today"}},
            {"yesterday", {"yesterday", "the previous day", "the day before today", "one day before today"}},
            {"explicit", {"2019-04-12", "2022-06-25", "2023-03-17", "2018-02-04"}},
        };
        const std::vector<std::pair<std::string, std::vector<std::string>>> fields = {
            {"iso", {"the ISO date", "the date in ISO format", "a YYYY-MM-DD date", "the ISO calendar date"}},
            {"weekday_iso",
             {"the weekday and ISO date", "the day of the week and ISO date",
              "the weekday name and YYYY-MM-DD date", "the day name with the ISO date"}},
        };
        const std::array<const char *, 5> examples = {
            "Give me ", "Show ", "Print ", "I need ", "Please return "
        };
        const std::array<const char *, 4> zones = {" in Tokyo", " in Los Angeles", "", " in UTC"};
        const std::vector<std::string> negatives = {
            "Translate the question what day is today into French",
            "What was the date of my meeting yesterday?",
            "What's the weather in Tokyo tomorrow?",
            "Explain how to format an ISO date",
            "Write code to find a weekday",
            "Schedule my next appointment tomorrow",
            "Which ISO country code belongs to Japan?",
            "Add two and eight",
            "Remind me tomorrow to check on the date",
            "Count weekdays between my appointments",
            "Tell a joke",
            "Is tomorrow a holiday?",
            "What happened on 2019-04-12?",
            "Write an email with the date",
            "Find the weekday of our previous meeting",
            "What time will my flight arrive in Los Angeles?",
        };
        const std::map<std::tuple<std::string, bool, std::string>, std::vector<std::string>> demos = {
            {{"local", false, "iso"}, {"local_date", "iso"}},
            {{"local", true, "iso"}, {"local_date", "shift_days", "iso"}},
            {{"literal", false, "iso"}, {"explicit_date", "iso"}},
            {{"literal", false, "weekday_iso"}, {"explicit_date", "weekday_iso"}},
        };

        json rows = json::array();
        for (const auto &[ref, spans] : forms) {
            for (const auto &[fmt, flist] : fields) {
                if (ref != "explicit" && fmt == "weekday_iso") continue;
                for (size_t i = 0; i < spans.size(); ++i) {
                    for (size_t j = 0; j < flist.size(); ++j) {
                        std::string z = (ref != "explicit") ? zones[(i + j) % 4] : "";
                        std::string text = std::string(examples[(i + j) % 5]) + flist[j] +
                                           " for " + spans[i] + z + ".";
                        rows.push_back(json{
                            {"text", text},
                            {"domain", "calendar"},
                            {"reference", ref},
                            {"format", fmt},
                            {"reference_span", spans[i]},
                            {"format_span", flist[j]},
                        });
                    }
                }
            }
        }
        for (const auto &neg : negatives) {
            rows.push_back(json{
                {"text", neg},
                {"domain", "other"},
                {"reference", nullptr},
                {"format", nullptr},
                {"reference_span", nullptr},
                {"format_span", nullptr},
            });
        }
        for (size_t idx = 0; idx < rows.size(); ++idx) {
            char idbuf[32];
            std::snprintf(idbuf, sizeof(idbuf), "demo-%03zu", idx + 1);
            rows[idx]["id"] = idbuf;
            if (rows[idx]["domain"] == "calendar") {
                std::string ref = rows[idx]["reference"].get<std::string>();
                auto key = std::make_tuple(ref == "explicit" ? std::string("literal") : std::string("local"),
                                           calendar_offsets().at(ref) != 0,
                                           rows[idx]["format"].get<std::string>());
                rows[idx]["observed_program"] = demos.at(key);
            }
        }
        return rows;
    }

    void fit_weights(const json &rows) {
        weights.clear();
        for (const char *head_c : kHeads) {
            std::string head(head_c);
            const auto &classes = labels.at(head);
            std::set<std::pair<std::string, std::string>> training;
            for (const auto &r : rows) {
                if (!r.contains(head) || r[head].is_null()) continue;
                std::string field_name = (head == "domain") ? "text" : (head + "_span");
                std::string norm = calendar_normalize_text(r.at(field_name).get<std::string>());
                training.insert({norm, r.at(head).get<std::string>()});
            }
            std::map<std::string, size_t> counts;
            for (const auto &[_, c] : training) counts[c]++;
            struct Sample {
                std::vector<std::string> feats;
                size_t target;
                double weight;
            };
            std::vector<Sample> samples;
            std::set<std::string> vocab;
            for (const auto &[t, c] : training) {
                auto fset = calendar_head_features(t, head);
                size_t cls_idx = static_cast<size_t>(
                    std::find(classes.begin(), classes.end(), c) - classes.begin());
                double w = 1.0 / (static_cast<double>(classes.size()) * static_cast<double>(counts[c]));
                std::vector<std::string> fv(fset.begin(), fset.end());
                for (const auto &f : fv) vocab.insert(f);
                samples.push_back({std::move(fv), cls_idx, w});
            }
            std::map<std::string, std::vector<double>> table;
            for (const auto &f : vocab) table[f].assign(classes.size(), 0.0);
            for (int epoch = 0; epoch < 90; ++epoch) {
                std::map<std::string, std::vector<double>> grads;
                for (const auto &f : vocab) grads[f].assign(classes.size(), 0.0);
                for (const auto &s : samples) {
                    std::vector<double> logits(classes.size(), 0.0);
                    for (size_t i = 0; i < classes.size(); ++i) {
                        double acc = 0.0;
                        for (const auto &f : s.feats) acc += table[f][i];
                        logits[i] = acc;
                    }
                    double peak = *std::max_element(logits.begin(), logits.end());
                    std::vector<double> nums(classes.size());
                    double denom = 0.0;
                    for (size_t i = 0; i < classes.size(); ++i) {
                        nums[i] = std::exp(logits[i] - peak);
                        denom += nums[i];
                    }
                    std::vector<double> err(classes.size());
                    for (size_t i = 0; i < classes.size(); ++i) {
                        err[i] = s.weight * ((i == s.target ? 1.0 : 0.0) - nums[i] / denom);
                    }
                    for (const auto &f : s.feats) {
                        for (size_t i = 0; i < classes.size(); ++i) grads[f][i] += err[i];
                    }
                }
                for (auto &[f, vals] : table) {
                    const auto &g = grads[f];
                    for (size_t i = 0; i < classes.size(); ++i) {
                        vals[i] += 0.9 * (g[i] - 0.004 * vals[i]);
                    }
                }
            }
            for (auto &[f, vals] : table) {
                for (double &v : vals) v = round6(v);
            }
            weights[head] = std::move(table);
        }
    }

    void init_from_rows(const json &rows, const json *precomputed_weights = nullptr) {
        training_rows_json = rows;
        if (precomputed_weights) {
            weights.clear();
            for (const char *head_c : kHeads) {
                std::string head(head_c);
                const auto &obj = precomputed_weights->at(head);
                auto &table = weights[head];
                for (auto it = obj.begin(); it != obj.end(); ++it) {
                    table[it.key()] = it.value().get<std::vector<double>>();
                }
            }
        } else {
            fit_weights(rows);
        }

        whole_programs.clear();
        std::map<std::string, std::vector<std::string>> prov;
        for (const auto &row : rows) {
            if (row.value("domain", "") != "calendar") continue;
            std::string ref = row.at("reference").get<std::string>();
            std::string fmt = row.at("format").get<std::string>();
            auto key = std::make_tuple(ref == "explicit" ? std::string("literal") : std::string("local"),
                                       calendar_offsets().at(ref) != 0, fmt);
            auto plan = row.at("observed_program").get<std::vector<std::string>>();
            auto it = whole_programs.find(key);
            if (it == whole_programs.end()) {
                whole_programs.emplace(key, plan);
            } else if (it->second != plan) {
                throw std::runtime_error("Conflicting training programs for a single query contract");
            }
            std::string rid = row.at("id").get<std::string>();
            for (const auto &op : plan) prov[op].push_back(rid);
        }
        std::set<std::vector<std::string>> prog_set;
        std::set<std::string> prim_set;
        junctions.clear();
        for (const auto &[_, plan] : whole_programs) {
            prog_set.insert(plan);
            for (const auto &op : plan) prim_set.insert(op);
            for (size_t i = 0; i + 1 < plan.size(); ++i) junctions.insert({plan[i], plan[i + 1]});
        }
        programs.assign(prog_set.begin(), prog_set.end());
        primitives.assign(prim_set.begin(), prim_set.end());

        const auto &types = calendar_types();
        json prims_json = json::object();
        for (const auto &p : primitives) {
            const auto &t = types.at(p);
            prims_json[p] = json{
                {"input_type", t.first},
                {"output_type", t.second},
                {"provenance", "supplied calendar primitive"},
                {"training_count", prov[p].size()},
                {"example_id", prov[p][0]},
            };
        }
        json tj = json::array();
        for (const auto &[a, b] : junctions) tj.push_back(json::array({a, b}));
        graph = json{
            {"primitives", std::move(prims_json)},
            {"training_programs", programs},
            {"training_junctions", std::move(tj)},
        };
        json router_manifest = {
            {"kind", "linear_ngram"},
            {"weights", weights},
            {"min_scores", min_scores},
            {"min_margins", min_margins},
        };
        json artifact = {
            {"schema", "anpm.calendar.v1"},
            {"graph", graph},
            {"router", router_manifest},
            {"training_rows", training_rows_json},
        };
        fingerprint = sha256_hex(canonical_json_ascii(artifact));
    }

    std::pair<std::map<std::string, std::map<std::string, double>>, json>
    predict(std::string_view normalized) const {
        auto feats = calendar_features(normalized);
        std::map<std::string, std::map<std::string, double>> scores;
        size_t additions = 0;
        size_t softmax_exp = 0;
        for (const char *head_c : kHeads) {
            std::string head(head_c);
            const auto &classes = labels.at(head);
            const auto &table = weights.at(head);
            softmax_exp += classes.size();
            auto hfeats = calendar_head_features(normalized, head);
            std::vector<std::string> active;
            for (const auto &f : hfeats) {
                if (table.count(f)) active.push_back(f);
            }
            std::vector<double> logits(classes.size(), 0.0);
            for (size_t i = 0; i < classes.size(); ++i) {
                double acc = 0.0;
                for (const auto &f : active) acc += table.at(f)[i];
                logits[i] = acc;
            }
            double peak = *std::max_element(logits.begin(), logits.end());
            std::vector<double> probs(classes.size());
            double denom = 0.0;
            for (size_t i = 0; i < classes.size(); ++i) {
                probs[i] = std::exp(logits[i] - peak);
                denom += probs[i];
            }
            for (size_t i = 0; i < classes.size(); ++i) {
                scores[head][classes[i]] = probs[i] / denom;
            }
            additions += active.size() * classes.size();
        }
        json work = {
            {"router", "linear_ngram"},
            {"features", feats.size()},
            {"score_additions", additions},
            {"softmax_exp", softmax_exp},
            {"neural_macs", 0},
        };
        return {std::move(scores), std::move(work)};
    }

    std::map<std::string, std::map<std::string, double>> rule_scores(std::string_view normalized) const {
        auto anchors = calendar_anchors(normalized);
        std::string ref_win = (anchors.size() == 1) ? *anchors.begin() : std::string();
        std::map<std::string, std::string> win = {
            {"domain", "calendar"},
            {"reference", ref_win},
            {"format", calendar_fmt_week(normalized) ? "weekday_iso" : "iso"},
        };
        std::map<std::string, std::map<std::string, double>> out;
        for (const char *head_c : kHeads) {
            std::string head(head_c);
            for (const auto &l : labels.at(head)) {
                out[head][l] = (win[head] == l) ? 1.0 : 0.0;
            }
        }
        return out;
    }

    json run(std::string_view prompt, const ParsedInstant &instant,
             const std::string &default_zone, const std::string &variant,
             const json *normalize_overlay = nullptr) const {
        if (variant != "compose" && variant != "whole" && variant != "direct" && variant != "rules") {
            throw std::invalid_argument("Unknown calendar experiment variant");
        }
        auto begin = std::chrono::steady_clock::now();
        auto prev = begin;
        json stages = json::array();
        json result = {
            {"accepted", false},
            {"answer", nullptr},
            {"reason", nullptr},
            {"bindings", json::object()},
            {"program", json::array()},
            {"training_junctions", graph.at("training_junctions")},
            {"new_junctions", json::array()},
            {"stages", json::array()},
            {"router_work", json::object()},
            {"graph", graph},
            {"artifact_sha256", fingerprint},
            {"variant", variant},
        };

        auto add_stage = [&](const std::string &name, const std::string &label,
                             const std::string &status, json details) {
            auto end = std::chrono::steady_clock::now();
            double us = std::chrono::duration<double, std::micro>(end - prev).count();
            if (name == "normalize" && normalize_overlay) {
                for (auto it = normalize_overlay->begin(); it != normalize_overlay->end(); ++it) {
                    details[it.key()] = it.value();
                }
            }
            stages.push_back(json{
                {"name", name},
                {"label", label},
                {"status", status},
                {"details", std::move(details)},
                {"elapsed_us", us},
            });
            prev = std::chrono::steady_clock::now();
        };

        auto finish = [&](const std::optional<std::string> &reason = std::nullopt) -> json {
            if (reason) {
                result["reason"] = *reason;
                add_stage("abstain", "Gate abstained", "abstain", json{{"reason", *reason}});
            } else {
                result["accepted"] = true;
                add_stage("finish", "Answer returned", "ok", json{{"answer", result["answer"]}});
            }
            result["stages"] = std::move(stages);
            result["elapsed_us"] =
                std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - begin)
                    .count();
            return result;
        };

        auto prompt_cps = decode_utf8(prompt);
        if (trim_ws(prompt).empty() || prompt_cps.size() > max_prompt_chars) {
            return finish("Empty or oversized request");
        }
        std::string normalized = calendar_normalize_text(prompt);
        add_stage("normalize", "Normalize request", "ok",
                  json{{"source", std::string(prompt)},
                       {"normalized", normalized},
                       {"clock_in_router_input", false}});

        std::map<std::string, std::map<std::string, double>> scores;
        json work;
        if (variant == "rules") {
            scores = rule_scores(normalized);
            work = json{{"router", "lexical_rules"}, {"neural_macs", 0}};
        } else {
            auto pred = predict(normalized);
            scores = std::move(pred.first);
            work = std::move(pred.second);
        }

        std::map<std::string, std::string> winners;
        std::map<std::string, double> margins;
        for (const char *head_c : kHeads) {
            std::string head(head_c);
            const auto &cls_order = labels.at(head);
            std::vector<std::pair<std::string, double>> ranked;
            for (const auto &l : cls_order) ranked.emplace_back(l, scores[head][l]);
            std::stable_sort(ranked.begin(), ranked.end(),
                             [](const auto &a, const auto &b) { return a.second > b.second; });
            winners[head] = ranked[0].first;
            margins[head] = ranked[0].second - (ranked.size() > 1 ? ranked[1].second : 0.0);
        }
        result["router_work"] = work;
        add_stage("route", "Recognize context and fields", "ok",
                  json{{"winners", winners},
                       {"scores", scores},
                       {"margins", margins},
                       {"work", work},
                       {"score_kind", "classifier output; uncalibrated"}});

        for (const char *head_c : kHeads) {
            std::string head(head_c);
            if (scores[head][winners[head]] < min_scores.at(head) ||
                margins[head] < min_margins.at(head)) {
                return finish("Insufficient " + head + " score or margin");
            }
        }
        auto br = calendar_binding_error(prompt, normalized, winners, default_zone);
        if (!br.ok) return finish(br.error);
        result["bindings"] = br.bindings;
        add_stage("bind", "Validate arguments", "ok", br.bindings);

        if (variant == "direct") {
            result["answer"] = calendar_direct_cpp(instant, br.bindings);
            add_stage("direct", "Prewritten calendar executor", "ok",
                      json{{"source", "fixed baseline"}, {"output_value", result["answer"]}});
            return finish();
        }
        std::vector<std::string> plan;
        if (variant == "whole") {
            std::string ref = br.bindings.at("reference").get<std::string>();
            auto key = std::make_tuple(ref == "explicit" ? std::string("literal") : std::string("local"),
                                       br.bindings.at("offset_days").get<int>() != 0,
                                       br.bindings.at("format").get<std::string>());
            auto it = whole_programs.find(key);
            if (it != whole_programs.end()) plan = it->second;
        } else {
            plan = calendar_compose_cpp(br.bindings, primitives);
        }
        if (plan.empty()) {
            return finish(variant == "whole" ? "No observed complete program"
                                             : "No compatible typed program");
        }
        json novel = json::array();
        for (size_t i = 0; i + 1 < plan.size(); ++i) {
            if (!junctions.count({plan[i], plan[i + 1]})) {
                novel.push_back(json::array({plan[i], plan[i + 1]}));
            }
        }
        result["program"] = plan;
        result["new_junctions"] = novel;
        bool observed_whole =
            std::find(programs.begin(), programs.end(), plan) != programs.end();
        add_stage("plan", "Select compatible fragments", "ok",
                  json{{"program", plan},
                       {"new_junctions", novel},
                       {"training_junctions", result["training_junctions"]},
                       {"observed_whole_program", observed_whole},
                       {"source", variant == "whole" ? "whole training programs"
                                                     : "type and binding search"}});

        CalVal val;
        val.kind = CalVal::Kind::Instant;
        val.instant = instant;
        const auto &types = calendar_types();
        for (const auto &op : plan) {
            json prior;
            if (op == "local_date") {
                prior = json{{"instant", instant.isoformat()}, {"zone", br.bindings.at("zone")}};
            } else if (op == "explicit_date") {
                prior = br.bindings.at("literal_date");
            } else if (op == "shift_days") {
                prior = json{{"date", val.display()}, {"offset_days", br.bindings.at("offset_days")}};
            } else {
                prior = val.display();
            }
            try {
                val = calendar_apply_op(op, val, br.bindings);
            } catch (const std::exception &e) {
                return finish(std::string("Calendar operation rejected its input: ") + e.what());
            }
            std::string title = op;
            bool cap = true;
            for (char &ch : title) {
                if (ch == '_') {
                    ch = ' ';
                    cap = true;
                } else if (cap) {
                    ch = ascii_toupper_char(ch);
                    cap = false;
                }
            }
            const auto &t = types.at(op);
            add_stage(op, title, "ok",
                      json{{"primitive", op},
                           {"input_type", t.first},
                           {"input_value", prior},
                           {"output_type", t.second},
                           {"output_value", val.display()},
                           {"source", "supplied calendar primitive"}});
        }
        result["answer"] = val.text;
        return finish();
    }
};

const CalendarEngine &get_core_calendar_engine() {
    static std::mutex mu;
    static std::unique_ptr<CalendarEngine> engine;
    std::lock_guard g(mu);
    if (!engine) {
        engine = std::make_unique<CalendarEngine>();
        engine->max_prompt_chars = 512;
        engine->init_from_rows(CalendarEngine::default_training_rows());
    }
    return *engine;
}

const CalendarEngine &get_live_calendar_router() {
    static std::mutex mu;
    static std::unique_ptr<CalendarEngine> engine;
    std::lock_guard g(mu);
    if (!engine) {
        auto e = std::make_unique<CalendarEngine>();
        e->max_prompt_chars = MAX_REQUEST_CHARS;
        auto path = find_repo_file("benchmarks/moc-calendar-bank-v2.json");
        if (!path.empty()) {
            Bytes raw = read_file_bytes(path);
            json artifact = json::parse(raw.begin(), raw.end());
            if (artifact.value("schema", "") != LIVE_CALENDAR_SCHEMA ||
                artifact.value("implicit_today_format", "") != "weekday_iso") {
                throw std::runtime_error("Incompatible desktop calendar router");
            }
            const auto &bank = artifact.at("bank");
            if (bank.value("schema", "") != "anpm.calendar.v1" ||
                bank.at("router").value("kind", "") != "linear_ngram") {
                throw std::runtime_error("Unsupported calendar artifact");
            }
            e->init_from_rows(bank.at("training_rows"), &bank.at("router").at("weights"));
            e->fingerprint = sha256_hex(raw.data(), raw.size());
        } else {
            json rows = CalendarEngine::default_training_rows();
            static constexpr std::array<const char *, 6> kTodayEx = {
                "What day is today?", "What day is it today?", "What is today's date?",
                "What is the date today?", "Tell me today's date.", "Which day is today?",
            };
            for (size_t i = 0; i < kTodayEx.size(); ++i) {
                char idbuf[32];
                std::snprintf(idbuf, sizeof(idbuf), "live-today-%02zu", i + 1);
                rows.push_back(json{
                    {"id", idbuf},
                    {"text", kTodayEx[i]},
                    {"domain", "calendar"},
                    {"reference", "today"},
                    {"format", "weekday_iso"},
                    {"reference_span", "today"},
                    {"format_span", "weekday and ISO date"},
                    {"observed_program", json::array({"local_date", "weekday_iso"})},
                });
            }
            e->init_from_rows(rows);
            json outer = {
                {"schema", LIVE_CALENDAR_SCHEMA},
                {"implicit_today_format", "weekday_iso"},
                {"bank",
                 {{"schema", "anpm.calendar.v1"},
                  {"graph", e->graph},
                  {"router",
                   {{"kind", "linear_ngram"},
                    {"weights", e->weights},
                    {"min_scores", e->min_scores},
                    {"min_margins", e->min_margins}}},
                  {"training_rows", e->training_rows_json}}},
            };
            e->fingerprint = sha256_hex(canonical_json_ascii(outer));
        }
        engine = std::move(e);
    }
    return *engine;
}

bool match_day_question_stem(std::string_view stem, std::string_view ref) {
    if (stem == std::string("what day is ") + std::string(ref)) return true;
    if (stem == std::string("what day is it ") + std::string(ref)) return true;
    if (stem == std::string("what day of the week is ") + std::string(ref)) return true;
    if (stem == std::string("what day of the week is it ") + std::string(ref)) return true;
    if (stem == std::string("which day is ") + std::string(ref)) return true;
    if (stem == "what day will it be tomorrow" || stem == "what day of the week will it be tomorrow")
        return ref == "tomorrow";
    if (stem == "what day was it yesterday" || stem == "what day of the week was it yesterday")
        return ref == "yesterday";
    if (stem == std::string("what is ") + std::string(ref) + " s date") return true;
    if (stem == std::string("what s ") + std::string(ref) + " s date") return true;
    if (stem == std::string("what is the date ") + std::string(ref)) return true;
    if (stem == std::string("tell me ") + std::string(ref) + " s date") return true;
    return false;
}

} // namespace

std::optional<std::string> default_calendar_request_cpp(std::string_view prompt) {
    if (decode_utf8(prompt).size() > MAX_REQUEST_CHARS) return std::nullopt;
    std::string text = trim_ws(normalize_unicode_apostrophe(prompt));
    if (text.empty() || !is_ascii_alpha(text[0])) return std::nullopt;
    size_t body_end = text.size();
    if (text.back() == '?' || text.back() == '.') --body_end;
    for (size_t i = 0; i < body_end; ++i) {
        char c = text[i];
        if (is_ascii_alpha(c) || c == ' ' || c == '/' || c == '_' || c == '-') continue;
        if (c == '\'') {
            if (i > 0 && i + 1 < body_end && is_ascii_alpha(text[i - 1]) &&
                is_ascii_alpha(text[i + 1])) {
                continue;
            }
        }
        return std::nullopt;
    }
    std::string normalized = calendar_normalize_text(text);
    std::vector<std::string> refs;
    for (const auto &w : split_ws(normalized)) {
        if (w == "today" || w == "tomorrow" || w == "yesterday") refs.push_back(w);
    }
    if (refs.size() != 1) return std::nullopt;
    bool has_in_zone = false;
    std::string_view stem = normalized;
    if (stem.ends_with(" in zone")) {
        has_in_zone = true;
        stem.remove_suffix(8);
    }
    if (!match_day_question_stem(stem, refs[0])) return std::nullopt;
    auto zones = find_zone_matches(text);
    bool has_zone = !zones.empty();
    if (has_in_zone != has_zone) return std::nullopt;
    std::string suffix = has_zone ? (" in " + zones[0].text) : std::string();
    return "Give me the weekday and ISO date for " + refs[0] + suffix + ".";
}

namespace {

/* Compound calendar parser (port of scripts/moc_calendar_compound.py) */
bool match_explicit_calendar_clause(std::string_view canonical_raw) {
    std::string s = ascii_tolower(canonical_raw);
    if (!s.empty() && (s.back() == '?' || s.back() == '.')) s.pop_back();
    if (s.ends_with(" in <zone>")) s.resize(s.size() - 10);
    std::string_view sv = s;
    if (sv.starts_with("give me ")) {
        sv.remove_prefix(8);
    } else if (sv.starts_with("tell me ")) {
        sv.remove_prefix(8);
    } else {
        return false;
    }
    static constexpr std::array<std::string_view, 3> kRels = {"today", "tomorrow", "yesterday"};
    static constexpr std::array<std::string_view, 2> kFmts = {"weekday and iso date", "iso date"};
    for (auto rel : kRels) {
        for (auto fmt : kFmts) {
            if (sv == std::string(rel) + "'s " + std::string(fmt)) return true;
            if (sv == "the " + std::string(fmt) + " for " + std::string(rel)) return true;
        }
    }
    return false;
}

bool starts_with_compound_opener_ci(std::string_view s, size_t pos) {
    static constexpr std::array<std::string_view, 4> kOpeners = {"what", "which", "give", "tell"};
    for (auto w : kOpeners) {
        if (pos + w.size() + 1 <= s.size() && iequals_ascii(s.substr(pos, w.size()), w) &&
            is_ascii_space(s[pos + w.size()])) {
            return true;
        }
    }
    return false;
}

std::optional<std::vector<std::string>> calendar_compound_independent_questions(std::string_view prompt) {
    // BOUNDARY = (?:\?\s*(?:and\s+)?|\s+and\s+)(?=(?:what|which|give|tell)\s)
    std::vector<std::string> parts;
    size_t seg_start = 0;
    size_t i = 0;
    while (i < prompt.size()) {
        size_t match_end = std::string_view::npos;
        if (prompt[i] == '?') {
            size_t j = i + 1;
            while (j < prompt.size() && is_ascii_space(prompt[j])) ++j;
            if (j + 4 <= prompt.size() && iequals_ascii(prompt.substr(j, 3), "and") &&
                is_ascii_space(prompt[j + 3])) {
                size_t k = j + 3;
                while (k < prompt.size() && is_ascii_space(prompt[k])) ++k;
                if (starts_with_compound_opener_ci(prompt, k)) match_end = k;
            }
            if (match_end == std::string_view::npos && starts_with_compound_opener_ci(prompt, j)) {
                match_end = j;
            }
        } else if (is_ascii_space(prompt[i])) {
            size_t j = i;
            while (j < prompt.size() && is_ascii_space(prompt[j])) ++j;
            if (j + 4 <= prompt.size() && iequals_ascii(prompt.substr(j, 3), "and") &&
                is_ascii_space(prompt[j + 3])) {
                size_t k = j + 3;
                while (k < prompt.size() && is_ascii_space(prompt[k])) ++k;
                if (starts_with_compound_opener_ci(prompt, k)) match_end = k;
            }
        }
        if (match_end != std::string_view::npos) {
            parts.push_back(trim_ws(prompt.substr(seg_start, i - seg_start)));
            seg_start = match_end;
            i = match_end;
        } else {
            ++i;
        }
    }
    parts.push_back(trim_ws(prompt.substr(seg_start)));

    if (parts.size() < 2 || parts.size() > 4) return std::nullopt;
    std::vector<bool> explicit_zones;
    explicit_zones.reserve(parts.size());
    for (const auto &part : parts) {
        if (part.find('<') != std::string::npos || part.find('>') != std::string::npos) {
            return std::nullopt;
        }
        auto zones = find_zone_matches(part);
        if (zones.size() > 1) return std::nullopt;
        std::string canonical = replace_zone_matches(trim_ws(normalize_unicode_apostrophe(part)), "<zone>");
        if (!default_calendar_request_cpp(part).has_value() &&
            !match_explicit_calendar_clause(canonical)) {
            return std::nullopt;
        }
        explicit_zones.push_back(!zones.empty());
    }
    bool any_zone = std::any_of(explicit_zones.begin(), explicit_zones.end(), [](bool b) { return b; });
    if (!explicit_zones[0] && any_zone) return std::nullopt;
    return parts;
}

} // namespace

} // namespace anpm::domains

/* ============================================================================
 * C ABI Exports
 * ============================================================================ */

using namespace anpm::domains;

extern "C" {

const char *anpm_domains_core_last_error(void) { return last_error_cstr(); }

void anpm_domains_core_free(void *ptr) { std::free(ptr); }

int anpm_task_describe(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        json out = get_task_router().describe(prompt);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_contract(const char *fingerprint, const char *bindings_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!fingerprint || !bindings_json || !json_out) throw std::invalid_argument("Null argument");
        json b = json::parse(bindings_json);
        std::string ref = b.at("reference").get<std::string>();
        json c = {
            {"policy", CALENDAR_POLICY},
            {"bank", std::string(fingerprint)},
            {"domain", "calendar"},
            {"reference", ref},
            {"offset_days", b.at("offset_days").get<int>()},
            {"format", b.at("format").get<std::string>()},
            {"arguments", ref == "explicit" ? json::array({"iso_date"})
                                            : json::array({"utc_instant", "iana_zone"})},
        };
        *json_out = dup_string(c.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_compose(const char *bindings_json, const char *primitives_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!bindings_json || !json_out) throw std::invalid_argument("Null argument");
        json b = json::parse(bindings_json);
        std::vector<std::string> prims;
        if (primitives_json && *primitives_json) {
            prims = json::parse(primitives_json).get<std::vector<std::string>>();
        } else {
            prims = {"explicit_date", "iso", "local_date", "shift_days", "weekday_iso"};
        }
        auto plan = calendar_compose_cpp(b, prims);
        if (plan.empty()) return 0;
        *json_out = dup_string(json(plan).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_execute(const char *program_json, const char *bindings_json,
                          const char *reference_iso, char **answer_out, char **trace_json_out) {
    clear_error();
    if (answer_out) *answer_out = nullptr;
    if (trace_json_out) *trace_json_out = nullptr;
    try {
        if (!program_json || !bindings_json || !reference_iso || !answer_out)
            throw std::invalid_argument("Null argument");
        auto program = json::parse(program_json).get<std::vector<std::string>>();
        json bindings = json::parse(bindings_json);
        ParsedInstant instant = parse_iso_instant(reference_iso);
        json trace;
        std::string ans = calendar_execute_cpp(program, bindings, instant,
                                               trace_json_out ? &trace : nullptr);
        *answer_out = dup_string(ans);
        if (trace_json_out) *trace_json_out = dup_string(trace.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_validate(const char *candidate_json, const char *bindings_json,
                           const char *reference_iso, const char *ordinary_json,
                           char **evidence_json_out) {
    clear_error();
    if (evidence_json_out) *evidence_json_out = nullptr;
    try {
        if (!candidate_json || !bindings_json || !reference_iso || !ordinary_json ||
            !evidence_json_out) {
            throw std::invalid_argument("Null argument");
        }
        auto program = json::parse(candidate_json).get<std::vector<std::string>>();
        json bindings = json::parse(bindings_json);
        ParsedInstant instant = parse_iso_instant(reference_iso);
        json teacher = json::parse(ordinary_json);

        if (teacher.value("route", "") != "inkling" || teacher.value("prompt_rows", 0) <= 0) {
            throw RejectionError(
                "Expected a native Inkling inference with evaluated prompt positions.");
        }
        std::string teacher_answer = teacher.at("answer").get<std::string>();
        std::string expected = calendar_oracle_gnu(instant, bindings);
        if (trim_ws(teacher_answer) != expected) {
            throw RejectionError(
                "The completed Inkling answer differs from the calendar oracle or the requested format.");
        }
        std::string cand_ans = calendar_execute_cpp(program, bindings, instant, nullptr);
        if (cand_ans != expected) {
            throw RejectionError(
                "The candidate procedure differs from the oracle for this request.");
        }
        static constexpr std::array<std::tuple<const char *, const char *, const char *>, 2> kCfs = {{
            {"2028-02-28T15:30:00+00:00", "Asia/Tokyo", "2028-02-29"},
            {"2026-12-31T15:30:00+00:00", "America/Los_Angeles", "2027-01-01"},
        }};
        json checks = json::array();
        for (const auto &[stamp, zone, literal] : kCfs) {
            ParsedInstant clock = parse_iso_instant(stamp);
            json args = bindings;
            args["zone"] = zone;
            if (args.at("reference").get<std::string>() == "explicit") {
                args["literal_date"] = literal;
            }
            if (calendar_execute_cpp(program, args, clock, nullptr) !=
                calendar_oracle_gnu(clock, args)) {
                throw RejectionError(
                    "The candidate procedure failed a changed date or timezone.");
            }
            checks.push_back(json{
                {"instant", stamp},
                {"zone", zone},
                {"literal_date", args.contains("literal_date") ? args["literal_date"] : json(nullptr)},
            });
        }
        json evidence = {
            {"teacher_request_id", teacher.at("id")},
            {"teacher_finish", "eos"},
            {"validated_at_utc", iso_utc_now()},
            {"teacher_answer_sha256", sha256_hex(teacher_answer)},
            {"oracle", "GNU date, C locale"},
            {"request_check", "passed"},
            {"changed_inputs", std::move(checks)},
        };
        *evidence_json_out = dup_string(evidence.dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_live_router_bind(const char *prompt, const char *reference_iso, const char *default_zone,
                          char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        ParsedInstant instant =
            (reference_iso && *reference_iso) ? parse_iso_instant(reference_iso) : current_utc_instant();
        std::string zone = (default_zone && *default_zone) ? std::string(default_zone) : "Asia/Tokyo";
        const auto &router = get_live_calendar_router();
        auto resolved = default_calendar_request_cpp(prompt);
        json out;
        if (resolved) {
            json overlay = {
                {"source", std::string(prompt)},
                {"effective_prompt", *resolved},
                {"format_source", "desktop default for a plain relative-day question"},
            };
            out = router.run(*resolved, instant, zone, "compose", &overlay);
        } else {
            out = router.run(prompt, instant, zone, "compose", nullptr);
        }
        bool accepted = out.value("accepted", false);
        *json_out = dup_string(out.dump());
        return accepted ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_core_run(const char *prompt, const char *reference_iso, const char *default_zone,
                           const char *variant, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !reference_iso || !json_out) throw std::invalid_argument("Null argument");
        ParsedInstant instant = parse_iso_instant(reference_iso);
        std::string zone = (default_zone && *default_zone) ? std::string(default_zone) : "Asia/Tokyo";
        std::string var = (variant && *variant) ? std::string(variant) : "compose";
        json out = get_core_calendar_engine().run(prompt, instant, zone, var, nullptr);
        bool accepted = out.value("accepted", false);
        *json_out = dup_string(out.dump());
        return accepted ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_live_router_default_request(const char *prompt, char **prompt_out) {
    clear_error();
    if (prompt_out) *prompt_out = nullptr;
    try {
        if (!prompt || !prompt_out) throw std::invalid_argument("Null argument");
        auto r = default_calendar_request_cpp(prompt);
        if (!r) return 0;
        *prompt_out = dup_string(*r);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_live_router_fingerprint(char **fingerprint_out) {
    clear_error();
    if (fingerprint_out) *fingerprint_out = nullptr;
    try {
        if (!fingerprint_out) throw std::invalid_argument("Null argument");
        *fingerprint_out = dup_string(get_live_calendar_router().fingerprint);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_compound_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto qs = calendar_compound_independent_questions(prompt);
        if (!qs) return 0;
        json clauses = json::array();
        std::optional<std::string> last_zone;
        std::optional<int> zone_source;
        for (size_t i = 0; i < qs->size(); ++i) {
            int qnum = static_cast<int>(i + 1);
            auto zones = find_zone_matches((*qs)[i]);
            if (!zones.empty()) {
                last_zone = zones[0].mapped;
                zone_source = qnum;
            }
            clauses.push_back(json{
                {"question_number", qnum},
                {"prompt", (*qs)[i]},
                {"explicit_zone", zones.empty() ? json(nullptr) : json(zones[0].mapped)},
                {"propagated_zone", last_zone ? json(*last_zone) : json(nullptr)},
                {"zone_source_clause", zone_source ? json(*zone_source) : json(nullptr)},
            });
        }
        json out = {{"questions", *qs}, {"clauses", std::move(clauses)}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_calendar_compound_format(const char *spec_json, const char *clause_answers_json,
                                  char **answer_out) {
    clear_error();
    if (answer_out) *answer_out = nullptr;
    try {
        if (!spec_json || !clause_answers_json || !answer_out)
            throw std::invalid_argument("Null argument");
        json spec = json::parse(spec_json);
        json answers = json::parse(clause_answers_json);
        size_t expected_count = 0;
        if (spec.is_array()) {
            expected_count = spec.size();
        } else if (spec.is_object() && spec.contains("questions") && spec["questions"].is_array()) {
            expected_count = spec["questions"].size();
        } else {
            throw std::invalid_argument("Invalid calendar compound spec_json");
        }
        if (!answers.is_array() || answers.size() != expected_count || expected_count == 0) {
            throw std::invalid_argument("Clause answer count does not match spec");
        }
        std::string formatted;
        for (size_t i = 0; i < answers.size(); ++i) {
            int qnum = static_cast<int>(i + 1);
            std::string ans;
            if (answers[i].is_string()) {
                ans = answers[i].get<std::string>();
            } else if (answers[i].is_object()) {
                if (answers[i].contains("question_number") && answers[i]["question_number"].is_number_integer()) {
                    qnum = answers[i]["question_number"].get<int>();
                }
                if (!answers[i].contains("answer") || answers[i]["answer"].is_null()) {
                    return 0;
                }
                ans = answers[i]["answer"].get<std::string>();
            } else {
                return 0;
            }
            if (ans.empty()) return 0;
            if (!formatted.empty()) formatted.push_back('\n');
            formatted += std::to_string(qnum) + ". " + ans;
        }
        *answer_out = dup_string(formatted);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
