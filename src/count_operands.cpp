#include "counting_internal.hpp"

namespace anpm::counting {

namespace {

const std::array<std::string, 3> kPorts = {"choices", "slots", "other"};

const std::set<std::string> &kFunctionWords() {
    static const std::set<std::string> k = {
        "a",      "an",     "the",   "some",  "any",   "each",  "every", "all",   "both",  "no",
        "this",   "that",   "these", "those", "and",   "or",    "but",   "if",    "whether","to",
        "of",     "in",     "at",    "on",    "from",  "for",   "with",  "into",  "by",    "as",
        "than",   "per",    "over",  "within","without","is",   "are",   "was",   "were",  "be",
        "has",    "have",   "had",   "can",   "may",   "must",  "will",  "do",    "does",  "it",
        "its",    "they",   "their", "there", "how",   "many",  "what",  "which", "up",    "out",
        "again",  "not",    "only",  "one",   "another","more", "where", "across","when",  "then"};
    return k;
}

const std::set<std::string> &kConnectors() {
    static const std::set<std::string> k = []() {
        auto s = kFunctionWords();
        for (const char *w : {"my", "you", "she", "he", "i", "our", "am", "so", "just", "exactly"}) {
            s.insert(w);
        }
        return s;
    }();
    return k;
}

bool is_bound_punct(const std::string &w) {
    return w == "." || w == "?" || w == "!" || w == "," || w == ";" || w == ":";
}

struct PromptView {
    std::vector<WordTok> toks;
    std::vector<std::pair<NumberSpan, size_t>> nums;
};

PromptView make_view(const std::string &prompt) {
    PromptView pv;
    pv.toks = scope_words(prompt);
    auto spans = number_spans(prompt);
    std::unordered_map<size_t, size_t> pos_map;
    for (size_t i = 0; i < pv.toks.size(); ++i) pos_map[pv.toks[i].start] = i;
    for (const auto &x : spans) {
        auto it = pos_map.find(x.start);
        if (it != pos_map.end()) pv.nums.emplace_back(x, it->second);
    }
    return pv;
}

std::map<std::string, double> context_features(const std::vector<WordTok> &tokens, size_t pos,
                                               const std::map<std::string, std::string> &names) {
    std::vector<std::string> text;
    text.reserve(tokens.size());
    for (const auto &w : tokens) text.push_back(w.text);

    auto shape = [&](const std::string &w) -> std::string {
        if (!w.empty() && w[0] == '#') return "$";
        auto it = names.find(w);
        if (it != names.end()) return "@" + it->second;
        return (kFunctionWords().count(w) || !is_all_ascii_alpha(w)) ? w : "*";
    };
    auto number_tok = [](const std::string &w) -> std::string {
        return (!w.empty() && w[0] == '#') ? "$" : w;
    };

    std::map<std::string, double> f;
    for (const auto &[side, dir] : std::vector<std::pair<std::string, int>>{{"L", -1}, {"R", 1}}) {
        std::vector<std::string> seq;
        for (int offset = 1; offset < 8; ++offset) {
            int idx = static_cast<int>(pos) + dir * offset;
            if (idx < 0 || idx >= static_cast<int>(text.size())) break;
            const std::string &tok = text[static_cast<size_t>(idx)];
            if (tok == "." || tok == "," || tok == ";" || tok == "?" || tok == "!") break;
            seq.push_back(tok);
        }
        size_t max_sp = std::min<size_t>(4, seq.size());
        for (size_t sp = 1; sp <= max_sp; ++sp) {
            std::vector<std::string> num_s, shp_s;
            for (size_t k = 0; k < sp; ++k) {
                num_s.push_back(number_tok(seq[k]));
                shp_s.push_back(shape(seq[k]));
            }
            f[side + " " + std::to_string(sp) + " " + join_strings(num_s, " ")] = 1.25;
            f[side + "~" + join_strings(shp_s, " ")] = 0.8;
        }
        for (size_t n = 0; n < seq.size(); ++n) {
            f[side + std::to_string(n) + " " + number_tok(seq[n])] =
                1.0 / (1.0 + 0.25 * static_cast<double>(n));
        }
        if (dir == 1) {
            for (size_t h = 0; h < std::min<size_t>(3, seq.size()); ++h) {
                const std::string &head = seq[h];
                if (kFunctionWords().count(head) || !is_all_ascii_alpha(head)) continue;
                for (size_t i = 0; i < text.size(); ++i) {
                    if (text[i] != head || i == pos + h + 1) continue;
                    for (int n : {-2, -1, 1, 2}) {
                        int target = static_cast<int>(i) + n;
                        if (0 <= target && target < static_cast<int>(text.size())) {
                            f["co" + std::to_string(n) + " " +
                              number_tok(text[static_cast<size_t>(target)])] =
                                0.65 / static_cast<double>(h + 1);
                        }
                    }
                }
            }
        }
        for (size_t i = 0; i < std::min<size_t>(2, seq.size()); ++i) {
            auto it = names.find(seq[i]);
            if (it != names.end()) f[side + " typed " + it->second] = 1.0;
        }
    }
    if (text[pos] == "#1") f["unit cardinal"] = 1.0;
    return f;
}

/* Exact C++20 softmax logistic regression matching numpy gradient descent */
json fit_softmax_quantized(const std::vector<std::map<std::string, double>> &feats,
                           const std::vector<int> &labels, int iters, double lr, double l2,
                           double scale) {
    std::set<std::string> key_set;
    for (const auto &f : feats) {
        for (const auto &[k, _] : f) key_set.insert(k);
    }
    std::vector<std::string> keys(key_set.begin(), key_set.end());
    std::unordered_map<std::string, size_t> col_idx;
    col_idx.reserve(keys.size());
    for (size_t i = 0; i < keys.size(); ++i) col_idx[keys[i]] = i;

    size_t n_rows = feats.size();
    size_t n_cols = keys.size();
    std::vector<std::vector<std::pair<size_t, double>>> rows(n_rows);
    for (size_t i = 0; i < n_rows; ++i) {
        rows[i].reserve(feats[i].size());
        for (const auto &[k, v] : feats[i]) rows[i].emplace_back(col_idx.at(k), v);
    }

    std::vector<double> w(n_cols * 3, 0.0);
    std::vector<double> grad(n_cols * 3, 0.0);
    double inv_n = 1.0 / static_cast<double>(n_rows);

    for (int it = 0; it < iters; ++it) {
        std::fill(grad.begin(), grad.end(), 0.0);
        for (size_t i = 0; i < n_rows; ++i) {
            double logits[3] = {0.0, 0.0, 0.0};
            for (const auto &[c, val] : rows[i]) {
                logits[0] += val * w[c * 3 + 0];
                logits[1] += val * w[c * 3 + 1];
                logits[2] += val * w[c * 3 + 2];
            }
            double mx = std::max({logits[0], logits[1], logits[2]});
            double e0 = std::exp(logits[0] - mx);
            double e1 = std::exp(logits[1] - mx);
            double e2 = std::exp(logits[2] - mx);
            double inv_s = 1.0 / (e0 + e1 + e2);
            double d[3] = {e0 * inv_s - (labels[i] == 0 ? 1.0 : 0.0),
                           e1 * inv_s - (labels[i] == 1 ? 1.0 : 0.0),
                           e2 * inv_s - (labels[i] == 2 ? 1.0 : 0.0)};
            for (const auto &[c, val] : rows[i]) {
                grad[c * 3 + 0] += val * d[0];
                grad[c * 3 + 1] += val * d[1];
                grad[c * 3 + 2] += val * d[2];
            }
        }
        for (size_t k = 0; k < n_cols * 3; ++k) {
            w[k] -= lr * (grad[k] * inv_n + l2 * w[k]);
        }
    }

    json packed = json::object();
    for (size_t c = 0; c < n_cols; ++c) {
        int q0 = static_cast<int>(std::rint(w[c * 3 + 0] * scale));
        int q1 = static_cast<int>(std::rint(w[c * 3 + 1] * scale));
        int q2 = static_cast<int>(std::rint(w[c * 3 + 2] * scale));
        if (q0 != 0 || q1 != 0 || q2 != 0) {
            packed[keys[c]] = json::array({q0, q1, q2});
        }
    }
    return packed;
}

std::vector<std::array<std::map<std::string, double>, 2>> relation_word_views(
    const std::string &q, const std::vector<NumberSpan> &numbers) {
    auto tokens = scope_words(q);
    std::unordered_map<size_t, size_t> ix;
    std::vector<std::string> raw;
    raw.reserve(tokens.size());
    for (size_t i = 0; i < tokens.size(); ++i) {
        ix[tokens[i].start] = i;
        raw.push_back(tokens[i].text);
    }
    auto context = [&](size_t pos, int dir, int limit) {
        std::vector<std::string> out;
        for (int j = 1; j <= limit; ++j) {
            int k = static_cast<int>(pos) + dir * j;
            if (k < 0 || k >= static_cast<int>(raw.size())) break;
            const std::string &tk = raw[static_cast<size_t>(k)];
            if (is_bound_punct(tk)) break;
            out.push_back((!tk.empty() && tk[0] == '#') ? "NUM" : tk);
        }
        return out;
    };

    std::vector<std::array<std::map<std::string, double>, 2>> views;
    views.reserve(numbers.size());
    for (const auto &span : numbers) {
        auto it = ix.find(span.start);
        if (it == ix.end()) return {};
        size_t i = it->second;
        std::array<std::map<std::string, double>, 2> features;
        if (span.value == 1) {
            features[0]["unit numeral"] = 2.0;
            features[1]["unit numeral"] = 2.0;
        }
        for (const auto &[name, d] : std::vector<std::pair<std::string, int>>{{"before", -1}, {"after", 1}}) {
            auto side = context(i, d, 6);
            for (size_t j = 0; j < side.size(); ++j) {
                features[0][name + " " + std::to_string(j) + " " + side[j]] +=
                    1.3 / (1.0 + static_cast<double>(j) * 0.3);
            }
            for (size_t n : {1u, 2u, 3u, 4u}) {
                if (side.size() >= n) {
                    std::vector<std::string> tmpl;
                    for (size_t m = 0; m < n; ++m) {
                        const auto &w = side[m];
                        tmpl.push_back((kConnectors().count(w) || w == "NUM") ? w : "*");
                    }
                    features[0][name + " template " + join_strings(tmpl, " ")] = 1.0;
                }
            }
        }
        auto cands = context(i, 1, 3);
        for (size_t j = 0; j < cands.size(); ++j) {
            const std::string &noun = cands[j];
            if (noun == "NUM" || kConnectors().count(noun) || !is_all_ascii_alpha(noun)) continue;
            features[1]["entity " + noun] = 1.0 / (1.0 + 0.35 * static_cast<double>(j));
            for (size_t k = 0; k < raw.size(); ++k) {
                if (raw[k] != noun || k == i + j + 1) continue;
                features[1]["recurs " + std::to_string(j)] = 1.0;
                for (const auto &[name, d] :
                     std::vector<std::pair<std::string, int>>{{"previous", -1}, {"next", 1}}) {
                    auto nearby = context(k, d, 4);
                    for (size_t n : {1u, 2u}) {
                        if (nearby.size() >= n) {
                            std::vector<std::string> sl(nearby.begin(),
                                                        nearby.begin() + static_cast<std::ptrdiff_t>(n));
                            std::string f = name + "-reference " + join_strings(sl, " ");
                            double val = 1.7 / (1.0 + 0.45 * static_cast<double>(j));
                            auto fit = features[1].find(f);
                            features[1][f] = (fit == features[1].end()) ? val : std::max(fit->second, val);
                        }
                    }
                    for (size_t dist = 0; dist < nearby.size(); ++dist) {
                        features[1][name + " " + std::to_string(dist) + " " + nearby[dist]] =
                            1.0 / (1.0 + 0.45 * static_cast<double>(j) + 0.3 * static_cast<double>(dist));
                    }
                }
            }
        }
        views.push_back(std::move(features));
    }
    return views;
}

std::vector<std::set<std::string>> identity_features(const std::string &prompt,
                                                     const std::vector<NumberSpan> &numbers) {
    auto tokens = scope_words(prompt);
    std::unordered_map<size_t, size_t> loc;
    std::vector<std::string> raw;
    raw.reserve(tokens.size());
    for (size_t i = 0; i < tokens.size(); ++i) {
        loc[tokens[i].start] = i;
        raw.push_back(tokens[i].text);
    }
    std::vector<std::set<std::string>> result;
    result.reserve(numbers.size());
    for (const auto &number : numbers) {
        auto it = loc.find(number.start);
        if (it == loc.end()) return {};
        size_t i = it->second;
        std::vector<std::string> left, right;
        for (int j = 1; j <= 4; ++j) {
            int k = static_cast<int>(i) - j;
            if (k < 0 || is_bound_punct(raw[static_cast<size_t>(k)])) break;
            const auto &tk = raw[static_cast<size_t>(k)];
            left.push_back((!tk.empty() && tk[0] == '#') ? "NUM" : tk);
        }
        for (int j = 1; j <= 4; ++j) {
            size_t k = i + static_cast<size_t>(j);
            if (k >= raw.size() || is_bound_punct(raw[k])) break;
            const auto &tk = raw[k];
            right.push_back((!tk.empty() && tk[0] == '#') ? "NUM" : tk);
        }
        std::set<std::string> feats;
        for (const auto &[typ, side] :
             std::vector<std::pair<std::string, const std::vector<std::string> *>>{{"L", &left}, {"R", &right}}) {
            for (size_t n : {1u, 2u, 3u}) {
                if (side->size() >= n) {
                    std::vector<std::string> sl(side->begin(),
                                                side->begin() + static_cast<std::ptrdiff_t>(n));
                    feats.insert(typ + " " + join_strings(sl, " "));
                }
            }
        }
        for (size_t j = 0; j < std::min<size_t>(3, right.size()); ++j) {
            const std::string &noun = right[j];
            if (!is_all_ascii_alpha(noun) || kConnectors().count(noun)) continue;
            for (size_t idx = 0; idx < raw.size(); ++idx) {
                if (raw[idx] != noun || idx == i + 1 + j) continue;
                size_t b0 = (idx >= 3) ? (idx - 3) : 0;
                std::vector<std::string> before(raw.begin() + static_cast<std::ptrdiff_t>(b0),
                                                raw.begin() + static_cast<std::ptrdiff_t>(idx));
                size_t a1 = std::min(raw.size(), idx + 4);
                std::vector<std::string> after(raw.begin() + static_cast<std::ptrdiff_t>(idx + 1),
                                               raw.begin() + static_cast<std::ptrdiff_t>(a1));
                for (size_t n : {1u, 2u, 3u}) {
                    if (before.size() >= n) {
                        std::vector<std::string> sl(before.end() - static_cast<std::ptrdiff_t>(n),
                                                    before.end());
                        feats.insert("referent before " + join_strings(sl, " "));
                    }
                    if (after.size() >= n) {
                        std::vector<std::string> sl(after.begin(),
                                                    after.begin() + static_cast<std::ptrdiff_t>(n));
                        feats.insert("referent after " + join_strings(sl, " "));
                    }
                }
            }
        }
        result.push_back(std::move(feats));
    }
    return result;
}

} // namespace

/* ============================================================================
 * 1. Operand Context (moc_count_operand_context.py)
 * ============================================================================ */

json operand_context_build(const json &rows) {
    std::set<std::string> seen;
    struct TrainRec {
        PromptView pv;
        std::map<std::pair<size_t, size_t>, std::string> labels;
    };
    std::vector<TrainRec> training;
    std::map<std::string, std::set<std::string>> votes;

    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        std::string prompt = row.at("prompt").get<std::string>();
        if (!seen.insert(prompt).second) continue;
        json spans = row.value("spans", json::object());
        if (!spans.is_object() || !spans.contains("choices") || !spans["choices"].is_object() ||
            !spans.contains("slots") || !spans["slots"].is_object()) {
            continue;
        }
        std::map<std::pair<size_t, size_t>, std::string> labels;
        for (const char *role : {"choices", "slots"}) {
            const auto &x = spans.at(role);
            labels[{x.at("start").get<size_t>(), x.at("end").get<size_t>()}] = role;
        }
        auto pv = make_view(prompt);
        std::set<std::pair<size_t, size_t>> observed;
        for (const auto &[sp, _] : pv.nums) observed.emplace(sp.start, sp.end);
        bool all_obs = (labels.size() == 2);
        for (const auto &[k, _] : labels) {
            if (!observed.count(k)) all_obs = false;
        }
        if (!all_obs) continue;
        training.push_back({std::move(pv), std::move(labels)});
        for (const char *role : {"choices", "slots"}) {
            auto nm = scope_words(row.value("names", json::object()).value(std::string(role) + "_noun", ""));
            if (nm.size() == 1 && is_all_ascii_alpha(nm[0].text)) votes[nm[0].text].insert(role);
        }
    }
    std::map<std::string, std::string> names;
    for (const auto &[w, rs] : votes) {
        if (rs.size() == 1) names[w] = *rs.begin();
    }
    std::vector<std::map<std::string, double>> feats;
    std::vector<int> labels;
    std::set<int> seen_cls;
    for (const auto &tr : training) {
        for (const auto &[span, pos] : tr.pv.nums) {
            auto it = tr.labels.find({span.start, span.end});
            std::string role = (it != tr.labels.end()) ? it->second : "other";
            int y = (role == "choices") ? 0 : (role == "slots") ? 1 : 2;
            feats.push_back(context_features(tr.pv.toks, pos, names));
            labels.push_back(y);
            seen_cls.insert(y);
        }
    }
    if (feats.empty() || seen_cls.size() != 3) return json::object();
    json weights = fit_softmax_quantized(feats, labels, 90, 0.8, 0.026, 64.0);
    return {{"names", names},
            {"weights", weights},
            {"teaching_sources", static_cast<int>(training.size())}};
}

std::optional<std::pair<Dimensions, json>> operand_context_predict(const json &model,
                                                                   const std::string &prompt) {
    if (!model.is_object() || model.empty() || !model.contains("weights") || !model.contains("names")) {
        return std::nullopt;
    }
    auto pv = make_view(prompt);
    if (pv.nums.size() < 2 || pv.nums.size() > 8) return std::nullopt;
    std::map<std::string, std::string> names;
    for (auto &[k, v] : model.at("names").items()) names[k] = v.get<std::string>();
    const auto &weights = model.at("weights");

    std::vector<std::array<double, 3>> scores;
    scores.reserve(pv.nums.size());
    for (const auto &[_, pos] : pv.nums) {
        std::array<double, 3> vals = {0.0, 0.0, 0.0};
        for (const auto &[key, v] : context_features(pv.toks, pos, names)) {
            auto wit = weights.find(key);
            if (wit != weights.end() && wit->is_array() && wit->size() == 3) {
                vals[0] += (*wit)[0].get<double>() * v / 64.0;
                vals[1] += (*wit)[1].get<double>() * v / 64.0;
                vals[2] += (*wit)[2].get<double>() * v / 64.0;
            }
        }
        scores.push_back(vals);
    }

    std::vector<std::tuple<double, size_t, size_t>> options;
    for (size_t i = 0; i < pv.nums.size(); ++i) {
        for (size_t j = 0; j < pv.nums.size(); ++j) {
            if (i == j) continue;
            int cv = pv.nums[i].first.value, sv = pv.nums[j].first.value;
            if (!(2 <= cv && cv <= 32 && 1 <= sv && sv <= 16)) continue;
            bool bad = false;
            double other_sum = 0.0;
            for (size_t k = 0; k < pv.nums.size(); ++k) {
                if (k == i || k == j) continue;
                if (pv.nums[k].first.value != 1) {
                    bad = true;
                    break;
                }
                other_sum += scores[k][2];
            }
            if (bad) continue;
            options.emplace_back(scores[i][0] + scores[j][1] + other_sum, i, j);
        }
    }
    if (options.empty()) return std::nullopt;
    std::sort(options.begin(), options.end(),
              [](const auto &a, const auto &b) { return a > b; });
    auto [best, bi, bj] = options[0];
    if ((options.size() > 1 && best - std::get<0>(options[1]) < 1.0) ||
        scores[bi][0] - std::max(scores[bi][1], scores[bi][2]) < 0.05 ||
        scores[bj][1] - std::max(scores[bj][0], scores[bj][2]) < 0.05) {
        return std::nullopt;
    }
    return std::make_pair(Dimensions(pv.nums[bi].first.value, pv.nums[bj].first.value),
                          json{{"choices", pv.nums[bi].first.to_json()},
                               {"slots", pv.nums[bj].first.to_json()}});
}

/* ============================================================================
 * 2. Operand Relations & Anchors (moc_count_operand_relations.py)
 * ============================================================================ */

json operand_relations_train(const json &rows) {
    std::vector<std::map<std::string, double>> feats0, feats1;
    std::vector<int> labels;
    std::set<std::pair<std::string, std::vector<std::pair<std::pair<size_t, size_t>, std::string>>>>
        observations;

    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        json ports = r.value("spans", json::object());
        if (!ports.is_object() || !ports.contains("choices") || !ports["choices"].is_object() ||
            !ports.contains("slots") || !ports["slots"].is_object()) {
            continue;
        }
        std::string prompt = r.at("prompt").get<std::string>();
        auto ns = number_spans(prompt);
        std::map<std::pair<size_t, size_t>, std::string> loc;
        for (const char *k : {"choices", "slots"}) {
            loc[{ports[k].at("start").get<size_t>(), ports[k].at("end").get<size_t>()}] = k;
        }
        std::set<std::pair<size_t, size_t>> nset;
        for (const auto &n : ns) nset.emplace(n.start, n.end);
        bool subset = (loc.size() == 2);
        for (const auto &[k, _] : loc) {
            if (!nset.count(k)) subset = false;
        }
        if (!subset) continue;
        std::vector<std::pair<std::pair<size_t, size_t>, std::string>> loc_vec(loc.begin(), loc.end());
        if (!observations.emplace(prompt, std::move(loc_vec)).second) continue;
        auto views = relation_word_views(prompt, ns);
        if (views.size() != ns.size()) continue;
        for (size_t i = 0; i < ns.size(); ++i) {
            auto it = loc.find({ns[i].start, ns[i].end});
            std::string role = (it != loc.end()) ? it->second : "other";
            int y = (role == "choices") ? 0 : (role == "slots") ? 1 : 2;
            feats0.push_back(std::move(views[i][0]));
            feats1.push_back(std::move(views[i][1]));
            labels.push_back(y);
        }
    }
    if (labels.size() < 8) return json::object();
    json local_w = fit_softmax_quantized(feats0, labels, 120, 0.75, 0.012, 80.0);
    json entity_w = fit_softmax_quantized(feats1, labels, 120, 0.75, 0.012, 80.0);
    return {{"local", local_w},
            {"entity", entity_w},
            {"examples", static_cast<int>(labels.size())}};
}

std::optional<std::pair<Dimensions, json>> operand_relations_rank(const json &model,
                                                                  const std::string &q) {
    auto nums = number_spans(q);
    if (!model.is_object() || model.empty() || !model.contains("local") ||
        !model.contains("entity") || nums.size() < 2 || nums.size() > 10) {
        return std::nullopt;
    }
    auto vectors = relation_word_views(q, nums);
    if (vectors.size() != nums.size()) return std::nullopt;

    std::array<std::vector<std::tuple<double, size_t, size_t>>, 2> scores;
    const char *fields[2] = {"local", "entity"};
    for (int view = 0; view < 2; ++view) {
        const auto &wmap = model.at(fields[view]);
        std::vector<std::array<double, 3>> table;
        table.reserve(nums.size());
        for (const auto &vec : vectors) {
            std::array<double, 3> logit = {0.0, 0.0, 0.0};
            for (const auto &[key, val] : vec[static_cast<size_t>(view)]) {
                auto wit = wmap.find(key);
                if (wit != wmap.end() && wit->is_array() && wit->size() == 3) {
                    logit[0] += (*wit)[0].get<double>() * val / 80.0;
                    logit[1] += (*wit)[1].get<double>() * val / 80.0;
                    logit[2] += (*wit)[2].get<double>() * val / 80.0;
                }
            }
            table.push_back(logit);
        }
        auto &cands = scores[static_cast<size_t>(view)];
        for (size_t i = 0; i < nums.size(); ++i) {
            for (size_t j = 0; j < nums.size(); ++j) {
                if (i == j) continue;
                int c = nums[i].value, s = nums[j].value;
                if (!(2 <= c && c <= 32 && 1 <= s && s <= 16)) continue;
                bool bad = false;
                double other = 0.0;
                for (size_t k = 0; k < nums.size(); ++k) {
                    if (k == i || k == j) continue;
                    if (nums[k].value != 1) {
                        bad = true;
                        break;
                    }
                    other += table[k][2];
                }
                if (bad) continue;
                cands.emplace_back(table[i][0] + table[j][1] + other, i, j);
            }
        }
        if (cands.empty()) return std::nullopt;
        std::sort(cands.begin(), cands.end(), [](const auto &a, const auto &b) { return a > b; });
    }
    auto [s0, i0, j0] = scores[0][0];
    auto [s1, i1, j1] = scores[1][0];
    if (i0 != i1 || j0 != j1) return std::nullopt;
    double m0 = (scores[0].size() > 1) ? (s0 - std::get<0>(scores[0][1])) : s0;
    double m1 = (scores[1].size() > 1) ? (s1 - std::get<0>(scores[1][1])) : s1;
    if (std::min(m0, m1) < 0.06 || (m0 + m1) < 0.65) return std::nullopt;
    return std::make_pair(Dimensions(nums[i0].value, nums[j0].value),
                          json{{"choices", nums[i0].to_json()}, {"slots", nums[j0].to_json()}});
}

json operand_relations_learn_anchors(const json &rows) {
    std::map<std::string, std::map<std::string, std::set<std::string>>> obs;
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        json spans = row.value("spans", json::object());
        if (!spans.is_object() || !spans.contains("choices") || !spans["choices"].is_object() ||
            !spans.contains("slots") || !spans["slots"].is_object()) {
            continue;
        }
        std::string prompt = row.at("prompt").get<std::string>();
        auto nums = number_spans(prompt);
        auto groups = identity_features(prompt, nums);
        if (groups.size() != nums.size()) continue;
        std::map<std::pair<size_t, size_t>, std::string> offsets;
        for (const char *k : {"choices", "slots"}) {
            offsets[{spans[k].at("start").get<size_t>(), spans[k].at("end").get<size_t>()}] = k;
        }
        std::set<std::pair<size_t, size_t>> nset;
        for (const auto &n : nums) nset.emplace(n.start, n.end);
        bool subset = true;
        for (const auto &[k, _] : offsets) {
            if (!nset.count(k)) subset = false;
        }
        if (!subset) continue;
        std::string grp = (row.contains("source_group") && row["source_group"].is_string() &&
                           !row["source_group"].get<std::string>().empty())
                              ? row["source_group"].get<std::string>()
                              : row.at("label_id").get<std::string>();
        for (size_t i = 0; i < nums.size(); ++i) {
            auto it = offsets.find({nums[i].start, nums[i].end});
            std::string role = (it != offsets.end()) ? it->second : "other";
            for (const auto &term : groups[i]) obs[term][role].insert(grp);
        }
    }
    json anchors = json::object();
    for (const auto &[term, data] : obs) {
        if (data.size() == 1) {
            const auto &[role, ids] = *data.begin();
            if ((role == "choices" || role == "slots") && ids.size() >= 2) {
                anchors[term] = json::array({role, static_cast<int>(ids.size())});
            }
        }
    }
    return anchors;
}

std::optional<std::pair<Dimensions, json>> operand_relations_anchored(const json &anchors,
                                                                      const std::string &prompt) {
    if (!anchors.is_object()) return std::nullopt;
    auto nums = number_spans(prompt);
    if (nums.size() > 8) return std::nullopt;
    std::vector<size_t> dims;
    for (size_t j = 0; j < nums.size(); ++j) {
        if (nums[j].value > 1) dims.push_back(j);
    }
    if (dims.size() != 2) return std::nullopt;
    auto features = identity_features(prompt, nums);
    if (features.empty()) return std::nullopt;
    std::array<std::string, 2> roles;
    for (size_t di = 0; di < 2; ++di) {
        std::set<std::string> possible;
        for (const auto &t : features[dims[di]]) {
            auto it = anchors.find(t);
            if (it != anchors.end() && it->is_array() && !it->empty()) {
                possible.insert((*it)[0].get<std::string>());
            }
        }
        if (possible.size() > 1) return std::nullopt;
        roles[di] = possible.empty() ? "" : *possible.begin();
    }
    if ((roles[0].empty() && roles[1].empty()) || roles[0] == roles[1]) return std::nullopt;
    size_t p = (roles[0] == "choices" || roles[1] == "slots") ? dims[0] : dims[1];
    size_t j = (p == dims[0]) ? dims[1] : dims[0];
    if (nums[p].value > 32 || nums[j].value > 16) return std::nullopt;
    return std::make_pair(Dimensions(nums[p].value, nums[j].value),
                          json{{"choices", nums[p].to_json()}, {"slots", nums[j].to_json()}});
}

/* ============================================================================
 * 3. Operand Lessons (moc_count_operand_lessons.py)
 * ============================================================================ */

json operand_lessons_acquire(const fs::path &folder, const TeacherClient &tc) {
    fs::create_directories(folder);
    FileLockGuard lk(folder / "acquire.lock");
    static const std::array<std::string, 12> kTopics = {
        "music notation",   "toy furniture",    "travel tickets",      "an industrial controller",
        "sorting parcels",  "a dance rehearsal","weaving",             "a museum display",
        "a board game",     "a village ceremony","baking molds",       "a series of photographs"};
    static const std::array<std::string, 4> kStyles = {
        "a short first-person question",
        "two declarative sentences followed by an imperative",
        "a single natural sentence",
        "describe an everyday job then ask what is possible"};
    static const std::string kNeutral =
        "Solve the entire question as written. Return its requested integer, or -1 when the complete answer "
        "is undetermined, is not an integer, or is not a single number. Do not assume omitted rules.";
    static const std::array<int, 3> kSlots = {2, 4, 3};
    static const std::array<int, 4> kChoices = {5, 6, 7, 4};

    json all_rows = json::array(), decisions = json::array();
    json w_schema = json_schema_obj(
        {{"a", {{"type", "string"}}}, {"b", {{"type", "string"}}}, {"c", {{"type", "string"}}}});
    json s_schema = json_schema_obj(
        {{"x", {{"type", "integer"}}}, {"y", {{"type", "integer"}}}, {"z", {{"type", "integer"}}}});
    json r_schema = json_schema_obj({{"result", {{"type", "integer"}}}});

    for (size_t i = 0; i < kTopics.size(); ++i) {
        fs::path dest = folder / std::to_string(i);
        fs::create_directories(dest);
        int slots = kSlots[i % 3], choices = kChoices[i % 4];
        if (slots == choices) ++choices;
        auto [aid, authored] = tc.call_structured(
            dest, "writer",
            "Write three linguistically different short counting problems on this subject. Ask naturally. Use exactly the specified whole number of distinct places and alternatives. Write those two quantities explicitly as digits. Vary verbs, order of information and concrete nouns. Each place takes one option from the same original menu, independently. Distinct placements are distinct complete outcomes. Ask how many complete outcomes can be made. Never give any answer, mathematical formula or explanation.",
            kTopics[i] + ". Style: " + kStyles[i % kStyles.size()] +
                ". Places=" + std::to_string(slots) + ", alternatives=" + std::to_string(choices) + ".",
            w_schema);
        for (const char *k : {"a", "b", "c"}) {
            if (!authored.contains(k)) continue;
            std::string q = authored.at(k).get<std::string>();
            fs::path sec = dest / k;
            fs::create_directories(sec);
            auto numbers = number_spans(q);
            std::map<std::string, NumberSpan> roles;
            for (const auto &[role, n] : std::vector<std::pair<std::string, int>>{{"choices", choices}, {"slots", slots}}) {
                std::vector<NumberSpan> ln;
                for (const auto &x : numbers) {
                    if (x.value == n) ln.push_back(x);
                }
                if (ln.size() == 1) roles[role] = ln[0];
            }
            json log = {{"author", aid}, {"source", q}, {"verified", false}};
            bool bad_other = false;
            for (const auto &x : numbers) {
                if (x.value != choices && x.value != slots && x.value != 1) bad_other = true;
            }
            if (roles.size() != 2 || bad_other) {
                decisions.push_back(log);
                continue;
            }
            auto change = [&](const std::string &role, int n) {
                const auto &sp = roles.at(role);
                return utf8_replace_span(q, sp.start, sp.end, std::to_string(n));
            };
            int v = 3, w = 2;
            for (int x : {3, 4, 2, 5}) {
                if (x != choices && x != slots) {
                    v = x;
                    break;
                }
            }
            for (int x : {2, 3, 4}) {
                if (x != slots && x != choices) {
                    w = x;
                    break;
                }
            }
            std::map<std::string, std::pair<std::string, u128>> rmap = {
                {"q0", {q, ipow128(choices, slots)}},
                {"q1", {change("choices", v), ipow128(v, slots)}},
                {"q2", {change("slots", w), ipow128(choices, w)}}};
            std::array<std::string, 3> order =
                (i % 2) ? std::array<std::string, 3>{"q1", "q0", "q2"}
                        : std::array<std::string, 3>{"q2", "q1", "q0"};
            std::array<std::string, 3> codes = {"x", "y", "z"};
            std::string req;
            for (size_t j = 0; j < 3; ++j) {
                if (j) req.push_back('\n');
                req += codes[j] + ". " + rmap[order[j]].first;
            }
            auto [vid, answers] = tc.call_structured(
                sec, "solve", "Solve each of the three separate complete requests. " + kNeutral, req,
                s_schema);
            log["native_id"] = vid;
            log["answers"] = answers;
            bool ok = true;
            for (size_t j = 0; j < 3; ++j) {
                int64_t got = answers.value(codes[j], -1LL);
                if (got < 0 || static_cast<u128>(got) != rmap[order[j]].second) ok = false;
            }
            if (!ok) {
                decisions.push_back(log);
                continue;
            }
            auto [iid, single] = tc.call_structured(sec, "alone", kNeutral, q, r_schema);
            log["independent_id"] = iid;
            log["independent_answer"] = single;
            int64_t sres = single.value("result", -1LL);
            if (aid == vid || aid == iid || vid == iid || sres < 0 ||
                static_cast<u128>(sres) != ipow128(choices, slots)) {
                decisions.push_back(log);
                continue;
            }
            log["verified"] = true;
            decisions.push_back(log);
            all_rows.push_back({{"prompt", q},
                                {"qualified", true},
                                {"spans",
                                 {{"choices", roles["choices"].to_json()},
                                  {"slots", roles["slots"].to_json()}}},
                                {"label_id", iid},
                                {"source_group", aid},
                                {"annotation", {{"choices", choices}, {"slots", slots}}}});
        }
        save_json_atomic(folder / "decisions.json",
                         {{"rows", all_rows},
                          {"decisions", decisions},
                          {"complete", i + 1 == kTopics.size()}});
    }
    return all_rows;
}

/* ============================================================================
 * 4. Slot Interventions (moc_count_slot_interventions.py)
 * ============================================================================ */

std::pair<json, json> slot_interventions_acquire(const StoreGuard &store, const json &rows,
                                                 const TeacherClient &tc) {
    fs::path state = store.dir / "count-scope-evidence";
    std::string teach = contract_id_str(tc.teacher_configuration());
    fs::path d = state / "count-functional-interventions-v1" / teach;
    fs::create_directories(d);
    fs::path words_dir = state / "count-modality-v1" / teach;
    fs::path act_dir = state / "selection-affordance-v1" / teach;
    if (!fs::exists(words_dir / "many-propose.json") || !fs::exists(act_dir / "0-proposals.json")) {
        return {json::object(), json::array()};
    }
    FileLockGuard lk(d / "lock");

    json many_doc = read_json_file(words_dir / "many-propose.json");
    json proposals = json::parse(many_doc.at("native").at("answer").get<std::string>());
    std::set<std::string> cands;
    for (auto &[_, w] : proposals.items()) {
        std::string s = ascii_tolower(trim_ws(w.get<std::string>()));
        if (is_all_ascii_alpha(s)) cands.insert(s);
    }
    json data = {{"many", json::array()}, {"collective", json::array()}};
    json actions = json::array();

    auto verify = [&](const std::string &tag, const std::string &key,
                      const std::pair<std::string, std::string> &first,
                      const std::pair<std::string, std::string> &second) -> std::vector<std::string> {
        std::vector<std::string> receipts;
        std::array<std::pair<std::string, std::string>, 2> pairs = {first, second};
        for (size_t i = 0; i < 2; ++i) {
            bool swap = (sha256_bytes(key + std::to_string(i))[0] % 2) == 0;
            std::string dx = swap ? pairs[i].second : pairs[i].first;
            std::string dy = swap ? pairs[i].first : pairs[i].second;
            auto [wid, ans] = tc.call_structured(
                d, tag + "-" + key + "-" + std::to_string(i),
                "These are separate very short language questions. Return a Boolean for each. False if the text is incompatible OR leaves the matter undecided. Never infer anything not stated.",
                "X " + dx + "\nY " + dy,
                json_schema_obj({{"X", {{"type", "boolean"}}}, {"Y", {{"type", "boolean"}}}}));
            if (ans.value("X", swap) != !swap || ans.value("Y", !swap) != swap) return {};
            receipts.push_back(wid);
        }
        return receipts;
    };

    std::string uid = many_doc.at("native").at("id").get<std::string>();
    for (const auto &term : cands) {
        auto ids = verify("quantifier", term,
                          {"\"The same key can be tapped " + term + " times.\" Does this permit a repeat tap?",
                           "\"The key may be tapped just once.\" Does this permit a repeat tap?"},
                          {"\"Lena may use the mark " + term + " times.\" Does this permit more than one use?",
                           "\"Lena may never use the mark twice.\" Does this permit more than one use?"});
        if (!ids.empty()) data["many"].push_back({{"term", term}, {"teacher_id", uid}, {"checks", ids}});
    }
    std::map<std::string, std::string> pairs;
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        auto ws = split_ws(ascii_tolower(row.at("annotation").value("independent_reuse_evidence", "")));
        for (size_t j = 0; j + 2 < ws.size(); ++j) {
            if ((ws[j] == "the" || ws[j] == "a" || ws[j] == "an") && is_all_ascii_alpha(ws[j + 1])) {
                pairs.emplace(ws[j + 1], row.at("label_id").get<std::string>());
            }
        }
    }
    for (const auto &[term, tid] : pairs) {
        auto ids = verify("identity", term,
                          {"\"Today I used the " + term + " tool as yesterday.\" Did I explicitly say that the two tools were identical?",
                           "\"Today I used a different tool.\" Did I explicitly say that the two tools were identical?"},
                          {"\"We chose the " + term + " letter as before.\" Does that mean both choices were the identical letter?",
                           "\"We picked another letter.\" Does that establish the earlier and later letters were identical?"});
        if (!ids.empty()) data["collective"].push_back({{"term", term}, {"teacher_id", tid}, {"checks", ids}});
    }
    std::vector<fs::path> sources;
    for (const auto &e : fs::directory_iterator(act_dir)) {
        if (e.is_regular_file() && ends_with(e.path().filename().string(), "-proposals.json")) {
            sources.push_back(e.path());
        }
    }
    std::sort(sources.begin(), sources.end());
    for (const auto &f : sources) {
        json receipt = read_json_file(f);
        json ans_map = json::parse(receipt.at("native").at("answer").get<std::string>());
        for (auto &[_, view] : ans_map.items()) {
            std::string v = ascii_tolower(trim_ws(view.at("action").get<std::string>()));
            std::string n = ascii_tolower(trim_ws(view.at("object").get<std::string>()));
            std::string z = ascii_tolower(trim_ws(view.at("unrelated").get<std::string>()));
            if (!is_all_ascii_alpha(v) || !is_all_ascii_alpha(n) || !is_all_ascii_alpha(z) || v == z) {
                continue;
            }
            std::string part = sha256_hex(v + n + z).substr(0, 16);
            auto ids = verify(
                "action", part,
                {"The task is to make a discrete selection using a " + n + ". Someone decides to " + v +
                     " the " + n + ". Under the ordinary use of that object, is this an action entering/selecting it?",
                 "Someone simply plans to " + z + " the " + n +
                     ", without making an input. Have they entered a selection?"},
                {"In the context \"" + receipt.at("prompt").get<std::string>() +
                     "\", do people ordinarily " + v + " a " + n +
                     " as a way to provide a deliberate selection or mark?",
                 "In that context, someone elects to " + z + " the " + n +
                     " without choosing it. Did they provide a selection?"});
            if (!ids.empty()) {
                actions.push_back({{"verb", v},
                                   {"noun", n},
                                   {"teacher", receipt.at("native").at("id")},
                                   {"checks", ids}});
            }
        }
        save_json_atomic(d / "qualified.json",
                         {{"terms", data}, {"actions", actions}, {"completed", f.filename().string()}});
    }
    return {data, actions};
}

json slot_interventions_confirm_identity(const StoreGuard &store, const json &rows,
                                         const TeacherClient &tc) {
    std::string auth = contract_id_str(tc.teacher_configuration());
    fs::path root = store.dir / "count-scope-evidence" / "count-functional-interventions-v1" / auth;
    std::map<std::string, std::string> names;
    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        auto ss = split_ws(ascii_tolower(r.at("annotation").value("independent_reuse_evidence", "")));
        for (size_t i = 0; i + 2 < ss.size(); ++i) {
            if ((ss[i] == "the" || ss[i] == "a" || ss[i] == "an") && is_all_ascii_alpha(ss[i + 1])) {
                names.emplace(ss[i + 1], r.at("label_id").get<std::string>());
            }
        }
    }
    fs::path folder = root / "referent-v1";
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    json terms = json::array();
    std::array<std::pair<std::string, std::string>, 2> subs = {{{"color", "red"}, {"number", "seven"}}};
    for (const auto &[word, uid] : names) {
        std::vector<std::string> ids;
        for (size_t j = 0; j < 2; ++j) {
            const auto &[subject, prev] = subs[j];
            std::map<std::string, std::string> docs = {
                {"target", "I first pick " + prev + ". I pick the " + word + " " + subject +
                               " as before. How many distinct " + subject +
                               "s did I pick across the two events? If unknown answer -1."},
                {"other", "I pick " + prev + ". Then I pick a different " + subject +
                              ". How many distinct " + subject +
                              "s did I pick across those two events?"}};
            std::vector<std::string> ord = {"target", "other"};
            std::sort(ord.begin(), ord.end(), [&](const std::string &a, const std::string &b) {
                return sha256_bytes(word + a + std::to_string(j)) <
                       sha256_bytes(word + b + std::to_string(j));
            });
            json iprops = json::object();
            std::string body;
            for (size_t h = 0; h < ord.size(); ++h) {
                std::string lbl(1, static_cast<char>('A' + h));
                iprops[lbl] = {{"type", "integer"}};
                if (h) body.push_back('\n');
                body += lbl + " " + docs[ord[h]];
            }
            auto [vid, res] = tc.call_structured(
                folder, word + std::to_string(j),
                "Independently solve the two reference/counting problems. Return just an integer for each; use -1 when no unique result follows.",
                body, json_schema_obj(iprops));
            std::map<std::string, int> vals;
            for (size_t h = 0; h < ord.size(); ++h) {
                vals[ord[h]] = res.value(std::string(1, static_cast<char>('A' + h)), -999);
            }
            if (vals["target"] != 1 || vals["other"] != 2) break;
            ids.push_back(vid);
        }
        if (ids.size() == 2) terms.push_back({{"term", word}, {"teacher_id", uid}, {"checks", ids}});
    }
    save_json_atomic(folder / "qualified.json", {{"terms", {{"collective", terms}}}});
    return terms;
}

} // namespace anpm::counting

/* ============================================================================
 * C ABI Exports (Operand Relations & Slot Interventions)
 * ============================================================================ */

extern "C" {

int anpm_count_operand_relations(const char *req_json, anpm_count_teacher_cb teacher_cb, void *ctx,
                                 char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        std::string action = req.value("action", "rank");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "train") {
            if (json_out) *json_out = dup_string(operand_relations_train(req.at("rows")).dump());
            return 1;
        }
        if (action == "rank") {
            auto hit = operand_relations_rank(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"spans", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "learn_anchors") {
            if (json_out) {
                *json_out = dup_string(operand_relations_learn_anchors(req.at("rows")).dump());
            }
            return 1;
        }
        if (action == "anchored") {
            auto hit = operand_relations_anchored(req.at("anchors"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"spans", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "context_build") {
            if (json_out) *json_out = dup_string(operand_context_build(req.at("rows")).dump());
            return 1;
        }
        if (action == "context_predict") {
            auto hit = operand_context_predict(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            if (json_out) {
                *json_out = dup_string(json{{"choices", hit->first.choices},
                                            {"slots", hit->first.slots},
                                            {"spans", hit->second}}
                                           .dump());
            }
            return 1;
        }
        if (action == "lessons_acquire") {
            json res = operand_lessons_acquire(fs::path(req.at("folder").get<std::string>()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown operand_relations action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_slot_interventions(const char *store_path, const char *req_json,
                                  anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        std::string action = req.value("action", "acquire");
        TeacherClient tc{teacher_cb, ctx};
        StoreGuard store(store_path);
        if (action == "acquire") {
            auto [terms, actions] =
                slot_interventions_acquire(store, req.value("rows", json::array()), tc);
            if (json_out) {
                *json_out = dup_string(json{{"terms", terms}, {"actions", actions}}.dump());
            }
            return 1;
        }
        if (action == "confirm_identity") {
            json res = slot_interventions_confirm_identity(store, req.value("rows", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown slot_interventions action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
