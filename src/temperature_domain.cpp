#include "domains_core_internal.hpp"

#include <mutex>

namespace anpm::domains {

namespace {

constexpr const char *kTempFallbackBank =
    "210e79faa5a61e78e148f8dd287372a7ac5d57acd9e1785aa541267543be273f";

bool consume_ci(std::string_view s, size_t &pos, std::string_view lit) {
    if (pos + lit.size() > s.size()) return false;
    if (!iequals_ascii(s.substr(pos, lit.size()), lit)) return false;
    pos += lit.size();
    return true;
}

bool consume_spaces_req(std::string_view s, size_t &pos) {
    size_t start = pos;
    while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
    return pos > start;
}

void consume_spaces_opt(std::string_view s, size_t &pos) {
    while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
}

/* Match NUMBER = [+-]?[0-9]{1,6}(?:\.[0-9]{1,6})? */
bool match_temp_number(std::string_view s, size_t &pos, std::string &num_out) {
    size_t p = pos;
    if (p < s.size() && (s[p] == '+' || s[p] == '-')) ++p;
    size_t dstart = p;
    while (p < s.size() && is_ascii_digit(s[p]) && (p - dstart) < 6) ++p;
    if (p == dstart) return false;
    // Python regex [0-9]{1,6} won't fail on a 7th digit unless fullmatch fails later,
    // wait: if there are >6 digits, backtracking won't allow next token to be digit
    // because unit starts with non-digit; still ensure next char is not a digit!
    if (p < s.size() && is_ascii_digit(s[p])) return false;
    if (p < s.size() && s[p] == '.') {
        size_t fstart = p + 1;
        size_t q = fstart;
        while (q < s.size() && is_ascii_digit(s[q]) && (q - fstart) < 6) ++q;
        if (q > fstart && (q == s.size() || !is_ascii_digit(s[q]))) {
            p = q;
        }
    }
    num_out.assign(s.substr(pos, p - pos));
    pos = p;
    return true;
}

/* Match UNIT = (?:degrees?\s+|°\s*)?(?:celsius|fahrenheit|[cf]) (case-insensitive) */
bool match_temp_unit(std::string_view s, size_t &pos, char &unit_out) {
    size_t p = pos;
    // Optional prefix: "degrees " | "degree " | "°" + optional spaces
    {
        size_t q = p;
        if (consume_ci(s, q, "degrees") && consume_spaces_req(s, q)) {
            p = q;
        } else {
            q = p;
            if (consume_ci(s, q, "degree") && consume_spaces_req(s, q)) {
                p = q;
            } else if (p + 2 <= s.size() && static_cast<unsigned char>(s[p]) == 0xC2 &&
                       static_cast<unsigned char>(s[p + 1]) == 0xB0) {
                p += 2;
                consume_spaces_opt(s, p);
            }
        }
    }
    if (consume_ci(s, p, "celsius")) {
        unit_out = 'C';
        pos = p;
        return true;
    }
    if (consume_ci(s, p, "fahrenheit")) {
        unit_out = 'F';
        pos = p;
        return true;
    }
    if (p < s.size() && (ascii_tolower_char(s[p]) == 'c' || ascii_tolower_char(s[p]) == 'f')) {
        unit_out = ascii_toupper_char(s[p]);
        pos = p + 1;
        return true;
    }
    return false;
}

/* Match optional WORK + optional [.?!] to end of string */
bool match_temp_work_and_end(std::string_view s, size_t pos, bool &worked_out) {
    auto finish_punct = [&](size_t p) -> bool {
        if (p == s.size()) return true;
        if (p + 1 == s.size() && (s[p] == '.' || s[p] == '?' || s[p] == '!')) return true;
        return false;
    };
    // Try without WORK first
    if (finish_punct(pos)) {
        worked_out = false;
        return true;
    }
    // Try with WORK: (?:\s*,?\s+and\s+|[.?!]\s+)(?:explain (?:how you converted it|the conversion)|show (?:your|the) (?:work|calculation))
    size_t p = pos;
    bool sep_ok = false;
    {
        size_t q = p;
        size_t ws0 = q;
        consume_spaces_opt(s, q);
        bool had_ws = (q > ws0);
        if (q < s.size() && s[q] == ',') {
            ++q;
            had_ws = consume_spaces_req(s, q);
        }
        if (had_ws && consume_ci(s, q, "and") && consume_spaces_req(s, q)) {
            p = q;
            sep_ok = true;
        }
    }
    if (!sep_ok) {
        size_t q = p;
        if (q < s.size() && (s[q] == '.' || s[q] == '?' || s[q] == '!')) {
            ++q;
            if (consume_spaces_req(s, q)) {
                p = q;
                sep_ok = true;
            }
        }
    }
    if (!sep_ok) return false;
    static constexpr std::array<std::string_view, 6> kWorkPhrases = {
        "explain how you converted it",
        "explain the conversion",
        "show your work",
        "show your calculation",
        "show the work",
        "show the calculation",
    };
    for (auto phrase : kWorkPhrases) {
        size_t q = p;
        if (consume_ci(s, q, phrase) && finish_punct(q)) {
            worked_out = true;
            return true;
        }
    }
    return false;
}

std::optional<json> temp_bind_cpp(std::string_view prompt) {
    std::string text = collapse_ws(prompt);
    std::string_view sv = text;

    auto finish = [&](const std::string &num, char src, char dst, bool worked) -> std::optional<json> {
        if (src == dst) return std::nullopt;
        return json{
            {"number", num},
            {"source_unit", std::string(1, src)},
            {"target_unit", std::string(1, dst)},
            {"presentation", worked ? "worked" : "value"},
        };
    };

    // Pattern 1: (?:the (?:dial|thermometer) reads|the temperature is)\s+{SOURCE}[.]\s+(?:give|tell me) the {TARGET} equivalent
    {
        size_t p = 0;
        bool matched_head = consume_ci(sv, p, "the dial reads") ||
                            consume_ci(sv, p, "the thermometer reads") ||
                            consume_ci(sv, p, "the temperature is");
        if (matched_head && consume_spaces_req(sv, p)) {
            std::string num;
            char src = 0, dst = 0;
            if (match_temp_number(sv, p, num)) {
                consume_spaces_opt(sv, p);
                if (match_temp_unit(sv, p, src) && p < sv.size() && sv[p] == '.') {
                    ++p;
                    if (consume_spaces_req(sv, p) &&
                        (consume_ci(sv, p, "give") || consume_ci(sv, p, "tell me")) &&
                        consume_ci(sv, p, " the ") && match_temp_unit(sv, p, dst) &&
                        consume_ci(sv, p, " equivalent")) {
                        bool worked = false;
                        if (match_temp_work_and_end(sv, p, worked)) {
                            return finish(num, src, dst, worked);
                        }
                    }
                }
            }
        }
    }

    // Pattern 2: (?:please\s+)?convert\s+{SOURCE}\s+(?:to|into)\s+{TARGET}
    {
        size_t p = 0;
        size_t q = 0;
        if (consume_ci(sv, q, "please") && consume_spaces_req(sv, q)) p = q;
        if (consume_ci(sv, p, "convert") && consume_spaces_req(sv, p)) {
            std::string num;
            char src = 0, dst = 0;
            if (match_temp_number(sv, p, num)) {
                consume_spaces_opt(sv, p);
                if (match_temp_unit(sv, p, src) && consume_spaces_req(sv, p) &&
                    (consume_ci(sv, p, "into") || consume_ci(sv, p, "to")) &&
                    consume_spaces_req(sv, p) && match_temp_unit(sv, p, dst)) {
                    bool worked = false;
                    if (match_temp_work_and_end(sv, p, worked)) {
                        return finish(num, src, dst, worked);
                    }
                }
            }
        }
    }

    // Pattern 3: what is\s+{SOURCE}\s+in\s+{TARGET}
    {
        size_t p = 0;
        if (consume_ci(sv, p, "what is") && consume_spaces_req(sv, p)) {
            std::string num;
            char src = 0, dst = 0;
            if (match_temp_number(sv, p, num)) {
                consume_spaces_opt(sv, p);
                if (match_temp_unit(sv, p, src) && consume_spaces_req(sv, p) &&
                    consume_ci(sv, p, "in") && consume_spaces_req(sv, p) &&
                    match_temp_unit(sv, p, dst)) {
                    bool worked = false;
                    if (match_temp_work_and_end(sv, p, worked)) {
                        return finish(num, src, dst, worked);
                    }
                }
            }
        }
    }

    return std::nullopt;
}

json temp_contract_cpp(const json &bindings) {
    return json{
        {"domain", "temperature_conversion"},
        {"bank", temp_bank_digest()},
        {"policy", "temperature-teacher-v1"},
        {"source_unit", bindings.at("source_unit").get<std::string>()},
        {"target_unit", bindings.at("target_unit").get<std::string>()},
        {"format", bindings.at("presentation").get<std::string>()},
        {"arguments", json::array({"source temperature"})},
    };
}

std::vector<std::string> temp_compose_cpp(const json &bindings) {
    std::string src = bindings.at("source_unit").get<std::string>();
    std::string pres = bindings.at("presentation").get<std::string>();
    std::string render = (pres == "worked") ? "render_conversion_work" : "render_temperature";
    if (src == "C") return {"scale_to_fahrenheit", "add_fahrenheit_offset", render};
    if (src == "F") return {"remove_fahrenheit_offset", "scale_to_celsius", render};
    throw std::invalid_argument("Unsupported source temperature unit");
}

std::pair<std::string, BigRat> temp_execute_cpp(const std::vector<std::string> &program,
                                                const json &bindings, json *trace_out) {
    if (program != temp_compose_cpp(bindings)) {
        throw std::invalid_argument(
            "The stored operation sequence does not match the bound temperature contract.");
    }
    static const std::unordered_map<std::string, std::pair<std::string, std::string>> kTypes = {
        {"scale_to_fahrenheit", {"Celsius", "Fahrenheit difference"}},
        {"add_fahrenheit_offset", {"Fahrenheit difference", "Fahrenheit"}},
        {"remove_fahrenheit_offset", {"Fahrenheit", "Fahrenheit difference"}},
        {"scale_to_celsius", {"Fahrenheit difference", "Celsius"}},
    };
    BigRat start = BigRat::parse(bindings.at("number").get<std::string>());
    BigRat value = start;
    if (trace_out) *trace_out = json::array();
    for (const auto &op : program) {
        BigRat before = value;
        if (op == "scale_to_fahrenheit") {
            value = value * BigRat(9, 5);
        } else if (op == "add_fahrenheit_offset") {
            value = value + BigRat(32);
        } else if (op == "remove_fahrenheit_offset") {
            value = value - BigRat(32);
        } else if (op == "scale_to_celsius") {
            value = value * BigRat(5, 9);
        } else {
            std::string src = bindings.at("source_unit").get<std::string>();
            std::string dst = bindings.at("target_unit").get<std::string>();
            std::string a = start.display();
            std::string b = value.display();
            std::string answer = a + " \xc2\xb0" + src + " = " + b + " \xc2\xb0" + dst + ".";
            if (op == "render_conversion_work") {
                std::string expr = (src == "C") ? ("(" + a + " \xc3\x97 9/5) + 32")
                                                : ("(" + a + " \xe2\x88\x92 32) \xc3\x97 5/9");
                answer += " " + expr + " = " + b + ".";
            }
            if (trace_out) {
                trace_out->push_back(json{
                    {"op", op},
                    {"details",
                     {{"input_type", "source and converted temperature"},
                      {"input_value", json::array({a, b})},
                      {"output_type", "text"},
                      {"output_value", answer},
                      {"source", "supplied skill"}}},
                });
            }
            return {answer, value};
        }
        if (trace_out) {
            const auto &[first, last] = kTypes.at(op);
            trace_out->push_back(json{
                {"op", op},
                {"details",
                 {{"input_type", first},
                  {"input_value", before.display()},
                  {"output_type", last},
                  {"output_value", value.display()},
                  {"source", "supplied skill"}}},
            });
        }
    }
    throw std::invalid_argument("Temperature program missing render step");
}

BigRat temp_oracle_cpp(const std::string &source, const BigRat &x) {
    if (source == "C") {
        return BigRat(32) + (x - BigRat(0)) * BigRat(180, 100);
    }
    return BigRat(0) + (x - BigRat(32)) * BigRat(100, 180);
}

/* Exact recursive-descent parser for moc_temperature.arithmetic(text, values) */
class ArithParser {
public:
    std::string_view src;
    size_t pos = 0;
    size_t ast_nodes = 1; // outer ast.Expression
    const std::map<std::string, BigRat> &values;

    ArithParser(std::string_view s, const std::map<std::string, BigRat> &v)
        : src(s), values(v) {}

    void skip_ws() {
        while (pos < src.size() && is_ascii_space(src[pos])) ++pos;
    }

    void add_nodes(size_t n) {
        ast_nodes += n;
        if (ast_nodes > 45) throw RejectionError("Teacher expression exceeds the proof grammar");
    }

    BigRat parse_all() {
        skip_ws();
        BigRat val = parse_expr();
        skip_ws();
        if (pos != src.size()) throw RejectionError("Invalid arithmetic in teacher explanation");
        return val;
    }

    BigRat parse_expr() {
        BigRat left = parse_term();
        for (;;) {
            skip_ws();
            if (pos < src.size() && (src[pos] == '+' || src[pos] == '-')) {
                char op = src[pos++];
                add_nodes(2); // BinOp + Add/Sub
                BigRat right = parse_term();
                left = (op == '+') ? (left + right) : (left - right);
            } else {
                break;
            }
        }
        return left;
    }

    BigRat parse_term() {
        BigRat left = parse_unary();
        for (;;) {
            skip_ws();
            if (pos < src.size() && (src[pos] == '*' || src[pos] == '/')) {
                char op = src[pos++];
                // Reject '//' or '**'
                if (pos < src.size() && src[pos] == op) {
                    throw RejectionError("Unsupported teacher arithmetic");
                }
                add_nodes(2); // BinOp + Mult/Div
                BigRat right = parse_unary();
                if (op == '/') {
                    if (right.is_zero()) throw std::domain_error("Division by zero");
                    left = left / right;
                } else {
                    left = left * right;
                }
            } else {
                break;
            }
        }
        return left;
    }

    BigRat parse_unary() {
        skip_ws();
        if (pos < src.size() && (src[pos] == '+' || src[pos] == '-')) {
            char op = src[pos++];
            add_nodes(2); // UnaryOp + UAdd/USub
            BigRat x = parse_unary();
            return (op == '+') ? x : -x;
        }
        return parse_primary();
    }

    BigRat parse_primary() {
        skip_ws();
        if (pos >= src.size()) throw RejectionError("Invalid arithmetic in teacher explanation");
        char c = src[pos];
        if (c == '(') {
            ++pos;
            BigRat v = parse_expr();
            skip_ws();
            if (pos >= src.size() || src[pos] != ')')
                throw RejectionError("Invalid arithmetic in teacher explanation");
            ++pos;
            return v;
        }
        if (c == 'C' || c == 'F') {
            size_t start = pos;
            while (pos < src.size() && (src[pos] == 'C' || src[pos] == 'F')) ++pos;
            std::string name(src.substr(start, pos - start));
            add_nodes(2); // Name + Load
            auto it = values.find(name);
            if (it == values.end()) throw RejectionError("Unsupported teacher arithmetic");
            return it->second;
        }
        if (is_ascii_digit(c) || c == '.') {
            size_t start = pos;
            bool has_dot = false;
            size_t int_digits = 0;
            size_t frac_digits = 0;
            while (pos < src.size() && is_ascii_digit(src[pos])) {
                ++int_digits;
                ++pos;
            }
            if (pos < src.size() && src[pos] == '.') {
                has_dot = true;
                ++pos;
                while (pos < src.size() && is_ascii_digit(src[pos])) {
                    ++frac_digits;
                    ++pos;
                }
            }
            if (int_digits == 0 && frac_digits == 0)
                throw RejectionError("Invalid arithmetic in teacher explanation");
            std::string_view lit = src.substr(start, pos - start);
            // Python 3 forbids leading zeros on integer literals (e.g. 05), except 0/00? Actually 00 is ok, 05 is not.
            if (!has_dot && lit.size() > 1 && lit[0] == '0') {
                bool all_zero = true;
                for (char d : lit)
                    if (d != '0') all_zero = false;
                if (!all_zero) throw RejectionError("Invalid arithmetic in teacher explanation");
            }
            add_nodes(1); // Constant
            return BigRat::parse(lit);
        }
        throw RejectionError("Invalid arithmetic in teacher explanation");
    }
};

std::string replace_word_ci(std::string_view text, std::string_view word, std::string_view repl) {
    std::string out;
    out.reserve(text.size());
    size_t i = 0;
    while (i < text.size()) {
        if ((i == 0 || !is_ascii_word(text[i - 1])) && i + word.size() <= text.size() &&
            iequals_ascii(text.substr(i, word.size()), word) &&
            (i + word.size() == text.size() || !is_ascii_word(text[i + word.size()]))) {
            out.append(repl);
            i += word.size();
        } else {
            out.push_back(text[i]);
            ++i;
        }
    }
    return out;
}

/* Match term = (NUMBER(?:/[0-9]+)?)\s*°?\s*([CF]) */
bool match_teacher_term(std::string_view s, size_t &pos, std::string &num_out, char &unit_out) {
    size_t p = pos;
    std::string base;
    if (!match_temp_number(s, p, base)) return false;
    if (p < s.size() && s[p] == '/') {
        size_t q = p + 1;
        size_t dstart = q;
        while (q < s.size() && is_ascii_digit(s[q])) ++q;
        if (q == dstart) return false;
        base.push_back('/');
        base.append(s.substr(dstart, q - dstart));
        p = q;
    }
    consume_spaces_opt(s, p);
    if (p + 2 <= s.size() && static_cast<unsigned char>(s[p]) == 0xC2 &&
        static_cast<unsigned char>(s[p + 1]) == 0xB0) {
        p += 2;
    }
    consume_spaces_opt(s, p);
    if (p >= s.size() || (s[p] != 'C' && s[p] != 'F')) return false;
    unit_out = s[p++];
    num_out = std::move(base);
    pos = p;
    return true;
}

std::string strip_all_ws(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    for (char c : s) {
        if (!is_ascii_space(c)) out.push_back(c);
    }
    return out;
}

void check_temp_teacher(std::string_view answer, const json &bindings, const BigRat &expected) {
    char src = bindings.at("source_unit").get<std::string>().at(0);
    char dst = bindings.at("target_unit").get<std::string>().at(0);
    std::string num_str = bindings.at("number").get<std::string>();
    BigRat x = BigRat::parse(num_str);

    std::string text = replace_all(answer, "**", "");
    text = replace_all(text, "\xc3\x97", "*");
    text = replace_all(text, "\xc3\xb7", "/");
    text = replace_all(text, "\xe2\x88\x92", "-");
    text = replace_word_ci(text, "celsius", "C");
    text = replace_word_ci(text, "fahrenheit", "F");

    // Split on [;\n]+ | (?<!\.)\.(?=\s|$)
    std::vector<std::string> parts;
    size_t start = 0;
    for (size_t i = 0; i < text.size();) {
        if (text[i] == ';' || text[i] == '\n') {
            parts.push_back(text.substr(start, i - start));
            while (i < text.size() && (text[i] == ';' || text[i] == '\n')) ++i;
            start = i;
        } else if (text[i] == '.' && (i == 0 || text[i - 1] != '.') &&
                   (i + 1 == text.size() || is_ascii_space(text[i + 1]))) {
            parts.push_back(text.substr(start, i - start));
            ++i;
            start = i;
        } else {
            ++i;
        }
    }
    parts.push_back(text.substr(start));

    const std::set<std::string> methods_c = {"C*9/5+32", "C*1.8+32", "9/5*C+32", "1.8*C+32"};
    const std::set<std::string> methods_f = {"(F-32)*5/9", "(F-32)/1.8"};
    const auto &methods = (src == 'C') ? methods_c : methods_f;

    bool target_seen = false;
    bool method_seen = false;

    for (auto &raw_part : parts) {
        std::string part = trim_ws(raw_part);
        // Strip leading (?:conversion:|formula:|then\s+)\s* (case-insensitive)
        {
            size_t p = 0;
            if (consume_ci(part, p, "conversion:") || consume_ci(part, p, "formula:")) {
                consume_spaces_opt(part, p);
                part = trim_ws(std::string_view(part).substr(p));
            } else {
                p = 0;
                if (consume_ci(part, p, "then") && consume_spaces_req(part, p)) {
                    part = trim_ws(std::string_view(part).substr(p));
                }
            }
        }
        if (part.empty()) continue;

        // Try pair: term \s*=\s* term, or solo: term
        std::vector<std::pair<std::string, char>> matched_terms;
        {
            size_t p = 0;
            std::string n1, n2;
            char u1 = 0, u2 = 0;
            if (match_teacher_term(part, p, n1, u1)) {
                if (p == part.size()) {
                    matched_terms.emplace_back(n1, u1);
                } else {
                    consume_spaces_opt(part, p);
                    if (p < part.size() && part[p] == '=') {
                        ++p;
                        consume_spaces_opt(part, p);
                        if (match_teacher_term(part, p, n2, u2) && p == part.size()) {
                            matched_terms.emplace_back(n1, u1);
                            matched_terms.emplace_back(n2, u2);
                        }
                    }
                }
            }
        }
        if (!matched_terms.empty()) {
            for (const auto &[number, label] : matched_terms) {
                BigRat parsed;
                try {
                    parsed = BigRat::parse(number);
                } catch (const std::exception &) {
                    throw RejectionError("Invalid arithmetic in teacher explanation");
                }
                const BigRat &want = (label == src) ? x : expected;
                if (parsed != want) {
                    throw RejectionError("Conflicting temperature in teacher answer");
                }
                if (label == dst) target_seen = true;
            }
            continue;
        }

        // Split on '='
        std::vector<std::string> expressions;
        size_t pos = 0;
        for (;;) {
            size_t eq = part.find('=', pos);
            if (eq == std::string::npos) {
                expressions.push_back(trim_ws(std::string_view(part).substr(pos)));
                break;
            }
            expressions.push_back(trim_ws(std::string_view(part).substr(pos, eq - pos)));
            pos = eq + 1;
        }
        if (expressions.size() < 2 ||
            std::any_of(expressions.begin(), expressions.end(),
                        [](const std::string &s) { return s.empty(); })) {
            throw RejectionError("Teacher explanation falls outside the equation verifier");
        }
        std::string compact = strip_all_ws(expressions[1]);
        std::string src_s(1, src);
        compact = replace_all(compact, "(" + src_s + "*9/5)", src_s + "*9/5");
        if (expressions.size() == 2 && expressions[0] == std::string(1, dst) &&
            methods.count(compact)) {
            method_seen = true;
            continue;
        }
        std::vector<BigRat> results;
        results.reserve(expressions.size());
        try {
            for (const auto &e : expressions) {
                results.push_back(eval_arithmetic_expr(e, {}));
            }
        } catch (const RejectionError &) {
            throw;
        } catch (const std::exception &) {
            throw RejectionError("Invalid arithmetic in teacher explanation");
        }
        for (size_t i = 1; i < results.size(); ++i) {
            if (results[i] != results[0]) {
                throw RejectionError("Incorrect arithmetic in teacher explanation");
            }
        }
        std::string decoded = strip_all_ws(expressions[0]);
        for (const auto &form : methods) {
            if (decoded == replace_all(form, src_s, num_str) && results[0] == expected) {
                method_seen = true;
            }
        }
    }

    if (!target_seen ||
        (bindings.at("presentation").get<std::string>() == "worked" && !method_seen)) {
        throw RejectionError(
            "A verified target-unit result and any requested conversion method are required");
    }
}

} // namespace

std::string temp_bank_digest() {
    return "210e79faa5a61e78e148f8dd287372a7ac5d57acd9e1785aa541267543be273f";
}

BigRat eval_arithmetic_expr(std::string_view text, const std::map<std::string, BigRat> &values) {
    if (text.size() > 110) throw RejectionError("Unrecognized expression in teacher explanation");
    for (char c : text) {
        if (!(c == 'C' || c == 'F' || is_ascii_digit(c) || c == '+' || c == '*' || c == '/' ||
              c == '.' || c == '(' || c == ')' || c == '-' || is_ascii_space(c))) {
            throw RejectionError("Unrecognized expression in teacher explanation");
        }
    }
    std::string trimmed = trim_ws(text);
    ArithParser parser(trimmed, values);
    return parser.parse_all();
}

} // namespace anpm::domains

/* ============================================================================
 * C ABI Exports
 * ============================================================================ */

using namespace anpm::domains;

extern "C" {

int anpm_temp_bind(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto b = temp_bind_cpp(prompt);
        if (!b) return 0;
        *json_out = dup_string(b->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_temp_contract(const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!skill_json || !json_out) throw std::invalid_argument("Null argument");
        json b = json::parse(skill_json);
        *json_out = dup_string(temp_contract_cpp(b).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_temp_compose(const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!skill_json || !json_out) throw std::invalid_argument("Null argument");
        json b = json::parse(skill_json);
        *json_out = dup_string(json(temp_compose_cpp(b)).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_temp_execute(const char *program_json, const char *skill_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!program_json || !skill_json || !json_out) throw std::invalid_argument("Null argument");
        auto program = json::parse(program_json).get<std::vector<std::string>>();
        json bindings = json::parse(skill_json);
        json trace;
        auto [answer, value] = temp_execute_cpp(program, bindings, &trace);
        json out = {
            {"answer", answer},
            {"value", value.display()},
            {"numerator", value.num.to_string()},
            {"denominator", value.den.to_string()},
            {"trace", std::move(trace)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_temp_validate(const char *candidate_json, const char *skill_json,
                       const char *ordinary_json, char **evidence_json_out) {
    clear_error();
    if (evidence_json_out) *evidence_json_out = nullptr;
    try {
        if (!candidate_json || !skill_json || !ordinary_json || !evidence_json_out)
            throw std::invalid_argument("Null argument");
        auto program = json::parse(candidate_json).get<std::vector<std::string>>();
        json bindings = json::parse(skill_json);
        json teacher = json::parse(ordinary_json);

        if (teacher.value("route", "") != "inkling" || teacher.value("prompt_rows", 0) <= 0) {
            throw RejectionError("Expected ordinary Inkling inference with evaluated positions");
        }
        std::string src = bindings.at("source_unit").get<std::string>();
        BigRat expected = temp_oracle_cpp(src, BigRat::parse(bindings.at("number").get<std::string>()));
        std::string teacher_answer = teacher.at("answer").get<std::string>();
        check_temp_teacher(teacher_answer, bindings, expected);

        auto [_, val] = temp_execute_cpp(program, bindings, nullptr);
        if (val != expected) {
            throw RejectionError("Skill result differs from the independent two-point oracle");
        }
        static constexpr std::array<const char *, 4> kChecks = {"-40", "0", "22.5", "100"};
        json checks = json::array();
        for (const char *n : kChecks) {
            json changed = bindings;
            changed["number"] = n;
            auto [__, res] = temp_execute_cpp(program, changed, nullptr);
            if (res != temp_oracle_cpp(src, BigRat::parse(n))) {
                throw RejectionError("Skill failed a changed-input check");
            }
            checks.push_back(json{
                {"number", n},
                {"source_unit", src},
                {"expected", res.display()},
            });
        }
        json evidence = {
            {"teacher_request_id", teacher.at("id")},
            {"teacher_finish", "eos"},
            {"validated_at_utc", iso_utc_now()},
            {"teacher_answer_sha256", sha256_hex(teacher_answer)},
            {"oracle",
             "exact two-point interpolation from 0 \xc2\xb0" "C = 32 \xc2\xb0" "F and 100 \xc2\xb0" "C = 212 \xc2\xb0" "F"},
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

} // extern "C"
