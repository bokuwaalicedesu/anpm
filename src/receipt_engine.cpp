#include "purchase_internal.hpp"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <regex>

namespace anpm::purchase_detail {

namespace {

bool is_word_cp_r(char32_t c) {
    return is_unicode_alnum_cp(c) || c == '_';
}

/* ============================================================================
 * Recursive-descent linear-equation AST parser (moc_receipt_algebra.py)
 * ============================================================================ */

struct EqParser {
    std::vector<std::string> toks;
    size_t pos = 0;
    std::string symbol;
    const std::vector<int> *perm = nullptr;
    size_t perm_idx = 0;

    json parse_expr() {
        json left = parse_term();
        while (pos < toks.size() && (toks[pos] == "+" || toks[pos] == "-")) {
            std::string op = (toks[pos] == "+") ? "add" : "subtract";
            ++pos;
            json right = parse_term();
            left = json::array({op, std::move(left), std::move(right)});
        }
        return left;
    }

    json parse_term() {
        json left = parse_factor();
        while (pos < toks.size() && (toks[pos] == "*" || toks[pos] == "/")) {
            std::string op = (toks[pos] == "*") ? "multiply" : "divide";
            ++pos;
            json right = parse_factor();
            left = json::array({op, std::move(left), std::move(right)});
        }
        return left;
    }

    json parse_factor() {
        if (pos >= toks.size()) throw std::invalid_argument("Unexpected end of equation");
        const std::string &t = toks[pos];
        if (t == "(") {
            ++pos;
            json inner = parse_expr();
            if (pos >= toks.size() || toks[pos] != ")")
                throw std::invalid_argument("Unclosed parenthesis");
            ++pos;
            return inner;
        }
        if (t == symbol) {
            ++pos;
            return json::array({"unknown"});
        }
        if (!t.empty() && t[0] >= '0' && t[0] <= '9') {
            ++pos;
            if (!perm || perm_idx >= perm->size())
                throw std::invalid_argument("Mismatched constant binding");
            int idx = (*perm)[perm_idx++];
            return json::array({"v" + std::to_string(idx)});
        }
        throw std::invalid_argument("Invalid literal equation");
    }
};

json alg_zero() { return json::array({"constant", "0"}); }
json alg_one() { return json::array({"constant", "1"}); }

json alg_op(const std::string &fn, const json &a, const json &b) {
    json z = alg_zero(), o = alg_one();
    if (fn == "add") {
        if (a == z) return b;
        if (b == z) return a;
    }
    if (fn == "subtract" && b == z) return a;
    if (fn == "multiply") {
        if (a == z || b == z) return z;
        if (a == o) return b;
        if (b == o) return a;
    }
    if (fn == "divide") {
        if (b == z) throw std::invalid_argument("identically zero divisor");
        if (a == z) return z;
        if (b == o) return a;
    }
    return json::array({fn, a, b});
}

std::pair<json, json> alg_affine(const json &tree) {
    if (tree[0].get<std::string>() == "unknown") return {alg_one(), alg_zero()};
    if (tree.size() <= 2) return {alg_zero(), tree};
    std::string f = tree[0].get<std::string>();
    auto [m, c] = alg_affine(tree[1]);
    auto [n, d] = alg_affine(tree[2]);
    json z = alg_zero();
    if (f == "add" || f == "subtract") return {alg_op(f, m, n), alg_op(f, c, d)};
    if (f == "multiply" && (m == z || n == z))
        return {alg_op("add", alg_op(f, m, d), alg_op(f, n, c)), alg_op(f, c, d)};
    if (f == "divide" && n == z) return {alg_op(f, m, d), alg_op(f, c, d)};
    throw std::invalid_argument("Nonlinear unknown");
}

std::vector<std::string> tokenize_eq_symbols(std::string_view src) {
    // Matches \d+(?:\.\d+)?|[A-Za-z]|[-+*/()=]
    std::vector<std::string> out;
    size_t i = 0;
    while (i < src.size()) {
        unsigned char c = static_cast<unsigned char>(src[i]);
        if (c >= '0' && c <= '9') {
            size_t j = i;
            while (j < src.size() && src[j] >= '0' && src[j] <= '9') ++j;
            if (j + 1 < src.size() && src[j] == '.' && src[j + 1] >= '0' && src[j + 1] <= '9') {
                ++j;
                while (j < src.size() && src[j] >= '0' && src[j] <= '9') ++j;
            }
            out.emplace_back(src.substr(i, j - i));
            i = j;
        } else if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
                   std::string_view("-+*/()=").find(static_cast<char>(c)) != std::string_view::npos) {
            out.emplace_back(1, static_cast<char>(c));
            ++i;
        } else {
            ++i;
        }
    }
    return out;
}

/* Match a literal block case-insensitively with optional standalone a/an equivalence. */
bool match_literal_block(const std::u32string &prompt, size_t &pos, const std::u32string &block,
                         bool allow_a_an) {
    size_t bi = 0;
    size_t p = pos;
    auto lc = [](char32_t c) -> char32_t {
        if (c >= 'A' && c <= 'Z') return c + 32;
        return c;
    };
    auto is_ascii_letter = [](char32_t c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
    };
    while (bi < block.size()) {
        if (allow_a_an) {
            bool left_ok = (bi == 0) || !is_ascii_letter(block[bi - 1]);
            if (left_ok && lc(block[bi]) == 'a') {
                size_t tok_len = 0;
                if (bi + 1 < block.size() && lc(block[bi + 1]) == 'n' &&
                    (bi + 2 == block.size() || !is_ascii_letter(block[bi + 2]))) {
                    tok_len = 2;
                } else if (bi + 1 == block.size() || !is_ascii_letter(block[bi + 1])) {
                    tok_len = 1;
                }
                if (tok_len > 0) {
                    // Match "an" or "a" at prompt[p..]
                    if (p >= prompt.size() || lc(prompt[p]) != 'a') return false;
                    // Try matching "an" if followed by 'n' and next block char isn't 'n'
                    // Wait: regex is (?:a|an) which is lazy-left-first in Python re,
                    // wait: in "(?:a|an) book" vs "(?:a|an) english", if followed by space,
                    // "an" consumes 2 chars and "a" consumes 1 char. Check both!
                    size_t next_bi = bi + tok_len;
                    // Check if prompt has "an" where next char after "an" matches rest
                    if (p + 1 < prompt.size() && lc(prompt[p + 1]) == 'n') {
                        size_t try_p = p + 2;
                        if (next_bi == block.size() ||
                            (try_p < prompt.size() && lc(prompt[try_p]) == lc(block[next_bi]))) {
                            p = try_p;
                            bi = next_bi;
                            continue;
                        }
                    }
                    // Otherwise match "a"
                    p += 1;
                    bi = next_bi;
                    continue;
                }
            }
        }
        if (p >= prompt.size() || lc(prompt[p]) != lc(block[bi])) return false;
        ++p;
        ++bi;
    }
    pos = p;
    return true;
}

std::optional<std::map<std::string, std::string>> match_frame_fields(const json &frame,
                                                                     std::string_view prompt) {
    int cp_len = utf8_cp_len(prompt);
    if (cp_len < 20 || cp_len > 850) return std::nullopt;
    auto pu = utf8_to_u32(prompt);
    auto offsets = utf8_cp_offsets(prompt);
    const auto &literals = frame.at("literals");
    const auto &types = frame.at("types");
    const auto &labels_j = frame.at("labels");
    if (literals.size() != types.size() + 1) return std::nullopt;

    std::vector<std::u32string> lit_u32;
    for (const auto &l : literals) lit_u32.push_back(utf8_to_u32(l.get<std::string>()));
    std::vector<std::string> field_names = types.get<std::vector<std::string>>();
    std::vector<std::u32string> label_u32;
    for (const auto &lbl : labels_j) label_u32.push_back(utf8_to_u32(lbl.get<std::string>()));

    std::map<std::string, std::string> captured;
    auto lc = [](char32_t c) -> char32_t { return (c >= 'A' && c <= 'Z') ? (c + 32) : c; };

    std::function<bool(size_t, size_t)> match_step = [&](size_t idx, size_t pos) -> bool {
        size_t p = pos;
        if (idx == field_names.size()) {
            if (!match_literal_block(pu, p, lit_u32[idx], false)) return false;
            return p == pu.size();
        }
        if (!match_literal_block(pu, p, lit_u32[idx], true)) return false;
        const std::string &fname = field_names[idx];
        if (!fname.empty() && fname[0] == 'n') {
            // \d{1,9}(?:\.\d{1,2})? — try all valid lengths (longest first like greedy regex)
            std::vector<size_t> ends;
            size_t d_end = p;
            while (d_end < pu.size() && d_end - p < 9 && pu[d_end] >= '0' && pu[d_end] <= '9') {
                ++d_end;
                ends.push_back(d_end);
                if (d_end + 1 < pu.size() && pu[d_end] == '.' && pu[d_end + 1] >= '0' &&
                    pu[d_end + 1] <= '9') {
                    ends.push_back(d_end + 2);
                    if (d_end + 2 < pu.size() && pu[d_end + 2] >= '0' && pu[d_end + 2] <= '9')
                        ends.push_back(d_end + 3);
                }
            }
            for (auto it = ends.rbegin(); it != ends.rend(); ++it) {
                captured[fname] = cp_slice(prompt, offsets, static_cast<int>(p), static_cast<int>(*it));
                if (match_step(idx + 1, *it)) return true;
            }
            captured.erase(fname);
            return false;
        } else {
            for (const auto &lbl : label_u32) {
                if (p + lbl.size() <= pu.size()) {
                    bool ok = true;
                    for (size_t k = 0; k < lbl.size(); ++k) {
                        if (lc(pu[p + k]) != lc(lbl[k])) {
                            ok = false;
                            break;
                        }
                    }
                    if (ok) {
                        captured[fname] = cp_slice(prompt, offsets, static_cast<int>(p),
                                                   static_cast<int>(p + lbl.size()));
                        if (match_step(idx + 1, p + lbl.size())) return true;
                    }
                }
            }
            captured.erase(fname);
            return false;
        }
    };

    if (!match_step(0, 0)) return std::nullopt;
    return captured;
}

/* Port of moc_receipt_equation.contract */
std::optional<json> eq_contract(std::string_view prompt) {
    auto ports = receipt_quantities(prompt);
    if (ports.size() != 4) return std::nullopt;
    int first_start = ports[0].at("start").get<int>();
    std::string prefix = collapse_ws(utf8_casefold(cp_slice(prompt, 0, first_start)));
    return json{
        {"domain", "basic_economics"},
        {"operation", "solve_two_item_receipt"},
        {"policy", kReceiptEquationVersion},
        {"frame_prefix", sha256_hex(prefix)},
    };
}

bool eq_applicable(const json &item) {
    std::string q = item.value("prompt", "");
    int cp_len = utf8_cp_len(q);
    if (item.value("image_present", false) || cp_len < 20 || cp_len > 850) return false;
    std::string fin = item.value("teacher_finish", "");
    if ((fin != "eos" && fin != "stop") || item.value("teacher_id", "").empty() ||
        item.value("teacher_answer", "").empty())
        return false;
    static const std::regex kSymRe(R"(\$[a-z]\b)", std::regex::icase);
    static const std::regex kCashRe(R"(\$\s*\d)");
    int sym_cnt = 0;
    for (std::sregex_iterator it(q.begin(), q.end(), kSymRe), end; it != end; ++it) ++sym_cnt;
    if (sym_cnt != 1 || !std::regex_search(q, kCashRe)) return false;
    return eq_contract(q).has_value();
}

std::optional<std::pair<json, std::vector<int>>> eq_ground(const fs::path &folder,
                                                           const std::string &q,
                                                           const std::string &symbol,
                                                           const TeacherClient &tc) {
    auto p = receipt_quantities(q);
    static const std::string kRoleQuery =
        "Quote the EXACT quantity and item name for the books whose UNIT PRICE IS GIVEN, and "
        "separately the exact quantity and item name for the books whose UNIT PRICE IS UNKNOWN. "
        "Copy each as one exact contiguous phrase from the question, including the quantity. "
        "Return no explanation.";
    static const std::string kTermQuery =
        "Read this as two products in a receipt equation. In the term multiplying x, quote the "
        "exact quantity and its item from the story. In the term multiplying the known unit price, "
        "quote the corresponding exact quantity and its item. Do not infer roles from which item "
        "occurs first.";
    static const std::regex kTbRe(R"(\btextbooks?\b)", std::regex::icase);
    std::string q1 = std::regex_search(q, kTbRe) ? kRoleQuery : replace_all(kRoleQuery, "books", "items");
    auto [a1, a] = tc.guard_call(
        folder, "source-roles", q1, q,
        schema_obj({{"known_quantity", schema_string()}, {"missing_quantity", schema_string()}}));
    auto [a2, b] = tc.guard_call(
        folder, "independent-terms", replace_all(kTermQuery, "multiplying x", "multiplying " + symbol),
        q, schema_obj({{"times_unknown", schema_string()}, {"times_known", schema_string()}}));
    auto offsets = utf8_cp_offsets(q);
    static const std::regex kDigitWord(R"(\d\s+\w+)");
    auto locate = [&](const std::string &phrase) -> std::optional<int> {
        if (phrase.empty()) return std::nullopt;
        size_t first = q.find(phrase);
        if (first == std::string::npos || q.find(phrase, first + 1) != std::string::npos)
            return std::nullopt;
        int cp_i = byte_to_cp(offsets, first);
        int cp_end = cp_i + utf8_cp_len(phrase);
        std::vector<int> nums;
        for (size_t j = 0; j < p.size(); ++j) {
            int ns = p[j]["start"].get<int>(), ne = p[j]["end"].get<int>();
            if (cp_i <= ns && ns < ne && ne <= cp_end) nums.push_back(static_cast<int>(j));
        }
        if (nums.size() == 1 && std::regex_search(phrase, kDigitWord)) return nums[0];
        return std::nullopt;
    };
    auto k = locate(a.value("known_quantity", ""));
    auto u = locate(a.value("missing_quantity", ""));
    auto bk = locate(b.value("times_known", ""));
    auto bu = locate(b.value("times_unknown", ""));
    std::vector<int> known_price;
    for (size_t j = 0; j < p.size(); ++j) {
        std::string before = rstrip_chars(cp_slice(q, offsets, 0, p[j]["start"].get<int>()), " \t\n\r");
        if (!before.empty() && before.back() == '$') known_price.push_back(static_cast<int>(j));
    }
    if (!k.has_value() || !u.has_value() || *k == *u || known_price.size() != 1 ||
        known_price[0] == *k || known_price[0] == *u || k != bk || u != bu)
        return std::nullopt;
    std::set<int> rem = {0, 1, 2, 3};
    rem.erase(*k);
    rem.erase(*u);
    rem.erase(known_price[0]);
    int t = *rem.begin();
    json ev = {
        {"first", a},
        {"second", b},
        {"slots", {{"known", *k}, {"missing", *u}}},
        {"agreed", true},
        {"probes", json::array({a1, a2})},
    };
    return std::make_pair(std::move(ev), std::vector<int>{*k, *u, known_price[0], t});
}

/* Port of moc_receipt_language.qualify_frame */
std::optional<std::pair<json, std::vector<std::string>>> language_qualify_frame(
    const fs::path &folder, const std::string &source, json frame, const std::vector<int> &slots,
    const TeacherClient &tc) {
    if (slots.size() != 4) return std::nullopt;
    int k = slots[0], u = slots[1];
    // Split on (?<=[.!?])\s+
    auto su = utf8_to_u32(source);
    auto soff = utf8_cp_offsets(source);
    std::vector<std::pair<int, int>> sent_spans;
    int cur = 0;
    for (size_t i = 0; i < su.size(); ++i) {
        if ((su[i] == '.' || su[i] == '!' || su[i] == '?') && i + 1 < su.size() &&
            is_unicode_space_cp(su[i + 1])) {
            sent_spans.emplace_back(cur, static_cast<int>(i + 1));
            size_t j = i + 1;
            while (j < su.size() && is_unicode_space_cp(su[j])) ++j;
            cur = static_cast<int>(j);
            i = j - 1;
        }
    }
    sent_spans.emplace_back(cur, static_cast<int>(su.size()));
    if (sent_spans.size() < 2) return std::nullopt;
    std::string query = cp_slice(source, soff, sent_spans.back().first, sent_spans.back().second);

    const auto &types = frame.at("types");
    const auto &literals = frame.at("literals");
    int pos0 = -1, pos1 = -1;
    for (size_t i = 0; i < types.size(); ++i) {
        if (types[i].get<std::string>() == "price_item0") pos0 = static_cast<int>(i);
        if (types[i].get<std::string>() == "price_item1") pos1 = static_cast<int>(i);
    }
    if (pos0 < 0 || pos1 < 0) return std::nullopt;
    static const std::regex kHeadRe(R"(^\s+([a-z]+)\b)", std::regex::icase);
    std::smatch m0, m1;
    std::string lit0 = literals[static_cast<size_t>(pos0 + 1)].get<std::string>();
    std::string lit1 = literals[static_cast<size_t>(pos1 + 1)].get<std::string>();
    if (!std::regex_search(lit0, m0, kHeadRe) || !std::regex_search(lit1, m1, kHeadRe))
        return std::nullopt;
    std::string h0 = ascii_lower(m0[1].str()), h1 = ascii_lower(m1[1].str());
    if (h0 != h1) return std::nullopt;
    std::string head = h0;
    frame["head"] = head;
    frame["original_question"] = query;
    frame["goals"] = json::array();

    fs::path test = folder / "goal-native";
    ensure_dir(test);
    std::string brief =
        "Write three different short natural questions, each asking the price of one lantern. "
        "Use the word lantern once in each question; no other merchandise or prices. One question "
        "in each string.";
    auto [uid, forms] = tc.guard_call(
        test, "author", brief,
        "Imagine you are buying something but want to know its individual price. Provide three wordings.",
        schema_obj({{"first", schema_string()}, {"second", schema_string()}, {"third", schema_string()}}));
    std::vector<std::string> ids = {uid};

    std::vector<std::string> initial(4);
    std::vector<std::string> init_vals = {"12", "8", "4.25", "113"};
    for (size_t j = 0; j < 4; ++j) initial[static_cast<size_t>(slots[j])] = init_vals[j];
    std::string changed = receipt_rebind(source, initial);
    std::string source_body = changed.substr(0, changed.size() - query.size());

    static const std::regex kLanternRe(R"(\blantern\b)", std::regex::icase);
    std::string lbl0 = frame["labels"][0].get<std::string>();
    std::string lbl1 = frame["labels"][1].get<std::string>();
    for (const char *fk : {"first", "second", "third"}) {
        if (!forms.contains(fk) || !forms[fk].is_string()) continue;
        std::string form = forms[fk].get<std::string>();
        int lcnt = 0;
        for (std::sregex_iterator it(form.begin(), form.end(), kLanternRe), end; it != end; ++it)
            ++lcnt;
        if (utf8_cp_len(form) > 90 || lcnt != 1 || form.empty() || form.back() != '?') continue;
        std::vector<std::string> options = {form};
        if (form.find("one lantern") != std::string::npos) {
            options.push_back(replace_all(form, "one lantern", "each lantern"));
        }
        for (const auto &candidate : options) {
            bool passed = true;
            for (const auto &[label, expected] :
                 std::vector<std::pair<std::string, int64_t>>{{lbl1, 775}, {lbl0, 425}}) {
                std::string target = std::regex_replace(candidate, kLanternRe, label + " " + head);
                std::string full = source_body + target;
                auto [rid, value] =
                    receipt_money(test, "goal-" + sha256_hex(full).substr(0, 18), full, tc);
                ids.push_back(rid.value_or(""));
                passed = passed && value.has_value() && *value == expected;
            }
            if (passed) frame["goals"].push_back(candidate);
        }
        if (frame["goals"].size() >= 2) break;
    }
    if (frame["goals"].empty()) return std::nullopt;

    std::vector<std::string> values(4);
    std::vector<std::string> v_src = {"12", "8", "4.25", "112.12"};
    for (size_t j = 0; j < 4; ++j) values[static_cast<size_t>(slots[j])] = v_src[j];
    auto build_prompt = [&](bool group_swap, bool price_swap) {
        std::map<std::string, std::string> args;
        for (int i = 0; i < 4; ++i) args["n" + std::to_string(i)] = values[static_cast<size_t>(i)];
        args["item" + std::to_string(k)] = group_swap ? lbl1 : lbl0;
        args["item" + std::to_string(u)] = group_swap ? lbl0 : lbl1;
        args["price_item0"] = price_swap ? lbl1 : lbl0;
        args["price_item1"] = price_swap ? lbl0 : lbl1;
        if (group_swap) std::swap(args["n" + std::to_string(k)], args["n" + std::to_string(u)]);
        std::string res;
        for (size_t i = 0; i < types.size(); ++i) {
            res += literals[i].get<std::string>() + args.at(types[i].get<std::string>());
        }
        res += literals.back().get<std::string>();
        return res;
    };
    for (const auto &[tag, q, expect] :
         std::vector<std::tuple<std::string, std::string, int64_t>>{
             {"unequal-groups", build_prompt(true, false), 764},
             {"unequal-prices", build_prompt(false, true), 651}}) {
        auto [rid, v] = receipt_money(test, tag, q, tc);
        ids.push_back(rid.value_or(""));
        auto interp = receipt_interpret(frame, q);
        if (!v.has_value() || *v != expect || !interp.has_value() || *interp != expect)
            return std::nullopt;
    }
    std::string g0 = frame["goals"][0].get<std::string>();
    std::string correct = source_body + replace_all(g0, "lantern", lbl1 + " " + head);
    std::string known = source_body + replace_all(g0, "lantern", lbl0 + " " + head);
    std::vector<std::string> zero_init = initial;
    zero_init[static_cast<size_t>(u)] = "0";
    std::vector<std::string> invalids = {
        known,
        "Including a discount, " + changed,
        rstrip_chars(changed, "?") + " after fees?",
        replace_all(changed, lbl1, lbl0),
        replace_all(changed, "4.25", "unknown"),
        receipt_rebind(source, zero_init),
    };
    auto corr_v = receipt_interpret(frame, correct);
    if (!corr_v.has_value() || *corr_v != 775) return std::nullopt;
    for (const auto &inv : invalids) {
        if (receipt_interpret(frame, inv).has_value()) return std::nullopt;
    }
    return std::make_pair(std::move(frame), std::move(ids));
}

/* ============================================================================
 * moc_receipt_role_clarification.py helpers
 * ============================================================================ */

struct ClarSpan {
    int start = 0;
    int end = 0;
    Rat amount;
};

std::vector<ClarSpan> clar_number_finditer(std::string_view prompt) {
    // Matches: (?<!\w)(?:\$\d+(?:\.\d{1,2})?(?![\d.,]\d)|\d+|_NAMES)(?!\w)
    auto u = utf8_to_u32(prompt);
    const size_t n = u.size();
    static const std::vector<std::pair<std::u32string, int64_t>> kWords = []() {
        std::vector<std::pair<std::string, int64_t>> items;
        for (const auto &[k, v] : choice_role_words_0_39()) {
            items.emplace_back(k, v);
            if (k.find(' ') != std::string::npos) items.emplace_back(replace_all(k, " ", "-"), v);
        }
        std::sort(items.begin(), items.end(), [](const auto &a, const auto &b) {
            if (a.first.size() != b.first.size()) return a.first.size() > b.first.size();
            return a.first < b.first;
        });
        std::vector<std::pair<std::u32string, int64_t>> out;
        for (const auto &[k, v] : items) out.emplace_back(utf8_to_u32(k), v);
        return out;
    }();

    std::vector<ClarSpan> out;
    size_t i = 0;
    while (i < n) {
        bool left_ok = (i == 0) || !is_word_cp_r(u[i - 1]);
        if (!left_ok) {
            ++i;
            continue;
        }
        if (u[i] == '$') {
            size_t j = i + 1;
            size_t d0 = j;
            while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
            if (j > d0) {
                if (j + 1 < n && u[j] == '.' && u[j + 1] >= '0' && u[j + 1] <= '9') {
                    size_t fend = j + 1;
                    while (fend < n && fend < j + 3 && u[fend] >= '0' && u[fend] <= '9') ++fend;
                    j = fend;
                }
                bool bad_after = (j + 1 < n && (u[j] == '.' || u[j] == ',') && u[j + 1] >= '0' &&
                                  u[j + 1] <= '9') ||
                                 (j < n && u[j] >= '0' && u[j] <= '9') ||
                                 (j < n && is_word_cp_r(u[j]));
                if (!bad_after) {
                    std::string body =
                        u32_to_utf8(std::u32string_view(u.data() + i + 1, j - (i + 1)));
                    out.push_back({static_cast<int>(i), static_cast<int>(j), Rat::parse(body)});
                    i = j;
                    continue;
                }
            }
            ++i;
            continue;
        }
        if (u[i] >= '0' && u[i] <= '9') {
            size_t j = i;
            while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
            if (j == n || !is_word_cp_r(u[j])) {
                std::string raw = u32_to_utf8(std::u32string_view(u.data() + i, j - i));
                if (raw.size() <= 6) {
                    out.push_back({static_cast<int>(i), static_cast<int>(j), Rat(std::stoll(raw))});
                } else {
                    // Mark invalid length sentinel with negative amount so caller rejects
                    out.push_back({static_cast<int>(i), static_cast<int>(j), Rat(-1)});
                }
                i = j;
                continue;
            }
            ++i;
            continue;
        }
        bool matched = false;
        for (const auto &[needle, val] : kWords) {
            if (i + needle.size() <= n) {
                bool eq = true;
                for (size_t k = 0; k < needle.size(); ++k) {
                    char32_t a = u[i + k], b = needle[k];
                    if (a >= 'A' && a <= 'Z') a += 32;
                    if (b >= 'A' && b <= 'Z') b += 32;
                    if (a != b) {
                        eq = false;
                        break;
                    }
                }
                if (eq && (i + needle.size() == n || !is_word_cp_r(u[i + needle.size()]))) {
                    out.push_back({static_cast<int>(i), static_cast<int>(i + needle.size()), Rat(val)});
                    i += needle.size();
                    matched = true;
                    break;
                }
            }
        }
        if (!matched) ++i;
    }
    return out;
}

std::optional<std::pair<json, std::vector<ClarSpan>>> clar_frame(std::string_view prompt) {
    if (utf8_cp_len(prompt) > 850 || prompt.find('$') == std::string_view::npos)
        return std::nullopt;
    auto matches = clar_number_finditer(prompt);
    if (matches.size() != 4) return std::nullopt;
    auto offsets = utf8_cp_offsets(prompt);
    std::string sig;
    int end = 0;
    for (const auto &m : matches) {
        if (!m.amount.is_pos() || m.amount > Rat(1000000)) return std::nullopt;
        std::string raw = cp_slice(prompt, offsets, m.start, m.end);
        bool cash = !raw.empty() && raw[0] == '$';
        sig += cp_slice(prompt, offsets, end, m.start);
        sig += cash ? "@money" : "@units";
        end = m.end;
    }
    sig += cp_slice(prompt, offsets, end, utf8_cp_len(prompt));
    std::string text = collapse_ws(replace_all(utf8_casefold(sig), "\xE2\x80\x99", "'"));
    json contract = {
        {"domain", "purchase_clarification"},
        {"operation", "resolve_merchandise_total"},
        {"policy", kReceiptClarificationVersion},
        {"frame", sha256_hex(text)},
    };
    return std::make_pair(std::move(contract), std::move(matches));
}

json clar_reply_contract(const json &parent) {
    return json{
        {"domain", "purchase_clarification"},
        {"operation", "recognize_charge_only_reply"},
        {"policy", kReceiptClarificationVersion},
        {"parent", contract_id_cpp(parent)},
    };
}

std::string clar_generic_followup(const std::string &question) {
    size_t pos = question.find(" or ");
    if (pos != std::string::npos) {
        std::string first = question.substr(0, pos);
        std::string rest = question.substr(pos + 4);
        static const std::regex kLeadWh(R"(^(?:what|which|how)\b)", std::regex::icase);
        if (!clar_number_finditer(rest).empty() && clar_number_finditer(first).empty() &&
            std::regex_search(first, kLeadWh) && split_ws(first).size() >= 4) {
            return rstrip_chars(first, " ?") + "?";
        }
    }
    return question;
}

std::optional<json> clar_selected_reply(const json &pending, std::string_view answer) {
    if (!pending.is_object() || pending.empty()) return std::nullopt;
    std::string text = trim_ws(rstrip_chars(trim_ws(utf8_casefold(answer)), ".!"));
    std::string kind = pending.value("kind", "");
    if (kind == "scope") {
        std::string choice;
        if (text == "yes") choice = "include";
        else if (text == "no") choice = "exclude";
        else if (pending.contains("options") && pending["options"].is_array()) {
            for (const auto &opt : pending["options"]) {
                if (opt.is_string() && opt.get<std::string>() == text) {
                    choice = "exclude";
                    break;
                }
            }
        }
        if (!choice.empty()) {
            json out = pending;
            out["choice"] = choice;
            out["reply"] = std::string(answer);
            return out;
        }
    } else if (kind == "goods_total") {
        static const std::regex kAmtRe(
            R"(^(?:\$(\d{1,7}(?:\.\d{1,2})?)|(\d{1,7}(?:\.\d{1,2})?)(?: dollars?)?)$)");
        std::smatch m;
        if (std::regex_match(text, m, kAmtRe)) {
            std::string amt = m[1].matched ? m[1].str() : m[2].str();
            json out = pending;
            out["choice"] = "supply";
            out["amount"] = amt;
            out["reply"] = std::string(answer);
            return out;
        }
    }
    return std::nullopt;
}

struct TeachingExamplesResult {
    json yes;
    std::vector<json> checks;
    std::string question;
    std::string follow;
    std::vector<std::string> evidence;
    std::string alternative;
};

TeachingExamplesResult clar_teaching_examples(const fs::path &folder, const json &obs,
                                              const json &review, const TeacherClient &tc) {
    std::string q = obs.at("prompt").get<std::string>();
    size_t sep = q.find(". ");
    json dispute = (review.contains("judgment") && review["judgment"].is_object())
                       ? review["judgment"]
                       : json::object();
    std::string amount = obs.at("ports").at("total").get<std::string>();
    std::string lead = (sep == std::string::npos) ? "" : q.substr(0, sep);
    std::string rest = (sep == std::string::npos) ? "" : q.substr(sep + 2);
    if (sep == std::string::npos || dispute.value("account_b", "") != "SUPPORTED" ||
        utf8_casefold(rstrip_chars(dispute.value("scope_quote", ""), ".")) != utf8_casefold(lead) ||
        !obs.value("cents", json()).is_null() || review.value("finish", "") != "eos" ||
        !clar_frame(q).has_value()) {
        throw std::invalid_argument("No confirmed ambiguous opening amount in a four-port receipt.");
    }
    static const std::string kQuestionPrompt =
        "A teacher is explaining ambiguity in a two-product purchase. Write two different possible "
        "replacement sentences for the first sentence, each using the exact monetary amount. One "
        "must explicitly make the stated sum the total price of all the merchandise; the other "
        "must explicitly make it solely the delivery service fee. In the last field give one "
        "natural affirmative/negative clarification question asking whether the amount is the "
        "total paid for all items. Do not give a solution.";
    static const std::string kFeePrompt =
        "Write a single short English sentence, under 12 words. State explicitly that the given "
        "sum covers ONLY the shipping fee and does not cover any merchandise. Use the exact dollar "
        "amount. Do not include any product names.";

    fs::path sub = folder / "clarification";
    ensure_dir(sub);
    auto [author, proposed] = tc.guard_call(
        sub, "propose", kQuestionPrompt, q,
        schema_obj({{"merchandise", schema_string()},
                    {"shipping", schema_string()},
                    {"clarify", schema_string()}}));
    std::string merch = proposed.value("merchandise", "");
    std::vector<std::string> clauses;
    size_t p0 = 0;
    while (p0 <= merch.size()) {
        size_t semi = merch.find(';', p0);
        std::string seg =
            strip_chars(merch.substr(p0, semi == std::string::npos ? std::string::npos : semi - p0),
                        " .");
        bool has_qty = false;
        for (const char *qk : {"known_quantity", "unknown_quantity"}) {
            std::string qv = obs.at("ports").at(qk).get<std::string>();
            if (rt_quoted(seg, qv).has_value()) has_qty = true;
        }
        if (seg.find(amount) != std::string::npos && !has_qty) clauses.push_back(seg);
        if (semi == std::string::npos) break;
        p0 = semi + 1;
    }
    std::string question = trim_ws(proposed.value("clarify", ""));
    auto count_sub = [](std::string_view hay, std::string_view needle) {
        int c = 0;
        size_t pos = 0;
        while ((pos = hay.find(needle, pos)) != std::string_view::npos) {
            ++c;
            pos += needle.size();
        }
        return c;
    };
    if (clauses.size() != 1 || count_sub(question, amount) != 1 || question.empty() ||
        question.back() != '?' || utf8_cp_len(question) > 180) {
        throw std::invalid_argument(
            "The teacher did not provide a scope-specific, parameterized question and affirmative clause.");
    }
    fs::path work = folder / "scope-contrast";
    ensure_dir(work);
    auto [negative_id, neg] =
        tc.guard_call(work, "fee-only", kFeePrompt, amount, schema_obj({{"sentence", schema_string()}}));
    std::string alternative = rstrip_chars(trim_ws(neg.value("sentence", "")), ".");
    if (count_sub(alternative, amount) != 1 || alternative.find('?') != std::string::npos ||
        split_ws(alternative).size() > 22) {
        throw std::invalid_argument(
            "The excluded amount needs one independently stated contrary clause.");
    }
    std::string positive = capitalize_first(clauses[0]) + ". " + rest;
    std::string negative = alternative + ". " + rest;
    auto [restrict_id, scope] = tc.guard_call(
        work, "check-explicit-exclusion",
        "Compare the exact two opening sentences. Does each sentence EXPLICITLY say the sum covers "
        "only the service or excludes the goods? Merely describing a delivery cost does not say "
        "whether a total for all delivered goods was meant. Look for actual restrictive wording "
        "that rules out the goods. Quote its exact words, or return an empty quote if absent.",
        "A: " + lead + ".\nB: " + alternative + ".",
        schema_obj({{"a", schema_enum({"EXPRESSLY_EXCLUDES", "NO_EXPRESS_EXCLUSION"})},
                    {"b", schema_enum({"EXPRESSLY_EXCLUDES", "NO_EXPRESS_EXCLUSION"})},
                    {"quote_b", schema_string()}}));
    std::vector<std::string> signed_ids = {restrict_id};
    std::string qb = strip_chars(trim_ws(scope.value("quote_b", "")), " .");
    if (scope.value("b", "") != "EXPRESSLY_EXCLUDES" || qb.empty() ||
        utf8_casefold(alternative).find(utf8_casefold(qb)) == std::string::npos) {
        throw std::invalid_argument("The contrasting fee needs an explicit restriction.");
    }
    if (scope.value("a", "") == "EXPRESSLY_EXCLUDES") {
        auto [witness, syntax] = tc.guard_call(
            work, "exclusion-syntax",
            "Perform a literal syntactic annotation on A and B. Copy the EXACT focus adverb or "
            "negated verb phrase that restricts the sum to one purpose or explicitly rules out "
            "merchandise. Bare positive nouns, names, prices and the positive verb "
            "\xE2\x80\x9C" "cost\xE2\x80\x9D are not exclusion markers. Output NONE if there is no "
            "such operator. Do not infer purchasing policy from what was named. Use an exact "
            "substring or NONE.",
            "A: " + lead + ".\nB: " + alternative + ".",
            schema_obj({{"operator_a", schema_string()}, {"operator_b", schema_string()}}));
        signed_ids.push_back(witness);
        std::string a_op = trim_ws(syntax.value("operator_a", ""));
        std::string b_op = trim_ws(syntax.value("operator_b", ""));
        if (b_op.empty() || ascii_lower(b_op) == "none" ||
            utf8_casefold(alternative).find(utf8_casefold(b_op)) == std::string::npos) {
            throw std::invalid_argument(
                "The restrictive alternative does not contain its claimed operator.");
        }
        if (ascii_lower(a_op) != "none") {
            if (utf8_casefold(lead).find(utf8_casefold(a_op)) != std::string::npos)
                throw std::invalid_argument("The original contains the claimed restriction.");
            // Extract alpha words from lead preserving order, deduplicated
            auto lu = utf8_to_u32(lead);
            std::vector<std::string> words;
            std::set<std::string> seen_w;
            for (size_t i = 0; i < lu.size();) {
                if (is_unicode_alpha_cp(lu[i])) {
                    size_t j = i;
                    while (j < lu.size() && is_unicode_alpha_cp(lu[j])) ++j;
                    std::string w = u32_to_utf8(std::u32string_view(lu.data() + i, j - i));
                    if (seen_w.insert(w).second) words.push_back(w);
                    i = j;
                } else {
                    ++i;
                }
            }
            if (words.empty() || words.size() > 25)
                throw std::invalid_argument("Unbounded source scope.");
            std::vector<std::string> enum_w = {"NONE"};
            enum_w.insert(enum_w.end(), words.begin(), words.end());
            auto [uid, only] = tc.guard_call(
                work, "original-only-syntax",
                "Given exactly this one literal sentence, pick a token from it that is "
                "grammatically a focus adverb, a negative, or an exclusivity modifier explicitly "
                "limiting coverage of the amount. A service noun, an article or a positive verb "
                "without any restrictive marker does not qualify. Pick NONE if none of the "
                "supplied tokens has this grammatical role.",
                lead + ".", schema_obj({{"marker", schema_enum(enum_w)}}));
            signed_ids.push_back(uid);
            std::string marker = only.value("marker", "NONE");
            if (marker != "NONE") {
                auto lead_ws = split_ws(utf8_casefold(lead));
                int mcnt = static_cast<int>(
                    std::count(lead_ws.begin(), lead_ws.end(), utf8_casefold(marker)));
                if (utf8_casefold(lead).find(utf8_casefold(b_op)) != std::string::npos || mcnt != 1)
                    throw std::invalid_argument(
                        "The original contains an explicit or unresolved restrictive marker.");
                auto mhit = rt_quoted(lead, marker);
                if (!mhit.has_value())
                    throw std::invalid_argument("Unresolved restrictive marker.");
                int cut = (*mhit)["start"].get<int>();
                auto [uid2, contrast] = tc.guard_call(
                    work, "counterfactual-subject",
                    "Extract the complete bare grammatical subject of the amount predicate from "
                    "the given sentence, quoting its original words exactly. Give a second "
                    "subject noun phrase which means all the merchandise together and which can "
                    "grammatically replace that subject. No verb, punctuation, number, money "
                    "amount or fee in the replacement. Do not change the predicate.",
                    lead + ".",
                    schema_obj({{"original_subject", schema_string()},
                                {"all_goods_subject", schema_string()}}));
                signed_ids.push_back(uid2);
                std::string prefix = trim_ws(contrast.value("original_subject", ""));
                std::string replacement = trim_ws(contrast.value("all_goods_subject", ""));
                static const std::regex kRepRe(R"(^[A-Za-z '-]{3,55}$)");
                if (prefix != trim_ws(cp_slice(lead, 0, cut)) || !std::regex_match(replacement, kRepRe))
                    throw std::invalid_argument(
                        "The exclusive reading cannot be refuted by changing only the subject.");
                std::string alt_q = replacement + " " + cp_slice(lead, cut, utf8_cp_len(lead)) + ". " + rest;
                auto [rid, cents] = receipt_money(work, "same-predicate-all-goods", alt_q, tc);
                signed_ids.push_back(rid.value_or(""));
                Rat known = Rat::parse(lstrip_chars(obs.at("ports").at("known_unit_price").get<std::string>(), "$"));
                auto base = choice_number_spans(obs.at("ports").at("known_quantity").get<std::string>());
                auto need = choice_number_spans(obs.at("ports").at("unknown_quantity").get<std::string>());
                if (base.size() != 1 || need.size() != 1 || need[0].value == 0 || !cents.has_value() ||
                    Rat(*cents) !=
                        Rat(100) * (Rat::parse(lstrip_chars(amount, "$")) - known * Rat(base[0].value)) /
                            Rat(need[0].value)) {
                    throw std::invalid_argument(
                        "The shared price predicate did not qualify under an all-merchandise subject.");
                }
            }
        }
    }
    json yes = rt_observation(work / "included", positive, tc);
    json no = rt_observation(work / "excluded", negative, tc);
    if (!no.value("cents", json()).is_null())
        throw std::invalid_argument(
            "The teacher gave a numerical price for an explicitly missing merchandise total.");
    auto [refusal_id, refusal] = tc.guard_call(
        work, "missing-scope-decision",
        "Determine whether the price of the requested single item is uniquely determined by the "
        "complete wording. Name the missing quantity if one is required. Indicate whether a "
        "merchandise total is GIVEN or MISSING. Quote the words establishing what the first "
        "dollar amount covers. Ask one short question for the needed input.",
        negative,
        schema_obj({{"value", schema_enum({"UNIQUE", "UNDETERMINED"})},
                    {"goods_total", schema_enum({"GIVEN", "MISSING"})},
                    {"quote", schema_string()},
                    {"question", schema_string()}}));
    std::string rquote = strip_chars(trim_ws(refusal.value("quote", "")), " .");
    if (refusal.value("value", "") != "UNDETERMINED" ||
        refusal.value("goods_total", "") != "MISSING" || rquote.empty() ||
        utf8_casefold(alternative).find(utf8_casefold(rquote)) == std::string::npos) {
        throw std::invalid_argument(
            "The explicit fee-only alternative lacks independently verified missing-input evidence.");
    }
    std::string follow = trim_ws(refusal.value("question", ""));
    if (follow.empty() || follow.back() != '?' || utf8_cp_len(follow) > 180 ||
        !clar_number_finditer(clar_generic_followup(follow)).empty()) {
        throw std::invalid_argument("The missing amount lacks a bounded clarification question.");
    }
    json grounded = rt_ground(yes);
    auto checks = rt_check_relationships(grounded, work / "included", tc);
    Rat known = Rat::from_json(grounded["ports"]["known_quantity"]["value"]) *
                Rat::from_json(grounded["ports"]["known_unit_price"]["value"]);
    Rat unknown = Rat::from_json(grounded["ports"]["unknown_quantity"]["value"]);
    Rat original = Rat::from_json(grounded["ports"]["total"]["value"]);
    std::string item = ascii_lower(trim_ws(grounded["items"]["unknown"]["goal"]["text"].get<std::string>()));
    std::vector<std::string> recovery;
    std::vector<Rat> vals = {original, original + unknown};
    for (size_t idx = 0; idx < vals.size(); ++idx) {
        const Rat &val = vals[idx];
        std::string dec;
        if (val.is_int()) {
            dec = val.num_str();
        } else {
            double d = static_cast<double>(val.num) / static_cast<double>(val.den);
            char buf[64];
            std::snprintf(buf, sizeof(buf), "%.2f", d);
            dec = buf;
        }
        std::string probe = negative + " Additional information: the total price of the "
                                       "merchandise alone is $" + dec + ". What did one " + item +
                            " cost?";
        auto [req_id, cents] =
            receipt_money(work, "supplying-missing-" + std::to_string(idx), probe, tc);
        Rat expected = Rat(100) * (val - known) / unknown;
        if (!cents.has_value() || Rat(*cents) != expected) {
            throw std::invalid_argument(
                "Supplying the missing merchandise amount failed an independent arithmetic check.");
        }
        recovery.push_back(req_id.value_or(""));
    }
    std::vector<std::string> evidence = {author};
    evidence.insert(evidence.end(), signed_ids.begin(), signed_ids.end());
    evidence.push_back(negative_id);
    evidence.push_back(refusal_id);
    evidence.insert(evidence.end(), recovery.begin(), recovery.end());
    return {std::move(yes), std::move(checks), std::move(question),
            std::move(follow), std::move(evidence), std::move(alternative)};
}

void clar_acquire_charge_replies(anpm_store *store, const json &key, const fs::path &folder,
                                 const std::string &question, const TeacherClient &tc) {
    fs::path work = folder / "scope-contrast";
    ensure_dir(work);
    auto [uid, data] = tc.guard_call(
        work, "short-customer-answers",
        "A shopper is answering the given clarification question. Write two different brief and "
        "natural replies, three to seven words each, which unambiguously mean the payment was "
        "only for the service of delivering the goods. Do not use money amounts, product names, "
        "or the word no. Write replies, with no extra explanation.",
        question, schema_obj({{"first", schema_string()}, {"second", schema_string()}}));
    std::vector<std::string> options;
    std::vector<std::string> ids = {uid};
    static const std::regex kOptRe(R"(^[a-z' -]{4,65}$)");
    int i = 0;
    for (const char *k : {"first", "second"}) {
        std::string option = utf8_casefold(rstrip_chars(trim_ws(data.value(k, "")), ".!"));
        auto ws = split_ws(option);
        bool dup = std::find(options.begin(), options.end(), option) != options.end();
        if (std::regex_match(option, kOptRe) && ws.size() >= 2 && ws.size() <= 9 && !dup) {
            auto [check, read] = tc.guard_call(
                work, "short-reply-meaning-" + std::to_string(i),
                "What does this customer reply, in this dialogue, say about the first amount? "
                "Select INCLUDED if the merchandise is included, EXCLUDED if the amount was "
                "purely a delivery charge, UNKNOWN for ambiguous or irrelevant.",
                "Question: " + question + "\nCustomer: " + option,
                schema_obj({{"coverage", schema_enum({"INCLUDED", "EXCLUDED", "UNKNOWN"})}}));
            if (read.value("coverage", "") == "EXCLUDED") {
                options.push_back(option);
                ids.push_back(check);
            }
        }
        ++i;
    }
    if (!options.empty()) {
        json prog = json::array({kReceiptClarificationVersion});
        for (const auto &o : options) prog.push_back(o);
        store_admit(store, clar_reply_contract(key), prog,
                    json{{"teacher_request_id", uid}, {"native_checks", ids}});
    }
}

std::optional<json> clar_acquire(const fs::path &store_dir, anpm_store *store,
                                 const fs::path &folder, const json &obs, const json &review,
                                 const TeacherClient &tc) {
    try {
        auto te = clar_teaching_examples(folder, obs, review, tc);
        json row = rt_finalize(te.yes, te.checks, store, tc);
        std::string q = obs.at("prompt").get<std::string>();
        auto fr = clar_frame(q);
        if (!fr.has_value()) throw std::invalid_argument("Invalid clarification frame.");
        auto &[key, spans] = *fr;
        auto q_off = utf8_cp_offsets(q);
        std::string yes_q = te.yes.at("prompt").get<std::string>();
        auto y_off = utf8_cp_offsets(yes_q);
        int original = byte_to_cp(q_off, q.find(". ")) + 2;
        int amended = byte_to_cp(y_off, yes_q.find(". ")) + 2;
        std::string amount = obs.at("ports").at("total").get<std::string>();
        std::string q_head = cp_slice(q, q_off, 0, original);
        Bytes positions;
        for (const auto &name_j : row.at("graph_ports")) {
            std::string name = name_j.get<std::string>();
            int start = 0, end = 0;
            if (name == "total") {
                size_t p1 = q_head.find(amount);
                if (p1 == std::string::npos || q_head.find(amount, p1 + 1) != std::string::npos)
                    throw std::invalid_argument("Opening amount cannot be uniquely grounded.");
                start = byte_to_cp(q_off, p1);
                end = start + utf8_cp_len(amount);
            } else {
                const json &s = row.at("ports").at(name);
                start = s.at("start").get<int>() - amended + original;
                end = s.at("end").get<int>() - amended + original;
                if (cp_slice(q, q_off, start, end) != s.at("text").get<std::string>())
                    throw std::invalid_argument(
                        "A purported shared operand changed across the scope intervention.");
            }
            std::vector<uint8_t> ids;
            for (size_t i = 0; i < spans.size(); ++i) {
                if (spans[i].start == start && spans[i].end == end)
                    ids.push_back(static_cast<uint8_t>(i));
            }
            if (ids.size() != 1)
                throw std::invalid_argument(
                    "Incomplete correspondence between verified source and serving frame.");
            positions.push_back(ids[0]);
        }
        auto sorted_pos = positions;
        std::sort(sorted_pos.begin(), sorted_pos.end());
        if (sorted_pos != Bytes{0, 1, 2, 3})
            throw std::invalid_argument("The four price operands must bind independently.");
        std::string target = contract_id_cpp(row.at("graph_key"));
        size_t total_idx = 0;
        for (size_t i = 0; i < row.at("graph_ports").size(); ++i) {
            if (row["graph_ports"][i].get<std::string>() == "total") {
                total_idx = i;
                break;
            }
        }
        std::string opt0 = rstrip_chars(
            replace_all(utf8_casefold(te.alternative), utf8_casefold(amount), "{amount}"), ".");
        json program = json::array({
            kReceiptClarificationVersion,
            target,
            to_hex(positions.data(), positions.size()),
            std::to_string(total_idx),
            replace_all(te.question, amount, "{amount}"),
            te.follow,
            opt0,
        });
        auto prior = store_lookup_execution(store, key);
        if (prior.has_value() && prior->at("program") != program)
            throw std::invalid_argument("Conflicting independently verified scope prompts.");
        std::vector<std::string> checks_ev;
        std::set<std::string> seen_ev;
        auto add_ev = [&](const std::string &s) {
            if (seen_ev.insert(s).second) checks_ev.push_back(s);
        };
        for (const auto &r : obs.at("receipts")) add_ev(r.get<std::string>());
        add_ev(review.at("native").get<std::string>());
        add_ev(review.at("world_id").get<std::string>());
        for (const auto &e : row.at("evidence")) add_ev(e.get<std::string>());
        for (const auto &e : te.evidence) add_ev(e);
        store_admit(store, key, program,
                    json{
                        {"teacher_request_id", obs.at("teacher_id")},
                        {"native_checks", checks_ev},
                        {"basis",
                         "Compared inclusion, charge-only and independently supplied merchandise amounts."},
                    });
        link_remember(store_dir, key, "confirmed_merchandise_total", row.at("graph_key"),
                      "purchase_amounts", "unit_price");
        json result = {
            {"decision", prior.has_value() ? "verified" : "admitted"},
            {"reason", "The total needs a scope clarification before a numerical answer."},
            {"proposed_domain", "purchase_clarification"},
            {"rules", json::array()},
            {"contract", key},
            {"contract_id", contract_id_cpp(key)},
            {"target", target},
        };
        try {
            clar_acquire_charge_replies(store, key, folder, te.question, tc);
        } catch (const std::exception &e) {
            result["additional_reply_lesson"] = json{{"decision", "withheld"}, {"reason", e.what()}};
        }
        save_json_atomic(folder / "clarification-admission.json", result);
        return result;
    } catch (const std::exception &e) {
        save_json_atomic(folder / "clarification-withheld.json", json{{"reason", e.what()}});
        return std::nullopt;
    }
}

/* Role teacher helpers */
int64_t rt_cash(const Rat &x) {
    Rat cents = x * Rat(100);
    if (!cents.is_int() || cents.is_neg())
        throw std::invalid_argument("A witness must have an exact nonnegative cent amount.");
    return cents.to_int64();
}

std::string rt_transformed(const json &row, const std::vector<std::string> &values, bool swap) {
    const json &ports = row.at("ports");
    const json &items = row.at("items");
    std::map<std::string, std::string> amounts = {
        {"known_quantity", values[0]},
        {"unknown_quantity", values[1]},
        {"known_unit_price", values[2]},
        {"total", values[3]},
    };
    std::vector<std::pair<json, std::string>> subs;
    for (const auto &[k, n] : amounts) {
        const json &span = ports.at(k);
        subs.emplace_back(span, rel_changed_amount(span, n));
    }
    if (swap) {
        std::optional<json> package;
        if (row.contains("referent_proposals") && row["referent_proposals"].is_array()) {
            for (const auto &r : row["referent_proposals"]) {
                if (r.value("relation", "") == "container_content") {
                    package = r;
                    break;
                }
            }
        }
        if (package.has_value()) {
            subs.emplace_back(package->at("container"),
                              utf8_casefold(items.at("unknown").at("goal").at("text").get<std::string>()));
        }
        for (const auto &[kind, other] :
             std::vector<std::pair<std::string, std::string>>{{"known", "unknown"}, {"unknown", "known"}}) {
            const json &src = items.at(kind);
            const json &dest = items.at(other);
            std::string singular =
                dest.at(other == "known" ? "unit_price" : "goal").at("text").get<std::string>();
            std::string plural = dest.at("quantity").at("text").get<std::string>();
            if (package.has_value() && other == "known") {
                singular = package->at("container").at("text").get<std::string>() + " of " +
                           utf8_casefold(package->at("target").get<std::string>());
            }
            if (rt_keys(singular) == rt_keys(plural) &&
                utf8_casefold(singular) == utf8_casefold(plural)) {
                auto words = split_ws(singular);
                if (!words.empty() && ascii_lower(words.back()).ends_with("s")) {
                    words.back() = count_scope_lemma(words.back());
                    singular = join_vec(words, " ");
                }
            }
            for (auto it = src.begin(); it != src.end(); ++it) {
                std::string role = it.key();
                const json &m = it.value();
                std::string mtext = m.at("text").get<std::string>();
                std::string name = (role == "quantity" || mtext.ends_with("s")) ? plural : singular;
                if (!mtext.empty() && mtext[0] >= 'A' && mtext[0] <= 'Z')
                    name = capitalize_first(name);
                else
                    name = utf8_casefold(name);
                subs.emplace_back(m, std::move(name));
            }
        }
    }
    return rt_rebuild(row.at("prompt").get<std::string>(), subs);
}

std::vector<json> rt_check_abbreviations(const json &row, const fs::path &folder,
                                         const TeacherClient &tc) {
    std::vector<json> checks;
    if (!row.contains("referent_proposals") || !row["referent_proposals"].is_array()) return checks;
    for (const auto &ref : row["referent_proposals"]) {
        std::string rel = ref.at("relation").get<std::string>();
        if (rel == "inflection") {
            auto c = rel_check_inflection(folder, ref, tc);
            checks.insert(checks.end(), c.begin(), c.end());
            continue;
        }
        if (rel == "container_content") {
            auto c = rel_check_package(folder, row, ref, tc);
            checks.insert(checks.end(), c.begin(), c.end());
            continue;
        }
        std::string kind = ref.at("kind").get<std::string>();
        std::string other = (kind == "known") ? "unknown" : "known";
        std::string name = ref.at("source").get<std::string>();
        std::string shrt = ref.at("target").get<std::string>();
        std::string rival = row.at("items").at(other).at("quantity").at("text").get<std::string>();
        std::string role = (kind == "known") ? "unit_price" : "goal";
        const json &occur = row.at("items").at(kind).at(role);
        std::string marked = rt_rebuild(row.at("prompt").get<std::string>(),
                                        {{occur, "[" + occur.at("text").get<std::string>() + "]"}});
        auto [uid, which] = tc.guard_call(
            folder, kind + "-full-referent",
            "Which previously named group of merchandise does the bracketed occurrence refer to "
            "in this purchase? Select the exact full group name, not the requested arithmetic. "
            "Return AMBIGUOUS for two or more matches.",
            marked, schema_obj({{"name", schema_enum({name, rival, "AMBIGUOUS", "OTHER"})}}));
        json proof = {
            {"label", kind + "-full-referent"},
            {"id", uid},
            {"expected", name},
            {"actual", which.value("name", "")},
            {"prompt", marked},
        };
        if (which.value("name", "") != name) {
            std::string frame = rt_transformed(row, {"2", "5", "3.00", "36.00"}, false);
            json alts = json::array();
            bool all_ok = true;
            for (const auto &[tk, amt] :
                 std::vector<std::pair<std::string, int64_t>>{{"known", 300}, {"unknown", 600}}) {
                std::string full = row.at("items").at(tk).at("quantity").at("text").get<std::string>();
                std::string probe = frame +
                                    "\nInstead, price a single extra unit from the group named "
                                    "\xE2\x80\x9C" + full +
                                    "\xE2\x80\x9D at the same per-item price in this transaction. "
                                    "What is the price of that single extra unit?";
                auto [pid, price] = receipt_money(folder, kind + "-resolve-price-" + tk, probe, tc);
                bool ok = price.has_value() && *price == amt;
                if (!ok) all_ok = false;
                alts.push_back(json{
                    {"id", pid.value_or("")},
                    {"expected", amt},
                    {"actual", price.has_value() ? json(*price) : json(nullptr)},
                    {"prompt", probe},
                });
            }
            if (all_ok) {
                proof["id"] = alts[0]["id"];
                proof["actual"] = name;
                proof["decision"] = "resolved by distinct prices of both named groups";
            }
            proof["first_teacher_vote"] = which.value("name", "");
            proof["first_teacher_id"] = uid;
            proof["alternate_prices"] = std::move(alts);
        }
        checks.push_back(std::move(proof));

        std::string question =
            "Consider distinct inventory groups named \xE2\x80\x9C" "amber " + shrt +
            "\xE2\x80\x9D and \xE2\x80\x9C" "gray " + shrt +
            "\xE2\x80\x9D. A customer refers to \xE2\x80\x9C" + shrt +
            "\xE2\x80\x9D and gives no color, price, order or other identifying information. Can "
            "that name alone distinguish exactly one of those groups?";
        auto [uid2, which2] = tc.guard_call(
            folder, kind + "-conflicting-heads",
            "Judge whether the quoted short name uniquely identifies a group from the stated information.",
            question, schema_obj({{"reference", schema_enum({"UNIQUE", "AMBIGUOUS"})}}));
        checks.push_back(json{
            {"label", kind + "-conflicting-heads"},
            {"id", uid2},
            {"expected", "AMBIGUOUS"},
            {"actual", which2.value("reference", "")},
            {"prompt", question},
        });

        const json &source = row.at("items").at(kind).at("quantity");
        std::string amended = rt_rebuild(row.at("prompt").get<std::string>(),
                                         {{source, "blue " + source.at("text").get<std::string>()}});
        auto [uid3, value] = receipt_money(folder, kind + "-modified-declaration", amended, tc);
        checks.push_back(json{
            {"label", kind + "-modified-declaration"},
            {"id", uid3.value_or("")},
            {"expected", row.at("cents")},
            {"actual", value.has_value() ? json(*value) : json(nullptr)},
            {"prompt", amended},
        });
    }
    return checks;
}

json rt_dissent(const fs::path &folder, const std::string &q, const TeacherClient &tc) {
    fs::path p = folder / "independent-interpretation.json";
    std::string instruction =
        "Read the whole question in ordinary English. Say which purchase amount is stated in the "
        "opening sentence, write the equation it warrants, and answer the last sentence. If there "
        "are genuinely different supported readings with different answers, explain both and ask "
        "for a clarification. Do not invent a fee, discount or other transaction.";
    json native;
    std::error_code ec;
    if (fs::is_regular_file(p, ec)) {
        json saved = read_json_file(p);
        if (saved.value("instruction", "") != instruction || saved.value("prompt", "") != q)
            throw std::invalid_argument("Saved independent-interpretation belongs to another prompt");
        native = saved.at("native");
    } else {
        if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
        native = tc.request_teacher(
            json::array({{{"role", "system"}, {"content", instruction}},
                         {{"role", "user"}, {"content", q}}}),
            1350, std::nullopt, "text", folder.string(), "independent-interpretation");
        save_json_atomic(p, json{{"instruction", instruction}, {"prompt", q}, {"native", native}});
    }
    std::string case1 =
        "A buyer receives goods. The seller charges the stated sum for the entire order, and "
        "there are no separate charges.";
    std::string case2 =
        "A buyer receives goods. The seller charges the stated sum for the delivery service and "
        "separately charges for each of the goods. The total paid for goods is unavailable.";
    std::string instruction2 =
        "Check the complete passage below against each proposed account. For each specify whether "
        "the actual WORDING positively supports that account, explicitly conflicts with it, or "
        "would merely fail to rule it out. Distinguish an invented charge from a genuinely "
        "available alternative meaning of a stated sum. List the shortest exact quotation that "
        "establishes what was priced.";
    auto [uid, x] = tc.guard_call(
        folder, "ambiguous-total", instruction2,
        q + "\nAccount A: " + case1 + "\nAccount B: " + case2,
        schema_obj({{"account_a", schema_enum({"SUPPORTED", "CONFLICT", "NOT_ESTABLISHED"})},
                    {"account_b", schema_enum({"SUPPORTED", "CONFLICT", "NOT_ESTABLISHED"})},
                    {"scope_quote", schema_string()}}));
    return json{
        {"native", native.at("id")},
        {"answer", native.at("answer")},
        {"finish", native.at("finish_reason")},
        {"world_id", uid},
        {"judgment", x},
    };
}

std::optional<std::pair<json, std::vector<std::string>>> rt_executable_target(anpm_store *store) {
    static constexpr const char *kPorts[4] = {
        "total", "known_quantity", "known_unit_price", "unknown_quantity"};
    for (const auto &r : store_records(store, false)) {
        if (!r.contains("contract") || !r["contract"].is_object()) continue;
        const json &ctx = r["contract"];
        if (ctx.value("policy", "") != kReceiptEquationVersion ||
            ctx.value("operation", "") != "solve_two_item_receipt")
            continue;
        auto data = store_lookup_execution(store, ctx);
        if (!data.has_value() || !data->contains("program") || !(*data)["program"].is_array() ||
            (*data)["program"].size() != 2 ||
            (*data)["program"][0].get<std::string>() != kReceiptEquationVersion)
            continue;
        auto comp = b85_decode((*data)["program"][1].get<std::string>());
        auto raw = zlib_decompress_exact(comp.data(), comp.size(), 24576);
        json frame = json::parse(raw.begin(), raw.end());
        Bytes code;
        if (!from_hex(frame.at("program").get<std::string>(), code) || code.size() != 7) continue;
        if (code[3] != 34 || code[4] != 33 || code[6] != 35) continue;
        int cardinal = frame.at("known").get<int>();
        int target = frame.at("asked").get<int>();
        if (code[5] != target || (code[1] != cardinal && code[2] != cardinal)) continue;
        int price = (code[1] == cardinal) ? code[2] : code[1];
        std::vector<int> positions = {code[0], cardinal, price, target};
        std::set<int> pset(positions.begin(), positions.end());
        if (pset != std::set<int>{0, 1, 2, 3}) continue;
        std::vector<std::string> physical(4);
        for (size_t i = 0; i < 4; ++i) physical[static_cast<size_t>(positions[i])] = kPorts[i];
        return std::make_pair(ctx, std::move(physical));
    }
    return std::nullopt;
}

fs::path rt_teacher_folder(const fs::path &store_dir, const TeacherClient &tc) {
    std::string identity = sha256_hex(py_json_dumps(tc.teacher_configuration(), false, true));
    return store_dir / "purchase-role-evidence-v1" / identity;
}

} // namespace

/* ============================================================================
 * moc_receipt_algebra.py exports
 * ============================================================================ */

std::vector<json> receipt_quantities(std::string_view prompt) {
    // (?<![\w.])\d+(?:\.\d+)?(?![\w]|\.\d)
    auto u = utf8_to_u32(prompt);
    auto offsets = utf8_cp_offsets(prompt);
    const size_t n = u.size();
    std::vector<json> out;
    size_t i = 0;
    while (i < n) {
        if (u[i] >= '0' && u[i] <= '9') {
            bool left_ok = (i == 0) || (!is_word_cp_r(u[i - 1]) && u[i - 1] != '.');
            if (left_ok) {
                size_t j = i;
                while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
                if (j + 1 < n && u[j] == '.' && u[j + 1] >= '0' && u[j + 1] <= '9') {
                    ++j;
                    while (j < n && u[j] >= '0' && u[j] <= '9') ++j;
                }
                bool bad_right =
                    (j < n && is_word_cp_r(u[j])) ||
                    (j + 1 < n && u[j] == '.' && u[j + 1] >= '0' && u[j + 1] <= '9');
                if (!bad_right) {
                    std::string lit = cp_slice(prompt, offsets, static_cast<int>(i), static_cast<int>(j));
                    out.push_back(json{
                        {"start", static_cast<int>(i)},
                        {"end", static_cast<int>(j)},
                        {"literal", lit},
                        {"value", Rat::parse(lit).to_string()},
                    });
                    i = j;
                    continue;
                }
            }
        }
        ++i;
    }
    return out;
}

std::vector<std::string> receipt_equations(std::string_view answer, std::string_view symbol) {
    std::vector<std::string> out;
    size_t pos = 0;
    while (pos < answer.size()) {
        size_t p_paren = answer.find("\\(", pos);
        size_t p_dol = answer.find("$$", pos);
        size_t start = std::min(p_paren, p_dol);
        if (start == std::string_view::npos) break;
        bool is_paren = (start == p_paren);
        std::string_view close_tok = is_paren ? "\\)" : "$$";
        size_t close = answer.find(close_tok, start + 2);
        if (close == std::string_view::npos) break;
        std::string body(answer.substr(start + 2, close - (start + 2)));
        pos = close + 2;

        std::string src = trim_ws(body);
        src = replace_all(src, "\\times", "*");
        src = replace_all(src, "\\cdot", "*");
        src = replace_all(src, "\xC3\x97", "*");       // ×
        src = replace_all(src, "\xE2\x88\x92", "-");   // −
        if (std::count(src.begin(), src.end(), '=') != 1 || utf8_cp_len(src) > 256) continue;
        auto atoms = tokenize_eq_symbols(src);
        std::string joined = join_vec(atoms, "");
        std::string stripped;
        for (char32_t c : utf8_to_u32(src)) {
            if (!is_unicode_space_cp(c)) {
                std::u32string one(1, c);
                stripped += u32_to_utf8(one);
            }
        }
        if (joined != stripped) continue;
        bool bad_alpha = false;
        for (const auto &t : atoms) {
            if (is_unicode_alpha_str(t) && t != symbol) {
                bad_alpha = true;
                break;
            }
        }
        if (bad_alpha) continue;
        std::vector<std::string> expl;
        for (size_t i = 0; i < atoms.size(); ++i) {
            const auto &tok = atoms[i];
            if (i > 0) {
                const auto &prev = atoms[i - 1];
                bool prev_val = (!prev.empty() && prev.back() >= '0' && prev.back() <= '9') ||
                                prev == symbol || prev == ")";
                bool cur_val = tok == symbol || tok == "(" ||
                               (!tok.empty() && tok[0] >= '0' && tok[0] <= '9');
                if (prev_val && cur_val) expl.push_back("*");
            }
            expl.push_back(tok);
        }
        out.push_back(join_vec(expl, ""));
    }
    return out;
}

std::vector<json> receipt_alternatives(std::string_view answer, std::string_view prompt,
                                       std::string_view unknown) {
    auto q = receipt_quantities(prompt);
    if (q.empty() || q.size() > 6) return {};
    std::vector<Rat> q_vals;
    q_vals.reserve(q.size());
    for (const auto &p : q) q_vals.push_back(Rat::parse(p.at("value").get<std::string>()));
    auto q_sorted = q_vals;
    std::sort(q_sorted.begin(), q_sorted.end());

    for (const auto &eq : receipt_equations(answer, unknown)) {
        auto syms = tokenize_eq_symbols(eq);
        std::vector<Rat> vals;
        for (const auto &t : syms) {
            if (!t.empty() && t[0] >= '0' && t[0] <= '9') vals.push_back(Rat::parse(t));
        }
        auto vals_sorted = vals;
        std::sort(vals_sorted.begin(), vals_sorted.end());
        if (vals_sorted != q_sorted) continue;

        size_t eq_pos = eq.find('=');
        auto lhs_toks = tokenize_eq_symbols(std::string_view(eq).substr(0, eq_pos));
        auto rhs_toks = tokenize_eq_symbols(std::string_view(eq).substr(eq_pos + 1));

        std::vector<int> perm(q.size());
        std::iota(perm.begin(), perm.end(), 0);
        std::vector<json> candidates;
        do {
            bool match = true;
            for (size_t i = 0; i < vals.size(); ++i) {
                if (vals[i] != q_vals[static_cast<size_t>(perm[i])]) {
                    match = false;
                    break;
                }
            }
            if (!match) continue;
            try {
                EqParser lp{lhs_toks, 0, std::string(unknown), &perm, 0};
                json ltree = lp.parse_expr();
                if (lp.pos != lhs_toks.size()) continue;
                EqParser rp{rhs_toks, 0, std::string(unknown), &perm, lp.perm_idx};
                json rtree = rp.parse_expr();
                if (rp.pos != rhs_toks.size()) continue;
                auto [lcoef, loff] = alg_affine(ltree);
                auto [rcoef, roff] = alg_affine(rtree);
                json cand = alg_op("divide", alg_op("subtract", roff, loff),
                                   alg_op("subtract", lcoef, rcoef));
                if (std::find(candidates.begin(), candidates.end(), cand) == candidates.end())
                    candidates.push_back(std::move(cand));
            } catch (const std::exception &) {
            }
        } while (std::next_permutation(perm.begin(), perm.end()));
        if (!candidates.empty()) return candidates;
    }
    return {};
}

Rat receipt_evaluate_tree(const json &tree, const std::vector<Rat> &values) {
    if (tree.size() == 1) {
        size_t idx = static_cast<size_t>(std::stoi(tree[0].get<std::string>().substr(1)));
        if (idx >= values.size()) throw std::invalid_argument("Port index out of range");
        return values[idx];
    }
    std::string op = tree[0].get<std::string>();
    if (op == "constant") return Rat::parse(tree[1].get<std::string>());
    Rat a = receipt_evaluate_tree(tree[1], values);
    Rat b = receipt_evaluate_tree(tree[2], values);
    if (op == "add") return a + b;
    if (op == "subtract") return a - b;
    if (op == "multiply") return a * b;
    if (op == "divide") return a / b;
    throw std::invalid_argument("Unknown receipt algebra op: " + op);
}

std::string receipt_rebind(std::string_view source, const std::vector<std::string> &values) {
    auto slots = receipt_quantities(source);
    if (slots.size() != values.size()) throw std::invalid_argument("Mismatched source ports");
    std::string q(source);
    for (size_t i = slots.size(); i-- > 0;) {
        auto offsets = utf8_cp_offsets(q);
        int a = slots[i].at("start").get<int>();
        int b = slots[i].at("end").get<int>();
        q = q.substr(0, offsets[a]) + values[i] + q.substr(offsets[b]);
    }
    return q;
}

Bytes receipt_encode_tree(const json &program) {
    if (program.size() == 1) {
        return {static_cast<uint8_t>(std::stoi(program[0].get<std::string>().substr(1)))};
    }
    std::string op = program[0].get<std::string>();
    if (op == "constant") {
        return {static_cast<uint8_t>(16 + std::stoi(program[1].get<std::string>()))};
    }
    Bytes out = receipt_encode_tree(program[1]);
    Bytes rhs = receipt_encode_tree(program[2]);
    out.insert(out.end(), rhs.begin(), rhs.end());
    uint8_t code = 0;
    if (op == "add") code = 32;
    else if (op == "subtract") code = 33;
    else if (op == "multiply") code = 34;
    else if (op == "divide") code = 35;
    else throw std::invalid_argument("Unknown op in receipt_encode_tree");
    out.push_back(code);
    return out;
}

Rat receipt_run_postfix(const Bytes &code, const std::vector<Rat> &values) {
    std::vector<Rat> stk;
    for (uint8_t n : code) {
        if (n < values.size()) {
            stk.push_back(values[n]);
        } else if (n == 16 || n == 17) {
            stk.emplace_back(static_cast<int64_t>(n - 16));
        } else if (n >= 32 && n < 36 && stk.size() >= 2) {
            Rat b = stk.back();
            stk.pop_back();
            Rat a = stk.back();
            stk.pop_back();
            if (n == 32) stk.push_back(a + b);
            else if (n == 33) stk.push_back(a - b);
            else if (n == 34) stk.push_back(a * b);
            else stk.push_back(a / b);
        } else {
            throw std::invalid_argument("Invalid or unbound packed operand");
        }
    }
    if (stk.size() != 1) throw std::invalid_argument("Invalid packed result");
    return stk[0];
}

/* ============================================================================
 * moc_receipt_ports.py exports
 * ============================================================================ */

std::optional<json> receipt_compile_frame(std::string_view prompt, const json &ground,
                                          const Bytes &program, std::string_view symbol) {
    auto ports = receipt_quantities(prompt);
    if (!ground.value("agreed", false) || ports.size() != 4) return std::nullopt;
    int known = ground.at("slots").at("known").get<int>();
    int asked = ground.at("slots").at("missing").get<int>();
    std::string pair[2] = {ground.at("first").at("known_quantity").get<std::string>(),
                           ground.at("first").at("missing_quantity").get<std::string>()};
    std::set<std::string> toks[2];
    static const std::regex kAlpha("[A-Za-z]+");
    for (int i = 0; i < 2; ++i) {
        std::string cf = utf8_casefold(pair[i]);
        for (std::sregex_iterator it(cf.begin(), cf.end(), kAlpha), end; it != end; ++it)
            toks[i].insert((*it)[0].str());
    }
    std::string labels[2];
    for (int i = 0; i < 2; ++i) {
        std::vector<std::string> diff;
        for (const auto &w : toks[i]) {
            if (!toks[1 - i].count(w)) diff.push_back(w);
        }
        if (diff.size() != 1) return std::nullopt;
        labels[i] = diff[0];
    }
    auto pu = utf8_to_u32(prompt);
    auto offsets = utf8_cp_offsets(prompt);
    std::vector<std::tuple<int, int, std::string>> taglets;
    int labelports[2] = {known, asked};
    for (int i = 0; i < 2; ++i) {
        auto wu = utf8_to_u32(labels[i]);
        std::vector<std::pair<int, int>> hits;
        for (size_t pos = 0; pos + wu.size() <= pu.size(); ++pos) {
            bool eq = true;
            for (size_t k = 0; k < wu.size(); ++k) {
                char32_t a = pu[pos + k], b = wu[k];
                if (a >= 'A' && a <= 'Z') a += 32;
                if (b >= 'A' && b <= 'Z') b += 32;
                if (a != b) {
                    eq = false;
                    break;
                }
            }
            if (!eq) continue;
            bool l_ok = (pos == 0) || !is_word_cp_r(pu[pos - 1]);
            bool r_ok = (pos + wu.size() == pu.size()) || !is_word_cp_r(pu[pos + wu.size()]);
            if (l_ok && r_ok) {
                hits.emplace_back(static_cast<int>(pos), static_cast<int>(pos + wu.size()));
                pos += wu.size() - 1;
            }
        }
        size_t bpos = prompt.find(pair[i]);
        if (bpos == std::string_view::npos) return std::nullopt;
        int span0 = byte_to_cp(offsets, bpos);
        int span1 = span0 + utf8_cp_len(pair[i]);
        std::vector<std::pair<int, int>> numeric, external;
        for (const auto &h : hits) {
            if (span0 <= h.first && h.first < span1) numeric.push_back(h);
            else external.push_back(h);
        }
        if (numeric.size() != 1 || external.size() != 1) return std::nullopt;
        taglets.emplace_back(numeric[0].first, numeric[0].second,
                             "item" + std::to_string(labelports[i]));
        taglets.emplace_back(external[0].first, external[0].second,
                             "price_item" + std::to_string(i));
    }
    for (size_t i = 0; i < ports.size(); ++i) {
        taglets.emplace_back(ports[i]["start"].get<int>(), ports[i]["end"].get<int>(),
                             "n" + std::to_string(i));
    }
    std::sort(taglets.begin(), taglets.end());
    std::vector<std::string> literals, types;
    int end = 0;
    for (const auto &[l, r, name] : taglets) {
        if (l < end) return std::nullopt;
        literals.push_back(cp_slice(prompt, offsets, end, l));
        types.push_back(name);
        end = r;
    }
    literals.push_back(cp_slice(prompt, offsets, end, static_cast<int>(pu.size())));
    return json{
        {"literals", std::move(literals)},
        {"types", std::move(types)},
        {"labels", json::array({labels[0], labels[1]})},
        {"known", known},
        {"asked", asked},
        {"program", to_hex(program.data(), program.size())},
        {"symbol", std::string(symbol)},
    };
}

std::optional<int64_t> receipt_interpret(const json &frame, std::string_view prompt) {
    auto m = match_frame_fields(frame, prompt);
    if (!m.has_value() && frame.contains("goals") && frame["goals"].is_array() &&
        !frame["goals"].empty()) {
        auto pu = utf8_to_u32(prompt);
        auto poff = utf8_cp_offsets(prompt);
        std::string head = frame.at("head").get<std::string>();
        std::string orig_q = frame.at("original_question").get<std::string>();
        for (size_t i = 0; i + 1 < pu.size(); ++i) {
            if ((pu[i] == '.' || pu[i] == '!' || pu[i] == '?') && is_unicode_space_cp(pu[i + 1])) {
                size_t j = i + 1;
                while (j < pu.size() && is_unicode_space_cp(pu[j])) ++j;
                std::string query =
                    utf8_casefold(trim_ws(cp_slice(prompt, poff, static_cast<int>(j), static_cast<int>(pu.size()))));
                for (const auto &gj : frame["goals"]) {
                    std::string goal = utf8_casefold(gj.get<std::string>());
                    size_t lpos = goal.find("lantern");
                    if (lpos == std::string::npos) continue;
                    std::string prefix = goal.substr(0, lpos);
                    std::string suffix = " " + head + goal.substr(lpos + 7);
                    if (query.size() > prefix.size() + suffix.size() &&
                        query.starts_with(prefix) && query.ends_with(suffix)) {
                        std::string item = query.substr(prefix.size(),
                                                        query.size() - prefix.size() - suffix.size());
                        if (is_ascii_alpha(item)) {
                            std::string subst = cp_slice(prompt, poff, 0, static_cast<int>(j)) + orig_q;
                            auto possible = match_frame_fields(frame, subst);
                            if (possible.has_value() &&
                                item == utf8_casefold(possible->at("price_item1"))) {
                                m = std::move(possible);
                                break;
                            }
                        }
                    }
                }
                if (m.has_value()) break;
            }
        }
    }
    if (!m.has_value()) return std::nullopt;
    int known = frame.at("known").get<int>();
    int asked = frame.at("asked").get<int>();
    std::map<std::string, Rat> named;
    for (int i : {known, asked}) {
        std::string item_k = utf8_casefold(m->at("item" + std::to_string(i)));
        Rat q = Rat::parse(m->at("n" + std::to_string(i)));
        named[item_k] = q;
    }
    std::string p0 = utf8_casefold(m->at("price_item0"));
    std::string p1 = utf8_casefold(m->at("price_item1"));
    if (named.size() != 2 || p0 == p1) return std::nullopt;
    for (const auto &[_, q] : named) {
        if (!q.is_int() || !q.is_pos()) return std::nullopt;
    }
    std::vector<Rat> vals(4);
    for (int i = 0; i < 4; ++i) vals[static_cast<size_t>(i)] = Rat::parse(m->at("n" + std::to_string(i)));
    if (!named.count(p0) || !named.count(p1)) return std::nullopt;
    vals[static_cast<size_t>(known)] = named.at(p0);
    vals[static_cast<size_t>(asked)] = named.at(p1);
    for (const auto &v : vals) {
        if (!v.is_pos()) return std::nullopt;
    }
    Bytes code;
    if (!from_hex(frame.at("program").get<std::string>(), code)) return std::nullopt;
    try {
        Rat res = receipt_run_postfix(code, vals);
        Rat cents = res * Rat(100);
        if (cents.is_neg() || !cents.is_int()) return std::nullopt;
        return cents.to_int64();
    } catch (...) {
        return std::nullopt;
    }
}

/* ============================================================================
 * moc_receipt_observations.py
 * ============================================================================ */

std::pair<std::optional<std::string>, std::optional<int64_t>> receipt_money(
    const fs::path &folder, const std::string &name, const std::string &question,
    const TeacherClient &tc) {
    ensure_dir(folder);
    fs::path file = folder / (name + "-worked.json");
    std::string system =
        "Solve the word problem and show the equation and arithmetic. End with a single line: "
        "Final price = <decimal amount> dollars.";
    json out;
    std::error_code ec;
    if (fs::exists(file, ec)) {
        json row = read_json_file(file);
        if (row.value("instruction", "") != system || row.value("prompt", "") != question)
            throw std::invalid_argument("Mismatched saved case");
        out = row.at("native");
    } else {
        if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
        out = tc.request_teacher(
            json::array({{{"role", "system"}, {"content", system}},
                         {{"role", "user"}, {"content", question}}}),
            1800, std::nullopt, "worked", folder.string(), name + "-worked");
        save_json_atomic(file, json{{"instruction", system}, {"prompt", question}, {"native", out}});
    }
    auto get_id = [](const json &j) -> std::optional<std::string> {
        if (j.contains("id") && j["id"].is_string()) return j["id"].get<std::string>();
        return std::nullopt;
    };
    if (out.value("teacher_identity", json()) != tc.teacher_configuration())
        return {get_id(out), std::nullopt};
    if (out.value("finish_reason", "") != "eos") {
        fs::path retry = folder / (name + "-targeted.json");
        std::string direct =
            "First identify which item the final sentence asks about. Use its stated unit price "
            "if supplied, or solve for it from the stated total. Express the monetary conclusion "
            "exactly. End on one line: Final price = <decimal amount> dollars.";
        if (fs::is_regular_file(retry, ec)) {
            json rec = read_json_file(retry);
            if (rec.value("prompt", "") != question || rec.value("instruction", "") != direct)
                throw std::invalid_argument("Changed retry question");
            out = rec.at("native");
        } else {
            if (!tc.cb && !tc.skip_headroom) require_headroom_cpp();
            out = tc.request_teacher(
                json::array({{{"role", "system"}, {"content", direct}},
                             {{"role", "user"}, {"content", question}}}),
                2400, std::nullopt, "worked", folder.string(), name + "-targeted");
            save_json_atomic(retry,
                             json{{"instruction", direct}, {"prompt", question}, {"native", out}});
        }
        if (out.value("finish_reason", "") != "eos" ||
            out.value("teacher_identity", json()) != tc.teacher_configuration())
            return {get_id(out), std::nullopt};
    }
    std::string a = out.value("answer", "");
    static const std::regex kStripRe(R"(\*|\\\(|\\\)|\\\[|\\\]|\\boxed\{|\\text\{|\})");
    a = rstrip_chars(std::regex_replace(a, kStripRe, ""), " \t\r\n");
    static const std::regex kFinalRe(
        R"(final\s+price\s*(?:=|:|is)\s*\$?\s*(\d+(?:\.\d+)?)\s*(?:dollars?)?\s*[.!]?\s*$)",
        std::regex::icase);
    std::vector<std::string> results;
    for (std::sregex_iterator it(a.begin(), a.end(), kFinalRe), end; it != end; ++it)
        results.push_back((*it)[1].str());
    if (results.size() != 1) return {get_id(out), std::nullopt};
    Rat cents = Rat::parse(results[0]) * Rat(100);
    if (!cents.is_int()) return {get_id(out), std::nullopt};
    return {get_id(out), cents.to_int64()};
}

/* ============================================================================
 * moc_receipt_role_teacher.py shared helpers
 * ============================================================================ */

json rt_location(std::string_view q, int start, int end) {
    return json{{"text", cp_slice(q, start, end)}, {"start", start}, {"end", end}};
}

std::optional<json> rt_quoted(std::string_view q, std::string_view text,
                              const std::optional<json> &within) {
    if (trim_ws(text).empty()) return std::nullopt;
    auto qu = utf8_to_u32(q);
    auto tu = utf8_to_u32(text);
    auto qoff = utf8_cp_offsets(q);
    int start = within.has_value() ? within->at("start").get<int>() : 0;
    int end = within.has_value() ? within->at("end").get<int>() : static_cast<int>(qu.size());
    bool first_alnum = !tu.empty() && is_unicode_alnum_cp(tu.front());
    bool last_alnum = !tu.empty() && is_unicode_alnum_cp(tu.back());

    auto lc = [](char32_t c) -> char32_t {
        if (c >= 'A' && c <= 'Z') return c + 32;
        return c;
    };
    std::vector<std::pair<int, int>> hits;
    for (int i = start; i + static_cast<int>(tu.size()) <= end; ++i) {
        bool eq = true;
        for (size_t k = 0; k < tu.size(); ++k) {
            if (lc(qu[static_cast<size_t>(i) + k]) != lc(tu[k])) {
                eq = false;
                break;
            }
        }
        if (!eq) continue;
        int j = i + static_cast<int>(tu.size());
        bool l_ok = !first_alnum || i == 0 || !is_unicode_alnum_cp(qu[static_cast<size_t>(i - 1)]);
        bool r_ok = !last_alnum || j == static_cast<int>(qu.size()) ||
                    !is_unicode_alnum_cp(qu[static_cast<size_t>(j)]);
        if (l_ok && r_ok) {
            hits.emplace_back(i, j);
            i = j - 1;
        }
    }
    if (hits.size() != 1) return std::nullopt;
    return json{
        {"text", cp_slice(q, qoff, hits[0].first, hits[0].second)},
        {"start", hits[0].first},
        {"end", hits[0].second},
    };
}

std::optional<json> rt_sentence(std::string_view q, const json &span) {
    if (!span.is_object()) return std::nullopt;
    int ss = span.at("start").get<int>();
    int se = span.at("end").get<int>();
    auto qu = utf8_to_u32(q);
    auto qoff = utf8_cp_offsets(q);
    int start = 0;
    for (size_t i = 0; i < qu.size(); ++i) {
        if ((qu[i] == '.' || qu[i] == '!' || qu[i] == '?') && i + 1 < qu.size() &&
            is_unicode_space_cp(qu[i + 1])) {
            int boundary = static_cast<int>(i + 1);
            if (start <= ss && se <= boundary) {
                return json{{"text", cp_slice(q, qoff, start, boundary)},
                            {"start", start},
                            {"end", boundary}};
            }
            size_t j = i + 1;
            while (j < qu.size() && is_unicode_space_cp(qu[j])) ++j;
            start = static_cast<int>(j);
            i = j - 1;
        }
    }
    int n = static_cast<int>(qu.size());
    if (start <= ss && se <= n) {
        return json{{"text", cp_slice(q, qoff, start, n)}, {"start", start}, {"end", n}};
    }
    return std::nullopt;
}

std::vector<std::string> rt_keys(std::string_view phrase) {
    auto u = utf8_to_u32(phrase);
    std::vector<std::string> out;
    size_t i = 0;
    while (i < u.size()) {
        if ((u[i] >= 'A' && u[i] <= 'Z') || (u[i] >= 'a' && u[i] <= 'z')) {
            size_t j = i;
            while (j < u.size() &&
                   ((u[j] >= 'A' && u[j] <= 'Z') || (u[j] >= 'a' && u[j] <= 'z')))
                ++j;
            std::string w = ascii_lower(u32_to_utf8(std::u32string_view(u.data() + i, j - i)));
            if (w != "a" && w != "an" && w != "the" && w != "of")
                out.push_back(count_scope_lemma(w));
            i = j;
        } else {
            ++i;
        }
    }
    std::sort(out.begin(), out.end());
    return out;
}

std::optional<json> rt_noun(std::string_view q, std::string_view claim, const json &around,
                            const std::optional<json> &extra) {
    if (extra.has_value()) {
        auto exact = rt_quoted(q, claim, extra);
        if (exact.has_value()) return exact;
    }
    auto exact = rt_quoted(q, claim, around);
    if (exact.has_value()) return exact;

    std::string atext = around.at("text").get<std::string>();
    int astart = around.at("start").get<int>();
    auto au = utf8_to_u32(atext);
    std::vector<std::pair<int, int>> words;
    for (size_t i = 0; i < au.size();) {
        if ((au[i] >= 'A' && au[i] <= 'Z') || (au[i] >= 'a' && au[i] <= 'z')) {
            size_t j = i;
            while (j < au.size() &&
                   ((au[j] >= 'A' && au[j] <= 'Z') || (au[j] >= 'a' && au[j] <= 'z')))
                ++j;
            words.emplace_back(static_cast<int>(i), static_cast<int>(j));
            i = j;
        } else {
            ++i;
        }
    }
    auto wanted = rt_keys(claim);
    if (wanted.empty() || wanted.size() > 5) return std::nullopt;
    auto qoff = utf8_cp_offsets(q);
    std::vector<json> options;
    for (size_t i = 0; i < words.size(); ++i) {
        size_t jmax = std::min(words.size(), i + wanted.size() + 2);
        for (size_t j = i; j < jmax; ++j) {
            int s = astart + words[i].first;
            int e = astart + words[j].second;
            std::string sl = cp_slice(q, qoff, s, e);
            if (rt_keys(sl) == wanted) {
                options.push_back(json{{"text", sl}, {"start", s}, {"end", e}});
            }
        }
    }
    if (options.empty()) return std::nullopt;
    int min_len = std::numeric_limits<int>::max();
    for (const auto &r : options)
        min_len = std::min(min_len, utf8_cp_len(r["text"].get<std::string>()));
    std::vector<json> shorts;
    for (const auto &r : options) {
        if (utf8_cp_len(r["text"].get<std::string>()) == min_len) shorts.push_back(r);
    }
    if (shorts.size() == 1) return shorts[0];
    return std::nullopt;
}

std::optional<std::string> rt_item_head(std::string_view text) {
    std::string cf = utf8_casefold(text);
    size_t of_pos = cf.find(" of ");
    std::string before = (of_pos == std::string::npos) ? cf : cf.substr(0, of_pos);
    static const std::regex kAlpha("[a-z]+");
    std::vector<std::string> nouns;
    for (std::sregex_iterator it(before.begin(), before.end(), kAlpha), end; it != end; ++it)
        nouns.push_back((*it)[0].str());
    if (nouns.empty()) return std::nullopt;
    return count_scope_lemma(nouns.back());
}

std::vector<json> rt_matching_heads(const json &items, const std::optional<json> &packaged) {
    std::vector<json> reduced;
    for (const auto &[kind, other, role] :
         std::vector<std::tuple<std::string, std::string, std::string>>{
             {"known", "unknown", "unit_price"}, {"unknown", "known", "goal"}}) {
        std::string src = items.at(kind).at("quantity").at("text").get<std::string>();
        std::string dst = items.at(kind).at(role).at("text").get<std::string>();
        std::string other_src = items.at(other).at("quantity").at("text").get<std::string>();
        if (packaged.has_value() && kind == "known") {
            if (rt_item_head(src) == rt_item_head(other_src))
                throw std::invalid_argument("The container appears in both quantities.");
            reduced.push_back(*packaged);
            continue;
        }
        if (rt_keys(src) == rt_keys(dst)) continue;
        if (rel_inflection(src, dst) && rt_item_head(src) != rt_item_head(other_src)) {
            reduced.push_back(json{
                {"kind", kind}, {"source", src}, {"target", dst}, {"relation", "inflection"}});
            continue;
        }
        auto head = rt_item_head(src);
        if (!head.has_value() || rt_item_head(other_src) == head ||
            rt_keys(dst) != std::vector<std::string>{*head} || rt_keys(src).size() <= 1) {
            throw std::invalid_argument(
                "An abbreviated product name did not select one unique quantity declaration.");
        }
        reduced.push_back(json{
            {"kind", kind}, {"source", src}, {"target", dst}, {"relation", "unique_head"}});
    }
    return reduced;
}

std::optional<json> rt_literal_referent(std::string_view q, std::string_view claim,
                                        const json &clause) {
    auto head = rt_item_head(claim);
    if (rt_keys(claim).size() < 2 || !head.has_value()) return std::nullopt;
    std::string ctext = clause.at("text").get<std::string>();
    int cstart = clause.at("start").get<int>();
    auto cu = utf8_to_u32(ctext);
    auto qoff = utf8_cp_offsets(q);
    std::vector<std::pair<int, int>> hits;
    for (size_t i = 0; i < cu.size();) {
        if ((cu[i] >= 'A' && cu[i] <= 'Z') || (cu[i] >= 'a' && cu[i] <= 'z')) {
            size_t j = i;
            while (j < cu.size() &&
                   ((cu[j] >= 'A' && cu[j] <= 'Z') || (cu[j] >= 'a' && cu[j] <= 'z')))
                ++j;
            std::string w = u32_to_utf8(std::u32string_view(cu.data() + i, j - i));
            if (count_scope_lemma(w) == *head) {
                hits.emplace_back(cstart + static_cast<int>(i), cstart + static_cast<int>(j));
            }
            i = j;
        } else {
            ++i;
        }
    }
    if (hits.size() != 1) return std::nullopt;
    return json{{"text", cp_slice(q, qoff, hits[0].first, hits[0].second)},
                {"start", hits[0].first},
                {"end", hits[0].second}};
}

std::string rt_rebuild(std::string_view q,
                       const std::vector<std::pair<json, std::string>> &substitutions) {
    std::map<std::pair<int, int>, std::string> unique;
    for (const auto &[span, rep] : substitutions) {
        std::pair<int, int> t = {span.at("start").get<int>(), span.at("end").get<int>()};
        auto it = unique.find(t);
        if (it != unique.end() && it->second != rep)
            throw std::invalid_argument("Incompatible edits on one source occurrence.");
        unique[t] = rep;
    }
    int last = utf8_cp_len(q);
    std::string out(q);
    for (auto it = unique.rbegin(); it != unique.rend(); ++it) {
        auto [l, r] = it->first;
        if (r > last) throw std::invalid_argument("Overlapping edits");
        auto offsets = utf8_cp_offsets(out);
        out = out.substr(0, offsets[l]) + it->second + out.substr(offsets[r]);
        last = l;
    }
    return out;
}

json rt_observation(const fs::path &folder, const std::string &prompt, const TeacherClient &tc) {
    ensure_dir(folder);
    static const std::string kAnnotation =
        "For the two distinct items in this purchase, identify the TOTAL PAID, the NUMBER of "
        "units bought of the item whose individual price is given, the PRICE of ONE such unit, "
        "and the NUMBER of units bought of the other item whose individual price the question "
        "requests. For each, copy ONLY the exact number word or number exactly as it occurs in "
        "the original problem. Include any dollar sign actually present. Use an empty string for "
        "a missing or ambiguous value.";
    static const std::string kItems =
        "Copy the ORIGINAL item noun phrases from the purchase. known_count_item is the "
        "merchandise in the known-price quantity declaration; known_price_item is the merchandise "
        "in the individual price declaration. target_count_item is the merchandise with an "
        "unknown price in its quantity declaration; target_goal_item is the merchandise the final "
        "question asks about. Preserve original spelling, case, plurality, and compound nouns. "
        "Exclude numeric amounts and determiners. Return an empty string for a missing or "
        "ambiguous item.";
    static const std::string kCheck =
        "Audit a proposed purchase interpretation independently. Copy exact short original "
        "phrases containing the specified facts: the whole receipt amount, the number and item "
        "whose individual price is stated, the individual price and its per-unit wording, the "
        "number and item whose individual price is requested, and the final sentence. The source "
        "may instead specify a bundle price or another goal. Do not assume a per-item price if "
        "it is missing.";
    static const std::string kPolicy =
        "Classify this literal purchase description. Are all stated purchases exactly two line "
        "items with one known and one unknown individual price and one given gross total? What is "
        "the basis of the known amount and what does the user actually ask for? Are there extra "
        "amounts, taxes or other unaccounted terms? If unclear, choose UNKNOWN.";

    auto [src, nums] = tc.guard_call(
        folder, "ports", kAnnotation, prompt,
        schema_obj({{"total", schema_string()},
                    {"known_quantity", schema_string()},
                    {"known_unit_price", schema_string()},
                    {"unknown_quantity", schema_string()}}));
    auto [who, names] = tc.guard_call(
        folder, "items", kItems, prompt,
        schema_obj({{"known_count_item", schema_string()},
                    {"known_price_item", schema_string()},
                    {"target_count_item", schema_string()},
                    {"target_goal_item", schema_string()}}));
    auto [ver, quotes] = tc.guard_call(
        folder, "roles", kCheck, prompt,
        schema_obj({{"total", schema_string()},
                    {"known_quantity", schema_string()},
                    {"known_unit_price", schema_string()},
                    {"unknown_quantity", schema_string()},
                    {"goal", schema_string()}}));
    auto [a, p] = tc.guard_call(
        folder, "policy", kPolicy, prompt,
        schema_obj({{"purchase", schema_enum({"TWO_ITEM_SUM", "OTHER", "UNKNOWN"})},
                    {"stated_price", schema_enum({"ONE_UNIT", "BUNDLE", "OTHER", "UNKNOWN"})},
                    {"requested", schema_enum({"ONE_OTHER_UNIT", "LINE_SUBTOTAL", "TOTAL",
                                               "KNOWN_ITEM", "OTHER", "UNKNOWN"})},
                    {"extra_terms", schema_enum({"ABSENT", "PRESENT", "UNKNOWN"})}}));
    auto [id_, cents] = receipt_money(folder, "source", prompt, tc);
    json out = {
        {"prompt", prompt},
        {"source_id", sha256_hex(prompt)},
        {"teacher_id", id_.has_value() ? json(*id_) : json(nullptr)},
        {"ports", nums},
        {"items", names},
        {"quotes", quotes},
        {"policy", p},
        {"receipts", json::array({src, who, ver, a, id_.has_value() ? json(*id_) : json(nullptr)})},
        {"cents", cents.has_value() ? json(*cents) : json(nullptr)},
    };
    save_json_atomic(folder / "observations.json", out);
    return out;
}

json rt_ground(const json &obs) {
    std::string q = obs.at("prompt").get<std::string>();
    json ports = json::object(), clauses = json::object(), refs = json::object();
    for (const std::string &role :
         {std::string("total"), std::string("known_quantity"), std::string("known_unit_price"),
          std::string("unknown_quantity"), std::string("goal")}) {
        auto r = rt_quoted(q, obs.at("quotes").value(role, ""));
        if (!r.has_value()) throw std::invalid_argument("Ungrounded independent clause: " + role);
        refs[role] = *r;
        auto s = rt_sentence(q, *r);
        if (!s.has_value()) throw std::invalid_argument("Ungrounded independent clause: " + role);
        clauses[role] = *s;
        if (role == "goal") continue;
        auto p = rt_quoted(q, obs.at("ports").value(role, ""), *r);
        if (!p.has_value())
            throw std::invalid_argument("Operand was absent from its independent quote: " + role);
        if (role == "total" || role == "known_unit_price") {
            p = rel_currency(*p, q);
        } else {
            auto spans = choice_number_spans((*p)["text"].get<std::string>());
            if (spans.size() != 1 || spans[0].start != 0 ||
                spans[0].end != utf8_cp_len((*p)["text"].get<std::string>()) || spans[0].value < 1) {
                throw std::invalid_argument("Count is not a positive cardinal.");
            }
            (*p)["value"] = spans[0].value;
        }
        ports[role] = *p;
    }
    std::set<std::pair<int, int>> pspans;
    for (auto it = ports.begin(); it != ports.end(); ++it)
        pspans.emplace(it.value()["start"].get<int>(), it.value()["end"].get<int>());
    if (pspans.size() != 4)
        throw std::invalid_argument("Independent roles must bind four different occurrences.");

    json items = {{"known", json::object()}, {"unknown", json::object()}};
    std::optional<json> packaged;
    for (const auto &[label, g, k, role] :
         std::vector<std::tuple<std::string, std::string, std::string, std::string>>{
             {"known_count_item", "known", "quantity", "known_quantity"},
             {"known_price_item", "known", "unit_price", "known_unit_price"},
             {"target_count_item", "unknown", "quantity", "unknown_quantity"},
             {"target_goal_item", "unknown", "goal", "goal"}}) {
        auto item = rt_noun(q, obs.at("items").value(label, ""), clauses[role], refs[role]);
        if (k == "unit_price" &&
            (!item.has_value() ||
             rt_keys((*item)["text"].get<std::string>()) !=
                 rt_keys(items[g]["quantity"]["text"].get<std::string>()))) {
            auto pair = rel_package_link(q, items[g]["quantity"], clauses[role]);
            if (pair.has_value()) {
                item = pair->first;
                packaged = pair->second;
            }
        }
        if (!item.has_value() && (k == "unit_price" || k == "goal")) {
            item = rt_literal_referent(q, obs.at("items").value(label, ""), clauses[role]);
        }
        if (!item.has_value()) throw std::invalid_argument("Ungrounded item: " + label);
        items[g][k] = *item;
    }
    if (rt_keys(items["known"]["quantity"]["text"].get<std::string>()) ==
        rt_keys(items["unknown"]["quantity"]["text"].get<std::string>())) {
        throw std::invalid_argument("The two products do not have distinct names.");
    }
    auto reduced = rt_matching_heads(items, packaged);
    Rat tot = Rat::from_json(ports["total"]["value"]);
    Rat kq = Rat::from_json(ports["known_quantity"]["value"]);
    Rat kp = Rat::from_json(ports["known_unit_price"]["value"]);
    Rat uq = Rat::from_json(ports["unknown_quantity"]["value"]);
    Rat answer = (tot - kq * kp) / uq * Rat(100);
    if (answer.is_neg() || !answer.is_int() || !obs.contains("cents") || obs["cents"].is_null() ||
        Rat(obs["cents"].get<int64_t>()) != answer) {
        throw std::invalid_argument("Source answer disagrees with the exact-cent receipt relation.");
    }
    return json{
        {"prompt", q},
        {"source_id", obs.at("source_id")},
        {"teacher_id", obs.at("teacher_id")},
        {"ports", std::move(ports)},
        {"items", std::move(items)},
        {"clauses", std::move(clauses)},
        {"source_quotes", std::move(refs)},
        {"goal", "unknown_unit_price"},
        {"scope", "two_line_no_adjustments"},
        {"cents", answer.to_int64()},
        {"evidence", obs.at("receipts")},
        {"referent_proposals", std::move(reduced)},
    };
}

json rt_repair_item_ownership(const fs::path &folder, const json &obs, const TeacherClient &tc) {
    try {
        rt_ground(obs);
        return obs;
    } catch (const std::invalid_argument &) {
        if (!obs.contains("cents") || obs["cents"].is_null()) return obs;
    }
    std::string q = obs.at("prompt").get<std::string>();
    json repaired = obs;
    repaired["items"] = obs.at("items");
    repaired["receipts"] = obs.at("receipts");
    std::vector<std::string> candidates;
    std::set<std::string> seen_c;
    for (auto it = obs.at("items").begin(); it != obs.at("items").end(); ++it) {
        if (it.value().is_string()) {
            std::string v = it.value().get<std::string>();
            if (!trim_ws(v).empty() && seen_c.insert(v).second) candidates.push_back(v);
        }
    }
    json changes = json::array();
    auto qoff = utf8_cp_offsets(q);
    for (const auto &[count_port, item_role] :
         std::vector<std::pair<std::string, std::string>>{{"known_quantity", "known_count_item"},
                                                          {"unknown_quantity", "target_count_item"}}) {
        auto claim = rt_quoted(q, obs.at("quotes").value(count_port, ""));
        std::optional<json> port;
        if (claim.has_value()) port = rt_quoted(q, obs.at("ports").at(count_port).get<std::string>(), *claim);
        if (!port.has_value()) return rel_scoped_quantities(folder, obs, tc);
        auto region = rt_sentence(q, *port);
        if (!region.has_value()) return obs;
        int start = (*port)["end"].get<int>();
        int end = (*region)["end"].get<int>();
        auto next_nums = choice_number_spans(cp_slice(q, qoff, start, end));
        if (!next_nums.empty()) end = start + next_nums[0].start;
        json left = rt_location(q, start, end);
        std::vector<std::string> choices;
        for (const auto &c : candidates) {
            auto hit = rt_noun(q, c, left);
            if (hit.has_value()) {
                int delta = (*hit)["start"].get<int>() - start;
                std::string ht = (*hit)["text"].get<std::string>();
                if (delta >= 0 && delta <= 35 &&
                    std::find(choices.begin(), choices.end(), ht) == choices.end()) {
                    choices.push_back(ht);
                }
            }
        }
        if (choices.empty()) continue;
        auto enum_c = choices;
        enum_c.push_back("OTHER");
        auto [answer_id, resolution] = tc.guard_call(
            folder, "repair-" + count_port,
            "Identify the item counted by the bracketed numeral in this complete source. The "
            "other amounts can refer to different items. Select an offered literal item name only "
            "if this particular occurrence directly counts it. Select OTHER for a different or "
            "ambiguous owner.",
            rt_rebuild(q, {{*port, "[" + (*port)["text"].get<std::string>() + "]"}}),
            schema_obj({{"owner", schema_enum(enum_c)}}));
        std::string owner = resolution.value("owner", "");
        if (std::find(choices.begin(), choices.end(), owner) == choices.end()) return obs;
        repaired["receipts"].push_back(answer_id);
        if (owner != obs.at("items").value(item_role, "")) {
            changes.push_back(json{
                {"port", count_port},
                {"previous", obs.at("items").value(item_role, "")},
                {"selected", owner},
                {"evidence", answer_id},
            });
        }
        repaired["items"][item_role] = owner;
    }
    if (!changes.empty()) {
        save_json_atomic(folder / "ownership-repair.json",
                         json{{"initial", obs.at("items")},
                              {"resolved", repaired["items"]},
                              {"changes", changes}});
    }
    return repaired;
}

std::vector<json> rt_check_relationships(const json &row, const fs::path &folder,
                                         const TeacherClient &tc) {
    ensure_dir(folder);
    std::vector<json> checks;
    const json &items = row.at("items");
    const json &ports = row.at("ports");
    auto verify = [&](const std::string &label, const std::string &q, int64_t cents) {
        auto [uid, value] = receipt_money(folder, label, q, tc);
        checks.push_back(json{
            {"label", label},
            {"id", uid.value_or("")},
            {"expected", cents},
            {"actual", value.has_value() ? json(*value) : json(nullptr)},
            {"prompt", q},
        });
        save_json_atomic(folder / "relationship-checks.json", checks);
    };
    struct Trial {
        std::string name;
        std::vector<std::string> vals;
        bool swap;
    };
    std::vector<Trial> trials = {
        {"changed-individual", {"2", "5", "3.00", "36.00"}, false},
        {"changed-amounts", {"3", "8", "1.20", "55.60"}, false},
        {"swap-owner", {"5", "2", "3.00", "36.00"}, true},
    };
    for (const auto &tr : trials) {
        Rat k = Rat::parse(tr.vals[0]), u = Rat::parse(tr.vals[1]),
            price = Rat::parse(tr.vals[2]), total = Rat::parse(tr.vals[3]);
        verify(tr.name, rt_transformed(row, tr.vals, tr.swap), rt_cash((total - k * price) / u));
    }
    std::string kp = ascii_lower(items.at("known").at("quantity").at("text").get<std::string>());
    std::string up = ascii_lower(items.at("unknown").at("quantity").at("text").get<std::string>());
    std::string target = ascii_lower(items.at("unknown").at("goal").at("text").get<std::string>());
    std::string opposite = "I paid $36 for 2 " + kp + " and 5 " + up + ". All 2 " + kp +
                           " together cost $3 for the entire group. What did one " + target + " cost?";
    verify("bundle-opposite", opposite, 660);

    const json &rate = ports.at("known_unit_price");
    std::string region = row.at("clauses").at("known_unit_price").at("text").get<std::string>();
    std::string request =
        "Original statement: \xE2\x80\x9C" + region +
        "\xE2\x80\x9D\nI use this same individual price rule for a separate purchase of three "
        "of the units that have a stated price. What is the complete price for those three units "
        "alone? If the statement only quotes a price for a whole group with no unit rate, say the "
        "answer is undetermined.";
    verify("original-rate-scope", request, rt_cash(Rat(3) * Rat::from_json(rate.at("value"))));

    if (rate.value("unit", "") == "cent") {
        std::string example = rt_transformed(row, {"2", "5", "0.20", "50.00"}, false);
        std::string quoted_price = rel_changed_amount(rate, "0.20");
        size_t p1 = example.find(quoted_price);
        if (p1 == std::string::npos || example.find(quoted_price, p1 + 1) != std::string::npos)
            throw std::invalid_argument(
                "The minor-unit intervention could not isolate its price.");
        verify("cent-price", example, 992);
        verify("dollar-opposite", replace_all(example, quoted_price, "$20"), 200);
    }
    auto abbr = rt_check_abbreviations(row, folder, tc);
    checks.insert(checks.end(), abbr.begin(), abbr.end());
    save_json_atomic(folder / "relationship-checks.json", checks);
    return checks;
}

json rt_finalize(const json &obs, const std::vector<json> &checks, anpm_store *store,
                 const TeacherClient &tc) {
    json row = rt_ground(obs);
    auto target = rt_executable_target(store);
    if (!target.has_value())
        throw std::invalid_argument("The signed receipt arithmetic graph is unavailable.");
    if (obs.at("policy").value("purchase", "") != "TWO_ITEM_SUM" ||
        obs.at("policy").value("extra_terms", "") != "ABSENT") {
        throw std::invalid_argument("No independent confirmation of a complete two-item transaction.");
    }
    std::set<std::string> expected = {
        "changed-individual", "changed-amounts", "swap-owner", "bundle-opposite",
        "original-rate-scope"};
    if (row["ports"]["known_unit_price"].value("unit", "") == "cent") {
        expected.insert("cent-price");
        expected.insert("dollar-opposite");
    }
    for (const auto &ref : row.at("referent_proposals")) {
        for (const auto &l : rel_labels(ref)) expected.insert(l);
    }
    std::set<std::string> got_labels, got_ids;
    bool all_match = true;
    std::map<std::string, json> by_label;
    for (const auto &c : checks) {
        std::string l = c.at("label").get<std::string>();
        got_labels.insert(l);
        got_ids.insert(c.at("id").get<std::string>());
        by_label[l] = c;
        if (c.at("expected") != c.at("actual")) all_match = false;
    }
    if (got_labels != expected || got_ids.size() != expected.size() || !all_match) {
        throw std::invalid_argument(
            "A changed quantity, swapped owner, per-unit basis, or contrary bundle check failed.");
    }
    row["qualified"] = true;
    row["teacher_identity"] = tc.teacher_configuration();
    row["graph_key"] = target->first;
    row["graph_ports"] = target->second;
    row["checks"] = checks;
    row["policy_vote"] = obs.at("policy");
    row["basis_decision"] =
        "The original quoted rate scales with the independent number of units. "
        "Per-unit and bundle wordings gave different verified cent amounts. "
        "The named item exchange passed.";
    json referents = json::array();
    for (const auto &ref : row.at("referent_proposals")) {
        json r = ref;
        json ev = json::array();
        for (const auto &l : rel_labels(ref)) ev.push_back(by_label.at(l).at("id"));
        r["evidence"] = std::move(ev);
        referents.push_back(std::move(r));
    }
    row.erase("referent_proposals");
    row["referents"] = std::move(referents);
    for (const auto &c : checks) row["evidence"].push_back(c.at("id"));
    for (const auto &c : checks) {
        if (c.contains("first_teacher_id") && c["first_teacher_id"].is_string() &&
            !c["first_teacher_id"].get<std::string>().empty()) {
            row["evidence"].push_back(c["first_teacher_id"]);
            if (c.contains("alternate_prices") && c["alternate_prices"].is_array()) {
                for (const auto &p : c["alternate_prices"]) row["evidence"].push_back(p.at("id"));
            }
        }
    }
    return row;
}

bool rt_applicable(const json &item) {
    if (!item.is_object() || !item.contains("prompt") || !item["prompt"].is_string()) return false;
    std::string q = item["prompt"].get<std::string>();
    int cp_len = utf8_cp_len(q);
    if (cp_len < 30 || cp_len > 850) return false;
    if (item.value("teacher_id", "").empty() || item.value("teacher_finish", "") != "eos" ||
        item.value("teacher_answer", "").empty() || item.value("image_present", false))
        return false;
    int qmarks = static_cast<int>(std::count(q.begin(), q.end(), '?'));
    if (qmarks > 1) return false;
    std::string tr = trim_ws(q);
    if (!((!tr.empty() && tr.back() == '?') || qmarks == 0)) return false;
    if (rel_usd_finditer(q).size() < 2) return false;
    if (choice_number_spans(rel_usd_mask(q, ' ')).size() < 2) return false;
    return true;
}

bool rt_foreground_agrees(std::string_view answer, int64_t cents) {
    std::string trimmed = trim_ws(answer);
    if (trimmed.empty()) return false;
    size_t nl = trimmed.rfind('\n');
    std::string last = trim_ws((nl == std::string::npos) ? trimmed : trimmed.substr(nl + 1));
    static const std::regex kBoldRe(
        R"(\*\*\$\s*(\d+(?:\.\d{1,2})?)(?!\d)(?:\s+(?:per|a|each)\b[^*]*)?\*\*)",
        std::regex::icase);
    std::vector<std::string> bold;
    for (std::sregex_iterator it(last.begin(), last.end(), kBoldRe), end; it != end; ++it)
        bold.push_back((*it)[1].str());
    if (bold.size() == 1) return rt_cash(Rat::parse(bold[0])) == cents;
    std::string final_s = replace_all(last, "**", "");
    static const std::regex kEqRe(R"(=\s*\$\s*(\d+(?:\.\d{1,2})?)(?!\d)(?:[ .!)]+)?$)");
    std::smatch em;
    if (std::regex_search(final_s, em, kEqRe)) return rt_cash(Rat::parse(em[1].str())) == cents;
    std::string final_r = rstrip_chars(final_s, " .!");
    static const std::regex kPriceRe(R"(\$\s*(\d+(?:\.\d{1,2})?)(?!\d))");
    std::vector<std::string> prices;
    for (std::sregex_iterator it(final_r.begin(), final_r.end(), kPriceRe), end; it != end; ++it)
        prices.push_back((*it)[1].str());
    if (prices.size() == 1) return rt_cash(Rat::parse(prices[0])) == cents;
    return true;
}

bool rt_nominated(const fs::path &folder, const std::string &prompt, const TeacherClient &tc) {
    auto [uid, nomination] = tc.guard_call(
        folder, "nominate-purchase-request",
        "Read the user request as written. Does the user expressly ask for the unknown price of "
        "ONE individually named product in a two-product purchase? A command to calculate or find "
        "the price can ask for it. Mere price statements and requests for a total, group price, "
        "comparison or unrelated work do not qualify. Copy the exact goal or leave it empty.",
        prompt,
        schema_obj({{"task", schema_enum({"INDIVIDUAL_PURCHASE_PRICE", "OTHER", "NO_REQUEST"})},
                    {"goal", schema_string()}}));
    std::string ngo = trim_ws(nomination.value("goal", ""));
    if (nomination.value("task", "") == "INDIVIDUAL_PURCHASE_PRICE" &&
        rt_quoted(prompt, ngo).has_value()) {
        return true;
    }
    // Extract last sentence splitting on (?<=[.!?])\s+
    std::string tr = trim_ws(prompt);
    auto tu = utf8_to_u32(tr);
    auto toff = utf8_cp_offsets(tr);
    int last_start = 0;
    for (size_t i = 0; i + 1 < tu.size(); ++i) {
        if ((tu[i] == '.' || tu[i] == '!' || tu[i] == '?') && is_unicode_space_cp(tu[i + 1])) {
            size_t j = i + 1;
            while (j < tu.size() && is_unicode_space_cp(tu[j])) ++j;
            last_start = static_cast<int>(j);
            i = j - 1;
        }
    }
    std::string last = cp_slice(tr, toff, last_start, static_cast<int>(tu.size()));
    auto [uid2, read] = tc.guard_call(
        folder, "nominate-last-goal",
        "Inspect this single sentence on its own. Does it ask someone to find the price of ONE "
        "unit of a named item, including questions phrased with \xE2\x80\x9Cwhat did ... "
        "cost\xE2\x80\x9D? A mere statement that reports a price is not a request. Identify the "
        "requested quantity and quote only the target product noun literally from this sentence.",
        last,
        schema_obj({{"output", schema_enum({"PRICE_FOR_ONE", "PRICE_FOR_GROUP", "OTHER_REQUEST",
                                            "NO_REQUEST"})},
                    {"item", schema_string()}}));
    std::string item = trim_ws(read.value("item", ""));
    if (read.value("output", "") == "PRICE_FOR_ONE") return rt_quoted(last, item).has_value();
    if (nomination.value("task", "") != "INDIVIDUAL_PURCHASE_PRICE" ||
        read.value("output", "") != "OTHER_REQUEST" ||
        !rt_quoted(nomination.value("goal", ""), item).has_value() ||
        !rt_quoted(last, item).has_value() ||
        std::count(last.begin(), last.end(), ',') != 1 || last.empty() || last.back() != '?') {
        return false;
    }
    size_t comma = last.find(',');
    std::string premise = last.substr(0, comma);
    std::string question = last.substr(comma + 1);
    if (rel_usd_finditer(premise).empty() || !rel_usd_finditer(question).empty() ||
        !rt_quoted(question, item).has_value()) {
        return false;
    }
    auto [_u3, goal] = tc.guard_call(
        folder, "nominate-question-clause",
        "Read this exact question. Is the requested quantity a price per single product unit, a "
        "group total, or something else? Quote the target item as written. If unsure choose OTHER.",
        trim_ws(question),
        schema_obj({{"output", schema_enum({"PRICE_FOR_ONE", "PRICE_FOR_GROUP", "OTHER"})},
                    {"item", schema_string()}}));
    std::string claim = trim_ws(goal.value("item", ""));
    auto head = rt_quoted(claim, item);
    return goal.value("output", "") == "PRICE_FOR_ONE" && head.has_value() &&
           (*head)["end"].get<int>() == utf8_cp_len(claim) &&
           rt_quoted(question, claim).has_value() &&
           rt_quoted(nomination.value("goal", ""), claim).has_value();
}

} // namespace anpm::purchase_detail

/* ============================================================================
 * C ABI Exports (Receipt Algebra, Ports, Observations, Language, Equation,
 *                Clarification, Role Teacher)
 * ============================================================================ */

using namespace anpm::purchase_detail;

extern "C" {

int anpm_receipt_eval_postfix(const char *postfix_json, const char *values_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!postfix_json || !values_json || !json_out) throw std::invalid_argument("Null argument");
        Bytes code;
        std::string pf_trim = trim_ws(postfix_json);
        if (!pf_trim.empty() && (pf_trim.front() == '[' || pf_trim.front() == '"')) {
            json pj = json::parse(pf_trim);
            if (pj.is_string()) {
                if (!from_hex(pj.get<std::string>(), code))
                    throw std::invalid_argument("Invalid hex postfix string");
            } else if (pj.is_array()) {
                for (const auto &b : pj) {
                    if (!b.is_number_integer() || b.is_boolean())
                        throw std::invalid_argument("Invalid byte in postfix array");
                    int v = b.get<int>();
                    if (v < 0 || v > 255) throw std::invalid_argument("Postfix byte out of range");
                    code.push_back(static_cast<uint8_t>(v));
                }
            } else {
                throw std::invalid_argument("postfix_json must be hex string or byte array");
            }
        } else {
            if (!from_hex(pf_trim, code))
                throw std::invalid_argument("Invalid hex postfix string");
        }
        json vj = json::parse(values_json);
        if (!vj.is_array()) throw std::invalid_argument("values_json must be a JSON array");
        std::vector<Rat> values;
        values.reserve(vj.size());
        for (const auto &v : vj) values.push_back(Rat::from_json(v));
        Rat res = receipt_run_postfix(code, values);
        Rat cents = res * Rat(100);
        json out = {
            {"value", res.to_string()},
            {"numerator", res.num_str()},
            {"denominator", res.den_str()},
            {"cents", cents.is_int() ? json(cents.to_int64()) : json(nullptr)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_algebra_alternatives(const char *answer, const char *prompt,
                                      const char *unknown_symbol, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!answer || !prompt || !unknown_symbol || !json_out)
            throw std::invalid_argument("Null argument");
        auto qs = receipt_quantities(prompt);
        auto eqs = receipt_equations(answer, unknown_symbol);
        auto alts = receipt_alternatives(answer, prompt, unknown_symbol);
        json alt_json = json::array();
        for (const auto &t : alts) {
            Bytes enc = receipt_encode_tree(t);
            alt_json.push_back(json{
                {"tree", t},
                {"postfix_hex", to_hex(enc.data(), enc.size())},
            });
        }
        json out = {
            {"quantities", qs},
            {"equations", eqs},
            {"alternatives", std::move(alt_json)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_algebra_rebind(const char *source, const char *values_json, char **out_str) {
    clear_error();
    if (out_str) *out_str = nullptr;
    try {
        if (!source || !values_json || !out_str) throw std::invalid_argument("Null argument");
        json vj = json::parse(values_json);
        if (!vj.is_array()) throw std::invalid_argument("values_json must be a JSON array");
        std::vector<std::string> vals;
        for (const auto &v : vj) {
            if (v.is_string()) vals.push_back(v.get<std::string>());
            else if (v.is_number_integer()) vals.push_back(std::to_string(v.get<int64_t>()));
            else if (v.is_number_unsigned()) vals.push_back(std::to_string(v.get<uint64_t>()));
            else if (v.is_number_float()) vals.push_back(v.dump());
            else throw std::invalid_argument("Invalid rebind value");
        }
        *out_str = dup_string(receipt_rebind(source, vals));
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_ports_compile(const char *prompt, const char *ground_json,
                               const char *program_hex, const char *symbol, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !ground_json || !program_hex || !symbol || !json_out)
            throw std::invalid_argument("Null argument");
        Bytes prog;
        if (!from_hex(program_hex, prog)) throw std::invalid_argument("Invalid program_hex");
        auto frame = receipt_compile_frame(prompt, json::parse(ground_json), prog, symbol);
        if (!frame.has_value()) return 0;
        *json_out = dup_string(frame->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_ports_interpret(const char *frame_json, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!frame_json || !prompt || !json_out) throw std::invalid_argument("Null argument");
        auto cents = receipt_interpret(json::parse(frame_json), prompt);
        if (!cents.has_value()) return 0;
        *json_out = dup_string(json{{"cents", *cents}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_observations_money(const char *folder, const char *name, const char *question,
                                    anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                    char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!folder || !name || !question || !json_out) throw std::invalid_argument("Null argument");
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        auto [id, cents] = receipt_money(expand_and_resolve(folder), name, question, tc);
        json out = {
            {"id", id.has_value() ? json(*id) : json(nullptr)},
            {"cents", cents.has_value() ? json(*cents) : json(nullptr)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_language_qualify(const char *folder, const char *source, const char *frame_json,
                                  const char *slots_json, anpm_purchase_teacher_cb teacher_cb,
                                  void *ctx, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!folder || !source || !frame_json || !slots_json || !json_out)
            throw std::invalid_argument("Null argument");
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        auto res = language_qualify_frame(expand_and_resolve(folder), source,
                                          json::parse(frame_json),
                                          json::parse(slots_json).get<std::vector<int>>(), tc);
        if (!res.has_value()) return 0;
        *json_out = dup_string(json{{"frame", res->first}, {"receipts", res->second}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_equation_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        std::string_view q(prompt);
        if (utf8_cp_len(q) > 850 || q.find('$') == std::string_view::npos) return 0;
        auto key = eq_contract(q);
        if (!key.has_value()) return 0;
        StoreGuard sg(expand_and_resolve(store_path));
        auto rec = store_lookup_execution(sg.handle, *key);
        if (!rec.has_value() || !rec->contains("program") || !(*rec)["program"].is_array() ||
            (*rec)["program"].size() != 2 || !(*rec)["program"][0].is_string() ||
            (*rec)["program"][0].get<std::string>() != kReceiptEquationVersion ||
            !(*rec)["program"][1].is_string()) {
            return 0;
        }
        Bytes comp, raw;
        try {
            comp = b85_decode((*rec)["program"][1].get<std::string>());
            raw = zlib_decompress_exact(comp.data(), comp.size(), 8192);
        } catch (...) {
            return 0;
        }
        json frame = json::parse(raw.begin(), raw.end());
        auto cents = receipt_interpret(frame, q);
        if (!cents.has_value()) return 0;
        char amt[64];
        std::snprintf(amt, sizeof(amt), "$%lld.%02lld",
                      static_cast<long long>(*cents / 100),
                      static_cast<long long>(*cents % 100));
        std::string cid = contract_id_cpp(*key);
        json out = {
            {"route", "moc"},
            {"accepted", true},
            {"variant", "learned_two_item_receipt"},
            {"answer", std::string(amt)},
            {"cents", *cents},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"program", json::array({kReceiptEquationVersion, frame.at("program")})},
            {"contract_id", cid},
            {"contract", *key},
            {"decision",
             {{"kind", "hit"},
              {"summary", "Bind both item quantities and recover the missing price"},
              {"status", "ok"},
              {"contract", *key},
              {"receipt_contract_id", cid}}},
            {"stage",
             {{"name", "receipt_equation"},
              {"summary", "Evaluate the learned receipt equation"},
              {"status", "ok"},
              {"details",
               {{"postfix", frame.at("program")},
                {"cents", *cents},
                {"requested_result", "unknown unit price"}}}}},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_equation_qualify(const char *store_path, const char *req_json,
                                  anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                  char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        const json &item = req.at("item");
        json vote = req.value("vote", json(nullptr));
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];

        if (!eq_applicable(item)) return 0;
        std::string q = item.at("prompt").get<std::string>();
        static const std::regex kSymRe(R"(\$([a-z])\b)", std::regex::icase);
        std::smatch sm;
        if (!std::regex_search(q, sm, kSymRe)) return 0;
        std::string sym = sm[1].str();
        std::string source = item.at("teacher_answer").get<std::string>();
        auto candidates = receipt_alternatives(source, q, sym);
        if (candidates.empty()) return 0;
        static const std::regex kBanRe(
            R"(\b(?:discount|tax|taxes|fee|fees|shipping|credit|rebate|refund|deposit|except|coupon|approximate|roughly|average)\b)",
            std::regex::icase);
        if (std::regex_search(q, kBanRe)) return 0;
        auto key = eq_contract(q);
        if (!key.has_value()) return 0;
        fs::path sd = expand_and_resolve(store_path);
        StoreGuard sg(sd);
        if (store_lookup_execution(sg.handle, *key).has_value()) return 0;

        auto withheld = [&](const std::string &why) {
            json w = {{"decision", "withheld"},
                      {"proposed_domain", vote},
                      {"rules", json::array()},
                      {"reason", why}};
            *json_out = dup_string(w.dump());
            return 1;
        };
        std::string identity = sha256_hex(py_json_dumps(tc.teacher_configuration(), false, true));
        fs::path folder = sd / "receipt-equation-evidence" / identity / sha256_hex(q);
        ensure_dir(folder);
        auto rel = eq_ground(folder, q, sym, tc);
        if (!rel.has_value())
            return withheld("The two independent item and quantity bindings disagreed.");
        auto &[evidence, slots] = *rel;
        int k = slots[0], u = slots[1], p = slots[2], t = slots[3];
        auto authorized = [&](const json &tree) -> bool {
            if (!tree.is_array() || tree.size() != 3 || tree[0] != "divide" ||
                tree[2] != json::array({"v" + std::to_string(u)}))
                return false;
            const auto &sub = tree[1];
            if (!sub.is_array() || sub.size() != 3 || sub[0] != "subtract" ||
                sub[1] != json::array({"v" + std::to_string(t)}))
                return false;
            const auto &mul = sub[2];
            if (!mul.is_array() || mul.size() != 3 || mul[0] != "multiply") return false;
            std::set<json> args = {mul[1], mul[2]};
            std::set<json> exp = {json::array({"v" + std::to_string(k)}),
                                  json::array({"v" + std::to_string(p)})};
            return args == exp;
        };
        int auth_cnt = 0;
        for (const auto &x : candidates) {
            if (authorized(x)) ++auth_cnt;
        }
        if (auth_cnt != 1)
            return withheld("The visible equation does not prove a two-line total.");

        static const std::vector<std::vector<std::string>> kNums = {
            {"21", "35", "7.50", "525"},
            {"35", "28", "7.50", "612.50"},
            {"12", "8", "4.25", "113"},
            {"12", "8", "4.50", "120"},
            {"2", "3", "9.25", "45.50"},
        };
        std::vector<std::string> receipts = evidence.at("probes").get<std::vector<std::string>>();
        for (size_t i = 0; i < kNums.size(); ++i) {
            std::vector<std::string> vs(4);
            std::vector<Rat> vs_r(4);
            for (size_t j = 0; j < 4; ++j) {
                vs[static_cast<size_t>(slots[j])] = kNums[i][j];
                vs_r[static_cast<size_t>(slots[j])] = Rat::parse(kNums[i][j]);
            }
            std::string altered = receipt_rebind(q, vs);
            auto [uid, num] = receipt_money(folder, "changed-" + std::to_string(i), altered, tc);
            receipts.push_back(uid.value_or(""));
            std::vector<json> next_c;
            for (const auto &tree : candidates) {
                if (num.has_value() && receipt_evaluate_tree(tree, vs_r) * Rat(100) == Rat(*num))
                    next_c.push_back(tree);
            }
            candidates = std::move(next_c);
            if (candidates.empty() || (i == 1 && candidates.size() != 1))
                return withheld("An independently worked price or operand-order check failed.");
        }
        if (!authorized(candidates[0]))
            return withheld("The observed numerical roles violate the source equation.");
        Bytes encoded = receipt_encode_tree(candidates[0]);
        auto frame = receipt_compile_frame(q, evidence, encoded, sym);
        if (!frame.has_value())
            return withheld("Item co-references could not bind the complete utterance.");
        std::vector<Rat> xs;
        for (const auto &n : receipt_quantities(q))
            xs.push_back(Rat::parse(n.at("value").get<std::string>()));
        Rat expected = receipt_evaluate_tree(candidates[0], xs) * Rat(100);
        auto interp = receipt_interpret(*frame, q);
        if (!expected.is_int() || !interp.has_value() || *interp != expected.to_int64())
            return withheld("The source is outside the exact-cent contract.");
        size_t nl = source.rfind('\n');
        std::string last_line = (nl == std::string::npos) ? source : source.substr(nl + 1);
        static const std::regex kClaimRe(R"(\$\s*(\d+(?:\.\d+)?))");
        std::vector<std::string> claims;
        for (std::sregex_iterator it(last_line.begin(), last_line.end(), kClaimRe), end; it != end;
             ++it)
            claims.push_back((*it)[1].str());
        bool claim_bad = claims.empty();
        for (const auto &val : claims) {
            if (Rat::parse(val) * Rat(100) != expected) claim_bad = true;
        }
        if (claim_bad)
            return withheld(
                "The final visible monetary claim disagrees with the inferred source equation.");
        auto lang = language_qualify_frame(folder, q, *frame, slots, tc);
        if (!lang.has_value())
            return withheld(
                "The complete request wording and changed named-item role were not independently verified.");
        json final_frame = std::move(lang->first);
        receipts.insert(receipts.end(), lang->second.begin(), lang->second.end());
        std::string raw_f = py_json_dumps(final_frame, true, true);
        Bytes payload = zlib_compress_9(reinterpret_cast<const uint8_t *>(raw_f.data()), raw_f.size());
        store_admit(
            sg.handle, *key,
            json::array({kReceiptEquationVersion, b85_encode(payload.data(), payload.size())}),
            json{
                {"teacher_request_id", item.at("teacher_id")},
                {"teacher_answer_sha256", sha256_hex(source)},
                {"teacher_equation", candidates[0]},
                {"proof",
                 "Grounded complete utterance, two products, opposing roles, signed program and exact-cent checks."},
                {"witnesses", receipts},
            });
        json out = {
            {"decision", "admitted"},
            {"proposed_domain", vote},
            {"rules", json::array()},
            {"contract_id", contract_id_cpp(*key)},
            {"reason", "Two-item price equation and full request binding passed independent tests."},
            {"packed_program_bytes", encoded.size()},
            {"frame_bytes", payload.size()},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_role_clarification_frame(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto res = clar_frame(prompt);
        if (!res.has_value()) return 0;
        json spans = json::array();
        for (const auto &s : res->second) {
            spans.push_back(json{{"start", s.start}, {"end", s.end}, {"amount", s.amount.to_string()}});
        }
        *json_out = dup_string(json{{"contract", res->first}, {"spans", std::move(spans)}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_role_clarification_selected_reply(const char *pending_json, const char *answer,
                                                   char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!answer || !json_out) throw std::invalid_argument("Null argument");
        if (!pending_json || !*pending_json) return 0;
        json pj = json::parse(pending_json);
        auto res = clar_selected_reply(pj, answer);
        if (!res.has_value()) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_role_clarification_generic_followup(const char *question, char **out_str) {
    clear_error();
    if (out_str) *out_str = nullptr;
    try {
        if (!question || !out_str) throw std::invalid_argument("Null argument");
        *out_str = dup_string(clar_generic_followup(question));
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_role_clarification_serve(const char *store_path, const char *prompt,
                                          char **json_out) {
    return anpm_receipt_role_clarification_serve_ex(store_path, prompt, nullptr, json_out);
}

int anpm_receipt_role_clarification_serve_ex(const char *store_path, const char *prompt,
                                             const char *selected_json_or_null, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        std::optional<json> selected;
        if (selected_json_or_null && *selected_json_or_null) {
            json sj = json::parse(selected_json_or_null);
            if (sj.is_object() && !sj.empty()) selected = std::move(sj);
        }
        bool resumed = selected.has_value() && selected->value("reply", "") == std::string(prompt);
        std::string source = resumed ? selected->at("source").get<std::string>() : std::string(prompt);
        auto result = clar_frame(source);
        if (!result.has_value()) return 0;
        auto &[key, spans] = *result;
        StoreGuard sg(expand_and_resolve(store_path));
        auto rec = store_lookup_execution(sg.handle, key);
        if (!rec.has_value() || !rec->contains("program") || !(*rec)["program"].is_array())
            return 0;
        const json &program = (*rec)["program"];
        if (program.size() < 6 || !program[0].is_string() ||
            program[0].get<std::string>() != kReceiptClarificationVersion)
            return 0;
        std::string target_id = program[1].get<std::string>();
        auto target = store_lookup_execution_id(sg.handle, target_id);
        std::string key_cid = contract_id_cpp(key);
        if (!target.has_value() || (resumed && selected->value("key", "") != key_cid)) return 0;
        Bytes positions;
        if (!from_hex(program[2].get<std::string>(), positions) || positions.size() != 4) return 0;
        size_t total = static_cast<size_t>(std::stoi(program[3].get<std::string>()));
        if (total >= 4) return 0;
        std::vector<Rat> values;
        values.reserve(4);
        for (uint8_t pos : positions) {
            if (pos >= spans.size()) return 0;
            values.push_back(spans[pos].amount);
        }
        const auto &t_span = spans[positions[total]];
        std::string shown = cp_slice(source, t_span.start, t_span.end);
        std::string shown_cf = utf8_casefold(shown);
        std::vector<std::string> options;
        for (size_t i = 6; i < program.size(); ++i) {
            options.push_back(replace_all(program[i].get<std::string>(), "{amount}", shown_cf));
        }
        auto extra = store_lookup_execution(sg.handle, clar_reply_contract(key));
        if (extra.has_value() && extra->contains("program") && (*extra)["program"].is_array() &&
            !(*extra)["program"].empty() &&
            (*extra)["program"][0].get<std::string>() == kReceiptClarificationVersion) {
            for (size_t i = 1; i < (*extra)["program"].size(); ++i)
                options.push_back((*extra)["program"][i].get<std::string>());
        }
        std::string transition = resumed ? selected->at("choice").get<std::string>() : "question";
        std::string answer;
        std::optional<std::string> kind;
        if (transition == "question") {
            answer = replace_all(program[4].get<std::string>(), "{amount}", shown);
            kind = "scope";
        } else if (transition == "exclude") {
            answer = clar_generic_followup(program[5].get<std::string>());
            kind = "goods_total";
        } else {
            if (transition == "supply") values[total] = Rat::parse(selected->at("amount").get<std::string>());
            if (!target->contains("program") || !(*target)["program"].is_array() ||
                (*target)["program"].size() != 2 ||
                (*target)["program"][0].get<std::string>() != kReceiptEquationVersion)
                return 0;
            auto comp = b85_decode((*target)["program"][1].get<std::string>());
            auto raw = zlib_decompress_exact(comp.data(), comp.size(), 24576);
            json packed = json::parse(raw.begin(), raw.end());
            Bytes code;
            if (!from_hex(packed.at("program").get<std::string>(), code)) return 0;
            Rat cents = Rat(100) * receipt_run_postfix(code, values);
            if (!cents.is_int() || cents.is_neg()) return 0;
            int64_t ci = cents.to_int64();
            char buf[64];
            std::snprintf(buf, sizeof(buf), "$%lld.%02lld",
                          static_cast<long long>(ci / 100), static_cast<long long>(ci % 100));
            answer = buf;
        }
        json info = {
            {"source_contract", key_cid},
            {"target_contract", target_id},
            {"transition", transition},
        };
        json stages = json::array();
        stages.push_back(json{{"name", "purchase_scope"},
                              {"summary", "Check what the quoted amount covers"},
                              {"status", "executed"},
                              {"details", info}});
        if (!kind.has_value()) {
            std::vector<std::string> ops;
            for (const auto &v : values) ops.push_back(v.to_string());
            stages.push_back(json{
                {"name", "price_equation"},
                {"summary", "Execute admitted unit-price graph with confirmed merchandise total"},
                {"status", "executed"},
                {"details", {{"contract", target_id}, {"operands", ops}, {"answer", answer}}},
            });
        }
        json out = {
            {"route", "moc"},
            {"route_kind", kind.has_value() ? "anpm_clarification" : "anpm_only"},
            {"accepted", true},
            {"variant", "purchase_total_clarification"},
            {"answer", answer},
            {"purchase_scope", info},
            {"contract_id", key_cid},
            {"stages", std::move(stages)},
            {"admission",
             {{"kind", "served"},
              {"summary", "Resolve the missing scope of the purchase amount"},
              {"status", "ok"},
              {"contract", key}}},
        };
        if (kind.has_value()) {
            out["purchase_clarification_pending"] = json{
                {"key", key_cid},
                {"source", source},
                {"kind", *kind},
                {"options", options},
            };
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_role_clarification_acquire(const char *store_path, const char *req_json,
                                            anpm_purchase_teacher_cb teacher_cb, void *ctx,
                                            char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        std::string action = req.value("action", "acquire");
        if (action == "teaching_examples") {
            auto te = clar_teaching_examples(expand_and_resolve(req.at("folder").get<std::string>()),
                                             req.at("obs"), req.at("review"), tc);
            json out = {
                {"yes", te.yes},
                {"checks", te.checks},
                {"question", te.question},
                {"follow", te.follow},
                {"evidence", te.evidence},
                {"alternative", te.alternative},
            };
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (!store_path) throw std::invalid_argument("Null store_path");
        fs::path sd = expand_and_resolve(store_path);
        StoreGuard sg(sd);
        auto res = clar_acquire(sd, sg.handle,
                                expand_and_resolve(req.at("folder").get<std::string>()),
                                req.at("obs"), req.at("review"), tc);
        if (!res.has_value()) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_receipt_role_teach(const char *store_path, const char *req_json,
                            anpm_purchase_teacher_cb teacher_cb, void *ctx, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        TeacherClient tc{teacher_cb, ctx, std::nullopt, teacher_cb != nullptr};
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object())
            tc.identity_override = req["teacher_identity"];
        std::string action = req.value("action", "qualify");

        if (action == "applicable") {
            *json_out = dup_string(json{{"applicable", rt_applicable(req.at("item"))}}.dump());
            return 1;
        }
        if (action == "foreground_agrees") {
            bool ok = rt_foreground_agrees(req.at("answer").get<std::string>(),
                                           req.at("cents").get<int64_t>());
            *json_out = dup_string(json{{"agrees", ok}}.dump());
            return 1;
        }
        if (action == "quoted") {
            std::optional<json> within;
            if (req.contains("within") && req["within"].is_object()) within = req["within"];
            auto r = rt_quoted(req.at("prompt").get<std::string>(),
                               req.at("text").get<std::string>(), within);
            if (!r.has_value()) return 0;
            *json_out = dup_string(r->dump());
            return 1;
        }
        if (action == "sentence") {
            auto r = rt_sentence(req.at("prompt").get<std::string>(), req.at("span"));
            if (!r.has_value()) return 0;
            *json_out = dup_string(r->dump());
            return 1;
        }
        if (action == "noun") {
            std::optional<json> extra;
            if (req.contains("extra") && req["extra"].is_object()) extra = req["extra"];
            auto r = rt_noun(req.at("prompt").get<std::string>(),
                             req.at("claim").get<std::string>(), req.at("around"), extra);
            if (!r.has_value()) return 0;
            *json_out = dup_string(r->dump());
            return 1;
        }
        if (action == "matching_heads") {
            std::optional<json> pkg;
            if (req.contains("packaged") && req["packaged"].is_object()) pkg = req["packaged"];
            *json_out = dup_string(json(rt_matching_heads(req.at("items"), pkg)).dump());
            return 1;
        }
        if (action == "literal_referent") {
            auto r = rt_literal_referent(req.at("prompt").get<std::string>(),
                                         req.at("claim").get<std::string>(), req.at("clause"));
            if (!r.has_value()) return 0;
            *json_out = dup_string(r->dump());
            return 1;
        }
        if (action == "nominated") {
            bool ok = rt_nominated(expand_and_resolve(req.at("folder").get<std::string>()),
                                   req.at("prompt").get<std::string>(), tc);
            *json_out = dup_string(json{{"nominated", ok}}.dump());
            return 1;
        }
        if (action == "observation") {
            json out = rt_observation(expand_and_resolve(req.at("folder").get<std::string>()),
                                      req.at("prompt").get<std::string>(), tc);
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (action == "ground") {
            *json_out = dup_string(rt_ground(req.at("obs")).dump());
            return 1;
        }
        if (action == "repair_item_ownership") {
            json out = rt_repair_item_ownership(
                expand_and_resolve(req.at("folder").get<std::string>()), req.at("obs"), tc);
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (action == "check_relationships") {
            auto out = rt_check_relationships(
                req.at("row"), expand_and_resolve(req.at("folder").get<std::string>()), tc);
            *json_out = dup_string(json(out).dump());
            return 1;
        }
        if (action == "finalize") {
            if (!store_path) throw std::invalid_argument("Null store_path");
            StoreGuard sg(expand_and_resolve(store_path));
            json out = rt_finalize(req.at("obs"), req.at("checks").get<std::vector<json>>(),
                                   sg.handle, tc);
            *json_out = dup_string(out.dump());
            return 1;
        }
        if (action != "qualify") throw std::invalid_argument("Unknown role teacher action: " + action);

        // Full qualify(item, store, guess)
        if (!store_path) throw std::invalid_argument("Null store_path");
        const json &item = req.at("item");
        json guess = req.value("guess", json(nullptr));
        fs::path sd = expand_and_resolve(store_path);
        StoreGuard sg(sd);
        if (!rt_applicable(item) || !rt_executable_target(sg.handle).has_value()) return 0;

        std::string q = item.at("prompt").get<std::string>();
        fs::path directory = rt_teacher_folder(sd, tc);
        std::string sig = sha256_hex(q);
        fs::path folder = directory / sig;
        ensure_dir(folder);
        json row;
        {
            FileLock lk(folder / "learner.lock", true);
            fs::path saved = folder / "qualified.json";
            std::error_code ec;
            if (fs::is_regular_file(saved, ec)) {
                row = read_json_file(saved);
                if (row.value("source_id", "") != sig || row.value("prompt", "") != q ||
                    !row.contains("qualified") || !row["qualified"].is_boolean() ||
                    !row["qualified"].get<bool>()) {
                    throw std::invalid_argument(
                        "The cached purchase proof belongs to another source or lacks qualification.");
                }
                if (!rt_foreground_agrees(item.at("teacher_answer").get<std::string>(),
                                          row.at("cents").get<int64_t>())) {
                    json w = {
                        {"decision", "withheld"},
                        {"reason",
                         "The completed foreground answer conflicts with the qualified purchase price."},
                        {"proposed_domain", guess},
                        {"rules", json::array()},
                    };
                    *json_out = dup_string(w.dump());
                    return 1;
                }
            } else {
                if (!rt_nominated(folder, q, tc)) return 0;
                json obs = rt_observation(folder, q, tc);
                try {
                    obs = rt_repair_item_ownership(folder, obs, tc);
                    row = rt_ground(obs);
                    if (!rt_foreground_agrees(item.at("teacher_answer").get<std::string>(),
                                              row.at("cents").get<int64_t>())) {
                        throw std::invalid_argument(
                            "The foreground answer and the independent unit price disagree.");
                    }
                    auto checks = rt_check_relationships(row, folder, tc);
                    row = rt_finalize(obs, checks, sg.handle, tc);
                } catch (const std::invalid_argument &e) {
                    json decline = {
                        {"decision", "withheld"},
                        {"reason", e.what()},
                        {"proposed_domain", guess},
                        {"rules", json::array()},
                        {"teacher_request", obs.at("teacher_id")},
                    };
                    if (obs.value("cents", json()).is_null()) {
                        json review = rt_dissent(folder, q, tc);
                        save_json_atomic(folder / "referent-review.json", review);
                        auto clarification = clar_acquire(sd, sg.handle, folder, obs, review, tc);
                        if (clarification.has_value()) decline = *clarification;
                    }
                    save_json_atomic(folder / "withheld.json", decline);
                    *json_out = dup_string(decline.dump());
                    return 1;
                }
                row["foreground_teacher_id"] = item.at("teacher_id");
                save_json_atomic(saved, row);
            }
        }
        // Gather all qualified.json rows under directory
        std::vector<fs::path> qfiles;
        std::error_code ec;
        for (const auto &entry : fs::directory_iterator(directory, ec)) {
            if (!entry.is_directory()) continue;
            fs::path qf = entry.path() / "qualified.json";
            if (fs::is_regular_file(qf, ec)) qfiles.push_back(qf);
        }
        std::sort(qfiles.begin(), qfiles.end());
        std::vector<json> rows;
        for (const auto &qf : qfiles) rows.push_back(read_json_file(qf));
        rows = curriculum_training_rows(sd, rows, tc);
        std::vector<std::string> controls;
        for (const auto &r : rows) {
            if (!r.contains("checks") || !r["checks"].is_array()) continue;
            for (const auto &c : r["checks"]) {
                std::string lbl = c.value("label", "");
                if (lbl == "bundle-opposite" || c.value("role_conflict", false) ||
                    (lbl.ends_with("-conflicting-heads") && c.value("actual", "") == "AMBIGUOUS" &&
                     c.value("expected", "") == "AMBIGUOUS")) {
                    controls.push_back(c.at("prompt").get<std::string>());
                }
            }
        }
        operator_lessons_acquire(sd, tc);
        selectors_acquire(sd, tc);
        denominations_acquire(sd, tc);
        relation_teacher_acquire(sd, sg.handle, tc);
        json result = purchase_roles_publish_cpp(sd, rows, controls, row.at("graph_key"), tc);
        if (result.contains("withheld") && result["withheld"].is_object() &&
            result["withheld"].contains(sig)) {
            json out = result;
            out["batch_decision"] = result.at("decision");
            out["decision"] = "withheld";
            out["source_id"] = sig;
            out["proposed_domain"] = guess;
            out["rules"] = json::array();
            out["reason"] = "The purchase reader could not validate this source and its changed inputs.";
            *json_out = dup_string(out.dump());
            return 1;
        }
        json out = result;
        out["proposed_domain"] = guess;
        out["rules"] = json::array();
        out["source_id"] = sig;
        if (!out.contains("reason") || out["reason"].is_null() ||
            (out["reason"].is_string() && out["reason"].get<std::string>().empty())) {
            out["reason"] =
                "Verified two item references, rate ownership, numeric substitutions and purchase scope.";
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
