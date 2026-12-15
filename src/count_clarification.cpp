#include "counting_internal.hpp"

namespace anpm::counting {

namespace {

thread_local std::string g_last_error;
thread_local std::optional<json> g_selected;

constexpr const char *kClarificationFormat = "count-clarification.v2";
constexpr const char *kTransferFrame = "single-owner-external-receipt-v1";

const std::array<std::string, 2> kClarifChoices = {"order", "reuse"};
const std::array<std::string, 2> kClarifStates = {"unspecified", "contradictory"};

const std::map<std::string, std::pair<std::string, std::string>> &kOptionLabels() {
    static const std::map<std::string, std::pair<std::string, std::string>> k = {
        {"order", {"yes", "no"}}, {"reuse", {"allow reuse", "prohibit reuse"}}};
    return k;
}

const std::map<std::string, std::string> &kClarifQuestions() {
    static const std::map<std::string, std::string> k = {
        {"order", "Should changing the order of the selected alternatives count as a different outcome?"},
        {"reuse", "May the same alternative be used in more than one position, or must every selection be different?"}};
    return k;
}

const std::map<std::string, std::pair<std::string, std::string>> &kClarifResolutions() {
    static const std::map<std::string, std::pair<std::string, std::string>> k = {
        {"order",
         {"Order matters and repetition is allowed. Changing the sequence counts separately. "
          "Identical entries can occupy multiple positions.",
          "Order does not matter and repetition is allowed. Permuting the same entries counts once. "
          "Identical entries can occupy multiple positions."}},
        {"reuse",
         {"Order matters and repetition is allowed. Each position independently selects from the entire original set.",
          "Order matters and repetition is prohibited. After each choice, remove that entry from the available set."}}};
    return k;
}

/* Number words matching moc_choice_role_forms._WORDS (0..39), longest first */
const std::vector<std::pair<std::string, int>> &number_word_table() {
    static const std::vector<std::pair<std::string, int>> kTable = []() {
        static const std::array<std::string, 20> kSmall = {
            "zero",     "one",      "two",      "three",    "four",    "five",     "six",
            "seven",    "eight",    "nine",     "ten",      "eleven",  "twelve",   "thirteen",
            "fourteen", "fifteen",  "sixteen",  "seventeen","eighteen","nineteen"};
        std::vector<std::pair<std::string, int>> v;
        for (int i = 0; i < 20; ++i) v.emplace_back(kSmall[static_cast<size_t>(i)], i);
        for (auto [tens, word] : std::vector<std::pair<int, std::string>>{{20, "twenty"}, {30, "thirty"}}) {
            v.emplace_back(word, tens);
            for (int i = 1; i <= 9; ++i) {
                v.emplace_back(word + " " + kSmall[static_cast<size_t>(i)], tens + i);
                v.emplace_back(word + "-" + kSmall[static_cast<size_t>(i)], tens + i);
            }
        }
        std::sort(v.begin(), v.end(), [](const auto &a, const auto &b) {
            return a.first.size() > b.first.size() || (a.first.size() == b.first.size() && a.first < b.first);
        });
        return v;
    }();
    return kTable;
}

uint32_t translate_punct_cp(uint32_t cp) {
    if (cp == 0x2019 || cp == 0x2018) return '\''; // ’ ‘
    if (cp == 0x2013 || cp == 0x2011) return '-';  // – ‑
    return cp;
}

/* Exact moc_choice_role_forms._tokens */
std::vector<ChoiceToken> choice_role_tokens(std::string_view prompt) {
    auto numbers = number_spans(prompt);
    if (numbers.empty()) return {};
    auto idx = Utf8Index::build(prompt);
    for (uint32_t cp : idx.cps) {
        if (cp < 32 && !is_unicode_space(cp)) return {};
    }
    auto emit_literals = [&](size_t start_cp, size_t end_cp, std::vector<ChoiceToken> &out) {
        size_t i = start_cp;
        while (i < end_cp) {
            uint32_t cp = idx.cps[i];
            if (is_unicode_space(cp)) {
                ++i;
                continue;
            }
            size_t j = i + 1;
            if (is_unicode_letter(cp)) {
                while (j < end_cp && is_unicode_letter(idx.cps[j])) ++j;
            } else if (is_unicode_digit(cp)) {
                while (j < end_cp && is_unicode_digit(idx.cps[j])) ++j;
            }
            std::string key = "w";
            for (size_t k = i; k < j; ++k) {
                utf8_append(key, translate_punct_cp(casefold_cp(idx.cps[k])));
            }
            out.push_back({std::move(key), i, j, std::nullopt});
            i = j;
        }
    };
    std::vector<ChoiceToken> tokens;
    size_t at = 0;
    for (const auto &num : numbers) {
        emit_literals(at, num.start, tokens);
        tokens.push_back({"#", num.start, num.end, num.value});
        at = num.end;
    }
    emit_literals(at, idx.cp_len(), tokens);
    if (tokens.size() > 240) return {};
    return tokens;
}

/* Exact moc_count_clarification.frame */
std::optional<std::pair<json, std::vector<ChoiceToken>>> clarification_frame(std::string_view prompt) {
    if (Utf8Index::build(prompt).cp_len() > 600) return std::nullopt;
    auto source = choice_role_frame(prompt);
    if (!source) return std::nullopt;
    const auto &[tokens, sig] = *source;
    std::vector<ChoiceToken> cardinals;
    for (const auto &t : tokens) {
        if (t.value.has_value()) cardinals.push_back(t);
    }
    if (cardinals.size() != 2) return std::nullopt;
    for (const auto &t : cardinals) {
        if (*t.value < 2 || *t.value > 16) return std::nullopt;
    }
    json contract = sig;
    contract["operation"] = "ask_count_rule";
    contract["policy"] = kClarificationFormat;
    return std::make_pair(contract, cardinals);
}

std::pair<u128, u128> clarification_results(const std::string &role, int choices, int slots) {
    u128 first = ipow128(choices, slots);
    u128 second = (role == "order") ? icomb128(choices + slots - 1, slots) : iperm128(choices, slots);
    return {first, second};
}

struct SentenceSpan {
    size_t start = 0; // codepoint start
    size_t end = 0;   // codepoint end
    std::string text;
};

std::vector<SentenceSpan> clarification_sentences(std::string_view text) {
    auto idx = Utf8Index::build(text);
    std::vector<SentenceSpan> out;
    size_t i = 0, n = idx.cp_len();
    while (i < n) {
        if (idx.cps[i] == '.' || idx.cps[i] == '!' || idx.cps[i] == '?' || idx.cps[i] == '\n') {
            ++i;
            continue;
        }
        size_t s = i;
        while (i < n && idx.cps[i] != '.' && idx.cps[i] != '!' && idx.cps[i] != '?' && idx.cps[i] != '\n') {
            ++i;
        }
        while (i < n && (idx.cps[i] == '.' || idx.cps[i] == '!' || idx.cps[i] == '?')) ++i;
        std::string seg = trim_ws(idx.slice(text, s, i));
        if (!seg.empty()) out.push_back({s, i, std::move(seg)});
    }
    return out;
}

std::vector<SentenceSpan> clarification_rule_clauses(std::string_view prompt) {
    std::vector<SentenceSpan> out;
    for (const auto &row : clarification_sentences(prompt)) {
        if (!row.text.empty() && row.text.back() != '?' && number_spans(row.text).empty()) {
            out.push_back(row);
        }
    }
    return out;
}

std::optional<std::string> clarification_repaired_prompt(std::string_view prompt, int clause_index,
                                                         std::string_view statement) {
    auto clauses = clarification_rule_clauses(prompt);
    if (clause_index < 0 || static_cast<size_t>(clause_index) >= clauses.size()) return std::nullopt;
    const auto &cl = clauses[static_cast<size_t>(clause_index)];
    auto idx = Utf8Index::build(prompt);
    std::string left = rtrim_chars(idx.slice(prompt, 0, cl.start), " \t\n\r");
    std::string right = ltrim_chars(idx.slice(prompt, cl.end, idx.cp_len()), " \t\n\r");
    return trim_ws(left + " " + std::string(statement) + " " + right);
}

std::vector<std::pair<std::string, int>> clarification_visible_assignments(std::string_view prompt,
                                                                           std::string_view answer) {
    auto parts = clarification_frame(prompt);
    if (!parts || Utf8Index::build(answer).cp_len() > 8000) return {};
    const auto &nums = parts->second;
    std::set<u128> seen;
    for (size_t i = 0; i < answer.size();) {
        if (is_ascii_digit(answer[i])) {
            size_t j = i;
            while (j < answer.size() && is_ascii_digit(answer[j])) ++j;
            bool left_ok = (i == 0) || (!is_ascii_digit(answer[i - 1]) && answer[i - 1] != '.');
            bool right_ok = (j == answer.size()) ||
                            (!is_ascii_digit(answer[j]) &&
                             !(answer[j] == '.' && j + 1 < answer.size() && is_ascii_digit(answer[j + 1])));
            if (left_ok && right_ok && (j - i) <= 20) {
                u128 val = 0;
                if (parse_u128(answer.substr(i, j - i), val)) seen.insert(val);
            }
            i = j;
        } else {
            ++i;
        }
    }
    std::vector<std::pair<std::string, int>> eligible;
    for (int index : {0, 1}) {
        int c = *nums[static_cast<size_t>(index)].value;
        int s = *nums[static_cast<size_t>(1 - index)].value;
        for (const auto &role : kClarifChoices) {
            auto [p0, p1] = clarification_results(role, c, s);
            u128 mx_cs = static_cast<u128>(std::max(c, s));
            if (c != s && p0 != p1 && std::max(p0, p1) > mx_cs && seen.count(p0) && seen.count(p1)) {
                eligible.emplace_back(role, index);
            }
        }
    }
    return eligible;
}

/* ============================================================================
 * moc_count_lesson.py Exact Implementation
 * ============================================================================ */

const std::set<std::string> &kInvariantUnits() {
    static const std::set<std::string> k = {
        "fish", "sheep", "deer", "species", "series", "aircraft", "means", "news",
        "kg",   "g",     "mg",   "km",      "m",      "cm",       "mm",    "l",
        "ml",   "hz",    "khz",  "mhz"};
    return k;
}

const std::map<std::string, std::string> &kIrregularUnits() {
    static const std::map<std::string, std::string> k = {
        {"people", "person"}, {"children", "child"}, {"teeth", "tooth"}, {"feet", "foot"},
        {"mice", "mouse"},    {"geese", "goose"},    {"men", "man"},     {"women", "woman"}};
    return k;
}

std::pair<std::string, std::string> lesson_unit_forms(const std::string &word) {
    if (word.empty() || kInvariantUnits().count(word)) return {word, word};
    for (const auto &[pl, sg] : kIrregularUnits()) {
        if (word == pl || word == sg) return {sg, pl};
    }
    if (word.size() > 3 && ends_with(word, "ies")) {
        static const std::set<std::string> kIe = {"cookies", "pies", "ties", "brownies", "movies"};
        std::string sg = kIe.count(word) ? word.substr(0, word.size() - 1)
                                         : (word.substr(0, word.size() - 3) + "y");
        return {sg, word};
    }
    if (ends_with(word, "ches") || ends_with(word, "shes") || ends_with(word, "sses") ||
        ends_with(word, "xes") || ends_with(word, "zzes") || word == "buses" || word == "statuses") {
        return {word.substr(0, word.size() - 2), word};
    }
    if (ends_with(word, "s") && !ends_with(word, "ss") && !ends_with(word, "us") &&
        !ends_with(word, "is")) {
        return {word.substr(0, word.size() - 1), word};
    }
    if (word.size() > 1 && ends_with(word, "y") &&
        std::string_view("aeiou").find(word[word.size() - 2]) == std::string_view::npos) {
        return {word, word.substr(0, word.size() - 1) + "ies"};
    }
    if (ends_with(word, "ch") || ends_with(word, "sh") || ends_with(word, "s") ||
        ends_with(word, "x") || ends_with(word, "z")) {
        return {word, word + "es"};
    }
    return {word, word + "s"};
}

struct LessonFrame {
    std::string source_trimmed;
    size_t base_s = 0, base_e = 0;
    size_t delta_s = 0, delta_e = 0;
    size_t unit_s = 0, unit_e = 0;
    bool has_second = false;
    size_t second_s = 0, second_e = 0;
    int64_t base_val = 0;
    int64_t delta_val = 0;
    std::string action_raw;
    std::string source_donor;
    json context;
    std::string unit;
    std::string explicit_op;

    std::string changed_prompt(int64_t base, int64_t delta) const {
        struct Edit {
            size_t s, e;
            std::string val;
        };
        std::vector<Edit> edits = {{base_s, base_e, std::to_string(base)},
                                   {delta_s, delta_e, std::to_string(delta)}};
        if (context.value("frame", "") == kTransferFrame) {
            auto [sg, pl] = lesson_unit_forms(unit);
            auto maybe_edit = [&](size_t s, size_t e, int64_t cnt) {
                if (e > s) {
                    std::string orig = ascii_tolower(source_trimmed.substr(s, e - s));
                    if (orig == sg || orig == pl) edits.push_back({s, e, (cnt == 1) ? sg : pl});
                }
            };
            maybe_edit(unit_s, unit_e, base);
            if (has_second) maybe_edit(second_s, second_e, delta);
        }
        std::sort(edits.begin(), edits.end(), [](const Edit &a, const Edit &b) {
            return a.s > b.s || (a.s == b.s && a.e > b.e);
        });
        std::string text = source_trimmed;
        for (const auto &ed : edits) {
            text = text.substr(0, ed.s) + ed.val + text.substr(ed.e);
        }
        return text;
    }

    std::string format_answer(int64_t value) const {
        auto [sg, pl] = lesson_unit_forms(unit);
        std::string u = (std::llabs(value) == 1) ? sg : pl;
        std::string qty = u.empty() ? std::to_string(value) : (std::to_string(value) + " " + u);
        if (context.value("frame", "") == kTransferFrame) return qty + " now.";
        return qty + (!explicit_op.empty() ? "." : " left.");
    }
};

/* Exact parser for moc_count_lesson.STORY and moc_count_lesson.EXPRESSION */
std::optional<LessonFrame> lesson_bind(std::string_view prompt) {
    std::string s = trim_ws(prompt);
    if (s.empty()) return std::nullopt;

    auto read_number = [&](size_t pos, size_t &end_out, int64_t &val_out) -> bool {
        if (pos >= s.size() || !is_ascii_digit(s[pos])) return false;
        if (s[pos] == '0') {
            if (pos + 1 < s.size() && is_ascii_digit(s[pos + 1])) return false;
            end_out = pos + 1;
            val_out = 0;
            return true;
        }
        size_t j = pos;
        while (j < s.size() && is_ascii_digit(s[j]) && (j - pos) < 9) ++j;
        if (j < s.size() && is_ascii_digit(s[j])) return false;
        end_out = j;
        val_out = std::stoll(s.substr(pos, j - pos));
        return true;
    };
    auto read_word = [&](size_t pos, size_t &end_out) -> bool {
        if (pos >= s.size() || !is_ascii_alpha(s[pos])) return false;
        size_t j = pos;
        while (j < s.size() && is_ascii_alpha(s[j])) ++j;
        end_out = j;
        return true;
    };
    auto match_ci = [&](size_t pos, std::string_view lit, size_t &end_out) -> bool {
        if (pos + lit.size() > s.size()) return false;
        for (size_t i = 0; i < lit.size(); ++i) {
            if (ascii_tolower_char(s[pos + i]) != ascii_tolower_char(lit[i])) return false;
        }
        end_out = pos + lit.size();
        return true;
    };
    auto skip_ws1 = [&](size_t pos, size_t &end_out) -> bool {
        size_t j = pos;
        while (j < s.size() && is_ascii_space(s[j])) ++j;
        if (j == pos) return false;
        end_out = j;
        return true;
    };
    auto skip_sep1 = [&](size_t pos, size_t &end_out) -> bool {
        size_t j = pos;
        while (j < s.size() && (is_ascii_space(s[j]) || s[j] == ',' || s[j] == ';' || s[j] == '.')) ++j;
        if (j == pos) return false;
        end_out = j;
        return true;
    };

    // 1. Try STORY
    {
        size_t p = 0, np = 0;
        if (match_ci(p, "if", np) && skip_ws1(np, np)) p = np;
        if (match_ci(p, "i", np) && skip_ws1(np, np)) {
            p = np;
            bool ok_verb = false;
            if (match_ci(p, "have", np) || match_ci(p, "had", np)) {
                p = np;
                ok_verb = true;
            } else if (match_ci(p, "started", np) && skip_ws1(np, np) && match_ci(np, "with", np)) {
                p = np;
                ok_verb = true;
            } else if (match_ci(p, "start", np) && skip_ws1(np, np) && match_ci(np, "with", np)) {
                p = np;
                ok_verb = true;
            }
            size_t bs = 0, be = 0, us = 0, ue = 0;
            int64_t bval = 0;
            if (ok_verb && skip_ws1(p, bs) && read_number(bs, be, bval) && skip_ws1(be, us) &&
                read_word(us, ue)) {
                std::string unit = ascii_tolower(s.substr(us, ue - us));
                auto forms = lesson_unit_forms(unit);
                size_t sep_end = 0;
                if (skip_sep1(ue, sep_end)) {
                    // Two connector alternatives:
                    // A: (and\s+)?(then\s+)?i\s+
                    // B: (and(\s+then)?|then)\s+
                    std::vector<size_t> action_starts;
                    {
                        size_t q = sep_end, q2 = 0;
                        if (match_ci(q, "and", q2) && skip_ws1(q2, q2)) q = q2;
                        if (match_ci(q, "then", q2) && skip_ws1(q2, q2)) q = q2;
                        if (match_ci(q, "i", q2) && skip_ws1(q2, q2)) action_starts.push_back(q2);
                    }
                    {
                        size_t q = sep_end, q2 = 0;
                        if (match_ci(q, "and", q2)) {
                            size_t q3 = 0;
                            if (skip_ws1(q2, q3) && match_ci(q3, "then", q3) && skip_ws1(q3, q3)) {
                                action_starts.push_back(q3);
                            }
                            if (skip_ws1(q2, q3)) action_starts.push_back(q3);
                        } else if (match_ci(q, "then", q2) && skip_ws1(q2, q2)) {
                            action_starts.push_back(q2);
                        }
                    }

                    auto match_person = [&](size_t pos, size_t &end_out) -> bool {
                        static const std::vector<std::string> kPhrases = {
                            "another person", "someone else", "somebody else", "someone", "somebody",
                            "a friend",       "a neighbour",  "a neighbor",    "a parent", "a sibling",
                            "a colleague",    "my friend",    "my neighbour",  "my neighbor",
                            "my parent",      "my sibling",   "my colleague"};
                        for (const auto &ph : kPhrases) {
                            size_t e = 0;
                            if (match_ci(pos, ph, e) && (e == s.size() || !is_ascii_alpha(s[e]))) {
                                end_out = e;
                                return true;
                            }
                        }
                        // Case-sensitive proper name: [A-Z][a-z]{1,39}
                        if (pos < s.size() && s[pos] >= 'A' && s[pos] <= 'Z') {
                            size_t j = pos + 1;
                            while (j < s.size() && s[j] >= 'a' && s[j] <= 'z' && (j - pos) < 40) ++j;
                            if (j - pos >= 2 && (j == s.size() || !is_ascii_alpha(s[j]))) {
                                end_out = j;
                                return true;
                            }
                        }
                        return false;
                    };

                    auto match_tail = [&](size_t pos, std::string &asked_out) -> bool {
                        size_t q = 0;
                        if (!skip_sep1(pos, q)) return false;
                        if (!match_ci(q, "how", q) || !skip_ws1(q, q) || !match_ci(q, "many", q)) {
                            return false;
                        }
                        size_t after_hm = 0;
                        if (!skip_ws1(q, after_hm)) return false;
                        auto match_end = [&](size_t r) -> bool {
                            size_t r2 = 0;
                            bool ok = false;
                            // (?:do\s+)?i\s+(?:(?:now|still)\s+)?have(?: left| now| in total| altogether)?
                            {
                                size_t t = r, t2 = 0;
                                if (match_ci(t, "do", t2) && skip_ws1(t2, t2)) t = t2;
                                if (match_ci(t, "i", t2) && skip_ws1(t2, t2)) {
                                    t = t2;
                                    if ((match_ci(t, "now", t2) || match_ci(t, "still", t2)) &&
                                        skip_ws1(t2, t2)) {
                                        t = t2;
                                    }
                                    if (match_ci(t, "have", t2)) {
                                        t = t2;
                                        for (const char *sfx :
                                             {" left", " now", " in total", " altogether"}) {
                                            if (match_ci(t, sfx, t2)) {
                                                t = t2;
                                                break;
                                            }
                                        }
                                        r2 = t;
                                        ok = true;
                                    }
                                }
                            }
                            if (!ok && match_ci(r, "are remaining", r2)) ok = true;
                            if (!ok && match_ci(r, "are left", r2)) ok = true;
                            if (!ok && match_ci(r, "remain", r2)) ok = true;
                            if (!ok) return false;
                            while (r2 < s.size() && is_ascii_space(s[r2])) ++r2;
                            while (r2 < s.size() && (s[r2] == '?' || s[r2] == '.' || s[r2] == '!')) ++r2;
                            return r2 == s.size();
                        };
                        // Option 1: with asked word (not do|i|are|remain)
                        size_t aw_end = 0, after_aw = 0;
                        if (read_word(after_hm, aw_end)) {
                            std::string aw = ascii_tolower(s.substr(after_hm, aw_end - after_hm));
                            if (aw != "do" && aw != "i" && aw != "are" && aw != "remain" &&
                                skip_ws1(aw_end, after_aw) && match_end(after_aw)) {
                                asked_out = aw;
                                return true;
                            }
                        }
                        // Option 2: without asked word
                        if (match_end(after_hm)) {
                            asked_out.clear();
                            return true;
                        }
                        return false;
                    };

                    static const std::map<std::string, std::string> kReceiptVerbs = {
                        {"get", "get"}, {"got", "get"}, {"receive", "receive"}, {"received", "receive"}};
                    static const std::set<std::string> kNonDonors = {
                        "me",       "mine",      "myself", "self", "my",  "nobody", "noone",
                        "none",     "nowhere",   "them",   "themself", "themselves", "us",
                        "you",      "him",       "her",    "it",   "i"};

                    for (size_t as : action_starts) {
                        size_t ae1 = 0;
                        if (!read_word(as, ae1)) continue;
                        std::vector<size_t> act_ends = {ae1};
                        size_t sp_aw = 0, aw_end = 0;
                        if (skip_ws1(ae1, sp_aw) && match_ci(sp_aw, "away", aw_end) &&
                            (aw_end == s.size() || !is_ascii_alpha(s[aw_end]))) {
                            act_ends.insert(act_ends.begin(), aw_end);
                        }
                        for (size_t ae : act_ends) {
                            size_t ds = 0, de = 0;
                            int64_t dval = 0;
                            if (!skip_ws1(ae, ds) || !read_number(ds, de, dval)) continue;
                            std::string act_raw = s.substr(as, ae - as);
                            std::string act_low = ascii_tolower(act_raw);

                            // Enumerate optional (extra, second) candidates starting at `de`
                            struct SecOpt {
                                size_t end_pos;
                                bool has_extra;
                                bool has_second;
                                size_t sec_s, sec_e;
                                std::string sec_low;
                            };
                            std::vector<SecOpt> sec_opts;
                            size_t ws_after_d = 0;
                            if (skip_ws1(de, ws_after_d)) {
                                // Case: more + second
                                size_t m_end = 0, after_m = 0;
                                if (match_ci(ws_after_d, "more", m_end) && skip_ws1(m_end, after_m)) {
                                    size_t se = 0;
                                    if (match_ci(after_m, "of them", se) ||
                                        match_ci(after_m, "of those", se)) {
                                        sec_opts.push_back({se, true, true, after_m, se,
                                                            ascii_tolower(s.substr(after_m, se - after_m))});
                                    } else if (read_word(after_m, se)) {
                                        sec_opts.push_back({se, true, true, after_m, se,
                                                            ascii_tolower(s.substr(after_m, se - after_m))});
                                    }
                                }
                                // Case: no extra, just second
                                size_t se = 0;
                                if (match_ci(ws_after_d, "of them", se) ||
                                    match_ci(ws_after_d, "of those", se)) {
                                    sec_opts.push_back({se, false, true, ws_after_d, se,
                                                        ascii_tolower(s.substr(ws_after_d, se - ws_after_d))});
                                } else if (read_word(ws_after_d, se)) {
                                    sec_opts.push_back({se, false, true, ws_after_d, se,
                                                        ascii_tolower(s.substr(ws_after_d, se - ws_after_d))});
                                }
                            }
                            sec_opts.push_back({de, false, false, 0, 0, ""});

                            for (const auto &so : sec_opts) {
                                // Try with optional `from <source>` and without
                                struct SrcOpt {
                                    size_t end_pos;
                                    std::string donor;
                                };
                                std::vector<SrcOpt> src_opts;
                                size_t f1 = 0, f2 = 0, f3 = 0, pe = 0;
                                if (skip_ws1(so.end_pos, f1) && match_ci(f1, "from", f2) &&
                                    skip_ws1(f2, f3) && match_person(f3, pe)) {
                                    src_opts.push_back({pe, s.substr(f3, pe - f3)});
                                }
                                src_opts.push_back({so.end_pos, ""});

                                for (const auto &sr : src_opts) {
                                    std::string asked;
                                    if (!match_tail(sr.end_pos, asked)) continue;
                                    // Validate semantics (lines 110-122 of moc_count_lesson.py)
                                    bool sec_ok =
                                        (so.sec_low.empty() || so.sec_low == "of them" ||
                                         so.sec_low == "of those" || so.sec_low == "more" ||
                                         so.sec_low == forms.first || so.sec_low == forms.second);
                                    bool ask_ok = (asked.empty() || asked == forms.first ||
                                                   asked == forms.second);
                                    if (!sec_ok || !ask_ok) return std::nullopt;
                                    json ctx = {{"domain", "inventory_count"},
                                                {"operation", "one_change"},
                                                {"frame", "single-owner-count-v1"},
                                                {"unit", forms.second},
                                                {"action", act_low},
                                                {"change_modifier", (so.sec_low == "more") ? "more" : ""}};
                                    if (!sr.donor.empty()) {
                                        auto rit = kReceiptVerbs.find(act_low);
                                        if (rit == kReceiptVerbs.end() ||
                                            kNonDonors.count(ascii_tolower(sr.donor))) {
                                            return std::nullopt;
                                        }
                                        ctx["frame"] = kTransferFrame;
                                        ctx["action"] = rit->second;
                                        ctx["change_modifier"] = "";
                                    } else if (so.has_extra) {
                                        return std::nullopt;
                                    }
                                    LessonFrame fr;
                                    fr.source_trimmed = s;
                                    fr.base_s = bs;
                                    fr.base_e = be;
                                    fr.delta_s = ds;
                                    fr.delta_e = de;
                                    fr.unit_s = us;
                                    fr.unit_e = ue;
                                    fr.has_second = so.has_second;
                                    fr.second_s = so.sec_s;
                                    fr.second_e = so.sec_e;
                                    fr.base_val = bval;
                                    fr.delta_val = dval;
                                    fr.action_raw = act_raw;
                                    fr.source_donor = sr.donor;
                                    fr.context = std::move(ctx);
                                    fr.unit = unit;
                                    return fr;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // 2. Try EXPRESSION
    {
        size_t p = 0, np = 0;
        if (match_ci(p, "what", np) && skip_ws1(np, np) && match_ci(np, "is", np) && skip_ws1(np, np)) {
            p = np;
        }
        size_t bs = p, be = 0;
        int64_t bval = 0;
        if (!read_number(bs, be, bval)) return std::nullopt;
        p = be;
        std::string unit;
        size_t us = 0, ue = 0;
        if (skip_ws1(p, np)) {
            // Might be unit word, OR might be 'minus'/'plus'
            size_t we = 0;
            if (read_word(np, we)) {
                std::string w = ascii_tolower(s.substr(np, we - np));
                if (w != "minus" && w != "plus") {
                    unit = w;
                    us = np;
                    ue = we;
                    p = we;
                }
            }
        }
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        std::string op_name, act_raw;
        if (p < s.size() && s[p] == '+') {
            op_name = "add";
            act_raw = "+";
            ++p;
        } else if (p < s.size() && s[p] == '-') {
            op_name = "subtract";
            act_raw = "-";
            ++p;
        } else if (p + 3 <= s.size() && s.substr(p, 3) == "\xe2\x88\x92") { // −
            op_name = "subtract";
            act_raw = "\xe2\x88\x92";
            p += 3;
        } else if (match_ci(p, "minus", np) && (np == s.size() || !is_ascii_alpha(s[np]))) {
            op_name = "subtract";
            act_raw = s.substr(p, np - p);
            p = np;
        } else if (match_ci(p, "plus", np) && (np == s.size() || !is_ascii_alpha(s[np]))) {
            op_name = "add";
            act_raw = s.substr(p, np - p);
            p = np;
        } else {
            return std::nullopt;
        }
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        size_t ds = p, de = 0;
        int64_t dval = 0;
        if (!read_number(ds, de, dval)) return std::nullopt;
        p = de;
        std::string second;
        size_t ss = 0, se = 0;
        if (skip_ws1(p, np) && read_word(np, se)) {
            second = ascii_tolower(s.substr(np, se - np));
            ss = np;
            p = se;
        }
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        while (p < s.size() && (s[p] == '?' || s[p] == '.' || s[p] == '!')) ++p;
        if (p != s.size()) return std::nullopt;

        auto forms = lesson_unit_forms(unit);
        if (second != forms.first && second != forms.second) return std::nullopt;

        LessonFrame fr;
        fr.source_trimmed = s;
        fr.base_s = bs;
        fr.base_e = be;
        fr.delta_s = ds;
        fr.delta_e = de;
        fr.unit_s = us;
        fr.unit_e = ue;
        fr.has_second = !second.empty();
        fr.second_s = ss;
        fr.second_e = se;
        fr.base_val = bval;
        fr.delta_val = dval;
        fr.action_raw = act_raw;
        fr.context = {{"domain", "integer_expression"},
                      {"operation", op_name},
                      {"frame", "equal-unit-integer-v1"}};
        fr.unit = unit;
        fr.explicit_op = op_name;
        return fr;
    }
}

int64_t lesson_parse_count_claim(const std::string &answer, const LessonFrame &frame) {
    std::string text = replace_all(answer, "**", "");
    text = replace_all(text, "\xe2\x88\x92", "-");
    text = replace_all(text, "\xe2\x80\x99", "'");
    text = trim_ws(text);

    std::string unit_pat;
    if (!frame.unit.empty()) {
        auto [sg, pl] = lesson_unit_forms(frame.unit);
        std::vector<std::string> vars;
        vars.push_back(sg);
        if (pl != sg) vars.push_back(pl);
        std::sort(vars.begin(), vars.end(),
                  [](const std::string &a, const std::string &b) { return a.size() > b.size(); });
        unit_pat = R"(\s+(?:)" + regex_escape(vars[0]) +
                   (vars.size() > 1 ? ("|" + regex_escape(vars[1])) : "") + ")";
    }

    static const std::regex kWitnessRe(
        R"((.+?)\s*\(\s*(\d+)\s*([+-])\s*(\d+)(?:\s*=\s*(-?\d+))?\s*\)[.!]?)", std::regex::icase);
    std::smatch wm;
    bool has_witness = std::regex_match(text, wm, kWitnessRe);
    int64_t witness_value = 0;
    if (has_witness) {
        std::string claim = wm[1].str();
        int64_t left = std::stoll(wm[2].str());
        std::string sym = wm[3].str();
        int64_t right = std::stoll(wm[4].str());
        std::string op = (sym == "+") ? "add" : "subtract";
        witness_value = (op == "add") ? (frame.base_val + frame.delta_val)
                                      : (frame.base_val - frame.delta_val);
        bool bad = (left != frame.base_val || right != frame.delta_val);
        if (wm[5].matched && !wm[5].str().empty() && witness_value != std::stoll(wm[5].str())) {
            bad = true;
        }
        if (!frame.explicit_op.empty() && op != frame.explicit_op) bad = true;
        if (bad) throw ValueError("The teacher's arithmetic witness conflicts with the bound counts.");
        text = claim;
    }

    std::string prefix =
        R"((?:(?:you(?: would| now| still|'d| will)? have|there (?:is|are|would be)|you(?: are|'re) left with|you end up with)\s+)?)";
    std::string suffix = R"((?:\s+(?:left|remaining|in total|now))?[.!]?)";
    std::regex ans_re(prefix + R"((-?[0-9]+))" + unit_pat + suffix, std::regex::icase);
    std::smatch am;
    if (std::regex_match(text, am, ans_re)) {
        int64_t val = std::stoll(am[1].str());
        if (!has_witness || val == witness_value) return val;
    }
    if (has_witness) {
        throw ValueError("The teacher's count disagrees with its arithmetic witness.");
    }
    if (!frame.explicit_op.empty()) {
        std::string op_re = (frame.explicit_op == "add") ? R"(\+)" : "-";
        std::regex eq_re(std::to_string(frame.base_val) + "(?:" + unit_pat + R"()?\s*)" + op_re +
                             R"(\s*)" + std::to_string(frame.delta_val) + "(?:" + unit_pat +
                             R"()?\s*=\s*(-?[0-9]+)(?:)" + unit_pat + R"()?[.!]?$)",
                         std::regex::icase);
        std::smatch em;
        if (std::regex_match(text, em, eq_re)) return std::stoll(em[1].str());
    }
    throw ValueError("The teacher's visible answer did not verify a single result for the bound inputs.");
}

int64_t lesson_observed_value(const json &native, const LessonFrame &frame) {
    if (native.value("route", "") != "inkling" || native.value("finish_reason", "") != "eos" ||
        native.value("id", "").empty() || native.value("prompt_rows", 0) <= 0) {
        throw ValueError("A completed native teacher answer is required.");
    }
    return lesson_parse_count_claim(native.value("answer", ""), frame);
}

std::optional<json> lesson_lookup(const StoreGuard &store, const LessonFrame &frame) {
    auto rec = store.lookup_execution(frame.context);
    if (rec || !frame.explicit_op.empty()) return rec;
    auto [sg, pl] = lesson_unit_forms(frame.unit);
    if (sg != pl) {
        json legacy = frame.context;
        legacy["unit"] = sg;
        return store.lookup_execution(legacy);
    }
    return std::nullopt;
}

int64_t lesson_value_of(const json &record, const LessonFrame &frame) {
    json graph = record.value("graph", json::object());
    json nodes = graph.value("nodes", json::array());
    bool valid = (nodes.is_array() && nodes.size() == 3 &&
                  nodes[0].value("op", "") == "base" && nodes[0].value("inputs", json()).empty() &&
                  nodes[1].value("op", "") == "rate" && nodes[1].value("inputs", json()).empty() &&
                  graph.value("output", -1) == 2 && nodes[2].value("inputs", json()) == json::array({0, 1}));
    std::string op = valid ? nodes[2].value("op", "") : "";
    bool op_ok = frame.explicit_op.empty() ? (op == "add" || op == "subtract") : (op == frame.explicit_op);
    if (!valid || !op_ok) {
        throw ValueError("The stored graph does not implement the bound two-operand contract.");
    }
    return (op == "add") ? (frame.base_val + frame.delta_val) : (frame.base_val - frame.delta_val);
}

json lesson_admit_observation(const StoreGuard &store, const std::string &prompt, const json &teacher,
                              const std::function<json(const std::string &)> &call_fn,
                              json *stages_out = nullptr) {
    auto frame_opt = lesson_bind(prompt);
    if (!frame_opt) {
        throw ValueError("Expected a bound integer expression or single-owner count change.");
    }
    const LessonFrame &frame = *frame_opt;
    int64_t value = lesson_observed_value(teacher, frame);
    auto prior = lesson_lookup(store, frame);
    if (prior) {
        if (lesson_value_of(*prior, frame) != value) {
            throw ValueError("The teacher answer conflicts with the existing graph.");
        }
        return {{"context", frame.context},
                {"program", prior->at("program")},
                {"changed", false},
                {"observations", json::array()}};
    }
    json observations = json::array();
    std::set<std::string> cands;
    if (!frame.explicit_op.empty()) cands.insert(frame.explicit_op);
    else cands = {"add", "subtract"};

    auto observe = [&](const LessonFrame &binding, const json &native, int64_t result) {
        int64_t x = binding.base_val, y = binding.delta_val;
        observations.push_back({{"inputs", json::array({x, y})},
                                {"result", result},
                                {"request_id", native.at("id")},
                                {"prompt_positions", native.at("prompt_rows")},
                                {"decode_positions", native.value("decode_rows", 0)},
                                {"answer_sha256", sha256_hex(native.at("answer").get<std::string>())}});
        std::set<std::string> next_c;
        for (const auto &op : cands) {
            int64_t expected = (op == "add") ? (x + y) : (x - y);
            if (expected == result) next_c.insert(op);
        }
        cands = std::move(next_c);
        if (binding.context.value("frame", "") == kTransferFrame && result < x) {
            throw ValueError("The teacher's count decreased after an incoming transfer.");
        }
        if (cands.empty() || (frame.explicit_op.empty() && result < 0)) {
            throw ValueError("No supported inventory or arithmetic operation agrees with the teacher.");
        }
    };

    observe(frame, teacher, value);
    static const std::array<std::pair<int64_t, int64_t>, 3> kProbes = {{{31, 7}, {48, 11}, {73, 4}}};
    for (const auto &[px, py] : kProbes) {
        if (px == frame.base_val && py == frame.delta_val) continue;
        std::string q = frame.changed_prompt(px, py);
        json probe = call_fn(q);
        if (stages_out) {
            stages_out->push_back({{"name", "count_probe"},
                                   {"label", "Check Inkling on changed counts"},
                                   {"status", "executed"},
                                   {"details",
                                    {{"prompt", q},
                                     {"teacher_request_id", probe.value("id", "")},
                                     {"output", probe.value("answer", "")},
                                     {"prompt_positions", probe.value("prompt_rows", 0)},
                                     {"decode_positions", probe.value("decode_rows", 0)}}}});
        }
        auto b2 = lesson_bind(q);
        if (!b2) throw ValueError("Probe prompt failed to bind.");
        observe(*b2, probe, lesson_observed_value(probe, *b2));
        if (observations.size() == 3) break;
    }
    if (cands.size() != 1) {
        throw ValueError("The observations did not identify a unique operation.");
    }
    std::string op = *cands.begin();
    json graph = {{"schema", "anpm.expression-dag.v1"},
                  {"nodes",
                   json::array({{{"op", "base"}, {"inputs", json::array()}},
                                {{"op", "rate"}, {"inputs", json::array()}},
                                {{"op", op}, {"inputs", json::array({0, 1})}}})},
                  {"output", 2}};
    json program = json::array({"base", "rate", op});
    json evidence = {{"source", "ordinary Inkling answer plus two changed-input teacher probes"},
                     {"policy", "two-count-induction-v1"},
                     {"validation", "all three observations agree with the graph"},
                     {"teacher_request_id", teacher.at("id")},
                     {"operand_roles", json::array({"initial_count", "change_count"})},
                     {"observations", observations}};
    store.admit(frame.context, program, evidence, graph);
    return {{"context", frame.context},
            {"program", program},
            {"changed", true},
            {"observations", observations}};
}

} // namespace

/* ============================================================================
 * Error & Memory Helpers (declared in counting_internal.hpp)
 * ============================================================================ */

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
 * Core Shared Primitives (number_spans, choice_role_frame, repeated_choices)
 * ============================================================================ */

std::vector<NumberSpan> number_spans(std::string_view prompt) {
    auto idx = Utf8Index::build(prompt);
    if (idx.cp_len() > 1200) return {};
    const auto &words = number_word_table();
    std::vector<NumberSpan> result;
    size_t i = 0, n = idx.cp_len();
    while (i < n) {
        bool left_ok = (i == 0) || !is_unicode_word(idx.cps[i - 1]);
        if (!left_ok) {
            ++i;
            continue;
        }
        // Check ASCII digits
        if (idx.cps[i] >= '0' && idx.cps[i] <= '9') {
            size_t j = i;
            while (j < n && idx.cps[j] >= '0' && idx.cps[j] <= '9') ++j;
            bool right_ok = (j == n) || !is_unicode_word(idx.cps[j]);
            if (right_ok) {
                std::string raw = idx.slice(prompt, i, j);
                if (raw.size() > 2 || (raw.size() > 1 && raw[0] == '0')) return {};
                int val = std::stoi(raw);
                result.push_back({i, j, std::move(raw), val});
                if (result.size() > 12) return {};
                i = j;
                continue;
            }
        }
        // Check English number words 0..39
        bool matched_word = false;
        if ((idx.cps[i] >= 'a' && idx.cps[i] <= 'z') || (idx.cps[i] >= 'A' && idx.cps[i] <= 'Z')) {
            for (const auto &[w, val] : words) {
                if (i + w.size() > n) continue;
                bool eq = true;
                for (size_t k = 0; k < w.size(); ++k) {
                    uint32_t cp = idx.cps[i + k];
                    if (cp >= 128 || ascii_tolower_char(static_cast<char>(cp)) != w[k]) {
                        eq = false;
                        break;
                    }
                }
                if (eq) {
                    size_t j = i + w.size();
                    if (j == n || !is_unicode_word(idx.cps[j])) {
                        result.push_back({i, j, idx.slice(prompt, i, j), val});
                        if (result.size() > 12) return {};
                        i = j;
                        matched_word = true;
                        break;
                    }
                }
            }
        }
        if (!matched_word) ++i;
    }
    return result;
}

std::optional<std::pair<std::vector<ChoiceToken>, json>> choice_role_frame(std::string_view prompt) {
    auto tokens = choice_role_tokens(prompt);
    if (tokens.empty()) return std::nullopt;
    std::vector<std::pair<std::string, std::vector<ChoiceToken>>> clauses;
    std::vector<ChoiceToken> cur;
    for (const auto &tok : tokens) {
        if (tok.key == "w." || tok.key == "w?") {
            if (!cur.empty()) {
                clauses.emplace_back(tok.key, std::move(cur));
                cur.clear();
            }
        } else {
            cur.push_back(tok);
        }
    }
    if (!cur.empty()) clauses.emplace_back("w.", std::move(cur));
    std::vector<size_t> qidx;
    for (size_t i = 0; i < clauses.size(); ++i) {
        if (clauses[i].first == "w?") qidx.push_back(i);
    }
    if (qidx.size() == 1 && qidx[0] == clauses.size() - 1) {
        auto last = std::move(clauses.back());
        clauses.pop_back();
        clauses.insert(clauses.begin(), std::move(last));
    }
    std::vector<ChoiceToken> ordered;
    json sig = json::array();
    for (const auto &[mark, content] : clauses) {
        json keys = json::array();
        for (const auto &t : content) {
            ordered.push_back(t);
            keys.push_back(t.key);
        }
        sig.push_back(json::array({mark, keys}));
    }
    std::string language_id = sha256_hex(to_json_ascii(sig));
    return std::make_pair(std::move(ordered),
                          json{{"domain", "basic_math"},
                               {"operation", "bind_ordered_choice_roles"},
                               {"policy", "complete-source-spans-v1"},
                               {"language_id", language_id}});
}

std::optional<Dimensions> repeated_choices_bind(std::string_view prompt) {
    if (Utf8Index::build(prompt).cp_len() > 600) return std::nullopt;
    std::string text = collapse_ws(ascii_tolower(prompt));
    static const std::regex kGamePfx(R"(^in (?:the|a) game (?:of|called) [a-z][a-z0-9-]{0,24},\s*)");
    text = std::regex_replace(text, kGamePfx, "");

    static const std::regex kSplit(
        R"([.!?;,]+|\s+and\s+(?=(?:no |all |each |every |the [a-z]+ may )))");
    std::vector<std::string> pieces;
    {
        std::sregex_token_iterator it(text.begin(), text.end(), kSplit, -1), end;
        for (; it != end; ++it) {
            std::string p = trim_ws(it->str());
            if (!p.empty()) pieces.push_back(std::move(p));
        }
    }
    static const std::string kNum =
        R"((?:[0-9]{1,2}|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve))";
    static const std::string kSym =
        R"((?:colou?rs?|symbols?|letters?|digits?|choices?|options?|characters?))";
    static const std::string kPlace = R"((?:positions?|slots?|places?))";
    static const std::string kObj =
        R"((?:(?:possible|secret|distinct|different|ordered|access|valid)\s+)*(?:codes?|sequences?|arrangements?|strings?|patterns?|configurations?|passwords?))";
    static const std::regex kTarget(
        "how many (?:" + kObj + R"()(?:(?: are (?:there|possible)| can (?:be (?:formed|made)|you (?:form|make))))?)");
    if (pieces.size() < 2 || !std::regex_match(pieces.back(), kTarget)) return std::nullopt;

    static const std::regex kChoiceDim(R"(\b()" + kNum + R"()\s+(?:(?:different|distinct|available|possible)\s+)?)" + kSym + R"(\b)");
    static const std::regex kPlaceDim(R"(\b()" + kNum + R"()[ -]+(?:(?:ordered|labeled|labelled|numbered)\s+)?)" + kPlace + R"(\b)");
    static const std::regex kFill(
        "(?:no " + kPlace + " (?:can|may) be (?:left )?(?:empty|blank)|(?:each|every|all(?: the)?) " +
        kPlace + " (?:is|are|must be|has to be) (?:filled|occupied)|(?:each|every) " + kPlace +
        " (?:uses|holds|contains) (?:one|a single) " + kSym + ")");
    static const std::regex kRepeat(
        "(?:(?:(?:a|the|each) )?" + kSym +
        " (?:can|may) (?:be (?:repeated|reused)|repeat)|repetitions? (?:is|are) (?:allowed|permitted)|(?:with replacement|repeats allowed))");
    static const std::string kLead = "(?:(?:an?|the) )?(?:" + kObj + "|row|board|lock)";
    static const std::vector<std::regex> kDimStmt = {
        std::regex("(?:" + kLead + " (?:has|uses|contains|provides) |there are |for (?:an?|the) row of )?(?:@slots|@choices)(?: per (?:slot|position))?"),
        std::regex("(?:" + kLead + " (?:has|uses|contains|provides) )?(?:@choices|@slots) and (?:has |uses )?(?:@choices|@slots)(?: per (?:slot|position))?"),
        std::regex("(?:" + kObj + ") are (?:formed|made) by (?:placing|putting) (?:pegs|pieces|tokens) of @choices (?:in|into) @slots"),
        std::regex("(?:" + kLead + " (?:has|uses) )?@slots (?:using|with|from) @choices"),
        std::regex("(?:an? )?@slots (?:" + kObj + ") (?:uses|has|can use) @choices")};
    static const std::regex kPerSlotOpt("(?:each|every) " + kPlace + " (?:has|offers) @choices");
    static const std::regex kPerSlotVal(
        "(?:each|every) " + kPlace +
        " (?:uses|takes|holds|must (?:contain|hold)|is filled with) (?:one|any one) of (?:the )?@choices");
    static const std::regex kSymRe(R"(\b)" + kSym + R"(\b)");

    auto parse_small = [](const std::string &v) -> int {
        if (is_all_ascii_digits(v)) return std::stoi(v);
        static const std::array<std::string, 13> kW = {"zero", "one",  "two",   "three", "four",
                                                       "five", "six",  "seven", "eight", "nine",
                                                       "ten",  "eleven", "twelve"};
        for (size_t i = 0; i < kW.size(); ++i) {
            if (kW[i] == v) return static_cast<int>(i);
        }
        return -1;
    };
    auto symbol_kinds = [](const std::string &cl) {
        std::set<std::string> ks;
        for (auto it = std::sregex_iterator(cl.begin(), cl.end(), kSymRe);
             it != std::sregex_iterator(); ++it) {
            std::string w = (*it)[0].str();
            if (!w.empty() && w.back() == 's') w.pop_back();
            w = replace_all(w, "colour", "color");
            ks.insert(w);
        }
        return ks;
    };

    std::vector<int> choices_v, slots_v;
    bool repeat = false, filled = false;
    std::set<std::string> choice_kinds, repeated_kinds, filled_kinds;
    for (size_t i = 0; i + 1 < pieces.size(); ++i) {
        std::string clause = pieces[i];
        if (starts_with(clause, "and ")) clause = clause.substr(4);
        if (std::regex_match(clause, kFill)) {
            auto sk = symbol_kinds(clause);
            filled_kinds.insert(sk.begin(), sk.end());
            filled = true;
            continue;
        }
        if (std::regex_match(clause, kRepeat)) {
            auto sk = symbol_kinds(clause);
            repeated_kinds.insert(sk.begin(), sk.end());
            repeat = true;
            continue;
        }
        auto sub_dim = [&](const std::regex &pat, bool is_choices, const std::string &tag) {
            std::string out;
            size_t last = 0;
            for (auto it = std::sregex_iterator(clause.begin(), clause.end(), pat);
                 it != std::sregex_iterator(); ++it) {
                size_t p0 = static_cast<size_t>(it->position(0));
                size_t p1 = p0 + static_cast<size_t>(it->length(0));
                out.append(clause, last, p0 - last);
                int v = parse_small((*it)[1].str());
                if (is_choices) {
                    choices_v.push_back(v);
                    auto sk = symbol_kinds((*it)[0].str());
                    choice_kinds.insert(sk.begin(), sk.end());
                } else {
                    slots_v.push_back(v);
                }
                out.append(tag);
                last = p1;
            }
            out.append(clause, last, clause.size() - last);
            clause = std::move(out);
        };
        sub_dim(kChoiceDim, true, "@choices");
        sub_dim(kPlaceDim, false, "@slots");
        if (std::regex_match(clause, kPerSlotVal)) {
            filled = true;
        } else if (std::regex_match(clause, kPerSlotOpt)) {
            for (const auto &k : choice_kinds) {
                if (k != "choice" && k != "option") return std::nullopt;
            }
        } else {
            bool ok = false;
            for (const auto &p : kDimStmt) {
                if (std::regex_match(clause, p)) {
                    ok = true;
                    break;
                }
            }
            if (!ok) return std::nullopt;
        }
    }
    for (const auto &k : repeated_kinds) {
        if (!choice_kinds.count(k)) return std::nullopt;
    }
    for (const auto &k : filled_kinds) {
        if (!choice_kinds.count(k)) return std::nullopt;
    }
    if (!repeat || !filled || choices_v.size() != 1 || slots_v.size() != 1) return std::nullopt;
    int c = choices_v[0], s = slots_v[0];
    if (1 <= c && c <= 32 && 1 <= s && s <= 16) return Dimensions(c, s);
    return std::nullopt;
}

u128 repeated_choices_execute(const json &record, const Dimensions &dims, json *stages_out) {
    if (record != repeated_choices_graph()) {
        throw ValueError("The choices program has unknown operations or operand order.");
    }
    std::vector<u128> values;
    const auto &nodes = record.at("nodes");
    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        std::string op = node.at("op").get<std::string>();
        std::vector<u128> inputs;
        json in_json = json::array();
        for (const auto &j : node.at("inputs")) {
            u128 v = values.at(j.get<size_t>());
            inputs.push_back(v);
            in_json.push_back(u128_to_json(v));
        }
        u128 val = 0;
        if (op == "choices_per_position") val = static_cast<u128>(dims.choices);
        else if (op == "ordered_position_count") val = static_cast<u128>(dims.slots);
        else val = ipow128(static_cast<int>(inputs[0]), static_cast<int>(inputs[1]));
        values.push_back(val);
        if (stages_out) {
            stages_out->push_back({{"name", "choice_node_" + std::to_string(i)},
                                   {"label", op},
                                   {"status", "ok"},
                                   {"details",
                                    {{"node", static_cast<int>(i)},
                                     {"operation", op},
                                     {"operand_nodes", node.at("inputs")},
                                     {"input_value", in_json},
                                     {"output_value", u128_to_json(val)}}}});
        }
    }
    return values.at(record.at("output").get<size_t>());
}

bool repeated_choices_handle(const StoreGuard &store, const std::string &prompt, json &run) {
    std::optional<Dimensions> dims = repeated_choices_bind(prompt);
    std::optional<json> learned;
    if (!dims) {
        auto inspected = inspect_scope(store, prompt);
        if (inspected) {
            if (!inspected->first) {
                run["count_scope_nomination"] = inspected->second;
                if (!run.contains("stages")) run["stages"] = json::array();
                run["stages"].push_back({{"name", "count_scope_nomination"},
                                         {"label", "Suggest a counting lesson for the teacher"},
                                         {"status", "observed"},
                                         {"details", inspected->second}});
                return false;
            }
            dims = *inspected->first;
            learned = inspected->second;
        }
    }
    if (!dims) return false;
    auto rec = store.lookup_execution(repeated_choices_contract());
    if (!rec || !rec->value("numeric_qualified", false) ||
        rec->value("graph", json()) != repeated_choices_graph()) {
        return false;
    }
    if (!run.contains("stages")) run["stages"] = json::array();
    if (learned) {
        run["router_binding"] = *learned;
        run["stages"].push_back({{"name", "learned_choice_roles"},
                                 {"label", "Teacher-verified wording \xc2\xb7 choices and slots"},
                                 {"status", "ok"},
                                 {"details", *learned}});
    }
    json bindings = {{"choices", dims->choices},
                     {"slots", dims->slots},
                     {"repetition", true},
                     {"ordered", true},
                     {"empty_slots", false}};
    run["stages"].push_back({{"name", "bind"},
                             {"label", "Bind ordered, filled positions and repeatable choices"},
                             {"status", "ok"},
                             {"details", bindings}});
    std::string identity = contract_id_str(repeated_choices_contract());
    run["admission"] = {{"decision", "hit"},
                        {"label", "Load the qualified finite-choice graph"},
                        {"status", "ok"},
                        {"contract", repeated_choices_contract()},
                        {"receipt_contract_id", identity}};
    u128 total = repeated_choices_execute(rec->at("graph"), *dims, &run["stages"]);
    std::string ans = u128_to_string(total);
    run["route"] = "moc";
    run["accepted"] = true;
    run["answer"] = ans;
    run["variant"] = "ordered_independent_choices";
    run["bindings"] = bindings;
    run["program"] = rec->at("program");
    run["compiled_graph"] = rec->at("graph");
    run["contract_id"] = identity;
    run["prompt_rows"] = 0;
    run["decode_rows"] = 0;
    run["stages"].push_back({{"name", "finish"},
                             {"label", "Return the number of possible ordered outcomes"},
                             {"status", "ok"},
                             {"details", {{"answer", ans}}}});
    return true;
}

/* Exact port of moc_repeated_choices.conclusion + moc_choice_role_teaching.visible_count */
std::optional<u128> visible_count_from_text(std::string_view raw_text) {
    std::string answer(raw_text);
    auto conclusion = [&](const std::string &ans) -> std::optional<u128> {
        static const std::regex kUnc(
            R"(\b(?:maybe|approximately|assuming|instead|unclear|whether|might)\b)",
            std::regex::icase);
        if (ans.size() > 10000 || std::regex_search(ans, kUnc)) return std::nullopt;
        std::string text = replace_all(ans, "**", "");
        text = replace_all(text, "$", "");
        text = replace_all(text, R"(\,)", "");
        text = replace_all(text, R"(\!)", "");
        // Strip thousands commas: (?<=\d),(?=\d{3}\b)
        {
            std::string out;
            out.reserve(text.size());
            for (size_t i = 0; i < text.size(); ++i) {
                if (text[i] == ',' && i > 0 && is_ascii_digit(text[i - 1]) && i + 3 < text.size() &&
                    is_ascii_digit(text[i + 1]) && is_ascii_digit(text[i + 2]) &&
                    is_ascii_digit(text[i + 3]) &&
                    (i + 4 == text.size() || !is_ascii_word(text[i + 4]))) {
                    continue;
                }
                out.push_back(text[i]);
            }
            text = std::move(out);
        }
        text = std::regex_replace(text, std::regex(R"(\\(?:boxed|text|mathrm)\{([^{}]+)\})"), "$1");
        text = std::regex_replace(text, std::regex(R"(\\[\[\]()])"), "");

        static const std::string kObj =
            R"((?:(?:possible|secret|distinct|different|ordered|access|valid)\s+)*(?:codes?|sequences?|arrangements?|strings?|patterns?|configurations?|passwords?))";
        static const std::string kClaim = "(?:answer|result|total|number of (?:possible )?" + kObj + ")";
        static const std::string kNum = R"(([+-]?[0-9]+(?:\.[0-9]+)?))";
        static const std::regex kClaimRe(R"(\b)" + kClaim + R"(\s*(?:is\b|[:=])\s*)" + kNum,
                                         std::regex::icase);
        static const std::regex kOpRe(
            R"(^[ \t]*(?:[*/^×+÷−-]|\\(?:times|cdot|div)\b|times\b))", std::regex::icase);
        static const std::regex kEqRe(R"(=\s*)" + kNum);
        static const std::regex kIntLit(R"([+]?\d{1,30}(?:\.0+)?)");

        std::vector<u128> labels;
        for (auto it = std::sregex_iterator(text.begin(), text.end(), kClaimRe);
             it != std::sregex_iterator(); ++it) {
            std::string literal = (*it)[1].str();
            size_t end_p = static_cast<size_t>(it->position(0) + it->length(0));
            size_t nl = text.find('\n', end_p);
            std::string rem = (nl == std::string::npos) ? text.substr(end_p)
                                                        : text.substr(end_p, nl - end_p);
            if (std::regex_search(rem, kOpRe)) {
                std::vector<std::smatch> eqs;
                for (auto eit = std::sregex_iterator(rem.begin(), rem.end(), kEqRe);
                     eit != std::sregex_iterator(); ++eit) {
                    eqs.push_back(*eit);
                }
                if (eqs.empty()) return std::nullopt;
                size_t after_eq = static_cast<size_t>(eqs.back().position(0) + eqs.back().length(0));
                if (std::regex_search(rem.substr(after_eq), kOpRe)) return std::nullopt;
                literal = eqs.back()[1].str();
            }
            if (!std::regex_match(literal, kIntLit)) return std::nullopt;
            if (!literal.empty() && literal[0] == '+') literal = literal.substr(1);
            size_t dot = literal.find('.');
            if (dot != std::string::npos) literal = literal.substr(0, dot);
            u128 lv = 0;
            if (!parse_u128(literal, lv)) return std::nullopt;
            labels.push_back(lv);
        }

        // Ending integer match
        static const std::regex kEnd(
            R"((?:^|[=:]\s*|\b(?:are|is|yields|gives)\s+)([0-9]{1,30})(?:\s+(?:possible\s+)?(?:)" +
                kObj + R"(|ways|outcomes))?[.!]?\s*$)",
            std::regex::icase);
        std::smatch em;
        if (!std::regex_search(text, em, kEnd)) return std::nullopt;
        // Verify (?<![\d.\-]) before digits
        size_t dpos = static_cast<size_t>(em.position(1));
        if (dpos > 0 && (is_ascii_digit(text[dpos - 1]) || text[dpos - 1] == '.' ||
                         text[dpos - 1] == '-')) {
            return std::nullopt;
        }
        u128 val = 0;
        if (!parse_u128(em[1].str(), val)) return std::nullopt;
        for (u128 lv : labels) {
            if (lv != val) return std::nullopt;
        }
        return val;
    };

    auto val = conclusion(answer);
    if (!val && answer.size() <= 110) {
        static const std::regex kTerse(
            R"(\s*(?:\*\*)?(\d{1,24})(?:\*\*)?(?:\s+[A-Za-z -]+)?[.!]?\s*)");
        static const std::regex kHedge(R"(\b(if|maybe|or|approximately|assuming|unless)\b)",
                                       std::regex::icase);
        std::smatch m;
        if (std::regex_match(answer, m, kTerse) && !std::regex_search(answer, kHedge)) {
            u128 v = 0;
            if (parse_u128(m[1].str(), v)) return v;
        }
    }
    return val;
}

/* ============================================================================
 * Clarification Engine (moc_count_clarification.py)
 * ============================================================================ */

std::optional<json> clarification_lookup(const StoreGuard &store, std::string_view prompt) {
    auto parts = clarification_frame(prompt);
    if (!parts) return std::nullopt;
    const auto &[contract, nums] = *parts;
    auto row = store.lookup_execution(contract);
    if (!row || !row->contains("program")) return std::nullopt;
    const auto &prog = row->at("program");
    if (!prog.is_array() || prog.size() != 2 ||
        prog[0].get<std::string>() != kClarificationFormat) {
        return std::nullopt;
    }
    Bytes bs;
    if (!hex_to_bytes(prog[1].get<std::string>(), bs) || bs.size() != 4) return std::nullopt;
    uint8_t index = bs[0], field = bs[1], state = bs[2], clause_index = bs[3];
    if (index > 1 || field >= kClarifChoices.size() || state >= kClarifStates.size()) {
        return std::nullopt;
    }
    std::string role = kClarifChoices[field];
    int c = *nums[index].value;
    int s = *nums[1 - index].value;
    auto [r0, r1] = clarification_results(role, c, s);
    if (r0 == r1 || clause_index >= clarification_rule_clauses(prompt).size()) return std::nullopt;
    const auto &[left, right] = kOptionLabels().at(role);
    std::string answer =
        kClarifQuestions().at(role) + " Reply 1 (" + left + ") or 2 (" + right + ").";
    return json{{"contract", contract},
                {"contract_id", contract_id_str(contract)},
                {"rule", role},
                {"state", kClarifStates[state]},
                {"choices", c},
                {"slots", s},
                {"clause_index", static_cast<int>(clause_index)},
                {"program", prog},
                {"answer", answer}};
}

std::pair<std::optional<std::string>, std::optional<json>> clarification_resolve_reply(
    const std::optional<std::pair<std::string, json>> &pending, const std::string &reply) {
    if (!pending) return {std::nullopt, std::nullopt};
    const auto &[source, binding] = *pending;
    std::string role = binding.at("rule").get<std::string>();
    if (role == "position_correspondence") return correspondence_reply(source, binding, reply);
    if (role == "distinct_classes") return equivalence_reply(source, binding, reply);

    std::string value = trim_ws(reply);
    std::string key = trim_ws(rtrim_chars(utf8_casefold(value), ".!"));
    std::optional<int> index;
    if (key == "1" || key == "yes") index = 0;
    else if (key == "2" || key == "no") index = 1;
    if (!index) {
        const auto &opt_lbl = kOptionLabels().at(role);
        const auto &res_lbl = kClarifResolutions().at(role);
        std::array<std::pair<std::string, std::string>, 2> sides = {
            {{opt_lbl.first, res_lbl.first}, {opt_lbl.second, res_lbl.second}}};
        for (int side = 0; side < 2; ++side) {
            std::set<std::string> whole = {utf8_casefold(sides[side].first),
                                           rtrim_chars(utf8_casefold(sides[side].second), ".!")};
            std::string agree = (side == 0) ? "yes" : "no";
            bool hit = whole.count(key) > 0;
            if (!hit && starts_with(key, agree + ",")) {
                std::string after = trim_ws(key.substr(agree.size() + 1));
                if (whole.count(after)) hit = true;
            }
            if (hit) {
                index = side;
                break;
            }
        }
    }
    std::string resolution;
    if (!index) {
        const auto &opt_lbl = kOptionLabels().at(role);
        const auto &res_lbl = kClarifResolutions().at(role);
        std::array<std::string, 4> labels = {opt_lbl.first, opt_lbl.second, res_lbl.first,
                                             res_lbl.second};
        bool starts_opt = false;
        for (const auto &lbl : labels) {
            if (starts_with(key, rtrim_chars(utf8_casefold(lbl), ".!") + " ")) {
                starts_opt = true;
                break;
            }
        }
        static const std::regex kYesNo(R"(^(?:yes|no)\b)");
        if (Utf8Index::build(value).cp_len() > 240 || value.find('?') != std::string::npos ||
            !(std::regex_search(key, kYesNo) || starts_opt)) {
            return {std::nullopt, std::nullopt};
        }
        resolution = value;
    } else {
        const auto &res_lbl = kClarifResolutions().at(role);
        resolution = (*index == 0) ? res_lbl.first : res_lbl.second;
    }
    auto resolved = clarification_repaired_prompt(source, binding.at("clause_index").get<int>(), resolution);
    if (!resolved) return {std::nullopt, std::nullopt};
    if (index && *index == 0) {
        json handoff = {{"prompt", *resolved},
                        {"source", source},
                        {"choices", binding.contains("choices") ? binding["choices"] : json(nullptr)},
                        {"slots", binding.contains("slots") ? binding["slots"] : json(nullptr)},
                        {"source_contract",
                         binding.contains("contract_id") ? binding["contract_id"] : json(nullptr)}};
        return {resolved, handoff};
    }
    return {resolved, std::nullopt};
}

bool clarification_numerical_handoff(const StoreGuard &store, const std::string &prompt,
                                     const std::optional<json> &selected_in, json &run) {
    const std::optional<json> &selected = selected_in.has_value() ? selected_in : g_selected;
    if (!selected || !selected->is_object() || selected->value("prompt", "") != prompt ||
        selected->value("source_contract", "").empty()) {
        return false;
    }
    std::string rule = selected->value("rule", "");
    std::string src = selected->at("source").get<std::string>();
    std::string src_cid = selected->at("source_contract").get<std::string>();
    int c = selected->at("choices").get<int>();
    int s = selected->at("slots").get<int>();

    if (rule == "position_correspondence") {
        auto current = correspondence_lookup(store, src);
        if (!current || current->at("contract_id").get<std::string>() != src_cid ||
            current->at("choices").get<int>() != c || current->at("slots").get<int>() != s) {
            return false;
        }
        if (!selected->value("confirmed", false)) return correspondence_missing(*current, run);
    } else if (rule == "distinct_classes") {
        auto current = equivalence_lookup(store, src);
        if (!current || current->at("contract_id").get<std::string>() != src_cid ||
            current->at("slots").get<int>() != s || !(1 <= c && c <= current->at("choices").get<int>())) {
            return false;
        }
    } else {
        auto current = clarification_lookup(store, src);
        if (!current || current->at("contract_id").get<std::string>() != src_cid ||
            current->at("choices").get<int>() != c || current->at("slots").get<int>() != s) {
            return false;
        }
    }
    std::string canonical = "A code has " + std::to_string(s) + " positions and " + std::to_string(c) +
                            " symbols. Symbols can repeat. Every position must be filled. How many codes are possible?";
    if (!repeated_choices_handle(store, canonical, run)) return false;
    json cc = {{"source_contract", src_cid},
               {"choices", c},
               {"slots", s},
               {"target_contract", run.at("contract_id")}};
    run["clarified_count"] = cc;
    run["stages"].push_back({{"name", "clarified_count"},
                             {"label", "Use the independently admitted ordered-count graph"},
                             {"status", "ok"},
                             {"details", cc}});
    return true;
}

bool clarification_handle(const StoreGuard &store, const std::string &prompt,
                          const std::optional<json> &selected_in, json &run) {
    auto bound = clarification_lookup(store, prompt);
    if (!bound) {
        const std::optional<json> &sel = selected_in.has_value() ? selected_in : g_selected;
        return equivalence_handle(store, prompt, sel, run) || correspondence_handle(store, prompt, run);
    }
    json cb = json::object();
    for (auto &[k, v] : bound->items()) {
        if (k != "program" && k != "contract" && k != "answer") cb[k] = v;
    }
    run["route"] = "moc";
    run["route_kind"] = "anpm_clarification";
    run["execution_route"] = "ANPM clarification";
    run["variant"] = "learned_count_clarification";
    run["accepted"] = true;
    run["answer"] = bound->at("answer");
    run["program"] = bound->at("program");
    run["prompt_rows"] = 0;
    run["decode_rows"] = 0;
    run["clarification_binding"] = cb;
    run["admission"] = {{"decision", "hit"},
                        {"label", "Load the verified counting clarification"},
                        {"status", "ok"},
                        {"contract", bound->at("contract")},
                        {"reason", bound->at("state")},
                        {"rule", bound->at("rule")}};
    run["stages"] = json::array(
        {{{"name", "clarify_count"},
          {"label", "Ask for the rule that changes the count"},
          {"status", "ok"},
          {"details", cb}},
         {{"name", "native"},
          {"label", "Inkling inference"},
          {"status", "skipped"},
          {"details", {{"execution", "Verified clarification"}}}}});
    return true;
}

std::optional<json> clarification_qualify(const StoreGuard &store, const json &item,
                                          const std::string &guess, const TeacherClient &tc) {
    std::string q = item.value("prompt", "");
    std::string answer = item.value("teacher_answer", "");
    std::string rq = rtrim_chars(q, " \t\n\r");
    if (item.value("teacher_id", "").empty() || item.value("store", "").empty() || rq.empty() ||
        rq.back() != '?' || item.value("image_present", false) ||
        item.value("teacher_finish", "") != "eos" || answer.empty() ||
        visible_count_from_text(answer).has_value()) {
        return std::nullopt;
    }
    auto parts = clarification_frame(q);
    if (!parts || *parts->second[0].value == *parts->second[1].value) return std::nullopt;
    const auto &[contract, nums] = *parts;
    auto candidate = clarification_visible_assignments(q, answer);
    std::set<std::string> kinds;
    std::vector<int> indices;
    for (const auto &[k, idx] : candidate) {
        kinds.insert(k);
        indices.push_back(idx);
    }
    if (kinds.size() != 1) return std::nullopt;
    std::string role = *kinds.begin();
    std::string definition = (role == "order")
                                 ? "whether reversing two different selections creates a new outcome"
                                 : "whether the same alternative can appear in more than one position";
    auto src = clarification_rule_clauses(q);
    std::vector<std::string> visible;
    {
        std::istringstream iss(answer);
        std::string line;
        while (std::getline(iss, line)) {
            std::string tr = trim_ws(line);
            if (!tr.empty()) visible.push_back(std::move(tr));
        }
    }
    if (src.empty() || src.size() > 24 || visible.empty() || visible.size() > 40) {
        return std::nullopt;
    }
    std::vector<json> probes;
    auto ask = [&](const std::string &sys, const std::string &user, const json &fields) {
        return tc.read_or_ask(item, teacher_messages(sys, user), json_schema_obj(fields), probes)
            .at("structured");
    };
    json src_arr = json::array();
    for (const auto &v : src) src_arr.push_back(v.text);
    json material = {{"question", q},
                     {"answer", answer},
                     {"candidate_rule", definition},
                     {"source_clauses", src_arr},
                     {"answer_lines", visible}};
    json verdict = ask(
        "Verify whether the listed rule is the sole missing or contradictory requirement. For a fully "
        "determined request, a different uncertainty or additional constraints return none. Identify one "
        "source clause specifying this uncertainty. Replacing only that clause with an explicit decision "
        "must resolve the question and preserve all other facts. Identify one answer line discussing the "
        "two possibilities or the ambiguity. Use zero-based array indices; -1 if unavailable.",
        material.dump(),
        {{"state", {{"type", "string"}, {"enum", json::array({"none", "unspecified", "contradictory"})}}},
         {"clause_index", {{"type", "integer"}}},
         {"answer_line", {{"type", "integer"}}}});
    int ci = verdict.value("clause_index", -1), ai = verdict.value("answer_line", -1);
    std::string state = verdict.value("state", "none");
    if ((state != "unspecified" && state != "contradictory") || ci < 0 ||
        static_cast<size_t>(ci) >= src.size() || ai < 0 ||
        static_cast<size_t>(ai) >= visible.size()) {
        return std::nullopt;
    }
    json judge = verdict;
    judge["source_evidence"] = src[static_cast<size_t>(ci)].text;
    judge["answer_evidence"] = visible[static_cast<size_t>(ai)];
    judge["rule"] = role;
    auto make_review = [&]() {
        return json{{"proposed_domain", guess},
                    {"rules", json::array()},
                    {"quantity_probes", probes},
                    {"scope_clarification", judge}};
    };

    json totals = ask(
        "Read the two alternative final totals from the supplied teacher answer. Do not recompute them. "
        "For the tested rule, first give the total when order matters (order question) or when reuse "
        "is allowed (reuse question), then the other expressly stated total. Use -1 for an absent total.",
        "Rule: " + definition + "\nAnswer: " + answer,
        {{"first", {{"type", "integer"}}}, {"second", {{"type", "integer"}}}});
    int64_t t1 = totals.value("first", -1LL), t2 = totals.value("second", -1LL);
    std::vector<int> matching;
    if (t1 >= 0 && t2 >= 0) {
        for (int i : indices) {
            auto [r0, r1] = clarification_results(role, *nums[static_cast<size_t>(i)].value,
                                                  *nums[static_cast<size_t>(1 - i)].value);
            if (r0 == static_cast<u128>(t1) && r1 == static_cast<u128>(t2)) matching.push_back(i);
        }
    }
    if (matching.size() != 1) {
        json r = make_review();
        r["decision"] = "withheld";
        r["reason"] = "The stated alternative totals do not identify a unique operand assignment.";
        return r;
    }
    int index = matching[0];
    int c = *nums[static_cast<size_t>(index)].value;
    int s = *nums[static_cast<size_t>(1 - index)].value;
    judge["choices"] = c;
    judge["slots"] = s;
    judge["source_totals"] = json::array({t1, t2});

    int cs = (c == 3 && s == 2) ? 4 : 3;
    int ss = (c == 3 && s == 2) ? 3 : 2;
    std::string changed = q;
    std::vector<std::pair<ChoiceToken, int>> subs = {
        {nums[0], (index == 0) ? cs : ss}, {nums[1], (index == 0) ? ss : cs}};
    std::sort(subs.begin(), subs.end(),
              [](const auto &a, const auto &b) { return a.first.start > b.first.start; });
    for (const auto &[tok, val] : subs) {
        changed = utf8_replace_span(changed, tok.start, tok.end, std::to_string(val));
    }
    json counter = ask(
        "Review the entire source after a change in quantities. Is the outcome count still "
        "undetermined or contradictory specifically because of the rule under test? Return false "
        "for a definite number, an unrelated issue or a contradictory numerical magnitude.",
        "Rule under test: " + definition + "\n" + changed,
        {{"undetermined", {{"type", "boolean"}}}});
    if (!counter.value("undetermined", false)) {
        json r = make_review();
        r["decision"] = "withheld";
        r["reason"] = "Changing the quantities removed the uncertainty.";
        return r;
    }

    json obs_examples = json::array();
    std::string question;
    if (role == "order") {
        std::vector<int> first(static_cast<size_t>(ss));
        for (int i = 0; i < ss; ++i) first[static_cast<size_t>(i)] = i;
        std::vector<int> second = first;
        std::swap(second[0], second[1]);
        obs_examples = json::array({first, second});
        question = "Are the two supplied selections counted as distinct outcomes?";
    } else {
        std::vector<int> first = {0, 0};
        for (int i = 1; i < ss - 1; ++i) first.push_back(i);
        obs_examples = json::array({first});
        question = "Is the supplied selection a permitted outcome?";
    }
    judge["qualification"] = "clarification-only";
    judge["witness"] = obs_examples;
    judge["witness_choices"] = cs;
    judge["witness_slots"] = ss;
    judge["witness_expected"] = json::array({true, false});

    const auto &[res0, res1] = kClarifResolutions().at(role);
    std::array<std::pair<std::string, bool>, 2> trials = {{{res0, true}, {res1, false}}};
    for (const auto &[resolution, wanted] : trials) {
        auto rep = clarification_repaired_prompt(changed, ci, resolution);
        if (!rep) {
            json r = make_review();
            r["decision"] = "withheld";
            r["reason"] = "The selected source clause could not be grounded.";
            return r;
        }
        json v = ask(
            "Apply the clarified rules to the supplied concrete selections. "
            "Integers inside selections are names for distinct available alternatives. Do not compute the total.",
            json{{"problem", *rep}, {"selections", obs_examples}, {"question", question}}.dump(),
            {{"yes", {{"type", "boolean"}}}});
        if (!v.contains("yes") || !v["yes"].is_boolean() || v["yes"].get<bool>() != wanted) {
            json r = make_review();
            r["decision"] = "withheld";
            r["reason"] = "Inkling and the local membership witness disagreed on a resolved rule.";
            return r;
        }
    }

    uint8_t field_b = (role == "order") ? 0 : 1;
    uint8_t state_b = (state == "unspecified") ? 0 : 1;
    uint8_t packed[4] = {static_cast<uint8_t>(index), field_b, state_b, static_cast<uint8_t>(ci)};
    json program = json::array({kClarificationFormat, bytes_to_hex(packed, 4)});
    auto prior = store.lookup_execution(contract);
    if (prior && prior->value("program", json()) != program) {
        json r = make_review();
        r["decision"] = "withheld";
        r["reason"] = "Prior source qualification assigns a different rule.";
        return r;
    }
    json nchecks = json::array();
    for (const auto &p : probes) nchecks.push_back(p.at("id"));
    json evidence = {{"teacher_request_id", item.at("teacher_id")},
                     {"teacher_answer_sha256", sha256_hex(answer)},
                     {"proof",
                      "Literal alternative totals, source-grounded rule and a changed-input concrete membership contrast."},
                     {"rule", role},
                     {"state", state},
                     {"native_checks", nchecks}};
    store.admit(contract, program, evidence);
    json r = make_review();
    r["decision"] = prior ? "verified" : "admitted";
    r["contract_id"] = contract_id_str(contract);
    r["reason"] = "The source totals and the two changed-input witness decisions verified the question to ask.";
    return r;
}

} // namespace anpm::counting

/* ============================================================================
 * C ABI Exports (Errors, Clarification, Handoff, Lesson Serve & Teach)
 * ============================================================================ */

extern "C" {

const char *anpm_counting_last_error(void) { return anpm::counting::last_error_cstr(); }
void anpm_counting_free(void *ptr) { std::free(ptr); }

int anpm_count_clarification_set_selected(const char *selected_json_or_null) {
    using namespace anpm::counting;
    clear_error();
    try {
        if (!selected_json_or_null || !*selected_json_or_null) {
            g_selected.reset();
            return 1;
        }
        json parsed = json::parse(selected_json_or_null);
        if (parsed.is_null()) g_selected.reset();
        else if (parsed.is_object()) g_selected = parsed;
        else throw ValueError("selected must be a JSON object or null");
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_clarification_resolve_reply(const char *pending_json, const char *reply,
                                           char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!reply) throw ValueError("reply must be non-null");
        std::optional<std::pair<std::string, json>> pending;
        if (pending_json && *pending_json) {
            json p = json::parse(pending_json);
            if (p.is_array() && p.size() == 2) {
                pending = std::make_pair(p[0].get<std::string>(), p[1]);
            } else if (p.is_object()) {
                pending = std::make_pair(p.at("source").get<std::string>(), p.at("binding"));
            } else if (!p.is_null()) {
                throw ValueError("pending_json must be null, [source, binding], or {source, binding}");
            }
        }
        auto [resolved, handoff] = clarification_resolve_reply(pending, reply);
        if (!resolved && !handoff) return 0;
        json out = {{"resolved", resolved ? json(*resolved) : json(nullptr)},
                    {"handoff", handoff ? *handoff : json(nullptr)}};
        if (json_out) *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_numerical_handoff(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !*prompt) throw ValueError("prompt must be non-empty");
        std::string p;
        std::optional<json> selected;
        if (looks_like_json_object(prompt)) {
            json req = json::parse(prompt);
            p = req.at("prompt").get<std::string>();
            if (req.contains("selected") && req["selected"].is_object()) selected = req["selected"];
        } else {
            p = prompt;
        }
        StoreGuard store(store_path);
        json run = json::object();
        if (!clarification_numerical_handoff(store, p, selected, run)) return 0;
        if (json_out) *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_clarification_serve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !*prompt) throw ValueError("prompt must be non-empty");
        std::string p;
        std::optional<json> selected;
        if (looks_like_json_object(prompt)) {
            json req = json::parse(prompt);
            p = req.at("prompt").get<std::string>();
            if (req.contains("selected") && req["selected"].is_object()) selected = req["selected"];
        } else {
            p = prompt;
        }
        StoreGuard store(store_path);
        json run = json::object();
        if (!clarification_handle(store, p, selected, run)) return 0;
        if (json_out) *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_clarification_qualify(const char *store_path, const char *req_json,
                                     anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        StoreGuard store(store_path);
        TeacherClient tc{teacher_cb, ctx};
        json item = req.contains("item") ? req.at("item") : req;
        std::string guess = req.value("guess", "basic_math");
        auto res = clarification_qualify(store, item, guess, tc);
        if (!res) return 0;
        if (json_out) *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_lesson_serve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !*prompt) throw ValueError("prompt must be non-empty");
        auto frame_opt = lesson_bind(prompt);
        if (!frame_opt) return 0;
        const LessonFrame &frame = *frame_opt;
        StoreGuard store(store_path);
        auto record = lesson_lookup(store, frame);
        if (!record) return 0;
        int64_t value = lesson_value_of(*record, frame);
        if (value < 0 && frame.explicit_op.empty()) return 0;

        json bindings = {{"initial", frame.base_val}, {"change", frame.delta_val}, {"unit", frame.unit}};
        if (frame.context.value("frame", "") == kTransferFrame) {
            bindings["receiver"] = "speaker";
            bindings["source"] = frame.source_donor;
            bindings["requested_result"] = "current holding";
        }
        json bind_details = bindings;
        bind_details["action"] = frame.action_raw;
        json stages = json::array({{{"name", "bind"},
                                    {"label", "Bind two counts and their roles"},
                                    {"status", "ok"},
                                    {"details", bind_details}}});
        const char *labels[3] = {"First count", "Second count", "Evaluate learned operation"};
        int64_t vals[3] = {frame.base_val, frame.delta_val, value};
        const auto &nodes = record->at("graph").at("nodes");
        for (size_t i = 0; i < 3; ++i) {
            stages.push_back({{"name", "node_count_" + std::to_string(i)},
                              {"label", labels[i]},
                              {"status", "ok"},
                              {"details",
                               {{"node", static_cast<int>(i)},
                                {"operation", nodes[i].at("op")},
                                {"operand_nodes", nodes[i].at("inputs")},
                                {"value", vals[i]}}}});
        }
        std::string ans = frame.format_answer(value);
        stages.push_back({{"name", "native"},
                          {"label", "Inkling inference"},
                          {"status", "skipped"},
                          {"details", {{"teacher_positions", 0}}}});
        stages.push_back({{"name", "finish"},
                          {"label", "Return computed result"},
                          {"status", "ok"},
                          {"details", {{"answer", ans}}}});
        json run = {{"variant", "integer_induction"},
                    {"skill", frame.context.at("domain")},
                    {"bindings", bindings},
                    {"graph", {{"primitives", json::object()}}},
                    {"training_junctions", json::array()},
                    {"accepted", true},
                    {"route", "moc"},
                    {"route_kind", "anpm_only"},
                    {"execution_route", "ANPM only"},
                    {"program", record->at("program")},
                    {"answer", ans},
                    {"prompt_rows", 0},
                    {"decode_rows", 0},
                    {"admission",
                     {{"decision", "hit"},
                      {"label", "Use learned integer graph"},
                      {"status", "ok"},
                      {"contract", frame.context}}},
                    {"stages", stages}};
        if (json_out) *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_count_lesson_teach(const char *store_path, const char *req_json,
                            anpm_count_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::counting;
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !*req_json) throw ValueError("req_json must be non-empty");
        json req = json::parse(req_json);
        std::string action = req.value("action", "admit");
        TeacherClient tc{teacher_cb, ctx};

        if (action == "bind") {
            auto fr = lesson_bind(req.at("prompt").get<std::string>());
            if (!fr) return 0;
            json out = {{"inputs", json::array({fr->base_val, fr->delta_val})},
                        {"context", fr->context},
                        {"unit", fr->unit},
                        {"explicit", fr->explicit_op},
                        {"action", fr->action_raw},
                        {"source", fr->source_donor}};
            if (json_out) *json_out = dup_string(out.dump());
            return 1;
        }
        if (action == "observed_value") {
            auto fr = lesson_bind(req.at("prompt").get<std::string>());
            if (!fr) throw ValueError("Prompt did not bind.");
            int64_t val = lesson_observed_value(req.at("native"), *fr);
            if (json_out) *json_out = dup_string(json{{"value", val}}.dump());
            return 1;
        }
        if (action == "value_of") {
            auto fr = lesson_bind(req.at("prompt").get<std::string>());
            if (!fr) throw ValueError("Prompt did not bind.");
            int64_t val = lesson_value_of(req.at("record"), *fr);
            if (json_out) *json_out = dup_string(json{{"value", val}}.dump());
            return 1;
        }
        if (action == "changed_prompt") {
            auto fr = lesson_bind(req.at("prompt").get<std::string>());
            if (!fr) throw ValueError("Prompt did not bind.");
            std::string cp = fr->changed_prompt(req.at("base").get<int64_t>(),
                                                req.at("delta").get<int64_t>());
            if (json_out) *json_out = dup_string(json{{"prompt", cp}}.dump());
            return 1;
        }
        if (action == "format_answer") {
            auto fr = lesson_bind(req.at("prompt").get<std::string>());
            if (!fr) throw ValueError("Prompt did not bind.");
            std::string ans = fr->format_answer(req.at("value").get<int64_t>());
            if (json_out) *json_out = dup_string(json{{"answer", ans}}.dump());
            return 1;
        }

        StoreGuard store(store_path);
        int budget = req.value("budget", 256);
        auto ask = [&](const std::string &q) { return tc.ask_native(q, budget); };

        if (action == "admit") {
            json res = lesson_admit_observation(store, req.at("prompt").get<std::string>(),
                                                req.at("teacher"), ask, nullptr);
            if (json_out) *json_out = dup_string(res.dump());
            return 1;
        }
        if (action == "handle") {
            std::string prompt = req.at("prompt").get<std::string>();
            auto fr_opt = lesson_bind(prompt);
            if (!fr_opt) return 0;
            const LessonFrame &frame = *fr_opt;

            // Try resident serving first
            json bindings = {{"initial", frame.base_val}, {"change", frame.delta_val}, {"unit", frame.unit}};
            if (frame.context.value("frame", "") == kTransferFrame) {
                bindings["receiver"] = "speaker";
                bindings["source"] = frame.source_donor;
                bindings["requested_result"] = "current holding";
            }
            json bind_d = bindings;
            bind_d["action"] = frame.action_raw;
            json stages = json::array({{{"name", "bind"},
                                        {"label", "Bind two counts and their roles"},
                                        {"status", "ok"},
                                        {"details", bind_d}}});
            json run = {{"variant", "integer_induction"},
                        {"skill", frame.context.at("domain")},
                        {"bindings", bindings},
                        {"graph", {{"primitives", json::object()}}},
                        {"training_junctions", json::array()}};

            bool had_record = false;
            std::string reason;
            try {
                auto rec = lesson_lookup(store, frame);
                if (rec) {
                    had_record = true;
                    int64_t value = lesson_value_of(*rec, frame);
                    if (value >= 0 || !frame.explicit_op.empty()) {
                        std::string ans = frame.format_answer(value);
                        const char *labels[3] = {"First count", "Second count", "Evaluate learned operation"};
                        int64_t vals[3] = {frame.base_val, frame.delta_val, value};
                        const auto &nodes = rec->at("graph").at("nodes");
                        for (size_t i = 0; i < 3; ++i) {
                            stages.push_back({{"name", "node_count_" + std::to_string(i)},
                                              {"label", labels[i]},
                                              {"status", "ok"},
                                              {"details",
                                               {{"node", static_cast<int>(i)},
                                                {"operation", nodes[i].at("op")},
                                                {"operand_nodes", nodes[i].at("inputs")},
                                                {"value", vals[i]}}}});
                        }
                        stages.push_back({{"name", "native"},
                                          {"label", "Inkling inference"},
                                          {"status", "skipped"},
                                          {"details", {{"teacher_positions", 0}}}});
                        stages.push_back({{"name", "finish"},
                                          {"label", "Return computed result"},
                                          {"status", "ok"},
                                          {"details", {{"answer", ans}}}});
                        run["accepted"] = true;
                        run["route"] = "moc";
                        run["route_kind"] = "anpm_only";
                        run["execution_route"] = "ANPM only";
                        run["program"] = rec->at("program");
                        run["answer"] = ans;
                        run["prompt_rows"] = 0;
                        run["decode_rows"] = 0;
                        run["admission"] = {{"decision", "hit"},
                                            {"label", "Use learned integer graph"},
                                            {"status", "ok"},
                                            {"contract", frame.context}};
                        run["stages"] = stages;
                        if (json_out) *json_out = dup_string(run.dump());
                        return 1;
                    }
                    reason = "This operation would produce a negative inventory.";
                } else {
                    reason = "No integer graph is admitted for this input frame.";
                }
            } catch (const std::exception &exc) {
                had_record = true;
                reason = exc.what();
            }

            run["admission"] = {{"decision", "miss"},
                                {"label", "Check the learned graph"},
                                {"status", "miss"},
                                {"reason", reason}};
            auto t0 = std::chrono::steady_clock::now();
            json native;
            try {
                native = ask(prompt);
            } catch (const std::exception &exc) {
                run["route"] = "error";
                run["reason"] = exc.what();
                run["prompt_rows"] = nullptr;
                run["decode_rows"] = nullptr;
                stages.push_back({{"name", "native"},
                                  {"label", "Inkling inference"},
                                  {"status", "error"},
                                  {"details", {{"error", exc.what()}}}});
                run["stages"] = stages;
                if (json_out) *json_out = dup_string(run.dump());
                return 1;
            }
            double wall_ms = std::chrono::duration<double, std::milli>(
                                 std::chrono::steady_clock::now() - t0)
                                 .count();
            run["answer"] = native.at("answer");
            run["native"] = native;
            run["route"] = "inkling";
            run["reason"] = reason;
            run["ordinary_wall_ms"] = wall_ms;
            run["prompt_rows"] = native.at("prompt_rows");
            run["decode_rows"] = native.at("decode_rows");
            stages.push_back({{"name", "native"},
                              {"label", "Inkling inference"},
                              {"status", "executed"},
                              {"details",
                               {{"request_id", native.at("id")},
                                {"output", native.at("answer")},
                                {"prompt_rows", native.at("prompt_rows")},
                                {"decode_rows", native.at("decode_rows")},
                                {"stop", native.value("finish_reason", "")},
                                {"llama_cpp_timings", native.value("engine_timings", json::object())}}}});
            if (had_record) {
                run["stages"] = stages;
                if (json_out) *json_out = dup_string(run.dump());
                return 1;
            }

            auto q0 = std::chrono::steady_clock::now();
            std::vector<json> probes;
            auto qualify_call = [&](const std::string &q) {
                json r = ask(q);
                probes.push_back(r);
                return r;
            };
            try {
                json res = lesson_admit_observation(store, prompt, native, qualify_call, &stages);
                json adm = res;
                adm["decision"] = "admitted";
                adm["label"] = "Admit the verified integer graph";
                adm["status"] = "ok";
                run["admission"] = adm;
            } catch (const std::exception &exc) {
                run["admission"] = {{"decision", "rejected"},
                                    {"label", "Integer lesson withheld"},
                                    {"status", "abstain"},
                                    {"reason", exc.what()}};
            }
            int p_pos = 0, d_pos = 0;
            for (const auto &pr : probes) {
                p_pos += pr.value("prompt_rows", 0);
                d_pos += pr.value("decode_rows", 0);
            }
            run["qualification"] = {
                {"elapsed_ms", std::chrono::duration<double, std::milli>(
                                   std::chrono::steady_clock::now() - q0)
                                   .count()},
                {"teacher_calls", static_cast<int>(probes.size())},
                {"prompt_positions", p_pos},
                {"decode_positions", d_pos}};
            run["stages"] = stages;
            if (json_out) *json_out = dup_string(run.dump());
            return 1;
        }
        throw ValueError("Unknown lesson_teach action: " + action);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
