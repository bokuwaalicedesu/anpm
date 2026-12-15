#include "relations_internal.hpp"

namespace anpm::rel {

/* ============================================================================
 * Thread-local error state & heap allocation helpers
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
 * Shared Closed-Class Word Lists (moc_role_projection.py)
 * ============================================================================ */

const std::unordered_set<std::string> &role_block_words() {
    static const std::unordered_set<std::string> kWords = [] {
        auto toks = split_ws(
            "and or no not neither nor if unless else but except without cannot perhaps maybe may "
            "might could would should possibly probably apparently presumably seems seemed almost "
            "nearly instead falsely never nobody nothing noone anyone anybody anything someone "
            "somebody something everyone everybody everything whoever whatever each unspecified "
            "unknown unidentified named unnamed both one ones none either other others all only "
            "hypothetical supposedly before after until whether why conditionally optionally "
            "approximate approximately unlikely likely possibly undetermined uncertain");
        return std::unordered_set<std::string>(toks.begin(), toks.end());
    }();
    return kWords;
}

const std::unordered_set<std::string> &role_pronoun_words() {
    static const std::unordered_set<std::string> kWords = [] {
        auto toks = split_ws(
            "i me my mine we us our ours you your yours he him his she her hers it its they them "
            "their theirs themselves yourself ourselves myself himself herself itself anyone "
            "person people somebody name someone somebody unknown unnamed anonymous redacted man "
            "woman child parent self friend player actor participant student contestant individual "
            "first second same two three four few many some that this these those false true yes "
            "any all ever nobody noone neither nothing neither somebody who whom whose how what "
            "when where which any another here there such more less most zero several can must "
            "shall whomever whosoever yourselves unclear ambiguous opponent other unknown anybody "
            "mystery witness is has have had was were will be been being does do did did please "
            "suppose assume supposed");
        return std::unordered_set<std::string>(toks.begin(), toks.end());
    }();
    return kWords;
}

const std::unordered_set<std::string> &role_prefix_words() {
    static const std::unordered_set<std::string> kWords = {
        "a", "an", "the", "at", "from", "in", "to", "during", "with", "as", "for", "on", "by", "of"};
    return kWords;
}

/* ============================================================================
 * Role Projection Core (moc_role_projection.py)
 * ============================================================================ */

namespace role {

constexpr const char *VERSION = "actor-projection.v1";
constexpr int LIMIT = 128;

const std::unordered_set<std::string> &grammar_words() {
    static const std::unordered_set<std::string> kGrammar = [] {
        auto toks = split_ws(
            "a an the was who whom which person by to from of for in at against over on with @0 "
            "@1");
        return std::unordered_set<std::string>(toks.begin(), toks.end());
    }();
    return kGrammar;
}

struct ParsedRole {
    std::string question;
    std::string event;
    std::array<std::string, 2> actors;
    std::array<std::array<size_t, 2>, 2> spans;

    json to_json() const {
        return json{
            {"question", question},
            {"event", event},
            {"actors", json::array({actors[0], actors[1]})},
            {"spans", json::array({json::array({spans[0][0], spans[0][1]}),
                                   json::array({spans[1][0], spans[1][1]})})},
        };
    }
};

bool is_valid_q_shape(std::string_view q) {
    if (q.empty()) return false;
    int words = 0;
    size_t i = 0, n = q.size();
    while (i < n) {
        size_t start = i;
        while (i < n && is_ascii_alpha(q[i])) ++i;
        if (i == start) return false;
        ++words;
        if (words > 14) return false;
        if (i == n) break;
        if (q[i] != ' ') return false;
        while (i < n && q[i] == ' ') ++i;
        if (i == n) return false;
    }
    return words >= 1 && words <= 14;
}

bool is_valid_body_shape(std::string_view body) {
    if (body.empty()) return false;
    if (body.back() == '.') body.remove_suffix(1);
    if (body.empty()) return false;
    int words = 0;
    size_t i = 0, n = body.size();
    while (i < n) {
        size_t start = i;
        while (i < n && is_ascii_alpha(body[i])) ++i;
        if (i == start) return false;
        ++words;
        if (words > 20) return false;
        if (i == n) break;
        if (body[i] == ',') ++i;
        if (i >= n || body[i] != ' ') return false;
        while (i < n && body[i] == ' ') ++i;
        if (i == n) return false;
    }
    return words >= 3 && words <= 20;
}

bool is_name_token(std::string_view w) {
    if (w.size() < 2 || w.size() > 22) return false;
    if (!is_ascii_upper(w[0])) return false;
    for (size_t i = 1; i < w.size(); ++i) {
        if (!is_ascii_lower(w[i])) return false;
    }
    return true;
}

std::optional<ParsedRole> parse_prompt(std::string_view prompt) {
    if (prompt.empty() || prompt.size() > 290) return std::nullopt;
    size_t qpos = prompt.find('?');
    if (qpos == std::string_view::npos || prompt.find('?', qpos + 1) != std::string_view::npos) {
        return std::nullopt;
    }
    std::string q = trim_ws(prompt.substr(0, qpos));
    std::string body = trim_ws(prompt.substr(qpos + 1));
    if (!is_valid_q_shape(q) || !is_valid_body_shape(body)) return std::nullopt;
    if (body.size() > 175) return std::nullopt;

    const auto &blk = role_block_words();
    auto check_block = [&](std::string_view s) {
        size_t i = 0, n = s.size();
        while (i < n) {
            if (!is_ascii_alpha(s[i])) {
                ++i;
                continue;
            }
            size_t j = i;
            while (j < n && is_ascii_alpha(s[j])) ++j;
            if (blk.count(ascii_tolower(s.substr(i, j - i)))) return true;
            i = j;
        }
        return false;
    };
    if (check_block(q) || check_block(body)) return std::nullopt;

    if (!body.empty() && body.back() == '.') body.pop_back();

    struct Match {
        size_t start;
        size_t end;
        std::string word;
    };
    std::vector<Match> caps;
    const auto &pronouns = role_pronoun_words();
    const auto &prefixes = role_prefix_words();

    for (size_t i = 0; i < body.size();) {
        if (!is_ascii_alpha(body[i])) {
            ++i;
            continue;
        }
        size_t j = i;
        while (j < body.size() && is_ascii_alpha(body[j])) ++j;
        std::string w = body.substr(i, j - i);
        if (is_all_ascii_lower(w)) {
            i = j;
            continue;
        }
        std::string wl = ascii_tolower(w);
        if (i == 0 && prefixes.count(wl) && w == capitalize_ascii(w)) {
            i = j;
            continue;
        }
        if (!is_name_token(w) || pronouns.count(wl) || prefixes.count(wl)) {
            return std::nullopt;
        }
        caps.push_back({i, j, std::move(w)});
        i = j;
    }

    if (caps.size() != 2 || caps[0].word == caps[1].word) return std::nullopt;
    for (const auto &c : caps) {
        if (count_whole_word_ci(prompt, c.word) != 1) return std::nullopt;
    }

    size_t body_start = prompt.find(body, qpos + 1);
    if (body_start == std::string_view::npos) return std::nullopt;

    ParsedRole out;
    out.question = normalized_ws_lower(q);
    std::string ev = body.substr(0, caps[0].start) + "@0" +
                     body.substr(caps[0].end, caps[1].start - caps[0].end) + "@1" +
                     body.substr(caps[1].end);
    out.event = normalized_ws_lower(ev);
    out.actors = {caps[0].word, caps[1].word};
    out.spans = {std::array<size_t, 2>{body_start + caps[0].start, body_start + caps[0].end},
                 std::array<size_t, 2>{body_start + caps[1].start, body_start + caps[1].end}};
    return out;
}

json reader_key(int slot) {
    return json{{"domain", "text_relation"},
                {"policy", VERSION},
                {"operation", "read_event"},
                {"part", slot}};
}

json graph_key(int table) {
    return json{{"domain", "text_relation"},
                {"policy", VERSION},
                {"operation", "select_actor"},
                {"table", table}};
}

json pack_model(const json &table) {
    return json::array({VERSION, pack_b85_json(table)});
}

bool is_transform_term(std::string_view u) {
    if (u.empty()) return false;
    int words = 0;
    size_t i = 0, n = u.size();
    while (i < n) {
        size_t s = i;
        while (i < n && is_ascii_lower(u[i])) ++i;
        if (i == s) return false;
        ++words;
        if (words > 2) return false;
        if (i == n) break;
        if (u[i] != ' ') return false;
        ++i;
        if (i == n) return false;
    }
    return words == 1 || words == 2;
}

json unpack_model(const json &program) {
    if (!program.is_array() || program.size() != 2 || !program[0].is_string() ||
        program[0].get<std::string>() != VERSION || !program[1].is_string() ||
        program[1].get<std::string>().size() > 65536) {
        throw ValueError("Unrecognized text relation.");
    }
    json x;
    try {
        x = unpack_b85_json(program[1].get<std::string>(), 65536, 131072);
    } catch (const std::exception &) {
        throw ValueError("Corrupt text relation.");
    }
    if (!x.is_object() || !x.contains("table") || !is_json_strict_int(x["table"])) {
        throw ValueError("Incomplete binary relation.");
    }
    int64_t tbl = x["table"].get<int64_t>();
    if ((tbl != 6 && tbl != 9) || !x.contains("topic") || !x["topic"].is_string() ||
        x["topic"].get<std::string>().empty() || x["topic"].get<std::string>().size() > 48 ||
        !x.contains("anchors") || !x["anchors"].is_array() || x["anchors"].size() != 2) {
        throw ValueError("Incomplete binary relation.");
    }
    bool has_parent = x.contains("parent");
    if (has_parent) {
        if (!is_json_strict_int(x["parent"])) throw ValueError("Invalid parent reader.");
        int64_t p = x["parent"].get<int64_t>();
        if (p < 0 || p >= LIMIT) throw ValueError("Invalid parent reader.");
    }
    for (const char *tag : {"q", "e"}) {
        bool subset = (std::strcmp(tag, "e") == 0) && has_parent;
        std::string vk = std::string("veto_") + tag;
        std::unordered_set<std::string> veto_set;
        if (x.contains(vk)) {
            if (!x[vk].is_array()) throw ValueError("Invalid veto list.");
            for (const auto &y : x[vk]) {
                if (!y.is_string()) throw ValueError("Invalid veto list.");
                veto_set.insert(y.get<std::string>());
            }
        }
        if (!x.contains(tag) || !x[tag].is_object()) {
            throw ValueError("Missing roles or event direction.");
        }
        const auto &table = x[tag];
        if (table.empty() || table.size() > 512) {
            throw ValueError("Missing roles or event direction.");
        }
        bool seen0 = false, seen1 = false;
        for (auto it = table.begin(); it != table.end(); ++it) {
            const std::string &k = it.key();
            if (veto_set.count(k)) throw ValueError("Missing roles or event direction.");
            if (!is_json_strict_int(it.value())) throw ValueError("Missing roles or event direction.");
            int64_t v = it.value().get<int64_t>();
            if (v != 0 && v != 1) throw ValueError("Missing roles or event direction.");
            if (v == 0) seen0 = true;
            if (v == 1) seen1 = true;
            if (k.empty() || k.size() > 180) throw ValueError("Invalid relation labels.");
        }
        if (!subset && !(seen0 && seen1)) {
            throw ValueError("Missing roles or event direction.");
        }
    }
    for (const auto &a : x["anchors"]) {
        if (!a.is_string()) throw ValueError("Invalid anchor.");
    }
    if (x.contains("transform")) {
        const auto &hints = x["transform"];
        if (!hints.is_array() || hints.size() > 512) throw ValueError("Invalid substitutions.");
        for (const auto &pair : hints) {
            if (!pair.is_array() || pair.size() != 3 || !pair[0].is_string()) {
                throw ValueError("Invalid substitutions.");
            }
            const std::string kind = pair[0].get<std::string>();
            if (kind != "word" && kind != "prefix") throw ValueError("Invalid substitutions.");
            for (size_t i = 1; i <= 2; ++i) {
                if (!pair[i].is_string() || !is_transform_term(pair[i].get<std::string>())) {
                    throw ValueError("Invalid substitutions.");
                }
            }
        }
    }
    const auto &qmap = x["q"];
    std::string a0 = x["anchors"][0].get<std::string>();
    std::string a1 = x["anchors"][1].get<std::string>();
    if (!qmap.contains(a0) || !qmap.contains(a1) || qmap[a0].get<int>() != 0 ||
        qmap[a1].get<int>() != 1) {
        throw ValueError("Inconsistent anchors.");
    }
    if (x.contains("isolated")) {
        const auto &checked = x["isolated"];
        if (!checked.is_object() || (!checked.empty() && has_parent) || checked.size() > 4) {
            throw ValueError("Invalid single-question evidence.");
        }
        std::unordered_set<std::string> veto_e, veto_q;
        if (x.contains("veto_e")) {
            for (const auto &v : x["veto_e"]) veto_e.insert(v.get<std::string>());
        }
        if (x.contains("veto_q")) {
            for (const auto &v : x["veto_q"]) veto_q.insert(v.get<std::string>());
        }
        for (auto it = checked.begin(); it != checked.end(); ++it) {
            const std::string &phrase = it.key();
            const auto &entry = it.value();
            if (!veto_e.count(phrase) || !entry.is_object() || !entry.contains("equivalent") ||
                !entry["equivalent"].is_string() ||
                !x["e"].contains(entry["equivalent"].get<std::string>()) ||
                !entry.contains("extra") || !entry["extra"].is_object() ||
                entry["extra"].size() > 2) {
                throw ValueError("Inconsistent single-question evidence.");
            }
            for (auto eit = entry["extra"].begin(); eit != entry["extra"].end(); ++eit) {
                if (qmap.contains(eit.key()) || veto_q.count(eit.key()) ||
                    !is_json_strict_int(eit.value())) {
                    throw ValueError("Inconsistent single-question evidence.");
                }
                int64_t val = eit.value().get<int64_t>();
                if (val != 0 && val != 1) {
                    throw ValueError("Inconsistent single-question evidence.");
                }
            }
        }
    }
    return x;
}

std::string emit_event(std::string_view event, const std::array<std::string, 2> &pair) {
    std::string s = replace_all(std::string(event), "@0", pair[0]);
    s = replace_all(std::move(s), "@1", pair[1]);
    return trim_ws(s) + ".";
}

std::string program_signature(const json &program) {
    return sha256_hex(program.at(1).get<std::string>());
}

int choose_bit(int table, int question, int event) {
    return (table >> (question * 2 + event)) & 1;
}

std::string hex2(int table) {
    char buf[8];
    std::snprintf(buf, sizeof(buf), "%02x", table & 0xff);
    return std::string(buf);
}

struct ReaderSource {
    virtual ~ReaderSource() = default;
    virtual std::optional<json> lookup_execution(const json &contract) const = 0;
    virtual std::optional<json> lookup_id(const std::string &hex_digest) const = 0;
    virtual fs::path root_path() const { return {}; }
};

struct DiskReaderSource : ReaderSource {
    const StoreHandle &store;
    explicit DiskReaderSource(const StoreHandle &s) : store(s) {}
    std::optional<json> lookup_execution(const json &contract) const override {
        return store.lookup_execution(contract);
    }
    std::optional<json> lookup_id(const std::string &hex_digest) const override {
        return store.lookup_id(hex_digest, true);
    }
    fs::path root_path() const override { return store.path(); }
};

struct InlineReaderSource : ReaderSource {
    std::vector<json> programs;
    bool selector_ok = true;
    std::optional<json> custom_selectors;

    explicit InlineReaderSource(const json &spec) {
        if (spec.contains("programs") && spec["programs"].is_array()) {
            for (const auto &p : spec["programs"]) {
                if (p.is_object()) {
                    programs.push_back(pack_model(p));
                } else {
                    programs.push_back(p);
                }
            }
            selector_ok = spec.value("selector", true);
            if (spec.contains("selectors") && spec["selectors"].is_object()) {
                custom_selectors = spec["selectors"];
            }
        } else if (spec.contains("table") && spec.contains("q") && spec.contains("e")) {
            programs.push_back(pack_model(spec));
            selector_ok = true;
        }
    }

    std::optional<json> lookup_execution(const json &contract) const override {
        if (contract.contains("table")) {
            int t = contract["table"].get<int>();
            if (custom_selectors) {
                std::string k = std::to_string(t);
                if (custom_selectors->contains(k)) {
                    return json{{"program", (*custom_selectors)[k]}};
                }
                return std::nullopt;
            }
            if (!selector_ok) return std::nullopt;
            return json{{"program", json::array({VERSION, hex2(t)})}};
        }
        int n = contract.value("part", -1);
        if (n >= 0 && static_cast<size_t>(n) < programs.size()) {
            return json{{"program", programs[static_cast<size_t>(n)]}};
        }
        return std::nullopt;
    }

    std::optional<json> lookup_id(const std::string &) const override { return std::nullopt; }
};

struct LoadedReader {
    int slot;
    json data;
    std::string signature;
};

std::vector<LoadedReader> load_readers(const ReaderSource &src) {
    struct BaseInfo {
        std::string sig;
        int table;
        json anchors;
    };
    std::map<int, BaseInfo> bases;
    std::set<int> verified;
    std::vector<LoadedReader> out;

    for (int n = 0; n < LIMIT; ++n) {
        auto rec = src.lookup_execution(reader_key(n));
        if (!rec) break;
        if (!rec->contains("program")) throw ValueError("Missing reader program.");
        const json &prog = (*rec)["program"];
        json data = unpack_model(prog);
        int table = data["table"].get<int>();
        std::string sig = program_signature(prog);
        if (data.contains("parent")) {
            int p = data["parent"].get<int>();
            auto it = bases.find(p);
            if (it == bases.end() || data.value("fingerprint", "") != it->second.sig ||
                table != it->second.table || data["anchors"] != it->second.anchors) {
                throw ValueError("Missing or changed binary reader.");
            }
        } else {
            bases[n] = {sig, table, data["anchors"]};
        }
        if (!verified.count(table)) {
            auto g = src.lookup_execution(graph_key(table));
            json expected_prog = json::array({VERSION, hex2(table)});
            if (!g || !g->contains("program") || (*g)["program"] != expected_prog) {
                throw ValueError("Missing or mismatched binary selector.");
            }
            verified.insert(table);
        }
        out.push_back({n, std::move(data), std::move(sig)});
    }
    return out;
}

std::set<std::pair<std::string, std::string>> lex_bigrams(const json &lex) {
    std::set<std::pair<std::string, std::string>> out;
    for (auto it = lex.begin(); it != lex.end(); ++it) {
        auto ws = split_ws(it.key());
        for (size_t i = 0; i + 1 < ws.size(); ++i) {
            out.emplace(ws[i], ws[i + 1]);
        }
    }
    return out;
}

std::optional<std::pair<int, std::string>> read_field(const json &model, const std::string &field,
                                                      const std::string &text) {
    std::string vk = "veto_" + field;
    if (model.contains(vk) && model[vk].is_array()) {
        for (const auto &v : model[vk]) {
            if (v.is_string() && v.get<std::string>() == text) return std::nullopt;
        }
    }
    const auto &lex = model.at(field);
    if (lex.contains(text)) {
        return std::make_pair(lex[text].get<int>(), text);
    }
    std::map<std::string, int> candidates;
    std::optional<std::set<std::pair<std::string, std::string>>> bigrams_cache;
    if (model.contains("transform") && model["transform"].is_array()) {
        for (const auto &entry : model["transform"]) {
            std::string kind = entry[0].get<std::string>();
            std::string a = entry[1].get<std::string>();
            std::string b = entry[2].get<std::string>();
            std::array<std::pair<std::string, std::string>, 2> dirs = {{{a, b}, {b, a}}};
            for (const auto &[u, v] : dirs) {
                std::string alias;
                if (kind == "prefix" && field == "q" && starts_with(text, u + " ")) {
                    alias = v + text.substr(u.size());
                } else if (kind == "word" && field == "e") {
                    auto words = split_ws(text);
                    size_t cnt = 0;
                    size_t idx = 0;
                    for (size_t i = 0; i < words.size(); ++i) {
                        if (words[i] == u) {
                            ++cnt;
                            idx = i;
                        }
                    }
                    if (cnt != 1 || idx == 0) continue;
                    if (!bigrams_cache) bigrams_cache = lex_bigrams(lex);
                    if (!bigrams_cache->count({words[idx - 1], u})) continue;
                    words[idx] = v;
                    alias = join_words(words);
                } else {
                    continue;
                }
                if (lex.contains(alias)) {
                    candidates[alias] = lex[alias].get<int>();
                }
            }
        }
    }
    if (candidates.empty()) return std::nullopt;
    std::set<int> vals;
    for (const auto &[k, v] : candidates) vals.insert(v);
    if (vals.size() != 1) return std::nullopt;
    const auto &best = *candidates.begin(); // std::map is sorted lexicographically
    return std::make_pair(best.second, best.first);
}

std::pair<std::optional<std::pair<int, std::string>>, std::optional<std::pair<int, std::string>>>
isolated_fields(const json &bank, const json &model, const std::string &q, const std::string &e) {
    if (!bank.is_object()) return {std::nullopt, std::nullopt};
    std::unordered_set<std::string> veto_e;
    if (model.contains("veto_e") && model["veto_e"].is_array()) {
        for (const auto &v : model["veto_e"]) {
            if (v.is_string()) veto_e.insert(v.get<std::string>());
        }
    }
    for (auto it = bank.begin(); it != bank.end(); ++it) {
        const std::string &text = it.key();
        const auto &entry = it.value();
        if (e != text && !starts_with(e, text + " in ")) continue;
        if (e != text && veto_e.count(e)) continue;
        std::string changed = entry.at("equivalent").get<std::string>() + e.substr(text.size());
        if (!model.at("e").contains(changed)) continue;
        auto query = read_field(model, "q", q);
        if (!query && e == text && !model.contains("parent") && entry.contains("extra") &&
            entry["extra"].contains(q)) {
            query = std::make_pair(entry["extra"][q].get<int>(), q);
        }
        if (query) {
            return {query, std::make_pair(model["e"][changed].get<int>(), changed)};
        }
    }
    return {std::nullopt, std::nullopt};
}

std::optional<json> infer(std::string_view prompt, const ReaderSource &src) {
    auto fields = parse_prompt(prompt);
    if (!fields) return std::nullopt;
    const std::string &q = fields->question;
    const std::string &e = fields->event;
    std::optional<json> found;
    std::map<int, json> families;

    try {
        auto all_readers = load_readers(src);
        for (const auto &lr : all_readers) {
            int slot = lr.slot;
            const json &m = lr.data;
            int group = m.contains("parent") ? m["parent"].get<int>() : slot;
            if (group == slot) {
                families[group] = m.contains("isolated") ? m["isolated"] : json::object();
            }
            auto rq = read_field(m, "q", q);
            auto revent = read_field(m, "e", e);
            bool recovered = false;
            if (!(rq && revent)) {
                auto iso = isolated_fields(families[group], m, q, e);
                rq = iso.first;
                revent = iso.second;
                recovered = revent.has_value();
            }
            if (!(rq && revent)) continue;

            std::unordered_set<std::string> terms;
            auto add_terms = [&](const std::string &txt) {
                for (const auto &tok : split_ws(ascii_tolower(txt))) terms.insert(tok);
            };
            for (auto it = m["q"].begin(); it != m["q"].end(); ++it) add_terms(it.key());
            for (auto it = m["e"].begin(); it != m["e"].end(); ++it) add_terms(it.key());
            add_terms(m["topic"].get<std::string>());

            bool actor_collision = false;
            for (const auto &n : fields->actors) {
                if (terms.count(ascii_tolower(n))) {
                    actor_collision = true;
                    break;
                }
            }
            if (actor_collision) continue;

            int bq = rq->first;
            int be = revent->first;
            if (found) {
                if (group != (*found)["parent"].get<int>() ||
                    bq != (*found)["question_bit"].get<int>() ||
                    be != (*found)["event_bit"].get<int>()) {
                    return std::nullopt;
                }
                continue;
            }
            int table = m["table"].get<int>();
            int index = choose_bit(table, bq, be);
            auto span = fields->spans[static_cast<size_t>(index)];
            json res = fields->to_json();
            res["topic"] = m["topic"];
            res["question_bit"] = bq;
            res["event_bit"] = be;
            res["index"] = index;
            res["matched_question"] = rq->second;
            res["matched_event"] = revent->second;
            res["span"] = json::array({span[0], span[1]});
            res["table"] = table;
            res["slot"] = slot;
            res["parent"] = group;
            res["isolated_review"] = recovered;
            res["answer"] = std::string(prompt.substr(span[0], span[1] - span[0]));
            res["graph_contract_id"] = contract_id_of(graph_key(table));
            res["reader_contract_id"] = contract_id_of(reader_key(slot));
            found = std::move(res);
        }
    } catch (const std::exception &) {
        return std::nullopt;
    }
    return found;
}

/* ============================================================================
 * Role Language & WordNet Morphology (moc_role_language.py)
 * ============================================================================ */

struct WordNetData {
    std::unordered_map<std::string, std::string> irr;
    std::unordered_map<std::string, std::vector<std::string>> verbs;
    fs::path data_verb;
    fs::path index_noun;
    bool available = false;
};

const WordNetData &load_wordnet() {
    static std::mutex mu;
    static std::string cached_root;
    static WordNetData cached;

    std::lock_guard<std::mutex> lk(mu);
    const char *env = std::getenv("ANPM_WORDNET_DIR");
    fs::path root;
    if (env && *env) {
        root = env;
    } else {
        const char *home = std::getenv("HOME");
        root = (home && *home ? fs::path(home) : fs::path("/root")) /
               ".local/share/anpm/explanation-wordnet/usr/share/wordnet";
    }
    std::string key = root.string();
    if (key == cached_root) return cached;

    cached_root = key;
    cached = WordNetData{};
    if (!fs::is_regular_file(root / "verb.exc") || !fs::is_regular_file(root / "index.verb") ||
        !fs::is_regular_file(root / "data.verb")) {
        return cached;
    }
    {
        std::ifstream f(root / "verb.exc");
        std::string line;
        while (std::getline(f, line)) {
            auto parts = split_ws(line);
            if (parts.size() == 2) cached.irr[parts[0]] = parts[1];
        }
    }
    {
        std::ifstream f(root / "index.verb");
        std::string line;
        while (std::getline(f, line)) {
            if (line.empty() || line[0] == ' ') continue;
            auto bits = split_ws(line);
            if (bits.size() < 4) continue;
            int cnt = std::atoi(bits[2].c_str());
            if (cnt <= 0 || static_cast<size_t>(cnt) > bits.size()) continue;
            std::vector<std::string> senses(bits.end() - cnt, bits.end());
            cached.verbs[bits[0]] = std::move(senses);
        }
    }
    cached.data_verb = root / "data.verb";
    cached.index_noun = root / "index.noun";
    cached.available = true;
    return cached;
}

std::string verb_root(const std::string &verb) {
    const auto &wn = load_wordnet();
    auto it = wn.irr.find(verb);
    if (it != wn.irr.end()) return it->second;
    if (ends_with(verb, "ed")) {
        std::array<std::string, 3> cands = {
            verb.substr(0, verb.size() - 2),
            verb.substr(0, verb.size() - 1),
            (verb.size() >= 3 ? verb.substr(0, verb.size() - 3) : std::string()) + "y",
        };
        for (const auto &k : cands) {
            if (wn.verbs.count(k)) return k;
        }
    }
    return verb;
}

std::optional<std::array<std::string, 3>> verb_entails(const std::string &verb,
                                                       const std::set<std::string> &anchors) {
    const auto &wn = load_wordnet();
    if (!wn.available) return std::nullopt;
    auto vit = wn.verbs.find(verb);
    if (vit == wn.verbs.end() || vit->second.empty()) return std::nullopt;

    std::unordered_map<std::string, std::string> senses;
    for (const auto &a : anchors) {
        auto ait = wn.verbs.find(a);
        if (ait != wn.verbs.end()) {
            for (const auto &s : ait->second) senses[s] = a;
        }
    }
    const std::string &sense = vit->second[0];
    std::ifstream f(wn.data_verb, std::ios::binary);
    if (!f) return std::nullopt;
    f.seekg(std::stoll(sense));
    std::string line;
    if (!std::getline(f, line)) return std::nullopt;
    auto bar = line.find('|');
    if (bar != std::string::npos) line.resize(bar);

    static const std::regex kEntail(R"(\* (\d+) v )");
    for (auto it = std::sregex_iterator(line.begin(), line.end(), kEntail);
         it != std::sregex_iterator(); ++it) {
        std::string offset = (*it)[1].str();
        auto sit = senses.find(offset);
        if (sit != senses.end()) {
            return std::array<std::string, 3>{sense, sit->second, offset};
        }
    }
    return std::nullopt;
}

bool noun_recorded(const fs::path &path, const std::string &word) {
    static std::mutex mu;
    static std::unordered_map<std::string, bool> cache;
    std::string key = path.string() + '\0' + word;
    {
        std::lock_guard<std::mutex> lk(mu);
        auto it = cache.find(key);
        if (it != cache.end()) return it->second;
    }
    bool found = false;
    if (fs::is_regular_file(path)) {
        std::ifstream f(path);
        std::string line;
        std::string pfx = word + " n ";
        while (std::getline(f, line)) {
            if (starts_with(line, pfx)) {
                found = true;
                break;
            }
        }
    }
    std::lock_guard<std::mutex> lk(mu);
    if (cache.size() > 512) cache.clear();
    cache[key] = found;
    return found;
}

bool sound_question(const std::string &text, const json &witnesses) {
    if (witnesses.contains("authored") && witnesses["authored"].is_array()) {
        for (const auto &a : witnesses["authored"]) {
            if (a.is_string() && a.get<std::string>() == text) return true;
        }
    }
    if (split_ws(text).size() < 3) return false;
    static const std::regex kNom(R"(^who was the ([a-z]+)(?: of the [a-z]+)?$)");
    std::smatch m;
    if (!std::regex_match(text, m, kNom)) return true;
    const auto &wn = load_wordnet();
    if (!wn.available) return false;
    return noun_recorded(wn.index_noun, m[1].str());
}

struct CollectedLanguage {
    std::vector<std::string> qbank;
    std::vector<std::string> ebank;
    json witnesses;
};

CollectedLanguage collect_language(const std::string &seed, const std::vector<std::string> &qs,
                                   const std::vector<std::string> &events,
                                   const std::array<std::string, 2> &anchors,
                                   const std::vector<json> &lex,
                                   const std::set<std::string> &decisive) {
    auto f = parse_prompt(seed);
    if (!f) throw ValueError("Unparseable seed prompt.");
    const std::string &event = f->event;
    const std::string &qa = anchors[0];
    const std::string &qb = anchors[1];
    const auto &gram = grammar_words();

    auto word_set = [](const std::string &s) {
        auto ws = split_ws(s);
        return std::set<std::string>(ws.begin(), ws.end());
    };
    auto set_diff = [](const std::set<std::string> &a, const auto &b) {
        std::set<std::string> r;
        for (const auto &x : a) {
            if (!b.count(x)) r.insert(x);
        }
        return r;
    };

    auto w_qa = word_set(qa);
    auto w_qb = word_set(qb);
    auto w_ev = word_set(event);

    std::set<std::string> base = set_diff(word_set(qa + " " + qb + " " + event), gram);
    std::set<std::string> topic;
    for (const auto &x : w_qa) {
        if (w_ev.count(x) && !gram.count(x)) topic.insert(x);
    }
    std::set<std::string> opposing;
    for (const auto &x : w_qa) {
        if (!w_qb.count(x) && !gram.count(x)) opposing.insert(x);
    }
    for (const auto &x : w_qb) {
        if (!w_qa.count(x) && !gram.count(x)) opposing.insert(x);
    }
    std::set<std::string> topics = set_diff(topic, opposing);

    std::set<std::string> accepted;
    for (const auto &x : set_diff(base, topics)) accepted.insert(verb_root(x));

    std::string emitted_seed = emit_event(event, f->actors);
    std::set<std::string> bank;
    for (const auto &x : qs) {
        std::string trimmed = x;
        while (!trimmed.empty() && trimmed.back() == '?') trimmed.pop_back();
        if (parse_prompt(trimmed + "? " + emitted_seed)) {
            bank.insert(normalized_ws_lower(trimmed));
        }
    }
    std::set<std::string> forms;
    for (const auto &x : events) {
        if (auto v = parse_prompt(qa + "? " + x)) {
            forms.insert(v->event);
        }
    }
    forms.insert(event);

    json evidence = json::object();
    std::set<std::string> focal = accepted;
    std::set<std::string> verbs;
    for (const auto &r : lex) {
        if (r.contains("verbs") && r["verbs"].is_object()) {
            for (auto it = r["verbs"].begin(); it != r["verbs"].end(); ++it) {
                if (it.value().is_string()) verbs.insert(it.value().get<std::string>());
            }
        }
    }
    std::set<std::string> heads;
    auto add_heads = [&](const std::string &x) {
        for (const auto &w : split_ws(normalized_ws_lower(x))) {
            if (!gram.count(w)) heads.insert(verb_root(w));
        }
    };
    for (const auto &x : verbs) add_heads(x);
    for (const auto &x : decisive) add_heads(x);

    for (const auto &q : bank) {
        std::set<std::string> terms;
        for (const auto &w : split_ws(q)) {
            if (!gram.count(w) && !topics.count(w)) terms.insert(w);
        }
        if (terms.size() != 1) continue;
        std::string h = verb_root(*terms.begin());
        if (heads.count(h)) {
            accepted.insert(h);
            evidence[h] = json{{"term_question", q}};
        }
    }
    std::set<std::string> firstround = accepted;

    std::set<std::string> form_roots;
    for (const auto &e : forms) {
        for (const auto &x : split_ws(e)) {
            if (!gram.count(x)) form_roots.insert(verb_root(x));
        }
    }
    for (const auto &w : form_roots) {
        if (!accepted.count(w)) {
            if (auto proof = verb_entails(w, focal)) {
                accepted.insert(w);
                evidence[w] = json{{"wordnet", json::array({(*proof)[0], (*proof)[1], (*proof)[2]})}};
            }
        }
    }

    std::set<std::string> actor_nouns;
    static const std::regex kActorNoun(R"(\bwas the ([a-z]+)(?: of the [a-z]+)?$)");
    auto scan_actor_noun = [&](const std::string &q) {
        std::smatch m;
        if (std::regex_search(q, m, kActorNoun)) {
            std::string w = m[1].str();
            if (!gram.count(w) && !topics.count(w)) actor_nouns.insert(w);
        }
    };
    for (const auto &q : bank) scan_actor_noun(q);
    for (const auto &a : anchors) scan_actor_noun(a);

    std::set<std::string> noun_cands;
    for (const auto &row : lex) {
        if (row.contains("nouns") && row["nouns"].is_object()) {
            for (auto it = row["nouns"].begin(); it != row["nouns"].end(); ++it) {
                if (it.value().is_string()) noun_cands.insert(it.value().get<std::string>());
            }
        }
    }
    for (const auto &q : bank) {
        for (const auto &w : split_ws(q)) noun_cands.insert(w);
    }
    static const std::regex kErOr(R"(^[a-z]+(?:er|or)$)");
    for (const auto &x : noun_cands) {
        if (std::regex_match(x, kErOr)) {
            bool hit = false;
            for (size_t cut : {size_t(1), size_t(2), size_t(3)}) {
                std::string stem = (x.size() >= cut) ? x.substr(0, x.size() - cut) : std::string();
                if (accepted.count(stem)) {
                    hit = true;
                    break;
                }
            }
            if (hit) actor_nouns.insert(x);
        }
    }

    static const std::regex kTheWord(R"(\bthe ([a-z]+))");
    auto descriptors = [&](const std::set<std::string> &texts) {
        std::set<std::string> res;
        for (const auto &t : texts) {
            for (auto it = std::sregex_iterator(t.begin(), t.end(), kTheWord);
                 it != std::sregex_iterator(); ++it) {
                res.insert((*it)[1].str());
            }
        }
        return res;
    };

    std::set<std::string> extra;
    if (topics.empty()) {
        auto df = descriptors(forms);
        auto db = descriptors(bank);
        for (const auto &w : df) {
            if (db.count(w) && !actor_nouns.count(w) && !topics.count(w)) extra.insert(w);
        }
    }

    std::set<std::string> known(gram.begin(), gram.end());
    known.insert(topics.begin(), topics.end());
    known.insert(extra.begin(), extra.end());
    known.insert(actor_nouns.begin(), actor_nouns.end());

    auto allowed = [&](const std::string &text) {
        for (const auto &w : split_ws(text)) {
            if (!known.count(w) && !accepted.count(verb_root(w))) return false;
        }
        return true;
    };

    std::vector<std::string> authored(bank.begin(), bank.end());
    for (const auto &q : anchors) {
        auto tokens = split_ws(q);
        std::vector<size_t> varying;
        for (size_t i = 0; i < tokens.size(); ++i) {
            if (opposing.count(tokens[i])) varying.push_back(i);
        }
        if (varying.size() == 1) {
            size_t idx = varying[0];
            for (const auto &word : verbs) {
                std::string nw = normalized_ws_lower(word);
                if (allowed(nw)) {
                    auto copy = tokens;
                    copy[idx] = nw;
                    bank.insert(join_words(copy));
                }
            }
        }
    }
    for (const auto &t : actor_nouns) {
        bank.insert("who was the " + t);
        if (topics.size() == 1) {
            bank.insert("who was the " + t + " of the " + *topics.begin());
        }
    }

    std::vector<std::string> proven;
    for (const auto &q : bank) {
        if (allowed(q) && parse_prompt(q + "? " + emitted_seed)) proven.push_back(q);
    }
    std::vector<std::string> expressions;
    for (const auto &e : forms) {
        if (!allowed(e)) continue;
        auto ew = word_set(e);
        bool has_all_topics = true;
        for (const auto &t : topics) {
            if (!ew.count(t)) {
                has_all_topics = false;
                break;
            }
        }
        if (has_all_topics) expressions.push_back(e);
    }

    auto dedup_limit = [](const std::vector<std::string> &first_items,
                          const std::vector<std::string> &rest, size_t cap) {
        std::vector<std::string> out;
        std::unordered_set<std::string> seen;
        for (const auto &s : first_items) {
            if (seen.insert(s).second) {
                out.push_back(s);
                if (out.size() >= cap) return out;
            }
        }
        for (const auto &s : rest) {
            if (seen.insert(s).second) {
                out.push_back(s);
                if (out.size() >= cap) return out;
            }
        }
        return out;
    };

    CollectedLanguage out;
    out.qbank = dedup_limit({anchors[0], anchors[1]}, proven, 48);
    out.ebank = dedup_limit({event}, expressions, 32);
    out.witnesses = json{
        {"instruction_heads", std::vector<std::string>(firstround.begin(), firstround.end())},
        {"extra", std::vector<std::string>(extra.begin(), extra.end())},
        {"scoped_terms", std::vector<std::string>(topics.begin(), topics.end())},
        {"actor_nouns", std::vector<std::string>(actor_nouns.begin(), actor_nouns.end())},
        {"witnesses", evidence},
        {"authored", authored},
    };
    return out;
}

std::pair<json, json> induce_aliases(const json &qs, const json &events) {
    const auto &gram = grammar_words();
    struct SubEntry {
        std::string mode;
        int reading;
        std::string a;
        std::string b;
    };
    using Key = std::tuple<std::string, std::string, std::string>;
    std::map<Key, std::vector<SubEntry>> subs;

    auto process = [&](const std::string &mode, const json &panel) {
        std::vector<std::string> keys;
        for (auto it = panel.begin(); it != panel.end(); ++it) keys.push_back(it.key());
        std::sort(keys.begin(), keys.end());
        for (size_t i = 0; i < keys.size(); ++i) {
            for (size_t j = i + 1; j < keys.size(); ++j) {
                const std::string &a = keys[i];
                const std::string &b = keys[j];
                auto left = split_ws(a);
                auto right = split_ws(b);
                while (!left.empty() && !right.empty() && left.back() == right.back()) {
                    left.pop_back();
                    right.pop_back();
                }
                size_t at = 0;
                while (at < std::min(left.size(), right.size()) && left[at] == right[at]) ++at;
                std::vector<std::string> x(left.begin() + static_cast<ptrdiff_t>(at), left.end());
                std::vector<std::string> y(right.begin() + static_cast<ptrdiff_t>(at), right.end());
                if (x.empty() || y.empty()) continue;

                bool all_gram = true;
                for (const auto &w : x)
                    if (!gram.count(w)) all_gram = false;
                for (const auto &w : y)
                    if (!gram.count(w)) all_gram = false;
                bool prefix = (mode == "q" && at == 0 && all_gram &&
                               std::max(x.size(), y.size()) <= 2);
                bool content = (x.size() == 1 && y.size() == 1 && !gram.count(x[0]) &&
                                !gram.count(y[0]));
                if (!prefix && !content) continue;
                std::string sx = join_words(x);
                std::string sy = join_words(y);
                if (sy < sx) std::swap(sx, sy);
                int va = panel[a].get<int>();
                int vb = panel[b].get<int>();
                subs[{prefix ? "prefix" : "word", sx, sy}].push_back(
                    {mode, va == vb ? va : -1, a, b});
            }
        }
    };
    process("q", qs);
    process("e", events);

    json hints = json::array();
    json proof = json::array();
    for (const auto &[key, pairs] : subs) {
        std::set<int> readings;
        std::set<std::string> modes;
        for (const auto &r : pairs) {
            readings.insert(r.reading);
            modes.insert(r.mode);
        }
        if (readings.count(-1)) continue;
        const std::string &tag = std::get<0>(key);
        if ((tag == "prefix" && readings == std::set<int>{0, 1}) ||
            (tag == "word" && modes == std::set<std::string>{"e", "q"})) {
            json h = json::array({tag, std::get<1>(key), std::get<2>(key)});
            json plist = json::array();
            for (const auto &r : pairs) {
                plist.push_back(json::array({r.mode, r.reading, r.a, r.b}));
            }
            hints.push_back(h);
            proof.push_back(json{{"hint", h}, {"pairs", plist}});
        }
    }
    return {hints, proof};
}

std::pair<json, json> typed_contrasts(const std::array<std::string, 2> &anchors,
                                      const std::string &source, const json &questions_in,
                                      const json &events_in) {
    static const std::regex kInvalid(R"(\b(?:is|was|are|were) (?:is|was|are|were)\b)");
    json questions = json::object();
    for (auto it = questions_in.begin(); it != questions_in.end(); ++it) {
        if (!std::regex_search(it.key(), kInvalid)) questions[it.key()] = it.value();
    }
    json events = json::object();
    for (auto it = events_in.begin(); it != events_in.end(); ++it) {
        if (!std::regex_search(it.key(), kInvalid)) events[it.key()] = it.value();
    }

    static const std::regex kCompPattern(R"(^@0 (was|is) ([a-z]+) than @1$)");
    std::smatch m;
    if (std::regex_match(source, m, kCompPattern)) {
        std::string cue = m[1].str();
        std::string src_word = m[2].str();
        std::array<std::string, 2> poles;
        std::regex anchor_re(R"(^(?:who|which person) )" + cue + R"( ([a-z]+)$)");
        for (size_t i = 0; i < 2; ++i) {
            std::smatch km;
            if (!std::regex_match(anchors[i], km, anchor_re)) {
                throw ValueError("Two directly opposed comparison words are required.");
            }
            poles[i] = km[1].str();
        }
        if ((src_word != poles[0] && src_word != poles[1]) || poles[0] == poles[1]) {
            throw ValueError("No shared comparison property.");
        }
        std::regex query_re(R"(^(?:who|which person) )" + cue + R"( (?:the )?()" + poles[0] + "|" +
                            poles[1] + R"()(?: person)?$)");
        json q2 = json::object();
        for (auto it = questions.begin(); it != questions.end(); ++it) {
            std::smatch cm;
            int b = it.value().get<int>();
            if (std::regex_match(it.key(), cm, query_re) && cm[1].str() == poles[static_cast<size_t>(b)]) {
                q2[it.key()] = b;
            }
        }
        json e2 = json::object();
        for (auto it = events.begin(); it != events.end(); ++it) {
            std::smatch cm;
            int b = it.value().get<int>();
            if (std::regex_match(it.key(), cm, kCompPattern) && cm[1].str() == cue &&
                (cm[2].str() == poles[0] || cm[2].str() == poles[1]) &&
                (static_cast<int>(cm[2].str() != src_word) == b)) {
                e2[it.key()] = b;
            }
        }
        questions = std::move(q2);
        events = std::move(e2);
    }

    bool has_ev0 = false, has_ev1 = false;
    for (auto it = events.begin(); it != events.end(); ++it) {
        if (it.value().get<int>() == 0) has_ev0 = true;
        if (it.value().get<int>() == 1) has_ev1 = true;
    }
    if (!questions.contains(anchors[0]) || !questions.contains(anchors[1]) ||
        !events.contains(source) || !has_ev0 || !has_ev1) {
        throw ValueError("The original relation and its converse did not survive type checks.");
    }
    return {questions, events};
}

/* ============================================================================
 * Role Isolation (moc_role_isolation.py)
 * ============================================================================ */

const std::array<std::array<std::string, 2>, 4> ISOLATION_PAIRS = {{
    {"Molly", "Pavel"},
    {"Pavel", "Molly"},
    {"Dario", "Lena"},
    {"Lena", "Dario"},
}};

std::vector<std::array<std::string, 3>> isolation_equivalents(const json &data,
                                                              const std::string &disputed) {
    std::vector<std::array<std::string, 3>> out;
    const auto &gram = grammar_words();
    auto orig = split_ws(disputed);

    std::vector<std::string> ev_keys;
    for (auto it = data.at("e").begin(); it != data.at("e").end(); ++it) ev_keys.push_back(it.key());
    std::sort(ev_keys.begin(), ev_keys.end());

    std::vector<std::string> q_keys;
    for (auto it = data.at("q").begin(); it != data.at("q").end(); ++it) q_keys.push_back(it.key());
    std::sort(q_keys.begin(), q_keys.end());

    for (const auto &old : ev_keys) {
        auto cmp = split_ws(old);
        if (orig.size() != cmp.size()) continue;
        std::vector<size_t> changes;
        for (size_t i = 0; i < orig.size(); ++i) {
            if (orig[i] != cmp[i]) changes.push_back(i);
        }
        if (changes.size() != 1) continue;
        size_t i = changes[0];
        const std::string &u = orig[i];
        const std::string &v = cmp[i];
        if (gram.count(u) || gram.count(v) || i == 0) continue;
        if (std::count(orig.begin(), orig.end(), u) != 1 ||
            std::count(cmp.begin(), cmp.end(), v) != 1) {
            continue;
        }
        for (const auto &x : q_keys) {
            auto q = split_ws(x);
            if (std::count(q.begin(), q.end(), u) != 1) continue;
            size_t j = static_cast<size_t>(std::find(q.begin(), q.end(), u) - q.begin());
            if (j == 0) continue;
            if (!(q[j - 1] == orig[i - 1] || (orig[i - 1] == "@0" && q[j - 1] == "who"))) {
                continue;
            }
            q[j] = v;
            std::string y = join_words(q);
            if (data["q"].contains(y) && data["q"][x] == data["q"][y]) {
                out.push_back({old, x, y});
                break;
            }
        }
    }
    return out;
}

using SoloFn = std::function<json(const std::string &q, const std::string &e,
                                  const std::array<std::string, 2> &actors)>;

json solo_teacher(const fs::path &folder, const TeacherBridge &teacher, const std::string &q,
                  const std::string &e, const std::array<std::string, 2> &actors) {
    std::string prompt = capitalize_first_only(q) + "?\n" + emit_event(e, actors);
    std::string key = sha256_hex(prompt);
    std::vector<std::string> opts = {actors[0], actors[1], "UNCLEAR"};
    std::sort(opts.begin(), opts.end());
    auto [uid, reply] = teacher.role_call(
        folder, "solo-" + key,
        "Read this single question and sentence of evidence. Answer with the correct name from "
        "that sentence. If the question cannot be answered clearly, reply UNCLEAR.",
        prompt, obj_schema(json{{"answer", enum_schema(opts)}}));
    std::string named = reply.at("answer").get<std::string>();
    json idx = nullptr;
    if (named == actors[0]) idx = 0;
    else if (named == actors[1]) idx = 1;
    return json{
        {"uid", uid},
        {"actors", json::array({actors[0], actors[1]})},
        {"q", q},
        {"e", e},
        {"index", idx},
    };
}

std::pair<json, json> examine_isolation(const json &data, const SoloFn &solo_fn) {
    json proofs = json::object();
    json restore = json::object();
    int tried = 0;

    std::vector<std::string> veto_e;
    if (data.contains("veto_e") && data["veto_e"].is_array()) {
        for (const auto &v : data["veto_e"]) veto_e.push_back(v.get<std::string>());
    }
    std::sort(veto_e.begin(), veto_e.end());

    std::unordered_set<std::string> veto_q;
    if (data.contains("veto_q") && data["veto_q"].is_array()) {
        for (const auto &v : data["veto_q"]) veto_q.insert(v.get<std::string>());
    }

    int table = data.at("table").get<int>();
    std::array<std::string, 2> anchors = {data.at("anchors")[0].get<std::string>(),
                                          data.at("anchors")[1].get<std::string>()};

    for (const auto &disputed : veto_e) {
        auto pairs = isolation_equivalents(data, disputed);
        if (pairs.empty()) continue;
        std::set<int> bits;
        for (const auto &p : pairs) bits.insert(data.at("e").at(p[0]).get<int>());
        if (bits.size() != 1) continue;
        if (tried >= 4) break;
        ++tried;
        const std::string &alternate = pairs[0][0];
        json evidence = json::object();
        json analogies = json::array();
        for (const auto &p : pairs) analogies.push_back(json::array({p[0], p[1], p[2]}));
        int bit = data.at("e").at(alternate).get<int>();

        auto verified = [&](const std::string &q, int b) {
            json records = json::array();
            bool all_ok = true;
            int want = choose_bit(table, b, bit);
            for (const auto &actors : ISOLATION_PAIRS) {
                json r = solo_fn(q, disputed, actors);
                records.push_back(r);
                if (!r.contains("index") || !is_json_strict_int(r["index"]) ||
                    r["index"].get<int>() != want) {
                    all_ok = false;
                }
            }
            evidence[q] = records;
            return all_ok;
        };

        bool ok0 = verified(anchors[0], 0);
        bool ok1 = verified(anchors[1], 1);
        proofs[disputed] = json{{"analogies", analogies}, {"observations", evidence}};
        if (!(ok0 && ok1)) continue;

        json sibling = json::object();
        std::vector<std::string> qkeys;
        for (auto it = data.at("q").begin(); it != data.at("q").end(); ++it) qkeys.push_back(it.key());
        std::sort(qkeys.begin(), qkeys.end());

        for (const auto &q : qkeys) {
            int b = data["q"][q].get<int>();
            const std::string &a = anchors[static_cast<size_t>(b)];
            const std::string &other = anchors[static_cast<size_t>(1 - b)];
            if (split_ws(a).size() != 2 || split_ws(other).size() != 2 ||
                !starts_with(q, a + " the ") || split_ws(q).size() != 4) {
                continue;
            }
            std::string peer = other + q.substr(a.size());
            if (data["q"].contains(peer) || veto_q.count(peer)) continue;
            if (verified(peer, 1 - b)) sibling[peer] = 1 - b;
            proofs[disputed]["observations"] = evidence;
            if (evidence.size() >= 4) break;
        }
        restore[disputed] = json{{"equivalent", alternate}, {"extra", sibling}};
    }
    return {proofs, restore};
}

/* ============================================================================
 * Role Teacher Helpers (moc_role_teacher.py)
 * ============================================================================ */

std::optional<std::string> named_answer(const json &item, const ParsedRole &f) {
    std::string text = item.value("teacher_answer", "");
    static const std::regex kReject(
        R"(\b(?:unknown|unclear|no|not|maybe|probably|cannot|either|neither|unless|if)\b|\?)",
        std::regex::icase);
    if (std::regex_search(text, kReject)) return std::nullopt;
    std::vector<std::string> found;
    for (const auto &name : f.actors) {
        if (has_whole_word_cs(text, name)) found.push_back(name);
    }
    if (found.size() == 1) return found[0];
    const std::string &q = f.question;
    if (found.size() == 2 && starts_with(q, "who ") &&
        normalized_ws_lower(text) == normalized_ws_lower(emit_event(f.event, f.actors)) &&
        starts_with(f.event, "@0 " + q.substr(4) + " ")) {
        return f.actors[0];
    }
    return std::nullopt;
}

using RoleTrialKey = std::tuple<std::string, std::string, int>;

std::vector<json> run_role_tests(const fs::path &folder, const TeacherBridge &teacher,
                                 const std::string &tag, std::vector<RoleTrialKey> examples) {
    static const std::array<std::array<std::string, 2>, 8> kRoster = {{
        {"Olivia", "Noah"},
        {"Noah", "Olivia"},
        {"Ben", "Rosa"},
        {"Rosa", "Ben"},
        {"Ryan", "Alice"},
        {"Alice", "Ryan"},
        {"Grace", "Omar"},
        {"Omar", "Grace"},
    }};
    std::sort(examples.begin(), examples.end());
    examples.erase(std::unique(examples.begin(), examples.end()), examples.end());
    PyRandom(101).shuffle(examples);

    std::vector<json> records;
    for (size_t start = 0; start < examples.size(); start += 4) {
        size_t end = std::min(start + 4, examples.size());
        json queries = json::object();
        json scopes = json::object();
        struct Ref {
            std::string token;
            std::string q;
            std::string e;
            std::array<std::string, 2> pair;
        };
        std::vector<Ref> refs;
        for (size_t i = 0; start + i < end; ++i) {
            const auto &[q, e, fold] = examples[start + i];
            std::string token = std::to_string(i);
            std::string h = sha256_hex(q + e).substr(0, 4);
            size_t stride = static_cast<size_t>(std::stoul(h, nullptr, 16)) % 4;
            auto pair = kRoster[(stride * 2 + static_cast<size_t>(fold)) % 8];
            refs.push_back({token, q, e, pair});
            queries[token] = emit_event(e, pair) + " " + capitalize_first_only(q) + "?";
            std::vector<std::string> opts = {pair[0], pair[1], "UNCLEAR"};
            std::sort(opts.begin(), opts.end());
            scopes[token] = enum_schema(opts);
        }
        auto [uid, result] = teacher.role_call(
            folder, tag + "-" + std::to_string(start / 4),
            "Each key contains a separate short reading test. Answer each question from its own "
            "sentence only. Return exactly the name the question asks for. Return UNCLEAR if any "
            "part of the request cannot be answered solely and unambiguously from that sentence.",
            queries, obj_schema(scopes));
        for (const auto &ref : refs) {
            std::string answer = result.at(ref.token).get<std::string>();
            json idx = nullptr;
            if (answer == ref.pair[0]) idx = 0;
            else if (answer == ref.pair[1]) idx = 1;
            records.push_back(json{
                {"q", ref.q},
                {"e", ref.e},
                {"actors", json::array({ref.pair[0], ref.pair[1]})},
                {"index", idx},
                {"uid", uid},
            });
        }
    }
    return records;
}

json assign_events(const std::array<std::string, 2> &anchors, const std::vector<json> &readings,
                   const std::vector<std::string> &events, int source) {
    std::map<std::pair<std::string, std::string>, std::vector<json>> evidence;
    for (const auto &r : readings) {
        evidence[{r.at("q").get<std::string>(), r.at("e").get<std::string>()}].push_back(
            r.at("index"));
    }
    json acts = json::object();
    for (const auto &e : events) {
        const auto &p = evidence[{anchors[0], e}];
        const auto &q = evidence[{anchors[1], e}];
        if (p.size() == 2 && q.size() == 2 && p[0] == p[1] && q[0] == q[1] &&
            is_json_strict_int(p[0]) && is_json_strict_int(q[0])) {
            int pv = p[0].get<int>();
            int qv = q[0].get<int>();
            if ((pv == 0 && qv == 1) || (pv == 1 && qv == 0)) {
                acts[e] = static_cast<int>(pv != source);
            }
        }
    }
    return acts;
}

int infer_table(const std::array<std::string, 2> &anchors, const json &events,
                const std::vector<json> &rows) {
    std::set<int> spaces;
    for (int t = 0; t < 16; ++t) spaces.insert(t);
    for (const auto &r : rows) {
        std::string e = r.at("e").get<std::string>();
        if (!events.contains(e)) continue;
        std::string q = r.at("q").get<std::string>();
        int a = -1;
        if (q == anchors[0]) a = 0;
        else if (q == anchors[1]) a = 1;
        else throw ValueError("Anchor not found.");
        int b = events[e].get<int>();
        json idx = r.at("index");
        std::set<int> next;
        for (int t : spaces) {
            if (is_json_strict_int(idx) && choose_bit(t, a, b) == idx.get<int>()) {
                next.insert(t);
            }
        }
        spaces = std::move(next);
    }
    if (spaces.size() != 1 || (*spaces.begin() != 6 && *spaces.begin() != 9)) {
        throw ValueError("Not a reversible two-role relation.");
    }
    return *spaces.begin();
}

int reserve_slot(const StoreHandle &store, const json &data) {
    DiskReaderSource src(store);
    auto existing = load_readers(src);
    int slot = 0;
    for (const auto &lr : existing) {
        int i = lr.slot;
        const json &old = lr.data;
        auto intersect = [&](const std::string &k) {
            for (auto it = data.at(k).begin(); it != data.at(k).end(); ++it) {
                if (read_field(old, k, it.key())) return true;
            }
            for (auto it = old.at(k).begin(); it != old.at(k).end(); ++it) {
                if (read_field(data, k, it.key())) return true;
            }
            return false;
        };
        if (intersect("q") && intersect("e")) {
            int data_parent = data.contains("parent") ? data["parent"].get<int>() : -1;
            int old_group = old.contains("parent") ? old["parent"].get<int>() : i;
            if (data_parent != old_group || data["table"] != old["table"]) {
                throw ValueError("Would overlap an earlier relationship.");
            }
            std::array<std::pair<const json *, const json *>, 2> dirs = {{{&old, &data}, {&data, &old}}};
            for (const auto &[left, right] : dirs) {
                for (const std::string k : {"q", "e"}) {
                    std::unordered_set<std::string> rveto;
                    std::string vk = "veto_" + k;
                    if (right->contains(vk) && (*right)[vk].is_array()) {
                        for (const auto &v : (*right)[vk]) rveto.insert(v.get<std::string>());
                    }
                    for (auto it = left->at(k).begin(); it != left->at(k).end(); ++it) {
                        int b = it.value().get<int>();
                        if (rveto.count(it.key())) {
                            throw ValueError("Would override an earlier relationship.");
                        }
                        auto m = read_field(*right, k, it.key());
                        if (m && m->first != b) {
                            throw ValueError("Would override an earlier relationship.");
                        }
                    }
                }
            }
        }
        slot = i + 1;
    }
    if (slot >= LIMIT) throw ValueError("Relation bank is full.");
    return slot;
}

json publish_role(const fs::path &folder, const json &item, const StoreHandle &store,
                  const TeacherBridge &teacher, const json &data, json proof) {
    int table = data.at("table").get<int>();
    std::string teacher_ans = item.at("teacher_answer").get<std::string>();
    std::string ans_sha = sha256_hex(teacher_ans);
    proof["teacher"] = teacher.configuration();
    proof["source_id"] = item.at("teacher_id");
    proof["source_answer_sha256"] = ans_sha;
    proof["data"] = data;

    std::string rel_path = fs::relative(folder, store.path()).generic_string();
    json evidence = {
        {"source", VERSION},
        {"teacher_request_id", item.at("teacher_id")},
        {"teacher_answer_sha256", ans_sha},
        {"proof", contract_id_of(proof)},
        {"source_path", rel_path},
    };

    FileLock lock(store.path() / VERSION / "publication.lock", true);
    int slot = reserve_slot(store, data);
    json key = reader_key(slot);
    json graph = graph_key(table);
    json program = json::array({VERSION, hex2(table)});
    auto prior = store.lookup_execution(graph);
    if (prior && prior->at("program") != program) {
        throw ValueError("Incompatible existing actor projection.");
    }
    atomic_save_json(folder / "qualification.json", proof);
    if (!prior) {
        store.admit(graph, program, evidence);
    }
    link_remember(store.path(), key, "evaluate", graph, "role,orientation", "span");
    store.admit(key, pack_model(data), evidence);
    return json{
        {"decision", "admitted"},
        {"rules", json::array()},
        {"proposed_domain", "text_relation"},
        {"contract_id", contract_id_of(key)},
        {"component", contract_id_of(graph)},
        {"questions", data.at("q").size()},
        {"events", data.at("e").size()},
        {"reason",
         "Learned a named relationship and checked both requests and both mention orders."},
    };
}

/* ============================================================================
 * Role Bridge (moc_role_bridge.py)
 * ============================================================================ */

std::set<std::string> bridge_terms(const std::string &text) {
    const auto &gram = grammar_words();
    std::set<std::string> out;
    for (const auto &w : split_ws(text)) {
        if (!gram.count(w)) out.insert(w);
    }
    return out;
}

std::set<std::string> bridge_lexical_from_keys(const json &obj) {
    std::set<std::string> out;
    for (auto it = obj.begin(); it != obj.end(); ++it) {
        for (const auto &t : bridge_terms(it.key())) out.insert(verb_root(t));
    }
    return out;
}

std::set<std::string> bridge_lexical_single(const std::string &line) {
    std::set<std::string> out;
    for (const auto &t : bridge_terms(line)) out.insert(verb_root(t));
    return out;
}

std::optional<std::pair<std::string, std::string>> split_context(const std::string &event,
                                                                 const json &bank) {
    if (bank.contains(event)) return std::nullopt;
    static const std::array<std::regex, 2> kPatterns = {
        std::regex(R"( in (?:a|an|the) ([a-z]+(?: [a-z]+)?)$)"),
        std::regex(R"( the ([a-z]+) )"),
    };
    for (const auto &pat : kPatterns) {
        std::smatch hit;
        if (std::regex_search(event, hit, pat)) {
            size_t start = static_cast<size_t>(hit.position(0));
            size_t end = start + static_cast<size_t>(hit.length(0));
            std::string base = event.substr(0, start) +
                               (end < event.size() ? (" " + event.substr(end)) : std::string());
            if (bank.contains(base)) {
                return std::make_pair(hit[1].str(), base);
            }
        }
    }
    return std::nullopt;
}

std::vector<std::string> event_exercises(const json &m, const std::string &e,
                                         const std::optional<std::pair<std::string, std::string>> &context) {
    std::vector<std::string> out;
    out.push_back(e);
    if (!context) return out;
    const std::string &adjective = context->first;
    for (auto it = m.at("e").begin(); it != m.at("e").end(); ++it) {
        const std::string &sentence = it.key();
        if (bridge_terms(sentence).size() != 1 || !ends_with(sentence, "@1")) continue;
        out.push_back(sentence + " in the " + adjective);
        if (e.find(" a ") != std::string::npos) {
            out.push_back(sentence + " in a " + adjective);
        }
    }
    for (const auto &a : m.at("anchors")) {
        std::string anchor = a.get<std::string>();
        if (!starts_with(anchor, "who ") || split_ws(anchor).size() != 2) return out;
    }
    static const std::regex kTheWord(R"( the ([a-z]+) )");
    for (auto it = m.at("e").begin(); it != m.at("e").end(); ++it) {
        const std::string &sentence = it.key();
        std::smatch hit;
        if (std::regex_search(sentence, hit, kTheWord)) {
            size_t start = static_cast<size_t>(hit.position(0));
            size_t end = start + static_cast<size_t>(hit.length(0));
            std::string stripped = sentence.substr(0, start) + " " + sentence.substr(end);
            if (m["e"].contains(stripped)) {
                size_t g1_start = static_cast<size_t>(hit.position(1));
                size_t g1_end = g1_start + static_cast<size_t>(hit.length(1));
                out.push_back(sentence.substr(0, g1_start) + adjective + sentence.substr(g1_end));
            }
        }
    }
    return out;
}

std::vector<std::string> extra_questions(const json &m, const std::string &q,
                                         const std::string &scope) {
    std::vector<std::string> out;
    out.push_back(q);
    if (!scope.empty()) {
        auto sw = split_ws(scope);
        std::string last = sw.empty() ? scope : sw.back();
        for (const auto &a : m.at("anchors")) {
            std::string anchor = a.get<std::string>();
            if (split_ws(anchor).size() == 2) {
                out.push_back(anchor + " the " + scope);
                out.push_back(anchor + " the " + last);
            }
        }
    }
    if (m.contains("transform") && m["transform"].is_array()) {
        for (const auto &tr : m["transform"]) {
            if (tr[0].get<std::string>() != "word") continue;
            std::string a = tr[1].get<std::string>();
            std::string b = tr[2].get<std::string>();
            std::array<std::pair<std::string, std::string>, 2> dirs = {{{a, b}, {b, a}}};
            for (const auto &[u, v] : dirs) {
                auto words = split_ws(q);
                if (std::count(words.begin(), words.end(), u) != 1) continue;
                size_t idx = static_cast<size_t>(std::find(words.begin(), words.end(), u) -
                                                 words.begin());
                if (idx == 0) continue;
                std::string needle = " " + words[idx - 1] + " " + v + " ";
                bool confirmed = false;
                for (auto it = m.at("q").begin(); it != m.at("q").end(); ++it) {
                    if ((" " + it.key() + " ").find(needle) != std::string::npos) {
                        confirmed = true;
                        break;
                    }
                }
                if (confirmed) {
                    words[idx] = v;
                    out.push_back(join_words(words));
                }
            }
        }
    }
    return out;
}

struct BridgeAlign {
    std::optional<std::pair<std::string, std::string>> context;
    std::set<std::string> q_unknown;
    std::optional<std::pair<int, std::string>> aq;
    std::optional<std::pair<int, std::string>> ae;
};

std::optional<BridgeAlign> bridge_align(const ParsedRole &f, const json &m) {
    const std::string &q = f.question;
    const std::string &e = f.event;
    auto aq = read_field(m, "q", q);
    auto ae = read_field(m, "e", e);

    auto known_q = bridge_lexical_from_keys(m.at("q"));
    auto known_e = bridge_lexical_from_keys(m.at("e"));
    std::set<std::string> stop;
    for (const char *t : {"is", "are", "were", "than", "be"}) stop.insert(verb_root(t));

    auto q_lex = bridge_lexical_single(q);
    auto e_lex = bridge_lexical_single(e);

    auto has_overlap_minus_stop = [&](const std::set<std::string> &lhs,
                                      const std::set<std::string> &rhs) {
        for (const auto &w : lhs) {
            if (rhs.count(w) && !stop.count(w)) return true;
        }
        return false;
    };

    std::set<std::string> support = known_e;
    support.insert(known_q.begin(), known_q.end());
    if (!(aq || has_overlap_minus_stop(q_lex, known_q)) ||
        !(ae || has_overlap_minus_stop(e_lex, support))) {
        return std::nullopt;
    }

    static const std::regex kCompEv(R"(^@0 (?:is|was) [a-z]+ than @1$)");
    bool all_comp = !m.at("e").empty();
    for (auto it = m["e"].begin(); it != m["e"].end(); ++it) {
        if (!std::regex_match(it.key(), kCompEv)) {
            all_comp = false;
            break;
        }
    }
    if (all_comp) {
        bool q_extra = false;
        for (const auto &w : q_lex) {
            if (!known_q.count(w)) q_extra = true;
        }
        static const std::regex kDupCop(R"(\b(?:is|was) (?:is|was)\b)");
        if (!ae || q_extra || std::regex_search(q, kDupCop)) {
            throw ValueError("Comparison uses a different property or unsupported condition.");
        }
    }

    auto context = split_context(e, m["e"]);
    std::string scope = context ? context->first : "";

    auto in_veto = [&](const std::string &field, const std::string &val) {
        std::string vk = "veto_" + field;
        if (!m.contains(vk) || !m[vk].is_array()) return false;
        for (const auto &v : m[vk]) {
            if (v.is_string() && v.get<std::string>() == val) return true;
        }
        return false;
    };
    if (in_veto("q", q) || in_veto("e", e)) {
        throw ValueError("Conflicting earlier trials. Keep the original abstention.");
    }

    auto base_lex = bridge_lexical_single(context ? context->second : e);
    for (const auto &w : base_lex) {
        if (!support.count(w)) {
            throw ValueError("Unverified extra context in the assertion.");
        }
    }

    auto scope_lex = bridge_lexical_single(scope);
    std::set<std::string> q_unknown;
    for (const auto &w : q_lex) {
        if (!support.count(w) && !scope_lex.count(w)) q_unknown.insert(w);
    }

    auto starts_with_anchor_the = [&]() {
        for (const auto &a : m.at("anchors")) {
            if (starts_with(q, a.get<std::string>() + " the ")) return true;
        }
        return false;
    };
    if (!q_unknown.empty() &&
        !(ae && bridge_terms(e).size() == 1 && q_unknown.size() == 1 && starts_with_anchor_the())) {
        throw ValueError("Unresolved question scope.");
    }

    std::optional<std::string> required;
    for (const auto &a : m.at("anchors")) {
        std::string anchor = a.get<std::string>();
        if (split_ws(anchor).size() == 2 && starts_with(q, anchor + " the ")) {
            required = q.substr(anchor.size() + 5);
            break;
        }
    }
    if (!scope.empty() && required) {
        auto sw = split_ws(scope);
        std::string last = sw.empty() ? scope : sw.back();
        if (*required != scope && *required != last) {
            throw ValueError("Question names a different event.");
        }
    }
    if (required && scope.empty() && bridge_terms(e).size() > 1) {
        auto rt = bridge_terms(*required);
        auto et = bridge_terms(e);
        for (const auto &t : rt) {
            if (!et.count(t)) {
                throw ValueError("Question scope missing from assertion.");
            }
        }
    }

    return BridgeAlign{std::move(context), std::move(q_unknown), std::move(aq), std::move(ae)};
}

json bridge_bind(const ParsedRole &f, const json &m, const std::string &parent_sig, int slot,
                 const BridgeAlign &trial, const std::vector<json> &rows,
                 const std::string &actor) {
    const std::string &q = f.question;
    const std::string &e = f.event;
    int table = m.at("table").get<int>();
    std::array<std::string, 2> anchors = {m.at("anchors")[0].get<std::string>(),
                                          m.at("anchors")[1].get<std::string>()};
    std::map<std::pair<std::string, std::string>, std::vector<json>> labels;
    for (const auto &row : rows) {
        labels[{row.at("q").get<std::string>(), row.at("e").get<std::string>()}].push_back(
            row.at("index"));
    }

    auto confirmed = [&](const std::string &w, const std::string &y, int i) {
        auto it = labels.find({w, y});
        if (it == labels.end() || it->second.size() != 2) return false;
        return is_json_strict_int(it->second[0]) && is_json_strict_int(it->second[1]) &&
               it->second[0].get<int>() == i && it->second[1].get<int>() == i;
    };

    auto action_bit = [&](const std::string &y) -> std::optional<int> {
        std::vector<int> valid;
        for (int a = 0; a < 2; ++a) {
            if (confirmed(anchors[0], y, choose_bit(table, 0, a)) &&
                confirmed(anchors[1], y, choose_bit(table, 1, a))) {
                valid.push_back(a);
            }
        }
        return valid.size() == 1 ? std::optional<int>(valid[0]) : std::nullopt;
    };

    auto be_opt = action_bit(e);
    if (!be_opt || (trial.ae && trial.ae->first != *be_opt)) {
        throw ValueError("Opposed questions disagreed when actors changed.");
    }
    int be = *be_opt;
    int actor_idx = (f.actors[0] == actor) ? 0 : 1;
    int bq = -1;
    for (int b = 0; b < 2; ++b) {
        if (choose_bit(table, b, be) == actor_idx) {
            bq = b;
            break;
        }
    }
    if (bq < 0 || !confirmed(q, e, choose_bit(table, bq, be)) ||
        (trial.aq && trial.aq->first != bq)) {
        throw ValueError("Original answer did not survive the actor and request swaps.");
    }

    json events = json::object();
    events[e] = be;
    std::set<std::string> other_es;
    for (const auto &row : rows) {
        std::string re = row.at("e").get<std::string>();
        if (re != e) other_es.insert(re);
    }
    for (const auto &y : other_es) {
        auto b = action_bit(y);
        auto old = read_field(m, "e", y);
        if (!b || (old && old->first != *b)) continue;
        auto skel = split_context(y, m.at("e"));
        if (skel && m["e"][skel->second].get<int>() != *b) continue;
        events[y] = *b;
    }
    if (trial.context && be != m.at("e").at(trial.context->second).get<int>()) {
        throw ValueError("Context changed event orientation.");
    }

    json qmap = json::object();
    qmap[anchors[0]] = 0;
    qmap[anchors[1]] = 1;
    qmap[q] = bq;

    json pfx_transform = json::array();
    if (m.contains("transform") && m["transform"].is_array()) {
        for (const auto &t : m["transform"]) {
            if (t.is_array() && !t.empty() && t[0] == "prefix") pfx_transform.push_back(t);
        }
    }

    return json{
        {"parent", slot},
        {"fingerprint", parent_sig},
        {"topic", m["topic"]},
        {"anchors", m["anchors"]},
        {"q", qmap},
        {"e", events},
        {"table", table},
        {"transform", pfx_transform},
        {"veto_q", m.contains("veto_q") ? m["veto_q"] : json::array()},
        {"veto_e", m.contains("veto_e") ? m["veto_e"] : json::array()},
    };
}

std::optional<json> try_bridge(const fs::path &folder, const json &item, const StoreHandle &store,
                               const TeacherBridge &teacher, const ParsedRole &f) {
    DiskReaderSource src(store);
    auto all = load_readers(src);
    struct Cand {
        LoadedReader lr;
        BridgeAlign trial;
    };
    std::vector<Cand> cands;
    for (const auto &lr : all) {
        if (lr.data.contains("parent")) continue;
        auto match = bridge_align(f, lr.data);
        if (match) cands.push_back({lr, std::move(*match)});
    }
    if (cands.empty()) return std::nullopt;
    if (cands.size() != 1) throw ValueError("Multiple possible role readers.");

    int slot = cands[0].lr.slot;
    const json &m = cands[0].lr.data;
    const std::string &parent_sig = cands[0].lr.signature;
    const BridgeAlign &trial = cands[0].trial;
    const std::string &q = f.question;
    const std::string &e = f.event;

    std::vector<std::string> authored;
    if (!trial.q_unknown.empty()) {
        auto parent = store.lookup_id(contract_id_of(reader_key(slot)), true);
        if (!parent || !parent->contains("provenance")) {
            throw ValueError("Parent proofs are unavailable.");
        }
        const json &record = (*parent)["provenance"];
        fs::path root_canon = fs::weakly_canonical(store.path());
        fs::path cand_path = fs::weakly_canonical(
            store.path() / record.at("source_path").get<std::string>() / "qualification.json");
        auto rel = fs::relative(cand_path, root_canon);
        if (rel.empty() || *rel.begin() == ".." || !fs::is_regular_file(cand_path)) {
            throw ValueError("Parent proofs are unavailable.");
        }
        json proof = read_json_file(cand_path);
        if (record.at("proof").get<std::string>() != contract_id_of(proof)) {
            throw ValueError("Parent proof changed.");
        }
        for (const auto &a : proof.at("bank").at("witnesses").at("authored")) {
            authored.push_back(a.get<std::string>());
        }
        if (std::find(authored.begin(), authored.end(), q) == authored.end()) {
            throw ValueError("Implicit category lacks separate teacher evidence.");
        }
    }

    std::unordered_set<std::string> veto_e, veto_q;
    if (m.contains("veto_e")) {
        for (const auto &v : m["veto_e"]) veto_e.insert(v.get<std::string>());
    }
    if (m.contains("veto_q")) {
        for (const auto &v : m["veto_q"]) veto_q.insert(v.get<std::string>());
    }

    std::vector<std::string> new_e;
    std::unordered_set<std::string> seen_e;
    for (const auto &t : event_exercises(m, e, trial.context)) {
        if (seen_e.insert(t).second && !veto_e.count(t) &&
            parse_prompt(q + "? " + emit_event(t, f.actors))) {
            new_e.push_back(t);
            if (new_e.size() >= 14) break;
        }
    }
    if (trial.ae && trial.q_unknown.empty()) {
        for (auto it = m.at("e").begin(); it != m.at("e").end(); ++it) {
            if (it.value().get<int>() != trial.ae->first) {
                new_e.push_back(it.key());
                break;
            }
        }
    }

    std::array<std::string, 2> anchors = {m.at("anchors")[0].get<std::string>(),
                                          m.at("anchors")[1].get<std::string>()};
    std::set<RoleTrialKey> first_set;
    for (const auto &a : anchors) {
        for (const auto &ev : new_e) {
            first_set.insert({a, ev, 0});
            first_set.insert({a, ev, 1});
        }
    }
    first_set.insert({q, e, 0});
    first_set.insert({q, e, 1});

    auto readings = run_role_tests(folder, teacher, "additional-event",
                                   std::vector<RoleTrialKey>(first_set.begin(), first_set.end()));
    auto actor = named_answer(item, f);
    if (!actor) throw ValueError("Missing foreground actor.");
    json data = bridge_bind(f, m, parent_sig, slot, trial, readings, *actor);

    std::set<std::string> queries_set;
    for (const auto &wq : extra_questions(m, q, trial.context ? trial.context->first : "")) {
        queries_set.insert(wq);
    }
    if (trial.q_unknown.empty()) {
        for (auto it = m.at("q").begin(); it != m.at("q").end(); ++it) {
            if (bridge_terms(it.key()).size() == 1) queries_set.insert(it.key());
        }
    }
    queries_set.erase(anchors[0]);
    queries_set.erase(anchors[1]);
    for (const auto &vq : veto_q) queries_set.erase(vq);

    std::optional<std::string> opp;
    int be = data["e"][e].get<int>();
    for (auto it = data["e"].begin(); it != data["e"].end(); ++it) {
        if (it.value().get<int>() != be) {
            opp = it.key();
            break;
        }
    }
    std::vector<std::string> witnesses = {e};
    if (opp && *opp != e) witnesses.push_back(*opp);

    std::set<RoleTrialKey> further_set;
    for (const auto &wq : queries_set) {
        for (const auto &we : witnesses) {
            for (int fold = 0; fold < 2; ++fold) {
                RoleTrialKey k{wq, we, fold};
                if (!first_set.count(k)) further_set.insert(k);
            }
        }
    }
    auto answers = readings;
    if (!further_set.empty()) {
        auto more = run_role_tests(folder, teacher, "additional-question",
                                   std::vector<RoleTrialKey>(further_set.begin(), further_set.end()));
        answers.insert(answers.end(), more.begin(), more.end());
    }

    int table = m.at("table").get<int>();
    bool narrow = false;
    for (const auto &w : queries_set) {
        std::vector<const json *> subset;
        for (const auto &r : answers) {
            std::string re = r.at("e").get<std::string>();
            if (r.at("q").get<std::string>() == w &&
                std::find(witnesses.begin(), witnesses.end(), re) != witnesses.end()) {
                subset.push_back(&r);
            }
        }
        std::vector<int> ok;
        if (subset.size() == 2 * witnesses.size()) {
            for (int b = 0; b < 2; ++b) {
                bool match = true;
                for (const json *r : subset) {
                    int want = choose_bit(table, b, data["e"][r->at("e").get<std::string>()].get<int>());
                    if (!is_json_strict_int(r->at("index")) || r->at("index").get<int>() != want) {
                        match = false;
                        break;
                    }
                }
                if (match) ok.push_back(b);
            }
        }
        auto prior = read_field(m, "q", w);
        if (ok.size() != 1 || (prior && ok[0] != prior->first) ||
            (w == q && ok[0] != data["q"][w].get<int>())) {
            if (w == q) {
                if (!trial.ae || !opp || trial.aq) {
                    throw ValueError("The new question failed on the reverse relation.");
                }
                std::vector<RoleTrialKey> narrow_keys;
                for (int fold = 2; fold < 6; ++fold) narrow_keys.push_back({q, e, fold});
                auto extra = run_role_tests(folder, teacher, "narrow-question", narrow_keys);
                int idx = choose_bit(table, data["q"][q].get<int>(), trial.ae->first);
                bool bad = extra.size() != 4;
                for (const auto &r : extra) {
                    if (!is_json_strict_int(r.at("index")) || r.at("index").get<int>() != idx) {
                        bad = true;
                    }
                }
                if (bad) {
                    throw ValueError("Conflicting readings even within the original frame.");
                }
                answers.insert(answers.end(), extra.begin(), extra.end());
                narrow = true;
            }
            continue;
        }
        data["q"][w] = ok[0];
    }

    if (narrow) {
        data["e"] = json{{e, data["e"][e]}};
        data["transform"] = json::array();
        json qm = json::object();
        qm[anchors[0]] = 0;
        qm[anchors[1]] = 1;
        qm[q] = data["q"][q];
        data["q"] = std::move(qm);
    } else if (trial.ae && opp && trial.q_unknown.empty() && !trial.context) {
        auto ql = bridge_lexical_single(q);
        auto mql = bridge_lexical_from_keys(m.at("q"));
        bool subset = true;
        for (const auto &w : ql) {
            if (!mql.count(w)) subset = false;
        }
        if (subset) {
            for (auto it = m.at("e").begin(); it != m.at("e").end(); ++it) {
                data["e"][it.key()] = it.value();
            }
        }
    }

    if (unpack_model(pack_model(data)) != data) {
        throw ValueError("Packed bridged role model failed roundtrip.");
    }

    json ctx_json = nullptr;
    if (trial.context) ctx_json = json::array({trial.context->first, trial.context->second});
    json proof = {
        {"source", item.at("prompt")},
        {"parent", slot},
        {"context", ctx_json},
        {"implicit", std::find(authored.begin(), authored.end(), q) != authored.end()},
        {"outcomes", answers},
    };
    if (narrow) {
        proof["narrow"] =
            "Opposite frame disputed. Six fresh swapped readings confirmed only this frame.";
    }
    json decision = publish_role(folder, item, store, teacher, data, std::move(proof));
    if (narrow) {
        decision["reason"] =
            "Opposite frame disputed. Six fresh swapped readings confirmed only this frame.";
    }
    return decision;
}

/* ============================================================================
 * Role Teacher Full Qualification (moc_role_teacher.py)
 * ============================================================================ */

json collect_bank(const fs::path &folder, const TeacherBridge &teacher, const std::string &prompt) {
    auto f = parse_prompt(prompt);
    if (!f) throw ValueError("Unparseable role prompt.");
    auto qpos = prompt.find('?');
    std::string base = trim_ws(prompt.substr(0, qpos)) + "?";
    std::string source = trim_ws(prompt.substr(qpos + 1));

    auto [uid, plan] = teacher.role_call(
        folder, "relation",
        "Find the relation evidenced by this single sentence. It must define exactly two different "
        "people in distinct roles. Use a short topic name without human names. Which person's name "
        "answers the question? What is the SHORTEST question about the SAME explicit event that "
        "asks for the OTHER person, without naming any person? Use the two role names as given. If "
        "the entire question cannot be answered unambiguously with a single literal person's name, "
        "give NONE.",
        prompt,
        obj_schema(json{{"topic", string_schema()},
                        {"answer", string_schema()},
                        {"other_question", string_schema()}}));

    std::string q = plan.at("other_question").get<std::string>();
    std::string ans = plan.at("answer").get<std::string>();
    std::string topic = plan.at("topic").get<std::string>();
    if ((ans != f->actors[0] && ans != f->actors[1]) || !parse_prompt(q + " " + source) ||
        topic.empty()) {
        throw ValueError("Teacher did not ground two distinct named roles.");
    }
    std::string q_stripped = q;
    while (!q_stripped.empty() && q_stripped.back() == '?') q_stripped.pop_back();
    std::array<std::string, 2> anchors = {f->question, normalized_ws_lower(q_stripped)};
    static const std::regex kTopicRe(R"(^[A-Za-z ]+$)");
    if (anchors[0] == anchors[1] || topic.size() > 48 || !std::regex_match(topic, kTopicRe)) {
        throw ValueError("Non-distinguishing teacher proposal.");
    }

    std::string standard = base + "\n" + source;

    // author()
    json target9 = strings_schema(9);
    std::vector<std::string> qs;
    std::array<std::string, 2> base_qs = {base, q};
    for (int i = 0; i < 2; ++i) {
        auto [_, returns] = teacher.role_call(
            folder, "questions-" + std::to_string(i),
            "Paraphrase the question in nine different ways. Preserve the precise meaning. "
            "Use short English WH questions. Use common verbs and then role nouns. Mix formal and "
            "informal wording. Ask no explanation. Name no person. Do not answer the question.",
            base_qs[static_cast<size_t>(i)], target9);
        for (int k = 0; k < 9; ++k) qs.push_back(returns.at(std::to_string(k)).get<std::string>());
    }
    std::vector<std::string> events;
    std::array<std::string, 2> orders = {
        "Keep the order in which the people appear.",
        "Mention the second person FIRST and the first person SECOND (passive or converse verbs).",
    };
    for (int i = 0; i < 2; ++i) {
        auto [_, returns] = teacher.role_call(
            folder, "events-" + std::to_string(i),
            "Give nine short paraphrases of the sentence with two names. Use different common "
            "verbs, idioms and sentence structures. Use the two exact names once each. Preserve "
            "the roles of the two people and which completed event occurred. " +
                orders[static_cast<size_t>(i)],
            source, target9);
        for (int k = 0; k < 9; ++k) events.push_back(returns.at(std::to_string(k)).get<std::string>());
    }

    // expand()
    json target12 = strings_schema(12);
    std::vector<std::string> styles;
    for (int i = 0; i < 2; ++i) {
        auto [_, drafts] = teacher.role_call(
            folder, "style-" + std::to_string(i),
            "Write twelve diverse, brief, natural ways to ask for this exact same person's role in "
            "the situation. Use very common verbs in the first four, and several role NOUNS in the "
            "rest. Begin some with 'Which person'. Name no specific people. Don't add roles or "
            "objects. Focus on the requested result, and don't refer to the original question.",
            json{{"goal", base_qs[static_cast<size_t>(i)]}, {"event", source}}, target12);
        for (int k = 0; k < 12; ++k) styles.push_back(drafts.at(std::to_string(k)).get<std::string>());
    }
    std::vector<std::string> shorts;
    {
        auto [_, drafts] = teacher.role_call(
            folder, "minimal",
            "Write twelve new, natural sentences of this event type using common short verbs. "
            "Use Zoe and Ivan exactly once and keep any object. Express a DEFINITE completed "
            "event. Mix active and passive, including conversational English. Either person can "
            "play either role.",
            source, target12);
        for (int k = 0; k < 12; ++k) shorts.push_back(drafts.at(std::to_string(k)).get<std::string>());
    }
    {
        (void)teacher.role_call(
            folder, "witnesses",
            "Name the two ROLES involved in the event, in question order. Then suggest eight "
            "single past tense verbs for this event that unambiguously imply the completed result. "
            "Exclude vague actions and any word which could describe only an attempt or degree of "
            "progress. Keep to common verbs and their passives.",
            json{{"event", source}, {"questions", json::array({base, q})}},
            obj_schema(json{{"first", string_schema()},
                            {"second", string_schema()},
                            {"verbs", strings_schema(8)}}));
    }

    // labels()
    std::vector<json> lex;
    for (int i = 0; i < 2; ++i) {
        auto [_, l] = teacher.role_call(
            folder, "lex-" + std::to_string(i),
            "Name the type of PERSON this question asks for. Supply four different singular role "
            "nouns for that person. Then give eight common, simple past verb phrases synonymous "
            "with that person's exact role in the completed event. Use phrases of just one or two "
            "words. Do NOT include pronouns, objects or names.",
            base_qs[static_cast<size_t>(i)],
            obj_schema(json{{"nouns", strings_schema(4)}, {"verbs", strings_schema(8)}}));
        lex.push_back(std::move(l));
    }
    std::vector<std::string> verbs_ev;
    {
        auto [_, items1] = teacher.role_call(
            folder, "core-pairs",
            "I need common short English ways to state this kind of result. Use two names in each "
            "sentence. Alternate between the two perspectives of this relation. Lead with a "
            "different verb (past, active, passive, dative) in every sentence. The first person "
            "named may fill either role. No other details.",
            source, strings_schema(10));
        for (int k = 0; k < 10; ++k) verbs_ev.push_back(items1.at(std::to_string(k)).get<std::string>());
    }

    // core()
    json target8 = strings_schema(8);
    std::vector<std::string> nouns;
    for (int i = 0; i < 2; ++i) {
        auto [_, a] = teacher.role_call(
            folder, "roles-" + std::to_string(i),
            "Identify the role sought by this question, never a real individual's name. Return "
            "EIGHT simple alternative questions about the same role, preferably using different "
            "single NOUNS for the role. Preserve the context. Do not answer the question.",
            base_qs[static_cast<size_t>(i)], target8);
        for (int k = 0; k < 8; ++k) nouns.push_back(a.at(std::to_string(k)).get<std::string>());
    }
    std::set<std::string> decisive;
    {
        auto [_, v] = teacher.role_call(
            folder, "decisive",
            "Look only at the event kind. For each expression give one COMMON past-tense verb, "
            "equivalent to the relationship in this sentence or its inverse. Use verbs for a "
            "COMPLETE, DECISIVE outcome. Give only a single word each time.",
            source, target8);
        for (int k = 0; k < 8; ++k) {
            decisive.insert(ascii_tolower(trim_ws(v.at(std::to_string(k)).get<std::string>())));
        }
    }

    std::vector<std::string> all_qs;
    all_qs.insert(all_qs.end(), qs.begin(), qs.end());
    all_qs.insert(all_qs.end(), styles.begin(), styles.end());
    all_qs.insert(all_qs.end(), nouns.begin(), nouns.end());

    std::vector<std::string> all_ev;
    all_ev.insert(all_ev.end(), events.begin(), events.end());
    all_ev.insert(all_ev.end(), shorts.begin(), shorts.end());
    all_ev.insert(all_ev.end(), verbs_ev.begin(), verbs_ev.end());

    auto lang = collect_language(prompt, all_qs, all_ev, anchors, lex, decisive);
    return json{
        {"qbank", lang.qbank},
        {"ebank", lang.ebank},
        {"witnesses", lang.witnesses},
        {"plan", plan},
        {"uid", uid},
        {"anchors", json::array({anchors[0], anchors[1]})},
    };
}

std::pair<json, json> compile_bank(const std::string &prompt, const json &bank,
                                   const std::vector<json> &answers,
                                   const std::vector<json> &other) {
    auto f = parse_prompt(prompt);
    if (!f) throw ValueError("Invalid prompt.");
    std::string plan_ans = bank.at("plan").at("answer").get<std::string>();
    int source = (f->actors[0] == plan_ans) ? 0 : 1;
    std::array<std::string, 2> anchors = {bank.at("anchors")[0].get<std::string>(),
                                          bank.at("anchors")[1].get<std::string>()};
    std::vector<std::string> ebank = bank.at("ebank").get<std::vector<std::string>>();
    std::vector<std::string> qbank = bank.at("qbank").get<std::vector<std::string>>();

    json events = assign_events(anchors, answers, ebank, source);
    bool has_ev1 = false;
    for (auto it = events.begin(); it != events.end(); ++it) {
        if (it.value().get<int>() == 1) has_ev1 = true;
    }
    if (!events.contains(f->event) || events[f->event].get<int>() != 0 || !has_ev1) {
        throw ValueError("No verified converse to this relation.");
    }
    int table = infer_table(anchors, events, answers);
    json questions = json::object();
    questions[anchors[0]] = 0;
    questions[anchors[1]] = 1;

    for (size_t qi = 2; qi < qbank.size(); ++qi) {
        const std::string &question = qbank[qi];
        if (!sound_question(question, bank.at("witnesses"))) continue;
        std::vector<const json *> readings;
        std::set<int> seen_bits;
        for (const auto &e : other) {
            if (e.at("q").get<std::string>() == question) {
                readings.push_back(&e);
                seen_bits.insert(events.at(e.at("e").get<std::string>()).get<int>());
            }
        }
        if (readings.size() != 4 || seen_bits != std::set<int>{0, 1}) continue;
        std::vector<int> votes;
        for (int v = 0; v < 2; ++v) {
            bool all_ok = true;
            for (const json *r : readings) {
                int evb = events.at(r->at("e").get<std::string>()).get<int>();
                if (!is_json_strict_int(r->at("index")) ||
                    choose_bit(table, v, evb) != r->at("index").get<int>()) {
                    all_ok = false;
                    break;
                }
            }
            if (all_ok) votes.push_back(v);
        }
        if (votes.size() == 1) questions[question] = votes[0];
    }

    auto [checked_q, checked_e] = typed_contrasts(anchors, f->event, questions, events);
    auto [hints, alias_proof] = induce_aliases(checked_q, checked_e);

    std::set<std::string> veto_e, veto_q;
    for (const auto &e : ebank) {
        if (!checked_e.contains(e)) veto_e.insert(e);
    }
    for (const auto &q : qbank) {
        if (!checked_q.contains(q)) veto_q.insert(q);
    }

    json data = {
        {"q", checked_q},
        {"e", checked_e},
        {"topic", bank.at("plan").at("topic")},
        {"table", table},
        {"anchors", json::array({anchors[0], anchors[1]})},
        {"transform", hints},
        {"veto_e", std::vector<std::string>(veto_e.begin(), veto_e.end())},
        {"veto_q", std::vector<std::string>(veto_q.begin(), veto_q.end())},
    };
    if (unpack_model(pack_model(data)) != data) {
        throw ValueError("Compiled role model failed roundtrip.");
    }
    return {data, alias_proof};
}

std::optional<json> qualify_role(const json &item, const StoreHandle &store,
                                 const TeacherBridge &teacher, const std::string &guess) {
    std::string prompt = item.value("prompt", "");
    if (item.value("image_present", false) || item.value("teacher_finish", "") != "eos" ||
        !item.contains("teacher_id") || !item["teacher_id"].is_string() ||
        item["teacher_id"].get<std::string>().empty()) {
        return std::nullopt;
    }
    auto f = parse_prompt(prompt);
    if (!f) return std::nullopt;
    bool has_wh = false;
    for (const auto &w : split_ws(f->question)) {
        if (w == "who" || w == "whom" || w == "which") {
            has_wh = true;
            break;
        }
    }
    auto fg_actor = named_answer(item, *f);
    DiskReaderSource src(store);
    if (!has_wh || !fg_actor || infer(prompt, src)) return std::nullopt;

    json conf = teacher.configuration();
    if (item.contains("teacher_adapter") && item["teacher_adapter"].is_string() &&
        item["teacher_adapter"].get<std::string>() != conf.value("adapter", "")) {
        return std::nullopt;
    }
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != conf) {
        return std::nullopt;
    }

    fs::path folder = store.path() / VERSION / contract_id_of(conf) / sha256_hex(prompt);
    std::error_code ec;
    fs::create_directories(folder, ec);
    FileLock lock(folder / "learn.lock", true);

    try {
        if (auto joined = try_bridge(folder, item, store, teacher, *f)) {
            return joined;
        }
        json bank = collect_bank(folder, teacher, prompt);
        if (bank.at("plan").at("answer").get<std::string>() != *fg_actor) {
            throw ValueError("The visible answer does not identify the proposed role.");
        }

        // exam_events
        std::array<std::string, 2> anchors = {bank.at("anchors")[0].get<std::string>(),
                                              bank.at("anchors")[1].get<std::string>()};
        std::vector<std::string> acts = bank.at("ebank").get<std::vector<std::string>>();
        std::vector<RoleTrialKey> ev_examples;
        for (const auto &x : anchors) {
            for (const auto &e : acts) {
                ev_examples.push_back({x, e, 0});
                ev_examples.push_back({x, e, 1});
            }
        }
        auto primary = run_role_tests(folder, teacher, "events-trial", std::move(ev_examples));
        int y = (f->actors[0] == bank.at("plan").at("answer").get<std::string>()) ? 0 : 1;
        json events = assign_events(anchors, primary, acts, y);

        // exam_queries
        std::string root_ev = acts.at(0);
        std::optional<std::string> opposite;
        for (auto it = events.begin(); it != events.end(); ++it) {
            if (it.value().get<int>() == 1) {
                opposite = it.key();
                break;
            }
        }
        if (!events.contains(root_ev) || events[root_ev].get<int>() != 0 || !opposite) {
            throw ValueError("Teacher did not verify the observed event and its converse.");
        }
        std::vector<std::string> qbank = bank.at("qbank").get<std::vector<std::string>>();
        std::vector<RoleTrialKey> q_panels;
        for (size_t i = 2; i < qbank.size(); ++i) {
            for (const std::string &ev : {root_ev, *opposite}) {
                q_panels.push_back({qbank[i], ev, 0});
                q_panels.push_back({qbank[i], ev, 1});
            }
        }
        auto side = run_role_tests(folder, teacher, "query-trial", std::move(q_panels));

        auto [data, aliases] = compile_bank(prompt, bank, primary, side);
        json proof = {
            {"source", prompt},
            {"bank", bank},
            {"outcomes", primary},
            {"queries", side},
            {"aliases", aliases},
        };
        auto [trials, restored] = examine_isolation(
            data, [&](const std::string &sq, const std::string &se,
                      const std::array<std::string, 2> &actors) {
                return solo_teacher(folder, teacher, sq, se, actors);
            });
        if (!trials.empty()) proof["single_question_readings"] = trials;
        if (!restored.empty()) {
            data["isolated"] = restored;
            (void)unpack_model(pack_model(data));
        }
        return publish_role(folder, item, store, teacher, data, std::move(proof));
    } catch (const ValueError &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    } catch (const json::out_of_range &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    }
}

} // namespace role
} // namespace anpm::rel

/* ============================================================================
 * C ABI Exports: Common & Role Projection / Language / Bridge / Isolation / Teacher
 * ============================================================================ */

extern "C" {

const char *anpm_relations_last_error(void) { return anpm::rel::last_error_cstr(); }

void anpm_relations_free(void *ptr) { std::free(ptr); }

int anpm_role_projection_serve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_role_projection_serve");
        return -1;
    }
    try {
        std::optional<json> link;
        if (store_path[0] == '{') {
            role::InlineReaderSource src(json::parse(store_path));
            link = role::infer(prompt, src);
        } else {
            StoreHandle store(store_path);
            role::DiskReaderSource src(store);
            link = role::infer(prompt, src);
        }
        if (!link) return 0;

        json contract = role::reader_key(link->at("slot").get<int>());
        json run = {
            {"route", "moc"},
            {"accepted", true},
            {"variant", "actor_projection"},
            {"answer", (*link)["answer"]},
            {"bindings", *link},
            {"contract_id", (*link)["reader_contract_id"]},
            {"program", json::array({role::VERSION, role::hex2((*link)["table"].get<int>())})},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"reason", "A verified text relationship selected this exact source span."},
            {"admission",
             {{"decision", "hit"},
              {"label", "Identify the requested role and the order of the two people"},
              {"status", "ok"},
              {"contract", contract},
              {"receipt_contract_id", (*link)["reader_contract_id"]}}},
            {"stages",
             json::array({{{"name", "role_projection"},
                           {"label",
                            "Choose the person and copy the name from the source sentence"},
                           {"status", "ok"},
                           {"details", *link}}})},
        };
        *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_role_bridge_resolve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_role_bridge_resolve");
        return -1;
    }
    try {
        auto parsed = role::parse_prompt(prompt);
        if (!parsed) return 0;

        std::vector<role::LoadedReader> readers;
        if (store_path[0] == '{') {
            role::InlineReaderSource src(json::parse(store_path));
            readers = role::load_readers(src);
        } else {
            StoreHandle store(store_path);
            role::DiskReaderSource src(store);
            readers = role::load_readers(src);
        }

        struct Cand {
            role::LoadedReader lr;
            role::BridgeAlign align;
        };
        std::vector<Cand> cands;
        for (const auto &lr : readers) {
            if (lr.data.contains("parent")) continue;
            auto match = role::bridge_align(*parsed, lr.data);
            if (match) cands.push_back({lr, std::move(*match)});
        }
        if (cands.empty()) return 0;
        if (cands.size() != 1) {
            set_error("Multiple possible role readers.");
            return -1;
        }

        const auto &c = cands[0];
        json ctx_j = nullptr;
        if (c.align.context) {
            ctx_j = json::array({c.align.context->first, c.align.context->second});
        }
        json aq_j = nullptr;
        if (c.align.aq) aq_j = json::array({c.align.aq->first, c.align.aq->second});
        json ae_j = nullptr;
        if (c.align.ae) ae_j = json::array({c.align.ae->first, c.align.ae->second});

        auto exs = role::event_exercises(c.lr.data, parsed->event, c.align.context);
        auto eqs = role::extra_questions(c.lr.data, parsed->question,
                                         c.align.context ? c.align.context->first : "");
        json out = {
            {"slot", c.lr.slot},
            {"topic", c.lr.data["topic"]},
            {"table", c.lr.data["table"]},
            {"anchors", c.lr.data["anchors"]},
            {"parsed", parsed->to_json()},
            {"context", ctx_j},
            {"unknown",
             std::vector<std::string>(c.align.q_unknown.begin(), c.align.q_unknown.end())},
            {"aq", aq_j},
            {"ae", ae_j},
            {"event_exercises", exs},
            {"extra_questions", eqs},
            {"reader_contract_id", contract_id_of(role::reader_key(c.lr.slot))},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_role_language_parse(const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_role_language_parse");
        return -1;
    }
    try {
        if (prompt[0] == '{') {
            json req = json::parse(prompt);
            std::string op = req.value("op", "");
            if (op == "root") {
                std::string w = req.at("word").get<std::string>();
                json out = {{"word", w}, {"root", role::verb_root(w)}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "entails") {
                std::string v = req.at("verb").get<std::string>();
                std::set<std::string> anchors;
                for (const auto &a : req.at("anchors")) anchors.insert(a.get<std::string>());
                auto proof = role::verb_entails(v, anchors);
                json out = {{"verb", v}, {"entails", nullptr}};
                if (proof) out["entails"] = json::array({(*proof)[0], (*proof)[1], (*proof)[2]});
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "collect") {
                std::string seed = req.at("seed").get<std::string>();
                auto qs = req.at("qs").get<std::vector<std::string>>();
                auto events = req.at("events").get<std::vector<std::string>>();
                std::array<std::string, 2> anchors = {req.at("anchors")[0].get<std::string>(),
                                                      req.at("anchors")[1].get<std::string>()};
                auto lex = req.value("lex", std::vector<json>{});
                std::set<std::string> dec;
                if (req.contains("decisive")) {
                    for (const auto &d : req["decisive"]) dec.insert(d.get<std::string>());
                }
                auto col = role::collect_language(seed, qs, events, anchors, lex, dec);
                json out = {{"qbank", col.qbank}, {"ebank", col.ebank}, {"witnesses", col.witnesses}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "induce_aliases") {
                auto [hints, proof] = role::induce_aliases(req.at("q"), req.at("e"));
                json out = {{"hints", hints}, {"proof", proof}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "typed_contrasts") {
                std::array<std::string, 2> anchors = {req.at("anchors")[0].get<std::string>(),
                                                      req.at("anchors")[1].get<std::string>()};
                auto [q2, e2] = role::typed_contrasts(anchors, req.at("source").get<std::string>(),
                                                      req.at("q"), req.at("e"));
                json out = {{"q", q2}, {"e", e2}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "sound_question") {
                bool ok = role::sound_question(req.at("text").get<std::string>(),
                                               req.at("witnesses"));
                json out = {{"sound", ok}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            set_error("Unknown role_language op: " + op);
            return -1;
        }

        auto parsed = role::parse_prompt(prompt);
        if (!parsed) return 0;

        auto qt = role::bridge_terms(parsed->question);
        auto et = role::bridge_terms(parsed->event);
        json roots = json::object();
        for (const auto &t : qt) roots[t] = role::verb_root(t);
        for (const auto &t : et) roots[t] = role::verb_root(t);

        json out = {
            {"parsed", parsed->to_json()},
            {"question_terms", std::vector<std::string>(qt.begin(), qt.end())},
            {"event_terms", std::vector<std::string>(et.begin(), et.end())},
            {"roots", roots},
            {"wordnet_available", role::load_wordnet().available},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_role_isolation_check(const char *req_json, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_role_isolation_check");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        const json &data = req.at("data");

        if (req.contains("disputed") && req["disputed"].is_string()) {
            auto eqs = role::isolation_equivalents(data, req["disputed"].get<std::string>());
            json arr = json::array();
            for (const auto &t : eqs) arr.push_back(json::array({t[0], t[1], t[2]}));
            *json_out = dup_string(json{{"equivalents", arr}}.dump());
            return 1;
        }

        if (req.contains("observations") && req["observations"].is_object()) {
            const json &obs = req["observations"];
            std::map<std::pair<std::string, std::string>, size_t> counters;
            int call_count = 0;
            auto [proofs, restore] = role::examine_isolation(
                data, [&](const std::string &q, const std::string &e,
                          const std::array<std::string, 2> &actors) -> json {
                    ++call_count;
                    size_t idx_n = counters[{e, q}]++;
                    json r = json{{"actors", json::array({actors[0], actors[1]})},
                                  {"q", q},
                                  {"e", e},
                                  {"index", nullptr}};
                    if (obs.contains(e) && obs[e].is_object() && obs[e].contains(q)) {
                        const auto &seq = obs[e][q];
                        if (seq.is_array() && idx_n < seq.size()) {
                            const auto &entry = seq[idx_n];
                            if (entry.is_object() && entry.contains("index")) {
                                r["index"] = entry["index"];
                            } else if (entry.is_null() || is_json_strict_int(entry)) {
                                r["index"] = entry;
                            } else if (entry.is_string()) {
                                std::string s = entry.get<std::string>();
                                if (s == actors[0]) r["index"] = 0;
                                else if (s == actors[1]) r["index"] = 1;
                            }
                        }
                    } else if (obs.contains("default_index")) {
                        r["index"] = obs["default_index"];
                    }
                    return r;
                });
            json out = {{"proofs", proofs}, {"restore", restore}, {"call_count", call_count}};
            *json_out = dup_string(out.dump());
            return 1;
        }

        if (req.contains("folder") && req["folder"].is_string()) {
            std::optional<json> tid;
            if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
                tid = req["teacher_identity"];
            }
            TeacherBridge teacher(nullptr, nullptr, tid);
            fs::path folder = req["folder"].get<std::string>();
            auto [proofs, restore] = role::examine_isolation(
                data, [&](const std::string &q, const std::string &e,
                          const std::array<std::string, 2> &actors) {
                    return role::solo_teacher(folder, teacher, q, e, actors);
                });
            json out = {{"proofs", proofs}, {"restore", restore}};
            *json_out = dup_string(out.dump());
            return 1;
        }

        // Pure offline eligibility check across veto_e
        json eligible = json::object();
        if (data.contains("veto_e") && data["veto_e"].is_array()) {
            std::vector<std::string> ve = data["veto_e"].get<std::vector<std::string>>();
            std::sort(ve.begin(), ve.end());
            for (const auto &d : ve) {
                auto eqs = role::isolation_equivalents(data, d);
                if (eqs.empty()) continue;
                std::set<int> bits;
                for (const auto &p : eqs) bits.insert(data.at("e").at(p[0]).get<int>());
                if (bits.size() != 1) continue;
                json arr = json::array();
                for (const auto &p : eqs) arr.push_back(json::array({p[0], p[1], p[2]}));
                eligible[d] = arr;
            }
        }
        json out = {{"eligible", eligible}, {"proofs", json::object()}, {"restore", json::object()}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_role_teach(const char *store_path, const char *req_json,
                    anpm_relations_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_role_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");

        if (action == "infer_table") {
            std::array<std::string, 2> anchors = {req.at("anchors")[0].get<std::string>(),
                                                  req.at("anchors")[1].get<std::string>()};
            int t = role::infer_table(anchors, req.at("events"),
                                      req.at("rows").get<std::vector<json>>());
            *json_out = dup_string(json{{"table", t}}.dump());
            return 1;
        }
        if (action == "assign") {
            std::array<std::string, 2> anchors = {req.at("anchors")[0].get<std::string>(),
                                                  req.at("anchors")[1].get<std::string>()};
            json acts = role::assign_events(anchors, req.at("readings").get<std::vector<json>>(),
                                            req.at("events").get<std::vector<std::string>>(),
                                            req.at("source").get<int>());
            *json_out = dup_string(acts.dump());
            return 1;
        }
        if (action == "named_answer") {
            auto parsed = role::parse_prompt(req.at("prompt").get<std::string>());
            if (!parsed) return 0;
            auto ans = role::named_answer(req.at("item"), *parsed);
            if (!ans) return 0;
            *json_out = dup_string(json{{"answer", *ans}}.dump());
            return 1;
        }
        if (action == "pack") {
            *json_out = dup_string(role::pack_model(req.at("model")).dump());
            return 1;
        }
        if (action == "unpack") {
            *json_out = dup_string(role::unpack_model(req.at("program")).dump());
            return 1;
        }
        if (action == "read_field") {
            auto hit = role::read_field(req.at("model"), req.at("field").get<std::string>(),
                                        req.at("text").get<std::string>());
            if (!hit) return 0;
            *json_out = dup_string(json{{"bit", hit->first}, {"matched", hit->second}}.dump());
            return 1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required for anpm_role_teach qualify");
            return -1;
        }
        json item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "text_relation");
        std::optional<json> tid;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
            tid = req["teacher_identity"];
        }
        StoreHandle store(store_path);
        TeacherBridge teacher(teacher_cb, ctx, tid);
        auto res = role::qualify_role(item, store, teacher, guess);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
