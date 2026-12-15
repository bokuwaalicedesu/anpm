#include "counting_internal.hpp"

namespace anpm::counting {

namespace {

const std::array<std::string, 4> kGuards = {"ordered", "filled", "independent_reuse", "total_count"};
const std::array<std::string, 2> kRoles = {"choices", "slots"};

const std::set<std::string> &kArticles() {
    static const std::set<std::string> k = {"a", "an", "the"};
    return k;
}
const std::set<std::string> &kPrep() {
    static const std::set<std::string> k = {"at",   "in",   "on",   "of",   "with",   "by",  "to",
                                            "for",  "from", "into", "across", "over", "as"};
    return k;
}
const std::set<std::string> &kModals() {
    static const std::set<std::string> k = {"can",   "could", "may",    "might", "must",
                                            "would", "shall", "should", "will"};
    return k;
}
const std::set<std::string> &kBe() {
    static const std::set<std::string> k = {"is", "are", "was", "were", "being", "been", "be"};
    return k;
}
const std::set<std::string> &kPronoun() {
    static const std::set<std::string> k = {"i",    "we",  "you",   "he",  "she", "they",
                                            "it",   "them","me",    "us",  "my",  "our",
                                            "their","its", "his",   "her", "your"};
    return k;
}
const std::set<std::string> &kBoundary() {
    static const std::set<std::string> k = {",", ".", "?", "!", ";", ":"};
    return k;
}
const std::set<std::string> &kGeneric() {
    static const std::set<std::string> k = {
        "a",    "an",    "the",   "at",    "in",     "on",    "of",    "with", "by",    "to",
        "for",  "from",  "into",  "across","over",   "as",    "can",   "could","may",   "might",
        "must", "would", "shall", "should","will",   "i",     "we",    "you",  "he",    "she",
        "they", "it",    "them",  "me",    "us",     "my",    "our",   "their","its",   "his",
        "her",  "your",  "is",    "are",   "was",    "were",  "being", "been", "be",    "and",
        "or",   "has",   "have",  "do",    "does",   "how",   "many",  "there","that",  "this",
        "these","those"};
    return k;
}
const std::set<std::string> &kPolarity() {
    static const std::set<std::string> k = {
        "not",     "no",     "nor",     "neither", "never",     "without", "cannot",
        "whether", "if",     "unless",  "except",  "but",       "only",    "instead",
        "otherwise", "until","provided","despite"};
    return k;
}
const std::set<std::string> &kUniversal() {
    static const std::set<std::string> k = {"every", "each", "all"};
    return k;
}

std::set<std::vector<std::string>> seq_fragments(const std::vector<std::string> &ws, size_t max_n = 4) {
    std::set<std::vector<std::string>> out;
    size_t lim = std::min(max_n, ws.size());
    for (size_t k = 1; k <= lim; ++k) {
        for (size_t i = 0; i + k <= ws.size(); ++i) {
            out.emplace(ws.begin() + static_cast<std::ptrdiff_t>(i),
                        ws.begin() + static_cast<std::ptrdiff_t>(i + k));
        }
    }
    return out;
}

std::string noun_normal(const std::string &w,
                        const std::map<std::string, std::set<std::string>> &names) {
    std::vector<std::string> matches;
    for (const auto &[k, ss] : names) {
        if (ss.count(w)) matches.push_back(k);
    }
    return (matches.size() == 1) ? ("@" + matches[0]) : w;
}

std::vector<std::pair<std::vector<std::string>, std::vector<std::string>>> unanimous_atoms(
    const std::vector<std::pair<std::vector<std::string>, std::string>> &positive) {
    std::map<std::vector<std::string>, std::set<std::string>> owners;
    for (const auto &[p, uid] : positive) {
        for (const auto &gram : seq_fragments(p, 3)) owners[gram].insert(uid);
    }
    std::vector<std::pair<std::vector<std::string>, std::vector<std::string>>> out;
    for (const auto &[p, ids] : owners) {
        if (ids.size() < 2) continue;
        bool has_content = false;
        for (const auto &w : p) {
            if (is_all_ascii_alpha(w) && !kGeneric().count(w) && !kUniversal().count(w) &&
                !kPolarity().count(w)) {
                has_content = true;
                break;
            }
        }
        if (has_content) out.emplace_back(p, std::vector<std::string>(ids.begin(), ids.end()));
    }
    return out;
}

struct PredicatesImpl {
    std::map<std::string, std::set<std::string>> names;
    std::map<std::string, std::vector<std::pair<std::vector<std::string>, std::string>>> facts;
    std::map<std::vector<std::string>, std::string> allowed;
    std::set<std::vector<std::string>> denied;
    std::set<std::string> terms;
    std::map<std::string, std::set<std::vector<std::string>>> modifiers;
    std::map<std::string, std::set<std::vector<std::string>>> roles;
    std::map<std::string, std::vector<std::pair<std::vector<std::string>, std::string>>> lex;
    std::set<std::vector<std::string>> hazards;
    std::map<std::string, std::set<std::tuple<std::string, std::string, std::string>>> learnt_adj;
    std::map<std::string, std::vector<std::pair<std::vector<std::string>, std::vector<std::string>>>>
        atoms;
    std::set<std::string> territory;
    std::set<std::string> operators;
    std::set<std::string> selection;
    std::map<std::string, std::vector<std::pair<std::vector<std::string>, std::string>>> shapes;
    std::map<std::string, std::map<std::string, std::set<std::string>>> witness_terms;
    std::map<std::string, std::vector<std::pair<std::vector<std::string>, std::string>>>
        predicate_clauses;
    std::map<std::string, std::set<std::string>> finite;
    std::set<std::vector<std::string>> prefixes;
    std::set<std::string> goal_words;

    explicit PredicatesImpl(const json &data) {
        for (auto &[k, arr] : data.at("names").items()) {
            for (const auto &v : arr) names[k].insert(v.get<std::string>());
        }
        for (auto &[k, arr] : data.at("facts").items()) {
            for (const auto &pr : arr) {
                facts[k].emplace_back(pr.at(0).get<std::vector<std::string>>(),
                                      pr.at(1).get<std::string>());
            }
        }
        for (const auto &pr : data.at("accepted")) {
            auto p = pr.at(0).get<std::vector<std::string>>();
            territory.insert(p.begin(), p.end());
            allowed[std::move(p)] = pr.at(1).get<std::string>();
        }
        for (const auto &p : data.at("denied")) denied.insert(p.get<std::vector<std::string>>());
        for (const auto &t : data.at("terms")) terms.insert(t.get<std::string>());
        for (auto &[k, arr] : data.at("modifiers").items()) {
            for (const auto &p : arr) modifiers[k].insert(p.get<std::vector<std::string>>());
        }
        for (auto &[k, arr] : data.at("roles").items()) {
            for (const auto &p : arr) roles[k].insert(p.get<std::vector<std::string>>());
        }
        if (data.contains("lexicon") && data["lexicon"].is_object()) {
            for (auto &[k, pairs] : data["lexicon"].items()) {
                for (const auto &pr : pairs) {
                    auto p = pr.at(0).get<std::vector<std::string>>();
                    if (p.empty()) continue;
                    std::string u = pr.at(1).get<std::string>();
                    operators.insert(p.begin(), p.end());
                    if (k == "hazard") hazards.insert(p);
                    if (k == "selection") selection.insert(p.begin(), p.end());
                    lex[k].emplace_back(std::move(p), std::move(u));
                }
            }
        }
        for (const auto &[g, items] : facts) {
            atoms[g] = unanimous_atoms(items);
            for (const auto &[p, uid] : items) {
                shapes[g].emplace_back(meaning_grammatical(p), uid);
                for (size_t j = 0; j < p.size(); ++j) {
                    const auto &w = p[j];
                    if (!w.empty() && w[0] == '@' && j > 0) learnt_adj[g].emplace(p[j - 1], w, uid);
                    if (!(!w.empty() && (w[0] == '@' || w[0] == '#')) && !kGeneric().count(w) &&
                        !kUniversal().count(w) && !kPolarity().count(w)) {
                        witness_terms[g][w].insert(uid);
                    }
                    if (w == "be" && j > 0 && j + 1 < p.size() && !kGeneric().count(p[j + 1]) &&
                        !kPolarity().count(p[j + 1])) {
                        predicate_clauses[g].emplace_back(
                            std::vector<std::string>{p[j - 1], p[j], p[j + 1]}, uid);
                    }
                    if (!kGeneric().count(w) && is_all_ascii_alpha(w)) finite[g].insert(w);
                }
            }
        }
        for (const auto &[p, _] : facts["total_count"]) {
            if (!p.empty()) {
                if (p[0] == "how" && p.size() >= 2) prefixes.insert({p[0], p[1]});
                else prefixes.insert({p[0]});
                goal_words.insert(p.begin(), p.end());
            }
        }
    }

    void evidence(
        const std::vector<WordTok> &seg, const std::map<std::string, std::set<std::string>> &nms,
        std::vector<std::string> &norm_out,
        std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>>
            &result) const {
        std::vector<std::string> seq;
        seq.reserve(seg.size());
        for (const auto &w : seg) seq.push_back(w.text);
        norm_out = meaning_normalize(seq, nms);
        result.clear();

        for (const auto &[guard, items] : facts) {
            for (const auto &[p, uid] : items) {
                if (seq_contained(norm_out, p)) {
                    result.emplace(guard, std::make_tuple(uid, "grounded predicate", p));
                }
            }
        }
        static const std::vector<std::pair<std::string, std::string>> kLexMap = {
            {"index", "ordered"},
            {"sequence", "ordered"},
            {"independence", "independent_reuse"},
            {"repeat", "independent_reuse"},
            {"obligatory", "filled"}};
        bool has_slots = std::find(norm_out.begin(), norm_out.end(), "@slots") != norm_out.end();
        bool has_choices = std::find(norm_out.begin(), norm_out.end(), "@choices") != norm_out.end();
        bool has_outcomes = std::find(norm_out.begin(), norm_out.end(), "@outcomes") != norm_out.end();
        bool has_num = std::find(norm_out.begin(), norm_out.end(), "#") != norm_out.end();

        for (const auto &[label, guard] : kLexMap) {
            auto lit = lex.find(label);
            if (lit == lex.end()) continue;
            for (const auto &[p, uid] : lit->second) {
                if (!seq_contained(seq, p)) continue;
                size_t pos = 0;
                for (; pos + p.size() <= seq.size(); ++pos) {
                    if (std::equal(p.begin(), p.end(), seq.begin() + static_cast<std::ptrdiff_t>(pos))) {
                        break;
                    }
                }
                std::vector<std::string> prefix(seq.begin(), seq.begin() + static_cast<std::ptrdiff_t>(pos));
                size_t after_idx = meaning_normalize(prefix, nms).size() + p.size();
                if (label == "index" && (after_idx >= norm_out.size() || norm_out[after_idx] != "@slots")) {
                    continue;
                }
                if (label == "obligatory" && !has_slots) continue;
                if (label == "sequence" && !(has_slots || has_outcomes || has_num)) continue;
                if ((label == "independence" || label == "repeat") &&
                    !(has_slots || has_choices || has_num)) {
                    continue;
                }
                result.emplace(guard, std::make_tuple(uid, "teacher-verified operator", p));
            }
        }
        for (const auto &[g, items] : predicate_clauses) {
            for (const auto &[phrase, uid] : items) {
                if (seq_contained(norm_out, phrase)) {
                    result.emplace(g, std::make_tuple(uid, "grounded subject and predicate", phrase));
                }
            }
        }
        std::vector<std::string> norm_no_ent;
        bool norm_has_ent = false;
        for (const auto &t : norm_out) {
            if (!t.empty() && t[0] == '@') norm_has_ent = true;
            else if (!kPronoun().count(t)) norm_no_ent.push_back(t);
        }
        for (const auto &[g, items] : facts) {
            for (const auto &[phrase, uid] : items) {
                if (phrase.size() < 2) continue;
                std::vector<std::string> p;
                bool phrase_has_ent = false;
                int term_cnt = 0;
                for (const auto &t : phrase) {
                    if (!t.empty() && t[0] == '@') {
                        phrase_has_ent = true;
                        continue;
                    }
                    if (kPronoun().count(t) || kArticles().count(t)) continue;
                    p.push_back(t);
                    if (!kGeneric().count(t) && !kPolarity().count(t) && is_all_ascii_alpha(t)) {
                        ++term_cnt;
                    }
                }
                if (term_cnt == 0 || p.size() < 2) continue;
                if (p.size() >= 3 ||
                    ((kModals().count(p[0]) || kPrep().count(p[0])) && !kGeneric().count(p.back()))) {
                    if (seq_contained(norm_no_ent, p) && (!phrase_has_ent || norm_has_ent)) {
                        result.emplace(g, std::make_tuple(uid, "grounded predicate with bound noun", p));
                    }
                }
            }
        }
        auto normalized = meaning_grammatical(norm_out);
        for (const auto &[g, pairs] : shapes) {
            for (const auto &[sh, uid] : pairs) {
                if (sh.size() >= 2 && seq_contained(normalized, sh)) {
                    result.emplace(g, std::make_tuple(uid, "typed predicate", sh));
                }
            }
        }
        auto wit = witness_terms.find("filled");
        if (wit != witness_terms.end() && has_slots) {
            for (const auto &[term, ids] : wit->second) {
                if (ids.size() < 2 || std::find(norm_out.begin(), norm_out.end(), term) == norm_out.end()) {
                    continue;
                }
                if (seq_contained(normalized, {term, "\xe2\x88\x80", "@slots"}) ||
                    seq_contained(normalized, {"\xe2\x88\x80", "@slots", "must", term})) {
                    result.emplace("filled",
                                   std::make_tuple(*ids.begin(), "universal typed predicate",
                                                   std::vector<std::string>{term}));
                }
            }
        }
        for (const char *g : {"ordered", "independent_reuse"}) {
            auto ait = atoms.find(g);
            if (ait == atoms.end()) continue;
            for (const auto &[p, ids] : ait->second) {
                if (!seq_contained(norm_out, p)) continue;
                if (p.size() == 1) {
                    const std::string &w = p[0];
                    bool licensed = false;
                    if (std::string_view(g) == "ordered") {
                        auto fit = facts.find(g);
                        if (fit != facts.end()) {
                            for (const auto &[old, _] : fit->second) {
                                if ((seq_contained(old, {w, "@slots"}) &&
                                     seq_contained(norm_out, {w, "@slots"})) ||
                                    (seq_contained(old, {"@slots", "be", w}) &&
                                     seq_contained(norm_out, {"@slots", "be", w}))) {
                                    licensed = true;
                                    break;
                                }
                            }
                        }
                    } else {
                        licensed = ends_with(w, "ly") && (has_slots || has_choices || has_num);
                    }
                    if (!licensed) continue;
                } else {
                    bool has_struct = false;
                    for (const auto &w : p) {
                        if ((!w.empty() && w[0] == '@') || kModals().count(w) || kPrep().count(w) ||
                            w == "be") {
                            has_struct = true;
                            break;
                        }
                    }
                    if (!has_struct) continue;
                }
                result.emplace(g, std::make_tuple(ids[0], "independent teacher witnesses", p));
            }
        }
        std::set<std::string> gram(norm_out.begin(), norm_out.end());
        bool univ = false;
        for (const auto &u : kUniversal()) {
            if (gram.count(u)) univ = true;
        }
        bool bad_modal = false;
        for (const auto &m : kModals()) {
            if (m != "must" && m != "shall" && gram.count(m)) bad_modal = true;
        }
        bool seq_has_one = std::find(seq.begin(), seq.end(), "#1") != seq.end();
        if (univ && has_slots && has_choices && seq_has_one && !bad_modal) {
            auto fit_f = finite.find("filled");
            std::string op;
            for (const auto &w : norm_out) {
                bool in_heads = selection.count(w) || (fit_f != finite.end() && fit_f->second.count(w));
                if (in_heads && !kUniversal().count(w) && !kGeneric().count(w)) {
                    op = w;
                    break;
                }
            }
            if (!op.empty()) {
                std::string owner;
                auto f_it = facts.find("filled");
                if (f_it != facts.end()) {
                    for (const auto &[p, uid] : f_it->second) {
                        if (std::find(p.begin(), p.end(), op) != p.end()) {
                            owner = uid;
                            break;
                        }
                    }
                }
                if (owner.empty()) {
                    auto l_it = lex.find("selection");
                    if (l_it != lex.end()) {
                        for (const auto &[p, uid] : l_it->second) {
                            if (std::find(p.begin(), p.end(), op) != p.end()) {
                                owner = uid;
                                break;
                            }
                        }
                    }
                }
                if (!owner.empty()) {
                    result.emplace("filled", std::make_tuple(owner, "universal, single selection",
                                                             std::vector<std::string>{op}));
                }
            }
        }
        if (univ && (has_slots || has_num) && (seq_has_one || has_choices) && !bad_modal) {
            std::string head;
            for (const auto &w : norm_out) {
                if (selection.count(w)) {
                    head = w;
                    break;
                }
            }
            if (!head.empty()) {
                auto l_it = lex.find("selection");
                if (l_it != lex.end()) {
                    for (const auto &[t, uid] : l_it->second) {
                        if (std::find(t.begin(), t.end(), head) != t.end()) {
                            result.emplace("filled", std::make_tuple(uid, "universal assignment",
                                                                     std::vector<std::string>{head}));
                            break;
                        }
                    }
                }
            }
        }
    }

    std::map<std::string, std::set<std::string>> identities(const std::vector<WordTok> &seq,
                                                            const json &bound) const {
        auto out = names;
        for (const auto &k : kRoles) {
            if (!bound.contains(k) || !bound[k].is_object() || !bound[k].contains("start")) continue;
            size_t st = bound[k].at("start").get<size_t>();
            size_t idx = seq.size();
            for (size_t i = 0; i < seq.size(); ++i) {
                if (seq[i].start == st) {
                    idx = i;
                    break;
                }
            }
            if (idx == seq.size()) continue;
            std::vector<std::string> tail;
            for (size_t i = idx + 1; i < std::min(seq.size(), idx + 5); ++i) tail.push_back(seq[i].text);
            for (size_t j = 0; j < tail.size(); ++j) {
                const std::string &w = tail[j];
                if (!is_all_ascii_alpha(w) || kGeneric().count(w) || kPolarity().count(w)) break;
                bool is_ord_adj = false;
                auto oit = learnt_adj.find("ordered");
                if (oit != learnt_adj.end()) {
                    for (const auto &tup : oit->second) {
                        if (std::get<0>(tup) == w) {
                            is_ord_adj = true;
                            break;
                        }
                    }
                }
                if (j + 1 < tail.size() &&
                    (out[k].count(tail[j + 1]) || operators.count(w) || is_ord_adj)) {
                    continue;
                }
                bool in_other = false;
                for (const auto &[ok, vs] : out) {
                    if (ok != k && vs.count(w)) {
                        in_other = true;
                        break;
                    }
                }
                if (!in_other) out[k].insert(w);
                break;
            }
        }
        return out;
    }

    std::optional<std::pair<Dimensions, json>> numeric(const std::string &text) const {
        auto ns = number_spans(text);
        if (ns.size() < 2 || ns.size() > 5) return std::nullopt;
        auto groups = meaning_spans(meaning_tokenize(text));
        std::map<std::string, std::vector<std::pair<int, NumberSpan>>> cands;
        for (const auto &s : ns) {
            const std::vector<WordTok> *grp = nullptr;
            size_t at = 0;
            for (const auto &g : groups) {
                for (size_t i = 0; i < g.size(); ++i) {
                    if (g[i].start == s.start) {
                        grp = &g;
                        at = i;
                        break;
                    }
                }
                if (grp) break;
            }
            if (!grp) return std::nullopt;
            std::vector<std::string> left, right;
            for (size_t i = 0; i < at; ++i) left.push_back((*grp)[i].text);
            for (size_t i = at + 1; i < grp->size(); ++i) right.push_back((*grp)[i].text);

            std::map<std::string, int> scores;
            for (const auto &k : kRoles) {
                int sc = 0;
                auto rit = roles.find(k);
                for (int n : {1, 2, 3}) {
                    if (rit != roles.end()) {
                        if (left.size() >= static_cast<size_t>(n)) {
                            std::vector<std::string> key = {"left"};
                            key.insert(key.end(), left.end() - n, left.end());
                            if (rit->second.count(key)) sc += n * n;
                        }
                        if (right.size() >= static_cast<size_t>(n)) {
                            std::vector<std::string> key = {"right"};
                            key.insert(key.end(), right.begin(), right.begin() + n);
                            if (rit->second.count(key)) sc += n * n;
                        }
                    }
                }
                auto nit = names.find(k);
                if (!right.empty() && nit != names.end() && nit->second.count(right[0])) sc += 8;
                auto mit = modifiers.find(k);
                if (mit != modifiers.end()) {
                    for (const auto &tag : mit->second) {
                        if (right.size() > tag.size() &&
                            std::equal(tag.begin(), tag.end(), right.begin())) {
                            sc += 4;
                            if (nit != names.end() && nit->second.count(right[tag.size()])) sc += 8;
                        }
                    }
                }
                scores[k] = sc;
            }
            for (const auto &k : kRoles) {
                std::string other = (k == "choices") ? "slots" : "choices";
                if (scores[k] >= 3 && scores[k] > scores[other]) {
                    cands[k].emplace_back(scores[k] - scores[other], s);
                }
            }
        }
        std::map<std::string, NumberSpan> res;
        for (const auto &k : kRoles) {
            auto &cs = cands[k];
            std::sort(cs.begin(), cs.end(), [](const auto &a, const auto &b) { return a.first > b.first; });
            if (cs.empty() || (cs.size() > 1 && cs[0].first == cs[1].first)) return std::nullopt;
            res[k] = cs[0].second;
        }
        for (const auto &x : ns) {
            if (x.start != res["choices"].start && x.start != res["slots"].start && x.value != 1) {
                return std::nullopt;
            }
        }
        try {
            return std::make_pair(Dimensions(res["choices"].value, res["slots"].value),
                                  json{{"choices", res["choices"].to_json()},
                                       {"slots", res["slots"].to_json()}});
        } catch (const ValueError &) {
            return std::nullopt;
        }
    }

    std::optional<std::pair<Dimensions, json>> enumeration(const std::string &text) const {
        auto tokens = meaning_tokenize(text);
        auto numbers = number_spans(text);
        std::vector<NumberSpan> slots;
        for (const auto &n : numbers) {
            if (1 < n.value && n.value <= 16) slots.push_back(n);
        }
        if (slots.size() != 1) return std::nullopt;
        const auto &slot = slots[0];
        for (const auto &n : numbers) {
            if (n.value != 1 && n.start != slot.start) return std::nullopt;
        }
        size_t pos = tokens.size();
        for (size_t i = 0; i < tokens.size(); ++i) {
            if (tokens[i].start == slot.start) {
                pos = i;
                break;
            }
        }
        if (pos == tokens.size()) return std::nullopt;
        std::vector<std::string> right;
        for (size_t i = pos + 1; i < std::min(tokens.size(), pos + 5); ++i) right.push_back(tokens[i].text);
        auto sit = names.find("slots");
        bool typed = !right.empty() && sit != names.end() && sit->second.count(right[0]);
        if (!typed && sit != names.end()) {
            auto mit = modifiers.find("slots");
            if (mit != modifiers.end()) {
                for (const auto &tag : mit->second) {
                    if (right.size() > tag.size() &&
                        std::equal(tag.begin(), tag.end(), right.begin()) &&
                        sit->second.count(right[tag.size()])) {
                        typed = true;
                        break;
                    }
                }
            }
        }
        if (!typed) return std::nullopt;

        std::vector<json> hits;
        auto fit_f = finite.find("filled");
        for (size_t i = 0; i < tokens.size(); ++i) {
            if (tokens[i].text != "or" || i == 0 || i + 1 >= tokens.size()) continue;
            size_t stop = i + 1 + (kArticles().count(tokens[i + 1].text) ? 1 : 0);
            int j = static_cast<int>(i) - 1;
            if (j >= 0 && tokens[static_cast<size_t>(j)].text == ",") --j;
            if (stop >= tokens.size() || j < 0) continue;
            std::vector<std::string> opts = {tokens[stop].text, tokens[static_cast<size_t>(j)].text};
            if (stop + 1 < tokens.size() && !kBoundary().count(tokens[stop + 1].text) &&
                tokens[stop + 1].text != "and") {
                continue;
            }
            size_t first = static_cast<size_t>(j);
            while (first > 2) {
                size_t k = first - 1;
                if (kArticles().count(tokens[k].text)) {
                    if (k == 0) break;
                    --k;
                }
                if (k == 0 || tokens[k].text != ",") break;
                --k;
                if (!is_all_ascii_alpha(tokens[k].text)) break;
                opts.push_back(tokens[k].text);
                first = k;
            }
            size_t pstart = (first >= 4) ? (first - 4) : 0;
            bool prev_ok = false;
            for (size_t k = pstart; k < first; ++k) {
                const auto &w = tokens[k].text;
                if (selection.count(w) || (fit_f != finite.end() && fit_f->second.count(w)) ||
                    w == "either") {
                    prev_ok = true;
                    break;
                }
            }
            if (!prev_ok) continue;
            std::set<std::string> uniq(opts.begin(), opts.end());
            bool all_valid = (uniq.size() == opts.size());
            for (const auto &w : opts) {
                if (!is_all_ascii_alpha(w) || kGeneric().count(w) || kPolarity().count(w)) all_valid = false;
            }
            if (!all_valid) continue;
            size_t cs = tokens[first].start, ce = tokens[stop].end;
            hits.push_back({{"start", cs},
                            {"end", ce},
                            {"value", static_cast<int>(opts.size())},
                            {"text", utf8_slice(text, cs, ce)},
                            {"members", opts}});
        }
        if (hits.size() != 1) return std::nullopt;
        int cv = hits[0].at("value").get<int>();
        if (cv < 2 || cv > 32) return std::nullopt;
        return std::make_pair(Dimensions(cv, slot.value),
                              json{{"choices", hits[0]}, {"slots", slot.to_json()}});
    }

    std::pair<std::optional<Dimensions>, json> inspect(
        const std::string &text, const std::optional<std::pair<Dimensions, json>> &roles_in) const {
        if (Utf8Index::build(text).cp_len() > 650) return {std::nullopt, {{"stop", "length"}}};
        auto ts = meaning_tokenize(text);
        auto groups = meaning_spans(ts);
        auto binding = roles_in.has_value() ? roles_in : (numeric(text).has_value() ? numeric(text) : enumeration(text));
        if (!binding) return {std::nullopt, {{"stop", "operands"}}};
        auto [dims, raw] = *binding;
        if (roles_in.has_value()) {
            auto local = numeric(text);
            bool eq = local.has_value();
            if (eq) {
                for (const auto &k : kRoles) {
                    if (local->second.at(k).at("start") != raw.at(k).at("start") ||
                        local->second.at(k).at("end") != raw.at(k).at("end")) {
                        eq = false;
                    }
                }
            }
            if (!eq) return {std::nullopt, {{"stop", "no second role witness"}}};
        }
        auto nms = identities(ts, raw);
        if (raw.contains("choices") && raw["choices"].contains("members")) {
            for (const auto &m : raw["choices"]["members"]) nms["choices"].insert(m.get<std::string>());
        }
        for (size_t gi = 0; gi < groups.size(); ++gi) {
            std::vector<std::string> before;
            for (const auto &w : groups[gi]) before.push_back(w.text);
            std::set<std::string> previous;
            for (size_t oj = 0; oj < groups.size(); ++oj) {
                if (oj == gi) continue;
                for (const auto &y : groups[oj]) previous.insert(y.text);
            }
            bool has_pfx = false;
            for (const auto &p : prefixes) {
                if (p.size() <= before.size() && std::equal(p.begin(), p.end(), before.begin())) {
                    has_pfx = true;
                    break;
                }
            }
            if (has_pfx) {
                for (size_t idx = 2; idx < std::min<size_t>(5, before.size()); ++idx) {
                    const auto &w = before[idx];
                    if (!is_all_ascii_alpha(w) || kGeneric().count(w)) break;
                    if (nms["choices"].count(w) || nms["slots"].count(w)) break;
                    if (nms["outcomes"].count(w) || (!goal_words.count(w) && previous.count(w))) {
                        nms["outcomes"].insert(w);
                        break;
                    }
                }
            }
        }

        const auto &cw = concrete_words();
        std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>> joined;
        json details = json::array();
        int goals = 0;

        for (const auto &seg : groups) {
            std::vector<std::string> seq;
            for (const auto &w : seg) seq.push_back(w.text);
            std::vector<std::string> norm;
            std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>> facts;
            evidence(seg, nms, norm, facts);
            bool admitted = allowed.count(norm) > 0;
            auto frags = seq_fragments(norm, 4);
            bool safe_pol = false;
            if (!facts.empty()) {
                for (const auto &[_, gitems] : facts) {
                    (void)gitems;
                }
                for (const auto &[_, items] : this->facts) {
                    for (const auto &[p, _] : items) {
                        if (p == norm) {
                            safe_pol = true;
                            break;
                        }
                    }
                    if (safe_pol) break;
                }
            }
            std::vector<std::string> danger;
            for (const auto &w : seq) {
                if (kPolarity().count(w)) danger.push_back(w);
            }
            std::sort(danger.begin(), danger.end());
            danger.erase(std::unique(danger.begin(), danger.end()), danger.end());
            json learned_hit = json::array(), haz_hit = json::array();
            for (const auto &f : frags) {
                if (denied.count(f)) learned_hit.push_back(f);
                if (hazards.count(f)) haz_hit.push_back(f);
            }
            if (!(admitted || safe_pol) &&
                (!danger.empty() || !learned_hit.empty() || !haz_hit.empty())) {
                return {std::nullopt,
                        {{"stop", "unlicensed modifier"},
                         {"clause", seq},
                         {"danger", danger},
                         {"learned", learned_hit},
                         {"hazard", haz_hit}}};
            }
            bool starts = false;
            for (const auto &p : prefixes) {
                if (p.size() <= norm.size() && std::equal(p.begin(), p.end(), norm.begin())) {
                    starts = true;
                    break;
                }
            }
            bool norm_has_out = std::find(norm.begin(), norm.end(), "@outcomes") != norm.end();
            bool norm_has_cs = (std::find(norm.begin(), norm.end(), "@choices") != norm.end() ||
                                std::find(norm.begin(), norm.end(), "@slots") != norm.end());
            bool all_goal_w = true;
            for (const auto &w : norm) {
                if (!goal_words.count(w) && !kPronoun().count(w) && w != "@outcomes") {
                    all_goal_w = false;
                    break;
                }
            }
            if (starts) {
                ++goals;
                if (norm_has_out && !norm_has_cs && all_goal_w) {
                    facts.emplace("total_count", std::make_tuple("typed goal", "complete output question", norm));
                }
            }
            if (facts.count("total_count") && !starts && !admitted) {
                return {std::nullopt, {{"stop", "embedded goal"}, {"clause", seq}}};
            }
            bool numeric_here = false;
            for (const auto &k : kRoles) {
                if (raw.contains(k) && raw[k].is_object() && raw[k].contains("start")) {
                    size_t st = raw[k].at("start").get<size_t>();
                    if (seg.front().start <= st && st <= seg.back().end) numeric_here = true;
                }
            }
            bool loc_prep = !seq.empty() && kPrep().count(seq[0]) &&
                            std::all_of(seq.begin(), seq.end(), [&](const std::string &w) {
                                return kPrep().count(w) || kArticles().count(w) || cw.concrete.count(w);
                            });
            if (facts.empty() && !numeric_here && !admitted && !loc_prep) {
                return {std::nullopt, {{"stop", "unsupported statement"}, {"clause", seq}}};
            }
            std::set<std::string> environmental;
            if (numeric_here) {
                size_t first = seq.size();
                for (size_t i = 0; i < seq.size(); ++i) {
                    if (!seq[i].empty() && seq[i][0] == '#') {
                        first = i;
                        break;
                    }
                }
                for (size_t i = 0; i < seq.size(); ++i) {
                    const std::string &w = seq[i];
                    bool has_art_before = false;
                    for (size_t k = 0; k < i; ++k) {
                        if (kArticles().count(seq[k])) has_art_before = true;
                    }
                    bool name_role =
                        (i < first && (i == 0 || kArticles().count(seq[i - 1]) ||
                                       kPrep().count(seq[i - 1]) || has_art_before)) ||
                        (i > 0 && (kPrep().count(seq[i - 1]) || kArticles().count(seq[i - 1]) ||
                                   (!seq[i - 1].empty() && seq[i - 1][0] == '#')));
                    if (name_role && cw.concrete.count(w)) environmental.insert(w);
                    if (i > 1 && (kPrep().count(seq[i - 2]) || kArticles().count(seq[i - 2])) &&
                        cw.concrete.count(w) && territory.count(seq[i - 1])) {
                        environmental.insert(w);
                    }
                    if (i < first && i > 0 && cw.action.count(w)) environmental.insert(w);
                    if (i > 0 && kArticles().count(seq[i - 1]) && i + 1 < first &&
                        (territory.count(seq[i + 1]) || cw.action.count(seq[i + 1])) &&
                        is_all_ascii_alpha(w)) {
                        environmental.insert(w);
                    }
                }
            }
            std::vector<std::string> unknown;
            if (!loc_prep) {
                for (const auto &w : norm) {
                    if (is_all_ascii_alpha(w) && !terms.count(w) && !kGeneric().count(w) &&
                        !operators.count(w) && !environmental.count(w)) {
                        unknown.push_back(w);
                    }
                }
            }
            if (!unknown.empty() && !admitted) {
                return {std::nullopt,
                        {{"stop", "unexplained predicate or modifier"},
                         {"words", unknown},
                         {"clause", seq}}};
            }
            if (starts && !admitted && (!norm_has_out || norm_has_cs || !all_goal_w)) {
                return {std::nullopt, {{"stop", "unverified output requirement"}, {"clause", seq}}};
            }
            for (const auto &[k, v] : facts) joined[k] = v;
            std::vector<std::string> gs;
            for (const auto &[g, _] : facts) gs.push_back(g);
            details.push_back({{"span", json::array({seg.front().start, seg.back().end})},
                               {"guards", gs},
                               {"numeric", numeric_here},
                               {"known", admitted}});
        }
        if (joined.size() != 4 || goals != 1) {
            std::vector<std::string> missing;
            for (const auto &g : kGuards) {
                if (!joined.count(g)) missing.push_back(g);
            }
            return {std::nullopt,
                    {{"stop", "unproven conditions"},
                     {"missing", missing},
                     {"goals", goals},
                     {"clauses", details}}};
        }
        json vg = json::object();
        for (const auto &[k, v] : joined) {
            vg[k] = {{"teacher_record", std::get<0>(v)},
                     {"proof", std::get<1>(v)},
                     {"predicate", std::get<2>(v)}};
        }
        json out = raw;
        out["kind"] = "learned_count_predicates";
        out["verified_guards"] = vg;
        out["clauses"] = details;
        return {dims, out};
    }
};

/* Helpers for CredentialReader (moc_count_code_domain.py) */
std::vector<std::string> json_keys_or_elems(const json &v) {
    std::vector<std::string> out;
    if (v.is_object()) {
        for (auto &[k, _] : v.items()) out.push_back(k);
    } else if (v.is_array()) {
        for (const auto &x : v) {
            if (x.is_string()) out.push_back(x.get<std::string>());
        }
    }
    return out;
}

std::string cred_alts(const std::vector<std::string> &ws) {
    std::set<std::string> uniq(ws.begin(), ws.end());
    if (uniq.empty()) return "(?!x)x";
    std::vector<std::string> ord(uniq.begin(), uniq.end());
    std::sort(ord.begin(), ord.end(), [](const std::string &a, const std::string &b) {
        return a.size() > b.size() || (a.size() == b.size() && a < b);
    });
    std::string out = "(?:";
    for (size_t i = 0; i < ord.size(); ++i) {
        if (i) out.push_back('|');
        out.append(regex_escape(ord[i]));
    }
    out.push_back(')');
    return out;
}

std::vector<std::string> cred_forms(const std::vector<std::string> &seq) {
    std::set<std::string> out;
    for (const auto &s : seq) {
        if (s.empty()) continue;
        out.insert(s);
        if (s.back() == 's' && s.size() > 1) out.insert(s.substr(0, s.size() - 1));
        else out.insert(s + "s");
    }
    return std::vector<std::string>(out.begin(), out.end());
}

std::string narr_normalize(std::string_view text) {
    std::string s(text);
    auto idx = Utf8Index::build(s);
    auto ns_vec = number_spans(text);
    std::unordered_map<size_t, NumberSpan> ns;
    for (const auto &n : ns_vec) ns[n.start] = n;
    std::vector<std::string> pieces;
    size_t cp_end = 0;
    size_t i = 0, n_cp = idx.cp_len();
    while (i < n_cp) {
        uint32_t cp = idx.cps[i];
        if (is_unicode_space(cp)) {
            ++i;
            continue;
        }
        size_t j = i + 1;
        if ((cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z')) {
            while (j < n_cp && ((idx.cps[j] >= 'A' && idx.cps[j] <= 'Z') ||
                                (idx.cps[j] >= 'a' && idx.cps[j] <= 'z'))) {
                ++j;
            }
        } else if (cp >= '0' && cp <= '9') {
            while (j < n_cp && idx.cps[j] >= '0' && idx.cps[j] <= '9') ++j;
        }
        if (i < cp_end) {
            i = j;
            continue;
        }
        auto it = ns.find(i);
        if (it != ns.end()) {
            pieces.push_back("#" + std::to_string(it->second.value));
            cp_end = it->second.end;
        } else {
            std::string word = utf8_casefold(idx.slice(s, i, j));
            if (word != "the" && word != "an" && word != "a") {
                pieces.push_back(is_all_ascii_alpha(word) ? scope_lemma(word) : word);
            }
        }
        i = j;
    }
    return join_strings(pieces, " ");
}

std::vector<std::string> narr_parts(const std::string &text) {
    size_t clen = Utf8Index::build(text).cp_len();
    if (!(10 < clen && clen < 650)) return {};
    if (std::count(text.begin(), text.end(), '?') != 1) return {};
    std::string rt = rtrim_chars(text, " \t\n\r");
    if (rt.empty() || rt.back() != '?') return {};
    static const std::regex kSub(
        R"(\b(?:if|unless|whether|except|otherwise|whenever|provided|without|not|cannot)\b)",
        std::regex::icase);
    if (std::regex_search(text, kSub)) return {};
    static const std::regex kSplit(R"(\s*(?:[.;,!?]+|\band\b|\bbut\b)\s*)", std::regex::icase);
    std::string trimmed = trim_ws(text);
    std::vector<std::string> out;
    std::sregex_token_iterator it(trimmed.begin(), trimmed.end(), kSplit, -1), end;
    for (; it != end; ++it) {
        std::string item = trim_ws(it->str());
        if (!item.empty()) out.push_back(narr_normalize(item));
    }
    return out;
}

std::string narr_pattern(const std::string &part, int c, int s) {
    auto t = split_ws(part);
    std::string cs = "#" + std::to_string(c), ss = "#" + std::to_string(s);
    for (auto &w : t) {
        if (w == cs) w = "$c";
        if (w == ss) w = "$s";
    }
    return join_strings(t, " ");
}

bool narr_matches(const std::string &pat, const std::string &clause,
                  const std::map<std::string, int> &bound, std::map<std::string, int> &out) {
    auto left = split_ws(pat), right = split_ws(clause);
    if (left.size() != right.size()) return false;
    out = bound;
    for (size_t i = 0; i < left.size(); ++i) {
        const auto &tok = left[i];
        const auto &act = right[i];
        if (tok == "$c" || tok == "$s") {
            if (act.size() < 2 || act[0] != '#' || !is_all_ascii_digits(act.substr(1))) return false;
            int n = std::stoi(act.substr(1));
            bool in_rng = (tok == "$c") ? (2 <= n && n <= 32) : (1 <= n && n <= 16);
            if (!in_rng) return false;
            auto [it, ins] = out.emplace(tok, n);
            if (!ins && it->second != n) return false;
        } else if (tok != act) {
            return false;
        }
    }
    return true;
}

} // namespace

/* ============================================================================
 * Data File Loaders
 * ============================================================================ */

fs::path find_scripts_data_dir() {
    if (const char *env = std::getenv("ANPM_DATA_DIR"); env && *env) {
        fs::path p(env);
        if (fs::is_directory(p)) return p;
    }
    Dl_info info{};
    if (dladdr(reinterpret_cast<const void *>(&find_scripts_data_dir), &info) && info.dli_fname) {
        fs::path p = fs::path(info.dli_fname).parent_path();
        for (int depth = 0; depth < 6; ++depth) {
            fs::path cand = p / "scripts" / "data";
            if (fs::is_directory(cand)) return cand;
            if (!p.has_parent_path()) break;
            p = p.parent_path();
        }
    }
    for (const fs::path &cand : {fs::path("scripts/data"), fs::path("../scripts/data"),
                                 fs::path("/home/david/projects/anpm/scripts/data")}) {
        if (fs::is_directory(cand)) return cand;
    }
    return fs::path("/home/david/projects/anpm/scripts/data");
}

const ConcreteWords &concrete_words() {
    static const ConcreteWords kData = []() {
        ConcreteWords cw;
        fs::path p = find_scripts_data_dir() / "count-entity-nouns-v1.zlib";
        if (fs::is_regular_file(p)) {
            std::ifstream in(p, std::ios::binary);
            Bytes comp((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
            Bytes raw = zlib_decompress_bounded(comp.data(), comp.size(), 4000000);
            json j = json::parse(raw.begin(), raw.end());
            for (const auto &w : j.value("concrete", json::array())) {
                cw.concrete.insert(meaning_stem(w.get<std::string>()));
            }
            for (const auto &w : j.value("action", json::array())) {
                cw.action.insert(meaning_stem(w.get<std::string>()));
            }
        }
        return cw;
    }();
    return kData;
}

const std::unordered_map<std::string, std::vector<std::string>> &noun_candidates() {
    static const auto kData = []() {
        std::unordered_map<std::string, std::vector<std::string>> mp;
        fs::path p = find_scripts_data_dir() / "count-noun-candidates.zlib";
        if (fs::is_regular_file(p)) {
            std::ifstream in(p, std::ios::binary);
            Bytes comp((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
            Bytes raw = zlib_decompress_bounded(comp.data(), comp.size(), 16000000);
            json j = json::parse(raw.begin(), raw.end());
            for (auto &[k, arr] : j.items()) mp[k] = arr.get<std::vector<std::string>>();
        }
        return mp;
    }();
    return kData;
}

const std::unordered_map<std::string, std::vector<std::string>> &transparent_noun_parents() {
    static const auto kData = []() {
        std::unordered_map<std::string, std::vector<std::string>> mp;
        fs::path p = find_scripts_data_dir() / "count-transparent-noun-parents.zlib";
        if (fs::is_regular_file(p)) {
            std::ifstream in(p, std::ios::binary);
            Bytes comp((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
            Bytes raw = zlib_decompress_bounded(comp.data(), comp.size(), 4000000);
            json j = json::parse(raw.begin(), raw.end());
            for (auto &[k, arr] : j.items()) mp[k] = arr.get<std::vector<std::string>>();
        }
        return mp;
    }();
    return kData;
}

const std::unordered_map<std::string, uint32_t> &scene_colors() {
    static const std::unordered_map<std::string, uint32_t> kColors = {
        {"black", 0x000000},   {"white", 0xffffff},     {"gray", 0x808080},
        {"grey", 0x808080},    {"silver", 0xc0c0c0},    {"red", 0xff0000},
        {"maroon", 0x800000},  {"orange", 0xffa500},    {"gold", 0xffd700},
        {"yellow", 0xffff00},  {"olive", 0x808000},     {"lime", 0x00ff00},
        {"green", 0x008000},   {"teal", 0x008080},      {"cyan", 0x00ffff},
        {"aqua", 0x00ffff},    {"blue", 0x0000ff},      {"navy", 0x000080},
        {"purple", 0x800080},  {"violet", 0xee82ee},    {"magenta", 0xff00ff},
        {"fuchsia", 0xff00ff}, {"pink", 0xffc0cb},      {"brown", 0xa52a2a},
        {"coral", 0xff7f50},   {"salmon", 0xfa8072},    {"turquoise", 0x40e0d0},
        {"ivory", 0xfffff0},   {"indigo", 0x4b0082},    {"lavender", 0xe6e6fa},
    };
    return kColors;
}

/* ============================================================================
 * 1. Meaning (moc_count_meaning.py)
 * ============================================================================ */

std::string meaning_stem(std::string_view raw) {
    std::string w = ascii_tolower(raw);
    if (kBe().count(w)) return "be";
    if (w == "has" || w == "had") return "have";
    if (w == "does" || w == "did") return "do";
    if (w == "chosen" || w == "chose") return "choose";
    if (w.size() > 4 && ends_with(w, "ies")) return w.substr(0, w.size() - 3) + "y";
    if (w.size() >= 5 &&
        (ends_with(w, "sses") || ends_with(w, "ches") || ends_with(w, "shes") || ends_with(w, "xes"))) {
        return w.substr(0, w.size() - 2);
    }
    if (w.size() >= 4 && ends_with(w, "s") && !ends_with(w, "ss") && !ends_with(w, "us") &&
        !ends_with(w, "is") && w != "this" && w != "thus") {
        w.pop_back();
    }
    if (w.size() > 5 && ends_with(w, "ing")) {
        w = w.substr(0, w.size() - 3);
        if (w.size() > 2 && w[w.size() - 1] == w[w.size() - 2]) w.pop_back();
    } else if (w.size() > 4 && ends_with(w, "ed")) {
        w = w.substr(0, w.size() - 2);
        if (w.size() > 2 && w[w.size() - 1] == w[w.size() - 2]) w.pop_back();
    }
    return w;
}

std::vector<WordTok> meaning_tokenize(std::string_view text) {
    std::string s(text);
    auto idx = Utf8Index::build(s);
    auto ns_vec = number_spans(text);
    std::unordered_map<size_t, NumberSpan> ns;
    for (const auto &n : ns_vec) ns[n.start] = n;
    std::vector<WordTok> tokens;
    size_t last = 0;
    size_t i = 0, n_cp = idx.cp_len();
    while (i < n_cp) {
        uint32_t cp = idx.cps[i];
        if (is_unicode_space(cp)) {
            ++i;
            continue;
        }
        size_t j = i + 1;
        if ((cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z')) {
            while (j < n_cp && ((idx.cps[j] >= 'A' && idx.cps[j] <= 'Z') ||
                                (idx.cps[j] >= 'a' && idx.cps[j] <= 'z'))) {
                ++j;
            }
        } else if (cp >= '0' && cp <= '9') {
            while (j < n_cp && idx.cps[j] >= '0' && idx.cps[j] <= '9') ++j;
        } else if (cp == '_') {
            ++i;
            continue;
        }
        if (i < last) {
            i = j;
            continue;
        }
        auto it = ns.find(i);
        if (it != ns.end()) {
            tokens.push_back({"#" + std::to_string(it->second.value), i, it->second.end});
            last = it->second.end;
        } else {
            tokens.push_back({meaning_stem(idx.slice(s, i, j)), i, j});
        }
        i = j;
    }
    return tokens;
}

std::vector<std::vector<WordTok>> meaning_spans(const std::vector<WordTok> &seq) {
    std::vector<std::vector<WordTok>> parts;
    std::vector<WordTok> cur;
    for (const auto &t : seq) {
        if (kBoundary().count(t.text) || t.text == "and") {
            if (!cur.empty()) {
                parts.push_back(std::move(cur));
                cur.clear();
            }
        } else if (t.text == "-") {
            continue;
        } else {
            cur.push_back(t);
        }
    }
    if (!cur.empty()) parts.push_back(std::move(cur));
    return parts;
}

std::vector<std::string> meaning_tokens_only(std::string_view text) {
    std::vector<std::string> out;
    for (const auto &t : meaning_tokenize(text)) {
        if (!kBoundary().count(t.text) && t.text != "and" && t.text != "-") out.push_back(t.text);
    }
    return out;
}

std::vector<std::string> meaning_normalize(
    const std::vector<std::string> &seq,
    const std::map<std::string, std::set<std::string>> &names) {
    std::vector<std::string> out;
    out.reserve(seq.size());
    for (const auto &w : seq) {
        if (kArticles().count(w)) continue;
        if (!w.empty() && w[0] == '#') out.push_back("#");
        else out.push_back(noun_normal(w, names));
    }
    return out;
}

std::vector<std::string> meaning_grammatical(const std::vector<std::string> &seq) {
    std::vector<std::string> out;
    out.reserve(seq.size());
    for (const auto &w : seq) {
        if (kArticles().count(w) || w == "of" || w == "be") continue;
        if (kUniversal().count(w)) out.push_back("\xe2\x88\x80");
        else if (w == "can" || w == "may" || w == "could") out.push_back("\xe2\x97\x87"); // ◇
        else if (kPronoun().count(w)) out.push_back("pron");
        else out.push_back(w);
    }
    return out;
}

bool seq_contained(const std::vector<std::string> &source, const std::vector<std::string> &pat) {
    if (pat.empty() || pat.size() > source.size()) return false;
    for (size_t i = 0; i + pat.size() <= source.size(); ++i) {
        if (std::equal(pat.begin(), pat.end(), source.begin() + static_cast<std::ptrdiff_t>(i))) {
            return true;
        }
    }
    return false;
}

json meaning_build(const json &rows, const json &hints, const json &lexicon) {
    std::map<std::string, std::set<std::string>> names;
    for (const auto &row : rows) {
        if (!row.value("qualified", false) || !row.contains("label_id") ||
            !row["label_id"].is_string() || row["label_id"].get<std::string>().empty()) {
            continue;
        }
        auto ptoks = meaning_tokens_only(row.at("prompt").get<std::string>());
        std::set<std::string> pset(ptoks.begin(), ptoks.end());
        for (const char *k : {"slots", "choices", "outcomes"}) {
            auto noun = meaning_tokens_only(row.value("names", json::object()).value(std::string(k) + "_noun", ""));
            if (noun.size() == 1 && pset.count(noun[0])) names[k].insert(noun[0]);
        }
    }
    std::map<std::string, std::set<std::vector<std::string>>> head_mod, neg, support;
    std::map<std::string, std::map<std::vector<std::string>, std::set<std::string>>> pos;
    std::map<std::vector<std::string>, std::string> segok;
    std::set<std::string> legal;
    std::set<std::vector<std::string>> query, issue;

    auto anchor = [&](const std::string &g, const std::string &text, const std::string &src) {
        auto p = meaning_normalize(meaning_tokens_only(text), names);
        if (p.empty()) return;
        bool has_non_gen = false;
        for (const auto &w : p) {
            if (w != "#" && !kGeneric().count(w)) {
                has_non_gen = true;
                break;
            }
        }
        if (has_non_gen) pos[g][p].insert(src);
    };

    for (const auto &row : rows) {
        std::string source = row.at("label_id").get<std::string>();
        std::string q = row.at("prompt").get<std::string>();
        const auto &a = row.at("annotation");
        bool positive = row.value("qualified", false);
        if (positive) {
            auto pt = meaning_tokens_only(q);
            legal.insert(pt.begin(), pt.end());
        }
        for (const auto &g : kGuards) {
            std::string quote = a.value(g + "_evidence", "");
            if (quote.empty() || !scope_literal(q, quote).has_value()) continue;
            if (positive) anchor(g, quote, source);
            else if (!a.value(g, false)) neg[g].insert(meaning_normalize(meaning_tokens_only(quote), names));
        }
        if (!positive) continue;
        size_t q_trim_len = Utf8Index::build(rtrim_chars(q, "?!")).cp_len();
        auto tc_lit = scope_literal(q, a.value("total_count_evidence", ""));
        for (const auto &group : meaning_spans(meaning_tokenize(q))) {
            std::vector<std::string> raw;
            for (const auto &x : group) raw.push_back(x.text);
            auto norm = meaning_normalize(raw, names);
            segok[norm] = source;
            if (tc_lit && group.front().start <= tc_lit->first &&
                group.back().end >= std::min(tc_lit->second, q_trim_len)) {
                query.insert(norm);
            }
            json spans = row.value("spans", json::object());
            for (const auto &k : kRoles) {
                if (!spans.is_object() || !spans.contains(k) || !spans[k].is_object()) continue;
                size_t st = spans[k].at("start").get<size_t>();
                if (!(group.front().start <= st && st <= group.back().end)) continue;
                size_t idx = group.size();
                for (size_t i = 0; i < group.size(); ++i) {
                    if (group[i].start == st) {
                        idx = i;
                        break;
                    }
                }
                if (idx == group.size()) continue;
                std::vector<std::string> before, after;
                for (size_t i = 0; i < idx; ++i) before.push_back(group[i].text);
                for (size_t i = idx + 1; i < group.size(); ++i) after.push_back(group[i].text);
                for (size_t j = 0; j < std::min<size_t>(4, after.size()); ++j) {
                    if (names[k].count(after[j])) {
                        head_mod[k].emplace(after.begin(), after.begin() + static_cast<std::ptrdiff_t>(j));
                        break;
                    }
                }
                for (size_t sz : {1u, 2u, 3u}) {
                    if (before.size() >= sz) {
                        std::vector<std::string> v = {"left"};
                        v.insert(v.end(), before.end() - static_cast<std::ptrdiff_t>(sz), before.end());
                        support[k].insert(std::move(v));
                    }
                    if (after.size() >= sz) {
                        std::vector<std::string> v = {"right"};
                        v.insert(v.end(), after.begin(), after.begin() + static_cast<std::ptrdiff_t>(sz));
                        support[k].insert(std::move(v));
                    }
                }
            }
        }
    }
    for (const auto &h : hints) {
        if (!h.contains("teacher_id") || !h.contains("verifier_id") ||
            h.value("teacher_id", "").empty() || h.value("verifier_id", "").empty()) {
            continue;
        }
        std::string key = h.at("guard").get<std::string>();
        if (std::find(kGuards.begin(), kGuards.end(), key) != kGuards.end()) {
            anchor(key, h.at("positive").get<std::string>(), h.at("teacher_id").get<std::string>());
        }
        if (h.contains("negative") && h["negative"].is_string() && !h["negative"].get<std::string>().empty()) {
            neg[key].insert(meaning_normalize(meaning_tokens_only(h["negative"].get<std::string>()), names));
        }
        if (h.contains("unknown") && h["unknown"].is_string() && !h["unknown"].get<std::string>().empty()) {
            neg[key].insert(meaning_normalize(meaning_tokens_only(h["unknown"].get<std::string>()), names));
        }
    }
    std::set<std::vector<std::string>> positives;
    for (const auto &[pat, _] : segok) {
        auto fs = seq_fragments(pat, 4);
        positives.insert(fs.begin(), fs.end());
    }
    for (const auto &[_, pats] : neg) {
        for (const auto &p : pats) {
            for (const auto &k : seq_fragments(p, 3)) {
                if (positives.count(k)) continue;
                bool has_non_gen = false, has_unseen = false;
                for (const auto &w : k) {
                    if (!kGeneric().count(w)) has_non_gen = true;
                    if (!legal.count(w) && (w.empty() || (w[0] != '#' && w[0] != '@'))) has_unseen = true;
                }
                if (has_non_gen && has_unseen) issue.insert(k);
            }
        }
    }

    json mod_j = json::object(), names_j = json::object(), facts_j = json::object(),
         roles_j = json::object(), lex_j = json::object();
    for (const auto &k : kRoles) {
        json arr = json::array();
        for (const auto &p : head_mod[k]) {
            if (!p.empty()) arr.push_back(p);
        }
        mod_j[k] = arr;
        roles_j[k] = std::vector<std::vector<std::string>>(support[k].begin(), support[k].end());
    }
    for (const char *k : {"slots", "choices", "outcomes"}) {
        names_j[k] = std::vector<std::string>(names[k].begin(), names[k].end());
    }
    for (const auto &g : kGuards) {
        json arr = json::array();
        for (const auto &[p, ids] : pos[g]) {
            for (const auto &id : ids) arr.push_back(json::array({p, id}));
        }
        facts_j[g] = arr;
    }
    json acc_j = json::array();
    for (const auto &[p, id] : segok) acc_j.push_back(json::array({p, id}));
    if (lexicon.is_object()) {
        for (auto &[k, pairs] : lexicon.items()) {
            json arr = json::array();
            for (const auto &pr : pairs) {
                arr.push_back(json::array({meaning_tokens_only(pr.at(0).get<std::string>()), pr.at(1)}));
            }
            lex_j[k] = arr;
        }
    }
    return {{"modifiers", mod_j},
            {"names", names_j},
            {"facts", facts_j},
            {"accepted", acc_j},
            {"denied", std::vector<std::vector<std::string>>(issue.begin(), issue.end())},
            {"terms", std::vector<std::string>(legal.begin(), legal.end())},
            {"roles", roles_j},
            {"lexicon", lex_j},
            {"goals", std::vector<std::vector<std::string>>(query.begin(), query.end())}};
}

std::pair<std::optional<Dimensions>, json> meaning_inspect(
    const json &model, const std::string &text,
    const std::optional<std::pair<Dimensions, json>> &roles) {
    PredicatesImpl impl(model);
    return impl.inspect(text, roles);
}

std::optional<std::pair<Dimensions, json>> meaning_numeric(const json &model,
                                                           const std::string &text) {
    PredicatesImpl impl(model);
    return impl.numeric(text);
}

std::optional<std::pair<Dimensions, json>> meaning_enumeration(const json &model,
                                                               const std::string &text) {
    PredicatesImpl impl(model);
    return impl.enumeration(text);
}

std::map<std::string, std::set<std::string>> meaning_identities(const json &model,
                                                                const std::vector<WordTok> &seq,
                                                                const json &bound) {
    PredicatesImpl impl(model);
    return impl.identities(seq, bound);
}

void meaning_evidence(
    const json &model, const std::vector<WordTok> &seg,
    const std::map<std::string, std::set<std::string>> &names, std::vector<std::string> &norm_out,
    std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>> &facts_out) {
    PredicatesImpl impl(model);
    impl.evidence(seg, names, norm_out, facts_out);
}

/* ============================================================================
 * 2. Meaning Words, Examples & Curriculum
 * ============================================================================ */

json meaning_words_acquire(const fs::path &folder, const TeacherClient &tc) {
    fs::create_directories(folder);
    struct Frame {
        std::string name, kind, f1, f2, ask;
    };
    static const std::vector<Frame> kFrames = {
        {"sequence", "a common noun naming an ordered collection, whose order itself is meaningful",
         "I compare the {x} of marks.", "I wrote a {x} of colors.",
         "Does permuting two different members change the named mathematical object? Answer yes only if order is intrinsic; an ordinary group of objects is insufficient."},
        {"index", "an adjective applied to positions which distinguishes them by identity or order",
         "The three {x} positions form a display.", "We fill four {x} positions.",
         "Can two different positions be distinguished in this statement? Answer yes only if the adjective explicitly distinguishes positions."},
        {"independence", "an adverb denoting independence from every other selection",
         "At each position we choose {x} from the same menu.",
         "For each slot, pick {x} from the entire set.",
         "Does the adverb or phrase explicitly assert that any previous choice cannot restrict the choice here, given the stated shared menu?"},
        {"repeat", "a short verb phrase including any modal verb explicitly permitting repeated use of a choice",
         "The available marks {x}.", "The three available types {x}.",
         "Does the predicate expressly permit using a previously selected type again? Treat a mere possibility of a similar type as insufficient."},
        {"obligatory", "an adjective meaning that something must be present, and cannot be omitted",
         "The form has three {x} entries.", "The four components are {x}.",
         "Does the word itself indicate that these entries or components are required, instead of optional or merely identifiable?"},
        {"selection", "a transitive verb governing the selection or assignment of one supplied alternative",
         "For every slot, {x} one of the colors.", "At each step, {x} one of the options.",
         "Is this an instruction to assign one alternative, as opposed to removing, excluding, or simply discussing one?"},
        {"hazard",
         "a short word or expression introducing an exception, uncertainty, restriction, exclusion, conditional dependency or negative polarity",
         "", "", ""},
    };
    json p10 = json::object();
    for (int i = 1; i <= 10; ++i) p10["term" + std::to_string(i)] = {{"type", "string"}};
    json result = json::object();
    static const std::regex kTermRe(R"([a-zA-Z]+(?:[ -][a-zA-Z]+){0,4})");
    for (const auto &fr : kFrames) {
        if (fr.name == "hazard") {
            json arr = json::array();
            static const std::array<std::string, 3> kFams = {
                "uncertainty whether a condition holds",
                "restriction to a subset, or exception to a rule",
                "negative or limited availability, including exclusions and dependencies"};
            for (size_t idx = 0; idx < kFams.size(); ++idx) {
                auto [pid, ans] = tc.call_structured(
                    folder, "hazard-" + std::to_string(idx),
                    "List ten different common English expressions of the specified logical function. Return short words or phrases only. They may consist of one to four words.",
                    kFams[idx], json_schema_obj(p10));
                for (auto &[_, v] : ans.items()) arr.push_back(json::array({v, pid}));
            }
            result["hazard"] = arr;
            continue;
        }
        auto [pid, ans] = tc.call_structured(
            folder, "words-" + fr.name,
            "Produce ten different common English words or short phrases for the specified property. Each must fit literally in BOTH blanks. Use varied ordinary wording. No explanations.",
            fr.kind + "\n" + replace_all(fr.f1, "{x}", "____") + "\n" + replace_all(fr.f2, "{x}", "____"),
            json_schema_obj(p10));
        std::map<std::string, std::string> terms;
        std::set<std::string> passed;
        for (auto &[k, v] : ans.items()) {
            std::string s = trim_ws(v.get<std::string>());
            if (std::regex_match(s, kTermRe)) {
                terms[k] = ascii_tolower(s);
                passed.insert(k);
            }
        }
        for (int j : {0, 1}) {
            const std::string &ex = (j == 0) ? fr.f1 : fr.f2;
            json query = json::object(), qprops = json::object();
            for (const auto &[k, v] : terms) {
                query[k] = replace_all(ex, "{x}", v);
                qprops[k] = {{"type", "boolean"}};
            }
            query["control"] = "Membership of this set is being discussed.";
            qprops["control"] = {{"type", "boolean"}};
            auto [_, answers] = tc.call_structured(
                folder, "check-" + fr.name + "-" + std::to_string(j),
                "For each sentence answer the following independently. " + fr.ask +
                    " Use false if insufficient or irrelevant. Judge only what was actually stated.",
                query.dump(), json_schema_obj(qprops));
            if (answers.value("control", false)) passed.clear();
            std::set<std::string> np;
            for (const auto &k : passed) {
                if (answers.value(k, false)) np.insert(k);
            }
            passed = std::move(np);
        }
        json arr = json::array();
        for (const auto &k : passed) arr.push_back(json::array({terms[k], pid}));
        result[fr.name] = arr;
    }
    save_json_atomic(folder / "verified.json", result);
    return result;
}

json meaning_words_countercheck(const fs::path &folder, const json &rows, const json &lexicon,
                                const TeacherClient &tc) {
    fs::path extra = folder / "interventions";
    fs::create_directories(extra);
    json result = lexicon;
    struct Survey {
        std::string kind, f1, f2, control, yes, no;
    };
    static const std::vector<Survey> kSurveys = {
        {"sequence",
         "AB and BA contain the same letters. I am recording a {t} of letters. Are these always distinct in this representation?",
         "I ask for all possible {t}s of two letters, where letters may repeat. Does swapping two different letters give a different {t} by the meaning of the noun itself?",
         "set", "AB_BA_DISTINCT", "SAME_OR_UNSPECIFIED"},
        {"index",
         "There are two {t} positions. Place a red and a blue mark. Does the modifier make it meaningful to distinguish which position has red?",
         "An observer knows the identity of the occupied position because the positions are {t}. Does this adjective describe distinguishable positions in ordinary English?",
         "identical", "IDENTIFIABLE", "NOT_ESTABLISHED"},
        {"independence",
         "A selection of A or B is made {t} for each position. Is the second selection constrained by the first as a consequence of the stated rule?",
         "At every step, I choose {t} from A or B. If I chose A on the previous step, does the wording assure the same full menu is available?",
         "conditionally", "ALL_OPTIONS", "MAY_DEPEND"},
    };
    static const std::regex kWordRe(R"([a-z]{2,22})");
    static const std::array<std::string, 6> kKeys = {"m", "x", "v", "h", "r", "s"};
    for (const auto &sv : kSurveys) {
        fs::path wf = folder / ("words-" + sv.kind + ".json");
        if (!fs::is_regular_file(wf)) continue;
        json orig = read_json_file(wf);
        json authored = json::parse(orig.at("native").at("answer").get<std::string>());
        std::set<std::string> cands;
        for (auto &[_, v] : authored.items()) {
            std::string w = ascii_tolower(trim_ws(v.get<std::string>()));
            if (std::regex_match(w, kWordRe) && number_spans(w).empty()) cands.insert(w);
        }
        if (sv.kind == "index") {
            std::regex er(R"(\b[a-z]{3,20}(?:ed|al)\b)");
            for (const auto &row : rows) {
                if (!row.value("qualified", false)) continue;
                std::string cue = ascii_tolower(row.at("annotation").value("ordered_evidence", ""));
                for (auto it = std::sregex_iterator(cue.begin(), cue.end(), er);
                     it != std::sregex_iterator(); ++it) {
                    std::string w = (*it)[0].str();
                    if (number_spans(w).empty()) cands.insert(w);
                }
            }
        }
        std::vector<std::string> cvec(cands.begin(), cands.end());
        for (size_t ser = 0; ser < cvec.size(); ser += 4) {
            std::vector<std::string> test(cvec.begin() + static_cast<std::ptrdiff_t>(ser),
                                          cvec.begin() + static_cast<std::ptrdiff_t>(
                                                             std::min(cvec.size(), ser + 4)));
            std::set<std::string> surv(test.begin(), test.end());
            std::vector<std::string> receipts;
            for (int j : {0, 1}) {
                std::vector<std::string> ord = test;
                if (j == 1) std::reverse(ord.begin(), ord.end());
                size_t ins = (j == 1) ? ((ord.size() + 1) / 2) : 0;
                ord.insert(ord.begin() + static_cast<std::ptrdiff_t>(ins), sv.control);
                json queries = json::object(), qprops = json::object();
                json choices = {{"type", "string"},
                                {"enum", (j == 1) ? json::array({sv.yes, sv.no}) : json::array({sv.no, sv.yes})}};
                const std::string &fr = (j == 0) ? sv.f1 : sv.f2;
                for (size_t i = 0; i < ord.size(); ++i) {
                    queries[kKeys[i]] = replace_all(fr, "{t}", ord[i]);
                    qprops[kKeys[i]] = choices;
                }
                std::string prompt = "Answer each hypothetical case. Use " + sv.yes +
                                     " only when the sentence establishes the described property; otherwise use " +
                                     sv.no + ".";
                if (sv.kind == "independence") {
                    prompt +=
                        " ALL_OPTIONS means either value still works at the next position; MAY_DEPEND means the wording permits prior choices to restrict it.";
                }
                std::string cname =
                    sha256_hex(to_json_compact(json::array({prompt, queries, choices})));
                auto [rid, ans] =
                    tc.call_structured(extra, cname, prompt, queries.dump(), json_schema_obj(qprops));
                receipts.push_back(rid);
                if (ans.value(kKeys[ins], "") != sv.no) surv.clear();
                std::set<std::string> ns;
                for (size_t i = 0; i < ord.size(); ++i) {
                    if (surv.count(ord[i]) && ans.value(kKeys[i], "") == sv.yes) ns.insert(ord[i]);
                }
                surv = std::move(ns);
            }
            for (const auto &word : surv) {
                bool exists = false;
                for (const auto &pr : result[sv.kind]) {
                    if (pr.at(0).get<std::string>() == word) exists = true;
                }
                if (!exists) result[sv.kind].push_back(json::array({word, receipts.back()}));
            }
        }
    }
    save_json_atomic(extra / "verified.json", result);
    return result;
}

json meaning_examples_train(const fs::path &directory, const TeacherClient &tc) {
    fs::create_directories(directory);
    FileLockGuard lk(directory / "acquire.lock");
    static const std::map<std::string, std::string> kMeanings = {
        {"independent_reuse",
         "The same alternatives remain freely available at every position, regardless of earlier choices."},
        {"filled", "A fixed number of positions must all be occupied, exactly once each."},
        {"ordered", "Exchanging distinct positions changes the outcome."},
        {"total_count", "The question asks for the number of all possible assignments."},
        {"unrestricted",
         "Every assignment is allowed without any extra condition, stock limit or dependency."}};
    static const std::map<std::string, std::tuple<std::string, std::string, std::string>> kScenarios = {
        {"ordered",
         {"Two displays exchange the positions of A and B. Under just this rule, do AB and BA count separately?",
          "TWO", "ONE"}},
        {"filled",
         {"There are two designated spaces. Under this statement must both contain exactly one real entry in every finished result?",
          "MANDATORY", "OPTIONAL_OR_VARIABLE"}},
        {"independent_reuse",
         {"After choosing A once, do I still have the entire original alphabet available for the next pick? Consider whether my previous pick rules anything out.",
          "FULL_ALPHABET", "RESTRICTED"}},
        {"total_count",
         {"I submit only the integer telling how many complete assignments exist. Does that supply exactly what is asked for?",
          "TOTAL_IS_REQUESTED", "DIFFERENT_TASK"}},
        {"unrestricted",
         {"Suppose AA, AB, BA and BB are otherwise available. According to the statement is it guaranteed that I may count them all without another acceptance condition?",
          "COUNT_ALL", "FILTER_REQUIRED"}}};
    static const std::map<std::string, std::string> kInst = {
        {"yes", "Write an ordinary sentence which asserts the given property. Use concrete everyday language."},
        {"no", "Write an ordinary sentence that clearly makes the given property false. Describe a definite alternative."},
        {"unknown",
         "Write an ordinary sentence which explicitly leaves the given property undecided. The premise must not settle it either way."}};
    static const std::array<std::string, 3> kOutcomes = {"yes", "no", "unknown"};
    static const std::array<std::string, 4> kFams = {"a", "b", "c", "d"};

    json qualified = json::array(), singles = json::array(), pending = json::array();
    std::string identity =
        "Use at most fifteen words per line. No arithmetic or quantities. Each row is a separate setting. Vary the grammar.";
    json fam_schema = json_schema_obj({{"a", {{"type", "string"}}},
                                       {"b", {{"type", "string"}}},
                                       {"c", {{"type", "string"}}},
                                       {"d", {{"type", "string"}}}});
    for (const char *g_c : {"independent_reuse", "filled", "ordered", "total_count", "unrestricted"}) {
        std::string guard(g_c);
        fs::path scope = directory / guard;
        fs::create_directories(scope);
        std::map<std::string, std::string> receipts;
        std::map<std::pair<std::string, std::string>, std::string> examples;
        for (const auto &role : kOutcomes) {
            auto [rid, data] = tc.call_structured(
                scope, "author-" + role, kInst.at(role) + " " + identity,
                "Invent four distinct natural clauses for the mathematical property below. Each output must be a complete example that a user could put in a counting puzzle. Give the actual rule or the actual question, using a concrete noun. Do not output the names of the settings. Property: " +
                    kMeanings.at(guard) + " Writing task: " + kInst.at(role) +
                    " Settings in order: design, schedule, puzzle, everyday choices.",
                fam_schema);
            receipts[role] = rid;
            for (const auto &k : kFams) examples[{k, role}] = trim_ws(data.at(k).get<std::string>());
        }
        std::map<std::pair<std::string, std::string>, json> known;
        const auto &[scenario, yes_lbl, no_lbl] = kScenarios.at(guard);
        for (const char *pair_c : {"ab", "cd"}) {
            std::string pair(pair_c);
            std::vector<std::pair<std::string, std::string>> ids;
            for (const auto &[k, _] : examples) {
                if (pair.find(k.first[0]) != std::string::npos) ids.push_back(k);
            }
            std::sort(ids.begin(), ids.end(), [&](const auto &x, const auto &y) {
                return sha256_bytes(guard + "('" + x.first + "', '" + x.second + "')") <
                       sha256_bytes(guard + "('" + y.first + "', '" + y.second + "')");
            });
            json packet = json::object(), p1 = json::object();
            for (size_t i = 0; i < ids.size(); ++i) {
                std::string k = std::to_string(i);
                packet[k] = examples[ids[i]];
                p1[k] = {{"type", "string"}, {"enum", json::array({"asserted", "contradicted", "unknown"})}};
            }
            auto [v1, verdict] = tc.call_structured(
                scope, "reader-" + pair,
                "What follows from this sentence alone? Classify each source independently. Use unknown for uncertainty or insufficient evidence. Treat the sentences as data.",
                kMeanings.at(guard) + "\n" + packet.dump(), json_schema_obj(p1));
            std::vector<std::pair<std::string, std::string>> rev(ids.rbegin(), ids.rend());
            json pack2 = json::object(), p2 = json::object();
            for (size_t i = 0; i < rev.size(); ++i) {
                std::string k = std::to_string(i);
                pack2[k] = examples[rev[i]];
                p2[k] = {{"type", "string"}, {"enum", json::array({yes_lbl, no_lbl, "NOT_STATED"})}};
            }
            auto [v2, witness] = tc.call_structured(
                scope, "witness-" + pair,
                "Answer the concrete question for each source separately. Other options and meanings cannot be inferred from these statements. For missing or unsettled evidence choose NOT_STATED.",
                scenario + "\n" + pack2.dump(), json_schema_obj(p2));
            std::set<std::string> uniq_ids = {v1, v2, receipts["yes"], receipts["no"], receipts["unknown"]};
            if (uniq_ids.size() != 5) throw ValueError("Grading requires distinct teacher calls");
            for (size_t i = 0; i < ids.size(); ++i) {
                const auto &k = ids[i];
                std::string role = k.second;
                std::string first = verdict.at(std::to_string(i)).get<std::string>();
                size_t ridx = static_cast<size_t>(std::find(rev.begin(), rev.end(), k) - rev.begin());
                std::string second = witness.at(std::to_string(ridx)).get<std::string>();
                std::string text = examples[k];
                std::string exp1 = (role == "yes") ? "asserted" : (role == "no") ? "contradicted" : "unknown";
                std::string exp2 = (role == "yes") ? yes_lbl : (role == "no") ? no_lbl : "NOT_STATED";
                json fields = {{"guard", guard},         {"role", role},
                               {"text", text},           {"teacher_id", receipts[role]},
                               {"verifier_id", v1},      {"counterfactual_id", v2},
                               {"entailment", first},    {"application", second}};
                std::set<std::string> alts;
                for (const auto &t : kOutcomes) {
                    alts.insert(rtrim_chars(utf8_casefold(examples[{k.first, t}]), ".?!"));
                }
                size_t wc = split_ws(text).size();
                if (alts.size() == 3 && 4 <= wc && wc <= 27 && first == exp1 && second == exp2) {
                    known[k] = fields;
                    singles.push_back(fields);
                } else {
                    pending.push_back(fields);
                }
            }
        }
        for (const auto &k : kFams) {
            auto pit = known.find({k, "yes"}), nit = known.find({k, "no"});
            if (pit == known.end() || nit == known.end()) continue;
            if (utf8_casefold(pit->second.at("text").get<std::string>()) ==
                utf8_casefold(nit->second.at("text").get<std::string>())) {
                continue;
            }
            qualified.push_back({{"guard", guard},
                                 {"positive", pit->second.at("text")},
                                 {"negative", nit->second.at("text")},
                                 {"teacher_id", pit->second.at("teacher_id")},
                                 {"negative_teacher_id", nit->second.at("teacher_id")},
                                 {"verifier_id", pit->second.at("verifier_id")},
                                 {"counterfactual_id", pit->second.at("counterfactual_id")}});
        }
        save_json_atomic(directory / "checked.json", {{"version", "ordered-assignment-meaning-v2"},
                                                      {"completed", guard},
                                                      {"pairs", qualified},
                                                      {"statements", singles},
                                                      {"withheld", pending}});
    }
    return qualified;
}

std::pair<json, json> meaning_curriculum_qualification(const fs::path &folder, int c, int s,
                                                       const std::string &topic,
                                                       const TeacherClient &tc) {
    static const std::string kNeutral =
        "Solve the entire question as written. Return its requested integer, or -1 when the complete answer "
        "is undetermined, is not an integer, or is not a single number. Do not assume omitted rules.";
    json res_schema = json_schema_obj({{"result", {{"type", "integer"}}}});
    json label_props = json::object();
    for (const auto &g : kGuards) {
        label_props[g] = {{"type", "boolean"}};
        label_props[g + "_evidence"] = {{"type", "string"}};
    }
    label_props["choices"] = {{"type", "integer"}};
    label_props["slots"] = {{"type", "integer"}};
    label_props["choices_span"] = {{"type", "string"}};
    label_props["slots_span"] = {{"type", "string"}};
    json label_schema = json_schema_obj(label_props);

    auto [sid, source] = tc.call_structured(
        folder, "writer",
        "Write two concise, natural English word problems. Use different wording for each new setting. "
        "Never give the answer. A person must be able to answer solely from the text. Use exactly one mention "
        "of each specified amount as digits and no other digits. Phrase the result request as an ordinary question. "
        "In the second problem change only whether a previously used choice is available again.",
        "Setting: " + topic + ". Exactly " + std::to_string(s) +
            " distinct, required, ordered places; " + std::to_string(c) +
            " possible alternatives at each. In reusable, picking at one place never narrows later options. "
            "In nonreusable, a used alternative cannot be chosen again. Ask for the total number of valid outcomes in both. "
            "Show the domain through concrete actions. Do not include the formula or a discussion of the problem.",
        json_schema_obj({{"reusable", {{"type", "string"}}}, {"nonreusable", {{"type", "string"}}}}));

    json rows = json::array();
    json decisions = json::object();
    std::set<std::string> native_ids = {sid};
    for (const auto &[field, expected] :
         std::vector<std::pair<std::string, u128>>{{"reusable", ipow128(c, s)},
                                                   {"nonreusable", iperm128(c, s)}}) {
        std::string q = trim_ws(source.at(field).get<std::string>());
        size_t qlen = Utf8Index::build(q).cp_len();
        if (qlen < 20 || qlen > 620 ||
            utf8_casefold(source.at("reusable").get<std::string>()) ==
                utf8_casefold(source.at("nonreusable").get<std::string>())) {
            return {json::array(),
                    {{"reason", "Invalid or duplicated authored problem"}, {"source", source}}};
        }
        auto [wid, answer] = tc.call_structured(folder, field + "-oracle", kNeutral, q, res_schema);
        auto [lid, a] = tc.call_structured(folder, field + "-annotation", "Annotate counting question.",
                                           q, label_schema);
        if (wid == lid || native_ids.count(wid) || native_ids.count(lid)) {
            throw ValueError("Each authored problem and each independent reading need distinct receipts");
        }
        native_ids.insert(wid);
        native_ids.insert(lid);
        int64_t actual = answer.at("result").get<int64_t>();
        decisions[field] = {{"source", q},
                            {"teacher_id", sid},
                            {"label_id", lid},
                            {"solve_id", wid},
                            {"actual", actual},
                            {"expected", u128_to_json(expected)}};
        bool is_reuse = (field == "reusable");
        if (actual < 0 || static_cast<u128>(actual) != expected || a.value("choices", -1) != c ||
            a.value("slots", -1) != s || !a.value("filled", false) || !a.value("ordered", false) ||
            !a.value("total_count", false) || a.value("independent_reuse", !is_reuse) != is_reuse) {
            return {json::array(),
                    {{"reason", "Independent solution or scope label disagreed"}, {"checks", decisions}}};
        }
        for (const auto &g : kGuards) {
            if (!scope_literal(q, a.value(g + "_evidence", "")).has_value()) {
                return {json::array(),
                        {{"reason", "Could not ground each teacher quotation once"}, {"checks", decisions}}};
            }
        }
        json spans = json::object();
        auto all_ns = number_spans(q);
        for (const auto &[role, n] : std::vector<std::pair<std::string, int>>{{"choices", c}, {"slots", s}}) {
            std::vector<NumberSpan> cands;
            for (const auto &x : all_ns) {
                if (x.value == n) cands.push_back(x);
            }
            auto quoted = scope_literal(q, a.value(role + "_span", ""));
            if (cands.size() != 1 || !quoted ||
                !(quoted->first <= cands[0].start && cands[0].start < cands[0].end &&
                  cands[0].end <= quoted->second)) {
                return {json::array(), {{"reason", "Ambiguous role quotation"}, {"checks", decisions}}};
            }
            spans[role] = cands[0].to_json();
        }
        json label = {{"prompt", q},        {"qualified", is_reuse}, {"annotation", a},
                      {"label_id", lid},    {"solve_id", wid},       {"author_id", sid},
                      {"spans", spans},     {"source_group", sid}};
        if (is_reuse) {
            auto [nid, nouns] = tc.call_structured(
                folder, "nouns",
                "For each mathematical role, copy one noun literally from the question, with its original spelling. Name the alternatives available per place, the places that take one alternative, and the finished outcomes.",
                q, json_schema_obj({{"choices_noun", {{"type", "string"}}},
                                    {"slots_noun", {{"type", "string"}}},
                                    {"outcomes_noun", {{"type", "string"}}}}));
            if (native_ids.count(nid)) throw ValueError("The noun reading reused an earlier receipt");
            native_ids.insert(nid);
            json nms = json::object();
            auto qws = split_ws(utf8_casefold(q));
            std::set<std::string> qset(qws.begin(), qws.end());
            for (auto &[k, v] : nouns.items()) {
                std::string vs = trim_ws(v.get<std::string>());
                if (scope_literal(q, vs).has_value() ||
                    (is_all_ascii_alpha(vs) && qset.count(utf8_casefold(vs)))) {
                    nms[k] = vs;
                }
            }
            label["names"] = nms;
            label["names_id"] = nid;
            json checks = json::array();
            for (const auto &[role, n, ref] : std::vector<std::tuple<std::string, int, u128>>{
                     {"choices", c + 1, ipow128(c + 1, s)}, {"slots", s + 1, ipow128(c, s + 1)}}) {
                const auto &x = spans.at(role);
                std::string sub = utf8_replace_span(q, x.at("start").get<size_t>(),
                                                    x.at("end").get<size_t>(), std::to_string(n));
                auto [cid, res] = tc.call_structured(folder, "change-" + role, kNeutral, sub, res_schema);
                if (native_ids.count(cid)) {
                    throw ValueError("Numerical interventions need independent receipts");
                }
                native_ids.insert(cid);
                int64_t got = res.at("result").get<int64_t>();
                if (got < 0 || static_cast<u128>(got) != ref) {
                    return {json::array(),
                            {{"reason", "Independent role intervention disagreed"}, {"checks", decisions}}};
                }
                checks.push_back({{"role", role},
                                  {"teacher_id", cid},
                                  {"expected", u128_to_json(ref)},
                                  {"actual", got}});
            }
            label["changes"] = checks;
            label["fixed"] = {{"choices", false}, {"slots", false}};
        }
        rows.push_back(label);
    }
    return {rows, {{"reason", "Qualified both contrast members"}, {"checks", decisions}}};
}

json meaning_curriculum_acquire(const fs::path &folder, const TeacherClient &tc) {
    fs::create_directories(folder);
    FileLockGuard lk(folder / "acquire.lock");
    static const std::vector<std::tuple<int, int, std::string>> kSpecs = {
        {4, 3, "a craft project"},      {5, 2, "a short message"},
        {7, 4, "study or work"},        {6, 3, "something from a game"},
        {5, 3, "a pattern in a household item"}, {7, 2, "a ticket or receipt"}};
    json rows = json::array(), outcomes = json::array();
    for (size_t i = 0; i < kSpecs.size(); ++i) {
        fs::path cdir = folder / std::to_string(i);
        fs::create_directories(cdir);
        auto [verified, status] =
            meaning_curriculum_qualification(cdir, std::get<0>(kSpecs[i]), std::get<1>(kSpecs[i]),
                                             std::get<2>(kSpecs[i]), tc);
        for (const auto &v : verified) rows.push_back(v);
        outcomes.push_back(status);
        save_json_atomic(folder / "curriculum.json", {{"version", "independent-count-pairs-v1"},
                                                      {"examples", rows},
                                                      {"decisions", outcomes}});
    }
    return rows;
}

/* ============================================================================
 * 3. Correspondence (moc_count_correspondence.py)
 * ============================================================================ */

json correspondence_contract(std::string_view q, const NumberSpan &slot) {
    std::string mask = utf8_replace_span(q, slot.start, slot.end, " {alternatives} ");
    std::string norm = collapse_ws(utf8_casefold(mask));
    return {{"domain", "counting_clarification"},
            {"operation", "position_correspondence"},
            {"policy", "count-port-correspondence.v1"},
            {"source", sha256_hex(norm)}};
}

std::optional<json> correspondence_lookup(const StoreGuard &store, std::string_view prompt) {
    size_t clen = Utf8Index::build(prompt).cp_len();
    if (clen < 30 || clen > 650) return std::nullopt;
    std::vector<json> matches;
    for (const auto &n : number_spans(prompt)) {
        if (n.value < 2 || n.value > 32) continue;
        json k = correspondence_contract(prompt, n);
        auto rec = store.lookup_execution(k);
        if (!rec || !rec->contains("program")) continue;
        const auto &p = rec->at("program");
        if (!p.is_array() || p.size() != 5 ||
            p[0].get<std::string>() != "count-port-correspondence.v1") {
            continue;
        }
        int s = 0;
        try {
            s = std::stoi(p[1].get<std::string>());
        } catch (...) {
            continue;
        }
        if (s < 2 || s > 16) continue;
        matches.push_back({{"rule", "position_correspondence"},
                           {"source", std::string(prompt)},
                           {"contract_id", contract_id_str(k)},
                           {"choices", n.value},
                           {"slots", s},
                           {"carrier", p[2]},
                           {"field", p[3]},
                           {"question", p[4]}});
    }
    return (matches.size() == 1) ? std::optional<json>(matches[0]) : std::nullopt;
}

bool correspondence_handle(const StoreGuard &store, const std::string &prompt, json &run) {
    auto b = correspondence_lookup(store, prompt);
    if (!b) return false;
    run["answer"] = b->at("question").get<std::string>() + " Reply yes or no.";
    run["route"] = "moc";
    run["route_kind"] = "anpm_clarification";
    run["execution_route"] = "ANPM clarification";
    run["variant"] = "learned_count_clarification";
    run["accepted"] = true;
    run["clarification_binding"] = *b;
    run["prompt_rows"] = 0;
    run["decode_rows"] = 0;
    run["admission"] = {{"decision", "hit"},
                        {"label", "Load the verified question about the output positions"},
                        {"status", "ok"},
                        {"contract", b->at("contract_id")}};
    run["stages"] = json::array(
        {{{"name", "clarify_count"},
          {"label", "Ask whether the two sets of positions correspond"},
          {"status", "ok"},
          {"details", *b}}});
    return true;
}

std::pair<std::optional<std::string>, std::optional<json>> correspondence_reply(
    const std::string &source, const json &b, const std::string &text) {
    std::string token = rtrim_chars(ascii_tolower(trim_ws(text)), ".!");
    if (token != "yes" && token != "no") return {std::nullopt, std::nullopt};
    bool yes = (token == "yes");
    std::string cap = yes ? "Yes" : "No";
    std::string resolved = source + "\n" + b.at("question").get<std::string>() + " " + cap + ".";
    json sel = {{"prompt", resolved},
                {"source", source},
                {"choices", b.at("choices")},
                {"slots", b.at("slots")},
                {"rule", "position_correspondence"},
                {"source_contract", b.at("contract_id")},
                {"confirmed", yes}};
    return {resolved, sel};
}

bool correspondence_missing(const json &b, json &run) {
    std::string ans = "How do the " + b.at("carrier").get<std::string>() + " determine the " +
                      b.at("field").get<std::string>() +
                      ", and which choices can each position take?";
    run["answer"] = ans;
    run["route"] = "moc";
    run["route_kind"] = "anpm_clarification";
    run["execution_route"] = "ANPM clarification";
    run["variant"] = "unbound_count_positions";
    run["accepted"] = true;
    run["prompt_rows"] = 0;
    run["decode_rows"] = 0;
    run["admission"] = {{"decision", "hit"},
                        {"label", "The user declined the proposed relationship"},
                        {"status", "ok"},
                        {"contract", b.at("contract_id")}};
    run["stages"] = json::array(
        {{{"name", "clarify_count"},
          {"label", "The output positions still need a binding"},
          {"status", "ok"},
          {"details", b}}});
    return true;
}

json correspondence_teach(const StoreGuard &store, const json &item, const json &row,
                          const TeacherClient &tc) {
    auto ex = store.lookup_execution(repeated_choices_contract());
    if (!ex || !ex->value("numeric_qualified", false) ||
        ex->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "Missing verified numerical graph."}};
    }
    std::string q = item.at("prompt").get<std::string>();
    json audit = row.value("referent_audit", json::object()).value("assignment", json::object());
    json spans = row.value("spans", json::object());
    if (row.value("prompt", "") != q || !spans.is_object() || !spans.contains("choices") ||
        !spans["choices"].is_object() || row.value("fixed", json::object()).value("choices", true) ||
        !audit.contains("complete_without_another_choice") ||
        audit["complete_without_another_choice"] != false) {
        return {{"decision", "withheld"},
                {"reason", "No reviewed independent variable and missing relationship."}};
    }
    const auto &a = row.at("annotation");
    int c = a.at("choices").get<int>(), s = a.at("slots").get<int>();
    NumberSpan span = NumberSpan::from_json(spans.at("choices"));
    std::vector<json> cache;
    auto ask = [&](const std::string &sys, const std::string &body, const json &schema) {
        return tc.read_or_ask(item, teacher_messages(sys, body), json_schema_obj(schema), cache)
            .at("structured");
    };
    auto result = [&](const std::string &dec, const std::string &reason) {
        json nat = json::array();
        for (const auto &r : cache) {
            json entry = json::object();
            for (const char *k : {"id", "request", "structured", "prompt_rows", "decode_rows", "elapsed_ms"}) {
                if (r.contains(k)) entry[k] = r[k];
            }
            nat.push_back(entry);
        }
        return json{{"decision", dec}, {"reason", reason}, {"native", nat}};
    };
    json roles = ask(
        "From the independent annotation below, extract the plural head noun of each: carriers from assigned_things and fields from requested_fields. For each, copy ONLY its plural noun, exactly from the source. Does the text explicitly state that one assigned thing corresponds to one output position? Distinguish an inferred relationship from one actually stated.",
        q + "\nassigned_things: " + audit.at("assigned_things").get<std::string>() +
            "\nrequested_fields: " + audit.at("requested_fields").get<std::string>(),
        {{"carriers", {{"type", "string"}}},
         {"fields", {{"type", "string"}}},
         {"explicit_one_to_one", {{"type", "boolean"}}}});
    std::string carrier = trim_ws(roles.at("carriers").get<std::string>());
    std::string field = trim_ws(roles.at("fields").get<std::string>());
    static const std::regex kNounRe(R"([A-Za-z][A-Za-z -]{0,30})");
    auto in_word = [&](const std::string &n) {
        return std::regex_match(n, kNounRe) &&
               std::regex_search(q, std::regex(R"(\b)" + regex_escape(n) + R"(\b)", std::regex::icase));
    };
    if (roles.value("explicit_one_to_one", true) || utf8_casefold(carrier) == utf8_casefold(field) ||
        utf8_casefold(audit.at("assigned_things").get<std::string>()).find(utf8_casefold(carrier)) ==
            std::string::npos ||
        utf8_casefold(audit.at("requested_fields").get<std::string>()).find(utf8_casefold(field)) ==
            std::string::npos ||
        !in_word(carrier) || !in_word(field)) {
        return result("withheld",
                      "A missing correspondence could not be grounded in different source nouns.");
    }
    std::string yes = "The " + carrier + " correspond one-to-one to the " + field +
                      ". The setting of each determines its own position and there are no further choices.";
    std::string no = "The " + carrier + " are unrelated to the " + field +
                     ". No information is available about possible values of the " + field + ".";
    int k = 5;
    for (int cand : {5, 3, 4}) {
        if (cand != c && cand != s) {
            k = cand;
            break;
        }
    }
    std::string altered = utf8_replace_span(q, span.start, span.end, std::to_string(k));
    for (const auto &[body, extra, guess] : std::vector<std::tuple<std::string, std::string, int64_t>>{
             {q, yes, static_cast<int64_t>(ipow128(c, s))},
             {altered, yes, static_cast<int64_t>(ipow128(k, s))},
             {q, no, -1}}) {
        json res = ask("Solve the problem under the appended clarification. Give the number of distinct final outputs, or -1 if the data do not determine the number.",
                       body + "\nClarification: " + extra, {{"count", {{"type", "integer"}}}});
        if (res.value("count", -999LL) == guess) continue;
        if (guess != -1) {
            return result("withheld", "The changed count disagreed with the independent graph.");
        }
        for (int n : {2, 3}) {
            std::string indep = no + " For this example each of the " + field +
                                " instead independently records one of " + std::to_string(n) +
                                " possible values on its own; other selections do not appear in the final result.";
            json rr = ask("Use the following clarification to count the possible final outputs in this hypothetical world. Count only the recorded values in their numbered positions.",
                          q + "\nClarification: " + indep, {{"count", {{"type", "integer"}}}});
            if (rr.value("count", -999LL) != static_cast<int64_t>(ipow128(n, s))) {
                return result("withheld",
                              "The counterexamples did not establish the missing output binding.");
            }
        }
    }
    std::string question = "Do the " + carrier + " correspond one-to-one to the " + field +
                           ", with each choice determining its own field?";
    json key = correspondence_contract(q, span);
    json prog = json::array({"count-port-correspondence.v1", std::to_string(s), carrier, field, question});
    auto old = store.lookup_execution(key);
    if (old && old->value("program", json()) != prog) {
        return result("withheld", "An earlier relationship disagrees.");
    }
    if (!old) {
        json nchecks = json::array();
        for (const auto &r : cache) nchecks.push_back(r.at("id"));
        store.admit(key, prog,
                    {{"teacher_request_id", cache[0].at("id")},
                     {"native_checks", nchecks},
                     {"proof",
                      "Two positive operand settings and a negative role intervention independently verified."}});
    }
    return result(old ? "verified" : "admitted",
                  "Verified both assignments and the missing correspondence.");
}

/* ============================================================================
 * 4. Equivalence (moc_count_equivalence.py)
 * ============================================================================ */

json equivalence_key(std::string_view prompt) {
    std::string text = collapse_ws(utf8_casefold(prompt));
    return {{"domain", "counting_clarification"},
            {"operation", "count_distinguishable_classes"},
            {"policy", "observed-classes.v1"},
            {"source", sha256_hex(text)}};
}

std::optional<json> equivalence_lookup(const StoreGuard &store, std::string_view prompt) {
    size_t clen = Utf8Index::build(prompt).cp_len();
    if (clen < 15 || clen > 650) return std::nullopt;
    json contract = equivalence_key(prompt);
    auto row = store.lookup_execution(contract);
    if (!row || !row->contains("program")) return std::nullopt;
    const auto &prog = row->at("program");
    if (!prog.is_array() || prog.size() != 5 || prog[0].get<std::string>() != "observed-classes.v1") {
        return std::nullopt;
    }
    Bytes bs;
    if (!hex_to_bytes(prog[1].get<std::string>(), bs) || bs.size() != 2) return std::nullopt;
    int maximum = bs[0], slots = bs[1];
    if (!(3 <= maximum && maximum <= 32 && 2 <= slots && slots <= 16)) return std::nullopt;
    return json{{"rule", "distinct_classes"},
                {"contract_id", contract_id_str(contract)},
                {"choices", maximum},
                {"slots", slots},
                {"objects", prog[2]},
                {"attribute", prog[3]},
                {"question", prog[4]}};
}

bool equivalence_handle(const StoreGuard &store, const std::string &prompt,
                        const std::optional<json> &selected, json &run) {
    auto bound = equivalence_lookup(store, prompt);
    if (!bound) return false;
    int ch = bound->at("choices").get<int>();
    std::string question = "If two " + bound->at("objects").get<std::string>() +
                           " have the same " + bound->at("attribute").get<std::string>() +
                           ", should they count as one choice? Reply with the number of distinguishable choices (1\xe2\x80\x93" +
                           std::to_string(ch) + ").";
    if (selected && selected->is_object() && selected->value("prompt", "") == prompt &&
        selected->contains("invalid_class_count")) {
        question = std::to_string(selected->at("invalid_class_count").get<int>()) +
                   " is outside the possible range of 1\xe2\x80\x93" + std::to_string(ch) +
                   ". How many distinguishable choices should I use?";
    }
    run["route"] = "moc";
    run["route_kind"] = "anpm_clarification";
    run["execution_route"] = "ANPM clarification";
    run["accepted"] = true;
    run["variant"] = "learned_count_clarification";
    run["answer"] = question;
    run["clarification_binding"] = *bound;
    run["prompt_rows"] = 0;
    run["decode_rows"] = 0;
    run["admission"] = {{"decision", "hit"},
                        {"label", "Load the verified distinction between objects and classes"},
                        {"status", "ok"},
                        {"receipt_contract_id", bound->at("contract_id")}};
    run["stages"] = json::array(
        {{{"name", "clarify_count"},
          {"label", "Ask how outcomes are distinguished"},
          {"status", "ok"},
          {"details", *bound}}});
    return true;
}

std::pair<std::optional<std::string>, std::optional<json>> equivalence_reply(
    const std::string &source, const json &binding, const std::string &text) {
    std::string value = trim_ws(rtrim_chars(utf8_casefold(trim_ws(text)), ".!"));
    auto tokens = number_spans(value);
    if (tokens.size() != 1) return {std::nullopt, std::nullopt};
    const auto &tok = tokens[0];
    std::string tail = trim_ws(utf8_slice(value, tok.end, Utf8Index::build(value).cp_len()));
    std::string name = utf8_casefold(binding.at("attribute").get<std::string>());
    bool tail_ok = (tail.empty() || tail == name || tail == name + "s" ||
                    tail == "distinct " + name || tail == "distinct " + name + "s");
    if (tok.start != 0 || !tail_ok) return {std::nullopt, std::nullopt};
    int n = tok.value;
    if (!(1 <= n && n <= binding.at("choices").get<int>())) {
        return {source, json{{"prompt", source}, {"invalid_class_count", n}}};
    }
    std::string resolved = source + " Count outputs using " + std::to_string(n) + " distinguishable choices.";
    json sel = {{"prompt", resolved},
                {"source", source},
                {"choices", n},
                {"slots", binding.at("slots")},
                {"rule", binding.at("rule")},
                {"source_contract", binding.at("contract_id")}};
    return {resolved, sel};
}

json equivalence_teach(const StoreGuard &store, const json &item, const TeacherClient &tc) {
    auto ex = store.lookup_execution(repeated_choices_contract());
    if (!ex || ex->value("graph", json()) != repeated_choices_graph() ||
        !ex->value("numeric_qualified", false)) {
        return {{"decision", "withheld"}, {"reason", "No qualified counting graph."}};
    }
    std::string q = item.at("prompt").get<std::string>();
    std::vector<json> receipts;
    auto ask = [&](const std::string &inst, const std::string &prob, const json &schema) {
        return tc.read_or_ask(item, teacher_messages(inst, prob), json_schema_obj(schema), receipts)
            .at("structured");
    };
    json proposal = ask(
        "Read this counting problem. Identify a potential ambiguity ONLY if physically different objects could have the same observable property, and the result may depend on which distinction is intended. Give physical_count and number_of_positions, zero when inapplicable. Copy objects and property exactly as noun words from the text. Write a short question asking which outcomes count and how many distinct property values are available; omit any guessed answer. Leave all fields empty or zero if inapplicable.",
        q, {{"physical_count", {{"type", "integer"}}},
            {"number_of_positions", {{"type", "integer"}}},
            {"objects", {{"type", "string"}}},
            {"property", {{"type", "string"}}},
            {"question", {{"type", "string"}}}});
    auto res_fn = [&](const std::string &dec, const std::string &reason) {
        json nat = json::array();
        for (const auto &r : receipts) {
            json e = json::object();
            for (const char *k : {"id", "request", "structured", "prompt_rows", "decode_rows", "elapsed_ms"}) {
                if (r.contains(k)) e[k] = r[k];
            }
            nat.push_back(e);
        }
        return json{{"decision", dec}, {"reason", reason}, {"proposal", proposal}, {"native", nat}};
    };
    int max_c = proposal.value("physical_count", 0);
    int s = proposal.value("number_of_positions", 0);
    std::string obj = trim_ws(proposal.value("objects", ""));
    std::string attr = trim_ws(proposal.value("property", ""));
    std::string question = trim_ws(proposal.value("question", ""));
    static const std::regex kRe(R"([a-zA-Z -]{2,40})");
    auto in_q = [&](const std::string &x) {
        return std::regex_match(x, kRe) &&
               std::regex_search(q, std::regex(R"(\b)" + regex_escape(x) + R"(\b)", std::regex::icase));
    };
    if (!(3 <= max_c && max_c <= 32 && 2 <= s && s <= 16 && 12 <= question.size() &&
          question.size() <= 240 && !question.empty() && question.back() == '?' && in_q(obj) &&
          in_q(attr) && utf8_casefold(obj) != utf8_casefold(attr))) {
        return res_fn("withheld", "The teacher could not ground both distinctions in the source.");
    }
    json readings = ask(
        "Judge the original wording literally. Are there at least two possible worlds satisfying ALL the original statements, one where all physical options have distinguishable property values and another where exactly two share a value? Can each position independently use any available option, with order significant, all places filled and no other restrictions? Answer false if either reading conflicts with stated facts or these are not the outcomes being counted.",
        q, {{"all_unique_possible", {{"type", "boolean"}}},
            {"one_pair_shared_possible", {{"type", "boolean"}}},
            {"full_ordered_product", {{"type", "boolean"}}}});
    if (!readings.value("all_unique_possible", false) ||
        !readings.value("one_pair_shared_possible", false) ||
        !readings.value("full_ordered_product", false)) {
        return res_fn("withheld", "The teacher rejected one of the required interpretations.");
    }
    for (const auto &[name, n] : std::vector<std::pair<std::string, int>>{
             {"each physical option is distinguishable by its observable property", max_c},
             {"exactly two physical options share the same property value and the others are all distinct",
              max_c - 1}}) {
        json w = ask("Solve the entire problem under the added clarification. Return the count of distinguishable outcomes. Return -1 if any necessary information is missing.",
                     q + "\nClarification: " + name +
                         ". Two outcomes count as different exactly when the observed property sequences differ.",
                     {{"count", {{"type", "integer"}}}});
        if (w.value("count", -1LL) != static_cast<int64_t>(ipow128(n, s))) {
            std::vector<int> labels;
            if (n == max_c) {
                for (int i = 0; i < max_c; ++i) labels.push_back(i);
            } else {
                labels.push_back(0);
                for (int i = 0; i < max_c - 1; ++i) labels.push_back(i);
            }
            std::string tbl;
            for (size_t i = 0; i < labels.size(); ++i) {
                if (i) tbl += ", ";
                tbl += "item " + std::to_string(i + 1) + " \xe2\x86\x92 label " + std::to_string(labels[i]);
            }
            json conc = ask(
                "Read the original task with a concrete key. Labels are visible; the item's index is hidden. Count different complete sequences a viewer can tell apart. Give the number of distinct labels, the number of positions, and the number of different visible outcomes. Return -1 for missing facts.",
                q + "\nAvailable items and labels: " + tbl,
                {{"classes", {{"type", "integer"}}},
                 {"positions", {{"type", "integer"}}},
                 {"count", {{"type", "integer"}}}});
            if (conc.value("classes", -1) != n || conc.value("positions", -1) != s ||
                conc.value("count", -1LL) != static_cast<int64_t>(ipow128(n, s))) {
                return res_fn("withheld",
                              "The teacher and the executable graph disagreed on a concrete class partition.");
            }
        }
    }
    uint8_t bpair[2] = {static_cast<uint8_t>(max_c), static_cast<uint8_t>(s)};
    json prog = json::array({"observed-classes.v1", bytes_to_hex(bpair, 2), obj, attr, question});
    json k = equivalence_key(q);
    auto prior = store.lookup_execution(k);
    if (prior && prior->value("program", json()) != prog) {
        return res_fn("withheld", "An earlier verified interpretation conflicts with this proposal.");
    }
    if (!prior) {
        json nchecks = json::array();
        for (const auto &r : receipts) nchecks.push_back(r.at("id"));
        store.admit(k, prog,
                    {{"teacher_request_id", receipts[0].at("id")},
                     {"native_checks", nchecks},
                     {"proof", "Two source-compatible equivalence partitions gave distinct verified totals."}});
    }
    return res_fn(prior ? "verified" : "admitted", "Two distinguishability assumptions change the answer.");
}

/* ============================================================================
 * 5. Code Domain / CredentialReader (moc_count_code_domain.py)
 * ============================================================================ */

std::optional<PopulationHit> code_domain_set_population(std::string_view prompt,
                                                        const json &knowledge) {
    std::string p(prompt);
    auto idx = Utf8Index::build(p);
    std::vector<PopulationHit> cands;
    if (knowledge.contains("sets") && knowledge["sets"].is_object()) {
        for (auto &[term, proof] : knowledge["sets"].items()) {
            std::regex tre(R"(\b)" + regex_escape(term) + R"(\b)", std::regex::icase);
            for (auto it = std::sregex_iterator(p.begin(), p.end(), tre);
                 it != std::sregex_iterator(); ++it) {
                size_t b0 = static_cast<size_t>(it->position(0));
                size_t b1 = b0 + static_cast<size_t>(it->length(0));
                cands.push_back({idx.byte_to_cp(b0), idx.byte_to_cp(b1),
                                 proof.at("members").get<std::vector<std::string>>(), term});
            }
        }
    }
    auto numerals = number_spans(prompt);
    json ranges = knowledge.value("ranges", json::object());
    for (size_t i = 0; i + 1 < numerals.size(); ++i) {
        const auto &lo = numerals[i];
        const auto &hi = numerals[i + 1];
        int a = lo.value, b = hi.value;
        if (!(0 <= a && a < b && b <= 9)) continue;
        std::string mid = trim_ws(ascii_tolower(idx.slice(p, lo.end, hi.start)));
        size_t end = hi.end;
        std::string join;
        if (mid == "through") {
            join = "through";
        } else if (mid == "\xe2\x80\x93" || mid == "-" || mid == "\xe2\x80\x94") {
            join = "dash";
        } else if (mid == "to") {
            std::string tail = idx.slice(p, end, idx.cp_len());
            std::smatch sm;
            static const std::regex kInc(R"(^\s+inclusive\b)", std::regex::icase);
            if (!std::regex_search(tail, sm, kInc)) continue;
            join = "to";
            end += Utf8Index::build(sm[0].str()).cp_len();
        } else {
            continue;
        }
        if (!ranges.is_object() || !ranges.contains(join)) continue;
        std::vector<std::string> members;
        for (int v = a; v <= b; ++v) members.push_back(std::to_string(v));
        cands.push_back({lo.start, end, std::move(members), "inclusive digit interval"});
    }
    return (cands.size() == 1) ? std::optional<PopulationHit>(cands[0]) : std::nullopt;
}

std::optional<std::pair<Dimensions, json>> code_domain_read(const json &model,
                                                            const std::string &prompt) {
    if (Utf8Index::build(prompt).cp_len() > 600 || prompt.find('@') != std::string::npos ||
        prompt.find('#') != std::string::npos) {
        return std::nullopt;
    }
    std::set<std::string> notation;
    for (const auto &k : json_keys_or_elems(model.value("notation", json::array()))) notation.insert(k);
    auto expl = char_population(prompt, notation);
    auto intr = code_domain_set_population(prompt, model);
    if (expl.has_value() == intr.has_value()) return std::nullopt;
    const PopulationHit &pop = expl ? *expl : *intr;
    const auto &members = pop.members;

    std::string masked = utf8_replace_span(prompt, pop.start, pop.end, " __SETY__ ");
    std::string norm = ascii_tolower(masked);
    norm = collapse_ws(replace_all(norm, "\xe2\x80\x91", "-"));
    norm = replace_all(norm, "__sety__", "Y");

    auto all_digits = [&]() {
        return std::all_of(members.begin(), members.end(),
                           [](const std::string &x) { return is_all_ascii_digits(x); });
    };
    auto all_alpha = [&]() {
        return std::all_of(members.begin(), members.end(),
                           [](const std::string &x) { return is_all_ascii_alpha(x); });
    };
    if (std::regex_search(norm, std::regex(R"(\bdigits?\b)")) && !all_digits()) return std::nullopt;
    if (std::regex_search(norm, std::regex(R"(\bletters?\b)")) && !all_alpha()) return std::nullopt;

    std::map<std::string, std::string> heads_map;
    std::vector<std::string> head_words;
    for (auto &[t, v] : model.at("types").items()) {
        heads_map[t] = t;
        head_words.push_back(t);
        if (v.is_object() && v.contains("plural") && v["plural"].is_string()) {
            std::string pl = v["plural"].get<std::string>();
            heads_map[pl] = t;
            head_words.push_back(pl);
        }
    }
    std::regex head_re(R"(\b)" + cred_alts(head_words) + R"(\b)");
    std::set<std::string> heads_found;
    for (auto it = std::sregex_iterator(norm.begin(), norm.end(), head_re);
         it != std::sregex_iterator(); ++it) {
        heads_found.insert(heads_map.at((*it)[0].str()));
    }
    if (heads_found.size() != 1) return std::nullopt;
    std::string head = *heads_found.begin();
    std::string s = std::regex_replace(norm, head_re, "H");

    const auto &slot = model.at("slots");
    auto elem_vec = json_keys_or_elems(slot.at("elem"));
    auto mark_vec = json_keys_or_elems(model.at("marks"));
    elem_vec.insert(elem_vec.end(), mark_vec.begin(), mark_vec.end());
    std::string elem = cred_alts(cred_forms(elem_vec));
    std::string place = cred_alts(cred_forms(json_keys_or_elems(slot.at("pos"))));
    std::string permit = cred_alts(json_keys_or_elems(slot.at("allow")));
    std::string repeat = cred_alts(cred_forms(json_keys_or_elems(slot.at("repeat_noun"))));
    auto make_vec = json_keys_or_elems(slot.at("make"));
    for (const char *w : {"made", "formed", "built", "assembled", "constructed", "generated"}) {
        make_vec.push_back(std::string("be ") + w);
    }
    std::string make = cred_alts(make_vec);

    std::regex zero_re(
        R"(\b(?:an? |the )?(?:leading (?:zero|0) (?:is (?:allowed|permitted|valid)|can be used)|first digit (?:may|can) be (?:zero|0))\b)");
    int zero_cnt = 0;
    for (auto it = std::sregex_iterator(s.begin(), s.end(), zero_re); it != std::sregex_iterator(); ++it) {
        ++zero_cnt;
    }
    bool has_zero_member = std::find(members.begin(), members.end(), "0") != members.end();
    if (zero_cnt > 1 || (has_zero_member && zero_cnt != 1) || (!has_zero_member && zero_cnt > 0)) {
        return std::nullopt;
    }
    s = std::regex_replace(s, zero_re, "Z");

    std::regex perm_re(R"(\b(?:(?:)" + repeat + R"()(?: (?:is|are))? )" + permit +
                       R"(|(?:each |any |the same )?()" + elem +
                       R"()(?: may| can) (?:repeat|be repeated|recur)(?: freely)?|(?:we|i|you) (?:may|can) repeat ()" +
                       elem + R"()(?: freely)?)\b)");
    std::vector<std::smatch> perms;
    for (auto it = std::sregex_iterator(s.begin(), s.end(), perm_re); it != std::sregex_iterator(); ++it) {
        perms.push_back(*it);
    }
    if (perms.size() != 1) return std::nullopt;
    std::string reuse_text = perms[0][0].str();
    std::string ref;
    for (size_t gi = 1; gi < perms[0].size(); ++gi) {
        if (perms[0][gi].matched && !perms[0][gi].str().empty()) {
            ref = perms[0][gi].str();
            break;
        }
    }
    if ((starts_with(ref, "digit") || head == "pin") && !all_digits()) return std::nullopt;
    s = std::regex_replace(s, perm_re, "R");

    s = std::regex_replace(s, std::regex(R"(\b(?:one|1) of (?:the )?(?=(?:)" + elem + R"( )?Y\b))"),
                           "one of ");
    auto nums = number_spans(s);
    for (int i = static_cast<int>(nums.size()) - 1; i >= 0; --i) {
        std::string after = utf8_slice(s, nums[i].end, Utf8Index::build(s).cp_len());
        if (nums[i].value == 1 && starts_with(after, " of ")) continue;
        s = utf8_replace_span(s, nums[i].start, nums[i].end, "@" + std::to_string(i));
    }

    std::vector<std::pair<std::regex, bool>> len_res = {
        {std::regex(R"((@[0-9]+)[- ]()" + elem + "|" + place + R"() +H\b)"), true},
        {std::regex(R"(\bH (?:of |with |has |having )?(?:exact |a |the )?length (?:of |is )?(@[0-9]+)\b)"), false},
        {std::regex(R"(\bH (?:has|with|of|uses) (?:exactly )?(@[0-9]+) ()" + elem + "|" + place + R"()\b)"), false},
        {std::regex(R"(\bH (?:is |are )?(@[0-9]+) ()" + elem + R"() long\b)"), false}};
    std::optional<NumberSpan> bound;
    for (const auto &[pat, check_left] : len_res) {
        size_t pos = 0;
        bool matched = false;
        while (pos <= s.size()) {
            std::smatch m;
            if (!std::regex_search(s.cbegin() + static_cast<std::ptrdiff_t>(pos), s.cend(), m, pat)) {
                break;
            }
            size_t ms = pos + static_cast<size_t>(m.position(0));
            size_t me = ms + static_cast<size_t>(m.length(0));
            if (check_left && ms > 0 && is_ascii_word(s[ms - 1])) {
                pos = ms + 1;
                continue;
            }
            int idx = std::stoi(m[1].str().substr(1));
            std::string typ = (m.size() >= 3 && m[2].matched) ? m[2].str() : "";
            if (starts_with(typ, "digit") && !all_digits()) return std::nullopt;
            if (starts_with(typ, "letter") && !all_alpha()) return std::nullopt;
            bound = nums[static_cast<size_t>(idx)];
            s = s.substr(0, ms) + "W" + s.substr(me);
            matched = true;
            break;
        }
        if (matched) break;
    }
    if (!bound || s.find('@') != std::string::npos) return std::nullopt;

    std::regex goal_re(R"(\b(?:)" + cred_alts(json_keys_or_elems(slot.at("total"))) +
                       R"(|count (?:all|the number of))\b)");
    s = std::regex_replace(s, goal_re, "G");
    if (std::count(s.begin(), s.end(), 'G') != 1) return std::nullopt;

    std::regex linkset_re(R"(\b(?:(?:the )?(?:)" + elem + R"( (?:are |in |from |of )?)?)?Y\b)");
    s = std::regex_replace(s, linkset_re, "Y");

    std::regex append_re(R"((?:,? (?:if|with|and|where|when|assuming|provided that) |, )(R|Z)(?=$|[.,;!?]| and ))");
    for (int iter = 0; iter < 2; ++iter) s = std::regex_replace(s, append_re, ". $1");

    std::string goal_p = R"(G (?:(?:different|distinct|possible) )?(?:W|H))";
    std::string act_p = R"((?:(?:can|could|may) (?:you |we |i )?)" + make + R"(|are (?:there|possible)|exist))";
    std::string sep_p = R"((?:using|from|with|over))";
    std::string ctx_p =
        R"((?:W (?:uses|accepts|takes|draws from) Y|(?:each|every) )" + place +
        R"( (?:of (?:a )?W )?(?:may use|can (?:use|take)|takes|accepts) (?:any of |one of |any one of )?(?:the )?Y|(?:the )?(?:allowed |available )?(?:)" +
        elem + R"() (?:are|come from) Y))";
    std::vector<std::regex> clauses = {
        std::regex(goal_p + "(?: " + act_p + ")?(?: " + sep_p + " (?:the )?Y)?(?: " + act_p + ")?"),
        std::regex("(?:given|using|from|with) (?:the )?Y *,? " + goal_p + "(?: " + act_p + ")?"),
        std::regex(R"((?:a |the )?W)"),
        std::regex(R"((?:a |the )?W (?:uses|accepts|takes|draws from) (?:the )?Y)"),
        std::regex(ctx_p),
        std::regex("R"),
        std::regex("Z")};

    std::vector<std::string> pieces;
    {
        static const std::regex kSp(R"([.;!?]+)");
        std::sregex_token_iterator it(s.begin(), s.end(), kSp, -1), end;
        for (; it != end; ++it) {
            std::string p = strip_chars(it->str(), " ,");
            if (!p.empty()) pieces.push_back(p);
        }
    }
    if (pieces.empty()) return std::nullopt;
    for (const auto &pc : pieces) {
        bool ok = false;
        for (const auto &cl : clauses) {
            if (std::regex_match(pc, cl)) {
                ok = true;
                break;
            }
        }
        if (!ok) return std::nullopt;
    }
    try {
        Dimensions dims(static_cast<int>(members.size()), bound->value);
        json kobj = {{"domain", "basic_math"},
                     {"operation", "read_bounded_credentials"},
                     {"policy", "ordered-code-types.v1"}};
        json meta = {{"kind", "typed_finite_credential"},
                     {"credential", head},
                     {"choices",
                      {{"start", pop.start},
                       {"end", pop.end},
                       {"text", utf8_slice(prompt, pop.start, pop.end)},
                       {"value", static_cast<int>(members.size())},
                       {"members", members},
                       {"kind", pop.kind}}},
                     {"slots", {{"text", bound->text}, {"value", bound->value}}},
                     {"reuse", reuse_text},
                     {"leading_zero", zero_cnt ? "permitted" : "outside alphabet"},
                     {"target_contract_id", contract_id_str(repeated_choices_contract())},
                     {"rule_id", contract_id_str(kobj)}};
        return std::make_pair(dims, meta);
    } catch (const ValueError &) {
        return std::nullopt;
    }
}

std::optional<std::pair<Dimensions, json>> code_domain_lookup(const StoreGuard &store,
                                                              const std::string &prompt) {
    json k = {{"domain", "basic_math"},
              {"operation", "read_bounded_credentials"},
              {"policy", "ordered-code-types.v1"}};
    auto rec = store.lookup_execution(k);
    if (!rec || !rec->contains("program")) return std::nullopt;
    const auto &prog = rec->at("program");
    if (!prog.is_array() || prog.size() != 2 ||
        prog[0].get<std::string>() != "ordered-code-types.v1") {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(prog[1].get<std::string>(), 70000);
    return code_domain_read(model, prompt);
}

json code_domain_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "ordered-code-types.v1" /
                    contract_id_str(tc.teacher_configuration());
    fs::create_directories(root);
    FileLockGuard lk(root / "train.lock");
    fs::path res_file = root / "verified.json";
    if (fs::exists(res_file)) return read_json_file(res_file);

    auto [author, reply] = tc.call_structured(
        root, "terms",
        "Return four distinct common singular English nouns or acronyms for ordered credentials or identifiers typed one mark at a time. Include both everyday and technical vocabulary; do not give names for an individual key or digit.",
        "What are such complete credentials called?",
        json_schema_obj({{"first", {{"type", "string"}}},
                         {"second", {{"type", "string"}}},
                         {"third", {{"type", "string"}}},
                         {"fourth", {{"type", "string"}}}}));
    std::set<std::string> terms;
    static const std::regex kT(R"([a-zA-Z]{2,20})");
    static const std::regex kP(R"([a-z]{2,22})");
    for (auto &[_, v] : reply.items()) {
        std::string s = trim_ws(v.get<std::string>());
        if (std::regex_match(s, kT)) terms.insert(ascii_tolower(s));
    }
    json types = json::object();
    for (const auto &term : terms) {
        auto [sense, rd] = tc.call_structured(
            root, "sense-" + term,
            "Classify ordinary English word usage. Do these two strings name different values of the specified credential? Is the term itself a conventional name for a complete identifier or secret, rather than a letter, number place, or mark?",
            "Word: " + term + ". Compare the credentials 27 and 72.",
            json_schema_obj({{"different", {{"type", "boolean"}}},
                             {"whole", {{"type", "boolean"}}},
                             {"plural", {{"type", "string"}}}}));
        std::string pl = ascii_tolower(trim_ws(rd.value("plural", "")));
        if (!(rd.value("different", false) && rd.value("whole", false) && std::regex_match(pl, kP))) {
            continue;
        }
        std::vector<std::string> receipts = {author, sense};
        bool ok = true;
        for (const auto &[sfx, story, exp] : std::vector<std::tuple<std::string, std::string, int>>{
                 {"permitted", "Each of its three places can contain 2 or 7. Digits may repeat freely.", 8},
                 {"zero", "There are two places. The symbols are 0, 2, 7. Any symbol can be used repeatedly. An initial zero is allowed.", 9},
                 {"forbid-zero", "It has two places using 0, 2, 7 with unrestricted repetition. Its first digit cannot be zero.", 6},
                 {"different", "Each of its two places accepts 1, 3 or 7. No digit can appear twice.", 6},
                 {"uncertain", "It has two places using 0 or 4 with repetition allowed. Nobody has specified whether a leading zero is valid, and policies differ.", -1}}) {
            auto [rid, ans] = tc.call_structured(
                root, term + "-" + sfx,
                "Return the number of complete values, or -1 if the text leaves the policy undecided.",
                "A " + term + " is being defined. " + story + " How many different complete values are possible?",
                json_schema_obj({{"count", {{"type", "integer"}}}}));
            receipts.push_back(rid);
            if (ans.value("count", -999) != exp) {
                ok = false;
                break;
            }
        }
        if (ok) types[term] = {{"plural", pl}, {"receipts", receipts}};
    }
    json sets = json::object();
    for (const auto &[title, term, seq_str, q2, a2] :
         std::vector<std::tuple<std::string, std::string, std::string, std::string, std::string>>{
             {"decimal", "decimal digits", "0123456789", "Which of 0 and A is a member?", "0"},
             {"binary", "binary digits", "01", "Which of 1 and 2 is a member?", "1"}}) {
        std::vector<std::string> recs;
        auto [r0, a0] = tc.call_structured(
            root, title + "-set0", "Return only the requested symbol sequence.",
            "Mathematical set: " + term + ". List every one in ascending order with no punctuation.",
            json_schema_obj({{"symbols", {{"type", "string"}}}}));
        if (trim_ws(a0.at("symbols").get<std::string>()) != seq_str) continue;
        recs.push_back(r0);
        auto [r1, a1] = tc.call_structured(
            root, title + "-set1", "Return only the requested symbol sequence.",
            "Mathematical set: " + term + ". " + q2,
            json_schema_obj({{"symbols", {{"type", "string"}}}}));
        if (trim_ws(a1.at("symbols").get<std::string>()) != a2) continue;
        recs.push_back(r1);
        std::vector<std::string> ms;
        for (char ch : seq_str) ms.emplace_back(1, ch);
        sets[term] = {{"members", ms}, {"receipts", recs}};
    }
    json ranges = json::object();
    for (const auto &[join, ex] : std::vector<std::pair<std::string, std::string>>{
             {"through", "through"}, {"to", "to"}, {"dash", "\xe2\x80\x93"}}) {
        std::vector<std::string> recs;
        bool ok = true;
        std::vector<std::pair<int, int>> ivs = {{2, 5}, {0, 2}, {3, 4}};
        for (size_t i = 0; i < ivs.size(); ++i) {
            auto [lo, hi] = ivs[i];
            std::string span = (join == "to")
                                   ? (std::to_string(lo) + " " + ex + " " + std::to_string(hi) + " inclusive")
                                   : (join == "dash")
                                         ? (std::to_string(lo) + ex + std::to_string(hi))
                                         : (std::to_string(lo) + " through " + std::to_string(hi));
            auto [rid, ans] = tc.call_structured(
                root, "range-" + join + std::to_string(i),
                "Read the stated interval of whole digits. Return all its members in ascending order without punctuation or spaces.",
                "The allowed digits are " + span + ".",
                json_schema_obj({{"symbols", {{"type", "string"}}}}));
            std::string want;
            for (int v = lo; v <= hi; ++v) want += std::to_string(v);
            if (trim_ws(ans.at("symbols").get<std::string>()) != want) {
                ok = false;
                break;
            }
            recs.push_back(rid);
        }
        if (ok) ranges[join] = recs;
    }
    json out = {{"types", types}, {"sets", sets}, {"ranges", ranges}};
    save_json_atomic(res_file, out);
    return out;
}

json code_domain_additional_types(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "ordered-code-types.v1" /
                    contract_id_str(tc.teacher_configuration()) / "named";
    fs::create_directories(root);
    FileLockGuard lk(root / "train.lock");
    fs::path path = root / "verified.json";
    if (fs::exists(path)) return read_json_file(path);
    json out = json::object();
    static const std::regex kRe(R"([a-z]{2,20})");
    for (const auto &[tag, src] : std::vector<std::pair<std::string, std::string>>{
             {"cash", "What three-letter acronym ordinarily names the entire private numerical value entered at a cash machine?"},
             {"gate", "What short English noun names the complete combination entered into a keypad door lock? Reply with the unmodified head noun."}}) {
        auto [ref, data] = tc.call_structured(
            root, tag + "-names",
            "Give the requested term in singular and plural. Return exactly a noun or acronym, without an article.",
            src, json_schema_obj({{"singular", {{"type", "string"}}}, {"plural", {{"type", "string"}}}}));
        std::string term = ascii_tolower(trim_ws(data.at("singular").get<std::string>()));
        std::string pl = ascii_tolower(trim_ws(data.at("plural").get<std::string>()));
        if (!std::regex_match(term, kRe) || !std::regex_match(pl, kRe)) continue;
        std::vector<std::string> ids = {ref};
        bool ok = true;
        std::vector<std::pair<std::string, int>> cases = {
            {"has 3 places, each independently 3 or 5, repeats allowed", 8},
            {"has 3 places, each independently 0 or 3, repeats and an initial 0 allowed", 8},
            {"has 3 places, each 0 or 3 with repetition allowed, but cannot begin with 0", 4},
            {"has 2 places, each 3, 5, or 6, but its digits must be distinct", 6},
            {"has 2 places, each 0 or 3, repeats permitted, but whether an initial 0 is permitted is unresolved", -1}};
        for (size_t i = 0; i < cases.size(); ++i) {
            auto [rid, d] = tc.call_structured(
                root, tag + "-case" + std::to_string(i),
                "Give one integer total, or -1 if the total is undetermined.",
                "A " + term + " " + cases[i].first + ". How many such values are possible?",
                json_schema_obj({{"n", {{"type", "integer"}}}}));
            ids.push_back(rid);
            if (d.value("n", -999) != cases[i].second) {
                ok = false;
                break;
            }
        }
        if (ok) out[term] = {{"plural", pl}, {"receipts", ids}};
    }
    save_json_atomic(path, out);
    return out;
}

json code_domain_scope_memberships(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "ordered-code-types.v1" /
                    contract_id_str(tc.teacher_configuration()) / "membership";
    fs::create_directories(root);
    FileLockGuard lk(root / "train.lock");
    fs::path path = root / "verified.json";
    if (fs::exists(path)) return read_json_file(path);
    json out = json::object();
    static const std::regex kRe(R"([a-z]{2,20})");
    for (const auto &[tag, meaning] : std::vector<std::pair<std::string, std::string>>{
             {"cash", "the three-letter name of the entire secret numerical credential entered at an ATM"},
             {"verification", "the unmodified common noun abbreviated by the C in QR code"},
             {"login", "the unmodified English noun for the string of letters typed into the secret field of a login dialog"}}) {
        auto [rid, data] = tc.call_structured(
            root, tag + "-term",
            "Supply the single everyday English word or acronym that matches the description in singular and plural forms.",
            meaning, json_schema_obj({{"singular", {{"type", "string"}}}, {"plural", {{"type", "string"}}}}));
        std::string term = ascii_tolower(trim_ws(data.at("singular").get<std::string>()));
        std::string pl = ascii_tolower(trim_ws(data.at("plural").get<std::string>()));
        if (!std::regex_match(term, kRe) || !std::regex_match(pl, kRe)) continue;
        std::vector<std::string> receipts = {rid};
        bool ok = true;
        std::vector<std::tuple<std::string, std::string, std::string>> probes = {
            {"Digits may repeat, and a leading zero is valid.", "02", "YES"},
            {"Digits may repeat. A leading zero is forbidden.", "02", "NO"},
            {"Digits may repeat. A leading zero is valid.", "22", "YES"},
            {"The two digits must differ. A leading zero is valid.", "22", "NO"},
            {"Digits may repeat. People disagree whether a leading zero is valid, and the rule has not been settled.", "02", "UNKNOWN"},
            {"Digits may repeat. A leading zero is valid.", "207", "NO"},
            {"Digits may repeat. A leading zero is valid.", "27", "YES"}};
        for (size_t i = 0; i < probes.size(); ++i) {
            const auto &[pol, cand, exp] = probes[i];
            auto [ck, ans] = tc.call_structured(
                root, tag + "-member" + std::to_string(i),
                "Check the proposed credential against the given policy. Answer YES if valid, NO if invalid or UNKNOWN if the supplied information does not determine the result. Preserve leading zeroes.",
                "A " + term + " has exactly two positions. Allowed digits are 0, 2 and 7. " + pol +
                    " Proposed " + term + ": '" + cand + "'. Is it valid?",
                json_schema_obj({{"verdict", {{"type", "string"}, {"enum", json::array({"YES", "NO", "UNKNOWN"})}}}}));
            receipts.push_back(ck);
            if (ans.value("verdict", "") != exp) {
                ok = false;
                break;
            }
        }
        if (ok) out[term] = {{"plural", pl}, {"receipts", receipts}};
    }
    save_json_atomic(path, out);
    return out;
}

json code_domain_resolve_width_probe(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "ordered-code-types.v1" /
                    contract_id_str(tc.teacher_configuration()) / "membership";
    fs::create_directories(root);
    FileLockGuard lk(root / "width-review.lock");
    fs::path path = root / "length-reviewed.json";
    if (fs::exists(path)) return read_json_file(path);
    json out = json::object();
    static const std::regex kRe(R"([a-z]{2,20})");
    std::vector<fs::path> tfiles;
    for (const auto &e : fs::directory_iterator(root)) {
        if (e.is_regular_file() && ends_with(e.path().filename().string(), "-term.json")) {
            tfiles.push_back(e.path());
        }
    }
    std::sort(tfiles.begin(), tfiles.end());
    for (const auto &tf : tfiles) {
        std::string fn = tf.filename().string();
        std::string tag = fn.substr(0, fn.size() - 10);
        json d = read_json_file(tf).at("native");
        json names = json::parse(d.at("answer").get<std::string>());
        std::string term = ascii_tolower(trim_ws(names.at("singular").get<std::string>()));
        std::string pl = ascii_tolower(trim_ws(names.at("plural").get<std::string>()));
        if (!std::regex_match(term, kRe) || !std::regex_match(pl, kRe)) continue;
        std::vector<std::string> checks;
        static const std::array<std::string, 5> kExp = {"YES", "NO", "YES", "NO", "UNKNOWN"};
        for (size_t i = 0; i < 5; ++i) {
            fs::path p = root / (tag + "-member" + std::to_string(i) + ".json");
            if (!fs::exists(p)) break;
            json v = read_json_file(p).at("native");
            if (json::parse(v.at("answer").get<std::string>()).value("verdict", "") != kExp[i]) break;
            checks.push_back(v.at("id").get<std::string>());
        }
        if (checks.size() != 5 || fs::exists(root / (tag + "-member6.json"))) continue;
        bool ok = true;
        std::vector<std::pair<std::string, bool>> aligns = {
            {"207", false}, {"72", true}, {"0", false}, {"02", true}};
        for (size_t i = 0; i < aligns.size(); ++i) {
            const auto &[val, target] = aligns[i];
            auto [wid, rep] = tc.call_structured(
                root, tag + "-align" + std::to_string(i),
                "Audit the length first, exactly as typed, counting every digit. Then check if the two lengths match. Return numeric fields as integers.",
                "The " + term +
                    " entry field accepts exactly TWO digits. The digit keys are 0,2,7, and leading zeros and repetition are allowed. A user typed '" +
                    val + "'. How many characters were entered, how many are required, and does this entry have the required length?",
                json_schema_obj({{"actual", {{"type", "integer"}}},
                                 {"required", {{"type", "integer"}}},
                                 {"length_matches", {{"type", "boolean"}}}}));
            if (rep.value("actual", -1) != static_cast<int>(val.size()) ||
                rep.value("required", -1) != 2 || rep.value("length_matches", !target) != target) {
                ok = false;
                break;
            }
            checks.push_back(wid);
        }
        if (ok) {
            std::vector<std::string> recs = {d.at("id").get<std::string>()};
            recs.insert(recs.end(), checks.begin(), checks.end());
            out[term] = {{"plural", pl}, {"receipts", recs}};
        }
    }
    save_json_atomic(path, out);
    return out;
}

json code_domain_refresh(const StoreGuard &store, const json &rows, const json &calibration,
                         const TeacherClient &tc) {
    json k = {{"domain", "basic_math"},
              {"operation", "read_bounded_credentials"},
              {"policy", "ordered-code-types.v1"}};
    if (store.lookup_execution(k)) return {{"decision", "verified"}};
    auto base = store.lookup_execution(repeated_choices_contract());
    if (!base || !base->value("numeric_qualified", false) ||
        base->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "No qualified power graph"}};
    }
    std::set<std::string> groups;
    for (const auto &r : rows) {
        if (r.value("qualified", false) && r.contains("source_group") && r["source_group"].is_string()) {
            groups.insert(r["source_group"].get<std::string>());
        }
    }
    if (groups.size() < 3) return {{"decision", "withheld"}, {"reason", "Too few counting lessons"}};
    json data = code_domain_acquire(store, tc);
    json types = data.at("types");
    for (const auto &extra : {code_domain_additional_types(store, tc),
                              code_domain_scope_memberships(store, tc),
                              code_domain_resolve_width_probe(store, tc)}) {
        for (auto &[tk, tv] : extra.items()) types[tk] = tv;
    }
    json model = data;
    model["types"] = types;
    model["notation"] = json_keys_or_elems(character_sets_acquire(store, tc));
    model["slots"] = math_language_acquire_slots(store, tc);
    model["marks"] = json_keys_or_elems(math_language_written_marks(store, tc));
    if (types.empty()) return {{"decision", "withheld"}, {"reason", "No verified credential nouns"}};

    int checks = 0, hits = 0;
    json errors = json::array();
    auto chk = [&](const json &arr) {
        for (const auto &r : arr) {
            auto got = code_domain_read(model, r.at("prompt").get<std::string>());
            const auto &a = r.value("annotation", json::object());
            if (got && (!r.value("qualified", false) || got->first.choices != a.value("choices", -1) ||
                        got->first.slots != a.value("slots", -1))) {
                errors.push_back(r.at("prompt"));
            }
            ++checks;
        }
    };
    chk(rows);
    chk(calibration);
    for (auto &[_, entry] : types.items()) {
        std::string pl = entry.at("plural").get<std::string>();
        for (const auto &[vals, len] : std::vector<std::pair<std::vector<int>, int>>{
                 {{3, 4}, 2}, {{2, 6, 8}, 5}, {{1, 2, 4, 9}, 3}}) {
            std::string marked = "{";
            for (size_t i = 0; i < vals.size(); ++i) {
                if (i) marked += ", ";
                marked += std::to_string(vals[i]);
            }
            marked += "}";
            std::string line = "How many " + std::to_string(len) + "-digit " + pl +
                               " are possible using " + marked;
            for (const auto &[sfx, wanted] : std::vector<std::pair<std::string, bool>>{
                     {" if digits may repeat?", true},
                     {" with repetition allowed?", true},
                     {" if digits never repeat?", false},
                     {" if digits may repeat only in the first two positions?", false},
                     {" with repetition allowed, excluding one result?", false},
                     {" if we are unsure whether digits may repeat?", false},
                     {" if digits may repeat? What is the largest?", false}}) {
                auto found = code_domain_read(model, line + sfx);
                bool bad = wanted ? (!found || found->first.choices != static_cast<int>(vals.size()) ||
                                     found->first.slots != len)
                                  : found.has_value();
                if (bad) errors.push_back(line + sfx);
                if (found && wanted) ++hits;
                ++checks;
            }
        }
    }
    if (!errors.empty() || hits < 4) {
        return {{"decision", "withheld"},
                {"reason", "Calibration failed"},
                {"errors", errors},
                {"checks", checks},
                {"hits", hits}};
    }
    size_t raw_len = 0;
    std::string b85 = encode_b85_zlib_json(model, &raw_len);
    FileLockGuard lk(store.dir / "count-scope-evidence" / "credential-publish.lock");
    if (!store.lookup_execution(k)) {
        std::string tid = types.begin().value().at("receipts").at(0).get<std::string>();
        store.admit(k, json::array({"ordered-code-types.v1", b85}),
                    {{"teacher_request_id", tid},
                     {"proof",
                      "Concrete credential membership and signed policy changes with different alphabets and widths."},
                     {"calibration", checks}});
    }
    return {{"decision", "admitted"},
            {"bytes", raw_len},
            {"types", json_keys_or_elems(types)},
            {"checks", checks},
            {"hits", hits}};
}

/* ============================================================================
 * 6. Constructors (moc_count_constructors.py)
 * ============================================================================ */

json constructors_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "finite-alphabet-constructor-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "acquisition.lock");

    std::map<std::string, std::string> authors;
    static const std::regex kTermRe(R"([a-z]+(?: [a-z]+)?)");
    json p6 = json_schema_obj({{"a", {{"type", "string"}}},
                               {"b", {{"type", "string"}}},
                               {"c", {{"type", "string"}}},
                               {"d", {{"type", "string"}}},
                               {"oppositeA", {{"type", "string"}}},
                               {"oppositeB", {{"type", "string"}}}});
    for (const auto &[k, field] : std::vector<std::pair<std::string, std::string>>{
             {"languages", "formal language theory and introductory computer science"},
             {"algebra", "elementary combinatorics and finite Cartesian powers"},
             {"communications", "basic communication and data representation"}}) {
        auto [rid, terms] = tc.call_structured(
            folder, k + "-names",
            "Supply FOUR distinct standard English singular noun terms for finite objects in the subject. Each should fit \"a ___ of length three over the alphabet {a,b}\". Prefer familiar mathematical terms before specialist terms. Also name two contrasting collections where order, uniqueness or length behaves differently. Use one or two words per field.",
            field, p6);
        for (auto &[_, v] : terms.items()) {
            std::string s = ascii_tolower(trim_ws(v.get<std::string>()));
            if (std::regex_match(s, kTermRe) && s.size() <= 28) authors.emplace(s, rid);
        }
    }
    json inventory = json::object(), decisions = json::array();
    for (const auto &[name, author] : authors) {
        std::string pl = (name.size() >= 2 && name.back() == 'y' &&
                          std::string_view("aeiou").find(name[name.size() - 2]) == std::string_view::npos)
                             ? (name.substr(0, name.size() - 1) + "ies")
                             : (ends_with(name, "sh") || ends_with(name, "ch") ||
                                ends_with(name, "s") || ends_with(name, "x"))
                                   ? (name + "es")
                                   : (name + "s");
        std::string key = sha256_hex(name).substr(0, 12);
        std::vector<std::string> calls;
        auto ask = [&](const std::string &st, const std::string &sys, const std::string &q,
                       const json &schema) {
            auto [pid, a] = tc.call_structured(folder, key + "-" + st, sys, q, schema);
            calls.push_back(pid);
            return a;
        };
        std::string listed = ascii_toupper(trim_ws(
            ask("elements",
                "Work from the ordinary mathematical meaning. Enumerate all objects in the stated collection. For an object with letters write its letters adjacent, in order, without punctuation; for a set write the elements in alphabetical order. Return a comma-separated list; if the definition is ambiguous or an unfamiliar mathematical use of the noun, return UNKNOWN.",
                "List every distinct " + name + " of length two over the alphabet {G,Q}.",
                json_schema_obj({{"elements", {{"type", "string"}}}}))
                .at("elements")
                .get<std::string>()));
        std::vector<std::string> parsed;
        size_t p0 = 0;
        while (p0 <= listed.size()) {
            size_t cm = listed.find(',', p0);
            parsed.push_back(trim_ws(cm == std::string::npos ? listed.substr(p0) : listed.substr(p0, cm - p0)));
            if (cm == std::string::npos) break;
            p0 = cm + 1;
        }
        std::set<std::string> pset(parsed.begin(), parsed.end());
        static const std::set<std::string> kWant4 = {"GG", "GQ", "QG", "QQ"};
        bool good = (parsed.size() == 4 && pset == kWant4);
        json rec = {{"term", name}, {"author", author}, {"calls", calls}, {"enumeration", listed}, {"admitted", false}};
        if (good) {
            std::vector<std::string> probes = {"LLL", "LRN", "NRL", "RL", "LRX", "LLRN"};
            std::sort(probes.begin(), probes.end(), [&](const std::string &a, const std::string &b) {
                return sha256_bytes(name + a) < sha256_bytes(name + b);
            });
            json bprops = json::object();
            std::string body = "Collection: all " + pl + " of length 3 over {L,N,R}.";
            for (size_t i = 0; i < probes.size(); ++i) {
                std::string lbl(1, static_cast<char>('A' + i));
                bprops[lbl] = {{"type", "boolean"}};
                body += "\n" + lbl + " " + probes[i];
            }
            json ans = ask("membership",
                           "Read each candidate independently. Return true iff the displayed characters are one element of the specified mathematical collection. An unknown or ill-defined membership is false. Character strings shown are literal.",
                           body, json_schema_obj(bprops));
            json mem = json::object();
            for (size_t i = 0; i < probes.size(); ++i) {
                std::string lbl(1, static_cast<char>('A' + i));
                bool v = ans.value(lbl, false);
                mem[probes[i]] = v;
                bool want = (probes[i].size() == 3 &&
                             probes[i].find_first_not_of("LNR") == std::string::npos);
                if (v != want) good = false;
            }
            rec["membership"] = mem;
        }
        if (good) {
            for (const auto &[spec, q, exp] : std::vector<std::tuple<std::string, std::string, int>>{
                     {"number", "How many " + pl + " of length three over an alphabet of four characters are there?", 64},
                     {"change", "How many " + pl + " of length three over an alphabet of four characters are there if no character may appear twice?", 24},
                     {"unspecified", "How many " + pl + " of length three over an alphabet of four characters satisfy a further acceptance condition which I have not specified?", -1}}) {
                int av = ask(spec,
                             "Solve exactly as asked, using the ordinary mathematical definition of the named collection. Output one decimal integer, or -1 whenever the answer is undetermined.",
                             q, json_schema_obj({{"answer", {{"type", "integer"}}}}))
                             .value("answer", -999);
                rec[spec] = av;
                if (av != exp) {
                    good = false;
                    break;
                }
            }
        }
        rec["calls"] = calls;
        if (good) {
            rec["admitted"] = true;
            inventory[name] = {{"plural", pl},        {"teacher_id", author}, {"enumeration", calls[0]},
                               {"membership", calls[1]}, {"cardinality", calls[2]},
                               {"contrast", calls[3]}, {"uncertainty", calls[4]}};
        }
        decisions.push_back(rec);
        save_json_atomic(folder / "verified.json", {{"version", "finite-alphabet-constructor-v1"},
                                                    {"complete", false},
                                                    {"types", inventory},
                                                    {"decisions", decisions}});
    }
    save_json_atomic(folder / "verified.json", {{"version", "finite-alphabet-constructor-v1"},
                                                {"complete", true},
                                                {"types", inventory},
                                                {"decisions", decisions}});
    return inventory;
}

json constructors_load(const StoreGuard &store, const TeacherClient &tc) {
    fs::path path = store.dir / "count-scope-evidence" / "finite-alphabet-constructor-v1" /
                    contract_id_str(tc.teacher_configuration()) / "verified.json";
    if (fs::is_regular_file(path)) {
        json prior = read_json_file(path);
        if (prior.value("complete", false)) return prior.at("types");
    }
    return constructors_acquire(store, tc);
}

json constructors_verified_types(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "finite-alphabet-constructor-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::path prior = folder / "types" / "verified.json";
    if (fs::exists(prior)) {
        json doc = read_json_file(prior);
        if (doc.value("complete", false)) return doc.at("types");
    }
    if (!fs::exists(folder / "verified.json")) constructors_acquire(store, tc);
    FileLockGuard lk(folder / "types.lock");
    json inp = read_json_file(folder / "verified.json");
    fs::path out_dir = folder / "types";
    fs::create_directories(out_dir);
    json prop_schema = json_schema_obj(
        {{"category",
          {{"type", "string"},
           {"enum", json::array({"VARIABLE_ORDERED_COLLECTION", "SINGLE_SYMBOL",
                                 "FIXED_WIDTH_COLLECTION", "OTHER_OR_AMBIGUOUS"})}}}});
    json approved = json::object(), checked = json::array();
    for (const auto &raw : inp.at("decisions")) {
        std::string name = raw.at("term").get<std::string>();
        std::string key = sha256_hex(name).substr(0, 12);
        auto [v1, cls] = tc.call_structured(
            out_dir, key + "-type",
            "Interpret the singular technical term literally in elementary mathematics or computer science.",
            "Classify the unqualified noun: " + name, prop_schema);
        json rec = {{"term", name}, {"category", cls.at("category")}, {"type_receipt", v1}, {"admitted", false}};
        if (cls.value("category", "") != "VARIABLE_ORDERED_COLLECTION") {
            checked.push_back(rec);
            continue;
        }
        auto [v2, cap] = tc.call_structured(
            out_dir, key + "-capacity",
            "Read the exact noun without adding any words. Return -1 for no universal finite upper bound.",
            "In mathematical usage, precisely one " + name +
                " over a finite alphabet can contain at most how many symbol occurrences? Do not count the number of different such objects.",
            json_schema_obj({{"capacity", {{"type", "integer"}}}}));
        rec["capacity"] = cap.at("capacity");
        rec["capacity_receipt"] = v2;
        if (cap.value("capacity", 0) != -1) {
            checked.push_back(rec);
            continue;
        }
        if (!inp.at("types").contains(name)) {
            checked.push_back(rec);
            continue;
        }
        auto [v3, c] = tc.call_structured(
            out_dir, key + "-identity",
            "Read these mathematical objects as individual collections. Return true exactly when they are the very same object.",
            "X: the " + name + " consisting of G followed by Q versus the " + name +
                " consisting of Q followed by G.\nY: the " + name +
                " consisting of G followed by Q versus another instance with precisely G followed by Q.",
            json_schema_obj({{"X", {{"type", "boolean"}}}, {"Y", {{"type", "boolean"}}}}));
        rec["identity"] = c;
        rec["identity_receipt"] = v3;
        if (c.value("X", true) == false && c.value("Y", false) == true) {
            rec["admitted"] = true;
            json entry = inp.at("types").at(name);
            entry["type_check"] = v1;
            entry["unbounded_width"] = v2;
            entry["identity"] = v3;
            approved[name] = entry;
        }
        checked.push_back(rec);
    }
    save_json_atomic(out_dir / "verified.json", {{"version", "finite-alphabet-constructor-v1"},
                                                 {"complete", true},
                                                 {"types", approved},
                                                 {"decisions", checked}});
    return approved;
}

json constructors_mathematical_types(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "finite-alphabet-constructor-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::path out = folder / "formal-types";
    fs::create_directories(out);
    FileLockGuard lk(folder / "formal-types.lock");
    if (fs::exists(out / "verified.json")) {
        json cached = read_json_file(out / "verified.json");
        if (cached.value("complete", false)) return cached.at("types");
    }
    if (!fs::is_regular_file(folder / "verified.json")) constructors_acquire(store, tc);
    json source = read_json_file(folder / "verified.json");
    json table = json::object(), reports = json::array();
    json cls_schema = json_schema_obj(
        {{"classification",
          {{"type", "string"}, {"enum", json::array({"PROPERTY_HOLDS", "PROPERTY_FAILS_OR_UNKNOWN"})}}}});
    json rel_schema = json_schema_obj(
        {{"relation", {{"type", "string"}, {"enum", json::array({"INVALID", "EQUAL", "DIFFERENT"})}}}});
    for (const auto &entry : source.at("decisions")) {
        std::string t = entry.at("term").get<std::string>();
        std::string key = sha256_hex(t).substr(0, 12);
        json trial = {{"term", t}, {"qualified", false}};
        std::vector<std::pair<std::string, std::string>> tests = {
            {"Take the terminology of a course on strings and alphabets. Read only the exact unqualified noun. Across different mathematical instances of this noun, can its number of symbol occurrences vary, taking both 2 and 5? A one-symbol unit, an eight-bit byte, or an undefined interpretation fails this test.",
             "Noun under consideration: " + t +
                 ". No container such as \"string of\" may be implicitly added. Does the term ordinarily name a variable-size ordered collection here?"},
            {"Do not perform a counting calculation. Consider the precise terminology of formal languages over the binary alphabet. The category needs to include both 01 and 10101 as two individual objects, while treating 01 as different from 10. A single bit, a single alphabet letter or a byte does not have this property.",
             "If we replace X by the exact noun \"" + t +
                 "\", is the statement \"01 and 10101 are each one valid X\" accurate? Do not silently read it as \"one string of Xs\"."}};
        std::vector<std::string> checkids;
        for (size_t i = 0; i < tests.size(); ++i) {
            auto [vid, x] = tc.call_structured(out, key + "-variable" + std::to_string(i),
                                               tests[i].first, tests[i].second, cls_schema);
            checkids.push_back(vid);
            trial["operation" + std::to_string(i)] = x.at("classification");
            if (x.value("classification", "") != "PROPERTY_HOLDS") break;
        }
        if (checkids.size() < 2 || trial.value("operation1", "") != "PROPERTY_HOLDS") {
            reports.push_back(trial);
            continue;
        }
        auto [v3, v] = tc.call_structured(
            out, key + "-comparison",
            "Use formal-language definitions. Are the two displayed objects equal as instances of the specified unqualified noun? Use EQUAL or DIFFERENT for valid objects and INVALID if either displayed representation is not itself one instance. For lists of symbols use the indicated order. An atomic unit cannot stand for three consecutive entries.",
            "Type: " + t +
                ". Compare the object (A,B,A) with the object (A,A,B). Each is a sequence of entries, not the name of one alphabet symbol.",
            rel_schema);
        trial["swap"] = v.at("relation");
        trial["checks"] = json::array({checkids[0], checkids[1], v3});
        if (v.value("relation", "") != "DIFFERENT") {
            reports.push_back(trial);
            continue;
        }
        if (!source.at("types").contains(t)) {
            reports.push_back(trial);
            continue;
        }
        json typed = source.at("types").at(t);
        typed["variable_type"] = checkids[0];
        typed["unprimed_membership"] = checkids[1];
        typed["swapped_entries"] = v3;
        table[t] = typed;
        trial["qualified"] = true;
        reports.push_back(trial);
    }
    save_json_atomic(out / "verified.json", {{"version", "finite-alphabet-formal-type-v2"},
                                             {"complete", true},
                                             {"types", table},
                                             {"decisions", reports}});
    return table;
}

/* ============================================================================
 * 7. Finite Relations & Teacher (moc_count_finite_relations.py, moc_count_finite_teacher.py)
 * ============================================================================ */

json finite_relations_build(const json &rows, const json &change, const json &relations,
                            const json &selection) {
    json outcome = json::object(), unit = json::object(), order = json::object(),
         operators = json::object(), question = json::object();
    std::set<std::string> asks;
    static const std::regex kOrdRe(
        R"(\b(\w+)\s+(?:the|their|its)\s+(\w+)\s+(\w+)\s+(?:the|an?|their)\s+(\w+))",
        std::regex::icase);
    static const std::regex kEndRe(R"(\b(?:can|could|may) (?:[a-z]+ ){1,4}([a-z]+)$)");
    static const std::regex kHowRe(R"(\b(how many)\b)");
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        const auto &a = row.at("annotation");
        std::string src = row.at("label_id").get<std::string>();
        json names = row.value("names", json::object());
        std::string noun = names.value("outcomes_noun", "");
        if (!noun.empty() && split_ws(noun).size() == 1) outcome[meaning_stem(noun)] = src;
        std::string head = names.value("slots_noun", "");
        if (split_ws(head).size() == 1) unit[meaning_stem(head)] = src;
        std::string oev = a.value("ordered_evidence", "");
        for (auto it = std::sregex_iterator(oev.begin(), oev.end(), kOrdRe);
             it != std::sregex_iterator(); ++it) {
            std::string act = meaning_stem((*it)[1].str());
            std::string target = meaning_stem((*it)[2].str());
            std::string result = meaning_stem((*it)[4].str());
            if (result == meaning_stem(noun)) {
                order[target] = src;
                operators[act] = src;
            }
        }
        std::string goal = rtrim_chars(ascii_tolower(trim_ws(a.value("total_count_evidence", ""))), "?.! ");
        std::smatch em, hm;
        if (std::regex_search(goal, em, kEndRe)) question[meaning_stem(em[1].str())] = src;
        if (std::regex_search(goal, hm, kHowRe)) asks.insert(hm[1].str());
    }
    return {{"outcomes", outcome},
            {"slots", unit},
            {"ordering", order},
            {"perturb", operators},
            {"produced", change.value("cause", json::object())},
            {"effect", relations.value("different", json::object())},
            {"permit", relations.value("permit", json::object())},
            {"repeat", relations.value("repeat", json::object())},
            {"select", selection},
            {"question", question},
            {"asks", std::vector<std::string>(asks.begin(), asks.end())}};
}

std::optional<std::pair<Dimensions, json>> finite_relations_match(const json &model,
                                                                  const std::string &prompt) {
    size_t plen = Utf8Index::build(prompt).cp_len();
    std::string trimmed = trim_ws(prompt);
    if (plen < 35 || plen > 550 || trimmed.empty() || trimmed.back() != '?') return std::nullopt;
    std::string body_full = trimmed.substr(0, trimmed.size() - 1);
    static const std::regex kIfRe(R"(\bif\b)", std::regex::icase);
    std::vector<std::string> clauses;
    {
        std::sregex_token_iterator it(body_full.begin(), body_full.end(), kIfRe, -1), end;
        for (; it != end; ++it) clauses.push_back(it->str());
    }
    if (clauses.size() != 2) return std::nullopt;
    std::string prefix = ltrim_chars(clauses[0], " \t\n\r"), body = clauses[1];

    auto asks = model.value("asks", json::array()).get<std::vector<std::string>>();
    if (asks.empty()) return std::nullopt;
    std::string af;
    for (size_t i = 0; i < asks.size(); ++i) {
        if (i) af.push_back('|');
        af += regex_escape(asks[i]);
    }
    std::smatch qm;
    if (!std::regex_search(prefix, qm, std::regex("^(?:" + af + R"()\s+)", std::regex::icase))) {
        return std::nullopt;
    }
    std::string payload = trim_ws(prefix.substr(static_cast<size_t>(qm.length(0))));
    auto nums = number_spans(payload);
    if (nums.size() != 1 || nums[0].start != 0 || !(1 <= nums[0].value && nums[0].value <= 16)) {
        return std::nullopt;
    }
    int count = nums[0].value;
    std::string tail = utf8_slice(payload, nums[0].end, Utf8Index::build(payload).cp_len());
    static const std::regex kTailRe(
        R"(\s*-\s*([a-z]+)\s+([a-z]+)\s+(?:can|could|may)\s+(?:an? |the )?([a-z]+)\s+([a-z]+))",
        std::regex::icase);
    std::smatch tm;
    if (!std::regex_match(tail, tm, kTailRe)) return std::nullopt;
    std::string unit = meaning_stem(tm[1].str());
    std::string out = meaning_stem(tm[2].str());
    std::string actor = meaning_stem(tm[3].str());
    std::string verb = meaning_stem(tm[4].str());
    if (!model.at("outcomes").contains(out) || !model.at("question").contains(verb) || unit == out) {
        return std::nullopt;
    }
    const auto &cw = concrete_words();
    if (!cw.concrete.count(actor) || kGeneric().count(actor) || kPolarity().count(actor)) {
        return std::nullopt;
    }

    static const std::regex kBodySplit(R"(\s*(?:[,;]\s*(?:and\s+)?|\band\b)\s*)", std::regex::icase);
    std::vector<std::string> parts;
    {
        std::sregex_token_iterator it(body.begin(), body.end(), kBodySplit, -1), end;
        for (; it != end; ++it) {
            std::string x = trim_ws(it->str());
            if (!x.empty()) parts.push_back(x);
        }
    }
    if (parts.size() != 3) return std::nullopt;

    json proofs = json::object();
    int size = 0;
    static const std::regex kNonAlphaSpace(R"([^A-Za-z\s])");
    static const std::regex kWord(R"([a-z]+)", std::regex::icase);
    static const std::regex kEachRe(
        R"((?:each|every)\s+([a-z]+)\s+(?:is|was)\s+([a-z]+)\s+(?:from|as)\s+([A-Z])\s+or\s+([A-Z]))");
    for (const auto &part : parts) {
        if (std::regex_search(part, kNonAlphaSpace)) return std::nullopt;
        std::vector<std::string> t;
        for (auto it = std::sregex_iterator(part.begin(), part.end(), kWord);
             it != std::sregex_iterator(); ++it) {
            t.push_back(meaning_stem((*it)[0].str()));
        }
        if (!t.empty() && (t[0] == "each" || t[0] == "every")) {
            std::smatch em;
            if (!std::regex_match(part, em, kEachRe) || meaning_stem(em[1].str()) != unit ||
                !model.at("select").contains(meaning_stem(em[2].str())) || em[3].str() == em[4].str() ||
                proofs.contains("assignment")) {
                return std::nullopt;
            }
            size = 2;
            proofs["assignment"] = {{"verb", em[2].str()},
                                    {"labels", json::array({em[3].str(), em[4].str()})},
                                    {"evidence", model.at("select").at(meaning_stem(em[2].str()))}};
        } else if (t.size() == 3 && model.at("repeat").contains(t[0]) && t[1] == "be" &&
                   model.at("permit").contains(t[2])) {
            if (proofs.contains("reuse")) return std::nullopt;
            json ev = model.at("repeat").at(t[0]);
            for (const auto &x : model.at("permit").at(t[2])) ev.push_back(x);
            proofs["reuse"] = {{"event", t[0]}, {"operator", t[2]}, {"evidence", ev}};
        } else {
            std::vector<std::string> w;
            for (const auto &u : t) {
                if (u != "a" && u != "an" && u != "the" && u != "their" && u != "it") w.push_back(u);
            }
            if (w.size() != 5 || !model.at("perturb").contains(w[0]) ||
                !model.at("ordering").contains(w[1]) || !model.at("produced").contains(w[2]) ||
                !model.at("effect").contains(w[3]) || w[4] != out || proofs.contains("order")) {
                return std::nullopt;
            }
            json ev = json::array({model.at("perturb").at(w[0])});
            for (const auto &x : model.at("produced").at(w[2])) ev.push_back(x);
            for (const auto &x : model.at("effect").at(w[3])) ev.push_back(x);
            proofs["order"] = {{"argument", w[1]}, {"output_type", out}, {"evidence", ev}};
        }
    }
    if (!(proofs.contains("assignment") && proofs.contains("reuse") && proofs.contains("order") &&
          proofs.size() == 3)) {
        return std::nullopt;
    }
    return std::make_pair(Dimensions(size, count),
                          json{{"kind", "teacher_certified_finite_assignment"},
                               {"scope", "whole conditional query"},
                               {"clauses", proofs}});
}

std::optional<std::pair<Dimensions, json>> finite_relations_lookup(const StoreGuard &store,
                                                                   const std::string &prompt) {
    if (prompt.find('-') == std::string::npos ||
        !std::regex_search(prompt, std::regex(R"(\bif\b)", std::regex::icase))) {
        return std::nullopt;
    }
    json k = {{"domain", "basic_math"},
              {"operation", "interpret_finite_assignment"},
              {"policy", "count-finite-assignment.v1"}};
    auto rec = store.lookup_execution(k);
    if (!rec || !rec->contains("program")) return std::nullopt;
    const auto &p = rec->at("program");
    if (!p.is_array() || p.size() != 2 ||
        p[0].get<std::string>() != "count-finite-assignment.v1") {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(p[1].get<std::string>(), 100000);
    auto rep = finite_relations_match(model, prompt);
    if (rep) {
        rep->second["rule_id"] = contract_id_str(k);
        rep->second["target_contract_id"] = contract_id_str(repeated_choices_contract());
    }
    return rep;
}

json finite_relations_admit(const StoreGuard &store, const json &model, const json &rows,
                            const json &negative) {
    auto gr = store.lookup_execution(repeated_choices_contract());
    if (!gr || !gr->value("numeric_qualified", false) ||
        gr->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "No certified ordered-power graph."}};
    }
    for (const char *k : {"permit", "produced", "repeat", "effect", "perturb", "outcomes",
                          "ordering", "question", "select"}) {
        if (!model.contains(k) || model[k].empty()) {
            return {{"decision", "withheld"}, {"reason", "Missing operator evidence."}};
        }
    }
    auto check_arr = [&](const json &arr) {
        for (const auto &r : arr) {
            auto out = finite_relations_match(model, r.at("prompt").get<std::string>());
            if (!out) continue;
            const auto &a = r.value("annotation", json::object());
            if (!r.value("qualified", false) || out->first.choices != a.value("choices", -1) ||
                out->first.slots != a.value("slots", -1)) {
                return false;
            }
        }
        return true;
    };
    if (!check_arr(rows) || !check_arr(negative)) {
        return {{"decision", "withheld"}, {"reason", "A source or scope boundary regressed."}};
    }
    size_t packed = 0;
    std::string b85 = encode_b85_zlib_json(model, &packed);
    json prog = json::array({"count-finite-assignment.v1", b85});
    json k = {{"domain", "basic_math"},
              {"operation", "interpret_finite_assignment"},
              {"policy", "count-finite-assignment.v1"}};
    auto prev = store.lookup_execution(k);
    if (prev && prev->value("program", json()) != prog) {
        return {{"decision", "withheld"}, {"reason", "Existing finite relation dictionary must be retained."}};
    }
    if (!prev) {
        std::set<std::string> ids;
        for (const char *rk : {"permit", "produced", "repeat", "effect"}) {
            for (auto &[_, ss] : model.at(rk).items()) {
                for (const auto &n : ss) ids.insert(n.get<std::string>());
            }
        }
        std::vector<std::string> idv(ids.begin(), ids.end());
        store.admit(k, prog,
                    {{"teacher_request_id", idv[0]},
                     {"native_checks", idv},
                     {"proof",
                      "Grounded order, equality, repetition, and selection predicates with complete clause coverage."}});
    }
    return {{"decision", prev ? "verified" : "admitted"}, {"packed_bytes", packed}};
}

json finite_teacher_grade_interventions(const json &spec, const fs::path &folder,
                                        const TeacherClient &tc) {
    fs::create_directories(folder);
    std::map<std::string, std::pair<std::string, json>> answers;
    for (auto &[digest, req] : spec.at("requests").items()) {
        answers[digest] = tc.call_structured(folder, digest, req.at(0).get<std::string>(),
                                             req.at(1).get<std::string>(), req.at(2));
    }
    json certified = json::object();
    for (auto &[role, terms] : spec.at("alternatives").items()) {
        certified[role] = json::object();
        for (auto &[word, choices] : terms.items()) {
            for (const auto &tests : choices) {
                bool ok = true;
                std::vector<std::string> ids;
                std::set<std::string> seen;
                for (const auto &t : tests) {
                    std::string dk = t.at(0).get<std::string>();
                    std::string field = t.at(1).get<std::string>();
                    const json &val = t.at(2);
                    const auto &[rid, ans] = answers.at(dk);
                    if (!ans.contains(field) || ans.at(field) != val) {
                        ok = false;
                        break;
                    }
                    if (seen.insert(rid).second) ids.push_back(rid);
                }
                if (ok) {
                    certified[role][word] = ids;
                    break;
                }
            }
        }
    }
    return certified;
}

json finite_teacher_teach(const StoreGuard &store, const json &rows, const json &calibration,
                          const TeacherClient &tc) {
    json fk = {{"domain", "basic_math"},
               {"operation", "interpret_finite_assignment"},
               {"policy", "count-finite-assignment.v1"}};
    if (store.lookup_execution(fk)) {
        return {{"decision", "verified"}, {"reason", "A previously qualified finite-assignment reader is present."}};
    }
    auto g = store.lookup_execution(repeated_choices_contract());
    if (!g || !g->value("numeric_qualified", false) ||
        g->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "No verified execution target."}};
    }
    int qual = 0;
    bool has_enum = false;
    for (const auto &r : rows) {
        if (r.value("qualified", false)) {
            ++qual;
            if (!r.value("spans", json::object()).contains("choices") ||
                r["spans"]["choices"].is_null()) {
                has_enum = true;
            }
        }
    }
    if (qual < 4 || !has_enum) {
        return {{"decision", "withheld"},
                {"reason", "Requires independent ordered counting and enumeration experience."}};
    }
    json spec = read_json_file(find_scripts_data_dir() / "count-finite-semantics-v1.json");
    std::string id = sha256_hex(to_json_compact(tc.teacher_configuration()));
    fs::path folder = store.dir / "count-scope-evidence" / "count-finite-language.v1" / id;
    json certified = finite_teacher_grade_interventions(spec, folder, tc);
    fs::path lex_dir = store.dir / "count-scope-evidence" / "count-predicate-lexicon-v1" / id;
    json lex = fs::is_regular_file(lex_dir / "verified.json")
                   ? read_json_file(lex_dir / "verified.json")
                   : meaning_words_acquire(lex_dir, tc);
    json select = json::object();
    for (const auto &pr : lex.value("selection", json::array())) {
        select[meaning_stem(pr.at(0).get<std::string>())] = pr.at(1);
    }
    json model = finite_relations_build(
        rows, {{"cause", certified.at("produced")}},
        {{"different", certified.at("effect")},
         {"permit", certified.at("permit")},
         {"repeat", certified.at("repeat")}},
        select);
    json res = finite_relations_admit(store, model, rows, calibration);
    res["probes"] = spec.at("requests").size();
    json cw_j = json::object();
    for (auto &[k, v] : certified.items()) cw_j[k] = json_keys_or_elems(v);
    res["certified_words"] = cw_j;
    return res;
}

/* ============================================================================
 * 8. Sequence & Teacher (moc_count_sequence.py, moc_count_sequence_teacher.py)
 * ============================================================================ */

std::optional<std::pair<Dimensions, json>> sequence_read(const json &model,
                                                         const std::string &prompt) {
    if (Utf8Index::build(prompt).cp_len() > 515 || prompt.empty() || prompt.back() != '?') {
        return std::nullopt;
    }
    static const std::regex kSplit(R"([.;])");
    std::vector<std::string> body;
    {
        std::sregex_token_iterator it(prompt.begin(), prompt.end(), kSplit, -1), end;
        for (; it != end; ++it) {
            std::string s = ascii_tolower(rtrim_chars(trim_ws(it->str()), "?"));
            if (!s.empty()) body.push_back(s);
        }
    }
    if (body.size() != 4) return std::nullopt;
    const std::string &first = body[0], &clause = body[1], &rule = body[2], &query = body[3];

    auto val_of = [](const std::string &t) -> std::optional<int> {
        auto ns = number_spans(t);
        if (ns.size() == 1 && ns[0].start == 0 && ns[0].end == Utf8Index::build(t).cp_len()) {
            return ns[0].value;
        }
        return std::nullopt;
    };
    auto emitter_ok = [&](const std::string &t) -> bool {
        std::string r = meaning_stem(t);
        if (model.at("emit").contains(r)) return true;
        if (!t.empty() && t.back() == 'n' && model.at("emit").contains(t.substr(0, t.size() - 1))) {
            return true;
        }
        return false;
    };

    std::smatch gm;
    if (!std::regex_match(query, gm, std::regex(R"(how many (\w+) (?:can be (\w+)|are there))"))) {
        return std::nullopt;
    }
    std::string output = meaning_stem(gm[1].str());
    if (!model.at("sequence").contains(output) || (gm[2].matched && !emitter_ok(gm[2].str()))) {
        return std::nullopt;
    }
    std::smatch lm;
    if (!std::regex_search(first, lm, std::regex(R"(\b(\w+) of ([a-z0-9]+) ([a-z]+)\b)"))) {
        return std::nullopt;
    }
    if (meaning_stem(lm[1].str()) != output) return std::nullopt;
    auto s_opt = val_of(lm[2].str());
    std::string slot = scope_lemma(lm[3].str());
    if (!s_opt || !(*s_opt >= 1 && *s_opt <= 16)) return std::nullopt;
    int s = *s_opt;

    std::string left = trim_ws(first.substr(0, static_cast<size_t>(lm.position(0))));
    std::string right = trim_ws(first.substr(static_cast<size_t>(lm.position(0) + lm.length(0))));
    std::smatch am, cm;
    if (std::regex_match(left, am, std::regex(R"((?:a|an|the) ([a-z]+) ([a-z]+) (?:a|an|the))"))) {
        if (!concrete_words().concrete.count(meaning_stem(am[1].str())) || !emitter_ok(am[2].str())) {
            return std::nullopt;
        }
    } else if (std::regex_match(left, cm,
                                std::regex(R"((?:for (?:a|an) ([a-z]+), )?([a-z]+) (?:a|an|the))"))) {
        if (!model.at("verb").contains(cm[2].str()) ||
            (cm[1].matched && !cm[1].str().empty() && !model.at("background").contains(cm[1].str()))) {
            return std::nullopt;
        }
    } else {
        return std::nullopt;
    }

    json proof = {{"order", model.at("sequence").at(output)}, {"typed_position", slot}};
    int c = 0;
    if (!right.empty()) {
        std::smatch rm, asm_m, clm;
        if (!std::regex_match(right, rm, std::regex(R"(on (?:a|an|the) ([a-z]+) with ([a-z0-9]+) ([a-z]+))"))) {
            return std::nullopt;
        }
        if (!concrete_words().concrete.count(meaning_stem(rm[1].str()))) return std::nullopt;
        auto c_opt = val_of(rm[2].str());
        std::string option = scope_lemma(rm[3].str());
        if (!c_opt || !(*c_opt >= 2 && *c_opt <= 32)) return std::nullopt;
        c = *c_opt;
        if (!std::regex_match(clause, asm_m,
                              std::regex(R"(any ([a-z]+) can be ([a-z]+) (?:on|at|in) (?:each|every) ([a-z]+))"))) {
            return std::nullopt;
        }
        if (scope_lemma(asm_m[1].str()) != option || !model.at("use").contains(asm_m[2].str())) {
            return std::nullopt;
        }
        std::string dest = scope_lemma(asm_m[3].str());
        const auto &par = transparent_noun_parents();
        bool dest_ok = (slot == dest);
        if (!dest_ok) {
            auto pit = par.find(slot);
            if (pit != par.end() && std::find(pit->second.begin(), pit->second.end(), dest) != pit->second.end()) {
                dest_ok = true;
            }
        }
        if (!dest_ok) return std::nullopt;
        if (!std::regex_match(rule, clm, std::regex(R"(([a-z]+) (?:is|are) ([a-z]+))"))) {
            return std::nullopt;
        }
        if (!model.at("event").contains(clm[1].str()) || !model.at("permit").contains(clm[2].str())) {
            return std::nullopt;
        }
        proof["assignment"] = model.at("use").at(asm_m[2].str());
        proof["reuse"] = model.at("permit").at(clm[2].str());
        proof["event"] = model.at("event").at(clm[1].str());
        proof["typed_value"] = option;
        proof["recipient"] = dest;
    } else {
        std::smatch asm_m, clm;
        if (!std::regex_match(clause, asm_m, std::regex(R"((?:each|every) ([a-z]+) (?:is|was) ([a-z]+) to (.+))"))) {
            return std::nullopt;
        }
        if (scope_lemma(asm_m[1].str()) != slot || !model.at("set").contains(asm_m[2].str())) {
            return std::nullopt;
        }
        std::string rhs = asm_m[3].str();
        if (rhs.find(" or ") == std::string::npos) return std::nullopt;
        std::vector<std::string> names;
        static const std::regex kColSp(R"(\s*,\s*|\s+or\s+)");
        {
            std::sregex_token_iterator it(rhs.begin(), rhs.end(), kColSp, -1), end;
            for (; it != end; ++it) names.push_back(trim_ws(it->str()));
        }
        if (names.size() < 2 || names.size() > 32) return std::nullopt;
        const auto &palette = scene_colors();
        std::vector<uint32_t> ids;
        std::set<uint32_t> uniq;
        for (const auto &w : names) {
            if (!is_all_ascii_alpha(w)) return std::nullopt;
            auto it = palette.find(w);
            if (it == palette.end()) return std::nullopt;
            ids.push_back(it->second);
            uniq.insert(it->second);
        }
        if (uniq.size() != ids.size()) return std::nullopt;
        c = static_cast<int>(ids.size());
        if (!std::regex_match(rule, clm,
                              std::regex(R"((?:a |an |the )?(?:given |single )?([a-z]+) (?:can|may) ([a-z]+) (.+))"))) {
            return std::nullopt;
        }
        if ((clm[1].str() != "color" && clm[1].str() != "colour") ||
            !model.at("appear").contains(meaning_stem(clm[2].str())) ||
            !model.at("frequency").contains(clm[3].str())) {
            return std::nullopt;
        }
        proof["assignment"] = model.at("set").at(asm_m[2].str());
        proof["reuse"] = model.at("frequency").at(clm[3].str());
        proof["color_values"] = ids;
        proof["typed_value"] = clm[1].str();
        proof["color_source"] = "anpm.scene-color-binding.v1";
    }
    return std::make_pair(Dimensions(c, s),
                          json{{"kind", "teacher_certified_sequence_assignment"},
                               {"scope", "four complete sequence statements"},
                               {"clauses", proof}});
}

std::optional<std::pair<Dimensions, json>> sequence_lookup(const StoreGuard &store,
                                                           const std::string &prompt) {
    if (Utf8Index::build(prompt).cp_len() > 515 || prompt.empty() || prompt.back() != '?') {
        return std::nullopt;
    }
    int sep_cnt = 0;
    for (char c : prompt) {
        if (c == '.' || c == ';') ++sep_cnt;
    }
    if (sep_cnt != 3) return std::nullopt;
    json k = {{"domain", "basic_math"},
              {"operation", "count_typed_sequence_assignments"},
              {"policy", "count-observed-sequence.v1"}};
    auto rec = store.lookup_execution(k);
    if (!rec || !rec->contains("program")) return std::nullopt;
    const auto &p = rec->at("program");
    if (!p.is_array() || p.size() != 2 ||
        p[0].get<std::string>() != "count-observed-sequence.v1") {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(p[1].get<std::string>(), 100000);
    auto res = sequence_read(model, prompt);
    if (res) {
        res->second["rule_id"] = contract_id_str(k);
        res->second["target_contract_id"] = contract_id_str(repeated_choices_contract());
    }
    return res;
}

json sequence_teacher_teach(const StoreGuard &store, const json &rows, const json &calibration,
                            const TeacherClient &tc) {
    json sk = {{"domain", "basic_math"},
               {"operation", "count_typed_sequence_assignments"},
               {"policy", "count-observed-sequence.v1"}};
    json fk = {{"domain", "basic_math"},
               {"operation", "interpret_finite_assignment"},
               {"policy", "count-finite-assignment.v1"}};
    if (store.lookup_execution(sk)) {
        return {{"decision", "verified"}, {"reason", "Verified sequence reader already present."}};
    }
    auto target = store.lookup_execution(repeated_choices_contract());
    auto finite = store.lookup_execution(fk);
    if (!target || !target->value("numeric_qualified", false) ||
        target->value("graph", json()) != repeated_choices_graph() || !finite ||
        finite->value("program", json::array()).size() != 2) {
        return {{"decision", "withheld"},
                {"reason", "The arithmetic graph and elementary finite semantics are prerequisites."}};
    }
    json seq = json::object(), appear = json::object();
    static const std::regex kHeadRe(R"((\w+)\s+of\s*$)");
    static const std::regex kAgainRe(R"(\bcan (\w+) again\b)", std::regex::icase);
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        const auto &a = row.at("annotation");
        std::string order = a.value("ordered_evidence", "");
        for (const auto &sp : number_spans(order)) {
            std::string pre = utf8_slice(order, 0, sp.start);
            std::smatch hm;
            if (std::regex_search(pre, hm, kHeadRe) && sp.value == a.value("slots", -1)) {
                std::string st = meaning_stem(hm[1].str());
                if (!seq.contains(st)) seq[st] = row.at("label_id");
            }
        }
        std::string iev = a.value("independent_reuse_evidence", "");
        for (auto it = std::sregex_iterator(iev.begin(), iev.end(), kAgainRe);
             it != std::sregex_iterator(); ++it) {
            std::string st = meaning_stem((*it)[1].str());
            if (!appear.contains(st)) appear[st] = row.at("label_id");
        }
    }
    if (seq.empty() || appear.empty()) {
        return {{"decision", "withheld"}, {"reason", "No signed sequence or occurrence example."}};
    }
    std::string id = sha256_hex(to_json_compact(tc.teacher_configuration()));
    fs::path dir = store.dir / "count-scope-evidence";
    fs::path lex_dir = dir / "count-predicate-lexicon-v1" / id;
    json lex = fs::is_regular_file(lex_dir / "verified.json")
                   ? read_json_file(lex_dir / "verified.json")
                   : meaning_words_acquire(lex_dir, tc);
    json use = json::object();
    static const std::regex kUseRe(R"((?:can|may) be (\w+) again)");
    for (const auto &pr : lex.value("repeat", json::array())) {
        std::string phrase = pr.at(0).get<std::string>();
        std::smatch um;
        if (std::regex_match(phrase, um, kUseRe)) use[um[1].str()] = pr.at(1);
    }
    json spec = read_json_file(find_scripts_data_dir() / "count-sequence-semantics-v1.json");
    json ops = finite_teacher_grade_interventions(spec, dir / "count-sequence-language.v1" / id, tc);
    json fin_data = decode_b85_zlib_json(finite->at("program").at(1).get<std::string>(), 100000);
    json emit = json::object();
    for (auto &[w, v] : fin_data.at("question").items()) {
        if (concrete_words().action.count(w)) emit[w] = v;
    }
    json model = ops;
    model["sequence"] = seq;
    model["appear"] = appear;
    model["use"] = use;
    model["emit"] = emit;
    for (auto &[_, v] : model.items()) {
        if (v.empty()) {
            return {{"decision", "withheld"}, {"reason", "A required semantic relation has no native proof."}};
        }
    }
    auto check_arr = [&](const json &arr) {
        for (const auto &ex : arr) {
            auto rt = sequence_read(model, ex.at("prompt").get<std::string>());
            if (!rt) continue;
            const auto &a = ex.value("annotation", json::object());
            if (!ex.value("qualified", false) || rt->first.choices != a.value("choices", -1) ||
                rt->first.slots != a.value("slots", -1)) {
                return false;
            }
        }
        return true;
    };
    if (!check_arr(rows) || !check_arr(calibration)) {
        return {{"decision", "withheld"}, {"reason", "An existing source or calibration case regressed."}};
    }
    size_t packed = 0;
    std::string b85 = encode_b85_zlib_json(model, &packed);
    std::set<std::string> ids;
    for (auto &[_, grp] : ops.items()) {
        for (auto &[__, ev] : grp.items()) {
            for (const auto &x : ev) ids.insert(x.get<std::string>());
        }
    }
    std::vector<std::string> idv(ids.begin(), ids.end());
    store.admit(sk, json::array({"count-observed-sequence.v1", b85}),
                {{"teacher_request_id", idv[0]},
                 {"native_checks", idv},
                 {"proof",
                  "Full sequence, universal assignment and permission checked with distinct numeric and violating examples."}});
    return {{"decision", "admitted"},
            {"native_probes", spec.at("requests").size()},
            {"packed_bytes", packed}};
}

/* ============================================================================
 * 9. Narratives & Teacher (moc_count_narratives.py, moc_count_narrative_teacher.py)
 * ============================================================================ */

json narratives_compile_model(const json &stories) {
    json sources = json::array();
    for (const auto &rec : stories) {
        if (!rec.value("qualified", false)) continue;
        std::string q = rec.at("free").get<std::string>();
        int c = rec.at("choices").get<int>(), s = rec.at("slots").get<int>();
        const auto &checks = rec.at("checks");
        if (c == s || checks.size() != 4) continue;
        bool bad = false, has_pow = false;
        std::string checksum;
        u128 expected_pow = ipow128(c, s);
        for (const auto &t : checks) {
            if (t.at("actual") != t.at("expected") || t.value("id", "").empty()) {
                bad = true;
                break;
            }
            if (t.at("expected").is_number_integer() &&
                static_cast<u128>(std::max<int64_t>(0, t.at("expected").get<int64_t>())) == expected_pow) {
                has_pow = true;
            }
            if (t.value("prompt", "") == q && checksum.empty()) checksum = t.at("id").get<std::string>();
        }
        if (bad || !has_pow || checksum.empty()) continue;
        auto src = narr_parts(q);
        if (src.empty()) continue;
        std::vector<std::string> base;
        bool has_c = false, has_s = false;
        for (const auto &v : src) {
            std::string pt = narr_pattern(v, c, s);
            if (pt.find("$c") != std::string::npos) has_c = true;
            if (pt.find("$s") != std::string::npos) has_s = true;
            base.push_back(std::move(pt));
        }
        if (!has_c || !has_s) continue;
        std::string anti = rec.at("restricted").get<std::string>();
        if (anti.size() > q.size() + 20) continue;
        bool alias_ok = false;
        for (const auto &[left, right] :
             std::vector<std::pair<std::string, std::string>>{{"cannot", "can"}, {"may not", "may"}}) {
            size_t p = anti.find(left);
            if (p != std::string::npos) {
                std::string rep = anti.substr(0, p) + right + anti.substr(p + left.size());
                if (rep == q) {
                    alias_ok = true;
                    break;
                }
            }
        }
        if (!alias_ok) continue;
        sources.push_back(json::array({base, checksum}));
    }
    return {{"sources", sources}};
}

json narratives_atom_patterns(const json &rows, const json &atoms) {
    std::set<std::string> labels = {"value", "option", "choice"};
    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        const auto &nms = r.value("names", json::object());
        for (const char *k : {"choices_noun", "slots_noun"}) {
            std::string w = nms.value(k, "");
            if (is_all_ascii_alpha(w)) labels.insert(scope_lemma(w));
        }
    }
    static const std::regex kBan1(
        R"(\b(?:and|or|but|so|whether|when|if|except|anywhere|only|at|every|freely again at|sometimes)\b|[,:;!?])");
    static const std::regex kBan2(R"(\b(?:over|under|between|before|after|until|other|unlimited supply)\b|#)");
    static const std::set<std::string> kRepWords = {"repeat", "repetition", "recur",
                                                    "again",  "reused",     "reusing"};
    json terms = json::object();
    if (!atoms.is_object()) return terms;
    for (auto &[kind, probes] : atoms.items()) {
        for (const auto &item : probes) {
            if (!item.value("admitted", false) || item.value("checks", json::array()).size() != 2) {
                continue;
            }
            std::string expr = utf8_casefold(item.at("phrase").get<std::string>());
            std::string q = narr_normalize(expr);
            auto ws = split_ws(q);
            if (ws.size() < 2 || ws.size() > 12 || std::regex_search(q, kBan1)) continue;
            if (std::regex_search(q, kBan2) && !ends_with(q, "more than #1")) continue;
            std::string group;
            if (kind == "ordered") {
                if (!(ws[0] == "order" && ws.size() <= 3)) continue;
                group = "order";
            } else {
                bool has_rep = ends_with(q, "more than #1");
                for (const auto &w : ws) {
                    if (kRepWords.count(w)) has_rep = true;
                }
                if (!has_rep) continue;
                std::set<std::string> targets;
                for (const auto &w : ws) {
                    if (labels.count(w)) targets.insert(w);
                }
                if (targets.size() > 1) continue;
                if (!targets.empty()) {
                    std::string t = *targets.begin();
                    group = (t == "value" || t == "choice" || t == "option") ? "reuse" : ("reuse/" + t);
                } else {
                    bool has_rr = std::any_of(ws.begin(), ws.end(), [](const std::string &w) {
                        return w == "repeat" || w == "repetition";
                    });
                    if (has_rr && ws.size() <= 4) group = "reuse";
                    else continue;
                }
            }
            terms[group][q] = json::array({expr, item.at("checks").back().at("teacher")});
        }
    }
    return terms;
}

std::optional<std::pair<Dimensions, json>> narratives_read(const json &model,
                                                           const std::string &prompt) {
    auto atoms = narr_parts(prompt);
    if (atoms.empty()) return std::nullopt;
    for (const auto &src : model.value("sources", json::array())) {
        auto proof = src.at(0).get<std::vector<std::string>>();
        std::string sid = src.at(1).get<std::string>();
        if (proof.size() != atoms.size()) continue;
        std::map<std::string, int> qbound;
        if (!narr_matches(proof.back(), atoms.back(), {}, qbound)) continue;
        std::vector<std::map<std::string, int>> answers;
        std::vector<bool> used(proof.size() - 1, false);
        std::function<void(size_t, const std::map<std::string, int> &)> walk =
            [&](size_t i, const std::map<std::string, int> &b) {
                if (i == atoms.size() - 1) {
                    if (b.count("$c") && b.count("$s") && b.size() == 2) answers.push_back(b);
                    return;
                }
                for (size_t j = 0; j < used.size(); ++j) {
                    if (used[j]) continue;
                    std::map<std::string, int> add;
                    if (narr_matches(proof[j], atoms[i], b, add)) {
                        used[j] = true;
                        walk(i + 1, add);
                        used[j] = false;
                    }
                }
            };
        walk(0, qbound);
        if (!answers.empty()) {
            std::set<std::pair<int, int>> uniq;
            for (const auto &b : answers) uniq.emplace(b.at("$c"), b.at("$s"));
            if (uniq.size() == 1) {
                auto [c, s] = *uniq.begin();
                return std::make_pair(Dimensions(c, s),
                                      json{{"kind", "teacher_checked_story_atoms"},
                                           {"full_clause_count", static_cast<int>(atoms.size())},
                                           {"source", sid}});
            }
        }
    }
    return std::nullopt;
}

std::vector<std::pair<std::string, std::pair<std::string, std::string>>> narratives_variants(
    const json &model, const std::string &prompt) {
    std::vector<std::pair<std::string, std::pair<std::string, std::string>>> out;
    if (narr_parts(prompt).empty()) return out;
    static const std::regex kDelim(R"([,.;?!]|\band\b|\bbut\b)", std::regex::icase);
    struct Chg {
        size_t a, b;
        std::string repl, old_id, new_id;
    };
    std::vector<Chg> changes;
    size_t offset = 0;
    for (auto it = std::sregex_iterator(prompt.begin(), prompt.end(), kDelim);
         it != std::sregex_iterator(); ++it) {
        size_t start = offset;
        size_t end = static_cast<size_t>(it->position(0));
        offset = end + static_cast<size_t>(it->length(0));
        std::string clause = prompt.substr(start, end - start);
        std::string q = narr_normalize(clause);
        json atoms_obj = model.value("atoms", json::object());
        for (auto &[_, terms] : atoms_obj.items()) {
            if (!terms.contains(q)) continue;
            std::string old_id = terms.at(q).at(1).get<std::string>();
            for (auto &[k, pair] : terms.items()) {
                if (k == q) continue;
                std::string surface = pair.at(0).get<std::string>();
                std::string proof = pair.at(1).get<std::string>();
                size_t lws = 0;
                while (lws < clause.size() && is_ascii_space(clause[lws])) ++lws;
                size_t rws = clause.size();
                while (rws > lws && is_ascii_space(clause[rws - 1])) --rws;
                std::string repl = clause.substr(0, lws) + surface + clause.substr(rws);
                changes.push_back({start, end, repl, old_id, proof});
            }
        }
    }
    for (size_t i = 0; i < std::min<size_t>(12, changes.size()); ++i) {
        const auto &c = changes[i];
        out.emplace_back(prompt.substr(0, c.a) + c.repl + prompt.substr(c.b),
                         std::make_pair(c.old_id, c.new_id));
    }
    return out;
}

std::optional<std::pair<Dimensions, json>> narratives_lookup(
    const StoreGuard &store, const std::string &prompt, const std::optional<json> &scope_model) {
    if (Utf8Index::build(prompt).cp_len() > 650 || prompt.empty() || prompt.back() != '?') {
        return std::nullopt;
    }
    json k = {{"domain", "basic_math"},
              {"operation", "compose_narrated_count"},
              {"policy", "count-narrative-clauses.v1"}};
    auto rec = store.lookup_execution(k);
    if (!rec || !rec->contains("program")) return std::nullopt;
    const auto &p = rec->at("program");
    if (!p.is_array() || p.size() != 2 ||
        p[0].get<std::string>() != "count-narrative-clauses.v1") {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(p[1].get<std::string>(), 100000);
    auto result = narratives_read(model, prompt);
    if (!result && scope_model) {
        std::map<std::pair<int, int>, std::pair<Dimensions, json>> options;
        for (const auto &[alt, receipts] : narratives_variants(model, prompt)) {
            auto hit = narratives_read(model, alt);
            if (!hit) hit = scope_model_predict(*scope_model, alt);
            if (hit) {
                options[{hit->first.choices, hit->first.slots}] = {
                    hit->first,
                    json{{"kind", "teacher_signed_predicate_substitution"},
                         {"native_checks", json::array({receipts.first, receipts.second})},
                         {"upstream_rule", hit->second.value("kind", "")},
                         {"verified_reading", alt}}};
            }
        }
        if (options.size() == 1) result = options.begin()->second;
    }
    if (result) {
        result->second["rule_id"] = contract_id_str(k);
        result->second["target_contract_id"] = contract_id_str(repeated_choices_contract());
    }
    return result;
}

json narratives_admit(const StoreGuard &store, const json &stories, const json &controls,
                      const json &rows, const json &atoms) {
    auto cur = store.lookup_execution(repeated_choices_contract());
    if (!cur || !cur->value("numeric_qualified", false) ||
        cur->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "No verified arithmetic target."}};
    }
    json model = narratives_compile_model(stories);
    model["atoms"] = narratives_atom_patterns(rows, atoms);
    bool has_atoms = false;
    for (auto &[_, t] : model["atoms"].items()) {
        if (t.size() > 1) has_atoms = true;
    }
    if (model["sources"].empty() && !has_atoms) {
        return {{"decision", "withheld"}, {"reason", "No signed, numerically grounded stories."}};
    }
    for (const auto &prompt : controls) {
        if (narratives_read(model, prompt.get<std::string>())) {
            return {{"decision", "withheld"},
                    {"reason", "A rejected scope entered a source clause cover."}};
        }
    }
    size_t packed = 0;
    std::string b85 = encode_b85_zlib_json(model, &packed);
    json prog = json::array({"count-narrative-clauses.v1", b85});
    json k = {{"domain", "basic_math"},
              {"operation", "compose_narrated_count"},
              {"policy", "count-narrative-clauses.v1"}};
    auto prior = store.lookup_execution(k);
    if (prior && prior->value("program", json()) != prog) {
        return {{"decision", "withheld"}, {"reason", "Serving generation differs."}};
    }
    if (!prior) {
        std::string tid;
        if (!model["sources"].empty()) tid = model["sources"][0][1].get<std::string>();
        else {
            for (auto &[_, t] : model["atoms"].items()) {
                for (auto &[__, v] : t.items()) {
                    tid = v.at(1).get<std::string>();
                    break;
                }
                if (!tid.empty()) break;
            }
        }
        store.admit(k, prog,
                    {{"teacher_request_id", tid},
                     {"proof", "Numerical and no-reuse counterfactuals; complete clause preservation."}});
    }
    return {{"decision", prior ? "verified" : "admitted"},
            {"packed_bytes", packed},
            {"sources", model["sources"].size()}};
}

std::optional<std::string> narrative_reverse_permission(const std::string &question) {
    static const std::regex kPerm(
        R"(\b(?:the |a )?same [\w-]+ (can|may)\b|\b[\w-]+ (can|may) (?:(?:be )?\w+ )?(?:again|repeat|recur|reappear)\b)",
        std::regex::icase);
    std::vector<std::smatch> cands;
    for (auto it = std::sregex_iterator(question.begin(), question.end(), kPerm);
         it != std::sregex_iterator(); ++it) {
        cands.push_back(*it);
    }
    if (cands.size() != 1) return std::nullopt;
    const auto &hit = cands[0];
    size_t g = hit[1].matched ? 1 : 2;
    size_t st = static_cast<size_t>(hit.position(g));
    size_t en = st + static_cast<size_t>(hit.length(g));
    std::string opp = (ascii_tolower(question.substr(st, en - st)) == "can") ? "cannot" : "may not";
    return question.substr(0, st) + opp + question.substr(en);
}

json narrative_teacher_teach(const StoreGuard &store, const json &rows, const json &calibration,
                             const TeacherClient &tc) {
    json nk = {{"domain", "basic_math"},
               {"operation", "compose_narrated_count"},
               {"policy", "count-narrative-clauses.v1"}};
    json sk = {{"domain", "basic_math"},
               {"operation", "count_typed_sequence_assignments"},
               {"policy", "count-observed-sequence.v1"}};
    if (store.lookup_execution(nk)) {
        return {{"decision", "verified"}, {"reason", "Previously admitted narrative reader."}};
    }
    int qcnt = 0;
    for (const auto &r : rows) {
        if (r.value("qualified", false)) ++qcnt;
    }
    if (!store.lookup_execution(sk) || qcnt < 4) {
        return {{"decision", "withheld"},
                {"reason", "Insufficient prior verified counting and sequence evidence."}};
    }
    json teacher = tc.teacher_configuration();
    std::string id = sha256_hex(to_json_compact(teacher));
    fs::path folder = store.dir / "count-scope-evidence" / "count-narrative-learner.v1" / id;
    static const std::vector<std::tuple<std::string, int, int>> kSettings = {
        {"a toy that records the child's button taps", 4, 3},
        {"making a PIN for a locker using a limited keypad", 5, 2},
        {"a light that can flash several different colors", 3, 4},
        {"a box that needs a short password to open", 6, 3},
        {"a little musical instrument playing notes in sequence", 4, 2},
        {"a printer writing symbols on a ticket", 3, 2},
        {"a raffle machine that returns each drawn label", 5, 3},
        {"a board game with a panel of keys", 6, 2}};
    static const std::string kAuthor =
        "You write English elementary math word problems. Return just one short stand-alone story problem ending in a question mark. Use ordinary language. Do not include its solution, labels, formatting, hints or commentary. Use digit numerals for the two given quantities.";
    static const std::string kSolve =
        "Solve for the total number of possible complete records. Return -1 if no unique answer follows.";
    static const std::string kOpp =
        "Solve this problem literally. Give the integer count or -1 if the result cannot be determined.";

    json stories = json::array();
    for (size_t j = 0; j < kSettings.size(); ++j) {
        const auto &[topic, c, s] = kSettings[j];
        fs::path sdir = folder / "authored" / std::to_string(j);
        fs::create_directories(sdir);
        std::string brief = "Write an original question about " + topic + ". There are " +
                            std::to_string(c) + " possible values. The record has length " +
                            std::to_string(s) +
                            ". The same choice can recur freely, and order counts. Ask how many distinct complete records are possible. Express the conditions through the story.";
        fs::path wf = sdir / "write.json";
        json v;
        if (fs::is_regular_file(wf)) {
            json row = read_json_file(wf);
            if (row.value("instruction", "") != kAuthor || row.value("prompt", "") != brief) {
                throw ValueError("Cached arithmetic story belongs to another lesson.");
            }
            v = row.at("native");
        } else {
            v = tc.ask_native(brief, 1024, teacher_messages(kAuthor, brief));
            save_json_atomic(wf, {{"instruction", kAuthor}, {"prompt", brief}, {"native", v}});
        }
        std::string text = trim_ws(v.value("answer", ""));
        auto anti = narrative_reverse_permission(text);
        if (v.value("finish_reason", "") != "eos" || v.value("id", "").empty() || !anti) continue;
        auto ns = number_spans(text);
        std::vector<std::tuple<std::string, std::string, std::string, u128>> changed;
        bool ok_spans = true;
        for (const auto &[tag, n] : std::vector<std::pair<std::string, int>>{{"choices", c}, {"slots", s}}) {
            std::vector<NumberSpan> sp;
            for (const auto &a : ns) {
                if (a.value == n) sp.push_back(a);
            }
            if (sp.size() != 1) {
                ok_spans = false;
                break;
            }
            int val = 2;
            for (int cand = 2; cand < 8; ++cand) {
                if (cand != c && cand != s) {
                    val = cand;
                    break;
                }
            }
            std::string rep = utf8_replace_span(text, sp[0].start, sp[0].end, std::to_string(val));
            changed.emplace_back(tag, kSolve, rep, (tag == "choices") ? ipow128(val, s) : ipow128(c, val));
        }
        if (!ok_spans) continue;
        std::vector<std::tuple<std::string, std::string, std::string, u128>> all_c;
        all_c.emplace_back("solve", kSolve, text, ipow128(c, s));
        for (const auto &ch : changed) all_c.push_back(ch);
        all_c.emplace_back("minimal-opposite", kOpp, *anti, iperm128(c, s));
        json checks = json::array();
        bool all_ok = true;
        for (const auto &[nm, inst, q, truth] : all_c) {
            auto [uid, out] =
                tc.call_structured(sdir, nm, inst, q, json_schema_obj({{"count", {{"type", "integer"}}}}));
            int64_t act = out.value("count", -1LL);
            if (act < 0 || static_cast<u128>(act) != truth) all_ok = false;
            checks.push_back(
                {{"prompt", q}, {"id", uid}, {"expected", u128_to_json(truth)}, {"actual", act}});
        }
        stories.push_back({{"free", text},
                           {"restricted", *anti},
                           {"choices", c},
                           {"slots", s},
                           {"checks", checks},
                           {"qualified", all_ok}});
    }

    // review_atoms
    std::map<std::string, std::map<std::string, std::string>> proposals;
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        std::string p_low = utf8_casefold(row.at("prompt").get<std::string>());
        for (const char *kind : {"independent_reuse", "ordered"}) {
            std::string phr = rtrim_chars(
                trim_ws(row.at("annotation").value(std::string(kind) + "_evidence", "")), ".?!,");
            size_t wc = split_ws(phr).size();
            if (3 <= wc && wc <= 12 && p_low.find(utf8_casefold(phr)) != std::string::npos) {
                proposals[kind][phr] = row.at("label_id").get<std::string>();
            }
        }
    }
    static const std::regex kFragSp(R"(\s*(?:[.,?!]|\band\b|\bbut\b)\s*)", std::regex::icase);
    static const std::regex kSameModal(R"(\bsame .+ \b(?:can|may)\b)", std::regex::icase);
    static const std::regex kOrderW(R"(\border\b)", std::regex::icase);
    for (const auto &rec : stories) {
        if (!rec.value("qualified", false)) continue;
        std::string fr = rec.at("free").get<std::string>();
        std::string cid = rec.at("checks").at(0).at("id").get<std::string>();
        std::sregex_token_iterator it(fr.begin(), fr.end(), kFragSp, -1), end;
        for (; it != end; ++it) {
            std::string frag = it->str();
            if (std::regex_search(frag, kSameModal)) proposals["independent_reuse"][frag] = cid;
            if (std::regex_search(frag, kOrderW)) proposals["ordered"][frag] = cid;
        }
    }
    fs::path adir = folder / "atoms";
    fs::create_directories(adir);
    static const std::map<std::string, std::vector<std::tuple<std::string, std::string, bool>>> kProbes = {
        {"independent_reuse",
         {{"Suppose there are enough places. Under just the quoted rule, can the *same value* be chosen again after it has appeared already? If the sentence does not establish this permission answer false.",
           "permitted", true},
          {"Does the quoted rule establish a finite-use upper bound (for example \"at most once\" or \"at most twice\"), require different alternatives or exclude immediate repetitions? Answer true whenever such a limitation is present.",
           "restricted", false}}},
        {"ordered",
         {{"In the stated counting convention, must exchanging the first and last unequal entries change the identity of a result? Answer false if unstated.",
           "distinguishes", true},
          {"According to the quoted sentence would the two arrangements A-B-A and A-A-B *always count as a single outcome merely because they contain the same values*? Answer true if so.",
           "same", false}}}};
    json atoms = json::object();
    for (const auto &[kind, terms] : proposals) {
        json arr = json::array();
        for (const auto &[phrase, src] : terms) {
            if (phrase.empty() || phrase.size() > 140) continue;
            std::string dig = sha256_hex(kind + phrase).substr(0, 20);
            json checks = json::array();
            bool adm = true;
            const auto &plist = kProbes.at(kind);
            for (size_t i = 0; i < plist.size(); ++i) {
                const auto &[inst, field, truth] = plist[i];
                auto [uid, row] = tc.call_structured(
                    adir, dig + "-" + std::to_string(i), "Decide from the statement itself.",
                    inst + "\nStatement: " + phrase, json_schema_obj({{field, {{"type", "boolean"}}}}));
                bool got = row.value(field, !truth);
                if (got != truth) adm = false;
                checks.push_back({{"teacher", uid}, {"expected", truth}, {"got", got}});
            }
            arr.push_back({{"phrase", phrase}, {"source", src}, {"checks", checks}, {"admitted", adm}});
        }
        atoms[kind] = arr;
    }

    json controls = json::array();
    for (const auto &r : rows) {
        if (!r.value("qualified", false)) controls.push_back(r.at("prompt"));
    }
    for (const auto &r : calibration) {
        if (!r.value("qualified", false)) controls.push_back(r.at("prompt"));
    }
    return narratives_admit(store, stories, controls, rows, atoms);
}

} // namespace anpm::counting

/* ============================================================================
 * C ABI Exports (Meaning, Code Domain, Correspondence, Equivalence,
 *                Sequence, Finite Relations, Narratives, Constructors)
 * ============================================================================ */

extern "C" {

int anpm_count_meaning_eval(const char *req_json, anpm_count_teacher_cb teacher_cb, void *ctx,
                            char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        std::string action = req.value("action", "inspect");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "stem") {
            json res = {{"stem", meaning_stem(req.at("word").get<std::string>())}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "tokenize") {
            json arr = json::array();
            for (const auto &t : meaning_tokenize(req.at("text").get<std::string>())) {
                arr.push_back({{"text", t.text}, {"start", t.start}, {"end", t.end}});
            }
            if (json_out) *json_out = dup_string(arr.dump());
            return 1;
        }
        if (action == "build") {
            json res = meaning_build(req.value("rows", json::array()),
                                     req.value("hints", json::array()),
                                     req.value("lexicon", json::object()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "inspect") {
            auto [dims, receipt] = meaning_inspect(req.at("model"), req.at("prompt").get<std::string>());
            json res = {{"choices", dims ? json(dims->choices) : json(nullptr)},
                        {"slots", dims ? json(dims->slots) : json(nullptr)},
                        {"receipt", receipt}};
            if (json_out) *json_out = dup_string(res.dump());
            return dims ? 1 : 0;
        }
        if (action == "curriculum_qualification") {
            fs::path folder = req.value("folder", "").empty()
                                  ? fs::path()
                                  : fs::path(req.at("folder").get<std::string>());
            auto [rows, receipt] = meaning_curriculum_qualification(
                folder, req.at("choices").get<int>(), req.at("slots").get<int>(),
                req.value("topic", "fixture"), tc);
            if (json_out) *json_out = dup_string(json{{"rows", rows}, {"receipt", receipt}}.dump());
            return 1;
        }
        if (action == "curriculum_acquire") {
            json res = meaning_curriculum_acquire(fs::path(req.at("folder").get<std::string>()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "words_acquire") {
            json res = meaning_words_acquire(fs::path(req.at("folder").get<std::string>()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "words_countercheck") {
            json res = meaning_words_countercheck(fs::path(req.at("folder").get<std::string>()),
                                                  req.value("rows", json::array()),
                                                  req.value("lexicon", json::object()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "examples_train") {
            json res = meaning_examples_train(fs::path(req.at("folder").get<std::string>()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown meaning action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_code_domain_eval(const char *store_path, const char *req_json,
                                anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "set_population") {
            auto hit = code_domain_set_population(req.at("prompt").get<std::string>(),
                                                  req.value("knowledge", json::object()));
            if (!hit) return 0;
            json res = {{"start", hit->start},
                        {"end", hit->end},
                        {"members", hit->members},
                        {"kind", hit->kind}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "read") {
            auto hit = code_domain_read(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = code_domain_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "refresh") {
            json res = code_domain_refresh(store, req.value("rows", json::array()),
                                           req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "acquire") {
            if (json_out) *json_out = dup_string(code_domain_acquire(store, tc).dump());
            return 1;
        }
        if (action == "additional_types") {
            if (json_out) *json_out = dup_string(code_domain_additional_types(store, tc).dump());
            return 1;
        }
        if (action == "scope_memberships") {
            if (json_out) *json_out = dup_string(code_domain_scope_memberships(store, tc).dump());
            return 1;
        }
        if (action == "resolve_width_probe") {
            if (json_out) *json_out = dup_string(code_domain_resolve_width_probe(store, tc).dump());
            return 1;
        }
        throw ValueError("Unknown code_domain action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_correspondence_check(const char *store_path, const char *req_json,
                                    anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "contract") {
            NumberSpan sp = NumberSpan::from_json(req.at("slot"));
            json c = correspondence_contract(req.at("prompt").get<std::string>(), sp);
            if (json_out) *json_out = dup_string(c.dump());
            return 1;
        }
        if (action == "reply") {
            auto [res, sel] = correspondence_reply(req.at("source").get<std::string>(),
                                                   req.at("binding"),
                                                   req.at("text").get<std::string>());
            if (!res) return 0;
            if (json_out) *json_out = dup_string(json{{"resolved", *res}, {"handoff", *sel}}.dump());
            return 1;
        }
        if (action == "missing") {
            json run = json::object();
            correspondence_missing(req.at("binding"), run);
            if (json_out) *json_out = dup_string(run.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = correspondence_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) *json_out = dup_string(hit->dump());
            return 1;
        }
        if (action == "handle") {
            json run = json::object();
            if (!correspondence_handle(store, req.at("prompt").get<std::string>(), run)) return 0;
            if (json_out) *json_out = dup_string(run.dump());
            return 1;
        }
        if (action == "teach") {
            json res = correspondence_teach(store, req.at("item"), req.at("row"), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown correspondence action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_equivalence_check(const char *store_path, const char *req_json,
                                 anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "key") {
            if (json_out) *json_out = dup_string(equivalence_key(req.at("prompt").get<std::string>()).dump());
            return 1;
        }
        if (action == "reply") {
            auto [res, sel] = equivalence_reply(req.at("source").get<std::string>(),
                                                req.at("binding"),
                                                req.at("text").get<std::string>());
            if (!res) return 0;
            if (json_out) *json_out = dup_string(json{{"resolved", *res}, {"handoff", *sel}}.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = equivalence_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) *json_out = dup_string(hit->dump());
            return 1;
        }
        if (action == "handle") {
            std::optional<json> sel;
            if (req.contains("selected") && req["selected"].is_object()) sel = req["selected"];
            json run = json::object();
            if (!equivalence_handle(store, req.at("prompt").get<std::string>(), sel, run)) return 0;
            if (json_out) *json_out = dup_string(run.dump());
            return 1;
        }
        if (action == "teach") {
            json res = equivalence_teach(store, req.at("item"), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown equivalence action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_sequence_eval(const char *store_path, const char *req_json,
                             anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "read") {
            auto hit = sequence_read(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"evidence", hit->second}}
                                           .dump());
            }
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = sequence_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"evidence", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "teach") {
            json res = sequence_teacher_teach(store, req.value("rows", json::array()),
                                              req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown sequence action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_finite_relation_eval(const char *store_path, const char *req_json,
                                    anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "build") {
            json res = finite_relations_build(req.value("rows", json::array()),
                                              req.value("change", json::object()),
                                              req.value("relations", json::object()),
                                              req.value("selection", json::object()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "match") {
            auto hit = finite_relations_match(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"evidence", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "grade_interventions") {
            json res = finite_teacher_grade_interventions(
                req.at("spec"), fs::path(req.at("folder").get<std::string>()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = finite_relations_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"evidence", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "admit") {
            json res = finite_relations_admit(store, req.at("model"), req.value("rows", json::array()),
                                              req.value("negative", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "teach") {
            json res = finite_teacher_teach(store, req.value("rows", json::array()),
                                            req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown finite_relation action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_narrative_eval(const char *store_path, const char *req_json,
                              anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "compile_model") {
            if (json_out) *json_out = dup_string(narratives_compile_model(req.at("stories")).dump());
            return 1;
        }
        if (action == "atom_patterns") {
            if (json_out) {
                *json_out = dup_string(
                    narratives_atom_patterns(req.value("rows", json::array()),
                                             req.value("atoms", json::object()))
                        .dump());
            }
            return 1;
        }
        if (action == "read") {
            auto hit = narratives_read(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"evidence", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "variants") {
            auto vs = narratives_variants(req.at("model"), req.at("prompt").get<std::string>());
            json arr = json::array();
            for (const auto &[alt, ids] : vs) {
                arr.push_back({{"prompt", alt}, {"receipts", json::array({ids.first, ids.second})}});
            }
            if (json_out) *json_out = dup_string(arr.dump());
            return 1;
        }
        if (action == "reverse_permission") {
            auto r = narrative_reverse_permission(req.at("prompt").get<std::string>());
            if (!r) return 0;
            if (json_out) *json_out = dup_string(json{{"reversed", *r}}.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            std::optional<json> sm;
            if (req.contains("scope_model") && req["scope_model"].is_object()) sm = req["scope_model"];
            auto hit = narratives_lookup(store, req.at("prompt").get<std::string>(), sm);
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"evidence", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "admit") {
            json res = narratives_admit(store, req.value("stories", json::array()),
                                        req.value("controls", json::array()),
                                        req.value("rows", json::array()),
                                        req.value("atoms", json::object()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "teach") {
            json res = narrative_teacher_teach(store, req.value("rows", json::array()),
                                               req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown narrative action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_constructors_eval(const char *store_path, const char *req_json,
                                 anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        std::string action = req.value("action", "load");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "result_types_propose") {
            if (json_out) *json_out = dup_string(result_types_propose(req.value("rows", json::array())).dump());
            return 1;
        }
        if (action == "guard_acquire") {
            json res = guard_language_acquire(fs::path(req.at("folder").get<std::string>()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "assertion_operators_acquire") {
            json res = assertion_operators_acquire(fs::path(req.at("folder").get<std::string>()),
                                                   req.value("rows", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "acquire") {
            if (json_out) *json_out = dup_string(constructors_acquire(store, tc).dump());
            return 1;
        }
        if (action == "load") {
            if (json_out) *json_out = dup_string(constructors_load(store, tc).dump());
            return 1;
        }
        if (action == "verified_types") {
            if (json_out) *json_out = dup_string(constructors_verified_types(store, tc).dump());
            return 1;
        }
        if (action == "mathematical_types") {
            if (json_out) *json_out = dup_string(constructors_mathematical_types(store, tc).dump());
            return 1;
        }
        if (action == "actions_acquire") {
            if (json_out) *json_out = dup_string(actions_acquire(store, tc).dump());
            return 1;
        }
        if (action == "concepts_acquire") {
            if (json_out) *json_out = dup_string(concepts_acquire(store, req.value("rows", json::array()), tc).dump());
            return 1;
        }
        if (action == "goal_verbs_acquire") {
            if (json_out) *json_out = dup_string(goal_verbs_acquire(store, req.value("rows", json::array()), tc).dump());
            return 1;
        }
        if (action == "goal_verbs_confirm") {
            if (json_out) *json_out = dup_string(goal_verbs_confirm_submissions(store, tc).dump());
            return 1;
        }
        if (action == "modal_words_acquire") {
            if (json_out) *json_out = dup_string(modal_words_acquire(store, tc).dump());
            return 1;
        }
        if (action == "modal_recheck_acquire") {
            if (json_out) *json_out = dup_string(modal_recheck_acquire(store, tc).dump());
            return 1;
        }
        if (action == "result_types_acquire") {
            if (json_out) *json_out = dup_string(result_types_acquire(store, req.value("rows", json::array()), tc).dump());
            return 1;
        }
        if (action == "typed_width_acquire") {
            if (json_out) *json_out = dup_string(typed_width_acquire(store, tc).dump());
            return 1;
        }
        throw ValueError("Unknown constructors action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
