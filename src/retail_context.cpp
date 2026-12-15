#include "retail_internal.hpp"

#include <chrono>
#include <mutex>

namespace anpm::retail {

/* ============================================================================
 * Public Binding Slots (exact parity with moc_public_binding.slots)
 * ============================================================================ */

namespace {

const std::unordered_map<std::string, std::string> &pb_currency_map() {
    static const std::unordered_map<std::string, std::string> kMap = [] {
        std::unordered_map<std::string, std::string> m = {
            {"litres", "litres"}, {"litre", "litres"}, {"liters", "litres"}, {"liter", "litres"}, {"l", "litres"},
            {"millilitres", "millilitres"}, {"millilitre", "millilitres"}, {"milliliters", "millilitres"},
            {"milliliter", "millilitres"}, {"ml", "millilitres"},
            {"kg", "kg"}, {"kilograms", "kg"}, {"kilogram", "kg"},
            {"g", "grams"}, {"grams", "grams"}, {"gram", "grams"},
            {"m", "metres"}, {"meters", "metres"}, {"meter", "metres"}, {"metres", "metres"}, {"metre", "metres"},
            {"dollars", "dollars"}, {"dollar", "dollars"}, {"usd", "dollars"},
            {"euros", "euros"}, {"euro", "euros"}, {"eur", "euros"},
            {"units", "units"}, {"unit", "units"},
            {"items", "items"}, {"item", "items"},
            {"boxes", "boxes"}, {"box", "boxes"},
            {"books", "books"}, {"book", "books"},
            {"tickets", "tickets"}, {"ticket", "tickets"},
            {"bags", "bags"}, {"bag", "bags"},
            {"bottles", "bottles"}, {"bottle", "bottles"},
            {"people", "people"}, {"persons", "people"},
            {"$", "dollars"},
            {"\xe2\x82\xac", "euros"},
        };
        return m;
    }();
    return kMap;
}

const std::vector<std::string> &pb_currency_keys_desc() {
    static const std::vector<std::string> kKeys = [] {
        std::vector<std::string> v;
        for (const auto &[k, _] : pb_currency_map()) v.push_back(k);
        std::sort(v.begin(), v.end(), [](const std::string &a, const std::string &b) {
            if (a.size() != b.size()) return a.size() > b.size();
            return a < b;
        });
        return v;
    }();
    return kKeys;
}

struct PbNumHit {
    size_t start;
    size_t end;
    std::string text;
};

/* NUMBER = (?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d{1,7})(?:\.\d{1,4})?(?![\w]|\.\d|,\d) */
std::vector<PbNumHit> find_pb_numbers(std::string_view s) {
    std::vector<PbNumHit> out;
    size_t i = 0;
    while (i < s.size()) {
        if (!is_ascii_digit(s[i])) { ++i; continue; }
        if (i > 0 && (is_ascii_word(s[i - 1]) || s[i - 1] == '.')) { ++i; continue; }
        size_t end = std::string_view::npos;
        {
            size_t p = i, lead = 0;
            while (p < s.size() && is_ascii_digit(s[p]) && lead < 3) { ++p; ++lead; }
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
        if (end == std::string_view::npos) {
            size_t p = i, cnt = 0;
            while (p < s.size() && is_ascii_digit(s[p]) && cnt < 7) { ++p; ++cnt; }
            if (cnt >= 1) end = p;
        }
        if (end == std::string_view::npos) { ++i; continue; }
        if (end + 1 < s.size() && s[end] == '.' && is_ascii_digit(s[end + 1])) {
            size_t p = end + 1, frac = 0;
            while (p < s.size() && is_ascii_digit(s[p]) && frac < 4) { ++p; ++frac; }
            end = p;
        }
        bool bad_after = false;
        if (end < s.size()) {
            if (is_ascii_word(s[end])) bad_after = true;
            else if ((s[end] == '.' || s[end] == ',') && end + 1 < s.size() && is_ascii_digit(s[end + 1])) {
                bad_after = true;
            }
        }
        if (!bad_after) {
            out.push_back({i, end, std::string(s.substr(i, end - i))});
            i = end;
        } else {
            ++i;
        }
    }
    return out;
}

bool match_pb_percent_prefix(std::string_view s) {
    size_t p = 0;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p >= s.size()) return false;
    if (s[p] == '%') return true;
    std::string_view rem = s.substr(p);
    if (rem.size() >= 10 && iequals_ascii(rem.substr(0, 10), "percentage") &&
        (rem.size() == 10 || !is_ascii_word(rem[10]))) return true;
    if (rem.size() >= 7 && iequals_ascii(rem.substr(0, 7), "percent") &&
        (rem.size() == 7 || !is_ascii_word(rem[7]))) return true;
    if (rem.size() >= 3 && iequals_ascii(rem.substr(0, 3), "per")) {
        size_t q = p + 3, ws = q;
        while (q < s.size() && is_ascii_space(s[q])) ++q;
        if (q > ws && q + 4 <= s.size() && iequals_ascii(s.substr(q, 4), "cent") &&
            (q + 4 == s.size() || !is_ascii_word(s[q + 4]))) return true;
    }
    return false;
}

std::optional<std::string> match_pb_before_unit(std::string_view prefix) {
    size_t end = prefix.size();
    while (end > 0 && is_ascii_space(prefix[end - 1])) --end;
    std::string_view trimmed = prefix.substr(0, end);
    for (const auto &u : pb_currency_keys_desc()) {
        if (trimmed.size() >= u.size()) {
            size_t st = trimmed.size() - u.size();
            if (iequals_ascii(trimmed.substr(st, u.size()), u)) {
                if (st == 0 || !is_ascii_word(trimmed[st - 1])) {
                    return std::string(trimmed.substr(st, u.size()));
                }
            }
        }
    }
    return std::nullopt;
}

std::optional<std::string> match_pb_after_unit(std::string_view suffix) {
    size_t st = 0;
    while (st < suffix.size() && is_ascii_space(suffix[st])) ++st;
    std::string_view trimmed = suffix.substr(st);
    for (const auto &u : pb_currency_keys_desc()) {
        if (trimmed.size() >= u.size() && iequals_ascii(trimmed.substr(0, u.size()), u)) {
            if (u.size() == trimmed.size() || !is_ascii_word(trimmed[u.size()])) {
                return std::string(trimmed.substr(0, u.size()));
            }
        }
    }
    return std::nullopt;
}

bool has_neg_or_frac(std::string_view s) {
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

} // namespace

PublicSlotsResult public_binding_slots(std::string_view prompt) {
    auto numbers = find_pb_numbers(prompt);
    if (numbers.size() != 2 || utf8_length(prompt) > 1600 || has_neg_or_frac(prompt)) {
        throw ValueError("Requires exactly two unsigned scalar literals");
    }
    std::vector<size_t> rates;
    for (size_t idx = 0; idx < numbers.size(); ++idx) {
        if (match_pb_percent_prefix(prompt.substr(numbers[idx].end))) rates.push_back(idx);
    }
    if (rates.size() != 1) throw ValueError("Requires one explicit percentage literal");
    const auto &rate = numbers[rates[0]];
    const auto &base = numbers[1 - rates[0]];
    auto unit = match_pb_before_unit(prompt.substr(0, base.start));
    if (!unit) unit = match_pb_after_unit(prompt.substr(base.end));
    if (!unit) throw ValueError("No supported unit adjacent to the starting amount");
    std::string b = replace_all(base.text, ",", "");
    std::string r = replace_all(rate.text, ",", "");
    BigRat br = BigRat::parse(b), rr = BigRat::parse(r);
    if (!(BigRat(0) < rr && rr <= BigRat(100)) || br <= BigRat(0)) {
        throw ValueError("Rate or positive initial quantity outside the learning scope");
    }
    std::string canon = pb_currency_map().at(ascii_tolower(*unit));
    return {
        json{{"base", b}, {"rate", r}, {"unit", canon}},
        {base.start, base.end},
        {rate.start, rate.end},
        *unit,
    };
}

/* ============================================================================
 * Backtracking Capturing Combinators for Offer Scope & Retail Context
 * ============================================================================ */

namespace {

struct MatchState {
    size_t pos = 0;
    std::string cap;
    bool has_cap = false;
};

using States = std::vector<MatchState>;

void dedup_states(States &st) {
    if (st.size() <= 1) return;
    States out;
    out.reserve(st.size());
    for (auto &s : st) {
        bool dup = false;
        for (const auto &e : out) {
            if (e.pos == s.pos && e.has_cap == s.has_cap && e.cap == s.cap) {
                dup = true;
                break;
            }
        }
        if (!dup) out.push_back(std::move(s));
    }
    st = std::move(out);
}

States st_start() { return {MatchState{0, {}, false}}; }

States st_lit(std::string_view s, const States &in, std::string_view lit) {
    States out;
    for (const auto &m : in) {
        if (m.pos + lit.size() <= s.size() && s.substr(m.pos, lit.size()) == lit) {
            out.push_back({m.pos + lit.size(), m.cap, m.has_cap});
        }
    }
    return out;
}

States st_opt_lit(std::string_view s, const States &in, std::string_view lit) {
    States out;
    // Prefer greedy (matched) before skipped, matching Python regex behavior.
    for (const auto &m : in) {
        if (m.pos + lit.size() <= s.size() && s.substr(m.pos, lit.size()) == lit) {
            out.push_back({m.pos + lit.size(), m.cap, m.has_cap});
        }
        out.push_back(m);
    }
    dedup_states(out);
    return out;
}

States st_any(std::string_view s, const States &in,
              std::initializer_list<std::string_view> alts) {
    States out;
    for (const auto &m : in) {
        for (auto a : alts) {
            if (m.pos + a.size() <= s.size() && s.substr(m.pos, a.size()) == a) {
                out.push_back({m.pos + a.size(), m.cap, m.has_cap});
            }
        }
    }
    dedup_states(out);
    return out;
}

States st_opt_any(std::string_view s, const States &in,
                  std::initializer_list<std::string_view> alts) {
    States out;
    for (const auto &m : in) {
        for (auto a : alts) {
            if (m.pos + a.size() <= s.size() && s.substr(m.pos, a.size()) == a) {
                out.push_back({m.pos + a.size(), m.cap, m.has_cap});
            }
        }
        out.push_back(m);
    }
    dedup_states(out);
    return out;
}

States st_union(States a, const States &b) {
    a.insert(a.end(), b.begin(), b.end());
    dedup_states(a);
    return a;
}

std::optional<MatchState> first_full(const States &st, size_t len) {
    for (const auto &m : st) {
        if (m.pos == len) return m;
    }
    return std::nullopt;
}

bool is_item_word_char(char c) {
    return (c >= 'a' && c <= 'z') || c == '\'' || c == '-';
}

/* ITEM = (?P<item>(?:[a-z][a-z'-]*\s+){0,5}[a-z][a-z'-]*) */
States st_item(std::string_view s, const States &in) {
    States out;
    for (const auto &m : in) {
        std::vector<size_t> ends;
        size_t p = m.pos;
        for (int w = 0; w < 6; ++w) {
            if (p >= s.size() || !(s[p] >= 'a' && s[p] <= 'z')) break;
            ++p;
            while (p < s.size() && is_item_word_char(s[p])) ++p;
            ends.push_back(p);
            size_t ws = p;
            while (ws < s.size() && is_ascii_space(s[ws])) ++ws;
            if (ws == p) break;
            p = ws;
        }
        // Greedy: longest match first
        for (size_t i = ends.size(); i-- > 0;) {
            out.push_back({ends[i], std::string(s.substr(m.pos, ends[i] - m.pos)), true});
        }
    }
    dedup_states(out);
    return out;
}

/* SELLER = (?:the |this |a |our )?(?:shop|store|seller|retailer|merchant) */
States st_seller(std::string_view s, const States &in) {
    auto p = st_opt_any(s, in, {"the ", "this ", "a ", "our "});
    return st_any(s, p, {"shop", "store", "seller", "retailer", "merchant"});
}

/* SALE (offer_scope) = (?:the |this |that |its )?(?:discount|offer|promotion|sale|deal) */
States st_sale(std::string_view s, const States &in) {
    auto p = st_opt_any(s, in, {"the ", "this ", "that ", "its "});
    return st_any(s, p, {"discount", "offer", "promotion", "sale", "deal"});
}

/* BUYER = (?:i|we|the (?:buyer|customer|shopper)) */
States st_buyer(std::string_view s, const States &in) {
    return st_any(s, in, {"i", "we", "the buyer", "the customer", "the shopper"});
}

/* TOKEN = (?:(?:the|a|an|this|that|my|valid|matching|discount|promotional|promo) )*(?P<credential>voucher|coupon|code|card|membership) */
States st_token(std::string_view s, const States &in) {
    static const std::array<std::string_view, 12> kMods = {
        "the ", "a ", "an ", "this ", "that ", "my ",
        "valid ", "matching ", "discount ", "promotional ", "promo ",
    };
    States out;
    for (const auto &m : in) {
        size_t p = m.pos;
        // Collect all reachable positions after 0+ modifiers
        std::vector<size_t> pos_list = {p};
        bool progress = true;
        while (progress) {
            progress = false;
            size_t cur = pos_list.back();
            for (auto mod : kMods) {
                if (!mod.empty() && cur + mod.size() <= s.size() && s.substr(cur, mod.size()) == mod) {
                    pos_list.push_back(cur + mod.size());
                    progress = true;
                    break;
                }
            }
        }
        // Greedy: try longest modifier chain first
        for (size_t i = pos_list.size(); i-- > 0;) {
            size_t q = pos_list[i];
            for (std::string_view cred : {"voucher", "coupon", "code", "card", "membership"}) {
                if (q + cred.size() <= s.size() && s.substr(q, cred.size()) == cred) {
                    out.push_back({q + cred.size(), std::string(cred), true});
                }
            }
        }
    }
    dedup_states(out);
    return out;
}

States st_price_query(std::string_view s, const States &in) {
    auto p = st_opt_any(s, in, {"selling ", "sale ", "discounted ", "checkout ", "final ", "purchase ", "net "});
    return st_lit(s, p, "price");
}

/* ============================================================================
 * Offer Scope (moc_offer_scope.py)
 * ============================================================================ */

constexpr std::array<const char *, 3> kScopeLabels = {"yes", "no", "unknown"};
constexpr std::array<const char *, 2> kScopeAxis0 = {"same_item", "other_item"};
constexpr std::array<const char *, 3> kScopeAxis1 = {"neutral", "included", "excluded"};
constexpr std::array<const char *, 4> kScopeAxis2 = {"none", "held", "absent", "unknown"};

const std::unordered_set<std::string> &os_noun_stop() {
    static const std::unordered_set<std::string> k = [] {
        std::unordered_set<std::string> s;
        for (const auto &w : split_ws(
                 "a an the and or but if only all any some each every except excluding no not price discount "
                 "off on with without for of is was has costs cost dollars percent applies excluded "
                 "before after previously already listed marked original regular now sale will would "
                 "voucher coupon code my your his her another different same one neither may "
                 "retailer store shop customer buyer purchased this that these those")) {
            s.insert(w);
        }
        return s;
    }();
    return k;
}

const std::unordered_set<std::string> &os_pronouns() {
    static const std::unordered_set<std::string> k = {
        "it", "this item", "that item", "the item", "the product", "this product", "that product"
    };
    return k;
}

bool is_valid_noun_word(std::string_view w) {
    // [a-z]+(?:-[a-z]+)*
    if (w.empty()) return false;
    bool need_alpha = true;
    for (char c : w) {
        if (c >= 'a' && c <= 'z') {
            need_alpha = false;
        } else if (c == '-') {
            if (need_alpha) return false;
            need_alpha = true;
        } else {
            return false;
        }
    }
    return !need_alpha;
}

std::string os_noun(std::string_view raw) {
    std::string s = trim_ws(ascii_tolower(raw));
    for (std::string_view art : {"these ", "those ", "this ", "that ", "the ", "our ", "an ", "my ", "a "}) {
        if (starts_with(s, art)) {
            size_t p = art.size();
            while (p < s.size() && is_ascii_space(s[p])) ++p;
            s = s.substr(p);
            break;
        }
    }
    auto words = split_ws(s);
    if (words.empty() || words.size() > 3) {
        throw ValueError("The entity mention is not a single unambiguous item");
    }
    for (const auto &w : words) {
        if (os_noun_stop().count(w) || !is_valid_noun_word(w)) {
            throw ValueError("The entity mention is not a single unambiguous item");
        }
    }
    std::string &last = words.back();
    if (ends_with(last, "ies") && last.size() > 4) {
        last = last.substr(0, last.size() - 3) + "y";
    } else if (ends_with(last, "s") && !ends_with(last, "ss") && !ends_with(last, "us") &&
               !ends_with(last, "is") && last.size() > 3) {
        last.pop_back();
    }
    std::string out = words[0];
    for (size_t i = 1; i < words.size(); ++i) out += " " + words[i];
    return out;
}

std::string os_resolve_item(const std::optional<std::string> &text, const std::string &priced) {
    if (!text || os_pronouns().count(*text)) {
        if (priced.empty()) throw ValueError("No antecedent for the item");
        return priced;
    }
    return os_noun(*text);
}

/* Subn MONEY -> @price@ on casefolded text.
 * (?:[$€]\s*|(?:usd|eur)\s+)[0-9][\d,.]*\d | (?:[$€]\s*|(?:usd|eur)\s+)\d | \d(?:[\d,.]*\d)?\s*(?:dollars?|euros?|usd|eur)\b */
std::pair<std::string, int> subn_money_placeholder(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    int count = 0;
    size_t i = 0;
    auto match_num_trail = [&](size_t start) -> size_t {
        if (start >= s.size() || !is_ascii_digit(s[start])) return std::string_view::npos;
        size_t p = start + 1;
        size_t last_digit = std::string_view::npos;
        while (p < s.size() && (is_ascii_digit(s[p]) || s[p] == ',' || s[p] == '.')) {
            if (is_ascii_digit(s[p])) last_digit = p + 1;
            ++p;
        }
        return last_digit;
    };
    while (i < s.size()) {
        size_t m_end = std::string_view::npos;
        // Check prefix currency: $ or € or (usd|eur)\s+
        size_t after_pfx = std::string_view::npos;
        if (s[i] == '$') {
            size_t p = i + 1;
            while (p < s.size() && is_ascii_space(s[p])) ++p;
            after_pfx = p;
        } else if (i + 3 <= s.size() && static_cast<unsigned char>(s[i]) == 0xE2 &&
                   static_cast<unsigned char>(s[i + 1]) == 0x82 &&
                   static_cast<unsigned char>(s[i + 2]) == 0xAC) {
            size_t p = i + 3;
            while (p < s.size() && is_ascii_space(s[p])) ++p;
            after_pfx = p;
        } else if (i + 4 <= s.size() && (s.substr(i, 3) == "usd" || s.substr(i, 3) == "eur") &&
                   is_ascii_space(s[i + 3])) {
            size_t p = i + 3;
            while (p < s.size() && is_ascii_space(s[p])) ++p;
            after_pfx = p;
        }
        if (after_pfx != std::string_view::npos && after_pfx < s.size() && is_ascii_digit(s[after_pfx])) {
            size_t long_end = match_num_trail(after_pfx);
            m_end = (long_end != std::string_view::npos) ? long_end : (after_pfx + 1);
        } else if (is_ascii_digit(s[i])) {
            size_t long_end = match_num_trail(i);
            size_t num_end = (long_end != std::string_view::npos) ? long_end : (i + 1);
            size_t p = num_end;
            while (p < s.size() && is_ascii_space(s[p])) ++p;
            std::string_view rem = s.substr(p);
            for (std::string_view u : {"dollars", "dollar", "euros", "euro", "usd", "eur"}) {
                if (starts_with(rem, u) && (rem.size() == u.size() || !is_ascii_word(rem[u.size()]))) {
                    m_end = p + u.size();
                    break;
                }
            }
        }
        if (m_end != std::string_view::npos) {
            out += "@price@";
            ++count;
            i = m_end;
        } else {
            out.push_back(s[i]);
            ++i;
        }
    }
    return {std::move(out), count};
}

/* Subn RATE -> @rate@ on casefolded text: \d(?:[\d,.]*\d)?\s*(?:%|percent\b|per cent\b) */
std::pair<std::string, int> subn_rate_placeholder(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    int count = 0;
    size_t i = 0;
    while (i < s.size()) {
        size_t m_end = std::string_view::npos;
        if (is_ascii_digit(s[i])) {
            size_t p = i + 1;
            size_t last_digit = i + 1;
            while (p < s.size() && (is_ascii_digit(s[p]) || s[p] == ',' || s[p] == '.')) {
                if (is_ascii_digit(s[p])) last_digit = p + 1;
                ++p;
            }
            size_t q = last_digit;
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            std::string_view rem = s.substr(q);
            if (starts_with(rem, "%")) {
                m_end = q + 1;
            } else if (starts_with(rem, "percent") && (rem.size() == 7 || !is_ascii_word(rem[7]))) {
                m_end = q + 7;
            } else if (starts_with(rem, "per cent") && (rem.size() == 8 || !is_ascii_word(rem[8]))) {
                m_end = q + 8;
            }
        }
        if (m_end != std::string_view::npos) {
            out += "@rate@";
            ++count;
            i = m_end;
        } else {
            out.push_back(s[i]);
            ++i;
        }
    }
    return {std::move(out), count};
}

std::optional<std::string> match_os_price(std::string_view s) {
    auto p0 = st_opt_lit(s, st_start(), "the ");
    p0 = st_opt_any(s, p0, {"regular ", "list ", "sticker ", "marked ", "original ", "usual ", "shelf ", "retail "});
    p0 = st_any(s, p0, {"price of ", "price for "});
    p0 = st_item(s, p0);
    p0 = st_lit(s, p0, " is @price@");
    if (auto m = first_full(p0, s.size())) return m->cap;

    auto p1 = st_opt_lit(s, st_start(), "the ");
    p1 = st_any(s, p1, {"price tag ", "sticker ", "label "});
    p1 = st_any(s, p1, {"on ", "for "});
    p1 = st_item(s, p1);
    p1 = st_any(s, p1, {" reads @price@", " says @price@", " shows @price@", " lists @price@"});
    if (auto m = first_full(p1, s.size())) return m->cap;

    auto p2 = st_lit(s, st_start(), "@price@ is ");
    p2 = st_opt_lit(s, p2, "the ");
    p2 = st_opt_any(s, p2, {"list ", "original ", "regular ", "sticker "});
    p2 = st_any(s, p2, {"price of ", "price for "});
    p2 = st_item(s, p2);
    if (auto m = first_full(p2, s.size())) return m->cap;

    auto p3 = st_any(s, st_start(), {"i am ", "we are ", "i'm ", "we're "});
    p3 = st_any(s, p3, {"buying ", "considering "});
    p3 = st_item(s, p3);
    p3 = st_any(s, p3, {" marked ", " priced ", " listed ", " tagged "});
    p3 = st_opt_lit(s, p3, "at ");
    p3 = st_lit(s, p3, "@price@");
    if (auto m = first_full(p3, s.size())) return m->cap;

    auto p4 = st_item(s, st_start());
    p4 = st_any(s, p4, {" has ", " carries "});
    p4 = st_opt_any(s, p4, {"a ", "an "});
    p4 = st_any(s, p4, {"list", "regular", "retail", "shelf", "sticker", "marked"});
    p4 = st_lit(s, p4, " price of @price@");
    if (auto m = first_full(p4, s.size())) return m->cap;

    auto p5 = st_item(s, st_start());
    p5 = st_lit(s, p5, " ");
    p5 = st_opt_any(s, p5, {"normally ", "usually ", "regularly ", "originally "});
    p5 = st_any(s, p5, {
        "costs", "cost", "retails for", "retail for", "sells for", "sell for",
        "lists for", "list for", "is priced at", "is listed at", "is listed for",
        "is marked at", "is marked", "is tagged at", "is tagged",
        "has a list price of", "has a regular price of", "has a sticker price of",
        "has a price of", "has a price tag of", "is"
    });
    p5 = st_lit(s, p5, " @price@");
    if (auto m = first_full(p5, s.size())) return m->cap;

    auto p6 = st_item(s, st_start());
    p6 = st_lit(s, p6, " ");
    p6 = st_opt_lit(s, p6, "with a ");
    p6 = st_opt_any(s, p6, {"list ", "regular "});
    p6 = st_any(s, p6, {"price is @price@", "price of @price@"});
    if (auto m = first_full(p6, s.size())) return m->cap;

    return std::nullopt;
}

/* Returns optional<optional<string>>: outer = matched, inner = optional captured item. */
std::optional<std::optional<std::string>> match_os_target(std::string_view s, bool extended_rc) {
    auto finish = [&](const States &st) -> std::optional<std::optional<std::string>> {
        if (auto m = first_full(st, s.size())) {
            return m->has_cap ? std::optional<std::string>(m->cap) : std::optional<std::string>(std::nullopt);
        }
        return std::nullopt;
    };

    // 0
    {
        auto p = st_lit(s, st_start(), "how much ");
        p = st_any(s, p, {"will ", "would ", "do ", "should ", "must ", "does "});
        p = st_buyer(s, p);
        p = st_any(s, p, {" pay", " owe", " spend"});
        p = st_opt_any(s, p, {" at checkout", " in total"});
        auto with_item = st_item(s, st_any(s, p, {" for ", " on "}));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 1
    {
        auto p = st_any(s, st_start(), {"how much will ", "how much would ", "how much does ", "how much should "});
        p = st_item(s, p);
        p = st_lit(s, p, " cost");
        p = st_opt_any(s, p, {" me", " at checkout"});
        if (auto r = finish(p)) return r;
    }
    // 2
    {
        auto p = st_any(s, st_start(), {"what is ", "what's ", "what will be ", "what would be ",
                                        "calculate ", "give me ", "find "});
        p = st_opt_any(s, p, {"the ", "its "});
        p = st_price_query(s, p);
        auto with_item = st_item(s, st_any(s, p, {" of ", " for ", " on "}));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 3
    {
        auto p = st_any(s, st_start(), {"what will ", "what would ", "what should ", "what do ", "what does "});
        p = st_buyer(s, p);
        p = st_lit(s, p, " pay");
        auto with_item = st_item(s, st_lit(s, p, " for "));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 4
    {
        auto a = st_any(s, st_start(), {"what price will ", "what price would ", "what price do ", "what price should "});
        a = st_any(s, a, {"i pay", "we pay"});
        auto b = st_any(s, st_start(), {"how much am i ", "how much are we "});
        b = st_any(s, b, {"charged", "billed", "paying"});
        auto p = st_union(a, b);
        auto with_item = st_item(s, st_lit(s, p, " for "));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 5
    {
        auto p = st_any(s, st_start(), {"what ", "how much "});
        p = st_any(s, p, {"will ", "would ", "does "});
        p = st_item(s, p);
        p = st_any(s, p, {" cost", " sell for"});
        p = st_opt_any(s, p, {" me", " at checkout", " after the discount"});
        if (auto r = finish(p)) return r;
    }
    // 6
    {
        auto p = st_any(s, st_start(), {"how much is ", "how much for "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 7
    {
        auto p = st_any(s, st_start(), {"what is ", "what's "});
        p = st_any(s, p, {"my ", "our ", "the "});
        p = st_any(s, p, {"checkout ", "final ", "purchase ", "total "});
        p = st_any(s, p, {"price", "cost", "amount"});
        auto with_item = st_item(s, st_lit(s, p, " for "));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 8
    {
        auto p = st_any(s, st_start(), {"give ", "calculate ", "find "});
        p = st_opt_lit(s, p, "me ");
        p = st_opt_lit(s, p, "the ");
        p = st_opt_any(s, p, {"final ", "discounted ", "sale ", "purchase "});
        p = st_any(s, p, {"cost ", "price "});
        p = st_any(s, p, {"of ", "for "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    if (!extended_rc) return std::nullopt;
    // 9 (retail_context Q)
    {
        auto p = st_any(s, st_start(), {"what is ", "what's ", "calculate ", "give me ", "tell me "});
        p = st_opt_any(s, p, {"the ", "my ", "its "});
        p = st_any(s, p, {"checkout total", "final amount", "total", "purchase cost", "amount due", "price at checkout"});
        auto with_item = st_item(s, st_any(s, p, {" for ", " on ", " of "}));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 10
    {
        auto p = st_any(s, st_start(), {"how much do i ", "how much will i ", "how much would i "});
        p = st_any(s, p, {"pay ", "owe "});
        p = st_any(s, p, {"at the till", "at the register", "in the end"});
        auto with_item = st_item(s, st_lit(s, p, " for "));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 11
    {
        auto p = st_any(s, st_start(), {"what does ", "what would ", "what will "});
        p = st_item(s, p);
        p = st_lit(s, p, " cost");
        auto opt_after = st_any(s, st_opt_any(s, st_lit(s, p, " after "), {"the ", "this "}), {"sale", "discount"});
        p = st_union(st_union(st_lit(s, p, " at checkout"), opt_after), p);
        if (auto r = finish(p)) return r;
    }
    // 12
    {
        auto p = st_any(s, st_start(), {"what is ", "what's "});
        p = st_opt_any(s, p, {"the ", "my "});
        p = st_opt_any(s, p, {"checkout ", "sale ", "final "});
        p = st_lit(s, p, "price ");
        p = st_any(s, p, {"i ", "we "});
        p = st_any(s, p, {"pay for ", "owe for "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    return std::nullopt;
}

std::optional<std::optional<std::string>> match_os_offer(std::string_view s) {
    auto finish = [&](const States &st) -> std::optional<std::optional<std::string>> {
        if (auto m = first_full(st, s.size())) {
            return m->has_cap ? std::optional<std::string>(m->cap) : std::optional<std::string>(std::nullopt);
        }
        return std::nullopt;
    };
    // 0
    {
        auto a = st_any(s, st_seller(s, st_start()),
                        {" offers", " offer", " gives", " give", " advertises", " advertise",
                         " applies", " apply", " takes", " take"});
        auto b = st_any(s, st_start(), {"there is", "there's", "there will be"});
        auto c = st_any(s, st_start(), {"i get", "i receive", "we get", "we receive"});
        auto p = st_lit(s, st_union(st_union(a, b), c), " ");
        p = st_opt_any(s, p, {"a ", "an "});
        p = st_lit(s, p, "@rate@ ");
        p = st_any(s, p, {"discount", "reduction", "markdown", "rebate", "off"});
        auto with_item = st_item(s, st_any(s, p, {" on ", " for ", " to "}));
        if (auto r = finish(st_union(with_item, p))) return r;
    }
    // 1
    {
        auto p = st_opt_any(s, st_start(), {"a ", "an ", "the "});
        p = st_lit(s, p, "@rate@ ");
        p = st_any(s, p, {"discount ", "reduction ", "markdown ", "rebate "});
        p = st_any(s, p, {"is available on ", "is available for ", "is offered on ", "is offered for ",
                          "is valid on ", "is valid for ", "applies to ", "applies on ",
                          "covers ", "is for ", "is on ", "on ", "for "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 2
    {
        auto p = st_opt_any(s, st_start(), {"a ", "the "});
        p = st_any(s, p, {"coupon ", "voucher ", "sale ", "promotion ", "offer "});
        p = st_any(s, p, {"takes @rate@ off ", "gives @rate@ off ", "offers @rate@ off "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 3
    {
        auto p = st_item(s, st_start());
        p = st_any(s, p, {" gets ", " get ", " receives ", " receive ", " has ", " qualifies for "});
        p = st_opt_any(s, p, {"a ", "an "});
        p = st_any(s, p, {"@rate@ discount", "@rate@ reduction", "@rate@ markdown", "@rate@ rebate"});
        if (auto r = finish(p)) return r;
    }
    // 4
    {
        auto p = st_item(s, st_start());
        p = st_lit(s, p, " ");
        p = st_opt_any(s, p, {"is ", "are "});
        p = st_opt_any(s, p, {"on sale at ", "on sale for ", "on sale with a ", "on sale "});
        p = st_lit(s, p, "@rate@ off");
        if (auto r = finish(p)) return r;
    }
    // 5
    {
        auto p = st_item(s, st_start());
        p = st_lit(s, p, " ");
        p = st_opt_any(s, p, {"is ", "are "});
        p = st_any(s, p, {"discounted ", "marked down ", "reduced "});
        p = st_opt_lit(s, p, "by ");
        p = st_lit(s, p, "@rate@");
        if (auto r = finish(p)) return r;
    }
    // 6
    {
        auto p = st_any(s, st_start(), {"take @rate@ off ", "take @rate@ on ", "save @rate@ off ", "save @rate@ on "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 7
    {
        auto p = st_opt_any(s, st_start(), {"the ", "a "});
        p = st_any(s, p, {"offer ", "sale ", "promotion ", "store ", "shop "});
        p = st_any(s, p, {"is ", "advertises ", "offers ", "takes ", "gives "});
        p = st_lit(s, p, "@rate@ off ");
        p = st_opt_lit(s, p, "on ");
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 8
    {
        auto p = st_opt_lit(s, st_start(), "only ");
        p = st_item(s, p);
        p = st_any(s, p, {" qualifies for ", " qualify for "});
        p = st_opt_any(s, p, {"the ", "a "});
        p = st_any(s, p, {"@rate@ discount", "@rate@ offer"});
        if (auto r = finish(p)) return r;
    }
    // 9
    {
        auto p = st_opt_any(s, st_start(), {"the ", "a "});
        p = st_any(s, p, {"@rate@ discount ", "@rate@ offer ", "@rate@ promotion "});
        p = st_any(s, p, {"is valid only on ", "is valid only for ", "is available only on ",
                          "is available only for ", "is limited to ", "applies only to ",
                          "is only for ", "is for ", "covers only "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 10
    {
        auto p = st_opt_any(s, st_start(), {"a ", "the "});
        p = st_any(s, p, {"store discounts ", "shop discounts ", "retailer discounts ", "seller discounts "});
        p = st_item(s, p);
        p = st_lit(s, p, " by @rate@");
        if (auto r = finish(p)) return r;
    }
    // 11
    {
        auto p = st_opt_lit(s, st_start(), "the ");
        p = st_any(s, p, {"coupon ", "voucher ", "promotion ", "advertisement ", "discount "});
        p = st_any(s, p, {"gives ", "offers ", "promises "});
        p = st_opt_lit(s, p, "a ");
        p = st_any(s, p, {"@rate@ discount on ", "@rate@ reduction on ", "@rate@ reduction for ", "@rate@ off "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    // 12
    {
        auto p = st_any(s, st_start(), {"@rate@ off ", "@rate@ discount for ", "@rate@ discount on "});
        p = st_item(s, p);
        if (auto r = finish(p)) return r;
    }
    return std::nullopt;
}

std::optional<std::string> match_os_excluded(std::string_view s) {
    {
        auto p = st_item(s, st_start());
        p = st_any(s, p, {" is ", " are "});
        p = st_opt_lit(s, p, "explicitly ");
        p = st_any(s, p, {"excluded", "exempt"});
        auto with_sale = st_sale(s, st_lit(s, p, " from "));
        if (auto m = first_full(st_union(with_sale, p), s.size())) return m->cap;
    }
    {
        auto p = st_item(s, st_start());
        p = st_any(s, p, {" is ", " are "});
        p = st_any(s, p, {"not included", "ineligible", "not eligible"});
        auto with_sale = st_sale(s, st_any(s, p, {" in ", " for "}));
        if (auto m = first_full(st_union(with_sale, p), s.size())) return m->cap;
    }
    {
        auto p = st_sale(s, st_start());
        p = st_any(s, p, {" excludes ", " does not include ", " does not cover ",
                          " does not apply to ", " doesn't apply to "});
        p = st_item(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_item(s, st_start());
        p = st_any(s, p, {" does not ", " doesn't "});
        p = st_any(s, p, {"qualify for this offer", "qualify for the discount", "qualify"});
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_item(s, st_start());
        p = st_any(s, p, {" is ", " are "});
        p = st_opt_lit(s, p, "on ");
        p = st_opt_lit(s, p, "the ");
        p = st_any(s, p, {"exclusion list", "exceptions list"});
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    return std::nullopt;
}

std::optional<std::string> match_os_included(std::string_view s) {
    {
        auto p = st_item(s, st_start());
        p = st_any(s, p, {" is ", " are "});
        p = st_opt_lit(s, p, "explicitly ");
        p = st_any(s, p, {"included", "eligible"});
        auto with_sale = st_sale(s, st_any(s, p, {" in ", " for "}));
        if (auto m = first_full(st_union(with_sale, p), s.size())) return m->cap;
    }
    {
        auto p = st_sale(s, st_start());
        p = st_lit(s, p, " ");
        p = st_opt_any(s, p, {"specifically ", "explicitly "});
        p = st_any(s, p, {"includes ", "covers "});
        p = st_item(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    return std::nullopt;
}

std::optional<std::string> match_os_requires(std::string_view s) {
    {
        auto p = st_token(s, st_start());
        p = st_any(s, p, {" is required", " is needed", " must be used", " must be shown", " must be presented"});
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_sale(s, st_start());
        p = st_any(s, p, {" requires ", " require ", " needs ", " need "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_any(s, st_start(), {"customers ", "buyers ", "shoppers "});
        p = st_any(s, p, {"must ", "need to "});
        p = st_any(s, p, {"have ", "show ", "present ", "hold "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_any(s, st_start(), {"i ", "we ", "you "});
        p = st_any(s, p, {"must ", "need to "});
        p = st_any(s, p, {"have ", "show ", "present ", "hold "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_opt_lit(s, st_start(), "only ");
        p = st_token(s, p);
        p = st_any(s, p, {" holders qualify", " holders are eligible"});
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_opt_lit(s, st_start(), "only ");
        auto a = st_lit(s, p, "with ");
        auto b = st_any(s, p, {"if i ", "if we ", "if you "});
        b = st_any(s, b, {"have ", "show ", "present ", "hold "});
        auto c = st_any(s, p, {"for shoppers with ", "for customers with "});
        auto q = st_token(s, st_union(st_union(a, b), c));
        if (auto m = first_full(q, s.size())) return m->cap;
    }
    return std::nullopt;
}

std::optional<std::string> match_os_held(std::string_view s) {
    {
        auto p = st_token(s, st_lit(s, st_start(), "my "));
        p = st_any(s, p, {" is valid", " is present", " is available"});
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_buyer(s, st_start());
        p = st_lit(s, p, " ");
        p = st_opt_lit(s, p, "already ");
        p = st_any(s, p, {"have ", "has ", "hold ", "holds ", "possess ", "possesses ",
                          "present ", "presents ", "show ", "shows ", "brought "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    return std::nullopt;
}

std::optional<std::string> match_os_absent(std::string_view s) {
    {
        auto p = st_buyer(s, st_start());
        p = st_any(s, p, {" do not ", " does not ", " don't ", " doesn't ", " cannot ", " can't "});
        p = st_any(s, p, {"have ", "hold ", "show ", "present ", "use "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_buyer(s, st_start());
        p = st_any(s, p, {" have no ", " has no "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_buyer(s, st_start());
        p = st_any(s, p, {" lack ", " lacks ", " forgot "});
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    {
        auto p = st_buyer(s, st_start());
        p = st_any(s, p, {" am ", " are ", " is "});
        p = st_opt_lit(s, p, "shopping ");
        p = st_lit(s, p, "without ");
        p = st_token(s, p);
        if (auto m = first_full(p, s.size())) return m->cap;
    }
    return std::nullopt;
}

/* Helpers for separate_clauses & split_assertions */
bool starts_with_any(std::string_view s, std::initializer_list<std::string_view> alts) {
    for (auto a : alts) if (starts_with(s, a)) return true;
    return false;
}

std::string sub_and_rate_it(std::string_view text) {
    // \s+and\s+(?=(?:is |gets? |receives? |qualifies? for )(?:a |an )?(?:@rate@|discounted by @rate@)) -> ". it "
    std::string out;
    out.reserve(text.size() + 8);
    size_t i = 0;
    while (i < text.size()) {
        if (is_ascii_space(text[i])) {
            size_t p = i;
            while (p < text.size() && is_ascii_space(text[p])) ++p;
            if (starts_with(text.substr(p), "and") && p + 3 < text.size() && is_ascii_space(text[p + 3])) {
                size_t q = p + 3;
                while (q < text.size() && is_ascii_space(text[q])) ++q;
                std::string_view rem = text.substr(q);
                bool ok = false;
                for (std::string_view v : {"is ", "gets ", "get ", "receives ", "receive ", "qualifies for ", "qualify for "}) {
                    if (starts_with(rem, v)) {
                        std::string_view r2 = rem.substr(v.size());
                        if (starts_with(r2, "a ")) r2.remove_prefix(2);
                        else if (starts_with(r2, "an ")) r2.remove_prefix(3);
                        if (starts_with(r2, "@rate@") || starts_with(r2, "discounted by @rate@")) {
                            ok = true;
                            break;
                        }
                    }
                }
                if (ok) {
                    out += ". it ";
                    i = q;
                    continue;
                }
            }
        }
        out.push_back(text[i++]);
    }
    return out;
}

std::string sub_with_rate_discount(std::string_view text) {
    // \s+with (?:a |an )?@rate@ (?:discount|reduction) (?:on|for)  -> ". a @rate@ discount on "
    std::string out;
    out.reserve(text.size() + 8);
    size_t i = 0;
    while (i < text.size()) {
        if (is_ascii_space(text[i])) {
            size_t p = i;
            while (p < text.size() && is_ascii_space(text[p])) ++p;
            if (starts_with(text.substr(p), "with ")) {
                size_t q = p + 5;
                if (starts_with(text.substr(q), "a ")) q += 2;
                else if (starts_with(text.substr(q), "an ")) q += 3;
                if (starts_with(text.substr(q), "@rate@ ")) {
                    q += 7;
                    bool matched = false;
                    for (std::string_view kw : {"discount on ", "discount for ", "reduction on ", "reduction for "}) {
                        if (starts_with(text.substr(q), kw)) {
                            out += ". a @rate@ discount on ";
                            i = q + kw.size();
                            matched = true;
                            break;
                        }
                    }
                    if (matched) continue;
                }
            }
        }
        out.push_back(text[i++]);
    }
    return out;
}

std::vector<std::string> os_separate_clauses(std::string text) {
    // 1. ,?\s+(?:but|and)\s+(?=(?:the |a |an |that |this |i |we |it |there )) -> ". "
    {
        std::string out;
        out.reserve(text.size());
        size_t i = 0;
        while (i < text.size()) {
            size_t p = i;
            if (text[p] == ',') ++p;
            size_t ws1 = p;
            while (p < text.size() && is_ascii_space(text[p])) ++p;
            bool matched = false;
            if (p > ws1) {
                for (std::string_view kw : {"but", "and"}) {
                    if (starts_with(std::string_view(text).substr(p), kw)) {
                        size_t q = p + kw.size();
                        size_t ws2 = q;
                        while (q < text.size() && is_ascii_space(text[q])) ++q;
                        if (q > ws2 && starts_with_any(std::string_view(text).substr(q),
                                                       {"the ", "a ", "an ", "that ", "this ", "i ", "we ", "it ", "there "})) {
                            out += ". ";
                            i = q;
                            matched = true;
                            break;
                        }
                    }
                }
            }
            if (!matched) out.push_back(text[i++]);
        }
        text = std::move(out);
    }
    // 2. ,\s*(?=(?:the |a |an |that |this |i |we |it |there |how |what )) -> ". "
    {
        std::string out;
        out.reserve(text.size());
        size_t i = 0;
        while (i < text.size()) {
            if (text[i] == ',') {
                size_t q = i + 1;
                while (q < text.size() && is_ascii_space(text[q])) ++q;
                if (starts_with_any(std::string_view(text).substr(q),
                                    {"the ", "a ", "an ", "that ", "this ", "i ", "we ", "it ", "there ", "how ", "what "})) {
                    out += ". ";
                    i = q;
                    continue;
                }
            }
            out.push_back(text[i++]);
        }
        text = std::move(out);
    }
    text = sub_and_rate_it(text);
    text = sub_with_rate_discount(text);

    std::vector<std::string> pieces;
    size_t start = 0;
    for (size_t i = 0; i <= text.size(); ++i) {
        if (i == text.size() || text[i] == '.' || text[i] == ';' || text[i] == '!') {
            std::string piece = strip_chars(std::string_view(text).substr(start, i - start), " ,");
            if (!piece.empty()) pieces.push_back(std::move(piece));
            start = i + 1;
        }
    }

    std::vector<std::string> out;
    for (const auto &piece : pieces) {
        // (.*?)\s+(?:only )?(if (?:i|we|you) (?:have|present|show|hold) .+|with (?:a |the )?(?:voucher|coupon|code|card|membership))
        bool split_done = false;
        for (size_t i = 1; i < piece.size(); ++i) {
            if (!is_ascii_space(piece[i])) continue;
            size_t q = i;
            while (q < piece.size() && is_ascii_space(piece[q])) ++q;
            if (starts_with(std::string_view(piece).substr(q), "only ")) q += 5;
            std::string_view tail = std::string_view(piece).substr(q);
            bool ok = false;
            for (std::string_view pfx : {"if i have ", "if i present ", "if i show ", "if i hold ",
                                         "if we have ", "if we present ", "if we show ", "if we hold ",
                                         "if you have ", "if you present ", "if you show ", "if you hold "}) {
                if (starts_with(tail, pfx) && tail.size() > pfx.size()) {
                    ok = true;
                    break;
                }
            }
            if (!ok && starts_with(tail, "with ")) {
                std::string_view t2 = tail.substr(5);
                if (starts_with(t2, "a ")) t2.remove_prefix(2);
                else if (starts_with(t2, "the ")) t2.remove_prefix(4);
                if (t2 == "voucher" || t2 == "coupon" || t2 == "code" || t2 == "card" || t2 == "membership") {
                    ok = true;
                }
            }
            if (ok) {
                out.push_back(piece.substr(0, i));
                out.emplace_back(tail);
                split_done = true;
                break;
            }
        }
        if (!split_done) out.push_back(piece);
    }
    return out;
}

json offer_scope_scene(std::string_view prompt) {
    auto sl = public_binding_slots(prompt);
    std::string unit = sl.bindings.at("unit").get<std::string>();
    if ((unit != "dollars" && unit != "euros") || utf8_length(prompt) > 1000 ||
        prompt.find('@') != std::string_view::npos) {
        throw ValueError("The retail scope requires one price and one rate");
    }
    std::string text = collapse_ws(replace_all(ascii_tolower(prompt), "\xe2\x80\x99", "'"));
    if (std::count(text.begin(), text.end(), '?') != 1 || text.empty() || text.back() != '?') {
        throw ValueError("Expected one complete price question");
    }
    auto [t1, n_price] = subn_money_placeholder(text);
    auto [t2, n_rate] = subn_rate_placeholder(t1);
    if (n_price != 1 || n_rate != 1) {
        throw ValueError("Could not identify unique price and rate expressions");
    }
    auto pieces = os_separate_clauses(t2.substr(0, t2.size() - 1));
    if (pieces.empty()) throw ValueError("Empty request");
    std::string q_piece = std::move(pieces.back());
    pieces.pop_back();
    auto query = match_os_target(q_piece, false);
    if (!query) throw ValueError("The entire requested price or item could not be bound");

    std::vector<std::string> entities;
    std::vector<std::optional<std::string>> offers;
    std::vector<std::pair<std::string, std::string>> inclusions;
    std::vector<std::pair<std::string, std::string>> credentials;

    for (const auto &piece : pieces) {
        if (auto m = match_os_price(piece)) {
            entities.push_back(os_noun(*m));
        } else if (auto m = match_os_offer(piece)) {
            offers.push_back(*m);
        } else if (auto m = match_os_excluded(piece)) {
            inclusions.emplace_back("excluded", *m);
        } else if (auto m = match_os_included(piece)) {
            inclusions.emplace_back("included", *m);
        } else if (auto m = match_os_requires(piece)) {
            credentials.emplace_back("requires", *m);
        } else if (auto m = match_os_held(piece)) {
            credentials.emplace_back("held", *m);
        } else if (auto m = match_os_absent(piece)) {
            credentials.emplace_back("absent", *m);
        } else {
            throw ValueError("Unbound assertion: " + piece);
        }
    }
    if (entities.size() != 1 || offers.size() != 1) {
        throw ValueError("Expected one explicitly priced item and one discount event");
    }
    const std::string &priced = entities[0];
    std::string target = os_resolve_item(*query, priced);
    if (target != priced) {
        throw ValueError("Question names an item whose base price was not supplied");
    }
    if (!offers[0]) {
        throw ValueError("The offer does not identify its target item");
    }
    std::string offer_text = *offers[0];
    if (starts_with(offer_text, "all ") || starts_with(offer_text, "every ")) {
        offer_text = offer_text.substr(offer_text.find(' ') + 1);
        if (offer_text == "items" || offer_text == "products" || offer_text == "merchandise" ||
            offer_text == "item" || offer_text == "product") {
            throw ValueError("Unresolved universal offer scope");
        }
    }
    std::string offer = os_resolve_item(offer_text, priced);
    std::set<std::pair<std::string, std::string>> inc_set;
    for (const auto &[st, it] : inclusions) {
        inc_set.emplace(st, os_resolve_item(it, priced));
    }
    if (inc_set.size() > 1 || (!inc_set.empty() && inc_set.begin()->second != priced)) {
        throw ValueError("Conflicting or unrelated exception");
    }
    std::string inclusion = inc_set.empty() ? "neutral" : inc_set.begin()->first;

    std::set<std::pair<std::string, std::string>> cred_set(credentials.begin(), credentials.end());
    std::set<std::string> names, states;
    for (const auto &[st, nm] : cred_set) {
        states.insert(st);
        names.insert(nm);
    }
    if (names.size() > 1 ||
        (!states.empty() && (!states.count("requires") || (states.count("held") && states.count("absent"))))) {
        throw ValueError("Conflicting or unbound credential");
    }
    std::string condition = names.empty() ? "none"
                          : states.count("held") ? "held"
                          : states.count("absent") ? "absent"
                          : "unknown";
    json links = json::array({
        {{"source", "base_price"}, {"relation", "prices"}, {"target", priced}},
        {{"source", "discount_rate"}, {"relation", "advertised_for"}, {"target", offer}},
        {{"source", "question"}, {"relation", "requests_price_of"}, {"target", target}},
    });
    if (!inc_set.empty()) {
        links.push_back({{"source", "discount_rate"}, {"relation", inclusion}, {"target", priced}});
    }
    if (!names.empty()) {
        const std::string &cred = *names.begin();
        std::string buyer_rel = (condition == "held") ? "possesses"
                              : (condition == "absent") ? "lacks"
                              : "possession_unknown";
        links.push_back({{"source", "discount_rate"}, {"relation", "requires"}, {"target", cred}});
        links.push_back({{"source", "buyer"}, {"relation", buyer_rel}, {"target", cred}});
    }
    json bindings = sl.bindings;
    bindings["operation"] = "remaining";
    return json{
        {"priced_item", priced},
        {"offer_item", offer},
        {"bindings", std::move(bindings)},
        {"signature", json::array({offer == priced ? "same_item" : "other_item", inclusion, condition})},
        {"relations", std::move(links)},
    };
}

uint8_t encode_scope_key(const std::array<std::string, 3> &sig) {
    int a = -1, b = -1, c = -1;
    for (int i = 0; i < 2; ++i) if (sig[0] == kScopeAxis0[i]) a = i;
    for (int i = 0; i < 3; ++i) if (sig[1] == kScopeAxis1[i]) b = i;
    for (int i = 0; i < 4; ++i) if (sig[2] == kScopeAxis2[i]) c = i;
    if (a < 0 || b < 0 || c < 0) throw ValueError("Invalid scope signature");
    return static_cast<uint8_t>((a * 3 + b) * 4 + c);
}

std::array<std::string, 3> decode_scope_key(uint8_t k) {
    if (k >= 24) throw ValueError("Scope state out of range");
    int a = k / 12;
    int r = k % 12;
    int b = r / 4;
    int c = r % 4;
    return {kScopeAxis0[a], kScopeAxis1[b], kScopeAxis2[c]};
}

uint8_t encode_label(std::string_view lbl) {
    for (uint8_t i = 0; i < 3; ++i) if (lbl == kScopeLabels[i]) return i;
    throw ValueError("Invalid scope label");
}

struct ScopeRuleKey {
    std::array<std::string, 3> sig;
    std::string label;
    bool operator<(const ScopeRuleKey &o) const {
        if (sig != o.sig) return sig < o.sig;
        return label < o.label;
    }
    bool operator==(const ScopeRuleKey &o) const { return sig == o.sig && label == o.label; }
};

class ScopeModel {
public:
    std::map<ScopeRuleKey, std::set<std::string>> rules;

    static json qualify_receipt(std::string_view prompt, const json &native,
                                const json &expected_applies, const json &expected_price) {
        if (!native.is_object() ||
            native.value("route", "") != "inkling" ||
            native.value("finish_reason", "") != "eos" ||
            !native.contains("id") || !native["id"].is_string() || native["id"].get<std::string>().empty() ||
            !native.contains("prompt_rows") || !native["prompt_rows"].is_number_integer() ||
            native["prompt_rows"].get<int64_t>() <= 0 ||
            native.value("prompt", std::string(prompt)) != prompt) {
            throw ValueError("A completed independent native response is required");
        }
        std::string content = trim_ws(native.value("answer", ""));
        if (starts_with(content, "```") && ends_with(content, "```") && content.size() >= 6) {
            size_t body_start = 3;
            if (iequals_ascii(std::string_view(content).substr(body_start, 4), "json")) body_start += 4;
            while (body_start < content.size() - 3 && is_ascii_space(content[body_start])) ++body_start;
            size_t body_end = content.size() - 3;
            while (body_end > body_start && is_ascii_space(content[body_end - 1])) --body_end;
            content = content.substr(body_start, body_end - body_start);
        }
        json record;
        std::string applies;
        json raw;
        try {
            record = json::parse(content);
            if (!record.is_object() || !record.contains("applies") || !record["applies"].is_string() ||
                !record.contains("price")) {
                throw ValueError("bad");
            }
            applies = ascii_tolower(trim_ws(record["applies"].get<std::string>()));
            raw = record["price"];
        } catch (...) {
            throw ValueError("Teacher did not produce a structured scope decision");
        }
        json parsed = offer_scope_scene(prompt);
        std::string low_prompt = ascii_tolower(prompt);
        for (const char *key : {"priced_item", "offer_item"}) {
            if (!record.contains(key) || !record[key].is_string()) {
                throw ValueError(std::string("Teacher ") + key + " does not match its grounded source mention");
            }
            std::string txt = record[key].get<std::string>();
            std::string low_txt = ascii_tolower(trim_ws(txt));
            if (os_noun(txt) != parsed.at(key).get<std::string>() ||
                low_prompt.find(low_txt) == std::string::npos) {
                throw ValueError(std::string("Teacher ") + key + " does not match its grounded source mention");
            }
        }
        std::string gold;
        if (expected_applies.is_boolean()) gold = expected_applies.get<bool>() ? "yes" : "no";
        else if (expected_applies.is_null()) gold = "unknown";
        else if (expected_applies.is_string()) gold = expected_applies.get<std::string>();
        if ((applies != "yes" && applies != "no" && applies != "unknown") || applies != gold) {
            throw ValueError("Teacher applicability does not match independent scene label");
        }
        json price_val = nullptr;
        if (applies == "unknown") {
            bool raw_unk = raw.is_null() || (raw.is_string() && (raw == "unknown" || raw == "Unknown"));
            if (!expected_price.is_null() || !raw_unk) {
                throw ValueError("Unknown applicability requires an unresolved price");
            }
        } else {
            const auto &b = parsed["bindings"];
            BigRat base = BigRat::parse(b["base"].get<std::string>());
            BigRat rate = BigRat::parse(b["rate"].get<std::string>());
            BigRat value = (applies == "yes") ? (base * (BigRat(1) - rate / BigRat(100))) : base;
            BigRat stated, reference;
            try {
                std::string raw_s = raw.is_string() ? raw.get<std::string>() : raw.dump();
                raw_s = replace_all(trim_ws(raw_s), ",", "");
                std::string exp_s = expected_price.is_string() ? expected_price.get<std::string>()
                                                               : expected_price.dump();
                stated = BigRat::parse(raw_s);
                reference = BigRat::parse(exp_s);
            } catch (...) {
                throw ValueError("Teacher or independent price is not numeric");
            }
            if (value != stated || reference != value) {
                throw ValueError("Teacher price disagrees with independent price or bound graph arithmetic");
            }
            price_val = value.display();
        }
        json out = parsed;
        out["applies"] = applies;
        out["price"] = price_val;
        out["teacher_id"] = native["id"];
        out["prompt_sha256"] = sha256_hex(prompt);
        out["answer_sha256"] = sha256_hex(content);
        return out;
    }

    size_t learn_family(const json &receipts) {
        if (!receipts.is_array() || receipts.empty()) {
            throw ValueError("Empty counterfactual family");
        }
        std::set<std::string> tids;
        std::set<std::tuple<std::string, std::string, std::string, std::string>> fixed;
        std::set<std::string> labels;
        for (const auto &r : receipts) {
            tids.insert(r.at("teacher_id").get<std::string>());
            const auto &b = r.at("bindings");
            fixed.emplace(b.at("base").get<std::string>(), b.at("rate").get<std::string>(),
                          b.at("unit").get<std::string>(), r.at("priced_item").get<std::string>());
            labels.insert(r.at("applies").get<std::string>());
        }
        if (tids.size() != receipts.size()) {
            throw ValueError("Counterfactual observations must be separate teacher calls");
        }
        if (fixed.size() != 1) {
            throw ValueError("Counterfactuals must preserve priced item, starting amount and rate");
        }
        if (labels.size() < 2 || !labels.count("yes")) {
            throw ValueError("No measured positive/negative contrast");
        }
        std::vector<size_t> supported;
        for (size_t i = 0; i < receipts.size(); ++i) {
            const auto &r = receipts[i];
            const auto &rsig = r.at("signature");
            std::string rap = r.at("applies").get<std::string>();
            bool has_contrast = false;
            for (size_t j = 0; j < receipts.size(); ++j) {
                const auto &s = receipts[j];
                if (rap == s.at("applies").get<std::string>()) continue;
                const auto &ssig = s.at("signature");
                int diff = 0;
                for (size_t k = 0; k < 3; ++k) if (rsig[k] != ssig[k]) ++diff;
                if (diff == 1) { has_contrast = true; break; }
            }
            if (has_contrast) supported.push_back(i);
        }
        for (size_t idx : supported) {
            const auto &r = receipts[idx];
            const auto &rsig = r.at("signature");
            ScopeRuleKey key{
                {rsig[0].get<std::string>(), rsig[1].get<std::string>(), rsig[2].get<std::string>()},
                r.at("applies").get<std::string>(),
            };
            rules[key].insert(r.at("prompt_sha256").get<std::string>());
        }
        return supported.size();
    }

    json predict(std::string_view prompt) const {
        json parsed;
        try {
            parsed = offer_scope_scene(prompt);
        } catch (const ValueError &exc) {
            return json{
                {"serve", false},
                {"bindings", nullptr},
                {"signature", nullptr},
                {"relations", json::array()},
                {"applies", nullptr},
                {"reason", exc.what()},
            };
        }
        std::array<std::string, 3> sig = {
            parsed["signature"][0].get<std::string>(),
            parsed["signature"][1].get<std::string>(),
            parsed["signature"][2].get<std::string>(),
        };
        std::set<std::string> labels;
        for (const auto &[k, _] : rules) {
            if (k.sig == sig) labels.insert(k.label);
        }
        json label = nullptr;
        std::string reason;
        if (labels.empty()) {
            reason = "No validated teaching contrast for these relationships";
        } else if (labels.size() > 1) {
            reason = "Contradictory teacher evidence for these relationships";
        } else {
            std::string l = *labels.begin();
            label = l;
            if (l == "yes") reason = "Verified offer applies to the priced item under the observed conditions";
            else if (l == "no") reason = "Learned relationship indicates the discount does not apply";
            else reason = "Learned relationship leaves applicability unresolved";
        }
        bool serve = (label.is_string() && label == "yes");
        json out = parsed;
        out["serve"] = serve;
        out["applies"] = label;
        out["reason"] = reason;
        out["bindings"] = serve ? parsed["bindings"] : json(nullptr);
        return out;
    }

    Bytes pack() const {
        Bytes body;
        body.insert(body.end(), {'A', 'O', 'S', 'C', 0x01});
        // Collect records in sorted (sig, label) then sorted source order
        std::vector<std::array<uint8_t, 34>> recs;
        for (const auto &[key, sources] : rules) {
            uint8_t sk = encode_scope_key(key.sig);
            uint8_t lk = encode_label(key.label);
            for (const auto &src_hex : sources) {
                Digest d{};
                if (!from_hex32(src_hex, d)) throw ValueError("Invalid source digest hex");
                std::array<uint8_t, 34> row{};
                row[0] = sk;
                row[1] = lk;
                std::memcpy(row.data() + 2, d.data(), 32);
                recs.push_back(row);
            }
        }
        uint16_t count = static_cast<uint16_t>(recs.size());
        body.push_back(static_cast<uint8_t>(count & 0xFF));
        body.push_back(static_cast<uint8_t>((count >> 8) & 0xFF));
        for (const auto &r : recs) body.insert(body.end(), r.begin(), r.end());
        uint32_t crc = crc32_bytes(body.data(), body.size());
        for (int s = 0; s < 32; s += 8) body.push_back(static_cast<uint8_t>((crc >> s) & 0xFF));
        return body;
    }

    static ScopeModel unpack(const uint8_t *payload, size_t len) {
        if (len < 11 || std::memcmp(payload, "AOSC\x01", 5) != 0) {
            throw ValueError("Invalid scope checkpoint");
        }
        uint16_t count = static_cast<uint16_t>(payload[5]) | (static_cast<uint16_t>(payload[6]) << 8);
        if (len != 11 + 34ULL * count) {
            throw ValueError("Invalid scope checkpoint");
        }
        uint32_t expected_crc = static_cast<uint32_t>(payload[len - 4]) |
                                (static_cast<uint32_t>(payload[len - 3]) << 8) |
                                (static_cast<uint32_t>(payload[len - 2]) << 16) |
                                (static_cast<uint32_t>(payload[len - 1]) << 24);
        if (crc32_bytes(payload, len - 4) != expected_crc) {
            throw ValueError("Invalid scope checkpoint");
        }
        ScopeModel model;
        for (size_t pos = 7; pos < len - 4; pos += 34) {
            uint8_t sk = payload[pos];
            uint8_t lk = payload[pos + 1];
            if (lk >= 3) throw ValueError("Invalid scope label");
            ScopeRuleKey key{decode_scope_key(sk), kScopeLabels[lk]};
            model.rules[key].insert(to_hex(payload + pos + 2, 32));
        }
        return model;
    }

    static ScopeModel load(const fs::path &path) {
        Bytes payload = read_file_bytes(path);
        return unpack(payload.data(), payload.size());
    }

    void dump(const fs::path &path) {
        ensure_dir_synced(path.parent_path());
        FileLock lock(path.parent_path() / (path.filename().string() + ".lock"));
        std::error_code ec;
        if (fs::exists(path, ec)) {
            ScopeModel other = load(path);
            for (const auto &[k, srcs] : other.rules) {
                rules[k].insert(srcs.begin(), srcs.end());
            }
        }
        Bytes packed = pack();
        atomic_write_bytes(path, packed.data(), packed.size());
    }
};

/* ============================================================================
 * Retail Context (moc_retail_context.py)
 * ============================================================================ */

constexpr std::array<const char *, 4> kRcKeys = {"all", "member", "other", "unspecified"};
constexpr std::array<const char *, 4> kRcExclusions = {"neutral", "other", "target", "unresolved"};

const std::unordered_map<std::string, int> &rc_categories() {
    static const std::unordered_map<std::string, int> k = [] {
        static constexpr const char *kProducts =
            "apron,smock; backpack,rucksack; basket; beaker; belt; blanket,throw; blender; bowl; bracelet; "
            "brush; bucket,pail; cabinet; camera; candle; cap,hat,beanie; charger; clock; coat,jacket; colander; "
            "curtain; cushion,pillow; desk; doll; drill; dress; duffel,duffle; easel; eraser; fan; fork; "
            "frame; frying-pan,skillet,pan; glove,mitten; grinder; hammer; headphones,headset; iron; "
            "jar; jug,pitcher; kettle; keyboard; knife; ladle; lamp,lantern,light; laptop,computer; "
            "lid; marker,pen; mat,rug; mirror; mixer; monitor,screen; mug,cup; napkin; notebook,pad; "
            "oven,range; paper; pencil; plate,dish; planter,pot; printer; radio; ruler; sander; "
            "sandals,shoe,sneaker,boot; saucepan; scarf; shelf; shirt,blouse; skirt; soap; sock; "
            "speaker; spatula; spoon; stapler; stool,chair; suitcase; sweater,jumper; table; "
            "tablet; tape; teapot; thermometer; thermos,flask,bottle; toaster; towel; tray; tripod; "
            "trousers,pants; umbrella; vase; wallet,purse; watch; whisk; wrench,spanner";
        std::unordered_map<std::string, int> m;
        int group_id = 0;
        std::string_view sv(kProducts);
        size_t start = 0;
        for (size_t i = 0; i <= sv.size(); ++i) {
            if (i == sv.size() || sv[i] == ';') {
                std::string_view grp = sv.substr(start, i - start);
                size_t gstart = 0;
                for (size_t j = 0; j <= grp.size(); ++j) {
                    if (j == grp.size() || grp[j] == ',') {
                        std::string nm = trim_ws(grp.substr(gstart, j - gstart));
                        if (!nm.empty()) m[nm] = group_id;
                        gstart = j + 1;
                    }
                }
                ++group_id;
                start = i + 1;
            }
        }
        return m;
    }();
    return k;
}

const std::unordered_set<std::string> &rc_stop_words() {
    static const std::unordered_set<std::string> k = [] {
        std::unordered_set<std::string> s;
        for (const auto &w : split_ws(
                 "unless until except excluding aside apart besides presenting showing buying checkout "
                 "eligible included includes exempt any other both neither either without includes covers cover "
                 "require requires required available qualifying selected participating someone selected members "
                 "exclusions eligible ineligible only purchase valid everything anything however excludes subject "
                 "could might currently allegedly claimed if must while provided outside otherwise never when "
                 "under over after before than most certain and discount voucher condition regular during "
                 "who whose paying bringing carrying receiving that presenting giving only then has can all "
                 "minus plus applies storewide sale promotion storewide clearance every including")) {
            s.insert(w);
        }
        return s;
    }();
    return k;
}

std::string rc_item(std::string_view raw) {
    std::string trimmed = trim_ws(raw);
    std::string name = os_noun(trimmed);
    auto words = split_ws(name);
    if (!words.empty() && words.back() == "thermo" && ends_with(trimmed, "thermos")) {
        name += "s";
    }
    auto check_words = split_ws(replace_all(name, "-", " "));
    for (const auto &w : check_words) {
        if (rc_stop_words().count(w)) throw ValueError("The item contains an unbound modifier or condition");
    }
    if (name == "it" || name == "they" || name == "them" || name == "me" || name == "you") {
        throw ValueError("The item contains an unbound modifier or condition");
    }
    return name;
}

std::vector<std::string> rc_item_list(std::string_view raw) {
    std::string s = trim_ws(raw);
    if (starts_with(s, "only ")) s = s.substr(5);
    else if (starts_with(s, "both ")) s = s.substr(5);
    if (ends_with(s, " only")) s = s.substr(0, s.size() - 5);
    else if (ends_with(s, " alone")) s = s.substr(0, s.size() - 6);

    // Split by \s*,\s*(?:and )?|\s+and\s+
    std::vector<std::string> out;
    size_t seg = 0, i = 0;
    while (i < s.size()) {
        size_t p = i;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        size_t match_end = std::string_view::npos;
        if (p < s.size() && s[p] == ',') {
            size_t q = p + 1;
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            if (starts_with(std::string_view(s).substr(q), "and ")) q += 4;
            match_end = q;
        } else if (p > i && starts_with(std::string_view(s).substr(p), "and") &&
                   p + 3 < s.size() && is_ascii_space(s[p + 3])) {
            size_t q = p + 3;
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            match_end = q;
        }
        if (match_end != std::string_view::npos) {
            out.push_back(rc_item(std::string_view(s).substr(seg, i - seg)));
            seg = match_end;
            i = match_end;
        } else {
            ++i;
        }
    }
    out.push_back(rc_item(std::string_view(s).substr(seg)));
    return out;
}

bool rc_known_disjoint(std::string_view a, std::string_view b) {
    auto wa = split_ws(a);
    auto wb = split_ws(b);
    if (wa.empty() || wb.empty()) return false;
    std::unordered_set<std::string> sa(wa.begin(), wa.end());
    for (const auto &w : wb) if (sa.count(w)) return false;
    const auto &cats = rc_categories();
    auto ia = cats.find(wa.back());
    auto ib = cats.find(wb.back());
    return ia != cats.end() && ib != cats.end() && ia->second != ib->second;
}

struct RcFacts {
    std::vector<std::string> prices;
    bool all_items = false;
    std::vector<std::string> includes;
    std::vector<std::string> excludes;
    std::vector<std::set<std::string>> closed;
    std::vector<std::pair<std::string, std::string>> credentials;

    void add_names(std::string_view text, std::string_view relation) {
        auto vals = rc_item_list(text);
        auto &dest = (relation == "excluded") ? excludes : includes;
        dest.insert(dest.end(), vals.begin(), vals.end());
        if (relation == "only") {
            closed.emplace_back(vals.begin(), vals.end());
        }
    }
};

/* Phrase combinators for moc_retail_context.py */
States st_rc_universal(std::string_view s, const States &in) {
    auto p = st_any(s, in, {"everything", "all items", "all products", "all merchandise", "all purchases",
                            "every item", "every product"});
    auto loc = st_any(s, st_any(s, st_any(s, p, {" in ", " at "}), {"the ", "this ", "our "}), {"shop", "store"});
    return st_union(loc, p);
}

States st_rc_sale(std::string_view s, const States &in) {
    auto p = st_opt_any(s, in, {"the ", "a ", "an ", "this ", "that ", "our ", "its ", "today's "});
    p = st_opt_lit(s, p, "@rate@ ");
    return st_any(s, p, {"discount", "offer", "reduction", "markdown", "promotion", "sale", "deal", "rebate"});
}

States st_rc_except(std::string_view s, const States &in) {
    return st_any(s, in, {"except for", "except", "with the sole exception of", "with the exception of",
                          "with the exception being", "excluding", "apart from", "other than",
                          "but not", "save for", "bar", "excepting"});
}

States st_rc_active(std::string_view s, const States &in) {
    return st_opt_any(s, in, {"specifically ", "explicitly ", "also "});
}

States st_rc_positive(std::string_view s, const States &in) {
    auto a = st_any(s, in, {"includes", "include", "covers", "cover",
                            "applies only to", "applies to", "apply only to", "apply to",
                            "is only for", "is for", "is restricted to", "is limited to", "is extended to"});
    auto b = st_any(s, st_opt_lit(s, st_any(s, in, {"is valid ", "is available ", "is good "}), "only "),
                    {"on", "for"});
    return st_union(a, b);
}

States st_rc_negative(std::string_view s, const States &in) {
    return st_any(s, in, {"excludes", "exclude",
                          "does not cover", "does not include", "does not apply to", "does not extend to",
                          "doesn't cover", "doesn't include", "doesn't apply to",
                          "is not valid on", "is not valid for", "is not available on", "is not available for",
                          "is unavailable on", "is unavailable for"});
}

void rc_scope(std::string_view phrase, RcFacts &facts) {
    std::string clause(phrase);
    // Strip leading ^(?:today's|today,? |currently,? )\s*
    if (starts_with(clause, "today's")) {
        size_t p = 7;
        while (p < clause.size() && is_ascii_space(clause[p])) ++p;
        clause = clause.substr(p);
    } else if (starts_with(clause, "today")) {
        size_t p = 5;
        if (p < clause.size() && clause[p] == ',') ++p;
        if (p < clause.size() && clause[p] == ' ') {
            while (p < clause.size() && is_ascii_space(clause[p])) ++p;
            clause = clause.substr(p);
        }
    } else if (starts_with(clause, "currently")) {
        size_t p = 9;
        if (p < clause.size() && clause[p] == ',') ++p;
        if (p < clause.size() && clause[p] == ' ') {
            while (p < clause.size() && is_ascii_space(clause[p])) ++p;
            clause = clause.substr(p);
        }
    }
    // Strip ^(?:(?:the|our) (?:store|shop) (?:is offering|offers|advertises) )(?=@rate@ off (?:everything|all |every ))
    for (std::string_view pfx : {"the store is offering ", "the store offers ", "the store advertises ",
                                 "the shop is offering ", "the shop offers ", "the shop advertises ",
                                 "our store is offering ", "our store offers ", "our store advertises ",
                                 "our shop is offering ", "our shop offers ", "our shop advertises "}) {
        if (starts_with(clause, pfx)) {
            std::string_view rem = std::string_view(clause).substr(pfx.size());
            if (starts_with(rem, "@rate@ off everything") || starts_with(rem, "@rate@ off all ") ||
                starts_with(rem, "@rate@ off every ")) {
                clause = std::string(rem);
            }
            break;
        }
    }
    std::string_view sv = clause;

    // 1. Universal + rate
    {
        auto u = st_rc_universal(sv, st_start());
        auto u1 = st_lit(sv, u, " ");
        u1 = st_opt_any(sv, u1, {"is ", "are ", "gets ", "get ", "receives ", "receive "});
        auto u1a = st_lit(sv, st_opt_lit(sv, st_any(sv, u1, {"discounted ", "reduced ", "marked down "}), "by "), "@rate@");
        auto u1b = st_any(sv, st_lit(sv, st_opt_any(sv, u1, {"a ", "an ", "on sale at "}), "@rate@ "),
                          {"off", "discount", "reduction"});
        auto p2 = st_rc_universal(sv, st_any(sv, st_lit(sv, st_opt_any(sv, st_start(), {"take ", "save "}), "@rate@ "),
                                             {"off ", "discount on "}));
        auto p3 = st_any(sv, st_start(), {"@rate@ off storewide", "@rate@ off store-wide",
                                          "@rate@ off shopwide", "@rate@ off shop-wide"});
        auto p4 = st_any(sv, st_lit(sv, st_any(sv, st_opt_any(sv, st_start(), {"the ", "a "}),
                                               {"storewide ", "store-wide ", "shopwide ", "shop-wide "}), "@rate@ "),
                         {"discount", "sale"});
        auto p5 = st_rc_universal(sv, st_lit(sv, st_rc_positive(sv, st_rc_active(sv, st_lit(sv, st_rc_sale(sv, st_start()), " "))), " "));
        if (first_full(u1a, sv.size()) || first_full(u1b, sv.size()) || first_full(p2, sv.size()) ||
            first_full(p3, sv.size()) || first_full(p4, sv.size()) || first_full(p5, sv.size())) {
            facts.all_items = true;
            return;
        }
    }
    // 2. store/shop/sale takes/gives/offers/advertises @rate@ off UNIVERSAL
    {
        auto p = st_opt_any(sv, st_start(), {"the ", "a ", "our "});
        p = st_opt_any(sv, p, {"storewide ", "store-wide ", "store wide ", "shopwide ", "shop-wide ", "shop wide "});
        p = st_any(sv, p, {"offer ", "promotion ", "sale ", "store ", "shop "});
        p = st_any(sv, p, {"takes @rate@ off ", "gives @rate@ off ", "offers @rate@ off ", "advertises @rate@ off "});
        p = st_rc_universal(sv, p);
        if (first_full(p, sv.size())) {
            facts.all_items = true;
            return;
        }
    }
    // 3. SALE is/applies storewide ...
    {
        auto a = st_any(sv, st_rc_sale(sv, st_start()), {" is ", " applies "});
        a = st_any(sv, a, {"storewide", "store-wide", "store wide", "shopwide", "shop-wide", "shop wide",
                           "across the whole shop", "across the whole store",
                           "across the entire shop", "across the entire store"});
        auto b = st_opt_any(sv, st_start(), {"there is ", "we have "});
        b = st_opt_any(sv, b, {"a ", "an "});
        b = st_any(sv, b, {"storewide ", "store-wide ", "store wide ", "shopwide ", "shop-wide ", "shop wide "});
        b = st_any(sv, b, {"@rate@ sale", "@rate@ offer", "@rate@ discount", "@rate@ markdown"});
        if (first_full(a, sv.size()) || first_full(b, sv.size())) {
            facts.all_items = true;
            return;
        }
    }
    // 4. (.+?) (?:is|are) (?:the )?(?:only |sole )?(?:exception|exclusion)(?: (?:to|from) {SALE})?
    for (std::string_view verb : {" is ", " are "}) {
        size_t pos = 0;
        while ((pos = sv.find(verb, pos)) != std::string_view::npos) {
            if (pos > 0) {
                std::string_view tail = sv.substr(pos + verb.size());
                auto p = st_opt_lit(tail, st_start(), "the ");
                p = st_opt_any(tail, p, {"only ", "sole "});
                p = st_any(tail, p, {"exception", "exclusion"});
                auto with_sale = st_rc_sale(tail, st_any(tail, p, {" to ", " from "}));
                if (first_full(st_union(with_sale, p), tail.size())) {
                    facts.add_names(sv.substr(0, pos), "excluded");
                    return;
                }
            }
            pos += 1;
        }
    }
    // 5. (.+?) (?:is|are) (?:among (?:the )?(?:products|items) (?:covered|included) (?:by|in)|covered by|included in|eligible for|subject to) {SALE}
    for (std::string_view verb : {" is ", " are "}) {
        size_t pos = 0;
        while ((pos = sv.find(verb, pos)) != std::string_view::npos) {
            if (pos > 0) {
                std::string_view tail = sv.substr(pos + verb.size());
                auto p = st_any(tail, st_start(), {
                    "among the products covered by ", "among the products covered in ",
                    "among the products included by ", "among the products included in ",
                    "among the items covered by ", "among the items covered in ",
                    "among the items included by ", "among the items included in ",
                    "among products covered by ", "among products covered in ",
                    "among products included by ", "among products included in ",
                    "among items covered by ", "among items covered in ",
                    "among items included by ", "among items included in ",
                    "covered by ", "included in ", "eligible for ", "subject to ",
                });
                p = st_rc_sale(tail, p);
                if (first_full(p, tail.size())) {
                    facts.add_names(sv.substr(0, pos), "included");
                    return;
                }
            }
            pos += 1;
        }
    }
    // 6. UNIVERSAL (?:is|are) (?:included|eligible)(?: (?:in|for) (?:the|this) (?:offer|sale|discount))?
    {
        auto p = st_rc_universal(sv, st_start());
        p = st_any(sv, p, {" is included", " is eligible", " are included", " are eligible"});
        auto opt = st_any(sv, st_any(sv, st_any(sv, p, {" in ", " for "}), {"the ", "this "}),
                          {"offer", "sale", "discount"});
        if (first_full(st_union(opt, p), sv.size())) {
            facts.all_items = true;
            return;
        }
    }
    // 7. (?:{SALE}|it) {ACTIVE}(?P<verb>{NEGATIVE}|{POSITIVE}) (?P<items>.+)
    {
        auto subj = st_union(st_rc_sale(sv, st_start()), st_lit(sv, st_start(), "it"));
        auto pre = st_rc_active(sv, st_lit(sv, subj, " "));
        // Try NEGATIVE first, then POSITIVE
        for (const auto &m : pre) {
            auto neg_end = st_lit(sv, st_rc_negative(sv, {m}), " ");
            for (const auto &ne : neg_end) {
                if (ne.pos < sv.size()) {
                    facts.add_names(sv.substr(ne.pos), "excluded");
                    return;
                }
            }
            auto pos_end = st_lit(sv, st_rc_positive(sv, {m}), " ");
            for (const auto &pe : pos_end) {
                if (pe.pos < sv.size()) {
                    std::string_view verb = sv.substr(m.pos, pe.pos - 1 - m.pos);
                    std::string relation = (sv.find("only") != std::string_view::npos ||
                                            verb.find("limited to") != std::string_view::npos ||
                                            verb.find("restricted to") != std::string_view::npos)
                                               ? "only"
                                               : "included";
                    facts.add_names(sv.substr(pe.pos), relation);
                    return;
                }
            }
        }
    }
    // 8. (?:the |a |an |our )?@rate@ (?:discount|offer|promotion|reduction|markdown) (?:on|for) (.+)
    {
        auto p = st_opt_any(sv, st_start(), {"the ", "a ", "an ", "our "});
        p = st_lit(sv, p, "@rate@ ");
        p = st_any(sv, p, {"discount ", "offer ", "promotion ", "reduction ", "markdown "});
        p = st_any(sv, p, {"on ", "for "});
        for (const auto &m : p) {
            if (m.pos < sv.size()) {
                facts.add_names(sv.substr(m.pos), "included");
                return;
            }
        }
    }
    // 9. (?:the )?(?:sole |only )?(?:exception|exclusion)(?: (?:to|from) (?:the|this) (?:discount|offer|sale))? is (.+)
    {
        auto p = st_opt_lit(sv, st_start(), "the ");
        p = st_opt_any(sv, p, {"sole ", "only "});
        p = st_any(sv, p, {"exception", "exclusion"});
        auto opt = st_any(sv, st_any(sv, st_any(sv, p, {" to ", " from "}), {"the ", "this "}),
                          {"discount", "offer", "sale"});
        p = st_lit(sv, st_union(opt, p), " is ");
        for (const auto &m : p) {
            if (m.pos < sv.size()) {
                facts.add_names(sv.substr(m.pos), "excluded");
                return;
            }
        }
    }
    // 10. (.+?) (?:is|are|remain|remains) (?:explicitly )?(?:excluded|exempt|excepted|not covered|not eligible|left out|ineligible|outside)(?: (?:from|under|by|for|of) (?:the|this) (?:offer|discount|sale|promotion))?
    for (std::string_view verb : {" is ", " are ", " remain ", " remains "}) {
        size_t pos = 0;
        while ((pos = sv.find(verb, pos)) != std::string_view::npos) {
            if (pos > 0) {
                std::string_view tail = sv.substr(pos + verb.size());
                auto p = st_opt_lit(tail, st_start(), "explicitly ");
                p = st_any(tail, p, {"excluded", "exempt", "excepted", "not covered",
                                     "not eligible", "left out", "ineligible", "outside"});
                auto opt = st_any(tail, st_any(tail, st_any(tail, p, {" from ", " under ", " by ", " for ", " of "}),
                                               {"the ", "this "}),
                                  {"offer", "discount", "sale", "promotion"});
                if (first_full(st_union(opt, p), tail.size())) {
                    facts.add_names(sv.substr(0, pos), "excluded");
                    return;
                }
            }
            pos += 1;
        }
    }
    // 11. (.+?) (?:is|are) (?:also |specifically |explicitly )?(?:included|eligible|covered)(?: (?:in|for|under|by) (?:the|this) (?:offer|discount|sale|promotion))?
    for (std::string_view verb : {" is ", " are "}) {
        size_t pos = 0;
        while ((pos = sv.find(verb, pos)) != std::string_view::npos) {
            if (pos > 0) {
                std::string_view tail = sv.substr(pos + verb.size());
                auto p = st_opt_any(tail, st_start(), {"also ", "specifically ", "explicitly "});
                p = st_any(tail, p, {"included", "eligible", "covered"});
                auto opt = st_any(tail, st_any(tail, st_any(tail, p, {" in ", " for ", " under ", " by "}),
                                               {"the ", "this "}),
                                  {"offer", "discount", "sale", "promotion"});
                if (first_full(st_union(opt, p), tail.size())) {
                    facts.add_names(sv.substr(0, pos), "included");
                    return;
                }
            }
            pos += 1;
        }
    }
    // 12. Fallback to old.EXCLUDED, old.INCLUDED, old.OFFER_PATTERNS
    if (auto m = match_os_excluded(sv)) {
        if (os_pronouns().count(*m)) facts.excludes.push_back("@priced@");
        else facts.add_names(*m, "excluded");
        return;
    }
    if (auto m = match_os_included(sv)) {
        if (os_pronouns().count(*m)) facts.includes.push_back("@priced@");
        else facts.add_names(*m, "included");
        return;
    }
    if (auto m = match_os_offer(sv)) {
        if (!*m) throw ValueError("No item or universe is bound to the advertised rate");
        if (os_pronouns().count(**m)) facts.includes.push_back("@priced@");
        else facts.add_names(**m, "included");
        return;
    }
    throw ValueError("Unbound retail assertion: " + std::string(phrase));
}

void rc_read_offer(std::string_view phrase, RcFacts &facts) {
    // 1. front: ({UNIVERSAL})\s*,?\s+{EXCEPT} (.+?),? (is|are|receives?|gets?) (.+)
    {
        auto u_end = st_rc_universal(phrase, st_start());
        for (const auto &um : u_end) {
            size_t p = um.pos;
            while (p < phrase.size() && is_ascii_space(phrase[p])) ++p;
            bool had_comma = false;
            if (p < phrase.size() && phrase[p] == ',') { had_comma = true; ++p; }
            size_t ws = p;
            while (p < phrase.size() && is_ascii_space(phrase[p])) ++p;
            if (had_comma ? (p == ws) : (p == um.pos)) continue;
            auto ex_end = st_lit(phrase, st_rc_except(phrase, {MatchState{p, {}, false}}), " ");
            for (const auto &em : ex_end) {
                // Find earliest (?:,)? (is|are|receives|receive|gets|get) (.+)
                for (size_t i = em.pos + 1; i < phrase.size(); ++i) {
                    size_t q = i;
                    if (phrase[q] == ',') ++q;
                    if (q < phrase.size() && phrase[q] == ' ') {
                        ++q;
                        for (std::string_view v : {"is ", "are ", "receives ", "receive ", "gets ", "get "}) {
                            if (starts_with(phrase.substr(q), v) && q + v.size() < phrase.size()) {
                                std::string_view f1 = phrase.substr(0, um.pos);
                                std::string_view f2 = phrase.substr(em.pos, i - em.pos);
                                std::string_view f3 = v.substr(0, v.size() - 1);
                                std::string_view f4 = phrase.substr(q + v.size());
                                rc_scope(std::string(f1) + " " + std::string(f3) + " " + std::string(f4), facts);
                                facts.add_names(f2, "excluded");
                                return;
                            }
                        }
                    }
                }
            }
        }
    }
    // 2. exc: (.+?)\s*,?\s+{EXCEPT}\s+(.+)
    for (size_t i = 1; i < phrase.size(); ++i) {
        size_t p = i;
        while (p < phrase.size() && is_ascii_space(phrase[p])) ++p;
        bool had_comma = false;
        if (p < phrase.size() && phrase[p] == ',') { had_comma = true; ++p; }
        size_t ws2 = p;
        while (p < phrase.size() && is_ascii_space(phrase[p])) ++p;
        if (had_comma ? (p == ws2) : (p == i)) continue;
        auto ex_end = st_rc_except(phrase, {MatchState{p, {}, false}});
        for (const auto &em : ex_end) {
            size_t q = em.pos;
            while (q < phrase.size() && is_ascii_space(phrase[q])) ++q;
            if (q > em.pos && q < phrase.size()) {
                rc_scope(strip_chars(phrase.substr(0, i), " ,"), facts);
                facts.add_names(phrase.substr(q), "excluded");
                return;
            }
        }
    }
    rc_scope(phrase, facts);
}

std::string rc_credential_key(std::string_view phrase, std::string_view mention) {
    static const std::array<std::string_view, 5> kOrder = {
        "matching", "valid", "discount", "promotional", "promo"
    };
    static const std::unordered_set<std::string_view> kModSet = {
        "promotional", "discount", "valid", "matching", "promo"
    };
    std::vector<std::string> modifiers;
    for (auto m : kOrder) {
        // Check \b{m}(?: (?:promotional|discount|valid|matching|promo))* {mention}\b
        bool found = false;
        size_t pos = 0;
        while ((pos = phrase.find(m, pos)) != std::string_view::npos) {
            if (pos == 0 || !is_ascii_word(phrase[pos - 1])) {
                size_t p = pos + m.size();
                if (p < phrase.size() && phrase[p] == ' ') {
                    size_t q = p;
                    while (q < phrase.size() && phrase[q] == ' ') {
                        ++q;
                        if (starts_with(phrase.substr(q), mention) &&
                            (q + mention.size() == phrase.size() || !is_ascii_word(phrase[q + mention.size()]))) {
                            found = true;
                            break;
                        }
                        size_t wend = q;
                        while (wend < phrase.size() && is_ascii_alpha(phrase[wend])) ++wend;
                        if (!kModSet.count(phrase.substr(q, wend - q))) break;
                        q = wend;
                    }
                }
            }
            if (found) break;
            ++pos;
        }
        if (found) modifiers.emplace_back(m);
    }
    auto words = split_ws(phrase);
    bool has_valid_word = std::find(words.begin(), words.end(), "valid") != words.end();
    bool has_valid_mod = std::find(modifiers.begin(), modifiers.end(), "valid") != modifiers.end();
    if (has_valid_word && ends_with(phrase, " is valid") && !has_valid_mod) {
        modifiers.insert(modifiers.begin(), "valid");
    }
    std::string out;
    for (const auto &mod : modifiers) out += mod + " ";
    out += mention;
    return out;
}

bool rc_read_credentials(std::string_view phrase, RcFacts &facts) {
    if (auto m = match_os_requires(phrase)) {
        facts.credentials.emplace_back("requires", rc_credential_key(phrase, *m));
        return true;
    }
    if (auto m = match_os_held(phrase)) {
        facts.credentials.emplace_back("held", rc_credential_key(phrase, *m));
        return true;
    }
    if (auto m = match_os_absent(phrase)) {
        facts.credentials.emplace_back("absent", rc_credential_key(phrase, *m));
        return true;
    }
    return false;
}

std::vector<std::string> rc_split_assertions(std::string text) {
    // 1. ,?\s+(?:and|but)\s+(?=(?:i |we |it (?:is|includes|excludes)|(?:the|a|an|this) [a-z -]{1,32}? (?:is|are|costs|requires|includes|excludes)\b)) -> ". "
    {
        std::string out;
        out.reserve(text.size());
        size_t i = 0;
        auto check_lookahead = [](std::string_view rem) -> bool {
            if (starts_with(rem, "i ") || starts_with(rem, "we ") ||
                starts_with(rem, "it is") || starts_with(rem, "it includes") || starts_with(rem, "it excludes")) {
                return true;
            }
            for (std::string_view det : {"the ", "a ", "an ", "this "}) {
                if (starts_with(rem, det)) {
                    std::string_view after = rem.substr(det.size());
                    for (size_t len = 1; len <= 32 && len < after.size(); ++len) {
                        char ch = after[len - 1];
                        if (!((ch >= 'a' && ch <= 'z') || ch == ' ' || ch == '-')) break;
                        if (after[len] == ' ') {
                            std::string_view v = after.substr(len + 1);
                            for (std::string_view kw : {"is", "are", "costs", "requires", "includes", "excludes"}) {
                                if (starts_with(v, kw) && (v.size() == kw.size() || !is_ascii_word(v[kw.size()]))) {
                                    return true;
                                }
                            }
                        }
                    }
                }
            }
            return false;
        };
        while (i < text.size()) {
            size_t p = i;
            if (text[p] == ',') ++p;
            size_t ws1 = p;
            while (p < text.size() && is_ascii_space(text[p])) ++p;
            bool matched = false;
            if (p > ws1) {
                for (std::string_view kw : {"and", "but"}) {
                    if (starts_with(std::string_view(text).substr(p), kw)) {
                        size_t q = p + kw.size();
                        size_t ws2 = q;
                        while (q < text.size() && is_ascii_space(text[q])) ++q;
                        if (q > ws2 && check_lookahead(std::string_view(text).substr(q))) {
                            out += ". ";
                            i = q;
                            matched = true;
                            break;
                        }
                    }
                }
            }
            if (!matched) out.push_back(text[i++]);
        }
        text = std::move(out);
    }
    // 2. ,\s*(?=(?:how |what |i |we |(?:a|the|this) [\w -]{1,32}? (?:is|are|gets|costs|receives)\b)) -> ". "
    {
        std::string out;
        out.reserve(text.size());
        size_t i = 0;
        auto check_la2 = [](std::string_view rem) -> bool {
            if (starts_with_any(rem, {"how ", "what ", "i ", "we "})) return true;
            for (std::string_view det : {"a ", "the ", "this "}) {
                if (starts_with(rem, det)) {
                    std::string_view after = rem.substr(det.size());
                    for (size_t len = 1; len <= 32 && len < after.size(); ++len) {
                        char ch = after[len - 1];
                        if (!(is_ascii_word(ch) || ch == ' ' || ch == '-')) break;
                        if (after[len] == ' ') {
                            std::string_view v = after.substr(len + 1);
                            for (std::string_view kw : {"is", "are", "gets", "costs", "receives"}) {
                                if (starts_with(v, kw) && (v.size() == kw.size() || !is_ascii_word(v[kw.size()]))) {
                                    return true;
                                }
                            }
                        }
                    }
                }
            }
            return false;
        };
        while (i < text.size()) {
            if (text[i] == ',') {
                size_t q = i + 1;
                while (q < text.size() && is_ascii_space(text[q])) ++q;
                if (check_la2(std::string_view(text).substr(q))) {
                    out += ". ";
                    i = q;
                    continue;
                }
            }
            out.push_back(text[i++]);
        }
        text = std::move(out);
    }
    text = sub_and_rate_it(text);
    text = sub_with_rate_discount(text);

    std::vector<std::string> out;
    size_t start = 0;
    for (size_t i = 0; i <= text.size(); ++i) {
        if (i == text.size() || text[i] == '.' || text[i] == ';' || text[i] == '!') {
            std::string piece = strip_chars(std::string_view(text).substr(start, i - start), " ,");
            if (!piece.empty()) out.push_back(std::move(piece));
            start = i + 1;
        }
    }
    return out;
}

/* Split attached condition:
 * (.+?) (?:only )?(?:with|requires?|needs?|provided (?:i|you) (?:have|present|show)|if (?:i|we|you) (?:have|present|show|hold)) {TOKEN} */
std::optional<std::pair<std::string, std::string>> split_attached_condition(std::string_view part) {
    static const std::array<std::string_view, 21> kConns = {
        "with ", "requires ", "require ", "needs ", "need ",
        "provided i have ", "provided i present ", "provided i show ",
        "provided you have ", "provided you present ", "provided you show ",
        "if i have ", "if i present ", "if i show ", "if i hold ",
        "if we have ", "if we present ", "if we show ", "if we hold ",
        "if you have ", "if you present ",
    };
    static const std::array<std::string_view, 2> kConns2 = {"if you show ", "if you hold "};
    for (size_t i = 1; i < part.size(); ++i) {
        if (part[i] != ' ') continue;
        size_t q = i + 1;
        if (starts_with(part.substr(q), "only ")) q += 5;
        auto try_conn = [&](std::string_view conn) -> std::optional<std::pair<std::string, std::string>> {
            if (starts_with(part.substr(q), conn)) {
                size_t tok_start = q + conn.size();
                auto ts = st_token(part, {MatchState{tok_start, {}, false}});
                if (auto m = first_full(ts, part.size())) {
                    return std::make_pair(std::string(part.substr(0, i)), m->cap);
                }
            }
            return std::nullopt;
        };
        for (auto c : kConns) if (auto r = try_conn(c)) return r;
        for (auto c : kConns2) if (auto r = try_conn(c)) return r;
    }
    return std::nullopt;
}

json retail_context_read(std::string_view prompt) {
    auto sl = public_binding_slots(prompt);
    std::string unit = sl.bindings.at("unit").get<std::string>();
    if ((unit != "dollars" && unit != "euros") || utf8_length(prompt) > 1000 ||
        prompt.find('@') != std::string_view::npos) {
        throw ValueError("Requires one explicit money amount and one rate");
    }
    std::string text = collapse_ws(replace_all(ascii_tolower(prompt), "\xe2\x80\x99", "'"));
    if (std::count(text.begin(), text.end(), '?') != 1 || text.empty() || text.back() != '?') {
        throw ValueError("Requires one complete price question");
    }
    auto [t1, n_prices] = subn_money_placeholder(text);
    auto [t2, n_rates] = subn_rate_placeholder(t1);
    if (n_prices != 1 || n_rates != 1) {
        throw ValueError("Price or rate span is not unique");
    }
    auto parts = rc_split_assertions(t2.substr(0, t2.size() - 1));
    std::optional<std::optional<std::string>> query;
    if (!parts.empty()) {
        std::string q_part = std::move(parts.back());
        parts.pop_back();
        query = match_os_target(q_part, true);
    }
    if (!query) throw ValueError("Could not bind the entire checkout question");

    RcFacts facts;
    for (auto part : parts) {
        if (auto m = match_os_price(part)) {
            facts.prices.push_back(rc_item(*m));
            continue;
        }
        if (rc_read_credentials(part, facts)) continue;
        if (auto cond = split_attached_condition(part)) {
            facts.credentials.emplace_back("requires", rc_credential_key(part, cond->second));
            part = cond->first;
        }
        // Mechanism: ^(?:a |the )?(coupon|voucher) (?:takes|gives|offers|promises)
        {
            std::string_view sv = part;
            if (starts_with(sv, "a ")) sv.remove_prefix(2);
            else if (starts_with(sv, "the ")) sv.remove_prefix(4);
            for (std::string_view mech : {"coupon", "voucher"}) {
                if (starts_with(sv, mech)) {
                    std::string_view rest = sv.substr(mech.size());
                    if (starts_with_any(rest, {" takes", " gives", " offers", " promises"})) {
                        facts.credentials.emplace_back("requires", std::string(mech));
                        break;
                    }
                }
            }
        }
        rc_read_offer(part, facts);
    }
    if (facts.prices.size() != 1) throw ValueError("Expected one priced item");
    const std::string &priced = facts.prices[0];
    const auto &mention = *query;
    std::string target = (!mention || os_pronouns().count(*mention)) ? priced : rc_item(*mention);
    if (target != priced) throw ValueError("The requested item does not have the supplied price");

    std::set<std::string> names, omitted;
    bool has_priced_anaphora = false;
    for (const auto &v : facts.includes) {
        if (v == "@priced@") { names.insert(priced); has_priced_anaphora = true; }
        else names.insert(v);
    }
    for (const auto &v : facts.excludes) {
        if (v == "@priced@") { omitted.insert(priced); has_priced_anaphora = true; }
        else omitted.insert(v);
    }
    std::set<std::string> competing;
    for (const auto &v : names) if (v != priced) competing.insert(v);
    for (const auto &v : omitted) if (v != priced) competing.insert(v);

    size_t last_dot = t2.rfind('.');
    std::string_view tail_after_dot = (last_dot == std::string::npos) ? std::string_view(t2)
                                                                      : std::string_view(t2).substr(last_dot + 1);
    bool tail_pronoun = has_word_ci(tail_after_dot, "it") || has_word_ci(tail_after_dot, "its") ||
                        has_word_ci(tail_after_dot, "this item") || has_word_ci(tail_after_dot, "that item");
    if (!competing.empty() &&
        (has_priced_anaphora || (mention && os_pronouns().count(*mention)) || (!mention && tail_pronoun))) {
        throw ValueError("Multiple items could supply the referenced antecedent");
    }
    if (facts.all_items && !facts.closed.empty()) {
        throw ValueError("Named eligibility conflicts with the closed offer scope");
    }
    for (const auto &cl : facts.closed) {
        for (const auto &nm : names) {
            if (!cl.count(nm)) throw ValueError("Named eligibility conflicts with the closed offer scope");
        }
    }
    for (const auto &nm : names) {
        if (omitted.count(nm)) throw ValueError("Both inclusion and exclusion are asserted for an item");
    }

    std::string membership = facts.all_items ? "all"
                           : names.count(priced) ? "member"
                           : !names.empty() ? "other"
                           : "unspecified";
    std::string exception;
    if (omitted.count(priced)) {
        exception = "target";
    } else if (omitted.empty()) {
        exception = "neutral";
    } else {
        bool all_disjoint = true;
        for (const auto &v : omitted) {
            if (!rc_known_disjoint(priced, v)) { all_disjoint = false; break; }
        }
        exception = all_disjoint ? "other" : "unresolved";
    }

    std::set<std::pair<std::string, std::string>> creds(facts.credentials.begin(), facts.credentials.end());
    std::set<std::string> keys, states;
    for (const auto &[st, nm] : creds) { states.insert(st); keys.insert(nm); }
    if (keys.size() > 1 ||
        (!states.empty() && (!states.count("requires") || (states.count("held") && states.count("absent"))))) {
        throw ValueError("Credential identity or possession facts conflict");
    }
    std::string status = keys.empty() ? "none"
                       : states.count("held") ? "held"
                       : states.count("absent") ? "absent"
                       : "unknown";

    json links = json::array({
        {{"source", "base_price"}, {"relation", "prices"}, {"target", priced}},
        {{"source", "question"}, {"relation", "requests_price_of"}, {"target", target}},
    });
    if (facts.all_items) {
        links.push_back({{"source", "discount_rate"}, {"relation", "advertised_for"}, {"target", "all merchandise"}});
    }
    for (const auto &n : names) {
        links.push_back({{"source", "discount_rate"}, {"relation", "includes"}, {"target", n}});
    }
    for (const auto &n : omitted) {
        links.push_back({{"source", "discount_rate"}, {"relation", "excludes"}, {"target", n}});
    }
    for (const auto &[st, nm] : creds) {
        links.push_back({{"source", st == "requires" ? "discount_rate" : "buyer"}, {"relation", st}, {"target", nm}});
    }
    std::string offer_item = facts.all_items ? "all merchandise" : "";
    if (!facts.all_items) {
        bool first = true;
        for (const auto &n : names) {
            if (!first) offer_item += ", ";
            first = false;
            offer_item += n;
        }
    }
    json bindings = sl.bindings;
    bindings["operation"] = "remaining";
    return json{
        {"priced_item", priced},
        {"offer_item", std::move(offer_item)},
        {"signature", json::array({membership, exception, status})},
        {"relations", std::move(links)},
        {"bindings", std::move(bindings)},
    };
}

struct RcRuleKey {
    std::string membership;
    std::string exception;
    std::string label;
    bool operator<(const RcRuleKey &o) const {
        if (membership != o.membership) return membership < o.membership;
        if (exception != o.exception) return exception < o.exception;
        return label < o.label;
    }
};

uint8_t encode_rc_key(std::string_view m) {
    for (uint8_t i = 0; i < 4; ++i) if (m == kRcKeys[i]) return i;
    throw ValueError("Invalid retail membership key");
}

uint8_t encode_rc_exc(std::string_view e) {
    for (uint8_t i = 0; i < 4; ++i) if (e == kRcExclusions[i]) return i;
    throw ValueError("Invalid retail exception key");
}

class RetailContextModel {
public:
    ScopeModel inherited;
    std::map<RcRuleKey, std::set<std::pair<std::string, std::string>>> rules;

    RetailContextModel() = default;
    explicit RetailContextModel(ScopeModel inh) : inherited(std::move(inh)) {}

    json predict(std::string_view prompt) const {
        json trace = json::array({
            {{"context", "retail"}, {"status", "entered"}, {"detail", "One percentage checkout request"}}
        });
        json parsed;
        try {
            parsed = retail_context_read(prompt);
        } catch (const ValueError &exc) {
            trace.push_back({{"context", "retail.assertions"}, {"status", "defer"}, {"detail", exc.what()}});
            return json{
                {"serve", false},
                {"bindings", nullptr},
                {"signature", nullptr},
                {"relations", json::array()},
                {"reason", exc.what()},
                {"applies", nullptr},
                {"trace", std::move(trace)},
            };
        }
        std::string member = parsed["signature"][0].get<std::string>();
        std::string exc = parsed["signature"][1].get<std::string>();
        std::string credential = parsed["signature"][2].get<std::string>();
        json exc_targets = json::array();
        json cred_rels = json::array();
        for (const auto &r : parsed["relations"]) {
            if (r["relation"] == "excludes") exc_targets.push_back(r["target"]);
            if (r["source"] == "buyer" || r["relation"] == "requires") cred_rels.push_back(r);
        }
        trace.push_back({{"context", "retail.beneficiary"}, {"status", member}, {"detail", parsed["priced_item"]}});
        trace.push_back({{"context", "retail.exception"}, {"status", exc}, {"detail", std::move(exc_targets)}});
        trace.push_back({{"context", "retail.credential"}, {"status", credential}, {"detail", std::move(cred_rels)}});

        std::set<std::string> scope_labels;
        for (const auto &[k, _] : rules) {
            if (k.membership == member && k.exception == exc) scope_labels.insert(k.label);
        }
        std::optional<std::string> gate;
        std::string source;
        if (exc == "neutral" && (member == "member" || member == "other")) {
            gate = (member == "member") ? "yes" : "no";
            source = "direct grounded item binding";
            if (!scope_labels.empty() && (scope_labels.size() != 1 || *scope_labels.begin() != *gate)) {
                gate = std::nullopt;
                source = "conflict between inherited binding and scope evidence";
            }
        } else {
            if (scope_labels.size() == 1) gate = *scope_labels.begin();
            source = gate ? "matched Inkling scope contrasts" : "no agreed scope contrast";
        }
        trace.push_back({{"context", "retail.applicability"}, {"status", gate ? *gate : "unverified"}, {"detail", source}});

        json label = nullptr;
        std::string reason;
        if (gate && *gate == "yes") {
            std::set<std::string> inh_labels;
            std::array<std::string, 3> target_sig = {"same_item", "neutral", credential};
            for (const auto &[k, _] : inherited.rules) {
                if (k.sig == target_sig) inh_labels.insert(k.label);
            }
            if (inh_labels.size() == 1) {
                std::string l = *inh_labels.begin();
                label = l;
                if (l == "yes") reason = "Observed scope and credential checks admit the remaining-price pathway";
                else if (l == "no") reason = "The buyer lacks the required credential";
                else if (l == "unknown") reason = "Possession of the required credential is unknown";
                else reason = "Missing inherited credential evidence";
            } else {
                reason = "Missing inherited credential evidence";
            }
            trace.push_back({{"context", "retail.credential-evidence"},
                             {"status", label.is_string() ? label.get<std::string>() : std::string("unverified")},
                             {"detail", credential}});
        } else if (gate && *gate == "no") {
            label = "no";
            reason = "Observed relationships do not grant this item the discount";
        } else {
            reason = "No independently supported scope contrast for this membership and exception";
        }
        bool serve = (label.is_string() && label == "yes");
        json out = parsed;
        out["serve"] = serve;
        out["applies"] = label;
        out["reason"] = reason;
        out["bindings"] = serve ? parsed["bindings"] : json(nullptr);
        out["trace"] = std::move(trace);
        return out;
    }

    Bytes pack() const {
        Bytes inh = inherited.pack();
        struct Rec {
            uint8_t m, e, l;
            Digest src, counter;
        };
        std::vector<Rec> recs;
        for (const auto &[key, pairs] : rules) {
            uint8_t mi = encode_rc_key(key.membership);
            uint8_t ei = encode_rc_exc(key.exception);
            uint8_t li = encode_label(key.label);
            for (const auto &[c_hex, cnt_hex] : pairs) {
                Digest sd{}, cd{};
                if (!from_hex32(c_hex, sd) || !from_hex32(cnt_hex, cd)) {
                    throw ValueError("Invalid retail contrast digest hex");
                }
                recs.push_back({mi, ei, li, sd, cd});
            }
        }
        // Header: <5sIH = 5 + 4 + 2 = 11 bytes
        Bytes data;
        data.reserve(11 + inh.size() + recs.size() * 67 + 4);
        data.insert(data.end(), {'A', 'R', 'S', 'C', 0x01});
        uint32_t inh_sz = static_cast<uint32_t>(inh.size());
        for (int s = 0; s < 32; s += 8) data.push_back(static_cast<uint8_t>((inh_sz >> s) & 0xFF));
        uint16_t rec_cnt = static_cast<uint16_t>(recs.size());
        data.push_back(static_cast<uint8_t>(rec_cnt & 0xFF));
        data.push_back(static_cast<uint8_t>((rec_cnt >> 8) & 0xFF));
        data.insert(data.end(), inh.begin(), inh.end());
        for (const auto &r : recs) {
            data.push_back(r.m);
            data.push_back(r.e);
            data.push_back(r.l);
            data.insert(data.end(), r.src.begin(), r.src.end());
            data.insert(data.end(), r.counter.begin(), r.counter.end());
        }
        uint32_t crc = crc32_bytes(data.data(), data.size());
        for (int s = 0; s < 32; s += 8) data.push_back(static_cast<uint8_t>((crc >> s) & 0xFF));
        return data;
    }

    static RetailContextModel load(const fs::path &path) {
        Bytes payload = read_file_bytes(path);
        if (payload.size() < 15) throw ValueError("Truncated retail checkpoint");
        if (std::memcmp(payload.data(), "ARSC\x01", 5) != 0) throw ValueError("Invalid retail checkpoint");
        uint32_t inh_size = static_cast<uint32_t>(payload[5]) |
                            (static_cast<uint32_t>(payload[6]) << 8) |
                            (static_cast<uint32_t>(payload[7]) << 16) |
                            (static_cast<uint32_t>(payload[8]) << 24);
        uint16_t rec_n = static_cast<uint16_t>(payload[9]) | (static_cast<uint16_t>(payload[10]) << 8);
        size_t pos = 11;
        if (payload.size() != pos + inh_size + 67ULL * rec_n + 4) {
            throw ValueError("Invalid retail checkpoint");
        }
        uint32_t exp_crc = static_cast<uint32_t>(payload[payload.size() - 4]) |
                           (static_cast<uint32_t>(payload[payload.size() - 3]) << 8) |
                           (static_cast<uint32_t>(payload[payload.size() - 2]) << 16) |
                           (static_cast<uint32_t>(payload[payload.size() - 1]) << 24);
        if (crc32_bytes(payload.data(), payload.size() - 4) != exp_crc) {
            throw ValueError("Invalid retail checkpoint");
        }
        RetailContextModel model(ScopeModel::unpack(payload.data() + pos, inh_size));
        size_t cur = pos + inh_size;
        for (uint16_t i = 0; i < rec_n; ++i, cur += 67) {
            uint8_t m = payload[cur];
            uint8_t e = payload[cur + 1];
            uint8_t l = payload[cur + 2];
            if (m >= 4 || e >= 4 || l >= 3) throw ValueError("Invalid retail relation index");
            RcRuleKey key{kRcKeys[m], kRcExclusions[e], kScopeLabels[l]};
            model.rules[key].emplace(to_hex(payload.data() + cur + 3, 32),
                                     to_hex(payload.data() + cur + 35, 32));
        }
        return model;
    }

    void dump(const fs::path &path) {
        ensure_dir_synced(path.parent_path());
        FileLock lock(path.parent_path() / (path.filename().string() + ".lock"));
        std::error_code ec;
        if (fs::exists(path, ec)) {
            RetailContextModel existing = load(path);
            for (const auto &[k, srcs] : existing.inherited.rules) {
                inherited.rules[k].insert(srcs.begin(), srcs.end());
            }
            for (const auto &[k, pairs] : existing.rules) {
                rules[k].insert(pairs.begin(), pairs.end());
            }
        }
        Bytes packed = pack();
        atomic_write_bytes(path, packed.data(), packed.size());
    }
};

/* ============================================================================
 * Retail Phrasing (moc_retail_phrasing.py)
 * ============================================================================ */

bool match_ph_item_at(std::string_view s, size_t start, std::vector<size_t> &ends_out) {
    // (?:the |a |an |my )?[a-z]+(?:[- ][a-z]+){0,2}
    ends_out.clear();
    std::vector<size_t> bases;
    for (std::string_view det : {"the ", "an ", "my ", "a "}) {
        if (starts_with(s.substr(start), det)) bases.push_back(start + det.size());
    }
    bases.push_back(start);
    for (size_t b : bases) {
        size_t p = b;
        if (p >= s.size() || !(s[p] >= 'a' && s[p] <= 'z')) continue;
        while (p < s.size() && s[p] >= 'a' && s[p] <= 'z') ++p;
        ends_out.push_back(p);
        for (int rep = 0; rep < 2; ++rep) {
            if (p < s.size() && (s[p] == '-' || s[p] == ' ')) {
                size_t q = p + 1;
                if (q < s.size() && s[q] >= 'a' && s[q] <= 'z') {
                    while (q < s.size() && s[q] >= 'a' && s[q] <= 'z') ++q;
                    p = q;
                    ends_out.push_back(p);
                    continue;
                }
            }
            break;
        }
    }
    std::sort(ends_out.begin(), ends_out.end(), std::greater<size_t>());
    ends_out.erase(std::unique(ends_out.begin(), ends_out.end()), ends_out.end());
    return !ends_out.empty();
}

bool match_ph_price_at(std::string_view s, size_t start, size_t &end_out) {
    // (?:[$€]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)? (?:dollars|euros))
    size_t p = start;
    if (p < s.size() && s[p] == '$') {
        ++p;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        size_t ds = p;
        while (p < s.size() && is_ascii_digit(s[p])) ++p;
        if (p == ds) return false;
        if (p + 1 < s.size() && s[p] == '.' && is_ascii_digit(s[p + 1])) {
            ++p;
            while (p < s.size() && is_ascii_digit(s[p])) ++p;
        }
        end_out = p;
        return true;
    }
    if (p + 3 <= s.size() && static_cast<unsigned char>(s[p]) == 0xE2 &&
        static_cast<unsigned char>(s[p + 1]) == 0x82 &&
        static_cast<unsigned char>(s[p + 2]) == 0xAC) {
        p += 3;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        size_t ds = p;
        while (p < s.size() && is_ascii_digit(s[p])) ++p;
        if (p == ds) return false;
        if (p + 1 < s.size() && s[p] == '.' && is_ascii_digit(s[p + 1])) {
            ++p;
            while (p < s.size() && is_ascii_digit(s[p])) ++p;
        }
        end_out = p;
        return true;
    }
    if (p < s.size() && is_ascii_digit(s[p])) {
        while (p < s.size() && is_ascii_digit(s[p])) ++p;
        if (p + 1 < s.size() && s[p] == '.' && is_ascii_digit(s[p + 1])) {
            ++p;
            while (p < s.size() && is_ascii_digit(s[p])) ++p;
        }
        if (starts_with(s.substr(p), " dollars")) { end_out = p + 8; return true; }
        if (starts_with(s.substr(p), " euros")) { end_out = p + 6; return true; }
    }
    return false;
}

bool match_ph_rate_at(std::string_view s, size_t start, size_t &end_out) {
    // \d+(?:\.\d+)?\s*(?:%|percent)
    size_t p = start;
    if (p >= s.size() || !is_ascii_digit(s[p])) return false;
    while (p < s.size() && is_ascii_digit(s[p])) ++p;
    if (p + 1 < s.size() && s[p] == '.' && is_ascii_digit(s[p + 1])) {
        ++p;
        while (p < s.size() && is_ascii_digit(s[p])) ++p;
    }
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (starts_with(s.substr(p), "%")) { end_out = p + 1; return true; }
    if (starts_with(s.substr(p), "percent")) { end_out = p + 7; return true; }
    return false;
}

bool match_ph_token_at(std::string_view s, size_t start, size_t &end_out) {
    // (?:(?:a|an|the|my|our) )?(?:(?:valid|matching|promotional|promo|discount) )?(?:voucher|coupon|code|membership|card)
    size_t p = start;
    for (std::string_view det : {"the ", "our ", "an ", "my ", "a "}) {
        if (starts_with(s.substr(p), det)) { p += det.size(); break; }
    }
    for (std::string_view mod : {"promotional ", "matching ", "discount ", "valid ", "promo "}) {
        if (starts_with(s.substr(p), mod)) { p += mod.size(); break; }
    }
    for (std::string_view cr : {"membership", "voucher", "coupon", "code", "card"}) {
        if (starts_with(s.substr(p), cr)) { end_out = p + cr.size(); return true; }
    }
    return false;
}

std::string ph_assertion(std::string_view clause) {
    std::vector<size_t> ends;
    size_t pe = 0;

    // 1. (?:they want|they charge|the shop charges|the store charges) ({PRICE}) for ({ITEM})
    for (std::string_view pfx : {"they want ", "they charge ", "the shop charges ", "the store charges "}) {
        if (starts_with(clause, pfx) && match_ph_price_at(clause, pfx.size(), pe) &&
            starts_with(clause.substr(pe), " for ") &&
            match_ph_item_at(clause, pe + 5, ends) && ends.front() == clause.size()) {
            return std::string(clause.substr(pe + 5)) + " costs " +
                   std::string(clause.substr(pfx.size(), pe - pfx.size()));
        }
    }
    // 2. ({ITEM})'s (?:price tag|tag|price label|label) (?:reads|says|shows|lists) ({PRICE})
    if (match_ph_item_at(clause, 0, ends)) {
        for (size_t ie : ends) {
            if (starts_with(clause.substr(ie), "'s ")) {
                std::string_view rem = clause.substr(ie + 3);
                for (std::string_view noun_p : {"price tag ", "tag ", "price label ", "label "}) {
                    if (starts_with(rem, noun_p)) {
                        std::string_view r2 = rem.substr(noun_p.size());
                        for (std::string_view verb : {"reads ", "says ", "shows ", "lists "}) {
                            if (starts_with(r2, verb)) {
                                size_t p_off = ie + 3 + noun_p.size() + verb.size();
                                if (match_ph_price_at(clause, p_off, pe) && pe == clause.size()) {
                                    return std::string(clause.substr(0, ie)) + " costs " +
                                           std::string(clause.substr(p_off, pe - p_off));
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    // 3. (?:there's|there is|we get) ({RATE}) off (.+)
    for (std::string_view pfx : {"there's ", "there is ", "we get "}) {
        if (starts_with(clause, pfx) && match_ph_rate_at(clause, pfx.size(), pe) &&
            starts_with(clause.substr(pe), " off ") && pe + 5 < clause.size()) {
            return std::string(clause.substr(pfx.size(), pe - pfx.size())) + " off " +
                   std::string(clause.substr(pe + 5));
        }
    }
    // 4. ({ITEM}) (?:is|are) ({RATE}) off (except universal)
    if (match_ph_item_at(clause, 0, ends)) {
        for (size_t ie : ends) {
            std::string_view item_s = clause.substr(0, ie);
            for (std::string_view cop : {" is ", " are "}) {
                if (starts_with(clause.substr(ie), cop) &&
                    match_ph_rate_at(clause, ie + cop.size(), pe) &&
                    clause.substr(pe) == " off") {
                    if (item_s != "everything" && item_s != "all items" &&
                        item_s != "all products" && item_s != "every item") {
                        return std::string(clause.substr(ie + cop.size(), pe - (ie + cop.size()))) +
                               " off " + std::string(item_s);
                    }
                }
            }
        }
    }
    // 5. (?:only )?(?:with|upon presenting|on presentation of) ({TOKEN}),? (.+)
    {
        size_t p = starts_with(clause, "only ") ? 5 : 0;
        for (std::string_view pfx : {"with ", "upon presenting ", "on presentation of "}) {
            if (starts_with(clause.substr(p), pfx) && match_ph_token_at(clause, p + pfx.size(), pe)) {
                size_t q = pe;
                if (q < clause.size() && clause[q] == ',') ++q;
                if (q < clause.size() && clause[q] == ' ' && q + 1 < clause.size()) {
                    std::string_view tok = clause.substr(p + pfx.size(), pe - (p + pfx.size()));
                    std::string_view rest = clause.substr(q + 1);
                    return ph_assertion(rest) + ". " + std::string(tok) + " is required";
                }
            }
        }
    }
    // 6. (?:present|show|bring) ({TOKEN}) (?:and|to get) (.+)
    for (std::string_view pfx : {"present ", "show ", "bring "}) {
        if (starts_with(clause, pfx) && match_ph_token_at(clause, pfx.size(), pe)) {
            std::string_view tok = clause.substr(pfx.size(), pe - pfx.size());
            for (std::string_view conn : {" and ", " to get "}) {
                if (starts_with(clause.substr(pe), conn) && pe + conn.size() < clause.size()) {
                    return ph_assertion(clause.substr(pe + conn.size())) + ". " + std::string(tok) + " is required";
                }
            }
        }
    }
    // 7. (?:the cashier|the store|the shop) (?:has accepted|accepted) (my (?:valid |matching |promotional )?(?:coupon|voucher|code|card))
    for (std::string_view subj : {"the cashier ", "the store ", "the shop "}) {
        if (starts_with(clause, subj)) {
            std::string_view r1 = clause.substr(subj.size());
            for (std::string_view verb : {"has accepted ", "accepted "}) {
                if (starts_with(r1, verb)) {
                    std::string_view tok = r1.substr(verb.size());
                    if (starts_with(tok, "my ")) {
                        std::string_view t2 = tok.substr(3);
                        for (std::string_view mod : {"valid ", "matching ", "promotional "}) {
                            if (starts_with(t2, mod)) { t2.remove_prefix(mod.size()); break; }
                        }
                        if (t2 == "coupon" || t2 == "voucher" || t2 == "code" || t2 == "card") {
                            return "i have " + std::string(tok);
                        }
                    }
                }
            }
        }
    }
    // 8. (everything|all items|all products) but (.+?) (is|are) ({RATE}) off
    for (std::string_view u : {"everything but ", "all items but ", "all products but "}) {
        if (starts_with(clause, u)) {
            std::string_view u_word = u.substr(0, u.size() - 5);
            for (size_t i = u.size() + 1; i < clause.size(); ++i) {
                for (std::string_view cop : {" is ", " are "}) {
                    if (starts_with(clause.substr(i), cop) &&
                        match_ph_rate_at(clause, i + cop.size(), pe) &&
                        clause.substr(pe) == " off") {
                        std::string_view exc = clause.substr(u.size(), i - u.size());
                        std::string_view cop_word = cop.substr(1, cop.size() - 2);
                        std::string_view rate_s = clause.substr(i + cop.size(), pe - (i + cop.size()));
                        return std::string(u_word) + " " + std::string(cop_word) + " " +
                               std::string(rate_s) + " off except " + std::string(exc);
                    }
                }
            }
        }
    }
    // 9. ({RATE}) off (?:throughout|across) the (?:whole |entire )?(?:store|shop), (.+?) (included|excluded)
    if (match_ph_rate_at(clause, 0, pe)) {
        std::string_view rate_s = clause.substr(0, pe);
        std::string_view rem = clause.substr(pe);
        for (std::string_view pfx : {" off throughout the ", " off across the "}) {
            if (starts_with(rem, pfx)) {
                std::string_view r2 = rem.substr(pfx.size());
                if (starts_with(r2, "whole ")) r2.remove_prefix(6);
                else if (starts_with(r2, "entire ")) r2.remove_prefix(7);
                for (std::string_view stw : {"store, ", "shop, "}) {
                    if (starts_with(r2, stw)) {
                        std::string_view r3 = r2.substr(stw.size());
                        if (ends_with(r3, " included") && r3.size() > 9) {
                            return "everything is " + std::string(rate_s) + " off. the discount includes " +
                                   std::string(r3.substr(0, r3.size() - 9));
                        }
                        if (ends_with(r3, " excluded") && r3.size() > 9) {
                            return "everything is " + std::string(rate_s) + " off. the discount excludes " +
                                   std::string(r3.substr(0, r3.size() - 9));
                        }
                    }
                }
            }
        }
    }
    return std::string(clause);
}

std::string retail_canonical_prompt(std::string_view prompt) {
    std::string text = collapse_ws(replace_all(replace_all(ascii_tolower(prompt), "\xe2\x80\x99", "'"),
                                               "\xe2\x80\x98", "'"));
    if (utf8_length(text) > 1000 || std::count(text.begin(), text.end(), '?') != 1 ||
        text.empty() || text.back() != '?') {
        return std::string(prompt);
    }
    // Remove attribution on standalone quoted sign:
    // (?:^|(?<=[.!;])\s+)(?:the|a) (?:sign|notice) (?:reads|says) (['"])([^'".!?;]+)\.?\1\.?(?=\s|$)
    {
        std::string out;
        out.reserve(text.size());
        size_t i = 0;
        while (i < text.size()) {
            bool can_match = false;
            size_t attr_start = i;
            if (i == 0) {
                can_match = true;
            } else if ((text[i - 1] == '.' || text[i - 1] == '!' || text[i - 1] == ';') && is_ascii_space(text[i])) {
                size_t p = i;
                while (p < text.size() && is_ascii_space(text[p])) ++p;
                attr_start = p;
                can_match = true;
            }
            bool matched = false;
            if (can_match) {
                std::string_view rem = std::string_view(text).substr(attr_start);
                for (std::string_view lead : {"the sign reads ", "the sign says ", "the notice reads ",
                                              "the notice says ", "a sign reads ", "a sign says ",
                                              "a notice reads ", "a notice says "}) {
                    if (starts_with(rem, lead) && rem.size() > lead.size() + 2) {
                        char qch = rem[lead.size()];
                        if (qch == '\'' || qch == '"') {
                            size_t q_inner = lead.size() + 1;
                            size_t p = q_inner;
                            while (p < rem.size() && rem[p] != '\'' && rem[p] != '"' &&
                                   rem[p] != '.' && rem[p] != '!' && rem[p] != '?' && rem[p] != ';') {
                                ++p;
                            }
                            if (p > q_inner) {
                                size_t end_inner = p;
                                if (p < rem.size() && rem[p] == '.') ++p;
                                if (p < rem.size() && rem[p] == qch) {
                                    ++p;
                                    if (p < rem.size() && rem[p] == '.') ++p;
                                    if (p == rem.size() || is_ascii_space(rem[p])) {
                                        out += " ";
                                        out.append(rem.substr(q_inner, end_inner - q_inner));
                                        out += ".";
                                        i = attr_start + p;
                                        matched = true;
                                    }
                                }
                            }
                        }
                        break;
                    }
                }
            }
            if (!matched) out.push_back(text[i++]);
        }
        text = std::move(out);
    }

    // Split text[:-1] on (?<!\d)\.|\.(?!\d)|[;!]
    std::string_view body = std::string_view(text).substr(0, text.size() - 1);
    std::vector<std::string> parts;
    size_t seg = 0;
    for (size_t i = 0; i <= body.size(); ++i) {
        bool is_sep = (i == body.size());
        if (!is_sep) {
            if (body[i] == ';' || body[i] == '!') is_sep = true;
            else if (body[i] == '.') {
                bool prev_d = (i > 0 && is_ascii_digit(body[i - 1]));
                bool next_d = (i + 1 < body.size() && is_ascii_digit(body[i + 1]));
                if (!(prev_d && next_d)) is_sep = true;
            }
        }
        if (is_sep) {
            std::string piece = trim_ws(body.substr(seg, i - seg));
            if (!piece.empty()) parts.push_back(std::move(piece));
            seg = i + 1;
        }
    }
    if (parts.empty()) return std::string(prompt);

    std::string query = std::move(parts.back());
    parts.pop_back();
    // what(?:'s| is) ({ITEM}) going to cost(?: me)? | what will ({ITEM}) cost me
    {
        std::vector<size_t> ends;
        for (std::string_view pfx : {"what's ", "what is "}) {
            if (starts_with(query, pfx) && match_ph_item_at(query, pfx.size(), ends)) {
                for (size_t ie : ends) {
                    std::string_view tail = std::string_view(query).substr(ie);
                    if (tail == " going to cost" || tail == " going to cost me") {
                        query = "what is the final price of " +
                                query.substr(pfx.size(), ie - pfx.size());
                        break;
                    }
                }
            }
        }
        if (starts_with(query, "what will ") && match_ph_item_at(query, 10, ends)) {
            for (size_t ie : ends) {
                if (std::string_view(query).substr(ie) == " cost me") {
                    query = "what is the final price of " + query.substr(10, ie - 10);
                    break;
                }
            }
        }
    }

    std::string out;
    for (const auto &p : parts) {
        if (!out.empty()) out += ". ";
        out += ph_assertion(p);
    }
    if (!out.empty()) out += ". ";
    out += query;
    out += "?";
    return out;
}

json phrasing_predict(const RetailContextModel &scope, std::string_view prompt) {
    std::string clean = retail_canonical_prompt(prompt);
    json result = scope.predict(clean);
    if (ascii_tolower(clean) != ascii_tolower(prompt)) {
        json new_trace = json::array();
        new_trace.push_back({{"context", "retail.clause_forms"}, {"status", "parsed"}, {"detail", clean}});
        for (auto &t : result["trace"]) new_trace.push_back(std::move(t));
        result["trace"] = std::move(new_trace);
    }
    return result;
}

/* ============================================================================
 * Retail Subcall & Retail Live (moc_retail_subcall.py, moc_retail_live.py)
 * ============================================================================ */

constexpr const char *kRetailRole = "discounted_price";
constexpr const char *kRetailInput = "eligible_item_price,percent";
constexpr const char *kRetailOutput = "discounted_item_price";
constexpr int kFallbackTokens = 2048;
constexpr const char *kFallbackInstruction =
    "Use only conditions explicitly established for the buyer. If a condition is unresolved, "
    "give the possible outcomes and what determines which applies. Keep your final answer to two sentences.";

json retail_target_contract() {
    return json{
        {"domain", "percentage_change"},
        {"policy", kPctEquationPolicy},
        {"bank", kPctBankDigest},
        {"operation", "remaining"},
        {"format", "worked_value"},
        {"arguments", json::array({"base quantity", "percent rate", "unit"})},
        {"graph_schema", kExprDagSchema},
    };
}

bool retail_live_gate(std::string_view prompt) {
    // MONEY: [$€]|\b(?:dollars?|euros?)\b
    bool has_money = (prompt.find('$') != std::string_view::npos) ||
                     (prompt.find("\xe2\x82\xac") != std::string_view::npos) ||
                     has_word_ci(prompt, "dollar") || has_word_ci(prompt, "dollars") ||
                     has_word_ci(prompt, "euro") || has_word_ci(prompt, "euros");
    if (!has_money) return false;
    // RATE: \d\s*(?:%|percent\b)
    bool has_rate = false;
    for (size_t i = 0; i < prompt.size(); ++i) {
        if (is_ascii_digit(prompt[i])) {
            size_t p = i + 1;
            while (p < prompt.size() && is_ascii_space(prompt[p])) ++p;
            if (p < prompt.size() && prompt[p] == '%') { has_rate = true; break; }
            if (p + 7 <= prompt.size() && iequals_ascii(prompt.substr(p, 7), "percent") &&
                (p + 7 == prompt.size() || !is_ascii_word(prompt[p + 7]))) {
                has_rate = true;
                break;
            }
        }
    }
    if (!has_rate) return false;
    // OFFER: \b(?:off|discount|sale|markdown|rebate|coupon|voucher|shopwide|storewide|checkout|offer|eligible|excludes?)\b
    static const std::array<std::string_view, 14> kOffers = {
        "off", "discount", "sale", "markdown", "rebate", "coupon", "voucher",
        "shopwide", "storewide", "checkout", "offer", "eligible", "exclude", "excludes",
    };
    for (auto w : kOffers) if (has_word_ci(prompt, w)) return true;
    return false;
}

std::optional<fs::path> resolve_scope_bin(const char *store_path) {
    if (!store_path || !*store_path) return std::nullopt;
    std::error_code ec;
    fs::path p(store_path);
    if (fs::is_regular_file(p, ec)) return p;
    if (!fs::is_directory(p, ec)) return std::nullopt;
    if (fs::is_regular_file(p / "scope.bin", ec)) return p / "scope.bin";
    if (fs::is_regular_file(p / "offer-scope" / "scope.bin", ec)) return p / "offer-scope" / "scope.bin";
    fs::path studies = p / "offer-scope" / "studies";
    if (fs::is_directory(studies, ec)) {
        fs::path best;
        fs::file_time_type best_t{};
        for (const auto &entry : fs::directory_iterator(studies, ec)) {
            fs::path cand = entry.path() / "scope.bin";
            if (fs::is_regular_file(cand, ec)) {
                auto t = fs::last_write_time(cand, ec);
                if (best.empty() || t > best_t) {
                    best = cand;
                    best_t = t;
                }
            }
        }
        if (!best.empty()) return best;
    }
    return std::nullopt;
}

/* Checked observation matching scripts/compile-retail-context.py::checked() */
json check_retail_compile_observation(const json &row, const json &raw, const json &identity) {
    if (!raw.is_object() ||
        raw.value("identity", json{}) != identity ||
        raw.value("case_id", "") != row.at("id").get<std::string>() ||
        raw.value("family", "") != row.at("family").get<std::string>() ||
        raw.value("prompt", "") != row.at("prompt").get<std::string>() ||
        raw.value("route", "") != "inkling" ||
        raw.value("finish_reason", "") != "eos" ||
        !raw.contains("id") || !raw["id"].is_string() || raw["id"].get<std::string>().empty() ||
        raw.value("decode_rows", 0) <= 0 ||
        raw.value("prompt_rows", 0) <= 0) {
        throw ValueError("No independent untruncated matching observation");
    }
    std::string prompt = row.at("prompt").get<std::string>();
    json parsed = retail_context_read(prompt);
    json reply = json::parse(raw.at("answer").get<std::string>());
    if (!reply.is_object() || reply.size() != 5 ||
        !reply.contains("target") || !reply.contains("scope") || !reply.contains("exception") ||
        !reply.contains("applies") || !reply.contains("price")) {
        throw ValueError("Incomplete evidence schema");
    }
    for (const char *k : {"target", "scope", "exception", "applies"}) {
        if (reply[k] != row.at(k)) {
            throw ValueError(std::string("Teacher ") + k + " disagrees with independent lesson");
        }
    }
    if (reply["target"] != parsed["priced_item"]) {
        throw ValueError("The independently requested target is not grounded in the parser");
    }
    json excluded = json::array();
    for (const auto &r : parsed["relations"]) {
        if (r["relation"] == "excludes") excluded.push_back(r["target"]);
    }
    json exp_exc = (reply["exception"] == "none") ? json::array() : json::array({reply["exception"]});
    if (excluded != exp_exc) {
        throw ValueError("The parser exception does not reproduce the grounded teacher exception");
    }
    if ((reply["scope"] == "all") != (parsed["signature"][0] == "all")) {
        throw ValueError("Disagreement on the scope universe");
    }
    auto pwords = split_ws(ascii_tolower(prompt));
    for (const char *k : {"target", "exception"}) {
        std::string val = reply[k].get<std::string>();
        if (val != "none") {
            bool found = false;
            for (const auto &w : pwords) {
                if (w == val || rstrip_chars(w, ".,?!") == val) { found = true; break; }
            }
            if (!found) throw ValueError(std::string("Ungrounded ") + k);
        }
    }
    BigRat base = BigRat::parse(parsed["bindings"]["base"].get<std::string>());
    BigRat rate = BigRat::parse(parsed["bindings"]["rate"].get<std::string>());
    BigRat reference = (row.at("applies") == "yes") ? (base * (BigRat(1) - rate / BigRat(100))) : base;
    std::string reply_price_s = reply["price"].is_string() ? reply["price"].get<std::string>() : reply["price"].dump();
    std::string row_price_s = row.at("price").is_string() ? row.at("price").get<std::string>() : row.at("price").dump();
    if (BigRat::parse(reply_price_s) != reference || BigRat::parse(row_price_s) != reference) {
        throw ValueError("Price differs from independently recomputed amount");
    }
    return json{
        {"id", row["id"]},
        {"family", row["family"]},
        {"signature", json::array({parsed["signature"][0], parsed["signature"][1]})},
        {"label", row["applies"]},
        {"prompt_sha256", sha256_hex(prompt)},
        {"answer_sha256", sha256_hex(raw.at("answer").get<std::string>())},
        {"teacher_id", raw["id"]},
        {"fixed_inputs", json::array({parsed["priced_item"], base.to_fraction_string(),
                                      rate.to_fraction_string(), parsed["bindings"]["unit"]})},
    };
}

} // namespace

} // namespace anpm::retail

/* ============================================================================
 * C ABI Exports (src/retail_context.cpp)
 * ============================================================================ */

using namespace anpm::retail;

extern "C" {

int anpm_offer_scope_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_offer_scope_parse");
        return -1;
    }
    try {
        json parsed = offer_scope_scene(prompt);
        *json_out = dup_string(parsed.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const ValueError &exc) {
        set_error(exc.what());
        return 0;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_offer_scope_eval(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_offer_scope_eval");
        return -1;
    }
    try {
        ScopeModel model;
        if (auto bin = resolve_scope_bin(store_path)) {
            model = ScopeModel::load(*bin);
        }
        json res = model.predict(prompt);
        *json_out = dup_string(res.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_retail_phrasing_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_retail_phrasing_parse");
        return -1;
    }
    try {
        std::string clean = retail_canonical_prompt(prompt);
        bool changed = (ascii_tolower(clean) != ascii_tolower(prompt));
        json parsed = nullptr;
        json err = nullptr;
        try {
            parsed = retail_context_read(clean);
        } catch (const ValueError &exc) {
            err = exc.what();
        }
        json out = {
            {"canonical_prompt", clean},
            {"changed", changed},
            {"parsed", std::move(parsed)},
            {"error", std::move(err)},
        };
        *json_out = dup_string(out.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_retail_context_lookup(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_retail_context_lookup");
        return -1;
    }
    try {
        RetailContextModel model;
        bool use_phrasing = false;
        if (store_path && *store_path) {
            std::error_code ec;
            fs::path p(store_path);
            if (fs::is_regular_file(p, ec)) {
                model = RetailContextModel::load(p);
            } else if (fs::is_directory(p, ec)) {
                fs::path marker = p / "retail-context" / "active.json";
                if (fs::is_regular_file(marker, ec)) {
                    Bytes raw = read_file_bytes(marker);
                    json info = json::parse(raw.begin(), raw.end());
                    std::string key = info.at("parent").at("checkpoint_sha256").get<std::string>();
                    if (!is_hex64(key)) throw ValueError("Invalid retail checkpoint identity");
                    model = RetailContextModel::load(p / "retail-context" / key / "retail.bin");
                    use_phrasing = info["parent"].contains("clause_reader");
                } else if (fs::is_regular_file(p / "retail.bin", ec)) {
                    model = RetailContextModel::load(p / "retail.bin");
                }
            }
        }
        json res = use_phrasing ? phrasing_predict(model, prompt) : model.predict(prompt);
        *json_out = dup_string(res.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_retail_context_compile(const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_retail_context_compile");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        if (!req.is_object()) {
            set_error("req_json must be a JSON object");
            return -1;
        }
        std::string mode = req.value("mode", "");
        if (mode.empty()) {
            if (req.contains("inherited_path") || req.contains("study_dir") ||
                req.contains("observations") || req.contains("rules")) {
                mode = "retail_context";
            } else {
                mode = "offer_scope";
            }
        }

        if (mode == "offer_scope") {
            ScopeModel model;
            if (req.contains("existing_path") && req["existing_path"].is_string() &&
                !req["existing_path"].get<std::string>().empty()) {
                model = ScopeModel::load(req["existing_path"].get<std::string>());
            }
            json families = json::array();
            if (req.contains("families") && req["families"].is_array()) {
                families = req["families"];
            } else if (req.contains("receipts") && req["receipts"].is_array()) {
                families.push_back(req["receipts"]);
            }
            size_t total_supported = 0;
            for (const auto &fam : families) {
                json qual_fam = json::array();
                for (const auto &r : fam) {
                    if (r.contains("native")) {
                        qual_fam.push_back(ScopeModel::qualify_receipt(
                            r.at("prompt").get<std::string>(),
                            r.at("native"),
                            r.at("expected_applies"),
                            r.contains("expected_price") ? r["expected_price"] : json(nullptr)));
                    } else {
                        qual_fam.push_back(r);
                    }
                }
                total_supported += model.learn_family(qual_fam);
            }
            if (req.contains("output_path") && req["output_path"].is_string() &&
                !req["output_path"].get<std::string>().empty()) {
                model.dump(req["output_path"].get<std::string>());
            }
            Bytes packed = model.pack();
            json out = {
                {"format", "AOSC1"},
                {"supported_count", total_supported},
                {"rule_count", model.rules.size()},
                {"bytes", packed.size()},
                {"sha256", sha256_hex(packed.data(), packed.size())},
            };
            *json_out = dup_string(out.dump());
            if (!*json_out) { set_error("Out of memory"); return -1; }
            return 1;
        }

        if (mode == "retail_context") {
            ScopeModel inh;
            std::string inh_sha;
            if (req.contains("inherited_path") && req["inherited_path"].is_string() &&
                !req["inherited_path"].get<std::string>().empty()) {
                fs::path ip = req["inherited_path"].get<std::string>();
                Bytes ib = read_file_bytes(ip);
                inh_sha = sha256_hex(ib.data(), ib.size());
                inh = ScopeModel::unpack(ib.data(), ib.size());
            }
            RetailContextModel model(std::move(inh));
            json sources = json::array();
            json rows_report = json::array();
            int64_t training_positions = 0;

            if (req.contains("study_dir") && req["study_dir"].is_string()) {
                fs::path study_dir(req["study_dir"].get<std::string>());
                Bytes id_bytes = read_file_bytes(study_dir / "identity.json");
                json identity = json::parse(id_bytes.begin(), id_bytes.end());
                json train_examples;
                if (req.contains("train_examples") && req["train_examples"].is_array()) {
                    train_examples = req["train_examples"];
                } else if (req.contains("train_path") && req["train_path"].is_string()) {
                    Bytes tb = read_file_bytes(req["train_path"].get<std::string>());
                    train_examples = json::parse(tb.begin(), tb.end()).at("examples");
                } else {
                    throw ValueError("study_dir compilation requires train_path or train_examples");
                }
                std::set<std::string> seen;
                for (const auto &row : train_examples) {
                    std::string rid = row.at("id").get<std::string>();
                    Bytes rb = read_file_bytes(study_dir / "observations" / (rid + ".json"));
                    json raw = json::parse(rb.begin(), rb.end());
                    std::string tid = raw.at("id").get<std::string>();
                    if (!seen.insert(tid).second) throw ValueError("Teacher request reused");
                    int64_t pos_cnt = raw.value("positions", 0);
                    training_positions += pos_cnt;
                    json res = {{"id", rid}, {"positions", pos_cnt}, {"teacher_id", tid}};
                    try {
                        json rec = check_retail_compile_observation(row, raw, identity);
                        sources.push_back(rec);
                        res["status"] = "qualified";
                        res["receipt"] = std::move(rec);
                    } catch (const std::exception &exc) {
                        res["status"] = "rejected";
                        res["reason"] = exc.what();
                    }
                    rows_report.push_back(std::move(res));
                }
            } else if (req.contains("observations") && req["observations"].is_array()) {
                std::set<std::string> seen;
                for (const auto &obs : req["observations"]) {
                    if (obs.contains("row") && obs.contains("raw") && obs.contains("identity")) {
                        const auto &raw = obs["raw"];
                        std::string tid = raw.at("id").get<std::string>();
                        if (!seen.insert(tid).second) throw ValueError("Teacher request reused");
                        training_positions += raw.value("positions", 0);
                        try {
                            json rec = check_retail_compile_observation(obs["row"], raw, obs["identity"]);
                            sources.push_back(std::move(rec));
                            rows_report.push_back({{"id", obs["row"]["id"]}, {"status", "qualified"}});
                        } catch (const std::exception &exc) {
                            rows_report.push_back({{"id", obs["row"].value("id", "")},
                                                   {"status", "rejected"}, {"reason", exc.what()}});
                        }
                    } else {
                        // Already checked receipt object
                        sources.push_back(obs);
                        rows_report.push_back({{"id", obs.value("id", "")}, {"status", "qualified"}});
                    }
                }
            }

            // Replicated contrast rule admission across >= 2 independent families
            if (!sources.empty()) {
                struct CandEntry { std::string family, src_sha, cnt_sha; };
                std::map<RcRuleKey, std::vector<CandEntry>> candidates;
                for (size_t i = 0; i < sources.size(); ++i) {
                    const auto &src = sources[i];
                    for (size_t j = 0; j < sources.size(); ++j) {
                        const auto &cnt = sources[j];
                        if (src["family"] == cnt["family"] &&
                            src["fixed_inputs"] == cnt["fixed_inputs"] &&
                            src["label"] != cnt["label"]) {
                            int diff = (src["signature"][0] != cnt["signature"][0]) +
                                       (src["signature"][1] != cnt["signature"][1]);
                            if (diff == 1) {
                                RcRuleKey key{
                                    src["signature"][0].get<std::string>(),
                                    src["signature"][1].get<std::string>(),
                                    src["label"].get<std::string>(),
                                };
                                candidates[key].push_back({
                                    src["family"].get<std::string>(),
                                    src["prompt_sha256"].get<std::string>(),
                                    cnt["prompt_sha256"].get<std::string>(),
                                });
                            }
                        }
                    }
                }
                for (const auto &[key, ev] : candidates) {
                    std::set<std::string> fams;
                    for (const auto &e : ev) fams.insert(e.family);
                    if (fams.size() >= 2) {
                        auto &dest = model.rules[key];
                        for (const auto &e : ev) dest.emplace(e.src_sha, e.cnt_sha);
                    }
                }
            }

            if (req.contains("rules") && req["rules"].is_array()) {
                for (const auto &r : req["rules"]) {
                    RcRuleKey key{
                        r.at("membership").get<std::string>(),
                        r.at("exception").get<std::string>(),
                        r.at("label").get<std::string>(),
                    };
                    model.rules[key].emplace(r.at("case_sha256").get<std::string>(),
                                             r.at("counter_sha256").get<std::string>());
                }
            }

            if (req.contains("output_path") && req["output_path"].is_string() &&
                !req["output_path"].get<std::string>().empty()) {
                model.dump(req["output_path"].get<std::string>());
            }
            Bytes packed = model.pack();
            json learned_states = json::array();
            for (const auto &[k, v] : model.rules) {
                learned_states.push_back({
                    {"membership", k.membership},
                    {"exception", k.exception},
                    {"label", k.label},
                    {"pairs", v.size()},
                });
            }
            json out = {
                {"format", "ARSC1"},
                {"qualified", sources.size()},
                {"rejected", rows_report.size() >= sources.size() ? rows_report.size() - sources.size() : 0},
                {"training_positions", training_positions},
                {"learned_states", std::move(learned_states)},
                {"inherited_states", model.inherited.rules.size()},
                {"inherited_sha256", inh_sha},
                {"bytes", packed.size()},
                {"sha256", sha256_hex(packed.data(), packed.size())},
            };
            *json_out = dup_string(out.dump());
            if (!*json_out) { set_error("Out of memory"); return -1; }
            return 1;
        }

        set_error("Unknown compile mode: " + mode);
        return -1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_retail_live_serve(const char *store_path, const char *prompt,
                           const char *reference_iso, const char *quote_json,
                           char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_retail_live_serve");
        return -1;
    }
    try {
        if (!retail_live_gate(prompt)) return 0;
        fs::path store_dir(store_path);
        fs::path base = store_dir / "retail-context";
        fs::path marker = base / "active.json";
        std::error_code ec;
        if (!fs::exists(marker, ec)) return 0;

        json target = retail_target_contract();
        json result;
        try {
            Bytes mraw = read_file_bytes(marker);
            json info = json::parse(mraw.begin(), mraw.end());
            if (!info.is_object() || !info.contains("parent") || !info["parent"].is_object() ||
                !info.contains("readers") || !info["readers"].is_object()) {
                throw ValueError("Invalid retail active checkpoint metadata");
            }
            std::string key = info["parent"].at("checkpoint_sha256").get<std::string>();
            if (!is_hex64(key)) throw ValueError("Invalid retail checkpoint identity");
            fs::path checkpoint = base / key / "retail.bin";
            Bytes ck_bytes = read_file_bytes(checkpoint);
            std::string ck_sha = sha256_hex(ck_bytes.data(), ck_bytes.size());

            json expected_parent = {
                {"domain", "retail_offer_scope"},
                {"checkpoint_sha256", ck_sha},
            };
            if (auto ph_file = find_repo_file("scripts/moc_retail_phrasing.py")) {
                Bytes pb = read_file_bytes(*ph_file);
                expected_parent["clause_reader"] = sha256_hex(pb.data(), pb.size());
                if (info["parent"] != expected_parent) {
                    throw ValueError("Retail checkpoint or reader differs from the validated version");
                }
                for (auto it = info["readers"].begin(); it != info["readers"].end(); ++it) {
                    auto rf = find_repo_file("scripts/" + it.key());
                    if (!rf) throw ValueError("Retail checkpoint or reader differs from the validated version");
                    Bytes rb = read_file_bytes(*rf);
                    if (sha256_hex(rb.data(), rb.size()) != it.value().get<std::string>()) {
                        throw ValueError("Retail checkpoint or reader differs from the validated version");
                    }
                }
            } else {
                // Offline environment without scripts/: still verify checkpoint digest & clause_reader match
                if (info["parent"].value("domain", "") != "retail_offer_scope" ||
                    info["parent"].value("checkpoint_sha256", "") != ck_sha) {
                    throw ValueError("Retail checkpoint or reader differs from the validated version");
                }
                if (info["readers"].contains("moc_retail_phrasing.py") &&
                    info["parent"].value("clause_reader", std::string{}) !=
                        info["readers"].value("moc_retail_phrasing.py", std::string{})) {
                    throw ValueError("Retail checkpoint or reader differs from the validated version");
                }
            }
            json parent = info["parent"];
            RetailContextModel rc_model = RetailContextModel::load(checkpoint);

            auto t_start = std::chrono::steady_clock::now();
            json route = phrasing_predict(rc_model, prompt);
            result = {
                {"served", false},
                {"answer", nullptr},
                {"bindings", route.value("bindings", json(nullptr))},
                {"reason", route.at("reason")},
                {"relations", route.value("relations", json::array())},
                {"signature", route.value("signature", json(nullptr))},
                {"applies", route.value("applies", json(nullptr))},
                {"context_trace", route.value("trace", json::array())},
                {"node_trace", json::array()},
                {"calls", json::array()},
            };
            if (route.value("serve", false)) {
                const json &bindings = route.at("bindings");
                std::string op = bindings.value("operation", "");
                std::string u = bindings.value("unit", "");
                std::optional<json> rec;
                if (op == "remaining" && (u == "dollars" || u == "euros") &&
                    link_resolve(store_dir.string(), parent, kRetailRole, target, kRetailInput, kRetailOutput)) {
                    StoreHandle store(store_path);
                    rec = store_lookup_execution(store.handle, target);
                }
                if (!rec || !rec->contains("graph") || !(*rec)["graph"].is_object() ||
                    (*rec)["graph"].value("schema", "") != kExprDagSchema) {
                    result["reason"] = "The scope evidence qualified but the admitted price pathway or typed link is unavailable.";
                } else {
                    std::string target_id = contract_id_hex(target);
                    json ntrace = json::array();
                    auto [ans, _val] = execute_teacher_graph((*rec)["graph"], bindings, &ntrace, target_id);
                    result["answer"] = ans;
                    result["served"] = true;
                    result["node_trace"] = std::move(ntrace);
                    result["calls"].push_back({
                        {"parent", contract_id_hex(parent)},
                        {"target", target_id},
                        {"role", kRetailRole},
                        {"input_type", kRetailInput},
                        {"output_type", kRetailOutput},
                    });
                }
            }
            auto t_end = std::chrono::steady_clock::now();
            result["elapsed_ms"] =
                static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(t_end - t_start).count()) / 1e6;
        } catch (const std::exception &exc) {
            result = {
                {"served", false},
                {"reason", exc.what()},
                {"context_trace", json::array()},
                {"calls", json::array()},
                {"node_trace", json::array()},
                {"bindings", nullptr},
            };
        }

        json stages = json::array();
        const auto &ctrace = result.at("context_trace");
        for (size_t i = 0; i < ctrace.size(); ++i) {
            stages.push_back({
                {"name", "retail_context_" + std::to_string(i)},
                {"label", ctrace[i].at("context")},
                {"status", ctrace[i].at("status")},
                {"details", {{"evidence", ctrace[i].at("detail")}}},
            });
        }

        json run = {
            {"prompt", std::string(prompt)},
            {"variant", "retail_context"},
            {"skill", "retail_offer_scope"},
            {"bindings", result["bindings"].is_null() ? json::object() : result["bindings"]},
            {"graph", {{"primitives", json::object()}}},
            {"training_junctions", json::array()},
            {"reason", result.at("reason")},
            {"context_trace", result},
            {"accepted", false},
        };
        if (reference_iso && *reference_iso) run["reference"] = reference_iso;

        if (result.value("served", false)) {
            stages.push_back({
                {"name", "admission"},
                {"label", "Retail scope supplied the price and rate"},
                {"status", "ok"},
                {"details", {{"kind", "hit"}, {"contract", target}, {"execution_route", "ANPM only"}}},
            });
            stages.push_back({
                {"name", "context_call"},
                {"label", "Retail dendrite supplied the percentage inputs"},
                {"status", "ok"},
                {"details", {{"calls", result["calls"]}, {"inputs", result["bindings"]}}},
            });
            json prog = json::array();
            for (const auto &node : result["node_trace"]) {
                json det = node;
                det["candidate_only"] = false;
                stages.push_back({
                    {"name", node.at("name")},
                    {"label", node.at("operation")},
                    {"status", "ok"},
                    {"details", std::move(det)},
                });
                prog.push_back(node.at("operation"));
            }
            run["accepted"] = true;
            run["route"] = "moc";
            run["route_kind"] = "anpm_only";
            run["execution_route"] = "ANPM only";
            run["answer"] = result.at("answer");
            run["program"] = std::move(prog);
            run["prompt_rows"] = 0;
            run["decode_rows"] = 0;
            stages.push_back({
                {"name", "native"},
                {"label", "Inkling inference"},
                {"status", "skipped"},
                {"details", {{"execution", result.at("reason")}}},
            });
            stages.push_back({
                {"name", "finish"},
                {"label", "Answer from the percentage pathway"},
                {"status", "ok"},
                {"details", {{"answer", run["answer"]}}},
            });
        } else {
            stages.push_back({
                {"name", "admission"},
                {"label", "Retail context deferred to Inkling"},
                {"status", "miss"},
                {"details", {{"kind", "miss"}, {"reason", result.at("reason")}}},
            });
            std::string teacher_prompt = std::string(prompt) + " " + kFallbackInstruction;
            std::string tp_sha = sha256_hex(teacher_prompt);
            run["fallback_prompt"] = teacher_prompt;
            run["fallback_teacher_prompt_sha256"] = tp_sha;
            run["fallback_token_budget"] = kFallbackTokens;

            auto fb_start = std::chrono::steady_clock::now();
            try {
                json raw;
                if (quote_json && *quote_json) {
                    raw = json::parse(quote_json);
                    if (raw.is_object() && raw.contains("error") && raw["error"].is_string()) {
                        throw std::runtime_error(raw["error"].get<std::string>());
                    }
                } else {
                    json ask_req = {
                        {"prompt", teacher_prompt},
                        {"save", false},
                        {"max_tokens", kFallbackTokens},
                    };
                    std::string req_s = ask_req.dump();
                    TransportStr resp_out;
                    if (anpm_native_ask(req_s.c_str(), nullptr, nullptr, resp_out.out()) != 1 || !resp_out.p) {
                        const char *err = anpm_transport_last_error();
                        throw std::runtime_error(err && *err ? err : "Native Inkling fallback failed");
                    }
                    raw = json::parse(resp_out.sv());
                }
                auto fb_end = std::chrono::steady_clock::now();
                double fb_ms =
                    static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(fb_end - fb_start).count()) /
                    1e6;
                std::string finish = raw.value("finish_reason", "unknown");
                std::string ans_s = raw.contains("answer") && raw["answer"].is_string()
                                        ? raw["answer"].get<std::string>()
                                        : "";
                bool visible = !trim_ws(ans_s).empty();
                bool exhausted = (finish == "limit" || finish == "length" || finish == "max_tokens");
                std::string status = !visible ? "empty" : exhausted ? "truncated" : "complete";
                run["route"] = "inkling";
                run["route_kind"] = "fallback";
                run["execution_route"] = "ANPM \xe2\x86\x92 Inkling fallback";
                run["fallback_status"] = status;
                run["fallback_finish_reason"] = finish;
                run["fallback_engine_timings"] = raw.value("engine_timings", json(nullptr));
                run["ordinary_request_id"] = raw.at("id");
                run["answer"] = ans_s;
                run["prompt_rows"] = raw.at("prompt_rows");
                run["decode_rows"] = raw.at("decode_rows");
                run["ordinary_wall_ms"] = fb_ms;
                std::string lbl = (status == "complete") ? "Inkling answered after the scope check"
                                : (status == "truncated") ? "Inkling returned a truncated answer"
                                : "Inkling returned no visible answer";
                stages.push_back({
                    {"name", "native"},
                    {"label", lbl},
                    {"status", status == "complete" ? "executed" : "incomplete"},
                    {"details", {
                        {"request_id", raw.at("id")},
                        {"output", ans_s},
                        {"prompt_rows", raw.at("prompt_rows")},
                        {"finish_reason", finish},
                        {"token_budget", kFallbackTokens},
                        {"response_status", status},
                        {"decode_rows", raw.at("decode_rows")},
                        {"qualifying_pathway", false},
                    }},
                });
            } catch (const std::exception &exc) {
                run["route"] = "error";
                run["route_kind"] = "error";
                run["execution_route"] = "Inkling request failed";
                run["answer"] = nullptr;
                run["prompt_rows"] = nullptr;
                run["decode_rows"] = nullptr;
                stages.push_back({
                    {"name", "native"},
                    {"label", "Inkling inference"},
                    {"status", "error"},
                    {"details", {{"error", exc.what()}}},
                });
            }
        }
        run["stages"] = std::move(stages);
        *json_out = dup_string(run.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

} // extern "C"
