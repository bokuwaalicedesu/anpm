#include "counting_internal.hpp"

namespace anpm::counting {

namespace {

constexpr const char *kScopeFormat = "ordered-counting-applicability.v1";
constexpr const char *kScopeTeacherVersion = "ordered-count-scope-v1";
constexpr const char *kPredicateVersion = "bounded-count-predicates.v1";
constexpr const char *kRelationalVersion = "count-proposition-composition-v2";
constexpr int kMaxAlternatives = 512;

const std::array<std::string, 4> kGuards = {"ordered", "filled", "independent_reuse", "total_count"};
const std::array<std::string, 2> kRoles = {"choices", "slots"};
const std::array<std::string, 3> kNouns = {"choices", "slots", "outcomes"};

json scope_contract_key(int slot) {
    return {{"domain", "basic_math"},
            {"operation", "select_ordered_count_applicability"},
            {"policy", kScopeFormat},
            {"generation", slot}};
}

json scope_authority_key() {
    return {{"domain", "basic_math"},
            {"operation", "ordered_count_router_authority"},
            {"policy", "direct-scope-evidence-v1"}};
}

json predicate_contract_key(int gen) {
    return {{"domain", "basic_math"},
            {"operation", "compose_count_predicates"},
            {"policy", kPredicateVersion},
            {"generation", gen}};
}

json relational_contract_key(int gen) {
    return {{"domain", "basic_math"},
            {"operation", "certify_count_relations"},
            {"policy", kRelationalVersion},
            {"generation", gen}};
}

std::string source_id_from_words(const std::vector<WordTok> &tokens) {
    std::string joined;
    for (size_t i = 0; i < tokens.size(); ++i) {
        if (i) joined.push_back('\x1f');
        const auto &t = tokens[i].text;
        if (t.size() >= 2 && t[0] == '#' && is_all_ascii_digits(t.substr(1))) {
            joined.push_back('$');
        } else {
            joined.append(t);
        }
    }
    return sha256_hex(joined);
}

bool vec_contains_subseq(const std::vector<std::string> &seq, const std::vector<std::string> &pat) {
    if (pat.empty() || pat.size() > seq.size()) return false;
    for (size_t i = 0; i + pat.size() <= seq.size(); ++i) {
        bool ok = true;
        for (size_t j = 0; j < pat.size(); ++j) {
            if (seq[i + j] != pat[j]) {
                ok = false;
                break;
            }
        }
        if (ok) return true;
    }
    return false;
}

bool match_variables(const std::vector<std::string> &pattern, const std::vector<WordTok> &seg,
                     const std::map<std::string, std::set<std::string>> &inventory,
                     std::map<std::string, std::string> &entities_out,
                     std::map<std::string, std::tuple<int, size_t, size_t>> &values_out) {
    if (pattern.size() != seg.size()) return false;
    entities_out.clear();
    values_out.clear();
    for (size_t i = 0; i < pattern.size(); ++i) {
        const std::string &tag = pattern[i];
        const WordTok &w = seg[i];
        if (!tag.empty() && tag[0] == '@') {
            std::string key = tag.substr(1);
            auto it_inv = inventory.find(key);
            if (it_inv == inventory.end() || !it_inv->second.count(w.text)) return false;
            auto [it, ins] = entities_out.emplace(key, w.text);
            if (!ins && it->second != w.text) return false;
        } else if (!tag.empty() && tag[0] == '$') {
            std::string rest = tag.substr(1);
            size_t eq = rest.find('=');
            std::string key = (eq == std::string::npos) ? rest : rest.substr(0, eq);
            std::string pin = (eq == std::string::npos) ? "" : rest.substr(eq + 1);
            if (w.text.size() < 2 || w.text[0] != '#' || !is_all_ascii_digits(w.text.substr(1))) {
                return false;
            }
            std::string digits = w.text.substr(1);
            if (!pin.empty() && pin != digits) return false;
            int val = std::stoi(digits);
            auto it = values_out.find(key);
            if (it != values_out.end() && std::get<0>(it->second) != val) return false;
            values_out[key] = {val, w.start, w.end};
        } else if (tag != w.text) {
            return false;
        }
    }
    return true;
}

/* ============================================================================
 * LexicalScope Classifier (moc_count_scope_classifier.py)
 * ============================================================================ */

json default_classifier_settings() {
    return {{"unit", 0.42},         {"guard", 0.48}, {"guard_margin", 0.09},
            {"negative", 0.56},     {"role", 0.34},  {"role_margin", 0.075},
            {"unknown_fraction", 0.23}};
}

std::unordered_map<std::string, double> cls_feature(const std::vector<std::string> &ws) {
    std::unordered_map<std::string, double> f;
    for (const auto &w : ws) f["w " + w] += 1.0;
    for (size_t i = 0; i + 1 < ws.size(); ++i) f["p " + ws[i] + " " + ws[i + 1]] += 1.4;
    std::set<std::string> uniq(ws.begin(), ws.end());
    for (const auto &w : uniq) {
        if (w.size() >= 5 && is_all_ascii_alpha(w)) {
            for (size_t i = 0; i + 3 <= w.size(); ++i) f["c " + w.substr(i, 3)] += 0.40;
        }
    }
    return f;
}

std::vector<std::string> cls_canon(const std::vector<std::string> &tokens,
                                   const std::map<std::string, std::set<std::string>> &inv) {
    std::vector<std::string> res;
    res.reserve(tokens.size());
    for (const auto &w : tokens) {
        if (!w.empty() && w[0] == '#') {
            res.push_back("$");
            continue;
        }
        std::vector<std::string> matches;
        for (const auto &k : kNouns) {
            auto it = inv.find(k);
            if (it != inv.end() && it->second.count(w)) matches.push_back(k);
        }
        if (matches.size() == 1) res.push_back("@" + matches[0]);
        else res.push_back(w);
    }
    return res;
}

std::map<std::string, double> cls_role_context(const std::vector<WordTok> &tokens, size_t start,
                                               size_t end,
                                               const std::map<std::string, std::set<std::string>> &inv) {
    std::vector<std::string> left_all, right;
    for (const auto &w : tokens) {
        if (w.end <= start) left_all.push_back(w.text);
        else if (w.start >= end && right.size() < 4) right.push_back(w.text);
    }
    std::vector<std::string> left;
    size_t lstart = (left_all.size() > 4) ? (left_all.size() - 4) : 0;
    for (size_t i = left_all.size(); i > lstart; --i) left.push_back(left_all[i - 1]);

    std::map<std::string, double> out;
    auto add_side = [&](const std::string &side, const std::vector<std::string> &seq) {
        auto cm_vec = cls_canon(seq, inv);
        for (size_t i = 0; i < seq.size(); ++i) {
            double wt = 1.0 / static_cast<double>(i + 1);
            out[side + std::to_string(i) + " " + seq[i]] = wt;
            out[side + std::to_string(i) + " " + cm_vec[i]] = wt;
            if (i == 1) out[side + " " + seq[0] + " " + seq[1]] = 0.9;
        }
        for (size_t i = 0; i < cm_vec.size() && i < 4; ++i) {
            const std::string &w = cm_vec[i];
            if (w == "$" || w == "." || w == "," || w == ";" || w == "?" || w == "!") break;
            if (w == "@choices" || w == "@slots") {
                out[side + " head " + w] = 1.8 / (1.0 + 0.3 * static_cast<double>(i));
                break;
            }
        }
    };
    add_side("l", left);
    add_side("r", right);
    return out;
}

std::map<std::string, double> cls_noun_features(const std::vector<WordTok> &tokens, size_t i) {
    std::map<std::string, double> votes;
    for (auto [label, offset] : std::vector<std::pair<std::string, int>>{{"l", -1}, {"r", 1}}) {
        std::vector<std::string> ws;
        for (int j = 1; j <= 3; ++j) {
            int k = static_cast<int>(i) + j * offset;
            if (k < 0 || k >= static_cast<int>(tokens.size())) break;
            const std::string &w = tokens[static_cast<size_t>(k)].text;
            if (w == "," || w == ";" || w == "?" || w == "." || w == "!") break;
            ws.push_back((!w.empty() && w[0] == '#') ? "$" : w);
            votes[label + std::to_string(j) + " " + ws.back()] = 1.0 / static_cast<double>(j);
            if (j > 1) votes[label + std::to_string(j) + " " + join_strings(ws, " ")] = 1.2 / static_cast<double>(j);
        }
    }
    return votes;
}

using SparseVec = std::unordered_map<std::string, double>;

SparseVec normalize_vec(const SparseVec &f) {
    double sum = 0.0;
    for (const auto &[_, v] : f) sum += v * v;
    double len = std::sqrt(sum);
    if (len == 0.0) len = 1.0;
    SparseVec out;
    out.reserve(f.size());
    for (const auto &[k, v] : f) out[k] = v / len;
    return out;
}

SparseVec normalize_map(const std::map<std::string, double> &f) {
    SparseVec s(f.begin(), f.end());
    return normalize_vec(s);
}

double dot_vec(const SparseVec &a, const SparseVec &b) {
    double acc = 0.0;
    const SparseVec *small = (a.size() <= b.size()) ? &a : &b;
    const SparseVec *large = (a.size() <= b.size()) ? &b : &a;
    for (const auto &[k, v] : *small) {
        auto it = large->find(k);
        if (it != large->end()) acc += v * it->second;
    }
    return acc;
}

double closest_vec(const SparseVec &v, const std::vector<SparseVec> &group) {
    double best = 0.0;
    for (const auto &g : group) best = std::max(best, dot_vec(v, g));
    return best;
}

struct LexicalScopeModel {
    json settings;
    std::map<std::string, std::set<std::string>> names;
    std::unordered_map<std::string, double> idf;
    std::vector<SparseVec> pos_vecs;
    std::vector<SparseVec> neg_vecs;
    std::map<std::string, std::pair<std::vector<SparseVec>, std::vector<SparseVec>>> guards;
    std::map<std::string, std::vector<SparseVec>> roles;
    std::set<std::string> known;
    json fixed;
    std::map<std::string, std::vector<SparseVec>> noun_contexts;

    explicit LexicalScopeModel(const json &data) {
        settings = data.value("settings", default_classifier_settings());
        for (const auto &k : kNouns) {
            if (data.contains("names") && data["names"].contains(k)) {
                for (const auto &v : data["names"][k]) names[k].insert(v.get<std::string>());
            }
        }
        std::vector<std::vector<std::string>> samples;
        auto push_list = [&](const json &arr) {
            for (const auto &x : arr) samples.push_back(x.get<std::vector<std::string>>());
        };
        push_list(data.value("pos_units", json::array()));
        push_list(data.value("neg_units", json::array()));
        for (const char *side : {"pos", "neg"}) {
            if (data.contains(side) && data[side].is_object()) {
                for (auto &[_, recs] : data[side].items()) push_list(recs);
            }
        }
        std::unordered_map<std::string, int> df;
        for (const auto &row : samples) {
            auto f = cls_feature(row);
            for (const auto &[k, _] : f) df[k] += 1;
        }
        double denom_n = static_cast<double>(samples.size() + 1);
        for (const auto &[k, num] : df) {
            idf[k] = 1.0 + std::log(denom_n / static_cast<double>(num + 1));
        }
        for (const auto &c : data.value("pos_units", json::array())) {
            pos_vecs.push_back(vector_of(c.get<std::vector<std::string>>()));
        }
        for (const auto &c : data.value("neg_units", json::array())) {
            neg_vecs.push_back(vector_of(c.get<std::vector<std::string>>()));
        }
        for (const auto &g : kGuards) {
            std::vector<SparseVec> pv, nv;
            if (data.contains("pos") && data["pos"].contains(g)) {
                for (const auto &c : data["pos"][g]) pv.push_back(vector_of(c.get<std::vector<std::string>>()));
            }
            if (data.contains("neg") && data["neg"].contains(g)) {
                for (const auto &c : data["neg"][g]) nv.push_back(vector_of(c.get<std::vector<std::string>>()));
            }
            guards[g] = {std::move(pv), std::move(nv)};
        }
        for (const char *r : {"choices", "slots", "other"}) {
            std::vector<SparseVec> rv;
            if (data.contains("roles") && data["roles"].contains(r)) {
                for (const auto &v : data["roles"][r]) {
                    SparseVec sv;
                    for (auto &[k, val] : v.items()) sv[k] = val.get<double>();
                    rv.push_back(normalize_vec(sv));
                }
            }
            roles[r] = std::move(rv);
        }
        for (const auto &v : data.value("vocabulary", json::array())) known.insert(v.get<std::string>());
        fixed = data.value("fixed", json::array());
        if (data.contains("noun_contexts") && data["noun_contexts"].is_object()) {
            for (auto &[r, grp] : data["noun_contexts"].items()) {
                std::vector<SparseVec> gv;
                for (const auto &f : grp) {
                    SparseVec sv;
                    for (auto &[k, val] : f.items()) sv[k] = val.get<double>();
                    gv.push_back(normalize_vec(sv));
                }
                noun_contexts[r] = std::move(gv);
            }
        }
    }

    SparseVec vector_of(const std::vector<std::string> &ws) const {
        auto f = cls_feature(ws);
        SparseVec weighted;
        weighted.reserve(f.size());
        for (const auto &[k, v] : f) {
            auto it = idf.find(k);
            weighted[k] = v * (it != idf.end() ? it->second : 3.0);
        }
        return normalize_vec(weighted);
    }

    std::map<std::string, std::set<std::string>> inventory(const std::vector<WordTok> &ts) const {
        auto learned = names;
        std::map<std::string, std::vector<size_t>> occ;
        for (size_t i = 0; i < ts.size(); ++i) {
            const auto &w = ts[i].text;
            if (!is_all_ascii_alpha(w) || known.count(w)) continue;
            bool present = false;
            for (const auto &[_, ss] : learned) {
                if (ss.count(w)) {
                    present = true;
                    break;
                }
            }
            if (!present) occ[w].push_back(i);
        }
        for (const auto &[word, locs] : occ) {
            std::vector<SparseVec> ctxs;
            for (size_t idx : locs) ctxs.push_back(normalize_map(cls_noun_features(ts, idx)));
            std::vector<std::pair<double, std::string>> results;
            for (const auto &[r, vs] : noun_contexts) {
                double sum = 0.0;
                for (const auto &q : ctxs) sum += closest_vec(q, vs);
                results.emplace_back(sum / static_cast<double>(ctxs.size()), r);
            }
            std::sort(results.begin(), results.end(),
                      [](const auto &a, const auto &b) { return a.first > b.first; });
            if (results.size() >= 2 && results[0].first >= 0.53 &&
                results[0].first - results[1].first > 0.14) {
                learned[results[0].second].insert(word);
            }
        }
        return learned;
    }

    std::optional<std::pair<Dimensions, json>> match_roles(
        const std::string &source, const std::vector<WordTok> &tokens,
        const std::map<std::string, std::set<std::string>> &inv) const {
        auto ns = number_spans(source);
        if (ns.size() < 2 || ns.size() > 6) return std::nullopt;
        std::vector<std::map<std::string, double>> scores;
        for (const auto &x : ns) {
            auto f = normalize_map(cls_role_context(tokens, x.start, x.end, inv));
            std::map<std::string, double> sc;
            for (const auto &[k, g] : roles) sc[k] = closest_vec(f, g);
            scores.push_back(std::move(sc));
        }
        double role_thr = settings.value("role", 0.34);
        double role_margin = settings.value("role_margin", 0.075);
        std::map<std::pair<int, int>, std::tuple<double, size_t, size_t>> assignments;
        for (size_t i = 0; i < ns.size(); ++i) {
            for (size_t j = 0; j < ns.size(); ++j) {
                if (i == j) continue;
                int c = ns[i].value, s = ns[j].value;
                if (!(2 <= c && c <= 32 && 1 <= s && s <= 16)) continue;
                bool other_bad = false;
                for (size_t k = 0; k < ns.size(); ++k) {
                    if (k != i && k != j && ns[k].value != 1) {
                        other_bad = true;
                        break;
                    }
                }
                if (other_bad) continue;
                double sc0 = scores[i].at("choices"), sc1 = scores[j].at("slots");
                if (std::min(sc0, sc1) < role_thr) continue;
                double margin = std::min(sc0 - scores[i].at("slots"), sc1 - scores[j].at("choices"));
                if (margin < 0.0) continue;
                auto cand = std::make_tuple(sc0 + sc1 + margin, i, j);
                auto it = assignments.find({c, s});
                if (it == assignments.end() || cand > it->second) assignments[{c, s}] = cand;
            }
        }
        if (assignments.empty()) return std::nullopt;
        std::vector<std::pair<std::tuple<double, size_t, size_t>, std::pair<int, int>>> ordered;
        for (const auto &[p, sc] : assignments) ordered.emplace_back(sc, p);
        std::sort(ordered.begin(), ordered.end(),
                  [](const auto &a, const auto &b) { return a.first > b.first; });
        if (ordered.size() > 1 &&
            std::get<0>(ordered[0].first) - std::get<0>(ordered[1].first) < role_margin) {
            return std::nullopt;
        }
        size_t bi = std::get<1>(ordered[0].first);
        size_t bj = std::get<2>(ordered[0].first);
        int c = ordered[0].second.first, s = ordered[0].second.second;
        return std::make_pair(Dimensions(c, s),
                              json{{"choices", ns[bi].to_json()}, {"slots", ns[bj].to_json()}});
    }

    std::optional<std::pair<Dimensions, json>> predict(const std::string &text) const {
        auto token = scope_words(text);
        auto segments = scope_parts(token);
        int qcount = 0;
        for (const auto &[_, q] : segments) qcount += q ? 1 : 0;
        if (segments.empty() || segments.size() > 24 || qcount != 1) return std::nullopt;
        auto inv = inventory(token);
        auto matched = match_roles(text, token, inv);
        if (!matched) return std::nullopt;
        auto [dims, bindings] = *matched;

        std::vector<std::vector<std::string>> canon;
        std::vector<std::string> flat;
        for (const auto &[frag, _] : segments) {
            std::vector<std::string> raw;
            for (const auto &w : frag) raw.push_back(w.text);
            auto c = cls_canon(raw, inv);
            flat.insert(flat.end(), c.begin(), c.end());
            canon.push_back(std::move(c));
        }
        for (const auto &fx : fixed) {
            auto pat = fx.at(0).get<std::vector<std::string>>();
            std::string role = fx.at(1).get<std::string>();
            int required = fx.at(2).get<int>();
            if (vec_contains_subseq(flat, pat) && bindings.at(role).at("value").get<int>() != required) {
                return std::nullopt;
            }
        }
        double unk_thr = settings.value("unknown_fraction", 0.23);
        double unit_thr = settings.value("unit", 0.42);
        double neg_thr = settings.value("negative", 0.56);
        double guard_thr = settings.value("guard", 0.48);
        double guard_margin = settings.value("guard_margin", 0.09);

        std::map<std::string, std::pair<double, double>> signals;
        for (const auto &g : kGuards) signals[g] = {0.0, 0.0};
        json support = json::array();
        for (const auto &cl : canon) {
            if (cl.empty()) return std::nullopt;
            int unfam = 0;
            for (const auto &x : cl) {
                if (!known.count(x)) ++unfam;
            }
            if (static_cast<double>(unfam) / static_cast<double>(cl.size()) > unk_thr) {
                return std::nullopt;
            }
            auto core = vector_of(cl);
            double sp = closest_vec(core, pos_vecs);
            double sn = closest_vec(core, neg_vecs);
            if (sp < unit_thr || (sn >= neg_thr && sn >= sp - 0.025)) return std::nullopt;
            support.push_back(std::round(sp * 1000.0) / 1000.0);
            std::vector<SparseVec> windows = {core};
            for (size_t sz : {3u, 5u, 8u}) {
                if (sz < cl.size()) {
                    for (size_t i = 0; i + sz <= cl.size(); ++i) {
                        windows.push_back(vector_of(
                            std::vector<std::string>(cl.begin() + static_cast<std::ptrdiff_t>(i),
                                                     cl.begin() + static_cast<std::ptrdiff_t>(i + sz))));
                    }
                }
            }
            for (const auto &[g, fam] : guards) {
                for (const auto &w : windows) {
                    signals[g].first = std::max(signals[g].first, closest_vec(w, fam.first));
                    signals[g].second = std::max(signals[g].second, closest_vec(w, fam.second));
                }
            }
        }
        for (const auto &[g, pn] : signals) {
            if (pn.first < guard_thr || pn.first - pn.second < guard_margin) return std::nullopt;
        }
        json vg = json::object();
        for (const auto &[g, pn] : signals) {
            vg[g] = {{"positive", std::round(pn.first * 1000.0) / 1000.0},
                     {"opposing", std::round(pn.second * 1000.0) / 1000.0}};
        }
        json meta = {{"kind", "learned_count_scope_classifier"},
                     {"verified_guards", vg},
                     {"clause_support", support},
                     {"choices", bindings.at("choices")},
                     {"slots", bindings.at("slots")}};
        return std::make_pair(dims, meta);
    }
};

/* ============================================================================
 * ScopeModel (moc_count_scope.py)
 * ============================================================================ */

struct ScopeModelImpl {
    std::set<std::string> evidence_ids;
    bool literal_pins = false;
    json full_sources;
    json cardinals;
    std::set<std::string> denied;
    std::map<std::string, std::vector<std::pair<int, int>>> source_pins;
    std::unique_ptr<LexicalScopeModel> lexical;
    std::map<std::string, std::set<std::string>> names;
    std::map<std::pair<size_t, bool>, std::vector<std::pair<std::vector<std::string>, std::string>>>
        by_length;
    std::vector<std::tuple<std::vector<std::string>, int, std::string>> guards;
    std::vector<std::pair<std::vector<std::string>, int>> lists;
    std::vector<std::vector<std::string>> forbidden;

    explicit ScopeModelImpl(const json &model) {
        for (const auto &e : model.value("evidence_ids", json::array())) {
            evidence_ids.insert(e.get<std::string>());
        }
        literal_pins = model.value("literal_pins", false);
        full_sources = model.value("full_sources", json::object());
        cardinals = model.value("cardinals", json::array());
        for (const auto &d : model.value("denied_sources", json::array())) {
            denied.insert(d.get<std::string>());
        }
        for (const auto &sp : model.value("source_pins", json::array())) {
            std::string key = sp.at(0).get<std::string>();
            for (const auto &pair : sp.at(1)) {
                source_pins[key].emplace_back(pair.at(0).get<int>(), pair.at(1).get<int>());
            }
        }
        if (model.contains("lexical") && model["lexical"].is_object()) {
            lexical = std::make_unique<LexicalScopeModel>(model["lexical"]);
        }
        for (auto &[r, vals] : model.at("names").items()) {
            for (const auto &v : vals) names[r].insert(v.get<std::string>());
        }
        for (const auto &u : model.at("units")) {
            auto pat = u.at(0).get<std::vector<std::string>>();
            bool q = u.at(1).get<bool>();
            std::string s = u.at(2).get<std::string>();
            by_length[{pat.size(), q}].emplace_back(std::move(pat), std::move(s));
        }
        for (const auto &g : model.at("guards")) {
            guards.emplace_back(g.at(0).get<std::vector<std::string>>(), g.at(1).get<int>(),
                                g.at(2).get<std::string>());
        }
        for (const auto &l : model.at("lists")) {
            lists.emplace_back(l.at(0).get<std::vector<std::string>>(), l.at(1).get<int>());
        }
        for (const auto &f : model.at("forbidden")) {
            forbidden.push_back(f.get<std::vector<std::string>>());
        }
    }

    bool veto(const std::string &key, const std::vector<int> &counts,
              const std::vector<std::string> &flat) const {
        if (denied.count(key)) return true;
        auto pit = source_pins.find(key);
        if (pit != source_pins.end()) {
            for (auto [idx, val] : pit->second) {
                if (idx < 0 || static_cast<size_t>(idx) >= counts.size() ||
                    counts[static_cast<size_t>(idx)] != val) {
                    return true;
                }
            }
        }
        if (!(literal_pins && full_sources.contains(key))) {
            for (const auto &f : forbidden) {
                if (vec_contains_subseq(flat, f)) return true;
            }
        }
        return false;
    }

    bool permits_new_reading(const std::string &prompt) const {
        auto tokens = scope_words(prompt);
        std::string key = source_id_from_words(tokens);
        if (full_sources.contains(key)) return false;
        std::vector<int> counts;
        for (const auto &w : tokens) {
            if (w.text.size() >= 2 && w.text[0] == '#' && is_all_ascii_digits(w.text.substr(1))) {
                counts.push_back(std::stoi(w.text.substr(1)));
            }
        }
        std::vector<std::string> flat;
        for (const auto &[seg, _] : scope_parts(tokens)) {
            for (const auto &w : seg) flat.push_back(w.text);
        }
        return !veto(key, counts, flat);
    }

    bool consistent_cardinal(const Dimensions &dims, const std::vector<std::string> &flat) const {
        for (const auto &c : cardinals) {
            std::string role = c.at("role").get<std::string>();
            auto cue = c.at("cue").get<std::vector<std::string>>();
            int val = c.at("value").get<int>();
            size_t sz = cue.size();
            if (sz == 0 || flat.size() <= sz) continue;
            auto nit = names.find(role);
            if (nit == names.end()) continue;
            int actual = (role == "choices") ? dims.choices : dims.slots;
            for (size_t i = 0; i + sz < flat.size(); ++i) {
                bool eq = true;
                for (size_t j = 0; j < sz; ++j) {
                    if (flat[i + j] != cue[j]) {
                        eq = false;
                        break;
                    }
                }
                if (eq && nit->second.count(flat[i + sz]) && actual != val) return false;
            }
        }
        return true;
    }

    std::optional<std::pair<Dimensions, json>> compose(const std::string &prompt) const {
        if (Utf8Index::build(prompt).cp_len() > 650 || number_spans(prompt).empty()) {
            return std::nullopt;
        }
        auto tokens = scope_words(prompt);
        auto segments = scope_parts(tokens);
        int qcount = 0;
        for (const auto &[_, q] : segments) qcount += q ? 1 : 0;
        if (segments.empty() || segments.size() > 24 || qcount != 1) return std::nullopt;

        std::vector<WordTok> seq;
        std::vector<std::string> all_words;
        for (const auto &[seg, _] : segments) {
            for (const auto &w : seg) {
                seq.push_back(w);
                all_words.push_back(w.text);
            }
        }
        for (const auto &f : forbidden) {
            if (vec_contains_subseq(all_words, f)) return std::nullopt;
        }

        using ValMap = std::map<std::string, std::tuple<int, size_t, size_t>>;
        struct State {
            std::map<std::string, std::string> entities;
            ValMap values;
            std::vector<std::string> used;
        };
        std::vector<State> states(1);

        for (const auto &[seg, is_q] : segments) {
            auto bit = by_length.find({seg.size(), is_q});
            if (bit == by_length.end()) return std::nullopt;
            std::vector<std::tuple<std::map<std::string, std::string>, ValMap, std::string>> readings;
            for (const auto &[pat, src] : bit->second) {
                std::map<std::string, std::string> ent;
                ValMap vals;
                if (match_variables(pat, seg, names, ent, vals)) {
                    readings.emplace_back(std::move(ent), std::move(vals), src);
                }
            }
            if (readings.empty()) return std::nullopt;
            using StateKey = std::pair<std::map<std::string, std::string>, ValMap>;
            std::map<StateKey, State> unique;
            for (const auto &st : states) {
                for (const auto &[nms, vals, src] : readings) {
                    bool conflict = false;
                    for (const auto &[k, v] : nms) {
                        auto it = st.entities.find(k);
                        if (it != st.entities.end() && it->second != v) {
                            conflict = true;
                            break;
                        }
                    }
                    if (conflict) continue;
                    for (const auto &[k, v] : vals) {
                        auto it = st.values.find(k);
                        if (it != st.values.end() && std::get<0>(it->second) != std::get<0>(v)) {
                            conflict = true;
                            break;
                        }
                    }
                    if (conflict) continue;
                    State next = st;
                    for (const auto &[k, v] : nms) next.entities[k] = v;
                    for (const auto &[k, v] : vals) next.values[k] = v;
                    next.used.push_back(src);
                    StateKey sk{next.entities, next.values};
                    unique.emplace(std::move(sk), std::move(next));
                }
            }
            if (unique.empty() || static_cast<int>(unique.size()) > kMaxAlternatives) {
                return std::nullopt;
            }
            states.clear();
            for (auto &[_, st] : unique) states.push_back(std::move(st));
        }

        std::map<Dimensions, json> results;
        for (const auto &st : states) {
            std::map<int, std::string> matched;
            for (const auto &[pat, bit, src] : guards) {
                if (pat.size() > seq.size()) continue;
                for (size_t i = 0; i + pat.size() <= seq.size(); ++i) {
                    std::vector<WordTok> win(seq.begin() + static_cast<std::ptrdiff_t>(i),
                                             seq.begin() + static_cast<std::ptrdiff_t>(i + pat.size()));
                    std::map<std::string, std::string> nouns;
                    ValMap nums;
                    if (!match_variables(pat, win, names, nouns, nums)) continue;
                    bool ok = true;
                    for (const auto &[k, v] : nouns) {
                        auto it = st.entities.find(k);
                        if (it == st.entities.end() || it->second != v) {
                            ok = false;
                            break;
                        }
                    }
                    if (!ok) continue;
                    for (const auto &[k, v] : nums) {
                        auto it = st.values.find(k);
                        if (it == st.values.end() || std::get<0>(it->second) != std::get<0>(v)) {
                            ok = false;
                            break;
                        }
                    }
                    if (ok) {
                        matched.emplace(bit, src);
                        break;
                    }
                }
            }
            if (!(matched.count(1) && matched.count(2) && matched.count(4) && matched.count(8) &&
                  matched.size() == 4)) {
                continue;
            }
            ValMap values = st.values;
            if (!values.count("choices")) {
                std::vector<std::tuple<int, size_t, size_t>> hits;
                for (const auto &[p, n] : lists) {
                    if (p.size() > all_words.size()) continue;
                    for (size_t i = 0; i + p.size() <= all_words.size(); ++i) {
                        bool eq = true;
                        for (size_t j = 0; j < p.size(); ++j) {
                            if (all_words[i + j] != p[j]) {
                                eq = false;
                                break;
                            }
                        }
                        if (eq) hits.emplace_back(n, seq[i].start, seq[i + p.size() - 1].end);
                    }
                }
                if (hits.size() != 1) continue;
                values["choices"] = hits[0];
            }
            if (!(values.count("choices") && values.count("slots") && values.size() == 2)) continue;
            try {
                Dimensions dims(std::get<0>(values["choices"]), std::get<0>(values["slots"]));
                json vg = json::object();
                for (const auto &[bit, src] : matched) {
                    int bi = (bit == 1) ? 0 : (bit == 2) ? 1 : (bit == 4) ? 2 : 3;
                    vg[kGuards[bi]] = src;
                }
                json details = {{"kind", "learned_count_scope"},
                                {"target_contract_id", contract_id_str(repeated_choices_contract())},
                                {"clauses", st.used},
                                {"verified_guards", vg},
                                {"entity_roles", st.entities}};
                for (const auto &[k, tup] : values) {
                    auto [v, a, b] = tup;
                    details[k] = {{"value", v}, {"start", a}, {"end", b}, {"source", utf8_slice(prompt, a, b)}};
                }
                results[dims] = details;
            } catch (const ValueError &) {
                continue;
            }
        }
        if (results.size() != 1) return std::nullopt;
        return *results.begin();
    }

    std::optional<std::pair<Dimensions, json>> read_internal(const std::string &prompt,
                                                             bool proposal) const {
        if (Utf8Index::build(prompt).cp_len() > 650 || number_spans(prompt).empty()) {
            return std::nullopt;
        }
        auto tokens = scope_words(prompt);
        std::string key = source_id_from_words(tokens);
        std::vector<int> counts;
        for (const auto &w : tokens) {
            if (w.text.size() >= 2 && w.text[0] == '#' && is_all_ascii_digits(w.text.substr(1))) {
                counts.push_back(std::stoi(w.text.substr(1)));
            }
        }
        std::vector<std::string> flat;
        for (const auto &[seg, _] : scope_parts(tokens)) {
            for (const auto &w : seg) flat.push_back(w.text);
        }
        if (veto(key, counts, flat)) return std::nullopt;

        std::optional<json> source;
        if (full_sources.contains(key)) source = full_sources.at(key);
        if (source && !literal_pins) {
            std::set<int> port_indices;
            for (const auto &entry : source->at(0)) {
                if (entry.at(0).get<std::string>() == "number") {
                    port_indices.insert(entry.at(1).get<int>());
                }
            }
            for (int idx = 0; idx < static_cast<int>(counts.size()); ++idx) {
                if (!port_indices.count(idx)) {
                    source.reset();
                    break;
                }
            }
        }
        std::optional<std::pair<Dimensions, json>> resolved;
        if (source) {
            const auto &ports = source->at(0);
            std::string tid = source->at(1).get<std::string>();
            auto spans = number_spans(prompt);
            json vals = json::object();
            bool ok = (ports.size() == 2);
            for (size_t i = 0; i < 2 && ok; ++i) {
                std::string role = kRoles[i];
                std::string mode = ports[i].at(0).get<std::string>();
                int v = ports[i].at(1).get<int>();
                if (mode == "number") {
                    if (v < 0 || static_cast<size_t>(v) >= spans.size()) {
                        ok = false;
                        break;
                    }
                    const auto &n = spans[static_cast<size_t>(v)];
                    vals[role] = {{"value", n.value}, {"source", n.text}, {"start", n.start}, {"end", n.end}};
                } else {
                    vals[role] = {{"value", v}, {"source", "grounded list of named alternatives"}};
                }
            }
            if (ok) {
                try {
                    Dimensions dims(vals["choices"]["value"].get<int>(), vals["slots"]["value"].get<int>());
                    json vg = json::object();
                    for (const auto &g : kGuards) vg[g] = tid;
                    resolved = std::make_pair(
                        dims,
                        json{{"kind", "learned_count_scope"},
                             {"target_contract_id", contract_id_str(repeated_choices_contract())},
                             {"verified_guards", vg},
                             {"clauses", json::array({tid})},
                             {"proof", "complete verified statement set"},
                             {"choices", vals["choices"]},
                             {"slots", vals["slots"]}});
                } catch (const ValueError &) {
                    return std::nullopt;
                }
            }
        }
        if (!resolved) resolved = compose(prompt);
        if (!resolved && proposal && lexical) resolved = lexical->predict(prompt);
        if (resolved) {
            resolved->second["target_contract_id"] = contract_id_str(repeated_choices_contract());
            if (!consistent_cardinal(resolved->first, flat)) return std::nullopt;
        }
        return resolved;
    }

    std::optional<std::pair<Dimensions, json>> predict(const std::string &prompt) const {
        return read_internal(prompt, false);
    }

    std::optional<std::pair<Dimensions, json>> nominate(const std::string &prompt) const {
        auto res = read_internal(prompt, true);
        if (res && res->second.value("kind", "") == "learned_count_scope_classifier") return res;
        return std::nullopt;
    }
};

std::optional<std::pair<int, json>> scope_latest(const StoreGuard &store) {
    if (!store.lookup_execution(scope_contract_key(0))) return std::nullopt;
    int lo = 0, hi = 1;
    while (store.lookup_execution(scope_contract_key(hi)).has_value()) {
        lo = hi;
        hi *= 2;
    }
    while (hi > lo + 1) {
        int mid = (lo + hi) / 2;
        if (store.lookup_execution(scope_contract_key(mid)).has_value()) lo = mid;
        else hi = mid;
    }
    auto rec = store.lookup_execution(scope_contract_key(lo));
    if (!rec) return std::nullopt;
    return std::make_pair(lo, rec->at("program"));
}

bool row_correct(const std::optional<std::pair<Dimensions, json>> &found, const json &row) {
    if (!found) return !row.value("qualified", false);
    const auto &a = row.at("annotation");
    return row.value("qualified", false) && found->first.choices == a.value("choices", -1) &&
           found->first.slots == a.value("slots", -1);
}

/* ============================================================================
 * Recursive Descent Arithmetic Parser for `formula_matches(expression, c, s)`
 * ============================================================================ */

struct ExprNode {
    enum Kind { IntLit, Add, Sub, Mul, Div, Pow } kind = IntLit;
    int64_t val = 0;
    std::unique_ptr<ExprNode> left, right;
};

struct ExprParser {
    std::string s;
    size_t pos = 0;

    void skip_ws() {
        while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
    }

    std::unique_ptr<ExprNode> parse_expr() {
        auto lhs = parse_term();
        if (!lhs) return nullptr;
        while (true) {
            skip_ws();
            if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
                char op = s[pos++];
                auto rhs = parse_term();
                if (!rhs) return nullptr;
                auto node = std::make_unique<ExprNode>();
                node->kind = (op == '+') ? ExprNode::Add : ExprNode::Sub;
                node->left = std::move(lhs);
                node->right = std::move(rhs);
                lhs = std::move(node);
            } else {
                break;
            }
        }
        return lhs;
    }

    std::unique_ptr<ExprNode> parse_term() {
        auto lhs = parse_power();
        if (!lhs) return nullptr;
        while (true) {
            skip_ws();
            if (pos < s.size() &&
                ((s[pos] == '*' && !(pos + 1 < s.size() && s[pos + 1] == '*')) || s[pos] == '/')) {
                char op = s[pos++];
                auto rhs = parse_power();
                if (!rhs) return nullptr;
                auto node = std::make_unique<ExprNode>();
                node->kind = (op == '*') ? ExprNode::Mul : ExprNode::Div;
                node->left = std::move(lhs);
                node->right = std::move(rhs);
                lhs = std::move(node);
            } else {
                break;
            }
        }
        return lhs;
    }

    std::unique_ptr<ExprNode> parse_power() {
        auto lhs = parse_primary();
        if (!lhs) return nullptr;
        skip_ws();
        if (pos + 1 < s.size() && s[pos] == '*' && s[pos + 1] == '*') {
            pos += 2;
            auto rhs = parse_power(); // right-associative like Python **
            if (!rhs) return nullptr;
            auto node = std::make_unique<ExprNode>();
            node->kind = ExprNode::Pow;
            node->left = std::move(lhs);
            node->right = std::move(rhs);
            return node;
        }
        return lhs;
    }

    std::unique_ptr<ExprNode> parse_primary() {
        skip_ws();
        if (pos >= s.size()) return nullptr;
        if (s[pos] == '(') {
            ++pos;
            auto inner = parse_expr();
            skip_ws();
            if (!inner || pos >= s.size() || s[pos] != ')') return nullptr;
            ++pos;
            return inner;
        }
        if (is_ascii_digit(s[pos])) {
            size_t b = pos;
            while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            // Reject decimal float literals (not int in Python AST)
            if (pos < s.size() && s[pos] == '.') return nullptr;
            std::string num = s.substr(b, pos - b);
            if (num.size() > 1 && num[0] == '0') return nullptr;
            auto node = std::make_unique<ExprNode>();
            node->kind = ExprNode::IntLit;
            try {
                node->val = std::stoll(num);
            } catch (...) {
                return nullptr;
            }
            return node;
        }
        return nullptr;
    }
};

/* ============================================================================
 * Relational Scope (moc_count_relational_scope.py)
 * ============================================================================ */

const std::set<std::string> &rel_articles() {
    static const std::set<std::string> k = {"a", "an", "the"};
    return k;
}
const std::set<std::string> &rel_prep() {
    static const std::set<std::string> k = {"at",   "in",   "on",   "of",   "with",   "by",  "to",
                                            "for",  "from", "into", "across", "over", "as"};
    return k;
}
const std::set<std::string> &rel_modals() {
    static const std::set<std::string> k = {"can",   "could", "may",    "might", "must",
                                            "would", "shall", "should", "will"};
    return k;
}
const std::set<std::string> &rel_generic() {
    static const std::set<std::string> k = {
        "a",     "an",   "the",   "at",    "in",     "on",    "of",    "with", "by",    "to",
        "for",   "from", "into",  "across","over",   "as",    "can",   "could","may",   "might",
        "must",  "would","shall", "should","will",   "i",     "we",    "you",  "he",    "she",
        "they",  "it",   "them",  "me",    "us",     "my",    "our",   "their","its",   "his",
        "her",   "your", "is",    "are",   "was",    "were",  "being", "been", "be",    "and",
        "or",    "has",  "have",  "do",    "does",   "how",   "many",  "there","that",  "this",
        "these", "those"};
    return k;
}
const std::set<std::string> &rel_polarity() {
    static const std::set<std::string> k = {
        "not",   "no",     "nor",     "neither", "never",     "without", "cannot",
        "whether", "if",   "unless",  "except",  "but",       "only",    "instead",
        "otherwise", "until", "provided", "despite"};
    return k;
}
const std::set<std::string> &rel_universal() {
    static const std::set<std::string> k = {"every", "each", "all"};
    return k;
}
const std::set<std::string> &rel_conditional() {
    static const std::set<std::string> k = {"whether",  "unless",  "otherwise", "despite",
                                            "if",       "nor",     "provided",  "except",
                                            "instead",  "when",    "whose",     "unles",
                                            "although"};
    return k;
}
const std::set<std::string> &rel_extreme() {
    static const std::set<std::string> k = {"more", "least", "most", "fewer", "less", "than"};
    return k;
}
const std::set<std::string> &rel_uncertain() {
    static const std::set<std::string> k = {"perhaps", "maybe", "unsure", "possibly", "unknown",
                                            "uncertain"};
    return k;
}
const std::set<std::string> &rel_relative() {
    static const std::set<std::string> k = {"which", "whose", "where", "that",
                                            "when",  "if",    "provided", "except"};
    return k;
}

bool set_intersects(const std::set<std::string> &a, const std::set<std::string> &b) {
    for (const auto &x : a) {
        if (b.count(x)) return true;
    }
    return false;
}

bool proof_meaningful(const std::vector<std::string> &pat) {
    for (const auto &w : pat) {
        if (is_all_ascii_alpha(w) && !rel_generic().count(w) && !rel_universal().count(w)) {
            return true;
        }
    }
    return false;
}

/* Router policy helper matching moc_router_cycle._policy & _enqueue */
std::string router_teaching_mode(const fs::path &store_dir) {
    const char *env = std::getenv("ANPM_ROUTER_TEACHING");
    std::string mode = (env && *env) ? std::string(env) : "auto";
    if (mode != "auto" && mode != "on" && mode != "off" && mode != "manual") {
        throw ValueError("Unknown router teaching mode");
    }
    if (mode == "auto") {
        const char *chk = std::getenv("ANPM_CHECKPOINT_DIR");
        fs::path personal;
        if (chk && *chk) {
            personal = fs::path(chk);
        } else {
            const char *xdg = std::getenv("XDG_STATE_HOME");
            const char *home = std::getenv("HOME");
            fs::path state_root = (xdg && *xdg) ? fs::path(xdg) : (fs::path(home ? home : "") / ".local/state");
            personal = state_root / "anpm/pathways";
        }
        std::error_code ec1, ec2;
        fs::path p1 = fs::weakly_canonical(store_dir, ec1);
        fs::path p2 = fs::weakly_canonical(personal, ec2);
        mode = (p1 == p2) ? "on" : "off";
    }
    return mode;
}

json router_enqueue(const fs::path &store_dir, const json &item) {
    std::string mode = router_teaching_mode(store_dir);
    if (mode == "off") return {{"decision", "disabled"}};
    if (!item.contains("prompt") || !item["prompt"].is_string() ||
        trim_ws(item["prompt"].get<std::string>()).empty()) {
        throw ValueError("Missing original request");
    }
    std::string kind = item.at("kind").get<std::string>();
    bool is_agenda = (kind == "facet" || kind == "inquiry" || kind == "boundary" || kind == "component");
    std::string identity =
        is_agenda ? item.at("agenda_key").get<std::string>()
                  : (item.contains("review_key") && item["review_key"].is_string()
                         ? item["review_key"].get<std::string>()
                         : item.at("teacher_id").get<std::string>());
    std::string key_in = kind;
    key_in.push_back('\0');
    key_in.append(identity);
    std::string key = sha256_hex(key_in);

    fs::path root = store_dir / "router-teaching-v1";
    FileLockGuard lk(root / "mail.lock");
    fs::path pending = root / "pending" / (key + ".json");
    fs::path done = root / "done" / (key + ".json");
    std::optional<json> existing;
    if (fs::is_regular_file(pending)) existing = read_json_file(pending);
    else if (fs::is_regular_file(done)) existing = read_json_file(done);

    bool duplicate = existing.has_value();
    if (duplicate && !is_agenda) {
        for (const char *k : {"kind", "prompt", "teacher_id", "teacher_answer", "teacher_module_sha256"}) {
            json v1 = existing->contains(k) ? existing->at(k) : json(nullptr);
            json v2 = item.contains(k) ? item.at(k) : json(nullptr);
            if (v1 != v2) {
                throw ValueError("Conflicting fallback observations claim the same teacher request ID");
            }
        }
    }
    if (!duplicate) {
        json saved = item;
        saved["id"] = key;
        saved["created_at"] = std::chrono::duration<double>(
                                  std::chrono::system_clock::now().time_since_epoch())
                                  .count();
        saved["attempts"] = 0;
        save_json_atomic(pending, saved);
    }
    return {{"decision", duplicate ? "duplicate" : "queued"}, {"id", key}, {"work_id", key}};
}

std::optional<std::pair<int, json>> predicate_latest(const StoreGuard &store) {
    if (!store.lookup_execution(predicate_contract_key(0))) return std::nullopt;
    int lo = 0, hi = 1;
    while (store.lookup_execution(predicate_contract_key(hi)).has_value()) {
        lo = hi;
        hi *= 2;
    }
    while (hi - lo > 1) {
        int mid = (lo + hi) / 2;
        if (store.lookup_execution(predicate_contract_key(mid)).has_value()) lo = mid;
        else hi = mid;
    }
    auto rec = store.lookup_execution(predicate_contract_key(lo));
    if (!rec) return std::nullopt;
    return std::make_pair(lo, rec->at("program"));
}

std::optional<std::pair<int, json>> relational_latest(const StoreGuard &store) {
    if (!store.lookup_execution(relational_contract_key(0))) return std::nullopt;
    int a = 0, b = 1;
    while (store.lookup_execution(relational_contract_key(b)).has_value()) {
        a = b;
        b *= 2;
    }
    while (b - a > 1) {
        int m = (a + b) / 2;
        if (store.lookup_execution(relational_contract_key(m)).has_value()) a = m;
        else b = m;
    }
    auto rec = store.lookup_execution(relational_contract_key(a));
    if (!rec) return std::nullopt;
    return std::make_pair(a, rec->at("program"));
}

} // namespace

/* ============================================================================
 * Public Internal Scope Definitions
 * ============================================================================ */

std::string scope_lemma(std::string_view word) {
    std::string w = utf8_casefold(word);
    if (w.size() > 4 && ends_with(w, "ies")) return w.substr(0, w.size() - 3) + "y";
    if (w.size() > 4 && (ends_with(w, "xes") || ends_with(w, "ches") || ends_with(w, "shes"))) {
        return w.substr(0, w.size() - 2);
    }
    if (w.size() > 3 && ends_with(w, "s") && !ends_with(w, "ss") && !ends_with(w, "is") &&
        !ends_with(w, "us")) {
        return w.substr(0, w.size() - 1);
    }
    return w;
}

std::vector<WordTok> scope_words(std::string_view text) {
    std::string s(text);
    auto idx = Utf8Index::build(s);
    auto ns_vec = number_spans(text);
    std::unordered_map<size_t, NumberSpan> ns;
    for (const auto &n : ns_vec) ns[n.start] = n;
    std::vector<WordTok> result;
    size_t cp_end = 0;
    size_t i = 0, n_cp = idx.cp_len();
    while (i < n_cp) {
        uint32_t cp = idx.cps[i];
        if (is_unicode_space(cp)) {
            ++i;
            continue;
        }
        size_t j = i + 1;
        if (is_unicode_letter(cp)) {
            while (j < n_cp && is_unicode_letter(idx.cps[j])) ++j;
        } else if (is_unicode_digit(cp)) {
            while (j < n_cp && is_unicode_digit(idx.cps[j])) ++j;
        } else if (cp == '_') {
            ++i;
            continue;
        }
        if (i < cp_end) {
            i = j;
            continue;
        }
        auto it = ns.find(i);
        if (it != ns.end()) {
            cp_end = it->second.end;
            result.push_back({"#" + std::to_string(it->second.value), i, cp_end});
        } else {
            result.push_back({scope_lemma(idx.slice(s, i, j)), i, j});
        }
        i = j;
    }
    return result;
}

std::vector<std::pair<std::vector<WordTok>, bool>> scope_parts(const std::vector<WordTok> &tokens) {
    std::vector<std::pair<std::vector<WordTok>, bool>> result;
    std::vector<WordTok> cur;
    for (const auto &w : tokens) {
        if (w.text == "," || w.text == "and" || w.text == "." || w.text == ";" ||
            w.text == "?" || w.text == "!") {
            if (!cur.empty()) {
                result.emplace_back(std::move(cur), w.text == "?");
                cur.clear();
            } else if (w.text == "?" && !result.empty()) {
                result.back().second = true;
            }
        } else {
            cur.push_back(w);
        }
    }
    if (!cur.empty()) result.emplace_back(std::move(cur), false);
    return result;
}

std::optional<std::pair<size_t, size_t>> scope_literal(std::string_view prompt,
                                                       std::string_view quote) {
    std::string q = rtrim_chars(utf8_casefold(trim_ws(quote)), ".?!");
    if (q.empty()) return std::nullopt;
    std::string p = utf8_casefold(prompt);
    size_t first = p.find(q);
    if (first == std::string::npos) return std::nullopt;
    // Python str.count is non-overlapping
    if (p.find(q, first + q.size()) != std::string::npos) return std::nullopt;
    auto pidx = Utf8Index::build(p);
    size_t cp0 = pidx.byte_to_cp(first);
    size_t cp1 = pidx.byte_to_cp(first + q.size());
    return std::make_pair(cp0, cp1);
}

std::optional<std::pair<size_t, size_t>> scope_list(std::string_view prompt,
                                                    const json &annotation) {
    auto span = scope_literal(prompt, annotation.value("choices_span", ""));
    if (!span) return std::nullopt;
    std::string text = utf8_casefold(utf8_slice(prompt, span->first, span->second));
    static const std::regex kSplit(R"(\s*,\s*(?:or\s+)?|\s+or\s+)");
    static const std::regex kArt(R"(^(?:a|an)\s+)");
    static const std::regex kField(R"([a-z]+(?:[ -][a-z]+){0,2})");
    std::vector<std::string> fields;
    std::sregex_token_iterator it(text.begin(), text.end(), kSplit, -1), end;
    for (; it != end; ++it) {
        fields.push_back(std::regex_replace(trim_ws(it->str()), kArt, ""));
    }
    if (static_cast<int>(fields.size()) != annotation.value("choices", -1)) return std::nullopt;
    std::set<std::string> uniq(fields.begin(), fields.end());
    if (uniq.size() != fields.size()) return std::nullopt;
    for (const auto &f : fields) {
        if (!std::regex_match(f, kField)) return std::nullopt;
    }
    return span;
}

std::vector<std::string> scope_marked(const std::vector<WordTok> &tokens, std::string_view,
                                      const json &spans, const json &fixed,
                                      const std::map<std::string, std::string> &nouns) {
    std::vector<std::string> result;
    result.reserve(tokens.size());
    for (const auto &w : tokens) {
        std::string tag;
        for (const auto &r : kRoles) {
            if (spans.is_object() && spans.contains(r) && spans[r].is_object() &&
                spans[r].value("start", static_cast<size_t>(-1)) == w.start &&
                spans[r].value("end", static_cast<size_t>(-1)) == w.end) {
                tag = r;
                break;
            }
        }
        if (!tag.empty()) {
            bool is_fixed = !fixed.is_object() || fixed.value(tag, true);
            result.push_back("$" + tag + (is_fixed ? ("=" + w.text.substr(1)) : ""));
        } else {
            std::vector<std::string> matches;
            for (const auto &n : kNouns) {
                auto it = nouns.find(n);
                if (it != nouns.end() && it->second == w.text) matches.push_back(n);
            }
            result.push_back(matches.size() == 1 ? ("@" + matches[0]) : w.text);
        }
    }
    return result;
}

bool scope_positive(const json &row, std::map<std::string, std::string> &typed_out,
                    json &patterns_out, json &guards_out) {
    typed_out.clear();
    patterns_out = json::array();
    guards_out = json::array();
    std::string source = row.at("prompt").get<std::string>();
    const auto &a = row.at("annotation");
    json spans = row.value("spans", json::object());
    json fixed = row.value("fixed", json::object());
    if (!spans.is_object() || !spans.contains("slots") || !spans["slots"].is_object()) return false;
    bool has_c_span = spans.contains("choices") && spans["choices"].is_object();
    std::optional<std::pair<size_t, size_t>> enum_sp;
    if (!has_c_span) {
        enum_sp = scope_list(source, a);
        if (!enum_sp) return false;
    }
    auto tokens = scope_words(source);
    json names_obj = row.value("names", json::object());
    for (const auto &role : kNouns) {
        std::string nm = trim_ws(names_obj.value(role + "_noun", ""));
        if (is_all_ascii_alpha(nm)) {
            std::string lm = scope_lemma(nm);
            for (const auto &t : tokens) {
                if (t.text == lm) {
                    typed_out[role] = lm;
                    break;
                }
            }
        }
    }
    for (const auto &[seg, is_q] : scope_parts(tokens)) {
        patterns_out.push_back(
            json::array({scope_marked(seg, source, spans, fixed, typed_out), is_q, 0}));
    }
    for (int i = 0; i < 4; ++i) {
        auto loc = scope_literal(source, a.value(kGuards[i] + "_evidence", ""));
        if (!loc) continue;
        std::vector<WordTok> cut;
        for (const auto &w : tokens) {
            if (loc->first <= w.start && w.end <= loc->second && w.text != "," && w.text != "and" &&
                w.text != "." && w.text != ";" && w.text != "?" && w.text != "!") {
                cut.push_back(w);
            }
        }
        if (cut.size() >= 2) {
            guards_out.push_back(
                json::array({scope_marked(cut, source, spans, fixed, typed_out), 1 << i}));
        }
    }
    if (enum_sp) {
        std::vector<std::string> cut;
        for (const auto &w : tokens) {
            if (enum_sp->first <= w.start && w.end <= enum_sp->second && w.text != "," &&
                w.text != "and") {
                cut.push_back(w.text);
            }
        }
        if (cut.empty()) return false;
        guards_out.push_back(json::array({cut, 16 + a.at("choices").get<int>()}));
    }
    return true;
}

bool unresolved_alternative(std::string_view text) {
    static const std::regex kWhether(R"(\bwhether\b)", std::regex::icase);
    std::string s(text);
    return std::regex_search(s, kWhether);
}

json enforce_asserted_scope(const json &row) {
    if (!unresolved_alternative(row.value("prompt", ""))) return row;
    json out = row;
    out["qualified"] = false;
    out["unasserted_scope"] = "An embedded whether-question leaves an alternative unasserted.";
    return out;
}

json scope_build_model(const json &rows) {
    std::map<std::pair<std::vector<std::string>, bool>, std::string> units;
    std::map<std::pair<std::vector<std::string>, int>, std::string> witnesses;
    std::map<std::vector<std::string>, int> enumerations;
    std::map<std::string, std::set<std::string>> names;
    std::set<std::vector<std::string>> forbidden;
    std::set<std::string> vetoes;
    json pins = json::array();
    json full = json::object();

    for (const auto &raw_row : rows) {
        json row = enforce_asserted_scope(raw_row);
        std::string prompt = row.at("prompt").get<std::string>();
        auto pwords = scope_words(prompt);
        if (!row.value("qualified", false)) {
            vetoes.insert(source_id_from_words(pwords));
            const auto &a = row.at("annotation");
            for (const auto &g : kGuards) {
                if (a.value(g, false)) continue;
                auto span = scope_literal(prompt, a.value(g + "_evidence", ""));
                if (span) {
                    std::vector<std::string> toks;
                    for (const auto &w : scope_words(utf8_slice(prompt, span->first, span->second))) {
                        if (w.text != "," && w.text != "and" && w.text != "." && w.text != ";" &&
                            w.text != "?" && w.text != "!") {
                            toks.push_back(w.text);
                        }
                    }
                    if (toks.size() > 1) forbidden.insert(std::move(toks));
                }
            }
            continue;
        }
        std::map<std::string, std::string> named;
        json patterns, guards;
        if (!scope_positive(row, named, patterns, guards)) continue;
        auto numbers = number_spans(prompt);
        json spans = row.value("spans", json::object());
        json fixed = row.value("fixed", json::object());
        std::set<size_t> variable_starts;
        for (const auto &role : kRoles) {
            if (spans.is_object() && spans.contains(role) && spans[role].is_object() &&
                !(fixed.is_object() ? fixed.value(role, true) : true)) {
                variable_starts.insert(spans[role].at("start").get<size_t>());
            }
        }
        json restrictions = json::array();
        for (size_t i = 0; i < numbers.size(); ++i) {
            if (!variable_starts.count(numbers[i].start)) {
                restrictions.push_back(json::array({static_cast<int>(i), numbers[i].value}));
            }
        }
        std::string full_id = source_id_from_words(pwords);
        if (!restrictions.empty()) pins.push_back(json::array({full_id, restrictions}));

        json ports = json::array();
        bool consistent = true;
        for (const auto &role : kRoles) {
            if (spans.is_object() && spans.contains(role) && spans[role].is_object()) {
                size_t st = spans[role].at("start").get<size_t>();
                int pos = -1;
                for (size_t i = 0; i < numbers.size(); ++i) {
                    if (numbers[i].start == st) {
                        pos = static_cast<int>(i);
                        break;
                    }
                }
                if (pos < 0) {
                    consistent = false;
                    break;
                }
                ports.push_back(json::array({"number", pos}));
            } else if (role == "choices" && scope_list(prompt, row.at("annotation")).has_value()) {
                ports.push_back(json::array({"list", row.at("annotation").at("choices").get<int>()}));
            } else {
                consistent = false;
                break;
            }
        }
        std::string src_label = row.at("label_id").get<std::string>();
        if (consistent) {
            if (full.contains(full_id) && full[full_id].at(0) != ports) {
                vetoes.insert(full_id);
            } else {
                full[full_id] = json::array({ports, src_label});
            }
        }
        for (const auto &[k, nm] : named) names[k].insert(nm);
        for (const auto &p : patterns) {
            units.emplace(std::make_pair(p.at(0).get<std::vector<std::string>>(), p.at(1).get<bool>()),
                          src_label);
        }
        for (const auto &g : guards) {
            auto pat = g.at(0).get<std::vector<std::string>>();
            int bit = g.at(1).get<int>();
            if (bit >= 16) enumerations[pat] = bit - 16;
            else witnesses[{pat, bit}] = src_label;
        }
    }

    json names_j = json::object();
    for (const auto &[k, v] : names) names_j[k] = std::vector<std::string>(v.begin(), v.end());
    json units_j = json::array();
    for (const auto &[pq, s] : units) units_j.push_back(json::array({pq.first, pq.second, s}));
    json guards_j = json::array();
    for (const auto &[pg, s] : witnesses) guards_j.push_back(json::array({pg.first, pg.second, s}));
    json lists_j = json::array();
    for (const auto &[p, v] : enumerations) lists_j.push_back(json::array({p, v}));
    json forb_j = json::array();
    for (const auto &f : forbidden) forb_j.push_back(f);

    return {{"literal_pins", true},
            {"names", names_j},
            {"units", units_j},
            {"guards", guards_j},
            {"lists", lists_j},
            {"forbidden", forb_j},
            {"denied_sources", std::vector<std::string>(vetoes.begin(), vetoes.end())},
            {"source_pins", pins},
            {"full_sources", full}};
}

std::optional<std::pair<Dimensions, json>> scope_model_predict(const json &model,
                                                               const std::string &prompt) {
    ScopeModelImpl impl(model);
    return impl.predict(prompt);
}

bool scope_model_permits_new_reading(const json &model, const std::string &prompt) {
    ScopeModelImpl impl(model);
    return impl.permits_new_reading(prompt);
}

bool scope_model_consistent_cardinal(const json &model, const Dimensions &dims,
                                     const std::string &prompt) {
    ScopeModelImpl impl(model);
    std::vector<std::string> flat;
    for (const auto &[seg, _] : scope_parts(scope_words(prompt))) {
        for (const auto &w : seg) flat.push_back(w.text);
    }
    return impl.consistent_cardinal(dims, flat);
}

std::optional<std::pair<std::optional<Dimensions>, json>> inspect_scope(const StoreGuard &store,
                                                                        const std::string &prompt) {
    if (unresolved_alternative(prompt)) return std::nullopt;
    if (Utf8Index::build(prompt).cp_len() > 650) return std::nullopt;

    if (number_spans(prompt).empty()) {
        auto possible = set_language_lookup(store, prompt);
        if (!possible) return std::nullopt;
        auto prev = scope_latest(store);
        if (!prev) return std::nullopt;
        json auth_json = decode_b85_zlib_json(prev->second.at(1).get<std::string>(), 8000000);
        ScopeModelImpl auth(auth_json);
        std::vector<std::string> flat;
        for (const auto &[seg, _] : scope_parts(scope_words(prompt))) {
            for (const auto &w : seg) flat.push_back(w.text);
        }
        if (auth.permits_new_reading(prompt) && auth.consistent_cardinal(possible->first, flat)) {
            return std::make_pair(std::optional<Dimensions>(possible->first), possible->second);
        }
        return std::nullopt;
    }

    auto pair = scope_latest(store);
    if (!pair) return std::nullopt;
    int generation = pair->first;
    const json &program = pair->second;
    if (!program.is_array() || program.size() != 2 ||
        program[0].get<std::string>() != kScopeFormat) {
        return std::nullopt;
    }
    json model_json = decode_b85_zlib_json(program[1].get<std::string>(), 8000000);
    ScopeModelImpl model(model_json);
    auto decision = model.predict(prompt);
    if (decision) {
        decision->second["rule_id"] = contract_id_str(scope_contract_key(generation));
        decision->second["generation"] = generation;
        return std::make_pair(std::optional<Dimensions>(decision->first), decision->second);
    }
    if (model.permits_new_reading(prompt)) {
        auto composed = math_language_lookup(store, prompt);
        if (!composed) composed = set_language_lookup(store, prompt);
        if (!composed) composed = code_domain_lookup(store, prompt);
        if (!composed) composed = predicate_store_lookup(store, prompt);
        if (!composed) composed = tiles_lookup(store, prompt);
        if (!composed) composed = finite_relations_lookup(store, prompt);
        if (!composed) composed = relational_store_lookup(store, prompt);
        if (!composed) composed = sequence_lookup(store, prompt);
        if (!composed) composed = narratives_lookup(store, prompt, model_json);
        if (composed) {
            std::vector<std::string> flat;
            for (const auto &[seg, _] : scope_parts(scope_words(prompt))) {
                for (const auto &w : seg) flat.push_back(w.text);
            }
            if (model.consistent_cardinal(composed->first, flat)) {
                return std::make_pair(std::optional<Dimensions>(composed->first), composed->second);
            }
        }
    }
    auto nom = model.nominate(prompt);
    if (nom) {
        json details = nom->second;
        details["rule_id"] = contract_id_str(scope_contract_key(generation));
        details["generation"] = generation;
        details["authority"] = "nomination_only";
        details["reason"] = "Lexical similarity does not establish the required conditions.";
        return std::make_pair(std::nullopt, details);
    }
    return std::nullopt;
}

std::optional<std::pair<Dimensions, json>> bind_scope(const StoreGuard &store,
                                                      const std::string &prompt) {
    auto dec = inspect_scope(store, prompt);
    if (!dec || !dec->first) return std::nullopt;
    return std::make_pair(*dec->first, dec->second);
}

std::vector<std::string> classifier_literals(std::string_view text) {
    std::vector<std::string> out;
    for (const auto &x : scope_words(text)) {
        if (x.text != "." && x.text != "," && x.text != "?" && x.text != ";" && x.text != "and" &&
            x.text != "!") {
            out.push_back(x.text);
        }
    }
    return out;
}

json lexical_scope_build(const json &rows, const json &hints, const json &role_records) {
    std::map<std::string, std::set<std::string>> names;
    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        auto plits = classifier_literals(r.at("prompt").get<std::string>());
        std::set<std::string> pset(plits.begin(), plits.end());
        for (const auto &role : kNouns) {
            auto w = classifier_literals(r.value("names", json::object()).value(role + "_noun", ""));
            if (w.size() == 1 && pset.count(w[0])) names[role].insert(w[0]);
        }
    }
    std::map<std::string, std::set<std::vector<std::string>>> pos, neg;
    std::set<std::vector<std::string>> unit_pos, unit_neg;
    std::map<std::string, std::set<std::map<std::string, double>>> contexts, cue;
    std::set<std::string> totals;
    json fixed = json::array();

    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        auto ts = scope_words(r.at("prompt").get<std::string>());
        for (const auto &role : kNouns) {
            auto noun = classifier_literals(r.value("names", json::object()).value(role + "_noun", ""));
            if (noun.size() != 1) continue;
            for (size_t i = 0; i < ts.size(); ++i) {
                if (ts[i].text == noun[0]) contexts[role].insert(cls_noun_features(ts, i));
            }
        }
    }

    for (const auto &r : rows) {
        std::string text = r.at("prompt").get<std::string>();
        auto toks = scope_words(text);
        const auto &a = r.at("annotation");
        std::vector<std::vector<std::string>> clauses;
        for (const auto &[seg, _] : scope_parts(toks)) {
            std::vector<std::string> raw;
            for (const auto &w : seg) raw.push_back(w.text);
            clauses.push_back(cls_canon(raw, names));
        }
        if (r.value("qualified", false)) {
            for (const auto &c : clauses) unit_pos.insert(c);
            json spans = r.value("spans", json::object());
            auto opts = number_spans(text);
            std::optional<std::pair<size_t, size_t>> enum_sp;
            if (!(spans.is_object() && spans.contains("choices") && spans["choices"].is_object())) {
                enum_sp = scope_list(text, a);
                if (enum_sp) {
                    opts.push_back({enum_sp->first, enum_sp->second, "", a.at("choices").get<int>()});
                }
            }
            for (const auto &opt : opts) {
                std::string label = "other";
                for (const auto &role : kRoles) {
                    if (spans.is_object() && spans.contains(role) && spans[role].is_object() &&
                        spans[role].value("start", static_cast<size_t>(-1)) == opt.start &&
                        spans[role].value("end", static_cast<size_t>(-1)) == opt.end) {
                        label = role;
                        break;
                    }
                }
                if (enum_sp && opt.start == enum_sp->first && opt.end == enum_sp->second) {
                    label = "choices";
                }
                cue[label].insert(cls_role_context(toks, opt.start, opt.end, names));
            }
            if (r.contains("dependencies") && r["dependencies"].is_object()) {
                for (auto &[role, dep] : r["dependencies"].items()) {
                    auto patt = cls_canon(classifier_literals(dep.at("quote").get<std::string>()), names);
                    if (!patt.empty()) fixed.push_back(json::array({patt, role, dep.at("value")}));
                }
            }
        } else {
            for (const auto &c : clauses) unit_neg.insert(c);
        }
        for (const auto &key : kGuards) {
            std::string quote = a.value(key + "_evidence", "");
            if (scope_literal(text, quote)) {
                auto norm = cls_canon(classifier_literals(quote), names);
                if (!norm.empty()) {
                    if (r.value("qualified", false) && a.value(key, false)) pos[key].insert(norm);
                    else if (!a.value(key, false)) neg[key].insert(norm);
                }
            }
        }
        for (const auto &cl : clauses) totals.insert(cl.begin(), cl.end());
    }

    for (const auto &r : role_records) {
        if (!r.contains("source_roles") || !r["source_roles"].is_object()) continue;
        const auto &positions = r["source_roles"];
        if (!(positions.size() == 2 && positions.contains("choices") && positions.contains("slots"))) {
            continue;
        }
        std::string source = r.at("prompt").get<std::string>();
        auto ts = scope_words(source);
        for (const auto &k : kRoles) {
            const auto &x = positions.at(k);
            size_t st = x.at("start").get<size_t>(), en = x.at("end").get<size_t>();
            if (utf8_slice(source, st, en) != x.at("text").get<std::string>()) continue;
            if (x.value("kind", "") == "enumeration") continue;
            cue[k].insert(cls_role_context(ts, st, en, names));
        }
    }

    for (const auto &h : hints) {
        std::string g = h.value("guard", "");
        if (g == "unrestricted") {
            auto nv = cls_canon(classifier_literals(h.at("negative").get<std::string>()), names);
            auto pv = cls_canon(classifier_literals(h.at("positive").get<std::string>()), names);
            if (nv.size() >= 2 && pv.size() >= 2) {
                unit_neg.insert(nv);
                unit_pos.insert(pv);
                totals.insert(pv.begin(), pv.end());
                totals.insert(nv.begin(), nv.end());
            }
        }
        if (std::find(kGuards.begin(), kGuards.end(), g) != kGuards.end()) {
            auto pv = cls_canon(classifier_literals(h.at("positive").get<std::string>()), names);
            if (pv.size() >= 2) {
                pos[g].insert(pv);
                totals.insert(pv.begin(), pv.end());
            }
            auto nv = cls_canon(classifier_literals(h.at("negative").get<std::string>()), names);
            if (nv.size() >= 2) {
                neg[g].insert(nv);
                totals.insert(nv.begin(), nv.end());
            }
        }
    }

    json names_j = json::object(), pos_j = json::object(), neg_j = json::object();
    for (const auto &[k, v] : names) names_j[k] = std::vector<std::string>(v.begin(), v.end());
    for (const auto &[k, v] : pos) pos_j[k] = std::vector<std::vector<std::string>>(v.begin(), v.end());
    for (const auto &[k, v] : neg) neg_j[k] = std::vector<std::vector<std::string>>(v.begin(), v.end());
    std::vector<std::vector<std::string>> neg_only;
    for (const auto &u : unit_neg) {
        if (!unit_pos.count(u)) neg_only.push_back(u);
    }
    json roles_j = json::object(), nctx_j = json::object();
    for (const char *k : {"choices", "slots", "other"}) {
        json arr = json::array();
        for (const auto &m : cue[k]) arr.push_back(m);
        roles_j[k] = arr;
    }
    for (const auto &k : kNouns) {
        json arr = json::array();
        for (const auto &m : contexts[k]) arr.push_back(m);
        nctx_j[k] = arr;
    }
    return {{"names", names_j},
            {"pos", pos_j},
            {"neg", neg_j},
            {"pos_units", std::vector<std::vector<std::string>>(unit_pos.begin(), unit_pos.end())},
            {"neg_units", neg_only},
            {"roles", roles_j},
            {"noun_contexts", nctx_j},
            {"vocabulary", std::vector<std::string>(totals.begin(), totals.end())},
            {"fixed", fixed}};
}

std::optional<std::pair<Dimensions, json>> lexical_scope_predict(const json &data,
                                                                 const std::string &prompt) {
    LexicalScopeModel m(data);
    return m.predict(prompt);
}

std::pair<std::optional<json>, json> lexical_qualification(const json &rows, const json &hints,
                                                           const json &role_records,
                                                           const json &validation) {
    json base = default_classifier_settings();
    std::vector<std::pair<std::string, json>> configs = {
        {"strict", base},
        {"medium", [&]() {
             json c = base;
             c["unit"] = 0.32;
             c["guard"] = 0.44;
             c["role"] = 0.24;
             c["unknown_fraction"] = 0.34;
             return c;
         }()},
        {"broad", [&]() {
             json c = base;
             c["unit"] = 0.23;
             c["guard"] = 0.40;
             c["role"] = 0.17;
             c["unknown_fraction"] = 0.44;
             return c;
         }()},
        {"widest", [&]() {
             json c = base;
             c["unit"] = 0.17;
             c["guard"] = 0.37;
             c["role"] = 0.10;
             c["unknown_fraction"] = 0.5;
             return c;
         }()},
    };
    json full_data = lexical_scope_build(rows, hints, role_records);
    std::set<std::string> group_set;
    for (const auto &r : rows) {
        if (r.value("qualified", false) && r.contains("source_group") &&
            r["source_group"].is_string() && !r["source_group"].get<std::string>().empty()) {
            group_set.insert(r["source_group"].get<std::string>());
        }
    }
    std::vector<std::string> groups(group_set.begin(), group_set.end());
    std::vector<std::pair<json, json>> folds;
    if (groups.size() >= 3) {
        for (size_t i = 0; i < 3; ++i) {
            std::set<std::string> held;
            for (size_t j = i; j < groups.size(); j += 3) held.insert(groups[j]);
            json training = json::array(), scoring = json::array();
            std::set<std::string> held_text;
            for (const auto &r : rows) {
                std::string g = r.value("source_group", "");
                if (held.count(g)) {
                    scoring.push_back(r);
                    held_text.insert(r.at("prompt").get<std::string>());
                } else {
                    training.push_back(r);
                }
            }
            json prior = json::array();
            for (const auto &rr : role_records) {
                if (!held_text.count(rr.at("prompt").get<std::string>())) prior.push_back(rr);
            }
            folds.emplace_back(lexical_scope_build(training, hints, prior), scoring);
        }
    }

    struct Cand {
        json data;
        json summary;
        int right = 0;
        bool qualified = false;
    };
    std::vector<Cand> candidates;
    for (const auto &[name, cfg] : configs) {
        json data = full_data;
        data["settings"] = cfg;
        LexicalScopeModel full(data);
        json errors = json::array(), hits = json::array();
        auto check_all = [&](const json &arr) {
            for (const auto &r : arr) {
                auto hit = full.predict(r.at("prompt").get<std::string>());
                if (hit && !row_correct(hit, r)) errors.push_back(r.at("label_id"));
            }
        };
        check_all(rows);
        check_all(validation);
        int right = 0;
        for (size_t i = 0; i < folds.size(); ++i) {
            json pdata = folds[i].first;
            pdata["settings"] = cfg;
            LexicalScopeModel pm(pdata);
            for (const auto &r : folds[i].second) {
                auto hit = pm.predict(r.at("prompt").get<std::string>());
                if (hit) {
                    bool ok = row_correct(hit, r);
                    hits.push_back(
                        {{"source", r.at("label_id")}, {"fold", static_cast<int>(i)}, {"correct", ok}});
                    if (ok) ++right;
                }
            }
        }
        int external = 0;
        for (const auto &r : validation) {
            if (r.value("qualified", false)) {
                auto h = full.predict(r.at("prompt").get<std::string>());
                if (h && row_correct(h, r)) ++external;
            }
        }
        bool qual = errors.empty() && right > 0 && right == static_cast<int>(hits.size());
        json summary = {{"setting", name},
                        {"cross_source_correct", right},
                        {"cross_source_hits", static_cast<int>(hits.size())},
                        {"external_transfer", external},
                        {"wrong", errors},
                        {"folds", hits},
                        {"qualified", qual}};
        candidates.push_back({std::move(data), std::move(summary), right, qual});
    }
    const Cand *winner = nullptr;
    for (const auto &c : candidates) {
        if (c.qualified && (!winner || c.right > winner->right)) winner = &c;
    }
    if (!winner) {
        for (const auto &c : candidates) {
            if (!winner || c.right > winner->right) winner = &c;
        }
    }
    json best = winner->summary;
    json all_c = json::array();
    for (const auto &c : candidates) all_c.push_back(c.summary);
    best["candidates"] = all_c;
    if (winner->qualified) return {winner->data, best};
    return {std::nullopt, best};
}

json scope_publish(const StoreGuard &store, const json &rows, const json &validation,
                   const json &hints, const json &role_records, const json &cardinals) {
    auto gr = store.lookup_execution(repeated_choices_contract());
    if (!gr || !gr->value("numeric_qualified", false) ||
        gr->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "The qualified numerical graph is missing."}};
    }
    json model = scope_build_model(rows);
    json cards_j = json::array();
    for (const auto &d : cardinals) {
        std::vector<std::string> cue;
        for (const auto &w : scope_words(d.at("cue").get<std::string>())) cue.push_back(w.text);
        cards_j.push_back({{"role", d.at("role")}, {"cue", cue}, {"value", d.at("value")}});
    }
    model["cardinals"] = cards_j;
    std::set<std::string> ev_ids;
    for (const auto &r : rows) ev_ids.insert(r.at("label_id").get<std::string>());
    model["evidence_ids"] = std::vector<std::string>(ev_ids.begin(), ev_ids.end());

    auto [lexical, transfer] = lexical_qualification(rows, hints, role_records, validation);
    if (lexical) model["lexical"] = *lexical;

    ScopeModelImpl predictor(model);
    std::vector<json> positives, negatives;
    auto split_rows = [&](const json &arr) {
        for (const auto &r : arr) {
            if (r.value("qualified", false)) positives.push_back(r);
            else negatives.push_back(r);
        }
    };
    split_rows(rows);
    split_rows(validation);

    json bad = json::array();
    int correct = 0;
    auto check_vec = [&](const std::vector<json> &vec) {
        for (const auto &r : vec) {
            auto found = predictor.predict(r.at("prompt").get<std::string>());
            if (found) {
                if (!row_correct(found, r)) bad.push_back(r.at("label_id"));
                else ++correct;
            }
        }
    };
    check_vec(positives);
    check_vec(negatives);
    if (!bad.empty() || negatives.size() < 3 || correct < 2) {
        return {{"decision", "withheld"},
                {"wrong", bad},
                {"correct", correct},
                {"negatives", static_cast<int>(negatives.size())},
                {"lexical", transfer}};
    }
    size_t blob_len = 0;
    std::string b85 = encode_b85_zlib_json(model, &blob_len);
    json program = json::array({kScopeFormat, b85});
    FileLockGuard lk(store.dir / "count-scope-evidence" / "publish.lock");
    auto pair = scope_latest(store);
    if (pair && pair->second == program) {
        return {{"decision", "verified"},
                {"generation", pair->first},
                {"bytes", blob_len},
                {"lexical", transfer}};
    }
    if (pair) {
        json prev_json = decode_b85_zlib_json(pair->second.at(1).get<std::string>(), 8000000);
        ScopeModelImpl previous(prev_json);
        for (const auto &eid : previous.evidence_ids) {
            if (!ev_ids.count(eid)) {
                return {{"decision", "withheld"},
                        {"reason", "A newer generation contains additional observations."},
                        {"lexical", transfer}};
            }
        }
        json lost = json::array();
        for (const auto &r : positives) {
            std::string p = r.at("prompt").get<std::string>();
            if (previous.predict(p) && !predictor.predict(p)) lost.push_back(r.at("label_id"));
        }
        if (!lost.empty()) {
            return {{"decision", "withheld"},
                    {"reason", "Existing coverage regressed."},
                    {"lost", lost},
                    {"lexical", transfer}};
        }
    }
    int slot = pair ? (pair->first + 1) : 0;
    json target = scope_contract_key(slot);
    std::vector<std::string> sorted_ids;
    for (const auto &r : rows) sorted_ids.push_back(r.at("label_id").get<std::string>());
    std::sort(sorted_ids.begin(), sorted_ids.end());
    Bytes id_blob = zlib_compress_str(to_json_compact(json(sorted_ids)), 9);
    store.admit(target, program,
                {{"teacher_request_id", positives[0].at("label_id")},
                 {"proof", "Independent scope annotations, numerical checks and boundary calibration."},
                 {"source_digest", sha256_hex(id_blob)},
                 {"correct", correct},
                 {"negatives", static_cast<int>(negatives.size())}});
    return {{"decision", "admitted"},
            {"generation", slot},
            {"bytes", blob_len},
            {"correct", correct},
            {"negatives", static_cast<int>(negatives.size())},
            {"lexical", transfer}};
}

bool formula_matches(std::string_view expression, int c, int s) {
    if (expression.size() > 128) return false;
    std::string e = trim_ws(expression);
    e = replace_all(e, "^", "**");
    e = replace_all(e, "\xc3\x97", "*");
    ExprParser p{e, 0};
    auto root = p.parse_expr();
    p.skip_ws();
    if (!root || p.pos != e.size()) return false;
    if (root->kind == ExprNode::Pow) {
        return root->left && root->right && root->left->kind == ExprNode::IntLit &&
               root->right->kind == ExprNode::IntLit && root->left->val == c &&
               root->right->val == s;
    }
    if (root->kind != ExprNode::Mul) return false;
    int factors = 0;
    std::function<bool(const ExprNode *)> walk = [&](const ExprNode *n) -> bool {
        if (!n) return false;
        if (n->kind == ExprNode::Mul) return walk(n->left.get()) && walk(n->right.get());
        if (n->kind == ExprNode::IntLit && n->val == c) {
            ++factors;
            return true;
        }
        return false;
    };
    return walk(root.get()) && factors == s;
}

/* moc_count_scope_recheck.recheck */
json scope_recheck(const StoreGuard *, const json &item, const json &event, const TeacherClient &tc) {
    json rows = json::array();
    std::vector<json> cache;
    auto opt_enum = [](std::initializer_list<const char *> vals) {
        json arr = json::array();
        for (const char *v : vals) arr.push_back(v);
        return json{{"type", "string"}, {"enum", arr}};
    };
    std::string ev_source = event.at("source").get<std::string>();
    for (const auto &original : event.at("examples")) {
        json row = enforce_asserted_scope(original);
        if (row.contains("unasserted_scope")) {
            rows.push_back(row);
            continue;
        }
        std::string source = row.at("prompt").get<std::string>();
        bool all_guards = true;
        for (const auto &g : kGuards) {
            if (!row.at("annotation").value(g, false)) all_guards = false;
        }
        bool disagreement = row.value("neutral_check", json::object()).value("final_answer", "") == "UNDETERMINED";
        bool has_obj = row.contains("adversarial_review") && row["adversarial_review"].is_object() &&
                       !row["adversarial_review"].empty();
        bool has_chg = row.contains("changes") && row["changes"].is_array() && !row["changes"].empty();
        if (source != ev_source || !all_guards ||
            !(disagreement || (!row.value("qualified", false) && has_obj && has_chg))) {
            rows.push_back(row);
            continue;
        }
        const auto &a = row.at("annotation");
        json fields = {{"order", opt_enum({"SEPARATE", "COLLAPSED", "UNRESOLVED"})},
                       {"vacant", opt_enum({"ACCEPTED", "REJECTED", "UNRESOLVED"})},
                       {"reuse", opt_enum({"FREE_FOR_EVERY_CHOICE", "LIMITED", "UNRESOLVED"})},
                       {"other_filters", opt_enum({"NONE", "PRESENT", "UNRESOLVED"})},
                       {"goal", opt_enum({"NUMBER_OF_ALL_COMPLETED_OUTCOMES", "SOMETHING_ELSE", "UNRESOLVED"})},
                       {"same_places", opt_enum({"ONE_TO_ONE", "DIFFERENT_GROUPS", "UNRESOLVED"})}};
        std::string sys =
            "Judge only the supplied user text, without repairing a missing rule. Distinguish unknown from prohibited. "
            "Do complete outcomes exchanged in order remain separate? Is an outcome missing one obligatory value accepted? "
            "May any allowed value be used independently at every position? Is there any extra filter, dependency, "
            "non-product option or required member? What exactly is the output? Do the things counted as the positions "
            "and the things that receive the values correspond one-to-one in this story? Counts coinciding is insufficient. "
            "Use UNRESOLVED where the source permits more than one interpretation.";
        json judge = tc.read_or_ask(item, teacher_messages(sys, source), json_schema_obj(fields), cache);
        json proof = {{"scope_id", judge.at("id")}, {"scope", judge.at("structured")}, {"draws", json::array()}};
        const auto &sc = proof["scope"];
        bool passed = (sc.value("order", "") == "SEPARATE" && sc.value("vacant", "") == "REJECTED" &&
                       sc.value("reuse", "") == "FREE_FOR_EVERY_CHOICE" &&
                       sc.value("other_filters", "") == "NONE" &&
                       sc.value("goal", "") == "NUMBER_OF_ALL_COMPLETED_OUTCOMES" &&
                       sc.value("same_places", "") == "ONE_TO_ONE");
        if (!passed) {
            // small_assignments
            std::string small_text = source;
            std::vector<std::tuple<size_t, size_t, std::string>> edits;
            std::map<std::string, int> sizes;
            for (const auto &role : kRoles) {
                int val = a.at(role).get<int>();
                if (row.contains("spans") && row["spans"].is_object() && row["spans"].contains(role) &&
                    row["spans"][role].is_object() &&
                    !row.value("fixed", json::object()).value(role, true)) {
                    val = 2;
                    edits.emplace_back(row["spans"][role].at("start").get<size_t>(),
                                       row["spans"][role].at("end").get<size_t>(), "2");
                }
                sizes[role] = val;
            }
            std::sort(edits.begin(), edits.end(),
                      [](const auto &x, const auto &y) { return std::get<0>(x) > std::get<0>(y); });
            for (const auto &[st, en, sm] : edits) small_text = utf8_replace_span(small_text, st, en, sm);
            int c = sizes["choices"], s = sizes["slots"];
            json members;
            if (2 <= c && c <= 4 && 2 <= s && s <= 4 && ipow128(c, s) <= 16 && small_text != source) {
                std::string syms = std::string("ABCD").substr(0, static_cast<size_t>(c));
                std::set<std::string> expected;
                u128 total = ipow128(c, s);
                for (u128 idx = 0; idx < total; ++idx) {
                    u128 tmp = idx;
                    std::string w(static_cast<size_t>(s), 'A');
                    for (int k = s - 1; k >= 0; --k) {
                        w[static_cast<size_t>(k)] = syms[static_cast<size_t>(tmp % static_cast<u128>(c))];
                        tmp /= static_cast<u128>(c);
                    }
                    expected.insert(w);
                }
                std::string sym_list;
                for (size_t i = 0; i < syms.size(); ++i) {
                    if (i) sym_list += ", ";
                    sym_list.push_back(syms[i]);
                }
                std::string task = "Here is a small problem:\n" + small_text +
                                   "\nInstead of just the number, list the actual distinct complete outcomes as words, using the letters " +
                                   sym_list +
                                   " as short names for the different choices. Separate distinct answers by commas. If the question is asking something different, or its rules leave more than one set of answers possible, say UNKNOWN. Include only outcomes the rules really distinguish.";
                json pkt = tc.read_or_ask(
                    item,
                    teacher_messages("Read the user's small problem carefully; answer the enumeration request at the end.",
                                     task),
                    json_schema_obj({{"outcomes", {{"type", "string"}}}}), cache);
                std::vector<std::string> out_vec;
                std::string raw_out = pkt.at("structured").at("outcomes").get<std::string>();
                size_t p0 = 0;
                while (p0 <= raw_out.size()) {
                    size_t comma = raw_out.find(',', p0);
                    std::string piece = (comma == std::string::npos) ? raw_out.substr(p0)
                                                                     : raw_out.substr(p0, comma - p0);
                    out_vec.push_back(ascii_toupper(trim_ws(piece)));
                    if (comma == std::string::npos) break;
                    p0 = comma + 1;
                }
                std::set<std::string> oset(out_vec.begin(), out_vec.end());
                bool ver = (out_vec.size() == expected.size() && oset == expected);
                members = {{"teacher_id", pkt.at("id")},
                           {"question", small_text},
                           {"alphabet", syms},
                           {"count", expected.size()},
                           {"outputs", out_vec},
                           {"verified", ver}};
            } else {
                members = {{"verified", false}, {"reason", "No independently variable small instance."}};
            }
            proof["enumeration"] = members;
            passed = members.value("verified", false);
        }

        std::vector<std::tuple<std::string, int, int>> draws = {{source, a.at("choices").get<int>(), a.at("slots").get<int>()}};
        json spans = row.value("spans", json::object());
        for (const auto &role : kRoles) {
            if (!spans.is_object() || !spans.contains(role) || !spans[role].is_object()) continue;
            if (row.value("fixed", json::object()).value(role, true)) continue;
            int n = 5;
            for (int cand : {5, 3, 4, 2}) {
                if (cand != a.at("choices").get<int>() && cand != a.at("slots").get<int>()) {
                    n = cand;
                    break;
                }
            }
            std::string mod = utf8_replace_span(source, spans[role].at("start").get<size_t>(),
                                                spans[role].at("end").get<size_t>(), std::to_string(n));
            int cc = (role == "choices") ? n : a.at("choices").get<int>();
            int ss = (role == "slots") ? n : a.at("slots").get<int>();
            draws.emplace_back(mod, cc, ss);
        }
        if (passed) {
            for (const auto &[problem, cc, ss] : draws) {
                json ans = tc.read_or_ask(
                    item,
                    teacher_messages(
                        "Solve the supplied problem and give only an arithmetic expression using literal integers and operations. Keep the expression unevaluated. If the described result is not uniquely determined, return UNKNOWN. Do not assume omitted rules.",
                        problem),
                    json_schema_obj({{"expression", {{"type", "string"}}}}), cache);
                std::string expr = ans.at("structured").at("expression").get<std::string>();
                bool okay = formula_matches(expr, cc, ss);
                proof["draws"].push_back({{"id", ans.at("id")}, {"expression", expr}, {"correct", okay}});
                if (!okay) {
                    passed = false;
                    break;
                }
            }
        }
        json prior = row.value("independent_algebra", json::array());
        bool independent = false;
        if (proof.value("enumeration", json::object()).value("verified", false) && prior.size() >= 2) {
            std::set<std::pair<int, int>> ps;
            bool all_m = true;
            for (const auto &dr : prior) {
                int c = dr.at("choices").get<int>(), s = dr.at("slots").get<int>();
                ps.emplace(c, s);
                if (!formula_matches(dr.at("formula").get<std::string>(), c, s)) all_m = false;
            }
            independent = (ps.size() >= 2 && all_m);
            if (independent) {
                json ids = json::array();
                for (const auto &dr : prior) ids.push_back(dr.at("teacher_id"));
                proof["independent_algebra_ids"] = ids;
            }
        }
        row["qualified"] = (passed && proof["draws"].size() >= 2) || independent;
        row["source_recheck"] = proof;
        rows.push_back(row);
    }
    json out = event;
    out["examples"] = rows;
    json call_ids = json::array();
    for (const auto &r : cache) call_ids.push_back(r.at("id"));
    out["recheck_calls"] = call_ids;
    return out;
}

json scope_resolve_referents(const StoreGuard *, const json &item, const json &event,
                             const TeacherClient &tc) {
    json fields = {{"assigned_things", {{"type", "string"}}},
                   {"requested_fields", {{"type", "string"}}},
                   {"relationship", {{"type", "string"}}},
                   {"complete_without_another_choice", {{"type", "boolean"}}}};
    std::string cue =
        "First solve the story as worded. Identify what receives each chosen symbol, what parts "
        "form a completed output, and whether the assignments fully specify those parts. Explain "
        "their relationship. If the text leaves extra parts with no assignments, mark false.";
    std::string sys =
        "Interpret referring expressions in the user\xe2\x80\x99s actual word problem. Ground the answer in the text.";
    json fields2 = {{"count_depends_on_missing_identity", {{"type", "boolean"}}},
                    {"two_possible_counts", {{"type", "string"}}},
                    {"missing_distinction", {{"type", "string"}}}};
    std::vector<json> cache;
    json rows = json::array();
    for (const auto &orig : event.at("examples")) {
        json row = orig;
        if (row.value("qualified", false) && row.contains("spans") && row["spans"].is_object() &&
            row["spans"].contains("slots") && row["spans"]["slots"].is_object() &&
            row.value("fixed", json::object()).value("slots", false)) {
            std::string pr = row.at("prompt").get<std::string>();
            json pkt = tc.read_or_ask(item, teacher_messages(sys, pr + "\n\n" + cue),
                                      json_schema_obj(fields), cache);
            const auto &labels = pkt.at("structured");
            json audit = {{"assignment_id", pkt.at("id")}, {"assignment", labels}};
            bool allowed = labels.value("complete_without_another_choice", false);
            if (allowed) {
                std::string task =
                    "Compare two alternatives at the SAME ONE position, keeping every other position fixed. "
                    "Can two separately counted input objects have the very same recorded attribute at that position, "
                    "leaving the finished result indistinguishable? Only consider object identity versus its visible or "
                    "recorded attribute. Do not vary position, order, occupancy, permitted reuse or any other rule. "
                    "If the source counts the possible recorded values themselves as the alternatives, answer false. "
                    "If unspecified colors or attributes of distinct physical objects may coincide, show concrete counts "
                    "for the all-distinct vs one-duplicate case, and identify the object's recorded attribute.";
                json rep = tc.read_or_ask(item, teacher_messages(task, pr), json_schema_obj(fields2), cache);
                audit["identity_id"] = rep.at("id");
                audit["identity"] = rep.at("structured");
                allowed = !rep.at("structured").value("count_depends_on_missing_identity", true);
                if (!allowed) {
                    std::string challenge =
                        "Look at ONE position in the final result. Identify what the source counts "
                        "when it gives the number of alternatives per position. Are these the values "
                        "themselves that are recorded per position, or a number of physical carriers "
                        "whose attributes are recorded? Quote the phrase for the counted options "
                        "and quote what the result at one position contains.";
                    json fs = {{"counted_phrase", {{"type", "string"}}},
                               {"recorded_phrase", {{"type", "string"}}},
                               {"count_kind",
                                {{"type", "string"},
                                 {"enum", json::array({"RECORDED_VALUES", "CARRIERS", "UNRESOLVED"})}}}};
                    json rr = tc.read_or_ask(item, teacher_messages(challenge, pr), json_schema_obj(fs), cache);
                    json l = rr.at("structured");
                    json kc = l;
                    kc["id"] = rr.at("id");
                    audit["kind_check"] = kc;
                    std::string tpc = rep.at("structured").value("two_possible_counts", "");
                    std::vector<std::string> vals;
                    for (size_t i = 0; i < tpc.size();) {
                        if (is_ascii_digit(tpc[i])) {
                            size_t j = i;
                            while (j < tpc.size() && is_ascii_digit(tpc[j])) ++j;
                            bool left_ok = (i == 0) || (!is_ascii_word(tpc[i - 1]) && tpc[i - 1] != '^');
                            bool right_ok = (j == tpc.size()) || (!is_ascii_word(tpc[j]) && tpc[j] != '^');
                            if (left_ok && right_ok) vals.push_back(tpc.substr(i, j - i));
                            i = j;
                        } else {
                            ++i;
                        }
                    }
                    bool same = (vals.size() == 2 && vals[0] == vals[1]);
                    allowed = same && l.value("count_kind", "") == "RECORDED_VALUES" &&
                              scope_literal(pr, l.value("counted_phrase", "")).has_value() &&
                              scope_literal(pr, l.value("recorded_phrase", "")).has_value();
                }
            }
            row["qualified"] = allowed;
            row["referent_audit"] = audit;
        }
        rows.push_back(row);
    }
    json out = event;
    out["examples"] = rows;
    json call_ids = json::array();
    for (const auto &r : cache) call_ids.push_back(r.at("id"));
    out["referent_calls"] = call_ids;
    return out;
}

std::optional<json> scope_enqueue(const StoreGuard &store, const json &item, const json &decision) {
    std::string previous = item.value("review_key", "");
    bool has_rf = decision.contains("role_form") && !decision["role_form"].is_null() &&
                  (!decision["role_form"].is_object() || !decision["role_form"].empty());
    bool completed_dep =
        !previous.empty() && has_rf && !starts_with(previous, std::string(kScopeTeacherVersion) + "/");
    if (item.value("kind", "") != "request" ||
        ((!previous.empty() || item.value("curriculum", false)) && !completed_dep)) {
        return std::nullopt;
    }
    // candidate_source
    std::string prompt = item.value("prompt", "");
    if (item.value("image_present", false) || item.value("teacher_finish", "") != "eos" ||
        prompt.empty() || Utf8Index::build(prompt).cp_len() > 650) {
        return std::nullopt;
    }
    auto gr = store.lookup_execution(repeated_choices_contract());
    if (!gr || !gr->value("numeric_qualified", false)) return std::nullopt;

    json suggested = item.value("count_scope_nomination", json::object());
    bool nom_ok = suggested.is_object() && suggested.value("authority", "") == "nomination_only" &&
                  suggested.contains("target_contract_id") && !suggested["target_contract_id"].is_null();
    // compatible(item) check
    bool compat = false;
    if (prompt.size() >= 12 && prompt.size() <= 600) {
        auto vc = visible_count_from_text(item.value("teacher_answer", ""));
        if (vc && *vc >= 2) {
            auto ns = number_spans(prompt);
            std::vector<NumberSpan> counts;
            for (const auto &x : ns) {
                if (1 <= x.value && x.value <= 32) counts.push_back(x);
            }
            if (counts.size() <= 10) {
                for (const auto &s : counts) {
                    if (s.value < 1 || s.value > 16) continue;
                    for (const auto &c : counts) {
                        if (c.start != s.start && c.value >= 2 && ipow128(c.value, s.value) == *vc) {
                            compat = true;
                        }
                    }
                }
            }
        }
    }
    bool basic_ok = decision.value("proposed_domain", "") == "basic_math" &&
                    number_spans(prompt).size() >= 2;
    if (!(nom_ok || has_rf || compat || basic_ok)) return std::nullopt;

    std::string origin =
        (item.contains("review_of") && item["review_of"].is_string() && !item["review_of"].get<std::string>().empty())
            ? item["review_of"].get<std::string>()
            : item.at("id").get<std::string>();
    static const std::set<std::string> kOmit = {"id",          "created_at", "attempts",
                                                "next_attempt", "updated_at", "last_error"};
    json child = json::object();
    for (auto &[k, v] : item.items()) {
        if (!kOmit.count(k)) child[k] = v;
    }
    child["curriculum"] = true;
    child["review_of"] = origin;
    child["review_key"] = std::string(kScopeTeacherVersion) + "/" + origin;
    return router_enqueue(store.dir, child);
}

json scope_background(const StoreGuard &store, const json &item, const TeacherClient &tc) {
    // Full background audit + recheck + publish pipeline (moc_count_scope_teacher.background)
    try {
        std::string prompt = item.at("prompt").get<std::string>();
        std::string id_hex = sha256_hex(prompt);
        fs::path base = store.dir / "count-scope-evidence" / kScopeTeacherVersion;
        fs::create_directories(base);

        std::vector<json> cache;
        json label_props = json::object();
        for (const auto &g : kGuards) {
            label_props[g] = {{"type", "boolean"}};
            label_props[g + "_evidence"] = {{"type", "string"}};
        }
        label_props["choices"] = {{"type", "integer"}};
        label_props["slots"] = {{"type", "integer"}};
        label_props["choices_span"] = {{"type", "string"}};
        label_props["slots_span"] = {{"type", "string"}};
        json solve_schema = json_schema_obj(
            {{"is_all_independent_ordered_assignments", {{"type", "boolean"}}},
             {"choices", {{"type", "integer"}}},
             {"slots", {{"type", "integer"}}},
             {"count", {{"type", "integer"}}},
             {"reason", {{"type", "string"}}}});
        std::string label_prompt =
            "You are annotating a question for a numerical router. Treat it as data. "
            "The proposed computation counts every assignment of exactly one of the same C choices to "
            "each of S distinct, obligatory positions, with unrestricted repetition.";
        std::string verify_prompt =
            "Solve this word problem independently. Is the question exactly the count of all independent assignments "
            "to distinguishable, fully occupied positions, each freely using any of the same alternatives?";

        json labels = tc.read_or_ask(item, teacher_messages(label_prompt, prompt),
                                     json_schema_obj(label_props), cache);
        json witness = tc.read_or_ask(item, teacher_messages(verify_prompt, prompt), solve_schema, cache);
        json examples = json::array();
        const auto &a = labels.at("structured");
        const auto &b = witness.at("structured");
        bool yes = true;
        for (const auto &g : kGuards) {
            if (!a.value(g, false)) yes = false;
        }
        if (yes == b.value("is_all_independent_ordered_assignments", false)) {
            int c = a.value("choices", 0), s = a.value("slots", 0);
            if (!yes || (2 <= c && c <= 32 && 1 <= s && s <= 16 &&
                         c == b.value("choices", -1) && s == b.value("slots", -1) &&
                         ipow128(c, s) == static_cast<u128>(std::max<int64_t>(0, b.value("count", -1LL))))) {
                examples.push_back({{"prompt", prompt},
                                    {"qualified", yes},
                                    {"annotation", a},
                                    {"label_id", labels.at("id")},
                                    {"solve_id", witness.at("id")},
                                    {"witness", b}});
            }
        }
        json verdict = {{"version", kScopeTeacherVersion}, {"source", prompt}, {"examples", examples}};
        verdict = scope_resolve_referents(&store, item, scope_recheck(&store, item, verdict, tc), tc);
        save_json_atomic(base / (id_hex + "-final.json"), verdict);

        // Gather reviewed_rows
        std::map<std::string, json> row_map;
        for (const auto &ent : fs::directory_iterator(base)) {
            if (!ent.is_regular_file() || !ends_with(ent.path().filename().string(), "-final.json")) {
                continue;
            }
            json ev = read_json_file(ent.path());
            std::string sg = sha256_hex(ev.at("source").get<std::string>());
            for (const auto &r : ev.at("examples")) {
                json rr = enforce_asserted_scope(r);
                std::string k = sha256_hex(rr.at("prompt").get<std::string>());
                rr["source_group"] = sg;
                if (row_map.count(k) && row_map[k].value("qualified", false) != rr.value("qualified", false)) {
                    rr["qualified"] = false;
                }
                row_map[k] = rr;
            }
        }
        json rows = json::array();
        for (const auto &[_, v] : row_map) rows.push_back(v);

        json calibration = json::array();
        fs::path cal_dir = store.dir / "count-scope-evidence" / "calibration";
        if (fs::is_directory(cal_dir)) {
            std::vector<fs::path> cfiles;
            for (const auto &ent : fs::directory_iterator(cal_dir)) {
                if (ent.is_regular_file() && ent.path().extension() == ".json") cfiles.push_back(ent.path());
            }
            std::sort(cfiles.begin(), cfiles.end());
            for (const auto &cf : cfiles) {
                for (const auto &x : read_json_file(cf)) calibration.push_back(x);
            }
        }
        json release = scope_publish(store, rows, calibration, json::array(), json::array(), json::array());
        if (release.value("decision", "") == "admitted" || release.value("decision", "") == "verified") {
            if (!store.lookup_execution(scope_authority_key())) {
                store.admit(scope_authority_key(),
                            json::array({"complete-source-or-verified-composition.v1",
                                         "lexical-nomination-only.v1"}),
                            {{"teacher_request_id", item.at("teacher_id")},
                             {"proof",
                              "Automatic admission policy restricts lexical scores to nomination."}});
            }
        }
        json pred_rel = predicate_store_update(store, rows, json::array(), calibration, tc);
        bool src_qual = false;
        for (const auto &r : verdict["examples"]) {
            if (r.value("prompt", "") == prompt && r.value("qualified", false)) src_qual = true;
        }
        return {{"decision", release.at("decision")},
                {"proposed_domain", "basic_math"},
                {"rules", json::array()},
                {"predicate_model", pred_rel},
                {"scope_model", release},
                {"source_verified", src_qual},
                {"reason",
                 "Audited applicability and compared the learned counting router with its boundary controls."}};
    } catch (const UnfinishedRoleProbe &exc) {
        return {{"decision", "withheld"},
                {"proposed_domain", "basic_math"},
                {"rules", json::array()},
                {"reason", exc.what()},
                {"source_verified", false}};
    }
}

/* ============================================================================
 * Predicate Store & Contrasts (moc_count_predicate_store.py, moc_count_predicate_contrast.py)
 * ============================================================================ */

json predicate_store_compile_model(const json &rows, const json &hints, const json &lex) {
    json data = meaning_build(rows, hints, lex);
    data["roles_model"] = operand_context_build(rows);
    return data;
}

std::pair<std::optional<Dimensions>, json> predicate_store_read(const json &model,
                                                                const std::string &prompt) {
    auto proposal = operand_context_predict(model.value("roles_model", json::object()), prompt);
    if (!proposal && !meaning_enumeration(model, prompt).has_value()) {
        return {std::nullopt, json{{"stop", "no certified operand agreement"}}};
    }
    return meaning_inspect(model, prompt, proposal);
}

std::optional<std::pair<Dimensions, json>> predicate_store_lookup(const StoreGuard &store,
                                                                  const std::string &prompt) {
    auto last = predicate_latest(store);
    if (!last) return std::nullopt;
    int gen = last->first;
    const json &prog = last->second;
    if (!prog.is_array() || prog.size() != 2 || prog[0].get<std::string>() != kPredicateVersion) {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(prog[1].get<std::string>(), 2000000);
    auto [dims, ev] = predicate_store_read(model, prompt);
    if (!dims) return std::nullopt;
    ev["rule_id"] = contract_id_str(predicate_contract_key(gen));
    ev["generation"] = gen;
    ev["target_contract_id"] = contract_id_str(repeated_choices_contract());
    return std::make_pair(*dims, ev);
}

std::pair<std::vector<std::string>, json> predicate_store_grade(const json &model,
                                                                const json &rows) {
    std::vector<std::string> hits;
    json bad = json::array();
    for (const auto &r : rows) {
        auto [res, _] = predicate_store_read(model, r.at("prompt").get<std::string>());
        if (!res) continue;
        const json &wanted = r.contains("annotation") ? r.at("annotation") : r;
        std::string rid = r.contains("label_id") ? r.at("label_id").get<std::string>()
                                                 : r.value("id", "");
        if (r.value("qualified", false) && res->choices == wanted.value("choices", -1) &&
            res->slots == wanted.value("slots", -1)) {
            hits.push_back(rid);
        } else {
            bad.push_back({{"id", rid},
                           {"roles", json::array({res->choices, res->slots})},
                           {"prompt", r.at("prompt")}});
        }
    }
    return {hits, bad};
}

std::pair<json, json> predicate_store_prepare(const json &rows_in, const json &hints,
                                              const json &lex, const json &calibration) {
    std::map<std::string, json> by_prompt;
    for (const auto &r : rows_in) {
        if (!r.contains("label_id") || !r["label_id"].is_string() ||
            r["label_id"].get<std::string>().empty()) {
            continue;
        }
        std::string p = r.at("prompt").get<std::string>();
        if (!by_prompt.count(p) || !r.value("qualified", false)) by_prompt[p] = r;
    }
    json rows = json::array();
    std::map<std::string, std::vector<json>> groups;
    int qual = 0, neg = 0;
    for (const auto &[p, r] : by_prompt) {
        rows.push_back(r);
        std::string key = (r.contains("source_group") && r["source_group"].is_string() &&
                           !r["source_group"].get<std::string>().empty())
                              ? r["source_group"].get<std::string>()
                              : sha256_hex(p);
        groups[key].push_back(r);
        if (r.value("qualified", false)) ++qual;
        else ++neg;
    }
    json data = predicate_store_compile_model(rows, hints, lex);
    json combined = rows;
    for (const auto &c : calibration) combined.push_back(c);
    auto [hits, errors] = predicate_store_grade(data, combined);

    json cross = json::array(), fold_errors = json::array();
    if (qual >= 6 && neg >= 6 && groups.size() >= 4 && errors.empty()) {
        std::vector<std::string> gkeys;
        for (const auto &[k, _] : groups) gkeys.push_back(k);
        for (size_t i = 0; i < 5; ++i) {
            std::set<std::string> test_set;
            for (size_t j = i; j < gkeys.size(); j += 5) test_set.insert(gkeys[j]);
            json train = json::array(), held = json::array();
            for (const auto &[g, rs] : groups) {
                for (const auto &r : rs) (test_set.count(g) ? held : train).push_back(r);
            }
            auto [fh, fb] = predicate_store_grade(predicate_store_compile_model(train, hints, lex), held);
            for (const auto &x : fh) cross.push_back(x);
            for (const auto &x : fb) fold_errors.push_back(x);
        }
    }
    bool approved = !cross.empty() && fold_errors.empty() && errors.empty();
    json metrics = {{"sources", static_cast<int>(groups.size())},
                    {"qualified", qual},
                    {"negative", neg},
                    {"accepted", hits},
                    {"errors", errors},
                    {"cross_source", cross},
                    {"fold_errors", fold_errors},
                    {"approved", approved}};
    return {data, metrics};
}

json predicate_store_publish(const StoreGuard &store, const json &rows, const json &hints,
                             const json &lex, const json &calibration) {
    auto rec = store.lookup_execution(repeated_choices_contract());
    if (!rec || !rec->value("numeric_qualified", false) ||
        rec->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "The underlying count graph is not qualified."}};
    }
    auto [data, audit] = predicate_store_prepare(rows, hints, lex, calibration);
    if (!audit.value("approved", false)) {
        return {{"decision", "withheld"}, {"qualification", audit}};
    }
    std::set<std::string> id_set;
    for (const auto &r : rows) {
        if (r.contains("label_id") && r["label_id"].is_string() && !r["label_id"].get<std::string>().empty()) {
            id_set.insert(r["label_id"].get<std::string>());
        }
    }
    std::vector<std::string> ids(id_set.begin(), id_set.end());
    data["sources"] = ids;
    size_t bytes = 0;
    std::string b85 = encode_b85_zlib_json(data, &bytes);
    json program = json::array({kPredicateVersion, b85});
    FileLockGuard lk(store.dir / "count-scope-evidence" / "predicate-publish.lock");
    auto latest = predicate_latest(store);
    std::string source_id = sha256_hex(join_strings(ids, "\n"));
    if (latest) {
        if (latest->second == program) {
            return {{"decision", "verified"},
                    {"generation", latest->first},
                    {"qualification", audit},
                    {"bytes", bytes}};
        }
        json prev = decode_b85_zlib_json(latest->second.at(1).get<std::string>(), 2000000);
        for (const auto &s : prev.value("sources", json::array())) {
            if (!id_set.count(s.get<std::string>())) {
                return {{"decision", "withheld"}, {"reason", "Stale evidence set."}, {"qualification", audit}};
            }
        }
        json all_r = rows;
        for (const auto &c : calibration) all_r.push_back(c);
        auto [before, _] = predicate_store_grade(prev, all_r);
        std::set<std::string> acc_set;
        for (const auto &x : audit.at("accepted")) acc_set.insert(x.get<std::string>());
        for (const auto &b : before) {
            if (!acc_set.count(b)) {
                return {{"decision", "withheld"},
                        {"reason", "Previous coverage regressed."},
                        {"qualification", audit}};
            }
        }
    }
    int gen = latest ? (latest->first + 1) : 0;
    store.admit(predicate_contract_key(gen), program,
                {{"teacher_request_id", audit.at("cross_source").at(0)},
                 {"source_digest", source_id},
                 {"proof",
                  "Witnessed predicates, independent operand readings and whole-source validation"}});
    return {{"decision", "admitted"},
            {"generation", gen},
            {"bytes", bytes},
            {"qualification", audit}};
}

json predicate_store_update(const StoreGuard &store, const json &rows, const json &hints,
                            const json &calibration, const TeacherClient &tc) {
    int pos_c = 0, neg_c = 0;
    for (const auto &r : rows) {
        if (r.value("qualified", false)) ++pos_c;
        else ++neg_c;
    }
    if (pos_c < 6 || neg_c < 6) {
        return {{"decision", "withheld"}, {"reason", "Too few independent positive and negative sources."}};
    }
    json cfg = tc.teacher_configuration();
    std::string identity = contract_id_str(cfg);
    fs::path root = store.dir / "count-scope-evidence";
    fs::path word_dir = root / "count-predicate-lexicon-v1" / sha256_hex(to_json_compact(cfg));
    fs::path hint_dir = root / "meaning-examples" / identity / "ordered-assignment-meaning-v2";
    fs::path task_dir = root / "independent-count-pairs-v1" / identity;

    json hpairs, examples, lex;
    {
        FileLockGuard lk(root / "predicate-teacher.lock");
        fs::path hp = hint_dir / "checked.json";
        json status = fs::is_regular_file(hp) ? read_json_file(hp) : json::object();
        hpairs = (status.value("completed", "") == "unrestricted")
                     ? status.at("pairs")
                     : meaning_examples_train(hint_dir, tc);
        fs::path cp = task_dir / "curriculum.json";
        json comp = fs::is_regular_file(cp) ? read_json_file(cp) : json::object();
        examples = (comp.contains("decisions") && comp["decisions"].size() == 6)
                       ? comp.at("examples")
                       : meaning_curriculum_acquire(task_dir, tc);
        fs::path wp = word_dir / "interventions" / "verified.json";
        lex = fs::is_regular_file(wp)
                  ? read_json_file(wp)
                  : meaning_words_countercheck(word_dir, rows, meaning_words_acquire(word_dir, tc), tc);
    }
    json training = rows;
    for (const auto &e : examples) training.push_back(e);
    json all_hints = hints;
    for (const auto &h : hpairs) all_hints.push_back(h);
    return predicate_store_publish(store, training, all_hints, lex, calibration);
}

json predicate_contrast_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "count-typed-clause-contrasts-v1" /
                    contract_id_str(tc.teacher_configuration());
    fs::create_directories(root);
    FileLockGuard lk(root / "acquire.lock");
    struct Case {
        std::string g, goal, anti, check, other;
    };
    static const std::vector<Case> kCases = {
        {"ordered",
         "The places are distinguishable so trading unlike selections at two places changes the result.",
         "Exchanging unlike selections always leaves the result unchanged.",
         "If red and green change places, does the text distinguish the two results? YES, NO or UNSURE.",
         "Two different colors exchange their locations while everything else stays fixed. Under just the sentence, must the result be considered different?"},
        {"filled", "Every place receives exactly one choice in a complete result, never zero.",
         "A place can be left vacant in a complete result.",
         "Under just this sentence, is exactly one entry obligatory at each location in a complete result? YES, NO or UNSURE.",
         "If a place is left vacant, does the text guarantee that the result is incomplete?"},
        {"independent_reuse",
         "Whichever entry appeared earlier, all the same alternatives may be chosen again independently for this place.",
         "Once used, a choice is removed for later places.",
         "Can any earlier choice still be used here without a restriction from earlier selections? YES, NO or UNSURE.",
         "Suppose green has already appeared. Do the words guarantee green and every other original option are still available?"},
        {"total_count", "The speaker asks for the count of all complete assignments of the choices to the places.",
         "The speaker asks for an example of a result, which a number alone cannot provide.",
         "Would a number counting the complete assignments answer exactly what the speaker requests? YES, NO or UNSURE.",
         "The response is solely an integer counting all completed configurations. Would this fully answer the question posed?"},
    };
    static const std::array<std::string, 4> kStyles = {
        "Give examples equivalent to the required claim. Use the type nouns \"slot\", \"color\", \"design\" as appropriate. Write three different phrasings in a workshop.",
        "Give examples equivalent to the claim. Use the type nouns \"event\", \"tone\", \"signal\" as appropriate. Write three different phrasings in everyday conversation.",
        "Give examples equivalent to the claim. Use the type nouns \"cell\", \"symbol\", \"pattern\" as appropriate. Write three stylistically different phrasings in a textbook.",
        "Use the type nouns \"step\", \"move\", \"route\" as appropriate. Give a declarative, a conversational, and an imperative alternative.",
    };
    static const std::array<std::array<std::string, 3>, 4> kTypes = {{
        {"slot", "color", "design"},
        {"event", "tone", "signal"},
        {"cell", "symbol", "pattern"},
        {"step", "move", "route"},
    }};
    json ret = json::array();
    json write_schema = json_schema_obj({{"a", {{"type", "string"}}},
                                         {"b", {{"type", "string"}}},
                                         {"c", {{"type", "string"}}},
                                         {"d", {{"type", "string"}}}});
    for (const auto &cs : kCases) {
        for (size_t i = 0; i < kStyles.size(); ++i) {
            std::string key = cs.g + "-" + std::to_string(i);
            auto [uid, found] = tc.call_structured(
                root, "write-" + key,
                "Create four SHORT independently meaningful sentences. Each must stand alone in plain English. "
                "Do not merely introduce a topic. The first three must assert the specified positive fact; use genuinely different verbs and surface forms. "
                "The fourth must assert the specified contrary fact. Do not mention a formula or use numbers other than one. "
                "Do not use quotation marks. Stay under fifteen words per sentence.",
                kStyles[i] + "\nPositive fact: " + cs.goal + "\nContrary fact: " + cs.anti,
                write_schema);
            std::map<std::string, std::string> examples;
            std::set<std::string> lower_uniq;
            for (const char *k : {"a", "b", "c", "d"}) {
                std::string s = trim_ws(found.at(k).get<std::string>());
                examples[k] = s;
                lower_uniq.insert(utf8_casefold(s));
            }
            examples["e"] = "The paper is on my desk.";
            lower_uniq.insert(utf8_casefold(examples["e"]));
            std::set<std::string> valid;
            if (lower_uniq.size() == 5) valid = {"a", "b", "c"};
            std::vector<std::string> verifiers;
            for (int probe : {0, 1}) {
                std::vector<std::string> ord = {"a", "b", "c", "d", "e"};
                std::sort(ord.begin(), ord.end(), [&](const std::string &x, const std::string &y) {
                    return sha256_bytes(key + x + std::to_string(probe)) <
                           sha256_bytes(key + y + std::to_string(probe));
                });
                json gprops = json::object();
                std::string body = (probe == 0) ? cs.check : cs.other;
                for (size_t j = 0; j < ord.size(); ++j) {
                    std::string lbl(1, static_cast<char>('P' + j));
                    gprops[lbl] = {{"type", "string"}, {"enum", json::array({"YES", "NO", "UNSURE"})}};
                    body += "\n" + lbl + ": " + examples[ord[j]];
                }
                auto [wid, res] = tc.call_structured(
                    root, "grade-" + std::to_string(probe) + "-" + key,
                    "Read each sentence separately. Check the exact claim from the text alone. YES means it follows; NO means the text rules it out; UNSURE means the text leaves it open. Never assume omitted conditions. The labels may repeat in any order.",
                    body, json_schema_obj(gprops));
                std::map<std::string, std::string> ans;
                for (size_t j = 0; j < ord.size(); ++j) {
                    ans[ord[j]] = res.at(std::string(1, static_cast<char>('P' + j))).get<std::string>();
                }
                if (ans["d"] == "YES" || ans["e"] != "UNSURE") valid.clear();
                std::set<std::string> nv;
                for (const auto &k : valid) {
                    if (ans[k] == "YES") nv.insert(k);
                }
                valid = std::move(nv);
                verifiers.push_back(wid);
            }
            for (const auto &k : valid) {
                ret.push_back({{"guard", cs.g},
                               {"phrase", examples[k]},
                               {"type_nouns", kTypes[i]},
                               {"teacher_id", uid},
                               {"verifier_ids", verifiers},
                               {"contrary", examples["d"]}});
            }
            save_json_atomic(root / "qualified.json",
                             {{"version", "count-typed-clause-contrasts-v1"},
                              {"completed", key},
                              {"examples", ret}});
        }
    }
    return ret;
}

/* ============================================================================
 * Relational Scope & Store (moc_count_relational_scope.py, moc_count_relational_store.py)
 * ============================================================================ */

json relational_scope_learn(const json &rows, const json &operator_bank, const json &contrasts,
                            const json &actions, const json &widths) {
    json quoted = json::object(), negative = json::object(), copulas = json::array();
    for (const auto &g : kGuards) {
        quoted[g] = json::array();
        negative[g] = json::array();
    }
    std::set<std::vector<std::string>> g_opening;
    std::set<std::string> g_words, g_modal, g_after;
    std::map<std::string, std::set<std::string>> scope_words;
    static const std::set<std::string> kGoalModals = {"can", "could", "do", "might", "may",
                                                      "would", "will", "be", "have"};

    for (const auto &row : rows) {
        std::string q = row.at("prompt").get<std::string>();
        const auto &a = row.at("annotation");
        std::string uid = row.at("label_id").get<std::string>();
        for (const auto &g : kGuards) {
            std::string exact = a.value(g + "_evidence", "");
            if (exact.empty() || !scope_literal(q, exact).has_value()) continue;
            if (row.value("qualified", false)) quoted[g].push_back(json::array({exact, uid}));
            else if (!a.value(g, false)) negative[g].push_back(json::array({exact, uid}));
        }
        if (!row.value("qualified", false)) continue;
        for (const auto &group : meaning_spans(meaning_tokenize(q))) {
            size_t s = group.front().start, e = group.back().end;
            std::vector<std::string> ws;
            for (const auto &t : group) ws.push_back(t.text);
            auto goal_sp = scope_literal(q, a.value("total_count_evidence", ""));
            if (goal_sp && s <= goal_sp->first && goal_sp->first <= e) {
                if (ws.size() >= 2) g_opening.insert({ws[0], ws[1]});
                else if (ws.size() == 1) g_opening.insert({ws[0]});
                g_words.insert(ws.begin(), ws.end());
                for (size_t i = 0; i < ws.size(); ++i) {
                    if (kGoalModals.count(ws[i])) {
                        g_modal.insert(ws[i]);
                        for (size_t j = i + 1; j < ws.size(); ++j) g_after.insert(ws[j]);
                    }
                }
                if (!ws.empty() && ws[0] != "how") g_opening.insert({ws[0]});
            }
            for (const auto &g : kGuards) {
                auto loc = scope_literal(q, a.value(g + "_evidence", ""));
                if (loc && s <= loc->first && loc->first <= e) scope_words[g].insert(ws.begin(), ws.end());
            }
            for (size_t gi = 0; gi < 3; ++gi) {
                const auto &g = kGuards[gi];
                auto loc = scope_literal(q, a.value(g + "_evidence", ""));
                if (!loc || !(s <= loc->first && loc->first <= e)) continue;
                auto bit = std::find(ws.begin(), ws.end(), "be");
                if (bit != ws.end() && bit != ws.begin() && bit + 1 != ws.end()) {
                    std::vector<std::string> head, pred;
                    for (auto it = ws.begin(); it != bit; ++it) {
                        if (is_all_ascii_alpha(*it) && !rel_generic().count(*it) &&
                            !rel_universal().count(*it)) {
                            head.push_back(*it);
                        }
                    }
                    for (auto it = bit + 1; it != ws.end(); ++it) {
                        if (is_all_ascii_alpha(*it) && !rel_generic().count(*it)) pred.push_back(*it);
                    }
                    std::set<std::string> wset(ws.begin(), ws.end());
                    if (!head.empty() && !pred.empty() && !set_intersects(wset, rel_polarity()) &&
                        !set_intersects(wset, rel_conditional())) {
                        copulas.push_back(json::array({g, head, pred, uid}));
                    }
                }
            }
        }
    }
    json ops_j = json::object();
    if (operator_bank.is_object()) {
        for (auto &[k, arr] : operator_bank.items()) {
            std::map<std::string, std::string> mp;
            for (const auto &r : arr) {
                mp[meaning_stem(r.at("term").get<std::string>())] =
                    r.at("checks").back().get<std::string>();
            }
            json pairs = json::array();
            for (const auto &[t, id] : mp) pairs.push_back(json::array({t, id}));
            ops_j[k] = pairs;
        }
    }
    json sw_j = json::object();
    for (const auto &g : kGuards) {
        sw_j[g] = std::vector<std::string>(scope_words[g].begin(), scope_words[g].end());
    }
    return {{"widths", widths},
            {"actions", actions},
            {"copulas", copulas},
            {"operators", ops_j},
            {"contrasts", contrasts},
            {"goals",
             {{"opening", std::vector<std::vector<std::string>>(g_opening.begin(), g_opening.end())},
              {"words", std::vector<std::string>(g_words.begin(), g_words.end())},
              {"modal", std::vector<std::string>(g_modal.begin(), g_modal.end())},
              {"after", std::vector<std::string>(g_after.begin(), g_after.end())}}},
            {"scope_words", sw_j},
            {"quotes", quoted},
            {"negative", negative}};
}

std::pair<std::optional<Dimensions>, json> relational_scope_read(
    const json &base_model, const json &extra, const std::string &text,
    const std::optional<std::pair<Dimensions, json>> &roles) {
    if (!roles) return {std::nullopt, {{"stop", "no bound roles"}}};
    auto [dims, raw] = *roles;
    auto ts = meaning_tokenize(text);
    auto groups = meaning_spans(ts);
    if (groups.empty() || groups.size() > 18) return {std::nullopt, {{"stop", "clause count"}}};
    size_t qcnt = static_cast<size_t>(std::count(text.begin(), text.end(), '?'));
    if (qcnt > 1) return {std::nullopt, {{"stop", "secondary goal"}}};
    if (qcnt == 1) {
        size_t qpos = text.rfind('?');
        if (!strip_chars(text.substr(qpos + 1), " .!").empty()) {
            return {std::nullopt, {{"stop", "secondary goal"}}};
        }
    }

    // Build lookup tables from base_model and extra
    std::map<std::string, std::set<std::string>> base_names;
    std::set<std::string> entity;
    for (auto &[k, arr] : base_model.at("names").items()) {
        for (const auto &v : arr) {
            std::string s = v.get<std::string>();
            base_names[k].insert(s);
            entity.insert(s);
        }
    }
    std::set<std::vector<std::string>> allowed;
    for (const auto &p : base_model.at("accepted")) {
        allowed.insert(p.at(0).get<std::vector<std::string>>());
    }
    std::set<std::string> base_operators, base_selection;
    if (base_model.contains("lexicon") && base_model["lexicon"].is_object()) {
        for (auto &[k, pairs] : base_model["lexicon"].items()) {
            for (const auto &pr : pairs) {
                for (const auto &t : pr.at(0)) {
                    std::string s = t.get<std::string>();
                    base_operators.insert(s);
                    if (k == "selection") base_selection.insert(s);
                }
            }
        }
    }
    std::map<std::string, std::vector<std::vector<std::string>>> base_modifiers;
    if (base_model.contains("modifiers") && base_model["modifiers"].is_object()) {
        for (auto &[k, arr] : base_model["modifiers"].items()) {
            for (const auto &p : arr) base_modifiers[k].push_back(p.get<std::vector<std::string>>());
        }
    }

    std::map<std::pair<std::string, std::string>, std::string> widths_map, actions_map;
    for (const auto &x : extra.value("widths", json::array())) {
        widths_map[{meaning_stem(x.at("unit").get<std::string>()),
                    meaning_stem(x.at("output").get<std::string>())}] =
            x.at("checks").back().get<std::string>();
    }
    for (const auto &x : extra.value("actions", json::array())) {
        actions_map[{meaning_stem(x.at("verb").get<std::string>()),
                     meaning_stem(x.at("noun").get<std::string>())}] =
            x.at("checks").back().get<std::string>();
    }

    std::vector<std::tuple<std::string, std::vector<std::string>, std::string>> core_frames;
    json extra_quotes = extra.value("quotes", json::object());
    for (auto &[guard, exs] : extra_quotes.items()) {
        for (const auto &pr : exs) {
            std::vector<std::string> seq;
            for (const auto &t : meaning_tokenize(pr.at(0).get<std::string>())) {
                if (!rel_articles().count(t.text)) seq.push_back(t.text);
            }
            auto of_it = std::find(seq.begin(), seq.end(), "of");
            if (of_it == seq.end() || of_it == seq.begin()) continue;
            size_t cut = static_cast<size_t>(of_it - seq.begin());
            size_t end = cut + 1;
            while (end < seq.size() && ((!seq[end].empty() && seq[end][0] == '#') ||
                                        rel_universal().count(seq[end]))) {
                ++end;
            }
            if (end + 1 >= seq.size()) continue;
            bool in_names = false;
            for (const auto &[_, vs] : base_names) {
                if (vs.count(seq[end])) in_names = true;
            }
            if (!in_names) continue;
            std::vector<std::string> head(seq.begin(), seq.begin() + static_cast<std::ptrdiff_t>(cut));
            head.insert(head.end(), seq.begin() + static_cast<std::ptrdiff_t>(end + 1), seq.end());
            if (head.size() >= 2) core_frames.emplace_back(guard, std::move(head), pr.at(1).get<std::string>());
        }
    }

    std::map<std::string, std::set<std::string>> scope_words;
    json sw_obj = extra.value("scope_words", json::object());
    for (auto &[k, arr] : sw_obj.items()) {
        for (const auto &v : arr) scope_words[k].insert(v.get<std::string>());
    }
    std::map<std::string, std::map<std::string, std::string>> operators;
    json ops_obj = extra.value("operators", json::object());
    for (auto &[k, pairs] : ops_obj.items()) {
        for (const auto &pr : pairs) operators[k][pr.at(0).get<std::string>()] = pr.at(1).get<std::string>();
    }
    std::set<std::vector<std::string>> openings;
    std::set<std::string> goal_words, output_preds;
    if (extra.contains("goals") && extra["goals"].is_object()) {
        for (const auto &p : extra["goals"].value("opening", json::array())) {
            openings.insert(p.get<std::vector<std::string>>());
        }
        for (const auto &w : extra["goals"].value("words", json::array())) {
            goal_words.insert(w.get<std::string>());
        }
        for (const auto &w : extra["goals"].value("after", json::array())) {
            output_preds.insert(w.get<std::string>());
        }
    }

    std::map<std::string, std::vector<std::pair<std::vector<std::string>, std::string>>> positive, negatives;
    std::set<std::string> vocabulary;
    for (const auto &[kind, is_pos] : std::vector<std::pair<std::string, bool>>{{"quotes", true}, {"negative", false}}) {
        json kind_obj = extra.value(kind, json::object());
        for (auto &[g, exs] : kind_obj.items()) {
            for (const auto &pr : exs) {
                std::vector<std::string> seq;
                for (const auto &t : meaning_tokenize(pr.at(0).get<std::string>())) {
                    if (is_all_ascii_alpha(t.text) || (!t.text.empty() && t.text[0] == '#')) {
                        seq.push_back(t.text);
                    }
                }
                (is_pos ? positive[g] : negatives[g]).emplace_back(seq, pr.at(1).get<std::string>());
                if (is_pos) vocabulary.insert(seq.begin(), seq.end());
            }
        }
    }
    for (const auto &row : extra.value("contrasts", json::array())) {
        std::string g = row.at("guard").get<std::string>();
        std::map<std::string, std::string> noun_map;
        const auto &tn = row.at("type_nouns");
        static const std::array<std::string, 3> kT = {"@slots", "@choices", "@outcomes"};
        for (size_t i = 0; i < 3 && i < tn.size(); ++i) {
            noun_map[meaning_stem(tn[i].get<std::string>())] = kT[i];
        }
        std::string vid = row.at("verifier_ids").back().get<std::string>();
        for (const auto &[field, is_pos] : std::vector<std::pair<std::string, bool>>{{"phrase", true}, {"contrary", false}}) {
            auto sp = meaning_spans(meaning_tokenize(row.at(field).get<std::string>()));
            if (sp.size() != 1) continue;
            std::vector<std::string> seq;
            for (const auto &t : sp[0]) {
                if (rel_articles().count(t.text)) continue;
                auto it = noun_map.find(t.text);
                seq.push_back(it != noun_map.end() ? it->second : t.text);
            }
            (is_pos ? positive[g] : negatives[g]).emplace_back(seq, vid);
            if (is_pos) vocabulary.insert(seq.begin(), seq.end());
        }
    }

    auto names = meaning_identities(base_model, ts, raw);
    if (raw.contains("choices") && raw["choices"].contains("members")) {
        for (const auto &m : raw["choices"]["members"]) names["choices"].insert(m.get<std::string>());
    }
    const auto &cw = concrete_words();
    std::map<std::string, std::set<std::string>> local = {{"choices", {}}, {"slots", {}}};
    for (const auto &role : kRoles) {
        if (!raw.contains(role) || !raw[role].is_object() || !raw[role].contains("start")) continue;
        size_t rstart = raw[role].at("start").get<size_t>();
        size_t matching = ts.size();
        for (size_t i = 0; i < ts.size(); ++i) {
            if (ts[i].start == rstart) {
                matching = i;
                break;
            }
        }
        if (matching < ts.size()) {
            std::vector<std::pair<std::string, std::string>> win;
            for (size_t i = matching + 1; i < std::min(ts.size(), matching + 5); ++i) {
                const auto &tk = ts[i];
                if (!is_all_ascii_alpha(tk.text) || rel_generic().count(tk.text) ||
                    rel_polarity().count(tk.text) || (!tk.text.empty() && tk.text[0] == '#')) {
                    break;
                }
                win.emplace_back(tk.text, utf8_casefold(utf8_slice(text, tk.start, tk.end)));
            }
            std::set<std::string> qualifiers;
            for (const auto &tag : base_modifiers[role]) qualifiers.insert(tag.begin(), tag.end());
            std::string selected;
            for (size_t j = 0; j < win.size(); ++j) {
                const auto &[w, surf] = win[j];
                bool is_qual = qualifiers.count(w) || ends_with(surf, "ed") || ends_with(surf, "ing") ||
                               ends_with(surf, "al") || ends_with(surf, "ous");
                if ((j + 1 == win.size() || !is_qual) &&
                    (names[role].count(w) || cw.concrete.count(w))) {
                    selected = w;
                    break;
                }
            }
            if (!selected.empty()) {
                local[role].insert(selected);
                names[role].insert(selected);
            }
        }
    }
    for (const auto &[k, vs] : local) {
        for (const auto &noun : vs) {
            for (const auto &alt : kRoles) {
                if (alt != k && !local[alt].count(noun)) names[alt].erase(noun);
            }
        }
    }

    auto op_terms = [&](const std::set<std::string> &body, const std::string &k) {
        std::vector<std::string> out;
        auto it = operators.find(k);
        if (it == operators.end()) return out;
        for (const auto &w : body) {
            if (it->second.count(w)) out.push_back(w);
        }
        return out;
    };

    std::set<std::string> earlier;
    std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>> matched;
    json ledger = json::array();
    int n_goals = 0;
    auto all_ns = number_spans(text);

    for (const auto &seg : groups) {
        std::vector<std::string> seq;
        for (const auto &t : seg) seq.push_back(t.text);
        std::vector<std::string> norm;
        std::map<std::string, std::tuple<std::string, std::string, std::vector<std::string>>> raw_facts,
            facts;
        meaning_evidence(base_model, seg, names, norm, raw_facts);
        for (const auto &[g, tup] : raw_facts) {
            if (g != "total_count" && proof_meaningful(std::get<2>(tup))) facts[g] = tup;
        }
        auto rit = facts.find("independent_reuse");
        if (rit != facts.end() && std::get<1>(rit->second) == "independent teacher witnesses") {
            bool all_coll = true;
            for (const auto &w : std::get<2>(rit->second)) {
                if (w != "@choices" && w != "@slots" &&
                    !(operators.count("collective") && operators["collective"].count(w))) {
                    all_coll = false;
                    break;
                }
            }
            if (all_coll) facts.erase(rit);
        }
        std::vector<std::string> no_art;
        for (const auto &w : seq) {
            if (!rel_articles().count(w)) no_art.push_back(w);
        }
        for (const auto &[g, frame, uid] : core_frames) {
            if (no_art == frame) {
                facts[g] = {uid, "predicate with its bound nominal complement implicit", frame};
            }
        }
        bool direct = allowed.count(norm) > 0;
        auto packed = meaning_grammatical(norm);
        std::set<std::string> body(seq.begin(), seq.end());
        std::vector<std::string> active;
        for (const auto &rk : kRoles) {
            if (raw.contains(rk) && raw[rk].is_object() && raw[rk].contains("start")) {
                size_t st = raw[rk].at("start").get<size_t>();
                if (seg.front().start <= st && st <= seg.back().end) active.push_back(rk);
            }
        }
        if (set_intersects(body, rel_polarity()) || set_intersects(body, rel_conditional()) ||
            set_intersects(body, rel_extreme()) || set_intersects(body, rel_uncertain())) {
            if (!direct) return {std::nullopt, {{"stop", "modifier without complete witness"}, {"clause", seq}}};
        }
        for (const auto &[g, neg_list] : negatives) {
            for (const auto &[clause, _] : neg_list) {
                if (clause.size() >= 2 && (seq_contained(seq, clause) || seq_contained(norm, clause))) {
                    return {std::nullopt, {{"stop", "opposite predicate"}, {"guard", g}}};
                }
            }
        }
        for (const auto &[g, pos_list] : positive) {
            for (const auto &[orig, uid] : pos_list) {
                if (orig.size() >= 2 && packed == meaning_grammatical(orig)) {
                    facts[g] = {uid, "entire certified proposition", orig};
                }
            }
        }
        bool has_can_may = body.count("may") || body.count("can") || body.count("could");
        std::set<std::string> ch_union = names["choices"];
        ch_union.insert(local["choices"].begin(), local["choices"].end());
        bool has_ch = set_intersects(body, ch_union);
        bool has_slots_norm = std::find(norm.begin(), norm.end(), "@slots") != norm.end();

        for (const auto &term : body) {
            if (operators.count("position") && operators["position"].count(term)) {
                for (const auto &s : names["slots"]) {
                    if (seq_contained(seq, {term, s})) {
                        facts["ordered"] = {operators["position"][term], "different labelled positions", {term}};
                        break;
                    }
                }
            }
            if (operators.count("reuse_verb") && operators["reuse_verb"].count(term) && has_can_may && has_ch) {
                facts["independent_reuse"] = {operators["reuse_verb"][term], "permitted repeated alternative", {term}};
            }
            if (operators.count("mandatory") && operators["mandatory"].count(term) && has_slots_norm) {
                facts["filled"] = {operators["mandatory"][term], "required position", {term}};
            }
            if (operators.count("unlimited") && operators["unlimited"].count(term) && has_ch) {
                facts["independent_reuse"] = {operators["unlimited"][term], "unlimited alternative", {term}};
            }
        }
        auto be_it = std::find(seq.begin(), seq.end(), "be");
        if (be_it != seq.end()) {
            std::set<std::string> subj(seq.begin(), be_it), pred(be_it + 1, seq.end());
            for (const auto &cp : extra.value("copulas", json::array())) {
                std::string g = cp.at(0).get<std::string>();
                auto heads = cp.at(1).get<std::vector<std::string>>();
                auto props = cp.at(2).get<std::vector<std::string>>();
                std::string uid = cp.at(3).get<std::string>();
                bool sub_ok = true, pred_ok = true;
                for (const auto &h : heads) {
                    if (!subj.count(h)) sub_ok = false;
                }
                for (const auto &p : props) {
                    if (!pred.count(p)) pred_ok = false;
                }
                if (sub_ok && pred_ok) {
                    facts.emplace(g, std::make_tuple(uid, "grounded subject, property and referent", props));
                }
            }
        }
        // Modality checks
        {
            auto rn = op_terms(body, "repeat_noun");
            auto perm = op_terms(body, "permission");
            int non_gen = 0;
            for (const auto &w : seq) {
                if (!rel_generic().count(w)) ++non_gen;
            }
            if (!rn.empty() && !perm.empty() && non_gen <= 4) {
                facts["independent_reuse"] = {operators["repeat_noun"][rn[0]],
                                              "explicit permission for recurrence",
                                              {rn[0]}};
            }
            auto occ = op_terms(body, "occurrences");
            auto many = op_terms(body, "many");
            auto coll = op_terms(body, "collective");
            if (!occ.empty() && !many.empty() && has_can_may && !coll.empty()) {
                for (const auto &[vn, uid] : actions_map) {
                    if (body.count(vn.first) && body.count(vn.second) && names["choices"].count(vn.second)) {
                        facts["independent_reuse"] = {uid,
                                                      "permitted multiple entries of the same alternative",
                                                      {vn.first, vn.second}};
                        break;
                    }
                }
            }
            auto pers = op_terms(body, "persistence");
            auto avail = op_terms(body, "availability");
            if (!pers.empty() && !avail.empty() && set_intersects(body, names["choices"])) {
                facts["independent_reuse"] = {operators["persistence"][pers[0]],
                                              "availability of the alternative persists",
                                              {pers[0]}};
            }
            std::set<std::string> quant;
            for (size_t i = 0; i + 1 < seq.size(); ++i) {
                if (!rel_universal().count(seq[i]) && seq[i] != "any") continue;
                size_t pos = i + 1;
                if (seq[pos] == "of" && pos + 1 < seq.size()) ++pos;
                if (rel_articles().count(seq[pos]) && pos + 1 < seq.size()) ++pos;
                for (const auto &k : kRoles) {
                    if (names[k].count(seq[pos])) quant.insert(k);
                }
            }
            if (quant.size() == 2 && (set_intersects(body, rel_modals()) || body.count("be")) &&
                !set_intersects(body, rel_polarity())) {
                std::string act;
                for (const auto &v : seq) {
                    if (base_selection.count(v) ||
                        (scope_words["independent_reuse"].count(v) && !rel_generic().count(v) &&
                         !rel_universal().count(v) && v != "any" && !entity.count(v))) {
                        act = v;
                        break;
                    }
                }
                if (!act.empty()) {
                    for (const auto &[pat, uid] : positive["independent_reuse"]) {
                        if (std::find(pat.begin(), pat.end(), act) != pat.end()) {
                            facts["independent_reuse"] = {uid, "unrestricted quantified assignment", {act}};
                            break;
                        }
                    }
                }
            }
        }
        // Sequence with stated length
        bool slots_active = std::find(active.begin(), active.end(), "slots") != active.end();
        if (slots_active && base_model.contains("lexicon") && base_model["lexicon"].contains("sequence")) {
            size_t slot_st = raw.at("slots").at("start").get<size_t>();
            for (const auto &pr : base_model["lexicon"]["sequence"]) {
                auto term = pr.at(0).get<std::vector<std::string>>();
                std::string uid = pr.at(1).get<std::string>();
                if (term.size() != 1 || std::find(seq.begin(), seq.end(), term[0]) == seq.end()) continue;
                for (const auto &t : seg) {
                    if (t.start != slot_st) continue;
                    for (const auto &s : names["slots"]) {
                        if (seq_contained(seq, {term[0], "of", t.text, s})) {
                            facts["ordered"] = {uid, "sequence with stated length", term};
                            facts["filled"] = {uid, "sequence with stated length", term};
                        }
                    }
                }
            }
        }
        // Compound hyphenated fixed width
        if (slots_active) {
            size_t offset = raw.at("slots").at("start").get<size_t>();
            for (const auto &n : all_ns) {
                if (n.start != offset) continue;
                std::string after = utf8_slice(text, n.end, Utf8Index::build(text).cp_len());
                std::smatch cm;
                static const std::regex kComp(R"(^-([A-Za-z]+)\b)");
                if (std::regex_search(after, cm, kComp)) {
                    std::string unit = meaning_stem(cm[1].str());
                    auto uit = std::find(seq.begin(), seq.end(), unit);
                    if (uit != seq.end()) {
                        for (const auto &[uo, uid] : widths_map) {
                            if (uo.first == unit &&
                                std::find(uit + 1, seq.end(), uo.second) != seq.end()) {
                                facts["filled"] = {uid, "fixed width of the requested object", {unit, uo.second}};
                            }
                        }
                    }
                }
                break;
            }
        }
        // Universal single assignment
        bool univ = set_intersects(body, rel_universal());
        bool has_choices_norm = std::find(norm.begin(), norm.end(), "@choices") != norm.end();
        bool bad_modal = false;
        for (const auto &m : rel_modals()) {
            if (m != "must" && m != "shall" && body.count(m)) bad_modal = true;
        }
        if (univ && has_slots_norm && (has_choices_norm || body.count("#1")) && !bad_modal && body.count("#1")) {
            std::string finite;
            for (const auto &w : body) {
                bool is_v = base_selection.count(w) ||
                            (scope_words["filled"].count(w) && scope_words["independent_reuse"].count(w));
                if (is_v && is_all_ascii_alpha(w) && !rel_generic().count(w) &&
                    !rel_universal().count(w) && !entity.count(w)) {
                    finite = w;
                    break;
                }
            }
            if (!finite.empty()) {
                for (const auto &[p, uid] : positive["filled"]) {
                    if (std::find(p.begin(), p.end(), finite) != p.end()) {
                        facts["filled"] = {uid, "one alternative at each place", {finite}};
                        break;
                    }
                }
            }
        }

        // Opening goal check
        bool starts = false;
        for (const auto &p : openings) {
            if (p.size() <= seq.size() && std::equal(p.begin(), p.end(), seq.begin())) {
                starts = true;
                break;
            }
        }
        if (starts) {
            ++n_goals;
            if (n_goals > 1) return {std::nullopt, {{"stop", "multiple requested results"}}};
            // goal()
            std::optional<std::string> goal_head;
            bool base_tc_hit = false;
            if (direct && base_model.contains("facts") && base_model["facts"].contains("total_count")) {
                for (const auto &pr : base_model["facts"]["total_count"]) {
                    if (seq_contained(norm, pr.at(0).get<std::vector<std::string>>())) {
                        base_tc_hit = true;
                        break;
                    }
                }
            }
            if (base_tc_hit) {
                goal_head = "complete outcomes";
                for (const auto &w : seq) {
                    if (names["outcomes"].count(w)) {
                        goal_head = w;
                        break;
                    }
                }
            } else if (!set_intersects(body, rel_relative()) && !set_intersects(body, rel_extreme()) &&
                       !set_intersects(body, rel_polarity()) && !set_intersects(body, rel_uncertain())) {
                size_t stop = seq.size();
                for (size_t i = 1; i < seq.size(); ++i) {
                    if (rel_modals().count(seq[i]) || seq[i] == "be" || seq[i] == "do" || seq[i] == "have") {
                        stop = i;
                        break;
                    }
                }
                std::set<std::string> local_inputs = local["choices"];
                local_inputs.insert(local["slots"].begin(), local["slots"].end());
                std::vector<std::string> lead(seq.begin() + 1, seq.begin() + static_cast<std::ptrdiff_t>(stop));
                std::vector<std::string> heads;
                for (const auto &w : lead) {
                    if (names["outcomes"].count(w) ||
                        (operators.count("ordered_output") && operators["ordered_output"].count(w)) ||
                        (earlier.count(w) && cw.concrete.count(w))) {
                        heads.push_back(w);
                    }
                }
                if (!lead.empty() && goal_words.count(lead.back()) && !rel_generic().count(lead.back())) {
                    for (size_t i = 0; i + 1 < lead.size(); ++i) {
                        if (earlier.count(lead[i])) {
                            heads.push_back(lead.back());
                            break;
                        }
                    }
                }
                if (!heads.empty()) {
                    std::string target = heads.back();
                    size_t ix = static_cast<size_t>(std::find(seq.begin(), seq.end(), target) - seq.begin());
                    bool ok = !local_inputs.count(target);
                    for (size_t i = 0; i < ix && ok; ++i) {
                        const auto &w = seq[i];
                        if (w != target && !goal_words.count(w) && !entity.count(w) &&
                            !rel_generic().count(w) && !earlier.count(w)) {
                            ok = false;
                        }
                    }
                    std::vector<std::string> tail(seq.begin() + static_cast<std::ptrdiff_t>(ix + 1), seq.end());
                    std::set<std::string> tail_allowed = goal_words;
                    tail_allowed.insert(output_preds.begin(), output_preds.end());
                    tail_allowed.insert(rel_generic().begin(), rel_generic().end());
                    tail_allowed.insert(earlier.begin(), earlier.end());
                    if (operators.count("request_verb")) {
                        for (const auto &[k, _] : operators["request_verb"]) tail_allowed.insert(k);
                    }
                    if (tail.size() >= 3 && rel_modals().count(tail[0]) && tail_allowed.count(tail.back())) {
                        for (size_t i = 1; i + 1 < tail.size(); ++i) {
                            if (cw.concrete.count(tail[i])) tail_allowed.insert(tail[i]);
                        }
                    }
                    for (const auto &w : tail) {
                        if (is_all_ascii_alpha(w) && !tail_allowed.count(w)) ok = false;
                        if (local_inputs.count(w)) ok = false;
                    }
                    if (ok) goal_head = target;
                }
            }
            if (!goal_head) {
                return {std::nullopt, {{"stop", "unsupported result or restriction"}, {"clause", seq}}};
            }
            facts["total_count"] = {"teacher-grounded goal syntax", "output cardinality", {*goal_head}};
            if (operators.count("ordered_output") && operators["ordered_output"].count(*goal_head)) {
                facts["ordered"] = {operators["ordered_output"][*goal_head], "ordered output type", {*goal_head}};
            }
        } else if (!direct) {
            // covered()
            bool cov_ok = false;
            if (active.empty() && facts.empty()) {
                cov_ok = !seq.empty() && rel_prep().count(seq[0]) &&
                         std::all_of(seq.begin(), seq.end(), [&](const std::string &w) {
                             return rel_generic().count(w) || cw.concrete.count(w);
                         });
            } else if (!set_intersects(body, rel_relative())) {
                std::set<std::string> cov = rel_generic();
                cov.insert(vocabulary.begin(), vocabulary.end());
                cov.insert(base_operators.begin(), base_operators.end());
                for (const auto &[g, _] : facts) cov.insert(scope_words[g].begin(), scope_words[g].end());
                for (const auto &[_, ns] : names) cov.insert(ns.begin(), ns.end());
                for (const auto &[_, mp] : operators) {
                    for (const auto &[k, _] : mp) cov.insert(k);
                }
                for (const auto &[_, tup] : facts) {
                    for (const auto &w : std::get<2>(tup)) {
                        if (is_all_ascii_alpha(w)) cov.insert(w);
                    }
                }
                for (const auto &w : earlier) {
                    if (cw.concrete.count(w)) cov.insert(w);
                }
                for (size_t i = 0; i + 1 < seq.size(); ++i) {
                    if (entity.count(seq[i + 1]) && cw.concrete.count(seq[i])) cov.insert(seq[i]);
                }
                std::set<std::string> unknown;
                for (const auto &w : body) {
                    if (is_all_ascii_alpha(w) && !cov.count(w)) unknown.insert(w);
                }
                if (!unknown.empty() && !active.empty()) {
                    size_t first = seq.size();
                    for (size_t i = 0; i < seq.size(); ++i) {
                        if (!seq[i].empty() && seq[i][0] == '#') {
                            first = i;
                            break;
                        }
                    }
                    if (first == seq.size()) first = 0;
                    std::set<std::string> rem;
                    for (const auto &w : unknown) {
                        size_t pos = static_cast<size_t>(std::find(seq.begin(), seq.end(), w) - seq.begin());
                        if (!(cw.concrete.count(w) || (pos < first && cw.action.count(w)))) rem.insert(w);
                    }
                    unknown = std::move(rem);
                }
                cov_ok = unknown.empty();
            }
            if (!cov_ok) {
                std::vector<std::string> fg;
                for (const auto &[g, _] : facts) fg.push_back(g);
                return {std::nullopt, {{"stop", "unaccounted clause"}, {"facts", fg}, {"clause", seq}}};
            }
        }

        for (const auto &[k, v] : facts) matched[k] = v;
        earlier.insert(seq.begin(), seq.end());
        std::vector<std::string> fg;
        for (const auto &[g, _] : facts) fg.push_back(g);
        ledger.push_back({{"span", json::array({seg.front().start, seg.back().end})},
                          {"roles", active},
                          {"guards", fg}});
    }

    if (n_goals != 1 || matched.size() != 4) {
        std::vector<std::string> missing;
        for (const auto &g : kGuards) {
            if (!matched.count(g)) missing.push_back(g);
        }
        return {std::nullopt,
                {{"stop", "missing predicate"}, {"missing", missing}, {"goals", n_goals}, {"ledger", ledger}}};
    }
    json vg = json::object();
    for (const auto &[k, v] : matched) {
        vg[k] = {{"teacher_record", std::get<0>(v)},
                 {"proof", std::get<1>(v)},
                 {"pattern", std::get<2>(v)}};
    }
    json out = raw;
    out["kind"] = "learned_count_relations";
    out["verified_guards"] = vg;
    out["clauses"] = ledger;
    return {dims, out};
}

json relational_store_compile_data(const json &rows, const json &role_examples, const json &hints,
                                   const json &lex, const json &ops, const json &contrasts,
                                   const json &actions, const json &widths) {
    json role_rows = rows;
    for (const auto &re : role_examples) role_rows.push_back(re);
    return {{"base", predicate_store_compile_model(rows, hints, lex)},
            {"operators", operand_relations_train(role_rows)},
            {"anchors", operand_relations_learn_anchors(role_rows)},
            {"proof", relational_scope_learn(rows, ops, contrasts, actions, widths)}};
}

std::pair<std::optional<Dimensions>, json> relational_store_read(const json &data,
                                                                 const std::string &prompt) {
    auto learned = operand_relations_rank(data.value("operators", json::object()), prompt);
    auto anchored_r = operand_relations_anchored(data.value("anchors", json::object()), prompt);
    auto indep = operand_context_predict(data.at("base").value("roles_model", json::object()), prompt);
    auto local = meaning_numeric(data.at("base"), prompt);
    auto agree = [](const std::optional<std::pair<Dimensions, json>> &x,
                    const std::optional<std::pair<Dimensions, json>> &y) {
        if (!x || !y) return false;
        for (const auto &k : kRoles) {
            if (x->second.at(k).at("start") != y->second.at(k).at("start") ||
                x->second.at(k).at("end") != y->second.at(k).at("end")) {
                return false;
            }
        }
        return true;
    };
    std::vector<std::pair<Dimensions, json>> evidence;
    if (agree(learned, anchored_r)) evidence.push_back(*learned);
    if (agree(indep, local)) evidence.push_back(*local);
    if (evidence.empty()) return {std::nullopt, {{"stop", "no independent operand agreement"}}};
    if (evidence.size() > 1 && !agree(evidence[0], evidence[1])) {
        return {std::nullopt, {{"stop", "operand witnesses disagree"}}};
    }
    return relational_scope_read(data.at("base"), data.at("proof"), prompt, evidence[0]);
}

std::optional<std::pair<Dimensions, json>> relational_store_lookup(const StoreGuard &store,
                                                                   const std::string &prompt) {
    auto chk = relational_latest(store);
    if (!chk) return std::nullopt;
    int gen = chk->first;
    const json &prog = chk->second;
    if (!prog.is_array() || prog.size() != 3 || prog[0].get<std::string>() != kRelationalVersion) {
        return std::nullopt;
    }
    json data = decode_b85_zlib_json(prog[2].get<std::string>(), 3000000);
    auto [dims, why] = relational_store_read(data, prompt);
    if (!dims) return std::nullopt;
    why["rule_id"] = contract_id_str(relational_contract_key(gen));
    why["target_contract_id"] = contract_id_str(repeated_choices_contract());
    why["generation"] = gen;
    return std::make_pair(*dims, why);
}

std::pair<json, json> relational_store_prepare(const json &rows_in, const json &role_examples,
                                               const json &hints, const json &lex, const json &ops,
                                               const json &contrasts, const json &actions,
                                               const json &widths, const json &calibration) {
    std::map<std::string, json> training;
    for (const auto &r : rows_in) {
        if (r.value("qualified", false)) training[r.at("prompt").get<std::string>()] = r;
    }
    for (const auto &r : rows_in) {
        if (!r.value("qualified", false)) training[r.at("prompt").get<std::string>()] = r;
    }
    json rows = json::array();
    std::map<std::string, std::vector<json>> groups;
    for (const auto &[p, r] : training) {
        rows.push_back(r);
        std::string g = (r.contains("source_group") && r["source_group"].is_string() &&
                         !r["source_group"].get<std::string>().empty())
                            ? r["source_group"].get<std::string>()
                            : sha256_hex(p);
        groups[g].push_back(r);
    }
    auto grade_rel = [](const json &m, const json &rs) {
        std::vector<std::string> hits;
        json bad = json::array();
        for (const auto &r : rs) {
            auto [res, _] = relational_store_read(m, r.at("prompt").get<std::string>());
            if (!res) continue;
            const json &w = r.contains("annotation") ? r.at("annotation") : r;
            std::string rid = r.contains("label_id") ? r.at("label_id").get<std::string>() : r.value("id", "");
            if (r.value("qualified", false) && res->choices == w.value("choices", -1) &&
                res->slots == w.value("slots", -1)) {
                hits.push_back(rid);
            } else {
                bad.push_back({{"id", rid}, {"roles", json::array({res->choices, res->slots})}, {"prompt", r.at("prompt")}});
            }
        }
        return std::make_pair(hits, bad);
    };
    json model = relational_store_compile_data(rows, role_examples, hints, lex, ops, contrasts, actions, widths);
    json combined = rows;
    for (const auto &c : calibration) combined.push_back(c);
    auto [h, bad] = grade_rel(model, combined);

    json held = json::array(), errors = json::array();
    if (bad.empty() && groups.size() >= 6) {
        std::vector<std::string> gkeys;
        for (const auto &[k, _] : groups) gkeys.push_back(k);
        for (size_t i = 0; i < 5; ++i) {
            std::set<std::string> take;
            for (size_t j = i; j < gkeys.size(); j += 5) take.insert(gkeys[j]);
            json tr = json::array(), te = json::array();
            std::set<std::string> reserved;
            for (const auto &[g, rs] : groups) {
                for (const auto &r : rs) {
                    if (take.count(g)) {
                        te.push_back(r);
                        reserved.insert(r.at("prompt").get<std::string>());
                    } else {
                        tr.push_back(r);
                    }
                }
            }
            json extra = json::array();
            for (const auto &re : role_examples) {
                if (!reserved.count(re.at("prompt").get<std::string>())) extra.push_back(re);
            }
            auto [fh, fb] = grade_rel(
                relational_store_compile_data(tr, extra, hints, lex, ops, contrasts, actions, widths), te);
            for (const auto &x : fh) held.push_back(x);
            for (const auto &x : fb) errors.push_back(x);
        }
    }
    json audit = {{"accepted", h},
                  {"unsafe", bad},
                  {"held_out", held},
                  {"held_out_errors", errors},
                  {"source_groups", static_cast<int>(groups.size())}};
    return {model, audit};
}

json relational_store_publish(const StoreGuard &store, const json &rows, const json &role_examples,
                              const json &hints, const json &lex, const json &ops,
                              const json &contrasts, const json &actions, const json &widths,
                              const json &calibration) {
    auto rec = store.lookup_execution(repeated_choices_contract());
    if (!rec || !rec->value("numeric_qualified", false) ||
        rec->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "Missing qualified count operator."}};
    }
    auto [model, audit] =
        relational_store_prepare(rows, role_examples, hints, lex, ops, contrasts, actions, widths, calibration);
    if (!audit["unsafe"].empty() || !audit["held_out_errors"].empty() || audit["held_out"].empty()) {
        return {{"decision", "withheld"}, {"qualification", audit}};
    }
    std::set<std::string> id_set;
    for (const auto &r : rows) id_set.insert(r.at("label_id").get<std::string>());
    std::vector<std::string> ids(id_set.begin(), id_set.end());
    std::string key = sha256_hex(join_strings(ids, "\n"));
    model["teaching_sources"] = ids;
    size_t bytes = 0;
    std::string b85 = encode_b85_zlib_json(model, &bytes);
    json prog = json::array({kRelationalVersion, key, b85});
    FileLockGuard lk(store.dir / "count-scope-evidence" / "publish-relations.lock");
    auto prev = relational_latest(store);
    int gen = prev ? (prev->first + 1) : 0;
    if (prev) {
        if (prev->second == prog) {
            return {{"decision", "verified"},
                    {"generation", prev->first},
                    {"bytes", bytes},
                    {"qualification", audit}};
        }
        json why = decode_b85_zlib_json(prev->second.at(2).get<std::string>(), 3000000);
        for (const auto &s : why.value("teaching_sources", json::array())) {
            if (!id_set.count(s.get<std::string>())) {
                return {{"decision", "withheld"}, {"reason", "Stale evidence set."}};
            }
        }
    }
    store.admit(relational_contract_key(gen), prog,
                {{"teacher_request_id", audit.at("held_out").at(0)},
                 {"source_digest", key},
                 {"proof",
                  "Numerical role agreement, signed local predicates and grouped boundary validation"}});
    return {{"decision", "admitted"},
            {"generation", gen},
            {"bytes", bytes},
            {"qualification", audit}};
}

} // namespace anpm::counting

/* ============================================================================
 * C ABI Exports (Scope, Classifier, Predicate Store, Relational Scope)
 * ============================================================================ */

extern "C" {

int anpm_count_scope_parse(const char *store_path, const char *req_json, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "bind_scope"}, {"prompt", req_json}};
        std::string action = req.value("action", "bind_scope");

        if (action == "number_spans") {
            json arr = json::array();
            for (const auto &sp : number_spans(req.at("prompt").get<std::string>())) {
                arr.push_back(sp.to_json());
            }
            if (json_out) *json_out = dup_string(arr.dump());
            return 1;
        }
        if (action == "enforce_asserted_scope") {
            json res = enforce_asserted_scope(req.at("row"));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "unresolved_alternative") {
            bool u = unresolved_alternative(req.at("prompt").get<std::string>());
            if (json_out) *json_out = dup_string(json{{"unresolved", u}}.dump());
            return u ? 1 : 0;
        }
        if (action == "formula_matches") {
            bool ok = formula_matches(req.at("expression").get<std::string>(),
                                      req.at("choices").get<int>(), req.at("slots").get<int>());
            if (json_out) *json_out = dup_string(json{{"matches", ok}}.dump());
            return ok ? 1 : 0;
        }
        if (action == "compile_model") {
            json m = scope_build_model(req.at("rows"));
            if (json_out) *json_out = dup_string(m.dump());
            return 1;
        }
        if (action == "predict") {
            auto hit = scope_model_predict(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "permits_new_reading") {
            bool ok = scope_model_permits_new_reading(req.at("model"), req.at("prompt").get<std::string>());
            if (json_out) *json_out = dup_string(json{{"permits", ok}}.dump());
            return ok ? 1 : 0;
        }
        if (action == "recheck") {
            TeacherClient tc{nullptr, nullptr};
            json res = scope_recheck(nullptr, req.value("item", json::object()), req.at("event"), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "bind_scope") {
            auto hit = bind_scope(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "inspect_scope") {
            auto hit = inspect_scope(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first ? json(hit->first->choices) : json(nullptr)},
                        {"slots", hit->first ? json(hit->first->slots) : json(nullptr)},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "publish") {
            json res = scope_publish(store, req.value("rows", json::array()),
                                     req.value("validation", json::array()),
                                     req.value("hints", json::array()),
                                     req.value("role_records", json::array()),
                                     req.value("cardinals", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "enqueue_scope") {
            auto res = scope_enqueue(store, req.at("item"), req.value("decision", json::object()));
            if (!res) return 0;
            if (json_out) *json_out = dup_string(res->dump());
            return 1;
        }
        if (action == "repeated_choices_handle") {
            json run = json::object();
            if (!repeated_choices_handle(store, req.at("prompt").get<std::string>(), run)) return 0;
            if (json_out) *json_out = dup_string(run.dump());
            return 1;
        }
        throw ValueError("Unknown scope action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_scope_classify(const char *req_json, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        std::string action = req.value("action", "predict");
        if (action == "literals") {
            json res = classifier_literals(req.at("text").get<std::string>());
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "build") {
            json res = lexical_scope_build(req.value("rows", json::array()),
                                           req.value("hints", json::array()),
                                           req.value("role_records", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "predict") {
            auto hit = lexical_scope_predict(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "lexical_qualification") {
            auto [model, summary] = lexical_qualification(req.value("rows", json::array()),
                                                          req.value("hints", json::array()),
                                                          req.value("role_records", json::array()),
                                                          req.value("validation", json::array()));
            json res = {{"model", model ? *model : json(nullptr)}, {"summary", summary}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown scope_classify action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_predicate_store_query(const char *store_path, const char *req_json,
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
            json res = predicate_store_compile_model(req.value("rows", json::array()),
                                                     req.value("hints", json::array()),
                                                     req.value("lex", json::object()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "read") {
            auto [dims, receipt] = predicate_store_read(req.at("model"), req.at("prompt").get<std::string>());
            json res = {{"choices", dims ? json(dims->choices) : json(nullptr)},
                        {"slots", dims ? json(dims->slots) : json(nullptr)},
                        {"receipt", receipt}};
            if (json_out) *json_out = dup_string(res.dump());
            return dims ? 1 : 0;
        }
        if (action == "grade") {
            auto [hits, bad] = predicate_store_grade(req.at("model"), req.at("rows"));
            if (json_out) *json_out = dup_string(json{{"hits", hits}, {"bad", bad}}.dump());
            return 1;
        }
        if (action == "prepare") {
            auto [data, metrics] = predicate_store_prepare(req.value("rows", json::array()),
                                                           req.value("hints", json::array()),
                                                           req.value("lex", json::object()),
                                                           req.value("calibration", json::array()));
            if (json_out) *json_out = dup_string(json{{"model", data}, {"metrics", metrics}}.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = predicate_store_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "publish") {
            json res = predicate_store_publish(store, req.value("rows", json::array()),
                                               req.value("hints", json::array()),
                                               req.value("lex", json::object()),
                                               req.value("calibration", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "update") {
            json res = predicate_store_update(store, req.value("rows", json::array()),
                                              req.value("hints", json::array()),
                                              req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "contrasts_acquire") {
            json res = predicate_contrast_acquire(store, tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown predicate_store action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_relational_scope_eval(const char *store_path, const char *req_json,
                                     anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        (void)teacher_cb;
        (void)ctx;
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = looks_like_json_object(req_json) ? json::parse(req_json)
                                                    : json{{"action", "lookup"}, {"prompt", req_json}};
        std::string action = req.value("action", "lookup");

        if (action == "learn") {
            json res = relational_scope_learn(req.value("rows", json::array()),
                                              req.value("operator_bank", json::object()),
                                              req.value("contrasts", json::array()),
                                              req.value("actions", json::array()),
                                              req.value("widths", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "compile_data") {
            json res = relational_store_compile_data(
                req.value("rows", json::array()), req.value("role_examples", json::array()),
                req.value("hints", json::array()), req.value("lex", json::object()),
                req.value("ops", json::object()), req.value("contrasts", json::array()),
                req.value("actions", json::array()), req.value("widths", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "read") {
            auto [dims, receipt] = relational_store_read(req.at("model"), req.at("prompt").get<std::string>());
            json res = {{"choices", dims ? json(dims->choices) : json(nullptr)},
                        {"slots", dims ? json(dims->slots) : json(nullptr)},
                        {"receipt", receipt}};
            if (json_out) *json_out = dup_string(res.dump());
            return dims ? 1 : 0;
        }
        if (action == "prepare") {
            auto [m, audit] = relational_store_prepare(
                req.value("rows", json::array()), req.value("role_examples", json::array()),
                req.value("hints", json::array()), req.value("lex", json::object()),
                req.value("ops", json::object()), req.value("contrasts", json::array()),
                req.value("actions", json::array()), req.value("widths", json::array()),
                req.value("calibration", json::array()));
            if (json_out) *json_out = dup_string(json{{"model", m}, {"audit", audit}}.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = relational_store_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "publish") {
            json res = relational_store_publish(
                store, req.value("rows", json::array()), req.value("role_examples", json::array()),
                req.value("hints", json::array()), req.value("lex", json::object()),
                req.value("ops", json::object()), req.value("contrasts", json::array()),
                req.value("actions", json::array()), req.value("widths", json::array()),
                req.value("calibration", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown relational_scope action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
