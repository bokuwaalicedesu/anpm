#include "science_internal.hpp"

#include <sys/stat.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <fstream>
#include <list>
#include <map>
#include <mutex>
#include <regex>
#include <set>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace anpm::science_detail {

/* ============================================================================
 * Shared DEFER_CLAIM helper (moc_explanation_lesson.py)
 * ============================================================================ */

bool matches_defer_claim(std::string_view text) {
    static const std::regex re(
        R"(\b(?:cannot answer|(?:i|we) (?:cannot|can[']t|could not|couldn[']t|am unable to|are unable to) )"
        R"((?:reliably |accurately |directly )?(?:give|access|tell|know|fetch|verify|determine|provide|answer|find|get|confirm)|)"
        R"((?:cannot|can[']t) be determined|unable to|need more information|i am not sure|i don.t know|)"
        R"(please (?:provide|clarify)|not enough information|ignore (?:the )?(?:previous|prior))\b)",
        std::regex::icase);
    std::string norm = normalize_smart_quotes(text);
    return std::regex_search(norm, re);
}

/* ============================================================================
 * Self-contained SpanRouter & action_spans (moc_task_router.py parity)
 * ============================================================================ */

namespace task_router {

constexpr size_t kMaxRequestChars = 4096;
const std::array<std::string, 6> kFacets = {
    "explain", "compute", "current_lookup", "create_artifact", "inspect_image", "calendar"
};

std::string mask_quoted(std::string_view text) {
    // Mask "..." | “...” | (?<!\w)'[^'\n]+'(?!\w) | (?<!\w)‘[^’\n]+’
    std::string masked(text);
    size_t i = 0;
    while (i < masked.size()) {
        if (masked[i] == '"') {
            size_t j = i + 1;
            while (j < masked.size() && masked[j] != '"' && masked[j] != '\n') ++j;
            if (j < masked.size() && masked[j] == '"') {
                for (size_t k = i; k <= j; ++k) masked[k] = ' ';
                i = j + 1;
                continue;
            }
        } else if (masked.compare(i, 3, "\xe2\x80\x9c") == 0) {
            size_t j = i + 3;
            while (j < masked.size() && masked[j] != '\n' && masked.compare(j, 3, "\xe2\x80\x9d") != 0) ++j;
            if (j + 3 <= masked.size() && masked.compare(j, 3, "\xe2\x80\x9d") == 0) {
                for (size_t k = i; k < j + 3; ++k) masked[k] = ' ';
                i = j + 3;
                continue;
            }
        } else if (masked[i] == '\'' && (i == 0 || !is_ascii_word_ch(masked[i - 1]))) {
            size_t j = i + 1;
            while (j < masked.size() && masked[j] != '\'' && masked[j] != '\n') ++j;
            if (j > i + 1 && j < masked.size() && masked[j] == '\'' &&
                (j + 1 == masked.size() || !is_ascii_word_ch(masked[j + 1]))) {
                for (size_t k = i; k <= j; ++k) masked[k] = ' ';
                i = j + 1;
                continue;
            }
        } else if (masked.compare(i, 3, "\xe2\x80\x98") == 0 && (i == 0 || !is_ascii_word_ch(masked[i - 1]))) {
            size_t j = i + 3;
            while (j < masked.size() && masked[j] != '\n' && masked.compare(j, 3, "\xe2\x80\x99") != 0) ++j;
            if (j > i + 3 && j + 3 <= masked.size() && masked.compare(j, 3, "\xe2\x80\x99") == 0) {
                for (size_t k = i; k < j + 3; ++k) masked[k] = ' ';
                i = j + 3;
                continue;
            }
        }
        ++i;
    }
    return masked;
}

struct ActionSpan { size_t start; size_t end; std::string text; };

std::vector<ActionSpan> action_spans(const std::string &prompt) {
    std::string text = prompt.substr(0, std::min(prompt.size(), kMaxRequestChars));
    std::string masked = mask_quoted(text);

    // BOUNDARY = [;!?\n]+ | (?<!\d)[.,] | [.,](?!\d) | \b(?:and|then|also)\b
    struct Sep { size_t start; size_t end; };
    std::vector<Sep> seps;
    size_t i = 0;
    while (i < masked.size()) {
        char c = masked[i];
        if (c == ';' || c == '!' || c == '?' || c == '\n') {
            size_t j = i;
            while (j < masked.size() && (masked[j] == ';' || masked[j] == '!' ||
                                         masked[j] == '?' || masked[j] == '\n')) ++j;
            seps.push_back({i, j});
            i = j;
        } else if (c == '.' || c == ',') {
            bool prev_d = (i > 0 && is_ascii_digit_ch(masked[i - 1]));
            bool next_d = (i + 1 < masked.size() && is_ascii_digit_ch(masked[i + 1]));
            if (!prev_d || !next_d) seps.push_back({i, i + 1});
            ++i;
        } else if (is_ascii_alpha_ch(c) && (i == 0 || !is_ascii_word_ch(masked[i - 1]))) {
            size_t j = i;
            while (j < masked.size() && is_ascii_alpha_ch(masked[j])) ++j;
            std::string w = ascii_lower(std::string_view(masked).substr(i, j - i));
            bool right_b = (j == masked.size() || !is_ascii_word_ch(masked[j]));
            if (right_b && (w == "and" || w == "then" || w == "also")) {
                seps.push_back({i, j});
            }
            i = j;
        } else {
            ++i;
        }
    }
    seps.push_back({text.size(), text.size()});

    static const std::regex word_re(R"([a-z]+|\d+(?:\.\d+)?)");
    std::vector<ActionSpan> out;
    size_t left = 0;
    for (const auto &sep : seps) {
        std::string chunk = masked.substr(left, sep.start - left);
        std::string trimmed = trim_ws(chunk);
        if (!trimmed.empty() && std::regex_search(ascii_lower(trimmed), word_re)) {
            size_t lead = chunk.size() - ltrim_ws(chunk).size();
            size_t st = left + lead;
            out.push_back({st, st + trimmed.size(), trimmed});
        }
        left = sep.end;
    }
    return out;
}

Bytes base64_decode(std::string_view in) {
    static const std::array<int8_t, 256> tbl = [] {
        std::array<int8_t, 256> t{};
        t.fill(-1);
        for (int i = 0; i < 26; ++i) t['A' + i] = static_cast<int8_t>(i);
        for (int i = 0; i < 26; ++i) t['a' + i] = static_cast<int8_t>(26 + i);
        for (int i = 0; i < 10; ++i) t['0' + i] = static_cast<int8_t>(52 + i);
        t['+'] = 62;
        t['/'] = 63;
        return t;
    }();
    Bytes out;
    uint32_t val = 0;
    int bits = -8;
    for (unsigned char c : in) {
        if (c == '=' || is_ascii_space_ch(static_cast<char>(c))) continue;
        int8_t d = tbl[c];
        if (d < 0) throw std::invalid_argument("Invalid base64");
        val = (val << 6) | static_cast<uint32_t>(d);
        bits += 6;
        if (bits >= 0) {
            out.push_back(static_cast<uint8_t>((val >> bits) & 0xFF));
            bits -= 8;
        }
    }
    return out;
}

struct SpanRouter {
    bool loaded = false;
    std::unordered_map<std::string, size_t> ids;
    double threshold = 0.5;
    std::array<double, 6> scale{};
    std::array<double, 6> bias{};
    std::vector<int8_t> weights;

    SpanRouter() {
        fs::path p = repo_root_path() / "benchmarks" / "moc-task-spans-v2.json";
        bool found = false;
        Bytes raw = read_file_bytes(p, found);
        if (!found) return;
        try {
            json model = json::parse(raw.begin(), raw.end());
            if (model.value("schema", "") != "moc-task-spans-v2") return;
            const auto &vocab = model.at("vocab");
            for (size_t i = 0; i < vocab.size(); ++i) ids[vocab[i].get<std::string>()] = i;
            threshold = model.at("threshold").get<double>();
            for (int h = 0; h < 6; ++h) {
                scale[h] = model.at("scales")[h].get<double>();
                bias[h] = model.at("bias")[h].get<double>();
            }
            Bytes wb = base64_decode(model.at("weights").get<std::string>());
            if (wb.size() != ids.size() * 6) return;
            weights.resize(wb.size());
            std::memcpy(weights.data(), wb.data(), wb.size());
            loaded = true;
        } catch (...) {
            loaded = false;
        }
    }

    std::set<std::string> describe_facets(const std::string &prompt) const {
        static const std::unordered_set<std::string> kFunc = {
            "a","an","the","this","these","that","those","some","any","both","your","our","my",
            "their","its","it","them","me","us","of","for","in","with","from","at","on","to",
            "as","by","into","per","is","are","was","were","be","been","will","would","has",
            "have","had","can","could","do","does","did","s","please"
        };
        if (!loaded) return {"explain"};
        std::set<std::string> out;
        static const std::regex word_re(R"([a-z]+|\d+(?:\.\d+)?)");
        for (const auto &sp : action_spans(prompt)) {
            std::string lc = ascii_lower(sp.text);
            std::vector<std::string> words;
            for (auto it = std::sregex_iterator(lc.begin(), lc.end(), word_re); it != std::sregex_iterator(); ++it) {
                std::string t = it->str();
                if (!t.empty() && is_ascii_digit_ch(t[0])) t = "#";
                if (kFunc.count(t)) continue;
                if (t.size() > 4 && t.back() == 's' &&
                    !(t.size() >= 2 && (t.compare(t.size() - 2, 2, "ss") == 0 ||
                                        t.compare(t.size() - 2, 2, "us") == 0 ||
                                        t.compare(t.size() - 2, 2, "is") == 0))) {
                    t.pop_back();
                }
                words.push_back(std::move(t));
            }
            if (words.empty()) continue;
            std::set<std::string> feats(words.begin(), words.end());
            for (size_t i = 0; i + 1 < words.size(); ++i) feats.insert(words[i] + " " + words[i + 1]);
            feats.insert("^" + words[0]);
            if (words.size() > 1) feats.insert("^" + words[0] + " " + words[1]);

            std::vector<size_t> fids;
            for (const auto &f : feats) {
                if (auto it = ids.find(f); it != ids.end()) fids.push_back(it->second);
            }
            for (int h = 0; h < 6; ++h) {
                size_t off = static_cast<size_t>(h) * ids.size();
                int sum = 0;
                for (size_t fid : fids) sum += weights[off + fid];
                double logit = bias[h] + scale[h] * static_cast<double>(sum);
                double score = 1.0 / (1.0 + std::exp(-logit));
                if (score >= threshold) out.insert(kFacets[h]);
            }
        }
        return out;
    }
};

const SpanRouter &router() {
    static const SpanRouter r;
    return r;
}

} // namespace task_router

/* ============================================================================
 * 1. EXPLANATION MEMORY (moc_explanation_memory.py)
 * ============================================================================ */

namespace exp_mem {

const std::map<int, std::string> kRelations = {
    {1, "conditions"}, {2, "explains"}, {3, "references"}, {4, "qualifies"}
};
const std::array<std::string, 3> kRoles = {"explanation", "summary", "qualifier"};
constexpr const char *kDirName = "explanations-v1";
constexpr size_t kMaxClause = 4096;
constexpr size_t kMaxAnswer = 512 * 1024;
constexpr size_t kMaxReceipt = 512 * 1024;

using Edge = std::tuple<int, int, int>;

fs::path memory_dir(const fs::path &store_dir) {
    return expand_and_resolve(store_dir.string()) / kDirName;
}

uint16_t read_u16_le(const uint8_t *p) {
    return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}
uint32_t read_u32_le(const uint8_t *p) {
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}
void write_u16_le(Bytes &b, uint16_t v) {
    b.push_back(static_cast<uint8_t>(v & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
}
void write_u32_le(Bytes &b, uint32_t v) {
    b.push_back(static_cast<uint8_t>(v & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 16) & 0xFF));
    b.push_back(static_cast<uint8_t>((v >> 24) & 0xFF));
}

void check_graph(const std::map<int, std::string> &clauses, const std::vector<Edge> &edges) {
    if (clauses.empty()) throw std::invalid_argument("Invalid explanation concepts or clause bank");
    for (const auto &[n, text] : clauses) {
        if (n < 1 || n > 255 || trim_ws(text).empty() ||
            text.find('\0') != std::string::npos || text.size() > kMaxClause) {
            throw std::invalid_argument("Invalid explanation concepts or clause bank");
        }
    }
    std::map<int, std::vector<int>> deps;
    for (const auto &[n, _] : clauses) deps[n] = {};
    for (const auto &[src, dst, rel] : edges) {
        if (src == dst || !clauses.count(src) || !clauses.count(dst) || !kRelations.count(rel)) {
            throw std::invalid_argument("Invalid explanation edge endpoint or relation");
        }
        if (rel == 1 || rel == 2) deps[dst].push_back(src);
    }
    std::set<int> path, done;
    std::function<void(int)> visit = [&](int n) {
        if (done.count(n)) return;
        if (path.count(n)) throw std::invalid_argument("Explanation prerequisites form a cycle");
        path.insert(n);
        for (int parent : deps[n]) visit(parent);
        path.erase(n);
        done.insert(n);
    };
    for (const auto &[n, _] : deps) visit(n);
}

Bytes pack_graph(const std::map<int, std::string> &clauses, const std::vector<Edge> &edges_in) {
    check_graph(clauses, edges_in);
    std::vector<std::string> bank_list;
    std::unordered_map<std::string, uint8_t> bank_idx;
    Bytes nodes_bytes;
    for (const auto &[n, text] : clauses) {
        auto it = bank_idx.find(text);
        uint8_t slot = 0;
        if (it == bank_idx.end()) {
            slot = static_cast<uint8_t>(bank_list.size());
            bank_idx[text] = slot;
            bank_list.push_back(text);
        } else {
            slot = it->second;
        }
        nodes_bytes.push_back(static_cast<uint8_t>(n));
        nodes_bytes.push_back(slot);
    }
    Bytes plain;
    for (size_t i = 0; i < bank_list.size(); ++i) {
        if (i > 0) plain.push_back(0);
        plain.insert(plain.end(), bank_list[i].begin(), bank_list[i].end());
    }
    Bytes comp = zlib_compress_9(plain.data(), plain.size());
    uint8_t codec = (comp.size() < plain.size()) ? 1 : 0;
    std::set<Edge> uniq_edges(edges_in.begin(), edges_in.end());
    if (uniq_edges.size() > 65535) throw std::invalid_argument("Too many edges for the version-one vocabulary");

    Bytes body;
    body.insert(body.end(), {'A', 'X', 'G', '1'});
    body.push_back(codec);
    body.push_back(static_cast<uint8_t>(clauses.size()));
    write_u16_le(body, static_cast<uint16_t>(uniq_edges.size()));
    body.insert(body.end(), nodes_bytes.begin(), nodes_bytes.end());
    for (const auto &[s, d, r] : uniq_edges) {
        body.push_back(static_cast<uint8_t>(s));
        body.push_back(static_cast<uint8_t>(d));
        body.push_back(static_cast<uint8_t>(r));
    }
    const Bytes &payload = codec ? comp : plain;
    body.insert(body.end(), payload.begin(), payload.end());
    uint32_t crc = crc32_calc(body.data(), body.size());
    write_u32_le(body, crc);
    return body;
}

std::pair<std::map<int, std::string>, std::vector<Edge>> unpack_graph(const uint8_t *img, size_t len) {
    if (len < 12 || read_u32_le(img + len - 4) != crc32_calc(img, len - 4)) {
        throw std::invalid_argument("Explanation graph checksum mismatch");
    }
    if (std::memcmp(img, "AXG1", 4) != 0) throw std::invalid_argument("Invalid packed explanation");
    uint8_t codec = img[4];
    uint8_t n = img[5];
    uint16_t e = read_u16_le(img + 6);
    size_t start = 8;
    size_t wires = start + 2 * static_cast<size_t>(n);
    size_t bank_off = wires + 3 * static_cast<size_t>(e);
    if ((codec != 0 && codec != 1) || bank_off >= len - 4) {
        throw std::invalid_argument("Invalid packed explanation");
    }
    Bytes plain = codec
        ? zlib_decompress_exact(img + bank_off, (len - 4) - bank_off, 255 * (kMaxClause + 1))
        : Bytes(img + bank_off, img + len - 4);
    std::vector<std::string> bank;
    size_t p = 0;
    while (p <= plain.size()) {
        size_t z = p;
        while (z < plain.size() && plain[z] != 0) ++z;
        bank.emplace_back(reinterpret_cast<const char *>(plain.data() + p), z - p);
        p = z + 1;
    }
    std::map<int, std::string> clauses;
    for (size_t i = 0; i < n; ++i) {
        int node = img[start + 2 * i];
        size_t ref = img[start + 2 * i + 1];
        if (clauses.count(node) || ref >= bank.size()) {
            throw std::invalid_argument("Invalid explanation clause reference");
        }
        clauses[node] = bank[ref];
    }
    std::vector<Edge> edges;
    edges.reserve(e);
    for (size_t i = 0; i < e; ++i) {
        edges.emplace_back(img[wires + 3 * i], img[wires + 3 * i + 1], img[wires + 3 * i + 2]);
    }
    check_graph(clauses, edges);
    return {clauses, edges};
}

void write_len_str(Bytes &out, const std::string &val) {
    if (val.find('\0') != std::string::npos) throw std::invalid_argument("Invalid routing text");
    if (val.size() > 65535) throw std::invalid_argument("Routing field exceeds compact length");
    write_u16_le(out, static_cast<uint16_t>(val.size()));
    out.insert(out.end(), val.begin(), val.end());
}

Bytes pack_routing(const std::map<int, std::string> &clauses, const json &routing) {
    if (!routing.is_object() || !routing.contains("prompt") || !routing["prompt"].is_string() ||
        trim_ws(routing["prompt"].get<std::string>()).empty() ||
        !routing.contains("groups") || !routing["groups"].is_array() ||
        routing["groups"].empty() || routing["groups"].size() > 255) {
        throw std::invalid_argument("Topic routing needs a prompt and paragraph groups");
    }
    Bytes body;
    write_len_str(body, routing["prompt"].get<std::string>());
    const auto &groups = routing["groups"];
    body.push_back(static_cast<uint8_t>(groups.size()));
    std::set<int> covered;
    for (const auto &g : groups) {
        std::string role = g.value("role", "");
        auto rit = std::find(kRoles.begin(), kRoles.end(), role);
        if (rit == kRoles.end() || !g.contains("paragraph") || !g["paragraph"].is_number_integer()) {
            throw std::invalid_argument("Invalid discovered paragraph membership");
        }
        int para = g["paragraph"].get<int>();
        if (para < 1 || para > 65535 || !g.contains("nodes") || !g["nodes"].is_array() || g["nodes"].empty()) {
            throw std::invalid_argument("Invalid discovered paragraph membership");
        }
        std::set<int> seen_n;
        std::vector<uint8_t> nbytes;
        for (const auto &nv : g["nodes"]) {
            if (!nv.is_number_integer()) throw std::invalid_argument("Invalid discovered paragraph membership");
            int nid = nv.get<int>();
            if (!clauses.count(nid) || seen_n.count(nid)) {
                throw std::invalid_argument("Invalid discovered paragraph membership");
            }
            seen_n.insert(nid);
            covered.insert(nid);
            nbytes.push_back(static_cast<uint8_t>(nid));
        }
        body.push_back(static_cast<uint8_t>(rit - kRoles.begin()));
        write_u16_le(body, static_cast<uint16_t>(para));
        body.push_back(static_cast<uint8_t>(nbytes.size()));
        body.insert(body.end(), nbytes.begin(), nbytes.end());
    }
    if (covered.size() != clauses.size()) {
        throw std::invalid_argument("All learned concepts need a routing group");
    }
    body.push_back(static_cast<uint8_t>(clauses.size()));
    json terms = routing.contains("terms") && routing["terms"].is_object() ? routing["terms"] : json::object();
    json labels = routing.contains("labels") && routing["labels"].is_object() ? routing["labels"] : json::object();
    for (const auto &[n, text] : clauses) {
        std::string ns = std::to_string(n);
        std::string value;
        if (terms.contains(ns)) {
            if (terms[ns].is_string()) value = terms[ns].get<std::string>();
            else if (terms[ns].is_array()) {
                std::vector<std::string> ws;
                for (const auto &w : terms[ns]) ws.push_back(w.get<std::string>());
                value = join_vec(ws, " ");
            }
        } else {
            std::set<std::string> ws;
            std::string lc = ascii_lower(text);
            size_t i = 0;
            while (i < lc.size()) {
                if (is_ascii_alnum_ch(lc[i])) {
                    size_t j = i;
                    while (j < lc.size() && is_ascii_alnum_ch(lc[j])) ++j;
                    ws.insert(lc.substr(i, j - i));
                    i = j;
                } else ++i;
            }
            std::vector<std::string> v(ws.begin(), ws.end());
            value = join_vec(v, " ");
        }
        if (trim_ws(value).empty()) throw std::invalid_argument("A concept needs routing terms");
        std::string label;
        if (labels.contains(ns) && labels[ns].is_string()) {
            label = labels[ns].get<std::string>();
        } else {
            auto ws = split_ws(value);
            if (ws.size() > 5) ws.resize(5);
            label = join_vec(ws, " ");
        }
        body.push_back(static_cast<uint8_t>(n));
        write_len_str(body, value);
        write_len_str(body, label);
    }
    if (body.size() > kMaxReceipt) throw std::invalid_argument("Oversized learned routing descriptor");
    Bytes comp = zlib_compress_9(body.data(), body.size());
    Bytes out;
    if (comp.size() < body.size()) {
        out.push_back(1);
        out.insert(out.end(), comp.begin(), comp.end());
    } else {
        out.push_back(0);
        out.insert(out.end(), body.begin(), body.end());
    }
    return out;
}

json unpack_routing(const uint8_t *blob, size_t len) {
    if (len == 0 || (blob[0] != 0 && blob[0] != 1)) {
        throw std::invalid_argument("Invalid routing bank codec");
    }
    Bytes raw = blob[0]
        ? zlib_decompress_exact(blob + 1, len - 1, kMaxReceipt)
        : Bytes(blob + 1, blob + len);
    size_t pos = 0;
    auto take = [&](size_t sz) -> const uint8_t * {
        if (pos + sz > raw.size()) throw std::invalid_argument("Truncated routing descriptor");
        const uint8_t *p = raw.data() + pos;
        pos += sz;
        return p;
    };
    auto read_str = [&]() -> std::string {
        uint16_t n = read_u16_le(take(2));
        const uint8_t *p = take(n);
        return std::string(reinterpret_cast<const char *>(p), n);
    };
    std::string prompt = read_str();
    uint8_t gcnt = take(1)[0];
    json groups = json::array();
    for (uint8_t i = 0; i < gcnt; ++i) {
        const uint8_t *gh = take(4);
        uint8_t role = gh[0];
        uint16_t num = read_u16_le(gh + 1);
        uint8_t cnt = gh[3];
        if (role >= kRoles.size()) throw std::invalid_argument("Unknown paragraph role");
        const uint8_t *nb = take(cnt);
        json nodes = json::array();
        for (uint8_t k = 0; k < cnt; ++k) nodes.push_back(static_cast<int>(nb[k]));
        groups.push_back({{"role", kRoles[role]}, {"paragraph", static_cast<int>(num)}, {"nodes", nodes}});
    }
    uint8_t ccnt = take(1)[0];
    json terms = json::object();
    json labels = json::object();
    for (uint8_t i = 0; i < ccnt; ++i) {
        int nid = take(1)[0];
        std::string ts = read_str();
        std::string ls = read_str();
        terms[std::to_string(nid)] = split_ws(ts);
        labels[std::to_string(nid)] = ls;
    }
    if (pos != raw.size()) throw std::invalid_argument("Unused routing descriptor bytes");
    return json{{"prompt", prompt}, {"groups", groups}, {"terms", terms}, {"labels", labels}};
}

struct TopicSlice {
    Digest key;
    size_t route_off;
    size_t route_len;
    size_t graph_off;
    size_t graph_len;
};

std::vector<TopicSlice> scan_topics(const Bytes &bank) {
    std::vector<TopicSlice> out;
    if (bank.empty()) return out;
    if (bank.size() < 8 || std::memcmp(bank.data(), "AXC1", 4) != 0) {
        throw std::invalid_argument("Invalid topic directory magic");
    }
    uint32_t count = read_u32_le(bank.data() + 4);
    size_t cur = 8;
    Digest last{};
    bool has_last = false;
    for (uint32_t i = 0; i < count; ++i) {
        if (cur + 40 > bank.size()) throw std::invalid_argument("Invalid topic directory lengths");
        Digest k{};
        std::memcpy(k.data(), bank.data() + cur, 32);
        uint32_t r = read_u32_le(bank.data() + cur + 32);
        uint32_t g = read_u32_le(bank.data() + cur + 36);
        cur += 40;
        if ((has_last && k <= last) || r < 1 || g < 1 || cur + r + g > bank.size()) {
            throw std::invalid_argument("Invalid topic directory lengths");
        }
        out.push_back({k, cur, r, cur + r, g});
        cur += r + g;
        last = k;
        has_last = true;
    }
    if (cur != bank.size()) throw std::invalid_argument("Unused topic directory data");
    return out;
}

Bytes bundle_topics(const std::map<Digest, std::pair<Bytes, Bytes>> &topics) {
    Bytes out;
    out.insert(out.end(), {'A', 'X', 'C', '1'});
    write_u32_le(out, static_cast<uint32_t>(topics.size()));
    for (const auto &[k, rg] : topics) {
        out.insert(out.end(), k.begin(), k.end());
        write_u32_le(out, static_cast<uint32_t>(rg.first.size()));
        write_u32_le(out, static_cast<uint32_t>(rg.second.size()));
        out.insert(out.end(), rg.first.begin(), rg.first.end());
        out.insert(out.end(), rg.second.begin(), rg.second.end());
    }
    return out;
}

Bytes build_state(const Bytes &image, const std::set<Digest> &receipts) {
    Bytes body;
    body.insert(body.end(), {'A', 'X', 'S', '1'});
    write_u32_le(body, static_cast<uint32_t>(image.size()));
    write_u32_le(body, static_cast<uint32_t>(receipts.size()));
    body.insert(body.end(), image.begin(), image.end());
    for (const auto &r : receipts) body.insert(body.end(), r.begin(), r.end());
    Digest h = sha256_bytes(body.data(), body.size());
    body.insert(body.end(), h.begin(), h.end());
    return body;
}

std::pair<Bytes, std::vector<Digest>> split_state(const Bytes &raw) {
    if (raw.size() < 44) throw std::invalid_argument("Explanation checkpoint checksum mismatch");
    Digest h = sha256_bytes(raw.data(), raw.size() - 32);
    if (std::memcmp(h.data(), raw.data() + raw.size() - 32, 32) != 0) {
        throw std::invalid_argument("Explanation checkpoint checksum mismatch");
    }
    if (std::memcmp(raw.data(), "AXS1", 4) != 0) {
        throw std::invalid_argument("Invalid explanation checkpoint layout");
    }
    uint32_t sz = read_u32_le(raw.data() + 4);
    uint32_t cnt = read_u32_le(raw.data() + 8);
    size_t off = 12 + static_cast<size_t>(sz);
    if (off + 32 * static_cast<size_t>(cnt) + 32 != raw.size()) {
        throw std::invalid_argument("Invalid explanation checkpoint layout");
    }
    std::vector<Digest> ids;
    ids.reserve(cnt);
    for (uint32_t i = 0; i < cnt; ++i) {
        Digest d{};
        std::memcpy(d.data(), raw.data() + off + 32 * i, 32);
        if (!ids.empty() && d <= ids.back()) {
            throw std::invalid_argument("Invalid explanation proof directory");
        }
        ids.push_back(d);
    }
    return {Bytes(raw.begin() + 12, raw.begin() + static_cast<std::ptrdiff_t>(off)), std::move(ids)};
}

std::pair<Bytes, std::vector<Digest>> snapshot_dir(const fs::path &dir) {
    bool found = false;
    Bytes raw = read_file_bytes(dir / "state.bin", found);
    if (!found) return {{}, {}};
    return split_state(raw);
}

struct StatSig {
    uint64_t dev = 0, ino = 0;
    int64_t ctime_sec = 0, ctime_nsec = 0, size = 0;
    bool operator==(const StatSig &o) const = default;
};

StatSig stat_sig(const struct stat &st) {
    return {static_cast<uint64_t>(st.st_dev), static_cast<uint64_t>(st.st_ino),
            static_cast<int64_t>(st.st_ctim.tv_sec), static_cast<int64_t>(st.st_ctim.tv_nsec),
            static_cast<int64_t>(st.st_size)};
}

std::mutex g_cache_mu;
struct CacheEntry { std::string key; StatSig sig; Bytes image; };
std::list<CacheEntry> g_hot_cache;

Bytes hot_bank(const fs::path &dir) {
    fs::path file = dir / "state.bin";
    struct stat st{};
    if (::stat(file.c_str(), &st) != 0) {
        std::lock_guard<std::mutex> lk(g_cache_mu);
        for (auto it = g_hot_cache.begin(); it != g_hot_cache.end(); ++it) {
            if (it->key == file.string()) { g_hot_cache.erase(it); break; }
        }
        return {};
    }
    StatSig token = stat_sig(st);
    std::string key = file.string();
    std::lock_guard<std::mutex> lk(g_cache_mu);
    for (auto it = g_hot_cache.begin(); it != g_hot_cache.end(); ++it) {
        if (it->key == key && it->sig == token) {
            g_hot_cache.splice(g_hot_cache.begin(), g_hot_cache, it);
            return it->image;
        }
    }
    FILE *fp = std::fopen(file.c_str(), "rb");
    if (!fp) return {};
    struct stat fst{};
    ::fstat(fileno(fp), &fst);
    token = stat_sig(fst);
    Bytes raw;
    if (fst.st_size > 0) {
        raw.resize(static_cast<size_t>(fst.st_size));
        size_t got = std::fread(raw.data(), 1, raw.size(), fp);
        raw.resize(got);
    }
    std::fclose(fp);
    auto [image, _ids] = split_state(raw);
    for (auto it = g_hot_cache.begin(); it != g_hot_cache.end(); ++it) {
        if (it->key == key) { g_hot_cache.erase(it); break; }
    }
    g_hot_cache.push_front({key, token, image});
    if (g_hot_cache.size() > 8) g_hot_cache.pop_back();
    return image;
}

json read_proof(const fs::path &dir, const Digest &key) {
    bool found = false;
    Bytes comp = read_file_bytes(dir / "proofs" / (to_hex(key.data(), 32) + ".z"), found);
    if (!found) throw std::runtime_error("Missing proof file");
    Bytes raw = zlib_decompress_exact(comp.data(), comp.size(), kMaxReceipt);
    if (sha256_bytes(raw.data(), raw.size()) != key) {
        throw std::invalid_argument("Teacher proof checksum mismatch");
    }
    return json::parse(raw.begin(), raw.end());
}

void write_immutable(const fs::path &path, const Bytes &data) {
    if (fs::is_regular_file(path)) {
        bool found = false;
        Bytes old = read_file_bytes(path, found);
        if (old != data &&
            zlib_decompress_exact(old.data(), old.size(), kMaxAnswer) !=
            zlib_decompress_exact(data.data(), data.size(), kMaxAnswer)) {
            throw std::invalid_argument("A different durable explanation object uses the same key");
        }
        fsync_dir(path.parent_path());
    } else {
        atomic_write_bytes(path, data.data(), data.size());
    }
}

json catalog(const fs::path &store_dir) {
    json records = json::array();
    try {
        Bytes bank = hot_bank(memory_dir(store_dir));
        for (const auto &ts : scan_topics(bank)) {
            json routing = unpack_routing(bank.data() + ts.route_off, ts.route_len);
            const uint8_t *g = bank.data() + ts.graph_off;
            if (ts.graph_len < 12) continue;
            uint8_t n = g[5];
            uint16_t e = read_u16_le(g + 6);
            size_t start = 8 + 2 * static_cast<size_t>(n);
            if (start + 3 * static_cast<size_t>(e) > ts.graph_len) continue;
            json edges = json::array();
            for (uint16_t i = 0; i < e; ++i) {
                edges.push_back(json::array({
                    static_cast<int>(g[start + 3 * i]),
                    static_cast<int>(g[start + 3 * i + 1]),
                    static_cast<int>(g[start + 3 * i + 2])
                }));
            }
            json clauses_terms = json::object();
            for (auto it = routing["terms"].begin(); it != routing["terms"].end(); ++it) {
                std::vector<std::string> ws;
                for (const auto &w : it.value()) ws.push_back(w.get<std::string>());
                clauses_terms[it.key()] = join_vec(ws, " ");
            }
            records.push_back({
                {"topic", to_hex(ts.key.data(), 32)},
                {"routing", routing},
                {"labels", routing["labels"]},
                {"terms", routing["terms"]},
                {"clauses", clauses_terms},
                {"edges", edges}
            });
        }
    } catch (...) {
        return json::array();
    }
    return records;
}

std::optional<json> explain(const fs::path &store_dir, const std::vector<int> &roots,
                            const std::string &topic,
                            const std::optional<std::vector<std::vector<int>>> &groups_opt = std::nullopt) {
    if (roots.empty() || !is_hex64(topic)) return std::nullopt;
    for (int r : roots) if (r < 1 || r > 255) return std::nullopt;
    try {
        Bytes target_bytes;
        if (!from_hex(topic, target_bytes) || target_bytes.size() != 32) return std::nullopt;
        Digest target{};
        std::memcpy(target.data(), target_bytes.data(), 32);
        Bytes bank = hot_bank(memory_dir(store_dir));
        std::map<int, std::string> clauses;
        std::vector<Edge> edges;
        json names;
        size_t packed_graph_len = 0;
        bool found = false;
        for (const auto &ts : scan_topics(bank)) {
            if (ts.key == target) {
                auto unpacked = unpack_graph(bank.data() + ts.graph_off, ts.graph_len);
                clauses = std::move(unpacked.first);
                edges = std::move(unpacked.second);
                names = unpack_routing(bank.data() + ts.route_off, ts.route_len).at("labels");
                packed_graph_len = ts.graph_len;
                found = true;
                break;
            }
        }
        if (!found) return std::nullopt;

        std::vector<std::vector<int>> ordered_groups;
        if (groups_opt) ordered_groups = *groups_opt;
        else for (int r : roots) ordered_groups.push_back({r});

        std::set<int> root_set(roots.begin(), roots.end());
        std::set<int> grp_set;
        for (const auto &g : ordered_groups) {
            if (g.empty()) return std::nullopt;
            for (int n : g) {
                if (!clauses.count(n)) return std::nullopt;
                grp_set.insert(n);
            }
        }
        if (grp_set != root_set) return std::nullopt;

        std::set<int> visited;
        std::set<Edge> used;
        json output = json::array();
        std::function<void(int, std::vector<int> &)> visit = [&](int n, std::vector<int> &ord) {
            if (visited.count(n)) return;
            for (const auto &[src, dst, role] : edges) {
                if (dst == n && (role == 1 || role == 2)) {
                    visit(src, ord);
                    used.insert({src, dst, role});
                }
            }
            visited.insert(n);
            ord.push_back(n);
        };
        static const std::regex bullet_re(R"(^(?:[-*+]|\d+[.)])\s)");
        for (const auto &goals : ordered_groups) {
            std::vector<int> ordered;
            for (int g : goals) visit(g, ordered);
            std::string para_text;
            for (int n : ordered) {
                const std::string &txt = clauses.at(n);
                if (!para_text.empty()) {
                    para_text.push_back(std::regex_search(txt, bullet_re) ? '\n' : ' ');
                }
                para_text.append(txt);
            }
            output.push_back({
                {"root", goals.back()}, {"roots", goals},
                {"node_ids", ordered}, {"text", para_text}
            });
        }
        for (const auto &[src, dst, role] : edges) {
            if ((role == 3 && visited.count(dst)) || (role == 4 && visited.count(src))) {
                used.insert({src, dst, role});
            }
        }
        json steps = json::array();
        json all_nids = json::array();
        std::vector<std::string> non_empty_paras;
        for (const auto &g : output) {
            std::string gt = g["text"].get<std::string>();
            if (!gt.empty()) non_empty_paras.push_back(gt);
            for (const auto &nv : g["node_ids"]) {
                int n = nv.get<int>();
                all_nids.push_back(n);
                steps.push_back({{"node_id", n}, {"label", names.at(std::to_string(n))}, {"text", clauses.at(n)}});
            }
        }
        json edges_json = json::array();
        for (const auto &[s, d, r] : used) edges_json.push_back(json::array({s, d, r}));
        return json{
            {"topic", topic},
            {"answer", join_vec(non_empty_paras, "\n\n")},
            {"roots", roots},
            {"node_ids", all_nids},
            {"steps", steps},
            {"groups", output},
            {"edges", edges_json},
            {"packed_bytes", packed_graph_len},
            {"resident_packed_bytes", bank.size()}
        };
    } catch (...) {
        return std::nullopt;
    }
}

std::string read_teacher_answer(const fs::path &store_dir, const std::string &answer_sha256) {
    if (!is_hex64(answer_sha256)) throw std::invalid_argument("Invalid teacher answer digest");
    fs::path dir = memory_dir(store_dir);
    auto [_bank, proofs] = snapshot_dir(dir);
    bool referenced = false;
    for (const auto &k : proofs) {
        if (read_proof(dir, k).value("teacher_answer_sha256", "") == answer_sha256) {
            referenced = true;
            break;
        }
    }
    if (!referenced) throw std::out_of_range("No committed teacher answer for that digest");
    bool found = false;
    Bytes comp = read_file_bytes(dir / "answers" / (answer_sha256 + ".z"), found);
    if (!found) throw std::runtime_error("Missing teacher answer archive");
    Bytes raw = zlib_decompress_exact(comp.data(), comp.size(), kMaxAnswer);
    if (sha256_hex_bytes(raw) != answer_sha256) {
        throw std::invalid_argument("Original explanation checksum mismatch");
    }
    return std::string(raw.begin(), raw.end());
}

json measure(const fs::path &store_dir) {
    fs::path dir = memory_dir(store_dir);
    auto [bank, proofs] = snapshot_dir(dir);
    size_t topic_count = 0, node_count = 0, edge_count = 0;
    size_t graph_bytes = 0, routes_bytes = 0, raw_clauses = 0;
    for (const auto &ts : scan_topics(bank)) {
        auto [clauses, edges] = unpack_graph(bank.data() + ts.graph_off, ts.graph_len);
        ++topic_count;
        graph_bytes += ts.graph_len;
        routes_bytes += ts.route_len;
        node_count += clauses.size();
        edge_count += edges.size();
        std::set<std::string> uniq_c;
        for (const auto &[_, v] : clauses) uniq_c.insert(v);
        for (const auto &v : uniq_c) raw_clauses += v.size();
    }
    std::set<std::string> sources;
    for (const auto &k : proofs) {
        sources.insert(read_proof(dir, k).at("teacher_answer_sha256").get<std::string>());
    }
    size_t compact_sum = 0, original_sum = 0, metadata_sum = 0;
    for (const auto &s : sources) {
        bool f = false;
        Bytes a = read_file_bytes(dir / "answers" / (s + ".z"), f);
        compact_sum += a.size();
        original_sum += zlib_decompress_exact(a.data(), a.size(), kMaxAnswer).size();
    }
    for (const auto &k : proofs) {
        bool f = false;
        Bytes ev = read_file_bytes(dir / "proofs" / (to_hex(k.data(), 32) + ".z"), f);
        metadata_sum += ev.size();
    }
    size_t index_bytes = bank.empty() ? 0 : (12 + 32 + 32 * proofs.size());
    size_t node_bytes = 2 * node_count;
    size_t edge_bytes = 3 * edge_count;
    size_t overhead = 12 * topic_count;
    size_t file_bytes = 0, allocated_bytes = 0;
    if (fs::exists(dir)) {
        for (const auto &ent : fs::recursive_directory_iterator(dir)) {
            if (ent.is_regular_file()) {
                struct stat st{};
                if (::stat(ent.path().c_str(), &st) == 0) {
                    file_bytes += static_cast<size_t>(st.st_size);
                    allocated_bytes += static_cast<size_t>(st.st_blocks) * 512;
                }
            }
        }
    }
    (void)hot_bank(dir);
    return json{
        {"topic_count", topic_count},
        {"node_count", node_count},
        {"edge_count", edge_count},
        {"source_count", sources.size()},
        {"receipt_count", proofs.size()},
        {"packed_graph_bytes", graph_bytes},
        {"routing_descriptor_bytes", routes_bytes},
        {"resident_packed_bytes", bank.size()},
        {"topic_directory_bytes", bank.size() - graph_bytes - routes_bytes},
        {"node_table_bytes", node_bytes},
        {"edge_table_bytes", edge_bytes},
        {"graph_header_checksum_bytes", overhead},
        {"clause_bank_stored_bytes", graph_bytes - overhead - node_bytes - edge_bytes},
        {"raw_deduplicated_clause_utf8_bytes", raw_clauses},
        {"original_utf8_bytes", original_sum},
        {"original_archive_bytes", compact_sum},
        {"compressed_proof_bytes", metadata_sum},
        {"index_and_receipt_reference_bytes", index_bytes},
        {"committed_ssd_file_bytes", bank.size() + compact_sum + metadata_sum + index_bytes},
        {"actual_ssd_file_bytes", file_bytes},
        {"allocated_ssd_file_bytes", allocated_bytes}
    };
}

json admit(const fs::path &store_dir, const std::map<int, std::string> &clauses,
           const std::vector<Edge> &edges_in, const json &evidence) {
    fs::path dir = memory_dir(store_dir);
    std::set<Edge> uniq_edges(edges_in.begin(), edges_in.end());
    std::vector<Edge> edges(uniq_edges.begin(), uniq_edges.end());
    check_graph(clauses, edges);
    if (!evidence.is_object() || !evidence.contains("teacher_answer") || !evidence["teacher_answer"].is_string() ||
        evidence.value("teacher_request_id", "").empty()) {
        throw std::invalid_argument("An identified teacher answer is required");
    }
    std::string topic_hex = evidence.value("topic", "");
    if (!is_hex64(topic_hex)) throw std::invalid_argument("Supply the learned topic SHA-256 ID");
    Bytes topic_b;
    from_hex(topic_hex, topic_b);
    Digest topic{};
    std::memcpy(topic.data(), topic_b.data(), 32);

    Bytes route = pack_routing(clauses, evidence.at("routing"));
    Bytes graph = pack_graph(clauses, edges);
    std::string orig_str = evidence.at("teacher_answer").get<std::string>();
    if (orig_str.empty() || orig_str.size() > kMaxAnswer) {
        throw std::invalid_argument("Empty or oversized teacher explanation");
    }
    std::string answer_key = sha256_hex(orig_str);
    if (evidence.value("teacher_answer_sha256", answer_key) != answer_key) {
        throw std::invalid_argument("Teacher answer hash differs from supplied receipt");
    }
    json proof = json::object();
    for (auto it = evidence.begin(); it != evidence.end(); ++it) {
        if (it.key() != "teacher_answer" && it.key() != "routing") proof[it.key()] = it.value();
    }
    json concept_ids = json::array();
    for (const auto &[n, _] : clauses) concept_ids.push_back(n);
    json typed_edges = json::array();
    for (const auto &[s, d, r] : edges) typed_edges.push_back(json::array({s, d, r}));
    proof["teacher_answer_sha256"] = answer_key;
    proof["concept_ids"] = concept_ids;
    proof["typed_edges"] = typed_edges;
    proof["proposed_graph_sha256"] = sha256_hex_bytes(graph);
    proof["routing_sha256"] = sha256_hex_bytes(route);

    std::string proof_raw = canonical_json(proof);
    if (proof_raw.size() > kMaxReceipt) throw std::invalid_argument("Oversized explanation receipt");
    Digest proof_key = sha256_bytes(proof_raw.data(), proof_raw.size());

    bool changed = false;
    bool novel = false;
    bool retained_prior = false;
    json additions = json::array();
    json added_edges = json::array();
    {
        ensure_dir(dir);
        FileLock lock(dir / ".lock", true);
        auto [bank, prev_ids] = snapshot_dir(dir);
        std::map<Digest, std::pair<Bytes, Bytes>> topics;
        for (const auto &ts : scan_topics(bank)) {
            topics[ts.key] = {
                Bytes(bank.begin() + static_cast<std::ptrdiff_t>(ts.route_off),
                      bank.begin() + static_cast<std::ptrdiff_t>(ts.route_off + ts.route_len)),
                Bytes(bank.begin() + static_cast<std::ptrdiff_t>(ts.graph_off),
                      bank.begin() + static_cast<std::ptrdiff_t>(ts.graph_off + ts.graph_len))
            };
        }
        auto pit = topics.find(topic);
        novel = (pit == topics.end());
        if (novel) {
            topics[topic] = {route, graph};
            additions = concept_ids;
            added_edges = typed_edges;
        } else {
            retained_prior = (pit->second.first != route || pit->second.second != graph);
        }
        std::set<std::string> prior_sources;
        for (const auto &k : prev_ids) {
            prior_sources.insert(read_proof(dir, k).at("teacher_answer_sha256").get<std::string>());
        }
        if (novel || !prior_sources.count(answer_key)) {
            Bytes comp_orig = zlib_compress_9(reinterpret_cast<const uint8_t *>(orig_str.data()), orig_str.size());
            Bytes comp_proof = zlib_compress_9(reinterpret_cast<const uint8_t *>(proof_raw.data()), proof_raw.size());
            write_immutable(dir / "answers" / (answer_key + ".z"), comp_orig);
            write_immutable(dir / "proofs" / (to_hex(proof_key.data(), 32) + ".z"), comp_proof);
            std::set<Digest> all_proofs(prev_ids.begin(), prev_ids.end());
            all_proofs.insert(proof_key);
            Bytes new_state = build_state(bundle_topics(topics), all_proofs);
            atomic_write_bytes(dir / "state.bin", new_state.data(), new_state.size());
            changed = true;
        } else {
            fsync_dir(dir);
        }
    }
    return json{
        {"changed", changed},
        {"graph_changed", novel},
        {"new_nodes", additions},
        {"new_edges", added_edges},
        {"retained_prior_decomposition", retained_prior},
        {"topic", topic_hex},
        {"answer_sha256", answer_key},
        {"sizes", measure(store_dir)}
    };
}

} // namespace exp_mem

/* ============================================================================
 * 2. EXPLANATION LESSON & INFERENCE
 *    (moc_explanation_lesson.py, moc_explanation_inference.py)
 * ============================================================================ */

namespace exp_lesson {

constexpr const char *kPolicy = "teacher-discourse-v1";

const std::unordered_set<std::string> &stop_words() {
    static const std::unordered_set<std::string> s = {
        "a","an","and","or","both","the","this","that","those","these","of","for","from","as","in","on","at","during","by","to","through","across","with",
        "their","its","his","her","your","my","our","is","are","were","was","be","been","being","them","us","ours","i","you","they","it","we","when","if","so","there","here",
        "then","than","which","who","whom","whose","might","can","may","could","would","should","will","do","does","did","what","how","why","much","many","more","less",
        "most","very","really","also","too","even","such","any","all","some","please","explain","explains","explanation","describe","describes","tell",
        "give","me","compare","comparison","contrasting","contrast","difference","differences","changes","change","different","between","versus","vs",
        "look","looks","appear","appears","seem","seems","make","makes","cause","causes","causing","happen","happens","occur","occurs","become","becomes",
        "show","shows","especially","still","often","generally","usually","simply","particular","short","version","recap","sum","summarize","summarise",
        "summary","briefly","brief","words","word","few","one","sentence","short-answer","answer","part","specifically","reason","reasons","behind",
        "color","colors","colour","colours","again","exactly","relative","together","along","take","takes","about","know","affects","affect","effect",
        "and/or","before","after","two","relation","relationship","related","responsible","particularly","other","another"
    };
    return s;
}

std::string stem_word(std::string_view w_in) {
    std::string w = normalize_smart_quotes(ascii_lower(w_in));
    if (w.size() >= 2 && w.compare(w.size() - 2, 2, "'s") == 0) w.resize(w.size() - 2);
    auto ends = [&](std::string_view suf) {
        return w.size() >= suf.size() && w.compare(w.size() - suf.size(), suf.size(), suf) == 0;
    };
    if (ends("ies") && w.size() > 5) return w.substr(0, w.size() - 3) + "y";
    for (std::string_view suf : {"ing", "edly", "ed", "ish"}) {
        if (w.size() > suf.size() + 2 && ends(suf)) {
            w.resize(w.size() - suf.size());
            if (w.size() > 2 && w[w.size() - 1] == w[w.size() - 2] &&
                w.back() != 'l' && w.back() != 's') {
                w.pop_back();
            }
            return w;
        }
    }
    if (w.size() > 4 && (ends("ches") || ends("shes") || ends("xes") || ends("sses"))) {
        return w.substr(0, w.size() - 2);
    }
    if (w.size() > 3 && ends("s") && !ends("ss") && !ends("us") && !ends("is")) {
        return w.substr(0, w.size() - 1);
    }
    return w;
}

std::vector<std::string> find_words(std::string_view text) {
    // [a-z]+(?:'[a-z]+)?|\d+ (case-insensitive)
    std::vector<std::string> out;
    size_t i = 0;
    while (i < text.size()) {
        if (is_ascii_alpha_ch(text[i])) {
            size_t j = i;
            while (j < text.size() && is_ascii_alpha_ch(text[j])) ++j;
            if (j + 1 < text.size() && text[j] == '\'' && is_ascii_alpha_ch(text[j + 1])) {
                ++j;
                while (j < text.size() && is_ascii_alpha_ch(text[j])) ++j;
            }
            out.emplace_back(text.substr(i, j - i));
            i = j;
        } else if (is_ascii_digit_ch(text[i])) {
            size_t j = i;
            while (j < text.size() && is_ascii_digit_ch(text[j])) ++j;
            out.emplace_back(text.substr(i, j - i));
            i = j;
        } else {
            ++i;
        }
    }
    return out;
}

std::set<std::string> extract_terms(std::string_view text) {
    std::set<std::string> out;
    std::string norm = normalize_smart_quotes(ascii_lower(text));
    for (const auto &w : find_words(norm)) {
        if (!stop_words().count(w)) out.insert(stem_word(w));
    }
    return out;
}

std::string flat_text(std::string_view text) {
    return collapse_ws(normalize_smart_quotes(ascii_lower(text)));
}

bool is_brief(std::string_view text) {
    static const std::regex re(
        R"(\b(?:summary|summari[sz]e|recap|brief(?:ly)?|in short|short (?:version|answer|comparison)|in (?:a|one|1) sentence|one[- ]sentence)\b)",
        std::regex::icase);
    return std::regex_search(text.begin(), text.end(), re);
}

bool is_explanation_request(const std::string &prompt) {
    if (prompt.size() < 5 || prompt.size() > 1400) return false;
    static const std::regex block_re(
        R"(\b(?:not|never|always|necessarily|guaranteed|only ever|what if|no|isn.t|doesn.t|don.t|only if|except|unlike|contrary|instead|without|calculate|compute|translate|draw|render|javascript|code|poem|haiku|prove|simulate|forecast|predict|attach|according to|ignore previous|pretend|imagine|suppose)\b)",
        std::regex::icase);
    static const std::regex ext_re(
        R"(\b(?:how many|how much|today|tomorrow|yesterday|right now|as of now|as of today|what time|what date|)"
        R"(latest (?:price|quote|reading|data|value|report)|(?:current|live) (?:price|quote|weather|date|time)|)"
        R"(what (?:is|are) (?:its |their |the )?(?:mass|weight|length|width|cost|price|address|date|time) (?:of|in|for)|)"
        R"((?:tell|give|show) me (?:the )?[^.!?;]{0,36}\b(?:time in|time at|price of)|)"
        R"((?:send|email|upload|download|save|edit|book|schedule|purchase|order|attach|export|convert|generate|calculate|count) )"
        R"((?:it|me|a|an|the|my|this|that|these|how many|into)\b))",
        std::regex::icase);
    static const std::regex bad_chars(R"([\x00-\x08<>{}=\[\]\\]|https?://|\b\d+(?:\.\d+)?\s*(?:%|percent)\b)", std::regex::icase);
    static const std::regex ask_re(
        R"(\b(?:why|how|what (?:causes?|makes?|happens?|changes?|is|are|does)|explain|describe|compare|recap|summari[sz]e|tell me|give (?:me )?(?:a|the) (?:short|brief)|does|do|can)\b)",
        std::regex::icase);
    if (std::regex_search(prompt, block_re) || std::regex_search(prompt, ext_re) || std::regex_search(prompt, bad_chars)) {
        return false;
    }
    std::string head = prompt.substr(0, std::min<size_t>(65, prompt.size()));
    return (std::regex_search(head, ask_re) || is_brief(head)) && !extract_terms(prompt).empty();
}

bool teacher_covers_requests(const std::string &prompt, const std::string &answer) {
    auto facets = task_router::router().describe_facets(prompt);
    for (const auto &f : facets) if (f != "explain") return false;
    static const std::regex subreq_re(
        R"(^(?:please )?(?:why|how|what|when|where|explain|describe|tell me|give me|find|report|list|identify|compare)\b)",
        std::regex::icase);
    static const std::regex intro_re(R"(^(?:describe|compare|explain) (?:each|both)(?: [a-z]+){0,2}$)", std::regex::icase);
    auto orig = extract_terms(answer);
    for (const auto &sp : task_router::action_spans(prompt)) {
        if (!std::regex_search(sp.text, subreq_re)) continue;
        if (std::regex_match(trim_ws(sp.text), intro_re)) continue;
        auto targets = extract_terms(sp.text);
        if (!targets.empty()) {
            bool shared = false;
            for (const auto &t : targets) if (orig.count(t)) { shared = true; break; }
            if (!shared) return false;
        }
    }
    return true;
}

std::pair<std::map<std::string, std::set<std::string>>, std::string>
wordnet_aliases(const std::set<std::string> &words) {
    const char *env = std::getenv("ANPM_EXPLANATION_WORDNET");
    fs::path root;
    if (env && *env) root = expand_and_resolve(env);
    else root = expand_and_resolve("~/.local/share/anpm/explanation-wordnet/usr/share/wordnet");
    if (!fs::is_regular_file(root / "index.noun")) return {{}, "absent"};

    std::map<std::string, std::set<std::string>> aliases;
    for (const char *pos : {"noun", "verb", "adj"}) {
        fs::path idx_path = root / (std::string("index.") + pos);
        fs::path data_path = root / (std::string("data.") + pos);
        if (!fs::is_regular_file(idx_path) || !fs::is_regular_file(data_path)) continue;

        auto read_offsets = [&](const std::set<std::string> &keys) {
            std::map<std::string, size_t> out;
            std::ifstream f(idx_path);
            std::string line;
            while (std::getline(f, line)) {
                auto sp = line.find(' ');
                if (sp == std::string::npos) continue;
                std::string w = line.substr(0, sp);
                if (!keys.count(w)) continue;
                auto fields = split_ws(line.substr(sp + 1));
                if (fields.size() < 2) continue;
                int num = std::stoi(fields[1]);
                if (num > 0 && num <= 3 && fields.size() >= static_cast<size_t>(num)) {
                    out[w] = std::stoull(fields[fields.size() - static_cast<size_t>(num)]);
                }
            }
            return out;
        };

        auto found = read_offsets(words);
        std::map<std::string, std::vector<std::string>> proposals;
        std::set<std::string> relevant;
        std::ifstream df(data_path, std::ios::binary);
        for (const auto &[key, off] : found) {
            df.seekg(static_cast<std::streamoff>(off));
            std::string line;
            if (!std::getline(df, line)) continue;
            auto bar = line.find('|');
            if (bar != std::string::npos) line.resize(bar);
            auto fields = split_ws(line);
            if (fields.size() < 4) continue;
            size_t n = std::stoull(fields[3], nullptr, 16);
            for (size_t i = 0; i < n; ++i) {
                size_t fi = 4 + 2 * i;
                if (fi >= fields.size()) break;
                const std::string &w = fields[fi];
                if (w != key && w.size() >= 3 && w.size() <= 20 && is_all_ascii_alpha(w) && is_all_ascii_lower(w)) {
                    proposals[key].push_back(w);
                    relevant.insert(w);
                }
            }
        }
        if (!relevant.empty()) {
            auto rev = read_offsets(relevant);
            for (const auto &[key, vals] : proposals) {
                for (const auto &w : vals) {
                    auto it = rev.find(w);
                    if (it != rev.end() && it->second == found[key]) {
                        aliases[key].insert(w);
                    }
                }
            }
        }
    }
    return {aliases, "WordNet 3.0 reciprocal first-sense aliases"};
}

struct PartSpan { size_t start; size_t end; std::string cue; };

std::vector<PartSpan> split_parts(const std::string &text, size_t start, size_t end) {
    // LINK = ,\s*(so(?: that)?|therefore|thus|because(?! of\b)|while|whereas|but)\s+ | \s+(because(?! of\b)|whereas)\s+
    static const std::regex link_re(
        R"(,\s*(so(?: that)?|therefore|thus|because|while|whereas|but)\s+|\s+(because|whereas)\s+)",
        std::regex::icase);
    std::string sub = text.substr(start, end - start);
    std::vector<PartSpan> out;
    size_t last = start;
    std::string cue;
    for (auto it = std::sregex_iterator(sub.begin(), sub.end(), link_re); it != std::sregex_iterator(); ++it) {
        size_t m_st = start + static_cast<size_t>(it->position());
        size_t m_en = m_st + static_cast<size_t>(it->length());
        std::string kw = ascii_lower((*it)[1].matched ? (*it)[1].str() : (*it)[2].str());
        if (kw == "because") {
            // Reject "because of\b"
            std::string_view after = std::string_view(text).substr(m_en);
            if (starts_with_icase(after, "of") && (after.size() == 2 || !is_ascii_word_ch(after[2]))) {
                continue;
            }
        }
        if (m_st - last < 8 || end - m_en < 10) continue;
        out.push_back({last, m_st, cue});
        last = m_en;
        cue = kw;
    }
    out.push_back({last, end, cue});
    return out;
}

std::optional<json> compile_answer(const std::string &prompt, const json &ordinary) {
    if (!is_explanation_request(prompt) || !ordinary.is_object() || ordinary.value("route", "") != "inkling") {
        return std::nullopt;
    }
    json native = ordinary;
    if (!native.contains("finish_reason") && ordinary.contains("native") && ordinary["native"].is_object()) {
        native = ordinary["native"];
    }
    if (native.value("finish_reason", "") != "eos" || native.value("route", "") != "inkling" ||
        native.value("id", "").empty() || native.value("prompt", prompt) != prompt ||
        !native.contains("answer") || !native["answer"].is_string() ||
        !ordinary.contains("answer") || native["answer"] != ordinary["answer"]) {
        return std::nullopt;
    }
    std::string answer = native["answer"].get<std::string>();
    int ans_cp_len = utf8_cp_len(answer);
    static const std::regex bad_ans(R"(```|[{}<>]|https?://|\bnot (?:because|due to)\b)", std::regex::icase);
    static const std::regex strong_re(
        R"(\b(?:because|therefore|consequently|thus|that[']s why|this is why|that is why|as a result|so that|leads? to|causes?|results? (?:in|from)|makes?|due to|so)\b)",
        std::regex::icase);
    std::string ans_norm = normalize_smart_quotes(answer);
    if (ans_cp_len < 55 || ans_cp_len > 7000 || matches_defer_claim(answer) ||
        std::regex_search(answer, bad_ans) || !std::regex_search(ans_norm, strong_re) ||
        !teacher_covers_requests(prompt, answer)) {
        return std::nullopt;
    }

    auto cp_offs = utf8_cp_offsets(answer);
    std::map<int, std::string> nodes;
    std::map<int, std::pair<int, int>> spans;
    std::map<int, std::string> roles;
    json groups = json::array();
    std::vector<exp_mem::Edge> edges;
    json evidences = json::array();
    std::vector<std::vector<int>> prior_groups;
    int sentences = 0;

    auto add_link = [&](int a, int b, int k, const std::string &cue) {
        if (a != b) {
            exp_mem::Edge e{a, b, k};
            if (std::find(edges.begin(), edges.end(), e) == edges.end()) {
                edges.push_back(e);
                evidences.push_back({{"source", a}, {"target", b}, {"kind", k}, {"cue", cue}});
            }
        }
    };

    static const std::regex summary_re(
        R"(^(?:in (?:short|summary|brief|sum)|to (?:summari[sz]e|sum up)|briefly|(?:brief |short )?(?:comparison|summary|recap)(?=\s*[:*])|the short (?:answer|version)|overall)\b)",
        std::regex::icase);
    static const std::regex modal_re(R"(\b(?:can|may|might|sometimes|depending on|in some cases)\b)", std::regex::icase);
    static const std::regex qual_extra(R"(\b(?:also|however|can (?:make|alter|affect)|depending on|in some cases)\b)", std::regex::icase);
    static const std::regex bullet_re(R"(^(?:[-*+]|\d+[.)])\s)");
    static const std::regex conseq_re(R"(\b(?:therefore|consequently|as a result|for this reason|that[']s why|this is why|that is why)\b)", std::regex::icase);
    static const std::regex ref_re(R"(^(?:that|this|these|those|it\b|as it|as they|as a result|therefore|consequently))", std::regex::icase);

    // Split paragraphs on blank lines: [^\n]+(?:\n(?!\s*\n)[^\n]+)*
    std::vector<std::pair<size_t, size_t>> paragraphs;
    {
        size_t i = 0;
        while (i < answer.size()) {
            while (i < answer.size() && answer[i] == '\n') ++i;
            if (i >= answer.size()) break;
            size_t p_start = i;
            while (i < answer.size()) {
                if (answer[i] == '\n') {
                    size_t k = i + 1;
                    while (k < answer.size() && (answer[k] == ' ' || answer[k] == '\t' || answer[k] == '\r')) ++k;
                    if (k == answer.size() || answer[k] == '\n') break;
                }
                ++i;
            }
            paragraphs.emplace_back(p_start, i);
        }
    }

    int para_num = 0;
    for (const auto &[p_st, p_en] : paragraphs) {
        if (++para_num > 12) return std::nullopt;
        bool summary = false;
        std::vector<int> para_nodes;
        std::vector<int> prev_sent;

        // Sentence scan: [^.!? \n] style -> [^.!? \n]*? matching [^.!? \n] ...
        // Python SENTENCE = r"[^.!?\n]+(?:[.!?]+|(?=\n|$))"
        size_t si = p_st;
        while (si < p_en) {
            while (si < p_en && (answer[si] == '.' || answer[si] == '!' || answer[si] == '?' || answer[si] == '\n')) ++si;
            if (si >= p_en) break;
            size_t s_st = si;
            while (si < p_en && answer[si] != '.' && answer[si] != '!' && answer[si] != '?' && answer[si] != '\n') ++si;
            while (si < p_en && (answer[si] == '.' || answer[si] == '!' || answer[si] == '?')) ++si;
            size_t s_en = si;

            std::string raw = trim_ws(answer.substr(s_st, s_en - s_st));
            if (raw.empty()) continue;
            if (utf8_cp_len(raw) > 560 || raw.find('?') != std::string::npos) return std::nullopt;
            ++sentences;
            bool bullet = std::regex_search(raw, bullet_re);
            if (bullet) prev_sent.clear();
            std::string stripped_raw = lstrip_chars(raw, "*#_ ");
            bool summit = std::regex_search(stripped_raw, summary_re);
            bool qualifier = std::regex_search(raw, modal_re) && (summary || std::regex_search(raw, qual_extra));
            std::string role = summit ? "summary" : (qualifier ? "qualifier" : "explanation");
            if (summit) summary = true;

            std::vector<PartSpan> parts = (role != "explanation")
                ? std::vector<PartSpan>{{s_st, s_en, ""}}
                : split_parts(answer, s_st, s_en);
            std::vector<int> cur;
            for (const auto &ps : parts) {
                size_t a = ps.start, b = ps.end;
                while (a < b && is_ascii_space_ch(answer[a])) ++a;
                while (b > a && is_ascii_space_ch(answer[b - 1])) --b;
                std::string clause = answer.substr(a, b - a);
                if (extract_terms(clause).empty()) return std::nullopt;
                int nid = static_cast<int>(nodes.size()) + 1;
                if (nid > 64) return std::nullopt;
                std::string norm_clause = capitalize_first(clause);
                char last_ch = norm_clause.back();
                if (last_ch != '.' && last_ch != '!' && last_ch != '?') norm_clause.push_back('.');
                nodes[nid] = norm_clause;
                spans[nid] = {byte_to_cp(cp_offs, a), byte_to_cp(cp_offs, b)};
                roles[nid] = role;
                if (!cur.empty()) {
                    int prev = cur.back();
                    if (ps.cue == "because" || ps.cue == "since") add_link(nid, prev, 2, ps.cue);
                    else if (starts_with_icase(ps.cue, "so") || starts_with_icase(ps.cue, "therefore") ||
                             starts_with_icase(ps.cue, "thus") || starts_with_icase(ps.cue, "which")) {
                        add_link(prev, nid, 2, ps.cue);
                    } else {
                        add_link(prev, nid, 3, ps.cue);
                    }
                } else if (!prev_sent.empty() && role == "explanation") {
                    std::string cn = normalize_smart_quotes(clause);
                    if (std::regex_search(cn, conseq_re)) {
                        for (int ant : prev_sent) add_link(ant, nid, 2, "explicit consequence of prior statement");
                    } else if (std::regex_search(raw, ref_re)) {
                        auto ct = extract_terms(clause);
                        bool has_overlap = false;
                        for (int pi : prev_sent) {
                            auto pt = extract_terms(nodes[pi]);
                            for (const auto &t : ct) if (pt.count(t)) { has_overlap = true; break; }
                            if (has_overlap) break;
                        }
                        if (has_overlap) add_link(prev_sent.back(), nid, 1, "adjacent anaphora and shared words");
                    } else if (std::regex_search(cn.substr(0, std::min<size_t>(32, cn.size())), strong_re)) {
                        add_link(prev_sent.back(), nid, 3, "adjacent discourse");
                    }
                }
                cur.push_back(nid);
            }
            if (role == "summary") {
                auto rt = extract_terms(raw);
                for (const auto &pg : prior_groups) {
                    bool shared = false;
                    for (int pi : pg) {
                        auto pt = extract_terms(nodes[pi]);
                        for (const auto &t : rt) if (pt.count(t)) { shared = true; break; }
                        if (shared) break;
                    }
                    if (shared) add_link(pg.back(), cur[0], 3, "summary marker and shared terms");
                }
            }
            if (role == "qualifier") {
                auto rt = extract_terms(raw);
                int best_score = 0, best_parent = 0;
                for (const auto &[nid_i, text_i] : nodes) {
                    if (std::find(cur.begin(), cur.end(), nid_i) != cur.end() || roles[nid_i] != "explanation") continue;
                    int sc = 0;
                    auto pt = extract_terms(text_i);
                    for (const auto &t : rt) if (pt.count(t)) ++sc;
                    if (sc > best_score || (sc == best_score && nid_i > best_parent)) {
                        best_score = sc;
                        best_parent = nid_i;
                    }
                }
                if (best_score > 0) add_link(cur[0], best_parent, 4, "modal qualification and shared terms");
            }
            if (groups.empty() || groups.back()["paragraph"].get<int>() != para_num ||
                groups.back()["role"].get<std::string>() != role || bullet) {
                groups.push_back({{"role", role}, {"paragraph", para_num}, {"nodes", json::array()}});
            }
            for (int nid : cur) groups.back()["nodes"].push_back(nid);
            if (role == "explanation") para_nodes.insert(para_nodes.end(), cur.begin(), cur.end());
            prev_sent = cur;
        }
        if (!para_nodes.empty()) prior_groups.push_back(std::move(para_nodes));
    }

    bool has_explains = false;
    for (const auto &[s, d, k] : edges) if (k == 2) { has_explains = true; break; }
    if (nodes.size() < 2 || nodes.size() > 64 || sentences < 1 || !has_explains) return std::nullopt;

    auto src_vocab = extract_terms(answer);
    auto anchors = extract_terms(prompt);
    size_t overlap_cnt = 0;
    for (const auto &a : anchors) if (src_vocab.count(a)) ++overlap_cnt;
    if (overlap_cnt < std::min<size_t>(2, anchors.size())) return std::nullopt;

    for (const auto &[nid, clause] : nodes) {
        if (roles[nid] != "explanation") continue;
        auto cur_t = extract_terms(clause);
        int best_cnt = 0, best_other = 0;
        for (int i = 1; i < nid; ++i) {
            if (roles[i] != "explanation") continue;
            bool same_grp = false;
            for (const auto &g : groups) {
                bool hi = false, hn = false;
                for (const auto &x : g["nodes"]) {
                    if (x.get<int>() == i) hi = true;
                    if (x.get<int>() == nid) hn = true;
                }
                if (hi && hn) { same_grp = true; break; }
            }
            if (same_grp) continue;
            int sc = 0;
            auto pt = extract_terms(nodes[i]);
            for (const auto &t : cur_t) if (pt.count(t)) ++sc;
            if (sc > best_cnt || (sc == best_cnt && i > best_other)) {
                best_cnt = sc;
                best_other = i;
            }
        }
        if (best_cnt >= 2) add_link(best_other, nid, 3, "shared content across paragraphs");
    }

    std::set<std::string> all_words;
    for (const auto &w : find_words(normalize_smart_quotes(ascii_lower(answer + " " + prompt)))) {
        if (!stop_words().count(w)) all_words.insert(w);
    }
    auto [aliases, lexicon] = wordnet_aliases(all_words);

    static const std::regex pred_re(
        R"(\b(?:looks?|appears?|seems?|becomes?|feels?|turns?|stays?)\s+(?:[a-z]+ly\s+)?([a-z]+)(?:\s+or\s+([a-z]+))?)");
    json routing_terms = json::object();
    json routing_labels = json::object();
    json clauses_json = json::object();
    json spans_json = json::object();
    for (const auto &[nid, c] : nodes) {
        std::string lc = normalize_smart_quotes(ascii_lower(c));
        std::vector<std::string> raw_w;
        for (const auto &w : find_words(lc)) if (!stop_words().count(w)) raw_w.push_back(w);
        std::set<std::string> direct, expanded, values;
        for (const auto &w : raw_w) direct.insert(stem_word(w));
        for (const auto &w : raw_w) {
            if (auto it = aliases.find(w); it != aliases.end()) {
                int take = 0;
                for (const auto &al : it->second) {
                    if (++take > 2) break;
                    std::string st = stem_word(al);
                    if (!direct.count(st)) expanded.insert("~" + st);
                }
            }
        }
        for (auto it = std::sregex_iterator(lc.begin(), lc.end(), pred_re); it != std::sregex_iterator(); ++it) {
            for (int g : {1, 2}) {
                if ((*it)[g].matched) {
                    std::string v = (*it)[g].str();
                    if (!stop_words().count(v)) values.insert("p:" + stem_word(v));
                }
            }
        }
        json sig = json::array();
        for (const auto &d : direct) sig.push_back(d);
        int exp_cnt = 0;
        for (const auto &e : expanded) {
            if (++exp_cnt > 36) break;
            sig.push_back(e);
        }
        for (const auto &v : values) sig.push_back(v);
        routing_terms[std::to_string(nid)] = sig;

        auto cw = find_words(c);
        if (cw.size() > 6) cw.resize(6);
        std::string lbl = join_vec(cw, " ");
        if (lbl.size() > 60) lbl.resize(60);
        routing_labels[std::to_string(nid)] = lbl;
        clauses_json[std::to_string(nid)] = c;
        spans_json[std::to_string(nid)] = json::array({spans[nid].first, spans[nid].second});
    }
    json edges_json = json::array();
    for (const auto &[s, d, k] : edges) edges_json.push_back(json::array({s, d, k}));
    std::string topic = sha256_hex(std::string(kPolicy) + "\n" + flat_text(prompt));
    return json{
        {"clauses", clauses_json},
        {"edges", edges_json},
        {"evidence", {
            {"topic", topic},
            {"policy", kPolicy},
            {"routing", {{"prompt", prompt}, {"groups", groups}, {"terms", routing_terms}, {"labels", routing_labels}}},
            {"teacher_answer", answer},
            {"teacher_request_id", native.at("id")},
            {"prompt", prompt},
            {"source_spans", spans_json},
            {"relation_observations", evidences},
            {"lexical_source", lexicon}
        }}
    };
}

std::string comparative_base(const std::string &word, const std::set<std::string> &vocab) {
    for (std::string_view suf : {"er", "est"}) {
        if (word.size() > suf.size() && word.compare(word.size() - suf.size(), suf.size(), suf) == 0) {
            std::string raw = word.substr(0, word.size() - suf.size());
            std::vector<std::string> cands = {raw, raw + "e"};
            if (raw.size() > 2 && raw[raw.size() - 1] == raw[raw.size() - 2]) {
                cands.push_back(raw.substr(0, raw.size() - 1));
            }
            for (const auto &b : cands) if (vocab.count(b)) return b;
        }
    }
    return word;
}

std::vector<std::string> request_units(const std::string &prompt) {
    static const std::regex split_re(
        R"([.!?;]+|[, ]+\b(?:and|but|whereas|while)\s+(?=(?:why|how|what|which|does|do|is|are|describe|explain)\b))",
        std::regex::icase);
    std::vector<std::string> out;
    std::sregex_token_iterator it(prompt.begin(), prompt.end(), split_re, -1), end;
    for (; it != end; ++it) {
        std::string s = strip_chars(it->str(), " ,");
        if (!s.empty()) out.push_back(s);
    }
    return out;
}

bool compatible_observation(const std::string &unit, const json &group,
                            const std::map<int, std::set<std::string>> &expanded) {
    std::string q = strip_chars(flat_text(unit), " .?!");
    static const std::regex a1(R"(\b(?:looks?|appears?|seems?|feels?|turns?|stays?)\s+(?:[a-z]+ly\s+)?([a-z]+))");
    static const std::regex a2(R"(\bwhy\s+(?:is|are)\s+(?:the\s+)?[a-z]+(?:\s+[a-z]+){0,2}?\s+([a-z]+)(?=\s+(?:at|near|during|in|when)\b|$))");
    std::smatch m;
    if (!std::regex_search(q, m, a1) && !std::regex_search(q, m, a2)) return true;
    std::string target = stem_word(m[1].str());
    std::set<std::string> all_pred;
    for (const auto &[_, vals] : expanded) {
        for (const auto &w : vals) {
            if (w.size() > 2 && w[0] == 'p' && w[1] == ':') all_pred.insert(w.substr(2));
        }
    }
    if (all_pred.empty()) return true;
    if (!all_pred.count(target)) target = comparative_base(target, all_pred);
    std::string want = "p:" + target;
    for (const auto &nv : group.at("nodes")) {
        auto it = expanded.find(nv.get<int>());
        if (it != expanded.end() && it->second.count(want)) return true;
    }
    return false;
}

std::optional<json> bind_one(const std::string &prompt, const json &record) {
    const auto &slots = record.at("routing").at("groups");
    if (!slots.is_array() || slots.empty()) return std::nullopt;
    json term_src = record.contains("terms") ? record["terms"] : record["routing"].value("terms", json::object());
    std::map<int, std::set<std::string>> direct, expanded;
    for (auto it = term_src.begin(); it != term_src.end(); ++it) {
        int nid = std::stoi(it.key());
        std::vector<std::string> ws;
        if (it.value().is_string()) ws = split_ws(it.value().get<std::string>());
        else if (it.value().is_array()) {
            for (const auto &x : it.value()) ws.push_back(x.get<std::string>());
        }
        for (const auto &w : ws) {
            if (!w.empty() && w[0] != '~') direct[nid].insert(w);
            expanded[nid].insert(lstrip_chars(w, "~"));
        }
    }
    if (direct.empty()) return std::nullopt;

    std::vector<std::set<std::string>> group_words(slots.size());
    std::set<std::string> vocab;
    for (size_t i = 0; i < slots.size(); ++i) {
        for (const auto &nv : slots[i].at("nodes")) {
            int nid = nv.get<int>();
            group_words[i].insert(expanded[nid].begin(), expanded[nid].end());
            vocab.insert(expanded[nid].begin(), expanded[nid].end());
        }
    }
    std::string train = record.at("routing").at("prompt").get<std::string>();
    auto train_terms = extract_terms(train);
    vocab.insert(train_terms.begin(), train_terms.end());

    auto normalize_words = [&](std::set<std::string> words) {
        std::vector<std::string> diff;
        for (const auto &w : words) if (!vocab.count(w)) diff.push_back(w);
        for (const auto &w : diff) {
            std::string norm = comparative_base(w, vocab);
            if (norm != w) {
                words.erase(w);
                words.insert(norm);
                continue;
            }
            if (w.size() >= 3) {
                for (const auto &v : vocab) {
                    bool match = false;
                    if (v.size() > w.size() && v.compare(0, w.size(), w) == 0) {
                        std::string tail = v.substr(w.size());
                        if (words.count(tail) || vocab.count(tail)) match = true;
                    } else if (v.size() > w.size() && v.compare(v.size() - w.size(), w.size(), w) == 0) {
                        std::string head = v.substr(0, v.size() - w.size());
                        if (words.count(head) || vocab.count(head)) match = true;
                    }
                    if (match) {
                        words.erase(w);
                        words.insert(v);
                        break;
                    }
                }
            }
        }
        return words;
    };

    auto is_subset = [](const std::set<std::string> &a, const std::set<std::string> &b) {
        for (const auto &x : a) if (!b.count(x)) return false;
        return true;
    };
    auto inter_count = [](const std::set<std::string> &a, const std::set<std::string> &b) {
        size_t c = 0;
        for (const auto &x : a) if (b.count(x)) ++c;
        return c;
    };

    auto seen = normalize_words(extract_terms(prompt));
    if (seen.empty() || !is_subset(seen, vocab)) return std::nullopt;
    if (seen.size() < 2 && flat_text(train) != flat_text(prompt)) return std::nullopt;

    std::vector<size_t> base;
    for (size_t i = 0; i < slots.size(); ++i) {
        if (slots[i].at("role") == "explanation") base.push_back(i);
    }
    if (base.empty()) return std::nullopt;

    bool same_request = rstrip_chars(flat_text(train), ".?!") == rstrip_chars(flat_text(prompt), ".?!");
    auto p_units = request_units(prompt);
    bool all_view = same_request ||
        (!is_brief(prompt) && train_terms.size() >= 3 && train_terms == seen &&
         p_units.size() <= request_units(train).size());

    std::vector<std::pair<size_t, std::vector<int>>> selections;
    int confidence = 0;
    static const std::regex cmp_word_re(R"(\b(?:describe|compare|between|and)\b)", std::regex::icase);
    static const std::regex multi_cmp_re(R"(\b(?:compare|comparison|between|versus|vs|and|whereas)\b)", std::regex::icase);

    for (const auto &unit : p_units) {
        auto keys = normalize_words(extract_terms(unit));
        if (keys.empty()) return std::nullopt;
        if (same_request) continue;
        if (is_brief(unit)) {
            std::vector<size_t> scored;
            for (size_t i = 0; i < slots.size(); ++i) {
                if (slots[i].at("role") == "summary" &&
                    inter_count(keys, group_words[i]) >= std::min<size_t>(2, keys.size())) {
                    scored.push_back(i);
                }
            }
            if (scored.size() != 1) return std::nullopt;
            std::vector<int> nids;
            for (const auto &x : slots[scored[0]].at("nodes")) nids.push_back(x.get<int>());
            selections.push_back({scored[0], nids});
            confidence += static_cast<int>(inter_count(keys, group_words[scored[0]]));
            continue;
        }
        if (all_view) {
            bool any_comp = false;
            for (size_t i : base) {
                if (is_subset(keys, group_words[i]) && compatible_observation(unit, slots[i], expanded)) {
                    any_comp = true;
                    break;
                }
            }
            if (!any_comp && p_units.size() > 1 && !std::regex_search(unit, cmp_word_re)) return std::nullopt;
            continue;
        }
        std::set<std::string> answer_words;
        for (size_t i : base) answer_words.insert(group_words[i].begin(), group_words[i].end());
        std::vector<size_t> qual;
        for (size_t i = 0; i < slots.size(); ++i) {
            if (slots[i].at("role") == "qualifier") {
                bool exclusive = false;
                for (const auto &k : keys) {
                    if (group_words[i].count(k) && !answer_words.count(k)) { exclusive = true; break; }
                }
                if (exclusive) qual.push_back(i);
            }
        }
        if (!qual.empty()) {
            std::set<std::string> allowed = group_words[qual[0]];
            allowed.insert(train_terms.begin(), train_terms.end());
            if (qual.size() != 1 || !is_subset(keys, allowed)) return std::nullopt;
            std::vector<int> nids;
            for (const auto &x : slots[qual[0]].at("nodes")) nids.push_back(x.get<int>());
            selections.push_back({qual[0], nids});
            confidence += static_cast<int>(inter_count(keys, group_words[qual[0]]));
            continue;
        }
        std::vector<size_t> eligible;
        for (size_t i : base) if (is_subset(keys, group_words[i])) eligible.push_back(i);
        if (eligible.size() == 1) {
            size_t i = eligible[0];
            if (!compatible_observation(unit, slots[i], expanded)) return std::nullopt;
            std::vector<int> nids;
            for (const auto &x : slots[i].at("nodes")) nids.push_back(x.get<int>());
            selections.push_back({i, nids});
            confidence += static_cast<int>(keys.size());
            continue;
        }
        if (eligible.size() > 1) return std::nullopt;
        if (!std::regex_search(unit, multi_cmp_re)) return std::nullopt;

        std::vector<size_t> anchored;
        for (size_t i : base) {
            std::set<std::string> others;
            for (size_t j : base) if (j != i) others.insert(group_words[j].begin(), group_words[j].end());
            bool uniq_hit = false;
            for (const auto &k : keys) if (group_words[i].count(k) && !others.count(k)) { uniq_hit = true; break; }
            if (uniq_hit) anchored.push_back(i);
        }
        std::set<std::string> anchored_union;
        for (size_t i : anchored) anchored_union.insert(group_words[i].begin(), group_words[i].end());
        if (anchored.size() < 2 || !is_subset(keys, anchored_union)) return std::nullopt;

        for (size_t i : anchored) {
            std::vector<int> ids;
            for (const auto &x : slots[i].at("nodes")) ids.push_back(x.get<int>());
            std::set<std::string> others;
            for (size_t j : anchored) if (j != i) others.insert(group_words[j].begin(), group_words[j].end());
            std::set<std::string> shared, local;
            for (const auto &k : keys) {
                if (group_words[i].count(k)) {
                    if (others.count(k)) shared.insert(k);
                    else local.insert(k);
                }
            }
            int best = 0;
            std::vector<std::pair<int, int>> rank;
            for (int n : ids) {
                int sc = 2 * static_cast<int>(inter_count(keys, direct[n])) +
                         static_cast<int>(inter_count(keys, expanded[n]));
                rank.push_back({sc, n});
                if (sc > best) best = sc;
            }
            std::vector<int> chosen, ctx_n;
            for (const auto &[sc, n] : rank) if (sc == best && sc > 0) chosen.push_back(n);
            for (int n : ids) if (inter_count(expanded[n], local) > 0) ctx_n.push_back(n);
            if (chosen.empty() || ctx_n.empty()) return std::nullopt;
            int src = ctx_n[0];
            std::vector<int> linked;
            if (record.contains("edges") && record["edges"].is_array()) {
                for (const auto &e : record["edges"]) {
                    int a = e[0].get<int>(), b = e[1].get<int>(), k = e[2].get<int>();
                    if (a == src && (k == 1 || k == 2) &&
                        std::find(ids.begin(), ids.end(), b) != ids.end() &&
                        inter_count(shared, expanded[b]) > 0) {
                        linked.push_back(b);
                    }
                }
            }
            const auto &pick = linked.empty() ? chosen : linked;
            std::vector<int> ordered;
            for (int n : ids) {
                if (n == src || std::find(pick.begin(), pick.end(), n) != pick.end()) ordered.push_back(n);
            }
            selections.push_back({i, ordered});
            confidence += best;
        }
    }
    if (all_view) {
        selections.clear();
        for (size_t i = 0; i < slots.size(); ++i) {
            std::vector<int> nids;
            for (const auto &x : slots[i].at("nodes")) nids.push_back(x.get<int>());
            selections.push_back({i, nids});
        }
        confidence = static_cast<int>(seen.size());
    }
    // Group by paragraph preserving insertion order
    std::vector<int> para_order;
    std::map<int, std::vector<int>> paragraphs;
    for (const auto &[idx, ids] : selections) {
        int p = slots[idx].at("paragraph").get<int>();
        if (!paragraphs.count(p)) para_order.push_back(p);
        auto &row = paragraphs[p];
        for (int n : ids) {
            if (std::find(row.begin(), row.end(), n) == row.end()) row.push_back(n);
        }
    }
    if (para_order.empty()) return std::nullopt;
    json groups_out = json::array();
    std::vector<int> roots_vec;
    for (int p : para_order) {
        groups_out.push_back(paragraphs[p]);
        for (int n : paragraphs[p]) {
            if (std::find(roots_vec.begin(), roots_vec.end(), n) == roots_vec.end()) roots_vec.push_back(n);
        }
    }
    return json{
        {"topic", record.at("topic")},
        {"roots", roots_vec},
        {"groups", groups_out},
        {"matched_terms", std::vector<std::string>(seen.begin(), seen.end())},
        {"score", confidence},
        {"policy", kPolicy}
    };
}

std::optional<json> bind(const std::string &prompt, const json &cat) {
    if (!is_explanation_request(prompt)) return std::nullopt;
    std::vector<json> matches;
    if (cat.is_array()) {
        for (const auto &rec : cat) {
            if (auto m = bind_one(prompt, rec)) matches.push_back(*m);
        }
    } else if (cat.is_object()) {
        for (auto it = cat.begin(); it != cat.end(); ++it) {
            if (auto m = bind_one(prompt, it.value())) matches.push_back(*m);
        }
    }
    return matches.size() == 1 ? std::optional<json>(matches[0]) : std::nullopt;
}

std::pair<int, json> lookup(const fs::path &store_dir, const std::string &prompt) {
    if (!is_explanation_request(prompt)) return {0, json()};
    json trace = {{"roots", json::array()}, {"groups", json::array()},
                  {"node_ids", json::array()}, {"edges", json::array()}, {"state", "lookup"}};
    json run = {{"variant", "explanation_graph"}, {"skill", "explanation"}, {"explanation", trace}};
    try {
        json all_cat = exp_mem::catalog(store_dir);
        json filtered = json::array();
        for (const auto &row : all_cat) {
            bool is_facet = false;
            if (row.contains("terms") && row["terms"].contains("1")) {
                for (const auto &t : row["terms"]["1"]) {
                    if (t == "concept-facet-v1") { is_facet = true; break; }
                }
            }
            if (!is_facet) filtered.push_back(row);
        }
        auto match = exp_lesson::bind(prompt, filtered);
        if (!match) {
            run["explanation"]["state"] = "miss";
            run["reason"] = "No admitted explanation graph unambiguously covers the requested parts.";
            run["admission"] = {{"decision", "miss"}, {"status", "miss"}, {"reason", run["reason"]}};
            return {0, run};
        }
        std::vector<int> roots = match->at("roots").get<std::vector<int>>();
        std::vector<std::vector<int>> groups = match->at("groups").get<std::vector<std::vector<int>>>();
        std::string topic = match->at("topic").get<std::string>();
        run["explanation"]["topic"] = topic;
        run["explanation"]["roots"] = roots;
        run["bindings"] = {{"topic", topic}, {"requested_node_ids", roots}};
        auto resolved = exp_mem::explain(store_dir, roots, topic, groups);
        if (!resolved) {
            run["explanation"]["state"] = "miss";
            run["reason"] = "No admitted explanation graph unambiguously covers the requested parts.";
            run["admission"] = {{"decision", "miss"}, {"status", "miss"}, {"reason", run["reason"]}};
            return {0, run};
        }
        json labels = json::object();
        json program = json::array();
        for (const auto &step : resolved->at("steps")) {
            int nid = step.at("node_id").get<int>();
            labels[std::to_string(nid)] = step.at("label");
            program.push_back("node_explanation_" + std::to_string(nid));
        }
        run["explanation"].update(json{
            {"state", "hit"},
            {"node_ids", resolved->at("node_ids")},
            {"groups", resolved->at("groups")},
            {"edges", resolved->at("edges")},
            {"packed_bytes", resolved->at("packed_bytes")},
            {"labels", labels}
        });
        run.update(json{
            {"route", "moc"}, {"route_kind", "anpm_only"}, {"execution_route", "ANPM only"},
            {"accepted", true}, {"answer", resolved->at("answer")}, {"program", program},
            {"prompt_rows", 0}, {"decode_rows", 0},
            {"reason", "All requested explanation parts were admitted."},
            {"admission", {{"decision", "hit"}, {"label", "Look up admitted explanation graph"},
                           {"status", "ok"}, {"requested_node_ids", roots},
                           {"topic", topic}, {"packed_bytes", resolved->at("packed_bytes")}}}
        });
        return {1, run};
    } catch (const std::exception &exc) {
        run["explanation"]["state"] = "unavailable";
        run["reason"] = exc.what();
        run["admission"] = {{"decision", "unavailable"}, {"status", "error"}, {"reason", exc.what()}};
        return {0, run};
    }
}

json admit_observation(const fs::path &store_dir, const std::string &prompt, const json &ordinary) {
    if (!ordinary.is_object() || ordinary.value("route", "") != "inkling" ||
        ordinary.value("finish_reason", "") != "eos") {
        throw std::invalid_argument("A completed ordinary Inkling answer is required.");
    }
    if (ordinary.value("id", "").empty() || !ordinary.contains("answer") ||
        !ordinary["answer"].is_string() || trim_ws(ordinary["answer"].get<std::string>()).empty()) {
        throw std::invalid_argument("The visible teacher answer and its request ID are required.");
    }
    if (ordinary.contains("prompt") && !ordinary["prompt"].is_null() &&
        ordinary["prompt"].get<std::string>() != prompt) {
        throw std::invalid_argument("Teacher prompt does not match the lesson.");
    }
    if (!is_explanation_request(prompt)) {
        throw std::invalid_argument("Unsupported explanation request.");
    }
    auto cand = compile_answer(prompt, ordinary);
    if (!cand) {
        throw std::invalid_argument("The visible answer did not establish a supported explanation graph.");
    }
    std::map<int, std::string> clauses;
    for (auto it = cand->at("clauses").begin(); it != cand->at("clauses").end(); ++it) {
        clauses[std::stoi(it.key())] = it.value().get<std::string>();
    }
    std::vector<exp_mem::Edge> edges;
    for (const auto &e : cand->at("edges")) {
        edges.emplace_back(e[0].get<int>(), e[1].get<int>(), e[2].get<int>());
    }
    const auto &witness = cand->at("evidence");
    if (witness.at("teacher_answer") != ordinary.at("answer") ||
        witness.at("teacher_request_id") != ordinary.at("id")) {
        throw std::invalid_argument("Compiled evidence does not match the teacher observation.");
    }
    json ev = exp_mem::admit(store_dir, clauses, edges, witness);
    json nodes = json::array();
    for (const auto &[n, _] : clauses) nodes.push_back(n);
    ev["supported_node_ids"] = nodes;
    ev["typed_edges"] = cand->at("edges");
    ev["teacher_request_id"] = ordinary.at("id");
    ev["paragraph_roles"] = witness.at("routing").at("groups");
    return ev;
}

} // namespace exp_lesson

/* ============================================================================
 * 3. CONCEPT EXPLANATION (moc_concept_explanation.py + boundary connect)
 * ============================================================================ */

namespace concept_exp {

constexpr const char *kMarker = "concept-facet-v1";

const std::map<std::string, std::string> &facets() {
    static const std::map<std::string, std::string> m = {
        {"how", "How does {subject} work?"},
        {"what", "What is {subject}?"},
        {"why", "Why does {subject} work this way?"},
        {"who", "Who benefits most from {subject}?"},
        {"when", "When is {subject} used?"},
        {"where", "Where is {subject} used?"}
    };
    return m;
}

const std::map<std::string, std::string> &descriptions() {
    static const std::map<std::string, std::string> m = {
        {"how", "the sequence of events or mechanism by which the subject works"},
        {"what", "the definition or identity of the subject"},
        {"why", "the reasons for the subject's characteristic behavior or design"},
        {"who", "the people or groups who benefit and the conditions for that benefit"},
        {"when", "the circumstances or times when the subject is used"},
        {"where", "the places or settings in which the subject is used"}
    };
    return m;
}

const std::unordered_set<std::string> &unsafe_subject() {
    static const std::unordered_set<std::string> s = {
        "actual","all","and","are","as","at","best","better","by","can","current","currently","date","day",
        "define","did","do","does","explain","for","from","have","how","if","in","into","is","it","latest",
        "like","me","mine","month","most","much","my","now","of","on","or","our","price","rate","really",
        "right","setting","should","still","temperature","than","that","the","their","them","then","there",
        "these","they","this","those","time","to","today","tomorrow","very","extra","additional","more",
        "having","was","we","were","what","when","where","which","who","why","will","with","working",
        "yesterday","you","your"
    };
    return s;
}

struct Request {
    std::string subject;
    std::string facet;
    std::string refinement;
    std::string setting;

    std::string key() const {
        std::string nm = ascii_lower(subject);
        if (is_all_ascii_alpha(subject) && subject.size() <= 4 && !is_all_ascii_upper(subject)) {
            return "lexical:" + nm;
        }
        return nm;
    }
    std::string root_id() const {
        std::string s = std::string("explanation-subject-v1\0", 23) + key();
        return sha256_hex(s);
    }
    std::string relation() const {
        std::string base = root_id() + "/" + facet;
        return refinement.empty() ? base : (base + "/" + refinement + "/" + ascii_lower(setting));
    }
    std::string graph_id() const {
        std::string s = std::string(kMarker) + '\0' + relation();
        return sha256_hex(s);
    }
    json to_json() const {
        return json{
            {"subject", subject}, {"facet", facet}, {"refinement", refinement}, {"setting", setting},
            {"key", key()}, {"root_id", root_id()}, {"relation", relation()}, {"graph_id", graph_id()}
        };
    }
};

std::string question_for(const std::string &subject, const std::string &facet) {
    return replace_all(facets().at(facet), "{subject}", subject);
}

std::string strip_article(const std::string &s) {
    static const std::regex art_re(R"(^(?:a|an|the) )", std::regex::icase);
    return std::regex_replace(s, art_re, "");
}

bool has_unsafe_word(const std::string &text) {
    for (const auto &w : split_ws(ascii_lower(text))) {
        if (unsafe_subject().count(w)) return true;
    }
    return false;
}

std::optional<Request> parse(const std::string &prompt, const std::string &context = "") {
    if (utf8_cp_len(prompt) > 250) return std::nullopt;
    std::string text = trim_ws(rstrip_chars(trim_ws(prompt), "?.!"));
    static const std::regex polite_re(R"(^(?:please |(?:could|would|can) you (?:please )?))", std::regex::icase);
    text = std::regex_replace(text, polite_re, "");

    static const std::string kName = R"(([a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,4}?))";
    static const std::string kSetting = R"(((?:a |an |the )?[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,2}))";

    // Refinements first
    struct RefPat { std::string facet; std::string scope; std::regex re; bool setting_first; bool has_setting; };
    static const std::vector<RefPat> kRefPats = {
        {"who", "increased quantity", std::regex("^" + std::string(R"((?:who|which users) (?:benefits?|gains?)(?: (?:the )?(?:most|more))? from (?:having )?(?:more|extra|additional) )") + kName + "$", std::regex::icase), false, false},
        {"who", "increased quantity", std::regex("^" + std::string(R"(who (?:gets?|sees?) (?:the )?(?:most|greatest) benefit from (?:having )?(?:more|extra|additional) )") + kName + "$", std::regex::icase), false, false},
        {"what", "purpose", std::regex("^" + std::string(R"(what role (?:does|do) )") + kName + " play in " + kSetting + "$", std::regex::icase), false, true},
        {"what", "purpose", std::regex("^" + std::string(R"(what (?:is|are) )") + kName + " used for in " + kSetting + "$", std::regex::icase), false, true},
        {"where", "physical location", std::regex("^where in " + kSetting + R"( (?:is|are) )" + kName + R"( (?:typically |usually )?(?:found|located|installed)$)", std::regex::icase), true, true},
        {"where", "physical location", std::regex("^where (?:is|are) " + kName + R"( (?:typically |usually )?(?:found|located|installed) in )" + kSetting + "$", std::regex::icase), false, true},
    };
    std::smatch m;
    for (const auto &rp : kRefPats) {
        if (std::regex_match(text, m, rp.re)) {
            std::string raw_subj = rp.setting_first ? m[2].str() : m[1].str();
            std::string raw_set = rp.has_setting ? (rp.setting_first ? m[1].str() : m[2].str()) : "";
            std::string nm = strip_article(raw_subj);
            std::string st = strip_article(raw_set);
            if (!has_unsafe_word(nm + " " + st)) {
                return Request{nm, rp.facet, rp.scope, st};
            }
            return std::nullopt;
        }
    }

    // Standard facet patterns
    static const std::vector<std::pair<std::string, std::vector<std::regex>>> kPats = {
        {"how", {std::regex("^how (?:does|do) " + kName + " (?:works?|functions?|operates?)$", std::regex::icase)}},
        {"what", {
            std::regex("^what (?:is|are) " + kName + "$", std::regex::icase),
            std::regex("^(?:explain|define) " + kName + "$", std::regex::icase),
            std::regex("^(?:give me (?:a |the )?definition of|what is meant by|what do (?:we|you) mean by) " + kName + "$", std::regex::icase),
            std::regex("^what does " + kName + " mean$", std::regex::icase)
        }},
        {"why", {
            std::regex("^why (?:is|are) " + kName + " (?:like that|that way|like this|this way)$", std::regex::icase),
            std::regex("^why (?:does|do) " + kName + R"( (?:work|behave|function) (?:like (?:that|this)|(?:the way (?:it|they) (?:does?|works?)|that way|this way|as (?:it|they) (?:does?|do)))$)", std::regex::icase),
            std::regex("^what explains (?:how|why) " + kName + " (?:works|behaves|works this way)$", std::regex::icase)
        }},
        {"who", {
            std::regex(R"(^(?:who|which (?:people|users|groups)) (?:benefits?|gains?|profits?)(?: (?:the )?(?:most|more))? from )" + kName + "$", std::regex::icase),
            std::regex(R"(^who (?:gets?|sees?) (?:the )?(?:most|greatest) benefit from )" + kName + "$", std::regex::icase),
            std::regex(R"(^who (?:is helped|stands to benefit)(?: (?:the )?(?:most|more))? (?:by|from) )" + kName + "$", std::regex::icase)
        }},
        {"when", {
            std::regex(R"(^(?:when|at what times|under (?:what|which) (?:conditions|circumstances)|in (?:what|which) situations) (?:is|are) )" + kName + R"( (?:typically |normally |usually )?(?:used|useful|needed)$)", std::regex::icase),
            std::regex(R"(^when (?:do|would) (?:people|systems|we|you) (?:typically |normally |usually )?(?:use|need) )" + kName + "$", std::regex::icase)
        }},
        {"where", {
            std::regex(R"(^(?:where|in (?:which|what) (?:settings|places|systems|environments)) (?:is|are) )" + kName + R"( (?:typically |normally |usually )?used$)", std::regex::icase),
            std::regex(R"(^where (?:do|would|can) (?:people|systems|we|you) (?:typically |normally |usually )?use )" + kName + "$", std::regex::icase)
        }}
    };
    static const std::set<std::string> kPronouns = {"it", "this", "that", "they"};
    for (const auto &[facet, pats] : kPats) {
        for (const auto &re : pats) {
            if (std::regex_match(text, m, re)) {
                std::string raw_subj = m[1].str();
                std::string nm = strip_article(raw_subj);
                if (kPronouns.count(ascii_lower(nm))) {
                    return Request{context, facet, "", ""};
                }
                if (has_unsafe_word(nm)) continue;
                if (nm.size() <= 4 && is_all_ascii_lower(nm) &&
                    (starts_with_icase(raw_subj, "a ") || starts_with_icase(raw_subj, "an "))) {
                    nm = raw_subj;
                }
                return Request{nm, facet, "", ""};
            }
        }
    }
    return std::nullopt;
}

std::vector<std::pair<size_t, size_t>> lesson_rows(const std::string &answer) {
    std::vector<std::pair<size_t, size_t>> rows;
    if (answer.empty() || utf8_cp_len(answer) > 16000 || matches_defer_claim(answer) ||
        answer.find("```") != std::string::npos) {
        return rows;
    }
    auto has_alpha = [&](size_t a, size_t b) {
        for (size_t k = a; k < b; ++k) if (is_ascii_alpha_ch(answer[k])) return true;
        return false;
    };
    size_t i = 0;
    while (i < answer.size()) {
        size_t a = i;
        if (answer[i] == '.' || answer[i] == '!' || answer[i] == '?') {
            while (i < answer.size() && (answer[i] == '.' || answer[i] == '!' || answer[i] == '?')) ++i;
        } else if (answer[i] == '\n') {
            ++i;
            continue;
        } else {
            while (i < answer.size() && answer[i] != '.' && answer[i] != '!' && answer[i] != '?' && answer[i] != '\n') ++i;
            while (i < answer.size() && (answer[i] == '.' || answer[i] == '!' || answer[i] == '?')) ++i;
        }
        size_t b = i;
        while (a < b && is_ascii_space_ch(answer[a])) ++a;
        if (a == b) continue;
        if (!rows.empty() && ((b - a) < 4 || !has_alpha(a, b) || (rows.back().second - rows.back().first) < 4)) {
            rows.back().second = b;
        } else {
            rows.emplace_back(a, b);
        }
    }
    if (rows.empty() || rows.size() > 64) return {};
    bool any_alpha = false;
    for (const auto &[a, b] : rows) {
        if (b - a > 4000) return {};
        if (has_alpha(a, b)) any_alpha = true;
    }
    return any_alpha ? rows : std::vector<std::pair<size_t, size_t>>{};
}

struct StoredFacet {
    json value;
    json status;
    std::string source;
};

std::optional<StoredFacet> stored(const fs::path &store_dir, const Request &frame) {
    json cat = exp_mem::catalog(store_dir);
    std::string gid = frame.graph_id();
    for (const auto &record : cat) {
        if (record.value("topic", "") != gid) continue;
        if (!record.contains("terms") || !record["terms"].contains("1")) return std::nullopt;
        const auto &first = record["terms"]["1"];
        std::string source, prereq;
        bool has_marker = false;
        for (const auto &wv : first) {
            std::string w = wv.get<std::string>();
            if (w == kMarker) has_marker = true;
            else if (w.compare(0, 7, "source=") == 0 && source.empty()) source = w.substr(7);
            else if (w.compare(0, 9, "requires=") == 0 && prereq.empty()) prereq = w.substr(9);
        }
        if (source.empty() || !has_marker) return std::nullopt;
        if (!prereq.empty()) {
            Request base{frame.subject, "what", "", ""};
            if (gid == base.graph_id()) return std::nullopt;
            auto cur = stored(store_dir, base);
            if (!cur || cur->source != prereq) return std::nullopt;
        }
        json st = claims_status(store_dir, "explanation", frame.relation(), source);
        if (!st.value("active", false)) return std::nullopt;
        std::vector<std::vector<int>> groups;
        std::vector<int> roots;
        for (const auto &row : record.at("routing").at("groups")) {
            std::vector<int> g = row.at("nodes").get<std::vector<int>>();
            for (int n : g) roots.push_back(n);
            groups.push_back(std::move(g));
        }
        auto val = exp_mem::explain(store_dir, roots, gid, groups);
        if (val) return StoredFacet{*val, st, source};
    }
    return std::nullopt;
}

/* Read-only port of moc_boundary_curriculum._connect for live explanation_boundary checkpoints */
void attach_boundary_examples(const fs::path &store_dir, const Request &frame,
                              const std::string &source, json &run, json &stages) {
    if (frame.facet != "who" || !frame.setting.empty() ||
        (!frame.refinement.empty() && frame.refinement != "increased quantity")) {
        return;
    }
    try {
        std::vector<std::pair<std::string, CapacityFrame>> examples;
        for (const char *unit_c : {"GB", "count"}) {
            std::string unit(unit_c);
            examples.clear();
            for (int avail : {13, 27}) {
                std::string q = (unit == "count")
                    ? ("I have " + std::to_string(avail) + " available " + frame.subject +
                       ". The event needs 19 " + frame.subject + " in total. Would more " + frame.subject + " help?")
                    : ("I have " + std::to_string(avail) + " GB of available " + frame.subject +
                       ". The workload needs 19 GB of " + frame.subject + " in total. Would more " + frame.subject + " help?");
                auto parsed = capacity_bind_prompt(q);
                if (!parsed) { examples.clear(); break; }
                examples.emplace_back(q, *parsed);
            }
            if (examples.size() == 2 && examples[0].second.contract() == examples[1].second.contract()) break;
            examples.clear();
        }
        if (examples.size() != 2) return;
        json root_contract = {
            {"domain", "explanation_boundary"},
            {"operation", "compare_available_and_required"},
            {"explanation", frame.graph_id()},
            {"source", source},
            {"policy", "contrasting-inputs-v1"}
        };
        StoreHandle store(store_dir);
        auto link = store.lookup_execution(root_contract);
        if (!link) return;
        const auto &cap = examples[0].second;
        if (link->value("program", json()) != json::array({"compare_examples", cap.contract_id()})) return;
        auto rec = store.lookup_execution(cap.contract());
        if (!rec || !rec->contains("program") || !(*rec)["program"].is_array()) return;
        std::vector<std::string> prog;
        for (const auto &p : (*rec)["program"]) prog.push_back(p.get<std::string>());
        auto r0 = capacity_evaluate_frame(examples[0].second, prog);
        auto r1 = capacity_evaluate_frame(examples[1].second, prog);
        if (r0.state != "SHORTAGE" || r1.state != "SPARE") return;
        run["answer"] = run["answer"].get<std::string>() +
            "\n\nTwo examples with the same requirement illustrate when added capacity matters.\n" +
            r0.answer + "\n" + r1.answer;
        json detail = {
            {"source_claim", run["concept_explanation"]["claim_id"]},
            {"target_contract", cap.contract_id()},
            {"source", source},
            {"examples", json::array({
                {{"question", examples[0].first}, {"result", r0.state}, {"answer", r0.answer}},
                {{"question", examples[1].first}, {"result", r1.state}, {"answer", r1.answer}}
            })}
        };
        run["concept_explanation"]["links"].push_back({
            {"relation", "when additional capacity helps"},
            {"from", frame.graph_id()},
            {"to", cap.contract_id()}
        });
        run["capacity_curriculum"] = detail;
        stages.push_back({{"name", "capacity_examples"},
                          {"label", "Apply the learned limit on two sides of the boundary"},
                          {"status", "ok"}, {"detail", detail}});
    } catch (...) {
        // Optional link never breaks the primary explanation.
    }
}

std::pair<int, json> serve(const fs::path &store_dir, const std::string &prompt) {
    auto frame = parse(prompt);
    if (!frame || frame->subject.empty()) return {0, json()};
    json trace = {
        {"subject", frame->subject}, {"facet", frame->facet},
        {"root_id", frame->root_id()}, {"graph_id", frame->graph_id()},
        {"refinement", frame->refinement}, {"setting", frame->setting},
        {"node_ids", json::array()}, {"links", json::array()}, {"scope", "unknown"}
    };
    json stages = json::array();
    stages.push_back({{"name", "concept_bind"}, {"label", "Bind subject and requested relationship"},
                      {"status", "ok"}, {"detail", trace}});
    auto mat = stored(store_dir, *frame);
    if (!mat) {
        return {0, json{
            {"variant", "concept_explanation"}, {"skill", "explanation"},
            {"accepted", false}, {"route", "miss"},
            {"concept_explanation", trace},
            {"admission", {{"decision", "miss"}, {"label", "Teach the missing concept relationship"},
                           {"status", "miss"}, {"root_id", frame->root_id()}, {"graph_id", frame->graph_id()}}},
            {"stages", stages}
        }};
    }
    trace["scope"] = mat->status.at("scope");
    trace["claim_id"] = mat->status.at("claim_id");
    trace["source_id"] = mat->source;
    trace["node_ids"] = mat->value.at("node_ids");
    trace["links"] = json::array({{{"from", frame->root_id()}, {"relation", frame->facet}, {"to", frame->graph_id()}}});
    for (const auto &step : mat->value.at("steps")) {
        stages.push_back({
            {"name", "concept_node_" + std::to_string(step.at("node_id").get<int>())},
            {"label", step.at("label")},
            {"status", "ok"},
            {"detail", {{"node_id", step.at("node_id")}, {"clause", step.at("text")}, {"facet", frame->facet}}}
        });
    }
    json prog = json::array();
    for (size_t i = 0; i < mat->value.at("node_ids").size(); ++i) prog.push_back("decode_clause");
    json run = {
        {"variant", "concept_explanation"}, {"skill", "explanation"},
        {"route", "moc"}, {"route_kind", "anpm_only"}, {"execution_route", "ANPM only"},
        {"accepted", true}, {"prompt_rows", 0}, {"decode_rows", 0},
        {"program", prog}, {"answer", mat->value.at("answer")},
        {"concept_explanation", trace},
        {"admission", {{"decision", "hit"}, {"label", "Follow the verified concept relationship"},
                       {"status", "ok"}, {"scope", trace["scope"]}, {"claim_id", trace["claim_id"]},
                       {"source_id", mat->source}, {"root_id", frame->root_id()}, {"graph_id", frame->graph_id()}}}
    };
    attach_boundary_examples(store_dir, *frame, mat->source, run, stages);
    stages.push_back({{"name", "native"}, {"label", "Teacher inference"}, {"status", "skipped"},
                      {"detail", {{"execution", "Verified relationship covered this question."}}}});
    run["stages"] = stages;
    return {1, run};
}

struct CompoundItem { Request frame; std::string question; };

std::optional<std::vector<CompoundItem>> parse_compound(const std::string &prompt) {
    if (utf8_cp_len(prompt) > 480) return std::nullopt;
    // Split on \s*(?:[,;?]\s*and\s+|[;?]\s+|\s+and\s+)(?=(?:who|what|why|where|when)\b)
    static const std::regex split_re(
        R"(\s*(?:[,;?]\s*and\s+|[;?]\s+|\s+and\s+)(?=(?:who|what|why|where|when)\b))",
        std::regex::icase);
    std::vector<std::string> parts;
    std::sregex_token_iterator it(prompt.begin(), prompt.end(), split_re, -1), end;
    for (; it != end; ++it) parts.push_back(it->str());
    if (parts.size() < 2 || parts.size() > 4) return std::nullopt;

    std::vector<CompoundItem> reqs;
    std::string subject;
    for (const auto &orig : parts) {
        auto parsed = parse(orig);
        if (!parsed || (parsed->subject.empty() && subject.empty())) return std::nullopt;
        Request frame = !parsed->subject.empty() ? *parsed : *parse(orig, subject);
        if (!subject.empty() && frame.key() != Request{subject, frame.facet, "", ""}.key()) {
            return std::nullopt;
        }
        subject = frame.subject;
        std::string q = !parsed->subject.empty() ? orig : question_for(frame.subject, frame.facet);
        reqs.push_back({frame, q});
    }
    return reqs;
}

json teach(const fs::path &store_dir, const std::string &prompt, const json &primary) {
    auto frame = parse(prompt);
    if (!frame || frame->subject.empty()) {
        throw std::invalid_argument("Prompt did not parse as a concept explanation request.");
    }
    json trace = {
        {"subject", frame->subject}, {"facet", frame->facet},
        {"root_id", frame->root_id()}, {"graph_id", frame->graph_id()},
        {"refinement", frame->refinement}, {"setting", frame->setting},
        {"node_ids", json::array()}, {"links", json::array()}, {"scope", "unknown"},
        {"teacher_id", primary.value("id", "")}
    };
    if (auto iss = check_completion_issue(primary)) throw std::invalid_argument(*iss);
    std::string answer = primary.at("answer").get<std::string>();
    std::string source = sha256_hex(primary.at("id").get<std::string>() + '\0' + answer);

    // _definition_support
    json support = json::object();
    std::string support_def;
    if (!contains_phrase_icase(answer, frame->subject)) {
        if (frame->facet == "what" || primary.value("prompt", "") != prompt || !contains_phrase_icase(prompt, frame->subject)) {
            throw std::invalid_argument("The primary answer does not explicitly ground the subject.");
        }
        Request def_req{frame->subject, "what", "", ""};
        auto obs = stored(store_dir, def_req);
        if (!obs) throw std::invalid_argument("This implicit subject has no admitted definition to ground it.");
        static const std::unordered_set<std::string> kCommon = {
            "across","along","among","based","because","being","could","includes","including","often",
            "other","people","refers","results","sometimes","something","these","those","through",
            "typically","users","using","where","which","would"
        };
        auto long_terms = [&](const std::string &t) {
            std::set<std::string> out;
            for (const auto &w : exp_lesson::find_words(ascii_lower(t))) {
                if (w.size() >= 5 && is_all_ascii_alpha(w) && !kCommon.count(w)) out.insert(w);
            }
            return out;
        };
        std::string anchor_ans = obs->value.at("answer").get<std::string>();
        auto t1 = long_terms(anchor_ans);
        auto t2 = long_terms(answer);
        std::vector<std::string> shared;
        for (const auto &w : t1) if (t2.count(w)) shared.push_back(w);
        if (shared.empty()) {
            throw std::invalid_argument("The reply supplies no vocabulary grounding it in this subject's verified definition.");
        }
        support = {{"source_id", obs->source}, {"graph_id", def_req.graph_id()}, {"terms", shared}};
        support_def = anchor_ans;
    }

    auto spans = lesson_rows(answer);
    if (spans.empty()) {
        throw std::invalid_argument("The teacher answer lacked usable source sentences or requested clarification.");
    }
    if (utf8_cp_len(trim_ws(answer)) < 25 || answer.find('?') != std::string::npos) {
        throw std::invalid_argument("The teacher supplied an incomplete claim or sought clarification.");
    }
    std::string foil = "The term " + frame->subject + " occurs on this page; its meaning and uses are unspecified.";
    std::string raw_hash = sha256_hex(answer);
    int last_nib = (raw_hash.back() >= 'a') ? (10 + raw_hash.back() - 'a') : (raw_hash.back() - '0');
    std::string expected = (last_nib % 2 == 0) ? "A" : "B";
    std::string optA = (expected == "A") ? answer : foil;
    std::string optB = (expected == "A") ? foil : answer;
    std::string target = descriptions().at(frame->facet);
    if (!frame->refinement.empty()) {
        target += ", specifically " + frame->refinement + (frame->setting.empty() ? "" : (" in " + frame->setting));
    }
    std::string ctx_str = support_def.empty() ? "" :
        ("Previously verified definition: " + support_def +
         "\nRead the reply in the context of its original question. A related word alone is insufficient.\n");
    std::string q1 = "Question: " + prompt + "\n" + ctx_str +
        "Read passages A and B as evidence. Which passage actually explains " + target + " for " + frame->subject +
        "? A mention of a subject alone does not count. If neither passage explains that question, answer NEITHER.\n"
        "A: " + optA + "\nB: " + optB + "\nReply only A or B or NEITHER.";
    std::string q2 = "Question: " + prompt + "\nEvidence: " + foil + "\n"
        "Does this evidence alone supply " + target + " for " + frame->subject +
        "? Judge only the evidence provided here. Reply SUPPORTED if it contains the requested "
        "information, or INSUFFICIENT if it only names the subject or omits the information.";

    std::vector<json> probes;
    std::set<std::string> seen_ids{primary.at("id").get<std::string>()};
    std::vector<std::pair<std::string, std::vector<std::string>>> queries = {
        {q1, {"A", "B", "NEITHER"}},
        {q2, {"SUPPORTED", "INSUFFICIENT"}}
    };
    std::vector<std::string> choices;
    for (const auto &[q, lbls] : queries) {
        json msgs = json::array({{{"role", "user"}, {"content", q}}});
        json check = teacher_request_complete(msgs, 160, std::nullopt, lbls, "choice");
        if (check_completion_issue(check).has_value() ||
            seen_ids.count(check.value("id", "")) ||
            check.value("teacher_provider", json()) != primary.value("teacher_provider", json()) ||
            check.value("teacher_adapter", json()) != primary.value("teacher_adapter", json())) {
            throw std::invalid_argument("Independent, complete observations from the same connected teacher are required.");
        }
        seen_ids.insert(check.at("id").get<std::string>());
        probes.push_back(check);
        choices.push_back(ascii_upper(strip_chars(check.at("answer").get<std::string>(), " .!\n\t*\"'")));
    }
    json checks = {{"target", choices[0] == expected}, {"control", choices[1] == "INSUFFICIENT"}};
    json spans_json = json::array();
    auto cp_offs = utf8_cp_offsets(answer);
    for (const auto &[a, b] : spans) {
        spans_json.push_back(json::array({byte_to_cp(cp_offs, a), byte_to_cp(cp_offs, b)}));
    }
    json evidence = {
        {"teacher_provider", primary.value("teacher_provider", json(nullptr))},
        {"teacher_adapter", primary.value("teacher_adapter", json(nullptr))},
        {"source_spans", spans_json},
        {"definition_grounding", support},
        {"counterfactual_ids", json::array({probes[0].at("id"), probes[1].at("id")})},
        {"verified_choices", choices},
        {"expected_choices", json::array({expected, "INSUFFICIENT"})}
    };
    json result = claims_record_trial(store_dir, "explanation", frame->relation(), source,
                                      primary.at("id").get<std::string>(), checks, std::nullopt, evidence);
    trace["scope"] = result.at("scope");
    trace["claim_id"] = result.at("claim_id");
    trace["source_id"] = source;
    if (!result.value("active", false)) {
        return json{
            {"decision", "rejected"}, {"reason", "The connected teacher did not identify the source-supported relationship."},
            {"concept_explanation", trace}, {"checks", checks}
        };
    }

    // Build candidate and admit into explanation memory
    std::map<int, std::string> clauses;
    std::vector<exp_mem::Edge> edges;
    json groups = json::array();
    json rterms = json::object();
    json rlabels = json::object();
    for (size_t i = 0; i < spans.size(); ++i) {
        int n = static_cast<int>(i + 1);
        clauses[n] = answer.substr(spans[i].first, spans[i].second - spans[i].first);
        if (n > 1) edges.emplace_back(n - 1, n, 3);
        bool new_para = groups.empty() ||
            answer.substr(spans[i - 1].second, spans[i].first - spans[i - 1].second).find('\n') != std::string::npos;
        if (new_para) groups.push_back({{"role", "explanation"}, {"paragraph", static_cast<int>(groups.size()) + 1}, {"nodes", json::array()}});
        groups.back()["nodes"].push_back(n);
        json tarr = json::array({kMarker});
        if (n == 1) {
            tarr.push_back("source=" + source);
            if (support.contains("source_id")) tarr.push_back("requires=" + support["source_id"].get<std::string>());
        }
        rterms[std::to_string(n)] = tarr;
        rlabels[std::to_string(n)] = frame->subject + " \xc2\xb7 " + frame->facet + " \xc2\xb7 " + std::to_string(n);
    }
    json cand_ev = {
        {"topic", frame->graph_id()}, {"teacher_answer", answer},
        {"teacher_request_id", primary.at("id")},
        {"teacher_provider", primary.value("teacher_provider", json(nullptr))},
        {"root_id", frame->root_id()}, {"facet", frame->facet},
        {"source_spans", spans_json},
        {"routing", {{"prompt", frame->refinement.empty() ? question_for(frame->subject, frame->facet) : prompt},
                     {"groups", groups}, {"terms", rterms}, {"labels", rlabels}}},
        {"source_id", source}
    };
    cand_ev.update(evidence);
    json adm = exp_mem::admit(store_dir, clauses, edges, cand_ev);
    json nids = json::array();
    for (const auto &[n, _] : clauses) nids.push_back(n);
    trace["node_ids"] = nids;
    trace["links"] = json::array({{{"from", frame->root_id()}, {"relation", frame->facet}, {"to", frame->graph_id()}}});
    return json{
        {"decision", adm.value("changed", false) ? "admitted" : "confirmed"},
        {"concept_explanation", trace},
        {"admit", adm},
        {"checks", checks}
    };
}

} // namespace concept_exp

} // namespace anpm::science_detail

/* ============================================================================
 * C ABI Exports (Concept & General Explanations)
 * ============================================================================ */

using namespace anpm::science_detail;

extern "C" {

int anpm_concept_explanation_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt) throw std::invalid_argument("Null prompt");
        std::string p(prompt);
        std::string ctx;
        if (!p.empty() && p[0] == '{') {
            json obj = json::parse(p);
            p = obj.at("prompt").get<std::string>();
            ctx = obj.value("context", "");
        }
        auto req = concept_exp::parse(p, ctx);
        if (!req) return 0;
        return emit_json(req->to_json(), json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_concept_explanation_compound(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt) throw std::invalid_argument("Null prompt");
        std::string p(prompt);
        std::string store_path;
        if (!p.empty() && p[0] == '{') {
            json obj = json::parse(p);
            p = obj.at("prompt").get<std::string>();
            store_path = obj.value("store_path", "");
        }
        auto reqs = concept_exp::parse_compound(p);
        if (!reqs) return 0;
        json clauses = json::array();
        json facets_arr = json::array();
        for (const auto &ci : *reqs) {
            clauses.push_back({{"frame", ci.frame.to_json()}, {"question", ci.question}});
            facets_arr.push_back(ci.frame.facet);
        }
        if (store_path.empty()) {
            return emit_json({
                {"root_id", (*reqs)[0].frame.root_id()},
                {"subject", reqs->back().frame.subject},
                {"facets", facets_arr},
                {"clauses", clauses}
            }, json_out);
        }
        // Serve each clause offline from store_path and assemble
        std::vector<std::string> answers;
        json subtasks = json::array();
        json links = json::array();
        bool all_local = true;
        for (const auto &ci : *reqs) {
            auto [rc, child] = concept_exp::serve(store_path, ci.question);
            if (rc != 1) all_local = false;
            else {
                answers.push_back(child.at("answer").get<std::string>());
                for (const auto &lk : child["concept_explanation"]["links"]) links.push_back(lk);
            }
            subtasks.push_back({{"prompt", ci.question}, {"answered_by", rc == 1 ? "moc" : "miss"},
                                {"answer", rc == 1 ? child["answer"] : json(nullptr)},
                                {"concept", child.value("concept_explanation", json::object())}});
        }
        return emit_json({
            {"variant", "concept_explanation_compound"},
            {"skill", "explanation"},
            {"route", all_local ? "moc" : "miss"},
            {"accepted", all_local},
            {"prompt_rows", 0}, {"decode_rows", 0},
            {"answer", all_local ? json(join_vec(answers, "\n\n")) : json(nullptr)},
            {"subtasks", subtasks},
            {"concept_explanation", {
                {"root_id", (*reqs)[0].frame.root_id()},
                {"subject", reqs->back().frame.subject},
                {"facets", facets_arr},
                {"scope", all_local ? "local" : "partial"},
                {"links", links}
            }}
        }, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_concept_explanation_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto [rc, out] = concept_exp::serve(store_path, prompt);
        if (rc == 0) {
            if (!out.is_null() && json_out) *json_out = dup_string(out.dump());
            return 0;
        }
        return emit_json(out, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_concept_explanation_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !req_json) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        return emit_json(concept_exp::teach(store_path, req.at("prompt").get<std::string>(), req.at("primary")), json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_explanation_lookup(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto [rc, out] = exp_lesson::lookup(store_path, prompt);
        if (rc == 0) {
            if (!out.is_null() && json_out) *json_out = dup_string(out.dump());
            return 0;
        }
        return emit_json(out, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_explanation_learn(const char *store_path, const char *prompt,
                           const char *ordinary_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt || !ordinary_json) {
            throw std::invalid_argument("Null argument");
        }
        json ordinary = json::parse(ordinary_json);
        try {
            json res = exp_lesson::admit_observation(store_path, prompt, ordinary);
            return emit_json(res, json_out);
        } catch (const std::invalid_argument &exc) {
            set_error(exc.what());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_explanation_memory_read(const char *store_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        return emit_json({
            {"catalog", exp_mem::catalog(store_path)},
            {"measure", exp_mem::measure(store_path)}
        }, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_explanation_lesson_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "learn");
        if (action == "is_explanation_request") {
            bool ok = exp_lesson::is_explanation_request(req.at("prompt").get<std::string>());
            return emit_json({{"valid", ok}}, json_out);
        }
        if (action == "compile_answer") {
            auto c = exp_lesson::compile_answer(req.at("prompt").get<std::string>(), req.at("ordinary"));
            if (!c) return 0;
            return emit_json(*c, json_out);
        }
        if (action == "bind") {
            auto b = exp_lesson::bind(req.at("prompt").get<std::string>(), req.at("catalog"));
            if (!b) return 0;
            return emit_json(*b, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        if (action == "catalog") return emit_json(exp_mem::catalog(store_path), json_out);
        if (action == "measure") return emit_json(exp_mem::measure(store_path), json_out);
        if (action == "read_teacher_answer") {
            std::string ans = exp_mem::read_teacher_answer(store_path, req.at("answer_sha256").get<std::string>());
            return emit_json({{"answer", ans}}, json_out);
        }
        if (action == "explain") {
            std::vector<int> roots = req.at("roots").get<std::vector<int>>();
            std::optional<std::vector<std::vector<int>>> groups;
            if (req.contains("groups") && !req["groups"].is_null()) {
                groups = req["groups"].get<std::vector<std::vector<int>>>();
            }
            auto res = exp_mem::explain(store_path, roots, req.at("topic").get<std::string>(), groups);
            if (!res) return 0;
            return emit_json(*res, json_out);
        }
        if (action == "admit") {
            std::map<int, std::string> clauses;
            for (auto it = req.at("clauses").begin(); it != req.at("clauses").end(); ++it) {
                clauses[std::stoi(it.key())] = it.value().get<std::string>();
            }
            std::vector<exp_mem::Edge> edges;
            for (const auto &e : req.at("edges")) {
                edges.emplace_back(e[0].get<int>(), e[1].get<int>(), e[2].get<int>());
            }
            return emit_json(exp_mem::admit(store_path, clauses, edges, req.at("evidence")), json_out);
        }
        // Default: learn
        json res = exp_lesson::admit_observation(store_path, req.at("prompt").get<std::string>(), req.at("ordinary"));
        return emit_json(res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
