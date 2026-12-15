#include "domains_core_internal.hpp"

#include <fcntl.h>
#include <mutex>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

namespace anpm::domains {

namespace {

constexpr std::array<const char *, 3> kOperations = {"amount_lost", "remaining", "increased_final"};
constexpr std::array<const char *, 2> kDirs = {"decrease", "increase"};
constexpr std::array<const char *, 2> kFamilies = {"money", "quantity"};
constexpr std::array<const char *, 6> kHeadNames = {
    "payment", "savings", "loss", "remainder", "total", "discount"
};
constexpr std::string_view kRouterMagic = "APBR\\x02"; // 8 bytes exact parity with Python b"APBR\\x02"

const std::unordered_map<std::string, std::string> &currency_map() {
    static const std::unordered_map<std::string, std::string> kMap = [] {
        auto m = pct_units();
        m["$"] = "dollars";
        m["\xe2\x82\xac"] = "euros";
        return m;
    }();
    return kMap;
}

const std::vector<std::string> &currency_keys_desc() {
    static const std::vector<std::string> kKeys = [] {
        std::vector<std::string> v;
        for (const auto &[k, _] : currency_map()) v.push_back(k);
        std::sort(v.begin(), v.end(), [](const std::string &a, const std::string &b) {
            if (a.size() != b.size()) return a.size() > b.size();
            return a < b;
        });
        return v;
    }();
    return kKeys;
}

const std::unordered_set<std::string> &pb_function_words() {
    static const std::unordered_set<std::string> kWords = [] {
        std::unordered_set<std::string> s;
        for (const auto &w : split_ws(
                 "a an the how much many what which did do does he she it they him her them his "
                 "hers their theirs my our your i we you me us can could should will would is was "
                 "were are be been have has had that this these those to at for in of on from by "
                 "as with and after when then if there its so get got about approximately percent "
                 "percentage per cent number amount quantity please calculate find determine tell "
                 "report give")) {
            s.insert(w);
        }
        return s;
    }();
    return kWords;
}

const std::unordered_set<std::string> &pb_particles() {
    static const std::unordered_set<std::string> kSet = {
        "away", "out", "off", "up", "down", "back"
    };
    return kSet;
}

size_t byte_to_cp_index(std::string_view s, size_t byte_pos) {
    size_t cp = 0;
    size_t i = 0;
    while (i < byte_pos && i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if ((c & 0xC0) != 0x80) ++cp;
        ++i;
    }
    return cp;
}

size_t cp_to_byte_index(std::string_view s, size_t cp_idx) {
    size_t cp = 0;
    size_t i = 0;
    while (i < s.size() && cp < cp_idx) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c < 0x80) i += 1;
        else if ((c & 0xE0) == 0xC0) i += 2;
        else if ((c & 0xF0) == 0xE0) i += 3;
        else if ((c & 0xF8) == 0xF0) i += 4;
        else i += 1;
        ++cp;
    }
    return std::min(i, s.size());
}

struct NumHit {
    size_t byte_start;
    size_t byte_end;
    std::string text;
};

/* NUMBER = (?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d{1,7})(?:\.\d{1,4})?(?![\w]|\.\d|,\d) */
std::vector<NumHit> find_pb_numbers(std::string_view s) {
    std::vector<NumHit> out;
    size_t i = 0;
    while (i < s.size()) {
        if (!is_ascii_digit(s[i])) {
            ++i;
            continue;
        }
        if (i > 0 && (is_ascii_word(s[i - 1]) || s[i - 1] == '.')) {
            ++i;
            continue;
        }
        // Try comma-grouped first: \d{1,3}(?:,\d{3})+
        size_t end = std::string_view::npos;
        {
            size_t p = i;
            size_t lead = 0;
            while (p < s.size() && is_ascii_digit(s[p]) && lead < 3) {
                ++p;
                ++lead;
            }
            if (lead >= 1 && p < s.size() && s[p] == ',') {
                size_t groups = 0;
                while (p + 4 <= s.size() && s[p] == ',' && is_ascii_digit(s[p + 1]) &&
                       is_ascii_digit(s[p + 2]) && is_ascii_digit(s[p + 3])) {
                    p += 4;
                    ++groups;
                }
                if (groups >= 1) end = p;
            }
        }
        // Fallback: \d{1,7}
        if (end == std::string_view::npos) {
            size_t p = i;
            size_t cnt = 0;
            while (p < s.size() && is_ascii_digit(s[p]) && cnt < 7) {
                ++p;
                ++cnt;
            }
            if (cnt >= 1) end = p;
        }
        if (end == std::string_view::npos) {
            ++i;
            continue;
        }
        // Optional decimal \.\d{1,4}
        if (end + 1 < s.size() && s[end] == '.' && is_ascii_digit(s[end + 1])) {
            size_t p = end + 1;
            size_t frac = 0;
            while (p < s.size() && is_ascii_digit(s[p]) && frac < 4) {
                ++p;
                ++frac;
            }
            end = p;
        }
        // Negative lookahead: (?![\w]|\.\d|,\d)
        bool bad_after = false;
        if (end < s.size()) {
            if (is_ascii_word(s[end])) bad_after = true;
            else if ((s[end] == '.' || s[end] == ',') && end + 1 < s.size() &&
                     is_ascii_digit(s[end + 1])) {
                bad_after = true;
            }
        }
        if (!bad_after) {
            out.push_back({i, end, std::string(s.substr(i, end - i))});
            i = end;
        } else {
            // Skip entire contiguous numeric token? No, advance by 1 to match regex engine behavior
            ++i;
        }
    }
    return out;
}

/* PERCENT = ^\s*(?:%|percent(?:age)?\b|per\s+cent\b) (case-insensitive) */
std::optional<size_t> match_percent_prefix(std::string_view s) {
    size_t p = 0;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p >= s.size()) return std::nullopt;
    if (s[p] == '%') return p + 1;
    std::string_view rem = s.substr(p);
    if (rem.size() >= 10 && iequals_ascii(rem.substr(0, 10), "percentage") &&
        (rem.size() == 10 || !is_ascii_word(rem[10]))) {
        return p + 10;
    }
    if (rem.size() >= 7 && iequals_ascii(rem.substr(0, 7), "percent") &&
        (rem.size() == 7 || !is_ascii_word(rem[7]))) {
        return p + 7;
    }
    if (rem.size() >= 3 && iequals_ascii(rem.substr(0, 3), "per")) {
        size_t q = p + 3;
        size_t ws = q;
        while (q < s.size() && is_ascii_space(s[q])) ++q;
        if (q > ws && q + 4 <= s.size() && iequals_ascii(s.substr(q, 4), "cent") &&
            (q + 4 == s.size() || !is_ascii_word(s[q + 4]))) {
            return q + 4;
        }
    }
    return std::nullopt;
}

std::optional<std::string> match_before_unit(std::string_view prefix) {
    size_t end = prefix.size();
    while (end > 0 && is_ascii_space(prefix[end - 1])) --end;
    std::string_view trimmed = prefix.substr(0, end);
    for (const auto &u : currency_keys_desc()) {
        if (trimmed.size() >= u.size()) {
            size_t start = trimmed.size() - u.size();
            if (iequals_ascii(trimmed.substr(start, u.size()), u)) {
                if (start == 0 || !is_ascii_word(trimmed[start - 1])) {
                    return std::string(trimmed.substr(start, u.size()));
                }
            }
        }
    }
    return std::nullopt;
}

std::optional<std::string> match_after_unit(std::string_view suffix) {
    size_t start = 0;
    while (start < suffix.size() && is_ascii_space(suffix[start])) ++start;
    std::string_view trimmed = suffix.substr(start);
    for (const auto &u : currency_keys_desc()) {
        if (trimmed.size() >= u.size() && iequals_ascii(trimmed.substr(0, u.size()), u)) {
            if (u.size() == trimmed.size() || !is_ascii_word(trimmed[u.size()])) {
                return std::string(trimmed.substr(0, u.size()));
            }
        }
    }
    return std::nullopt;
}

bool has_neg_or_fraction_in_prompt(std::string_view s) {
    // [-−]\s*\d | \d\s*/\s*\d
    for (size_t i = 0; i < s.size(); ++i) {
        if (s[i] == '-') {
            size_t j = i + 1;
            while (j < s.size() && is_ascii_space(s[j])) ++j;
            if (j < s.size() && is_ascii_digit(s[j])) return true;
        } else if (i + 3 <= s.size() && static_cast<unsigned char>(s[i]) == 0xE2 &&
                   static_cast<unsigned char>(s[i + 1]) == 0x88 &&
                   static_cast<unsigned char>(s[i + 2]) == 0x92) {
            size_t j = i + 3;
            while (j < s.size() && is_ascii_space(s[j])) ++j;
            if (j < s.size() && is_ascii_digit(s[j])) return true;
        } else if (is_ascii_digit(s[i])) {
            size_t j = i + 1;
            while (j < s.size() && is_ascii_space(s[j])) ++j;
            if (j < s.size() && s[j] == '/') {
                ++j;
                while (j < s.size() && is_ascii_space(s[j])) ++j;
                if (j < s.size() && is_ascii_digit(s[j])) return true;
            }
        }
    }
    return false;
}

struct SlotsData {
    json bindings; // {"base", "rate", "unit"}
    size_t base_byte_start = 0, base_byte_end = 0;
    size_t rate_byte_start = 0, rate_byte_end = 0;
    size_t base_cp_start = 0, base_cp_end = 0;
    size_t rate_cp_start = 0, rate_cp_end = 0;
    std::string unit_span;
};

SlotsData pb_slots(std::string_view prompt) {
    auto numbers = find_pb_numbers(prompt);
    if (numbers.size() != 2 || decode_utf8(prompt).size() > 1600 ||
        has_neg_or_fraction_in_prompt(prompt)) {
        throw RejectionError("Requires exactly two unsigned scalar literals");
    }
    std::vector<size_t> rates;
    for (size_t idx = 0; idx < numbers.size(); ++idx) {
        if (match_percent_prefix(prompt.substr(numbers[idx].byte_end)).has_value()) {
            rates.push_back(idx);
        }
    }
    if (rates.size() != 1) {
        throw RejectionError("Requires one explicit percentage literal");
    }
    const auto &rate = numbers[rates[0]];
    const auto &base = numbers[1 - rates[0]];
    auto unit = match_before_unit(prompt.substr(0, base.byte_start));
    if (!unit) unit = match_after_unit(prompt.substr(base.byte_end));
    if (!unit) throw RejectionError("No supported unit adjacent to the starting amount");

    std::string b = replace_all(base.text, ",", "");
    std::string r = replace_all(rate.text, ",", "");
    BigRat bv = BigRat::parse(b);
    BigRat rv = BigRat::parse(r);
    if (!(rv > BigRat(0) && rv <= BigRat(100)) || !(bv > BigRat(0))) {
        throw RejectionError("Rate or positive initial quantity outside the learning scope");
    }
    std::string canon = currency_map().at(ascii_tolower(*unit));
    SlotsData out;
    out.bindings = json{{"base", b}, {"rate", r}, {"unit", canon}};
    out.base_byte_start = base.byte_start;
    out.base_byte_end = base.byte_end;
    out.rate_byte_start = rate.byte_start;
    out.rate_byte_end = rate.byte_end;
    out.base_cp_start = byte_to_cp_index(prompt, base.byte_start);
    out.base_cp_end = byte_to_cp_index(prompt, base.byte_end);
    out.rate_cp_start = byte_to_cp_index(prompt, rate.byte_start);
    out.rate_cp_end = byte_to_cp_index(prompt, rate.byte_end);
    out.unit_span = *unit;
    return out;
}

/* QUERY = \b(?:how much|how many|what(?:'s|’s)?|which|calculate|compute|determine|find|give|report|tell me)\b */
std::vector<size_t> find_pb_queries(std::string_view prompt) {
    static const std::vector<std::string_view> kQueries = {
        "how much", "how many", "what's", "what\xe2\x80\x99s", "what", "which",
        "calculate", "compute", "determine", "find", "give", "report", "tell me"
    };
    std::vector<size_t> starts;
    size_t i = 0;
    while (i < prompt.size()) {
        if (i > 0 && is_ascii_word(prompt[i - 1])) {
            ++i;
            continue;
        }
        bool matched = false;
        for (auto q : kQueries) {
            if (i + q.size() <= prompt.size() && iequals_ascii(prompt.substr(i, q.size()), q)) {
                size_t end = i + q.size();
                if (end == prompt.size() || !is_ascii_word(prompt[end])) {
                    starts.push_back(i);
                    i = end;
                    matched = true;
                    break;
                }
            }
        }
        if (!matched) ++i;
    }
    return starts;
}

std::string pb_question(std::string_view prompt) {
    auto starts = find_pb_queries(prompt);
    if (starts.size() != 1) return {};
    return rstrip_chars(trim_ws(prompt.substr(starts[0])), ".?!");
}

BigRat pb_scalar(std::string_view value) {
    std::string s = trim_ws(value);
    s = replace_all(s, ",", "");
    if (std::string_view(s).starts_with("$")) {
        s.erase(0, 1);
    } else if (std::string_view(s).starts_with("\xe2\x82\xac")) {
        s.erase(0, 3);
    }
    return BigRat::parse(s);
}

bool match_word_list_ci(std::string_view text, const std::vector<std::string_view> &words) {
    for (auto w : words) {
        for (size_t i = 0; i + w.size() <= text.size(); ++i) {
            if ((i == 0 || !is_ascii_word(text[i - 1])) &&
                iequals_ascii(text.substr(i, w.size()), w) &&
                (i + w.size() == text.size() || !is_ascii_word(text[i + w.size()]))) {
                return true;
            }
        }
    }
    return false;
}

/* Split once on \b(?:if|after|following|when|given|assuming|with a)\b (case-insensitive) */
std::string split_before_condition(std::string_view clause) {
    static const std::vector<std::string_view> kConds = {
        "if", "after", "following", "when", "given", "assuming", "with a"
    };
    size_t best = clause.size();
    for (size_t i = 0; i < clause.size(); ++i) {
        if (i > 0 && is_ascii_word(clause[i - 1])) continue;
        for (auto w : kConds) {
            if (i + w.size() <= clause.size() && iequals_ascii(clause.substr(i, w.size()), w) &&
                (i + w.size() == clause.size() || !is_ascii_word(clause[i + w.size()]))) {
                if (i < best) best = i;
                break;
            }
        }
        if (best < clause.size()) break;
    }
    return std::string(clause.substr(0, best));
}

bool match_reverse_query(std::string_view core) {
    static const std::vector<std::string_view> kRev = {
        "original", "normally", "regular", "initial", "starting", "before",
        "percentage", "percent", "rate", "pre-tax", "pre tax", "full price"
    };
    return match_word_list_ci(core, kRev);
}

std::optional<std::string> pb_target_head(std::string_view clause) {
    std::string core = ascii_tolower(split_before_condition(clause));
    if (match_reverse_query(core)) return std::nullopt;
    // \b(?:more|less|extra|discount) (?:did|does|will|would|on|off|from)\b
    {
        static const std::vector<std::string_view> kDiff = {
            "more did", "more does", "more will", "more would", "more on", "more off", "more from",
            "less did", "less does", "less will", "less would", "less on", "less off", "less from",
            "extra did", "extra does", "extra will", "extra would", "extra on", "extra off", "extra from",
            "discount did", "discount does", "discount will", "discount would", "discount on", "discount off", "discount from"
        };
        if (match_word_list_ci(core, kDiff)) return std::nullopt;
    }
    // Replace \b(?:loss|reduction|decrease) in (?:the )?price\b with "loss"
    static const std::vector<std::string_view> kPriceLoss = {
        "loss in the price", "loss in price",
        "reduction in the price", "reduction in price",
        "decrease in the price", "decrease in price",
    };
    for (auto p : kPriceLoss) {
        size_t pos = 0;
        while ((pos = core.find(p, pos)) != std::string::npos) {
            bool l = (pos == 0 || !is_ascii_word(core[pos - 1]));
            bool r = (pos + p.size() == core.size() || !is_ascii_word(core[pos + p.size()]));
            if (l && r) {
                core.replace(pos, p.size(), "loss");
                pos += 4;
            } else {
                pos += 1;
            }
        }
    }

    static const std::vector<std::pair<std::string, std::vector<std::string_view>>> kHeadWords = {
        {"payment", {"pay", "pays", "paying", "payable", "payment", "paid", "owe", "owed", "owes",
                     "spend", "spends", "spendt", "spent", "cost", "costs", "checkout", "billed",
                     "bill", "price", "priced", "charge", "charged", "charges"}},
        {"savings", {"save", "saved", "saves", "savings", "saving"}},
        {"loss", {"loss", "lost", "lose", "loses", "losed", "removed", "discarded", "leaked",
                  "spilled", "reduction", "decrease", "deducted", "markdown"}},
        {"remainder", {"remain", "remains", "remained", "remaining", "remainder", "left",
                       "leftover", "retained", "still in", "still has", "still have", "balance"}},
        {"total", {"total", "altogether", "in all", "available now", "now available",
                   "new amount", "new quantity", "new size", "now holds"}},
        {"discount", {"discount"}},
    };

    std::set<std::string> matches;
    for (const auto &[name, words] : kHeadWords) {
        if (match_word_list_ci(core, words)) matches.insert(name);
    }
    if (matches.count("payment")) {
        bool subset = true;
        for (const auto &m : matches)
            if (m != "payment" && m != "total" && m != "discount") subset = false;
        if (subset) return "payment";
    }
    if (matches.count("remainder")) {
        bool subset = true;
        for (const auto &m : matches)
            if (m != "remainder" && m != "total") subset = false;
        if (subset) return "remainder";
    }
    if (matches.size() == 1) return *matches.begin();
    return std::nullopt;
}

bool pb_blocked(std::string_view prompt) {
    if (prompt.find('<') != std::string_view::npos || prompt.find('>') != std::string_view::npos) {
        return true;
    }
    static const std::vector<std::string_view> kBlocked = {
        "or", "either", "both", "unless", "except", "not", "never", "might", "possibly", "unsure",
        "approximately", "twice", "double", "doubled", "doubles", "another", "additional", "second",
        "combined", "compound", "compounded", "each time", "every month", "per year", "per month",
        "half", "quarter", "third", "two", "three", "four", "five", "six", "seven", "eight",
        "nine", "ten", "convert", "ratio", "fraction", "round", "rounded", "rounding",
        "difference between", "explain", "compare", "list", "draw", "write", "translate"
    };
    if (match_word_list_ci(prompt, kBlocked)) return true;
    // (?:\band\b|\bthen\b)\s+(?:report|give|calculate|compute|find|show)
    std::string lower = ascii_tolower(prompt);
    static const std::vector<std::string_view> kActs = {
        "report", "give", "calculate", "compute", "find", "show"
    };
    for (size_t i = 0; i < lower.size(); ++i) {
        if (i > 0 && is_ascii_word(lower[i - 1])) continue;
        size_t after = 0;
        if (lower.substr(i, 3) == "and" && (i + 3 == lower.size() || !is_ascii_word(lower[i + 3]))) {
            after = i + 3;
        } else if (lower.substr(i, 4) == "then" &&
                   (i + 4 == lower.size() || !is_ascii_word(lower[i + 4]))) {
            after = i + 4;
        }
        if (after > 0) {
            size_t j = after;
            while (j < lower.size() && is_ascii_space(lower[j])) ++j;
            if (j > after) {
                for (auto a : kActs) {
                    if (j + a.size() <= lower.size() && lower.substr(j, a.size()) == a) {
                        return true;
                    }
                }
            }
        }
    }
    // (?:\b(?:about|around|nearly|approximately|roughly|estimated|almost)\s+|~\s*)[$€]?\d
    static const std::vector<std::string_view> kApprox = {
        "about", "around", "nearly", "approximately", "roughly", "estimated", "almost"
    };
    auto check_opt_curr_digit = [&](size_t j) -> bool {
        if (j < lower.size() && lower[j] == '$') ++j;
        else if (j + 3 <= lower.size() && lower.substr(j, 3) == "\xe2\x82\xac") j += 3;
        return j < lower.size() && is_ascii_digit(lower[j]);
    };
    for (size_t i = 0; i < lower.size(); ++i) {
        if (lower[i] == '~') {
            size_t j = i + 1;
            while (j < lower.size() && is_ascii_space(lower[j])) ++j;
            if (check_opt_curr_digit(j)) return true;
        } else if (i == 0 || !is_ascii_word(lower[i - 1])) {
            for (auto w : kApprox) {
                if (i + w.size() < lower.size() && lower.substr(i, w.size()) == w &&
                    is_ascii_space(lower[i + w.size()])) {
                    size_t j = i + w.size();
                    while (j < lower.size() && is_ascii_space(lower[j])) ++j;
                    if (check_opt_curr_digit(j)) return true;
                }
            }
        }
    }
    return false;
}

std::string rstrip_currency_prefix(std::string_view s) {
    std::string out(s);
    for (;;) {
        if (!out.empty() && (out.back() == ' ' || out.back() == '$')) {
            out.pop_back();
        } else if (out.size() >= 3 && out.compare(out.size() - 3, 3, "\xe2\x82\xac") == 0) {
            out.resize(out.size() - 3);
        } else {
            break;
        }
    }
    return out;
}

bool ends_with_word_any(std::string_view s, const std::vector<std::string_view> &words) {
    size_t end = s.size();
    while (end > 0 && is_ascii_space(s[end - 1])) --end;
    std::string_view t = s.substr(0, end);
    for (auto w : words) {
        if (t.size() >= w.size() && t.substr(t.size() - w.size()) == w) {
            size_t st = t.size() - w.size();
            if (st == 0 || !is_ascii_word(t[st - 1])) return true;
        }
    }
    return false;
}

struct ScopeData {
    std::string clause;
    std::string family;
    std::vector<std::string> directions;
    SlotsData slots;
};

std::optional<ScopeData> pb_scope(std::string_view prompt) {
    if (pb_blocked(prompt)) return std::nullopt;
    size_t qmarks = 0;
    for (char c : prompt)
        if (c == '?') ++qmarks;
    if (qmarks > 1) return std::nullopt;
    std::string clause = pb_question(prompt);
    if (clause.empty()) return std::nullopt;
    if (match_word_list_ci(clause, {"and", "as well as"})) return std::nullopt;

    SlotsData sl;
    try {
        sl = pb_slots(prompt);
    } catch (...) {
        return std::nullopt;
    }

    std::string prefix = rstrip_currency_prefix(ascii_tolower(prompt.substr(0, sl.base_byte_start)));
    std::string suffix = ascii_tolower(prompt.substr(sl.base_byte_end));

    // Check 1: rate before base and prefix ends with paid|pays|paying|charged
    if (sl.rate_byte_start < sl.base_byte_start &&
        ends_with_word_any(prefix, {"paid", "pays", "paying", "charged"})) {
        return std::nullopt;
    }
    // Check 2: (discounted|final|sale|reduced|new|resulting|marked[- ]down)\s+(price|cost|balance|amount|total|value)\s*(is|was|of|=)?\s*$
    {
        std::string p = trim_ws(prefix);
        if (!p.empty() && p.back() == '=') {
            p.pop_back();
            p = trim_ws(p);
        } else {
            for (std::string_view tail : {"is", "was", "of"}) {
                if (p.size() >= tail.size() && p.substr(p.size() - tail.size()) == tail &&
                    (p.size() == tail.size() || !is_ascii_word(p[p.size() - tail.size() - 1]))) {
                    p.resize(p.size() - tail.size());
                    p = trim_ws(p);
                    break;
                }
            }
        }
        bool noun_ok = false;
        for (std::string_view noun : {"price", "cost", "balance", "amount", "total", "value"}) {
            if (p.size() >= noun.size() && p.substr(p.size() - noun.size()) == noun &&
                (p.size() == noun.size() || !is_ascii_word(p[p.size() - noun.size() - 1]))) {
                p.resize(p.size() - noun.size());
                if (!p.empty() && is_ascii_space(p.back())) {
                    p = trim_ws(p);
                    noun_ok = true;
                }
                break;
            }
        }
        if (noun_ok) {
            static const std::vector<std::string_view> kAdj = {
                "discounted", "final", "sale", "reduced", "new", "resulting",
                "marked-down", "marked down"
            };
            if (ends_with_word_any(p, kAdj)) return std::nullopt;
        }
    }
    // Check 3: suffix starts with \s*(dollars?|euros?)?\s+(after|including|with tax included)\b
    {
        size_t pos = 0;
        while (pos < suffix.size() && is_ascii_space(suffix[pos])) ++pos;
        size_t after_opt = pos;
        for (std::string_view u : {"dollars", "dollar", "euros", "euro"}) {
            if (suffix.substr(pos).starts_with(u) &&
                (pos + u.size() == suffix.size() || !is_ascii_word(suffix[pos + u.size()]))) {
                after_opt = pos + u.size();
                break;
            }
        }
        size_t ws_s = after_opt;
        while (after_opt < suffix.size() && is_ascii_space(suffix[after_opt])) ++after_opt;
        if (after_opt > ws_s || (after_opt == pos && pos > 0)) {
            std::string_view rem = std::string_view(suffix).substr(after_opt);
            for (std::string_view kw : {"after", "including", "with tax included"}) {
                if (rem.starts_with(kw) &&
                    (rem.size() == kw.size() || !is_ascii_word(rem[kw.size()]))) {
                    return std::nullopt;
                }
            }
        }
    }
    // Check 4: prefix ends with \b(down|reduced|fell|dropped|rose|increased|up)\s+(to|at)\s*$
    {
        std::string p = trim_ws(prefix);
        bool prep = false;
        for (std::string_view w : {"to", "at"}) {
            if (p.size() >= w.size() && p.substr(p.size() - w.size()) == w &&
                (p.size() == w.size() || !is_ascii_word(p[p.size() - w.size() - 1]))) {
                p.resize(p.size() - w.size());
                if (!p.empty() && is_ascii_space(p.back())) {
                    p = trim_ws(p);
                    prep = true;
                }
                break;
            }
        }
        if (prep && ends_with_word_any(p, {"down", "reduced", "fell", "dropped", "rose", "increased", "up"})) {
            return std::nullopt;
        }
    }

    std::string core = ascii_tolower(split_before_condition(clause));
    if (match_reverse_query(core) || match_word_list_ci(core, {"more", "less", "extra"})) {
        return std::nullopt;
    }

    static const std::vector<std::string_view> kDec = {
        "off", "discount", "discounted", "discounts", "coupon", "markdown", "marked down",
        "mark down", "reduce", "reduced", "reduces", "reduction", "decrease", "decreased",
        "decreases", "drop", "dropped", "drops", "lost", "loss", "lose", "loses", "leak",
        "leaked", "leaks", "spilled", "spilt", "discard", "discarded", "discards", "shrank",
        "removed", "deduct", "deducted", "deduction", "save", "saved", "saves", "savings"
    };
    static const std::vector<std::string_view> kInc = {
        "tax", "taxed", "markup", "marked up", "mark up", "raise", "raised", "raises",
        "increase", "increased", "increases", "grew", "grow", "grows", "rose", "gain",
        "gained", "gains", "surcharge", "tip", "tipped", "interest", "appreciate",
        "appreciated", "appreciates", "appreciation"
    };
    std::vector<std::string> dirs;
    if (match_word_list_ci(prompt, kDec)) dirs.push_back("decrease");
    if (match_word_list_ci(prompt, kInc)) dirs.push_back("increase");
    if (dirs.size() > 1) return std::nullopt;

    // Check explicit unit conversions / conflicting display units
    static const std::vector<std::string_view> kUnitWords = {
        "dollars", "dollar", "euros", "euro", "litres", "litre", "liters", "liter",
        "grams", "gram", "usd", "eur", "kg"
    };
    std::string want_unit = sl.bindings.at("unit").get<std::string>();
    for (size_t i = 0; i < prompt.size();) {
        if (prompt[i] == '$') {
            if (want_unit != "dollars") return std::nullopt;
            ++i;
            continue;
        }
        if (i + 3 <= prompt.size() && prompt.substr(i, 3) == "\xe2\x82\xac") {
            if (want_unit != "euros") return std::nullopt;
            i += 3;
            continue;
        }
        if (i == 0 || !is_ascii_word(prompt[i - 1])) {
            bool matched = false;
            for (auto u : kUnitWords) {
                if (i + u.size() <= prompt.size() && iequals_ascii(prompt.substr(i, u.size()), u) &&
                    (i + u.size() == prompt.size() || !is_ascii_word(prompt[i + u.size()]))) {
                    if (currency_map().at(std::string(u)) != want_unit) return std::nullopt;
                    i += u.size();
                    matched = true;
                    break;
                }
            }
            if (matched) continue;
        }
        ++i;
    }

    std::string family = (want_unit == "dollars" || want_unit == "euros") ? "money" : "quantity";
    return ScopeData{std::move(clause), std::move(family), std::move(dirs), std::move(sl)};
}

std::optional<json> pb_features(std::string_view prompt,
                                const std::optional<std::string> &quoted = std::nullopt) {
    auto sel = pb_scope(prompt);
    if (!sel) return std::nullopt;
    auto head = pb_target_head(sel->clause);
    if (!head || sel->directions.empty()) return std::nullopt;
    if (quoted && pb_target_head(*quoted) != head) return std::nullopt;
    return json{{"direction", sel->directions[0]}, {"family", sel->family}, {"head", *head}};
}

std::vector<std::string> pb_words(std::string_view text) {
    std::string lower = ascii_tolower(text);
    std::vector<std::string> out;
    size_t i = 0;
    while (i < lower.size()) {
        if (lower[i] >= 'a' && lower[i] <= 'z') {
            size_t start = i;
            while (i < lower.size() && lower[i] >= 'a' && lower[i] <= 'z') ++i;
            if (i + 1 < lower.size() && lower[i] == '\'' && lower[i + 1] >= 'a' &&
                lower[i + 1] <= 'z') {
                ++i;
                while (i < lower.size() && lower[i] >= 'a' && lower[i] <= 'z') ++i;
            }
            out.push_back(lower.substr(start, i - start));
        } else {
            ++i;
        }
    }
    return out;
}

std::string pb_target_words(std::string_view text, std::string_view scenario) {
    std::string core = split_before_condition(text);
    // \s+(?:the|this|that)\s+([a-z]{2,24})\s*[?.!]*$
    {
        size_t end = core.size();
        while (end > 0 && (core[end - 1] == '?' || core[end - 1] == '.' || core[end - 1] == '!')) --end;
        while (end > 0 && is_ascii_space(core[end - 1])) --end;
        size_t w_end = end;
        while (end > 0 && is_ascii_alpha(core[end - 1])) --end;
        size_t w_len = w_end - end;
        if (w_len >= 2 && w_len <= 24) {
            std::string entity = ascii_tolower(std::string_view(core).substr(end, w_len));
            size_t ws2_end = end;
            while (end > 0 && is_ascii_space(core[end - 1])) --end;
            if (end < ws2_end) {
                size_t det_end = end;
                while (end > 0 && is_ascii_alpha(core[end - 1])) --end;
                std::string det = ascii_tolower(std::string_view(core).substr(end, det_end - end));
                if (det == "the" || det == "this" || det == "that") {
                    size_t ws1_end = end;
                    while (end > 0 && is_ascii_space(core[end - 1])) --end;
                    if (end < ws1_end && match_word_list_ci(scenario, {entity})) {
                        std::string prefix = core.substr(0, end);
                        bool has_content = false;
                        for (const auto &w : pb_words(prefix)) {
                            if (!pb_function_words().count(w)) {
                                has_content = true;
                                break;
                            }
                        }
                        if (has_content) core = std::move(prefix);
                    }
                }
            }
        }
    }
    std::vector<std::string> words;
    for (const auto &w : pb_words(core)) {
        if (!pb_function_words().count(w) && !currency_map().count(w)) {
            if (w.size() > 24) return {};
            words.push_back(w);
        }
    }
    if (words.empty() || words.size() > 6) return {};
    std::string out;
    for (size_t i = 0; i < words.size(); ++i) {
        if (i) out.push_back(' ');
        out += words[i];
    }
    return out;
}

std::optional<json> pb_lexical_features(std::string_view prompt,
                                        const std::optional<std::string> &quoted = std::nullopt) {
    auto sel = pb_scope(prompt);
    if (!sel) return std::nullopt;
    auto qstarts = find_pb_queries(prompt);
    if (qstarts.empty()) return std::nullopt;
    std::string_view facts = prompt.substr(0, qstarts[0]);
    std::string target = pb_target_words(sel->clause, facts);
    if (target.empty()) return std::nullopt;
    if (quoted && pb_target_words(*quoted, facts) != target) return std::nullopt;

    size_t rate_start = sel->slots.rate_byte_start;
    size_t rate_end = sel->slots.rate_byte_end;
    auto pct_len = match_percent_prefix(prompt.substr(rate_end));
    if (!pct_len) return std::nullopt;

    std::string_view left_all = prompt.substr(0, rate_start);
    size_t left_cut = left_all.find_last_of(".!?;\n,");
    std::string_view left =
        (left_cut == std::string_view::npos) ? left_all : left_all.substr(left_cut + 1);

    std::string_view right_all = prompt.substr(rate_end + *pct_len);
    size_t right_cut = right_all.find_first_of(".!?;\n,");
    std::string_view right =
        (right_cut == std::string_view::npos) ? right_all : right_all.substr(0, right_cut);

    auto bw = pb_words(left);
    if (bw.size() > 6) bw.erase(bw.begin(), bw.end() - 6);
    std::reverse(bw.begin(), bw.end());
    auto aw = pb_words(right);
    if (aw.size() > 6) aw.resize(6);

    const auto &fnw = pb_function_words();
    const auto &curr = currency_map();
    const auto &parts = pb_particles();

    using Choice = std::tuple<size_t, int, std::string>;
    std::vector<Choice> choices;
    auto scan = [&](const std::string &side, const std::vector<std::string> &seq) -> bool {
        for (size_t idx = 0; idx < seq.size(); ++idx) {
            const auto &w = seq[idx];
            if (fnw.count(w) || curr.count(w)) continue;
            if (w.size() > 24) return false;
            std::string anchor;
            if (side == "before" && parts.count(w) && idx + 1 < seq.size() &&
                !fnw.count(seq[idx + 1])) {
                anchor = seq[idx + 1] + " " + w;
            } else if (side == "after" && idx + 1 < seq.size() && parts.count(seq[idx + 1])) {
                anchor = w + " " + seq[idx + 1];
            } else {
                anchor = w;
            }
            choices.emplace_back(idx, side == "after" ? 0 : 1, side + ":" + anchor);
            break;
        }
        return true;
    };
    if (!scan("before", bw) || !scan("after", aw)) return std::nullopt;
    if (choices.empty()) return std::nullopt;
    auto best = *std::min_element(choices.begin(), choices.end());
    return json{
        {"direction", "literal:" + std::get<2>(best)},
        {"family", sel->family},
        {"head", target},
    };
}

/* ============================================================================
 * Public Binding Router (APBR\x02 binary checkpoint + JSON model)
 * ============================================================================ */

using RuleKey = std::tuple<std::string, std::string, std::string, std::string>;

bool is_valid_lexical_chars(std::string_view s) {
    if (s.empty()) return false;
    for (char c : s) {
        if (!((c >= 'a' && c <= 'z') || c == '\'' || c == ' ')) return false;
    }
    return true;
}

class PublicBindingRouter {
public:
    std::map<RuleKey, std::set<Digest>> rules;

    void learn(const json &qualified) {
        const auto &checks = qualified.at("checks");
        if (!checks.is_array() || checks.size() != 2 ||
            checks[0].value("kind", "") != "changed_values" ||
            checks[1].value("kind", "") != "changed_request" ||
            qualified.at("evidence").value("teacher_request_id", "").empty()) {
            throw RejectionError("Requires a qualified original and both counterfactual receipts");
        }
        Digest origin{};
        if (!from_hex_digest(qualified.at("evidence").at("source_prompt_sha256").get<std::string>(),
                             origin)) {
            throw RejectionError("Invalid source digest");
        }
        std::string op = qualified.at("bindings").at("operation").get<std::string>();
        for (const char *key : {"features", "lexical"}) {
            if (qualified.contains(key) && qualified[key].is_object()) {
                const auto &f = qualified[key];
                RuleKey rk{f.at("direction").get<std::string>(), f.at("family").get<std::string>(),
                           f.at("head").get<std::string>(), op};
                rules[rk].insert(origin);
            }
        }
    }

    std::optional<json> bind(std::string_view prompt) const {
        std::set<std::tuple<std::string, std::string, std::string>> keys;
        if (auto f = pb_features(prompt)) {
            keys.insert({f->at("direction").get<std::string>(), f->at("family").get<std::string>(),
                         f->at("head").get<std::string>()});
        }
        if (auto lf = pb_lexical_features(prompt)) {
            keys.insert({lf->at("direction").get<std::string>(),
                         lf->at("family").get<std::string>(), lf->at("head").get<std::string>()});
        }
        if (keys.empty()) return std::nullopt;
        std::set<std::string> labels;
        for (const auto &[rk, _] : rules) {
            std::tuple<std::string, std::string, std::string> k{std::get<0>(rk), std::get<1>(rk),
                                                                std::get<2>(rk)};
            if (keys.count(k)) labels.insert(std::get<3>(rk));
        }
        if (labels.size() != 1) return std::nullopt;
        auto sl = pb_slots(prompt);
        json bindings = std::move(sl.bindings);
        bindings["operation"] = *labels.begin();
        std::string unit = bindings.at("unit").get<std::string>();
        if (pct_people_and_items().count(unit)) {
            if (!BigRat::parse(bindings.at("base").get<std::string>()).is_integer() ||
                !pct_oracle_cpp(bindings).is_integer()) {
                return std::nullopt;
            }
        }
        return bindings;
    }

    Bytes pack() const {
        Bytes data(kRouterMagic.begin(), kRouterMagic.end());
        auto idx_of = [](const auto &arr, const std::string &v) -> uint8_t {
            for (size_t i = 0; i < arr.size(); ++i) {
                if (arr[i] == v) return static_cast<uint8_t>(i);
            }
            throw std::invalid_argument("Unknown vocabulary token: " + v);
        };
        for (const auto &[rk, origins] : rules) {
            const auto &[direction, family, head, op] = rk;
            uint8_t f_i = idx_of(kFamilies, family);
            uint8_t o_i = idx_of(kOperations, op);
            if (std::string_view(direction).starts_with("literal:")) {
                std::string src = direction.substr(8);
                if (src.size() > 255 || head.size() > 255)
                    throw std::invalid_argument("Lexical rule too long");
                data.push_back(255);
                data.push_back(f_i);
                data.push_back(static_cast<uint8_t>(src.size()));
                data.push_back(o_i);
                data.push_back(static_cast<uint8_t>(head.size()));
                data.insert(data.end(), src.begin(), src.end());
                data.insert(data.end(), head.begin(), head.end());
            } else {
                data.push_back(idx_of(kDirs, direction));
                data.push_back(f_i);
                data.push_back(idx_of(kHeadNames, head));
                data.push_back(o_i);
            }
            if (origins.size() > 65535) throw std::invalid_argument("Too many origins");
            uint16_t cnt = static_cast<uint16_t>(origins.size());
            data.push_back(static_cast<uint8_t>(cnt & 0xFF));
            data.push_back(static_cast<uint8_t>((cnt >> 8) & 0xFF));
            for (const auto &d : origins) {
                data.insert(data.end(), d.begin(), d.end());
            }
        }
        uint32_t crc = crc32_bytes(data.data(), data.size());
        data.push_back(static_cast<uint8_t>(crc & 0xFF));
        data.push_back(static_cast<uint8_t>((crc >> 8) & 0xFF));
        data.push_back(static_cast<uint8_t>((crc >> 16) & 0xFF));
        data.push_back(static_cast<uint8_t>((crc >> 24) & 0xFF));
        return data;
    }

    static PublicBindingRouter load_bytes(const Bytes &data) {
        if (data.size() < kRouterMagic.size() + 4 ||
            std::memcmp(data.data(), kRouterMagic.data(), kRouterMagic.size()) != 0) {
            throw std::invalid_argument("Invalid public binding checkpoint header or checksum");
        }
        size_t end = data.size() - 4;
        uint32_t stored_crc = static_cast<uint32_t>(data[end]) |
                              (static_cast<uint32_t>(data[end + 1]) << 8) |
                              (static_cast<uint32_t>(data[end + 2]) << 16) |
                              (static_cast<uint32_t>(data[end + 3]) << 24);
        if (crc32_bytes(data.data(), end) != stored_crc) {
            throw std::invalid_argument("Invalid public binding checkpoint header or checksum");
        }
        size_t i = kRouterMagic.size();
        auto read_n = [&](size_t n) -> const uint8_t * {
            if (i + n > end) throw std::invalid_argument("Truncated public binding checkpoint");
            const uint8_t *p = data.data() + i;
            i += n;
            return p;
        };
        PublicBindingRouter model;
        while (i < end) {
            const uint8_t *hdr = read_n(4);
            uint8_t d = hdr[0], f = hdr[1], h = hdr[2], o = hdr[3];
            if (f >= kFamilies.size() || o >= kOperations.size()) {
                throw std::invalid_argument("Invalid public binding checkpoint record");
            }
            std::string direction, head;
            if (d == 255) {
                uint8_t target_len = read_n(1)[0];
                const uint8_t *src_p = read_n(h);
                const uint8_t *dst_p = read_n(target_len);
                for (size_t k = 0; k < h; ++k)
                    if (src_p[k] >= 128) throw std::invalid_argument("Invalid lexical rule");
                for (size_t k = 0; k < target_len; ++k)
                    if (dst_p[k] >= 128) throw std::invalid_argument("Invalid lexical rule");
                std::string src(reinterpret_cast<const char *>(src_p), h);
                head.assign(reinterpret_cast<const char *>(dst_p), target_len);
                direction = "literal:" + src;
                bool side_ok = false;
                std::string_view rest;
                if (std::string_view(src).starts_with("before:")) {
                    side_ok = true;
                    rest = std::string_view(src).substr(7);
                } else if (std::string_view(src).starts_with("after:")) {
                    side_ok = true;
                    rest = std::string_view(src).substr(6);
                }
                if (!side_ok || !is_valid_lexical_chars(rest) || !is_valid_lexical_chars(head)) {
                    throw std::invalid_argument("Invalid lexical rule");
                }
            } else {
                if (d >= kDirs.size() || h >= kHeadNames.size()) {
                    throw std::invalid_argument("Invalid public binding checkpoint record");
                }
                direction = kDirs[d];
                head = kHeadNames[h];
            }
            RuleKey rk{direction, kFamilies[f], head, kOperations[o]};
            const uint8_t *cnt_p = read_n(2);
            uint16_t n = static_cast<uint16_t>(cnt_p[0]) | (static_cast<uint16_t>(cnt_p[1]) << 8);
            if (n == 0 || model.rules.count(rk)) {
                throw std::invalid_argument("Missing evidence or duplicate rule");
            }
            auto &origins = model.rules[rk];
            for (uint16_t k = 0; k < n; ++k) {
                Digest dig{};
                std::memcpy(dig.data(), read_n(32), 32);
                if (!origins.insert(dig).second) {
                    throw std::invalid_argument("Duplicate source evidence");
                }
            }
        }
        return model;
    }

    static PublicBindingRouter load_file(const std::filesystem::path &path) {
        return load_bytes(read_file_bytes(path));
    }

    void dump_file(const std::filesystem::path &path) {
        namespace fs = std::filesystem;
        fs::create_directories(path.parent_path());
        fs::path lock_path = path.parent_path() / (path.filename().string() + ".lock");
        int lfd = ::open(lock_path.c_str(), O_CREAT | O_WRONLY | O_APPEND, 0644);
        if (lfd < 0) throw std::runtime_error("Cannot open lock file");
        struct FdClose {
            int fd;
            ~FdClose() {
                if (fd >= 0) ::close(fd);
            }
        } lock_guard{lfd};
        if (::flock(lfd, LOCK_EX) != 0) throw std::runtime_error("flock failed");

        if (fs::exists(path)) {
            auto existing = load_file(path);
            for (const auto &[rk, origs] : existing.rules) {
                rules[rk].insert(origs.begin(), origs.end());
            }
        }
        Bytes packed = pack();
        std::string tmpl = (path.parent_path() / (path.filename().string() + ".XXXXXX")).string();
        int tfd = ::mkstemp(tmpl.data());
        if (tfd < 0) throw std::runtime_error("mkstemp failed");
        try {
            size_t off = 0;
            while (off < packed.size()) {
                ssize_t w = ::write(tfd, packed.data() + off, packed.size() - off);
                if (w < 0) {
                    if (errno == EINTR) continue;
                    throw std::runtime_error("write failed");
                }
                off += static_cast<size_t>(w);
            }
            if (::fsync(tfd) != 0) throw std::runtime_error("fsync failed");
            ::close(tfd);
            tfd = -1;
            if (::rename(tmpl.c_str(), path.c_str()) != 0) throw std::runtime_error("rename failed");
            int dfd = ::open(path.parent_path().c_str(), O_RDONLY | O_DIRECTORY);
            if (dfd >= 0) {
                ::fsync(dfd);
                ::close(dfd);
            }
        } catch (...) {
            if (tfd >= 0) ::close(tfd);
            ::unlink(tmpl.c_str());
            throw;
        }
    }

    json to_json() const {
        json arr = json::array();
        for (const auto &[rk, origs] : rules) {
            json oarr = json::array();
            for (const auto &d : origs) oarr.push_back(to_hex(d));
            arr.push_back(json{
                {"direction", std::get<0>(rk)},
                {"family", std::get<1>(rk)},
                {"head", std::get<2>(rk)},
                {"operation", std::get<3>(rk)},
                {"origins", std::move(oarr)},
            });
        }
        return json{{"rules", std::move(arr)}};
    }

    static PublicBindingRouter from_json_or_path(const char *model_str) {
        std::string s = trim_ws(model_str);
        if (!s.empty() && s[0] != '{' && s[0] != '[') {
            return load_file(s);
        }
        json j = json::parse(s);
        if (j.is_object() && j.contains("path") && j["path"].is_string() && !j.contains("rules")) {
            return load_file(j["path"].get<std::string>());
        }
        PublicBindingRouter r;
        const auto &arr = j.is_array() ? j : j.at("rules");
        for (const auto &item : arr) {
            RuleKey rk{
                item.at("direction").get<std::string>(),
                item.at("family").get<std::string>(),
                item.at("head").get<std::string>(),
                item.at("operation").get<std::string>(),
            };
            auto &origs = r.rules[rk];
            if (item.contains("origins") && item["origins"].is_array()) {
                for (const auto &h : item["origins"]) {
                    Digest d{};
                    if (!from_hex_digest(h.get<std::string>(), d))
                        throw std::invalid_argument("Invalid origin hex digest");
                    origs.insert(d);
                }
            }
        }
        return r;
    }
};

/* Cached reader for <store_path>/public-binding/active.bin */
struct CacheKey {
    std::string path;
    dev_t dev = 0;
    ino_t ino = 0;
    int64_t mtime_ns = 0;
    off_t size = 0;
    bool operator==(const CacheKey &) const = default;
};

std::optional<PublicBindingRouter> load_active_router_cached(const std::filesystem::path &path) {
    struct stat st{};
    if (::stat(path.c_str(), &st) != 0) {
        if (errno == ENOENT) return std::nullopt;
        throw std::runtime_error("Cannot stat public-binding active.bin");
    }
    CacheKey key{
        path.string(), st.st_dev, st.st_ino,
        static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL + st.st_mtim.tv_nsec, st.st_size
    };
    static std::mutex mu;
    static std::vector<std::pair<CacheKey, PublicBindingRouter>> cache;
    std::lock_guard g(mu);
    for (const auto &[k, r] : cache) {
        if (k == key) return r;
    }
    auto loaded = PublicBindingRouter::load_file(path);
    if (cache.size() >= 8) cache.erase(cache.begin());
    cache.emplace_back(std::move(key), loaded);
    return loaded;
}

/* Proposal / Challenges / CheckEquation / Qualify ports */
json pb_proposal_cpp(std::string_view prompt, std::string_view public_scalar,
                     const json &native_run) {
    if (native_run.value("prompt", std::string(prompt)) != prompt ||
        native_run.value("route", "") != "inkling" ||
        native_run.value("finish_reason", "") != "eos" ||
        native_run.value("prompt_rows", 0) <= 0 ||
        native_run.value("id", "").empty()) {
        throw RejectionError("Incomplete original teacher response");
    }
    std::string raw_ans = native_run.at("answer").get<std::string>();
    std::string content = trim_ws(raw_ans);
    // Strip optional ```json ... ```
    if (content.starts_with("```") && content.size() >= 6 && content.ends_with("```")) {
        size_t pos = 3;
        if (iequals_ascii(std::string_view(content).substr(pos, 4), "json")) pos += 4;
        content = trim_ws(std::string_view(content).substr(pos, content.size() - 3 - pos));
    }
    json record;
    try {
        record = json::parse(content);
    } catch (...) {
        throw RejectionError("Teacher did not return a JSON object");
    }
    if (!record.is_object() || record.value("unsupported", false)) {
        throw RejectionError("Teacher declined this binding");
    }
    static constexpr std::array<const char *, 7> kFields = {
        "base_span", "rate_span", "unit_span", "request_span", "operation", "result", "equation"
    };
    std::map<std::string, std::string> fields;
    for (const char *k : kFields) {
        if (!record.contains(k)) throw RejectionError("Incomplete source-grounded proposal");
        const auto &v = record[k];
        if (v.is_boolean() || (!v.is_string() && !v.is_number())) {
            throw RejectionError("Incomplete source-grounded proposal");
        }
        std::string s = v.is_string() ? v.get<std::string>() : v.dump();
        fields[k] = trim_ws(s);
    }

    SlotsData sl = pb_slots(prompt);
    for (const std::string role : {"base", "rate"}) {
        const std::string &phrase = fields[role + "_span"];
        auto hits = find_pb_numbers(phrase);
        if (hits.size() != 1 || prompt.find(phrase) == std::string_view::npos) {
            throw RejectionError("Teacher's " + role + " quotation was absent or nonnumeric");
        }
        size_t want_start = (role == "base") ? sl.base_byte_start : sl.rate_byte_start;
        size_t want_end = (role == "base") ? sl.base_byte_end : sl.rate_byte_end;
        bool pos_found = false;
        size_t search = 0;
        while ((search = prompt.find(phrase, search)) != std::string_view::npos) {
            if (search + hits[0].byte_start == want_start) {
                pos_found = true;
                break;
            }
            search += 1;
        }
        if (!pos_found || hits[0].text != prompt.substr(want_start, want_end - want_start)) {
            throw RejectionError("Teacher assigned the wrong " + role + " span");
        }
    }
    if (prompt.find(fields["unit_span"]) == std::string_view::npos ||
        !iequals_ascii(fields["unit_span"], sl.unit_span)) {
        throw RejectionError("Teacher unit must quote the actual quantity marker");
    }
    const std::string &req = fields["request_span"];
    std::string q = pb_question(prompt);
    if (req.size() < 3 || prompt.find(req) == std::string_view::npos ||
        ascii_tolower(q).find(ascii_tolower(rstrip_chars(req, " .?!"))) == std::string::npos) {
        throw RejectionError("Requested result must quote the question clause");
    }
    std::string operation = fields["operation"];
    if (operation != "amount_lost" && operation != "remaining" && operation != "increased_final") {
        throw RejectionError("Unsupported operation");
    }
    json bindings = sl.bindings;
    bindings["operation"] = operation;

    BigRat expected = pb_scalar(public_scalar);
    std::vector<std::string> plausible;
    for (const char *op : kOperations) {
        json probe = bindings;
        probe["operation"] = op;
        if (pct_oracle_cpp(probe) == expected) plausible.emplace_back(op);
    }
    if (plausible.size() != 1 || plausible[0] != operation || pb_scalar(fields["result"]) != expected) {
        throw RejectionError("Publisher scalar and teacher outcome must identify one operation");
    }
    std::string eq = fields["equation"];
    if (eq.find('=') == std::string::npos) eq += " = " + expected.display();
    json teacher = native_run;
    teacher["answer"] = expected.display() + " " + bindings.at("unit").get<std::string>() + "\n" + eq;
    auto [graph, evidence] = teacher_graph_compile_cpp(teacher, bindings, nullptr);
    evidence["teacher_answer_sha256"] = sha256_hex(raw_ans);
    evidence["source_prompt_sha256"] = sha256_hex(prompt);
    evidence["teacher_request_span"] = req;
    evidence["source_scalar"] = expected.display();
    evidence["observed_equation"] = fields["equation"];

    json spans_j = json::object();
    for (const auto &[k, v] : fields) spans_j[k] = v;
    return json{
        {"bindings", std::move(bindings)},
        {"graph", std::move(graph)},
        {"evidence", std::move(evidence)},
        {"spans", std::move(spans_j)},
        {"offsets",
         {{"base", json::array({sl.base_cp_start, sl.base_cp_end})},
          {"rate", json::array({sl.rate_cp_start, sl.rate_cp_end})}}},
    };
}

json pb_challenges_cpp(std::string_view prompt, const json &proposed) {
    const auto &bindings = proposed.at("bindings");
    BigRat orig_b = BigRat::parse(bindings.at("base").get<std::string>());
    BigRat orig_r = BigRat::parse(bindings.at("rate").get<std::string>());
    std::string new_b = "720", new_r = "25";
    for (const auto &[b, r] : std::array<std::pair<const char *, const char *>, 3>{
             {{"320", "15"}, {"600", "8"}, {"720", "25"}}}) {
        if (BigRat::parse(b) != orig_b && BigRat::parse(r) != orig_r) {
            new_b = b;
            new_r = r;
            break;
        }
    }
    struct SpanRepl {
        size_t cp_start, cp_end;
        std::string repl;
    };
    const auto &offs = proposed.at("offsets");
    std::vector<SpanRepl> repls = {
        {offs.at("base").at(0).get<size_t>(), offs.at("base").at(1).get<size_t>(), new_b},
        {offs.at("rate").at(0).get<size_t>(), offs.at("rate").at(1).get<size_t>(), new_r},
    };
    std::sort(repls.begin(), repls.end(),
              [](const SpanRepl &a, const SpanRepl &b) { return a.cp_start > b.cp_start; });
    std::string changed(prompt);
    for (const auto &rp : repls) {
        size_t bs = cp_to_byte_index(changed, rp.cp_start);
        size_t be = cp_to_byte_index(changed, rp.cp_end);
        changed.replace(bs, be - bs, rp.repl);
    }
    std::string op = bindings.at("operation").get<std::string>();
    std::string other_op, instruction;
    if (op == "remaining") {
        other_op = "amount_lost";
        instruction = "How large was the reduction itself, in the original units?";
    } else if (op == "amount_lost") {
        other_op = "remaining";
        instruction = "What quantity remains after that reduction, in the original units?";
    } else {
        other_op = "amount_lost";
        instruction =
            "Treat the same percentage as a decrease instead of an increase. How large is the loss itself, in the original units?";
    }
    json b1 = bindings;
    b1["base"] = new_b;
    b1["rate"] = new_r;
    json b2 = bindings;
    b2["operation"] = other_op;
    return json::array({
        json{{"kind", "changed_values"}, {"prompt", std::move(changed)}, {"bindings", std::move(b1)}},
        json{{"kind", "changed_request"},
             {"prompt", std::string(prompt) + "\nAnswer this question instead, using the same facts: " + instruction},
             {"bindings", std::move(b2)}},
    });
}

std::pair<json, json> pb_check_equation_cpp(const json &run, const json &bindings) {
    try {
        auto [graph, evidence] = teacher_graph_compile_cpp(run, bindings, nullptr);
        evidence["equation_parser"] = "strict";
        evidence["teacher_answer_sha256"] = sha256_hex(run.at("answer").get<std::string>());
        return {std::move(graph), std::move(evidence)};
    } catch (const std::exception &) {
        // Fallback: unit_marked_base
    }
    std::string raw_ans = run.value("answer", "");
    std::vector<std::string> lines;
    {
        std::string trimmed = trim_ws(raw_ans);
        size_t pos = 0;
        while (pos <= trimmed.size()) {
            size_t nl = trimmed.find('\n', pos);
            std::string_view l = (nl == std::string::npos)
                                     ? std::string_view(trimmed).substr(pos)
                                     : std::string_view(trimmed).substr(pos, nl - pos);
            if (!l.empty() && l.back() == '\r') l.remove_suffix(1);
            lines.emplace_back(l);
            if (nl == std::string::npos) break;
            pos = nl + 1;
        }
    }
    if (lines.size() != 2) {
        throw RejectionError("Counterfactual lacks an independently provable equation");
    }
    size_t eq = lines[1].find('=');
    if (eq == std::string::npos || lines[1].find('=', eq + 1) != std::string::npos) {
        throw RejectionError("Counterfactual lacks an independently provable equation");
    }
    std::string lhs = lines[1].substr(0, eq);
    std::string rhs = lines[1].substr(eq + 1);

    // Find (?<![\w.])([0-9]{1,12}(?:\.[0-9]{1,8})?)\s+([A-Za-z]+)\b in lhs
    struct MarkedTerm {
        size_t start, end;
        std::string num, unit, full;
    };
    std::vector<MarkedTerm> marked;
    for (size_t i = 0; i < lhs.size();) {
        if (!is_ascii_digit(lhs[i]) || (i > 0 && (is_ascii_word(lhs[i - 1]) || lhs[i - 1] == '.'))) {
            ++i;
            continue;
        }
        size_t p = i;
        size_t id = 0;
        while (p < lhs.size() && is_ascii_digit(lhs[p]) && id < 12) {
            ++p;
            ++id;
        }
        if (p < lhs.size() && lhs[p] == '.') {
            size_t q = p + 1;
            size_t fd = 0;
            while (q < lhs.size() && is_ascii_digit(lhs[q]) && fd < 8) {
                ++q;
                ++fd;
            }
            if (fd > 0) p = q;
        }
        size_t num_end = p;
        size_t ws = p;
        while (p < lhs.size() && is_ascii_space(lhs[p])) ++p;
        if (p > ws && p < lhs.size() && is_ascii_alpha(lhs[p])) {
            size_t ustart = p;
            while (p < lhs.size() && is_ascii_alpha(lhs[p])) ++p;
            if (p == lhs.size() || !is_ascii_word(lhs[p])) {
                marked.push_back({i, p, lhs.substr(i, num_end - i), lhs.substr(ustart, p - ustart),
                                  lhs.substr(i, p - i)});
                i = p;
                continue;
            }
        }
        ++i;
    }
    if (marked.size() != 1) {
        throw RejectionError("Counterfactual failed the strict equation grammar");
    }
    const auto &term = marked[0];
    std::string want_unit = bindings.at("unit").get<std::string>();
    auto uit = pct_units().find(ascii_tolower(term.unit));
    if (BigRat::parse(term.num) != BigRat::parse(bindings.at("base").get<std::string>()) ||
        uit == pct_units().end() || uit->second != want_unit) {
        throw RejectionError("Unit annotation did not identify the actual base");
    }
    std::string probe = "557";
    for (const char *v : {"373", "419", "557"}) {
        if (bindings.at("base").get<std::string>() != v &&
            bindings.at("rate").get<std::string>() != v) {
            probe = v;
            break;
        }
    }
    json rebound = bindings;
    rebound["base"] = probe;
    std::string expected = pct_oracle_cpp(rebound).display();
    std::string substituted = lhs.substr(0, term.start) + probe + lhs.substr(term.end);
    std::string normalized = lhs.substr(0, term.start) + term.num + lhs.substr(term.end) + "=" + rhs;
    try {
        json probe_run = run;
        probe_run["answer"] = expected + " " + want_unit + "\n" + substituted + " = " + expected;
        (void)teacher_graph_compile_cpp(probe_run, rebound, nullptr);
        json norm_run = run;
        norm_run["answer"] = lines[0] + "\n" + normalized;
        auto [graph, evidence] = teacher_graph_compile_cpp(norm_run, bindings, nullptr);
        evidence["equation_parser"] = "unit_marked_base";
        evidence["raw_equation"] = lines[1];
        evidence["normalized_equation"] = normalized;
        evidence["original_base"] = term.full;
        evidence["symbolic_role_check"] = json{{"alternate_base", probe}, {"expected", expected}};
        evidence["teacher_answer_sha256"] = sha256_hex(raw_ans);
        return {std::move(graph), std::move(evidence)};
    } catch (const std::exception &) {
        throw RejectionError("The unit-marked leaf could not be proved to represent the base");
    }
}

json pb_qualify_cpp(std::string_view prompt, const json &proposed, const json &challenge_list,
                    const json &check_runs) {
    json expected_challenges = pb_challenges_cpp(prompt, proposed);
    if (challenge_list != expected_challenges || !check_runs.is_array() ||
        check_runs.size() != expected_challenges.size()) {
        throw RejectionError("A changed-value and a changed-request run are both required");
    }
    std::set<std::string> used;
    used.insert(proposed.at("evidence").at("teacher_request_id").get<std::string>());
    json receipts = json::array();
    for (size_t i = 0; i < challenge_list.size(); ++i) {
        const auto &item = challenge_list[i];
        const auto &run = check_runs[i];
        std::string rid = run.value("id", "");
        std::string item_prompt = item.at("prompt").get<std::string>();
        if (rid.empty() || used.count(rid) || run.value("prompt", item_prompt) != item_prompt) {
            throw RejectionError("Requires a distinct teacher request on the exact changed prompt");
        }
        used.insert(rid);
        auto [graph, evidence] = pb_check_equation_cpp(run, item.at("bindings"));
        receipts.push_back(json{
            {"kind", item.at("kind")},
            {"bindings", item.at("bindings")},
            {"graph", std::move(graph)},
            {"evidence", std::move(evidence)},
        });
    }
    std::string req_span = proposed.at("spans").at("request_span").get<std::string>();
    auto sig = pb_features(prompt, req_span);
    auto lex = pb_lexical_features(prompt, req_span);
    if (!sig && !lex) {
        throw RejectionError(
            "Counterfactual arithmetic passed but source scope or request cue is unsupported");
    }
    json out = proposed;
    out["checks"] = std::move(receipts);
    out["features"] = sig ? *sig : json(nullptr);
    out["lexical"] = lex ? *lex : json(nullptr);
    return out;
}

} // namespace

} // namespace anpm::domains

/* ============================================================================
 * C ABI Exports
 * ============================================================================ */

using namespace anpm::domains;

extern "C" {

int anpm_public_binding_admitted(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        std::filesystem::path active =
            std::filesystem::path(store_path) / "public-binding" / "active.bin";
        auto router = load_active_router_cached(active);
        if (!router) return 0;
        auto bindings = router->bind(prompt);
        if (!bindings) return 0;
        json key = pct_contract_cpp(*bindings);
        key["policy"] = TEACHER_GRAPH_POLICY;
        key["graph_schema"] = TEACHER_GRAPH_SCHEMA;
        if (!store_lookup_execution(store_path, key).has_value()) return 0;
        *json_out = dup_string(bindings->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_normalize(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        json out = {
            {"slots", nullptr},
            {"offsets", nullptr},
            {"unit_span", nullptr},
            {"question", pb_question(prompt)},
            {"features", nullptr},
            {"lexical", nullptr},
            {"keys", json::array()},
        };
        try {
            auto sl = pb_slots(prompt);
            out["slots"] = sl.bindings;
            out["offsets"] = json{
                {"base", json::array({sl.base_cp_start, sl.base_cp_end})},
                {"rate", json::array({sl.rate_cp_start, sl.rate_cp_end})},
            };
            out["unit_span"] = sl.unit_span;
        } catch (...) {
        }
        auto f = pb_features(prompt);
        auto lf = pb_lexical_features(prompt);
        if (f) {
            out["features"] = *f;
            out["keys"].push_back(json::array({(*f)["direction"], (*f)["family"], (*f)["head"]}));
        }
        if (lf) {
            out["lexical"] = *lf;
            out["keys"].push_back(json::array({(*lf)["direction"], (*lf)["family"], (*lf)["head"]}));
        }
        bool matched = f.has_value() || lf.has_value();
        *json_out = dup_string(out.dump());
        return matched ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_match(const char *model_json, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!model_json || !prompt || !json_out) throw std::invalid_argument("Null argument");
        auto router = PublicBindingRouter::from_json_or_path(model_json);
        auto bound = router.bind(prompt);
        if (!bound) return 0;
        *json_out = dup_string(bound->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_proposal(const char *prompt, const char *public_scalar,
                                 const char *native_run_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !public_scalar || !native_run_json || !json_out)
            throw std::invalid_argument("Null argument");
        json out = pb_proposal_cpp(prompt, public_scalar, json::parse(native_run_json));
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_challenges(const char *prompt, const char *proposed_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !proposed_json || !json_out) throw std::invalid_argument("Null argument");
        json out = pb_challenges_cpp(prompt, json::parse(proposed_json));
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_check_equation(const char *run_json, const char *bindings_json,
                                       char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!run_json || !bindings_json || !json_out) throw std::invalid_argument("Null argument");
        auto [graph, evidence] = pb_check_equation_cpp(json::parse(run_json), json::parse(bindings_json));
        json out = {{"graph", std::move(graph)}, {"evidence", std::move(evidence)}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_qualify(const char *prompt, const char *proposed_json,
                                const char *challenges_json, const char *check_runs_json,
                                char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !proposed_json || !challenges_json || !check_runs_json || !json_out)
            throw std::invalid_argument("Null argument");
        json out = pb_qualify_cpp(prompt, json::parse(proposed_json), json::parse(challenges_json),
                                  json::parse(check_runs_json));
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_router_load(const char *bin_path, char **model_json_out) {
    clear_error();
    if (model_json_out) *model_json_out = nullptr;
    try {
        if (!bin_path || !model_json_out) throw std::invalid_argument("Null argument");
        auto router = PublicBindingRouter::load_file(bin_path);
        *model_json_out = dup_string(router.to_json().dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_router_dump(const char *model_json, const char *bin_path) {
    clear_error();
    try {
        if (!model_json || !bin_path) throw std::invalid_argument("Null argument");
        auto router = PublicBindingRouter::from_json_or_path(model_json);
        router.dump_file(bin_path);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_public_binding_router_learn(const char *model_json, const char *qualified_json,
                                     char **model_json_out) {
    clear_error();
    if (model_json_out) *model_json_out = nullptr;
    try {
        if (!qualified_json || !model_json_out) throw std::invalid_argument("Null argument");
        PublicBindingRouter router =
            (model_json && *model_json) ? PublicBindingRouter::from_json_or_path(model_json)
                                        : PublicBindingRouter{};
        router.learn(json::parse(qualified_json));
        *model_json_out = dup_string(router.to_json().dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
