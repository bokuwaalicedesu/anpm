#include "science_internal.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace anpm::science_detail {

/* ============================================================================
 * 1. PART-QUANTITY BINDER, RUNTIME & TEACHING
 *    (moc_part_quantity.py, moc_part_quantity_runtime.py, moc_part_quantity_teaching.py)
 * ============================================================================ */

namespace part_qty {

constexpr size_t kMaxRequestChars = 4096;
const std::array<std::string, 3> kRoles = {"whole", "per_unit", "share"};

json part_quantity_contract() {
    return json{
        {"domain", "basic_math"},
        {"operation", "count_units_in_share"},
        {"policy", "grounded-part-quantity-v1"}
    };
}

const std::map<std::string, int> &numerals() {
    static const std::map<std::string, int> m = {
        {"one", 1}, {"two", 2}, {"three", 3}, {"four", 4}, {"five", 5},
        {"six", 6}, {"seven", 7}, {"eight", 8}, {"nine", 9}
    };
    return m;
}

const std::map<std::string, int> &divisors() {
    static const std::map<std::string, int> m = {
        {"half", 2}, {"halves", 2}, {"third", 3}, {"quarter", 4}, {"fourth", 4},
        {"fifth", 5}, {"sixth", 6}, {"eighth", 8}, {"tenth", 10}
    };
    return m;
}

const std::map<std::string, std::string> &food_head() {
    static const std::map<std::string, std::string> m = {
        {"cheesecake", "cake"}, {"cupcake", "cake"}, {"shortcake", "cake"}, {"poundcake", "cake"}
    };
    return m;
}

const std::map<std::string, std::string> &symbols_map() {
    static const std::map<std::string, std::string> m = {
        {"g", "gram"}, {"mg", "milligram"}, {"kg", "kilogram"},
        {"m", "meter"}, {"cm", "centimeter"}, {"mm", "millimeter"}, {"km", "kilometer"},
        {"l", "liter"}, {"L", "liter"}, {"ml", "milliliter"}, {"mL", "milliliter"},
        {"kcal", "kilocalorie"}
    };
    return m;
}

const std::map<std::string, std::string> &measures_map() {
    static const std::map<std::string, std::string> m = {
        {"calorie", "calorie"}, {"calories", "calorie"},
        {"kilocalorie", "kilocalorie"}, {"kilocalories", "kilocalorie"},
        {"gram", "gram"}, {"grams", "gram"},
        {"milligram", "milligram"}, {"milligrams", "milligram"},
        {"kilogram", "kilogram"}, {"kilograms", "kilogram"},
        {"liter", "liter"}, {"liters", "liter"}, {"litre", "liter"}, {"litres", "liter"},
        {"milliliter", "milliliter"}, {"milliliters", "milliliter"}, {"millilitre", "milliliter"}, {"millilitres", "milliliter"},
        {"meter", "meter"}, {"meters", "meter"}, {"metre", "meter"}, {"metres", "meter"},
        {"centimeter", "centimeter"}, {"centimeters", "centimeter"}, {"centimetre", "centimeter"}, {"centimetres", "centimeter"},
        {"millimeter", "millimeter"}, {"millimeters", "millimeter"}, {"millimetre", "millimeter"}, {"millimetres", "millimeter"},
        {"kilometer", "kilometer"}, {"kilometers", "kilometer"}, {"kilometre", "kilometer"}, {"kilometres", "kilometer"},
        {"dollar", "dollar"}, {"dollars", "dollar"}, {"cent", "cent"}, {"cents", "cent"}
    };
    return m;
}

const std::set<std::string> &pronouns() {
    static const std::set<std::string> s = {"he", "she", "they"};
    return s;
}

const std::set<std::string> &owners() {
    static const std::set<std::string> s = {"my", "our", "your", "his", "her", "their", "this", "that"};
    return s;
}

const std::set<std::string> &generic_refs() {
    static const std::set<std::string> s = {"it", "this", "that", "the whole", "the total"};
    return s;
}

bool has_disallowed(std::string_view prompt) {
    static const std::regex re(
        R"(\b(?:unless|instead|except|not|never|no|none|nobody|either|or|perhaps|maybe|)"
        R"(approximately|about|different|extra|additional|another|respectively|remaining|leftover|)"
        R"(yesterday|tomorrow|would have|at (?:least|most)|more than|less than)\b)",
        std::regex::icase);
    return std::regex_search(prompt.begin(), prompt.end(), re);
}

bool has_unsupported_entity(std::string_view label) {
    static const std::regex re(
        R"(\b(?:and|of|for|to|than|after|before|plus|minus|but|who|whose|is|are|were|was|has|have|had|)"
        R"(did|does|will|would|left|ate|eaten|used|took|that is|that was|both|other|unrelated|neither)\b)",
        std::regex::icase);
    return std::regex_search(label.begin(), label.end(), re);
}

Rat parse_fraction_literal(const std::string &literal) {
    std::string text = collapse_ws(replace_all(ascii_lower(literal), ",", ""));
    if (text.empty()) throw std::invalid_argument("Empty fraction");
    static const std::regex pct_re(R"(^([0-9.]+)\s*(?:%|percent|per cent)$)");
    std::smatch pm;
    if (std::regex_match(text, pm, pct_re)) {
        return Rat::parse(pm[1].str()) / Rat(100);
    }
    if (is_ascii_digit_ch(text[0])) {
        return Rat::parse(replace_all(text, " ", ""));
    }
    auto words = split_ws(replace_all(text, "-", " "));
    if (words.empty()) throw std::invalid_argument("Empty word fraction");
    std::string noun = words.back();
    int denom = 0;
    const auto &divs = divisors();
    if (auto it = divs.find(noun); it != divs.end()) denom = it->second;
    else {
        std::string trimmed = rstrip_chars(noun, "s");
        if (auto it2 = divs.find(trimmed); it2 != divs.end()) denom = it2->second;
    }
    if (denom == 0) throw std::invalid_argument("Unknown fraction denominator");
    if (words.size() == 1 && !noun.empty() && noun.back() == 's') {
        throw std::invalid_argument("Missing fraction numerator");
    }
    int num = 1;
    if (words.size() > 1) {
        if (auto it = numerals().find(words[0]); it != numerals().end()) num = it->second;
    }
    return Rat(num, denom);
}

std::pair<std::string, std::string> normalized_entity(const std::string &text) {
    static const std::set<std::string> kLead1 = {
        "a", "an", "one", "the", "every", "each", "whole", "entire", "full", "complete", "same"
    };
    static const std::set<std::string> kLead2 = {
        "whole", "entire", "full", "complete", "same"
    };
    auto words = split_ws(ascii_lower(text));
    size_t idx = 0;
    while (idx < words.size() && kLead1.count(words[idx])) ++idx;
    std::string owner;
    if (idx < words.size() && owners().count(words[idx])) {
        owner = words[idx++];
    }
    while (idx < words.size() && kLead2.count(words[idx])) ++idx;
    std::vector<std::string> rest(words.begin() + static_cast<std::ptrdiff_t>(idx), words.end());
    return {owner, join_vec(rest, " ")};
}

std::optional<std::string> resolve_referent(const std::vector<std::string> &labels) {
    for (const auto &l : labels) {
        if (has_unsupported_entity(l)) return std::nullopt;
    }
    std::set<std::string> owner_set;
    std::set<std::string> names;
    for (const auto &l : labels) {
        auto [ow, nm] = normalized_entity(l);
        if (!ow.empty()) owner_set.insert(ow);
        if (!nm.empty()) names.insert(nm);
    }
    if (owner_set.size() > 1) return std::nullopt;
    if (names.empty()) return std::string("");
    if (names.size() == 1) return *names.begin();
    std::vector<std::string> possible;
    for (const auto &nm : names) {
        auto it = food_head().find(nm);
        if (it != food_head().end() && names == std::set<std::string>{nm, it->second}) {
            possible.push_back(nm);
        }
    }
    if (possible.size() == 1) return possible[0];
    return std::nullopt;
}

bool is_title_word(std::string_view s) {
    if (s.empty()) return false;
    bool seen_cased = false;
    bool prev_cased = false;
    for (char c : s) {
        if (c >= 'A' && c <= 'Z') {
            if (prev_cased) return false;
            seen_cased = true;
            prev_cased = true;
        } else if (c >= 'a' && c <= 'z') {
            if (!prev_cased) return false;
            seen_cased = true;
            prev_cased = true;
        } else {
            prev_cased = false;
        }
    }
    return seen_cased;
}

bool compatible_actor(const std::string &observed, const std::string &requested) {
    if (requested.empty() || ascii_lower(observed) == requested) return true;
    static const std::set<std::string> kBad = {
        "he", "she", "they", "it", "i", "we", "you", "one", "everyone", "someone", "somebody"
    };
    return pronouns().count(requested) > 0 && is_title_word(observed) && !kBad.count(ascii_lower(observed));
}

bool compatible_action(const std::string &source, const std::string &request) {
    if (request.empty()) return true;
    static const std::vector<std::set<std::string>> kGroups = {
        {"eat", "eats", "ate", "eaten", "finished"},
        {"drink", "drinks", "drank", "drunk"},
        {"use", "uses", "used"},
        {"take", "takes", "took", "taken"},
        {"consume", "consumes", "consumed"}
    };
    auto sw = split_ws(ascii_lower(source));
    auto rw = split_ws(ascii_lower(request));
    if (sw.empty() || rw.empty()) return false;
    const std::string &obs = sw[0];
    const std::string &req = rw[0];
    for (const auto &g : kGroups) {
        if (g.count(obs) && g.count(req)) return true;
    }
    bool obs_food = kGroups[0].count(obs) || kGroups[1].count(obs) || kGroups[4].count(obs);
    bool req_food = kGroups[0].count(req) || kGroups[1].count(req) || kGroups[4].count(req);
    return obs_food && req_food && (kGroups[4].count(obs) || kGroups[4].count(req));
}

struct ScopeRelation {
    std::string container;
    std::string contents;
    std::string count_unit;
    std::string reference;
    std::pair<size_t, size_t> reference_span{0, 0};
    std::pair<size_t, size_t> whole_span{0, 0};
    std::pair<size_t, size_t> unit_span{0, 0};

    json contract() const {
        return json{
            {"domain", "quantity_reference"},
            {"operation", "resolve_selected_whole"},
            {"policy", "teacher-grounded-v1"},
            {"container", container},
            {"contents", contents},
            {"count_unit", count_unit},
            {"reference", reference}
        };
    }

    json model_fields() const {
        return json{
            {"container", container},
            {"contents", contents},
            {"count_unit", count_unit},
            {"reference", reference}
        };
    }

    bool operator==(const ScopeRelation &o) const {
        return container == o.container && contents == o.contents &&
               count_unit == o.count_unit && reference == o.reference &&
               reference_span == o.reference_span && whole_span == o.whole_span &&
               unit_span == o.unit_span;
    }
};

struct Mention {
    std::string label;
    std::pair<size_t, size_t> span{0, 0};
    bool has_span = false;
};

std::optional<ScopeRelation> find_scope_relation(const std::map<std::string, Mention> &mentions,
                                                 const std::string &unit,
                                                 std::pair<size_t, size_t> unit_span) {
    if (!mentions.count("whole") || !mentions.count("share")) return std::nullopt;
    std::map<std::string, std::pair<std::string, std::string>> names;
    std::set<std::string> owner_set;
    for (const auto &[role, men] : mentions) {
        auto nm = normalized_entity(men.label);
        if (!nm.first.empty()) owner_set.insert(nm.first);
        names[role] = nm;
    }
    if (owner_set.size() > 1) return std::nullopt;
    static const std::regex indef_re(R"(^(?:a|an|some|each|every|one|any)\s)", std::regex::icase);
    if (std::regex_search(mentions.at("share").label, indef_re)) return std::nullopt;

    static const std::set<std::string> kPoss = {"my", "our", "your", "his", "her", "their"};
    for (const char *role : {"share", "per_unit", "question"}) {
        if (names.count(role) && kPoss.count(names[role].first) && names[role].first != names["whole"].first) {
            return std::nullopt;
        }
    }
    const std::string &whole = names["whole"].second;
    std::string container, contents;
    static const std::regex of_re(R"(^([a-z]{1,35}) of ([a-z]{1,35})$)", std::regex::icase);
    static const std::regex cmp_re(R"(^([a-z]{1,35}) ([a-z]{1,35})$)", std::regex::icase);
    std::smatch m;
    if (std::regex_match(whole, m, of_re)) {
        container = m[1].str();
        contents = m[2].str();
    } else if (std::regex_match(whole, m, cmp_re)) {
        contents = m[1].str();
        container = m[2].str();
    } else {
        return std::nullopt;
    }
    if (has_unsupported_entity(container) || has_unsupported_entity(contents) ||
        generic_refs().count(container) || generic_refs().count(contents)) {
        return std::nullopt;
    }
    if (container != unit_forms(container).first) return std::nullopt;
    std::string contents_spelling = contents;
    contents = unit_forms(contents).first;
    if (container == contents) return std::nullopt;

    const std::string &ref = names["share"].second;
    if (ref.empty() || ref.size() > 35 || !is_all_ascii_alpha(ref)) return std::nullopt;
    std::string norm_ref = unit_forms(ref).first;
    std::string reference;
    if (ref == container) reference = "container";
    else if (norm_ref == contents && ref == contents_spelling) reference = "contents";
    else return std::nullopt;

    for (const char *role : {"per_unit", "question"}) {
        if (names.count(role) && names[role].second != whole && names[role].second != ref) {
            return std::nullopt;
        }
    }
    return ScopeRelation{
        container, contents, unit, reference,
        mentions.at("share").span, mentions.at("whole").span, unit_span
    };
}

struct PartQuantity {
    Rat whole;
    Rat per_unit;
    Rat share;
    std::string unit;
    std::string measure;
    std::string entity;
    std::string source;
    std::array<std::pair<size_t, size_t>, 3> spans;
    bool inherited_measure = false;
    std::optional<ScopeRelation> scope;

    Rat input_by_name(const std::string &name) const {
        if (name == "whole") return whole;
        if (name == "per_unit") return per_unit;
        if (name == "share") return share;
        throw std::invalid_argument("Unknown role: " + name);
    }

    json bindings() const {
        json b = {
            {"inputs", {{"whole", whole.to_string()}, {"per_unit", per_unit.to_string()}, {"share", share.to_string()}}},
            {"count_unit", unit},
            {"measure", measure},
            {"entity", entity},
            {"per_unit_measure_source", inherited_measure ? "parallel whole predicate" : "explicit"},
            {"source_spans", {
                {"whole", json::array({spans[0].first, spans[0].second})},
                {"per_unit", json::array({spans[1].first, spans[1].second})},
                {"share", json::array({spans[2].first, spans[2].second})}
            }}
        };
        if (scope) b["scope_relation"] = scope->model_fields();
        return b;
    }

    std::string changed_prompt(const Rat &w, const Rat &pu, const Rat &sh) const {
        std::array<Rat, 3> vals = {w, pu, sh};
        struct Edit { size_t start; size_t end; std::string lit; };
        std::vector<Edit> edits;
        for (int pos = 0; pos < 3; ++pos) {
            if (pos < 2 && !vals[pos].is_int()) {
                throw std::invalid_argument("Changed measurement probes require integral source quantities.");
            }
            std::string lit = vals[pos].to_string();
            if (pos == 2 && vals[pos].is_int()) {
                lit = i128_to_string(vals[pos].num * 100) + "%";
            }
            edits.push_back({spans[pos].first, spans[pos].second, lit});
        }
        std::sort(edits.begin(), edits.end(), [](const Edit &a, const Edit &b) {
            return a.start > b.start;
        });
        std::string res = source;
        for (const auto &e : edits) {
            res.replace(e.start, e.end - e.start, e.lit);
        }
        return res;
    }

    std::string format_answer(const Rat &n) const {
        if (n > Rat(0) && n < Rat(1)) {
            char f = unit.empty() ? 'x' : unit[0];
            std::string art = (f == 'a' || f == 'e' || f == 'i' || f == 'o' || f == 'u') ? "an" : "a";
            return n.to_string() + " of " + art + " " + unit + ".";
        }
        auto forms = unit_forms(unit);
        return n.to_string() + " " + (n != Rat(1) ? forms.second : forms.first) + ".";
    }

    bool operator==(const PartQuantity &o) const {
        return whole == o.whole && per_unit == o.per_unit && share == o.share &&
               unit == o.unit && measure == o.measure && entity == o.entity &&
               source == o.source && spans == o.spans &&
               inherited_measure == o.inherited_measure && scope == o.scope;
    }
};

std::vector<std::pair<size_t, std::string>> split_clauses(std::string_view text) {
    // Exact port of CLAUSE_BREAK = (?<!\d),|,(?!\d)|\.(?!\d)|[;:?!\n]+|\s+(?:and|with|if)\s+
    struct Sep { size_t start; size_t end; };
    std::vector<Sep> seps;
    size_t i = 0;
    while (i < text.size()) {
        char c = text[i];
        if (c == ',') {
            bool prev_d = (i > 0 && is_ascii_digit_ch(text[i - 1]));
            bool next_d = (i + 1 < text.size() && is_ascii_digit_ch(text[i + 1]));
            if (!prev_d || !next_d) {
                seps.push_back({i, i + 1});
            }
            ++i;
        } else if (c == '.') {
            bool next_d = (i + 1 < text.size() && is_ascii_digit_ch(text[i + 1]));
            if (!next_d) seps.push_back({i, i + 1});
            ++i;
        } else if (c == ';' || c == ':' || c == '?' || c == '!' || c == '\n') {
            size_t j = i;
            while (j < text.size() && (text[j] == ';' || text[j] == ':' ||
                                       text[j] == '?' || text[j] == '!' || text[j] == '\n')) ++j;
            seps.push_back({i, j});
            i = j;
        } else if (is_ascii_space_ch(c)) {
            size_t j = i;
            while (j < text.size() && is_ascii_space_ch(text[j])) ++j;
            // Check and/with/if followed by whitespace
            bool matched_kw = false;
            for (std::string_view kw : {"and", "with", "if"}) {
                if (j + kw.size() < text.size() &&
                    starts_with_icase(text.substr(j), kw) &&
                    is_ascii_space_ch(text[j + kw.size()])) {
                    size_t k = j + kw.size();
                    while (k < text.size() && is_ascii_space_ch(text[k])) ++k;
                    seps.push_back({i, k});
                    i = k;
                    matched_kw = true;
                    break;
                }
            }
            if (!matched_kw) i = j;
        } else {
            ++i;
        }
    }
    seps.push_back({text.size(), text.size()});

    static const std::regex leader_re(R"(^\s*(?:(?:if|and|then|so|given that)\s+)?)", std::regex::icase);
    std::vector<std::pair<size_t, std::string>> out;
    size_t start = 0;
    for (const auto &sep : seps) {
        std::string val(text.substr(start, sep.start - start));
        std::smatch lm;
        size_t l_end = 0;
        if (std::regex_search(val, lm, leader_re)) l_end = static_cast<size_t>(lm.length());
        std::string trimmed = rtrim_ws(std::string_view(val).substr(l_end));
        if (!trimmed.empty()) {
            out.emplace_back(start + l_end, std::move(trimmed));
        }
        start = sep.end;
    }
    return out;
}

std::string space_to_ws(const std::string &pat) {
    return replace_all(pat, " ", R"(\s+)");
}

struct QuestionMatch {
    std::string count;
    size_t count_start = 0;
    std::string entity;
    std::string actor;
    std::string action;
};

std::optional<QuestionMatch> match_question(const std::string &text) {
    static const std::string kWord = "[a-z]{1,35}";
    static const std::string kEntity = "((?:[a-z]{1,35} ){0,4}[a-z]{1,35})";
    static const std::string kAction = "(ate|eats?|eaten|consumed?|consumes|used?|uses|took|takes?|taken|drank|drinks?|drunk|finished eating)";
    static const std::string kPassive = "(eaten|consumed|used|taken|drunk)";
    static const std::string kParts = "(" + kWord + ")(?: of " + kEntity + ")?";

    // Pattern 1: how many PARTS (did|does|do|has|have) ACTOR ACTION
    {
        static const std::regex r1("^" + space_to_ws("how many " + kParts + " (?:did|does|do|has|have) (" + kWord + ") " + kAction) + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(text, m, r1)) {
            return QuestionMatch{m[1].str(), static_cast<size_t>(m.position(1)),
                                 m[2].matched ? m[2].str() : "", m[3].str(), m[4].str()};
        }
    }
    // Pattern 2: how many PARTS (is/was/were/would that/this/it (be)? | (were|are) PASSIVE)
    {
        static const std::regex r2("^" + space_to_ws("how many " + kParts + " (?:(?:is|was|were|would) (?:that|this|it)(?: be)?|(?:were|are) " + kPassive + ")") + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(text, m, r2)) {
            return QuestionMatch{m[1].str(), static_cast<size_t>(m.position(1)),
                                 m[2].matched ? m[2].str() : "", "", m[3].matched ? m[3].str() : ""};
        }
    }
    // Pattern 3: how many PARTS (does|did) (this|that) (represent|equal|amount to)
    {
        static const std::regex r3("^" + space_to_ws("how many " + kParts + " (?:does|did) (?:this|that) (?:represent|equal|amount to)") + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(text, m, r3)) {
            return QuestionMatch{m[1].str(), static_cast<size_t>(m.position(1)),
                                 m[2].matched ? m[2].str() : "", "", ""};
        }
    }
    // Pattern 4: how many PARTS (is|was|were) that (equivalent|equal) to
    {
        static const std::regex r4("^" + space_to_ws("how many " + kParts + " (?:is|was|were) that (?:equivalent|equal) to") + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(text, m, r4)) {
            return QuestionMatch{m[1].str(), static_cast<size_t>(m.position(1)),
                                 m[2].matched ? m[2].str() : "", "", ""};
        }
    }
    // Pattern 5: (what is|find|calculate) the number of PARTS PASSIVE
    {
        static const std::regex r5("^" + space_to_ws("(?:what is|find|calculate) the number of " + kParts + " " + kPassive) + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(text, m, r5)) {
            return QuestionMatch{m[1].str(), static_cast<size_t>(m.position(1)),
                                 m[2].matched ? m[2].str() : "", "", m[3].str()};
        }
    }
    // Pattern 6: how many PARTS
    {
        static const std::regex r6("^" + space_to_ws("how many " + kParts) + "$", std::regex::icase);
        std::smatch m;
        if (std::regex_match(text, m, r6)) {
            return QuestionMatch{m[1].str(), static_cast<size_t>(m.position(1)),
                                 m[2].matched ? m[2].str() : "", "", ""};
        }
    }
    return std::nullopt;
}

struct ClauseMatch {
    std::string role;
    std::string number;
    size_t num_start = 0;
    size_t num_end = 0;
    std::string measure;
    std::string predicate;
    std::string entity;
    size_t ent_start = 0;
    size_t ent_end = 0;
    std::string actor;
    std::string action;
};

std::optional<ClauseMatch> match_amount(const std::string &text,
                                        const std::pair<std::string, std::string> &forms) {
    static const std::string kWord = "[a-z]{1,35}";
    static const std::string kNumber = R"((?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,9})(?:\.[0-9]{1,4})?)";
    static const std::string kMeasure = "(" + kNumber + R"()\s*-?\s*()" + kWord + ")";
    static const std::string kWhole = "((?:[a-z]{1,35} ){0,4}[a-z]{1,35})";
    static const std::string kHas = "(has|had|contains?|contained|provides?|supplies|supplied|holds?|held|weighs?|weighed|totals?|totaled|is|was|comes to)";
    static const std::string kTotal = "(?: in (?:all|total)| altogether| total| overall)?";
    std::string count = "(?:" + forms.first + "|" + forms.second + ")";

    auto make_res = [](const std::string &role, const std::smatch &m,
                       int g_num, int g_meas, int g_pred, int g_ent) {
        ClauseMatch cm;
        cm.role = role;
        cm.number = m[g_num].str();
        cm.num_start = static_cast<size_t>(m.position(g_num));
        cm.num_end = cm.num_start + static_cast<size_t>(m.length(g_num));
        if (g_meas > 0 && m[g_meas].matched) cm.measure = m[g_meas].str();
        if (g_pred > 0 && m[g_pred].matched) cm.predicate = ascii_lower(m[g_pred].str());
        if (g_ent > 0 && m[g_ent].matched) {
            cm.entity = m[g_ent].str();
            cm.ent_start = static_cast<size_t>(m.position(g_ent));
            cm.ent_end = cm.ent_start + static_cast<size_t>(m.length(g_ent));
        }
        return cm;
    };

    std::smatch m;
    // per 1: (each|every|one|a|per) count (of WHOLE)? HAS MEASURE TOTAL
    {
        std::regex r("^" + space_to_ws("(?:each|every|one|a|per) " + count + "(?: of " + kWhole + ")? " + kHas + " " + kMeasure + kTotal) + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 3, 4, 2, 1);
    }
    // per 2: MEASURE (in|for|per|to) (each |every |one |a )?count (of WHOLE)?
    {
        std::regex r("^" + space_to_ws(kMeasure + " (?:in|for|per|to) (?:each |every |one |a )?" + count + "(?: of " + kWhole + ")?") + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 1, 2, 0, 3);
    }
    // per 3: (there (are|is) |at )MEASURE (in|per|for) (each |a |one )?count (of WHOLE)?
    {
        std::regex r("^" + space_to_ws("(?:there (?:are|is) |at )" + kMeasure + " (?:in|per|for) (?:each |a |one )?" + count + "(?: of " + kWhole + ")?") + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 1, 2, 0, 3);
    }
    // per 4: MEASURE (a|each) count
    {
        std::regex r("^" + space_to_ws(kMeasure + " (?:a|each) " + count) + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 1, 2, 0, 0);
    }
    // per 5: (each|a|one) count (accounts for|contributes) MEASURE
    {
        std::regex r("^" + space_to_ws("(?:each|a|one) " + count + " (?:accounts for|contributes) " + kMeasure) + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 1, 2, 0, 0);
    }
    // per 6: (each|one) count MEASURE
    {
        std::regex r("^" + space_to_ws("(?:each|one) " + count + " " + kMeasure) + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 1, 2, 0, 0);
    }
    // per 7 (bare): (each|every|one|a) count (of WHOLE)? HAS NUMBER
    {
        std::regex r("^" + space_to_ws("(?:each|every|one|a) " + count + "(?: of " + kWhole + ")? " + kHas + " (" + kNumber + ")") + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("per_unit", m, 3, 0, 2, 1);
    }
    // whole 1: WHOLE HAS (a total of )?MEASURE TOTAL
    {
        static const std::regex r("^" + space_to_ws(kWhole + " " + kHas + " (?:a total of )?" + kMeasure + kTotal) + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("whole", m, 3, 4, 2, 1);
    }
    // whole 2: (there (are|is|were|was) )?(a total of )?MEASURE (in|per) WHOLE TOTAL
    {
        static const std::regex r("^" + space_to_ws("(?:there (?:are|is|were|was) )?(?:a total of )?" + kMeasure + " (?:in|per) " + kWhole + kTotal) + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) return make_res("whole", m, 1, 2, 0, 3);
    }
    return std::nullopt;
}

std::optional<ClauseMatch> match_share(const std::string &text) {
    static const std::string kWord = "[a-z]{1,35}";
    static const std::string kNumber = R"((?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,9})(?:\.[0-9]{1,4})?)";
    static const std::string kWordShare = R"((?:(?:a|an|one|two|three|four|five|six|seven|eight|nine)(?:\s+|-))?(?:half|halves|thirds?|quarters?|fourths?|fifths?|sixths?|eighths?|tenths?))";
    static const std::string kShare = "(" + kNumber + R"(\s*(?:%|percent|per cent)|[0-9]{1,4}\s*/\s*[0-9]{1,4}|0\.[0-9]{1,4}|)" + kWordShare + ")";
    static const std::string kEntity = "((?:[a-z]{1,35} ){0,4}[a-z]{1,35})";
    static const std::string kAction = "(ate|eats?|eaten|consumed?|consumes|used?|uses|took|takes?|taken|drank|drinks?|drunk|finished eating)";
    static const std::string kPassive = "(eaten|consumed|used|taken|drunk)";

    std::smatch m;
    // Active: ACTOR ACTION (exactly )?SHARE ((of)? ENTITY)?
    {
        static const std::regex r("^" + space_to_ws("(" + kWord + ") " + kAction + " (?:exactly )?" + kShare + "(?:(?: of)? " + kEntity + ")?") + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) {
            ClauseMatch cm;
            cm.role = "share";
            cm.actor = m[1].str();
            cm.action = m[2].str();
            cm.number = m[3].str();
            cm.num_start = static_cast<size_t>(m.position(3));
            cm.num_end = cm.num_start + static_cast<size_t>(m.length(3));
            if (m[4].matched) {
                cm.entity = m[4].str();
                cm.ent_start = static_cast<size_t>(m.position(4));
                cm.ent_end = cm.ent_start + static_cast<size_t>(m.length(4));
            }
            return cm;
        }
    }
    // Passive: SHARE (of )?ENTITY (was|is) PASSIVE (by ACTOR)?
    {
        static const std::regex r("^" + space_to_ws(kShare + " (?:of )?" + kEntity + " (?:was|is) " + kPassive + "(?: by (" + kWord + "))?") + "$", std::regex::icase);
        if (std::regex_match(text, m, r)) {
            ClauseMatch cm;
            cm.role = "share";
            cm.number = m[1].str();
            cm.num_start = static_cast<size_t>(m.position(1));
            cm.num_end = cm.num_start + static_cast<size_t>(m.length(1));
            cm.entity = m[2].str();
            cm.ent_start = static_cast<size_t>(m.position(2));
            cm.ent_end = cm.ent_start + static_cast<size_t>(m.length(2));
            cm.action = m[3].str();
            if (m[4].matched) cm.actor = m[4].str();
            return cm;
        }
    }
    return std::nullopt;
}

std::optional<PartQuantity> inspect_binding(const std::string &prompt) {
    if (prompt.empty() || prompt.size() > kMaxRequestChars || has_disallowed(prompt)) return std::nullopt;
    auto clauses = split_clauses(prompt);
    if (clauses.size() != 4) return std::nullopt;
    int q_idx = -1;
    std::optional<QuestionMatch> qm;
    for (int i = 0; i < 4; ++i) {
        if (auto q = match_question(clauses[i].second)) {
            if (q_idx >= 0) return std::nullopt;
            q_idx = i;
            qm = std::move(q);
        }
    }
    if (!qm) return std::nullopt;
    std::string unit = ascii_lower(qm->count);
    auto forms = unit_forms(unit);
    std::string requested_actor = ascii_lower(qm->actor);
    std::map<std::string, Mention> mentions;
    std::map<std::string, std::pair<Rat, std::pair<size_t, size_t>>> amounts;
    std::map<std::string, std::string> units;
    std::map<std::string, std::string> predicates;

    for (int i = 0; i < 4; ++i) {
        if (i == q_idx) continue;
        size_t offset = clauses[i].first;
        const std::string &text = clauses[i].second;
        auto cm = match_amount(text, forms);
        if (cm) {
            if (!cm->measure.empty()) {
                std::string raw_u = cm->measure;
                if (auto it = symbols_map().find(raw_u); it != symbols_map().end()) {
                    units[cm->role] = it->second;
                } else if (auto it2 = measures_map().find(raw_u); it2 != measures_map().end()) {
                    units[cm->role] = it2->second;
                } else {
                    units[cm->role] = raw_u;
                }
            }
            predicates[cm->role] = cm->predicate;
        } else {
            cm = match_share(text);
            if (!cm) return std::nullopt;
            if (!requested_actor.empty() && (cm->actor.empty() || !compatible_actor(cm->actor, requested_actor))) {
                return std::nullopt;
            }
            if (!compatible_action(cm->action, qm->action)) return std::nullopt;
        }
        if (amounts.count(cm->role)) return std::nullopt;
        if (!cm->entity.empty() && !generic_refs().count(ascii_lower(cm->entity))) {
            mentions[cm->role] = {cm->entity, {offset + cm->ent_start, offset + cm->ent_end}, true};
        }
        Rat val;
        try {
            val = parse_fraction_literal(cm->number);
        } catch (...) {
            return std::nullopt;
        }
        amounts[cm->role] = {val, {offset + cm->num_start, offset + cm->num_end}};
    }
    if (amounts.size() != 3 || !units.count("whole")) return std::nullopt;
    std::set<std::string> uniq_units;
    for (const auto &[_, u] : units) uniq_units.insert(u);
    if (uniq_units.size() != 1) return std::nullopt;

    bool inherited = !units.count("per_unit");
    if (inherited && (predicates["whole"].empty() || predicates["whole"] != predicates["per_unit"])) {
        return std::nullopt;
    }
    if (!qm->entity.empty()) {
        if (mentions.empty()) return std::nullopt;
        mentions["question"] = {qm->entity, {0, 0}, false};
    }
    std::vector<std::string> m_labels;
    for (const auto &[_, men] : mentions) m_labels.push_back(men.label);
    auto entity_opt = resolve_referent(m_labels);
    std::optional<ScopeRelation> scope;
    std::string entity;
    if (!entity_opt) {
        size_t u_start = clauses[q_idx].first + qm->count_start;
        scope = find_scope_relation(mentions, forms.first, {u_start, u_start + qm->count.size()});
        if (!scope) return std::nullopt;
        entity = scope->container + " of " + scope->contents;
    } else {
        entity = *entity_opt;
    }
    if (units["whole"] == forms.first || units["whole"] == forms.second) return std::nullopt;
    const Rat &v_whole = amounts["whole"].first;
    const Rat &v_pu = amounts["per_unit"].first;
    const Rat &v_sh = amounts["share"].first;
    if (v_whole <= Rat(0) || v_pu <= Rat(0) || v_sh < Rat(0) || v_sh > Rat(1)) return std::nullopt;

    return PartQuantity{
        v_whole, v_pu, v_sh, forms.first, units["whole"], entity, prompt,
        {amounts["whole"].second, amounts["per_unit"].second, amounts["share"].second},
        inherited, scope
    };
}

std::optional<PartQuantity> bind(const std::string &prompt, StoreHandle *store) {
    auto frame = inspect_binding(prompt);
    if (!frame || !frame->scope) return frame;
    if (!store) return std::nullopt;
    auto rec = store->lookup_execution(frame->scope->contract());
    if (rec && rec->value("program", json()) == json::array({"resolve_selected_whole"})) {
        return frame;
    }
    return std::nullopt;
}

/* --- Expression DAG compiler, prover & evaluator --- */

struct ExprNode {
    std::string op; // "whole", "per_unit", "share", "multiply", "divide"
    std::unique_ptr<ExprNode> left;
    std::unique_ptr<ExprNode> right;
    std::string key() const {
        if (!left) return op;
        return "(" + op + "," + left->key() + "," + right->key() + ")";
    }
};

struct ExprParser {
    std::string s;
    size_t pos = 0;

    void skip_ws() { while (pos < s.size() && is_ascii_space_ch(s[pos])) ++pos; }

    std::unique_ptr<ExprNode> parse_expr() {
        auto node = parse_factor();
        while (true) {
            skip_ws();
            if (pos < s.size() && (s[pos] == '*' || s[pos] == '/')) {
                char op = s[pos++];
                if (op == '*' && pos < s.size() && s[pos] == '*') {
                    throw std::invalid_argument("Unbound operand or unsupported operator in teacher expression.");
                }
                auto rhs = parse_factor();
                auto parent = std::make_unique<ExprNode>();
                parent->op = (op == '*') ? "multiply" : "divide";
                parent->left = std::move(node);
                parent->right = std::move(rhs);
                node = std::move(parent);
            } else {
                break;
            }
        }
        return node;
    }

    std::unique_ptr<ExprNode> parse_factor() {
        skip_ws();
        if (pos >= s.size()) throw std::invalid_argument("The teacher expression is not valid arithmetic.");
        if (s[pos] == '(') {
            ++pos;
            auto inner = parse_expr();
            skip_ws();
            if (pos >= s.size() || s[pos] != ')') {
                throw std::invalid_argument("The teacher expression is not valid arithmetic.");
            }
            ++pos;
            return inner;
        }
        if (is_ascii_alpha_ch(s[pos]) || s[pos] == '_') {
            size_t st = pos;
            while (pos < s.size() && is_ascii_word_ch(s[pos])) ++pos;
            std::string id = s.substr(st, pos - st);
            skip_ws();
            if (pos < s.size() && s[pos] == '(') {
                throw std::invalid_argument("Unbound operand or unsupported operator in teacher expression.");
            }
            if (id != "whole" && id != "per_unit" && id != "share") {
                throw std::invalid_argument("Unbound operand or unsupported operator in teacher expression.");
            }
            auto leaf = std::make_unique<ExprNode>();
            leaf->op = id;
            return leaf;
        }
        throw std::invalid_argument("Unbound operand or unsupported operator in teacher expression.");
    }
};

void prove_graph(const json &graph) {
    if (!graph.is_object() || graph.value("schema", "") != "anpm.expression-dag.v1" ||
        !graph.contains("nodes") || !graph["nodes"].is_array() ||
        graph["nodes"].size() != 5 || graph.value("output", -1) != 4) {
        throw std::invalid_argument("Expected three bound quantities and two binary operations.");
    }
    std::vector<std::array<int, 3>> powers;
    for (int i = 0; i < 5; ++i) {
        const auto &node = graph["nodes"][i];
        std::string op = node.at("op").get<std::string>();
        const auto &refs = node.at("inputs");
        if ((op == "whole" || op == "per_unit" || op == "share") && refs.empty()) {
            powers.push_back({op == "whole" ? 1 : 0, op == "per_unit" ? 1 : 0, op == "share" ? 1 : 0});
        } else if ((op == "multiply" || op == "divide") && refs.size() == 2) {
            if (!refs[0].is_number_integer() || !refs[1].is_number_integer()) {
                throw std::invalid_argument("Invalid operand order.");
            }
            int r0 = refs[0].get<int>();
            int r1 = refs[1].get<int>();
            if (r0 < 0 || r0 >= i || r1 < 0 || r1 >= i) throw std::invalid_argument("Invalid operand order.");
            auto a = powers[r0];
            auto b = powers[r1];
            if (op == "divide" && b[2] != 0) {
                throw std::invalid_argument("The expression is undefined at zero share.");
            }
            int sign = (op == "multiply") ? 1 : -1;
            powers.push_back({a[0] + sign * b[0], a[1] + sign * b[1], a[2] + sign * b[2]});
        } else {
            throw std::invalid_argument("Invalid quantity node.");
        }
    }
    if (powers.back() != std::array<int, 3>{1, -1, 1}) {
        throw std::invalid_argument("The expression has the wrong dependence on the measured quantities.");
    }
}

json expression_graph(const std::string &expression) {
    if (expression.empty() || expression.size() > 96) {
        throw std::invalid_argument("Missing or oversized teacher expression.");
    }
    ExprParser p{trim_ws(expression), 0};
    auto root = p.parse_expr();
    p.skip_ws();
    if (p.pos != p.s.size()) {
        throw std::invalid_argument("Unbound operand or unsupported operator in teacher expression.");
    }
    std::map<std::string, int> leaf_counts;
    json nodes = json::array();
    std::map<std::string, int> index;
    std::function<int(const ExprNode &)> pack_node = [&](const ExprNode &n) -> int {
        if (!n.left) leaf_counts[n.op]++;
        std::string k = n.key();
        if (auto it = index.find(k); it != index.end()) return it->second;
        json inputs = json::array();
        if (n.left) {
            inputs.push_back(pack_node(*n.left));
            inputs.push_back(pack_node(*n.right));
        }
        int id = static_cast<int>(nodes.size());
        nodes.push_back({{"op", n.op}, {"inputs", inputs}});
        index[k] = id;
        return id;
    };
    int out_id = pack_node(*root);
    if (leaf_counts.size() != 3 || leaf_counts["whole"] != 1 ||
        leaf_counts["per_unit"] != 1 || leaf_counts["share"] != 1) {
        throw std::invalid_argument("Each independently bound role must occur exactly once.");
    }
    json graph = {{"schema", "anpm.expression-dag.v1"}, {"nodes", nodes}, {"output", out_id}};
    prove_graph(graph);
    return graph;
}

std::pair<Rat, json> evaluate_graph(const json &graph, const PartQuantity &binding) {
    prove_graph(graph);
    std::vector<Rat> vals;
    json events = json::array();
    for (int i = 0; i < 5; ++i) {
        const auto &node = graph["nodes"][i];
        std::string op = node.at("op").get<std::string>();
        const auto &refs = node.at("inputs");
        json in_vals = json::array();
        Rat val;
        if (op == "whole" || op == "per_unit" || op == "share") {
            val = binding.input_by_name(op);
        } else {
            Rat a = vals[refs[0].get<int>()];
            Rat b = vals[refs[1].get<int>()];
            in_vals.push_back(a.to_string());
            in_vals.push_back(b.to_string());
            val = (op == "multiply") ? (a * b) : (a / b);
        }
        vals.push_back(val);
        events.push_back({
            {"node", i}, {"operation", op}, {"operand_nodes", refs},
            {"input_value", in_vals}, {"output_value", val.to_string()}
        });
    }
    return {vals.back(), events};
}

Rat oracle(const PartQuantity &b) {
    if (b.whole <= Rat(0) || b.per_unit <= Rat(0) || b.share < Rat(0) || b.share > Rat(1)) {
        throw std::invalid_argument("Measurements must be positive and share must be in [0, 1].");
    }
    return (b.share * b.whole) / b.per_unit;
}

std::string strip_digit_grouping(const std::string &s) {
    // Strip commas inside thousands-grouped numbers (?<![0-9,])[0-9]{1,3}(?:,[0-9]{3})+(?![0-9,])
    static const std::regex grp_re(R"([0-9]{1,3}(?:,[0-9]{3})+)");
    std::string out;
    size_t last = 0;
    for (auto it = std::sregex_iterator(s.begin(), s.end(), grp_re); it != std::sregex_iterator(); ++it) {
        size_t st = static_cast<size_t>(it->position());
        size_t en = st + static_cast<size_t>(it->length());
        bool prev_bad = (st > 0 && (is_ascii_digit_ch(s[st - 1]) || s[st - 1] == ','));
        bool next_bad = (en < s.size() && (is_ascii_digit_ch(s[en]) || s[en] == ','));
        if (!prev_bad && !next_bad) {
            out.append(s.substr(last, st - last));
            out.append(replace_all(it->str(), ",", ""));
            last = en;
        }
    }
    out.append(s.substr(last));
    return out;
}

void check_visible_claim(const std::string &answer, const std::string &unit,
                         const Rat &expected, const std::optional<Rat> &full_count = std::nullopt) {
    auto forms = unit_forms(unit);
    std::vector<std::string> ulist = {forms.first, forms.second};
    std::sort(ulist.begin(), ulist.end(), [](const std::string &a, const std::string &b) {
        return a.size() > b.size();
    });
    if (ulist[0] == ulist[1]) ulist.pop_back();
    std::string names = "(?:" + join_vec(ulist, "|") + ")";
    std::string cleaned = trim_ws(normalize_smart_quotes(replace_all(replace_all(answer, "**", ""), "__", "")));
    cleaned = strip_digit_grouping(cleaned);

    // Helper: scan numbers matching (?<![\d.,/−-])(\d{1,14}(?:\.\d{1,8}|/\d{1,8})?)
    auto prev_num_bad = [](const std::string &s, size_t pos) {
        if (pos == 0) return false;
        char p = s[pos - 1];
        if (is_ascii_digit_ch(p) || p == '.' || p == ',' || p == '/' || p == '-') return true;
        // UTF-8 minus U+2212 (E2 88 92) or slash U+2044 (E2 81 84)
        if (pos >= 3 && s.compare(pos - 3, 3, "\xe2\x88\x92") == 0) return true;
        if (pos >= 3 && s.compare(pos - 3, 3, "\xe2\x81\x84") == 0) return true;
        return false;
    };

    const std::regex meas_re(R"((\d{1,14}(?:\.\d{1,8}|/\d{1,8})?)\s+)" + names + R"(\b)", std::regex::icase);
    for (auto it = std::sregex_iterator(cleaned.begin(), cleaned.end(), meas_re);
         it != std::sregex_iterator(); ++it) {
        size_t st = static_cast<size_t>(it->position());
        size_t en = st + static_cast<size_t>(it->length());
        if (prev_num_bad(cleaned, st)) continue;
        Rat stated;
        try {
            stated = Rat::parse((*it)[1].str());
        } catch (...) {
            throw std::invalid_argument("Teacher supplied an undefined count.");
        }
        if (stated != expected) {
            std::string before = cleaned.substr(0, st);
            std::string after = cleaned.substr(en);
            std::string before_norm = replace_all(before, "\xc3\xb7", "/"); // ÷ -> /
            static const std::regex div_re(R"((\d+)\s*/\s*([1-9]\d*)\s*=\s*$)");
            std::smatch dm;
            bool backed = std::regex_search(before_norm, dm, div_re) &&
                          Rat(std::stoll(dm[1].str()), std::stoll(dm[2].str())) == stated;
            auto last_sep = before.find_last_of(".;!?\n");
            std::string left = ascii_lower(trim_ws(last_sep == std::string::npos ? before : before.substr(last_sep + 1)));
            auto next_sep = after.find_first_of(".;!?\n");
            std::string right = ascii_lower(trim_ws(next_sep == std::string::npos ? after : after.substr(0, next_sep)));
            bool marked_total = (left.empty() || left == "there are" || left == "there were") &&
                                (right == "total" || right == "in total" || right == "altogether");
            if (!full_count || stated != *full_count || !(marked_total || backed)) {
                throw std::invalid_argument("An additional count is unsupported by the whole-unit arithmetic.");
            }
        }
    }

    static const std::regex uncertain_re(
        R"(\b(?:no|not|never|maybe|might|could|either|or|about|roughly|approximately|between|at least|at most)\b)",
        std::regex::icase);
    // Split statements on .(followed by ws or end) or [!?;\n]
    {
        size_t start = 0;
        for (size_t i = 0; i <= cleaned.size(); ++i) {
            bool brk = (i == cleaned.size()) || cleaned[i] == '!' || cleaned[i] == '?' ||
                       cleaned[i] == ';' || cleaned[i] == '\n' ||
                       (cleaned[i] == '.' && (i + 1 == cleaned.size() || is_ascii_space_ch(cleaned[i + 1])));
            if (brk) {
                std::string stmt = cleaned.substr(start, i - start);
                std::smatch sm;
                bool has_meas = false;
                for (auto it = std::sregex_iterator(stmt.begin(), stmt.end(), meas_re);
                     it != std::sregex_iterator(); ++it) {
                    if (!prev_num_bad(stmt, static_cast<size_t>(it->position()))) {
                        has_meas = true;
                        break;
                    }
                }
                if (has_meas && (std::regex_search(stmt, uncertain_re) ||
                                 ascii_lower(stmt).find("n't ") != std::string::npos)) {
                    throw std::invalid_argument("A qualified or alternative count cannot verify an exact result.");
                }
                start = i + 1;
            }
        }
    }

    std::vector<std::string> claims;
    static const std::regex head_re(
        R"((?:\b(?:ate|eats?|consumed|used|took|selected|chose|received|bought|got|drank|served)\s+(?:(?:a total of|exactly|only)\s+)?|(?:\b(?:final\s+)?(?:answer|result)\s*(?:is\s+|[:=]\s*)))(\d{1,14}(?:\.\d{1,8}|/\d{1,8})?)(?:\s+([a-z]+))?)",
        std::regex::icase);
    std::regex unit_full_re("^" + names + "$", std::regex::icase);
    for (auto it = std::sregex_iterator(cleaned.begin(), cleaned.end(), head_re);
         it != std::sregex_iterator(); ++it) {
        size_t num_st = static_cast<size_t>(it->position(1));
        if (prev_num_bad(cleaned, num_st)) continue;
        size_t en = static_cast<size_t>(it->position()) + static_cast<size_t>(it->length());
        std::string tail = ltrim_ws(cleaned.substr(en));
        std::string u = (*it)[2].matched ? ascii_lower((*it)[2].str()) : "";
        bool bad_tail = (!tail.empty() && (tail[0] == '%' || tail[0] == '/' || tail[0] == '*')) ||
                        starts_with_icase(tail, "\xc3\x97") || starts_with_icase(tail, "\xc3\xb7");
        if (bad_tail || u == "percent" || u == "of") continue;
        if (!u.empty() && !std::regex_match(u, unit_full_re)) {
            throw std::invalid_argument("A stated count uses a different unit.");
        }
        claims.push_back((*it)[1].str());
    }
    // Stand-alone answer lines
    {
        std::regex line_re(R"(^\s*(\d{1,14}(?:\.\d{1,8}|/\d{1,8})?)\s+)" + names + R"(\b(?:\s+of\s+[\w -]+)?[.!]?\s*$)", std::regex::icase);
        std::istringstream iss(cleaned);
        std::string ln;
        while (std::getline(iss, ln)) {
            std::smatch lm;
            if (std::regex_match(ln, lm, line_re)) {
                claims.push_back(lm[1].str());
            }
        }
    }
    if (claims.empty()) {
        static const std::regex bare_re(R"(^(\d{1,14}(?:\.\d{1,8}|/\d{1,8})?)\.?$)");
        std::smatch bm;
        if (std::regex_match(cleaned, bm, bare_re)) claims.push_back(bm[1].str());
    }
    std::set<Rat> amounts;
    for (const auto &v : claims) {
        try {
            amounts.insert(Rat::parse(v));
        } catch (...) {
            throw std::invalid_argument("Teacher supplied a zero denominator in its result.");
        }
    }
    if (amounts.size() != 1 || *amounts.begin() != expected) {
        throw std::invalid_argument("A unique visible count agreeing with the bound quantity is required.");
    }
}

using Exp4 = std::array<int, 4>;

struct WorkParser {
    std::string s;
    size_t pos = 0;
    int node_count = 0;
    const std::map<Rat, std::set<Exp4>> &symbols;

    void skip_ws() { while (pos < s.size() && is_ascii_space_ch(s[pos])) ++pos; }

    struct ValPaths { Rat val; std::set<Exp4> paths; bool is_binop = false; };

    ValPaths parse_expr() {
        auto lhs = parse_atom();
        bool bin = false;
        while (true) {
            skip_ws();
            if (pos < s.size() && (s[pos] == '*' || s[pos] == '/')) {
                char op = s[pos++];
                if (op == '*' && pos < s.size() && s[pos] == '*') {
                    throw std::invalid_argument("Unsupported exponent operator");
                }
                if (++node_count > 48) throw std::invalid_argument("AST too large");
                auto rhs = parse_atom();
                int dir = (op == '*') ? 1 : -1;
                Rat v = (dir == 1) ? (lhs.val * rhs.val) : (lhs.val / rhs.val);
                std::set<Exp4> next_p;
                for (const auto &a : lhs.paths) {
                    for (const auto &b : rhs.paths) {
                        bool overlap = false;
                        Exp4 c{};
                        for (int k = 0; k < 4; ++k) {
                            if (a[k] != 0 && b[k] != 0) { overlap = true; break; }
                            c[k] = a[k] + dir * b[k];
                        }
                        if (!overlap) next_p.insert(c);
                    }
                }
                lhs = {v, std::move(next_p), true};
                bin = true;
            } else {
                break;
            }
        }
        if (bin) lhs.is_binop = true;
        return lhs;
    }

    ValPaths parse_atom() {
        skip_ws();
        if (pos >= s.size()) throw std::invalid_argument("Unexpected EOF");
        if (s[pos] == '(') {
            ++pos;
            auto inner = parse_expr();
            skip_ws();
            if (pos >= s.size() || s[pos] != ')') throw std::invalid_argument("Missing )");
            ++pos;
            return inner;
        }
        size_t st = pos;
        while (pos < s.size() && is_ascii_digit_ch(s[pos])) ++pos;
        size_t int_len = pos - st;
        if (int_len == 0 || int_len > 12) throw std::invalid_argument("Invalid literal");
        if (pos < s.size() && s[pos] == '.') {
            ++pos;
            size_t f_st = pos;
            while (pos < s.size() && is_ascii_digit_ch(s[pos])) ++pos;
            size_t f_len = pos - f_st;
            if (f_len == 0 || f_len > 8) throw std::invalid_argument("Invalid decimal literal");
        }
        if (++node_count > 48) throw std::invalid_argument("AST too large");
        Rat v = Rat::parse(s.substr(st, pos - st));
        auto it = symbols.find(v);
        return {v, it != symbols.end() ? it->second : std::set<Exp4>{}, false};
    }
};

bool verified_work(const std::string &work_in, const PartQuantity &frame, const Rat &expected) {
    if (work_in.empty() || work_in.size() > 320) return false;
    std::map<Rat, std::set<Exp4>> symbols;
    symbols[frame.whole].insert({1, 0, 0, 0});
    symbols[frame.per_unit].insert({0, 1, 0, 0});
    symbols[Rat(frame.share.num, 1)].insert({0, 0, 1, 0});
    symbols[Rat(frame.share.den, 1)].insert({0, 0, 0, 1});
    symbols[frame.share].insert({0, 0, 1, -1});

    std::string work = replace_all(replace_all(strip_digit_grouping(work_in), "\xc3\xb7", "/"), "\xc3\x97", "*");
    std::vector<std::string> lines;
    {
        size_t st = 0;
        for (size_t i = 0; i <= work.size(); ++i) {
            if (i == work.size() || work[i] == ';' || work[i] == '\n') {
                std::string ln = trim_ws(rstrip_chars(trim_ws(work.substr(st, i - st)), "."));
                if (!ln.empty()) lines.push_back(ln);
                st = i + 1;
            }
        }
    }
    if (lines.empty() || lines.size() > 6) return false;
    auto uf = unit_forms(frame.unit);
    std::string units_pat = uf.first + "|" + uf.second;
    std::regex rhs_re(R"(^\s*(\d+(?:\.\d+)?)(?:\s+(?:)" + units_pat + R"())?\s*$)", std::regex::icase);

    Rat last_val;
    std::set<Exp4> last_paths;
    try {
        for (const auto &line : lines) {
            auto eq = line.find('=');
            std::string lhs = trim_ws(eq == std::string::npos ? line : line.substr(0, eq));
            WorkParser wp{lhs, 0, 1, symbols};
            auto res = wp.parse_expr();
            wp.skip_ws();
            if (wp.pos != wp.s.size() || !res.is_binop || res.paths.empty()) return false;
            if (eq != std::string::npos) {
                std::string rhs = line.substr(eq + 1);
                std::smatch rm;
                if (!std::regex_match(rhs, rm, rhs_re) || Rat::parse(rm[1].str()) != res.val) {
                    return false;
                }
            }
            symbols[res.val].insert(res.paths.begin(), res.paths.end());
            last_val = res.val;
            last_paths = std::move(res.paths);
        }
        return last_val == expected && last_paths.count({1, -1, 1, -1}) > 0;
    } catch (...) {
        return false;
    }
}

void check_complete_receipt(const json &r) {
    std::string route = r.value("route", "");
    if ((route != "inkling" && route != "teacher") ||
        r.value("id", "").empty() ||
        r.value("finish_reason", "") != "eos" ||
        !teacher_valid_meter(r) ||
        trim_ws(r.value("answer", "")).empty()) {
        throw std::invalid_argument("A completed metered teacher answer is required for this lesson.");
    }
}

json make_observation(const json &r) {
    json o = json::object();
    for (const char *k : {"id", "answer", "finish_reason", "route", "teacher_adapter",
                          "teacher_identity", "model", "prompt_rows", "decode_rows", "usage", "elapsed_ms"}) {
        if (r.contains(k)) o[k] = r[k];
    }
    return o;
}

json repair_scope(const PartQuantity &binding, const json &first,
                  const std::function<json(const std::string &, const std::string &, const json &, int)> &ask) {
    const auto &scope = *binding.scope;
    auto [start, end] = scope.reference_span;
    std::string source_ref = binding.source.substr(start, end - start);
    auto [ws, we] = scope.whole_span;
    auto [us, ue] = scope.unit_span;
    std::string phrase = binding.source.substr(ws, we - ws);
    std::string requested = binding.source.substr(us, ue - us);

    auto choice_schema = [](const std::string &name, const std::vector<std::string> &opts) {
        return schema_obj({{name, {{"type", "string"}, {"enum", opts}}}});
    };
    json word = ask(
        "Read the selected-fraction statement in the user's original problem. Which of the "
        "offered nouns does the fraction explicitly name? Select UNRESOLVED if it names "
        "neither, several or an unidentified object. Match grammatical number as needed.",
        json{{"original", binding.source}, {"selected_phrase", source_ref}}.dump(),
        choice_schema("noun", {scope.contents, "UNRESOLVED", scope.container}), 256);
    std::string selected = (scope.reference == "container") ? scope.container : scope.contents;
    if (word.value("noun", "") != selected) {
        throw std::invalid_argument("The teacher could not locate the selected noun in the original statement.");
    }
    auto sp = source_ref.rfind(' ');
    std::string ref_noun = (sp == std::string::npos) ? source_ref : source_ref.substr(sp + 1);
    std::string contrast = binding.source.substr(0, start) + "a different unmeasured " + ref_noun + binding.source.substr(end);
    if (inspect_binding(contrast).has_value()) {
        throw std::invalid_argument("A separate unmeasured whole still bound to the measured group.");
    }
    std::string whole_value = binding.whole.to_string();
    std::string part_value = binding.per_unit.to_string();
    if (whole_value == part_value) {
        throw std::invalid_argument("Equal candidate values cannot distinguish the whole measurement from its unit.");
    }
    const std::string question =
        "For the particular group whose fraction the person takes, eats, drinks or uses, "
        "which supplied number is its ENTIRE measured amount before taking that fraction? "
        "Choose UNKNOWN if this group's total is missing. A number per counted unit alone "
        "cannot supply that total. The whole measured elsewhere might belong to a different group.";
    json decisions = json::array();
    std::vector<std::tuple<std::string, std::vector<std::string>, std::string>> checks = {
        {binding.source, {part_value, "UNKNOWN", whole_value}, whole_value},
        {contrast, {whole_value, part_value, "UNKNOWN"}, "UNKNOWN"}
    };
    for (const auto &[pr, opts, exp] : checks) {
        json dec = ask(question, pr, choice_schema("whole_measure", opts), 256);
        decisions.push_back({{"prompt", pr}, {"options", opts}, {"decision", dec}});
        if (dec.value("whole_measure", "") != exp) {
            throw std::invalid_argument("The teacher could not distinguish the measured source from a different whole.");
        }
    }
    return json{
        {"first_proposal", first},
        {"grounded_spans", {
            {"measured_group", json::array({ws, we})},
            {"share_reference", json::array({start, end})},
            {"requested_unit", json::array({us, ue})}
        }},
        {"measured_group", phrase}, {"requested_unit", requested}, {"selected_phrase", source_ref},
        {"teacher_selected", word}, {"source_measure_decisions", decisions}
    };
}

json teach_scope(const PartQuantity &binding,
                 const std::function<json(const std::string &, const std::string &, const json &, int)> &ask) {
    const auto &scope = *binding.scope;
    json schema = schema_obj({
        {"container", {{"type", "string"}, {"maxLength", 35}}},
        {"contents", {{"type", "string"}, {"maxLength", 35}}},
        {"count_unit", {{"type", "string"}, {"maxLength", 35}}},
        {"reference", {{"type", "string"}, {"enum", json::array({"container", "contents", "unresolved"})}}}
    });
    json proposed = ask(
        "Identify the measured grouping, its contents, and the one counted unit in this word problem. "
        "Use one noun from the problem for each. For reference, say whether the fraction explicitly "
        "names the container or its contents. Say unresolved if the measured thing is not a grouping "
        "of the counted units, including depictions, ownership, or unrelated things. Containers include "
        "an ordered quantity of goods or a measured supply of material. Return the required JSON.",
        binding.source, schema, 256);
    json roles = {
        {"container", unit_forms(ascii_lower(trim_ws(proposed.at("container").get<std::string>()))).first},
        {"contents", unit_forms(ascii_lower(trim_ws(proposed.at("contents").get<std::string>()))).first},
        {"count_unit", unit_forms(ascii_lower(trim_ws(proposed.at("count_unit").get<std::string>()))).first},
        {"reference", proposed.at("reference")}
    };
    json repair = nullptr;
    if (roles != scope.model_fields()) {
        repair = repair_scope(binding, proposed, ask);
    }
    auto [start, end] = scope.reference_span;
    std::string contrast = binding.source.substr(0, start) + "a separate unmeasured item" + binding.source.substr(end);
    if (inspect_binding(contrast).has_value()) {
        throw std::invalid_argument("Changing only the referent should invalidate this calculation.");
    }
    json det_schema = schema_obj({{"determined", {{"type", "boolean"}}}});
    json answer = ask(
        "Decide if the exact count the user asks for is determined by the supplied facts alone. "
        "Different items may have different quantities. Return determined true or false.",
        contrast, det_schema, 256);
    if (!answer.contains("determined") || !answer["determined"].is_boolean() || answer["determined"].get<bool>()) {
        throw std::invalid_argument("The teacher allowed an unrelated referent in the changed-scope control.");
    }
    return json{
        {"source", "teacher-grounded quantity reference"},
        {"proposal", proposed},
        {"source_prompt", binding.source},
        {"reference_span", json::array({start, end})},
        {"negative_prompt", contrast},
        {"negative_response", answer},
        {"repair", repair}
    };
}

json qualify(StoreHandle &store, const std::string &prompt, const PartQuantity &binding,
             const json &primary, json *observations_out = nullptr) {
    auto checked = inspect_binding(prompt);
    if (!checked || !(*checked == binding) ||
        (primary.contains("prompt") && !primary["prompt"].is_null() && primary["prompt"].get<std::string>() != prompt)) {
        throw std::invalid_argument("The source prompt and quantity binding do not match.");
    }
    check_complete_receipt(primary);
    Rat expected = oracle(binding);
    check_visible_claim(primary.at("answer").get<std::string>(), binding.unit, expected,
                        binding.whole / binding.per_unit);

    std::string primary_provider = primary.value("teacher_adapter", "");
    if (primary_provider.empty() && primary.value("route", "") == "inkling") primary_provider = "native";
    if (primary_provider.empty()) throw std::invalid_argument("The primary teacher provider is unknown.");

    json receipts = json::array();
    std::set<std::string> seen_ids{primary.at("id").get<std::string>()};
    auto ask = [&](const std::string &system, const std::string &user, const json &schema, int budget) -> json {
        json msgs = json::array({
            {{"role", "system"}, {"content", system}},
            {{"role", "user"}, {"content", user}}
        });
        json receipt = teacher_request_complete(msgs, budget, schema, {}, "structured");
        json obs = make_observation(receipt);
        obs["challenge_sha256"] = sha256_hex(canonical_json(json::array({system, user, schema, budget})));
        receipts.push_back(obs);
        if (observations_out) observations_out->push_back(obs);
        check_complete_receipt(receipt);
        if (receipt.value("teacher_adapter", "") != primary_provider) {
            throw std::invalid_argument("The connected teacher changed during the lesson.");
        }
        if (primary.contains("teacher_identity") && !primary["teacher_identity"].is_null() &&
            primary["teacher_identity"] != receipt.value("teacher_identity", json())) {
            throw std::invalid_argument("The connected teacher identity changed during the lesson.");
        }
        std::string rid = receipt.at("id").get<std::string>();
        if (seen_ids.count(rid)) {
            throw std::invalid_argument("Qualification requires independent teacher call IDs.");
        }
        seen_ids.insert(rid);
        return receipt.contains("structured") && !receipt["structured"].is_null()
                   ? receipt["structured"]
                   : json::parse(receipt.at("answer").get<std::string>());
    };

    std::optional<json> scope_evidence;
    if (binding.scope) scope_evidence = teach_scope(binding, ask);

    json proposal_schema = schema_obj({{"expression", {{"type", "string"}, {"maxLength", 96}}}});
    json example = {
        {"user_question", prompt},
        {"your_visible_answer", primary.at("answer")},
        {"bound_inputs", {{"whole", binding.whole.to_string()}, {"per_unit", binding.per_unit.to_string()}, {"share", binding.share.to_string()}}}
    };
    json proposed = ask(
        "Teach a reusable arithmetic expression for the count asked for in the question. "
        "The input whole is the total measured quantity. per_unit is the measure in one countable unit. "
        "share is already a fraction from zero to one. Use these three symbolic names once each, "
        "parentheses and * or /. Return the expression in the required JSON object. "
        "Use no example values, constants or equation sign.",
        example.dump(), proposal_schema, 256);
    std::string expression = proposed.at("expression").get<std::string>();
    json graph = expression_graph(expression);
    auto [val, _ev] = evaluate_graph(graph, binding);
    if (val != expected) throw std::invalid_argument("The compiled graph disagreed with the teacher case.");

    json worked_schema = schema_obj({
        {"arithmetic", {{"type", "string"}, {"minLength", 1}, {"maxLength", 320}}},
        {"selected_units", {{"type", "integer"}, {"minimum", 0}}},
        {"unit", {{"type", "string"}, {"minLength", 1}, {"maxLength", 35}}}
    });
    json two_counts_schema = schema_obj({
        {"total_units", {{"type", "integer"}, {"minimum", 0}}},
        {"selected_units", {{"type", "integer"}, {"minimum", 0}}}
    });
    std::vector<std::tuple<Rat, Rat, Rat>> cases = {
        {Rat(3200), Rat(50), Rat(1, 4)},
        {Rat(2100), Rat(75), Rat(3, 4)},
        {Rat(1728), Rat(48), Rat(2, 3)}
    };
    json contrasts = json::array();
    bool used_repair = false;
    for (size_t idx = 0; idx < cases.size(); ++idx) {
        const auto &[total, amount, sh] = cases[idx];
        std::string question = binding.changed_prompt(total, amount, sh);
        auto counter = inspect_binding(question);
        bool scope_same = counter.has_value() &&
            ((counter->scope.has_value() != binding.scope.has_value()) == false) &&
            (!counter->scope || counter->scope->model_fields() == binding.scope->model_fields());
        if (!counter || !scope_same) {
            throw std::invalid_argument("A changed example did not preserve the grounded referent.");
        }
        if (counter->whole != total || counter->per_unit != amount || counter->share != sh) {
            throw std::invalid_argument("Counterfactual wording failed to bind all changed inputs.");
        }
        json witness = ask(
            "Solve the user's complete word problem. First write a short arithmetic statement for "
            "the selected portion and finish it with an equals sign and the final result. Then report "
            "how many units the named person took, ate, drank or used in selected_units, and the "
            "requested count noun in unit. An intermediate total describes the entire group.",
            question, worked_schema, 768);
        auto [computed, _ce] = evaluate_graph(graph, *counter);
        Rat orac = oracle(*counter);
        if (computed != orac) {
            throw std::invalid_argument("The compiled graph disagrees with the independent quantity verifier.");
        }
        bool is_int_sel = witness.contains("selected_units") && witness["selected_units"].is_number_integer();
        int64_t actual = is_int_sel ? witness["selected_units"].get<int64_t>() : -1;
        auto cforms = unit_forms(counter->unit);
        std::string w_unit = ascii_lower(trim_ws(witness.value("unit", "")));
        bool verified_unit = (w_unit == cforms.first || w_unit == cforms.second);
        json row = {
            {"prompt", question},
            {"inputs", {{"whole", counter->whole.to_string()}, {"per_unit", counter->per_unit.to_string()}, {"share", counter->share.to_string()}}},
            {"output", computed.to_string()},
            {"first_answer", witness},
            {"teacher_request_id", receipts.back().at("id")}
        };
        if (!is_int_sel || Rat(actual) != orac || !verified_unit ||
            !verified_work(witness.value("arithmetic", ""), *counter, orac)) {
            if (used_repair || idx == 2) {
                throw std::invalid_argument("A further changed-input teacher answer failed arithmetic validation.");
            }
            used_repair = true;
            json repaired = ask(
                "Solve the word problem from its supplied facts. Give two separate counts: "
                "how many counted units make up the entire measured group, and how many "
                "counted units make up the portion the question asks for. Use the JSON fields.",
                question, two_counts_schema, 256);
            bool ok_rep = repaired.contains("total_units") && repaired["total_units"].is_number_integer() &&
                          repaired.contains("selected_units") && repaired["selected_units"].is_number_integer() &&
                          Rat(repaired["total_units"].get<int64_t>()) == (counter->whole / counter->per_unit) &&
                          Rat(repaired["selected_units"].get<int64_t>()) == orac;
            if (!ok_rep) {
                throw std::invalid_argument("The independent whole and selected counts did not both validate on repair.");
            }
            row["first_answer_verified"] = false;
            row["repair_answer"] = repaired;
            row["repair_request_id"] = receipts.back().at("id");
        } else {
            row["first_answer_verified"] = true;
        }
        contrasts.push_back(row);
    }
    json evidence = {
        {"source", "teacher-proposed role expression"},
        {"teacher_request_id", primary.at("id")},
        {"teacher_adapter", primary_provider},
        {"source_prompt", prompt},
        {"teacher_answer_sha256", sha256_hex(primary.at("answer").get<std::string>())},
        {"teacher_equation", expression},
        {"source_result", val.to_string()},
        {"proof", "Exact exponents [1,-1,1] over the bound domain including zero share"},
        {"changed_inputs", contrasts},
        {"teacher_observations", receipts}
    };
    if (anpm_store_numeric_qualified(evidence.dump().c_str()) != 1) {
        throw std::invalid_argument("The qualification receipt is incomplete.");
    }
    json ctx = part_quantity_contract();
    std::string sig = contract_id_cpp(ctx);
    std::string status = "confirmed";
    auto prev = store.lookup_execution(ctx);
    if (!prev) {
        json prog = json::array();
        for (const auto &n : graph["nodes"]) prog.push_back(n["op"]);
        try {
            json saved = store.admit(ctx, prog, evidence, graph);
            status = (saved.value("teacher_request_id", "") == primary.at("id").get<std::string>())
                         ? "admitted" : "confirmed";
            prev = json{{"numeric_qualified", true}, {"graph", graph}};
        } catch (...) {
            prev = store.lookup_execution(ctx);
            if (!prev) throw;
        }
    }
    if (!prev->value("numeric_qualified", false)) {
        throw std::invalid_argument("Existing quantity record lacks a qualified numerical receipt.");
    }
    (void)evaluate_graph(prev->at("graph"), binding);
    json result = {
        {"graph", prev->at("graph")},
        {"contract_id", sig},
        {"evidence", evidence},
        {"teacher_calls", receipts},
        {"admission", status}
    };
    if (scope_evidence) {
        json sc = binding.scope->contract();
        json se = *scope_evidence;
        se["teacher_request_id"] = primary.at("id");
        se["teacher_adapter"] = primary_provider;
        se["teacher_answer_sha256"] = evidence["teacher_answer_sha256"];
        se["qualification"] = evidence;
        se["target_contract"] = sig;
        json saved = store.admit(sc, json::array({"resolve_selected_whole"}), se);
        result["scope_id"] = contract_id_cpp(sc);
        result["scope_evidence"] = se;
        if (saved.value("teacher_request_id", "") == primary.at("id").get<std::string>()) {
            result["admission"] = "admitted";
        }
    }
    return result;
}

std::pair<int, json> serve(const fs::path &store_dir, const std::string &prompt) {
    auto frame = inspect_binding(prompt);
    if (!frame) return {0, json()};
    json ctx = part_quantity_contract();
    json bindings = frame->bindings();
    json stages = json::array();
    stages.push_back({{"name", "bind"}, {"label", "Bind whole measure, measure per unit and requested share"},
                      {"status", "ok"}, {"detail", bindings}});
    StoreHandle store(store_dir);
    try {
        bool scope_ready = true;
        if (frame->scope) {
            json sc = frame->scope->contract();
            auto rule = store.lookup_execution(sc);
            scope_ready = rule.has_value() && rule->value("program", json()) == json::array({"resolve_selected_whole"});
            json sd = frame->scope->model_fields();
            sd["contract_id"] = contract_id_cpp(sc);
            sd["admitted"] = scope_ready;
            stages.push_back({{"name", "scope"}, {"label", "Resolve the selected share to its measured whole"},
                              {"status", scope_ready ? "ok" : "miss"}, {"detail", sd}});
        }
        auto rec = scope_ready ? store.lookup_execution(ctx) : std::nullopt;
        if (rec && rec->value("numeric_qualified", false)) {
            auto [val, nodes] = evaluate_graph(rec->at("graph"), *frame);
            std::string cid = contract_id_cpp(ctx);
            std::string ans = frame->format_answer(val);
            for (const auto &node : nodes) {
                stages.push_back({
                    {"name", "node_" + std::to_string(node.at("node").get<int>())},
                    {"label", node.at("operation")},
                    {"status", "ok"},
                    {"detail", node}
                });
            }
            stages.push_back({{"name", "finish"}, {"label", "Return count in the requested unit"},
                              {"status", "ok"}, {"detail", {{"answer", ans}}}});
            return {1, json{
                {"route", "moc"}, {"accepted", true}, {"variant", "part_quantity"},
                {"bindings", bindings}, {"answer", ans},
                {"program", rec->at("program")}, {"compiled_graph", rec->at("graph")},
                {"contract_id", cid}, {"prompt_rows", 0}, {"decode_rows", 0},
                {"admission", {{"decision", "hit"}, {"label", "Load verified unit-count calculation"},
                               {"status", "ok"}, {"contract", ctx}, {"receipt_contract_id", cid}}},
                {"stages", stages}
            }};
        }
        std::string reason = scope_ready
            ? "A verified numerical graph is required."
            : "The share names a container or its contents. This reference needs a teacher-verified relationship.";
        return {0, json{
            {"route", "miss"}, {"accepted", false}, {"variant", "part_quantity"},
            {"bindings", bindings}, {"reason", reason},
            {"admission", {{"decision", "miss"}, {"label", "Unit-count graph requires a teacher"},
                           {"status", "miss"}, {"contract", ctx}, {"reason", reason}}},
            {"stages", stages}
        }};
    } catch (const std::exception &exc) {
        return {0, json{
            {"route", "unavailable"}, {"accepted", false}, {"variant", "part_quantity"},
            {"bindings", bindings}, {"reason", exc.what()},
            {"admission", {{"decision", "unavailable"}, {"label", "Stored quantity graph could not run"},
                           {"status", "error"}, {"contract", ctx}, {"reason", exc.what()}}},
            {"stages", stages}
        }};
    }
}

} // namespace part_qty

/* ============================================================================
 * 2. TRANSFER LEARNING & INFERENCE
 *    (moc_transfer_learning.py, moc_transfer_inference.py)
 * ============================================================================ */

namespace transfer {

constexpr const char *kSchema = "speaker-and-peer-v1";
constexpr const char *kPortableItem = "portable-count-object-wn30-v1";

const std::set<std::string> &portable_items() {
    static const std::set<std::string> items = [] {
        std::set<std::string> s;
        fs::path p = repo_root_path() / "scripts" / "data" / "transfer-items.txt";
        bool found = false;
        Bytes b = read_file_bytes(p, found);
        if (found) {
            std::istringstream iss(std::string(b.begin(), b.end()));
            std::string ln;
            while (std::getline(iss, ln)) {
                ln = trim_ws(ln);
                if (!ln.empty() && ln[0] != '#') s.insert(ln);
            }
            if (!s.empty()) return s;
        }
        static const char *kBuiltin[] = {
            "ackee","aguacate","annon","apple","auger","avocado","awl","backsaw","ballpen","ballpoint",
            "beachball","berry","billhook","biro","blackberry","blender","bosc","bradawl","bucksaw","bullnose",
            "caldron","casaba","catapult","cauldron","cherimolla","citron","citrus","clawhammer","cling","clingstone",
            "cloisonne","cockhorse","coffeepot","cooker","cookware","corkscrew","cortland","crayon","currant","cyclostyle",
            "damson","delicious","dibber","dibble","doll","eggfruit","eggwhisk","enamelware","freestone","frisbee",
            "frypan","fusain","gavel","genipap","golliwog","golliwogg","graniteware","grape","grater","graver",
            "greengage","griddle","gridiron","guanabana","hacksaw","handsaw","honeydew","icepick","jak","jointer",
            "jonathan","kettle","kitchenware","lansa","lansat","lanseh","lanset","latchstring","leechee","lego",
            "lemon","lichi","liquidiser","liquidizer","litchee","lopper","lychee","macoun","marlinespike","marlingspike",
            "marlinspike","maul","mcintosh","meccano","melon","mincer","nailfile","orange","pan","pear",
            "pearmain","pen","pencil","percolator","percussor","pinata","pincer","pippin","pitchfork","pitsaw",
            "playhouse","plaything","plessor","plexor","pliers","plyers","pointel","pointrel","popgun","pot",
            "pottle","prima","prune","quantong","quill","raisin","ravehook","reamer","ribier","ricer",
            "ripsaw","samovar","sandblaster","sandpile","sapota","saucepan","saucepot","scauper","scorper","scraper",
            "screwdriver","scriber","scuppernong","seckel","seesaw","shadberry","shovel","skillet","sledgehammer","slingshot",
            "sorb","spanner","spatula","splitsaw","spokeshave","spreader","squeezer","squirter","stayman","stewpan",
            "stockpot","straightedge","strawberry","sultana","teakettle","teapot","teddy","teeter","teeterboard","teetertotter",
            "teetotum","threader","toothpick","toy","trapeze","trowel","tweezer","ugli","whipsaw","whirligig",
            "whisk","windfall","winesap","wok"
        };
        for (const char *w : kBuiltin) s.insert(w);
        return s;
    }();
    return items;
}

const std::set<std::string> &retail_premises_set() {
    static const std::set<std::string> terms = [] {
        std::set<std::string> s;
        fs::path p = repo_root_path() / "scripts" / "data" / "retail-premises.txt";
        bool found = false;
        Bytes b = read_file_bytes(p, found);
        if (found) {
            std::istringstream iss(std::string(b.begin(), b.end()));
            std::string ln;
            while (std::getline(iss, ln)) {
                ln = trim_ws(ln);
                if (!ln.empty() && ln[0] != '#') s.insert(ln);
            }
            if (!s.empty()) return s;
        }
        static const char *kBuiltin[] = {
            "agora","bakehouse","bakery","bakeshop","barbershop","bazaar","bazar","beauty parlor","beauty parlour","beauty salon",
            "beauty shop","betting shop","bodega","bookshop","bookstall","bookstore","booth","boutique","building supply house","building supply store",
            "butcher shop","candy store","canteen","center","chain store","charcuterie","cleaners","clothing store","coffee stall","commissary",
            "computer store","confectionary","confectionery","convenience store","country store","deli","delicatessen","department store","discount house","discount store",
            "discounter","dress shop","drugstore","dry cleaners","emporium","flea market","florist","florist shop","flower store","food market",
            "food shop","garage","general store","gift shop","green market","greengrocery","greenmarket","grocery","grocery store","haberdashery",
            "haberdashery store","hardware store","hat shop","head shop","hypermarket","ironmonger","junk shop","liquor store","loan office","mall",
            "market","market place","market square","marketplace","mart","meat market","mens store","mercantile establishment","millinery","newsstand",
            "novelty shop","outfitter","outlet","package store","patisserie","pawnshop","perfumery","pet shop","pharmacy","pizza parlor",
            "pizza shop","pizzeria","plaza","post exchange","public square","repair shop","retail store","sales booth","sales outlet","salon",
            "service department","shoe shop","shoe store","shop","shopping center","shopping centre","shopping mall","slave market","slop chest","slopshop",
            "small stores","souk","specialty store","stall","stand","store","strip mall","supermarket","thriftshop","tobacco shop",
            "tobacconist","tobacconist shop","toyshop","trading post","tuck shop","wholesale house"
        };
        for (const char *w : kBuiltin) s.insert(w);
        return s;
    }();
    return terms;
}

bool is_retail_premises(const std::string &other) {
    std::string phrase = ascii_lower(other);
    static const std::regex art_re(R"(^(?:a|an|the) )");
    phrase = std::regex_replace(phrase, art_re, "");
    const auto &terms = retail_premises_set();
    if (terms.count(phrase)) return true;
    auto sp = phrase.rfind(' ');
    if (sp == std::string::npos) return false;
    std::string prefix = phrase.substr(0, sp);
    std::string head = phrase.substr(sp + 1);
    std::string tail = " " + head;
    int matches = 0;
    for (const auto &word : terms) {
        if (word.size() == phrase.size() + 1 &&
            word.size() >= tail.size() &&
            word.compare(word.size() - tail.size(), tail.size(), tail) == 0) {
            bool one_del = false;
            for (size_t i = 0; i <= prefix.size(); ++i) {
                if (word.substr(0, i) + word.substr(i + 1) == phrase) {
                    one_del = true;
                    break;
                }
            }
            if (one_del) ++matches;
        }
    }
    return matches == 1;
}

bool is_person(const std::string &other) {
    static const std::regex generic_p(
        R"(^(?:another person|someone(?: else)?|somebody(?: else)?|(?:a|my) (?:friend|neighbou?r|parent|sibling|colleague))$)",
        std::regex::icase);
    if (std::regex_match(other, generic_p)) return true;
    // Case-sensitive [A-Z][a-z]{1,39}
    if (other.size() >= 2 && other.size() <= 40 && other[0] >= 'A' && other[0] <= 'Z') {
        for (size_t i = 1; i < other.size(); ++i) {
            if (!(other[i] >= 'a' && other[i] <= 'z')) return false;
        }
        return true;
    }
    return false;
}

std::string form_of(const std::string &item, int64_t count) {
    auto [s, p] = unit_forms(item);
    return count == 1 ? s : p;
}

struct TransferFrame {
    std::string text;
    int64_t base = 0;
    int64_t amount = 0;
    std::string item;
    std::string cue;
    std::string other;
    std::string link;
    std::string form;
    bool premises = false;

    json context() const {
        json c = {
            {"domain", "inventory_count"}, {"frame", kSchema},
            {"operation", "learned_direction"}, {"action", cue},
            {"construction", form}, {"link", link}, {"unit", item}
        };
        if (premises) c["counterparty_kind"] = "retail_premises";
        return c;
    }

    std::optional<json> portable_context() const {
        if (portable_items().count(unit_forms(item).first)) {
            json c = context();
            c["unit"] = kPortableItem;
            return c;
        }
        return std::nullopt;
    }

    json bindings() const {
        return json{
            {"initial", base}, {"change", amount}, {"unit", item},
            {"actor", "speaker"}, {"counterparty", other}, {"cue", cue},
            {"construction", form}, {"connector", link},
            {"requested_result", "speaker's current holding"}
        };
    }

    std::string event(int64_t amt, const std::string &oth, const std::string &itm_in = "") const {
        std::string itm = form_of(itm_in.empty() ? item : itm_in, amt);
        if (form == "double_object") {
            return "I " + cue + " " + oth + " " + std::to_string(amt) + " " + itm;
        }
        return "I " + cue + " " + std::to_string(amt) + " " + itm + " " + link + " " + oth;
    }
};

std::optional<TransferFrame> bind(const std::string &prompt) {
    if (prompt.empty() || prompt.size() > 1024) return std::nullopt;
    std::string text = collapse_ws(prompt);
    static const std::regex start_re(
        R"(^(?:if\s+)?i\s+(?:have|had|start(?:ed)?\s+with)\s+(0|[1-9][0-9]{0,8})\s+([a-z]+)(?:\s+(?:and|then)\s+(?:then\s+)?(?:i\s+)?|\s*[,;.]\s*(?:and\s+)?(?:then\s+)?i\s+)(.+)$)",
        std::regex::icase);
    std::smatch sm;
    if (!std::regex_match(text, sm, start_re)) return std::nullopt;
    int64_t x = std::stoll(sm[1].str());
    std::string item = unit_forms(ascii_lower(sm[2].str())).second;
    std::string tail = sm[3].str();

    static const std::regex q_re(
        R"([.,;?!]?\s*(?:how many(?:\s+([a-z]+))?\s+(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?:\s+(?:now|left|in total|altogether))?|are left|remain)|what(?:'s| is) my (?:new |current )?(?:total|count))[?.!]*\s*$)",
        std::regex::icase);
    std::smatch qm;
    if (std::regex_search(tail, qm, q_re)) {
        if (qm[1].matched) {
            std::string asked = ascii_lower(qm[1].str());
            // Negative lookahead (?!(?:do|are|remain|i)\b)
            if (asked == "do" || asked == "are" || asked == "remain" || asked == "i") {
                // Re-try without optional asked group
                static const std::regex q_no_asked(
                    R"([.,;?!]?\s*(?:how many\s+(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?:\s+(?:now|left|in total|altogether))?|are left|remain)|what(?:'s| is) my (?:new |current )?(?:total|count))[?.!]*\s*$)",
                    std::regex::icase);
                if (!std::regex_search(tail, qm, q_no_asked)) return std::nullopt;
            } else {
                auto uf = unit_forms(item);
                if (asked != uf.first && asked != uf.second) return std::nullopt;
            }
        }
        tail = trim_ws(tail.substr(0, static_cast<size_t>(qm.position())));
    } else {
        if (tail.find('?') != std::string::npos || starts_with_icase(text, "if ")) return std::nullopt;
        if (!tail.empty() && tail.back() == '.') tail = trim_ws(tail.substr(0, tail.size() - 1));
    }

    static const std::set<std::string> kNonDonors = {
        "me", "mine", "myself", "self", "my", "nobody", "noone", "none", "nowhere",
        "them", "themself", "themselves", "us", "you", "him", "her", "it", "i"
    };
    static const std::set<std::string> kBlockedCues = {
        "not", "never", "maybe", "possibly", "might", "could", "would", "should",
        "may", "will", "if", "owe", "promise", "plan", "intend", "wish"
    };
    auto valid_second = [&](const std::string &sec) {
        auto uf = unit_forms(item);
        return sec.empty() || sec == "of them" || sec == "of those" || sec == "them" ||
               sec == "more" || sec == uf.first || sec == uf.second;
    };

    // Form 1: oblique
    {
        static const std::regex ob_re(
            R"(^([a-z]+(?:\s+(?:away|back|over|out))?)\s+(0|[1-9][0-9]{0,8})(?:\s+(?:more\s+)?(of them|of those|them|more|[a-z]+))?\s+(to|from)\s+([a-z]+(?:\s+[a-z]+){0,4})$)",
            std::regex::icase);
        std::smatch m;
        if (std::regex_match(tail, m, ob_re)) {
            std::string cue = ascii_lower(m[1].str());
            int64_t n = std::stoll(m[2].str());
            std::string sec = m[3].matched ? ascii_lower(m[3].str()) : "";
            std::string link = ascii_lower(m[4].str());
            std::string other = m[5].str();
            bool premises = false;
            bool ok_other = is_person(other);
            if (!ok_other) {
                premises = is_retail_premises(other);
                ok_other = premises;
            }
            if (ok_other) {
                auto cw = split_ws(cue);
                if (!valid_second(sec) || kNonDonors.count(ascii_lower(other)) || kBlockedCues.count(cw[0])) {
                    return std::nullopt;
                }
                return TransferFrame{text, x, n, item, cue, other, link, "oblique", premises};
            }
        }
    }
    // Form 2: double_object
    {
        static const std::regex dbl_re(
            R"(^([a-z]+(?:\s+(?:away|back|over|out))?)\s+(another person|someone(?: else)?|somebody(?: else)?|(?:a|my) (?:friend|neighbou?r|parent|sibling|colleague)|[A-Za-z]{2,40})\s+(0|[1-9][0-9]{0,8})(?:\s+(?:more\s+)?(of them|of those|them|more|[a-z]+))?$)",
            std::regex::icase);
        std::smatch m;
        if (std::regex_match(tail, m, dbl_re)) {
            std::string cue = ascii_lower(m[1].str());
            std::string other = m[2].str();
            int64_t n = std::stoll(m[3].str());
            std::string sec = m[4].matched ? ascii_lower(m[4].str()) : "";
            if (is_person(other)) {
                auto cw = split_ws(cue);
                if (!valid_second(sec) || kNonDonors.count(ascii_lower(other)) || kBlockedCues.count(cw[0])) {
                    return std::nullopt;
                }
                return TransferFrame{text, x, n, item, cue, other, "", "double_object", false};
            }
        }
    }
    return std::nullopt;
}

int64_t eval_binary_graph(const json &record, const TransferFrame &frame) {
    if (!record.contains("graph") || !record["graph"].is_object()) {
        throw std::invalid_argument("The stored graph does not implement the bound two-operand contract.");
    }
    const auto &g = record["graph"];
    const auto &nodes = g.at("nodes");
    if (!nodes.is_array() || nodes.size() != 3 ||
        nodes[0] != json{{"op", "base"}, {"inputs", json::array()}} ||
        nodes[1] != json{{"op", "rate"}, {"inputs", json::array()}} ||
        g.value("output", -1) != 2 ||
        nodes[2].value("inputs", json()) != json::array({0, 1})) {
        throw std::invalid_argument("The stored graph does not implement the bound two-operand contract.");
    }
    std::string op = nodes[2].value("op", "");
    if (op == "add") return frame.base + frame.amount;
    if (op == "subtract") return frame.base - frame.amount;
    throw std::invalid_argument("The stored graph does not implement the bound two-operand contract.");
}

std::optional<json> serve_frame(StoreHandle &store, const TransferFrame &frame) {
    std::vector<json> contexts = {frame.context()};
    if (auto pc = frame.portable_context()) contexts.push_back(*pc);
    for (const auto &ctx : contexts) {
        auto rec = store.lookup_execution(ctx);
        if (!rec) continue;
        int64_t val = eval_binary_graph(*rec, frame);
        if (val < 0) {
            throw std::invalid_argument("The witnessed transfer would make the current holding negative.");
        }
        std::string op = (*rec)["graph"]["nodes"][2]["op"].get<std::string>();
        return json{
            {"answer", std::to_string(val) + " " + form_of(frame.item, val) + " now."},
            {"value", val}, {"unit", frame.item}, {"owner", "speaker"},
            {"operation", op}, {"verified", true},
            {"direction", op == "subtract" ? "outgoing" : "incoming"},
            {"contract", ctx}, {"program", (*rec)["program"]}
        };
    }
    return std::nullopt;
}

int64_t parse_count_claim(const std::string &answer, const TransferFrame &frame) {
    std::string text = trim_ws(normalize_smart_quotes(normalize_unicode_minus(replace_all(answer, "**", ""))));
    auto uf = unit_forms(frame.item);
    std::vector<std::string> vars = {uf.first, uf.second};
    std::sort(vars.begin(), vars.end(), [](const std::string &a, const std::string &b) { return a.size() > b.size(); });
    if (vars[0] == vars[1]) vars.pop_back();
    std::string unit_pat = R"(\s+(?:)" + join_vec(vars, "|") + ")";

    bool has_witness = false;
    int64_t witness_val = 0;
    static const std::regex wit_re(R"(^(.+?)\s*\(\s*(\d+)\s*([+-])\s*(\d+)(?:\s*=\s*(-?\d+))?\s*\)[.!]?$)", std::regex::icase);
    std::smatch wm;
    if (std::regex_match(text, wm, wit_re)) {
        has_witness = true;
        int64_t left = std::stoll(wm[2].str());
        std::string sym = wm[3].str();
        int64_t right = std::stoll(wm[4].str());
        witness_val = (sym == "+") ? (left + right) : (left - right);
        if (left != frame.base || right != frame.amount ||
            (wm[5].matched && std::stoll(wm[5].str()) != witness_val)) {
            throw std::invalid_argument("The teacher's arithmetic witness conflicts with the bound counts.");
        }
        text = wm[1].str();
    }
    std::regex ans_re(
        R"(^(?:(?:you(?: would| now| still|'d| will)? have|there (?:is|are|would be)|you(?: are|'re) left with|you end up with)\s+)?(-?[0-9]+))" +
        unit_pat + R"((?:\s+(?:left|remaining|in total|now))?[.!]?$)", std::regex::icase);
    std::smatch am;
    if (std::regex_match(text, am, ans_re)) {
        int64_t v = std::stoll(am[1].str());
        if (!has_witness || v == witness_val) return v;
    }
    if (has_witness) {
        throw std::invalid_argument("The teacher's count disagrees with its arithmetic witness.");
    }
    throw std::invalid_argument("The teacher's visible answer did not verify a single result for the bound inputs.");
}

int64_t visible_value(const std::string &answer, const TransferFrame &frame) {
    std::string text = trim_ws(normalize_unicode_minus(replace_all(answer, "**", "")));
    try {
        return parse_count_claim(text, frame);
    } catch (...) {
    }
    auto uf = unit_forms(frame.item);
    std::string item_pat = "(?:" + uf.first + "|" + uf.second + ")";
    std::regex bare_re(R"(^(-?\d+)(?:\s+)" + item_pat + R"()?[.!]?$)", std::regex::icase);
    std::smatch bm;
    if (std::regex_match(text, bm, bare_re)) return std::stoll(bm[1].str());

    std::regex eq_re(
        R"(^(?:you (?:now )?have\s+)?(\d+)(?:\s+)" + item_pat + R"()?\s*([+-])\s*(\d+)(?:\s+)" + item_pat +
        R"()?\s*=\s*(-?\d+)(?:\s+)" + item_pat + R"()?(?:\s+(?:left|remaining|now))?[.!]?$)", std::regex::icase);
    std::smatch em;
    if (std::regex_match(text, em, eq_re)) {
        int64_t a = std::stoll(em[1].str());
        std::string op = em[2].str();
        int64_t b = std::stoll(em[3].str());
        int64_t v = std::stoll(em[4].str());
        if (a == frame.base && b == frame.amount && v == (op == "+" ? a + b : a - b)) return v;
    }
    throw std::invalid_argument("The teacher's visible answer was not an unambiguous holding for this item.");
}

json make_observation(const json &native, const std::string &kind) {
    std::string route = native.is_object() ? native.value("route", "") : "";
    if (route != "inkling" && route != "teacher") {
        throw std::invalid_argument("Expected an identifiable teacher response.");
    }
    auto str_field = [&](const char *k) -> std::optional<std::string> {
        if (!native.contains(k)) return std::nullopt;
        if (!native[k].is_string()) return std::string(""); // invalid non-string (e.g. null/int)
        return native[k].get<std::string>();
    };
    std::string provider = native.value("teacher_provider", "");
    if (provider.empty()) provider = native.value("provider", "");
    if (provider.empty()) provider = route;
    std::string model = provider;
    if (native.contains("teacher_model")) {
        auto m = str_field("teacher_model");
        model = m ? *m : "";
    } else if (native.contains("model")) {
        auto m = str_field("model");
        model = m ? *m : "";
    }
    std::string adapter = route;
    if (native.contains("teacher_adapter")) {
        auto a = str_field("teacher_adapter");
        adapter = a ? *a : "";
    }
    std::string id = str_field("id").value_or("");
    std::string fin = str_field("finish_reason").value_or("");
    std::string stop = native.contains("provider_finish_reason") ? str_field("provider_finish_reason").value_or("") : fin;
    std::string answer = str_field("answer").value_or("");
    if (trim_ws(provider).empty() || trim_ws(model).empty() || trim_ws(adapter).empty() ||
        trim_ws(id).empty() || (fin != "eos" && fin != "stop") || (stop != "eos" && stop != "stop") ||
        trim_ws(answer).empty() || !teacher_valid_meter(native)) {
        throw std::invalid_argument("A completed teacher receipt requires an ID, model, adapter and measured positions.");
    }
    json obs = {
        {"kind", kind}, {"provider", provider}, {"model", model}, {"adapter", adapter},
        {"finish_reason", stop}, {"request_id", id},
        {"prompt_positions", native.at("prompt_rows")},
        {"decode_positions", native.at("decode_rows")},
        {"answer_sha256", sha256_hex(answer)}
    };
    if (native.contains("teacher_identity")) obs["teacher_identity"] = native["teacher_identity"];
    if (native.contains("usage")) obs["usage"] = native["usage"];
    return obs;
}

json learn(StoreHandle &store, const TransferFrame &frame, const json &native) {
    json observations = json::array({make_observation(native, "original")});
    std::string provider = observations[0]["provider"].get<std::string>();

    auto probe = [&](const std::string &kind, const std::string &question) -> std::string {
        json msgs = json::array({{{"role", "user"}, {"content", question}}});
        json resp = teacher_request_complete(msgs, 256, std::nullopt, {}, "text", kind);
        json ev = make_observation(resp, kind);
        for (const char *k : {"model", "provider", "adapter", "teacher_identity"}) {
            json v0 = observations[0].contains(k) ? observations[0][k] : json(nullptr);
            json v1 = ev.contains(k) ? ev[k] : json(nullptr);
            if (v0 != v1) {
                throw std::invalid_argument("The experiment needs independent observations from the same teacher.");
            }
        }
        for (const auto &prev : observations) {
            if (prev.at("request_id") == ev.at("request_id")) {
                throw std::invalid_argument("The experiment needs independent observations from the same teacher.");
            }
        }
        ev["prompt"] = question;
        observations.push_back(ev);
        return trim_ws(resp.at("answer").get<std::string>());
    };

    std::optional<int64_t> value;
    try {
        value = visible_value(native.at("answer").get<std::string>(), frame);
    } catch (...) {
        static const std::regex ack_re(R"(^(?:ok(?:ay)?|understood|got it|noted|sure|all right)[.!]?$)", std::regex::icase);
        if (!std::regex_match(trim_ws(native.at("answer").get<std::string>()), ack_re)) throw;
    }
    if (!value) {
        std::string ans = probe("clarify_result", frame.text + " What is my current holding? Reply only with its integer value.");
        value = visible_value(ans, frame);
    }
    observations.back()["inputs"] = json::array({frame.base, frame.amount});
    observations.back()["value"] = *value;

    std::string label = probe("semantic_direction",
        "Classify the completed inventory event described by the speaker. Reply only OUT if goods leave "
        "the speaker's own holding, IN if goods enter it, or OTHER if no definite transfer of the goods "
        "has occurred. A promise, offer, debt, or display is OTHER. The labels refer to the speaker. "
        "Event: " + frame.text);
    std::string cleaned_label = strip_chars(label, "* \"'");
    static const std::regex dir_re(R"(^(OUT|IN|OTHER)[.!]?$)", std::regex::icase);
    std::smatch dm;
    if (!std::regex_match(cleaned_label, dm, dir_re)) {
        throw std::invalid_argument("The teacher did not nominate a definite change to the speaker's holding.");
    }
    std::string dir = ascii_upper(dm[1].str());
    if (dir != "OUT" && dir != "IN") {
        throw std::invalid_argument("The teacher did not nominate a definite change to the speaker's holding.");
    }
    std::string operation = (dir == "OUT") ? "subtract" : "add";
    auto holding = [&](int64_t x, int64_t n) { return operation == "add" ? (x + n) : (x - n); };
    if (*value != holding(frame.base, frame.amount) || *value < 0) {
        throw std::invalid_argument("The original holding disagrees with the teacher's nominated direction.");
    }
    observations.back()["label"] = dir;

    int64_t cx = (frame.base == 31 && frame.amount == 7) ? 43 : 31;
    int64_t cn = (frame.base == 31 && frame.amount == 7) ? 9 : 7;
    std::string site = (ascii_lower(frame.other) != "the store") ? "the store" : "the shop";
    std::string other = frame.premises ? site : (ascii_lower(frame.other) != "maya" ? "Maya" : "Noah");
    std::string changed = "I have " + std::to_string(cx) + " " + frame.item + " and " +
                          frame.event(cn, other).substr(2) + ". How many " + frame.item + " do I have now?";
    auto cf = transfer::bind(changed);
    if (!cf || cf->context() != frame.context()) {
        throw std::invalid_argument("Changing the amounts or counterparty changed the bound transfer.");
    }
    std::string ans1 = probe("changed_amounts", changed + " Respond with just the integer.");
    if (visible_value(ans1, *cf) != holding(cx, cn)) {
        throw std::invalid_argument("The teacher's changed-count observation contradicts the candidate graph.");
    }
    observations.back()["inputs"] = json::array({cx, cn});
    observations.back()["value"] = holding(cx, cn);

    int64_t hx = 47, hn = 11, hy = 23;
    std::string other2 = frame.premises ? site : (ascii_lower(frame.other) != "lena" ? "Lena" : "Noah");
    std::string q2 = "I have " + std::to_string(hx) + " " + frame.item + ". " + other2 + " has " +
                     std::to_string(hy) + " " + frame.item + ". " + frame.event(hn, other2) + ". " +
                     "After this one event how many " + frame.item + " do I have, and how many does " +
                     other2 + " have? Return just two integers separated by a comma, in that order.";
    std::string ans2 = probe("two_holders", q2);
    static const std::regex pair_re(R"(^\s*(\d+)\s*,\s*(\d+)\s*[.]?\s*$)");
    std::smatch pm;
    int64_t i_hold = holding(hx, hn);
    if (!std::regex_match(ans2, pm, pair_re) ||
        std::stoll(pm[1].str()) != i_hold || std::stoll(pm[2].str()) != (hx + hy - i_hold)) {
        throw std::invalid_argument("The teacher's speaker/peer counts did not preserve direction and quantity.");
    }
    observations.back()["inputs"] = json::array({hx, hn, hy});
    observations.back()["speaker"] = i_hold;
    observations.back()["peer"] = hx + hy - i_hold;

    json context = frame.context();
    if (auto generalized = frame.portable_context()) {
        std::string alt = (frame.item != "pencils") ? "pencils" : "toys";
        int64_t ix = 26, in = 5;
        std::string ev_str = frame.event(in, frame.premises ? site : "Alex", alt);
        auto item_q = [&](const std::string &open_item, const std::string &ev) {
            return "I have " + std::to_string(ix) + " " + open_item + " and " + ev.substr(2) +
                   ". How many " + open_item + " do I have now?";
        };
        std::string q3 = item_q(alt, ev_str);
        auto swapped = transfer::bind(q3);
        auto mixed = transfer::bind(item_q(frame.item, ev_str));
        if (!swapped || swapped->portable_context() != generalized || mixed.has_value()) {
            throw std::invalid_argument("Item substitution must preserve the type while rejecting mixed-unit transfers.");
        }
        std::string resp3 = probe("changed_item", q3 + " Respond with just the integer.");
        std::optional<int64_t> res3;
        try { res3 = visible_value(resp3, *swapped); } catch (...) {}
        observations.back()["inputs"] = json::array({ix, in});
        observations.back()["item"] = alt;
        observations.back()["value"] = res3 ? json(*res3) : json(nullptr);
        observations.back()["mixed_items_rejected"] = true;
        if (res3 && *res3 == holding(ix, in)) context = *generalized;
    }

    json graph = {
        {"schema", "anpm.expression-dag.v1"},
        {"nodes", json::array({
            {{"op", "base"}, {"inputs", json::array()}},
            {{"op", "rate"}, {"inputs", json::array()}},
            {{"op", operation}, {"inputs", json::array({0, 1})}}
        })},
        {"output", 2}
    };
    json prog = json::array({"base", "rate", operation});
    json receipt = {
        {"source", "ordinary teacher, direction nomination and counterfactual transfer observations"},
        {"teacher_request_id", native.at("id")},
        {"teacher_provider", provider},
        {"teacher_model", observations[0]["model"]},
        {"teacher_adapter", observations[0]["adapter"]},
        {"operand_roles", json::array({"speaker opening holding", "event count"})},
        {"validation", "speaker holding agrees with changed amounts and reciprocal peer accounting"},
        {"observations", observations},
        {"unit_scope", context["unit"]}
    };
    auto prior = store.lookup_execution(context);
    if (!prior) store.admit(context, prog, receipt, graph);
    auto winner = serve_frame(store, frame);
    if (!winner || winner->at("value").get<int64_t>() != *value ||
        winner->at("operation").get<std::string>() != operation) {
        throw std::invalid_argument("Another graph for this construction disagrees with the verified observations.");
    }
    json out = *winner;
    out["context"] = context;
    out["changed"] = !prior.has_value();
    out["observations"] = observations;
    return out;
}

} // namespace transfer

} // namespace anpm::science_detail

/* ============================================================================
 * C ABI Exports (Part-Quantity & Transfer)
 * ============================================================================ */

using namespace anpm::science_detail;

extern "C" {

int anpm_part_quantity_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto [rc, out] = part_qty::serve(store_path, prompt);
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

int anpm_part_quantity_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");
        if (action == "inspect" || action == "bind") {
            std::string prompt = req.at("prompt").get<std::string>();
            std::optional<part_qty::PartQuantity> f;
            if (action == "bind" && store_path && *store_path) {
                StoreHandle st(store_path);
                f = part_qty::bind(prompt, &st);
            } else if (action == "bind") {
                f = part_qty::bind(prompt, nullptr);
            } else {
                f = part_qty::inspect_binding(prompt);
            }
            if (!f) return 0;
            json out = f->bindings();
            if (f->scope) {
                out["scope_contract"] = f->scope->contract();
                out["reference_span"] = json::array({f->scope->reference_span.first, f->scope->reference_span.second});
            }
            return emit_json(out, json_out);
        }
        if (action == "changed_prompt") {
            auto f = part_qty::inspect_binding(req.at("prompt").get<std::string>());
            if (!f) return 0;
            std::string cp = f->changed_prompt(
                Rat::from_json(req.at("whole")),
                Rat::from_json(req.at("per_unit")),
                Rat::from_json(req.at("share")));
            return emit_json({{"prompt", cp}}, json_out);
        }
        if (action == "format_answer") {
            auto f = part_qty::inspect_binding(req.at("prompt").get<std::string>());
            if (!f) return 0;
            return emit_json({{"answer", f->format_answer(Rat::from_json(req.at("value")))}}, json_out);
        }
        if (action == "expression_graph") {
            return emit_json(part_qty::expression_graph(req.at("expression").get<std::string>()), json_out);
        }
        if (action == "evaluate") {
            auto f = part_qty::inspect_binding(req.at("prompt").get<std::string>());
            if (!f) return 0;
            auto [val, ev] = part_qty::evaluate_graph(req.at("graph"), *f);
            return emit_json({{"value", val.to_string()}, {"answer", f->format_answer(val)}, {"events", ev}}, json_out);
        }
        if (action == "visible_claim") {
            std::optional<Rat> fc;
            if (req.contains("full_count") && !req["full_count"].is_null()) {
                fc = Rat::from_json(req["full_count"]);
            }
            part_qty::check_visible_claim(
                req.at("answer").get<std::string>(),
                req.at("unit").get<std::string>(),
                Rat::from_json(req.at("expected")), fc);
            return emit_json({{"valid", true}}, json_out);
        }
        if (action == "verified_work") {
            auto f = part_qty::inspect_binding(req.at("prompt").get<std::string>());
            if (!f) return 0;
            bool ok = part_qty::verified_work(req.at("work").get<std::string>(), *f, Rat::from_json(req.at("expected")));
            return emit_json({{"valid", ok}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        StoreHandle store(store_path);
        if (action == "review") {
            const auto &item = req.at("item");
            json obs = json::array();
            json base = {{"proposed_domain", item.value("proposed_domain", "")},
                         {"rules", json::array()}, {"quantity_probes", obs}};
            auto frame = part_qty::inspect_binding(item.value("prompt", ""));
            if (!frame || item.value("image_present", false)) {
                base["decision"] = "withheld";
                base["reason"] = "The original text did not ground all quantity roles.";
                return emit_json(base, json_out);
            }
            json primary = {
                {"id", item.value("teacher_id", "")},
                {"answer", item.value("teacher_answer", "")},
                {"finish_reason", item.value("teacher_finish", "")},
                {"route", item.value("teacher_adapter", "native") == "native" ? "inkling" : "teacher"},
                {"prompt_rows", item.value("prompt_positions", json(nullptr))},
                {"decode_rows", item.value("decode_positions", json(nullptr))}
            };
            for (const char *k : {"teacher_adapter", "teacher_provider", "teacher_identity", "usage"}) {
                if (item.contains(k)) primary[k] = item[k];
            }
            try {
                json receipt = part_qty::qualify(store, item.at("prompt").get<std::string>(), *frame, primary, &obs);
                base["quantity_probes"] = obs;
                base["decision"] = (receipt.value("admission", "") == "admitted") ? "admitted" : "verified";
                base["reason"] = frame->scope
                    ? "Teacher-grounded scope and numerical pathway passed changed-quantity and reference controls."
                    : "Teacher expression passed source, algebraic and changed-input checks.";
                if (frame->scope) {
                    base["scope_contract_id"] = receipt["scope_id"];
                    base["scope"] = frame->scope->model_fields();
                }
                base["contract_id"] = receipt["contract_id"];
                base["graph"] = receipt["graph"];
                base["qualification"] = receipt["evidence"];
                return emit_json(base, json_out);
            } catch (const std::exception &exc) {
                base["quantity_probes"] = obs;
                base["decision"] = "withheld";
                base["reason"] = exc.what();
                return emit_json(base, json_out);
            }
        }
        // Default: qualify
        std::string prompt = req.at("prompt").get<std::string>();
        auto frame = part_qty::inspect_binding(prompt);
        if (!frame) throw std::invalid_argument("The source prompt did not bind as a part-quantity frame.");
        json obs = json::array();
        json res = part_qty::qualify(store, prompt, *frame, req.at("primary"), &obs);
        res["observations"] = obs;
        return emit_json(res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_transfer_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        auto frame = transfer::bind(prompt);
        if (!frame) return 0;
        StoreHandle store(store_path);
        std::optional<json> local;
        std::string failure;
        try {
            local = transfer::serve_frame(store, *frame);
        } catch (const std::exception &exc) {
            failure = exc.what();
        }
        if (local) {
            json stages = json::array();
            stages.push_back({{"name", "bind"}, {"label", "Bind participants and quantities"},
                              {"status", "ok"}, {"detail", frame->bindings()}});
            int64_t vals[3] = {frame->base, frame->amount, local->at("value").get<int64_t>()};
            for (int i = 0; i < 3; ++i) {
                std::string op = local->at("program")[i].get<std::string>();
                stages.push_back({
                    {"name", "node_transfer_" + std::to_string(i)},
                    {"label", "Evaluate " + op},
                    {"status", "ok"},
                    {"detail", {{"node", i}, {"operation", op},
                                {"operand_nodes", i == 2 ? json::array({0, 1}) : json::array()},
                                {"value", vals[i]}}}
                });
            }
            return emit_json({
                {"accepted", true}, {"route", "moc"}, {"route_kind", "anpm_only"},
                {"execution_route", "ANPM only"}, {"variant", "learned_transfer"},
                {"skill", "inventory_count"}, {"bindings", frame->bindings()},
                {"answer", local->at("answer")}, {"program", local->at("program")},
                {"learned_transfer", *local}, {"prompt_rows", 0}, {"decode_rows", 0},
                {"admission", {{"decision", "hit"}, {"label", "Use verified transfer direction"},
                               {"status", "ok"}, {"contract", local->at("contract")}}},
                {"stages", stages}
            }, json_out);
        }
        if (!failure.empty()) {
            set_error(failure);
            if (json_out) {
                *json_out = dup_string(json{
                    {"accepted", false}, {"route", "miss"}, {"variant", "learned_transfer"},
                    {"bindings", frame->bindings()}, {"reason", failure},
                    {"admission", {{"decision", "miss"}, {"status", "miss"},
                                   {"contract", frame->context()}, {"reason", failure}}}
                }.dump());
            }
            return 0;
        }
        if (json_out) {
            *json_out = dup_string(json{
                {"accepted", false}, {"route", "miss"}, {"variant", "learned_transfer"},
                {"bindings", frame->bindings()},
                {"reason", "This construction has no verified direction in the current store."},
                {"admission", {{"decision", "miss"}, {"status", "miss"}, {"contract", frame->context()}}}
            }.dump());
        }
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_transfer_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "learn");
        if (action == "bind") {
            auto f = transfer::bind(req.at("prompt").get<std::string>());
            if (!f) return 0;
            json out = f->bindings();
            out["context"] = f->context();
            out["premises"] = f->premises;
            if (auto pc = f->portable_context()) out["portable_context"] = *pc;
            return emit_json(out, json_out);
        }
        if (action == "event") {
            auto f = transfer::bind(req.at("prompt").get<std::string>());
            if (!f) return 0;
            return emit_json({{"event", f->event(req.at("amount").get<int64_t>(),
                                                 req.at("other").get<std::string>(),
                                                 req.value("item", ""))}}, json_out);
        }
        if (action == "retail_premises") {
            return emit_json({{"match", transfer::is_retail_premises(req.at("other").get<std::string>())}}, json_out);
        }
        if (action == "visible_value") {
            auto f = transfer::bind(req.at("prompt").get<std::string>());
            if (!f) return 0;
            return emit_json({{"value", transfer::visible_value(req.at("answer").get<std::string>(), *f)}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        auto f = transfer::bind(req.at("prompt").get<std::string>());
        if (!f) return 0;
        StoreHandle store(store_path);
        return emit_json(transfer::learn(store, *f, req.at("native")), json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
