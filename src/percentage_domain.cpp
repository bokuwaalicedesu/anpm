#include "domains_core_internal.hpp"

#include <limits>
#include <unordered_map>

namespace anpm::domains {

namespace {

constexpr const char *kPctBankDigest =
    "149c39d5ac16d8af7349cbe2a3a8730c7369b055bcffffc69c9d089133979cef";

/* ============================================================================
 * Small backtracking phrase combinator (exact replacement for Python regexes
 * on normalized ASCII text, immune to std::regex stack overflows).
 * ============================================================================ */

using Positions = std::vector<size_t>;

void dedup_pos(Positions &ps) {
    if (ps.size() <= 1) return;
    std::sort(ps.begin(), ps.end());
    ps.erase(std::unique(ps.begin(), ps.end()), ps.end());
}

Positions m_lit(std::string_view s, const Positions &in, std::string_view lit) {
    Positions out;
    for (size_t p : in) {
        if (p + lit.size() <= s.size() && s.substr(p, lit.size()) == lit) {
            out.push_back(p + lit.size());
        }
    }
    return out;
}

Positions m_opt_lit(std::string_view s, const Positions &in, std::string_view lit) {
    Positions out = in;
    for (size_t p : in) {
        if (p + lit.size() <= s.size() && s.substr(p, lit.size()) == lit) {
            out.push_back(p + lit.size());
        }
    }
    dedup_pos(out);
    return out;
}

Positions m_any_of(std::string_view s, const Positions &in,
                   const std::vector<std::string_view> &alts) {
    Positions out;
    for (size_t p : in) {
        for (auto a : alts) {
            if (p + a.size() <= s.size() && s.substr(p, a.size()) == a) {
                out.push_back(p + a.size());
            }
        }
    }
    dedup_pos(out);
    return out;
}

Positions m_opt_any_of(std::string_view s, const Positions &in,
                       const std::vector<std::string_view> &alts) {
    Positions out = in;
    for (size_t p : in) {
        for (auto a : alts) {
            if (p + a.size() <= s.size() && s.substr(p, a.size()) == a) {
                out.push_back(p + a.size());
            }
        }
    }
    dedup_pos(out);
    return out;
}

Positions m_union(Positions a, const Positions &b) {
    a.insert(a.end(), b.begin(), b.end());
    dedup_pos(a);
    return a;
}

bool has_full(const Positions &ps, size_t len) {
    return std::find(ps.begin(), ps.end(), len) != ps.end();
}

/* Match NUMBER = [0-9]{1,7}(?:\.[0-9]{1,4})? */
bool match_pct_number(std::string_view s, size_t &pos, std::string &num_out,
                      size_t max_int = 7, size_t max_frac = 4) {
    size_t p = pos;
    size_t dstart = p;
    while (p < s.size() && is_ascii_digit(s[p]) && (p - dstart) < max_int) ++p;
    if (p == dstart) return false;
    if (p < s.size() && is_ascii_digit(s[p])) return false;
    if (p < s.size() && s[p] == '.') {
        size_t fstart = p + 1;
        size_t q = fstart;
        while (q < s.size() && is_ascii_digit(s[q]) && (q - fstart) < max_frac) ++q;
        if (q > fstart && (q == s.size() || !is_ascii_digit(s[q]))) {
            p = q;
        }
    }
    num_out.assign(s.substr(pos, p - pos));
    pos = p;
    return true;
}

/* Match UNIT word (longest first) with word boundary after */
bool match_pct_unit_word(std::string_view s, size_t &pos, std::string &canon_out) {
    const auto &sorted_units = pct_units_sorted_desc();
    const auto &unit_map = pct_units();
    for (const auto &alias : sorted_units) {
        if (pos + alias.size() <= s.size() &&
            iequals_ascii(s.substr(pos, alias.size()), alias)) {
            size_t end = pos + alias.size();
            if (end == s.size() || !is_ascii_word(s[end])) {
                canon_out = unit_map.at(alias);
                pos = end;
                return true;
            }
        }
    }
    return false;
}

/* Grammar matchers for moc_percentage.py DESCRIPTIONS */
Positions m_subject(std::string_view s, const Positions &in) {
    static const std::vector<std::string_view> kDet = {
        "a ", "an ", "the ", "our ", "my ", "its "
    };
    static const std::vector<std::string_view> kAdj = {
        "storage ", "water ", "fuel ", "stock ", "rainwater ", "retail "
    };
    static const std::vector<std::string_view> kNouns = {
        "tank", "reservoir", "container", "bucket", "barrel", "cistern", "drum", "jar", "tub",
        "vat", "bin", "depot", "shop", "store", "warehouse", "library", "shipment", "order",
        "inventory", "stock", "supply", "account", "population", "balance", "price", "quantity",
        "volume", "amount", "fund", "batch", "value", "weight", "mass"
    };
    auto p = m_opt_any_of(s, in, kDet);
    p = m_opt_any_of(s, p, kAdj);
    return m_any_of(s, p, kNouns);
}

Positions m_initial(std::string_view s, const Positions &in) {
    static const std::vector<std::string_view> kAdv = {
        "initially ", "originally ", "first "
    };
    static const std::vector<std::string_view> kVerb = {
        "held", "had", "holds", "has", "contained", "contains",
        "started with", "started at", "starts with", "starts at",
        "began with", "begins with", "containing", "holding", "with",
        "was", "is", "weighed", "weighs", "cost", "costs"
    };
    auto p = m_subject(s, in);
    p = m_lit(s, p, " ");
    p = m_opt_any_of(s, p, kAdv);
    p = m_any_of(s, p, kVerb);
    return m_lit(s, p, " ");
}

Positions m_base_phrase(std::string_view s, const Positions &in) {
    static const std::vector<std::string_view> kStart = {
        "starting with ", "starting at ", "start with ", "start at ",
        "begin with ", "begin at ", "beginning with ", "beginning at "
    };
    static const std::vector<std::string_view> kArt = {"a ", "an "};
    static const std::vector<std::string_view> kBaseAdj = {
        "base ", "original ", "initial ", "starting "
    };
    static const std::vector<std::string_view> kBaseNoun = {
        "quantity of ", "amount of ", "volume of ", "price of ",
        "value of ", "weight of ", "mass of "
    };
    static const std::vector<std::string_view> kStuff = {
        " of water", " of oil", " of fuel", " of flour", " of milk"
    };
    auto p1 = m_initial(s, in);
    auto p2 = m_any_of(s, in, kStart);
    auto p3 = m_opt_any_of(s, in, kArt);
    p3 = m_any_of(s, p3, kBaseAdj);
    p3 = m_any_of(s, p3, kBaseNoun);
    auto pref = m_union(m_union(m_union(in, p1), p2), p3);
    auto after_base = m_lit(s, pref, "<base>");
    return m_opt_any_of(s, after_base, kStuff);
}

Positions m_join(std::string_view s, const Positions &in) {
    // (?:\s*[,.;]\s*|\s+)
    Positions sep;
    for (size_t p : in) {
        size_t q = p;
        while (q < s.size() && is_ascii_space(s[q])) ++q;
        if (q > p) sep.push_back(q);
        if (q < s.size() && (s[q] == ',' || s[q] == '.' || s[q] == ';')) {
            size_t r = q + 1;
            while (r < s.size() && is_ascii_space(s[r])) ++r;
            sep.push_back(r);
        }
    }
    dedup_pos(sep);
    static const std::vector<std::string_view> kRel = {"which ", "that ", "and "};
    static const std::vector<std::string_view> kDuring = {
        "during transit", "during transport", "during shipping", "during storage",
        "in transit", "in transport", "in shipping", "in storage"
    };
    static const std::vector<std::string_view> kSubj = {
        "it ", "the amount ", "the quantity ", "the volume ", "its value "
    };
    auto p = m_opt_any_of(s, sep, kRel);
    p = m_opt_lit(s, p, "then ");
    // optional (?:during|in) (?:transit|...)\s*,?\s+
    Positions with_dur = m_any_of(s, p, kDuring);
    Positions dur_done;
    for (size_t q : with_dur) {
        size_t r = q;
        while (r < s.size() && is_ascii_space(s[r])) ++r;
        if (r < s.size() && s[r] == ',') {
            ++r;
            size_t r2 = r;
            while (r2 < s.size() && is_ascii_space(s[r2])) ++r2;
            if (r2 > r) dur_done.push_back(r2);
        } else if (r > q) {
            dur_done.push_back(r);
        }
    }
    p = m_union(p, dur_done);
    return m_opt_any_of(s, p, kSubj);
}

Positions m_contents(std::string_view s, const Positions &in) {
    static const std::vector<std::string_view> kPoss = {"its ", "the "};
    static const std::vector<std::string_view> kInit = {"initial ", "original ", "starting "};
    static const std::vector<std::string_view> kNoun = {
        "amount", "volume", "contents", "stock", "value"
    };
    auto p = m_lit(s, in, " of ");
    auto p_it = m_lit(s, p, "it");
    auto p_n = m_opt_any_of(s, p, kPoss);
    p_n = m_opt_any_of(s, p_n, kInit);
    p_n = m_any_of(s, p_n, kNoun);
    return m_union(in, m_union(p_it, p_n));
}

Positions m_change_noun(std::string_view s, const Positions &in, bool is_loss) {
    static const std::vector<std::string_view> kLossNouns = {
        "loss", "decrease", "reduction", "drop"
    };
    static const std::vector<std::string_view> kGainNouns = {
        "gain", "rise", "increase", "growth"
    };
    const auto &nouns = is_loss ? kLossNouns : kGainNouns;
    auto p = m_opt_any_of(s, in, {"a ", "an "});
    // <rate> noun
    auto p1 = m_any_of(s, m_lit(s, p, "<rate> "), nouns);
    // noun of <rate>
    auto p2 = m_lit(s, m_lit(s, m_any_of(s, p, nouns), " of "), "<rate>");
    return m_union(p1, p2);
}

bool match_description(std::string_view s, bool is_loss) {
    static const std::vector<std::string_view> kLossVerbs = {
        "lost", "loses", "leaked", "leaks", "shed", "fell by", "falls by", "dropped by",
        "drops by", "decreased by", "decreases by", "shrank by", "was reduced by", "is reduced by"
    };
    static const std::vector<std::string_view> kGainVerbs = {
        "increased by", "increases by", "rose by", "rises by", "grew by", "grows by",
        "gained", "gains", "went up by"
    };
    static const std::vector<std::string_view> kAux = {"was ", "is ", "were "};
    static const std::vector<std::string_view> kLossPass = {
        "lost", "removed", "spilled", "drained"
    };

    const Positions start = {0};

    // 1. first_base = BASE_PHRASE JOIN (verb | passive | prospective)
    {
        auto bp = m_base_phrase(s, start);
        auto jn = m_join(s, bp);
        // verb = VERBS <rate> CONTENTS
        auto pv = m_contents(s, m_lit(s, m_lit(s, m_any_of(s, jn, is_loss ? kLossVerbs : kGainVerbs), " "), "<rate>"));
        // passive = <rate> CONTENTS PASSIVE
        auto pp = m_lit(s, m_contents(s, m_lit(s, jn, "<rate>")), " ");
        Positions pp_done;
        if (is_loss) {
            pp_done = m_union(m_any_of(s, m_opt_any_of(s, pp, kAux), kLossPass),
                              m_lit(s, pp, "leaked out"));
        } else {
            pp_done = m_lit(s, m_opt_any_of(s, pp, kAux), "added");
        }
        // prospective = (before |with |undergoing ) change_noun
        auto pr = m_change_noun(s, m_any_of(s, jn, {"before ", "with ", "undergoing "}), is_loss);
        if (has_full(m_union(m_union(pv, pp_done), pr), s.size())) return true;
    }

    // 2. first_rate = (?:after |following )? change_noun (?:from|on|of) BASE_PHRASE
    {
        auto p = m_opt_any_of(s, start, {"after ", "following "});
        p = m_change_noun(s, p, is_loss);
        p = m_any_of(s, p, {" from ", " on ", " of "});
        p = m_base_phrase(s, p);
        if (has_full(p, s.size())) return true;
    }

    // 3. separate_event = BASE_PHRASE \s*[.;]\s* (?:(?:after |following )change_noun | gerund)
    {
        auto bp = m_base_phrase(s, start);
        Positions sep;
        for (size_t p : bp) {
            size_t q = p;
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            if (q < s.size() && (s[q] == '.' || s[q] == ';')) {
                ++q;
                while (q < s.size() && is_ascii_space(s[q])) ++q;
                sep.push_back(q);
            }
        }
        dedup_pos(sep);
        auto p1 = m_change_noun(s, m_any_of(s, sep, {"after ", "following "}), is_loss);
        auto p2 = m_contents(
            s, m_lit(s, m_lit(s, m_lit(s, sep, "after "), is_loss ? "losing " : "gaining "), "<rate>"));
        if (has_full(m_union(p1, p2), s.size())) return true;
    }

    return false;
}

struct QueryMatch {
    bool matched = false;
    std::string ask_unit; // canonical unit if "how many <unit>" matched, else ""
};

/* Match WHAT = how much | how many(?: (<unit>))? */
std::vector<std::pair<size_t, std::string>> m_what(std::string_view s, size_t start) {
    std::vector<std::pair<size_t, std::string>> out;
    if (s.substr(start).starts_with("how much")) {
        out.emplace_back(start + 8, "");
    }
    if (s.substr(start).starts_with("how many")) {
        size_t after = start + 8;
        out.emplace_back(after, "");
        if (after < s.size() && s[after] == ' ') {
            size_t u_pos = after + 1;
            std::string canon;
            if (match_pct_unit_word(s, u_pos, canon)) {
                out.emplace_back(u_pos, canon);
            }
        }
    }
    return out;
}

Positions m_action(std::string_view s, const Positions &in) {
    static const std::vector<std::string_view> kAct = {
        "give me", "give", "calculate", "compute", "find", "determine", "report",
        "tell me", "what is", "what was", "what will be", "what would be"
    };
    return m_any_of(s, in, kAct);
}

Positions m_quantity_noun(std::string_view s, const Positions &in) {
    static const std::vector<std::string_view> kQ = {
        "amount", "quantity", "volume", "weight", "mass", "value", "number of units"
    };
    return m_any_of(s, in, kQ);
}

QueryMatch match_request_op(std::string_view q, std::string_view op) {
    const Positions start = {0};
    if (op == "amount_lost") {
        // WHAT (was lost|was removed|were lost|were removed|is lost|leaked out|did it lose|did the tank lose|does it lose|does the tank lose|has been lost)
        static const std::vector<std::string_view> kTails = {
            " was lost", " was removed", " were lost", " were removed", " is lost",
            " leaked out", " did it lose", " did the tank lose", " does it lose",
            " does the tank lose", " has been lost"
        };
        for (const auto &[pos, u] : m_what(q, 0)) {
            if (has_full(m_any_of(q, {pos}, kTails), q.size())) {
                return {true, u};
            }
        }
        // ACTION (the )?(QUANTITY (that was |that is )?(lost|removed) | loss | lost QUANTITY)
        auto p = m_opt_lit(q, m_lit(q, m_action(q, start), " "), "the ");
        auto p1 = m_any_of(q, m_opt_any_of(q, m_lit(q, m_quantity_noun(q, p), " "), {"that was ", "that is "}),
                           {"lost", "removed"});
        auto p2 = m_lit(q, p, "loss");
        auto p3 = m_quantity_noun(q, m_lit(q, p, "lost "));
        if (has_full(m_union(m_union(p1, p2), p3), q.size())) return {true, ""};
        return {};
    }
    if (op == "remaining") {
        static const std::vector<std::string_view> kWhatRem = {
            " is left", " is remaining", " are left", " are remaining", " was left",
            " was remaining", " were left", " were remaining", " will be left",
            " will be remaining", " would be left", " would be remaining",
            " remain", " remains", " remained"
        };
        for (const auto &[pos, u] : m_what(q, 0)) {
            if (has_full(m_any_of(q, {pos}, kWhatRem), q.size())) {
                return {true, u};
            }
        }
        static const std::vector<std::string_view> kRemNouns = {
            "volume", "amount", "quantity", "stock", "balance", "weight", "mass", "value", "total"
        };
        auto p = m_opt_lit(q, m_lit(q, m_action(q, start), " "), "the ");
        auto p1 = m_any_of(q, m_lit(q, p, "remaining "), kRemNouns);
        auto p2 = m_any_of(q, m_lit(q, m_quantity_noun(q, p), " "), {"left", "remaining"});
        auto p3 = m_lit(q, p, "remainder");
        auto p4 = m_any_of(q, start, {"what remains", "what is left", "what is remaining"});
        if (has_full(m_union(m_union(m_union(p1, p2), p3), p4), q.size())) return {true, ""};
        return {};
    }
    if (op == "final") {
        static const std::vector<std::string_view> kAdj = {
            "new ", "final ", "resulting ", "updated "
        };
        static const std::vector<std::string_view> kNouns = {
            "amount", "volume", "quantity", "balance", "total", "weight", "mass", "value",
            "price", "stock"
        };
        auto p = m_opt_lit(q, m_lit(q, m_action(q, start), " "), "the ");
        p = m_any_of(q, m_any_of(q, p, kAdj), kNouns);
        if (has_full(p, q.size())) return {true, ""};
        return {};
    }
    if (op == "increased_final") {
        static const std::vector<std::string_view> kWhatInc = {
            " is now", " is there now", " was now", " was there now",
            " is there afterward", " is there afterwards", " was there afterward",
            " was there afterwards"
        };
        for (const auto &[pos, u] : m_what(q, 0)) {
            if (has_full(m_any_of(q, {pos}, kWhatInc), q.size())) {
                return {true, u};
            }
        }
        auto p = m_opt_lit(q, m_lit(q, m_action(q, start), " "), "the ");
        auto p1 = m_quantity_noun(q, m_lit(q, p, "increased "));
        auto p2 = m_lit(q, m_opt_lit(q, m_lit(q, p, "total after "), "the "), "increase");
        if (has_full(m_union(p1, p2), q.size())) return {true, ""};
        return {};
    }
    return {};
}

/* Strip SUFFIX from end of lowercase text; returns true if suffix was found */
bool strip_pct_suffix(std::string &text) {
    static const std::vector<std::string_view> kTails = {
        "explain how you got it",
        "explain how you calculated it",
        "explain the calculation",
        "explain your reasoning",
        "show your work",
        "show your calculation",
        "show your steps",
        "show the work",
        "show the calculation",
        "show the steps",
        "show work",
        "show calculation",
        "show steps",
        "justify your arithmetic",
        "justify your answer",
        "justify the arithmetic",
        "justify the answer",
        "justify arithmetic",
        "justify answer",
    };
    for (auto tail : kTails) {
        if (text.size() < tail.size()) continue;
        size_t pos = text.size() - tail.size();
        if (std::string_view(text).substr(pos) != tail) continue;
        // Optional "and " or "then "
        size_t p = pos;
        if (p >= 4 && std::string_view(text).substr(p - 4, 4) == "and ") {
            p -= 4;
        } else if (p >= 5 && std::string_view(text).substr(p - 5, 5) == "then ") {
            p -= 5;
        }
        // Require \s+ before that, preceded by optional [,;.]
        size_t ws_end = p;
        while (p > 0 && is_ascii_space(text[p - 1])) --p;
        if (p == ws_end) continue;
        if (p > 0 && (text[p - 1] == ',' || text[p - 1] == ';' || text[p - 1] == '.')) --p;
        text.resize(p);
        return true;
    }
    return false;
}

/* Match OUTPUT_UNIT = \s+(?:expressed |measured )?in (?P<unit>UNIT)$ */
std::optional<std::pair<size_t, std::string>> match_output_unit_end(std::string_view q) {
    // Scan for " in " or " expressed in " or " measured in " near end
    const auto &sorted_units = pct_units_sorted_desc();
    const auto &unit_map = pct_units();
    for (const auto &alias : sorted_units) {
        if (q.size() <= alias.size() + 3) continue;
        size_t u_pos = q.size() - alias.size();
        if (q.substr(u_pos) != alias) continue;
        // Before alias must be "in " preceded by optional "expressed "|"measured ", preceded by \s+
        if (u_pos < 4 || q.substr(u_pos - 3, 3) != "in ") continue;
        size_t p = u_pos - 3;
        if (p >= 10 && q.substr(p - 10, 10) == "expressed ") {
            p -= 10;
        } else if (p >= 9 && q.substr(p - 9, 9) == "measured ") {
            p -= 9;
        }
        size_t ws_end = p;
        while (p > 0 && is_ascii_space(q[p - 1])) --p;
        if (p == ws_end) continue;
        return std::make_pair(p, unit_map.at(alias));
    }
    return std::nullopt;
}

/* Find first QUERY_START = \b(?:please )?(?:how|what|give|calculate|compute|find|determine|report|tell me)\b */
size_t find_query_start(std::string_view marked) {
    static const std::vector<std::string_view> kStarts = {
        "how", "what", "give", "calculate", "compute", "find", "determine", "report", "tell me"
    };
    size_t best = std::string_view::npos;
    for (size_t i = 0; i < marked.size(); ++i) {
        if (i > 0 && is_ascii_word(marked[i - 1])) continue;
        size_t p = i;
        if (marked.substr(p).starts_with("please ")) p += 7;
        for (auto kw : kStarts) {
            if (p + kw.size() <= marked.size() && marked.substr(p, kw.size()) == kw &&
                (p + kw.size() == marked.size() || !is_ascii_word(marked[p + kw.size()]))) {
                if (i < best) best = i;
                break;
            }
        }
        if (best != std::string_view::npos) break;
    }
    return best;
}

/* Strict binary-only AST for formula_matches & moc_teacher_graph */
struct BinAst {
    bool is_num = false;
    std::string raw_num;
    BigRat num_val;
    char op = 0; // '+', '-', '*', '/'
    std::unique_ptr<BinAst> left;
    std::unique_ptr<BinAst> right;
    size_t ast_walk_nodes = 0; // matches len(list(ast.walk(node))) for this subtree
};

class StrictBinParser {
public:
    std::string_view src;
    size_t pos = 0;
    bool allow_unary = false;

    explicit StrictBinParser(std::string_view s) : src(s) {}

    void skip_ws() {
        while (pos < src.size() && is_ascii_space(src[pos])) ++pos;
    }

    std::unique_ptr<BinAst> parse_all() {
        skip_ws();
        auto node = parse_expr();
        skip_ws();
        if (pos != src.size()) throw RejectionError("Invalid teacher equation");
        return node;
    }

    std::unique_ptr<BinAst> parse_expr() {
        auto left = parse_term();
        for (;;) {
            skip_ws();
            if (pos < src.size() && (src[pos] == '+' || src[pos] == '-')) {
                char op = src[pos++];
                auto right = parse_term();
                auto n = std::make_unique<BinAst>();
                n->op = op;
                n->ast_walk_nodes = 2 + left->ast_walk_nodes + right->ast_walk_nodes;
                n->left = std::move(left);
                n->right = std::move(right);
                left = std::move(n);
            } else {
                break;
            }
        }
        return left;
    }

    std::unique_ptr<BinAst> parse_term() {
        auto left = parse_primary();
        for (;;) {
            skip_ws();
            if (pos < src.size() && (src[pos] == '*' || src[pos] == '/')) {
                char op = src[pos++];
                if (pos < src.size() && src[pos] == op) {
                    throw RejectionError("Unsupported term in teacher equation");
                }
                auto right = parse_primary();
                auto n = std::make_unique<BinAst>();
                n->op = op;
                n->ast_walk_nodes = 2 + left->ast_walk_nodes + right->ast_walk_nodes;
                n->left = std::move(left);
                n->right = std::move(right);
                left = std::move(n);
            } else {
                break;
            }
        }
        return left;
    }

    std::unique_ptr<BinAst> parse_primary() {
        skip_ws();
        if (pos >= src.size()) throw RejectionError("Invalid teacher equation");
        if (src[pos] == '(') {
            ++pos;
            auto inner = parse_expr();
            skip_ws();
            if (pos >= src.size() || src[pos] != ')')
                throw RejectionError("Invalid teacher equation");
            ++pos;
            return inner;
        }
        if (is_ascii_digit(src[pos]) || src[pos] == '.') {
            size_t start = pos;
            bool has_dot = false;
            size_t int_d = 0, frac_d = 0;
            while (pos < src.size() && is_ascii_digit(src[pos])) {
                ++int_d;
                ++pos;
            }
            if (pos < src.size() && src[pos] == '.') {
                has_dot = true;
                ++pos;
                while (pos < src.size() && is_ascii_digit(src[pos])) {
                    ++frac_d;
                    ++pos;
                }
            }
            if (int_d == 0 && frac_d == 0) throw RejectionError("Invalid teacher equation");
            std::string_view lit = src.substr(start, pos - start);
            if (!has_dot && lit.size() > 1 && lit[0] == '0') {
                bool all_z = true;
                for (char c : lit)
                    if (c != '0') all_z = false;
                if (!all_z) throw RejectionError("Invalid teacher equation");
            }
            auto n = std::make_unique<BinAst>();
            n->is_num = true;
            n->raw_num = std::string(lit);
            n->num_val = BigRat::parse(lit);
            n->ast_walk_nodes = 1;
            return n;
        }
        throw RejectionError("Unsupported term in teacher equation");
    }
};

bool ast_shapes_equal(const BinAst &a, const BinAst &b) {
    if (a.is_num != b.is_num) return false;
    if (a.is_num) return a.num_val == b.num_val;
    return a.op == b.op && ast_shapes_equal(*a.left, *b.left) && ast_shapes_equal(*a.right, *b.right);
}

bool pct_formula_matches(std::string_view expression, const json &bindings) {
    BigRat base = BigRat::parse(bindings.at("base").get<std::string>());
    BigRat rate = BigRat::parse(bindings.at("rate").get<std::string>());
    std::string b = base.display();
    std::string r = rate.display();
    std::string f = (rate / BigRat(100)).display();
    std::vector<std::string> product = {
        b + "*(" + r + "/100)",
        "(" + r + "/100)*" + b,
        b + "*" + r + "/100",
        r + "*" + b + "/100",
        b + "*" + f,
        f + "*" + b,
    };
    std::string op = bindings.at("operation").get<std::string>();
    std::vector<std::string> templates;
    if (op == "amount_lost") {
        templates = product;
    } else {
        std::string sign = (op == "remaining") ? "-" : "+";
        BigRat factor = (op == "remaining") ? (BigRat(1) - rate / BigRat(100))
                                            : (BigRat(1) + rate / BigRat(100));
        std::string fac = factor.display();
        for (const auto &p : product) templates.push_back(b + sign + "(" + p + ")");
        templates.push_back(b + "*(1" + sign + "(" + r + "/100))");
        templates.push_back(b + "*(1" + sign + f + ")");
        templates.push_back(b + "*" + fac);
        templates.push_back(fac + "*" + b);
        templates.push_back(b + "*(100" + sign + r + ")/100");
        templates.push_back(b + "*((100" + sign + r + ")/100)");
    }
    std::unique_ptr<BinAst> teacher_ast;
    try {
        teacher_ast = StrictBinParser(trim_ws(expression)).parse_all();
    } catch (...) {
        return false;
    }
    for (const auto &tmpl : templates) {
        try {
            auto t_ast = StrictBinParser(tmpl).parse_all();
            if (ast_shapes_equal(*teacher_ast, *t_ast)) return true;
        } catch (...) {
        }
    }
    return false;
}

/* Match (\d+(?:\.\d+)?)(?:\s+(UNIT))? (fullmatch) */
bool match_num_and_opt_unit(std::string_view raw, std::string &num_out, std::string &unit_out,
                            size_t max_int, size_t max_frac) {
    std::string s = trim_ws(raw);
    size_t p = 0;
    size_t dstart = 0;
    while (p < s.size() && is_ascii_digit(s[p])) ++p;
    size_t int_len = p - dstart;
    if (int_len == 0 || int_len > max_int) return false;
    if (p < s.size() && s[p] == '.') {
        ++p;
        size_t fstart = p;
        while (p < s.size() && is_ascii_digit(s[p])) ++p;
        size_t frac_len = p - fstart;
        if (frac_len == 0 || frac_len > max_frac) return false;
    }
    num_out = s.substr(0, p);
    unit_out.clear();
    if (p == s.size()) return true;
    size_t ws_start = p;
    while (p < s.size() && is_ascii_space(s[p])) ++p;
    if (p == ws_start) return false;
    if (!match_pct_unit_word(s, p, unit_out)) return false;
    return p == s.size();
}

void pct_checked_teacher(std::string_view answer, const json &bindings) {
    BigRat expected = pct_oracle_cpp(bindings);
    std::vector<std::string> lines;
    {
        std::string trimmed = trim_ws(answer);
        size_t pos = 0;
        while (pos <= trimmed.size()) {
            size_t nl = trimmed.find('\n', pos);
            std::string_view raw_line =
                (nl == std::string::npos) ? std::string_view(trimmed).substr(pos)
                                          : std::string_view(trimmed).substr(pos, nl - pos);
            std::string line = rstrip_chars(trim_ws(raw_line), ".");
            if (!line.empty()) lines.push_back(std::move(line));
            if (nl == std::string::npos) break;
            pos = nl + 1;
        }
    }
    if (lines.size() != 2) {
        throw RejectionError("Teacher did not give a unit-qualified result followed by an equation");
    }
    std::string l0_num, l0_unit;
    if (!match_num_and_opt_unit(lines[0], l0_num, l0_unit, 64, 64) ||
        BigRat::parse(l0_num) != expected || l0_unit != bindings.at("unit").get<std::string>()) {
        throw RejectionError("Teacher result or unit differs from the independent oracle");
    }
    std::string equation = replace_all(lines[1], "\xc3\x97", "*");
    equation = replace_all(equation, "\xc3\xb7", "/");
    equation = replace_all(equation, "\xe2\x88\x92", "-");
    size_t eq1 = equation.find('=');
    if (eq1 == std::string::npos || equation.find('=', eq1 + 1) != std::string::npos) {
        throw RejectionError("Teacher explanation is outside the arithmetic proof grammar");
    }
    std::string lhs = equation.substr(0, eq1);
    std::string rhs = equation.substr(eq1 + 1);
    std::string r_num, r_unit;
    if (!match_num_and_opt_unit(rhs, r_num, r_unit, 64, 64) ||
        (!r_unit.empty() && r_unit != bindings.at("unit").get<std::string>())) {
        throw RejectionError("Teacher explanation is outside the arithmetic proof grammar");
    }
    BigRat lhs_val;
    try {
        lhs_val = eval_arithmetic_expr(lhs, {});
    } catch (const RejectionError &) {
        throw;
    } catch (const std::exception &) {
        throw RejectionError("Malformed teacher equation");
    }
    if (BigRat::parse(r_num) != expected || lhs_val != expected) {
        throw RejectionError("Incorrect equation in the teacher answer");
    }
    if (!pct_formula_matches(lhs, bindings)) {
        throw RejectionError("Teacher explanation does not show the requested percentage operation");
    }
}

std::vector<std::string> pct_compose_cpp(const json &bindings) {
    std::string op = bindings.at("operation").get<std::string>();
    if (op == "amount_lost") {
        return {"percent_to_fraction", "multiply_base", "render_quantity_work"};
    }
    if (op == "remaining") {
        return {"percent_to_fraction", "multiply_base", "subtract_change", "render_quantity_work"};
    }
    if (op == "increased_final") {
        return {"percent_to_fraction", "multiply_base", "add_change", "render_quantity_work"};
    }
    throw std::invalid_argument("Unsupported percentage operation: " + op);
}

std::pair<std::string, BigRat> pct_execute_cpp(const std::vector<std::string> &program,
                                               const json &bindings, json *trace_out) {
    if (program != pct_compose_cpp(bindings)) {
        throw std::invalid_argument("Stored operations do not match the requested quantity");
    }
    static const std::unordered_map<std::string, std::pair<std::string, std::string>> kTypes = {
        {"percent_to_fraction", {"percent rate", "dimensionless fraction"}},
        {"multiply_base", {"base quantity and fraction", "quantity change"}},
        {"subtract_change", {"base and quantity change", "remaining quantity"}},
        {"add_change", {"base and quantity change", "increased quantity"}},
        {"render_quantity_work", {"quantity and arithmetic expression", "text"}},
    };
    BigRat base = BigRat::parse(bindings.at("base").get<std::string>());
    BigRat rate = BigRat::parse(bindings.at("rate").get<std::string>());
    std::string unit = bindings.at("unit").get<std::string>();
    BigRat value = rate;
    std::string expression;
    if (trace_out) *trace_out = json::array();

    for (const auto &step : program) {
        json before = value.display();
        if (step == "percent_to_fraction") {
            value = value / BigRat(100);
        } else if (step == "multiply_base") {
            before = json::array({base.display(), value.display()});
            value = value * base;
            expression = base.display() + " \xc3\x97 (" + rate.display() + "/100)";
        } else if (step == "subtract_change" || step == "add_change") {
            before = json::array({base.display(), value.display()});
            bool add = (step == "add_change");
            value = add ? (base + value) : (base - value);
            expression = base.display() + (add ? " + (" : " \xe2\x88\x92 (") + expression + ")";
        } else {
            std::string amount = value.display();
            std::string answer = amount + (unit.empty() ? "" : (" " + unit)) + ". " +
                                 expression + " = " + amount + ".";
            if (trace_out) {
                const auto &t = kTypes.at(step);
                trace_out->push_back(json{
                    {"op", step},
                    {"details",
                     {{"input_type", t.first},
                      {"input_value", json::array({amount, unit, expression})},
                      {"output_type", "text"},
                      {"output_value", answer},
                      {"source", "supplied skill"}}},
                });
            }
            return {answer, value};
        }
        if (trace_out) {
            const auto &t = kTypes.at(step);
            trace_out->push_back(json{
                {"op", step},
                {"details",
                 {{"input_type", t.first},
                  {"input_value", before},
                  {"output_type", t.second},
                  {"output_value", value.display()},
                  {"source", "supplied skill"}}},
            });
        }
    }
    throw std::invalid_argument("Percentage program missing render step");
}

/* ============================================================================
 * Teacher Graph Helpers (moc_teacher_graph.py)
 * ============================================================================ */

std::shared_ptr<const SymTree> make_leaf(std::string op, std::string val = {}) {
    auto n = std::make_shared<SymTree>();
    n->op = std::move(op);
    n->value = std::move(val);
    return n;
}

std::shared_ptr<const SymTree> make_bin(std::string op, std::shared_ptr<const SymTree> l,
                                        std::shared_ptr<const SymTree> r) {
    auto n = std::make_shared<SymTree>();
    n->op = std::move(op);
    n->left = std::move(l);
    n->right = std::move(r);
    return n;
}

std::string sym_tree_key(const SymTree &t) {
    if (t.op == "constant") return "C:" + t.value;
    if (t.op == "base" || t.op == "rate") return t.op;
    return "(" + t.op + "," + sym_tree_key(*t.left) + "," + sym_tree_key(*t.right) + ")";
}

bool match_teacher_literal(std::string_view lit) {
    // [0-9]{1,12}(?:\.[0-9]{1,12})?
    size_t p = 0;
    while (p < lit.size() && is_ascii_digit(lit[p])) ++p;
    if (p == 0 || p > 12) return false;
    if (p == lit.size()) return true;
    if (lit[p] != '.') return false;
    ++p;
    size_t f = 0;
    while (p < lit.size() && is_ascii_digit(lit[p])) {
        ++p;
        ++f;
    }
    return f >= 1 && f <= 12 && p == lit.size();
}

std::vector<std::shared_ptr<const SymTree>> literal_roles(const BigRat &value,
                                                          const json &bindings) {
    BigRat base = BigRat::parse(bindings.at("base").get<std::string>());
    BigRat rate = BigRat::parse(bindings.at("rate").get<std::string>());
    auto B = make_leaf("base");
    auto R = make_leaf("rate");
    auto ONE = make_leaf("constant", "1");
    auto HUNDRED = make_leaf("constant", "100");
    auto FRAC = make_bin("divide", R, HUNDRED);

    std::vector<std::pair<BigRat, std::shared_ptr<const SymTree>>> roles = {
        {base, B},
        {rate, R},
        {BigRat(1), ONE},
        {BigRat(100), HUNDRED},
        {rate / BigRat(100), FRAC},
    };
    std::string op = bindings.at("operation").get<std::string>();
    if (op == "remaining" || op == "increased_final") {
        bool is_sub = (op == "remaining");
        BigRat factor = is_sub ? (BigRat(1) - rate / BigRat(100))
                               : (BigRat(1) + rate / BigRat(100));
        roles.emplace_back(factor, make_bin(is_sub ? "subtract" : "add", ONE, FRAC));
    }
    std::vector<std::shared_ptr<const SymTree>> out;
    for (const auto &[num, node] : roles) {
        if (num == value) out.push_back(node);
    }
    return out;
}

std::vector<std::shared_ptr<const SymTree>> ast_alternatives(const BinAst &node,
                                                             const json &bindings) {
    if (node.is_num) {
        if (!match_teacher_literal(node.raw_num)) {
            throw RejectionError("Unsupported term in teacher equation");
        }
        return literal_roles(node.num_val, bindings);
    }
    std::string op_name;
    switch (node.op) {
        case '+': op_name = "add"; break;
        case '-': op_name = "subtract"; break;
        case '*': op_name = "multiply"; break;
        case '/': op_name = "divide"; break;
        default: throw RejectionError("Unsupported term in teacher equation");
    }
    auto left = ast_alternatives(*node.left, bindings);
    auto right = ast_alternatives(*node.right, bindings);
    if (left.size() * right.size() > 256) {
        throw RejectionError("Too many possible argument assignments");
    }
    std::vector<std::shared_ptr<const SymTree>> out;
    out.reserve(left.size() * right.size());
    for (const auto &x : left) {
        for (const auto &y : right) {
            out.push_back(make_bin(op_name, x, y));
        }
    }
    return out;
}

json pack_sym_tree(const SymTree &root) {
    json nodes = json::array();
    std::unordered_map<std::string, int> index;
    auto visit = [&](auto &&self, const SymTree &term) -> int {
        std::string key = sym_tree_key(term);
        auto it = index.find(key);
        if (it != index.end()) return it->second;
        json rec;
        if (term.op == "add" || term.op == "subtract" || term.op == "multiply" ||
            term.op == "divide") {
            int l = self(self, *term.left);
            int r = self(self, *term.right);
            rec = json{{"op", term.op}, {"inputs", json::array({l, r})}};
        } else {
            rec = json{{"op", term.op}, {"inputs", json::array()}};
            if (term.op == "constant") rec["value"] = term.value;
        }
        int id = static_cast<int>(nodes.size());
        index.emplace(std::move(key), id);
        nodes.push_back(std::move(rec));
        return id;
    };
    int output = visit(visit, root);
    return json{
        {"schema", TEACHER_GRAPH_SCHEMA},
        {"nodes", std::move(nodes)},
        {"output", output},
    };
}

} // namespace

/* ============================================================================
 * Exported Cross-Module Helpers (declared in domains_core_internal.hpp)
 * ============================================================================ */

const std::unordered_map<std::string, std::string> &pct_units() {
    static const std::unordered_map<std::string, std::string> kUnits = {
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
    };
    return kUnits;
}

const std::vector<std::string> &pct_units_sorted_desc() {
    static const std::vector<std::string> kSorted = [] {
        std::vector<std::string> keys;
        for (const auto &[k, _] : pct_units()) keys.push_back(k);
        std::sort(keys.begin(), keys.end(), [](const std::string &a, const std::string &b) {
            if (a.size() != b.size()) return a.size() > b.size();
            return a < b;
        });
        return keys;
    }();
    return kSorted;
}

const std::unordered_set<std::string> &pct_people_and_items() {
    static const std::unordered_set<std::string> kSet = {
        "items", "boxes", "books", "tickets", "bags", "bottles", "people"
    };
    return kSet;
}

std::string pct_bank_digest() { return kPctBankDigest; }

bool pct_has_rate_mention_cpp(std::string_view prompt) {
    if (prompt.find('%') != std::string_view::npos) return true;
    std::string lower = ascii_tolower(prompt);
    for (size_t i = 0; i < lower.size(); ++i) {
        if (i > 0 && is_ascii_word(lower[i - 1])) continue;
        std::string_view rem(lower.data() + i, lower.size() - i);
        if (rem.starts_with("percentage") && (rem.size() == 10 || !is_ascii_word(rem[10]))) {
            return true;
        }
        if (rem.starts_with("percent") && (rem.size() == 7 || !is_ascii_word(rem[7]))) {
            return true;
        }
        if (rem.starts_with("per cent") && (rem.size() == 8 || !is_ascii_word(rem[8]))) {
            return true;
        }
    }
    return false;
}

bool pct_has_work_suffix_cpp(std::string_view prompt) {
    std::string s = ascii_tolower(strip_chars(prompt, " .?!"));
    return strip_pct_suffix(s);
}

BigRat pct_oracle_cpp(const json &bindings) {
    BigRat base = BigRat::parse(bindings.at("base").get<std::string>());
    BigRat rate = BigRat::parse(bindings.at("rate").get<std::string>());
    std::string op = bindings.at("operation").get<std::string>();
    BigRat num;
    if (op == "amount_lost") {
        num = rate;
    } else if (op == "remaining") {
        num = BigRat(100) - rate;
    } else if (op == "increased_final") {
        num = BigRat(100) + rate;
    } else {
        throw std::invalid_argument("Unsupported percentage operation: " + op);
    }
    return (base * num) / BigRat(100);
}

std::optional<json> pct_bind_part_cpp(std::string_view prompt) {
    std::string text = ascii_tolower(prompt);
    text = replace_all(text, "what\xe2\x80\x99s ", "what is ");
    text = replace_all(text, "what's ", "what is ");
    text = collapse_ws(text);
    text = rstrip_chars(text, " .?!");

    std::string_view sv = text;
    size_t p = 0;
    if (sv.substr(p).starts_with("please ")) p += 7;
    static constexpr std::array<std::string_view, 5> kPre = {
        "how much is ", "what is ", "calculate ", "compute ", "find "
    };
    for (auto pre : kPre) {
        if (sv.substr(p).starts_with(pre)) {
            p += pre.size();
            break;
        }
    }
    std::string rate;
    if (!match_pct_number(sv, p, rate)) return std::nullopt;
    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    if (p < sv.size() && sv[p] == '%') {
        ++p;
    } else if (sv.substr(p).starts_with("per cent") &&
               (p + 8 == sv.size() || !is_ascii_word(sv[p + 8]))) {
        p += 8;
    } else if (sv.substr(p).starts_with("percent") &&
               (p + 7 == sv.size() || !is_ascii_word(sv[p + 7]))) {
        p += 7;
    } else {
        return std::nullopt;
    }
    size_t ws1 = p;
    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    if (p == ws1 || !sv.substr(p).starts_with("of")) return std::nullopt;
    p += 2;
    size_t ws2 = p;
    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    if (p == ws2) return std::nullopt;
    std::string base;
    if (!match_pct_number(sv, p, base)) return std::nullopt;
    std::string unit;
    if (p < sv.size()) {
        size_t ws3 = p;
        while (p < sv.size() && is_ascii_space(sv[p])) ++p;
        if (p == ws3) return std::nullopt;
        if (!match_pct_unit_word(sv, p, unit) || p != sv.size()) return std::nullopt;
    }
    json bindings = {
        {"base", base},
        {"rate", rate},
        {"unit", unit},
        {"operation", "amount_lost"},
        {"requested_result", "percentage_amount"},
    };
    if (pct_people_and_items().count(unit)) {
        if (!BigRat::parse(base).is_integer() || !pct_oracle_cpp(bindings).is_integer()) {
            return std::nullopt;
        }
    }
    return bindings;
}

std::optional<json> pct_bind_cpp(std::string_view prompt) {
    if (auto part = pct_bind_part_cpp(prompt)) return part;

    std::string text = rstrip_chars(collapse_ws(ascii_tolower(prompt)), " .?!");
    if (decode_utf8(text).size() > 4096 || text.find('<') != std::string::npos ||
        text.find('>') != std::string::npos) {
        return std::nullopt;
    }
    strip_pct_suffix(text);
    text = rstrip_chars(text, " ,;.!?");
    text = replace_all(text, "what\xe2\x80\x99s ", "what is ");
    text = replace_all(text, "what's ", "what is ");

    // PARAMETER = (?<![\w.+-])(?P<number>NUMBER)\s*(?:(?P<rate>%|per cent\b|percent\b)|(?P<unit>UNIT\b))
    struct SlotHit {
        std::string number;
        std::string unit;
    };
    std::vector<SlotHit> base_hits, rate_hits;
    std::string marked;
    marked.reserve(text.size() + 16);
    size_t i = 0;
    while (i < text.size()) {
        bool left_blocked = (i > 0 && (is_ascii_word(text[i - 1]) || text[i - 1] == '.' ||
                                       text[i - 1] == '+' || text[i - 1] == '-'));
        bool matched = false;
        if (!left_blocked && is_ascii_digit(text[i])) {
            size_t p = i;
            std::string num;
            if (match_pct_number(text, p, num)) {
                size_t q = p;
                while (q < text.size() && is_ascii_space(text[q])) ++q;
                std::string_view rem(text.data() + q, text.size() - q);
                if (!rem.empty() && rem[0] == '%') {
                    rate_hits.push_back({num, ""});
                    marked += "<rate>";
                    i = q + 1;
                    matched = true;
                } else if (rem.starts_with("per cent") &&
                           (rem.size() == 8 || !is_ascii_word(rem[8]))) {
                    rate_hits.push_back({num, ""});
                    marked += "<rate>";
                    i = q + 8;
                    matched = true;
                } else if (rem.starts_with("percent") &&
                           (rem.size() == 7 || !is_ascii_word(rem[7]))) {
                    rate_hits.push_back({num, ""});
                    marked += "<rate>";
                    i = q + 7;
                    matched = true;
                } else {
                    size_t u_pos = q;
                    std::string canon;
                    if (match_pct_unit_word(text, u_pos, canon)) {
                        base_hits.push_back({num, canon});
                        marked += "<base>";
                        i = u_pos;
                        matched = true;
                    }
                }
            }
        }
        if (!matched) {
            marked.push_back(text[i]);
            ++i;
        }
    }

    if (base_hits.size() != 1 || rate_hits.size() != 1) return std::nullopt;
    const auto &base = base_hits[0];
    const auto &rate = rate_hits[0];
    if (BigRat::parse(rate.number) > BigRat(100)) return std::nullopt;
    const std::string &unit = base.unit;

    size_t qstart = find_query_start(marked);
    if (qstart == std::string_view::npos) return std::nullopt;
    std::string description, query;
    if (qstart > 0) {
        description = strip_chars(std::string_view(marked).substr(0, qstart), " .,;?!");
        query = marked.substr(qstart);
    } else {
        // Split once on \s+(after|following|if|when|given)\s+
        static constexpr std::array<std::string_view, 5> kConn = {
            "after", "following", "if", "when", "given"
        };
        size_t found_pos = std::string::npos;
        size_t found_end = 0;
        std::string connector;
        for (size_t pos = 0; pos < marked.size(); ++pos) {
            if (!is_ascii_space(marked[pos])) continue;
            size_t j = pos;
            while (j < marked.size() && is_ascii_space(marked[j])) ++j;
            for (auto c : kConn) {
                if (j + c.size() < marked.size() &&
                    std::string_view(marked).substr(j, c.size()) == c &&
                    is_ascii_space(marked[j + c.size()])) {
                    size_t k = j + c.size();
                    while (k < marked.size() && is_ascii_space(marked[k])) ++k;
                    found_pos = pos;
                    found_end = k;
                    connector = std::string(c);
                    break;
                }
            }
            if (found_pos != std::string::npos) break;
        }
        if (found_pos == std::string::npos) return std::nullopt;
        query = marked.substr(0, found_pos);
        std::string clause = marked.substr(found_end);
        description = (connector == "after" || connector == "following")
                          ? (connector + " " + clause)
                          : clause;
    }

    if (std::string_view(query).starts_with("please ")) query.erase(0, 7);

    std::string direction;
    if (match_description(description, true)) {
        direction = "loss";
    } else if (match_description(description, false)) {
        direction = "gain";
    } else {
        return std::nullopt;
    }

    if (auto pref = match_output_unit_end(query)) {
        if (pref->second != unit) return std::nullopt;
        query.resize(pref->first);
    }

    // DIMENSIONS check
    static const std::vector<std::pair<std::string_view, std::unordered_set<std::string>>> kDims = {
        {"volume", {"litres", "millilitres"}},
        {"weight", {"kg", "grams"}},
        {"mass", {"kg", "grams"}},
        {"price", {"dollars", "euros"}},
    };
    for (const auto &[word, allowed] : kDims) {
        if (query.find(word) != std::string::npos && !allowed.count(unit)) {
            return std::nullopt;
        }
    }

    std::vector<std::string_view> candidates;
    if (direction == "loss") {
        candidates = {"amount_lost", "remaining", "final"};
    } else {
        candidates = {"increased_final", "final"};
    }
    for (auto cand : candidates) {
        auto m = match_request_op(query, cand);
        if (!m.matched) continue;
        if (!m.ask_unit.empty() && m.ask_unit != unit) return std::nullopt;
        std::string op(cand);
        if (op == "final") op = (direction == "loss") ? "remaining" : "increased_final";
        json result = {
            {"base", base.number},
            {"rate", rate.number},
            {"unit", unit},
            {"operation", op},
        };
        if (pct_people_and_items().count(unit)) {
            if (!BigRat::parse(base.number).is_integer() || !pct_oracle_cpp(result).is_integer()) {
                return std::nullopt;
            }
        }
        return result;
    }
    return std::nullopt;
}

json pct_contract_cpp(const json &bindings) {
    return json{
        {"domain", "percentage_change"},
        {"policy", "percentage-teacher-v1"},
        {"bank", pct_bank_digest()},
        {"operation", bindings.at("operation").get<std::string>()},
        {"format", "worked_value"},
        {"arguments", json::array({"base quantity", "percent rate", "unit"})},
    };
}

Poly teacher_graph_polynomial(const SymTree &tree) {
    if (tree.op == "constant") {
        BigRat v = BigRat::parse(tree.value);
        if (v.is_zero()) return {};
        return {{{0, 0}, v}};
    }
    if (tree.op == "base") return {{{1, 0}, BigRat(1)}};
    if (tree.op == "rate") return {{{0, 1}, BigRat(1)}};

    Poly a = teacher_graph_polynomial(*tree.left);
    Poly b = teacher_graph_polynomial(*tree.right);
    Poly res;
    if (tree.op == "divide") {
        if (b.size() != 1 || b.begin()->first != std::make_pair(0, 0) || b.begin()->second.is_zero()) {
            throw RejectionError("Variable or zero divisor");
        }
        const BigRat &denom = b.begin()->second;
        for (const auto &[k, v] : a) {
            BigRat q = v / denom;
            if (!q.is_zero()) res[k] = std::move(q);
        }
    } else if (tree.op == "multiply") {
        for (const auto &[ka, x] : a) {
            for (const auto &[kb, y] : b) {
                std::pair<int, int> key{ka.first + kb.first, ka.second + kb.second};
                res[key] = res[key] + (x * y);
            }
        }
    } else if (tree.op == "add") {
        res = std::move(a);
        for (const auto &[k, v] : b) res[k] = res[k] + v;
    } else if (tree.op == "subtract") {
        res = std::move(a);
        for (const auto &[k, v] : b) res[k] = res[k] - v;
    } else {
        throw RejectionError("Unsupported polynomial op");
    }
    for (auto it = res.begin(); it != res.end();) {
        if (it->second.is_zero()) {
            it = res.erase(it);
        } else {
            ++it;
        }
    }
    return res;
}

Poly teacher_graph_expected_coefficients(const std::string &operation) {
    if (operation == "amount_lost") {
        return {{{1, 1}, BigRat(1, 100)}};
    }
    if (operation == "remaining") {
        return {{{1, 0}, BigRat(1)}, {{1, 1}, BigRat(-1, 100)}};
    }
    if (operation == "increased_final") {
        return {{{1, 0}, BigRat(1)}, {{1, 1}, BigRat(1, 100)}};
    }
    throw std::invalid_argument("Unsupported teacher graph operation: " + operation);
}

std::pair<std::string, BigRat> teacher_graph_execute_cpp(const json &graph, const json &bindings,
                                                         json *trace_out) {
    if (!graph.is_object() || graph.value("schema", "") != TEACHER_GRAPH_SCHEMA ||
        !graph.contains("nodes") || !graph["nodes"].is_array() ||
        !graph.contains("output") || !graph["output"].is_number_integer()) {
        throw std::invalid_argument("Unsupported or incomplete numerical graph");
    }
    const auto &nodes = graph.at("nodes");
    if (nodes.empty() || nodes.size() > 32 ||
        graph.at("output").get<int>() != static_cast<int>(nodes.size()) - 1) {
        throw std::invalid_argument("Unsupported or incomplete numerical graph");
    }
    auto parse_binding_rat = [&](const char *key) -> BigRat {
        const auto &v = bindings.at(key);
        if (v.is_string()) return BigRat::parse(v.get<std::string>());
        if (v.is_number_integer()) return BigRat(v.get<int64_t>());
        if (v.is_number_unsigned()) return BigRat::parse(std::to_string(v.get<uint64_t>()));
        if (v.is_number_float()) return BigRat::parse(v.dump());
        throw std::invalid_argument(std::string("Unsupported binding type for ") + key);
    };
    bool uses_base = false, uses_rate = false;
    for (const auto &node : nodes) {
        std::string op = node.at("op").get<std::string>();
        if (op == "base") uses_base = true;
        if (op == "rate") uses_rate = true;
    }
    BigRat base_v = (uses_base || bindings.contains("base")) ? parse_binding_rat("base") : BigRat(0);
    BigRat rate_v = (uses_rate || bindings.contains("rate")) ? parse_binding_rat("rate") : BigRat(0);
    std::string unit;
    if (bindings.contains("unit") && bindings["unit"].is_string()) {
        unit = bindings["unit"].get<std::string>();
    }

    // Validate all nodes and build native arena nodes simultaneously
    std::vector<anpm_node> arena_nodes;
    arena_nodes.reserve(nodes.size());
    constexpr uint32_t NO_NODE = std::numeric_limits<uint32_t>::max();

    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        std::string op = node.at("op").get<std::string>();
        const auto &refs = node.at("inputs");
        if (!refs.is_array()) throw std::invalid_argument("Invalid operand edge");
        if (op == "add" || op == "subtract" || op == "multiply" || op == "divide") {
            if (refs.size() != 2) throw std::invalid_argument("Invalid operand edge");
            int a = -1, b = -1;
            if (!refs[0].is_number_integer() || !refs[1].is_number_integer() ||
                refs[0].is_boolean() || refs[1].is_boolean()) {
                throw std::invalid_argument("Invalid operand edge");
            }
            a = refs[0].get<int>();
            b = refs[1].get<int>();
            if (a < 0 || b < 0 || static_cast<size_t>(a) >= i || static_cast<size_t>(b) >= i) {
                throw std::invalid_argument("Invalid operand edge");
            }
            uint32_t aop = (op == "add")        ? ANPM_ADD
                           : (op == "subtract") ? ANPM_SUB
                           : (op == "multiply") ? ANPM_MUL
                                                : ANPM_DIV;
            arena_nodes.push_back({aop, static_cast<uint32_t>(a), static_cast<uint32_t>(b)});
        } else if (refs.empty()) {
            if (op == "base") {
                arena_nodes.push_back({ANPM_BASE, NO_NODE, NO_NODE});
            } else if (op == "rate") {
                arena_nodes.push_back({ANPM_RATE, NO_NODE, NO_NODE});
            } else if (op == "constant") {
                std::string cv = node.value("value", "");
                if (cv == "1") {
                    arena_nodes.push_back({ANPM_ONE, NO_NODE, NO_NODE});
                } else if (cv == "100") {
                    arena_nodes.push_back({ANPM_HUNDRED, NO_NODE, NO_NODE});
                } else {
                    throw std::invalid_argument("Unsupported arithmetic node");
                }
            } else {
                throw std::invalid_argument("Unsupported arithmetic node");
            }
        } else {
            throw std::invalid_argument("Unsupported arithmetic node");
        }
    }

    // Attempt native libanpm_arena.so evaluation first when operands fit in int64_t
    std::vector<BigRat> values(nodes.size());
    bool computed_native = false;
    if (base_v.fits_i64() && rate_v.fits_i64()) {
        anpm_arena *arena = anpm_arena_create();
        if (arena) {
            uint32_t handle = 0;
            if (anpm_arena_add(arena, arena_nodes.data(),
                               static_cast<uint32_t>(arena_nodes.size()), &handle) == ANPM_OK) {
                anpm_plan *plan = nullptr;
                if (anpm_plan_create(arena, &handle, 1, nullptr, 0, &plan) == ANPM_OK && plan) {
                    anpm_binding bind{
                        {base_v.num.to_i64(), base_v.den.to_i64()},
                        {rate_v.num.to_i64(), rate_v.den.to_i64()},
                        2u,
                    };
                    std::vector<anpm_trace> events(nodes.size());
                    uint32_t count = 0, ops = 0;
                    int st = anpm_plan_run(plan, &bind, events.data(),
                                           static_cast<uint32_t>(events.size()), &count, &ops);
                    if (st == ANPM_OK && count == nodes.size()) {
                        for (uint32_t k = 0; k < count; ++k) {
                            values[events[k].node] =
                                BigRat(BigInt(events[k].value.num), BigInt(events[k].value.den));
                        }
                        computed_native = true;
                    }
                    anpm_plan_destroy(plan);
                }
            }
            anpm_arena_destroy(arena);
        }
    }

    // Arbitrary-precision exact BigRat fallback (also handles division by zero cleanly)
    if (!computed_native) {
        for (size_t i = 0; i < nodes.size(); ++i) {
            const auto &node = nodes[i];
            std::string op = node.at("op").get<std::string>();
            if (op == "add" || op == "subtract" || op == "multiply" || op == "divide") {
                size_t a = node.at("inputs")[0].get<size_t>();
                size_t b = node.at("inputs")[1].get<size_t>();
                if (op == "add") values[i] = values[a] + values[b];
                else if (op == "subtract") values[i] = values[a] - values[b];
                else if (op == "multiply") values[i] = values[a] * values[b];
                else values[i] = values[a] / values[b];
            } else if (op == "base") {
                values[i] = base_v;
            } else if (op == "rate") {
                values[i] = rate_v;
            } else {
                values[i] = BigRat::parse(node.at("value").get<std::string>());
            }
        }
    }

    static const std::unordered_map<std::string, std::string> kSigns = {
        {"add", "+"}, {"subtract", "\xe2\x88\x92"}, {"multiply", "\xc3\x97"}, {"divide", "/"}
    };
    std::vector<std::string> expressions(nodes.size());
    if (trace_out) *trace_out = json::array();
    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        std::string op = node.at("op").get<std::string>();
        const auto &refs = node.at("inputs");
        if (kSigns.count(op)) {
            size_t a = refs[0].get<size_t>();
            size_t b = refs[1].get<size_t>();
            expressions[i] = "(" + expressions[a] + " " + kSigns.at(op) + " " + expressions[b] + ")";
        } else {
            expressions[i] = values[i].display();
        }
        if (trace_out) {
            json in_vals = json::array();
            for (const auto &r : refs) in_vals.push_back(values[r.get<size_t>()].display());
            trace_out->push_back(json{
                {"op", "node_" + std::to_string(i) + "_" + op},
                {"details",
                 {{"node", i},
                  {"operation", op},
                  {"operand_nodes", refs},
                  {"input_value", std::move(in_vals)},
                  {"output_value", values[i].display()},
                  {"source", "compiled Inkling equation"}}},
            });
        }
    }

    std::string amount = values.back().display();
    std::string answer =
        amount + (unit.empty() ? "" : (" " + unit)) + ". " + expressions.back() + " = " + amount + ".";
    return {std::move(answer), values.back()};
}

std::pair<json, json> teacher_graph_compile_cpp(const json &teacher, const json &bindings,
                                                json *trace_out) {
    if (teacher.value("route", "") != "inkling" || teacher.value("finish_reason", "") != "eos" ||
        teacher.value("prompt_rows", 0) <= 0) {
        throw RejectionError("A completed Inkling forward pass is required");
    }
    std::string teacher_answer = teacher.at("answer").get<std::string>();
    std::vector<std::string> lines;
    {
        std::string trimmed = trim_ws(teacher_answer);
        size_t pos = 0;
        while (pos <= trimmed.size()) {
            size_t nl = trimmed.find('\n', pos);
            std::string_view raw =
                (nl == std::string::npos) ? std::string_view(trimmed).substr(pos)
                                          : std::string_view(trimmed).substr(pos, nl - pos);
            std::string line = rstrip_chars(trim_ws(raw), ".");
            if (!line.empty()) lines.push_back(std::move(line));
            if (nl == std::string::npos) break;
            pos = nl + 1;
        }
    }
    if (lines.size() != 2 || lines[1].size() > 256) {
        throw RejectionError("Expected a result with units and one short numerical equation");
    }
    size_t eq = lines[1].find('=');
    if (eq == std::string::npos || lines[1].find('=', eq + 1) != std::string::npos) {
        throw RejectionError("Expected a result with units and one short numerical equation");
    }
    std::string source = lines[1].substr(0, eq);
    std::string result = trim_ws(std::string_view(lines[1]).substr(eq + 1));
    BigRat expected = pct_oracle_cpp(bindings);
    std::string want_unit = bindings.at("unit").get<std::string>();

    std::array<std::string_view, 2> parts = {lines[0], result};
    for (size_t i = 0; i < 2; ++i) {
        std::string n_s, u_s;
        if (!match_num_and_opt_unit(parts[i], n_s, u_s, 20, 16) ||
            BigRat::parse(n_s) != expected ||
            (i == 0 && (!want_unit.empty()) != (!u_s.empty())) ||
            (!u_s.empty() && u_s != want_unit)) {
            throw RejectionError("Teacher output disagrees with the numerical or unit contract");
        }
    }

    std::string expression = replace_all(source, "\xc3\x97", "*");
    expression = replace_all(expression, "\xc3\xb7", "/");
    expression = replace_all(expression, "\xe2\x88\x92", "-");
    expression = trim_ws(expression);

    auto root = StrictBinParser(expression).parse_all();
    if (root->ast_walk_nodes > 32) {
        throw RejectionError("Teacher expression exceeds the proof budget");
    }
    Poly target = teacher_graph_expected_coefficients(bindings.at("operation").get<std::string>());
    auto alts = ast_alternatives(*root, bindings);
    std::shared_ptr<const SymTree> chosen;
    for (const auto &tree : alts) {
        try {
            if (teacher_graph_polynomial(*tree) == target) {
                chosen = tree;
                break;
            }
        } catch (const RejectionError &) {
            continue;
        } catch (const std::domain_error &) {
            continue;
        }
    }
    if (!chosen) {
        throw RejectionError(
            "No argument assignment proves this operation for varying base and rate");
    }
    json graph = pack_sym_tree(*chosen);
    auto [_, val] = teacher_graph_execute_cpp(graph, bindings, trace_out);
    if (val != expected) {
        throw RejectionError("Compiled graph failed the original arithmetic check");
    }
    json evidence = {
        {"teacher_request_id", teacher.at("id")},
        {"teacher_finish", "eos"},
        {"validated_at_utc", iso_utc_now()},
        {"teacher_answer_sha256", sha256_hex(teacher_answer)},
        {"teacher_equation", lines[1]},
        {"teacher_bindings", bindings},
        {"source", "visible teacher equation"},
        {"lifting", "Matched literals to input roles and normalized rate factors"},
        {"proof", "Exact polynomial identity in base and rate, with constant nonzero divisors"},
        {"request_check", "passed"},
    };
    return {std::move(graph), std::move(evidence)};
}

} // namespace anpm::domains

/* ============================================================================
 * C ABI Exports
 * ============================================================================ */

using namespace anpm::domains;

extern "C" {

int anpm_pct_has_rate_mention(const char *prompt) {
    clear_error();
    if (!prompt) {
        set_error("Null prompt");
        return -1;
    }
    return pct_has_rate_mention_cpp(prompt) ? 1 : 0;
}

int anpm_pct_bind_part(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto b = pct_bind_part_cpp(prompt);
        if (!b) return 0;
        *json_out = dup_string(b->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_pct_bind(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto b = pct_bind_cpp(prompt);
        if (!b) return 0;
        *json_out = dup_string(b->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_pct_contract(const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!skill_json || !json_out) throw std::invalid_argument("Null argument");
        *json_out = dup_string(pct_contract_cpp(json::parse(skill_json)).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_pct_compose(const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!skill_json || !json_out) throw std::invalid_argument("Null argument");
        *json_out = dup_string(json(pct_compose_cpp(json::parse(skill_json))).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_pct_execute(const char *program_json, const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!program_json || !skill_json || !json_out) throw std::invalid_argument("Null argument");
        auto program = json::parse(program_json).get<std::vector<std::string>>();
        json bindings = json::parse(skill_json);
        json trace;
        auto [answer, val] = pct_execute_cpp(program, bindings, &trace);
        json out = {
            {"answer", answer},
            {"value", val.display()},
            {"numerator", val.num.to_string()},
            {"denominator", val.den.to_string()},
            {"trace", std::move(trace)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_pct_validate(const char *candidate_json, const char *skill_json,
                      const char *ordinary_json, char **evidence_json_out) {
    clear_error();
    if (evidence_json_out) *evidence_json_out = nullptr;
    try {
        if (!candidate_json || !skill_json || !ordinary_json || !evidence_json_out)
            throw std::invalid_argument("Null argument");
        auto program = json::parse(candidate_json).get<std::vector<std::string>>();
        json bindings = json::parse(skill_json);
        json teacher = json::parse(ordinary_json);

        if (teacher.value("route", "") != "inkling" || teacher.value("finish_reason", "") != "eos" ||
            teacher.value("prompt_rows", 0) <= 0) {
            throw RejectionError("Expected a completed ordinary Inkling response");
        }
        std::string teacher_answer = teacher.at("answer").get<std::string>();
        pct_checked_teacher(teacher_answer, bindings);
        if (pct_execute_cpp(program, bindings, nullptr).second != pct_oracle_cpp(bindings)) {
            throw RejectionError("Candidate differs from percentage oracle");
        }
        static constexpr std::array<std::pair<const char *, const char *>, 4> kChecks = {{
            {"80", "25"}, {"312.5", "4.8"}, {"17", "0"}, {"9", "100"}
        }};
        json checks = json::array();
        for (const auto &[b, r] : kChecks) {
            json alt = bindings;
            alt["base"] = b;
            alt["rate"] = r;
            BigRat expected = pct_oracle_cpp(alt);
            if (pct_execute_cpp(program, alt, nullptr).second != expected) {
                throw RejectionError("Candidate failed changed-input checks");
            }
            checks.push_back(json{
                {"base", b},
                {"rate", r},
                {"unit", bindings.at("unit")},
                {"expected", expected.display()},
            });
        }
        json evidence = {
            {"teacher_request_id", teacher.at("id")},
            {"teacher_finish", "eos"},
            {"validated_at_utc", iso_utc_now()},
            {"teacher_answer_sha256", sha256_hex(teacher_answer)},
            {"oracle", "exact Decimal multiplier by requested quantity"},
            {"request_check", "passed"},
            {"changed_inputs", std::move(checks)},
        };
        *evidence_json_out = dup_string(evidence.dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_graph_compile(const char *ordinary_json, const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!ordinary_json || !skill_json || !json_out) throw std::invalid_argument("Null argument");
        json teacher = json::parse(ordinary_json);
        json bindings = json::parse(skill_json);
        json trace;
        auto [graph, evidence] = teacher_graph_compile_cpp(teacher, bindings, &trace);
        json program = json::array();
        for (const auto &n : graph.at("nodes")) program.push_back(n.at("op"));
        json out = {
            {"graph", std::move(graph)},
            {"evidence", std::move(evidence)},
            {"program", std::move(program)},
            {"trace", std::move(trace)},
        };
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

int anpm_teacher_graph_execute(const char *graph_json, const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!graph_json || !skill_json || !json_out) throw std::invalid_argument("Null argument");
        json graph = json::parse(graph_json);
        json bindings = json::parse(skill_json);
        json trace;
        auto [answer, val] = teacher_graph_execute_cpp(graph, bindings, &trace);
        json out = {
            {"answer", answer},
            {"value", val.display()},
            {"numerator", val.num.to_string()},
            {"denominator", val.den.to_string()},
            {"trace", std::move(trace)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
