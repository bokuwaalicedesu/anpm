#include "workers_internal.hpp"

#include "anpm/sleep.h"
#include "anpm/teaching_claims.h"
#include "anpm/transport.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstring>
#include <map>
#include <regex>
#include <set>
#include <sstream>

namespace anpm::workers_detail {

namespace {

thread_local bool g_agenda_background = false;

constexpr uint32_t kMaxClause = 4096;
constexpr size_t kMaxAnswer = 512u * 1024u;
constexpr size_t kMaxReceipt = 512u * 1024u;
constexpr const char *kRoles[3] = {"explanation", "summary", "qualifier"};

uint16_t read_u16le(const uint8_t *p) {
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

uint32_t read_u32le(const uint8_t *p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

void write_u16le(Bytes &dst, uint16_t v) {
    dst.push_back(static_cast<uint8_t>(v & 0xFFu));
    dst.push_back(static_cast<uint8_t>((v >> 8) & 0xFFu));
}

void write_u32le(Bytes &dst, uint32_t v) {
    dst.push_back(static_cast<uint8_t>(v & 0xFFu));
    dst.push_back(static_cast<uint8_t>((v >> 8) & 0xFFu));
    dst.push_back(static_cast<uint8_t>((v >> 16) & 0xFFu));
    dst.push_back(static_cast<uint8_t>((v >> 24) & 0xFFu));
}

void write_lp_string(Bytes &dst, const std::string &s) {
    if (s.find('\0') != std::string::npos || s.size() > 65535u) {
        throw std::invalid_argument("Invalid routing text");
    }
    write_u16le(dst, static_cast<uint16_t>(s.size()));
    dst.insert(dst.end(), s.begin(), s.end());
}

void check_explanation_graph(const std::map<int, std::string> &clauses,
                             const std::vector<std::array<uint8_t, 3>> &edges) {
    if (clauses.empty()) throw std::invalid_argument("Invalid explanation concepts or clause bank");
    for (const auto &[n, text] : clauses) {
        if (n < 1 || n > 255 || trim_ascii(text).empty() ||
            text.find('\0') != std::string::npos || text.size() > kMaxClause) {
            throw std::invalid_argument("Invalid explanation concepts or clause bank");
        }
    }
    std::map<int, std::vector<int>> deps;
    for (const auto &[n, _] : clauses) deps[n] = {};
    for (const auto &e : edges) {
        int src = e[0], dst = e[1], rel = e[2];
        if (src == dst || !clauses.count(src) || !clauses.count(dst) || rel < 1 || rel > 4) {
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

Bytes pack_axg1(const std::map<int, std::string> &clauses,
                const std::vector<std::array<uint8_t, 3>> &edges_in) {
    check_explanation_graph(clauses, edges_in);
    std::vector<std::string> bank_list;
    std::map<std::string, uint8_t> bank_slot;
    Bytes nodes;
    for (const auto &[n, text] : clauses) {
        auto it = bank_slot.find(text);
        uint8_t slot = 0;
        if (it == bank_slot.end()) {
            slot = static_cast<uint8_t>(bank_list.size());
            bank_slot[text] = slot;
            bank_list.push_back(text);
        } else {
            slot = it->second;
        }
        nodes.push_back(static_cast<uint8_t>(n));
        nodes.push_back(slot);
    }
    Bytes plain;
    for (size_t i = 0; i < bank_list.size(); ++i) {
        if (i > 0) plain.push_back(0);
        plain.insert(plain.end(), bank_list[i].begin(), bank_list[i].end());
    }
    Bytes comp = zlib_compress_bytes(plain.data(), plain.size(), 9);
    uint8_t codec = (comp.size() < plain.size()) ? 1u : 0u;
    std::set<std::array<uint8_t, 3>> uniq(edges_in.begin(), edges_in.end());
    if (uniq.size() > 65535u) throw std::invalid_argument("Too many edges for version-one vocabulary");

    Bytes body;
    body.insert(body.end(), {'A', 'X', 'G', '1'});
    body.push_back(codec);
    body.push_back(static_cast<uint8_t>(clauses.size()));
    write_u16le(body, static_cast<uint16_t>(uniq.size()));
    body.insert(body.end(), nodes.begin(), nodes.end());
    for (const auto &e : uniq) body.insert(body.end(), e.begin(), e.end());
    const Bytes &payload = codec ? comp : plain;
    body.insert(body.end(), payload.begin(), payload.end());
    uint32_t crc = crc32_bytes(body.data(), body.size());
    write_u32le(body, crc);
    return body;
}

std::pair<std::map<int, std::string>, std::vector<std::array<uint8_t, 3>>>
unpack_axg1(const uint8_t *img, size_t len) {
    if (len < 12) throw std::invalid_argument("Explanation graph checksum mismatch");
    uint32_t want_crc = read_u32le(img + len - 4);
    if (want_crc != crc32_bytes(img, len - 4)) {
        throw std::invalid_argument("Explanation graph checksum mismatch");
    }
    if (std::memcmp(img, "AXG1", 4) != 0) throw std::invalid_argument("Invalid packed explanation");
    uint8_t codec = img[4];
    uint8_t n = img[5];
    uint16_t e = read_u16le(img + 6);
    size_t start = 8;
    size_t wires = start + 2u * n;
    size_t bank_off = wires + 3u * e;
    if ((codec != 0 && codec != 1) || bank_off >= len - 4) {
        throw std::invalid_argument("Invalid packed explanation");
    }
    Bytes plain = codec
                      ? zlib_decompress_strict(img + bank_off, (len - 4) - bank_off, 255u * (kMaxClause + 1u))
                      : Bytes(img + bank_off, img + (len - 4));
    std::vector<std::string> bank;
    size_t cur = 0;
    while (true) {
        size_t z = cur;
        while (z < plain.size() && plain[z] != 0) ++z;
        bank.emplace_back(reinterpret_cast<const char *>(plain.data() + cur), z - cur);
        if (z == plain.size()) break;
        cur = z + 1;
    }
    std::map<int, std::string> clauses;
    for (size_t i = 0; i < n; ++i) {
        int nid = img[start + 2 * i];
        uint8_t ref = img[start + 2 * i + 1];
        if (clauses.count(nid) || ref >= bank.size()) {
            throw std::invalid_argument("Invalid explanation clause reference");
        }
        clauses[nid] = bank[ref];
    }
    std::vector<std::array<uint8_t, 3>> edges;
    edges.reserve(e);
    for (size_t i = 0; i < e; ++i) {
        edges.push_back({img[wires + 3 * i], img[wires + 3 * i + 1], img[wires + 3 * i + 2]});
    }
    check_explanation_graph(clauses, edges);
    return {std::move(clauses), std::move(edges)};
}

Bytes pack_routing(const std::map<int, std::string> &clauses, const json &routing) {
    if (!routing.is_object() || !routing.contains("prompt") || !routing["prompt"].is_string() ||
        trim_ascii(routing["prompt"].get<std::string>()).empty() ||
        !routing.contains("groups") || !routing["groups"].is_array() ||
        routing["groups"].empty() || routing["groups"].size() > 255) {
        throw std::invalid_argument("Topic routing needs a prompt and paragraph groups");
    }
    Bytes body;
    write_lp_string(body, routing["prompt"].get<std::string>());
    body.push_back(static_cast<uint8_t>(routing["groups"].size()));
    std::set<int> covered;
    for (const auto &g : routing["groups"]) {
        std::string role = g.at("role").get<std::string>();
        int r_idx = -1;
        for (int i = 0; i < 3; ++i) if (role == kRoles[i]) r_idx = i;
        int para = g.at("paragraph").get<int>();
        const auto &nodes = g.at("nodes");
        if (r_idx < 0 || para < 1 || para > 65535 || !nodes.is_array() || nodes.empty()) {
            throw std::invalid_argument("Invalid discovered paragraph membership");
        }
        std::set<int> seen;
        Bytes nbytes;
        for (const auto &nv : nodes) {
            int nid = nv.get<int>();
            if (!clauses.count(nid) || seen.count(nid)) {
                throw std::invalid_argument("Invalid discovered paragraph membership");
            }
            seen.insert(nid);
            covered.insert(nid);
            nbytes.push_back(static_cast<uint8_t>(nid));
        }
        body.push_back(static_cast<uint8_t>(r_idx));
        write_u16le(body, static_cast<uint16_t>(para));
        body.push_back(static_cast<uint8_t>(nbytes.size()));
        body.insert(body.end(), nbytes.begin(), nbytes.end());
    }
    if (covered.size() != clauses.size()) {
        throw std::invalid_argument("All learned concepts need a routing group");
    }
    body.push_back(static_cast<uint8_t>(clauses.size()));
    json terms = routing.value("terms", json::object());
    json labels = routing.value("labels", json::object());
    for (const auto &[n, text] : clauses) {
        std::string sk = std::to_string(n);
        std::string tval;
        if (terms.is_object() && terms.contains(sk)) {
            if (terms[sk].is_string()) {
                tval = terms[sk].get<std::string>();
            } else if (terms[sk].is_array()) {
                for (size_t i = 0; i < terms[sk].size(); ++i) {
                    if (i > 0) tval.push_back(' ');
                    tval += terms[sk][i].get<std::string>();
                }
            }
        }
        if (trim_ascii(tval).empty()) {
            throw std::invalid_argument("A concept needs routing terms");
        }
        std::string lval = (labels.is_object() && labels.contains(sk) && labels[sk].is_string())
                               ? labels[sk].get<std::string>()
                               : tval;
        body.push_back(static_cast<uint8_t>(n));
        write_lp_string(body, tval);
        write_lp_string(body, lval);
    }
    if (body.size() > kMaxReceipt) throw std::invalid_argument("Oversized learned routing descriptor");
    Bytes comp = zlib_compress_bytes(body.data(), body.size(), 9);
    Bytes out;
    if (comp.size() < body.size()) {
        out.push_back(1u);
        out.insert(out.end(), comp.begin(), comp.end());
    } else {
        out.push_back(0u);
        out.insert(out.end(), body.begin(), body.end());
    }
    return out;
}

json unpack_routing(const uint8_t *blob, size_t len) {
    if (len < 1 || (blob[0] != 0 && blob[0] != 1)) {
        throw std::invalid_argument("Invalid routing bank codec");
    }
    Bytes raw = blob[0] ? zlib_decompress_strict(blob + 1, len - 1, kMaxReceipt)
                        : Bytes(blob + 1, blob + len);
    size_t pos = 0;
    auto take = [&](size_t n) -> const uint8_t * {
        if (pos + n > raw.size()) throw std::invalid_argument("Truncated routing descriptor");
        const uint8_t *p = raw.data() + pos;
        pos += n;
        return p;
    };
    auto read_str = [&]() -> std::string {
        uint16_t sz = read_u16le(take(2));
        const uint8_t *p = take(sz);
        return std::string(reinterpret_cast<const char *>(p), sz);
    };
    std::string prompt = read_str();
    uint8_t gcount = take(1)[0];
    json groups = json::array();
    for (uint8_t i = 0; i < gcount; ++i) {
        const uint8_t *hdr = take(4);
        uint8_t role = hdr[0];
        uint16_t para = read_u16le(hdr + 1);
        uint8_t cnt = hdr[3];
        if (role >= 3) throw std::invalid_argument("Unknown paragraph role");
        const uint8_t *nb = take(cnt);
        json narr = json::array();
        for (uint8_t j = 0; j < cnt; ++j) narr.push_back(static_cast<int>(nb[j]));
        groups.push_back({{"role", kRoles[role]}, {"paragraph", static_cast<int>(para)}, {"nodes", narr}});
    }
    uint8_t ccount = take(1)[0];
    json terms = json::object();
    json labels = json::object();
    for (uint8_t i = 0; i < ccount; ++i) {
        int nid = take(1)[0];
        std::string tstr = read_str();
        std::string lstr = read_str();
        std::istringstream iss(tstr);
        json warr = json::array();
        std::string w;
        while (iss >> w) warr.push_back(w);
        terms[std::to_string(nid)] = warr;
        labels[std::to_string(nid)] = lstr;
    }
    if (pos != raw.size()) throw std::invalid_argument("Unused routing descriptor bytes");
    return {{"prompt", prompt}, {"groups", groups}, {"terms", terms}, {"labels", labels}};
}

std::pair<Bytes, std::vector<Digest>> split_axs1(const Bytes &raw) {
    if (raw.size() < 44) throw std::invalid_argument("Explanation checkpoint checksum mismatch");
    Digest want = sha256_bytes(raw.data(), raw.size() - 32);
    if (std::memcmp(want.data(), raw.data() + raw.size() - 32, 32) != 0) {
        throw std::invalid_argument("Explanation checkpoint checksum mismatch");
    }
    if (std::memcmp(raw.data(), "AXS1", 4) != 0) {
        throw std::invalid_argument("Invalid explanation checkpoint layout");
    }
    uint32_t img_size = read_u32le(raw.data() + 4);
    uint32_t count = read_u32le(raw.data() + 8);
    size_t off = 12u + img_size;
    if (off > raw.size() - 32 || (raw.size() - 32 - off) != static_cast<size_t>(count) * 32u) {
        throw std::invalid_argument("Invalid explanation checkpoint layout");
    }
    std::vector<Digest> ids;
    ids.reserve(count);
    for (uint32_t i = 0; i < count; ++i) {
        Digest d{};
        std::memcpy(d.data(), raw.data() + off + i * 32u, 32);
        if (i > 0 && !(ids.back() < d)) {
            throw std::invalid_argument("Invalid explanation proof directory");
        }
        ids.push_back(d);
    }
    return {Bytes(raw.begin() + 12, raw.begin() + static_cast<std::ptrdiff_t>(off)), std::move(ids)};
}

Bytes build_axs1(const Bytes &image, const std::set<Digest> &receipts) {
    Bytes body;
    body.insert(body.end(), {'A', 'X', 'S', '1'});
    write_u32le(body, static_cast<uint32_t>(image.size()));
    write_u32le(body, static_cast<uint32_t>(receipts.size()));
    body.insert(body.end(), image.begin(), image.end());
    for (const auto &d : receipts) body.insert(body.end(), d.begin(), d.end());
    Digest h = sha256_bytes(body.data(), body.size());
    body.insert(body.end(), h.begin(), h.end());
    return body;
}

struct RawTopicSlice {
    Digest key;
    Bytes route;
    Bytes graph;
};

std::vector<RawTopicSlice> parse_axc1(const Bytes &bank) {
    std::vector<RawTopicSlice> out;
    if (bank.empty()) return out;
    if (bank.size() < 8 || std::memcmp(bank.data(), "AXC1", 4) != 0) {
        throw std::invalid_argument("Invalid topic directory magic");
    }
    uint32_t count = read_u32le(bank.data() + 4);
    size_t cur = 8;
    Digest prev{};
    bool has_prev = false;
    for (uint32_t i = 0; i < count; ++i) {
        if (cur + 40 > bank.size()) throw std::invalid_argument("Invalid topic directory lengths");
        Digest key{};
        std::memcpy(key.data(), bank.data() + cur, 32);
        uint32_t rlen = read_u32le(bank.data() + cur + 32);
        uint32_t glen = read_u32le(bank.data() + cur + 36);
        cur += 40;
        if ((has_prev && !(prev < key)) || rlen < 1 || glen < 1 ||
            static_cast<size_t>(rlen) + static_cast<size_t>(glen) > bank.size() - cur) {
            throw std::invalid_argument("Invalid topic directory lengths");
        }
        RawTopicSlice sl;
        sl.key = key;
        sl.route.assign(bank.begin() + static_cast<std::ptrdiff_t>(cur),
                        bank.begin() + static_cast<std::ptrdiff_t>(cur + rlen));
        sl.graph.assign(bank.begin() + static_cast<std::ptrdiff_t>(cur + rlen),
                        bank.begin() + static_cast<std::ptrdiff_t>(cur + rlen + glen));
        out.push_back(std::move(sl));
        cur += rlen + glen;
        prev = key;
        has_prev = true;
    }
    if (cur != bank.size()) throw std::invalid_argument("Unused topic directory data");
    return out;
}

Bytes bundle_axc1(const std::map<Digest, std::pair<Bytes, Bytes>> &topics) {
    Bytes out;
    out.insert(out.end(), {'A', 'X', 'C', '1'});
    write_u32le(out, static_cast<uint32_t>(topics.size()));
    for (const auto &[key, pair] : topics) {
        out.insert(out.end(), key.begin(), key.end());
        write_u32le(out, static_cast<uint32_t>(pair.first.size()));
        write_u32le(out, static_cast<uint32_t>(pair.second.size()));
        out.insert(out.end(), pair.first.begin(), pair.first.end());
        out.insert(out.end(), pair.second.begin(), pair.second.end());
    }
    return out;
}

void write_immutable_z(const fs::path &p, const Bytes &comp) {
    if (fs::is_regular_file(p)) {
        Bytes old = read_bytes_file(p);
        if (old != comp &&
            zlib_decompress_strict(old.data(), old.size(), kMaxAnswer) !=
                zlib_decompress_strict(comp.data(), comp.size(), kMaxAnswer)) {
            throw std::invalid_argument("A different durable explanation object uses the same key");
        }
        fsync_dir(p.parent_path());
    } else {
        write_bytes_atomic(p, comp.data(), comp.size());
    }
}

json read_explanation_proof(const fs::path &dir, const Digest &key) {
    Bytes comp = read_bytes_file(dir / "proofs" / (to_hex(key) + ".z"));
    Bytes raw = zlib_decompress_strict(comp.data(), comp.size(), kMaxReceipt);
    if (sha256_bytes(raw.data(), raw.size()) != key) {
        throw std::invalid_argument("Teacher proof checksum mismatch");
    }
    return json::parse(raw.begin(), raw.end());
}

std::vector<std::pair<size_t, size_t>> extract_lesson_rows(const std::string &answer) {
    static const std::regex kDefer(
        R"(\b(?:i cannot|i can't|unable to|please clarify|please specify|could you clarify|not enough information)\b)",
        std::regex::icase);
    std::vector<std::pair<size_t, size_t>> rows;
    if (answer.empty() || answer.size() > 16000 || answer.find("```") != std::string::npos ||
        std::regex_search(answer, kDefer)) {
        return rows;
    }
    static const std::regex kSent(R"([^.!?\n]+(?:[.!?]+|(?=\n|$))|[.!?]+)");
    auto has_alpha = [&](size_t a, size_t b) {
        for (size_t i = a; i < b; ++i) {
            if (std::isalpha(static_cast<unsigned char>(answer[i]))) return true;
        }
        return false;
    };
    for (auto it = std::sregex_iterator(answer.begin(), answer.end(), kSent);
         it != std::sregex_iterator(); ++it) {
        size_t a = static_cast<size_t>(it->position());
        size_t b = a + static_cast<size_t>(it->length());
        while (a < b && std::isspace(static_cast<unsigned char>(answer[a]))) ++a;
        if (a == b) continue;
        if (!rows.empty() && ((b - a < 4) || !has_alpha(a, b) ||
                              (rows.back().second - rows.back().first < 4))) {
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

std::string strip_leading_article(const std::string &s) {
    std::string lo = to_lower_ascii(s);
    if (lo.rfind("the ", 0) == 0) return s.substr(4);
    if (lo.rfind("an ", 0) == 0) return s.substr(3);
    if (lo.rfind("a ", 0) == 0) return s.substr(2);
    return s;
}

const std::set<std::string> &unsafe_subjects() {
    static const std::set<std::string> kSet = {
        "actual", "all", "and", "are", "as", "at", "best", "better", "by", "can", "current",
        "currently", "date", "day", "define", "did", "do", "does", "explain", "for", "from",
        "have", "how", "if", "in", "into", "is", "it", "latest", "like", "me", "mine", "month",
        "most", "much", "my", "now", "of", "on", "or", "our", "price", "rate", "really", "right",
        "setting", "should", "still", "temperature", "than", "that", "the", "their", "them",
        "then", "there", "these", "they", "this", "those", "time", "to", "today", "tomorrow",
        "very", "extra", "additional", "more", "having", "was", "we", "were", "what", "when",
        "where", "which", "who", "why", "will", "with", "working", "yesterday", "you", "your"
    };
    return kSet;
}

bool contains_unsafe_word(const std::string &s) {
    std::istringstream iss(to_lower_ascii(s));
    std::string w;
    while (iss >> w) {
        if (unsafe_subjects().count(w)) return true;
    }
    return false;
}

} // namespace

bool &agenda_background_ref() { return g_agenda_background; }

/* --------------------- ConceptRequest & Explanations --------------------- */

std::string ConceptRequest::key() const {
    std::string name = to_lower_ascii(subject);
    bool all_alpha = !subject.empty();
    bool all_upper = !subject.empty();
    for (unsigned char c : subject) {
        if (!std::isalpha(c)) all_alpha = false;
        if (std::isalpha(c) && !std::isupper(c)) all_upper = false;
    }
    if (all_alpha && subject.size() <= 4 && !all_upper) {
        return "lexical:" + name;
    }
    return name;
}

std::string ConceptRequest::root_id() const {
    std::string pre = "explanation-subject-v1";
    pre.push_back('\0');
    pre += key();
    return sha256_hex(pre);
}

std::string ConceptRequest::relation() const {
    std::string base = root_id() + "/" + facet;
    if (!refinement.empty()) {
        return base + "/" + refinement + "/" + to_lower_ascii(setting);
    }
    return base;
}

std::string ConceptRequest::graph_id() const {
    std::string pre = kConceptMarker;
    pre.push_back('\0');
    pre += relation();
    return sha256_hex(pre);
}

std::string concept_question_for(const std::string &subject, const std::string &facet) {
    if (facet == "how") return "How does " + subject + " work?";
    if (facet == "what") return "What is " + subject + "?";
    if (facet == "why") return "Why does " + subject + " work this way?";
    if (facet == "who") return "Who benefits most from " + subject + "?";
    if (facet == "when") return "When is " + subject + " used?";
    if (facet == "where") return "Where is " + subject + " used?";
    throw std::invalid_argument("Unknown explanation facet: " + facet);
}

std::optional<ConceptRequest> concept_parse(const std::string &prompt,
                                            const std::string &context) {
    if (prompt.size() > 250) return std::nullopt;
    std::string text = trim_ascii(prompt);
    while (!text.empty() && (text.back() == '?' || text.back() == '.' || text.back() == '!')) {
        text.pop_back();
    }
    text = trim_ascii(text);
    static const std::regex kPolite(R"(^(?:please |(?:could|would|can) you (?:please )?))",
                                    std::regex::icase);
    text = std::regex_replace(text, kPolite, "");

    /* Refinements first (exact order from moc_concept_explanation.py) */
    static const std::string kName = R"(([a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,4}?))";
    static const std::string kSet = R"(((?:a |an |the )?[a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,2}))";

    struct RefSpec {
        const char *facet;
        const char *scope;
        std::regex pat;
        bool subject_first;
        bool has_setting;
    };
    static const std::vector<RefSpec> kRefs = {
        {"who", "increased quantity",
         std::regex(R"(^(?:who|which users) (?:benefits?|gains?)(?: (?:the )?(?:most|more))? from (?:having )?(?:more|extra|additional) )" + kName + "$", std::regex::icase),
         true, false},
        {"who", "increased quantity",
         std::regex(R"(^who (?:gets?|sees?) (?:the )?(?:most|greatest) benefit from (?:having )?(?:more|extra|additional) )" + kName + "$", std::regex::icase),
         true, false},
        {"what", "purpose",
         std::regex(R"(^what role (?:does|do) )" + kName + R"( play in )" + kSet + "$", std::regex::icase),
         true, true},
        {"what", "purpose",
         std::regex(R"(^what (?:is|are) )" + kName + R"( used for in )" + kSet + "$", std::regex::icase),
         true, true},
        {"where", "physical location",
         std::regex(R"(^where in )" + kSet + R"( (?:is|are) )" + kName + R"( (?:typically |usually )?(?:found|located|installed)$)", std::regex::icase),
         false, true},
        {"where", "physical location",
         std::regex(R"(^where (?:is|are) )" + kName + R"( (?:typically |usually )?(?:found|located|installed) in )" + kSet + "$", std::regex::icase),
         true, true},
    };
    for (const auto &rs : kRefs) {
        std::smatch m;
        if (std::regex_match(text, m, rs.pat)) {
            std::string raw_subj = rs.has_setting ? (rs.subject_first ? m[1].str() : m[2].str()) : m[1].str();
            std::string raw_set = rs.has_setting ? (rs.subject_first ? m[2].str() : m[1].str()) : "";
            std::string name = strip_leading_article(raw_subj);
            std::string setting = strip_leading_article(raw_set);
            if (!contains_unsafe_word(name + " " + setting)) {
                return ConceptRequest{name, rs.facet, rs.scope, setting};
            }
            return std::nullopt;
        }
    }

    static const std::vector<std::pair<const char *, std::regex>> kPatterns = {
        {"how", std::regex(R"(^how (?:does|do) )" + kName + R"( (?:works?|functions?|operates?)$)", std::regex::icase)},
        {"what", std::regex(R"(^what (?:is|are) )" + kName + "$", std::regex::icase)},
        {"what", std::regex(R"(^(?:explain|define) )" + kName + "$", std::regex::icase)},
        {"what", std::regex(R"(^(?:give me (?:a |the )?definition of|what is meant by|what do (?:we|you) mean by) )" + kName + "$", std::regex::icase)},
        {"what", std::regex(R"(^what does )" + kName + R"( mean$)", std::regex::icase)},
        {"why", std::regex(R"(^why (?:is|are) )" + kName + R"( (?:like that|that way|like this|this way)$)", std::regex::icase)},
        {"why", std::regex(R"(^why (?:does|do) )" + kName + R"( (?:work|behave|function) (?:like (?:that|this)|(?:the way (?:it|they) (?:does?|works?)|that way|this way|as (?:it|they) (?:does?|do)))$)", std::regex::icase)},
        {"why", std::regex(R"(^what explains (?:how|why) )" + kName + R"( (?:works|behaves|works this way)$)", std::regex::icase)},
        {"who", std::regex(R"(^(?:who|which (?:people|users|groups)) (?:benefits?|gains?|profits?)(?: (?:the )?(?:most|more))? from )" + kName + "$", std::regex::icase)},
        {"who", std::regex(R"(^who (?:gets?|sees?) (?:the )?(?:most|greatest) benefit from )" + kName + "$", std::regex::icase)},
        {"who", std::regex(R"(^who (?:is helped|stands to benefit)(?: (?:the )?(?:most|more))? (?:by|from) )" + kName + "$", std::regex::icase)},
        {"when", std::regex(R"(^(?:when|at what times|under (?:what|which) (?:conditions|circumstances)|in (?:what|which) situations) (?:is|are) )" + kName + R"( (?:typically |normally |usually )?(?:used|useful|needed)$)", std::regex::icase)},
        {"when", std::regex(R"(^when (?:do|would) (?:people|systems|we|you) (?:typically |normally |usually )?(?:use|need) )" + kName + "$", std::regex::icase)},
        {"where", std::regex(R"(^(?:where|in (?:which|what) (?:settings|places|systems|environments)) (?:is|are) )" + kName + R"( (?:typically |normally |usually )?used$)", std::regex::icase)},
        {"where", std::regex(R"(^where (?:do|would|can) (?:people|systems|we|you) (?:typically |normally |usually )?use )" + kName + "$", std::regex::icase)},
    };
    static const std::set<std::string> kPronouns = {"it", "this", "that", "they"};

    for (const auto &[facet, pat] : kPatterns) {
        std::smatch m;
        if (!std::regex_match(text, m, pat)) continue;
        std::string raw_subj = m[1].str();
        std::string name = strip_leading_article(raw_subj);
        std::string lo = to_lower_ascii(name);
        if (kPronouns.count(lo)) {
            return ConceptRequest{context, facet, "", ""};
        }
        if (contains_unsafe_word(name)) continue;
        bool is_lower = !name.empty();
        for (unsigned char c : name) {
            if (std::isalpha(c) && !std::islower(c)) is_lower = false;
        }
        std::string raw_lo = to_lower_ascii(raw_subj);
        if (name.size() <= 4 && is_lower &&
            (raw_lo.rfind("a ", 0) == 0 || raw_lo.rfind("an ", 0) == 0)) {
            name = raw_subj;
        }
        return ConceptRequest{name, facet, "", ""};
    }
    return std::nullopt;
}

std::vector<ExplanationTopic> explanation_catalog(const std::string &store_path) {
    std::vector<ExplanationTopic> out;
    fs::path st_file = resolve_path(store_path) / kExplanationsDir / "state.bin";
    if (!fs::is_regular_file(st_file)) return out;
    try {
        Bytes raw = read_bytes_file(st_file);
        auto [bank, _] = split_axs1(raw);
        for (const auto &sl : parse_axc1(bank)) {
            json routing = unpack_routing(sl.route.data(), sl.route.size());
            if (sl.graph.size() < 12) continue;
            uint8_t n = sl.graph[5];
            uint16_t e = read_u16le(sl.graph.data() + 6);
            size_t start = 8u + 2u * n;
            std::vector<std::array<uint8_t, 3>> edges;
            if (start + 3u * e <= sl.graph.size() - 4) {
                for (size_t i = 0; i < e; ++i) {
                    edges.push_back({sl.graph[start + 3 * i], sl.graph[start + 3 * i + 1], sl.graph[start + 3 * i + 2]});
                }
            }
            out.push_back(ExplanationTopic{to_hex(sl.key), std::move(routing), std::move(edges)});
        }
    } catch (...) {
        return {};
    }
    return out;
}

std::optional<json> explanation_explain(const std::string &store_path,
                                        const std::vector<int> &roots,
                                        const std::string &topic,
                                        const std::vector<std::vector<int>> &groups) {
    if (roots.empty() || !is_hex64(topic)) return std::nullopt;
    for (int r : roots) if (r < 1 || r > 255) return std::nullopt;
    fs::path st_file = resolve_path(store_path) / kExplanationsDir / "state.bin";
    if (!fs::is_regular_file(st_file)) return std::nullopt;
    try {
        Bytes raw = read_bytes_file(st_file);
        auto [bank, _] = split_axs1(raw);
        std::map<int, std::string> clauses;
        std::vector<std::array<uint8_t, 3>> edges;
        json names;
        size_t packed_bytes = 0;
        bool found = false;
        for (const auto &sl : parse_axc1(bank)) {
            if (to_hex(sl.key) == topic) {
                auto unpacked = unpack_axg1(sl.graph.data(), sl.graph.size());
                clauses = std::move(unpacked.first);
                edges = std::move(unpacked.second);
                names = unpack_routing(sl.route.data(), sl.route.size()).at("labels");
                packed_bytes = sl.graph.size();
                found = true;
                break;
            }
        }
        if (!found) return std::nullopt;
        std::vector<std::vector<int>> ordered_groups = groups;
        if (ordered_groups.empty()) {
            for (int r : roots) ordered_groups.push_back({r});
        }
        std::set<int> rset(roots.begin(), roots.end());
        std::set<int> gset;
        for (const auto &g : ordered_groups) {
            if (g.empty()) return std::nullopt;
            for (int n : g) {
                if (!clauses.count(n)) return std::nullopt;
                gset.insert(n);
            }
        }
        if (rset != gset) return std::nullopt;

        std::set<int> visited;
        std::set<std::array<uint8_t, 3>> used;
        std::function<void(int, std::vector<int> &)> visit = [&](int n, std::vector<int> &ord) {
            if (visited.count(n)) return;
            for (const auto &e : edges) {
                if (e[1] == n && (e[2] == 1 || e[2] == 2)) {
                    visit(e[0], ord);
                    used.insert(e);
                }
            }
            visited.insert(n);
            ord.push_back(n);
        };
        static const std::regex kListLead(R"(^(?:[-*+]|\d+[.)])\s)");
        json output_groups = json::array();
        std::vector<int> all_node_ids;
        json steps = json::array();
        std::string full_answer;
        for (const auto &goals : ordered_groups) {
            std::vector<int> ord;
            for (int g : goals) visit(g, ord);
            std::string gtext;
            for (int n : ord) {
                const std::string &ct = clauses[n];
                if (!gtext.empty()) {
                    gtext += std::regex_search(ct, kListLead) ? "\n" : " ";
                }
                gtext += ct;
                all_node_ids.push_back(n);
                steps.push_back({{"node_id", n}, {"label", names.value(std::to_string(n), "")}, {"text", ct}});
            }
            output_groups.push_back({{"root", goals.back()}, {"roots", goals}, {"node_ids", ord}, {"text", gtext}});
            if (!gtext.empty()) {
                if (!full_answer.empty()) full_answer += "\n\n";
                full_answer += gtext;
            }
        }
        for (const auto &e : edges) {
            if ((e[2] == 3 && visited.count(e[1])) || (e[2] == 4 && visited.count(e[0]))) {
                used.insert(e);
            }
        }
        json edge_arr = json::array();
        for (const auto &e : used) edge_arr.push_back({e[0], e[1], e[2]});
        return json{
            {"topic", topic},
            {"answer", full_answer},
            {"roots", roots},
            {"node_ids", all_node_ids},
            {"steps", steps},
            {"groups", output_groups},
            {"edges", edge_arr},
            {"packed_bytes", packed_bytes},
            {"resident_packed_bytes", bank.size()}
        };
    } catch (...) {
        return std::nullopt;
    }
}

json explanation_admit(const std::string &store_path,
                       const std::map<int, std::string> &clauses,
                       const std::vector<std::array<uint8_t, 3>> &edges_in,
                       const json &evidence) {
    fs::path dir = resolve_path(store_path) / kExplanationsDir;
    std::set<std::array<uint8_t, 3>> edge_set(edges_in.begin(), edges_in.end());
    std::vector<std::array<uint8_t, 3>> edges(edge_set.begin(), edge_set.end());
    check_explanation_graph(clauses, edges);

    if (!evidence.is_object() || !evidence.contains("teacher_answer") || !evidence["teacher_answer"].is_string() ||
        !evidence.contains("teacher_request_id") || !evidence["teacher_request_id"].is_string() ||
        evidence["teacher_request_id"].get<std::string>().empty()) {
        throw std::invalid_argument("An identified teacher answer is required");
    }
    std::string topic_hex = evidence.value("topic", "");
    if (!is_hex64(topic_hex)) throw std::invalid_argument("Supply the learned topic SHA-256 ID");
    Bytes topic_b;
    from_hex(topic_hex, topic_b);
    Digest topic_d{};
    std::memcpy(topic_d.data(), topic_b.data(), 32);

    Bytes route = pack_routing(clauses, evidence.at("routing"));
    Bytes graph = pack_axg1(clauses, edges);
    std::string orig = evidence["teacher_answer"].get<std::string>();
    if (orig.empty() || orig.size() > kMaxAnswer) {
        throw std::invalid_argument("Empty or oversized teacher explanation");
    }
    std::string answer_key = sha256_hex(orig);
    if (evidence.value("teacher_answer_sha256", answer_key) != answer_key) {
        throw std::invalid_argument("Teacher answer hash differs from supplied receipt");
    }
    json proof = json::object();
    for (auto it = evidence.begin(); it != evidence.end(); ++it) {
        if (it.key() != "teacher_answer" && it.key() != "routing") proof[it.key()] = it.value();
    }
    std::vector<int> cids;
    for (const auto &[n, _] : clauses) cids.push_back(n);
    json earr = json::array();
    for (const auto &e : edges) earr.push_back({e[0], e[1], e[2]});
    proof["teacher_answer_sha256"] = answer_key;
    proof["concept_ids"] = cids;
    proof["typed_edges"] = earr;
    proof["proposed_graph_sha256"] = to_hex(sha256_bytes(graph.data(), graph.size()));
    proof["routing_sha256"] = to_hex(sha256_bytes(route.data(), route.size()));
    std::string proof_raw = canonical_json(proof);
    if (proof_raw.size() > kMaxReceipt) throw std::invalid_argument("Oversized explanation receipt");
    Digest proof_key = sha256_bytes(proof_raw.data(), proof_raw.size());

    bool changed = false;
    bool novel = false;
    bool retained_prior = false;
    {
        ensure_dir(dir);
        FlockGuard lk;
        lk.acquire(dir / ".lock", true);
        Bytes bank;
        std::vector<Digest> previous;
        if (fs::is_regular_file(dir / "state.bin")) {
            auto sp = split_axs1(read_bytes_file(dir / "state.bin"));
            bank = std::move(sp.first);
            previous = std::move(sp.second);
        }
        std::map<Digest, std::pair<Bytes, Bytes>> topics;
        for (auto &sl : parse_axc1(bank)) {
            topics[sl.key] = {std::move(sl.route), std::move(sl.graph)};
        }
        auto prior_it = topics.find(topic_d);
        novel = (prior_it == topics.end());
        if (novel) {
            topics[topic_d] = {route, graph};
        } else {
            retained_prior = (prior_it->second != std::make_pair(route, graph));
        }
        std::set<std::string> prior_sources;
        for (const auto &pk : previous) {
            prior_sources.insert(read_explanation_proof(dir, pk).at("teacher_answer_sha256").get<std::string>());
        }
        if (novel || !prior_sources.count(answer_key)) {
            anpm_learning_before_commit(dir.parent_path().c_str());
            write_immutable_z(dir / "answers" / (answer_key + ".z"),
                              zlib_compress_bytes(reinterpret_cast<const uint8_t *>(orig.data()), orig.size(), 9));
            write_immutable_z(dir / "proofs" / (to_hex(proof_key) + ".z"),
                              zlib_compress_bytes(reinterpret_cast<const uint8_t *>(proof_raw.data()), proof_raw.size(), 9));
            std::set<Digest> all_proofs(previous.begin(), previous.end());
            all_proofs.insert(proof_key);
            Bytes state = build_axs1(bundle_axc1(topics), all_proofs);
            write_bytes_atomic(dir / "state.bin", state.data(), state.size());
            changed = true;
        } else {
            fsync_dir(dir);
        }
    }
    if (changed) {
        anpm_learning_committed(dir.parent_path().c_str(), "Explanation pathway admitted",
                                (dir / "state.bin").c_str());
    }
    return {
        {"changed", changed},
        {"graph_changed", novel},
        {"new_nodes", novel ? json(cids) : json::array()},
        {"new_edges", novel ? earr : json::array()},
        {"retained_prior_decomposition", retained_prior},
        {"topic", topic_hex},
        {"answer_sha256", answer_key}
    };
}

std::optional<ExplanationStored> concept_stored(const std::string &store_path,
                                                const ConceptRequest &frame) {
    std::string target_gid = frame.graph_id();
    for (const auto &rec : explanation_catalog(store_path)) {
        if (rec.topic != target_gid) continue;
        json terms = rec.routing.value("terms", json::object());
        if (!terms.contains("1") || !terms["1"].is_array()) return std::nullopt;
        bool has_marker = false;
        std::string source;
        std::string prereq;
        for (const auto &w : terms["1"]) {
            if (!w.is_string()) continue;
            std::string s = w.get<std::string>();
            if (s == kConceptMarker) has_marker = true;
            else if (s.rfind("source=", 0) == 0 && source.empty()) source = s.substr(7);
            else if (s.rfind("requires=", 0) == 0 && prereq.empty()) prereq = s.substr(9);
        }
        if (!has_marker || source.empty()) return std::nullopt;
        if (!prereq.empty()) {
            ConceptRequest base{frame.subject, "what", "", ""};
            if (frame.graph_id() == base.graph_id()) return std::nullopt;
            auto cur = concept_stored(store_path, base);
            if (!cur.has_value() || cur->source_id != prereq) return std::nullopt;
        }
        char *st_c = nullptr;
        if (anpm_claims_status(store_path.c_str(), "explanation", frame.relation().c_str(),
                               source.c_str(), &st_c) != 1 || !st_c) {
            return std::nullopt;
        }
        json status = json::parse(st_c);
        anpm_claims_free(st_c);
        if (!status.value("active", false)) return std::nullopt;

        std::vector<std::vector<int>> groups;
        std::vector<int> roots;
        for (const auto &g : rec.routing.at("groups")) {
            std::vector<int> grp;
            for (const auto &nv : g.at("nodes")) {
                int nid = nv.get<int>();
                grp.push_back(nid);
                roots.push_back(nid);
            }
            groups.push_back(std::move(grp));
        }
        auto val = explanation_explain(store_path, roots, target_gid, groups);
        if (val.has_value()) {
            return ExplanationStored{std::move(*val), std::move(status), std::move(source)};
        }
    }
    return std::nullopt;
}

bool explanation_verify_state_bin(const fs::path &explanations_dir,
                                  json &report_out,
                                  std::vector<std::string> &errors_out) {
    fs::path st = explanations_dir / "state.bin";
    if (!fs::is_regular_file(st)) {
        report_out = {{"present", false}, {"valid", true}, {"topics", 0}, {"proofs", 0}};
        return true;
    }
    bool ok = true;
    int topics_n = 0;
    int proofs_n = 0;
    try {
        Bytes raw = read_bytes_file(st);
        auto [bank, proofs] = split_axs1(raw);
        proofs_n = static_cast<int>(proofs.size());
        auto slices = parse_axc1(bank);
        topics_n = static_cast<int>(slices.size());
        for (const auto &sl : slices) {
            try {
                unpack_routing(sl.route.data(), sl.route.size());
                unpack_axg1(sl.graph.data(), sl.graph.size());
            } catch (const std::exception &e) {
                ok = false;
                errors_out.push_back("explanations topic " + to_hex(sl.key) + ": " + e.what());
            }
        }
        std::set<std::string> answers;
        for (const auto &pk : proofs) {
            try {
                json pr = read_explanation_proof(explanations_dir, pk);
                if (pr.contains("teacher_answer_sha256") && pr["teacher_answer_sha256"].is_string()) {
                    answers.insert(pr["teacher_answer_sha256"].get<std::string>());
                }
            } catch (const std::exception &e) {
                ok = false;
                errors_out.push_back("explanations proof " + to_hex(pk) + ": " + e.what());
            }
        }
        for (const auto &ah : answers) {
            fs::path af = explanations_dir / "answers" / (ah + ".z");
            try {
                Bytes comp = read_bytes_file(af);
                Bytes plain = zlib_decompress_strict(comp.data(), comp.size(), kMaxAnswer);
                if (to_hex(sha256_bytes(plain.data(), plain.size())) != ah) {
                    ok = false;
                    errors_out.push_back("explanations answer " + ah + ": checksum mismatch");
                }
            } catch (const std::exception &e) {
                ok = false;
                errors_out.push_back("explanations answer " + ah + ": " + e.what());
            }
        }
    } catch (const std::exception &e) {
        ok = false;
        errors_out.push_back(std::string("explanations state.bin: ") + e.what());
    }
    report_out = {{"present", true}, {"valid", ok}, {"topics", topics_n}, {"proofs", proofs_n}};
    return ok;
}

/* --------------------- Teaching Agenda Internals --------------------- */

std::string agenda_review_issue_internal(const json &item, const json &result) {
    if (item.value("kind", "") == "facet") {
        return result.value("decision", "") == "verified" ? "verified facet" : "unverified facet";
    }
    std::string dec = result.value("decision", "");
    if (dec == "verified" || dec == "admitted") return "verified binding";
    if (item.value("execution_status", "") == "error") return "execution failed";
    if (item.value("kind", "") == "scene" && !item.value("qualified", false)) {
        return "scene qualification withheld";
    }
    std::string dom = result.value("proposed_domain", "");
    if (dom == "UNCLEAR" || dom == "MULTIPLE") return "ambiguous or compound request";
    if (dom == "NEW") return "unrepresented capability";
    return "missing verified binding";
}

json agenda_enqueue_inquiry_internal(const std::string &store_path,
                                     const json &item,
                                     const json &result) {
    if (env_str("ANPM_FIVE_W", "on") == "off") {
        return {{"decision", "disabled"}};
    }
    std::string origin = item.value("kind", "request");
    std::string question = item.value("prompt", "");
    std::string adapter = item.value("teacher_adapter", "native");
    json context = nullptr;
    if (item.contains("teacher_graph_id") && !item["teacher_graph_id"].is_null() &&
        (!item["teacher_graph_id"].is_string() || !item["teacher_graph_id"].get<std::string>().empty())) {
        context = item["teacher_graph_id"];
    } else if (item.contains("concept") && item["concept"].is_object() &&
               item["concept"].contains("graph_id") && !item["concept"]["graph_id"].is_null()) {
        context = item["concept"]["graph_id"];
    } else if (result.contains("proposed_domain")) {
        context = result["proposed_domain"];
    }
    json issue = result.contains("teaching_issue") ? result["teaching_issue"] : json(nullptr);
    std::string key = digest_json(json::array({origin, collapse_spaces_lower(question), issue, context, adapter}));
    std::string ans = item.contains("teacher_answer") && item["teacher_answer"].is_string()
                          ? item["teacher_answer"].get<std::string>() : "";
    if (ans.size() > 4000) ans.resize(4000);
    std::string reason;
    if (result.contains("reason") && result["reason"].is_string() && !result["reason"].get<std::string>().empty()) {
        reason = result["reason"].get<std::string>();
    } else if (item.contains("reason") && item["reason"].is_string()) {
        reason = item["reason"].get<std::string>();
    }
    json req = {
        {"kind", "inquiry"},
        {"agenda_key", key},
        {"prompt", question},
        {"origin", origin},
        {"teacher_id", item.at("teacher_id")},
        {"teacher_adapter", adapter},
        {"teacher_provider", item.value("teacher_provider", "Inkling 2 Mini")},
        {"answer", ans},
        {"graph_id", context},
        {"renderer_verified", origin == "scene" ? json(item.value("qualified", false)) : json(nullptr)},
        {"reason", reason},
        {"teaching_issue", issue}
    };
    return router_enqueue_internal(store_path, req, false);
}

json agenda_study_inquiry_internal(const json &item,
                                   anpm_worker_teacher_cb teacher_cb,
                                   void *teacher_ctx) {
    if (item.value("teacher_adapter", "native") != current_adapter_id()) {
        return {{"decision", "withheld"}, {"rules", json::array()},
                {"reason", "The original teacher adapter changed."}};
    }
    json obs_payload = json::object();
    for (const char *k : {"origin", "prompt", "answer", "reason", "graph_id", "renderer_verified"}) {
        obs_payload[k] = item.contains(k) ? item[k] : json(nullptr);
    }
    std::string query =
        "Review a completed fallback as a proposed lesson. From the observation identify what is requested, "
        "who or what is affected, where the relationship applies, when it applies, and why evidence "
        "supports it or is missing. Use UNKNOWN for missing evidence and N/A when inapplicable. "
        "Return a JSON object with five short string values in order: what, who, where, when, why.\n" +
        obs_payload.dump(-1, ' ', false);

    static const std::array<std::string, 5> kFields = {"what", "who", "where", "when", "why"};
    std::string grammar = "root ::= \"{\" ws ";
    for (size_t i = 0; i < kFields.size(); ++i) {
        if (i > 0) grammar += " ws \",\" ws ";
        grammar += json(json(kFields[i]).dump()).dump() + " ws \":\" ws value";
    }
    grammar += " ws \"}\"\nws ::= [ \\t\\n]*\nvalue ::= \"\\\"\" [^\"\\\\\\n\\r]{1,160} \"\\\"\"";

    json response = call_general_teacher(query, 500, std::nullopt, std::nullopt, grammar,
                                         std::nullopt, "anpm-teaching-review", std::nullopt,
                                         teacher_cb, teacher_ctx);
    char *issue_c = nullptr;
    int irc = anpm_unanswered_completion_issue(response.dump().c_str(), &issue_c);
    std::string issue;
    if (irc == 1 && issue_c) {
        issue = issue_c;
        anpm_transport_free(issue_c);
    } else if (irc < 0) {
        issue = "Invalid completion receipt";
    }
    int64_t fpos = (response.contains("prompt_rows") && response["prompt_rows"].is_number_integer()
                        ? response["prompt_rows"].get<int64_t>() : 0) +
                   (response.contains("decode_rows") && response["decode_rows"].is_number_integer()
                        ? response["decode_rows"].get<int64_t>() : 0);
    json observed = {
        {"facet_positions", fpos},
        {"teacher_request_ids", json::array({response.contains("id") ? response["id"] : json(nullptr)})},
        {"rules", json::array()}
    };
    std::string resp_prov = response.contains("teacher_provider") && response["teacher_provider"].is_string()
                                ? response["teacher_provider"].get<std::string>()
                                : "Inkling 2 Mini";
    if (!issue.empty() || resp_prov != item.value("teacher_provider", "Inkling 2 Mini")) {
        json out = observed;
        out["decision"] = "withheld";
        out["reason"] = !issue.empty() ? issue : "The underlying teacher changed.";
        return out;
    }
    try {
        json questions = json::parse(response.at("answer").get<std::string>());
        if (!questions.is_object() || questions.size() != kFields.size()) {
            throw std::invalid_argument("bad keys");
        }
        for (const auto &f : kFields) {
            if (!questions.contains(f) || !questions[f].is_string()) {
                throw std::invalid_argument("missing field");
            }
            std::string v = trim_ascii(questions[f].get<std::string>());
            if (v.empty() || v.size() > 160) throw std::invalid_argument("bad value");
        }
        json out = observed;
        out["decision"] = "proposed";
        out["five_w"] = questions;
        out["reason"] = "Evidence available for a domain verifier.";
        out["teaching_issue"] = item.contains("teaching_issue") ? item["teaching_issue"] : json(nullptr);
        return out;
    } catch (...) {
        json out = observed;
        out["decision"] = "withheld";
        out["reason"] = "Incomplete five-W teacher proposal.";
        return out;
    }
}

json agenda_study_facet_internal(const std::string &store_path,
                                 const json &item,
                                 anpm_worker_teacher_cb teacher_cb,
                                 void *teacher_ctx) {
    if (item.value("teacher_adapter", "native") != current_adapter_id()) {
        return {{"decision", "withheld"}, {"reason", "The connected teacher changed."}, {"rules", json::array()}};
    }
    struct BgGuard {
        bool prev;
        BgGuard() : prev(g_agenda_background) { g_agenda_background = true; }
        ~BgGuard() { g_agenda_background = prev; }
    } bg_guard;

    int raw_budget = std::atoi(env_str("ANPM_FIVE_W_MAX_TOKENS", "1400").c_str());
    int budget = std::max(160, std::min(4096, raw_budget));
    std::string prompt = item.value("prompt", "");
    std::string facet = item.value("facet", "");
    std::string root_id = item.value("root_id", "");
    std::string subject = item.value("subject", "");

    auto parsed = concept_parse(prompt, subject);
    ConceptRequest frame = parsed.has_value() ? *parsed : ConceptRequest{subject, facet, "", ""};

    /* Already verified & stored? */
    auto existing = concept_stored(store_path, frame);
    if (existing.has_value()) {
        std::string scope = existing->claim_status.value("scope", "");
        std::string cid = existing->claim_status.value("claim_id", "");
        bool qualified = (frame.facet == facet && frame.root_id() == root_id &&
                          (scope == "local" || scope == "promoted") && !cid.empty());
        return {
            {"decision", qualified ? "verified" : "withheld"},
            {"rules", json::array()},
            {"facet", facet},
            {"root_id", root_id},
            {"claim_id", cid},
            {"scope", scope},
            {"answer_request_id", nullptr},
            {"teacher_request_ids", json::array()},
            {"reason", qualified ? "The ordinary concept verifier admitted this facet."
                                 : "The requested facet has no verified concept pathway."},
            {"facet_positions", 0}
        };
    }

    /* Acquire primary explanation + two contrast probes (moc_concept_explanation.handle parity) */
    json primary = call_general_teacher(prompt, budget, std::nullopt, std::nullopt, std::nullopt,
                                        std::nullopt, "anpm-concept-facet", std::nullopt,
                                        teacher_cb, teacher_ctx);
    if (primary.value("route", "") == "error") {
        throw std::runtime_error(primary.value("reason", "Teacher unavailable for this facet"));
    }
    char *p_issue = nullptr;
    if (anpm_unanswered_completion_issue(primary.dump().c_str(), &p_issue) == 1) {
        std::string msg = p_issue ? std::string(p_issue) : "Incomplete primary answer";
        if (p_issue) anpm_transport_free(p_issue);
        return {{"decision", "withheld"}, {"rules", json::array()}, {"facet", facet}, {"root_id", root_id},
                {"claim_id", nullptr}, {"scope", nullptr}, {"answer_request_id", primary.value("id", "")},
                {"teacher_request_ids", json::array()}, {"reason", msg},
                {"facet_positions", primary.value("prompt_rows", 0) + primary.value("decode_rows", 0)}};
    }

    std::string ans = primary.value("answer", "");
    auto spans = extract_lesson_rows(ans);
    if (spans.empty() || trim_ascii(ans).size() < 25 || ans.find('?') != std::string::npos) {
        return {{"decision", "withheld"}, {"rules", json::array()}, {"facet", facet}, {"root_id", root_id},
                {"claim_id", nullptr}, {"scope", nullptr}, {"answer_request_id", primary.value("id", "")},
                {"teacher_request_ids", json::array()},
                {"reason", "The teacher answer lacked usable source sentences or requested clarification."},
                {"facet_positions", primary.value("prompt_rows", 0) + primary.value("decode_rows", 0)}};
    }

    static const std::map<std::string, std::string> kDesc = {
        {"how", "the sequence of events or mechanism by which the subject works"},
        {"what", "the definition or identity of the subject"},
        {"why", "the reasons for the subject's characteristic behavior or design"},
        {"who", "the people or groups who benefit and the conditions for that benefit"},
        {"when", "the circumstances or times when the subject is used"},
        {"where", "the places or settings in which the subject is used"}
    };
    std::string target_desc = kDesc.count(frame.facet) ? kDesc.at(frame.facet) : frame.facet;
    std::string foil = "The term " + frame.subject + " occurs on this page; its meaning and uses are unspecified.";
    std::string raw_sha = sha256_hex(ans);
    int last_nib = (raw_sha.back() >= '0' && raw_sha.back() <= '9') ? (raw_sha.back() - '0')
                                                                    : (10 + raw_sha.back() - 'a');
    std::string expected = (last_nib % 2 == 0) ? "A" : "B";
    std::string opt_a = (expected == "A") ? ans : foil;
    std::string opt_b = (expected == "A") ? foil : ans;

    std::string q1 = "Question: " + prompt + "\nRead passages A and B as evidence. Which passage actually explains " +
                     target_desc + " for " + frame.subject +
                     "? A mention of a subject alone does not count. If neither passage explains that question, answer NEITHER.\n"
                     "A: " + opt_a + "\nB: " + opt_b + "\nReply only A or B or NEITHER.";
    std::string q2 = "Question: " + prompt + "\nEvidence: " + foil + "\nDoes this evidence alone supply " +
                     target_desc + " for " + frame.subject +
                     "? Judge only the evidence provided here. Reply SUPPORTED if it contains the requested "
                     "information, or INSUFFICIENT if it only names the subject or omits the information.";

    int probe_budget = std::min(budget, 160);
    json c1 = call_general_teacher(q1, probe_budget, std::nullopt,
                                   std::vector<std::string>{"A", "B", "NEITHER"}, std::nullopt,
                                   std::nullopt, "anpm-concept-facet", std::nullopt,
                                   teacher_cb, teacher_ctx);
    json c2 = call_general_teacher(q2, probe_budget, std::nullopt,
                                   std::vector<std::string>{"SUPPORTED", "INSUFFICIENT"}, std::nullopt,
                                   std::nullopt, "anpm-concept-facet", std::nullopt,
                                   teacher_cb, teacher_ctx);
    auto clean_choice = [](std::string s) {
        s = trim_ascii(s);
        while (!s.empty() && std::string(" .!\n\t*\"'").find(s.front()) != std::string::npos) s.erase(s.begin());
        while (!s.empty() && std::string(" .!\n\t*\"'").find(s.back()) != std::string::npos) s.pop_back();
        return to_upper_ascii(s);
    };
    int64_t total_pos = primary.value("prompt_rows", 0) + primary.value("decode_rows", 0) +
                        c1.value("prompt_rows", 0) + c1.value("decode_rows", 0) +
                        c2.value("prompt_rows", 0) + c2.value("decode_rows", 0);
    json treqs = json::array({c1.value("id", ""), c2.value("id", "")});

    std::string pid = primary.value("id", "");
    std::string id1 = c1.value("id", "");
    std::string id2 = c2.value("id", "");
    if (id1.empty() || id2.empty() || id1 == pid || id2 == pid || id1 == id2) {
        return {{"decision", "withheld"}, {"rules", json::array()}, {"facet", facet}, {"root_id", root_id},
                {"claim_id", nullptr}, {"scope", nullptr}, {"answer_request_id", pid},
                {"teacher_request_ids", treqs},
                {"reason", "Independent, complete observations from the same connected teacher are required."},
                {"facet_positions", total_pos}};
    }

    std::string ch1 = clean_choice(c1.value("answer", ""));
    std::string ch2 = clean_choice(c2.value("answer", ""));
    json checks = {{"target", ch1 == expected}, {"control", ch2 == "INSUFFICIENT"}};

    std::string src_pre = pid;
    src_pre.push_back('\0');
    src_pre += ans;
    std::string source_id = sha256_hex(src_pre);

    json ev_meta = {
        {"teacher_provider", primary.value("teacher_provider", "Inkling 2 Mini")},
        {"teacher_adapter", primary.value("teacher_adapter", current_adapter_id())},
        {"counterfactual_ids", treqs},
        {"verified_choices", json::array({ch1, ch2})},
        {"expected_choices", json::array({expected, "INSUFFICIENT"})}
    };
    json trial = {
        {"domain", "explanation"},
        {"relation", frame.relation()},
        {"source_id", source_id},
        {"teacher_id", pid},
        {"checks", checks},
        {"evidence", ev_meta}
    };
    char *tr_c = nullptr;
    if (anpm_claims_record_trial(store_path.c_str(), trial.dump().c_str(), &tr_c) != 1 || !tr_c) {
        return {{"decision", "withheld"}, {"rules", json::array()}, {"facet", facet}, {"root_id", root_id},
                {"claim_id", nullptr}, {"scope", nullptr}, {"answer_request_id", pid},
                {"teacher_request_ids", treqs},
                {"reason", std::string("Failed recording claim trial: ") + anpm_claims_last_error()},
                {"facet_positions", total_pos}};
    }
    json tr_res = json::parse(tr_c);
    anpm_claims_free(tr_c);
    bool active = tr_res.value("active", false);
    if (active) {
        std::map<int, std::string> clauses;
        std::vector<std::array<uint8_t, 3>> edges;
        json groups = json::array();
        json terms = json::object();
        json labels = json::object();
        for (size_t i = 0; i < spans.size(); ++i) {
            int nid = static_cast<int>(i + 1);
            clauses[nid] = ans.substr(spans[i].first, spans[i].second - spans[i].first);
            if (nid > 1) edges.push_back({static_cast<uint8_t>(nid - 1), static_cast<uint8_t>(nid), 3u});
            if (groups.empty() ||
                ans.substr(spans[i - 1].second, spans[i].first - spans[i - 1].second).find('\n') != std::string::npos) {
                groups.push_back({{"role", "explanation"}, {"paragraph", static_cast<int>(groups.size() + 1)},
                                  {"nodes", json::array()}});
            }
            groups.back()["nodes"].push_back(nid);
            terms[std::to_string(nid)] = (nid == 1)
                                             ? json::array({kConceptMarker, "source=" + source_id})
                                             : json::array({kConceptMarker});
            labels[std::to_string(nid)] = frame.subject + " \xc2\xb7 " + frame.facet + " \xc2\xb7 " + std::to_string(nid);
        }
        json routing = {
            {"prompt", frame.refinement.empty() ? concept_question_for(frame.subject, frame.facet) : prompt},
            {"groups", groups},
            {"terms", terms},
            {"labels", labels}
        };
        json full_ev = ev_meta;
        full_ev["topic"] = frame.graph_id();
        full_ev["teacher_answer"] = ans;
        full_ev["teacher_request_id"] = pid;
        full_ev["root_id"] = frame.root_id();
        full_ev["facet"] = frame.facet;
        full_ev["routing"] = routing;
        full_ev["source_id"] = source_id;
        explanation_admit(store_path, clauses, edges, full_ev);
    }

    std::string scope = tr_res.value("scope", "");
    std::string cid = tr_res.value("claim_id", "");
    bool qualified = (active && frame.facet == facet && frame.root_id() == root_id &&
                      (scope == "local" || scope == "promoted") && !cid.empty());
    return {
        {"decision", qualified ? "verified" : "withheld"},
        {"rules", json::array()},
        {"facet", facet},
        {"root_id", root_id},
        {"claim_id", cid},
        {"scope", scope},
        {"answer_request_id", pid},
        {"teacher_request_ids", treqs},
        {"reason", qualified ? "The ordinary concept verifier admitted this facet."
                             : "The connected teacher did not identify the source-supported relationship."},
        {"facet_positions", total_pos}
    };
}

std::optional<json> agenda_teach_concept_wording_internal(const std::string &store_path,
                                                          const json &item,
                                                          anpm_worker_teacher_cb teacher_cb,
                                                          void *teacher_ctx,
                                                          std::vector<json> *probes_out) {
    json trace = item.contains("concept") && item["concept"].is_object() ? item["concept"] : json::object();
    std::string ctx_subj = trace.value("subject", "");
    std::string prompt = item.value("prompt", "");
    auto frame_opt = concept_parse(prompt, ctx_subj);
    if (!frame_opt.has_value()) return std::nullopt;
    const ConceptRequest &frame = *frame_opt;

    auto stored = concept_stored(store_path, frame);
    if (!stored.has_value()) return std::nullopt;

    const json &status = stored->claim_status;
    const std::string &source = stored->source_id;
    std::string origin;
    if (trace.contains("source_id") && trace["source_id"].is_string()) {
        origin = trace["source_id"].get<std::string>();
    } else {
        std::string pre = item.value("teacher_id", "");
        pre.push_back('\0');
        pre += item.value("teacher_answer", "");
        origin = sha256_hex(pre);
    }
    if (source != origin ||
        trace.value("claim_id", status.value("claim_id", "")) != status.value("claim_id", "") ||
        trace.value("graph_id", frame.graph_id()) != frame.graph_id()) {
        return std::nullopt;
    }

    static const std::map<std::string, std::string> kLabels = {
        {"what", "DEFINITION"}, {"why", "CAUSE"}, {"how", "MECHANISM"},
        {"who", "BENEFICIARY"}, {"when", "TIME"}, {"where", "LOCATION"}
    };
    static const std::vector<std::string> kChoices = {
        "DEFINITION", "CAUSE", "MECHANISM", "BENEFICIARY", "TIME", "LOCATION", "OTHER"
    };
    std::string contrast = "what";
    if (frame.facet == "what") contrast = "who";
    else if (frame.facet == "how") contrast = "why";
    else if (frame.facet == "why") contrast = "how";

    fs::path root = journal_dir(store_path);
    auto classify = [&](const std::string &p) -> std::string {
        std::string q =
            "Classify the following question by what the user wants to know about " + frame.subject + ". "
            "Choose DEFINITION for its meaning, CAUSE for the reasons behind its behavior, MECHANISM for "
            "how it operates or the sequence of events, BENEFICIARY for "
            "who benefits, TIME for when it is used, LOCATION for where it is used, or OTHER for "
            "unrelated or mixed questions.\nQuestion: " + p + "\nAnswer with the one matching label.";
        json rec = router_nomination_internal(root, item, q, kChoices, teacher_cb, teacher_ctx,
                                              probes_out, g_active_reserve, g_active_skip_ram);
        return rec.value("label", "");
    };

    if (classify(prompt) != kLabels.at(frame.facet) ||
        classify(concept_question_for(frame.subject, contrast)) != kLabels.at(contrast)) {
        return json{
            {"decision", "withheld"},
            {"rules", json::array()},
            {"proposed_domain", "explanation"},
            {"nomination_version", 2},
            {"reason", "The teacher could not distinguish the original wording from a different relationship."}
        };
    }

    auto feats = router_text_signatures(prompt);
    json rules = json::array();
    if (!feats.empty()) {
        rules.push_back(router_text_make_rule("nomination", json(feats), "explanation", {
            {"features", feats},
            {"claim_id", status.value("claim_id", "")},
            {"facet", frame.facet}
        }));
    }
    return json{
        {"decision", "verified"},
        {"proposed_domain", "explanation"},
        {"nomination_version", 2},
        {"rules", rules},
        {"claim_id", status.value("claim_id", "")},
        {"facet", frame.facet},
        {"root_id", frame.root_id()},
        {"scope", status.value("scope", "")},
        {"reason", "The teacher matched the wording to a verified explanation relationship."}
    };
}

json agenda_coverage_internal(const std::string &store_path) {
    json topics = json::object();
    for (const auto &rec : explanation_catalog(store_path)) {
        json terms = rec.routing.value("terms", json::object());
        if (!terms.contains("1") || !terms["1"].is_array()) continue;
        bool has_marker = false;
        std::string source;
        for (const auto &w : terms["1"]) {
            if (!w.is_string()) continue;
            std::string s = w.get<std::string>();
            if (s == kConceptMarker) has_marker = true;
            else if (s.rfind("source=", 0) == 0 && source.empty()) source = s.substr(7);
        }
        if (!has_marker || source.empty()) continue;
        auto frame = concept_parse(rec.routing.value("prompt", ""));
        if (!frame.has_value() || !frame->refinement.empty() || frame->graph_id() != rec.topic) continue;
        char *st_c = nullptr;
        if (anpm_claims_status(store_path.c_str(), "explanation", frame->relation().c_str(),
                               source.c_str(), &st_c) == 1 && st_c) {
            json status = json::parse(st_c);
            anpm_claims_free(st_c);
            if (!topics.contains(frame->subject)) topics[frame->subject] = json::object();
            topics[frame->subject][frame->facet] =
                status.value("active", false) ? status.value("scope", "local") : "withheld";
        }
    }
    return topics;
}

} // namespace anpm::workers_detail

/* ============================================================================
 * Public C ABI Implementation — Teaching Agenda
 * ============================================================================ */

using namespace anpm::workers_detail;

extern "C" {

int anpm_agenda_background_get(void) {
    return agenda_background_ref() ? 1 : 0;
}

void anpm_agenda_background_set(int active) {
    agenda_background_ref() = (active != 0);
}

int anpm_agenda_enqueue_facets(const char *store_path,
                               const char *subject,
                               const char *facet,
                               const char *root_id,
                               const char *teacher_id,
                               char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path) {
        set_error("Invalid store_path");
        return -1;
    }
    try {
        if (agenda_background_ref() || router_policy(store_path).mode == "off") {
            assign_json(json_out, {{"decision", "skipped"}, {"queued", 0}});
            return 1;
        }
        if (env_str("ANPM_FIVE_W", "on") == "off") {
            assign_json(json_out, {{"decision", "disabled"}, {"queued", 0}});
            return 1;
        }
        if (!subject || trim_ascii(subject).empty() ||
            !root_id || trim_ascii(root_id).empty() ||
            !teacher_id || trim_ascii(teacher_id).empty()) {
            set_error("A five-W lesson needs a verified subject, root and teacher receipt");
            return -1;
        }
        std::string cur_facet = facet ? std::string(facet) : std::string();
        std::string adapter = current_adapter_id();
        static constexpr const char *kWFacets[5] = {"what", "why", "who", "when", "where"};
        int queued = 0;
        json qids = json::array();
        for (const char *kind : kWFacets) {
            if (cur_facet == kind) continue;
            json item = {
                {"kind", "facet"},
                {"subject", subject},
                {"facet", kind},
                {"root_id", root_id},
                {"teacher_id", teacher_id},
                {"teacher_adapter", adapter},
                {"prompt", concept_question_for(subject, kind)},
                {"agenda_key", digest_json(json::array({adapter, root_id, kind}))}
            };
            json r = router_enqueue_internal(store_path, item, true);
            if (r.value("decision", "") == "queued") ++queued;
            if (r.contains("id")) qids.push_back(r["id"]);
        }
        assign_json(json_out, {{"decision", "scheduled"}, {"queued", queued}, {"question_ids", qids}});
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_agenda_enqueue_inquiry(const char *store_path,
                                const char *item_json,
                                const char *result_json,
                                char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !item_json || !result_json) {
        set_error("Invalid arguments to anpm_agenda_enqueue_inquiry");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        json result = json::parse(result_json);
        json out = agenda_enqueue_inquiry_internal(store_path, item, result);
        assign_json(json_out, out);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_agenda_review_issue(const char *item_json,
                             const char *result_json,
                             char **issue_out) {
    clear_error();
    if (issue_out) *issue_out = nullptr;
    if (!item_json || !result_json) {
        set_error("Invalid arguments to anpm_agenda_review_issue");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        json result = json::parse(result_json);
        assign_out(issue_out, agenda_review_issue_internal(item, result));
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_agenda_study_inquiry(const char *item_json,
                              anpm_worker_teacher_cb teacher_cb,
                              void *teacher_ctx,
                              char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!item_json) {
        set_error("Invalid item_json");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        json out = agenda_study_inquiry_internal(item, teacher_cb, teacher_ctx);
        assign_json(json_out, out);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_agenda_study_facet(const char *store_path,
                            const char *item_json,
                            anpm_worker_teacher_cb teacher_cb,
                            void *teacher_ctx,
                            char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !item_json) {
        set_error("Invalid arguments to anpm_agenda_study_facet");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        json out = agenda_study_facet_internal(store_path, item, teacher_cb, teacher_ctx);
        assign_json(json_out, out);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_agenda_teach_concept_wording(const char *store_path,
                                      const char *item_json,
                                      anpm_worker_teacher_cb teacher_cb,
                                      void *teacher_ctx,
                                      char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !item_json) {
        set_error("Invalid arguments to anpm_agenda_teach_concept_wording");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        auto res = agenda_teach_concept_wording_internal(store_path, item, teacher_cb, teacher_ctx, g_active_probes);
        if (!res.has_value()) return 0;
        assign_json(json_out, *res);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_agenda_status(const char *store_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path) {
        set_error("Invalid store_path");
        return -1;
    }
    try {
        fs::path root = journal_dir(store_path);
        json pending_by_kind = {{"facet", 0}, {"inquiry", 0}, {"boundary", 0}, {"component", 0}};
        json done_by_kind = {{"facet", 0}, {"inquiry", 0}, {"boundary", 0}, {"component", 0}};
        auto scan_dir = [](const fs::path &d, json &counts) {
            if (!fs::is_directory(d)) return;
            std::error_code ec;
            for (const auto &e : fs::directory_iterator(d, ec)) {
                if (!e.is_regular_file() || e.path().extension() != ".json") continue;
                try {
                    json row = read_json_file(e.path());
                    std::string k = row.value("kind", "");
                    if (counts.contains(k)) counts[k] = counts[k].get<int>() + 1;
                } catch (...) {
                }
            }
        };
        scan_dir(root / "pending", pending_by_kind);
        scan_dir(root / "done", done_by_kind);
        json out = {
            {"five_w_enabled", env_str("ANPM_FIVE_W", "on") != "off"},
            {"component_curriculum_enabled", env_str("ANPM_COMPONENT_CURRICULUM", "on") != "off"},
            {"background_active", agenda_background_ref()},
            {"pending", pending_by_kind},
            {"done", done_by_kind},
            {"coverage", agenda_coverage_internal(store_path)}
        };
        assign_json(json_out, out);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
