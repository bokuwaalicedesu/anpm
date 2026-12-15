#include "engine_internal.hpp"

#include <sys/stat.h>
#include <zlib.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <mutex>
#include <regex>

namespace anpm::eng {

/* ============================================================================
 * ARTR1 + Zlib + Apple Binary Plist (bplist00) Reader (moc_router_cycle.py)
 * ============================================================================ */

namespace {

constexpr const char *kRouterFolder = "router-teaching-v1";
constexpr const char *kRouterSchema = "anpm.router.rules.v1";
constexpr const char *kRouterTextVersion = "router-text.v1";
constexpr const char *kBankMagic = "ARTR1";
constexpr size_t kBankMagicLen = 5;
constexpr size_t kMaxBankBytes = 64ULL * 1024ULL * 1024ULL;

const std::unordered_set<std::string> &measured_domains() {
    static const std::unordered_set<std::string> kSet = {"percentage_change",
                                                         "temperature_conversion"};
    return kSet;
}

const std::unordered_set<std::string> &intro_domains() {
    static const std::unordered_set<std::string> kSet = {"calendar", "inventory_count",
                                                         "integer_expression", "percentage_change",
                                                         "temperature_conversion"};
    return kSet;
}

json empty_router_model() {
    return json{{"schema", kRouterSchema},
                {"generation", 0},
                {"rules", json::array()},
                {"conflicts", json::array()}};
}

std::string router_teaching_mode(const std::filesystem::path &store_path) {
    const char *env = std::getenv("ANPM_ROUTER_TEACHING");
    std::string mode = (env && *env) ? std::string(env) : "auto";
    if (mode != "auto" && mode != "on" && mode != "off" && mode != "manual") {
        throw std::invalid_argument("Unknown router teaching mode");
    }
    if (mode == "auto") {
        auto personal = default_checkpoint_dir();
        auto resolved_store = expand_resolve_path(store_path.string());
        mode = (resolved_store == personal) ? "on" : "off";
    }
    return mode;
}

bool router_teaching_enabled(const std::filesystem::path &store_path) {
    return router_teaching_mode(store_path) != "off";
}

uint64_t read_be_uint(const uint8_t *p, size_t nbytes) {
    uint64_t v = 0;
    for (size_t i = 0; i < nbytes; ++i) {
        v = (v << 8) | static_cast<uint64_t>(p[i]);
    }
    return v;
}

void append_utf8_cp(std::string &out, uint32_t cp) {
    if (cp <= 0x7FU) {
        out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FFU) {
        out.push_back(static_cast<char>(0xC0U | (cp >> 6)));
        out.push_back(static_cast<char>(0x80U | (cp & 0x3FU)));
    } else if (cp <= 0xFFFFU) {
        out.push_back(static_cast<char>(0xE0U | (cp >> 12)));
        out.push_back(static_cast<char>(0x80U | ((cp >> 6) & 0x3FU)));
        out.push_back(static_cast<char>(0x80U | (cp & 0x3FU)));
    } else if (cp <= 0x10FFFFU) {
        out.push_back(static_cast<char>(0xF0U | (cp >> 18)));
        out.push_back(static_cast<char>(0x80U | ((cp >> 12) & 0x3FU)));
        out.push_back(static_cast<char>(0x80U | ((cp >> 6) & 0x3FU)));
        out.push_back(static_cast<char>(0x80U | (cp & 0x3FU)));
    } else {
        throw std::invalid_argument("Damaged router bank");
    }
}

json parse_bplist00(const Bytes &raw) {
    if (raw.size() < 40 || std::memcmp(raw.data(), "bplist00", 8) != 0) {
        throw std::invalid_argument("Damaged router bank");
    }
    const uint8_t *trailer = raw.data() + raw.size() - 32;
    size_t offset_int_size = trailer[6];
    size_t object_ref_size = trailer[7];
    uint64_t num_objects = read_be_uint(trailer + 8, 8);
    uint64_t top_object = read_be_uint(trailer + 16, 8);
    uint64_t offset_table_off = read_be_uint(trailer + 24, 8);

    auto valid_int_size = [](size_t s) { return s == 1 || s == 2 || s == 4 || s == 8; };
    if (!valid_int_size(offset_int_size) || !valid_int_size(object_ref_size) ||
        num_objects == 0 || top_object >= num_objects || offset_table_off < 8 ||
        offset_table_off > raw.size() - 32) {
        throw std::invalid_argument("Damaged router bank");
    }
    uint64_t table_bytes = num_objects * offset_int_size;
    if (table_bytes / offset_int_size != num_objects ||
        offset_table_off + table_bytes > raw.size() - 32) {
        throw std::invalid_argument("Damaged router bank");
    }

    auto obj_offset = [&](uint64_t ref) -> size_t {
        if (ref >= num_objects) throw std::invalid_argument("Damaged router bank");
        uint64_t off = read_be_uint(raw.data() + offset_table_off + ref * offset_int_size,
                                    offset_int_size);
        if (off < 8 || off >= offset_table_off) throw std::invalid_argument("Damaged router bank");
        return static_cast<size_t>(off);
    };

    auto read_size_field = [&](uint8_t low, size_t &pos) -> uint64_t {
        if (low < 0x0FU) return low;
        if (pos >= offset_table_off) throw std::invalid_argument("Damaged router bank");
        uint8_t m = raw[pos++];
        if ((m & 0xF0U) != 0x10U) throw std::invalid_argument("Damaged router bank");
        unsigned exp = m & 0x0FU;
        if (exp > 3) throw std::invalid_argument("Damaged router bank");
        size_t nb = size_t{1} << exp;
        if (pos + nb > offset_table_off) throw std::invalid_argument("Damaged router bank");
        uint64_t v = read_be_uint(raw.data() + pos, nb);
        pos += nb;
        return v;
    };

    std::function<json(uint64_t, int)> read_obj = [&](uint64_t ref, int depth) -> json {
        if (depth > 64) throw std::invalid_argument("Damaged router bank");
        size_t pos = obj_offset(ref);
        uint8_t marker = raw[pos++];
        uint8_t hi = marker >> 4;
        uint8_t lo = marker & 0x0FU;

        if (marker == 0x00U) return nullptr;
        if (marker == 0x08U) return false;
        if (marker == 0x09U) return true;
        if (hi == 0x01U) {
            if (lo > 4) throw std::invalid_argument("Damaged router bank");
            size_t nb = size_t{1} << lo;
            if (pos + nb > offset_table_off) throw std::invalid_argument("Damaged router bank");
            if (nb == 8) {
                uint64_t u = read_be_uint(raw.data() + pos, 8);
                int64_t sv = 0;
                std::memcpy(&sv, &u, 8);
                return sv;
            }
            if (nb == 16) {
                /* 16-byte signed big-endian integer in bplist00 */
                uint64_t hi64 = read_be_uint(raw.data() + pos, 8);
                uint64_t lo64 = read_be_uint(raw.data() + pos + 8, 8);
                if (hi64 == 0) return static_cast<uint64_t>(lo64);
                if (hi64 == ~uint64_t{0} && (lo64 & (uint64_t{1} << 63))) {
                    int64_t sv = 0;
                    std::memcpy(&sv, &lo64, 8);
                    return sv;
                }
                throw std::invalid_argument("Damaged router bank");
            }
            return read_be_uint(raw.data() + pos, nb);
        }
        if (marker == 0x22U) {
            if (pos + 4 > offset_table_off) throw std::invalid_argument("Damaged router bank");
            uint32_t bits = static_cast<uint32_t>(read_be_uint(raw.data() + pos, 4));
            float fv = 0.0f;
            std::memcpy(&fv, &bits, 4);
            return static_cast<double>(fv);
        }
        if (marker == 0x23U || marker == 0x33U) {
            if (pos + 8 > offset_table_off) throw std::invalid_argument("Damaged router bank");
            uint64_t bits = read_be_uint(raw.data() + pos, 8);
            double dv = 0.0;
            std::memcpy(&dv, &bits, 8);
            return dv;
        }
        if (hi == 0x04U) {
            uint64_t cnt = read_size_field(lo, pos);
            if (pos + cnt > offset_table_off) throw std::invalid_argument("Damaged router bank");
            return base64_encode(raw.data() + pos, static_cast<size_t>(cnt));
        }
        if (hi == 0x05U) {
            uint64_t cnt = read_size_field(lo, pos);
            if (pos + cnt > offset_table_off) throw std::invalid_argument("Damaged router bank");
            return std::string(reinterpret_cast<const char *>(raw.data() + pos),
                               static_cast<size_t>(cnt));
        }
        if (hi == 0x06U) {
            uint64_t cnt = read_size_field(lo, pos);
            if (cnt > (offset_table_off - pos) / 2) {
                throw std::invalid_argument("Damaged router bank");
            }
            std::string utf8;
            utf8.reserve(static_cast<size_t>(cnt));
            for (uint64_t i = 0; i < cnt; ++i) {
                uint16_t u1 = static_cast<uint16_t>(read_be_uint(raw.data() + pos + i * 2, 2));
                if (u1 >= 0xD800U && u1 <= 0xDBFFU) {
                    if (i + 1 >= cnt) throw std::invalid_argument("Damaged router bank");
                    uint16_t u2 =
                        static_cast<uint16_t>(read_be_uint(raw.data() + pos + (i + 1) * 2, 2));
                    if (u2 < 0xDC00U || u2 > 0xDFFFU) {
                        throw std::invalid_argument("Damaged router bank");
                    }
                    uint32_t cp = 0x10000U + ((static_cast<uint32_t>(u1 - 0xD800U) << 10) |
                                              static_cast<uint32_t>(u2 - 0xDC00U));
                    append_utf8_cp(utf8, cp);
                    ++i;
                } else if (u1 >= 0xDC00U && u1 <= 0xDFFFU) {
                    throw std::invalid_argument("Damaged router bank");
                } else {
                    append_utf8_cp(utf8, u1);
                }
            }
            return utf8;
        }
        if (hi == 0x0AU || hi == 0x0CU) {
            uint64_t cnt = read_size_field(lo, pos);
            if (cnt > (offset_table_off - pos) / object_ref_size) {
                throw std::invalid_argument("Damaged router bank");
            }
            json arr = json::array();
            for (uint64_t i = 0; i < cnt; ++i) {
                uint64_t child_ref = read_be_uint(raw.data() + pos + i * object_ref_size,
                                                  object_ref_size);
                arr.push_back(read_obj(child_ref, depth + 1));
            }
            return arr;
        }
        if (hi == 0x0DU) {
            uint64_t cnt = read_size_field(lo, pos);
            if (cnt > (offset_table_off - pos) / (2 * object_ref_size)) {
                throw std::invalid_argument("Damaged router bank");
            }
            json obj = json::object();
            size_t vals_base = pos + static_cast<size_t>(cnt) * object_ref_size;
            for (uint64_t i = 0; i < cnt; ++i) {
                uint64_t kref =
                    read_be_uint(raw.data() + pos + i * object_ref_size, object_ref_size);
                uint64_t vref =
                    read_be_uint(raw.data() + vals_base + i * object_ref_size, object_ref_size);
                json k = read_obj(kref, depth + 1);
                if (!k.is_string()) throw std::invalid_argument("Damaged router bank");
                obj[k.get<std::string>()] = read_obj(vref, depth + 1);
            }
            return obj;
        }
        throw std::invalid_argument("Damaged router bank");
    };

    return read_obj(top_object, 0);
}

Bytes zlib_decompress_bounded(const uint8_t *src, size_t src_len, size_t max_out) {
    z_stream strm{};
    if (inflateInit(&strm) != Z_OK) {
        throw std::invalid_argument("Damaged router bank");
    }
    strm.next_in = const_cast<Bytef *>(reinterpret_cast<const Bytef *>(src));
    strm.avail_in = static_cast<uInt>(src_len);

    Bytes out;
    uint8_t buf[16384];
    int ret = Z_OK;
    while (ret == Z_OK) {
        strm.next_out = buf;
        strm.avail_out = sizeof(buf);
        ret = inflate(&strm, Z_NO_FLUSH);
        if (ret != Z_OK && ret != Z_STREAM_END) {
            inflateEnd(&strm);
            throw std::invalid_argument("Damaged router bank");
        }
        size_t produced = sizeof(buf) - strm.avail_out;
        if (out.size() + produced > max_out) {
            inflateEnd(&strm);
            throw std::invalid_argument("Invalid router bank frame");
        }
        out.insert(out.end(), buf, buf + produced);
    }
    bool unused = (strm.avail_in != 0);
    inflateEnd(&strm);
    if (ret != Z_STREAM_END || unused) {
        throw std::invalid_argument("Invalid router bank frame");
    }
    return out;
}

json unpack_router_bank(const Bytes &blob) {
    if (blob.size() < 38 || blob.size() > kMaxBankBytes ||
        std::memcmp(blob.data(), kBankMagic, kBankMagicLen) != 0) {
        throw std::invalid_argument("Invalid router bank size or format");
    }
    size_t body_len = blob.size() - 32;
    Digest expected = sha256_bytes(blob.data(), body_len);
    if (std::memcmp(expected.data(), blob.data() + body_len, 32) != 0) {
        throw std::invalid_argument("Router bank checksum mismatch");
    }
    Bytes raw = zlib_decompress_bounded(blob.data() + kBankMagicLen, body_len - kBankMagicLen,
                                        kMaxBankBytes);
    json value = parse_bplist00(raw);
    if (!value.is_object() || value.value("schema", "") != kRouterSchema ||
        !value.contains("rules") || !value["rules"].is_array() ||
        !value.contains("conflicts") || !value["conflicts"].is_array() ||
        !value.contains("generation") || !value["generation"].is_number_integer() ||
        value["generation"].is_boolean()) {
        throw std::invalid_argument("Incompatible learned-router generation");
    }
    return value;
}

struct RouterBankCacheKey {
    std::string path;
    uint64_t ino = 0;
    int64_t mtime_ns = 0;
    int64_t size = 0;
    bool operator==(const RouterBankCacheKey &o) const {
        return path == o.path && ino == o.ino && mtime_ns == o.mtime_ns && size == o.size;
    }
};

json load_router_bank_file(const std::filesystem::path &store_path) {
    std::filesystem::path p = expand_resolve_path(store_path.string()) / kRouterFolder / "model.bin";
    struct stat st {};
    if (::stat(p.c_str(), &st) != 0) {
        if (errno == ENOENT || errno == ENOTDIR) return empty_router_model();
        throw std::invalid_argument("Cannot stat router bank");
    }
    if (static_cast<size_t>(st.st_size) > kMaxBankBytes) {
        throw std::invalid_argument("Oversized router bank");
    }
    RouterBankCacheKey ck{p.string(), static_cast<uint64_t>(st.st_ino),
                          static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL +
                              st.st_mtim.tv_nsec,
                          static_cast<int64_t>(st.st_size)};

    static std::mutex g_mu;
    static std::vector<std::pair<RouterBankCacheKey, json>> g_cache;
    {
        std::lock_guard<std::mutex> lk(g_mu);
        for (const auto &[k, val] : g_cache) {
            if (k == ck) return val;
        }
    }
    json decoded = unpack_router_bank(read_file_bytes(p));
    {
        std::lock_guard<std::mutex> lk(g_mu);
        if (g_cache.size() >= 8) g_cache.erase(g_cache.begin());
        g_cache.emplace_back(std::move(ck), decoded);
    }
    return decoded;
}

bool is_previewable_core(const std::string &core) {
    char *def_out = nullptr;
    int drc = anpm_live_router_default_request(core.c_str(), &def_out);
    if (def_out) anpm_domains_core_free(def_out);
    if (drc == 1) return true;

    if (bind_count_cpp(core).has_value()) return true;

    char *tb_out = nullptr;
    int trc = anpm_temp_bind(core.c_str(), &tb_out);
    if (tb_out) anpm_domains_core_free(tb_out);
    if (trc == 1) return true;

    char *pb_out = nullptr;
    int prc = anpm_pct_bind(core.c_str(), &pb_out);
    if (pb_out) anpm_domains_core_free(pb_out);
    if (prc == 1) return true;

    return false;
}

} // namespace

/* ============================================================================
 * moc_router_text.py Core Functions
 * ============================================================================ */

std::optional<std::pair<std::string, std::string>> router_text_frame_cpp(std::string_view prompt) {
    std::string trimmed = trim_ws(prompt);
    if (trimmed.empty()) return std::nullopt;
    /* Note: em-dash U+2014 is UTF-8 \xe2\x80\x94 */
    static const std::regex kPrefix(
        R"(^((?:(?:just |one |a |another |one more )?(?:quick|brief|short|simple) question|(?:hello|hi)(?: there)?|(?:if you don't mind|please help me with this(?: question)?)))\s*(?:[:,]|\xe2\x80\x94)\s+([^\n]+)$)",
        std::regex::icase | std::regex::ECMAScript);
    std::smatch m;
    if (!std::regex_match(trimmed, m, kPrefix)) return std::nullopt;
    return std::make_pair(ascii_lower(m[1].str()), m[2].str());
}

std::set<std::string> router_text_span_features(std::string_view clause) {
    static const std::unordered_set<std::string> kFunctionWords = {
        "a",     "an",    "the",   "this", "these", "that", "those", "some", "any",  "both",
        "your",  "our",   "my",    "their", "its",  "it",   "them",  "me",   "us",   "of",
        "for",   "in",    "with",  "from", "at",    "on",   "to",    "as",   "by",   "into",
        "per",   "is",    "are",   "was",  "were",  "be",   "been",  "will", "would", "has",
        "have",  "had",   "can",   "could", "do",   "does", "did",   "s",    "please"};

    std::string low = ascii_lower(clause);
    std::vector<std::string> words;
    size_t i = 0, n = low.size();
    while (i < n) {
        if (low[i] >= 'a' && low[i] <= 'z') {
            size_t st = i;
            while (i < n && low[i] >= 'a' && low[i] <= 'z') ++i;
            std::string w = low.substr(st, i - st);
            if (!kFunctionWords.count(w)) {
                auto ends = [&](std::string_view suf) {
                    return w.size() >= suf.size() &&
                           w.compare(w.size() - suf.size(), suf.size(), suf) == 0;
                };
                if (w.size() > 4 && ends("s") && !ends("ss") && !ends("us") && !ends("is")) {
                    w.pop_back();
                }
                words.push_back(std::move(w));
            }
        } else if (is_ascii_digit(low[i])) {
            while (i < n && is_ascii_digit(low[i])) ++i;
            if (i + 1 < n && low[i] == '.' && is_ascii_digit(low[i + 1])) {
                ++i;
                while (i < n && is_ascii_digit(low[i])) ++i;
            }
            words.emplace_back("#");
        } else {
            ++i;
        }
    }

    std::set<std::string> res;
    if (words.empty()) return res;
    for (const auto &w : words) res.insert(w);
    for (size_t k = 0; k + 1 < words.size(); ++k) {
        res.insert(words[k] + " " + words[k + 1]);
    }
    res.insert("^" + words[0]);
    if (words.size() > 1) res.insert("^" + words[0] + " " + words[1]);
    return res;
}

std::vector<std::string> router_text_signatures(std::string_view text) {
    auto feats = router_text_span_features(text);
    feats.erase("#");
    std::vector<std::string> out(feats.begin(), feats.end());
    if (out.size() > 80) out.resize(80);
    return out;
}

json router_text_load_active_model(const std::filesystem::path &store_path) {
    try {
        if (!router_teaching_enabled(store_path)) return empty_router_model();
        return load_router_bank_file(store_path);
    } catch (const std::exception &exc) {
        json m = empty_router_model();
        m["error"] = exc.what();
        return m;
    }
}

std::optional<json> router_text_nomination_cpp(const std::string &prompt, const json &rules) {
    if (!rules.is_array()) return std::nullopt;
    auto sigs = router_text_signatures(prompt);
    std::unordered_set<std::string> terms(sigs.begin(), sigs.end());
    std::map<std::string, double> scores;

    for (const auto &rule : rules) {
        if (!rule.is_object() || rule.value("schema", "") != kRouterTextVersion ||
            rule.value("use", "") != "nomination") {
            continue;
        }
        if (!rule.contains("label") || !rule["label"].is_string() ||
            !rule.contains("features") || !rule["features"].is_array() ||
            rule["features"].empty()) {
            continue;
        }
        bool all_str = true;
        std::unordered_set<std::string> observed;
        for (const auto &f : rule["features"]) {
            if (!f.is_string()) {
                all_str = false;
                break;
            }
            observed.insert(f.get<std::string>());
        }
        if (!all_str || observed.empty()) continue;

        size_t inter = 0;
        for (const auto &t : terms) {
            if (observed.count(t)) ++inter;
        }
        size_t uni = terms.size() + observed.size() - inter;
        double score = static_cast<double>(inter) / static_cast<double>(std::max<size_t>(1, uni));
        std::string lbl = rule["label"].get<std::string>();
        auto it = scores.find(lbl);
        if (it == scores.end() || score > it->second) scores[lbl] = score;
    }

    std::vector<std::pair<std::string, double>> ranks(scores.begin(), scores.end());
    std::stable_sort(ranks.begin(), ranks.end(),
                     [](const auto &a, const auto &b) { return a.second > b.second; });
    if (ranks.empty() || ranks[0].second < 0.65 ||
        (ranks.size() > 1 && ranks[0].second - ranks[1].second < 0.15)) {
        return std::nullopt;
    }
    return json{{"domain", ranks[0].first},
                {"score", round_n(ranks[0].second, 3)},
                {"authority", "candidate only"}};
}

std::optional<std::pair<json, json>> router_text_serve_cpp(
    const std::string &store_path, const json *override_model, const std::string &prompt,
    const ParsedInstant &reference, const std::string &default_zone) {
    auto wrapped = router_text_frame_cpp(prompt);
    if (!wrapped) return std::nullopt;
    const auto &[cue, inner] = *wrapped;

    json release = override_model ? *override_model : router_text_load_active_model(store_path);
    if (!release.is_object() || !release.contains("rules") || !release["rules"].is_array()) {
        return std::nullopt;
    }

    std::vector<json> rules;
    for (const auto &r : release["rules"]) {
        if (!r.is_object() || r.value("schema", "") != kRouterTextVersion ||
            r.value("use", "") != "intro" || r.value("prefix", "") != cue) {
            continue;
        }
        if (!r.contains("label") || !r["label"].is_string()) continue;
        std::string lbl = r["label"].get<std::string>();
        if (intro_domains().count(lbl)) rules.push_back(r);
    }
    if (rules.empty()) return std::nullopt;

    if (!is_previewable_core(inner)) return std::nullopt;

    json run;
    try {
        ScopedRouterProbing guard(true);
        ParsedInstant ref_copy = reference;
        json sub_opts = {{"instant", ref_copy.iso_utc()},
                         {"default_zone", default_zone},
                         {"save", false},
                         {"read_only", true}};
        run = engine_ask_cpp(store_path, inner, sub_opts, nullptr, nullptr, nullptr, nullptr);
    } catch (const NeedsTeacherError &) {
        return std::nullopt;
    } catch (...) {
        return std::nullopt;
    }

    if (!run.is_object()) return std::nullopt;
    json gate = (run.contains("admission") && run["admission"].is_object()) ? run["admission"]
                                                                            : json::object();
    json ctx;
    if (gate.contains("contract") && gate["contract"].is_object()) ctx = gate["contract"];
    else if (gate.contains("context") && gate["context"].is_object()) ctx = gate["context"];
    else return std::nullopt;

    if (run.value("route", "") != "moc" || !run.value("accepted", false) ||
        gate.value("decision", "") != "hit" ||
        (run.contains("foreground_teacher_calls") && !run["foreground_teacher_calls"].empty()) ||
        !run.contains("answer") || !run["answer"].is_string() ||
        run["answer"].get<std::string>().empty() ||
        !run.contains("prompt_rows") || !run["prompt_rows"].is_number_integer() ||
        run["prompt_rows"].get<int64_t>() != 0 ||
        !run.contains("decode_rows") || !run["decode_rows"].is_number_integer() ||
        run["decode_rows"].get<int64_t>() != 0) {
        return std::nullopt;
    }

    std::string domain = ctx.value("domain", "");
    std::string identity = contract_id_cpp(ctx);
    bool authorized = false;
    for (const auto &r : rules) {
        std::string lbl = r["label"].get<std::string>();
        if (lbl == domain &&
            (!measured_domains().count(lbl) || r.value("scope_contract", "") == identity)) {
            authorized = true;
            break;
        }
    }
    if (!authorized) return std::nullopt;

    json proof = {{"prefix", cue},
                  {"inner_request", inner},
                  {"domain", domain},
                  {"contract_id", identity},
                  {"generation", release.value("generation", json(nullptr))},
                  {"source", "verified offline teacher feedback"}};
    return std::make_pair(std::move(run), std::move(proof));
}

bool router_text_enqueue_feedback(const std::filesystem::path &store_path,
                                  const std::string &prompt, const json &run, json &out_decision) {
    std::string mode = router_teaching_mode(store_path);
    if (mode == "off") {
        out_decision = {{"decision", "disabled"}};
        return true;
    }
    if (!run.contains("native") || !run["native"].is_object()) {
        out_decision = {{"decision", "skipped"}, {"reason", "No ordinary fallback receipt"}};
        return true;
    }
    const json &native = run["native"];
    std::string nroute = native.value("route", "");
    std::string nid = native.value("id", "");
    if ((nroute != "inkling" && nroute != "teacher") || nid.empty() ||
        anpm_teacher_valid_meter(native.dump().c_str()) != 1) {
        out_decision = {{"decision", "skipped"}, {"reason", "No ordinary fallback receipt"}};
        return true;
    }
    std::string route = run.value("route", "");
    bool confirmed_failure = (route == "error" && run.value("direct_teacher_observed", false));
    std::string run_mode = run.value("mode", "");
    if ((route != "inkling" && route != "teacher" && route != "hybrid" && !confirmed_failure) ||
        run_mode == "inkling-only" || run_mode == "control" || run_mode == "bypass" ||
        run_mode == "anpm-only") {
        out_decision = {{"decision", "skipped"}, {"reason", "No ordinary fallback receipt"}};
        return true;
    }
    if (trim_ws(prompt).empty()) {
        throw std::invalid_argument("Missing original request");
    }

    json item = {{"kind", "request"},
                 {"execution_status", route},
                 {"curriculum", nullptr},
                 {"prompt", prompt},
                 {"reference", run.value("instant", json(nullptr))},
                 {"default_zone", run.value("default_zone", json(nullptr))},
                 {"image_present", run.value("image_present", false)},
                 {"admission", run.value("admission", json::object())},
                 {"reason", run.value("reason", json(nullptr))},
                 {"bindings", run.value("bindings", json::object())},
                 {"variant", run.value("variant", json(nullptr))},
                 {"count_scope_nomination", run.value("count_scope_nomination", json(nullptr))},
                 {"concept", json::object()},
                 {"request_id", run.value("id", json(nullptr))},
                 {"teacher_id", nid},
                 {"teacher_provider", native.value("teacher_provider", "Inkling 2 Mini")},
                 {"teacher_adapter", native.value("teacher_adapter", "native")},
                 {"teacher_answer", native.value("answer", "")},
                 {"teacher_finish", native.value("finish_reason", json(nullptr))},
                 {"prompt_positions", native.value("prompt_rows", json(nullptr))},
                 {"decode_positions", native.value("decode_rows", json(nullptr))}};
    if (native.contains("usage")) item["usage"] = native["usage"];
    if (native.contains("teacher_identity")) item["teacher_identity"] = native["teacher_identity"];

    std::string key_in = std::string("request") + '\0' + nid;
    std::string key = sha256_hex(key_in.data(), key_in.size());

    auto root = expand_resolve_path(store_path.string()) / kRouterFolder;
    ensure_dir(root);
    FileLock lk;
    lk.acquire(root / "mail.lock", true);

    auto pending = root / "pending" / (key + ".json");
    auto done = root / "done" / (key + ".json");
    std::optional<json> existing;
    for (const auto &cand : {pending, done}) {
        struct stat st {};
        if (::stat(cand.c_str(), &st) == 0) {
            Bytes b = read_file_bytes(cand);
            existing = json::parse(b.begin(), b.end());
            break;
        }
    }
    bool dup = existing.has_value();
    if (dup) {
        for (const char *k : {"kind", "prompt", "teacher_id", "teacher_answer",
                              "teacher_module_sha256"}) {
            json ev = existing->contains(k) ? (*existing)[k] : json(nullptr);
            json iv = item.contains(k) ? item[k] : json(nullptr);
            if (ev != iv) {
                throw std::invalid_argument(
                    "Conflicting fallback observations claim the same teacher request ID");
            }
        }
    } else {
        item["id"] = key;
        item["created_at"] =
            static_cast<double>(std::chrono::duration_cast<std::chrono::microseconds>(
                                    std::chrono::system_clock::now().time_since_epoch())
                                    .count()) /
            1e6;
        item["attempts"] = 0;
        ensure_dir(pending.parent_path());
        write_durable_json(pending, item);
    }
    out_decision = {{"decision", dup ? "duplicate" : "queued"}, {"id", key}, {"work_id", key}};
    return true;
}

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Router Text
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

int anpm_router_text_frame(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) {
            set_error("Null argument to anpm_router_text_frame");
            return -1;
        }
        auto fr = router_text_frame_cpp(prompt);
        if (!fr) return 0;
        *json_out = dup_string(json{{"prefix", fr->first}, {"core", fr->second}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_router_text_serve(const char *store_path, const char *prompt,
                           const char *reference_iso, const char *default_zone,
                           char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt || !json_out) {
            set_error("Null argument to anpm_router_text_serve");
            return -1;
        }
        std::string sp(store_path);
        std::optional<json> override_model;
        std::string trimmed = trim_ws(sp);
        if (!trimmed.empty() && trimmed[0] == '{') {
            json obj = json::parse(trimmed);
            sp = obj.at("store").get<std::string>();
            if (obj.contains("model")) override_model = obj["model"];
        }
        std::optional<std::string> ref_opt;
        if (reference_iso && *reference_iso) ref_opt = std::string(reference_iso);
        ParsedInstant reference = parse_clock_value(ref_opt);
        std::string zone = (default_zone && *default_zone) ? std::string(default_zone) : "Asia/Tokyo";
        validate_iana_zone(zone);

        auto res = router_text_serve_cpp(sp, override_model ? &(*override_model) : nullptr, prompt,
                                         reference, zone);
        if (!res) return 0;
        *json_out = dup_string(json{{"run", res->first}, {"proof", res->second}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_router_text_nomination(const char *prompt, const char *rules_or_store_json,
                                char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !rules_or_store_json || !json_out) {
            set_error("Null argument to anpm_router_text_nomination");
            return -1;
        }
        std::string trimmed = trim_ws(rules_or_store_json);
        json rules = json::array();
        if (trimmed.empty() || trimmed == "null") {
            return 0;
        } else if (trimmed[0] == '[') {
            rules = json::parse(trimmed);
        } else if (trimmed[0] == '{') {
            json obj = json::parse(trimmed);
            if (obj.contains("rules") && obj["rules"].is_array()) {
                rules = obj["rules"];
            } else {
                return 0;
            }
        } else {
            json model = router_text_load_active_model(trimmed);
            if (model.contains("rules") && model["rules"].is_array()) rules = model["rules"];
        }
        auto nom = router_text_nomination_cpp(prompt, rules);
        if (!nom) return 0;
        *json_out = dup_string(nom->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
