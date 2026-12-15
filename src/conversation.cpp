#include "engine_internal.hpp"

#include <sys/stat.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <numeric>
#include <regex>
#include <sstream>

namespace anpm::eng {

/* ============================================================================
 * Unit Inflection Grammar (moc_count_lesson.unit_forms)
 * ============================================================================ */

std::pair<std::string, std::string> unit_forms(std::string_view word_sv) {
    std::string word(word_sv);
    if (word.empty()) return {"", ""};

    static const std::unordered_set<std::string> kInvariant = {
        "fish", "sheep", "deer", "species", "series", "aircraft", "means", "news",
        "kg",   "g",     "mg",   "km",      "m",      "cm",       "mm",    "l",
        "ml",   "hz",    "khz",  "mhz"};
    if (kInvariant.count(word)) return {word, word};

    static const std::vector<std::pair<std::string, std::string>> kIrregular = {
        {"people", "person"}, {"children", "child"}, {"teeth", "tooth"},
        {"feet", "foot"},     {"mice", "mouse"},     {"geese", "goose"},
        {"men", "man"},       {"women", "woman"}};
    for (const auto &[plural, singular] : kIrregular) {
        if (word == plural || word == singular) return {singular, plural};
    }

    auto ends = [&](std::string_view suf) {
        return word.size() >= suf.size() &&
               word.compare(word.size() - suf.size(), suf.size(), suf) == 0;
    };

    if (ends("ies") && word.size() > 3) {
        static const std::unordered_set<std::string> kIeKeep = {
            "cookies", "pies", "ties", "brownies", "movies"};
        std::string singular =
            kIeKeep.count(word) ? word.substr(0, word.size() - 1)
                                : word.substr(0, word.size() - 3) + "y";
        return {singular, word};
    }
    if (ends("ches") || ends("shes") || ends("sses") || ends("xes") || ends("zzes") ||
        word == "buses" || word == "statuses") {
        return {word.substr(0, word.size() - 2), word};
    }
    if (ends("s") && !ends("ss") && !ends("us") && !ends("is")) {
        return {word.substr(0, word.size() - 1), word};
    }
    if (word.size() > 1 && ends("y")) {
        char prev = word[word.size() - 2];
        if (prev != 'a' && prev != 'e' && prev != 'i' && prev != 'o' && prev != 'u') {
            return {word, word.substr(0, word.size() - 1) + "ies"};
        }
    }
    if (ends("ch") || ends("sh") || ends("s") || ends("x") || ends("z")) {
        return {word, word + "es"};
    }
    return {word, word + "s"};
}

std::string unit_key(std::string_view unit) {
    return unit_forms(ascii_lower(unit)).second;
}

std::string count_phrase(int64_t count, std::string_view item) {
    auto [singular, plural] = unit_forms(item);
    return std::to_string(count) + " " + (count == 1 ? singular : plural);
}

/* ============================================================================
 * Parsing Helpers for Count & Transfer Frames
 * ============================================================================ */

namespace {

bool is_word_ascii(std::string_view s, size_t min_len = 1, size_t max_len = 1000) {
    if (s.size() < min_len || s.size() > max_len) return false;
    for (char c : s) {
        if (!is_ascii_alpha(c)) return false;
    }
    return true;
}

bool parse_bounded_nonneg_int(std::string_view s, int64_t &out, size_t max_digits = 9) {
    if (s.empty() || s.size() > max_digits) return false;
    if (s.size() > 1 && s[0] == '0') return false;
    int64_t v = 0;
    for (char c : s) {
        if (!is_ascii_digit(c)) return false;
        v = v * 10 + (c - '0');
    }
    out = v;
    return true;
}

bool match_person_exact(std::string_view s) {
    std::string low = ascii_lower(s);
    if (low == "another person" || low == "someone" || low == "someone else" ||
        low == "somebody" || low == "somebody else") {
        return true;
    }
    /* (?:a|my) (?:friend|neighbou?r|parent|sibling|colleague) */
    for (std::string_view det : {"a ", "my "}) {
        if (low.size() > det.size() && low.compare(0, det.size(), det) == 0) {
            std::string_view rest(low.data() + det.size(), low.size() - det.size());
            if (rest == "friend" || rest == "neighbor" || rest == "neighbour" ||
                rest == "parent" || rest == "sibling" || rest == "colleague") {
                return true;
            }
        }
    }
    /* Case-sensitive proper name: [A-Z][a-z]{1,39} */
    if (s.size() >= 2 && s.size() <= 40 && s[0] >= 'A' && s[0] <= 'Z') {
        for (size_t i = 1; i < s.size(); ++i) {
            if (!(s[i] >= 'a' && s[i] <= 'z')) return false;
        }
        return true;
    }
    return false;
}

const std::unordered_set<std::string> &non_donors() {
    static const std::unordered_set<std::string> kSet = {
        "me",      "mine",       "myself",     "self", "my",  "nobody", "noone",
        "none",    "nowhere",    "them",       "themself", "themselves", "us",
        "you",     "him",        "her",        "it",   "i"};
    return kSet;
}

const std::unordered_set<std::string> &blocked_cues() {
    static const std::unordered_set<std::string> kSet = {
        "not", "never",  "maybe", "possibly", "might",  "could",   "would",  "should",
        "may", "will",   "if",    "owe",      "promise", "plan",   "intend", "wish"};
    return kSet;
}

const std::unordered_set<std::string> &retail_premises_set() {
    static const std::unordered_set<std::string> kTerms = [] {
        std::unordered_set<std::string> out;
        std::vector<std::filesystem::path> candidates = {
            "/home/david/projects/anpm/scripts/data/retail-premises.txt",
            "scripts/data/retail-premises.txt",
        };
        if (const char *root = std::getenv("ANPM_ROOT")) {
            candidates.insert(candidates.begin(),
                              std::filesystem::path(root) / "scripts/data/retail-premises.txt");
        }
        for (const auto &p : candidates) {
            std::ifstream in(p);
            if (!in) continue;
            std::string line;
            while (std::getline(in, line)) {
                line = trim_ws(line);
                if (!line.empty() && line[0] != '#') out.insert(ascii_lower(line));
            }
            if (!out.empty()) break;
        }
        if (out.empty()) {
            /* Minimal safe fallback if data file is unavailable */
            for (const char *w : {"bakery", "bookshop", "bookstore", "boutique", "butcher shop",
                                  "cafe", "coffee shop", "corner shop", "deli", "department store",
                                  "drugstore", "farm stand", "florist", "gift shop", "grocery",
                                  "grocery store", "hardware store", "market", "minimart",
                                  "newsstand", "pharmacy", "shop", "store", "supermarket",
                                  "toy shop", "toy store"}) {
                out.insert(w);
            }
        }
        return out;
    }();
    return kTerms;
}

bool is_retail_premises(std::string_view other) {
    std::string phrase = ascii_lower(other);
    for (std::string_view art : {"a ", "an ", "the "}) {
        if (phrase.size() > art.size() && phrase.compare(0, art.size(), art) == 0) {
            phrase.erase(0, art.size());
            break;
        }
    }
    const auto &terms = retail_premises_set();
    if (terms.count(phrase)) return true;
    size_t sp = phrase.rfind(' ');
    if (sp == std::string::npos) return false;
    std::string prefix = phrase.substr(0, sp);
    std::string head = phrase.substr(sp + 1);
    std::string suffix = " " + head;
    int matches = 0;
    for (const auto &word : terms) {
        if (word.size() == phrase.size() + 1 && word.size() >= suffix.size() &&
            word.compare(word.size() - suffix.size(), suffix.size(), suffix) == 0) {
            for (size_t i = 0; i <= prefix.size(); ++i) {
                std::string candidate = word.substr(0, i) + word.substr(i + 1);
                if (candidate == phrase) {
                    ++matches;
                    break;
                }
            }
        }
    }
    return matches == 1;
}

struct FormMatch {
    std::string form; /* "oblique" or "double_object" */
    std::string cue;
    int64_t amount = 0;
    std::string second;
    std::string link;
    std::string other;
};

/* Parse CUE at start of text: WORD (?:\s+(?:away|back|over|out))? */
bool consume_cue(std::string_view s, size_t &pos, std::string &cue_out) {
    size_t n = s.size();
    size_t p = pos;
    size_t w0 = p;
    while (p < n && is_ascii_alpha(s[p])) ++p;
    if (p == w0) return false;
    std::string cue(s.substr(w0, p - w0));
    size_t saved = p;
    while (p < n && is_ascii_space(s[p])) ++p;
    if (p > saved) {
        size_t w1 = p;
        while (p < n && is_ascii_alpha(s[p])) ++p;
        std::string part = ascii_lower(s.substr(w1, p - w1));
        if (part == "away" || part == "back" || part == "over" || part == "out") {
            cue = std::string(s.substr(w0, p - w0));
            pos = p;
            cue_out = collapse_ws(cue);
            return true;
        }
    }
    pos = saved;
    cue_out = cue;
    return true;
}

/* Parse AMOUNT: (0|[1-9][0-9]{0,8})(?:\s+(?:more\s+)?(of them|of those|them|more|WORD))?
   Returns all valid parse endpoints so callers can match trailing tokens greedily or non-greedily. */
struct AmountParse {
    int64_t amount = 0;
    std::string second;
    size_t end = 0;
};

std::vector<AmountParse> parse_amount_options(std::string_view s, size_t pos) {
    std::vector<AmountParse> res;
    size_t n = s.size();
    size_t p = pos;
    while (p < n && is_ascii_digit(s[p])) ++p;
    int64_t num = 0;
    if (!parse_bounded_nonneg_int(s.substr(pos, p - pos), num, 9)) return res;

    /* Try with optional second noun phrase first (greedy like Python regex), then bare number */
    size_t after_num = p;
    size_t q = after_num;
    while (q < n && is_ascii_space(s[q])) ++q;
    if (q > after_num && q < n) {
        size_t q2 = q;
        /* optional "more\s+" */
        size_t m_end = q;
        while (m_end < n && is_ascii_alpha(s[m_end])) ++m_end;
        bool had_more_prefix = false;
        if (ascii_lower(s.substr(q, m_end - q)) == "more") {
            size_t after_more = m_end;
            while (after_more < n && is_ascii_space(s[after_more])) ++after_more;
            if (after_more > m_end && after_more < n) {
                q2 = after_more;
                had_more_prefix = true;
            }
        }
        auto try_second_at = [&](size_t start_sec) {
            std::string_view tail = s.substr(start_sec);
            std::string low_tail = ascii_lower(tail);
            for (std::string_view multi : {"of them", "of those"}) {
                if (low_tail.size() >= multi.size() &&
                    low_tail.compare(0, multi.size(), multi) == 0 &&
                    (low_tail.size() == multi.size() || !is_ascii_alnum(low_tail[multi.size()]))) {
                    res.push_back({num, std::string(tail.substr(0, multi.size())),
                                   start_sec + multi.size()});
                    return;
                }
            }
            size_t wend = start_sec;
            while (wend < n && is_ascii_alpha(s[wend])) ++wend;
            if (wend > start_sec) {
                res.push_back({num, std::string(s.substr(start_sec, wend - start_sec)), wend});
            }
        };
        if (had_more_prefix) try_second_at(q2);
        try_second_at(q);
    }
    res.push_back({num, "", after_num});
    return res;
}

std::optional<FormMatch> match_transfer_form(std::string_view tail) {
    /* 1. Oblique: CUE \s+ AMOUNT \s+ (to|from) \s+ OTHER(1..5 words) */
    {
        size_t pos = 0;
        std::string cue;
        if (consume_cue(tail, pos, cue)) {
            size_t sp = pos;
            while (sp < tail.size() && is_ascii_space(tail[sp])) ++sp;
            if (sp > pos) {
                auto opts = parse_amount_options(tail, sp);
                for (const auto &opt : opts) {
                    size_t p = opt.end;
                    size_t sp2 = p;
                    while (sp2 < tail.size() && is_ascii_space(tail[sp2])) ++sp2;
                    if (sp2 == p) continue;
                    size_t lend = sp2;
                    while (lend < tail.size() && is_ascii_alpha(tail[lend])) ++lend;
                    std::string link = ascii_lower(tail.substr(sp2, lend - sp2));
                    if (link != "to" && link != "from") continue;
                    size_t sp3 = lend;
                    while (sp3 < tail.size() && is_ascii_space(tail[sp3])) ++sp3;
                    if (sp3 == lend || sp3 >= tail.size()) continue;
                    std::string_view other_sv = tail.substr(sp3);
                    auto words = split_ws(other_sv);
                    if (words.empty() || words.size() > 5) continue;
                    bool all_alpha = true;
                    for (const auto &w : words) {
                        if (!is_word_ascii(w)) {
                            all_alpha = false;
                            break;
                        }
                    }
                    if (!all_alpha) continue;
                    return FormMatch{"oblique", cue, opt.amount, opt.second, link,
                                     collapse_ws(other_sv)};
                }
            }
        }
    }
    /* 2. Double object: CUE \s+ PERSON \s+ AMOUNT */
    {
        size_t pos = 0;
        std::string cue;
        if (consume_cue(tail, pos, cue)) {
            size_t sp = pos;
            while (sp < tail.size() && is_ascii_space(tail[sp])) ++sp;
            if (sp > pos) {
                /* Try splitting remaining text into PERSON + \s+ AMOUNT.
                   PERSON has at most 2 words ("another person", "a friend", "Kim", etc.) */
                size_t n = tail.size();
                for (size_t split = sp + 1; split < n; ++split) {
                    if (!is_ascii_space(tail[split])) continue;
                    std::string cand_other = trim_ws(tail.substr(sp, split - sp));
                    if (!match_person_exact(cand_other)) continue;
                    size_t amt_start = split;
                    while (amt_start < n && is_ascii_space(tail[amt_start])) ++amt_start;
                    auto opts = parse_amount_options(tail, amt_start);
                    for (const auto &opt : opts) {
                        if (opt.end == n) {
                            return FormMatch{"double_object", cue, opt.amount, opt.second, "",
                                             std::move(cand_other)};
                        }
                    }
                }
            }
        }
    }
    return std::nullopt;
}

/* Match moc_transfer_learning.QUESTION at the end of tail */
struct QuestionSuffix {
    size_t start = 0;
    std::string asked;
};

std::optional<QuestionSuffix> search_transfer_question(std::string_view tail) {
    /* [.,;?!]?\s*(?:how many(?:\s+(?P<asked>(?!(?:do|are|remain|i)\b)[a-z]+))?\s+
       (?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?:\s+(?:now|left|in total|altogether))?
       |are left|remain)|what(?:'s| is) my (?:new |current )?(?:total|count))[?.!]*\s*$ */
    static const std::regex kQ(
        R"(([.,;?!]?\s*(?:how many(?:\s+([a-z]+))?\s+(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?:\s+(?:now|left|in total|altogether))?|are left|remain)|what(?:'s| is) my (?:new |current )?(?:total|count))[?.!]*\s*)$)",
        std::regex::icase | std::regex::ECMAScript);
    std::string s(tail);
    std::smatch m;
    if (!std::regex_search(s, m, kQ)) return std::nullopt;
    std::string asked = m[2].matched ? ascii_lower(m[2].str()) : "";
    if (asked == "do" || asked == "are" || asked == "remain" || asked == "i") {
        /* Re-check without optional asked group */
        static const std::regex kQNoAsked(
            R"(([.,;?!]?\s*(?:how many\s+(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?:\s+(?:now|left|in total|altogether))?|are left|remain)|what(?:'s| is) my (?:new |current )?(?:total|count))[?.!]*\s*)$)",
            std::regex::icase | std::regex::ECMAScript);
        if (!std::regex_search(s, m, kQNoAsked)) return std::nullopt;
        return QuestionSuffix{static_cast<size_t>(m.position(1)), ""};
    }
    return QuestionSuffix{static_cast<size_t>(m.position(1)), asked};
}

} // namespace

/* ============================================================================
 * moc_count_lesson.bind & parse_count_claim
 * ============================================================================ */

std::string CountFrameCpp::changed_prompt(int64_t new_base, int64_t new_delta) const {
    std::string out = text;
    std::vector<std::tuple<size_t, size_t, std::string>> edits;
    edits.push_back({base_start, base_end, std::to_string(new_base)});
    edits.push_back({delta_start, delta_end, std::to_string(new_delta)});
    if (context.value("frame", "") == "single-owner-external-receipt-v1") {
        auto [sing, plur] = unit_forms(unit);
        auto check_slot = [&](size_t s, size_t e, std::string_view orig, int64_t cnt) {
            std::string lo = ascii_lower(orig);
            if (!lo.empty() && (lo == sing || lo == plur)) {
                edits.push_back({s, e, cnt == 1 ? sing : plur});
            }
        };
        if (unit_end > unit_start) {
            check_slot(unit_start, unit_end, text.substr(unit_start, unit_end - unit_start),
                       new_base);
        }
        if (has_second && second_end > second_start) {
            check_slot(second_start, second_end, second_text, new_delta);
        }
    }
    std::sort(edits.begin(), edits.end(),
              [](const auto &a, const auto &b) { return std::get<0>(a) > std::get<0>(b); });
    for (const auto &[s, e, val] : edits) {
        out.replace(s, e - s, val);
    }
    return out;
}

std::string CountFrameCpp::format_answer(int64_t value) const {
    auto [singular, plural] = unit_forms(unit);
    std::string u = (std::llabs(value) == 1) ? singular : plural;
    std::string qty = u.empty() ? std::to_string(value) : (std::to_string(value) + " " + u);
    if (context.value("frame", "") == "single-owner-external-receipt-v1") {
        return qty + " now.";
    }
    return qty + (explicit_op.empty() ? " left." : ".");
}

std::optional<CountFrameCpp> bind_count_cpp(std::string_view prompt) {
    std::string trimmed = trim_ws(prompt);
    if (trimmed.empty()) return std::nullopt;

    /* 1. STORY pattern */
    static const std::regex kStory(
        R"(^(?:if\s+)?i\s+(?:have|had|start(?:ed)? with)\s+(0|[1-9][0-9]{0,8})\s+([a-z]+))"
        R"((?:[\s,;.]+(?:and\s+)?(?:then\s+)?i\s+|[\s,;.]+(?:and(?:\s+then)?|then)\s+))"
        R"(([a-z]+(?:\s+away)?)\s+(0|[1-9][0-9]{0,8}))"
        R"((?:\s+(?:(more)\s+)?(of them|of those|more|[a-z]+))?)"
        R"((?:\s+from\s+((?:another person|someone(?: else)?|somebody(?: else)?|(?:a|my) (?:friend|neighbou?r|parent|sibling|colleague)|[A-Za-z][a-z]{1,39})))?)"
        R"([\s,;.]+\s*how many(?:\s+([a-z]+))?\s+(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?: left| now| in total| altogether)?|are left|remain|are remaining)\s*[?.!]*$)",
        std::regex::icase | std::regex::ECMAScript);
    std::smatch m;
    if (std::regex_match(trimmed, m, kStory)) {
        std::string base_s = m[1].str();
        std::string unit_s = ascii_lower(m[2].str());
        std::string action = collapse_ws(ascii_lower(m[3].str()));
        std::string delta_s = m[4].str();
        std::string extra = m[5].matched ? ascii_lower(m[5].str()) : "";
        std::string second = m[6].matched ? ascii_lower(m[6].str()) : "";
        std::string source = m[7].matched ? m[7].str() : "";
        std::string asked = m[8].matched ? ascii_lower(m[8].str()) : "";

        /* Check negative lookahead on asked: (?!(?:do|i|are|remain)\b) */
        if (asked == "do" || asked == "i" || asked == "are" || asked == "remain") {
            /* Re-run without asked capture */
            static const std::regex kStoryNoAsked(
                R"(^(?:if\s+)?i\s+(?:have|had|start(?:ed)? with)\s+(0|[1-9][0-9]{0,8})\s+([a-z]+))"
                R"((?:[\s,;.]+(?:and\s+)?(?:then\s+)?i\s+|[\s,;.]+(?:and(?:\s+then)?|then)\s+))"
                R"(([a-z]+(?:\s+away)?)\s+(0|[1-9][0-9]{0,8}))"
                R"((?:\s+(?:(more)\s+)?(of them|of those|more|[a-z]+))?)"
                R"((?:\s+from\s+((?:another person|someone(?: else)?|somebody(?: else)?|(?:a|my) (?:friend|neighbou?r|parent|sibling|colleague)|[A-Za-z][a-z]{1,39})))?)"
                R"([\s,;.]+\s*how many\s+(?:(?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?: left| now| in total| altogether)?|are left|remain|are remaining)\s*[?.!]*$)",
                std::regex::icase | std::regex::ECMAScript);
            if (!std::regex_match(trimmed, m, kStoryNoAsked)) return std::nullopt;
            base_s = m[1].str();
            unit_s = ascii_lower(m[2].str());
            action = collapse_ws(ascii_lower(m[3].str()));
            delta_s = m[4].str();
            extra = m[5].matched ? ascii_lower(m[5].str()) : "";
            second = m[6].matched ? ascii_lower(m[6].str()) : "";
            source = m[7].matched ? m[7].str() : "";
            asked.clear();
        }

        if (!source.empty() && !match_person_exact(source)) return std::nullopt;

        auto forms = unit_forms(unit_s);
        bool sec_ok = (second.empty() || second == "of them" || second == "of those" ||
                       second == "more" || second == forms.first || second == forms.second);
        bool ask_ok = (asked.empty() || asked == forms.first || asked == forms.second);
        if (!sec_ok || !ask_ok) return std::nullopt;

        json ctx = {{"domain", "inventory_count"},
                    {"operation", "one_change"},
                    {"frame", "single-owner-count-v1"},
                    {"unit", forms.second},
                    {"action", action},
                    {"change_modifier", second == "more" ? "more" : ""}};
        if (!source.empty()) {
            static const std::unordered_map<std::string, std::string> kReceiptVerbs = {
                {"get", "get"}, {"got", "get"}, {"receive", "receive"}, {"received", "receive"}};
            auto it = kReceiptVerbs.find(action);
            if (it == kReceiptVerbs.end() || non_donors().count(ascii_lower(source))) {
                return std::nullopt;
            }
            ctx["frame"] = "single-owner-external-receipt-v1";
            ctx["action"] = it->second;
            ctx["change_modifier"] = "";
        } else if (!extra.empty()) {
            return std::nullopt;
        }
        CountFrameCpp f;
        f.text = trimmed;
        f.context = std::move(ctx);
        f.unit = unit_s;
        f.base = std::stoll(base_s);
        f.delta = std::stoll(delta_s);
        f.base_start = static_cast<size_t>(m.position(1));
        f.base_end = f.base_start + static_cast<size_t>(m.length(1));
        f.unit_start = static_cast<size_t>(m.position(2));
        f.unit_end = f.unit_start + static_cast<size_t>(m.length(2));
        f.delta_start = static_cast<size_t>(m.position(4));
        f.delta_end = f.delta_start + static_cast<size_t>(m.length(4));
        if (m[6].matched) {
            f.has_second = true;
            f.second_start = static_cast<size_t>(m.position(6));
            f.second_end = f.second_start + static_cast<size_t>(m.length(6));
            f.second_text = m[6].str();
        }
        return f;
    }

    /* 2. EXPRESSION pattern (normalize unicode minus to ASCII -) */
    std::string norm = replace_all(trimmed, "\xe2\x88\x92", "-");
    static const std::regex kExpr(
        R"(^(?:what\s+is\s+)?(0|[1-9][0-9]{0,8})(?:\s+([a-z]+))?\s*(\+|-|\bminus\b|\bplus\b)\s*(0|[1-9][0-9]{0,8})(?:\s+([a-z]+))?\s*[?.!]*$)",
        std::regex::icase | std::regex::ECMAScript);
    if (std::regex_match(norm, m, kExpr)) {
        std::string unit_s = m[2].matched ? ascii_lower(m[2].str()) : "";
        std::string sec_s = m[5].matched ? ascii_lower(m[5].str()) : "";
        auto forms = unit_forms(unit_s);
        if (sec_s == forms.first || sec_s == forms.second) {
            std::string act = ascii_lower(m[3].str());
            std::string op = (act == "+" || act == "plus") ? "add" : "subtract";
            CountFrameCpp f;
            f.text = norm;
            f.context = {{"domain", "integer_expression"},
                         {"operation", op},
                         {"frame", "equal-unit-integer-v1"}};
            f.unit = unit_s;
            f.explicit_op = op;
            f.base = std::stoll(m[1].str());
            f.delta = std::stoll(m[4].str());
            f.base_start = static_cast<size_t>(m.position(1));
            f.base_end = f.base_start + static_cast<size_t>(m.length(1));
            f.delta_start = static_cast<size_t>(m.position(4));
            f.delta_end = f.delta_start + static_cast<size_t>(m.length(4));
            return f;
        }
    }
    return std::nullopt;
}

int64_t parse_count_claim_cpp(std::string_view answer, const CountFrameCpp &frame) {
    std::string text = trim_ws(replace_all(
        replace_all(replace_all(answer, "**", ""), "\xe2\x88\x92", "-"), "\xe2\x80\x99", "'"));
    std::optional<int64_t> witness_value;

    static const std::regex kWitness(
        R"(^(.+?)\s*\(\s*(\d+)\s*([+-])\s*(\d+)(?:\s*=\s*(-?\d+))?\s*\)[.!]?$)",
        std::regex::icase | std::regex::ECMAScript);
    std::smatch wm;
    if (std::regex_match(text, wm, kWitness)) {
        std::string op = (wm[3].str() == "+") ? "add" : "subtract";
        int64_t left = std::stoll(wm[2].str());
        int64_t right = std::stoll(wm[4].str());
        int64_t wv = (op == "add") ? (left + right) : (left - right);
        if (left != frame.base || right != frame.delta ||
            (wm[5].matched && wv != std::stoll(wm[5].str())) ||
            (!frame.explicit_op.empty() && op != frame.explicit_op)) {
            throw std::invalid_argument(
                "The teacher's arithmetic witness conflicts with the bound counts.");
        }
        witness_value = wv;
        text = wm[1].str();
    }

    auto [sing, plur] = unit_forms(frame.unit);
    std::string unit_pat;
    if (!frame.unit.empty()) {
        std::vector<std::string> vars;
        vars.push_back(sing);
        if (plur != sing) vars.push_back(plur);
        std::sort(vars.begin(), vars.end(),
                  [](const auto &a, const auto &b) { return a.size() > b.size(); });
        unit_pat = R"(\s+(?:)" + vars[0] + (vars.size() > 1 ? ("|" + vars[1]) : "") + ")";
    }

    std::string claim_pat =
        R"(^(?:(?:you(?: would| now| still|'d| will)? have|there (?:is|are|would be)|you(?: are|'re) left with|you end up with)\s+)?(-?[0-9]+))" +
        unit_pat + R"((?:\s+(?:left|remaining|in total|now))?[.!]?$)";
    std::regex kClaim(claim_pat, std::regex::icase | std::regex::ECMAScript);
    std::smatch cm;
    if (std::regex_match(text, cm, kClaim)) {
        int64_t val = std::stoll(cm[1].str());
        if (!witness_value || val == *witness_value) return val;
    }
    if (witness_value) {
        throw std::invalid_argument("The teacher's count disagrees with its arithmetic witness.");
    }
    if (!frame.explicit_op.empty()) {
        std::string op_re = (frame.explicit_op == "add") ? R"(\+)" : "-";
        std::string eq_pat = "^" + std::to_string(frame.base) + "(?:" + unit_pat + R"()?\s*)" +
                             op_re + R"(\s*)" + std::to_string(frame.delta) + "(?:" + unit_pat +
                             R"()?\s*=\s*(-?[0-9]+)(?:)" + unit_pat + R"()?[.]?$)";
        /* Allow optional ! at end too */
        eq_pat = "^" + std::to_string(frame.base) + "(?:" + unit_pat + R"()?\s*)" + op_re +
                 R"(\s*)" + std::to_string(frame.delta) + "(?:" + unit_pat +
                 R"()?\s*=\s*(-?[0-9]+)(?:)" + unit_pat + R"()?[!.?]?$)";
        std::regex kEq(eq_pat, std::regex::icase | std::regex::ECMAScript);
        if (std::regex_match(text, cm, kEq)) {
            return std::stoll(cm[1].str());
        }
    }
    throw std::invalid_argument(
        "The teacher's visible answer did not verify a single result for the bound inputs.");
}

/* ============================================================================
 * moc_transfer_learning.bind
 * ============================================================================ */

std::optional<TransferFrameCpp> bind_transfer_cpp(std::string_view prompt) {
    if (prompt.empty() || prompt.size() > 1024) return std::nullopt;
    std::string text = collapse_ws(prompt);

    static const std::regex kStart(
        R"(^(?:if\s+)?i\s+(?:have|had|start(?:ed)?\s+with)\s+(0|[1-9][0-9]{0,8})\s+([a-z]+))"
        R"((?:\s+(?:and|then)\s+(?:then\s+)?(?:i\s+)?|\s*[,;.]\s*(?:and\s+)?(?:then\s+)?i\s+))"
        R"((.+)$)",
        std::regex::icase | std::regex::ECMAScript);
    std::smatch sm;
    if (!std::regex_match(text, sm, kStart)) return std::nullopt;

    int64_t x = std::stoll(sm[1].str());
    std::string item = unit_forms(ascii_lower(sm[2].str())).second;
    std::string tail = sm[3].str();
    auto forms = unit_forms(item);

    auto q_suf = search_transfer_question(tail);
    if (q_suf) {
        if (!q_suf->asked.empty() && q_suf->asked != forms.first && q_suf->asked != forms.second) {
            return std::nullopt;
        }
        tail = trim_ws(tail.substr(0, q_suf->start));
    } else {
        if (tail.find('?') != std::string::npos) return std::nullopt;
        std::string low_text = ascii_lower(text);
        if (low_text.size() >= 3 && low_text.compare(0, 3, "if ") == 0) return std::nullopt;
        if (!tail.empty() && tail.back() == '.') {
            tail = trim_ws(tail.substr(0, tail.size() - 1));
        }
    }

    auto fm = match_transfer_form(tail);
    if (!fm) return std::nullopt;

    std::string cue = ascii_lower(fm->cue);
    std::string other = fm->other;
    bool premises = false;
    if (!match_person_exact(other)) {
        premises = (fm->form == "oblique") && is_retail_premises(other);
        if (!premises) return std::nullopt;
    }

    std::string second = ascii_lower(fm->second);
    bool sec_ok = (second.empty() || second == "of them" || second == "of those" ||
                   second == "them" || second == "more" || second == forms.first ||
                   second == forms.second);
    if (!sec_ok) return std::nullopt;
    if (non_donors().count(ascii_lower(other))) return std::nullopt;

    auto cue_words = split_ws(cue);
    if (cue_words.empty() || blocked_cues().count(cue_words[0])) return std::nullopt;

    return TransferFrameCpp{text, x, fm->amount, item, cue, other, fm->link, fm->form, premises};
}

/* ============================================================================
 * moc_conversation.py Implementation
 * ============================================================================ */

namespace {

constexpr size_t MAX_ITEMS = 16;
constexpr size_t MAX_STEPS = 8;
constexpr const char *ITEM_LIMIT =
    "This conversation has reached its item limit. Start a new conversation for more items.";

std::optional<std::string> transfer_item(const std::string &question) {
    if (auto frame = bind_transfer_cpp(question)) {
        return unit_key(frame->item);
    }
    if (auto old = bind_count_cpp(question)) {
        if (old->context.value("domain", "") == "inventory_count") {
            return unit_key(old->unit);
        }
    }
    return std::nullopt;
}

std::optional<std::pair<std::string, int64_t>> verified_value(const json &run) {
    if (run.contains("learned_transfer") && run["learned_transfer"].is_object()) {
        const auto &lt = run["learned_transfer"];
        if (lt.contains("verified") && lt["verified"].is_boolean() && lt["verified"].get<bool>() &&
            lt.value("owner", "") == "speaker" && lt.contains("value") &&
            lt["value"].is_number_integer() && !lt["value"].is_boolean() &&
            lt.contains("unit") && lt["unit"].is_string()) {
            int64_t v = lt["value"].get<int64_t>();
            if (v >= 0 && v <= 999999999) {
                return std::make_pair(unit_key(lt["unit"].get<std::string>()), v);
            }
        }
    }
    if (run.value("skill", "") == "inventory_count") {
        json gate = (run.contains("admission") && run["admission"].is_object()) ? run["admission"]
                                                                                : json::object();
        std::string dec = gate.value("decision", "");
        std::optional<int64_t> val;
        if (dec == "admitted" && gate.contains("observations") && gate["observations"].is_array() &&
            !gate["observations"].empty() && gate["observations"][0].is_object()) {
            const auto &obs0 = gate["observations"][0];
            if (obs0.contains("result") && obs0["result"].is_number_integer() &&
                !obs0["result"].is_boolean()) {
                val = obs0["result"].get<int64_t>();
            }
        } else if (dec == "hit" && run.contains("stages") && run["stages"].is_array()) {
            std::vector<int64_t> outputs;
            for (const auto &s : run["stages"]) {
                if (s.is_object() && s.value("name", "") == "node_count_2" &&
                    s.value("status", "") == "ok" && s.contains("details") &&
                    s["details"].is_object() && s["details"].contains("value") &&
                    s["details"]["value"].is_number_integer() &&
                    !s["details"]["value"].is_boolean()) {
                    outputs.push_back(s["details"]["value"].get<int64_t>());
                }
            }
            if (outputs.size() == 1) val = outputs[0];
        } else {
            return std::nullopt;
        }
        std::string item;
        if (run.contains("bindings") && run["bindings"].is_object() &&
            run["bindings"].contains("unit") && run["bindings"]["unit"].is_string()) {
            item = run["bindings"]["unit"].get<std::string>();
        }
        if (val && *val >= 0 && *val <= 999999999 && !item.empty()) {
            return std::make_pair(unit_key(item), *val);
        }
    }
    return std::nullopt;
}

std::string clarify_holdings(const std::string &item, const std::set<std::string> &holdings) {
    if (!item.empty()) {
        return "How many " + item + " did you have before this turn?";
    }
    if (holdings.size() > 1) {
        std::string list;
        for (const auto &h : holdings) {
            if (!list.empty()) list += ", ";
            list += h;
        }
        return "Which item do you mean (" + list + ")?";
    }
    return "Which item do you mean, and how many did you have?";
}

std::string clean_clause(std::string_view text) {
    std::string s = strip_chars(text, " \t,;.!?");
    static const std::regex kLead(
        R"(^(?:(?:and then|and now|then|next|now|also)\b[, ]*|and\s+))",
        std::regex::icase | std::regex::ECMAScript);
    s = std::regex_replace(s, kLead, "");
    return trim_ws(s);
}

bool has_lead_prefix(std::string_view text) {
    static const std::regex kLead(
        R"(^(?:(?:and then|and now|then|next|now|also)\b[, ]*|and\s+))",
        std::regex::icase | std::regex::ECMAScript);
    std::string s = trim_ws(text);
    return std::regex_search(s, kLead);
}

/* Faithful split matching moc_conversation.SPLIT */
std::vector<std::string> split_conversation_clauses(const std::string &prompt) {
    /* SPLIT =
       \s*;\s*
       | [.!?]\s+(?=(?:I\b|then\b|next\b|how\b|what\b|now\b))
       | \s*,?\s*\b(?:and then|then)\s+(?=(?:I\s+)?[a-z])
       | \s+and\s+(?=(?:I\s+)?[a-z]+(?: (?:away|out|over|back))?\s+\d+\b)
       | (?:,\s*|\s+and\s+)(?=(?:how many|what is my)\b)
    */
    static const std::regex kSplit(
        R"(\s*;\s*|[.!?]\s+(?=(?:I\b|then\b|next\b|how\b|what\b|now\b))|\s*,?\s*\b(?:and then|then)\s+(?=(?:I\s+)?[a-z])|\s+and\s+(?=(?:I\s+)?[a-z]+(?: (?:away|out|over|back))?\s+\d+\b)|(?:,\s*|\s+and\s+)(?=(?:how many|what is my)\b))",
        std::regex::icase | std::regex::ECMAScript);
    std::vector<std::string> out;
    std::sregex_token_iterator it(prompt.begin(), prompt.end(), kSplit, -1);
    std::sregex_token_iterator end;
    for (; it != end; ++it) {
        std::string c = clean_clause(it->str());
        if (!c.empty()) out.push_back(std::move(c));
    }
    return out;
}

bool regex_contains_word_ci(const std::string &text, const std::string &phrase) {
    std::string escaped;
    for (char c : phrase) {
        if (std::strchr(R"(\.^$|()[]{}*+?)", c)) escaped.push_back('\\');
        escaped.push_back(c);
    }
    std::regex re(R"(\b)" + escaped + R"(\b)", std::regex::icase | std::regex::ECMAScript);
    return std::regex_search(text, re);
}

json default_conversation_state() {
    return json{{"id", uuid4_hex()},
                {"turn", 0},
                {"scene_run", nullptr},
                {"receipt_question", nullptr},
                {"count_question", nullptr},
                {"holdings", json::object()},
                {"explanation_subject", nullptr},
                {"capacity_demand", nullptr},
                {"history", json::array()}};
}

json normalize_conversation_state(const char *state_json) {
    json state = default_conversation_state();
    if (!state_json || !*state_json) return state;
    std::string s = trim_ws(state_json);
    if (s.empty() || s == "null" || s == "{}") return state;
    json parsed = json::parse(s);
    if (!parsed.is_object()) throw std::invalid_argument("state_json must be a JSON object");
    if (parsed.contains("id") && parsed["id"].is_string() && !parsed["id"].get<std::string>().empty()) {
        state["id"] = parsed["id"];
    }
    if (parsed.contains("turn") && parsed["turn"].is_number_integer()) state["turn"] = parsed["turn"];
    if (parsed.contains("scene_run")) state["scene_run"] = parsed["scene_run"];
    if (parsed.contains("semantic_context")) state["semantic_context"] = parsed["semantic_context"];
    if (parsed.contains("receipt_question")) state["receipt_question"] = parsed["receipt_question"];
    if (parsed.contains("count_question")) state["count_question"] = parsed["count_question"];
    if (parsed.contains("holdings") && parsed["holdings"].is_object()) {
        state["holdings"] = parsed["holdings"];
    }
    if (parsed.contains("explanation_subject")) {
        state["explanation_subject"] = parsed["explanation_subject"];
    }
    if (parsed.contains("capacity_demand")) state["capacity_demand"] = parsed["capacity_demand"];
    if (parsed.contains("history") && parsed["history"].is_array()) {
        state["history"] = parsed["history"];
    }
    return state;
}

json history_for_teacher(const json &state) {
    json rows = json::array();
    if (state.contains("history") && state["history"].is_array()) {
        for (const auto &entry : state["history"]) {
            if (!entry.is_array() || entry.size() < 3) continue;
            rows.push_back({{"role", "user"}, {"content", entry[1]}});
            rows.push_back({{"role", "assistant"}, {"content", entry[2]}});
        }
    }
    if (state.contains("holdings") && state["holdings"].is_object() && !state["holdings"].empty() &&
        !rows.empty()) {
        std::string stated;
        for (auto it = state["holdings"].begin(); it != state["holdings"].end(); ++it) {
            if (!stated.empty()) stated += ", ";
            stated += count_phrase(it.value().value("value", int64_t{0}), it.key());
        }
        std::string last = rows.back()["content"].get<std::string>();
        last += "\nConfirmed speaker holdings after this turn: " + stated + ".";
        rows.back()["content"] = std::move(last);
    }
    return rows;
}

struct PlanOutcome {
    std::optional<std::vector<json>> steps;
    std::optional<std::string> why;
};

PlanOutcome plan_conversation(const json &state, const std::string &prompt) {
    const auto &holdings = state["holdings"];
    bool has_holdings = holdings.is_object() && !holdings.empty();

    /* 1. OTHER_BALANCE */
    static const std::regex kOtherBalance(
        R"(\bhow many\b[^?.!;]{0,80}?\b(?:does|do|will|would) ((?:(?:my|your|our|the|their|a) )?[a-z]+) (?:now |still )?(?:have|own|hold)\b)",
        std::regex::icase | std::regex::ECMAScript);
    static const std::regex kIHave(R"(\bI (?:have|own|hold) \d+)",
                                   std::regex::icase | std::regex::ECMAScript);
    std::smatch pm;
    if (std::regex_search(prompt, pm, kOtherBalance) &&
        (has_holdings || std::regex_search(prompt, kIHave))) {
        std::string peer = ascii_lower(pm[1].str());
        if (peer != "i" && peer != "we" && peer != "you") {
            std::string escaped_peer;
            for (char c : peer) {
                if (std::strchr(R"(\.^$|()[]{}*+?)", c)) escaped_peer.push_back('\\');
                escaped_peer.push_back(c);
            }
            std::regex base_re(
                R"(\b)" + escaped_peer + R"( (?:already |initially )?(?:has|had|holds|owns|started with) \d+)",
                std::regex::icase | std::regex::ECMAScript);
            if (!std::regex_search(prompt, base_re)) {
                return {std::nullopt,
                        "What did the other person have before the transfer? I only track your own holdings here."};
            }
        }
    }

    /* 2. UNCERTAIN */
    static const std::regex kUncertain(
        R"(\b(?:might|maybe|possibly|perhaps|unless|whether|either|would have)\b)",
        std::regex::icase | std::regex::ECMAScript);
    static const std::regex kSelfRef(
        R"(\b(?:them|mine|my (?:balance|count|total)|how many do I have)\b)",
        std::regex::icase | std::regex::ECMAScript);
    if (has_holdings && std::regex_search(prompt, kUncertain)) {
        bool associated = false;
        for (auto it = holdings.begin(); it != holdings.end(); ++it) {
            auto [s, p] = unit_forms(it.key());
            if (regex_contains_word_ci(prompt, s) || regex_contains_word_ci(prompt, p)) {
                associated = true;
                break;
            }
        }
        if (associated || std::regex_search(prompt, kSelfRef)) {
            return {std::nullopt,
                    "Did the transfer actually happen? Please clarify before I update your count."};
        }
    }

    /* 3. SCOPE */
    std::string norm_prompt = replace_all(prompt, "\xe2\x80\x99", "'");
    static const std::regex kScope(
        R"(\b(?:if|unless|would|might|maybe|could|suppose|imagine|never|not|instead|whether|either|or)\b|n't\b)",
        std::regex::icase | std::regex::ECMAScript);
    if (std::regex_search(norm_prompt, kScope)) {
        return {std::nullopt, std::nullopt};
    }

    /* 4. Direct self-contained transfer */
    if (auto direct_item = transfer_item(prompt)) {
        if (!holdings.contains(*direct_item) && holdings.size() >= MAX_ITEMS) {
            return {std::nullopt, ITEM_LIMIT};
        }
        return {std::vector<json>{json{{"kind", "direct"}, {"item", *direct_item}, {"question", prompt}}},
                std::nullopt};
    }

    /* 5. Multi-clause planning */
    std::vector<json> steps;
    std::set<std::string> items;
    if (holdings.is_object()) {
        for (auto it = holdings.begin(); it != holdings.end(); ++it) items.insert(it.key());
    }
    auto chunks = split_conversation_clauses(prompt);
    if (chunks.empty() || chunks.size() > MAX_STEPS) {
        return {std::nullopt, std::nullopt};
    }

    static const std::regex kDeclaration(
        R"(^(?:I (?:now |also )?(?:have|hold)|I (?:start|started) with) (0|[1-9][0-9]{0,8}) ([a-z]{1,35})$)",
        std::regex::icase | std::regex::ECMAScript);
    static const std::regex kQuery(
        R"(^(?:how many(?: (of them|[a-z]{1,35}))? (?:do I (?:still |now )?have|are (?:there|left)|remain)(?: (?:now|left|remaining|in total|altogether))?|(?:what(?:'s| is) my (?:current |remaining )?(?:balance|count|total)(?: (?:of|for) ([a-z]{1,35}))?))$)",
        std::regex::icase | std::regex::ECMAScript);
    static const std::unordered_set<std::string> kPronouns = {
        "", "of them", "them", "of those", "more", "more of them", "more of those"};

    size_t idx = 0;
    while (idx < chunks.size()) {
        std::string text = chunks[idx++];
        std::smatch dm;
        if (idx < chunks.size() && std::regex_match(text, dm, kDeclaration)) {
            std::string joined = text + " and " + chunks[idx];
            if (transfer_item(joined)) {
                text = std::move(joined);
                ++idx;
            }
        }
        if (std::regex_match(text, dm, kDeclaration)) {
            std::string item = unit_key(dm[2].str());
            items.insert(item);
            if (items.size() > MAX_ITEMS) return {std::nullopt, ITEM_LIMIT};
            steps.push_back(json{{"kind", "declare"}, {"item", item}, {"value", std::stoll(dm[1].str())}});
            continue;
        }
        std::smatch qm;
        if (std::regex_match(text, qm, kQuery)) {
            std::string word = qm[1].matched ? ascii_lower(qm[1].str())
                                             : (qm[2].matched ? ascii_lower(qm[2].str()) : "");
            if (word == "of them" || word == "them") word.clear();
            std::string item;
            if (!word.empty()) item = unit_key(word);
            else if (items.size() == 1) item = *items.begin();
            if (item.empty() || !items.count(item)) {
                return {std::nullopt, clarify_holdings(item, items)};
            }
            steps.push_back(json{{"kind", "read"}, {"item", item}});
            continue;
        }
        if (auto explicit_item = transfer_item(text)) {
            steps.push_back(json{{"kind", "direct"}, {"item", *explicit_item}, {"question", text}});
            items.insert(*explicit_item);
            if (items.size() > MAX_ITEMS) return {std::nullopt, ITEM_LIMIT};
            continue;
        }
        /* Follow-up clause: strip leading "I " and match transfer FORMS */
        static const std::regex kLeadI(R"(^I\s+)", std::regex::icase | std::regex::ECMAScript);
        std::string action = std::regex_replace(text, kLeadI, "");
        auto fm = match_transfer_form(action);
        if (!fm || (idx == 1 && action == text && !has_lead_prefix(prompt))) {
            return {std::nullopt, std::nullopt};
        }
        std::string obj = ascii_lower(fm->second);
        std::string item;
        if (kPronouns.count(obj)) {
            if (items.size() == 1) item = *items.begin();
        } else {
            item = unit_key(obj);
        }
        if (item.empty() || !items.count(item)) {
            return {std::nullopt, clarify_holdings(item, items)};
        }
        auto check_item = transfer_item("I have 17 " + item + " and " + action + ".");
        if (!check_item || *check_item != item) {
            return {std::nullopt, std::nullopt};
        }
        steps.push_back(json{{"kind", "follow"}, {"item", item}, {"action", action}});
    }
    return {std::move(steps), std::nullopt};
}

json make_local_conv_run(const std::string &prompt, const std::string &answer,
                         const std::string &kind) {
    std::string exec_route =
        (kind == "clarification")
            ? "Conversation clarification"
            : (kind == "declare" ? "Record conversation input" : "Read conversation state");
    return json{{"id", uuid4_hex()},
                {"created_at", format_local_now_iso_ms()},
                {"prompt", prompt},
                {"route", "moc"},
                {"route_kind", kind == "clarification" ? "anpm_clarification" : "anpm_only"},
                {"execution_route", exec_route},
                {"variant", "inventory_conversation"},
                {"accepted", true},
                {"answer", answer},
                {"graph", {{"primitives", json::object()}}},
                {"bindings", json::object()},
                {"stages", json::array()},
                {"program", json::array()},
                {"prompt_rows", 0},
                {"decode_rows", 0},
                {"admission", {{"decision", kind}}},
                {"foreground_teacher_calls", json::array()}};
}

json make_aggregate_conv_run(const std::string &prompt, const std::vector<json> &children,
                             const std::string &answer, bool complete) {
    json out = make_local_conv_run(prompt, answer, "read");
    bool local = false;
    std::vector<const json *> remotes;
    for (const auto &c : children) {
        std::string r = c.value("route", "");
        if (r == "moc") local = true;
        if (r == "inkling" || r == "teacher" || r == "hybrid" || r == "error") {
            remotes.push_back(&c);
        }
    }
    bool remote = !remotes.empty();
    if (remote) {
        for (const auto *c : remotes) {
            if (c->contains("teacher_provider") && (*c)["teacher_provider"].is_string() &&
                !(*c)["teacher_provider"].get<std::string>().empty()) {
                out["teacher_provider"] = (*c)["teacher_provider"];
                break;
            }
        }
    }
    std::string route = (local && remote) ? "hybrid" : (remote ? remotes[0]->value("route", "inkling") : "moc");
    out["route"] = route;
    out["route_kind"] = remote ? "hybrid_subtasks" : "anpm_only";
    out["execution_route"] = (local && remote)
                                 ? "Conversation \xc2\xb7 ANPM and teacher"
                                 : (remote ? "Conversation \xc2\xb7 teacher"
                                           : "Conversation \xc2\xb7 ANPM");
    out["accepted"] = complete;
    out["admission"] = json{{"decision", complete ? "composed" : "withheld"}};
    out["conversation_subtasks"] = children;

    for (const char *key : {"prompt_rows", "decode_rows"}) {
        bool all_int = true;
        int64_t sum = 0;
        for (const auto &c : children) {
            if (c.contains(key) && c[key].is_number_integer() && !c[key].is_boolean()) {
                sum += c[key].get<int64_t>();
            } else {
                all_int = false;
                break;
            }
        }
        out[key] = all_int ? json(sum) : json(nullptr);
    }

    json qs = json::array();
    for (const auto &c : children) {
        if (c.contains("qualification") && c["qualification"].is_object() &&
            !c["qualification"].empty()) {
            qs.push_back(c["qualification"]);
        }
    }
    if (!qs.empty()) {
        json qsum = json::object();
        for (const char *k : {"elapsed_ms", "teacher_calls", "prompt_positions", "decode_positions"}) {
            double total = 0.0;
            bool is_float = (std::strcmp(k, "elapsed_ms") == 0);
            int64_t isum = 0;
            for (const auto &q : qs) {
                if (q.contains(k) && q[k].is_number()) {
                    if (is_float) total += q[k].get<double>();
                    else isum += q[k].get<int64_t>();
                }
            }
            qsum[k] = is_float ? json(total) : json(isum);
        }
        out["qualification"] = std::move(qsum);
    }

    json ftc = json::array();
    for (const auto &c : children) {
        if (c.contains("foreground_teacher_calls") && c["foreground_teacher_calls"].is_array()) {
            for (const auto &call : c["foreground_teacher_calls"]) ftc.push_back(call);
        }
    }
    out["foreground_teacher_calls"] = std::move(ftc);

    for (size_t i = 0; i < children.size(); ++i) {
        if (children[i].contains("stages") && children[i]["stages"].is_array()) {
            for (const auto &st : children[i]["stages"]) {
                json copy = st;
                if (!copy.contains("details") || !copy["details"].is_object()) {
                    copy["details"] = json::object();
                }
                copy["details"]["subtask"] = static_cast<int>(i + 1);
                out["stages"].push_back(std::move(copy));
            }
        }
    }
    return out;
}

/* ============================================================================
 * moc_execution_routes.py Implementation
 * ============================================================================ */

const std::map<std::string, std::string> &route_names() {
    static const std::map<std::string, std::string> kNames = {
        {"inkling_only", "Inkling only"},
        {"anpm_only", "ANPM only"},
        {"fallback", "ANPM \xe2\x86\x92 Inkling fallback"},
        {"teacher_learning", "Inkling + pathway learning"},
        {"inkling_tools", "Inkling + tools"}};
    return kNames;
}

const std::map<std::string, std::string> &archived_route_map() {
    static const std::map<std::string, std::string> kArch = {
        {"Inkling", "inkling_only"},
        {"ANPM skill", "anpm_only"},
        {"ANPM graph", "anpm_only"},
        {"ANPM composition", "anpm_only"},
        {"Inkling fallback", "fallback"}};
    return kArch;
}

std::string route_label_cpp(const json &arm) {
    std::string recorded = arm.value("route", "");
    std::string kind = arm.value("route_kind", "");
    if (kind.empty()) {
        auto it = archived_route_map().find(recorded);
        if (it != archived_route_map().end()) kind = it->second;
    }
    const auto &names = route_names();
    if (kind == "inkling_tools") {
        return !recorded.empty() ? recorded : names.at(kind);
    }
    auto it = names.find(kind);
    if (it != names.end()) return it->second;
    return !recorded.empty() ? recorded : "Unrecorded route";
}

std::string timing_scope_cpp(const json &arm, bool inside_first_encounter = false) {
    if (arm.contains("timing_scope") && arm["timing_scope"].is_string() &&
        !arm["timing_scope"].get<std::string>().empty()) {
        return arm["timing_scope"].get<std::string>();
    }
    if (route_label_cpp(arm) == route_names().at("inkling_only")) {
        return inside_first_encounter ? "Ordinary call within first encounter"
                                      : "Full ordinary request";
    }
    return "Full request";
}

std::string trace_label_cpp(const json &trace) {
    std::string rk = trace.value("route_kind", "");
    std::string er = trace.value("execution_route", "");
    if ((rk == "hybrid_subtasks" || rk == "anpm_clarification") && !er.empty()) {
        return er;
    }
    std::string r = trace.value("route", "");
    if (r == "moc") return route_names().at("anpm_only");
    if (r == "inkling") {
        std::string dec;
        if (trace.contains("admission") && trace["admission"].is_object()) {
            dec = trace["admission"].value("decision", "");
        }
        return (dec == "admitted") ? route_names().at("teacher_learning")
                                   : route_names().at("fallback");
    }
    return "Unrecorded route";
}

json make_observation_cpp(const std::string &series, const std::string &route,
                          const std::string &scope, const json &case_id, const json &prompt,
                          const json &ms_val, const json &reference = nullptr,
                          const json &reference_scope = nullptr) {
    if (!ms_val.is_number() || ms_val.is_boolean()) {
        throw std::invalid_argument("Expected a finite, nonnegative request duration");
    }
    double ms = ms_val.get<double>();
    if (!std::isfinite(ms) || ms < 0.0) {
        throw std::invalid_argument("Expected a finite, nonnegative request duration");
    }
    return json{{"series", series},
                {"route", route},
                {"scope", scope},
                {"id", case_id},
                {"prompt", prompt},
                {"elapsed_ms", ms_val},
                {"reference_ms", reference},
                {"reference_scope", reference_scope}};
}

json recover_percentage_pairs_cpp(const json &study) {
    json pairs = json::array();
    if (!study.contains("cases") || !study["cases"].is_array()) return pairs;
    static const std::vector<std::string> kReq = {"ordinary_ms",      "hybrid_ms",
                                                  "second_route",     "ordinary_positions",
                                                  "hybrid_positions", "admission",
                                                  "prompt"};
    for (const auto &row : study["cases"]) {
        if (!row.is_object() || !row.contains("details") || !row["details"].is_object()) {
            return json::array();
        }
        const auto &details = row["details"];
        for (const auto &k : kReq) {
            if (!details.contains(k)) return json::array();
        }
        bool passed = false;
        if (details.contains("ordinary_answer_check") &&
            details["ordinary_answer_check"].is_object()) {
            passed = details["ordinary_answer_check"].value("pass", false);
        }
        json direct = {{"route_kind", "inkling_only"},
                       {"elapsed_ms", details["ordinary_ms"]},
                       {"positions", details["ordinary_positions"]},
                       {"grade", passed ? "Value + unit OK" : "See case"}};
        std::string rt = trace_label_cpp(
            json{{"route", details["second_route"]}, {"admission", details["admission"]}});
        json hybrid = {{"route", rt},
                       {"elapsed_ms", details["hybrid_ms"]},
                       {"positions", details["hybrid_positions"]},
                       {"grade", row.value("outcome", json(nullptr))}};
        pairs.push_back({{"name", row["name"]},
                         {"id", row["name"]},
                         {"prompt", details["prompt"]},
                         {"baseline", direct},
                         {"candidate", hybrid}});
    }
    return pairs;
}

json pair_observations_cpp(const json &study) {
    json out = json::array();
    if (!study.contains("pairs") || !study["pairs"].is_array() || study["pairs"].empty()) {
        return out;
    }
    std::map<std::string, json> details_map;
    if (study.contains("cases") && study["cases"].is_array()) {
        for (const auto &r : study["cases"]) {
            if (r.is_object() && r.contains("details") && r["details"].is_object()) {
                std::string k = r["details"].value("case_id", r.value("name", ""));
                details_map[k] = r["details"];
            }
        }
    }
    std::string arm0 = "Baseline", arm1 = "Candidate";
    if (study.contains("arm_names") && study["arm_names"].is_array() &&
        study["arm_names"].size() >= 2) {
        arm0 = study["arm_names"][0].get<std::string>();
        arm1 = study["arm_names"][1].get<std::string>();
    }
    const std::string ind_scope = "Independent Inkling bypass on matched evidence and prompt";
    for (const auto &row : study["pairs"]) {
        std::string rid = row["id"].is_string() ? row["id"].get<std::string>() : row["id"].dump();
        json d = details_map.count(rid) ? details_map[rid] : json::object();
        json title = row.contains("prompt") && !row["prompt"].is_null() &&
                             !(row["prompt"].is_string() && row["prompt"].get<std::string>().empty())
                         ? row["prompt"]
                         : (d.contains("prompt") && !d["prompt"].is_null() ? d["prompt"]
                                                                           : row["name"]);
        const json &direct = row["baseline"];
        bool has_nested = d.contains("first_encounter_total_ms") &&
                          !d["first_encounter_total_ms"].is_null();
        std::string direct_scope = timing_scope_cpp(direct, has_nested);
        json baseline = (route_label_cpp(direct) == route_names().at("inkling_only") &&
                         direct.contains("elapsed_ms"))
                            ? direct["elapsed_ms"]
                            : json(nullptr);
        json ind_ms = row.contains("inkling_control_ms") ? row["inkling_control_ms"] : json(nullptr);
        if (!ind_ms.is_null()) baseline = ind_ms;
        if (direct.contains("elapsed_ms") && !direct["elapsed_ms"].is_null()) {
            out.push_back(make_observation_cpp(
                arm0, route_label_cpp(direct), direct_scope, row["id"], title,
                direct["elapsed_ms"], ind_ms, !ind_ms.is_null() ? json(ind_scope) : json(nullptr)));
        }
        const json &cand = row["candidate"];
        if (cand.contains("elapsed_ms") && !cand["elapsed_ms"].is_null()) {
            out.push_back(make_observation_cpp(
                arm1, route_label_cpp(cand), timing_scope_cpp(cand), row["id"], title,
                cand["elapsed_ms"], baseline,
                !ind_ms.is_null() ? json(ind_scope) : json(direct_scope)));
        }
        if (has_nested && d.contains("first_admission")) {
            std::string first = trace_label_cpp(
                json{{"route", "inkling"}, {"admission", d["first_admission"]}});
            out.push_back(make_observation_cpp(
                "First encounter", first, "Full request including the ordinary call", row["id"],
                title, d["first_encounter_total_ms"], baseline, json(direct_scope)));
        }
    }
    return out;
}

double median_vec(std::vector<double> vals) {
    if (vals.empty()) return 0.0;
    std::sort(vals.begin(), vals.end());
    size_t n = vals.size();
    if (n % 2 == 1) return vals[n / 2];
    return 0.5 * (vals[n / 2 - 1] + vals[n / 2]);
}

json route_groups_cpp(const json &observations) {
    using Key = std::tuple<std::string, std::string, std::string, std::optional<std::string>>;
    std::vector<Key> order;
    std::map<Key, std::vector<json>> buckets;
    for (const auto &row : observations) {
        std::optional<std::string> ref_scope;
        if (row.contains("reference_scope") && row["reference_scope"].is_string()) {
            ref_scope = row["reference_scope"].get<std::string>();
        }
        Key k{row.value("series", ""), row.value("route", ""), row.value("scope", ""), ref_scope};
        if (!buckets.count(k)) order.push_back(k);
        buckets[k].push_back(row);
    }
    json result = json::array();
    for (const auto &k : order) {
        const auto &rows = buckets[k];
        std::vector<double> vals, refs;
        double sum_v = 0.0, sum_r = 0.0;
        for (const auto &r : rows) {
            double v = r["elapsed_ms"].get<double>();
            vals.push_back(v);
            sum_v += v;
            if (r.contains("reference_ms") && r["reference_ms"].is_number()) {
                double rv = r["reference_ms"].get<double>();
                refs.push_back(rv);
                sum_r += rv;
            }
        }
        result.push_back(
            {{"series", std::get<0>(k)},
             {"route", std::get<1>(k)},
             {"scope", std::get<2>(k)},
             {"reference_scope", std::get<3>(k) ? json(*std::get<3>(k)) : json(nullptr)},
             {"count", static_cast<int>(rows.size())},
             {"total_ms", sum_v},
             {"median_ms", median_vec(vals)},
             {"rows", rows},
             {"matched", static_cast<int>(refs.size())},
             {"ref_total_ms", !refs.empty() ? json(sum_r) : json(nullptr)},
             {"ref_median_ms", !refs.empty() ? json(median_vec(refs)) : json(nullptr)}});
    }
    return result;
}

} // namespace

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Conversation, Attachments & Execution Routes
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

int anpm_conversation_teacher_messages(const char *state_json, const char *prompt,
                                       char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) {
            set_error("Null argument to anpm_conversation_teacher_messages");
            return -1;
        }
        if (state_json && *state_json) {
            json state = normalize_conversation_state(state_json);
            *json_out = dup_string(history_for_teacher(state).dump());
            return 1;
        }
        json msgs = active_teacher_messages(prompt);
        *json_out = dup_string(msgs.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_conversation_resolve(const char *state_json, const char *prompt,
                              const char *options_json,
                              anpm_engine_teacher_cb dispatch_cb, void *dispatch_ctx,
                              char **result_json_out, char **new_state_json_out) {
    clear_error();
    if (result_json_out) *result_json_out = nullptr;
    if (new_state_json_out) *new_state_json_out = nullptr;
    try {
        if (!result_json_out) {
            set_error("Null result_json_out in anpm_conversation_resolve");
            return -1;
        }
        json opts = json::object();
        if (options_json && *options_json) {
            opts = json::parse(options_json);
            if (!opts.is_object()) {
                set_error("options_json must be a JSON object");
                return -1;
            }
        }
        bool do_reset = opts.value("reset", false);
        json state = do_reset ? default_conversation_state()
                              : normalize_conversation_state(state_json);

        std::string action = opts.value("action", "");
        if (action == "snapshot") {
            *result_json_out = dup_string(state["holdings"].dump());
            if (new_state_json_out) *new_state_json_out = dup_string(state.dump());
            return 1;
        }
        if (action == "scene_context") {
            *result_json_out =
                dup_string(json{{"id", state["id"]}, {"scene_run", state["scene_run"]}}.dump());
            if (new_state_json_out) *new_state_json_out = dup_string(state.dump());
            return 1;
        }
        if (action == "remember_render") {
            bool ok = (opts.value("expected_id", "") == state["id"].get<std::string>() &&
                       opts.value("expected_scene_run", json(nullptr)) == state["scene_run"]);
            if (ok) {
                if (opts.contains("folder") && !opts["folder"].is_null()) {
                    state["scene_run"] = opts["folder"].get<std::string>();
                } else {
                    state["scene_run"] = nullptr;
                }
            }
            *result_json_out = dup_string(json{{"committed", ok}}.dump());
            if (new_state_json_out) *new_state_json_out = dup_string(state.dump());
            return ok ? 1 : 0;
        }

        if (!prompt) {
            set_error("Null prompt in anpm_conversation_resolve");
            return -1;
        }
        std::string pstr(prompt);
        if (action == "plan") {
            auto po = plan_conversation(state, pstr);
            json out = {{"steps", po.steps ? json(*po.steps) : json(nullptr)},
                        {"clarification", po.why ? json(*po.why) : json(nullptr)}};
            *result_json_out = dup_string(out.dump());
            if (new_state_json_out) *new_state_json_out = dup_string(state.dump());
            return 1;
        }

        int64_t start_ns = perf_now_ns();
        int64_t turn = state.value("turn", int64_t{0}) + 1;
        state["turn"] = turn;
        json before = state["holdings"];
        json work = state["holdings"];
        bool attached = opts.value("attached", false);

        // A pending clarification belongs to exactly the next top-level turn.
        json turn_state={{"id",state["id"]},{"turn",turn}};
        if(!attached) for(auto key:{"semantic_context","receipt_question","count_question"})
            if(state.contains(key) && state[key].is_object()) turn_state[key]=state[key];
        state.erase("semantic_context");
        state["receipt_question"] = nullptr;
        state["count_question"] = nullptr;

        PlanOutcome planned = attached ? PlanOutcome{std::nullopt, std::nullopt}
                                       : plan_conversation(state, pstr);
        std::vector<json> children;
        json trace = json::array();
        std::vector<std::string> answers;
        bool committed = false;
        json history_turns = json::array();
        std::string question = pstr;

        auto do_dispatch = [&](const std::string &q) -> json {
            if (dispatch_cb) {
                json req = {{"kind", "dispatch"}, {"prompt", q}};
                if(q==pstr) req["turn_state"]=turn_state;
                char *resp = nullptr;
                char *err = nullptr;
                int rc = dispatch_cb(dispatch_ctx, req.dump().c_str(), &resp, &err);
                std::string rstr = resp ? std::string(resp) : "";
                std::string estr = err ? std::string(err) : "";
                if (resp) std::free(resp);
                if (err) std::free(err);
                if (rc != 1) {
                    throw std::runtime_error(estr.empty() ? "Dispatch callback failed" : estr);
                }
                return json::parse(rstr);
            }
            json sub_opts = opts;
            sub_opts.erase("conversation");
            if(q==pstr) sub_opts["turn_state"]=turn_state;
            sub_opts["save"] = false;
            std::string sp = opts.value("store_path", "");
            return engine_ask_cpp(sp, q, sub_opts, nullptr, nullptr, nullptr, nullptr);
        };

        json out;
        if (planned.why) {
            out = make_local_conv_run(pstr, *planned.why, "clarification");
        } else if (!planned.steps) {
            json context = attached ? json::array() : history_for_teacher(state);
            {
                ScopedTeacherHistory hist_guard(question, context);
                out = do_dispatch(question);
            }
            if (out.contains("native") && !out["native"].is_null() && !context.empty()) {
                for (const auto &h : state["history"]) {
                    if (h.is_array() && !h.empty()) history_turns.push_back(h[0]);
                }
            }
            trace.push_back(json{{"kind", "ordinary"},
                                 {"question", pstr},
                                 {"route", out.value("route", json(nullptr))}});
        } else {
            const auto &steps = *planned.steps;
            bool aborted = false;
            for (size_t i = 0; i < steps.size(); ++i) {
                const auto &step = steps[i];
                std::string kind = step["kind"].get<std::string>();
                std::string item = step["item"].get<std::string>();
                bool has_old = work.contains(item) && work[item].is_object();
                json old = has_old ? work[item] : json(nullptr);
                json row = {{"kind", kind}, {"item", item}, {"step", static_cast<int>(i + 1)}};
                if ((kind == "read" || kind == "follow") && has_old) {
                    row["previous"] = old["value"];
                    row["source_turn"] = old["turn"];
                    row["source_step"] = old["step"];
                }
                int64_t value = 0;
                std::string response;
                if (kind == "declare") {
                    value = step["value"].get<int64_t>();
                    response = "You have " + count_phrase(value, item) + ".";
                    row["source"] = "user declaration";
                } else if (kind == "read") {
                    value = old["value"].get<int64_t>();
                    response = "You have " + count_phrase(value, item) + ".";
                    row["source"] = "verified conversation state";
                } else {
                    std::string q = step.contains("question")
                                        ? step["question"].get<std::string>()
                                        : ("I have " +
                                           count_phrase(old["value"].get<int64_t>(), item) +
                                           " and " + step["action"].get<std::string>() + ".");
                    static const std::regex kHasQuery(
                        R"((?:how many|what(?:'s| is) my (?:current |remaining )?(?:balance|count|total)))",
                        std::regex::icase | std::regex::ECMAScript);
                    if (kind == "direct" && steps.size() > 1 && !std::regex_search(q, kHasQuery)) {
                        q = rstrip_chars(q, ".!? ") + ". How many " + item + " do I have now?";
                    }
                    json sub = do_dispatch(q);
                    children.push_back(sub);
                    auto checked = verified_value(sub);
                    json lesson = (sub.contains("learned_transfer") &&
                                   sub["learned_transfer"].is_object())
                                      ? sub["learned_transfer"]
                                      : json::object();
                    json bound = (sub.contains("bindings") && sub["bindings"].is_object())
                                     ? sub["bindings"]
                                     : json::object();
                    row["question"] = q;
                    row["route"] = sub.value("route", json(nullptr));
                    row["request_id"] = sub.value("id", json(nullptr));
                    if (sub.contains("program") && !sub["program"].empty()) {
                        row["program"] = sub["program"];
                    } else if (lesson.contains("program")) {
                        row["program"] = lesson["program"];
                    } else {
                        row["program"] = json::array();
                    }
                    if (sub.contains("admission") && sub["admission"].is_object() &&
                        sub["admission"].contains("contract")) {
                        row["contract"] = sub["admission"]["contract"];
                    } else if (lesson.contains("contract")) {
                        row["contract"] = lesson["contract"];
                    } else {
                        row["contract"] = nullptr;
                    }
                    if (bound.contains("initial") && bound.contains("change")) {
                        row["operands"] = json::array({bound["initial"], bound["change"]});
                    }
                    if (lesson.contains("operation") && lesson["operation"].is_string() &&
                        !lesson["operation"].get<std::string>().empty()) {
                        row["operation"] = lesson["operation"];
                    }
                    if (sub.contains("answer") && sub["answer"].is_string()) {
                        response = sub["answer"].get<std::string>();
                    } else if (sub.contains("reason") && sub["reason"].is_string()) {
                        response = sub["reason"].get<std::string>();
                    }
                    if (!checked || checked->first != item) {
                        row["verified"] = false;
                        trace.push_back(std::move(row));
                        if (steps.size() == 1) {
                            out = sub;
                        } else {
                            std::set<std::string> touched;
                            for (const auto &st : steps) {
                                if (st["kind"].get<std::string>() != "read") {
                                    touched.insert(st["item"].get<std::string>());
                                }
                            }
                            std::vector<std::string> independent;
                            std::set<std::string> seen_ind;
                            for (const auto &st : steps) {
                                std::string sit = st["item"].get<std::string>();
                                if (st["kind"].get<std::string>() == "read" &&
                                    before.contains(sit) && !touched.count(sit) &&
                                    !seen_ind.count(sit)) {
                                    seen_ind.insert(sit);
                                    independent.push_back(sit);
                                }
                            }
                            std::string known;
                            if (!independent.empty()) {
                                known = "You have ";
                                for (size_t k = 0; k < independent.size(); ++k) {
                                    if (k > 0) known += " and ";
                                    const auto &key = independent[k];
                                    known += count_phrase(before[key]["value"].get<int64_t>(), key);
                                    trace.push_back(
                                        json{{"kind", "read"},
                                             {"item", key},
                                             {"value", before[key]["value"]},
                                             {"source", "verified conversation state"},
                                             {"source_turn", before[key]["turn"]}});
                                }
                                known += ". ";
                            }
                            out = make_aggregate_conv_run(
                                pstr, children,
                                known + "The transfer in step " + std::to_string(i + 1) +
                                    " could not be verified. No balances were updated.",
                                false);
                        }
                        aborted = true;
                        break;
                    }
                    value = checked->second;
                    row["source"] = "verified transfer";
                }
                row["value"] = value;
                row["verified"] = true;
                trace.push_back(std::move(row));
                if (kind != "read") {
                    work[item] = json{{"value", value}, {"turn", turn}, {"step", static_cast<int>(i + 1)}};
                }
                if (!response.empty()) answers.push_back(response);
            }

            if (!aborted) {
                if (steps.size() == 1 && !children.empty()) {
                    out = children[0];
                } else if (!children.empty()) {
                    std::vector<std::string> items_order;
                    std::set<std::string> seen;
                    for (const auto &s : steps) {
                        std::string it = s["item"].get<std::string>();
                        if (!seen.count(it)) {
                            seen.insert(it);
                            items_order.push_back(it);
                        }
                    }
                    std::string summary = "You have ";
                    for (size_t k = 0; k < items_order.size(); ++k) {
                        if (k > 0) summary += " and ";
                        summary += count_phrase(work[items_order[k]]["value"].get<int64_t>(),
                                                items_order[k]);
                    }
                    summary += ".";
                    out = make_aggregate_conv_run(pstr, children, summary, true);
                } else {
                    bool all_read = std::all_of(steps.begin(), steps.end(), [](const json &s) {
                        return s["kind"].get<std::string>() == "read";
                    });
                    std::string joined;
                    for (size_t k = 0; k < answers.size(); ++k) {
                        if (k > 0) joined += " ";
                        joined += answers[k];
                    }
                    out = make_local_conv_run(pstr, joined, all_read ? "read" : "declare");
                }
                committed = (work != before);
                state["holdings"] = work;
            }
        }

        if(out.contains("semantic") && out["semantic"].value("mode","")=="assist" &&
           out["semantic"].contains("context"))
            state["semantic_context"]=out["semantic"]["context"];
        if(out.value("variant","")=="learned_count_clarification" && out.contains("clarification_binding"))
            state["count_question"]={{"source",pstr},{"binding",out["clarification_binding"]}};
        if (out.contains("purchase_clarification_pending")) {
            state["receipt_question"] = out["purchase_clarification_pending"];
        }
        if (out.contains("concept_explanation") && out["concept_explanation"].is_object()) {
            const auto &ce = out["concept_explanation"];
            std::string sc = ce.value("scope", "");
            if (ce.contains("subject") && ce["subject"].is_string() &&
                !ce["subject"].get<std::string>().empty() && (sc == "local" || sc == "promoted")) {
                state["explanation_subject"] = ce["subject"];
            } else if (!planned.why) {
                state["explanation_subject"] = nullptr;
            }
        } else if (!planned.why) {
            state["explanation_subject"] = nullptr;
        }

        out["prompt"] = pstr;
        json conv_meta = {{"id", state["id"]},
                          {"turn", turn},
                          {"before", before},
                          {"after", state["holdings"]},
                          {"committed", committed},
                          {"steps", trace},
                          {"clarification", planned.why ? json(*planned.why) : json(nullptr)},
                          {"prior_turns_sent_to_teacher", history_turns},
                          {"explanation_subject", state["explanation_subject"]}};
        out["conversation"] = conv_meta;

        double elapsed_us = static_cast<double>(perf_now_ns() - start_ns) / 1000.0;
        json event = {{"name", "conversation"},
                      {"label", "Resolve conversation context"},
                      {"status", planned.why ? "abstain" : "ok"},
                      {"details", conv_meta},
                      {"elapsed_us", elapsed_us}};
        if (!out.contains("stages") || !out["stages"].is_array()) out["stages"] = json::array();
        out["stages"].push_back(std::move(event));

        if (out.contains("answer") && out["answer"].is_string() &&
            !out["answer"].get<std::string>().empty()) {
            state["history"].push_back(json::array(
                {turn, utf8_truncate_cp(pstr, 280),
                 utf8_truncate_cp(out["answer"].get<std::string>(), 280)}));
            while (state["history"].size() > 4) {
                state["history"].erase(state["history"].begin());
            }
        }

        out["elapsed_ms"] = static_cast<double>(perf_now_ns() - start_ns) / 1e6;
        *result_json_out = dup_string(out.dump());
        if (new_state_json_out) *new_state_json_out = dup_string(state.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_attachment_inspect(const char *path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!path || !*path || !json_out) {
            set_error("Null or empty path in anpm_attachment_inspect");
            return -1;
        }
        std::filesystem::path p(path);
        std::string name = p.filename().string();
        std::string display_label =
            (utf8_codepoint_len(name) <= 25)
                ? name
                : (utf8_truncate_cp(name, 19) + "\xe2\x80\xa6" + "png");

        json res = {{"path", p.string()},
                    {"name", name},
                    {"display_label", display_label},
                    {"exists", false},
                    {"valid_png", false},
                    {"size_bytes", 0},
                    {"sha256", nullptr},
                    {"width", nullptr},
                    {"height", nullptr},
                    {"bit_depth", nullptr},
                    {"color_type", nullptr},
                    {"error", nullptr}};

        struct stat st {};
        if (::stat(p.c_str(), &st) != 0 || !S_ISREG(st.st_mode)) {
            res["error"] = "A PNG attachment is required";
            *json_out = dup_string(res.dump());
            return 0;
        }
        res["exists"] = true;
        res["size_bytes"] = static_cast<uint64_t>(st.st_size);
        if (static_cast<uint64_t>(st.st_size) > 16000000ULL) {
            res["error"] = "PNG exceeds the bounded diagram reader";
            *json_out = dup_string(res.dump());
            return 0;
        }
        Bytes raw = read_file_bytes(p);
        res["sha256"] = sha256_hex(raw.data(), raw.size());
        static constexpr uint8_t kPngSig[8] = {0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a};
        if (raw.size() < 33 || std::memcmp(raw.data(), kPngSig, 8) != 0 ||
            std::memcmp(raw.data() + 12, "IHDR", 4) != 0) {
            res["error"] = "A PNG attachment is required";
            *json_out = dup_string(res.dump());
            return 0;
        }
        auto be32 = [&](size_t off) -> uint32_t {
            return (static_cast<uint32_t>(raw[off]) << 24) |
                   (static_cast<uint32_t>(raw[off + 1]) << 16) |
                   (static_cast<uint32_t>(raw[off + 2]) << 8) |
                   static_cast<uint32_t>(raw[off + 3]);
        };
        uint32_t ihdr_len = be32(8);
        uint32_t w = be32(16);
        uint32_t h = be32(20);
        if (ihdr_len != 13 || w == 0 || h == 0) {
            res["error"] = "Invalid PNG IHDR chunk";
            *json_out = dup_string(res.dump());
            return 0;
        }
        res["valid_png"] = true;
        res["width"] = w;
        res["height"] = h;
        res["bit_depth"] = static_cast<int>(raw[24]);
        res["color_type"] = static_cast<int>(raw[25]);
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_execution_route_classify(const char *input_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!input_json || !json_out) {
            set_error("Null argument to anpm_execution_route_classify");
            return -1;
        }
        json in = json::parse(input_json);
        if (!in.is_object()) {
            set_error("input_json must be a JSON object");
            return -1;
        }
        std::string action = in.value("action", "");
        if (action == "route_label") {
            const json &arm = in.contains("arm") ? in["arm"] : in;
            *json_out = dup_string(json{{"route_label", route_label_cpp(arm)}}.dump());
            return 1;
        }
        if (action == "timing_scope") {
            const json &arm = in.contains("arm") ? in["arm"] : in;
            bool inside = in.value("inside_first_encounter", false);
            *json_out = dup_string(json{{"timing_scope", timing_scope_cpp(arm, inside)}}.dump());
            return 1;
        }
        if (action == "trace_label") {
            const json &tr = in.contains("trace") ? in["trace"] : in;
            *json_out = dup_string(json{{"trace_label", trace_label_cpp(tr)}}.dump());
            return 1;
        }
        if (action == "observation") {
            json obs = make_observation_cpp(
                in.at("series").get<std::string>(), in.at("route").get<std::string>(),
                in.at("scope").get<std::string>(), in.at("id"), in.at("prompt"), in.at("ms"),
                in.value("reference", json(nullptr)), in.value("reference_scope", json(nullptr)));
            *json_out = dup_string(obs.dump());
            return 1;
        }
        if (action == "recover_percentage_pairs") {
            const json &study = in.contains("study") ? in["study"] : in;
            *json_out = dup_string(recover_percentage_pairs_cpp(study).dump());
            return 1;
        }
        if (action == "pair_observations") {
            const json &study = in.contains("study") ? in["study"] : in;
            *json_out = dup_string(pair_observations_cpp(study).dump());
            return 1;
        }
        if (action == "primers") {
            bool condensed = in.value("condensed", false);
            json out = json::array();
            for (const auto &row : in.at("rows")) {
                const json &raw = condensed ? row.at("sample") : row.at("trace");
                out.push_back(make_observation_cpp(
                    "Acquisition", trace_label_cpp(raw), "Full teaching request",
                    row.at("operation"), row.at("prompt"),
                    condensed ? raw.at("elapsed_ms") : row.at("ms")));
            }
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (action == "route_groups") {
            *json_out = dup_string(route_groups_cpp(in.at("observations")).dump());
            return 1;
        }

        /* Default: classify a direct arm/trace object */
        const json &target = in.contains("trace") ? in["trace"]
                                                  : (in.contains("arm") ? in["arm"] : in);
        bool inside = in.value("inside_first_encounter", false);
        json out = {{"route_label", route_label_cpp(target)},
                    {"timing_scope", timing_scope_cpp(target, inside)},
                    {"trace_label", trace_label_cpp(target)}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
