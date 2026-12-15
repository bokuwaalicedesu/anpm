#include "domains_core_internal.hpp"

#include <fcntl.h>
#include <mutex>
#include <numeric>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

namespace anpm::domains {

namespace {

/* ============================================================================
 * 5A. Missing Slot Clarification (port of scripts/moc_missing_slot.py)
 * ============================================================================ */

constexpr const char *MISSING_SLOT_FORMAT = "named-slot-clarification.v1";

struct MissingSlotParts {
    std::string frame;
    std::string marker;
    std::string raw_marker;
};

bool is_valid_missing_slot_field(std::string_view s) {
    // [a-z]+(?: [a-z]+){0,3}
    if (s.empty()) return false;
    size_t words = 0;
    size_t i = 0;
    while (i < s.size()) {
        size_t start = i;
        while (i < s.size() && s[i] >= 'a' && s[i] <= 'z') ++i;
        if (i == start) return false;
        ++words;
        if (words > 4) return false;
        if (i < s.size()) {
            if (s[i] != ' ') return false;
            ++i;
            if (i == s.size()) return false;
        }
    }
    return words >= 1;
}

std::string normalize_marker_words(std::string_view s) {
    std::string lower = trim_ws(ascii_tolower(s));
    std::string out;
    bool in_sep = true;
    for (char c : lower) {
        if (c == ' ' || c == '_' || c == '-') {
            if (!in_sep) {
                out.push_back(' ');
                in_sep = true;
            }
        } else {
            out.push_back(c);
            in_sep = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

std::optional<MissingSlotParts> missing_slot_parts_cpp(std::string_view prompt) {
    if (decode_utf8(prompt).size() > 1200) return std::nullopt;
    size_t open_cnt = 0, close_cnt = 0;
    size_t open_pos = std::string_view::npos, close_pos = std::string_view::npos;
    for (size_t i = 0; i < prompt.size(); ++i) {
        if (prompt[i] == '[') {
            ++open_cnt;
            open_pos = i;
        } else if (prompt[i] == ']') {
            ++close_cnt;
            close_pos = i;
        }
    }
    if (open_cnt != 1 || close_cnt != 1 || close_pos <= open_pos + 1) return std::nullopt;
    std::string_view inner = prompt.substr(open_pos + 1, close_pos - open_pos - 1);
    if (inner.size() > 40 || !is_ascii_alpha(inner[0])) return std::nullopt;
    for (size_t i = 1; i < inner.size(); ++i) {
        char c = inner[i];
        if (!(is_ascii_alpha(c) || c == ' ' || c == '_' || c == '-')) return std::nullopt;
    }
    std::string raw = std::string(prompt.substr(0, open_pos)) + " [ ] " +
                      std::string(prompt.substr(close_pos + 1));
    std::string frame = collapse_ws(ascii_tolower(raw));
    std::string marker = normalize_marker_words(inner);
    std::string raw_marker(prompt.substr(open_pos, close_pos - open_pos + 1));
    return MissingSlotParts{std::move(frame), std::move(marker), std::move(raw_marker)};
}

json missing_slot_contract_cpp(std::string_view frame) {
    return json{
        {"domain", "clarification"},
        {"operation", "ask_for_named_input"},
        {"policy", MISSING_SLOT_FORMAT},
        {"frame", sha256_hex(frame)},
    };
}

/* ============================================================================
 * 5B. Checked Clarification Pathways (port of scripts/moc_clarification.py)
 * ============================================================================ */

constexpr const char *CLARIFICATION_POLICY = "checked-clarification-v1";
constexpr const char *CLARIFICATION_SCHEMA = "anpm.clarification-dag.v1";

struct ClarifAction {
    const char *guard;
    const char *action;
    const char *expected_teacher;
};

const std::unordered_map<std::string, ClarifAction> &clarif_actions() {
    static const std::unordered_map<std::string, ClarifAction> kMap = {
        {"percentage_missing_base",
         {"missing_percentage_inputs", "ask_change_inputs",
          "Please provide the starting value and tell me which result you want."}},
        {"oven_missing_image",
         {"absent_oven_image", "ask_oven_image", "Please attach the oven image."}},
        {"oven_unreadable_setting",
         {"unreadable_oven_setting", "ask_legible_setting",
          "Please provide a clearer oven image or type the displayed setting and unit."}},
    };
    return kMap;
}

json clarif_contract_cpp(const std::string &reason) {
    return json{
        {"domain", "clarification"},
        {"operation", reason},
        {"policy", CLARIFICATION_POLICY},
        {"schema", CLARIFICATION_SCHEMA},
    };
}

json clarif_graph_for(const std::string &reason) {
    std::string guard, action;
    if (reason == "missing_equal_event_count") {
        guard = "distinct_daily_increments";
        action = "ask_daily_event_count";
    } else {
        const auto &a = clarif_actions().at(reason);
        guard = a.guard;
        action = a.action;
    }
    return json{
        {"schema", CLARIFICATION_SCHEMA},
        {"output", 1},
        {"nodes",
         json::array({
             json{{"op", guard}, {"inputs", json::array()}},
             json{{"op", action}, {"inputs", json::array({0})}},
         })},
    };
}

std::string clarif_render(const std::string &action, const json &value) {
    if (action == "ask_daily_event_count") {
        const auto &counts = value.at("possible_event_counts");
        int64_t d1 = counts.at(0).get<int64_t>();
        int64_t d2 = counts.at(1).get<int64_t>();
        int64_t gap = value.at("final").get<int64_t>() - value.at("initial").get<int64_t>();
        std::string unit = value.at("unit").get<std::string>();
        return "How many daily additions occur between the two totals? At " + std::to_string(d1) +
               " additions the rate would be " + std::to_string(gap / d1) + " " + unit +
               " per day; at " + std::to_string(d2) + ", it would be " + std::to_string(gap / d2) +
               ". Using today's date through the next stated month-end gives no whole-number daily rate.";
    }
    std::string val_s = value.get<std::string>();
    if (action == "ask_change_inputs") {
        return "What was the starting value before the " + val_s +
               "% change, and do you want the amount changed or the new total? For a new total, was it an increase or a decrease?";
    }
    std::string scale;
    if (val_s == "F") scale = "Fahrenheit";
    else if (val_s == "C") scale = "Celsius";
    else throw std::invalid_argument("Unknown temperature scale for clarification");
    if (action == "ask_oven_image") {
        return "Please attach an image of the oven display so I can give the setting in " + scale + ".";
    }
    if (action == "ask_legible_setting") {
        return "I couldn\xe2\x80\x99t read the labelled setting. Please provide a clearer image or type the value and unit for conversion to " +
               scale + ".";
    }
    throw std::invalid_argument("Unknown clarification action: " + action);
}

/* Backtracking matcher helpers for clarification patterns */
using Pos = std::vector<size_t>;
void dedup(Pos &v) {
    if (v.size() <= 1) return;
    std::sort(v.begin(), v.end());
    v.erase(std::unique(v.begin(), v.end()), v.end());
}
Pos p_lit(std::string_view s, const Pos &in, std::string_view lit) {
    Pos out;
    for (size_t p : in)
        if (p + lit.size() <= s.size() && s.substr(p, lit.size()) == lit) out.push_back(p + lit.size());
    return out;
}
Pos p_any(std::string_view s, const Pos &in, const std::vector<std::string_view> &alts) {
    Pos out;
    for (size_t p : in)
        for (auto a : alts)
            if (p + a.size() <= s.size() && s.substr(p, a.size()) == a) out.push_back(p + a.size());
    dedup(out);
    return out;
}
Pos p_opt_any(std::string_view s, const Pos &in, const std::vector<std::string_view> &alts) {
    Pos out = in;
    for (size_t p : in)
        for (auto a : alts)
            if (p + a.size() <= s.size() && s.substr(p, a.size()) == a) out.push_back(p + a.size());
    dedup(out);
    return out;
}
Pos p_union(Pos a, const Pos &b) {
    a.insert(a.end(), b.begin(), b.end());
    dedup(a);
    return a;
}

Pos m_absent_image(std::string_view s, const Pos &in) {
    auto p = p_opt_any(s, in, {"the ", "a ", "an ", "any ", "your "});
    // (?:(?:required|attached|oven|display) )*
    static const std::vector<std::string_view> kAdj = {"required ", "attached ", "oven ", "display "};
    for (;;) {
        auto nxt = p_union(p, p_any(s, p, kAdj));
        if (nxt == p) break;
        p = std::move(nxt);
    }
    p = p_any(s, p,
              {"png image", "png", "image", "photograph", "photo", "picture", "attachment",
               "oven display/png"});
    // (?: of (?:the |your )?oven(?: display| dial)?)?
    auto tail = p_lit(s, p_opt_any(s, p_lit(s, p, " of "), {"the ", "your "}), "oven");
    tail = p_opt_any(s, tail, {" display", " dial"});
    return p_union(p, tail);
}

Pos m_absent_setting(std::string_view s, const Pos &in) {
    auto p = p_opt_any(s, in, {"the ", "its "});
    p = p_opt_any(s, p, {"oven's ", "oven "});
    p = p_any(s, p, {"setting", "temperature", "reading"});
    auto deg = p_opt_any(s, p_lit(s, p, " in "), {"degrees ", "degree "});
    auto tail = p_any(s, deg, {"fahrenheit", "celsius", "\xc2\xb0" "f", "\xc2\xb0" "c"});
    return p_union(p, tail);
}

Pos m_absent_unresolved(std::string_view s, const Pos &in) {
    auto p = p_any(s, in, {"cannot", "can't", "could not", "couldn't"});
    p = p_lit(s, p, " be ");
    return p_any(s, p, {"read", "determined", "identified", "given"});
}

Pos m_absent_clause(std::string_view s, const Pos &in) {
    static const std::vector<std::string_view> kSup = {"provided", "supplied", "attached", "uploaded"};
    // 1. no IMAGE (?:(?:is|was|has been) )?(?:provided|supplied|attached|uploaded)
    auto p1 = m_absent_image(s, p_lit(s, in, "no "));
    p1 = p_lit(s, p1, " ");
    p1 = p_opt_any(s, p1, {"is ", "was ", "has been "});
    p1 = p_any(s, p1, kSup);

    // 2. IMAGE (?:is|was) (?:missing|absent|not (?:provided|supplied|attached|uploaded))
    auto p2 = p_any(s, m_absent_image(s, in), {" is ", " was "});
    auto p2a = p_any(s, p2, {"missing", "absent"});
    auto p2b = p_any(s, p_lit(s, p2, "not "), kSup);

    // 3. IMAGE (?:wasn't|hasn't been|isn't) (?:provided|supplied|attached|uploaded)
    auto p3 = p_any(s, m_absent_image(s, in), {" wasn't ", " hasn't been ", " isn't "});
    p3 = p_any(s, p3, kSup);

    return p_union(p_union(p1, p_union(p2a, p2b)), p3);
}

bool match_absent_sentence(std::string_view s) {
    Pos start = {0};
    // Optional "missing information:\s*"
    Pos after_hdr = start;
    if (s.starts_with("missing information:")) {
        size_t q = 20;
        while (q < s.size() && is_ascii_space(s[q])) ++q;
        after_hdr.push_back(q);
    }
    // Branch 1: ABSENT (?:,? so SETTING UNRESOLVED)?
    auto b1 = m_absent_clause(s, after_hdr);
    auto b1_ext = p_any(s, b1, {", so ", " so "});
    b1_ext = m_absent_unresolved(s, p_lit(s, m_absent_setting(s, b1_ext), " "));
    b1 = p_union(b1, b1_ext);

    // Branch 2: SETTING UNRESOLVED (?:because|since) ABSENT
    auto b2 = m_absent_unresolved(s, p_lit(s, m_absent_setting(s, after_hdr), " "));
    b2 = m_absent_clause(s, p_any(s, b2, {" because ", " since "}));

    // Branch 3: (?:please |could you |can you )?(?:attach|upload|provide|send) IMAGE
    auto b3 = p_opt_any(s, after_hdr, {"please ", "could you ", "can you "});
    b3 = p_any(s, b3, {"attach ", "upload ", "provide ", "send "});
    b3 = m_absent_image(s, b3);

    auto all = p_union(p_union(b1, b2), b3);
    return std::find(all.begin(), all.end(), s.size()) != all.end();
}

bool clarif_absent_image_reply_cpp(std::string_view answer) {
    std::string normalized = collapse_ws(normalize_unicode_apostrophe(ascii_tolower(answer)));
    if (normalized.empty() || decode_utf8(normalized).size() > 360) return false;
    std::string stripped = rstrip_chars(normalized, ".!?");
    // Split on [.!?]\s+
    std::vector<std::string> sentences;
    size_t start = 0;
    for (size_t i = 0; i < stripped.size();) {
        if ((stripped[i] == '.' || stripped[i] == '!' || stripped[i] == '?') &&
            i + 1 < stripped.size() && is_ascii_space(stripped[i + 1])) {
            sentences.push_back(stripped.substr(start, i - start));
            size_t j = i + 1;
            while (j < stripped.size() && is_ascii_space(stripped[j])) ++j;
            start = j;
            i = j;
        } else {
            ++i;
        }
    }
    sentences.push_back(stripped.substr(start));
    if (sentences.empty() || sentences.size() > 2) return false;
    for (const auto &sent : sentences) {
        if (!match_absent_sentence(sent)) return false;
    }
    return true;
}

std::optional<json> clarif_percentage_obs_cpp(std::string_view prompt) {
    std::string text = collapse_ws(normalize_unicode_apostrophe(ascii_tolower(prompt)));
    // (?:a|the) (?:rate|amount|quantity|value) (?:has changed|changed) by
    // (?P<rate>\d{1,3}(?:\.\d{1,4})?)\s*(?:percent|per cent|%)\s*[.?!,;]\s*
    // (?:how much(?: is that)?|what(?: is|'s) the result)\??
    std::string_view sv = text;
    size_t p = 0;
    if (sv.starts_with("a ")) p = 2;
    else if (sv.starts_with("the ")) p = 4;
    else return std::nullopt;

    bool noun_ok = false;
    for (std::string_view n : {"rate ", "amount ", "quantity ", "value "}) {
        if (sv.substr(p).starts_with(n)) {
            p += n.size();
            noun_ok = true;
            break;
        }
    }
    if (!noun_ok) return std::nullopt;
    if (sv.substr(p).starts_with("has changed by ")) p += 15;
    else if (sv.substr(p).starts_with("changed by ")) p += 11;
    else return std::nullopt;

    // rate = \d{1,3}(?:\.\d{1,4})?
    size_t rstart = p;
    size_t id = 0;
    while (p < sv.size() && is_ascii_digit(sv[p]) && id < 3) {
        ++p;
        ++id;
    }
    if (id == 0 || (p < sv.size() && is_ascii_digit(sv[p]))) return std::nullopt;
    if (p < sv.size() && sv[p] == '.') {
        ++p;
        size_t fd = 0;
        while (p < sv.size() && is_ascii_digit(sv[p]) && fd < 4) {
            ++p;
            ++fd;
        }
        if (fd == 0 || (p < sv.size() && is_ascii_digit(sv[p]))) return std::nullopt;
    }
    std::string rate(sv.substr(rstart, p - rstart));

    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    if (sv.substr(p).starts_with("percent")) p += 7;
    else if (sv.substr(p).starts_with("per cent")) p += 8;
    else if (p < sv.size() && sv[p] == '%') p += 1;
    else return std::nullopt;

    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    if (p >= sv.size() || (sv[p] != '.' && sv[p] != '?' && sv[p] != '!' && sv[p] != ',' && sv[p] != ';'))
        return std::nullopt;
    ++p;
    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    std::string_view rem = sv.substr(p);
    if (!rem.empty() && rem.back() == '?') rem.remove_suffix(1);
    if (rem != "how much" && rem != "how much is that" &&
        rem != "what is the result" && rem != "what's the result") {
        return std::nullopt;
    }
    BigRat rv = BigRat::parse(rate);
    if (!(rv > BigRat(0) && rv < BigRat(100))) return std::nullopt;
    return json{
        {"reason", "percentage_missing_base"},
        {"value", rate},
        {"contract", clarif_contract_cpp("percentage_missing_base")},
    };
}

bool match_unreadable_fragment(std::string_view fragment) {
    // [a-z]{1,3}
    if (fragment.size() >= 1 && fragment.size() <= 3 &&
        std::all_of(fragment.begin(), fragment.end(),
                    [](char c) { return c >= 'a' && c <= 'z'; })) {
        return true;
    }
    // [-?.#*–—]+
    {
        auto cps = decode_utf8(fragment);
        if (!cps.empty() && std::all_of(cps.begin(), cps.end(), [](const Utf8Cp &u) {
                return u.cp == '-' || u.cp == '?' || u.cp == '.' || u.cp == '#' || u.cp == '*' ||
                       u.cp == 0x2013 || u.cp == 0x2014;
            })) {
            return true;
        }
    }
    // ([a-z])\1?(?:\s+\1{1,2}){1,2}
    auto toks = split_ws(fragment);
    if (toks.size() >= 2 && toks.size() <= 3 && !toks[0].empty()) {
        char ch = toks[0][0];
        if (ch >= 'a' && ch <= 'z') {
            bool ok = true;
            for (const auto &t : toks) {
                if (t.empty() || t.size() > 2 ||
                    !std::all_of(t.begin(), t.end(), [&](char c) { return c == ch; })) {
                    ok = false;
                    break;
                }
            }
            if (ok) return true;
        }
    }
    return false;
}

std::optional<json> clarif_oven_obs_cpp(std::string_view target, const char *image_or_null,
                                        const json *lines_or_null) {
    if (target != "F" && target != "C") return std::nullopt;
    if (!image_or_null) {
        return json{
            {"reason", "oven_missing_image"},
            {"value", std::string(target)},
            {"contract", clarif_contract_cpp("oven_missing_image")},
        };
    }
    if (!lines_or_null || !lines_or_null->is_array() || lines_or_null->empty()) {
        return std::nullopt;
    }
    struct OcrLine {
        std::string text;
        double left, right, top, bottom, middle;
    };
    std::vector<OcrLine> lines;
    for (const auto &item : *lines_or_null) {
        double l = item.at("left").get<double>();
        double r = item.at("right").get<double>();
        double t = item.at("top").get<double>();
        double b = item.at("bottom").get<double>();
        double m = item.contains("middle") ? item.at("middle").get<double>() : (l + r) / 2.0;
        lines.push_back({item.at("text").get<std::string>(), l, r, t, b, m});
    }
    bool has_oven = false;
    for (const auto &ln : lines) {
        std::string lo = ascii_tolower(ln.text);
        for (size_t i = 0; i + 4 <= lo.size(); ++i) {
            if ((i == 0 || !is_ascii_word(lo[i - 1])) && lo.substr(i, 4) == "oven" &&
                (i + 4 == lo.size() || !is_ascii_word(lo[i + 4]))) {
                has_oven = true;
                break;
            }
        }
        if (has_oven) break;
    }
    if (!has_oven) return std::nullopt;

    std::vector<size_t> captions;
    for (size_t i = 0; i < lines.size(); ++i) {
        if (trim_ws(ascii_tolower(lines[i].text)) == "set temperature") captions.push_back(i);
    }
    if (captions.size() != 1) return std::nullopt;
    const auto &header = lines[captions[0]];

    std::vector<std::string> values;
    for (const auto &ln : lines) {
        if (ln.top >= header.bottom) {
            for (char c : ln.text) {
                if (is_ascii_digit(c)) return std::nullopt;
            }
            if (header.left <= ln.middle && ln.middle <= header.right) {
                values.push_back(ln.text);
            }
        }
    }
    if (values.size() > 1) return std::nullopt;
    if (values.size() == 1) {
        static const std::unordered_set<std::string> kModes = {
            "on", "off", "hi", "lo", "low", "eco", "c", "f", "hot", "min", "max", "med",
            "fan", "gas", "air"
        };
        std::string fragment = trim_ws(ascii_tolower(values[0]));
        for (const auto &tok : split_ws(fragment)) {
            if (kModes.count(tok)) return std::nullopt;
        }
        if (!match_unreadable_fragment(fragment)) return std::nullopt;
    }
    return json{
        {"reason", "oven_unreadable_setting"},
        {"value", std::string(target)},
        {"contract", clarif_contract_cpp("oven_unreadable_setting")},
    };
}

/* ============================================================================
 * 5C. Numeric Dendrite Ports, Scheduler, Arena Execution & Numeric Desktop
 *     (ports of moc_dendrite_numeric.py, moc_native_arena.py, moc_numeric_desktop.py)
 * ============================================================================ */

constexpr std::string_view EXPR_LINK_PREFIX = "expr.v1.";

struct LinkRec {
    std::string parent;
    std::string target;
    std::string role;
    std::string input_type;
    std::string output_type;
    bool operator==(const LinkRec &) const = default;
    bool operator<(const LinkRec &o) const {
        return std::tie(parent, target, role, input_type, output_type) <
               std::tie(o.parent, o.target, o.role, o.input_type, o.output_type);
    }
};

struct PortInfo {
    std::string shape_hash;
    std::set<std::string> roles;
    std::string kind;
    std::set<int> ancestors;
    int work = 0;
};

std::string numeric_family(const json &c) {
    std::string domain = c.value("domain", "");
    std::string op = c.value("operation", "");
    const auto &args = c.contains("arguments") ? c["arguments"] : json();
    if (domain == "percentage_change" &&
        (op == "remaining" || op == "increased_final" || op == "amount_lost") &&
        args == json::array({"base quantity", "percent rate", "unit"})) {
        return "quantity";
    }
    if (domain == "purchase_adjustment" && (op == "discount" || op == "flat_fee") &&
        args == json::array({"amount", op == "discount" ? "percentage" : "fee"})) {
        return "USD";
    }
    throw std::invalid_argument("No numeric port types declared for this contract");
}

std::string numeric_semantic_leaf(const std::string &op, const json &c) {
    if (op == "base") return "base";
    std::string domain = c.value("domain", "");
    if (domain == "purchase_adjustment" && op == "parameter") {
        return (c.at("operation").get<std::string>() == "flat_fee") ? "fee" : "rate";
    }
    if (domain == "percentage_change" && op == "rate") return "rate";
    throw std::invalid_argument("Unbound numeric source");
}

bool is_func_op(const std::string &op) {
    return op == "add" || op == "subtract" || op == "multiply" || op == "divide";
}

std::vector<PortInfo> numeric_analyze(const json &c, const json &graph) {
    (void)numeric_family(c);
    if (!graph.is_object() || graph.value("schema", "") != TEACHER_GRAPH_SCHEMA ||
        !graph.contains("nodes") || !graph["nodes"].is_array() ||
        graph["nodes"].empty() || graph["nodes"].size() > 32 ||
        graph.value("output", -1) != static_cast<int>(graph["nodes"].size()) - 1) {
        throw std::invalid_argument("Unsupported graph");
    }
    const auto &nodes = graph.at("nodes");
    std::vector<PortInfo> sites;
    std::vector<json> shapes;
    std::vector<std::shared_ptr<const SymTree>> trees;
    std::vector<size_t> sizes;
    sites.reserve(nodes.size());
    shapes.reserve(nodes.size());
    trees.reserve(nodes.size());
    sizes.reserve(nodes.size());

    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &n = nodes[i];
        std::string op = n.at("op").get<std::string>();
        const auto &refs = n.at("inputs");
        if (!refs.is_array()) throw std::invalid_argument("Invalid ordered operands");

        PortInfo port;
        json shape;
        std::shared_ptr<SymTree> tree = std::make_shared<SymTree>();
        size_t sz = 1;

        if (is_func_op(op)) {
            if (refs.size() != 2 || !refs[0].is_number_integer() || !refs[1].is_number_integer() ||
                refs[0].is_boolean() || refs[1].is_boolean()) {
                throw std::invalid_argument("Invalid ordered operands");
            }
            int a = refs[0].get<int>();
            int b = refs[1].get<int>();
            if (a < 0 || b < 0 || static_cast<size_t>(a) >= i || static_cast<size_t>(b) >= i) {
                throw std::invalid_argument("Invalid ordered operands");
            }
            port.roles = sites[a].roles;
            port.roles.insert(sites[b].roles.begin(), sites[b].roles.end());
            port.ancestors = sites[a].ancestors;
            port.ancestors.insert(sites[b].ancestors.begin(), sites[b].ancestors.end());
            port.ancestors.insert(a);
            port.ancestors.insert(b);
            shape = json::array({op, shapes[a], shapes[b]});
            sz = 1 + sizes[a] + sizes[b];
            if (sz > 256) throw std::invalid_argument("Symbolic proof budget exceeded");
            tree->op = op;
            tree->left = trees[a];
            tree->right = trees[b];
            port.kind = (port.roles.count("base") || port.roles.count("fee")) ? "quantity" : "ratio";
        } else if (!refs.empty()) {
            throw std::invalid_argument("Unexpected source operands");
        } else if (op == "constant" && (n.value("value", "") == "1" || n.value("value", "") == "100")) {
            std::string cv = n.at("value").get<std::string>();
            shape = json::array({"constant", cv});
            tree->op = "constant";
            tree->value = cv;
            port.kind = "scalar";
        } else {
            std::string role = numeric_semantic_leaf(op, c);
            shape = json::array({"slot", role});
            tree->op = (role == "fee") ? "rate" : role;
            port.roles.insert(role);
            port.kind = role;
        }
        port.shape_hash = sha256_hex(canonical_json_ascii(shape));
        int w = is_func_op(op) ? 1 : 0;
        for (int anc : port.ancestors) {
            if (is_func_op(nodes[static_cast<size_t>(anc)].at("op").get<std::string>())) ++w;
        }
        port.work = w;

        sites.push_back(std::move(port));
        shapes.push_back(std::move(shape));
        trees.push_back(std::move(tree));
        sizes.push_back(sz);
    }

    std::string operation = c.at("operation").get<std::string>();
    Poly expected;
    if (operation == "flat_fee") {
        expected = {{{1, 0}, BigRat(1)}, {{0, 1}, BigRat(1)}};
    } else if (operation == "discount") {
        expected = teacher_graph_expected_coefficients("remaining");
    } else {
        expected = teacher_graph_expected_coefficients(operation);
    }
    if (teacher_graph_polynomial(*trees.back()) != expected) {
        throw std::invalid_argument("Complete graph fails the admitted operation's polynomial identity");
    }
    if (sites.back().ancestors.size() + 1 != sites.size()) {
        throw std::invalid_argument("Unreachable graph node");
    }
    return sites;
}

LinkRec numeric_make_link(const json &a, int ai, const json &b, int bi, const PortInfo &site) {
    std::string role = std::string(EXPR_LINK_PREFIX) + std::to_string(ai) + "." +
                       std::to_string(bi) + "." + site.shape_hash;
    std::string inputs;
    for (const auto &r : site.roles) {
        if (!inputs.empty()) inputs.push_back(',');
        inputs += r;
    }
    return LinkRec{store_contract_id(a), store_contract_id(b), role, inputs, site.kind};
}

std::optional<std::pair<int, int>> numeric_ports_match(const LinkRec &link, const json &parent_c,
                                                       const json &parent_g, const json &target_c,
                                                       const json &target_g) {
    if (!std::string_view(link.role).starts_with(EXPR_LINK_PREFIX)) return std::nullopt;
    try {
        std::string_view rest = std::string_view(link.role).substr(EXPR_LINK_PREFIX.size());
        size_t d1 = rest.find('.');
        if (d1 == std::string_view::npos) return std::nullopt;
        size_t d2 = rest.find('.', d1 + 1);
        if (d2 == std::string_view::npos) return std::nullopt;
        if (rest.find('.', d2 + 1) != std::string_view::npos) return std::nullopt;
        int ai = std::stoi(std::string(rest.substr(0, d1)));
        int bi = std::stoi(std::string(rest.substr(d1 + 1, d2 - d1 - 1)));
        std::string_view shape = rest.substr(d2 + 1);
        auto s = numeric_analyze(parent_c, parent_g);
        auto t = numeric_analyze(target_c, target_g);
        if (ai < 0 || bi < 0 || static_cast<size_t>(ai) >= s.size() ||
            static_cast<size_t>(bi) >= t.size() || s[ai].work == 0 ||
            s[ai].shape_hash != t[bi].shape_hash || s[ai].shape_hash != shape) {
            return std::nullopt;
        }
        if (numeric_family(parent_c) == "USD" && numeric_family(target_c) != "USD" &&
            s[ai].roles.count("base")) {
            return std::nullopt;
        }
        if (!(numeric_make_link(parent_c, ai, target_c, bi, s[ai]) == link)) return std::nullopt;
        return std::make_pair(ai, bi);
    } catch (...) {
        return std::nullopt;
    }
}

std::unordered_map<std::string, std::vector<LinkRec>> load_expr_links_by_target(const char *store_path) {
    std::unordered_map<std::string, std::vector<LinkRec>> by_target;
    StoreStr out;
    if (anpm_link_inventory(store_path, out.out()) < 0) return by_target;
    json inv = json::parse(out.sv());
    if (!inv.contains("links") || !inv["links"].is_array()) return by_target;
    for (const auto &item : inv["links"]) {
        LinkRec l{
            item.at("parent").get<std::string>(),
            item.at("target").get<std::string>(),
            item.at("role").get<std::string>(),
            item.at("input_type").get<std::string>(),
            item.at("output_type").get<std::string>(),
        };
        if (std::string_view(l.role).starts_with(EXPR_LINK_PREFIX)) {
            by_target[l.target].push_back(std::move(l));
        }
    }
    return by_target;
}

bool link_is_resolved(const char *store_path, const json &parent_c, const LinkRec &l,
                      const json &target_c) {
    std::string pc = canonical_json_ascii(parent_c);
    std::string tc = canonical_json_ascii(target_c);
    return anpm_link_resolve(store_path, pc.c_str(), l.role.c_str(), tc.c_str(),
                             l.input_type.c_str(), l.output_type.c_str()) == 1;
}

struct NumericPart {
    json bindings;
    json contract;
    std::optional<json> graph;
};

std::vector<size_t> numeric_schedule_cpp(
    const std::vector<NumericPart> &parts,
    const std::unordered_map<std::string, std::vector<LinkRec>> &by_target) {
    std::set<std::pair<size_t, size_t>> edges;
    for (size_t i = 0; i < parts.size(); ++i) {
        if (!parts[i].graph) continue;
        std::string cid = store_contract_id(parts[i].contract);
        for (size_t j = 0; j < parts.size(); ++j) {
            if (i == j || !parts[j].graph || parts[i].contract == parts[j].contract) continue;
            std::string did = store_contract_id(parts[j].contract);
            auto it = by_target.find(did);
            if (it == by_target.end()) continue;
            for (const auto &link : it->second) {
                if (link.parent != cid) continue;
                if (!numeric_ports_match(link, parts[i].contract, *parts[i].graph,
                                         parts[j].contract, *parts[j].graph)) {
                    continue;
                }
                // Check all comma-separated roles match numerically
                bool all_match = true;
                size_t p = 0;
                while (p <= link.input_type.size()) {
                    size_t comma = link.input_type.find(',', p);
                    std::string role = (comma == std::string::npos)
                                           ? link.input_type.substr(p)
                                           : link.input_type.substr(p, comma - p);
                    if (!parts[i].bindings.contains(role) || !parts[j].bindings.contains(role) ||
                        BigRat::parse(parts[i].bindings.at(role).get<std::string>()) !=
                            BigRat::parse(parts[j].bindings.at(role).get<std::string>())) {
                        all_match = false;
                        break;
                    }
                    if (comma == std::string::npos) break;
                    p = comma + 1;
                }
                if (all_match &&
                    (link.output_type != "quantity" ||
                     parts[i].bindings.at("unit") == parts[j].bindings.at("unit"))) {
                    edges.insert({i, j});
                }
            }
        }
    }
    std::vector<size_t> perm(parts.size());
    std::iota(perm.begin(), perm.end(), 0);
    std::vector<size_t> best = perm;
    int best_score = -1;
    do {
        std::vector<size_t> pos_of(parts.size());
        for (size_t idx = 0; idx < perm.size(); ++idx) pos_of[perm[idx]] = idx;
        int score = 0;
        for (const auto &[a, b] : edges) {
            if (pos_of[a] < pos_of[b]) ++score;
        }
        if (score > best_score) {
            best_score = score;
            best = perm;
        }
    } while (std::next_permutation(perm.begin(), perm.end()));
    return best;
}

struct SlotEvalResult {
    BigRat value;
    int operations = 0;
    json reused = json::array();
    std::vector<int> executed_nodes;
    std::map<int, BigRat> node_values;
};

struct NativeRangeErr : std::runtime_error {
    using std::runtime_error::runtime_error;
};

std::vector<SlotEvalResult> run_numeric_native_arena(
    const char *store_path, const std::vector<NumericPart> &ordered_parts,
    const std::unordered_map<std::string, std::vector<LinkRec>> &by_target) {
    std::unordered_map<std::string, size_t> contract_to_slot;
    std::vector<std::string> ids(ordered_parts.size());
    std::vector<std::string> families(ordered_parts.size());
    std::vector<uint32_t> arith_masks(ordered_parts.size(), 0);
    std::vector<int> outputs(ordered_parts.size(), 0);
    size_t capacity = 0;

    for (size_t s = 0; s < ordered_parts.size(); ++s) {
        ids[s] = store_contract_id(ordered_parts[s].contract);
        families[s] = numeric_family(ordered_parts[s].contract);
        contract_to_slot[ids[s]] = s;
        const auto &g = *ordered_parts[s].graph;
        outputs[s] = g.at("output").get<int>();
        const auto &nodes = g.at("nodes");
        capacity += nodes.size();
        for (size_t i = 0; i < nodes.size(); ++i) {
            if (is_func_op(nodes[i].at("op").get<std::string>())) {
                arith_masks[s] |= (1u << static_cast<uint32_t>(i));
            }
        }
    }

    // Build bindings and validate int64 range first
    std::vector<anpm_binding> bindings_c;
    bindings_c.reserve(ordered_parts.size());
    std::vector<std::string> units_norm;
    units_norm.reserve(ordered_parts.size());
    std::unordered_map<std::string, uint32_t> unit_ids = {{"USD", 1}};

    for (size_t s = 0; s < ordered_parts.size(); ++s) {
        const auto &b = ordered_parts[s].bindings;
        const auto &kind = families[s];
        std::string unit = b.value("unit", kind == "USD" ? "USD" : "");
        if (unit == "dollars") unit = "USD";
        if (unit.empty() || (kind == "USD" && unit != "USD")) {
            throw std::invalid_argument("Missing or incompatible quantity unit");
        }
        units_norm.push_back(unit);
        uint32_t uid = 0;
        auto uit = unit_ids.find(unit);
        if (uit == unit_ids.end()) {
            uid = static_cast<uint32_t>(unit_ids.size() + 1);
            unit_ids[unit] = uid;
        } else {
            uid = uit->second;
        }
        BigRat base_v = BigRat::parse(b.at("base").get<std::string>());
        BigRat param_v =
            BigRat::parse((kind == "USD" ? b.at("parameter") : b.at("rate")).get<std::string>());
        if (!base_v.fits_i64() || !param_v.fits_i64()) {
            throw NativeRangeErr("Operand outside the native rational range");
        }
        bindings_c.push_back({
            {base_v.num.to_i64(), base_v.den.to_i64()},
            {param_v.num.to_i64(), param_v.den.to_i64()},
            uid,
        });
    }

    anpm_arena *arena = anpm_arena_create();
    if (!arena) throw std::runtime_error("Could not allocate the native graph arena");
    struct ArenaGuard {
        anpm_arena *p;
        ~ArenaGuard() {
            if (p) anpm_arena_destroy(p);
        }
    } ag{arena};

    constexpr uint32_t NO_NODE = std::numeric_limits<uint32_t>::max();
    std::unordered_map<std::string, uint32_t> handle_by_cid;
    std::vector<uint32_t> handles(ordered_parts.size());

    for (size_t s = 0; s < ordered_parts.size(); ++s) {
        auto it = handle_by_cid.find(ids[s]);
        if (it != handle_by_cid.end()) {
            handles[s] = it->second;
            continue;
        }
        (void)numeric_analyze(ordered_parts[s].contract, *ordered_parts[s].graph);
        const auto &nodes = ordered_parts[s].graph->at("nodes");
        std::vector<anpm_node> cnodes;
        cnodes.reserve(nodes.size());
        for (const auto &cell : nodes) {
            std::string op = cell.at("op").get<std::string>();
            uint32_t code = 0, a = NO_NODE, b = NO_NODE;
            if (is_func_op(op)) {
                a = cell.at("inputs")[0].get<uint32_t>();
                b = cell.at("inputs")[1].get<uint32_t>();
                code = (op == "add")        ? ANPM_ADD
                       : (op == "subtract") ? ANPM_SUB
                       : (op == "multiply") ? ANPM_MUL
                                            : ANPM_DIV;
            } else {
                std::string name = (op == "constant")
                                       ? cell.at("value").get<std::string>()
                                       : numeric_semantic_leaf(op, ordered_parts[s].contract);
                if (name == "base" && families[s] == "USD") code = ANPM_USD_BASE;
                else if (name == "base") code = ANPM_BASE;
                else if (name == "rate") code = ANPM_RATE;
                else if (name == "fee") code = ANPM_FEE;
                else if (name == "1") code = ANPM_ONE;
                else if (name == "100") code = ANPM_HUNDRED;
                else throw std::invalid_argument("Unsupported native opcode");
            }
            cnodes.push_back({code, a, b});
        }
        uint32_t h = 0;
        int st = anpm_arena_add(arena, cnodes.data(), static_cast<uint32_t>(cnodes.size()), &h);
        if (st != ANPM_OK) throw std::runtime_error("anpm_arena_add failed");
        handle_by_cid[ids[s]] = h;
        handles[s] = h;
    }

    // Resolve active links between members in ordered_parts
    std::vector<anpm_link> wires;
    std::map<std::tuple<std::string, uint32_t, std::string, uint32_t>, LinkRec> used_links;
    std::set<std::string> visited_targets;
    for (size_t s = 0; s < ordered_parts.size(); ++s) {
        if (!visited_targets.insert(ids[s]).second) continue;
        auto it = by_target.find(ids[s]);
        if (it == by_target.end()) continue;
        for (const auto &link : it->second) {
            auto pit = contract_to_slot.find(link.parent);
            if (pit == contract_to_slot.end()) continue;
            size_t ps = pit->second;
            if (!link_is_resolved(store_path, ordered_parts[ps].contract, link,
                                  ordered_parts[s].contract)) {
                continue;
            }
            auto ports = numeric_ports_match(link, ordered_parts[ps].contract,
                                             *ordered_parts[ps].graph, ordered_parts[s].contract,
                                             *ordered_parts[s].graph);
            if (ports) {
                uint32_t a = static_cast<uint32_t>(ports->first);
                uint32_t b = static_cast<uint32_t>(ports->second);
                wires.push_back({handle_by_cid[link.parent], a, handle_by_cid[link.target], b});
                used_links[{link.parent, a, link.target, b}] = link;
            }
        }
    }

    anpm_plan *plan = nullptr;
    int st = anpm_plan_create(arena, handles.data(), static_cast<uint32_t>(handles.size()),
                              wires.empty() ? nullptr : wires.data(),
                              static_cast<uint32_t>(wires.size()), &plan);
    if (st != ANPM_OK || !plan) throw std::runtime_error("anpm_plan_create failed");
    struct PlanGuard {
        anpm_plan *p;
        ~PlanGuard() {
            if (p) anpm_plan_destroy(p);
        }
    } pg{plan};

    std::vector<anpm_trace> events(capacity);
    uint32_t count = 0, total_ops = 0;
    st = anpm_plan_run(plan, bindings_c.data(), events.data(),
                       static_cast<uint32_t>(events.size()), &count, &total_ops);
    if (st == ANPM_NUMERIC_RANGE) {
        throw NativeRangeErr("The calculation requires the arbitrary-precision executor");
    }
    if (st != ANPM_OK) {
        throw std::runtime_error("C++ arena rejected the numerical request");
    }

    std::vector<SlotEvalResult> out(ordered_parts.size());
    for (uint32_t i = 0; i < count; ++i) {
        const auto &ev = events[i];
        BigRat val(BigInt(ev.value.num), BigInt(ev.value.den));
        auto &row = out[ev.slot];
        row.node_values[static_cast<int>(ev.node)] = val;
        row.executed_nodes.push_back(static_cast<int>(ev.node));
        if (ev.from_slot != NO_NODE) {
            const std::string &source = ids[ev.from_slot];
            const std::string &target = ids[ev.slot];
            const auto &link = used_links.at({source, ev.from_node, target, ev.node});
            row.reused.push_back(json{
                {"parent", source},
                {"target", target},
                {"role", link.role},
                {"source_node", ev.from_node},
                {"target_node", ev.node},
                {"source_id", source + "/" + std::to_string(ev.from_node)},
                {"target_id", target + "/" + std::to_string(ev.node)},
                {"value", val.to_fraction_string()},
                {"unit", link.output_type == "quantity" ? units_norm[ev.slot] : std::string("ratio")},
            });
        } else if (arith_masks[ev.slot] & (1u << ev.node)) {
            row.operations += 1;
        }
    }
    for (size_t s = 0; s < ordered_parts.size(); ++s) {
        out[s].value = out[s].node_values.at(outputs[s]);
    }
    return out;
}

/* Arbitrary-precision exact fallback (port of moc_dendrite_numeric.NumericalRequest) */
std::vector<SlotEvalResult> run_numeric_exact_fallback(
    const char *store_path, const std::vector<NumericPart> &ordered_parts,
    const std::unordered_map<std::string, std::vector<LinkRec>> &by_target) {
    struct AvailKey {
        std::string cid;
        int node;
        std::string unit_key;
        std::vector<std::pair<std::string, BigRat>> env_vals;
        bool operator<(const AvailKey &o) const {
            return std::tie(cid, node, unit_key, env_vals) <
                   std::tie(o.cid, o.node, o.unit_key, o.env_vals);
        }
    };
    struct AvailVal {
        BigRat val;
        json contract;
        json graph;
    };
    std::map<AvailKey, AvailVal> available;
    std::vector<SlotEvalResult> results;
    results.reserve(ordered_parts.size());

    for (const auto &part : ordered_parts) {
        const auto &c = part.contract;
        const auto &g = *part.graph;
        const auto &b = part.bindings;
        std::string key = store_contract_id(c);
        auto ports = numeric_analyze(c, g);
        BigRat base_v = BigRat::parse(b.at("base").get<std::string>());
        BigRat param_v = BigRat::parse(
            (c.at("domain") == "purchase_adjustment" ? b.at("parameter") : b.at("rate"))
                .get<std::string>());
        std::string currency = numeric_family(c);
        std::string unit = b.value("unit", currency == "USD" ? "USD" : "");
        if (unit.empty() || (currency == "USD" && unit != "USD" && unit != "dollars")) {
            throw std::invalid_argument("Missing or incompatible quantity unit");
        }
        if (unit == "dollars") unit = "USD";
        std::map<std::string, BigRat> env = {{"base", base_v}, {"rate", param_v}, {"fee", param_v}};

        auto make_key = [&](const std::string &cid, int idx, const PortInfo &site) {
            std::string uk = (site.roles.count("base") || site.roles.count("fee")) ? unit : "";
            std::vector<std::pair<std::string, BigRat>> ev;
            for (const auto &r : site.roles) ev.emplace_back(r, env.at(r));
            return AvailKey{cid, idx, std::move(uk), std::move(ev)};
        };

        std::map<int, std::tuple<LinkRec, int, BigRat>> switches;
        auto tit = by_target.find(key);
        if (tit != by_target.end()) {
            for (const auto &link : tit->second) {
                std::string_view rest = std::string_view(link.role).substr(EXPR_LINK_PREFIX.size());
                size_t d1 = rest.find('.');
                size_t d2 = (d1 == std::string_view::npos) ? std::string_view::npos : rest.find('.', d1 + 1);
                if (d1 == std::string_view::npos || d2 == std::string_view::npos) continue;
                int ai = std::stoi(std::string(rest.substr(0, d1)));
                int bi = std::stoi(std::string(rest.substr(d1 + 1, d2 - d1 - 1)));
                if (bi < 0 || static_cast<size_t>(bi) >= ports.size()) continue;
                auto ait = available.find(make_key(link.parent, ai, ports[static_cast<size_t>(bi)]));
                if (ait == available.end()) continue;
                if (numeric_ports_match(link, ait->second.contract, ait->second.graph, c, g) ==
                        std::make_pair(ai, bi) &&
                    link_is_resolved(store_path, ait->second.contract, link, c)) {
                    switches[bi] = {link, ai, ait->second.val};
                }
            }
        }

        SlotEvalResult res;
        const auto &nodes = g.at("nodes");
        auto visit = [&](auto &&self, int i) -> BigRat {
            auto dit = res.node_values.find(i);
            if (dit != res.node_values.end()) return dit->second;
            const auto &n = nodes[static_cast<size_t>(i)];
            std::string op = n.at("op").get<std::string>();
            BigRat val;
            auto sw = switches.find(i);
            if (sw != switches.end()) {
                const auto &[link, ai, v] = sw->second;
                val = v;
                res.reused.push_back(json{
                    {"parent", link.parent},
                    {"target", key},
                    {"role", link.role},
                    {"source_node", ai},
                    {"target_node", i},
                    {"source_id", link.parent + "/" + std::to_string(ai)},
                    {"target_id", key + "/" + std::to_string(i)},
                    {"value", val.to_fraction_string()},
                    {"unit", ports[static_cast<size_t>(i)].kind == "quantity" ? unit : std::string("ratio")},
                });
            } else if (is_func_op(op)) {
                BigRat a = self(self, n.at("inputs")[0].get<int>());
                BigRat b_v = self(self, n.at("inputs")[1].get<int>());
                if (op == "add") val = a + b_v;
                else if (op == "subtract") val = a - b_v;
                else if (op == "multiply") val = a * b_v;
                else val = a / b_v;
                res.operations += 1;
            } else if (op == "constant") {
                val = BigRat::parse(n.at("value").get<std::string>());
            } else {
                val = env.at(numeric_semantic_leaf(op, c));
            }
            res.node_values[i] = val;
            res.executed_nodes.push_back(i);
            if (ports[static_cast<size_t>(i)].work > 0) {
                available[make_key(key, i, ports[static_cast<size_t>(i)])] = {val, c, g};
            }
            return val;
        };
        res.value = visit(visit, g.at("output").get<int>());
        results.push_back(std::move(res));
    }
    return results;
}

bool numeric_has_rate_digit_mention(std::string_view prompt) {
    // \d\s*(?:%|per ?cent\b)
    for (size_t i = 0; i < prompt.size(); ++i) {
        if (!is_ascii_digit(prompt[i])) continue;
        size_t j = i + 1;
        while (j < prompt.size() && is_ascii_space(prompt[j])) ++j;
        if (j >= prompt.size()) continue;
        if (prompt[j] == '%') return true;
        std::string_view rem = prompt.substr(j);
        if (rem.size() >= 7 && iequals_ascii(rem.substr(0, 7), "percent") &&
            (rem.size() == 7 || !is_ascii_word(rem[7]))) {
            return true;
        }
        if (rem.size() >= 8 && iequals_ascii(rem.substr(0, 8), "per cent") &&
            (rem.size() == 8 || !is_ascii_word(rem[8]))) {
            return true;
        }
    }
    return false;
}

std::optional<std::vector<std::string>> numeric_sections_cpp(std::string_view prompt) {
    if (!numeric_has_rate_digit_mention(prompt)) return std::nullopt;
    bool explicit_sep = (prompt.find("||") != std::string_view::npos);
    std::vector<std::string> lines;
    if (explicit_sep) {
        std::string trimmed = trim_ws(prompt);
        size_t start = 0;
        for (size_t i = 0; i < trimmed.size();) {
            if (i + 1 < trimmed.size() && trimmed[i] == '|' && trimmed[i + 1] == '|') {
                lines.push_back(trim_ws(std::string_view(trimmed).substr(start, i - start)));
                i += 2;
                start = i;
            } else if (trimmed[i] == '\r' && i + 1 < trimmed.size() && trimmed[i + 1] == '\n') {
                lines.push_back(trim_ws(std::string_view(trimmed).substr(start, i - start)));
                i += 2;
                start = i;
            } else if (trimmed[i] == '\n') {
                lines.push_back(trim_ws(std::string_view(trimmed).substr(start, i - start)));
                i += 1;
                start = i;
            } else {
                ++i;
            }
        }
        lines.push_back(trim_ws(std::string_view(trimmed).substr(start)));
    } else {
        size_t start = 0;
        while (start <= prompt.size()) {
            size_t nl = prompt.find('\n', start);
            std::string_view piece = (nl == std::string_view::npos)
                                         ? prompt.substr(start)
                                         : prompt.substr(start, nl - start);
            if (!piece.empty() && piece.back() == '\r') piece.remove_suffix(1);
            std::string t = trim_ws(piece);
            if (!t.empty()) lines.push_back(std::move(t));
            if (nl == std::string_view::npos) break;
            start = nl + 1;
        }
    }
    if (lines.size() < 2) return std::nullopt;
    bool any_bound = false;
    size_t rate_count = 0;
    for (const auto &l : lines) {
        if (pct_bind_cpp(l).has_value()) any_bound = true;
        if (numeric_has_rate_digit_mention(l)) ++rate_count;
    }
    if (any_bound || rate_count >= 2) return lines;
    return std::nullopt;
}

bool numeric_is_dependent(std::string_view q) {
    static const std::vector<std::string_view> kDep = {
        "previous", "preceding", "prior", "above", "earlier", "latter", "former", "respectively",
        "that answer", "that result", "its answer", "its result",
        "same tank", "same account", "same amount",
        "first answer", "first result", "second answer", "second result"
    };
    std::string lo = ascii_tolower(q);
    for (auto w : kDep) {
        for (size_t i = 0; i + w.size() <= lo.size(); ++i) {
            if ((i == 0 || !is_ascii_word(lo[i - 1])) && lo.substr(i, w.size()) == w &&
                (i + w.size() == lo.size() || !is_ascii_word(lo[i + w.size()]))) {
                return true;
            }
        }
    }
    for (std::string_view lead : {"its", "their", "this", "that"}) {
        if (lo.starts_with(lead) && (lo.size() == lead.size() || !is_ascii_word(lo[lead.size()]))) {
            return true;
        }
    }
    return false;
}

std::vector<NumericPart> numeric_bind_parts_cpp(const std::vector<std::string> &questions,
                                                const char *store_path) {
    if (questions.size() < 2 || questions.size() > 4) {
        throw RejectionError("Requires two to four independent, fully specified percentage questions");
    }
    for (const auto &q : questions) {
        if (q.empty() || numeric_is_dependent(q)) {
            throw RejectionError(
                "Requires two to four independent, fully specified percentage questions");
        }
    }
    StoreHandle sh(store_path);
    std::vector<NumericPart> parts;
    parts.reserve(questions.size());
    for (const auto &q : questions) {
        auto b = pct_bind_cpp(q);
        if (!b) {
            throw RejectionError("One question lacks a complete independent percentage binding");
        }
        json c = pct_contract_cpp(*b);
        c["graph_schema"] = TEACHER_GRAPH_SCHEMA;
        c["policy"] = TEACHER_GRAPH_POLICY;
        auto row = store_lookup_execution(sh.handle, c);
        if (row) {
            if (!row->contains("graph") || (*row)["graph"].is_null() ||
                !row->value("numeric_qualified", false)) {
                std::string op_s = replace_all(b->at("operation").get<std::string>(), "_", " ");
                throw RejectionError("Unqualified pathway for " + op_s);
            }
            parts.push_back({std::move(*b), std::move(c), (*row)["graph"]});
        } else {
            parts.push_back({std::move(*b), std::move(c), std::nullopt});
        }
    }
    return parts;
}

json numeric_evaluate_known_cpp(const std::vector<std::string> &questions,
                                const std::vector<NumericPart> &parts,
                                const std::vector<int> &numbers, const char *store_path,
                                std::string backend) {
    if (backend.empty()) {
        const char *env = std::getenv("ANPM_NUMERIC_BACKEND");
        backend = (env && *env) ? std::string(env) : "auto";
    }
    if (backend != "auto" && backend != "native" && backend != "python") {
        throw std::invalid_argument("Unknown numerical backend");
    }
    auto by_target = load_expr_links_by_target(store_path);
    auto order = numeric_schedule_cpp(parts, by_target);
    std::vector<NumericPart> ordered;
    ordered.reserve(order.size());
    for (size_t idx : order) ordered.push_back(parts[idx]);

    std::string actual = "Python reference";
    bool cache_hit = false;
    std::optional<std::string> backend_reason;
    std::vector<SlotEvalResult> results;
    bool have_results = false;

    if (backend != "python") {
        try {
            results = run_numeric_native_arena(store_path, ordered, by_target);
            actual = "C++ arena";
            have_results = true;
        } catch (const NativeRangeErr &e) {
            if (backend == "native") throw;
            backend_reason = e.what();
        }
    }
    if (!have_results) {
        results = run_numeric_exact_fallback(store_path, ordered, by_target);
        actual = "C++ exact fallback";
    }

    static const std::unordered_map<std::string, std::string> kSigns = {
        {"add", "+"}, {"subtract", "\xe2\x88\x92"}, {"multiply", "\xc3\x97"}, {"divide", "/"}
    };

    std::vector<std::string> output(parts.size());
    json visits = json::array();
    json transfers = json::array();

    for (size_t pos = 0; pos < order.size(); ++pos) {
        size_t index = order[pos];
        const auto &b = parts[index].bindings;
        const auto &c = parts[index].contract;
        const auto &g = *parts[index].graph;
        const auto &res = results[pos];
        std::string key = store_contract_id(c);

        std::map<int, json> reused_by_node;
        for (const auto &row : res.reused) {
            reused_by_node[row.at("target_node").get<int>()] = row;
            transfers.push_back(row);
        }

        json stages = json::array();
        for (int ni : res.executed_nodes) {
            const auto &entry = g.at("nodes").at(static_cast<size_t>(ni));
            const auto &refs = entry.at("inputs");
            auto rit = reused_by_node.find(ni);
            json inputs = json::array();
            if (rit != reused_by_node.end()) {
                inputs.push_back(rit->second.at("value").get<std::string>());
            } else {
                for (const auto &j : refs) {
                    inputs.push_back(res.node_values.at(j.get<int>()).display());
                }
            }
            stages.push_back(json{
                {"node", ni},
                {"node_id", key + "/" + std::to_string(ni)},
                {"operation", entry.at("op")},
                {"operand_nodes", refs},
                {"input_value", std::move(inputs)},
                {"output_value", res.node_values.at(ni).display()},
                {"candidate_only", false},
                {"question_number", numbers[index]},
                {"execution", rit != reused_by_node.end() ? "received" : "evaluated"},
            });
        }

        std::string unit = b.value("unit", "");
        output[index] = res.value.display() + (unit.empty() ? "" : (" " + unit));
        if (pct_has_work_suffix_cpp(questions[index])) {
            std::vector<std::string> terms;
            for (const auto &n : g.at("nodes")) {
                std::string op = n.at("op").get<std::string>();
                auto sit = kSigns.find(op);
                if (sit != kSigns.end()) {
                    size_t l = n.at("inputs")[0].get<size_t>();
                    size_t r = n.at("inputs")[1].get<size_t>();
                    terms.push_back("(" + terms[l] + " " + sit->second + " " + terms[r] + ")");
                } else if (op == "constant") {
                    terms.push_back(n.at("value").get<std::string>());
                } else {
                    terms.push_back(b.at(op).get<std::string>());
                }
            }
            output[index] += " \xc2\xb7 " + terms[g.at("output").get<size_t>()] + " = " +
                             res.value.display();
        }

        visits.push_back(json{
            {"contract", c},
            {"contract_id", key},
            {"question_number", numbers[index]},
            {"nodes", std::move(stages)},
            {"operations", res.operations},
            {"bindings", b},
        });
    }

    std::string combined;
    for (size_t i = 0; i < output.size(); ++i) {
        if (i) combined.push_back('\n');
        combined += std::to_string(numbers[i]) + ". " + output[i];
    }
    json sched = json::array();
    for (size_t idx : order) sched.push_back(numbers[idx]);

    return json{
        {"numeric_backend", actual},
        {"prepared_plan_hit", cache_hit},
        {"backend_reason", backend_reason ? json(*backend_reason) : json(nullptr)},
        {"questions", questions},
        {"answers", output},
        {"answer", combined},
        {"visits", std::move(visits)},
        {"numeric_transfers", std::move(transfers)},
        {"schedule", std::move(sched)},
    };
}

std::vector<BigRat> numeric_probe_values(const json &graph, const json &c, const BigRat &base_v,
                                         const BigRat &param_v) {
    std::vector<BigRat> out;
    const auto &nodes = graph.at("nodes");
    out.reserve(nodes.size());
    for (const auto &n : nodes) {
        std::string op = n.at("op").get<std::string>();
        if (op == "add") out.push_back(out[n["inputs"][0].get<size_t>()] + out[n["inputs"][1].get<size_t>()]);
        else if (op == "subtract") out.push_back(out[n["inputs"][0].get<size_t>()] - out[n["inputs"][1].get<size_t>()]);
        else if (op == "multiply") out.push_back(out[n["inputs"][0].get<size_t>()] * out[n["inputs"][1].get<size_t>()]);
        else if (op == "divide") out.push_back(out[n["inputs"][0].get<size_t>()] / out[n["inputs"][1].get<size_t>()]);
        else if (op == "constant") out.push_back(BigRat::parse(n.at("value").get<std::string>()));
        else out.push_back(numeric_semantic_leaf(op, c) == "base" ? base_v : param_v);
    }
    return out;
}

json numeric_discover_links_cpp(const char *store_path) {
    namespace fs = std::filesystem;
    fs::path folder = fs::path(store_path) / "context-links";
    fs::create_directories(folder);
    fs::path lock_path = folder / ".numeric-discovery.lock";
    int lfd = ::open(lock_path.c_str(), O_CREAT | O_WRONLY | O_APPEND, 0644);
    if (lfd < 0) throw std::runtime_error("Cannot open numeric discovery lock");
    struct FdClose {
        int fd;
        ~FdClose() {
            if (fd >= 0) ::close(fd);
        }
    } lg{lfd};
    if (::flock(lfd, LOCK_EX) != 0) throw std::runtime_error("flock failed");

    json result = {
        {"candidates", json::array()},
        {"registered", json::array()},
        {"existing", json::array()},
        {"rejected", json::array()},
    };
    std::vector<LinkRec> chosen;
    std::map<std::string, std::pair<json, json>> records;
    std::map<std::string, std::vector<PortInfo>> sites;
    // shape -> list of (is_usd, key, node_idx)
    std::map<std::string, std::vector<std::tuple<bool, std::string, int>>> matching;

    json all_rows = store_records(store_path, true);
    for (const auto &row : all_rows) {
        if (!row.contains("graph") || !row["graph"].is_object()) continue;
        const auto &c = row.at("contract");
        const auto &g = row.at("graph");
        if (g.value("schema", "") != TEACHER_GRAPH_SCHEMA) continue;
        std::string key = store_contract_id(c);
        try {
            std::string prov_s = canonical_json_ascii(row.value("provenance", json::object()));
            if (anpm_store_numeric_qualified(prov_s.c_str()) != 1) {
                throw std::invalid_argument("Missing teacher qualification");
            }
            auto ports = numeric_analyze(c, g);
            bool is_usd = (numeric_family(c) == "USD");
            for (size_t i = 0; i < ports.size(); ++i) {
                if (ports[i].work > 0 && !ports[i].roles.empty()) {
                    matching[ports[i].shape_hash].emplace_back(is_usd, key, static_cast<int>(i));
                }
            }
            sites[key] = std::move(ports);
            records[key] = {c, g};
        } catch (const std::exception &e) {
            result["rejected"].push_back(json{{"contract", key}, {"reason", e.what()}});
        }
    }

    // dst -> list of (work, bi, src, ai)
    std::map<std::string, std::vector<std::tuple<int, int, std::string, int>>> choices;
    for (auto &[_, group] : matching) {
        std::sort(group.begin(), group.end());
        const auto &[u0, src, ai] = group[0];
        (void)u0;
        for (size_t k = 1; k < group.size(); ++k) {
            const auto &[uk, dst, bi] = group[k];
            (void)uk;
            if (src != dst) {
                choices[dst].emplace_back(sites[dst][static_cast<size_t>(bi)].work, bi, src, ai);
            }
        }
    }

    static const std::array<std::pair<BigRat, BigRat>, 6> kProbes = {{
        {BigRat(17), BigRat(11)},
        {BigRat(73), BigRat(19)},
        {BigRat(0), BigRat(21)},
        {BigRat(53), BigRat(0)},
        {BigRat(49), BigRat(100)},
        {BigRat(37, 2), BigRat(15, 2)},
    }};

    for (auto &[dst, options] : choices) {
        std::sort(options.begin(), options.end(), [](const auto &a, const auto &b) {
            if (std::get<0>(a) != std::get<0>(b)) return std::get<0>(a) > std::get<0>(b);
            return std::tie(std::get<1>(a), std::get<2>(a), std::get<3>(a)) <
                   std::tie(std::get<1>(b), std::get<2>(b), std::get<3>(b));
        });
        std::set<int> occupied;
        for (const auto &[work, bi, src, ai] : options) {
            (void)work;
            if (occupied.count(bi)) continue;
            const auto &ps = sites[dst][static_cast<size_t>(bi)];
            const auto &[c, g] = records[src];
            const auto &[d, h] = records[dst];
            LinkRec link = numeric_make_link(c, ai, d, bi, ps);
            if (!numeric_ports_match(link, c, g, d, h)) continue;
            occupied.insert(bi);
            occupied.insert(ps.ancestors.begin(), ps.ancestors.end());
            json ev = {
                {"source_id", src},
                {"source_node", ai},
                {"target_id", dst},
                {"target_node", bi},
                {"role", link.role},
                {"input_type", link.input_type},
                {"output_type", link.output_type},
                {"signature", ps.shape_hash},
                {"checks", kProbes.size()},
                {"arithmetic_nodes", ps.work},
            };
            result["candidates"].push_back(ev);
            bool disagree = false;
            for (const auto &[x, y] : kProbes) {
                if (numeric_probe_values(g, c, x, y)[static_cast<size_t>(ai)] !=
                    numeric_probe_values(h, d, x, y)[static_cast<size_t>(bi)]) {
                    disagree = true;
                    break;
                }
            }
            if (disagree) {
                ev["reason"] = "Changed bindings disagree";
                result["rejected"].push_back(std::move(ev));
                continue;
            }
            bool existed = link_is_resolved(store_path, c, link, d);
            if (!existed) {
                StoreStr lout;
                std::string cs = canonical_json_ascii(c);
                std::string ds = canonical_json_ascii(d);
                if (anpm_link_remember(store_path, cs.c_str(), link.role.c_str(), ds.c_str(),
                                       link.input_type.c_str(), link.output_type.c_str(),
                                       nullptr, nullptr, nullptr, lout.out()) < 0) {
                    const char *err = anpm_store_last_error();
                    throw std::runtime_error(err && *err ? err : "anpm_link_remember failed");
                }
            }
            chosen.push_back(link);
            result[existed ? "existing" : "registered"].push_back(std::move(ev));
        }
    }

    json payload = json::array();
    for (const auto &l : chosen) {
        payload.push_back(json{
            {"parent", l.parent},
            {"target", l.target},
            {"role", l.role},
            {"input_type", l.input_type},
            {"output_type", l.output_type},
        });
    }
    StoreStr retired;
    std::string ps = canonical_json_ascii(payload);
    if (anpm_link_publish_active(store_path, ps.c_str(), nullptr, nullptr, nullptr, retired.out()) < 0) {
        const char *err = anpm_store_last_error();
        throw std::runtime_error(err && *err ? err : "anpm_link_publish_active failed");
    }
    result["superseded"] = json::parse(retired.sv());
    result["graphs_checked"] = records.size();
    return result;
}

std::vector<NumericPart> parse_parts_json(const json &parts_j) {
    if (!parts_j.is_array()) throw std::invalid_argument("parts_json must be a JSON array");
    std::vector<NumericPart> out;
    out.reserve(parts_j.size());
    for (const auto &item : parts_j) {
        NumericPart p;
        if (item.is_object()) {
            p.bindings = item.at("bindings");
            p.contract = item.at("contract");
            if (item.contains("graph") && !item["graph"].is_null()) p.graph = item["graph"];
        } else if (item.is_array() && item.size() == 3) {
            p.bindings = item[0];
            p.contract = item[1];
            if (!item[2].is_null()) p.graph = item[2];
        } else {
            throw std::invalid_argument("Invalid part entry in parts_json");
        }
        out.push_back(std::move(p));
    }
    return out;
}

} // namespace

} // namespace anpm::domains

/* ============================================================================
 * C ABI Exports
 * ============================================================================ */

using namespace anpm::domains;

extern "C" {

int anpm_missing_slot_parts(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto p = missing_slot_parts_cpp(prompt);
        if (!p) return 0;
        json out = {
            {"frame", p->frame},
            {"marker", p->marker},
            {"raw_marker", p->raw_marker},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_missing_slot_contract(const char *frame, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!frame || !json_out) throw std::invalid_argument("Null argument");
        *json_out = dup_string(missing_slot_contract_cpp(frame).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_missing_slot_handle(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        auto p = missing_slot_parts_cpp(prompt);
        if (!p) return 0;
        json ctx = missing_slot_contract_cpp(p->frame);
        auto rec = store_lookup_execution(store_path, ctx);
        if (!rec) return 0;
        if (!rec->contains("program") || !(*rec)["program"].is_array()) return 0;
        const auto &program = (*rec)["program"];
        if (program.size() < 3 || program[0] != MISSING_SLOT_FORMAT || !program[1].is_string()) {
            return 0;
        }
        std::string field = program[1].get<std::string>();
        if (!is_valid_missing_slot_field(field)) return 0;
        bool marker_allowed = false;
        for (size_t i = 2; i < program.size(); ++i) {
            if (program[i].is_string() && program[i].get<std::string>() == p->marker) {
                marker_allowed = true;
                break;
            }
        }
        if (!marker_allowed) return 0;
        json out = {
            {"route", "moc"},
            {"route_kind", "anpm_clarification"},
            {"variant", "learned_missing_slot"},
            {"accepted", true},
            {"answer", "Which " + field + " should I use?"},
            {"program", program},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"contract", ctx},
            {"contract_id", store_contract_id(ctx)},
            {"field", field},
            {"source_marker", p->raw_marker},
            {"teacher_verified", true},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_clarification_percentage_obs(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto obs = clarif_percentage_obs_cpp(prompt);
        if (!obs) return 0;
        *json_out = dup_string(obs->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_clarification_oven_obs(const char *target, const char *image_or_null,
                                const char *lines_json_or_null, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!target || !json_out) throw std::invalid_argument("Null argument");
        std::optional<json> lines_j;
        if (lines_json_or_null && *lines_json_or_null) {
            lines_j = json::parse(lines_json_or_null);
        }
        auto obs = clarif_oven_obs_cpp(target, image_or_null, lines_j ? &(*lines_j) : nullptr);
        if (!obs) return 0;
        *json_out = dup_string(obs->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_clarification_absent_image_reply(const char *answer) {
    clear_error();
    if (!answer) {
        set_error("Null answer");
        return -1;
    }
    return clarif_absent_image_reply_cpp(answer) ? 1 : 0;
}

int anpm_clarification_try_serve(const char *store_path, const char *obs_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !obs_json || !json_out) throw std::invalid_argument("Null argument");
        json obs = json::parse(obs_json);
        if (obs.is_null()) return 0;
        std::string reason = obs.at("reason").get<std::string>();
        const json &value = obs.at("value");
        json context = clarif_contract_cpp(reason);
        std::string key = store_contract_id(context);

        auto record = store_lookup_execution(store_path, context);
        if (!record) return 0;
        if (!record->contains("graph") || (*record)["graph"] != clarif_graph_for(reason)) {
            set_error("Incompatible stored graph");
            return 0;
        }
        const auto &graph = (*record)["graph"];
        const auto &out_node = graph.at("nodes").at(graph.at("output").get<size_t>());
        std::string answer = clarif_render(out_node.at("op").get<std::string>(), value);
        std::string medium = (reason == "oven_unreadable_setting") ? " + OCR" : "";

        json stages = json::array();
        const auto &nodes = graph.at("nodes");
        for (size_t i = 0; i < nodes.size(); ++i) {
            std::string op = nodes[i].at("op").get<std::string>();
            std::string label = replace_all(op, "_", " ");
            if (!label.empty()) label[0] = ascii_toupper_char(label[0]);
            stages.push_back(json{
                {"name", "node_" + std::to_string(i) + "_" + op},
                {"label", label},
                {"status", "ok"},
                {"details",
                 {{"node", i},
                  {"node_id", key + "/" + std::to_string(i)},
                  {"operation", op},
                  {"operand_nodes", nodes[i].at("inputs")},
                  {"input_value", json::array({value})},
                  {"output_value", i == 0 ? value : json(answer)},
                  {"candidate_only", false}}},
            });
        }
        json out = {
            {"route", "moc"},
            {"route_kind", "anpm_clarification"},
            {"execution_route", "ANPM clarification" + medium},
            {"negative_lesson", {{"decision", "hit"}, {"reason", reason}, {"contract", context}}},
            {"accepted", true},
            {"answer", answer},
            {"compiled_graph", graph},
            {"program", record->at("program")},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"stages", std::move(stages)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_clarification_learn(const char *store_path, const char *obs_json,
                             const char *ordinary_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !obs_json || !ordinary_json || !json_out)
            throw std::invalid_argument("Null argument");
        json obs = json::parse(obs_json);
        json teacher = json::parse(ordinary_json);
        std::string reason = obs.at("reason").get<std::string>();
        json context = clarif_contract_cpp(reason);
        const auto &act = clarif_actions().at(reason);
        std::string answer = trim_ws(teacher.value("answer", ""));
        bool teacher_agrees = (reason == "oven_missing_image")
                                  ? clarif_absent_image_reply_cpp(answer)
                                  : (answer == act.expected_teacher);

        std::string decision = "rejected";
        std::string message =
            "Completed teacher clarification did not match the independently observed condition.";
        json candidate_program = json::array();

        if (teacher.value("route", "") == "inkling" && teacher.value("finish_reason", "") == "eos" &&
            !teacher.value("id", "").empty() && teacher.value("prompt_rows", 0) > 0 &&
            teacher_agrees) {
            json graph = clarif_graph_for(reason);
            json program = json::array();
            for (const auto &n : graph.at("nodes")) program.push_back(n.at("op"));
            json evidence = {
                {"source", "visible teacher clarification; request-local guard"},
                {"teacher_request_id", teacher.at("id")},
                {"teacher_answer_sha256", sha256_hex(answer)},
                {"checked_reason", reason},
                {"teacher_action", program.back()},
                {"policy", CLARIFICATION_POLICY},
                {"qualification_method", reason == "oven_missing_image"
                                             ? "ordinary visible response"
                                             : "selection from supplied actions"},
            };
            (void)store_admit(store_path, context, program, evidence, &graph);
            candidate_program = std::move(program);
            decision = "admitted";
            message = "Verified clarification action against current evidence.";
        }
        json out = {
            {"decision", decision},
            {"reason", message},
            {"contract", context},
            {"negative_lesson",
             {{"decision", decision}, {"reason", reason}, {"contract", context}}},
            {"candidate_program", std::move(candidate_program)},
            {"teacher_request_id", teacher.contains("id") ? teacher["id"] : json(nullptr)},
        };
        *json_out = dup_string(out.dump());
        return (decision == "admitted") ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_numeric_sections(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto secs = numeric_sections_cpp(prompt);
        if (!secs) return 0;
        *json_out = dup_string(json(*secs).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_numeric_bind_parts(const char *store_path, const char *questions_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !questions_json || !json_out) throw std::invalid_argument("Null argument");
        auto qs = json::parse(questions_json).get<std::vector<std::string>>();
        auto parts = numeric_bind_parts_cpp(qs, store_path);
        json arr = json::array();
        for (const auto &p : parts) {
            arr.push_back(json{
                {"bindings", p.bindings},
                {"contract", p.contract},
                {"graph", p.graph ? *p.graph : json(nullptr)},
            });
        }
        *json_out = dup_string(arr.dump());
        return 1;
    } catch (const RejectionError &e) {
        set_error(e.what());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_numeric_schedule(const char *store_path, const char *parts_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !parts_json || !json_out) throw std::invalid_argument("Null argument");
        auto parts = parse_parts_json(json::parse(parts_json));
        auto by_target = load_expr_links_by_target(store_path);
        auto order = numeric_schedule_cpp(parts, by_target);
        *json_out = dup_string(json(order).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_numeric_evaluate_known(const char *store_path, const char *questions_json,
                                const char *parts_json, const char *numbers_json,
                                const char *backend, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !questions_json || !parts_json || !numbers_json || !json_out)
            throw std::invalid_argument("Null argument");
        auto qs = json::parse(questions_json).get<std::vector<std::string>>();
        auto parts = parse_parts_json(json::parse(parts_json));
        auto nums = json::parse(numbers_json).get<std::vector<int>>();
        if (qs.size() != parts.size() || qs.size() != nums.size() || qs.empty()) {
            throw std::invalid_argument("Mismatched questions/parts/numbers length");
        }
        for (const auto &p : parts) {
            if (!p.graph) throw RejectionError("Missing qualified pathway");
        }
        json out = numeric_evaluate_known_cpp(qs, parts, nums, store_path,
                                              backend ? std::string(backend) : std::string());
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

int anpm_numeric_evaluate(const char *store_path, const char *questions_json, const char *backend,
                          char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !questions_json || !json_out) throw std::invalid_argument("Null argument");
        auto qs = json::parse(questions_json).get<std::vector<std::string>>();
        auto parts = numeric_bind_parts_cpp(qs, store_path);
        std::vector<int> nums;
        nums.reserve(parts.size());
        for (size_t i = 0; i < parts.size(); ++i) {
            if (!parts[i].graph) {
                std::string op_s =
                    replace_all(parts[i].bindings.at("operation").get<std::string>(), "_", " ");
                throw RejectionError("Missing qualified pathway for " + op_s);
            }
            nums.push_back(static_cast<int>(i + 1));
        }
        json out = numeric_evaluate_known_cpp(qs, parts, nums, store_path,
                                              backend ? std::string(backend) : std::string());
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

int anpm_numeric_bind_and_serve(const char *store_path, const char *prompt,
                                const char *reference_iso, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    (void)reference_iso;
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        auto qs = numeric_sections_cpp(prompt);
        if (!qs) return 0;

        std::vector<NumericPart> parts;
        std::vector<size_t> known;
        try {
            parts = numeric_bind_parts_cpp(*qs, store_path);
            for (size_t i = 0; i < parts.size(); ++i) {
                if (parts[i].graph) known.push_back(i);
            }
            if (known.empty()) {
                std::string op_s =
                    replace_all(parts[0].bindings.at("operation").get<std::string>(), "_", " ");
                throw RejectionError("Missing qualified pathway for " + op_s);
            }
        } catch (const RejectionError &e) {
            json deferred = {
                {"variant", "numeric_pair"},
                {"skill", "percentage_change"},
                {"accepted", false},
                {"deferred", true},
                {"reason", e.what()},
                {"route_kind", "fallback"},
                {"execution_route", "ANPM \xe2\x86\x92 Inkling fallback"},
            };
            *json_out = dup_string(deferred.dump());
            set_error(e.what());
            return 0;
        }

        std::vector<std::string> known_qs;
        std::vector<NumericPart> known_parts;
        std::vector<int> known_nums;
        for (size_t idx : known) {
            known_qs.push_back((*qs)[idx]);
            known_parts.push_back(parts[idx]);
            known_nums.push_back(static_cast<int>(idx + 1));
        }
        json result = numeric_evaluate_known_cpp(known_qs, known_parts, known_nums, store_path, "");

        json program = json::array();
        for (const auto &v : result.at("visits")) {
            for (const auto &n : v.at("nodes")) program.push_back(n.at("operation"));
        }

        bool full = (known.size() == qs->size());
        json missing_indices = json::array();
        json missing_questions = json::array();
        json known_indices = json::array();
        json slot_answers = json::array();
        for (size_t i = 0; i < qs->size(); ++i) slot_answers.push_back(nullptr);
        for (size_t k = 0; k < known.size(); ++k) {
            known_indices.push_back(known[k]);
            slot_answers[known[k]] = result.at("answers").at(k);
        }
        for (size_t i = 0; i < qs->size(); ++i) {
            if (!parts[i].graph) {
                missing_indices.push_back(i);
                missing_questions.push_back((*qs)[i]);
            }
        }

        std::string reason =
            std::to_string(result.at("numeric_transfers").size()) +
            " observed inter-pathway transfers across the independently bound questions.";

        json out = {
            {"variant", "numeric_pair"},
            {"skill", "percentage_change"},
            {"accepted", full},
            {"partial", !full},
            {"route", full ? "moc" : "hybrid"},
            {"route_kind", full ? "anpm_only" : "hybrid_subtasks"},
            {"execution_route", full ? "ANPM only" : "ANPM + Inkling \xc2\xb7 independent clauses"},
            {"answer", full ? result.at("answer") : json(nullptr)},
            {"answers", std::move(slot_answers)},
            {"questions", *qs},
            {"known_indices", std::move(known_indices)},
            {"missing_indices", std::move(missing_indices)},
            {"missing_questions", std::move(missing_questions)},
            {"context_trace", std::move(result)},
            {"program", std::move(program)},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"reason", reason},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_numeric_discover_links(const char *store_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        json out = numeric_discover_links_cpp(store_path);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
