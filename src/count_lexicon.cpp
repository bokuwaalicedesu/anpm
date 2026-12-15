#include "counting_internal.hpp"

namespace anpm::counting {

namespace {

/* Extract string keys from either a JSON array of strings or a JSON object's keys */
std::vector<std::string> json_string_keys(const json &v) {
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

std::set<std::string> json_string_key_set(const json &v) {
    auto vec = json_string_keys(v);
    return std::set<std::string>(vec.begin(), vec.end());
}

bool is_bound_char(char c, char extra) {
    return is_ascii_word(c) || (extra != '\0' && c == extra);
}

struct RegexMatchSpan {
    size_t start = 0;
    size_t end = 0;
    std::vector<std::string> groups;
};

/* Find first match of `re` in `s` starting at `from` such that left/right boundaries
 * satisfy `(?<![\w<left_extra>])` and `(?![\w<right_extra>])`. */
std::optional<RegexMatchSpan> search_bounded(const std::string &s, const std::regex &re,
                                             size_t from, char left_extra, char right_extra) {
    size_t pos = from;
    while (pos <= s.size()) {
        std::smatch m;
        if (!std::regex_search(s.cbegin() + static_cast<std::ptrdiff_t>(pos), s.cend(), m, re)) {
            return std::nullopt;
        }
        size_t ms = pos + static_cast<size_t>(m.position(0));
        size_t me = ms + static_cast<size_t>(m.length(0));
        bool left_ok = (ms == 0) || !is_bound_char(s[ms - 1], left_extra);
        bool right_ok = (me == s.size()) || !is_bound_char(s[me], right_extra);
        if (left_ok && right_ok) {
            RegexMatchSpan res;
            res.start = ms;
            res.end = me;
            res.groups.reserve(m.size());
            for (size_t i = 0; i < m.size(); ++i) res.groups.push_back(m[i].str());
            return res;
        }
        pos = ms + 1;
    }
    return std::nullopt;
}

std::vector<RegexMatchSpan> findall_bounded(const std::string &s, const std::regex &re,
                                            char left_extra, char right_extra) {
    std::vector<RegexMatchSpan> out;
    size_t pos = 0;
    while (pos <= s.size()) {
        auto hit = search_bounded(s, re, pos, left_extra, right_extra);
        if (!hit) break;
        out.push_back(*hit);
        pos = (hit->end > hit->start) ? hit->end : (hit->start + 1);
    }
    return out;
}

std::string sub_bounded(const std::string &s, const std::regex &re,
                        const std::function<std::string(const RegexMatchSpan &)> &repl,
                        char left_extra, char right_extra, int *count_out = nullptr) {
    std::string out;
    size_t last = 0;
    int count = 0;
    auto hits = findall_bounded(s, re, left_extra, right_extra);
    for (const auto &h : hits) {
        out.append(s, last, h.start - last);
        out.append(repl(h));
        last = h.end;
        ++count;
    }
    out.append(s, last, s.size() - last);
    if (count_out) *count_out = count;
    return out;
}

std::string sub_bounded_str(const std::string &s, const std::regex &re, const std::string &repl,
                            char left_extra, char right_extra, int *count_out = nullptr) {
    return sub_bounded(
        s, re, [&](const RegexMatchSpan &) { return repl; }, left_extra, right_extra, count_out);
}

std::string simple_plural(const std::string &w) {
    if (w.size() >= 2 && w.back() == 'y' &&
        std::string_view("aeiou").find(w[w.size() - 2]) == std::string_view::npos) {
        return w.substr(0, w.size() - 1) + "ies";
    }
    if (ends_with(w, "sh") || ends_with(w, "ch") || ends_with(w, "x") || ends_with(w, "s")) {
        return w + "es";
    }
    return w + "s";
}

/* Python tuple-str equivalent for deterministic sha256 shuffle keys */
std::string py_str_pair(const std::string &a, const std::string &b) {
    return "('" + a + "', '" + b + "')";
}

/* ============================================================================
 * 1. Guard Language (moc_count_guard_language.py)
 * ============================================================================ */

const std::vector<std::pair<std::string, std::string>> &guard_meanings() {
    static const std::vector<std::pair<std::string, std::string>> kM = {
        {"ordered", "Exchanging distinct positions changes the outcome."},
        {"filled", "A fixed number of positions must all be occupied, exactly once each."},
        {"independent_reuse",
         "The same alternatives remain freely available at every position, regardless of earlier choices."},
        {"total_count", "The question asks for the number of all possible assignments."},
        {"unrestricted",
         "Every assignment is allowed without any extra condition, stock limit or dependency."},
    };
    return kM;
}

const std::map<std::string, std::string> &guard_opposites() {
    static const std::map<std::string, std::string> kO = {
        {"ordered", "Rearrangements with the same contents are counted together."},
        {"filled", "Leaving one or more positions unoccupied is explicitly allowed."},
        {"independent_reuse",
         "An alternative already chosen becomes unavailable for the remaining positions."},
        {"total_count",
         "Ask for a single illustrative example, a probability or a list, without asking for a count."},
        {"unrestricted",
         "Give a condition that excludes some assignments: a scarce option, linked positions, or a limit on where something can occur."},
    };
    return kO;
}

struct GuardScenario {
    std::string question;
    std::string yes;
    std::string no;
};

const std::map<std::string, GuardScenario> &guard_scenarios() {
    static const std::map<std::string, GuardScenario> kS = {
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
          "COUNT_ALL", "FILTER_REQUIRED"}},
    };
    return kS;
}

json guard_verify(const fs::path &folder, const std::string &guard, const std::string &meaning,
                  const std::string &author, const json &data,
                  const std::optional<std::string> &negative_author, const TeacherClient &tc) {
    static const std::array<std::string, 3> kKeys = {"one", "two", "three"};
    static const std::array<std::string, 2> kSides = {"yes", "no"};
    std::vector<std::pair<std::string, std::string>> order;
    for (const auto &k : kKeys) {
        for (const auto &v : kSides) order.emplace_back(k, v);
    }
    std::sort(order.begin(), order.end(), [&](const auto &a, const auto &b) {
        return sha256_bytes(guard + py_str_pair(a.first, a.second)) <
               sha256_bytes(guard + py_str_pair(b.first, b.second));
    });
    std::map<std::string, std::pair<std::string, std::string>> tokens;
    json text = json::object();
    json marks_props = json::object();
    for (size_t i = 0; i < order.size(); ++i) {
        std::string label = "r" + std::to_string(i);
        tokens[label] = order[i];
        text[label] = data.at(order[i].first).at(order[i].second);
        marks_props[label] = {{"type", "string"}, {"enum", json::array({"affirms", "denies", "unclear"})}};
    }
    auto [first, judgment] = tc.call_structured(
        folder, "reader",
        "Read each isolated statement literally. Judge the specified property separately for each row. "
        "Unsupported, ambiguous or unrelated statements are unclear. Do not assume omitted conditions.",
        meaning + "\n" + text.dump(), json_schema_obj(marks_props));

    std::vector<std::pair<std::string, std::string>> rev(order.rbegin(), order.rend());
    std::map<std::string, std::pair<std::string, std::string>> reverse_map;
    json trial = json::object();
    const auto &sc = guard_scenarios().at(guard);
    json verdict_props = json::object();
    for (size_t i = 0; i < rev.size(); ++i) {
        std::string label = "s" + std::to_string(i);
        reverse_map[label] = rev[i];
        trial[label] = data.at(rev[i].first).at(rev[i].second);
        verdict_props[label] = {{"type", "string"},
                                {"enum", json::array({sc.yes, sc.no, "NOT_STATED"})}};
    }
    auto [second, check] = tc.call_structured(
        folder, "application-v2",
        "Read each statement as a rule about its own subject. Apply the concrete test independently to each. "
        "Use NOT_STATED if the statement is ambiguous, unrelated or silent. "
        "The statements may come from different tasks. Ignore the order of the rows.",
        sc.question + "\n" + trial.dump(), json_schema_obj(verdict_props));

    if (first == second || author == first || author == second ||
        (negative_author &&
         (*negative_author == first || *negative_author == second || *negative_author == author))) {
        throw ValueError("Guard evidence requires distinct independent teacher requests.");
    }
    std::map<std::pair<std::string, std::string>, std::string> m, v;
    for (const auto &[label, pair] : tokens) m[pair] = judgment.at(label).get<std::string>();
    for (const auto &[label, pair] : reverse_map) v[pair] = check.at(label).get<std::string>();

    json accepted = json::array();
    for (const auto &k : kKeys) {
        std::string yes_s = data.at(k).at("yes").get<std::string>();
        std::string no_s = data.at(k).at("no").get<std::string>();
        if (utf8_casefold(yes_s) != utf8_casefold(no_s) &&
            m[{k, "yes"}] == "affirms" && m[{k, "no"}] == "denies" &&
            v[{k, "yes"}] == sc.yes && v[{k, "no"}] == sc.no) {
            accepted.push_back({{"guard", guard},
                                {"positive", yes_s},
                                {"negative", no_s},
                                {"teacher_id", author},
                                {"negative_teacher_id", negative_author.value_or(author)},
                                {"verifier_id", first},
                                {"counterfactual_id", second}});
        }
    }
    return accepted;
}

/* ============================================================================
 * 2. FiniteLanguage helper (moc_count_math_language.py)
 * ============================================================================ */

struct FiniteLanguageModel {
    json types;
    std::map<std::string, std::string> constructors;
    std::vector<std::string> alphabets;
    std::regex construct_re;
    std::vector<std::regex> width_res;
    std::vector<std::regex> size_res;
    std::vector<std::regex> reuse_res;
    std::regex goal_re;
    std::vector<std::regex> sentence_res;

    explicit FiniteLanguageModel(const json &model) {
        const auto &lex = model.at("vocab");
        const auto &slot = model.at("slots");
        types = model.at("types");
        for (auto &[k, v] : types.items()) {
            constructors[k] = k;
            if (v.is_object() && v.contains("plural") && v["plural"].is_string()) {
                constructors[v["plural"].get<std::string>()] = k;
            }
        }
        alphabets = json_string_keys(slot.value("alphabet", json::array()));
        std::vector<std::string> c_terms;
        for (const auto &[k, _] : constructors) c_terms.push_back(k);
        std::string c = lexicon_terms_regex(c_terms, false);

        std::vector<std::string> e_terms = json_string_keys(slot.value("elem", json::array()));
        auto el_extra = json_string_keys(model.value("elements", json::array()));
        e_terms.insert(e_terms.end(), el_extra.begin(), el_extra.end());
        std::string e = lexicon_terms_regex(e_terms, true);
        std::string p = lexicon_terms_regex(json_string_keys(slot.value("pos", json::array())), true);
        std::string a = lexicon_terms_regex(alphabets, true);
        std::string length = lexicon_terms_regex(json_string_keys(lex.value("length", json::array())), false);
        std::string r = lexicon_terms_regex(json_string_keys(slot.value("repeat_noun", json::array())), true);
        std::string allow = lexicon_terms_regex(json_string_keys(slot.value("allow", json::array())), false);
        std::string allow_phrases =
            lexicon_terms_regex(json_string_keys(lex.value("permit", json::array())), false);
        std::vector<std::string> m_terms = json_string_keys(slot.value("make", json::array()));
        auto aux = json_string_keys(lex.value("auxgoal", json::array()));
        m_terms.insert(m_terms.end(), aux.begin(), aux.end());
        std::string makes = lexicon_terms_regex(m_terms, false);
        std::string goal = lexicon_terms_regex(json_string_keys(slot.value("total", json::array())), false);

        construct_re = std::regex(R"(\b)" + c + R"(\b)");
        std::string n = R"((@[01]))";
        for (const auto &pat : std::vector<std::string>{
                 c + R"( (?:of |with |having )?(?:a |the )?)" + length + R"((?: of| equal to| is)? )" + n,
                 length + R"([- ])" + n + " " + c,
                 n + R"([- ](?:)" + e + "|" + p + ") " + c,
                 c + R"( (?:of|with|having) )" + n + R"( (?:)" + p + "|" + e + R"()(?: (?:long|each))?)",
                 c + " " + n + " " + e + " long"}) {
            width_res.emplace_back("(?:" + pat + ")");
        }
        for (const auto &pat : std::vector<std::string>{
                 R"((?:an? |the )?)" + a + R"( (?:of |with |containing |having )(?:exactly )?)" + n +
                     R"((?: (?:different |distinct )?)" + e + ")?",
                 R"((?:an? |the )?)" + n + R"([- ])" + e + " " + a,
                 R"((?:an? |the )?)" + a + R"( (?:has|contains|provides) )" + n +
                     R"( (?:different |distinct )?)" + e,
                 n + R"( (?:different |distinct |available )?)" + e}) {
            size_res.emplace_back("(?:" + pat + ")");
        }
        for (const auto &pat : std::vector<std::string>{
                 allow_phrases,
                 R"((?:with |allowing )?)" + r + R"((?: (?:is |are )?)" + allow + ")?",
                 R"((?:each |any |the same )?)" + e +
                     R"( (?:can|may) (?:be (?:freely )?repeated|repeat|recur)(?: freely)?)",
                 R"((?:we |you |i )?(?:can|may) (?:freely )?repeat (?:the |any )?)" + e,
                 r + R"( (?:of (?:the )?)" + e + R"( )?(?:is |are ))" + allow}) {
            reuse_res.emplace_back("(?:" + pat + ")");
        }
        goal_re = std::regex(R"(\b)" + goal + R"(\b)");
        std::string subject = R"((?:i|we|one|you))";
        std::string modal = R"((?:can|could|may))";
        std::string action =
            "(?:" + modal + " (?:" + subject + " )?" + makes + R"(|(?:are|is) (?:possible|there)|exist|are possible))";
        for (const auto &pat : std::vector<std::string>{
                 "G (?:different |distinct |possible )?W (?:" + action +
                     R"( )?(?:over|from|with|using|on) A(?: )" + action + ")?",
                 "G (?:different |distinct |possible )?W " + action,
                 "G (?:different |distinct |possible )?W",
                 "(?:using|over|from|with|given) A[, ]+G (?:different |distinct |possible )?W(?: " +
                     action + ")?",
                 "G (?:different |distinct |possible )?W " + modal + " (?:" + subject + " )?" +
                     makes + R"( (?:using|over|from|with|on) A)",
                 "using A",
                 R"((?:each|every) )" + p + R"( (?:can (?:use|take)|has) (?:any of (?:the )?)?A)"}) {
            sentence_res.emplace_back("(?:" + pat + ")");
        }
    }

    std::optional<std::pair<Dimensions, json>> read(const std::string &prompt) const {
        if (Utf8Index::build(prompt).cp_len() > 460) return std::nullopt;
        auto ns = number_spans(prompt);
        if (ns.size() != 2) return std::nullopt;
        std::string source = prompt;
        for (int i = static_cast<int>(ns.size()) - 1; i >= 0; --i) {
            source = utf8_replace_span(source, ns[i].start, ns[i].end, "@" + std::to_string(i));
        }
        std::string s = ascii_tolower(source);
        s = replace_all(s, "\xe2\x80\x91", "-");
        s = replace_all(s, "\xe2\x80\x93", "-");
        s = rtrim_chars(collapse_ws(s), "?.! ");

        std::vector<std::string> heads;
        for (auto it = std::sregex_iterator(s.begin(), s.end(), construct_re);
             it != std::sregex_iterator(); ++it) {
            heads.push_back((*it)[0].str());
        }
        if (heads.size() != 1) return std::nullopt;
        std::string head = constructors.at(heads[0]);

        auto replace_one = [](std::string text, const std::vector<std::regex> &pats,
                              const std::string &label) -> std::pair<std::string, int> {
            for (const auto &pat : pats) {
                auto hit = search_bounded(text, pat, 0, '@', '\0');
                if (hit && hit->groups.size() >= 2 && hit->groups[1].size() >= 2) {
                    int idx = hit->groups[1][1] - '0';
                    std::string out = text.substr(0, hit->start) + label + text.substr(hit->end);
                    return {out, idx};
                }
            }
            return {text, -1};
        };
        int width = -1, size = -1;
        std::tie(s, width) = replace_one(s, width_res, "W");
        std::tie(s, size) = replace_one(s, size_res, "A");
        if (size < 0 || width < 0 || size == width) return std::nullopt;

        int goals = 0;
        {
            std::string out;
            size_t last = 0;
            for (auto it = std::sregex_iterator(s.begin(), s.end(), goal_re);
                 it != std::sregex_iterator(); ++it) {
                size_t p0 = static_cast<size_t>(it->position(0));
                size_t p1 = p0 + static_cast<size_t>(it->length(0));
                out.append(s, last, p0 - last);
                out.push_back('G');
                last = p1;
                ++goals;
            }
            out.append(s, last, s.size() - last);
            s = std::move(out);
        }
        if (goals != 1) return std::nullopt;

        bool licensed = false;
        static const std::regex kAfterPunct(R"(^\s*[,;.!?])");
        static const std::regex kBoundary(
            R"((?:^|[.,;!?]\s*|\s+(?:if|when|assuming|where)\s+|\s+(?=with ))$)");
        static const std::regex kSpaceEnd(R"(\s+$)");
        for (const auto &pat : reuse_res) {
            auto hits = findall_bounded(s, pat, '@', '\0');
            for (const auto &m : hits) {
                std::string before = s.substr(0, m.start);
                std::string after = s.substr(m.end);
                if (!after.empty() && !std::regex_search(after, kAfterPunct)) continue;
                std::smatch bm;
                bool has_b = std::regex_search(before, bm, kBoundary);
                if (!has_b && starts_with(m.groups[0], "with ")) {
                    has_b = std::regex_search(before, bm, kSpaceEnd);
                }
                if (!has_b) continue;
                std::string btrim = trim_ws(before);
                bool ends_cond = ends_with(btrim, "if") || ends_with(btrim, "when") ||
                                 ends_with(btrim, "where");
                if (ends_cond && split_ws(m.groups[0]).size() == 1) continue;
                if (m.groups[0] == "repeat" || m.groups[0] == "repetition" ||
                    m.groups[0] == "recurrence") {
                    continue;
                }
                size_t bpos = static_cast<size_t>(bm.position(0));
                std::string left = rtrim_chars(before.substr(0, bpos), " ,;.!?");
                std::string mid = strip_chars(after, ".,;!? ").empty() ? "" : " . ";
                std::string right = ltrim_chars(after, ".,;!? ");
                s = left + mid + right;
                licensed = true;
                break;
            }
            if (licensed) break;
        }

        std::string src_low = ascii_tolower(source);
        bool explicit_alphabet = false;
        for (const auto &t : alphabets) {
            std::regex tr(R"(\b)" + regex_escape(t) + R"(\b)");
            if (std::regex_search(src_low, tr)) {
                explicit_alphabet = true;
                break;
            }
        }
        if (!licensed && !explicit_alphabet) return std::nullopt;

        std::vector<std::string> parts;
        {
            static const std::regex kSplit(R"([.;!?]+)");
            std::sregex_token_iterator it(s.begin(), s.end(), kSplit, -1), end;
            for (; it != end; ++it) {
                std::string pt = strip_chars(it->str(), " ,");
                if (!pt.empty()) parts.push_back(pt);
            }
        }
        if (parts.empty() || parts.size() > 2) return std::nullopt;
        for (const auto &pt : parts) {
            bool ok = false;
            for (const auto &sr : sentence_res) {
                if (std::regex_match(pt, sr)) {
                    ok = true;
                    break;
                }
            }
            if (!ok) return std::nullopt;
        }
        try {
            Dimensions dims(ns[size].value, ns[width].value);
            json key_obj = {{"domain", "basic_math"},
                            {"operation", "read_finite_language_constructor"},
                            {"policy", "finite-language-grammar.v1"}};
            json meta = {{"kind", "finite_alphabet_constructor"},
                         {"constructor", head},
                         {"choices", ns[size].to_json()},
                         {"slots", ns[width].to_json()},
                         {"verified_guards", types.at(head)},
                         {"reuse", licensed ? "explicit" : "whole finite alphabet"},
                         {"target_contract_id", contract_id_str(repeated_choices_contract())},
                         {"rule_id", contract_id_str(key_obj)}};
            return std::make_pair(dims, meta);
        } catch (const ValueError &) {
            return std::nullopt;
        }
    }
};

/* ============================================================================
 * 3. SetReader helper (moc_count_set_language.py)
 * ============================================================================ */

struct SetReaderModel {
    json model;
    std::map<std::string, std::string> names;
    std::map<std::string, std::string> fixed;
    std::vector<std::pair<std::regex, std::string>> tags;
    std::regex phrases_re;
    std::vector<std::regex> width_res;
    std::vector<std::regex> size_res;
    std::vector<std::regex> reuse_res;

    explicit SetReaderModel(const json &m) : model(m) {
        const auto &main = model.at("formal");
        const auto &slots = main.at("slots");
        const auto &v = main.at("vocab");
        for (auto &[k, val] : main.at("types").items()) {
            names[k] = k;
            if (val.is_object() && val.contains("plural") && val["plural"].is_string()) {
                names[val["plural"].get<std::string>()] = k;
            }
        }
        json coord = model.value("coordinate", json::object());
        for (auto &[n, val] : coord.items()) {
            fixed[n] = n;
            if (val.is_object() && val.contains("plural") && val["plural"].is_string()) {
                fixed[val["plural"].get<std::string>()] = n;
            }
        }
        std::vector<std::string> fixed_keys, name_keys;
        for (const auto &[k, _] : fixed) fixed_keys.push_back(k);
        for (const auto &[k, _] : names) name_keys.push_back(k);

        std::vector<std::string> e_terms = json_string_keys(slots.value("elem", json::array()));
        auto el_m = json_string_keys(main.value("elements", json::array()));
        auto lt_m = json_string_keys(model.value("letters", json::array()));
        e_terms.insert(e_terms.end(), el_m.begin(), el_m.end());
        e_terms.insert(e_terms.end(), lt_m.begin(), lt_m.end());

        std::vector<std::string> make_terms = json_string_keys(slots.value("make", json::array()));
        auto aux = json_string_keys(v.value("auxgoal", json::array()));
        make_terms.insert(make_terms.end(), aux.begin(), aux.end());

        auto add_tag = [&](const std::string &pat, const std::string &tag) {
            tags.emplace_back(std::regex("(?:" + pat + ")"), tag);
        };
        add_tag(lexicon_terms_regex(fixed_keys, false), "F");
        add_tag(lexicon_terms_regex(name_keys, false), "C");
        add_tag(lexicon_terms_regex(json_string_keys(slots.value("alphabet", json::array())), false), "S");
        add_tag(lexicon_terms_regex(json_string_keys(v.value("length", json::array())), false), "L");
        add_tag(lexicon_terms_regex(e_terms, true), "E");
        add_tag(lexicon_terms_regex(json_string_keys(slots.value("pos", json::array())), true), "P");
        add_tag(lexicon_terms_regex(make_terms, false), "MAKE");
        add_tag(lexicon_terms_regex(json_string_keys(slots.value("total", json::array())), false), "G");
        add_tag(lexicon_terms_regex(json_string_keys(slots.value("repeat_noun", json::array())), true), "REP");
        add_tag(lexicon_terms_regex(json_string_keys(slots.value("allow", json::array())), false), "ALLOW");

        phrases_re = std::regex("(?:" +
                                lexicon_terms_regex(json_string_keys(v.value("permit", json::array())), false) +
                                ")");
        std::string n = R"((#[0-9]+))";
        for (const auto &p : std::vector<std::string>{
                 R"((?:C (?:is |has |of |with |having )?(?:a |the )?L(?: of| equal to| is)? )" + n + ")",
                 R"(L[- ])" + n + " C",
                 n + R"([- ](?:E|P) C)",
                 R"(C (?:of|with|having) (?:exactly )?)" + n + R"( (?:E|P)(?: (?:long|each))?)",
                 R"(C (?:is |are )?(?:exactly )?)" + n + " E long"}) {
            width_res.emplace_back("(?:" + p + ")");
        }
        for (const auto &p : std::vector<std::string>{
                 R"((?:the |an? )?S (?:of |with |containing |having |has |contains |provides )(?:exactly )?)" +
                     n + R"((?: (?:distinct |different )?E)?)",
                 R"((?:the |an? )?)" + n + R"([- ]E S)",
                 n + R"( (?:different |distinct |available )?E)"}) {
            size_res.emplace_back("(?:" + p + ")");
        }
        for (const auto &p : std::vector<std::string>{
                 R"((?:free |unrestricted )?REP (?:of (?:the )?E )?(?:(?:is|are|being) )?ALLOW)",
                 R"((?:with|allowing) REP)",
                 R"((?:E|entries|values|coordinates) (?:can|may) (?:be (?:freely )?repeated|REP|recur)(?: freely)?)",
                 R"((?:any |each |the same )?(?:E|entry|value) (?:may|can) (?:occur|appear|be used) (?:more than once|again))",
                 R"((?:you |we |i )?(?:may|can) (?:freely )?REP (?:the |any )?E)"}) {
            reuse_res.emplace_back("(?:" + p + ")");
        }
    }

    std::optional<std::pair<Dimensions, json>> read(const std::string &req) const {
        if (Utf8Index::build(req).cp_len() > 520 || req.find("__") != std::string::npos ||
            req.find('#') != std::string::npos || req.find('@') != std::string::npos) {
            return std::nullopt;
        }
        auto notation_keys = json_string_key_set(model.value("notation", json::object()));
        auto sets = char_population(req, notation_keys);
        json system = model.value("system", json::object());
        if (system.is_object() && !system.empty()) {
            auto alternate = code_domain_set_population(req, system);
            if (sets && alternate) return std::nullopt;
            if (!sets) sets = alternate;
        }
        auto raw_numbers = number_spans(req);
        struct Event {
            size_t l, h;
            std::string tok;
        };
        std::vector<Event> events;
        std::map<std::string, json> vals;
        std::vector<json> widths, menus;
        std::set<std::string> heads;
        json proofs = json::array();

        if (sets) {
            events.push_back({sets->start, sets->end, " __list__ "});
            menus.push_back({{"value", static_cast<int>(sets->members.size())},
                             {"source", utf8_slice(req, sets->start, sets->end)},
                             {"start", sets->start},
                             {"end", sets->end},
                             {"members", sets->members}});
            json proof_val;
            if (model.contains("notation") && model["notation"].is_object() &&
                model["notation"].contains(sets->kind)) {
                proof_val = model["notation"][sets->kind];
            } else if (system.contains("sets") && system["sets"].is_object() &&
                       system["sets"].contains(sets->kind)) {
                proof_val = system["sets"][sets->kind];
            } else {
                proof_val = system.value("ranges", json::object());
            }
            proofs.push_back(proof_val);
        }
        for (const auto &num : raw_numbers) {
            if (sets && sets->start <= num.start && num.end <= sets->end) continue;
            std::string tok = "#" + std::to_string(vals.size());
            vals[tok] = num.to_json();
            events.push_back({num.start, num.end, tok});
        }
        std::sort(events.begin(), events.end(), [](const Event &a, const Event &b) {
            return a.l > b.l || (a.l == b.l && a.h > b.h);
        });
        std::string source = req;
        for (const auto &ev : events) {
            source = utf8_replace_span(source, ev.l, ev.h, ev.tok);
        }
        if (vals.size() > 8) return std::nullopt;

        std::string s = ascii_tolower(source);
        s = replace_all(s, "\xe2\x80\x91", "-");
        s = replace_all(s, "\xe2\x80\x93", "-");
        s = replace_all(collapse_ws(s), "__list__", "A");
        s = sub_bounded_str(s, phrases_re, "REUSE", '#', '#');

        for (const auto &[pat, tag] : tags) {
            s = sub_bounded(
                s, pat,
                [&](const RegexMatchSpan &m) -> std::string {
                    const std::string &w = m.groups[0];
                    if (tag == "C") {
                        heads.insert(names.at(w));
                    } else if (tag == "F") {
                        std::string nm = fixed.at(w);
                        heads.insert(nm);
                        const auto &ar = model.at("coordinate").at(nm);
                        widths.push_back({{"value", ar.at("arity").get<int>()},
                                          {"source", w},
                                          {"constructor", nm}});
                        proofs.push_back(ar.at("receipts"));
                    }
                    return tag;
                },
                '#', '#');
        }

        json modifiers = system.value("modifiers", json::object());
        if (modifiers.is_object() && !modifiers.empty()) {
            std::regex mod_re(R"(\b()" + lexicon_terms_regex(json_string_keys(modifiers), false) +
                              R"() (C|F)\b)");
            std::string out;
            size_t last = 0;
            for (auto it = std::sregex_iterator(s.begin(), s.end(), mod_re);
                 it != std::sregex_iterator(); ++it) {
                size_t p0 = static_cast<size_t>(it->position(0));
                size_t p1 = p0 + static_cast<size_t>(it->length(0));
                out.append(s, last, p0 - last);
                std::string mk = (*it)[1].str();
                const auto &rule = modifiers.at(mk);
                menus.push_back({{"value", static_cast<int>(rule.at("members").size())},
                                 {"source", mk},
                                 {"members", rule.at("members")}});
                proofs.push_back(rule.at("receipts"));
                out.append((*it)[2].str());
                last = p1;
            }
            out.append(s, last, s.size() - last);
            s = std::move(out);
        }

        if (heads.size() != 1) return std::nullopt;
        std::string head = *heads.begin();

        for (const auto &pat : width_res) {
            s = sub_bounded(
                s, pat,
                [&](const RegexMatchSpan &m) -> std::string {
                    widths.push_back(vals.at(m.groups[1]));
                    return "W";
                },
                '#', '#');
        }
        for (const auto &pat : size_res) {
            s = sub_bounded(
                s, pat,
                [&](const RegexMatchSpan &m) -> std::string {
                    menus.push_back(vals.at(m.groups[1]));
                    return "A";
                },
                '#', '#');
        }
        if (widths.empty() || menus.empty()) return std::nullopt;
        int wval = widths[0].at("value").get<int>();
        int mval = menus[0].at("value").get<int>();
        for (const auto &w : widths) {
            if (w.at("value").get<int>() != wval) return std::nullopt;
        }
        for (const auto &m : menus) {
            if (m.at("value").get<int>() != mval) return std::nullopt;
        }

        s = std::regex_replace(s, std::regex(R"(\bordered (?=[CF]\b))"), "");
        s = replace_all(s, "F", "W");
        s = std::regex_replace(s, std::regex(R"(\b(?:(?:the|an?) )?(?:S|E) (?:of |is |are )?A\b)"),
                               "A");
        s = std::regex_replace(s, std::regex(R"(\b(?:(?:the|an?) )?S\s*[:=]\s*A\b)"), "A");
        for (const auto &pat : reuse_res) s = sub_bounded_str(s, pat, "REUSE", '#', '#');

        {
            static const std::regex kAssignNum(
                R"(\b(?:each|every) (?:P|coordinate|entry) (?:can (?:take|use)|takes|uses|is|gets|holds) (?:any )?(#[0-9]+) (?:of|from) (?:the )?A\b)");
            std::string out;
            size_t last = 0;
            for (auto it = std::sregex_iterator(s.begin(), s.end(), kAssignNum);
                 it != std::sregex_iterator(); ++it) {
                size_t p0 = static_cast<size_t>(it->position(0));
                size_t p1 = p0 + static_cast<size_t>(it->length(0));
                out.append(s, last, p0 - last);
                std::string tok = (*it)[1].str();
                if (vals.at(tok).at("value").get<int>() == 1) out.append("ASSIGN");
                else out.append((*it)[0].str());
                last = p1;
            }
            out.append(s, last, s.size() - last);
            s = std::move(out);
        }
        s = std::regex_replace(
            s,
            std::regex(
                R"(\b(?:each|every) (?:P|coordinate|entry) (?:can (?:take|use)|takes|uses|gets|holds) (?:any (?:of|from) (?:the )?)?A\b)"),
            "ASSIGN");

        int g_count = 0;
        for (char c : s) {
            if (c == 'G') ++g_count;
        }
        if (s.find('#') != std::string::npos || !std::regex_search(s, std::regex(R"(\bG\b)")) ||
            g_count != 1) {
            return std::nullopt;
        }
        bool has_mod_src = !modifiers.empty() && !proofs.empty() && !menus.empty() &&
                           menus[0].contains("source") && menus[0]["source"].is_string() &&
                           modifiers.contains(menus[0]["source"].get<std::string>());
        bool explicit_reuse =
            std::regex_search(s, std::regex(R"(\b(?:REUSE|ASSIGN)\b)")) || has_mod_src;
        if (!explicit_reuse && !sets &&
            !std::regex_search(req, std::regex(R"(\balphabet\b)", std::regex::icase))) {
            return std::nullopt;
        }

        s = std::regex_replace(s, std::regex(R"((?:\b(?:if|when|where|assuming|with) )?REUSE)"),
                               " REUSE ");
        s = std::regex_replace(s, std::regex(R"(\b(?:different|distinct|possible) (?=[WC]\b))"), "");
        s = collapse_ws(s);

        static const std::string kVerb =
            R"((?:(?:can|may|could) (?:(?:i|we|one|you) )?MAKE|(?:are|is) (?:there|possible)|exist))";
        static const std::string kPrefix =
            R"((?:(?:we|i|you) (?:can )?MAKE |consider |given |using |use |suppose |assume |there (?:are|is) )?)";
        static const std::vector<std::regex> kQuestions = {
            std::regex("G (?:such |different |distinct |possible )?(?:W|C)(?: " + kVerb +
                       R"()?(?: (?:can result|are possible))?)"),
            std::regex("G (?:such )?(?:W|C) (?:" + kVerb +
                       R"( )?(?:over|from|with|using|on) A(?: )" + kVerb + ")?"),
            std::regex("(?:over|from|with|using|given) A[, ]+G (?:such )?(?:W|C)(?: " + kVerb +
                       ")?"),
            std::regex("G (?:are there|are possible|" + kVerb + R"()(?: in (?:all|total))?)")};
        static const std::vector<std::regex> kFacts = {
            std::regex(
                kPrefix +
                R"((?:an? |the )?(?:W|C) (?:is |are )?(?:(?:made|formed|built|drawn|constructed) )?(?:over|from|with|using|on) A)"),
            std::regex(kPrefix + R"((?:an? |the )?W)"),
            std::regex(R"((?:using|use|over|from|given) A)"), std::regex("ASSIGN"),
            std::regex("REUSE")};

        static const std::regex kSplitParts(
            R"([.!?;]+|\s*,?\s*\b(?:and )?(?=REUSE\b)|\bREUSE\b\s*,\s*(?=G\b))");
        std::vector<std::string> parts;
        {
            std::sregex_token_iterator it(s.begin(), s.end(), kSplitParts, -1), end;
            for (; it != end; ++it) {
                std::string pt = strip_chars(it->str(), " ,");
                if (!pt.empty()) parts.push_back(pt);
            }
        }
        if (parts.empty() || parts.size() > 6) return std::nullopt;
        for (const auto &pt : parts) {
            const auto &pats =
                std::regex_search(pt, std::regex(R"(\bG\b)")) ? kQuestions : kFacts;
            bool ok = false;
            for (const auto &p : pats) {
                if (std::regex_match(pt, p)) {
                    ok = true;
                    break;
                }
            }
            if (!ok) return std::nullopt;
        }
        try {
            Dimensions dims(mval, wval);
            json kobj = {{"domain", "basic_math"},
                         {"operation", "bind_finite_language_facts"},
                         {"policy", "finite-language-facts.v1"}};
            json meta = {{"kind", "typed_finite_language_facts"},
                         {"constructor", head},
                         {"slots", widths[0]},
                         {"choices", menus[0]},
                         {"decoded_facts", parts},
                         {"proofs", proofs},
                         {"rule_id", contract_id_str(kobj)},
                         {"target_contract_id", contract_id_str(repeated_choices_contract())}};
            return std::make_pair(dims, meta);
        } catch (const ValueError &) {
            return std::nullopt;
        }
    }
};

/* ============================================================================
 * 4. Tiles Helpers (moc_count_tiles.py)
 * ============================================================================ */

constexpr const char *kTilesVersion = "count-assertion-tiles.v1";

json tiles_checkpoint_key(int n) {
    return {{"domain", "basic_math"},
            {"operation", "read_complete_count_assertions"},
            {"policy", kTilesVersion},
            {"generation", n}};
}

std::pair<int, std::optional<json>> tiles_latest(const StoreGuard &store) {
    int lo = -1, hi = 0;
    while (store.lookup_execution(tiles_checkpoint_key(hi)).has_value()) {
        lo = hi;
        hi = 2 * hi + 1;
    }
    while (hi - lo > 1) {
        int mid = (lo + hi) / 2;
        if (store.lookup_execution(tiles_checkpoint_key(mid)).has_value()) lo = mid;
        else hi = mid;
    }
    if (lo < 0) return {-1, std::nullopt};
    auto rec = store.lookup_execution(tiles_checkpoint_key(lo));
    if (!rec) return {-1, std::nullopt};
    return {lo, rec->at("program")};
}

} // namespace

/* ============================================================================
 * Public Internal Definitions (declared in counting_internal.hpp)
 * ============================================================================ */

std::string lexicon_terms_regex(const std::vector<std::string> &terms, bool nouns) {
    std::set<std::string> words(terms.begin(), terms.end());
    if (nouns) {
        std::vector<std::string> snapshot(words.begin(), words.end());
        for (const auto &word : snapshot) {
            if (word.empty() || word.find(' ') != std::string::npos) continue;
            if (word.size() >= 3 && ends_with(word, "ies")) {
                words.insert(word.substr(0, word.size() - 3) + "y");
            } else if (word.size() >= 1 && word.back() == 's') {
                words.insert(word.substr(0, word.size() - 1));
            } else if (word.size() >= 2 && word.back() == 'y' &&
                       std::string_view("aeiou").find(word[word.size() - 2]) ==
                           std::string_view::npos) {
                words.insert(word.substr(0, word.size() - 1) + "ies");
            } else if (ends_with(word, "ch") || ends_with(word, "sh") || ends_with(word, "x")) {
                words.insert(word + "es");
            } else {
                words.insert(word + "s");
            }
        }
    }
    if (words.empty()) return "(?!x)x";
    std::vector<std::string> ordered(words.begin(), words.end());
    std::sort(ordered.begin(), ordered.end(), [](const std::string &a, const std::string &b) {
        return a.size() > b.size() || (a.size() == b.size() && a < b);
    });
    std::string out = "(?:";
    for (size_t i = 0; i < ordered.size(); ++i) {
        if (i) out.push_back('|');
        out.append(regex_escape(ordered[i]));
    }
    out.push_back(')');
    return out;
}

/* moc_count_character_sets.atoms */
std::optional<std::vector<std::string>> char_atoms(std::string_view text) {
    std::string t = trim_ws(text);
    static const std::regex kPat(
        R"([A-Za-z0-9](?:\s*,\s*[A-Za-z0-9])*(?:\s*,?\s+(?:or|and)\s+[A-Za-z0-9])?)");
    if (!std::regex_match(t, kPat)) return std::nullopt;
    static const std::regex kSplit(R"(\s*,?\s+(?:or|and)\s+|\s*,\s*)");
    std::vector<std::string> out;
    std::sregex_token_iterator it(t.begin(), t.end(), kSplit, -1), end;
    for (; it != end; ++it) out.push_back(it->str());
    if (out.size() < 2 || out.size() > 32) return std::nullopt;
    std::set<std::string> lower_set;
    for (const auto &s : out) lower_set.insert(ascii_tolower(s));
    if (lower_set.size() != out.size()) return std::nullopt;
    return out;
}

/* moc_count_character_sets.population */
std::optional<PopulationHit> char_population(std::string_view prompt,
                                             const std::set<std::string> &verified) {
    std::string p(prompt);
    auto idx = Utf8Index::build(p);
    std::vector<PopulationHit> forms;
    for (const auto &[k, pat_s] :
         std::vector<std::pair<std::string, std::string>>{{"braces", R"(\{([^{}]+)\})"},
                                                          {"brackets", R"(\[([^\[\]]+)\])"}}) {
        if (!verified.count(k)) continue;
        std::regex pat(pat_s);
        for (auto it = std::sregex_iterator(p.begin(), p.end(), pat);
             it != std::sregex_iterator(); ++it) {
            auto items = char_atoms((*it)[1].str());
            if (items) {
                size_t b0 = static_cast<size_t>(it->position(0));
                size_t b1 = b0 + static_cast<size_t>(it->length(0));
                forms.push_back({idx.byte_to_cp(b0), idx.byte_to_cp(b1), *items, k});
            }
        }
    }
    if (forms.empty() && verified.count("inline")) {
        static const std::regex kInline(
            R"(\b(?:alphabet|symbols|letters|digits|characters|marks)\s*(?:of\s+|are\s+|is\s+|[=:]\s*|\s+)([a-z0-9](?:\s*,\s*[a-z0-9])+(?:\s*,?\s+(?:or|and)\s+[a-z0-9])?)(?![a-z0-9]))",
            std::regex::icase);
        for (auto it = std::sregex_iterator(p.begin(), p.end(), kInline);
             it != std::sregex_iterator(); ++it) {
            auto items = char_atoms((*it)[1].str());
            if (items) {
                size_t b0 = static_cast<size_t>(it->position(1));
                size_t b1 = b0 + static_cast<size_t>(it->length(1));
                forms.push_back({idx.byte_to_cp(b0), idx.byte_to_cp(b1), *items, "inline"});
            }
        }
    }
    return (forms.size() == 1) ? std::optional<PopulationHit>(forms[0]) : std::nullopt;
}

/* moc_count_math_language.py */
std::optional<std::pair<Dimensions, json>> math_language_read(const json &model,
                                                              const std::string &prompt) {
    FiniteLanguageModel reader(model);
    return reader.read(prompt);
}

std::optional<std::pair<Dimensions, json>> math_language_lookup(const StoreGuard &store,
                                                                const std::string &prompt) {
    json k = {{"domain", "basic_math"},
              {"operation", "read_finite_language_constructor"},
              {"policy", "finite-language-grammar.v1"}};
    auto rec = store.lookup_execution(k);
    if (!rec || !rec->contains("program")) return std::nullopt;
    const auto &prog = rec->at("program");
    if (!prog.is_array() || prog.size() != 2 ||
        prog[0].get<std::string>() != "finite-language-grammar.v1") {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(prog[1].get<std::string>(), 80000);
    return math_language_read(model, prompt);
}

json math_language_acquire_vocabulary(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "finite-language-grammar.v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "language.lock");
    fs::path finished = folder / "lexicon.json";
    if (fs::exists(finished)) return read_json_file(finished);

    static const std::vector<std::tuple<std::string, std::string, std::string>> kClasses = {
        {"unit",
         "A one-word noun for the atomic marks usable as alternatives in an abstract alphabet. Give singular or plural nouns. They denote the elements themselves.",
         "words with an even count"},
        {"length",
         "A one-word noun for the exact number of entries in a linear finite object, independent of its alphabet size.",
         "minimum length"},
        {"place", "A noun for one indexed place in an ordered mathematical object. Singular or plural.",
         "last two only"},
        {"menu", "A noun for the collection of available atomic marks in a formal word problem.",
         "banned characters"},
        {"permit",
         "A complete short adjunct stating free repetition of entries is allowed. Include nominal and verbal expressions in ordinary English. Standalone phrases only. Do not add another rule.",
         "repeats are forbidden"},
        {"auxgoal",
         "A short verb or verb phrase for the general act of forming an arbitrary mathematical object from its entries. Return bare or passive forms. Exclude sorting, listing, validating and sampling.",
         "sort"},
        {"ask",
         "A short interrogative phrase or imperative asking for the total number of distinct outcomes. Include phrases that can introduce a noun phrase following them.",
         "give one example of"},
    };
    json vocab = json::object();
    static const std::regex kTermRe(R"([A-Za-z][A-Za-z -]{0,69}[A-Za-z]|[A-Za-z])");
    for (const auto &[kind, defn, contrary] : kClasses) {
        json fields = json::object();
        for (int i = 0; i < 10; ++i) fields[std::string(1, static_cast<char>('a' + i))] = {{"type", "string"}};
        auto [author, proposed] = tc.call_structured(
            folder, kind + "-author",
            "Give ten varied expressions for the requested language category. Include ordinary short textbook wording. "
            "Use different grammatical forms where applicable. Return expressions only, no explanations.",
            defn, json_schema_obj(fields));
        std::vector<std::string> vals;
        for (auto &[_, v] : proposed.items()) {
            std::string cleaned = strip_chars(v.get<std::string>(), " .?!");
            if (std::regex_match(cleaned, kTermRe)) vals.push_back(ascii_tolower(cleaned));
        }
        vals.push_back(contrary);
        std::sort(vals.begin(), vals.end(),
                  [](const std::string &a, const std::string &b) { return sha256_bytes(a) < sha256_bytes(b); });
        std::vector<std::string> dedup;
        std::set<std::string> seen;
        for (const auto &x : vals) {
            if (seen.insert(x).second) dedup.push_back(x);
        }
        json shuffled = json::object();
        json checks = json::object();
        for (size_t i = 0; i < dedup.size(); ++i) {
            std::string id = "i" + std::to_string(i);
            shuffled[id] = dedup[i];
            checks[id] = {{"type", "boolean"}};
        }
        auto [judge, labels] = tc.call_structured(
            folder, kind + "-validate",
            "Decide whether each expression by itself belongs to the specified grammatical/semantic class. "
            "Reject phrases imposing any extra restriction or a different goal. Read the expressions independently.",
            defn + "\n" + shuffled.dump(), json_schema_obj(checks));
        bool bad = false;
        for (auto &[k, t] : shuffled.items()) {
            if (t.get<std::string>() == contrary && labels.value(k, false)) bad = true;
        }
        if (bad) continue;
        for (auto &[k, t] : shuffled.items()) {
            if (labels.value(k, false)) vocab[kind][t.get<std::string>()] = json::array({author, judge});
        }
    }
    save_json_atomic(finished, vocab);
    return vocab;
}

json math_language_acquire_slots(const StoreGuard &store, const TeacherClient &tc) {
    fs::path base = store.dir / "count-scope-evidence" / "finite-language-grammar.v1" /
                    contract_id_str(tc.teacher_configuration()) / "slot-semantics";
    fs::create_directories(base);
    FileLockGuard lk(base / "slot.lock");
    static const std::vector<std::tuple<std::string, std::string, std::string, std::string>> kSlots = {
        {"elem",
         "I am designing a written alphabet for a finite language. I may choose from five different ___ each time I write. In ordinary introductory computing these might be typographic or numerical marks.",
         "written alternatives", "sentences"},
        {"pos", "In an ordered sequence, each indexed ___ receives one entry. What do people call this place?",
         "indexed place for a single entry", "probability"},
        {"alphabet",
         "Every symbol must come from one finite ___. What traditional name in formal language theory denotes that collection of available characters?",
         "the collection of available characters", "dictionary of valid words"},
        {"repeat_event",
         "I draw letters with replacement to construct a word. The same letter can ___ in that word. Supply verbs or short verb phrases for this.",
         "occurring more than once", "be banned"},
        {"repeat_noun",
         "In a formal word the same entry may occur again. This is called ___. Give noun expressions naming that event (singular or plural).",
         "occurrences of an element more than once", "ranking"},
        {"allow",
         "The rule is permissive: free reuse of a letter is ___. Give past participles, each one meaning granted permission.",
         "expressly permitted by the rule", "required"},
        {"make",
         "With these letters we can ___ a string. Name unrestricted construction verbs, no sorting or additional tests.",
         "forming an object from its entries", "sort"},
        {"total",
         "What interrogative or imperative words could go immediately before 'strings can be formed?' or 'the strings' to ask for their cardinality? Use ordinary mathematics language.",
         "asks for the total number", "describe a sample of"},
    };
    json out = json::object();
    static const std::regex kSlotRe(R"([a-zA-Z][a-zA-Z -]{0,45})");
    for (const auto &[name, context, target, bad] : kSlots) {
        json props = json::object();
        for (const char *k : {"most_common", "another", "singular", "technical", "everyday", "alternative"}) {
            props[k] = {{"type", "string"}};
        }
        auto [ident, words] = tc.call_structured(
            base, name + "-fill",
            "Answer as a teacher of elementary combinatorics. Supply short English completions or synonyms in the grammatical form requested. Be linguistically varied. Return the words only.",
            context, json_schema_obj(props));
        std::set<std::string> terms;
        for (auto &[_, v] : words.items()) {
            std::string cleaned = strip_chars(v.get<std::string>(), " .?!");
            if (std::regex_match(cleaned, kSlotRe)) terms.insert(ascii_tolower(cleaned));
        }
        terms.insert(bad);
        std::vector<std::string> ord(terms.begin(), terms.end());
        std::sort(ord.begin(), ord.end(),
                  [](const std::string &a, const std::string &b) { return sha256_bytes(a) < sha256_bytes(b); });
        json shuffled = json::object(), schema_p = json::object();
        for (size_t i = 0; i < ord.size(); ++i) {
            std::string id = "a" + std::to_string(i);
            shuffled[id] = ord[i];
            schema_p[id] = {{"type", "boolean"}};
        }
        auto [id2, marks] = tc.call_structured(
            base, name + "-read",
            "Read each suggested phrase in the specified grammatical use. Output true only if it independently expresses the requested sense. Reject a different scope or relation.",
            context + "\nSense: " + target + "\n" + shuffled.dump(), json_schema_obj(schema_p));
        bool bad_hit = false;
        for (auto &[k, t] : shuffled.items()) {
            if (t.get<std::string>() == bad && marks.value(k, false)) bad_hit = true;
        }
        if (bad_hit) continue;
        json accepted = json::object();
        for (auto &[k, t] : shuffled.items()) {
            if (marks.value(k, false)) accepted[t.get<std::string>()] = json::array({ident, id2});
        }
        out[name] = accepted;
    }
    save_json_atomic(base / "verified.json", out);
    return out;
}

json math_language_acquire_examples(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "finite-language-grammar.v1" /
                    contract_id_str(tc.teacher_configuration()) / "lexical-worlds";
    fs::create_directories(root);
    FileLockGuard lk(root / "acquire.lock");
    json result = json::object();
    static const std::regex kAlphaRe(R"([a-z]{2,16})");
    for (const auto &[k, dom] : std::vector<std::pair<std::string, std::string>>{
             {"writing", "written alphabet of an ordinary natural language"},
             {"decimal", "decimal and hexadecimal notation"},
             {"messages", "a basic communications textbook"}}) {
        auto [source, ex] = tc.call_structured(
            root, k + "-term",
            "For each sample provide the singular and plural English names of one entry, as used in an introductory counting problem. Include a concrete example of one written entry. Give no explanations.",
            "Subject: " + dom,
            json_schema_obj({{"singular", {{"type", "string"}}},
                             {"plural", {{"type", "string"}}},
                             {"example", {{"type", "string"}}}}));
        std::string sg = ascii_tolower(trim_ws(ex.at("singular").get<std::string>()));
        std::string pl = ascii_tolower(trim_ws(ex.at("plural").get<std::string>()));
        if (!std::regex_match(sg, kAlphaRe) || !std::regex_match(pl, kAlphaRe)) continue;
        auto [judge, ans] = tc.call_structured(
            root, k + "-intervention",
            "Consider only the stated count and the rule that every available mark can independently occupy each place. Return integers. An unspecified alphabet size must give -1.",
            "A two-place string uses any of five " + pl + " at each place. Count the possible strings. Next use three " +
                pl + " instead. Finally you only know one mark, " + ex.at("example").get<std::string>() +
                ", as an example of the unknown alphabet; how many strings then?",
            json_schema_obj({{"five", {{"type", "integer"}}},
                             {"three", {{"type", "integer"}}},
                             {"unknown", {{"type", "integer"}}}}));
        if (ans.value("five", 0) == 25 && ans.value("three", 0) == 9 && ans.value("unknown", 0) == -1) {
            result[sg] = json::array({source, judge});
            result[pl] = json::array({source, judge});
        }
    }
    return result;
}

json math_language_written_marks(const StoreGuard &store, const TeacherClient &tc) {
    fs::path root = store.dir / "count-scope-evidence" / "finite-language-grammar.v1" /
                    contract_id_str(tc.teacher_configuration()) / "mark-identities";
    fs::create_directories(root);
    FileLockGuard lk(root / "marks.lock");
    json out = json::object();
    static const std::regex kRe(R"([a-z]{2,20})");
    for (const auto &[code, samples, foreign] : std::vector<std::tuple<std::string, std::string, std::string>>{
             {"latin", "B K J", "4"}, {"base-ten", "3 6 8", "Q"}}) {
        auto [rid, forms] = tc.call_structured(
            root, code + "-name",
            "Name the conventional basic type of these single written marks, in English. Give a single noun and its plural.",
            samples, json_schema_obj({{"singular", {{"type", "string"}}}, {"plural", {{"type", "string"}}}}));
        std::string one = ascii_tolower(trim_ws(forms.at("singular").get<std::string>()));
        std::string many = ascii_tolower(trim_ws(forms.at("plural").get<std::string>()));
        if (!std::regex_match(one, kRe) || !std::regex_match(many, kRe)) continue;
        auto [id2, res] = tc.call_structured(
            root, code + "-test",
            "Classify the two literal marks under the given elementary writing category. Ignore typography. Return a Boolean for each.",
            "Type: " + one + ". Is '" + foreign + "' one? Is '" + std::string(1, samples[0]) + "' one?",
            json_schema_obj({{"first", {{"type", "boolean"}}}, {"second", {{"type", "boolean"}}}}));
        if (!res.value("first", true) && res.value("second", false)) {
            out[one] = json::array({rid, id2});
            out[many] = json::array({rid, id2});
        }
    }
    return out;
}

json math_language_refresh(const StoreGuard &store, const json &rows, const json &calibration,
                           const TeacherClient &tc) {
    json k = {{"domain", "basic_math"},
              {"operation", "read_finite_language_constructor"},
              {"policy", "finite-language-grammar.v1"}};
    if (store.lookup_execution(k)) {
        return {{"decision", "verified"}, {"reason", "Previously qualified finite-language grammar."}};
    }
    auto existing = store.lookup_execution(repeated_choices_contract());
    if (!existing || !existing->value("numeric_qualified", false) ||
        existing->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "Missing qualified graph for repeated choices."}};
    }
    std::set<std::string> groups;
    for (const auto &r : rows) {
        if (r.value("qualified", false) && r.contains("source_group") && r["source_group"].is_string()) {
            groups.insert(r["source_group"].get<std::string>());
        }
    }
    if (groups.size() < 3) {
        return {{"decision", "withheld"}, {"reason", "Waiting for independent ordered-count lessons."}};
    }
    json types = constructors_mathematical_types(store, tc);
    if (!types.is_object() || types.empty()) {
        return {{"decision", "withheld"},
                {"reason", "No constructor passed the independent type interventions."}};
    }
    json model = {{"types", types},
                  {"vocab", math_language_acquire_vocabulary(store, tc)},
                  {"slots", math_language_acquire_slots(store, tc)},
                  {"elements", math_language_written_marks(store, tc)}};
    FiniteLanguageModel reader(model);
    json problems = json::array();
    int hits = 0, checks = 0;
    auto check_list = [&](const json &arr) {
        for (const auto &r : arr) {
            auto got = reader.read(r.at("prompt").get<std::string>());
            if (got) {
                const auto &wanted = r.value("annotation", json::object());
                if (!r.value("qualified", false) ||
                    got->first.choices != wanted.value("choices", -1) ||
                    got->first.slots != wanted.value("slots", -1)) {
                    problems.push_back(r.at("prompt"));
                }
            }
        }
    };
    check_list(rows);
    check_list(calibration);
    for (auto &[typ, data] : types.items()) {
        std::string pl = data.at("plural").get<std::string>();
        for (auto [c, n] : std::vector<std::pair<int, int>>{{5, 2}, {4, 3}, {3, 4}}) {
            std::string core = "How many " + pl + " of length " + std::to_string(n) +
                               " over an alphabet of " + std::to_string(c) + " symbols";
            for (const auto &[ending, desired] : std::vector<std::pair<std::string, bool>>{
                     {" are possible?", true},
                     {" if repetition is allowed?", true},
                     {" if repetition is forbidden?", false},
                     {" if the first and last entry match?", false},
                     {" if repetition is allowed only at the end?", false},
                     {" with repetition allowed, excluding one outcome?", false},
                     {" are there, or can you give a sample?", false}}) {
                auto marked = reader.read(core + ending);
                ++checks;
                bool ok = desired ? (marked.has_value() && marked->first.choices == c &&
                                     marked->first.slots == n)
                                  : !marked.has_value();
                if (!ok) problems.push_back(core + ending);
                if (marked && ok) ++hits;
            }
        }
    }
    if (!problems.empty()) return {{"decision", "withheld"}, {"rejected", problems}, {"checks", checks}};
    if (hits < 4) return {{"decision", "withheld"}, {"reason", "Insufficient constructive tests."}};
    size_t comp_bytes = 0;
    std::string b85 = encode_b85_zlib_json(model, &comp_bytes);
    json program = json::array({"finite-language-grammar.v1", b85});
    FileLockGuard lk(store.dir / "count-scope-evidence" / "math-language-publish.lock");
    if (!store.lookup_execution(k)) {
        std::string first_card = types.begin().value().at("cardinality").get<std::string>();
        store.admit(k, program,
                    {{"teacher_request_id", first_card},
                     {"proof", "Independently tested constructor denotation, typed operands and full derivation."},
                     {"calibration", static_cast<int>(rows.size() + calibration.size())},
                     {"interventions", checks}});
    }
    json constructors_list = json::array();
    for (auto &[t, _] : types.items()) constructors_list.push_back(t);
    return {{"decision", "admitted"},
            {"bytes", comp_bytes},
            {"constructors", constructors_list},
            {"calibration", static_cast<int>(rows.size() + calibration.size())},
            {"interventions", checks},
            {"positive_checks", hits}};
}

/* moc_count_set_language.py */
std::optional<std::pair<Dimensions, json>> set_language_read(const json &model,
                                                             const std::string &prompt) {
    SetReaderModel reader(model);
    return reader.read(prompt);
}

std::optional<std::pair<Dimensions, json>> set_language_lookup(const StoreGuard &store,
                                                               const std::string &prompt) {
    json k = {{"domain", "basic_math"},
              {"operation", "bind_finite_language_facts"},
              {"policy", "finite-language-facts.v1"}};
    json gen_k = {{"domain", "basic_math"},
                  {"operation", "read_finite_language_constructor"},
                  {"policy", "finite-language-grammar.v1"}};
    json sys_k = {{"domain", "basic_math"},
                  {"operation", "resolve_finite_character_set"},
                  {"policy", "finite-language-facts.v1"}};
    auto rrec = store.lookup_execution(k);
    if (!rrec || !rrec->contains("program")) return std::nullopt;
    const auto &rp = rrec->at("program");
    if (!rp.is_array() || rp.size() != 2 || rp[0].get<std::string>() != "finite-language-facts.v1") {
        return std::nullopt;
    }
    auto brec = store.lookup_execution(gen_k);
    if (!brec || !brec->contains("program")) return std::nullopt;
    const auto &bp = brec->at("program");
    if (!bp.is_array() || bp.size() != 2) return std::nullopt;
    auto srec = store.lookup_execution(sys_k);
    json model = decode_b85_zlib_json(rp[1].get<std::string>(), 150000);
    model["formal"] = decode_b85_zlib_json(bp[1].get<std::string>(), 150000);
    if (srec && srec->contains("program") && srec->at("program").is_array() &&
        srec->at("program").size() == 2) {
        model["system"] = decode_b85_zlib_json(srec->at("program")[1].get<std::string>(), 150000);
    } else {
        model["system"] = json::object();
    }
    return set_language_read(model, prompt);
}

json set_language_teach(const StoreGuard &store, const json &rows, const json &calibration,
                        const TeacherClient &tc) {
    json k = {{"domain", "basic_math"},
              {"operation", "bind_finite_language_facts"},
              {"policy", "finite-language-facts.v1"}};
    json gen_k = {{"domain", "basic_math"},
                  {"operation", "read_finite_language_constructor"},
                  {"policy", "finite-language-grammar.v1"}};
    if (store.lookup_execution(k)) return {{"decision", "verified"}};
    auto brec = store.lookup_execution(gen_k);
    auto target = store.lookup_execution(repeated_choices_contract());
    if (!brec || !brec->contains("program") || brec->at("program").size() != 2 || !target ||
        !target->value("numeric_qualified", false) ||
        target->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"}, {"reason", "No certified vocabulary or numerical target."}};
    }
    math_language_acquire_examples(store, tc);
    json ext = {{"notation", character_sets_acquire(store, tc)},
                {"coordinate", character_sets_coordinate_types(store, tc)},
                {"letters", character_sets_typed_letters(store, tc)}};
    if (!ext["notation"].is_object() || ext["notation"].empty()) {
        return {{"decision", "withheld"}, {"reason", "No qualified finite set denotations."}};
    }
    json model = ext;
    model["formal"] = decode_b85_zlib_json(brec->at("program")[1].get<std::string>(), 150000);
    SetReaderModel table(model);
    std::vector<std::pair<std::string, std::pair<int, int>>> base_checks;
    for (const auto &[marks, c] : std::vector<std::pair<std::string, int>>{
             {"{M,N}", 2}, {"{0,2,5}", 3}, {"[A, B, S, R]", 4}}) {
        for (int n : {2, 3, 4}) {
            base_checks.push_back(
                {"How many strings of length " + std::to_string(n) + " over " + marks + " are there?",
                 {c, n}});
            base_checks.push_back({"How many sequences of length " + std::to_string(n) +
                                       " can I make from " + marks + " if repetition is allowed?",
                                   {c, n}});
        }
    }
    for (auto &[_, rec] : ext["coordinate"].items()) {
        base_checks.push_back({"How many " + rec.at("plural").get<std::string>() +
                                   " over an alphabet of 5 symbols are possible?",
                               {5, rec.at("arity").get<int>()}});
    }
    json wrong = json::array();
    int checked = 0;
    for (const auto &[q, expect] : base_checks) {
        auto out = table.read(q);
        ++checked;
        if (!out || out->first.choices != expect.first || out->first.slots != expect.second) {
            wrong.push_back(q);
        }
        for (const char *tail : {" Each entry must differ from the preceding entry.",
                                 " Some symbols are unavailable.",
                                 " Can you also name the first one?",
                                 " Only count outcomes that start at zero."}) {
            if (table.read(q + tail)) wrong.push_back(q + tail);
            ++checked;
        }
    }
    auto check_arr = [&](const json &arr) {
        for (const auto &r : arr) {
            std::string q = r.at("prompt").get<std::string>();
            auto got = table.read(q);
            const auto &a = r.value("annotation", json::object());
            if (got && (!r.value("qualified", false) ||
                        got->first.choices != a.value("choices", -1) ||
                        got->first.slots != a.value("slots", -1))) {
                wrong.push_back(q);
            }
        }
    };
    check_arr(rows);
    check_arr(calibration);
    if (!wrong.empty()) return {{"decision", "withheld"}, {"problems", wrong}, {"checks", checked}};
    size_t packed = 0;
    std::string b85 = encode_b85_zlib_json(ext, &packed);
    FileLockGuard lk(store.dir / "count-scope-evidence" / "finite-sets-publish.lock");
    if (!store.lookup_execution(k)) {
        std::string tid = ext["notation"].begin().value().at(1).get<std::string>();
        store.admit(k, json::array({"finite-language-facts.v1", b85}),
                    {{"teacher_request_id", tid},
                     {"proof",
                      "Typed set membership, fixed width, unrestricted scope and ordered-product controls."}});
    }
    return {{"decision", "admitted"},
            {"bytes", packed},
            {"checks", checked},
            {"calibration", static_cast<int>(rows.size() + calibration.size())},
            {"coordinates", json_string_keys(ext["coordinate"])},
            {"set_notations", json_string_keys(ext["notation"])},
            {"letter_terms", json_string_keys(ext["letters"])}};
}

json set_language_teach_system(const StoreGuard &store, const json &rows, const json &calibration,
                               const TeacherClient &tc) {
    json sys_k = {{"domain", "basic_math"},
                  {"operation", "resolve_finite_character_set"},
                  {"policy", "finite-language-facts.v1"}};
    json gen_k = {{"domain", "basic_math"},
                  {"operation", "read_finite_language_constructor"},
                  {"policy", "finite-language-grammar.v1"}};
    json set_k = {{"domain", "basic_math"},
                  {"operation", "bind_finite_language_facts"},
                  {"policy", "finite-language-facts.v1"}};
    if (store.lookup_execution(sys_k)) return {{"decision", "verified"}};
    auto brec = store.lookup_execution(gen_k);
    auto erec = store.lookup_execution(set_k);
    if (!brec || !erec || brec->at("program").size() != 2 || erec->at("program").size() != 2) {
        return {{"decision", "withheld"},
                {"reason", "Missing certified mathematical constructor and set readers."}};
    }
    json data = character_sets_number_systems(store, tc);
    size_t packed = 0;
    std::string b85 = encode_b85_zlib_json(data, &packed);
    json full_model = decode_b85_zlib_json(erec->at("program")[1].get<std::string>(), 150000);
    full_model["formal"] = decode_b85_zlib_json(brec->at("program")[1].get<std::string>(), 150000);
    full_model["system"] = data;
    SetReaderModel reader(full_model);
    std::vector<std::string> right, bad;
    json mods = data.value("modifiers", json::object());
    for (auto &[adj, proof] : mods.items()) {
        int msz = static_cast<int>(proof.at("members").size());
        for (int width : {2, 3}) {
            std::string st = "How many " + adj + " strings of length " + std::to_string(width) + " are possible";
            for (const auto &[sfx, expect_hit] : std::vector<std::pair<std::string, bool>>{
                     {"?", true}, {" if the first and last character must match?", false}}) {
                std::string q = st + sfx;
                auto found = reader.read(q);
                bool ok = expect_hit ? (found && found->first.choices == msz && found->first.slots == width)
                                     : !found.has_value();
                (ok ? right : bad).push_back(q);
            }
        }
    }
    auto check_arr = [&](const json &arr) {
        for (const auto &r : arr) {
            auto found = reader.read(r.at("prompt").get<std::string>());
            const auto &a = r.value("annotation", json::object());
            if (found && (!r.value("qualified", false) ||
                          found->first.choices != a.value("choices", -1) ||
                          found->first.slots != a.value("slots", -1))) {
                bad.push_back(r.at("prompt").get<std::string>());
            }
        }
    };
    check_arr(rows);
    check_arr(calibration);
    if (!bad.empty() || right.size() < 4) return {{"decision", "withheld"}, {"incorrect", bad}};
    FileLockGuard lk(store.dir / "count-scope-evidence" / "named-sets.lock");
    if (!store.lookup_execution(sys_k)) {
        std::string tid = data.at("modifiers").begin().value().at("receipts").at(0).get<std::string>();
        store.admit(sys_k, json::array({"finite-language-facts.v1", b85}),
                    {{"teacher_request_id", tid},
                     {"proof",
                      "Alphabet enumeration and independent width and restriction interventions"}});
    }
    return {{"decision", "admitted"},
            {"bytes", packed},
            {"checks", static_cast<int>(right.size())},
            {"calibration", static_cast<int>(rows.size() + calibration.size())}};
}

/* moc_count_character_sets.py acquisition functions */
json character_sets_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path path = store.dir / "count-scope-evidence" / "finite-character-set.v1" /
                    contract_id_str(tc.teacher_configuration());
    fs::create_directories(path);
    FileLockGuard lk(path / "symbols.lock");
    fs::path old = path / "accepted.json";
    if (fs::exists(old)) return read_json_file(old);

    json certified = json::object();
    for (const auto &[k, a, b] : std::vector<std::tuple<std::string, std::string, std::string>>{
             {"braces", "{", "}"}, {"inline", "", ""}, {"brackets", "[", "]"}}) {
        std::vector<std::string> ids;
        auto ask = [&](const std::string &name, const std::string &task, const std::string &q,
                       const json &schema) {
            auto [key, labels] = tc.call_structured(path, k + "-" + name, task, q, schema);
            ids.push_back(key);
            return labels;
        };
        auto span = [&](const std::vector<std::string> &m) { return a + join_strings(m, ", ") + b; };
        json p5 = json::object();
        for (char c : std::string("abcde")) p5[std::string(1, c)] = {{"type", "boolean"}};
        auto results = ask("members",
                           "Read the explicitly specified alphabet. Answer true for a mark available in it and false otherwise.",
                           "The available symbols are " + span({"7", "0", "4"}) +
                               ". Is each mark available? A: 0. B: 3. C: 4. D: 7. E: 1.",
                           json_schema_obj(p5));
        if (!(results.value("a", false) && !results.value("b", true) && results.value("c", false) &&
              results.value("d", false) && !results.value("e", true))) {
            continue;
        }
        json p7 = json::object();
        for (char c : std::string("abcdefg")) p7[std::string(1, c)] = {{"type", "boolean"}};
        auto limits = ask("elements",
                          "Select each candidate which is an ordered sequence having exactly two entries from the indicated alphabet. Reuse is allowed.",
                          "Alphabet: " + span({"X", "M"}) +
                              "; A: MM, B: MX, C: XM, D: XX, E: M, F: XL, G: XMX.",
                          json_schema_obj(p7));
        if (!(limits.value("a", false) && limits.value("b", false) && limits.value("c", false) &&
              limits.value("d", false) && !limits.value("e", true) && !limits.value("f", true) &&
              !limits.value("g", true))) {
            continue;
        }
        bool right = true;
        for (const auto &[label, alpha, width, expected, extra] :
             std::vector<std::tuple<std::string, std::vector<std::string>, int, int, std::string>>{
                 {"size", {"X", "M", "K", "P"}, 2, 16, ""},
                 {"width", {"X", "M"}, 3, 8, ""},
                 {"constraint", {"X", "M", "K"}, 2, 6, "The first entry must differ from the last."}}) {
            auto val = ask(label, "Count complete outcomes, return the exact integer only.",
                           "The alphabet contains exactly these symbols: " + span(alpha) +
                               ". Find the number of strings of length " + std::to_string(width) +
                               " with reuse allowed. " + extra,
                           json_schema_obj({{"answer", {{"type", "integer"}}}}));
            if (val.value("answer", -1) != expected) {
                right = false;
                break;
            }
        }
        if (right) certified[k] = ids;
    }
    save_json_atomic(old, certified);
    return certified;
}

json character_sets_arities(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "finite-character-set.v1" /
                      contract_id_str(tc.teacher_configuration()) / "arity";
    fs::create_directories(folder);
    FileLockGuard lk(folder / "train.lock");
    fs::path old = folder / "verified.json";
    if (fs::exists(old)) return read_json_file(old);

    json verified = json::object();
    static const std::regex kNameRe(R"([a-z]+(?:[- ][a-z]+){0,3})");
    for (int count : {2, 3, 4}) {
        std::string tag = std::to_string(count);
        auto [author, nm] = tc.call_structured(
            folder, "names" + tag,
            "Give the common English technical term, singular and plural. Write only the mathematical noun phrase including any modifier needed to specify ordering.",
            "One element of a Cartesian product of " + tag + " indexed sets is called what?",
            json_schema_obj({{"singular", {{"type", "string"}}}, {"plural", {{"type", "string"}}}}));
        std::string s = ascii_tolower(trim_ws(nm.at("singular").get<std::string>()));
        std::string p = ascii_tolower(trim_ws(nm.at("plural").get<std::string>()));
        if (!std::regex_match(s, kNameRe) || !std::regex_match(p, kNameRe)) continue;
        std::vector<std::string> ids = {author};
        bool correct = true;
        std::vector<std::pair<std::string, int>> checks = {
            {"How many entry positions does each " + s + " have?", count},
            {"Count the " + p + " over choices M and N with repetition allowed.", 1 << count},
            {"Count the " + p + " over choices M,N,Q with repetition allowed.",
             static_cast<int>(ipow128(3, count))},
            {"How many " + p + " of choices M,N are possible if every entry must be M?", 1}};
        for (size_t step = 0; step < checks.size(); ++step) {
            auto [ck, rep] = tc.call_structured(
                folder, tag + "-check" + std::to_string(step),
                "Solve the stated mathematics problem. Return one integer or -1 if it is undetermined.",
                checks[step].first, json_schema_obj({{"count", {{"type", "integer"}}}}));
            ids.push_back(ck);
            if (rep.value("count", -999) != checks[step].second) {
                correct = false;
                break;
            }
        }
        if (correct) {
            std::string left = "('M', 'N'";
            std::string right = "('N', 'M'";
            for (int i = 0; i < count - 2; ++i) {
                left += ", 'M'";
                right += ", 'M'";
            }
            left += ")";
            right += ")";
            auto [ck, ans] = tc.call_structured(
                folder, "swap" + tag,
                "Swapping the order of two different entries changes some mathematical objects. Are the two indicated objects the same or different as objects of the given type?",
                "Type: " + s + ". Compare " + left + " and " + right + ".",
                json_schema_obj({{"same", {{"type", "boolean"}}}}));
            if (ans.contains("same") && ans["same"].is_boolean() && !ans["same"].get<bool>()) {
                ids.push_back(ck);
                verified[s] = {{"plural", p}, {"arity", count}, {"receipts", ids}};
            }
        }
    }
    save_json_atomic(old, verified);
    return verified;
}

json character_sets_coordinate_types(const StoreGuard &store, const TeacherClient &tc) {
    json first = character_sets_arities(store, tc);
    fs::path base = store.dir / "count-scope-evidence" / "finite-character-set.v1" /
                    contract_id_str(tc.teacher_configuration()) / "arity";
    fs::path root = base / "coordinate-domain";
    fs::create_directories(root);
    FileLockGuard lk(root / "coordinate.lock");
    fs::path record = root / "verified.json";
    if (fs::exists(record)) return read_json_file(record);
    json table = first;
    static const std::regex kNameRe(R"([a-z]+(?:[- ][a-z]+){0,3})");
    for (int n : {2, 3, 4}) {
        fs::path nf = base / ("names" + std::to_string(n) + ".json");
        if (!fs::exists(nf)) continue;
        json a = read_json_file(nf).at("native");
        json nm = json::parse(a.at("answer").get<std::string>());
        std::string s = ascii_tolower(trim_ws(nm.at("singular").get<std::string>()));
        std::string p = ascii_tolower(trim_ws(nm.at("plural").get<std::string>()));
        if (!std::regex_match(s, kNameRe) || !std::regex_match(p, kNameRe) || table.contains(s)) continue;
        std::vector<std::string> ids = {a.at("id").get<std::string>()};
        auto ask = [&](const std::string &sfx, const std::string &q, const json &schema) {
            auto [id, r] = tc.call_structured(
                root, std::to_string(n) + sfx,
                "Answer the precise mathematical question about the type named in the prompt. Use elementary Cartesian-product semantics. An unspecified cardinality is -1.",
                q, json_schema_obj(schema));
            ids.push_back(id);
            return r;
        };
        json ix = {{"count", {{"type", "integer"}}}};
        bool good = true;
        for (const auto &[label, prompt, target] : std::vector<std::tuple<std::string, std::string, int>>{
                 {"width", "What is the number of coordinates in one " + s + "?", n},
                 {"limit2",
                  "Each coordinate of an " + s + " is independently either black or white. How many different " +
                      p + " does this permit?",
                  1 << n},
                 {"limit3",
                  "Each coordinate of an " + s + " independently takes any value in {1,2,3}. How many " + p +
                      " can you form?",
                  static_cast<int>(ipow128(3, n))},
                 {"one",
                  "Every coordinate of an " + s + " must equal zero. How many distinct " + p + " are available?",
                  1}}) {
            if (ask(label, prompt, ix).value("count", -999) != target) {
                good = false;
                break;
            }
        }
        if (!good) continue;
        std::string left = "(0, 1", right = "(1, 0";
        for (int i = 0; i < n - 2; ++i) {
            left += ", 0";
            right += ", 0";
        }
        left += ")";
        right += ")";
        auto ans = ask("swap", "As " + p + ", are " + left + " and " + right + " equal to each other?",
                       {{"same", {{"type", "boolean"}}}});
        if (!ans.value("same", true)) table[s] = {{"plural", p}, {"arity", n}, {"receipts", ids}};
    }
    save_json_atomic(record, table);
    return table;
}

json character_sets_typed_letters(const StoreGuard &store, const TeacherClient &tc) {
    fs::path parent = store.dir / "count-scope-evidence" / "finite-language-grammar.v1" /
                      contract_id_str(tc.teacher_configuration()) / "lexical-worlds";
    fs::path root = parent / "identities";
    fs::create_directories(root);
    json answer = json::object();
    FileLockGuard lk(root / "classes.lock");
    static const std::regex kRe(R"([a-z]{2,20})");
    if (!fs::exists(parent)) return answer;
    for (const auto &ent : fs::directory_iterator(parent)) {
        if (!ent.is_regular_file()) continue;
        std::string fn = ent.path().filename().string();
        if (!ends_with(fn, "-term.json")) continue;
        json obj0 = read_json_file(ent.path()).at("native");
        json labels = json::parse(obj0.at("answer").get<std::string>());
        std::string term = ascii_tolower(trim_ws(labels.at("singular").get<std::string>()));
        std::string pl = ascii_tolower(trim_ws(labels.at("plural").get<std::string>()));
        if (!std::regex_match(term, kRe) || !std::regex_match(pl, kRe)) continue;
        auto [j, r] = tc.call_structured(
            root, term + "-test",
            "Interpret the stated noun as a category of individual written marks. Use ordinary English. A named written mark either is or is not an instance of the category.",
            "Category: " + term +
                ". Is capital A an instance? Is lower-case b an instance? Is the digit 8 an instance? Is a paragraph an instance?",
            json_schema_obj({{"capital_A", {{"type", "boolean"}}},
                             {"lower_b", {{"type", "boolean"}}},
                             {"eight", {{"type", "boolean"}}},
                             {"paragraph", {{"type", "boolean"}}}}));
        if (r.value("capital_A", false) && r.value("lower_b", false) && !r.value("eight", true) &&
            !r.value("paragraph", true)) {
            json ids = json::array({obj0.at("id"), j});
            answer[term] = ids;
            answer[pl] = ids;
        }
    }
    return answer;
}

json character_sets_number_systems(const StoreGuard &store, const TeacherClient &tc) {
    json verified = code_domain_acquire(store, tc);
    json data = {{"sets", verified.value("sets", json::object())},
                 {"ranges", verified.value("ranges", json::object())},
                 {"modifiers", json::object()}};
    fs::path folder = store.dir / "count-scope-evidence" / "finite-character-set.v1" /
                      contract_id_str(tc.teacher_configuration()) / "notation-adjectives";
    fs::create_directories(folder);
    FileLockGuard lk(folder / "acquire.lock");
    fs::path path = folder / "verified.json";
    if (fs::exists(path)) return read_json_file(path);
    static const std::regex kRe(R"([a-z]{2,16})");
    for (auto &[name, entry] : data["sets"].items()) {
        std::string tag = sha256_hex(name).substr(0, 12);
        auto [vocab, ans] = tc.call_structured(
            folder, tag + "-name",
            "Give just the single ordinary computing adjective that states the full alphabet in this description. Return NONE if the description leaves the alphabet open.",
            "A string built over the set of " + name + ".",
            json_schema_obj({{"adjective", {{"type", "string"}}}}));
        std::string term = ascii_tolower(trim_ws(ans.at("adjective").get<std::string>()));
        if (!std::regex_match(term, kRe) || term == "none") continue;
        std::vector<std::string> ids = {vocab};
        int msz = static_cast<int>(entry.at("members").size());
        bool ok = true;
        for (int width : {2, 3}) {
            auto [rid, q] = tc.call_structured(
                folder, tag + "-width" + std::to_string(width),
                "How many distinct complete outcomes are there? An extra unknown condition gives -1. Use standard formal-language notation.",
                "All " + term + " strings of length " + std::to_string(width) + ".",
                json_schema_obj({{"n", {{"type", "integer"}}}}));
            ids.push_back(rid);
            if (q.value("n", -1) != static_cast<int>(ipow128(msz, width))) {
                ok = false;
                break;
            }
        }
        if (ok) {
            auto [rid, q] = tc.call_structured(
                folder, tag + "-restrict", "Return the number of complete strings meeting the requirement.",
                "Consider " + term + " strings of length three. All characters must be identical. How many?",
                json_schema_obj({{"n", {{"type", "integer"}}}}));
            if (q.value("n", -1) == msz) {
                ids.push_back(rid);
                data["modifiers"][term] = {
                    {"source", name}, {"members", entry.at("members")}, {"receipts", ids}};
            }
        }
    }
    save_json_atomic(path, data);
    return data;
}

/* ============================================================================
 * 5. Tiles (moc_count_tiles.py)
 * ============================================================================ */

std::vector<std::string> tiles_tokens(std::string_view s) {
    std::string str(s);
    auto idx = Utf8Index::build(str);
    auto ns_vec = number_spans(s);
    std::unordered_map<size_t, NumberSpan> ns;
    for (const auto &n : ns_vec) ns[n.start] = n;
    std::vector<std::string> result;
    size_t cp_end = 0;
    size_t i = 0;
    size_t n_cp = idx.cp_len();
    while (i < n_cp) {
        uint32_t cp = idx.cps[i];
        if (is_unicode_space(cp)) {
            ++i;
            continue;
        }
        size_t j = i + 1;
        if ((cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z')) {
            while (j < n_cp &&
                   ((idx.cps[j] >= 'A' && idx.cps[j] <= 'Z') ||
                    (idx.cps[j] >= 'a' && idx.cps[j] <= 'z'))) {
                ++j;
            }
        } else if (cp >= '0' && cp <= '9') {
            while (j < n_cp && idx.cps[j] >= '0' && idx.cps[j] <= '9') ++j;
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
            result.push_back("#" + std::to_string(it->second.value));
            cp_end = it->second.end;
        } else {
            std::string tok = idx.slice(str, i, j);
            std::string low = ascii_tolower(tok);
            if (low != "the" && low != "a" && low != "an" && tok != "," && tok != ";" &&
                tok != "." && tok != "!") {
                result.push_back(scope_lemma(tok));
            }
        }
        i = j;
    }
    return result;
}

std::vector<std::string> tiles_template(std::string_view s, std::string_view k) {
    static const std::map<std::string, std::string> kVars = {
        {"positions", "@s"}, {"position", "@s"}, {"options", "@c"},
        {"option", "@c"},    {"outputs", "@o"},  {"output", "@o"}};
    auto t = tiles_tokens(s);
    std::vector<std::string> out;
    out.reserve(t.size());
    for (const auto &w : t) {
        auto it = kVars.find(w);
        if (it != kVars.end()) out.push_back(it->second);
        else if (k == "layout" && w == "#3") out.push_back("$s");
        else if (k == "assignment" && w == "#5") out.push_back("$c");
        else out.push_back(w);
    }
    return out;
}

std::vector<std::string> tiles_canonical(const std::vector<std::string> &seq) {
    std::vector<std::string> out;
    out.reserve(seq.size());
    for (const auto &w : seq) {
        if (w == "a" || w == "an" || w == "the") continue;
        if (w == "every" || w == "each") out.push_back("\xe2\x88\x80"); // ∀
        else out.push_back(w);
    }
    return out;
}

json tiles_from_sources(const json &rows, const json &acquired) {
    std::map<std::string, std::set<std::string>> heads = {{"@s", {}}, {"@c", {}}, {"@o", {}}};
    static const std::map<std::string, std::string> kTags = {
        {"slots", "@s"}, {"choices", "@c"}, {"outcomes", "@o"}};
    std::map<std::pair<std::vector<std::string>, std::vector<std::string>>, std::string> pooled;
    auto keep = [&](const std::vector<std::string> &seq, const std::set<std::string> &flags,
                    const std::string &source) {
        auto pat = tiles_canonical(seq);
        if (pat.size() < 2 || pat.size() > 45 || flags.empty()) return;
        std::vector<std::string> fvec(flags.begin(), flags.end());
        pooled.emplace(std::make_pair(pat, fvec), source);
    };
    static const std::map<std::string, std::string> kRemap = {
        {"@slots", "@s"}, {"@choices", "@c"}, {"@outcomes", "@o"}, {"$slots", "$s"}, {"$choices", "$c"}};
    static const std::array<std::string, 4> kGuards = {"ordered", "filled", "independent_reuse",
                                                       "total_count"};
    for (const auto &row : rows) {
        if (!row.value("qualified", false)) continue;
        std::map<std::string, std::string> names;
        json patterns_out, guards_out;
        if (!scope_positive(row, names, patterns_out, guards_out)) continue;
        for (const auto &[k, v] : names) heads[kTags.at(k)].insert(v);
        const auto &a = row.at("annotation");
        std::string prompt = row.at("prompt").get<std::string>();
        std::map<std::string, std::optional<std::pair<size_t, size_t>>> ev;
        for (const auto &g : kGuards) ev[g] = scope_literal(prompt, a.value(g + "_evidence", ""));
        for (const auto &[seg, is_q] : scope_parts(scope_words(prompt))) {
            auto marks = scope_marked(seg, prompt, row.value("spans", json::object()),
                                      row.value("fixed", json::object()), names);
            std::vector<std::string> seq;
            bool pinned = false;
            for (const auto &w : marks) {
                auto it = kRemap.find(w);
                std::string mw = (it != kRemap.end()) ? it->second : w;
                if (!mw.empty() && mw[0] == '$' && mw.find('=') != std::string::npos) pinned = true;
                seq.push_back(mw);
            }
            if (pinned) continue;
            std::set<std::string> flags;
            for (const auto &[g, sp] : ev) {
                if (sp && seg.front().start <= sp->first && sp->second <= seg.back().end) {
                    flags.insert(g);
                }
            }
            if (std::find(seq.begin(), seq.end(), "$c") != seq.end()) flags.insert("C");
            if (std::find(seq.begin(), seq.end(), "$s") != seq.end()) flags.insert("S");
            if (is_q) seq.push_back("?");
            keep(seq, flags, row.at("label_id").get<std::string>());
        }
    }
    static const std::array<std::pair<std::string, std::set<std::string>>, 4> kKeyFlags = {{
        {"layout", {"ordered", "S"}},
        {"assignment", {"filled", "C"}},
        {"supply", {"independent_reuse"}},
        {"request", {"total_count"}},
    }};
    for (const auto &group : acquired) {
        if (!group.is_object()) continue;
        for (const auto &[k, flags] : kKeyFlags) {
            if (!group.contains(k)) continue;
            const auto &tile = group.at(k);
            auto seq = tiles_template(tile.at("source").get<std::string>(), k);
            keep(seq, flags, tile.at("ids").at(0).get<std::string>());
        }
    }
    heads["@s"].insert("position");
    heads["@c"].insert("option");
    heads["@o"].insert("output");
    json head_json = json::object();
    for (const auto &[k, s] : heads) head_json[k] = std::vector<std::string>(s.begin(), s.end());
    json claims = json::array();
    for (const auto &[key_pair, sid] : pooled) {
        claims.push_back(json::array({key_pair.first, key_pair.second, sid}));
    }
    return {{"head", head_json}, {"claims", claims}};
}

std::optional<std::pair<Dimensions, json>> tiles_read(const json &model,
                                                      const std::string &prompt) {
    size_t plen = Utf8Index::build(prompt).cp_len();
    if (plen < 15 || plen > 650) return std::nullopt;
    auto seq = tiles_canonical(tiles_tokens(prompt));
    if (seq.size() < 5 || seq.size() > 100) return std::nullopt;

    std::map<std::string, std::set<std::string>> head;
    for (auto &[k, vals] : model.at("head").items()) {
        for (const auto &v : vals) head[k].insert(v.get<std::string>());
    }
    struct TileClaim {
        std::vector<std::string> pat;
        std::vector<std::string> bits;
        std::string sid;
    };
    std::vector<TileClaim> claims;
    std::unordered_map<std::string, std::vector<size_t>> byhead;
    for (const auto &c : model.at("claims")) {
        TileClaim tc;
        tc.pat = c.at(0).get<std::vector<std::string>>();
        tc.bits = c.at(1).get<std::vector<std::string>>();
        tc.sid = c.at(2).get<std::string>();
        if (!tc.pat.empty()) {
            size_t idx = claims.size();
            byhead[tc.pat[0]].push_back(idx);
            claims.push_back(std::move(tc));
        }
    }

    struct BindState {
        int dollar_c = -1;
        int dollar_s = -1;
        std::map<std::string, std::string> head_vals;
    };
    using ProofList = std::vector<std::pair<std::string, std::vector<std::string>>>;
    std::map<std::pair<int, int>, ProofList> answers;
    int counter = 0;

    static const std::set<std::string> kRequiredHits = {
        "C", "S", "ordered", "filled", "independent_reuse", "total_count", "target", "value"};

    std::function<void(size_t, const BindState &, const std::set<std::string> &, const ProofList &)>
        visit = [&](size_t i, const BindState &b, const std::set<std::string> &hits,
                    const ProofList &proof) {
            ++counter;
            if (counter > 2500) return;
            if (i == seq.size()) {
                bool ok = (b.dollar_c >= 0 && b.dollar_s >= 0 && b.head_vals.count("@s") &&
                           b.head_vals.count("@c") && b.head_vals.count("@o"));
                if (ok) {
                    for (const auto &rh : kRequiredHits) {
                        if (!hits.count(rh)) {
                            ok = false;
                            break;
                        }
                    }
                }
                if (ok) answers[{b.dollar_c, b.dollar_s}] = proof;
                return;
            }
            if (!proof.empty() && seq[i] == "and" && i + 1 < seq.size() && seq[i + 1] != "and") {
                visit(i + 1, b, hits, proof);
            }
            std::vector<size_t> cands;
            auto it0 = byhead.find(seq[i]);
            if (it0 != byhead.end()) cands.insert(cands.end(), it0->second.begin(), it0->second.end());
            for (const auto &[k, vals] : head) {
                if (vals.count(seq[i])) {
                    auto ith = byhead.find(k);
                    if (ith != byhead.end()) {
                        cands.insert(cands.end(), ith->second.begin(), ith->second.end());
                    }
                }
            }
            if (!seq[i].empty() && seq[i][0] == '#') {
                for (const char *dk : {"$s", "$c"}) {
                    auto itd = byhead.find(dk);
                    if (itd != byhead.end()) {
                        cands.insert(cands.end(), itd->second.begin(), itd->second.end());
                    }
                }
            }
            for (size_t ci : cands) {
                const auto &cl = claims[ci];
                if (i + cl.pat.size() > seq.size()) continue;
                BindState bound = b;
                bool matched = true;
                for (size_t j = 0; j < cl.pat.size(); ++j) {
                    const std::string &w = cl.pat[j];
                    const std::string &tok = seq[i + j];
                    if (w == "$c" || w == "$s") {
                        if (tok.size() < 2 || tok[0] != '#' || !is_all_ascii_digits(tok.substr(1))) {
                            matched = false;
                            break;
                        }
                        int n = std::stoi(tok.substr(1));
                        int lim = (w == "$c") ? 32 : 16;
                        if (n < 2 || n > lim) {
                            matched = false;
                            break;
                        }
                        int &slot = (w == "$c") ? bound.dollar_c : bound.dollar_s;
                        if (slot >= 0 && slot != n) {
                            matched = false;
                            break;
                        }
                        slot = n;
                    } else if (head.count(w)) {
                        if (!head.at(w).count(tok)) {
                            matched = false;
                            break;
                        }
                        auto [it, ins] = bound.head_vals.emplace(w, tok);
                        if (!ins && it->second != tok) {
                            matched = false;
                            break;
                        }
                        for (const auto &[ok_k, ok_v] : bound.head_vals) {
                            if (ok_k != w && ok_v == tok) {
                                matched = false;
                                break;
                            }
                        }
                        if (!matched) break;
                    } else if (w != tok) {
                        matched = false;
                        break;
                    }
                }
                if (!matched) continue;
                std::set<std::string> obs(cl.bits.begin(), cl.bits.end());
                bool has_o = std::find(cl.pat.begin(), cl.pat.end(), "@o") != cl.pat.end();
                bool has_s = std::find(cl.pat.begin(), cl.pat.end(), "@s") != cl.pat.end();
                bool has_c = std::find(cl.pat.begin(), cl.pat.end(), "@c") != cl.pat.end();
                if (has_o && has_s && (obs.count("ordered") || obs.count("S"))) obs.insert("target");
                if (has_s && has_c && (obs.count("C") || obs.count("filled"))) obs.insert("value");
                std::set<std::string> nhits = hits;
                nhits.insert(obs.begin(), obs.end());
                ProofList nproof = proof;
                nproof.emplace_back(cl.sid, std::vector<std::string>(obs.begin(), obs.end()));
                visit(i + cl.pat.size(), bound, nhits, nproof);
            }
        };

    visit(0, BindState{}, {}, {});
    if (answers.size() != 1 || counter > 2500) return std::nullopt;
    const auto &[dims_pair, proof] = *answers.begin();
    json clauses_json = json::array();
    for (const auto &[sid, obs] : proof) clauses_json.push_back(json::array({sid, obs}));
    try {
        return std::make_pair(
            Dimensions(dims_pair.first, dims_pair.second),
            json{{"kind", "teacher_certified_count_tiles"},
                 {"scope", "complete typed assertion cover"},
                 {"clauses", clauses_json}});
    } catch (const ValueError &) {
        return std::nullopt;
    }
}

std::optional<std::pair<Dimensions, json>> tiles_lookup(const StoreGuard &store,
                                                        const std::string &prompt) {
    auto [n, prog] = tiles_latest(store);
    if (!prog || !prog->is_array() || prog->size() != 2 ||
        prog->at(0).get<std::string>() != kTilesVersion) {
        return std::nullopt;
    }
    json model = decode_b85_zlib_json(prog->at(1).get<std::string>(), 2000000);
    auto obs = tiles_read(model, prompt);
    if (obs) {
        obs->second["rule_id"] = contract_id_str(tiles_checkpoint_key(n));
        obs->second["generation"] = n;
        obs->second["target_contract_id"] = contract_id_str(repeated_choices_contract());
    }
    return obs;
}

json tiles_persist(const StoreGuard &store, const json &model, const json &evidence) {
    size_t bytes = 0;
    std::string b85 = encode_b85_zlib_json(model, &bytes);
    json program = json::array({kTilesVersion, b85});
    FileLockGuard lk(store.dir / "count-scope-evidence" / "count-assertion-tiles.lock");
    auto [n, prev] = tiles_latest(store);
    if (prev && *prev == program) {
        return {{"decision", "verified"}, {"generation", n}, {"bytes", bytes}};
    }
    store.admit(tiles_checkpoint_key(n + 1), program, evidence);
    return {{"decision", "admitted"}, {"generation", n + 1}, {"bytes", bytes}};
}

json tiles_acquire(const fs::path &folder, const std::string &style, const TeacherClient &tc) {
    fs::create_directories(folder);
    static const std::array<std::string, 4> kKeys = {"layout", "assignment", "supply", "request"};
    static const std::array<std::string, 8> kStyles = {
        "a terse specification", "ordinary conversation",   "a short mathematical puzzle",
        "a direct instruction",  "a measurement protocol",  "a concise definition",
        "a specialist describing a task", "a beginner asking a question"};
    static const std::array<std::string, 4> kGlosses = {
        "State that the output has exactly 3 distinct, ordered positions. Use the literal nouns 'output' and 'position'.",
        "State that every position is filled with exactly one of 5 different options. Use the literal nouns 'position' and 'option'.",
        "State that an option is freely reusable and every earlier choice leaves every option available for the next position. Use 'option' if referring to selected values.",
        "Ask for the total possible completed outputs. Use the literal noun 'output'."};
    static const std::array<std::string, 4> kCtx = {
        "An output has exactly 3 distinguishable positions in order.",
        "Every position is filled with one of 5 distinct options.",
        "All choices are independent and options are available again at each position.",
        "How many completed outputs are possible?"};

    json props = json::object();
    for (const auto &k : kKeys) props[k] = {{"type", "string"}};
    bool late_style = std::find(kStyles.begin() + 4, kStyles.end(), style) != kStyles.end();
    std::string ident;
    json source;
    if (late_style) {
        std::tie(ident, source) = tc.call_structured(
            folder, "draft",
            "Write fresh everyday English as a puzzle author. Four connected but independently readable fragments are needed. Do not copy the brief. Use only these words for the three entity roles: position, option, output (singular/plural allowed). Use digits 3 for the length and 5 for size. Speak naturally in the assigned style. An example must be a question only in the request field.",
            "Express this task in your own English: layout means an indexed length-three output with numbered places; assignment means one mandatory selection per place, alphabet size five; supply means unconstrained reuse of the entire alphabet forever; request means cardinality of the resulting set. Avoid 'exactly 3 distinct, ordered positions' and 'every earlier choice leaves every option available'. Write simple, short clauses. Style: " +
                style,
            json_schema_obj(props));
    } else {
        std::string body = "Style: " + style + ".";
        for (size_t i = 0; i < 4; ++i) body += " " + kKeys[i] + ": " + kGlosses[i];
        std::tie(ident, source) = tc.call_structured(
            folder, "draft",
            "Express four facts as four short independent English clauses, each under twenty words. No extra restrictions or arithmetic. Format each string as its own sentence. Use the specified nouns with normal inflection, and digits for the counts 3 and 5.",
            body, json_schema_obj(props));
    }

    static const std::array<std::set<std::string>, 4> kNeed = {
        {{"@o", "@s", "$s"}, {"@s", "@c", "$c"}, {}, {"@o"}}};
    json accepted = json::object();
    for (size_t i = 0; i < 4; ++i) {
        const std::string &k = kKeys[i];
        std::string q = trim_ws(source.at(k).get<std::string>());
        auto pat = tiles_template(q, k);
        std::set<std::string> pat_set(pat.begin(), pat.end());
        bool has_need = true;
        for (const auto &nw : kNeed[i]) {
            if (!pat_set.count(nw)) has_need = false;
        }
        if (!has_need || pat.size() < 2 || pat.size() > 30) continue;
        std::string fact = kGlosses[i].substr(0, kGlosses[i].find(" Use"));
        auto [vid, v] = tc.call_structured(
            folder, k + "-scope",
            "Does this actual sentence explicitly convey the entire stated mathematical fact? Read any quantifier and polarity literally. Also decide if the sentence imposes a further restriction beyond the fact. Do not infer an omitted rule from typical puzzles.",
            "Fact: " + fact + "\nSentence: " + q,
            json_schema_obj({{"entails", {{"type", "boolean"}}},
                             {"extra_restriction", {{"type", "boolean"}}}}));
        if (!v.value("entails", false) || v.value("extra_restriction", true)) continue;
        std::vector<std::string> pieces(kCtx.begin(), kCtx.end());
        pieces[i] = q;
        std::vector<std::string> ids = {ident, vid};
        bool ok = true;
        std::vector<std::pair<int, int>> pairs = {{5, 3}, {4, 2}};
        for (size_t j = 0; j < pairs.size(); ++j) {
            auto [c, s] = pairs[j];
            std::string question = join_strings(pieces, " ");
            question = std::regex_replace(question, std::regex(R"(\b3\b)"), std::to_string(s));
            question = std::regex_replace(question, std::regex(R"(\b5\b)"), std::to_string(c));
            auto [wid, w] = tc.call_structured(
                folder, k + "-value" + std::to_string(j),
                "Solve this question using only its stated rules. Give the integer total, or -1 when not determined.",
                question, json_schema_obj({{"number", {{"type", "integer"}}}}));
            ids.push_back(wid);
            if (w.value("number", -1) != static_cast<int>(ipow128(c, s))) {
                ok = false;
                break;
            }
        }
        if (ok) accepted[k] = {{"words", pat}, {"ids", ids}, {"source", q}};
    }
    return accepted;
}

json tiles_refresh(const StoreGuard &store, const json &rows, const json &calibration,
                   const TeacherClient &tc) {
    static const std::array<std::string, 8> kStyles = {
        "a terse specification", "ordinary conversation",   "a short mathematical puzzle",
        "a direct instruction",  "a measurement protocol",  "a concise definition",
        "a specialist describing a task", "a beginner asking a question"};
    int qual_count = 0;
    for (const auto &r : rows) {
        if (r.value("qualified", false)) ++qual_count;
    }
    auto target = store.lookup_execution(repeated_choices_contract());
    if (qual_count < 3 || !target || target->value("graph", json()) != repeated_choices_graph()) {
        return {{"decision", "withheld"},
                {"reason", "Type and argument calibration needs three certified problems."}};
    }
    std::string digest = sha256_hex(to_json_compact(tc.teacher_configuration()));
    fs::path folder = store.dir / "count-scope-evidence" / kTilesVersion / digest;
    size_t idx = std::min<size_t>(kStyles.size() - 1, static_cast<size_t>(qual_count / 8));
    fs::path learned = folder / std::to_string(idx) / "learned.json";
    if (!fs::is_regular_file(learned)) {
        save_json_atomic(learned, tiles_acquire(learned.parent_path(), kStyles[idx], tc));
    }
    json corpus = json::array();
    std::vector<fs::path> lfiles;
    if (fs::exists(folder)) {
        for (const auto &ent : fs::directory_iterator(folder)) {
            fs::path lf = ent.path() / "learned.json";
            if (fs::is_regular_file(lf)) lfiles.push_back(lf);
        }
    }
    std::sort(lfiles.begin(), lfiles.end());
    for (const auto &lf : lfiles) corpus.push_back(read_json_file(lf));
    json data = tiles_from_sources(rows, corpus);
    auto check_rows = [&](const json &arr) {
        for (const auto &r : arr) {
            auto res = tiles_read(data, r.at("prompt").get<std::string>());
            if (!res) continue;
            const auto &a = r.value("annotation", json::object());
            if (!r.value("qualified", false) || res->first.choices != a.value("choices", -1) ||
                res->first.slots != a.value("slots", -1)) {
                return false;
            }
        }
        return true;
    };
    if (!check_rows(calibration) || !check_rows(rows)) {
        return {{"decision", "withheld"},
                {"reason", "An observed boundary or operand assignment regressed."}};
    }
    for (const char *k : {"layout", "assignment", "supply", "request"}) {
        bool found = false;
        for (const auto &g : corpus) {
            if (g.contains(k)) {
                found = true;
                break;
            }
        }
        if (!found) return {{"decision", "withheld"}, {"reason", "Unverified assertion family."}};
    }
    std::vector<std::string> clauses;
    for (const char *k : {"assignment", "layout", "supply", "request"}) {
        for (const auto &g : corpus) {
            if (g.contains(k)) {
                clauses.push_back(g.at(k).at("source").get<std::string>());
                break;
            }
        }
    }
    int wins = 0;
    for (auto [options, places] : std::vector<std::pair<int, int>>{{4, 2}, {6, 4}}) {
        std::string task = join_strings(clauses, " ");
        task = std::regex_replace(task, std::regex(R"(\b5\b)"), std::to_string(options));
        task = std::regex_replace(task, std::regex(R"(\b3\b)"), std::to_string(places));
        auto res = tiles_read(data, task);
        if (!res || res->first.choices != options || res->first.slots != places) continue;
        if (tiles_read(data, task + " Apply a further unstated rule.")) continue;
        ++wins;
    }
    if (wins != 2) {
        return {{"decision", "withheld"},
                {"reason", "Crossed assertion or scope perturbation failed."}};
    }
    std::set<std::string> checks;
    std::string first_check;
    for (const auto &g : corpus) {
        for (auto &[_, t] : g.items()) {
            for (const auto &sid : t.at("ids")) {
                std::string s = sid.get<std::string>();
                if (first_check.empty()) first_check = s;
                checks.insert(s);
            }
        }
    }
    return tiles_persist(
        store, data,
        {{"teacher_request_id", first_check},
         {"native_checks", std::vector<std::string>(checks.begin(), checks.end())},
         {"proof",
          "Verified signed clauses; two new input bindings; source and negative calibration."}});
}

/* ============================================================================
 * 6. Remaining Lexicon Acquisition Modules
 * ============================================================================ */

json guard_language_acquire(const fs::path &folder, const TeacherClient &tc) {
    fs::create_directories(folder);
    FileLockGuard lk(folder / "phrase-qualification.lock");
    static const std::array<std::string, 3> kKeys = {"one", "two", "three"};
    json accepted = json::array();
    for (const auto &[guard, meaning] : guard_meanings()) {
        fs::path gf = folder / guard;
        fs::create_directories(gf);
        json pair_schema = json_schema_obj({{"yes", {{"type", "string"}}}, {"no", {{"type", "string"}}}});
        json draft_props = json::object();
        for (const auto &k : kKeys) draft_props[k] = pair_schema;
        auto [author, data] = tc.call_structured(
            gf, "author",
            "You are a language teacher writing training data. Produce three pairs of natural short English clauses. No commentary. Use different verbs and nouns in each pair. Keep each clause under 13 words.",
            "Concept: " + meaning +
                " In each pair the yes clause must clearly affirm this concept; the no clause must clearly violate it. Use natural puzzle, music or drawing language. Make the two clauses differ as little as possible. Short meaningful phrases only, without quantities.",
            json_schema_obj(draft_props));
        json initial = guard_verify(gf, guard, meaning, author, data, std::nullopt, tc);
        for (const auto &x : initial) accepted.push_back(x);
        if (initial.size() < 2) {
            fs::path retry = gf / "separate-authors";
            fs::create_directories(retry);
            json sprops = json::object();
            for (const auto &k : kKeys) sprops[k] = {{"type", "string"}};
            std::string task =
                "Write three different short, ordinary English statements of the rule. One for a tune, one for a sign display and one for puzzle pieces. Use different expressions. Each statement must stand alone. No commentary or quantities.";
            auto [pos_id, pos] = tc.call_structured(retry, "affirmative", task, meaning, json_schema_obj(sprops));
            auto [neg_id, neg] = tc.call_structured(retry, "opposite", task, guard_opposites().at(guard),
                                                    json_schema_obj(sprops));
            json compared = json::object();
            for (const auto &k : kKeys) compared[k] = {{"yes", pos.at(k)}, {"no", neg.at(k)}};
            json more = guard_verify(retry, guard, meaning, pos_id, compared, neg_id, tc);
            for (const auto &x : more) accepted.push_back(x);
        }
        save_json_atomic(folder / "qualified-v3.json", accepted);
    }
    return accepted;
}

json actions_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "selection-affordance-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    static const std::array<std::string, 6> kContexts = {
        "electronic controls and game inputs", "making an image or marking a surface",
        "rhythm, sound and music",             "board games or school work",
        "codes, messages and printing",        "an itinerary and travel"};
    json outcomes = json::array();
    json item_schema = json_schema_obj({{"action", {{"type", "string"}}},
                                        {"object", {{"type", "string"}}},
                                        {"unrelated", {{"type", "string"}}}});
    json prop_schema = json_schema_obj({{"one", item_schema}, {"two", item_schema}, {"three", item_schema}});
    for (size_t i = 0; i < kContexts.size(); ++i) {
        auto [uid, result] = tc.call_structured(
            folder, std::to_string(i) + "-proposals",
            "Give three diverse verb/noun pairs fitting the context. Each pair should express actively making ONE selected discrete input, with a single verb and its single direct object (singular noun). Also give a verb for physically observing or maintaining that object that does not select it. Use plain dictionary base forms.",
            kContexts[i], prop_schema);
        std::map<std::pair<std::string, std::string>, bool> pool;
        for (auto &[_, view] : result.items()) {
            std::string a = ascii_tolower(trim_ws(view.at("action").get<std::string>()));
            std::string o = ascii_tolower(trim_ws(view.at("object").get<std::string>()));
            std::string n = ascii_tolower(trim_ws(view.at("unrelated").get<std::string>()));
            if (a == n || !is_all_ascii_alpha(a) || !is_all_ascii_alpha(o) || !is_all_ascii_alpha(n) ||
                a.size() < 2 || a.size() > 20 || o.size() < 2 || o.size() > 20 || n.size() < 2 ||
                n.size() > 20) {
                continue;
            }
            pool[{a, o}] = true;
            pool[{n, o}] = false;
        }
        std::set<std::pair<std::string, std::string>> survivors;
        for (const auto &[pair, t] : pool) {
            if (t) survivors.insert(pair);
        }
        if (survivors.empty()) continue;
        std::vector<std::string> verified;
        for (int j : {0, 1}) {
            std::vector<std::pair<std::string, std::string>> ord;
            for (const auto &[p, _] : pool) ord.push_back(p);
            std::sort(ord.begin(), ord.end(), [&](const auto &p1, const auto &p2) {
                return sha256_bytes(std::to_string(j) + py_str_pair(p1.first, p1.second)) <
                       sha256_bytes(std::to_string(j) + py_str_pair(p2.first, p2.second));
            });
            std::map<std::string, std::pair<std::string, std::string>> labels;
            json bprops = json::object();
            std::string body = kContexts[i];
            for (size_t h = 0; h < ord.size(); ++h) {
                std::string lbl(1, static_cast<char>('A' + h));
                labels[lbl] = ord[h];
                bprops[lbl] = {{"type", "boolean"}};
                body += "\n" + lbl + " " + ord[h].first + " the " + ord[h].second;
            }
            std::string q = (j == 0)
                                ? "A person may choose among several alternatives. Would the following action ordinarily mean making the actual selection, instead of merely inspecting, cleaning or adjusting the physical object?"
                                : "A particular alternative is to be entered. Does performing the described action on that object itself constitute an input/choice in this context?";
            auto [gid, ans] = tc.call_structured(
                folder, std::to_string(i) + "-verify-" + std::to_string(j),
                q + " Judge each independently and do not assume unstated rules.", body,
                json_schema_obj(bprops));
            for (auto &[key, val] : ans.items()) {
                auto term = labels.at(key);
                if (!pool.at(term) && val.get<bool>()) {
                    std::set<std::pair<std::string, std::string>> filtered;
                    for (const auto &p : survivors) {
                        if (p.second != term.second) filtered.insert(p);
                    }
                    survivors = std::move(filtered);
                }
                if (!val.get<bool>()) survivors.erase(term);
            }
            verified.push_back(gid);
        }
        for (const auto &[w, o] : survivors) {
            outcomes.push_back({{"verb", w}, {"noun", o}, {"teacher", uid}, {"checks", verified}});
        }
        save_json_atomic(folder / "qualified.json", {{"completed", static_cast<int>(i)}, {"pairs", outcomes}});
    }
    return outcomes;
}

json assertion_operators_acquire(const fs::path &folder, const json &rows, const TeacherClient &tc) {
    fs::create_directories(folder);
    struct Frame {
        std::string key, terms, first, second, question, decoy;
    };
    static const std::vector<Frame> kFrames = {
        {"actor",
         "verbs describing actually assigning one value to each position (past, present or imperative)",
         "Mira {x} every holder with a piece.", "We {x} every place with an entry.",
         "Does the sentence say the actor actually gives a value to every position? Pure possession, removal, discussion and optional action do not suffice.",
         "inspects"},
        {"indexed",
         "adjectives indicating that individual positions are explicitly distinguishable or ordered",
         "Each of the {x} holders receives a color.",
         "The output records the choices for the {x} positions.",
         "Are the holders distinguishable specifically because of the inserted word, so swapping assignments between different holders can be told apart?",
         "identical"},
        {"output",
         "single English nouns for completed configurations, arrangements or designs someone can count",
         "Count the finished {x}.", "How many different {x} can be constructed?",
         "Can the noun denote the entire constructed result rather than an elementary input, part, rate or measurement?",
         "probabilities"},
        {"stock", "nouns for the supply or stock of material available for selection",
         "The {x} of the pieces is unlimited.", "The pieces' {x} is unlimited.",
         "Does the subject name the available quantity of pieces?", "weight"},
        {"unbounded",
         "adjectives indicating an effectively inexhaustible supply available to draw repeatedly",
         "The supply of each option is {x}.", "The available stock of every pigment is {x}.",
         "Does the inserted word say that drawing any item will not deplete its availability?",
         "limited"},
    };
    json out = json::object();
    static const std::regex kWordRe(R"([a-z]{2,16})");
    for (const auto &fr : kFrames) {
        json props = json::object();
        for (int i = 0; i < 12; ++i) props["t" + std::to_string(i)] = {{"type", "string"}};
        auto [rid, gen] = tc.call_structured(
            folder, fr.key + "-words",
            "Suggest twelve DIFFERENT fitting single English words; put only one word per field.",
            "Produce " + fr.terms + ".", json_schema_obj(props));
        std::set<std::string> wset;
        for (auto &[_, v] : gen.items()) {
            std::string w = ascii_tolower(trim_ws(v.get<std::string>()));
            if (std::regex_match(w, kWordRe)) wset.insert(w);
        }
        for (const auto &row : rows) {
            if (!row.value("qualified", false)) continue;
            if (fr.key == "output") {
                std::string on = ascii_tolower(row.value("names", json::object()).value("outcomes_noun", ""));
                if (std::regex_match(on, kWordRe)) wset.insert(on);
            } else if (fr.key == "indexed") {
                std::string ev = row.value("annotation", json::object()).value("ordered_evidence", "");
                std::regex edre(R"(\b[A-Za-z]+ed\b)");
                for (auto it = std::sregex_iterator(ev.begin(), ev.end(), edre);
                     it != std::sregex_iterator(); ++it) {
                    std::string w = ascii_tolower((*it)[0].str());
                    if (std::regex_match(w, kWordRe)) wset.insert(w);
                }
            } else if (fr.key == "actor") {
                std::string pr = row.value("prompt", "");
                std::regex are(R"(\b([A-Za-z]+)\s+(?:each|every|all)\b)", std::regex::icase);
                for (auto it = std::sregex_iterator(pr.begin(), pr.end(), are);
                     it != std::sregex_iterator(); ++it) {
                    std::string w = ascii_tolower((*it)[1].str());
                    if (std::regex_match(w, kWordRe)) wset.insert(w);
                }
            }
        }
        wset.erase(fr.decoy);
        std::vector<std::string> wvec(wset.begin(), wset.end());
        json kept = json::object();
        for (size_t batch = 0; batch < wvec.size(); batch += 7) {
            std::vector<std::string> group(wvec.begin() + static_cast<std::ptrdiff_t>(batch),
                                           wvec.begin() + static_cast<std::ptrdiff_t>(
                                                              std::min(wvec.size(), batch + 7)));
            std::set<std::string> survivors(group.begin(), group.end());
            std::vector<std::string> ids = {rid};
            for (int j : {0, 1}) {
                std::vector<std::string> order = group;
                if (j == 1) std::reverse(order.begin(), order.end());
                size_t ins = (batch + static_cast<size_t>(j)) % order.size();
                order.insert(order.begin() + static_cast<std::ptrdiff_t>(ins), fr.decoy);
                json items = json::object(), fprops = json::object();
                const std::string &tmpl = (j == 0) ? fr.first : fr.second;
                for (size_t i = 0; i < order.size(); ++i) {
                    std::string ck = "case" + std::to_string(i);
                    items[ck] = replace_all(tmpl, "{x}", order[i]);
                    fprops[ck] = {{"type", "boolean"}};
                }
                auto [wid, resp] = tc.call_structured(
                    folder, fr.key + "-" + std::to_string(batch) + "-" + std::to_string(j),
                    "Judge the meaning of each sentence. " + fr.question, items.dump(),
                    json_schema_obj(fprops));
                ids.push_back(wid);
                if (resp.value("case" + std::to_string(ins), false)) survivors.clear();
                std::set<std::string> next_s;
                for (size_t i = 0; i < order.size(); ++i) {
                    if (survivors.count(order[i]) && resp.value("case" + std::to_string(i), false)) {
                        next_s.insert(order[i]);
                    }
                }
                survivors = std::move(next_s);
            }
            for (const auto &w : survivors) kept[scope_lemma(w)] = ids;
        }
        out[fr.key] = kept;
    }
    save_json_atomic(folder / "verified.json", out);
    return out;
}

json concepts_acquire(const StoreGuard &store, const json &rows, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "count-object-interventions-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    struct Spec {
        std::string key, desc, a, b;
        std::vector<std::string> blanks;
        std::string noun_key;
    };
    static const std::vector<Spec> kSpecs = {
        {"ordered_output",
         "common single nouns naming a complete configuration where exchanging two distinct symbols necessarily changes it",
         "In a {word} of exactly two entries, are AB and BA necessarily distinguishable by their places?",
         "Read the word {word} as a result made from two symbols. Must changing XY to YX make it different based on the ordinary meaning of this noun?",
         {"set", "mixture"}, "outcomes_noun"},
        {"position",
         "adjectives used immediately before positions that explicitly distinguish every position by its place or identity",
         "Two {word} positions hold A and B. Would AB and BA assign different values to the distinguishable positions?",
         "These are {word} locations. Does that adjective directly mark the individual locations as distinguishable?",
         {"optional", "indistinguishable"}, ""},
        {"unlimited",
         "adjectives and verbs saying a material supply never runs out, even after drawing from it many times",
         "The supply of identical red markers is {word}. Does this quantity have no upper bound?",
         "The supply of blue letters is {word}. Is there enough stock to use that letter any number of times?",
         {"limited", "scarce"}, ""},
        {"reuse_verb",
         "intransitive English verbs meaning to happen again or occur more than once (single uninflected words only)",
         "A symbol may {word}. Does the specific verb say it can appear again?",
         "A color is allowed to {word} in a finished layout. Does this verb explicitly permit another occurrence of this color?",
         {"vary", "differ"}, ""},
        {"mandatory", "adjectives that state occupancy is obligatory, never optional",
         "Occupancy is {word} at each of the two places. Does that say both must be used?",
         "The entry in each of four places is {word}. Does this adjective rule out a vacant place?",
         {"optional", "permitted"}, ""},
    };
    json out = json::object();
    json p12 = json::object();
    for (int i = 0; i < 12; ++i) p12[std::string(1, static_cast<char>('A' + i))] = {{"type", "string"}};
    for (const auto &sp : kSpecs) {
        auto [uid, w] = tc.call_structured(
            folder, "collect-" + sp.key,
            "Give twelve different natural English words meeting the description. Use common, diverse terms. Each field is one single word. Do not repeat the question, provide phrases, invent words or use numbered examples.",
            sp.desc, json_schema_obj(p12));
        std::set<std::string> cands;
        for (auto &[_, v] : w.items()) {
            std::string s = ascii_tolower(trim_ws(v.get<std::string>()));
            if (is_all_ascii_alpha(s)) cands.insert(s);
        }
        if (!sp.noun_key.empty()) {
            for (const auto &r : rows) {
                if (r.value("qualified", false)) {
                    std::string s = ascii_tolower(trim_ws(r.value("names", json::object()).value(sp.noun_key, "")));
                    if (!s.empty()) cands.insert(s);
                }
            }
        }
        for (const auto &b : sp.blanks) cands.erase(b);
        std::vector<std::string> cvec(cands.begin(), cands.end());
        json valid = json::array();
        for (size_t i = 0; i < cvec.size(); i += 5) {
            std::vector<std::string> subset(cvec.begin() + static_cast<std::ptrdiff_t>(i),
                                            cvec.begin() + static_cast<std::ptrdiff_t>(
                                                               std::min(cvec.size(), i + 5)));
            std::set<std::string> keep(subset.begin(), subset.end());
            std::vector<std::string> verify;
            for (int j : {0, 1}) {
                std::vector<std::string> mixed = subset;
                mixed.insert(mixed.end(), sp.blanks.begin(), sp.blanks.end());
                std::sort(mixed.begin(), mixed.end(), [&](const std::string &x, const std::string &y) {
                    return sha256_bytes(x + std::to_string(j) + sp.key) <
                           sha256_bytes(y + std::to_string(j) + sp.key);
                });
                std::map<std::string, std::string> ids;
                json eprops = json::object();
                std::string body;
                const std::string &fr = (j == 0) ? sp.a : sp.b;
                for (size_t h = 0; h < mixed.size(); ++h) {
                    std::string lbl(1, static_cast<char>('A' + h));
                    ids[lbl] = mixed[h];
                    eprops[lbl] = {{"type", "string"}, {"enum", json::array({"NO", "YES"})}};
                    if (h) body.push_back('\n');
                    body += lbl + " " + replace_all(fr, "{word}", mixed[h]);
                }
                auto [gid, resp] = tc.call_structured(
                    folder, sp.key + "-" + std::to_string(i) + "-" + std::to_string(j),
                    "Judge each case separately; answer YES only if the candidate word itself in ordinary English establishes this property. NO means it fails, reverses or leaves unknown. Do not infer the property from any other word.",
                    body, json_schema_obj(eprops));
                std::map<std::string, std::string> parsed;
                for (const auto &[lbl, wd] : ids) parsed[wd] = resp.at(lbl).get<std::string>();
                for (const auto &bx : sp.blanks) {
                    if (parsed[bx] != "NO") keep.clear();
                }
                std::set<std::string> nk;
                for (const auto &x : keep) {
                    if (parsed[x] == "YES") nk.insert(x);
                }
                keep = std::move(nk);
                verify.push_back(gid);
            }
            for (const auto &x : keep) {
                valid.push_back({{"term", x}, {"teacher_id", uid}, {"checks", verify}});
            }
        }
        out[sp.key] = valid;
        save_json_atomic(folder / "types.json", {{"completed", sp.key}, {"terms", out}});
    }
    return out;
}

json goal_verbs_acquire(const StoreGuard &store, const json &rows, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "count-goal-predications-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    std::map<std::string, std::set<std::string>> cands;
    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        std::string text = r.at("prompt").get<std::string>();
        for (const auto &tk : meaning_tokenize(text)) {
            std::string surf = ascii_tolower(utf8_slice(text, tk.start, tk.end));
            if (ends_with(surf, "ed") && is_all_ascii_alpha(tk.text)) {
                cands[tk.text].insert(r.at("label_id").get<std::string>());
            }
        }
    }
    json p8 = json::object();
    for (int i = 0; i < 8; ++i) p8[std::string(1, static_cast<char>('A' + i))] = {{"type", "string"}};
    auto [uid, resp] = tc.call_structured(
        folder, "goal-verbs",
        "Give eight different common English single-word verbs meaning to submit a discrete input, to type an input, or to create a permitted final output. Focus on entering a complete sequence at a keypad, computer or game. Use dictionary forms.",
        "A person can ___ a complete sequence.", json_schema_obj(p8));
    for (auto &[_, w] : resp.items()) {
        std::string s = ascii_tolower(trim_ws(w.get<std::string>()));
        if (is_all_ascii_alpha(s)) cands[s].insert(uid);
    }
    json result = json::array();
    std::vector<std::pair<std::string, int>> scenes = {
        {"A game console takes exactly these valid command sequences: AA, AB, BA and BB.", 4},
        {"A terminal accepts exactly three valid full codes: AAB, ABA and BAA.", 3}};
    for (const auto &[w, ids] : cands) {
        if (w.size() < 3) continue;
        std::vector<std::string> checks;
        for (size_t i = 0; i < scenes.size(); ++i) {
            std::map<std::string, std::string> qs = {
                {"target", "How many distinct valid sequences can a user " + w + " into this device?"},
                {"unsupported",
                 "How many codes can this user memorize? The user\xe2\x80\x99s memory capacity is unspecified."}};
            std::vector<std::string> ord = {"target", "unsupported"};
            std::sort(ord.begin(), ord.end(), [&](const std::string &a, const std::string &b) {
                return sha256_bytes(a + w + std::to_string(i)) < sha256_bytes(b + w + std::to_string(i));
            });
            json iprops = json::object();
            std::string body = scenes[i].first;
            for (size_t j = 0; j < ord.size(); ++j) {
                std::string lbl(1, static_cast<char>('A' + j));
                iprops[lbl] = {{"type", "integer"}};
                body += "\n" + lbl + " " + qs[ord[j]];
            }
            auto [vid, res] = tc.call_structured(
                folder, w + std::to_string(i),
                "Read each question literally. Only answer a number when it follows uniquely from the facts. If the verb describes a different ability or is ungrammatical, use -1. Return a separate integer per question.",
                body, json_schema_obj(iprops));
            std::map<std::string, int> rr;
            for (size_t j = 0; j < ord.size(); ++j) {
                rr[ord[j]] = res.value(std::string(1, static_cast<char>('A' + j)), -999);
            }
            if (rr["target"] != scenes[i].second || rr["unsupported"] != -1) break;
            checks.push_back(vid);
        }
        if (checks.size() == 2) {
            result.push_back({{"term", w}, {"teacher_id", *ids.begin()}, {"checks", checks}});
        }
        save_json_atomic(folder / "qualified.json",
                         {{"terms", {{"request_verb", result}}}, {"last", w}});
    }
    return result;
}

json goal_verbs_confirm_submissions(const StoreGuard &store, const TeacherClient &tc) {
    fs::path f = store.dir / "count-scope-evidence" / "count-goal-predications-v1" /
                 contract_id_str(tc.teacher_configuration());
    if (!fs::exists(f / "goal-verbs.json")) return json::array();
    json base = read_json_file(f / "goal-verbs.json");
    json gv = json::parse(base.at("native").at("answer").get<std::string>());
    std::set<std::string> cands;
    for (auto &[_, v] : gv.items()) {
        std::string s = ascii_tolower(trim_ws(v.get<std::string>()));
        if (is_all_ascii_alpha(s)) cands.insert(s);
    }
    fs::path d = f / "functional";
    fs::create_directories(d);
    FileLockGuard lk(d / "lock");
    json out = json::array();
    std::vector<std::tuple<std::string, int, int>> specs = {
        {"A terminal accepts exactly 7 possible complete codes, each freely accessible. The operator has memorized just 2. ",
         7, 2},
        {"There are exactly 5 allowed command strings, all of which the console will receive. The user has memorized 1, and written copies of all others are available. ",
         5, 1}};
    for (const auto &w : cands) {
        std::vector<std::string> ids;
        for (size_t i = 0; i < specs.size(); ++i) {
            const auto &[inst, v1, v2] = specs[i];
            std::string target = "How many different allowed codes can the operator " + w +
                                 " at the terminal using all available information?";
            std::string opp = "How many different codes has the operator memorized?";
            std::string qa = (i == 0) ? target : opp;
            std::string qb = (i == 0) ? opp : target;
            auto [vid, res] = tc.call_structured(
                d, w + std::to_string(i),
                "Solve two reading-comprehension questions about the same passage, preserving the distinct action requested by each. Answer a decimal integer or -1 if not determined.",
                inst + "\nA " + qa + "\nB " + qb,
                json_schema_obj({{"A", {{"type", "integer"}}}, {"B", {{"type", "integer"}}}}));
            int ea = (i == 0) ? v1 : v2;
            int eb = (i == 0) ? v2 : v1;
            if (res.value("A", -999) != ea || res.value("B", -999) != eb) break;
            ids.push_back(vid);
        }
        if (ids.size() == 2) {
            out.push_back({{"term", w}, {"teacher_id", base.at("native").at("id")}, {"checks", ids}});
        }
    }
    save_json_atomic(d / "qualified.json", {{"terms", {{"request_verb", out}}}});
    return out;
}

json modal_words_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "count-modality-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "acquire.lock");
    struct Frame {
        std::string key, defn, f1, f2, c1, c2;
    };
    static const std::vector<Frame> kFrames = {
        {"repeat_noun", "nouns meaning that the same item appears more than once",
         "Does the noun \"{x}\" describe a further occurrence of the same thing?",
         "There was {x} of the symbol. Does the noun mean there was another appearance of the symbol?",
         "order", "absence"},
        {"permission", "adjectives meaning allowed by the rules (not merely physically present)",
         "The action is {x}. Does that explicitly express permission to do it?",
         "Repetition is {x} here. Does the adjective explicitly permit a repeat?", "forbidden", "unclear"},
        {"availability", "adjectives meaning available to choose or use",
         "This option is {x} for this pick. Does the adjective say it can be selected?",
         "That item remains {x} to the chooser. Does the adjective preserve the ability to choose it?",
         "unavailable", "absent"},
        {"persistence", "verbs meaning to continue in an existing state",
         "The options {x} available after each selection. Does the verb mean the original state continues?",
         "The symbols {x} usable on later turns. Is the existing permission preserved by the verb?",
         "become", "seem"},
        {"occurrences",
         "ordinary nouns that count how often an action takes place such as its frequency, individual instances or occasions",
         "This happens several {x}. Is that a grammatical way to say the same event occurs more than once?",
         "I can play the same note many {x}. Does this clearly refer to multiple occurrences?",
         "colors", "notes"},
        {"collective",
         "adjectives describing how the universal set of options or the selected option remains unchanged from one step to another",
         "The {x} selection of letters is available at every step. Does the adjective tell you the set stays unchanged?",
         "Each place uses the {x} palette as the others. Does the adjective expressly equate their palettes?",
         "smaller", "different"},
        {"many", "common quantifiers saying more than one occurrence is possible",
         "The same symbol can appear {x} times. Does this word allow multiple occurrences?",
         "A color can be used {x} times in one frame. Is use more than once permitted?", "zero", "no"},
    };
    json data = json::object();
    json p8 = json::object();
    for (int i = 0; i < 8; ++i) p8[std::string(1, static_cast<char>('A' + i))] = {{"type", "string"}};
    for (const auto &fr : kFrames) {
        auto [uid, res] = tc.call_structured(
            folder, fr.key + "-propose",
            "Suggest eight DIFFERENT common English single words satisfying the lexical definition. Return just one candidate per field. Grammatical inflections are allowed. Never use underscores, labels or quotation marks. Do not repeat a candidate.",
            fr.defn, json_schema_obj(p8));
        std::set<std::string> cset;
        for (auto &[_, v] : res.items()) {
            std::string s = ascii_tolower(trim_ws(v.get<std::string>()));
            if (is_all_ascii_alpha(s)) cset.insert(s);
        }
        cset.erase(fr.c1);
        cset.erase(fr.c2);
        std::vector<std::string> cands(cset.begin(), cset.end());
        json kept = json::array();
        for (size_t i = 0; i < cands.size(); i += 4) {
            std::vector<std::string> subset(cands.begin() + static_cast<std::ptrdiff_t>(i),
                                            cands.begin() + static_cast<std::ptrdiff_t>(
                                                                std::min(cands.size(), i + 4)));
            std::set<std::string> passed(subset.begin(), subset.end());
            std::vector<std::string> ids;
            for (int j : {0, 1}) {
                std::vector<std::string> ws = subset;
                ws.push_back(fr.c1);
                ws.push_back(fr.c2);
                std::sort(ws.begin(), ws.end(), [&](const std::string &a, const std::string &b) {
                    return sha256_bytes(a + fr.key + std::to_string(j)) <
                           sha256_bytes(b + fr.key + std::to_string(j));
                });
                std::map<std::string, std::string> labels;
                json eprops = json::object();
                std::string body;
                const std::string &tmpl = (j == 0) ? fr.f1 : fr.f2;
                for (size_t h = 0; h < ws.size(); ++h) {
                    std::string lbl(1, static_cast<char>('A' + h));
                    labels[lbl] = ws[h];
                    eprops[lbl] = {{"type", "string"}, {"enum", json::array({"NO", "YES"})}};
                    if (h) body.push_back('\n');
                    body += lbl + " " + replace_all(tmpl, "{x}", ws[h]);
                }
                auto [vid, ans] = tc.call_structured(
                    folder, fr.key + "-check-" + std::to_string(i) + "-" + std::to_string(j),
                    "Answer each lexical/grammar question independently. YES only when the word in its exact sentence supports the conclusion; NO when it is ungrammatical or does not establish the conclusion. Each answer may be different.",
                    body, json_schema_obj(eprops));
                std::map<std::string, std::string> scores;
                for (const auto &[lbl, w] : labels) scores[w] = ans.at(lbl).get<std::string>();
                if (scores[fr.c1] != "NO" || scores[fr.c2] != "NO") passed.clear();
                std::set<std::string> np;
                for (const auto &w : passed) {
                    if (scores[w] == "YES") np.insert(w);
                }
                passed = std::move(np);
                ids.push_back(vid);
            }
            for (const auto &w : passed) {
                kept.push_back({{"term", w}, {"teacher_id", uid}, {"checks", ids}});
            }
        }
        data[fr.key] = kept;
        save_json_atomic(folder / "qualified.json", {{"completed", fr.key}, {"terms", data}});
    }
    return data;
}

json modal_recheck_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "count-modality-v1" /
                      contract_id_str(tc.teacher_configuration()) / "finite-v1";
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    struct Trial {
        std::string key, ask;
        std::vector<std::tuple<std::string, std::string, std::string>> tests;
    };
    static const std::vector<Trial> kTrials = {
        {"many",
         "Complete the following short expression: \"The same bell can ring _____ times.\" Supply different single quantifiers allowing it to ring at least twice, in ordinary everyday English.",
         {{"In \"the same bell can ring {x} times\", is ringing it more than once allowed by the quantity modifier?",
           "at most one", "zero"},
          {"I am allowed to use the same symbol {x} times. Would this permit multiple appearances without violating the stated quantity?",
           "at most one", "zero"}}},
        {"collective",
         "Complete \"use the _____ symbol as before\" with single words explicitly meaning the identical symbol, or \"no_candidate\" when there is no other word. Avoid words about a similarly-colored but different object.",
         {{"I use the {x} token as last time. Is the referent identical to the one used last time?", "other",
           "different"},
          {"She selected the {x} item as yesterday. Does her statement assert identity rather than merely similar appearance?",
           "other", "different"}}},
        {"persistence",
         "Fill \"the symbol will _____ available after being selected\" with different single verbs signifying continued availability. Return no_candidate if no synonymous natural alternative.",
         {{"A marker is usable now. It will {x} usable after being taken. Does the stated situation guarantee uninterrupted availability?",
           "stop being", "cease to be"},
          {"One blue option is currently available. It will {x} available after I select blue. Does the description assure I can still select blue again?",
           "stop being", "cease to be"}}},
        {"permission",
         "Provide natural common words that fit \"Repetition is _____ under the rules\" and explicitly permit repetition as an option, without requiring it.",
         {{"Repetition is {x} according to the rules. Is it permitted to choose A followed by A without violating this specific rule?",
           "prohibited", "forbidden"},
          {"Repetition is {x}. Does this rule allow ABBA to use B more than once?", "prohibited",
           "forbidden"}}},
        {"unlimited",
         "Supply adjectives or participles to complete \"the supply of this letter is _____\" meaning any number of copies are available.",
         {{"The supply of copies is {x}. Is there a guaranteed lack of any finite upper bound?", "limited",
           "capped"},
          {"The supply of copies is {x}. Could shortages of that letter be ignored for patterns of any finite size?",
           "limited", "capped"}}},
    };
    json data = json::object();
    json p4 = json::object();
    for (int i = 0; i < 4; ++i) p4[std::string(1, static_cast<char>('A' + i))] = {{"type", "string"}};
    for (const auto &tr : kTrials) {
        auto [uid, res] = tc.call_structured(
            folder, tr.key + "-source",
            "Propose four different common English single words, no definitions, one per field. A repetition is better than a wrong synonym.",
            tr.ask, json_schema_obj(p4));
        std::set<std::string> wset;
        for (auto &[_, v] : res.items()) {
            std::string s = ascii_tolower(trim_ws(v.get<std::string>()));
            if (is_all_ascii_alpha(s)) wset.insert(s);
        }
        std::vector<std::string> ws(wset.begin(), wset.end());
        std::set<std::string> survivors = wset;
        std::vector<std::string> ids;
        for (size_t j = 0; j < tr.tests.size(); ++j) {
            const auto &[tmpl, n1, n2] = tr.tests[j];
            std::vector<std::string> mixed = ws;
            mixed.push_back(n1);
            mixed.push_back(n2);
            std::sort(mixed.begin(), mixed.end(), [&](const std::string &a, const std::string &b) {
                return sha256_bytes(a + std::to_string(j) + tr.key) <
                       sha256_bytes(b + std::to_string(j) + tr.key);
            });
            std::map<std::string, std::string> labels;
            json bprops = json::object();
            std::string body;
            for (size_t h = 0; h < mixed.size(); ++h) {
                std::string lbl(1, static_cast<char>('A' + h));
                labels[lbl] = mixed[h];
                bprops[lbl] = {{"type", "boolean"}};
                if (h) body.push_back('\n');
                body += lbl + " " + replace_all(tmpl, "{x}", mixed[h]);
            }
            auto [gid, ans] = tc.call_structured(
                folder, tr.key + "-verify-" + std::to_string(j),
                "Independently consider each miniature scenario. Output true only for a guarantee or explicit permission; an unknown statement is false.",
                body, json_schema_obj(bprops));
            std::map<std::string, bool> checked;
            for (const auto &[lbl, w] : labels) checked[w] = ans.value(lbl, false);
            if (checked[n1] || checked[n2]) survivors.clear();
            std::set<std::string> ns;
            for (const auto &w : survivors) {
                if (checked[w]) ns.insert(w);
            }
            survivors = std::move(ns);
            ids.push_back(gid);
        }
        json arr = json::array();
        for (const auto &w : survivors) {
            arr.push_back({{"term", w}, {"teacher_id", uid}, {"checks", ids}});
        }
        data[tr.key] = arr;
        save_json_atomic(folder / "qualified.json", {{"completed", tr.key}, {"terms", data}});
    }
    return data;
}

json result_types_propose(const json &rows) {
    std::map<std::string, std::set<std::string>> nouns;
    std::set<std::string> words;
    for (const auto &r : rows) {
        if (!r.value("qualified", false)) continue;
        std::string on = trim_ws(r.value("names", json::object()).value("outcomes_noun", ""));
        std::string head = meaning_stem(on);
        if (is_all_ascii_alpha(head)) nouns[head].insert(r.at("label_id").get<std::string>());
        for (const auto &t : meaning_tokens_only(r.at("prompt").get<std::string>())) words.insert(t);
    }
    const auto &graph = noun_candidates();
    std::map<std::string, std::set<std::string>> cands;
    for (const auto &[n, ids] : nouns) {
        auto it = graph.find(n);
        if (it == graph.end()) continue;
        for (const auto &word : it->second) {
            if (words.count(word) && !nouns.count(word)) {
                cands[word].insert(ids.begin(), ids.end());
            }
        }
    }
    std::vector<std::pair<std::string, std::set<std::string>>> ord(cands.begin(), cands.end());
    std::sort(ord.begin(), ord.end(), [](const auto &a, const auto &b) {
        return a.second.size() > b.second.size() || (a.second.size() == b.second.size() && a.first < b.first);
    });
    if (ord.size() > 40) ord.resize(40);
    json out = json::array();
    for (const auto &[w, ids] : ord) {
        out.push_back(json::array({w, std::vector<std::string>(ids.begin(), ids.end())}));
    }
    return out;
}

json result_types_acquire(const StoreGuard &store, const json &rows, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "count-outcome-nouns-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    json approved = json::array();
    std::vector<std::tuple<std::string, int, int, std::string>> frames = {
        {"An artist prints two characters on every small panel design. The characters A and B may be pressed freely into two positions. Four distinct complete layouts result, but just two characters are available. Read the requested noun literally. ",
         4, 2, "character"},
        {"A designer places one mark in each of three positions to produce a finished display. There are exactly three marks available and 27 distinct finished layouts. ",
         27, 3, "mark"}};
    for (const auto &item : result_types_propose(rows)) {
        std::string word = item.at(0).get<std::string>();
        auto ids = item.at(1).get<std::vector<std::string>>();
        std::vector<std::string> ver;
        bool succeeded = true;
        for (size_t i = 0; i < frames.size(); ++i) {
            const auto &[s, goal, alt, other] = frames[i];
            std::vector<std::string> ns = {word, other, "animal"};
            std::sort(ns.begin(), ns.end(), [&](const std::string &a, const std::string &b) {
                return sha256_bytes(a + word + std::to_string(i)) <
                       sha256_bytes(b + word + std::to_string(i));
            });
            json iprops = json::object();
            std::string body = s;
            for (size_t n = 0; n < ns.size(); ++n) {
                std::string lbl(1, static_cast<char>('A' + n));
                iprops[lbl] = {{"type", "integer"}};
                body += "\n" + lbl + " How many distinct " + simple_plural(ns[n]) +
                        " can be produced or are available in this task?";
            }
            auto [uid, r] = tc.call_structured(
                folder, word + "-" + std::to_string(i),
                "Independently answer each question about the vignette. Return an integer or -1 if the quantity asked is unspecified or unrelated. Do not silently replace a question word with a different noun.",
                body, json_schema_obj(iprops));
            ver.push_back(uid);
            std::map<std::string, int> parsed;
            for (size_t n = 0; n < ns.size(); ++n) {
                parsed[ns[n]] = r.value(std::string(1, static_cast<char>('A' + n)), -999);
            }
            int av = parsed["animal"];
            if (parsed[word] != goal || parsed[other] != alt || (av != -1 && av != 0)) {
                succeeded = false;
                break;
            }
        }
        if (succeeded) approved.push_back({{"term", word}, {"teacher_id", ids.front()}, {"checks", ver}});
        save_json_atomic(folder / "qualified.json", {{"terms", approved}, {"last_term", word}});
    }
    return approved;
}

json typed_width_acquire(const StoreGuard &store, const TeacherClient &tc) {
    fs::path folder = store.dir / "count-scope-evidence" / "count-measured-outputs-v1" /
                      contract_id_str(tc.teacher_configuration());
    fs::create_directories(folder);
    FileLockGuard lk(folder / "lock");
    static const std::array<std::string, 4> kSettings = {
        "written communication and security", "timelines and recorded music",
        "colored designs on surfaces", "patterns or labels made by a machine"};
    std::map<std::pair<std::string, std::string>, json> approved;
    json pitem = json_schema_obj({{"unit", {{"type", "string"}}}, {"object", {{"type", "string"}}}});
    json pschema = json_schema_obj({{"a", pitem}, {"b", pitem}, {"c", pitem}, {"d", pitem}});
    for (size_t i = 0; i < kSettings.size(); ++i) {
        auto [uid, res] = tc.call_structured(
            folder, std::to_string(i) + "-make",
            "List FOUR realistic examples of a counted, fixed-length object and the units one per position. Use simple singular English nouns. In the ordinary expression \"a five-UNIT OBJECT\", the number must specifically give its length in units, not how many colors, materials or devices were used. Choose common phrasings people naturally write. Vary the object and the unit.",
            kSettings[i], pschema);
        for (auto &[_, pair] : res.items()) {
            std::string u = ascii_tolower(trim_ws(pair.at("unit").get<std::string>()));
            std::string g = ascii_tolower(trim_ws(pair.at("object").get<std::string>()));
            if (!is_all_ascii_alpha(u) || !is_all_ascii_alpha(g) || approved.count({u, g})) continue;
            std::string token = u + "-" + g;
            std::vector<std::string> audits;
            std::array<int, 2> ns = {3, 5};
            for (size_t j = 0; j < ns.size(); ++j) {
                int n = ns[j];
                std::string a = "An artist or writer creates a " + std::to_string(n) + "-" + u + " " + g +
                                ". According to ordinary English, how many " + u +
                                " units does this definition require the complete object to contain? If the literal phrase is unnatural or does not fix this count, answer -1.";
                std::string b = "A maker produces a " + std::to_string(n) +
                                "-color code. How many letter positions must this code contain? If the count is not fixed, answer -1.";
                bool flip = (sha256_bytes(std::to_string(j) + token)[0] % 2) != 0;
                std::string l0 = flip ? "X" : "Y";
                std::string l1 = flip ? "Y" : "X";
                auto [vid, r] = tc.call_structured(
                    folder, token + "-" + std::to_string(j),
                    "Solve both tiny unit interpretation questions independently. Numbers describing the vocabulary or palette do not determine the number of positions; use -1 when unknown. Return an integer per question.",
                    l0 + " " + a + "\n" + l1 + " " + b,
                    json_schema_obj({{l0, {{"type", "integer"}}}, {l1, {{"type", "integer"}}}}));
                if (r.value(l0, -999) != n || r.value(l1, -999) != -1) break;
                audits.push_back(vid);
            }
            if (audits.size() == 2) {
                approved[{u, g}] = {{"unit", u}, {"output", g}, {"teacher_id", uid}, {"checks", audits}};
            }
        }
        json pairs_arr = json::array();
        for (const auto &[_, v] : approved) pairs_arr.push_back(v);
        save_json_atomic(folder / "qualified.json",
                         {{"completed", static_cast<int>(i)}, {"pairs", pairs_arr}});
    }
    json out = json::array();
    for (const auto &[_, v] : approved) out.push_back(v);
    return out;
}

} // namespace anpm::counting

/* ============================================================================
 * C ABI Exports (Tiles & Set/Math/Character-Sets Language)
 * ============================================================================ */

extern "C" {

int anpm_count_tiles_eval(const char *store_path, const char *req_json,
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

        if (action == "tokens") {
            json res = tiles_tokens(req.at("prompt").get<std::string>());
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "template") {
            json res = tiles_template(req.at("prompt").get<std::string>(),
                                      req.at("key").get<std::string>());
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "from_sources") {
            json res = tiles_from_sources(req.value("rows", json::array()),
                                          req.value("acquired", json::array()));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "read") {
            auto hit = tiles_read(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "acquire") {
            json res = tiles_acquire(fs::path(req.at("folder").get<std::string>()),
                                     req.at("style").get<std::string>(), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = tiles_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "persist") {
            json res = tiles_persist(store, req.at("model"), req.at("evidence"));
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "refresh") {
            json res = tiles_refresh(store, req.value("rows", json::array()),
                                     req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        throw ValueError("Unknown tiles action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_set_language_parse(const char *store_path, const char *req_json,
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

        if (action == "atoms") {
            auto res = char_atoms(req.at("text").get<std::string>());
            if (!res) return 0;
            if (json_out) *json_out = dup_string(json(*res).dump());
            return 1;
        }
        if (action == "population") {
            std::set<std::string> ver;
            const auto &v = req.at("verified");
            if (v.is_object()) {
                for (auto &[k, val] : v.items()) {
                    if (!val.is_boolean() || val.get<bool>()) ver.insert(k);
                }
            } else if (v.is_array()) {
                for (const auto &x : v) ver.insert(x.get<std::string>());
            }
            auto hit = char_population(req.at("prompt").get<std::string>(), ver);
            if (!hit) return 0;
            json res = {{"start", hit->start},
                        {"end", hit->end},
                        {"members", hit->members},
                        {"kind", hit->kind}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "read") {
            auto hit = set_language_read(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "math_read") {
            auto hit = math_language_read(req.at("model"), req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }

        StoreGuard store(store_path);
        if (action == "lookup") {
            auto hit = set_language_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "math_lookup") {
            auto hit = math_language_lookup(store, req.at("prompt").get<std::string>());
            if (!hit) return 0;
            json res = {{"choices", hit->first.choices},
                        {"slots", hit->first.slots},
                        {"evidence", hit->second}};
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "teach") {
            json res = set_language_teach(store, req.value("rows", json::array()),
                                          req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "teach_system") {
            json res = set_language_teach_system(store, req.value("rows", json::array()),
                                                 req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "math_refresh") {
            json res = math_language_refresh(store, req.value("rows", json::array()),
                                             req.value("calibration", json::array()), tc);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "acquire_notation") {
            if (json_out) *json_out = dup_string(character_sets_acquire(store, tc).dump());
            return 1;
        }
        if (action == "arities") {
            if (json_out) *json_out = dup_string(character_sets_arities(store, tc).dump());
            return 1;
        }
        if (action == "coordinate_types") {
            if (json_out) *json_out = dup_string(character_sets_coordinate_types(store, tc).dump());
            return 1;
        }
        if (action == "typed_letters") {
            if (json_out) *json_out = dup_string(character_sets_typed_letters(store, tc).dump());
            return 1;
        }
        if (action == "number_systems") {
            if (json_out) *json_out = dup_string(character_sets_number_systems(store, tc).dump());
            return 1;
        }
        throw ValueError("Unknown set_language action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
