#include "engine_internal.hpp"

#include <sys/stat.h>

#include <algorithm>
#include <cfenv>
#include <cmath>
#include <cstring>
#include <mutex>
#include <regex>

namespace anpm::eng {

/* ============================================================================
 * RFC 7693 BLAKE2s (arbitrary digest_size 1..32, bit-exact with Python hashlib.blake2s)
 * ============================================================================ */

Bytes blake2s_hash(const void *data, size_t len, size_t digest_size) {
    if (digest_size == 0 || digest_size > 32) {
        throw std::invalid_argument("BLAKE2s digest_size must be 1..32");
    }
    static constexpr uint32_t kIV[8] = {0x6A09E667U, 0xBB67AE85U, 0x3C6EF372U, 0xA54FF53AU,
                                        0x510E527FU, 0x9B05688CU, 0x1F83D9ABU, 0x5BE0CD19U};
    static constexpr uint8_t kSigma[10][16] = {
        {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15},
        {14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3},
        {11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4},
        {7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8},
        {9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13},
        {2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9},
        {12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11},
        {13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10},
        {6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5},
        {10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0}};

    auto rotr32 = [](uint32_t x, unsigned n) -> uint32_t { return (x >> n) | (x << (32U - n)); };
    auto load32_le = [](const uint8_t *p) -> uint32_t {
        return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
               (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
    };

    uint32_t h[8];
    for (int i = 0; i < 8; ++i) h[i] = kIV[i];
    h[0] ^= 0x01010000U ^ static_cast<uint32_t>(digest_size);

    auto compress = [&](const uint8_t block[64], uint64_t t, bool last) {
        uint32_t v[16];
        uint32_t m[16];
        for (int i = 0; i < 8; ++i) {
            v[i] = h[i];
            v[i + 8] = kIV[i];
        }
        v[12] ^= static_cast<uint32_t>(t & 0xFFFFFFFFULL);
        v[13] ^= static_cast<uint32_t>(t >> 32);
        if (last) v[14] = ~v[14];
        for (int i = 0; i < 16; ++i) m[i] = load32_le(block + i * 4);

        auto G = [&](int a, int b, int c, int d, uint32_t x, uint32_t y) {
            v[a] = v[a] + v[b] + x;
            v[d] = rotr32(v[d] ^ v[a], 16);
            v[c] = v[c] + v[d];
            v[b] = rotr32(v[b] ^ v[c], 12);
            v[a] = v[a] + v[b] + y;
            v[d] = rotr32(v[d] ^ v[a], 8);
            v[c] = v[c] + v[d];
            v[b] = rotr32(v[b] ^ v[c], 7);
        };

        for (int r = 0; r < 10; ++r) {
            const uint8_t *s = kSigma[r];
            G(0, 4, 8, 12, m[s[0]], m[s[1]]);
            G(1, 5, 9, 13, m[s[2]], m[s[3]]);
            G(2, 6, 10, 14, m[s[4]], m[s[5]]);
            G(3, 7, 11, 15, m[s[6]], m[s[7]]);
            G(0, 5, 10, 15, m[s[8]], m[s[9]]);
            G(1, 6, 11, 12, m[s[10]], m[s[11]]);
            G(2, 7, 8, 13, m[s[12]], m[s[13]]);
            G(3, 4, 9, 14, m[s[14]], m[s[15]]);
        }
        for (int i = 0; i < 8; ++i) h[i] ^= v[i] ^ v[i + 8];
    };

    const auto *src = static_cast<const uint8_t *>(data);
    size_t pos = 0;
    uint64_t t = 0;
    while (len - pos > 64) {
        t += 64;
        compress(src + pos, t, false);
        pos += 64;
    }
    uint8_t final_block[64]{};
    size_t rem = len - pos;
    if (rem > 0) std::memcpy(final_block, src + pos, rem);
    t += rem;
    compress(final_block, t, true);

    Bytes out(digest_size);
    for (size_t i = 0; i < digest_size; ++i) {
        out[i] = static_cast<uint8_t>((h[i / 4] >> ((i % 4) * 8)) & 0xFFU);
    }
    return out;
}

/* ============================================================================
 * moc_next_concept.py Core Implementation
 * ============================================================================ */

namespace {

constexpr size_t kDimensions = 512;
constexpr const char *kSchema = "anpm-comparison-cues-v1";
constexpr double kMinScore = 0.40;
constexpr double kMinMargin = 0.20;
const std::array<std::string, 5> kLabels = {"GT", "LT", "GE", "LE", "X"};

std::pair<std::string, bool> normalize_cue(std::string_view cue) {
    auto tokens = split_ws(ascii_lower(cue));
    if (!tokens.empty() && (tokens[0] == "is" || tokens[0] == "reads" ||
                            tokens[0] == "measures" || tokens[0] == "registers")) {
        tokens.erase(tokens.begin());
    }
    if (!tokens.empty() && tokens[0] == "currently") {
        tokens.erase(tokens.begin());
    }
    bool strict = (!tokens.empty() && tokens[0] == "strictly");
    if (strict) tokens.erase(tokens.begin());
    std::string out;
    for (size_t i = 0; i < tokens.size(); ++i) {
        if (i > 0) out.push_back(' ');
        out += tokens[i];
    }
    return {out, strict};
}

std::map<size_t, double> cue_features(std::string_view cue) {
    auto tokens = split_ws(cue);
    std::vector<std::string> grams;
    grams.reserve(1 + tokens.size() * 2);
    grams.push_back("p:" + std::string(cue));
    for (const auto &t : tokens) grams.push_back("w:" + t);
    for (size_t i = 0; i + 1 < tokens.size(); ++i) {
        grams.push_back("b:" + tokens[i] + " " + tokens[i + 1]);
    }

    std::map<size_t, int> vec;
    for (const auto &g : grams) {
        Bytes digest = blake2s_hash(g.data(), g.size(), 4);
        size_t idx = (static_cast<size_t>(digest[0]) | (static_cast<size_t>(digest[1]) << 8)) %
                     kDimensions;
        int weight = (g.size() >= 2 && g[0] == 'p' && g[1] == ':') ? 2 : 1;
        vec[idx] += (digest[2] & 1U) ? weight : -weight;
    }
    double norm_sq = 0.0;
    for (const auto &[idx, v] : vec) norm_sq += static_cast<double>(v) * static_cast<double>(v);
    double norm = std::sqrt(norm_sq);
    std::map<size_t, double> out;
    if (norm > 0.0) {
        for (const auto &[idx, v] : vec) {
            if (v != 0) out[idx] = static_cast<double>(v) / norm;
        }
    }
    return out;
}

json induce_modifier_rules(const std::map<std::string, std::string> &labels) {
    using Key = std::pair<std::string, std::string>;
    std::map<Key, std::map<std::string, std::set<std::string>>> observed;

    for (const auto &[outer, target] : labels) {
        if (target != "LE" && target != "GE") continue;
        auto words = split_ws(outer);
        for (const auto &[inner, source] : labels) {
            if (source != "LT" && source != "GT") continue;
            auto atom = split_ws(inner);
            if (atom.empty() || atom.size() > words.size()) continue;
            for (size_t start = 0; start + atom.size() <= words.size(); ++start) {
                bool eq = true;
                for (size_t k = 0; k < atom.size(); ++k) {
                    if (words[start + k] != atom[k]) {
                        eq = false;
                        break;
                    }
                }
                if (!eq) continue;
                std::string pre, post;
                for (size_t k = 0; k < start; ++k) {
                    if (k > 0) pre.push_back(' ');
                    pre += words[k];
                }
                for (size_t k = start + atom.size(); k < words.size(); ++k) {
                    if (!post.empty()) post.push_back(' ');
                    post += words[k];
                }
                if (!pre.empty() || !post.empty()) {
                    observed[{pre, post}][source].insert(target);
                }
            }
        }
    }

    json rules = json::array();
    for (const auto &[key, mapping] : observed) {
        if (mapping.size() != 2 || !mapping.count("GT") || !mapping.count("LT")) continue;
        if (mapping.at("GT").size() != 1 || mapping.at("LT").size() != 1) continue;
        std::string gt_out = *mapping.at("GT").begin();
        std::string lt_out = *mapping.at("LT").begin();
        if (gt_out == lt_out || (gt_out != "GE" && gt_out != "LE") ||
            (lt_out != "GE" && lt_out != "LE")) {
            continue;
        }
        rules.push_back({{"prefix", key.first},
                         {"suffix", key.second},
                         {"outputs", {{"GT", gt_out}, {"LT", lt_out}}}});
    }
    return rules;
}

struct ModifierRule {
    std::string prefix;
    std::string suffix;
    std::map<std::string, std::string> outputs;
    json raw;
};

struct LoadedModel {
    std::vector<int8_t> weights; /* 5 * 512 */
    double scale = 0.0;
    std::unordered_set<std::string> witness;
    std::string digest;
    std::vector<ModifierRule> rules;
};

LoadedModel parse_and_validate_model(const json &envelope_or_model, bool require_envelope) {
    json data;
    std::string digest;
    if (require_envelope) {
        if (!envelope_or_model.is_object() || !envelope_or_model.contains("model") ||
            !envelope_or_model.contains("sha256") || !envelope_or_model["sha256"].is_string() ||
            !envelope_or_model["model"].is_object()) {
            throw std::invalid_argument("Invalid comparison model identity, schema or label order");
        }
        data = envelope_or_model["model"];
        std::string payload = data.dump(-1, ' ', false);
        digest = sha256_hex(payload);
        if (digest != envelope_or_model["sha256"].get<std::string>()) {
            throw std::invalid_argument("Invalid comparison model identity, schema or label order");
        }
    } else {
        if (envelope_or_model.is_object() && envelope_or_model.contains("model") &&
            envelope_or_model.contains("sha256")) {
            return parse_and_validate_model(envelope_or_model, true);
        }
        data = envelope_or_model;
        if (!data.is_object()) {
            throw std::invalid_argument("Invalid comparison model identity, schema or label order");
        }
        digest = sha256_hex(data.dump(-1, ' ', false));
    }

    if (data.value("schema", "") != kSchema ||
        !data.contains("labels") || data["labels"] != json::array({"GT", "LT", "GE", "LE", "X"}) ||
        !data.contains("dimensions") || !data["dimensions"].is_number_integer() ||
        data["dimensions"].get<size_t>() != kDimensions) {
        throw std::invalid_argument("Invalid comparison model identity, schema or label order");
    }

    if (!data.contains("scale") || !data["scale"].is_number() || data["scale"].is_boolean()) {
        throw std::invalid_argument("Invalid comparison model scale or coverage");
    }
    double scale = data["scale"].get<double>();
    if (!std::isfinite(scale) || scale <= 0.0 || !data.contains("witnessed") ||
        !data["witnessed"].is_array()) {
        throw std::invalid_argument("Invalid comparison model scale or coverage");
    }
    std::unordered_set<std::string> witness;
    for (const auto &w : data["witnessed"]) {
        if (!w.is_string()) {
            throw std::invalid_argument("Invalid comparison model scale or coverage");
        }
        std::string s = w.get<std::string>();
        if (s.empty() || s.size() > 120) {
            throw std::invalid_argument("Invalid comparison model scale or coverage");
        }
        witness.insert(std::move(s));
    }

    if (!data.contains("weights") || !data["weights"].is_string()) {
        throw std::invalid_argument("Invalid comparison weight dimensions");
    }
    Bytes raw_w = base64_decode_strict(data["weights"].get<std::string>());
    if (raw_w.size() != kLabels.size() * kDimensions) {
        throw std::invalid_argument("Invalid comparison weight dimensions");
    }
    std::vector<int8_t> weights(raw_w.size());
    for (size_t i = 0; i < raw_w.size(); ++i) {
        weights[i] = static_cast<int8_t>(raw_w[i]);
    }

    if (!data.contains("modifiers") || !data["modifiers"].is_array()) {
        throw std::invalid_argument("Invalid comparison modifier evidence");
    }
    std::vector<ModifierRule> rules;
    for (const auto &r : data["modifiers"]) {
        if (!r.is_object() || !r.contains("prefix") || !r["prefix"].is_string() ||
            !r.contains("suffix") || !r["suffix"].is_string() || !r.contains("outputs") ||
            !r["outputs"].is_object()) {
            throw std::invalid_argument("Invalid comparison modifier evidence");
        }
        const auto &outs = r["outputs"];
        if (outs.size() != 2 || !outs.contains("GT") || !outs.contains("LT") ||
            !outs["GT"].is_string() || !outs["LT"].is_string()) {
            throw std::invalid_argument("Invalid comparison modifier evidence");
        }
        std::string gt = outs["GT"].get<std::string>();
        std::string lt = outs["LT"].get<std::string>();
        if (gt == lt || (gt != "GE" && gt != "LE") || (lt != "GE" && lt != "LE")) {
            throw std::invalid_argument("Invalid comparison modifier evidence");
        }
        ModifierRule mr;
        mr.prefix = r["prefix"].get<std::string>();
        mr.suffix = r["suffix"].get<std::string>();
        mr.outputs = {{"GT", gt}, {"LT", lt}};
        mr.raw = r;
        rules.push_back(std::move(mr));
    }

    return LoadedModel{std::move(weights), scale, std::move(witness), std::move(digest),
                       std::move(rules)};
}

struct ModelCacheKey {
    std::string path;
    uint64_t ino = 0;
    int64_t size = 0;
    int64_t mtime_ns = 0;
    int64_t ctime_ns = 0;
    bool operator==(const ModelCacheKey &o) const {
        return path == o.path && ino == o.ino && size == o.size && mtime_ns == o.mtime_ns &&
               ctime_ns == o.ctime_ns;
    }
};

LoadedModel load_model_file(const std::filesystem::path &path) {
    std::filesystem::path resolved = std::filesystem::weakly_canonical(path);
    struct stat st {};
    if (::stat(resolved.c_str(), &st) != 0) {
        throw std::runtime_error("Model file not found: " + resolved.string());
    }
    if (st.st_size > 128000) {
        throw std::invalid_argument("Comparison model exceeds its supported size");
    }
    ModelCacheKey key{resolved.string(), static_cast<uint64_t>(st.st_ino),
                      static_cast<int64_t>(st.st_size),
                      static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL + st.st_mtim.tv_nsec,
                      static_cast<int64_t>(st.st_ctim.tv_sec) * 1000000000LL + st.st_ctim.tv_nsec};

    static std::mutex g_cache_mu;
    static std::vector<std::pair<ModelCacheKey, LoadedModel>> g_cache;
    {
        std::lock_guard<std::mutex> lk(g_cache_mu);
        for (const auto &[k, m] : g_cache) {
            if (k == key) return m;
        }
    }

    Bytes raw = read_file_bytes(resolved);
    json env = json::parse(raw.begin(), raw.end());
    LoadedModel m = parse_and_validate_model(env, true);
    {
        std::lock_guard<std::mutex> lk(g_cache_mu);
        if (g_cache.size() >= 4) g_cache.erase(g_cache.begin());
        g_cache.emplace_back(std::move(key), m);
    }
    return m;
}

std::vector<std::pair<std::string, ModifierRule>> guarded_components(
    const std::string &signature, const std::unordered_set<std::string> &witness,
    const std::vector<ModifierRule> &rules) {
    auto words = split_ws(signature);
    std::vector<std::pair<std::string, ModifierRule>> out;
    for (const auto &rule : rules) {
        auto pre = split_ws(rule.prefix);
        auto post = split_ws(rule.suffix);
        if (words.size() <= pre.size() + post.size()) continue;
        size_t end = words.size() - post.size();
        bool match_pre = std::equal(pre.begin(), pre.end(), words.begin());
        bool match_post = std::equal(post.begin(), post.end(), words.begin() + static_cast<ptrdiff_t>(end));
        if (!match_pre || !match_post) continue;
        std::string inner;
        for (size_t i = pre.size(); i < end; ++i) {
            if (!inner.empty()) inner.push_back(' ');
            inner += words[i];
        }
        bool ends_than =
            inner.size() >= 5 && inner.compare(inner.size() - 5, 5, " than") == 0;
        bool is_copular = ends_than || inner == "above" || inner == "below" || inner == "over" ||
                          inner == "under" || inner == "beneath";
        if (witness.count(inner) && is_copular) {
            if (pre.size() == 1 && pre[0] == "no" && !ends_than) continue;
            out.emplace_back(std::move(inner), rule);
        }
    }
    return out;
}

std::string normalize_unit_letter(std::string_view text) {
    std::string low = ascii_lower(text);
    /* Strip leading (?:degrees?\s+|°\s*) */
    if (low.size() >= 8 && low.compare(0, 7, "degrees") == 0 && is_ascii_space(low[7])) {
        size_t p = 7;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        low = low.substr(p);
    } else if (low.size() >= 7 && low.compare(0, 6, "degree") == 0 && is_ascii_space(low[6])) {
        size_t p = 6;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        low = low.substr(p);
    } else if (low.size() >= 2 && static_cast<unsigned char>(low[0]) == 0xc2 &&
               static_cast<unsigned char>(low[1]) == 0xb0) {
        size_t p = 2;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        low = low.substr(p);
    }
    if (!low.empty() && low[0] == 'c') return "C";
    if (!low.empty() && low[0] == 'f') return "F";
    return "";
}

int parse_count_word_or_int(std::string_view text) {
    bool all_digits = !text.empty();
    for (char c : text) {
        if (!is_ascii_digit(c)) {
            all_digits = false;
            break;
        }
    }
    if (all_digits) return std::stoi(std::string(text));
    static const std::array<const char *, 12> kQty = {
        "one", "two", "three", "four", "five", "six",
        "seven", "eight", "nine", "ten", "eleven", "twelve"};
    std::string low = ascii_lower(text);
    for (size_t i = 0; i < kQty.size(); ++i) {
        if (low == kQty[i]) return static_cast<int>(i + 1);
    }
    return 0;
}

/* Solve A * X = B where A is N x N (double) and B is N x K (double) via
   Gaussian elimination with partial pivoting. Returns N x K solution X. */
std::vector<std::vector<double>> solve_linear_system(std::vector<std::vector<double>> A,
                                                     std::vector<std::vector<double>> B) {
    size_t n = A.size();
    size_t k = B[0].size();
    for (size_t col = 0; col < n; ++col) {
        size_t pivot = col;
        double max_abs = std::fabs(A[col][col]);
        for (size_t r = col + 1; r < n; ++r) {
            double v = std::fabs(A[r][col]);
            if (v > max_abs) {
                max_abs = v;
                pivot = r;
            }
        }
        if (max_abs < 1e-15) {
            throw std::runtime_error("Singular matrix in ridge regression");
        }
        if (pivot != col) {
            std::swap(A[col], A[pivot]);
            std::swap(B[col], B[pivot]);
        }
        double diag = A[col][col];
        for (size_t r = col + 1; r < n; ++r) {
            double factor = A[r][col] / diag;
            A[r][col] = 0.0;
            for (size_t c = col + 1; c < n; ++c) {
                A[r][c] -= factor * A[col][c];
            }
            for (size_t j = 0; j < k; ++j) {
                B[r][j] -= factor * B[col][j];
            }
        }
    }
    std::vector<std::vector<double>> X(n, std::vector<double>(k, 0.0));
    for (size_t i = n; i-- > 0;) {
        for (size_t j = 0; j < k; ++j) {
            double sum = B[i][j];
            for (size_t c = i + 1; c < n; ++c) sum -= A[i][c] * X[c][j];
            X[i][j] = sum / A[i][i];
        }
    }
    return X;
}

} // namespace

const std::map<std::string, std::string> &next_concept_comparison_map() {
    static const std::map<std::string, std::string> kMap = {
        {"GT", "above"}, {"LT", "below"}, {"GE", "at least"}, {"LE", "at most"}};
    return kMap;
}

ComparisonFrameResult next_concept_comparison_frame(std::string_view prompt) {
    ComparisonFrameResult res;
    std::string text = replace_all(collapse_ws(prompt), "\xe2\x80\x99", "'");
    if (text.empty() || text.size() > 4096) {
        res.error = "The complete request did not bind to the guarded conditional frame";
        return res;
    }

    static const std::regex kFrame = [] {
        const std::string count =
            R"((?:[0-9]{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve))";
        const std::string scale = R"((?:degrees? |\xc2\xb0\s*)?(?:fahrenheit|celsius|f|c))";
        const std::string read1 =
            R"((?:please )?(?:read (?:the )?oven (?:temperature|setting)|what is the oven (?:setting|temperature)|give (?:me )?the oven temperature) in ()" +
            scale + R"()(?: from the attached (?:display|image|photo))?)";
        const std::string read2 =
            R"((?:please )?(?:read|check|report|give me) (?:the )?(?:attached )?oven (?:display|reading|dial|setting|temperature)(?: from (?:the )?(?:attached )?(?:photo|image|display))? in ()" +
            scale + R"())";
        const std::string read = "(?:" + read1 + "|" + read2 + ")";
        const std::string subject =
            R"((it|the (?:oven )?(?:temperature|reading|setting)|that (?:temperature|reading)))";
        const std::string action =
            R"((?:i need|we need|use|select|choose|count|allow|plan for|pick))";
        const std::string conditional =
            R"(if )" + subject + R"( ([a-z]+(?: [a-z]+){0,8}) ([+-]?[0-9]{1,5}(?:\.[0-9]{1,4})?)\s*()" +
            scale + R"()\s*,\s*(?:then )?)" + action + " (" + count +
            R"() bags? of oats\s*[,.;]\s*(?:otherwise|else)\s*,?\s*)" + action + " (" + count +
            R"()(?: bags?(?: of oats)?)?)";
        const std::string price =
            R"((?:(?:at|the price is|janie's mill quotes)\s+(?:usd\s*|\$\s*)([0-9]{1,7}(?:\.[0-9]{1,2})?) (?:per|a) bag|each bag (?:costs|is) (?:usd\s*|\$\s*)([0-9]{1,7}(?:\.[0-9]{1,2})?)))";
        const std::string outputs =
            R"((?:the )?temperature,\s*(?:(?:the )?number of bags(?: to buy)?|(?:the )?bag count),? and (?:the )?subtotal(?: before tax)?)";
        std::string full = R"(^(?:i am baking granola\. )?)" + read + R"([?.!]\s*)" + conditional +
                           R"([.!]\s*)" + price +
                           R"([.,]\s*(?:give me|report|what (?:is|are)|tell me|return) )" + outputs +
                           R"([.?!]?$)";
        return std::regex(full, std::regex::icase | std::regex::ECMAScript);
    }();

    std::smatch m;
    if (!std::regex_match(text, m, kFrame)) {
        res.error = "The complete request did not bind to the guarded conditional frame";
        return res;
    }
    /* Capture groups:
       1: unit (from read1)
       2: other_unit (from read2)
       3: reference
       4: cue
       5: threshold
       6: threshold_unit
       7: yes
       8: no
       9: price
       10: each_price
    */
    std::string unit_raw = m[1].matched ? m[1].str() : m[2].str();
    std::string u = normalize_unit_letter(unit_raw);
    std::string tu = normalize_unit_letter(m[6].str());
    int yes_cnt = parse_count_word_or_int(m[7].str());
    int no_cnt = parse_count_word_or_int(m[8].str());
    std::string price_s = m[9].matched ? m[9].str() : m[10].str();
    std::string cue = ascii_lower(m[4].str());

    res.cue = cue;
    if (u.empty() || u != tu || !(yes_cnt && no_cnt)) {
        res.error = "Temperature units or branch quantities failed their binding guard";
        return res;
    }
    res.binding = json{{"unit", u},
                       {"reference", m[3].str()},
                       {"threshold", m[5].str()},
                       {"threshold_unit", tu},
                       {"yes", yes_cnt},
                       {"no", no_cnt},
                       {"price", price_s}};
    return res;
}

json next_concept_fit(const json &examples) {
    if (!examples.is_array()) {
        throw std::invalid_argument("examples must be a JSON array");
    }
    std::map<std::string, std::string> labels;
    int qualified_count = 0;
    for (const auto &ex : examples) {
        if (!ex.is_object() || !ex.value("qualified", false)) continue;
        ++qualified_count;
        auto [cue, strict] = normalize_cue(ex.at("cue").get<std::string>());
        std::string lbl = ex.at("label").get<std::string>();
        if (strict && lbl != "GT" && lbl != "LT") {
            throw std::invalid_argument("Strictness disagrees with qualified label");
        }
        auto it = labels.find(cue);
        if (it != labels.end() && it->second != lbl) {
            throw std::invalid_argument("Conflicting qualified evidence for comparison");
        }
        labels[cue] = lbl;
    }

    std::set<std::string> present_labels;
    for (const auto &[k, v] : labels) present_labels.insert(v);
    std::set<std::string> expected_labels(kLabels.begin(), kLabels.end());
    if (present_labels != expected_labels) {
        throw std::invalid_argument("Examples for each comparison and for abstention are required");
    }

    std::vector<std::string> cues;
    cues.reserve(labels.size());
    for (const auto &[k, _] : labels) cues.push_back(k);
    size_t N = cues.size();

    std::vector<std::map<size_t, double>> X_sparse(N);
    std::vector<std::vector<double>> Y(N, std::vector<double>(kLabels.size(), 0.0));
    for (size_t i = 0; i < N; ++i) {
        X_sparse[i] = cue_features(cues[i]);
        const auto &lbl = labels[cues[i]];
        for (size_t c = 0; c < kLabels.size(); ++c) {
            if (kLabels[c] == lbl) {
                Y[i][c] = 1.0;
                break;
            }
        }
    }

    /* Gram matrix A = X * X^T + 0.06 * I_N */
    std::vector<std::vector<double>> A(N, std::vector<double>(N, 0.0));
    for (size_t i = 0; i < N; ++i) {
        for (size_t j = i; j < N; ++j) {
            double dot = 0.0;
            for (const auto &[dim, val] : X_sparse[i]) {
                auto it = X_sparse[j].find(dim);
                if (it != X_sparse[j].end()) dot += val * it->second;
            }
            A[i][j] = dot;
            A[j][i] = dot;
        }
        A[i][i] += 0.06;
    }

    auto Z = solve_linear_system(std::move(A), std::move(Y));

    /* W = X^T * Z (dimensions x 5) */
    std::vector<std::array<double, 5>> W(kDimensions, {0.0, 0.0, 0.0, 0.0, 0.0});
    double max_abs = 0.0;
    for (size_t i = 0; i < N; ++i) {
        for (const auto &[dim, xv] : X_sparse[i]) {
            for (size_t c = 0; c < 5; ++c) {
                W[dim][c] += xv * Z[i][c];
            }
        }
    }
    for (size_t d = 0; d < kDimensions; ++d) {
        for (size_t c = 0; c < 5; ++c) {
            double a = std::fabs(W[d][c]);
            if (a > max_abs) max_abs = a;
        }
    }
    double scale = max_abs / 127.0;

    /* Quantize W^T / scale with round-half-to-even (FE_TONEAREST, matches np.rint) */
    int prev_round = std::fegetround();
    std::fesetround(FE_TONEAREST);
    Bytes quantized(5 * kDimensions);
    for (size_t c = 0; c < 5; ++c) {
        for (size_t d = 0; d < kDimensions; ++d) {
            double q = std::nearbyint(W[d][c] / scale);
            int8_t iv = static_cast<int8_t>(std::clamp(q, -128.0, 127.0));
            quantized[c * kDimensions + d] = static_cast<uint8_t>(iv);
        }
    }
    std::fesetround(prev_round);

    return json{{"schema", kSchema},
                {"labels", json::array({"GT", "LT", "GE", "LE", "X"})},
                {"dimensions", kDimensions},
                {"scale", scale},
                {"weights", base64_encode(quantized.data(), quantized.size())},
                {"witnessed", cues},
                {"modifiers", induce_modifier_rules(labels)},
                {"qualified_examples", qualified_count}};
}

std::string next_concept_model_file(const json &model_data) {
    std::string payload = model_data.dump(-1, ' ', false);
    json env = {{"sha256", sha256_hex(payload)}, {"model", model_data}};
    return env.dump(-1, ' ', false) + "\n";
}

json next_concept_nominate(const std::string &prompt, const std::string &model_path_or_json) {
    json result = {{"decision", "abstained"},
                   {"reason", "The complete request did not bind to the guarded conditional frame"},
                   {"label", nullptr},
                   {"comparison", nullptr},
                   {"scores", json::object()},
                   {"margin", nullptr},
                   {"cue", nullptr},
                   {"model_sha256", nullptr}};

    auto frame = next_concept_comparison_frame(prompt);
    if (frame.cue) result["cue"] = *frame.cue;
    if (frame.error) {
        result["reason"] = *frame.error;
        return result;
    }

    LoadedModel model;
    try {
        std::string trimmed = trim_ws(model_path_or_json);
        if (!trimmed.empty() && trimmed[0] == '{') {
            model = parse_and_validate_model(json::parse(trimmed), false);
        } else {
            model = load_model_file(std::filesystem::path(model_path_or_json));
        }
    } catch (const std::exception &exc) {
        result["reason"] = std::string("Unavailable comparison model: ") + exc.what();
        return result;
    }

    result["model_sha256"] = model.digest;
    auto [signature, strict] = normalize_cue(*frame.cue);

    auto classify = [&](const std::string &atom) -> std::map<std::string, double> {
        auto feats = cue_features(atom);
        std::map<std::string, double> sc;
        for (size_t k = 0; k < kLabels.size(); ++k) {
            double acc = 0.0;
            for (const auto &[idx, v] : feats) {
                acc += v * static_cast<double>(model.weights[k * kDimensions + idx]);
            }
            sc[kLabels[k]] = model.scale * acc;
        }
        return sc;
    };

    auto scores = classify(signature);
    bool composed = false;
    bool witnessed = model.witness.count(signature) > 0;
    if (!witnessed) {
        auto decomps = guarded_components(signature, model.witness, model.rules);
        if (decomps.size() == 1) {
            const auto &[inner, rule] = decomps[0];
            auto base = classify(inner);
            /* Match Python's max(base, key=base.get) over LABELS order */
            std::string winner = kLabels[0];
            double best_v = base[winner];
            for (size_t k = 1; k < kLabels.size(); ++k) {
                if (base[kLabels[k]] > best_v) {
                    best_v = base[kLabels[k]];
                    winner = kLabels[k];
                }
            }
            if (rule.outputs.count(winner)) {
                scores.clear();
                for (const auto &lbl : kLabels) scores[lbl] = 0.0;
                for (const auto &[src, tgt] : rule.outputs) scores[tgt] = base[src];
                scores["X"] = std::max({base["X"], base["LE"], base["GE"]});
                composed = true;
                result["base_cue"] = inner;
                result["modifier"] = rule.raw;
            }
        }
    }

    std::vector<std::string> order(kLabels.begin(), kLabels.end());
    std::stable_sort(order.begin(), order.end(),
                     [&](const std::string &a, const std::string &b) {
                         return scores.at(a) > scores.at(b);
                     });
    std::string label = order[0];
    double margin = scores.at(label) - scores.at(order[1]);
    json rounded_scores = json::object();
    for (const auto &lbl : kLabels) rounded_scores[lbl] = round_n(scores.at(lbl), 6);

    result["scores"] = std::move(rounded_scores);
    result["margin"] = round_n(margin, 6);
    result["normalized_cue"] = signature;
    result["witnessed"] = witnessed;
    result["composed"] = composed;

    if (!witnessed && !composed) {
        result["reason"] = "No qualified teacher coverage for this ordered predicate";
    } else if (label == "X" || (strict && label != "GT" && label != "LT")) {
        result["reason"] = "The predicate is ambiguous or conflicts with explicit strictness";
    } else if (scores.at(label) < kMinScore || margin < kMinMargin) {
        result["reason"] = "Comparison score or runner-up margin below the frozen threshold";
    } else {
        json b = *frame.binding;
        const std::string &comp = next_concept_comparison_map().at(label);
        b["comparison"] = comp;
        result["decision"] = "accepted";
        result["label"] = label;
        result["comparison"] = comp;
        result["binding"] = std::move(b);
        result["reason"] = "Qualified ordered cue, classifier margin and input guards passed";
    }
    return result;
}

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Next Concept
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

int anpm_next_concept_rank(const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) {
            set_error("Null argument to anpm_next_concept_rank");
            return -1;
        }
        json req = json::parse(req_json);
        if (!req.is_object()) {
            set_error("req_json must be a JSON object");
            return -1;
        }
        std::string action = req.value("action", "nominate");
        if (action == "fit") {
            json model = next_concept_fit(req.at("examples"));
            json out = {{"model", model}, {"model_file", next_concept_model_file(model)}};
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (action == "frame") {
            auto fr = next_concept_comparison_frame(req.at("prompt").get<std::string>());
            if (fr.error) {
                *json_out = dup_string(
                    json{{"binding", nullptr},
                         {"cue", fr.cue ? json(*fr.cue) : json(nullptr)},
                         {"error", *fr.error}}
                        .dump());
                return 0;
            }
            *json_out =
                dup_string(json{{"binding", *fr.binding}, {"cue", *fr.cue}, {"error", nullptr}}.dump());
            return 1;
        }
        if (action == "score") {
            std::string cue_raw = req.at("cue").get<std::string>();
            std::string model_spec;
            if (req.contains("model") && req["model"].is_object()) {
                model_spec = req["model"].dump();
            } else {
                model_spec = req.at("model_path").get<std::string>();
            }
            /* Synthesize a valid frame carrying cue_raw to score cleanly via nominate */
            std::string synthetic =
                "Read the oven temperature in Fahrenheit. If it " + cue_raw +
                " 375 \xc2\xb0" "F, I need four bags of oats. Otherwise I need two. "
                "Each bag costs $3.75. Report the temperature, bag count and subtotal.";
            json nom = next_concept_nominate(synthetic, model_spec);
            *json_out = dup_string(nom.dump());
            return nom.value("decision", "") == "accepted" ? 1 : 0;
        }

        /* Default: nominate */
        std::string prompt = req.at("prompt").get<std::string>();
        std::string model_spec;
        if (req.contains("model") && req["model"].is_object()) {
            model_spec = req["model"].dump();
        } else if (req.contains("model_path") && req["model_path"].is_string()) {
            model_spec = req["model_path"].get<std::string>();
        } else if (const char *env_path = std::getenv("ANPM_NEXT_CONCEPT_MODEL");
                   env_path && *env_path) {
            model_spec = env_path;
        }
        json nom = next_concept_nominate(prompt, model_spec);
        *json_out = dup_string(nom.dump());
        return nom.value("decision", "") == "accepted" ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
