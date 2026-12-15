#include "portable_internal.hpp"

#include <openssl/sha.h>
#include <zlib.h>

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <limits>
#include <memory>
#include <mutex>
#include <regex>
#include <set>
#include <sstream>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_map>
#include <unordered_set>

namespace anpm::portable_detail {

namespace {

thread_local std::string g_portable_error;
thread_local int g_portable_errno = 0;

/* ---------- Strict JSON SAX Parser ---------- */

struct StrictJsonSax : nlohmann::json_sax<json> {
    static constexpr size_t kMaxDepth = 128;

    struct Frame {
        json container;
        std::string current_key;
        bool is_object = false;
        bool expect_value = false;
    };

    std::vector<Frame> stack;
    json root;
    bool has_root = false;
    std::string error_msg;

    bool push_value(json &&v) {
        if (stack.empty()) {
            if (has_root) {
                error_msg = "Unexpected extra JSON value";
                return false;
            }
            root = std::move(v);
            has_root = true;
            return true;
        }
        auto &top = stack.back();
        if (top.is_object) {
            if (!top.expect_value) {
                error_msg = "Malformed JSON object";
                return false;
            }
            top.container.emplace(std::move(top.current_key), std::move(v));
            top.expect_value = false;
        } else {
            top.container.push_back(std::move(v));
        }
        return true;
    }

    bool null() override { return push_value(json(nullptr)); }
    bool boolean(bool val) override { return push_value(json(val)); }
    bool number_integer(number_integer_t val) override { return push_value(json(val)); }
    bool number_unsigned(number_unsigned_t val) override { return push_value(json(val)); }
    bool number_float(number_float_t val, const string_t &) override {
        if (!std::isfinite(val)) {
            error_msg = "Teacher JSON contains a non-finite value";
            return false;
        }
        return push_value(json(val));
    }
    bool string(string_t &val) override { return push_value(json(val)); }
    bool binary(binary_t &val) override { return push_value(json(val)); }

    bool start_object(std::size_t) override {
        if (stack.size() >= kMaxDepth) {
            error_msg = "JSON exceeds maximum nesting depth";
            return false;
        }
        stack.push_back(Frame{json::object(), {}, true, false});
        return true;
    }

    bool key(string_t &val) override {
        if (stack.empty() || !stack.back().is_object) {
            error_msg = "Unexpected JSON key";
            return false;
        }
        auto &top = stack.back();
        if (top.container.contains(val)) {
            error_msg = "JSON contains a duplicate property";
            return false;
        }
        top.current_key = val;
        top.expect_value = true;
        return true;
    }

    bool end_object() override {
        if (stack.empty() || !stack.back().is_object) {
            error_msg = "Mismatched JSON object end";
            return false;
        }
        json finished = std::move(stack.back().container);
        stack.pop_back();
        return push_value(std::move(finished));
    }

    bool start_array(std::size_t) override {
        if (stack.size() >= kMaxDepth) {
            error_msg = "JSON exceeds maximum nesting depth";
            return false;
        }
        stack.push_back(Frame{json::array(), {}, false, false});
        return true;
    }

    bool end_array() override {
        if (stack.empty() || stack.back().is_object) {
            error_msg = "Mismatched JSON array end";
            return false;
        }
        json finished = std::move(stack.back().container);
        stack.pop_back();
        return push_value(std::move(finished));
    }

    bool parse_error(std::size_t, const std::string &, const nlohmann::detail::exception &ex) override {
        if (error_msg.empty()) error_msg = ex.what();
        return false;
    }
};

/* ---------- Local JSON Schema Validator (Draft 2020-12 subset) ---------- */

void check_schema_local_only(const json &obj, size_t depth) {
    if (depth > 64)
        throw std::invalid_argument("Invalid teacher response schema");
    if (obj.is_object()) {
        for (auto it = obj.begin(); it != obj.end(); ++it) {
            const std::string &k = it.key();
            const json &v = it.value();
            if (k == "$ref" || k == "$dynamicRef") {
                if (!v.is_string() || v.get_ref<const std::string &>().empty() ||
                    v.get_ref<const std::string &>()[0] != '#')
                    throw std::invalid_argument("Teacher schemas permit only local references");
            }
            if (k == "$id") {
                if (!v.is_string() || v.get_ref<const std::string &>().empty() ||
                    v.get_ref<const std::string &>()[0] != '#')
                    throw std::invalid_argument("External schema identifiers are unsupported");
            }
            check_schema_local_only(v, depth + 1);
        }
    } else if (obj.is_array()) {
        for (const auto &el : obj) check_schema_local_only(el, depth + 1);
    }
}

const json *resolve_local_ref(const json &root, std::string_view ref) {
    if (ref == "#") return &root;
    if (ref.size() < 2 || ref[0] != '#' || ref[1] != '/') return nullptr;
    const json *cur = &root;
    size_t pos = 2;
    while (pos <= ref.size()) {
        size_t slash = ref.find('/', pos);
        std::string_view raw = (slash == std::string_view::npos)
                                   ? ref.substr(pos)
                                   : ref.substr(pos, slash - pos);
        std::string token;
        token.reserve(raw.size());
        for (size_t i = 0; i < raw.size(); ++i) {
            if (raw[i] == '~' && i + 1 < raw.size()) {
                if (raw[i + 1] == '1') { token.push_back('/'); ++i; continue; }
                if (raw[i + 1] == '0') { token.push_back('~'); ++i; continue; }
            }
            token.push_back(raw[i]);
        }
        if (cur->is_object()) {
            auto it = cur->find(token);
            if (it == cur->end()) return nullptr;
            cur = &(*it);
        } else if (cur->is_array()) {
            char *endp = nullptr;
            unsigned long idx = std::strtoul(token.c_str(), &endp, 10);
            if (!endp || *endp != '\0' || idx >= cur->size()) return nullptr;
            cur = &cur->at(idx);
        } else {
            return nullptr;
        }
        if (slash == std::string_view::npos) break;
        pos = slash + 1;
    }
    return cur;
}

bool match_json_type(const json &v, std::string_view t) {
    if (t == "null") return v.is_null();
    if (t == "boolean") return v.is_boolean();
    if (t == "string") return v.is_string();
    if (t == "array") return v.is_array();
    if (t == "object") return v.is_object();
    if (t == "number") return v.is_number() && !v.is_boolean();
    if (t == "integer") {
        if (v.is_boolean()) return false;
        if (v.is_number_integer() || v.is_number_unsigned()) return true;
        if (v.is_number_float()) {
            double d = v.get<double>();
            return std::isfinite(d) && std::floor(d) == d;
        }
        return false;
    }
    return false;
}

bool validate_against_schema(const json &v, const json &s, const json &root, size_t depth) {
    if (depth > 64) return false;
    if (s.is_boolean()) return s.get<bool>();
    if (!s.is_object()) return false;

    if (auto it = s.find("$ref"); it != s.end()) {
        if (!it->is_string()) return false;
        const json *target = resolve_local_ref(root, it->get_ref<const std::string &>());
        if (!target || !validate_against_schema(v, *target, root, depth + 1)) return false;
    }
    if (auto it = s.find("type"); it != s.end()) {
        if (it->is_string()) {
            if (!match_json_type(v, it->get_ref<const std::string &>())) return false;
        } else if (it->is_array()) {
            bool ok = false;
            for (const auto &el : *it) {
                if (el.is_string() && match_json_type(v, el.get_ref<const std::string &>())) {
                    ok = true;
                    break;
                }
            }
            if (!ok) return false;
        } else {
            return false;
        }
    }
    if (auto it = s.find("const"); it != s.end()) {
        if (v != *it) return false;
    }
    if (auto it = s.find("enum"); it != s.end()) {
        if (!it->is_array()) return false;
        bool ok = false;
        for (const auto &el : *it) {
            if (v == el) { ok = true; break; }
        }
        if (!ok) return false;
    }
    if (auto it = s.find("allOf"); it != s.end()) {
        if (!it->is_array()) return false;
        for (const auto &sub : *it)
            if (!validate_against_schema(v, sub, root, depth + 1)) return false;
    }
    if (auto it = s.find("anyOf"); it != s.end()) {
        if (!it->is_array()) return false;
        bool ok = false;
        for (const auto &sub : *it) {
            if (validate_against_schema(v, sub, root, depth + 1)) { ok = true; break; }
        }
        if (!ok) return false;
    }
    if (auto it = s.find("oneOf"); it != s.end()) {
        if (!it->is_array()) return false;
        int matched = 0;
        for (const auto &sub : *it)
            if (validate_against_schema(v, sub, root, depth + 1)) ++matched;
        if (matched != 1) return false;
    }
    if (auto it = s.find("not"); it != s.end()) {
        if (validate_against_schema(v, *it, root, depth + 1)) return false;
    }

    if (v.is_object()) {
        if (auto it = s.find("minProperties"); it != s.end() && it->is_number_unsigned()) {
            if (v.size() < it->get<size_t>()) return false;
        }
        if (auto it = s.find("maxProperties"); it != s.end() && it->is_number_unsigned()) {
            if (v.size() > it->get<size_t>()) return false;
        }
        if (auto it = s.find("required"); it != s.end()) {
            if (!it->is_array()) return false;
            for (const auto &req : *it) {
                if (!req.is_string() || !v.contains(req.get_ref<const std::string &>()))
                    return false;
            }
        }
        const json *props = nullptr;
        if (auto it = s.find("properties"); it != s.end() && it->is_object())
            props = &(*it);
        const json *addl = nullptr;
        if (auto it = s.find("additionalProperties"); it != s.end())
            addl = &(*it);
        for (auto kv = v.begin(); kv != v.end(); ++kv) {
            if (props && props->contains(kv.key())) {
                if (!validate_against_schema(kv.value(), (*props)[kv.key()], root, depth + 1))
                    return false;
            } else if (addl) {
                if (!validate_against_schema(kv.value(), *addl, root, depth + 1))
                    return false;
            }
        }
    }

    if (v.is_array()) {
        if (auto it = s.find("minItems"); it != s.end() && it->is_number_unsigned()) {
            if (v.size() < it->get<size_t>()) return false;
        }
        if (auto it = s.find("maxItems"); it != s.end() && it->is_number_unsigned()) {
            if (v.size() > it->get<size_t>()) return false;
        }
        if (auto it = s.find("uniqueItems"); it != s.end() && it->is_boolean() && it->get<bool>()) {
            for (size_t i = 0; i < v.size(); ++i)
                for (size_t j = i + 1; j < v.size(); ++j)
                    if (v[i] == v[j]) return false;
        }
        size_t prefix_count = 0;
        if (auto it = s.find("prefixItems"); it != s.end() && it->is_array()) {
            prefix_count = it->size();
            for (size_t i = 0; i < std::min(v.size(), prefix_count); ++i)
                if (!validate_against_schema(v[i], (*it)[i], root, depth + 1)) return false;
        }
        if (auto it = s.find("items"); it != s.end()) {
            for (size_t i = prefix_count; i < v.size(); ++i)
                if (!validate_against_schema(v[i], *it, root, depth + 1)) return false;
        }
    }

    if (v.is_string()) {
        size_t len = utf8_codepoints(v.get_ref<const std::string &>());
        if (auto it = s.find("minLength"); it != s.end() && it->is_number_unsigned()) {
            if (len < it->get<size_t>()) return false;
        }
        if (auto it = s.find("maxLength"); it != s.end() && it->is_number_unsigned()) {
            if (len > it->get<size_t>()) return false;
        }
        if (auto it = s.find("pattern"); it != s.end() && it->is_string()) {
            try {
                std::regex rx(it->get_ref<const std::string &>());
                if (!std::regex_search(v.get_ref<const std::string &>(), rx)) return false;
            } catch (const std::regex_error &) {
                return false;
            }
        }
    }

    if (v.is_number() && !v.is_boolean()) {
        double dv = v.get<double>();
        if (auto it = s.find("minimum"); it != s.end() && it->is_number() && !it->is_boolean()) {
            if (dv < it->get<double>()) return false;
        }
        if (auto it = s.find("maximum"); it != s.end() && it->is_number() && !it->is_boolean()) {
            if (dv > it->get<double>()) return false;
        }
        if (auto it = s.find("exclusiveMinimum");
            it != s.end() && it->is_number() && !it->is_boolean()) {
            if (dv <= it->get<double>()) return false;
        }
        if (auto it = s.find("exclusiveMaximum");
            it != s.end() && it->is_number() && !it->is_boolean()) {
            if (dv >= it->get<double>()) return false;
        }
        if (auto it = s.find("multipleOf"); it != s.end() && it->is_number() && !it->is_boolean()) {
            double m = it->get<double>();
            if (m <= 0.0) return false;
            double q = dv / m;
            if (std::fabs(q - std::round(q)) > 1e-9) return false;
        }
    }

    return true;
}

/* ---------- Bare Python Expression Parser (AST + Unparser + Diagnostic Walker) ---------- */

struct ExprNode {
    enum class Kind { Name, Int, Float, Unary, BinOp, Call };
    Kind kind;
    std::string text;      // identifier, number text, or op symbol
    std::string op_pyname; // Python AST op class name (Add, Sub, Mult, Div, FloorDiv, Mod, Pow, ...)
    std::vector<std::unique_ptr<ExprNode>> children;
};

struct ExprTok {
    enum class K { Ident, Int, Float, Op, LParen, RParen, Comma, End };
    K kind;
    std::string text;
};

const std::unordered_set<std::string> &python_keywords() {
    static const std::unordered_set<std::string> kw = {
        "False", "None", "True", "and", "as", "assert", "async", "await",
        "break", "class", "continue", "def", "del", "elif", "else", "except",
        "finally", "for", "from", "global", "if", "import", "in", "is",
        "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try",
        "while", "with", "yield",
    };
    return kw;
}

std::string trim_copy(std::string_view s) {
    size_t a = 0;
    while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    size_t b = s.size();
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return std::string(s.substr(a, b - a));
}

bool tokenize_expr(std::string_view raw, std::vector<ExprTok> &out, std::string &err) {
    std::string s = trim_copy(raw);
    if (s.empty()) {
        err = "unexpected EOF while parsing";
        return false;
    }
    int paren_depth = 0;
    size_t i = 0, n = s.size();
    while (i < n) {
        char c = s[i];
        if (c == ' ' || c == '\t' || c == '\r') { ++i; continue; }
        if (c == '\n') {
            if (paren_depth == 0) {
                err = "invalid syntax";
                return false;
            }
            ++i;
            continue;
        }
        if (c == '#') {
            while (i < n && s[i] != '\n') ++i;
            continue;
        }
        if (c == '(') { ++paren_depth; out.push_back({ExprTok::K::LParen, "("}); ++i; continue; }
        if (c == ')') {
            if (paren_depth == 0) { err = "unmatched ')'"; return false; }
            --paren_depth;
            out.push_back({ExprTok::K::RParen, ")"});
            ++i;
            continue;
        }
        if (c == ',') { out.push_back({ExprTok::K::Comma, ","}); ++i; continue; }
        if (c == '=' || c == ';' || c == ':' || c == '{' || c == '}' || c == '[' || c == ']') {
            err = "invalid syntax";
            return false;
        }
        // Two-char operators
        if (i + 1 < n) {
            std::string two = s.substr(i, 2);
            if (two == "//" || two == "**" || two == "<<" || two == ">>") {
                if (i + 2 < n && s[i + 2] == '=') { err = "invalid syntax"; return false; }
                out.push_back({ExprTok::K::Op, two});
                i += 2;
                continue;
            }
            if ((c == '+' || c == '-' || c == '*' || c == '/' || c == '%' || c == '&' || c == '|' || c == '^') &&
                s[i + 1] == '=') {
                err = "invalid syntax";
                return false;
            }
        }
        if (c == '+' || c == '-' || c == '*' || c == '/' || c == '%' || c == '&' || c == '|' || c == '^' || c == '~') {
            out.push_back({ExprTok::K::Op, std::string(1, c)});
            ++i;
            continue;
        }
        if (std::isdigit(static_cast<unsigned char>(c)) ||
            (c == '.' && i + 1 < n && std::isdigit(static_cast<unsigned char>(s[i + 1])))) {
            size_t start = i;
            bool is_float = (c == '.');
            if (is_float) ++i;
            while (i < n && std::isdigit(static_cast<unsigned char>(s[i]))) ++i;
            if (!is_float && i < n && s[i] == '.') {
                is_float = true;
                ++i;
                while (i < n && std::isdigit(static_cast<unsigned char>(s[i]))) ++i;
            }
            if (i < n && (s[i] == 'e' || s[i] == 'E')) {
                is_float = true;
                ++i;
                if (i < n && (s[i] == '+' || s[i] == '-')) ++i;
                size_t exp_start = i;
                while (i < n && std::isdigit(static_cast<unsigned char>(s[i]))) ++i;
                if (i == exp_start) { err = "invalid decimal literal"; return false; }
            }
            if (i < n && (std::isalpha(static_cast<unsigned char>(s[i])) || s[i] == '_')) {
                err = "invalid decimal literal";
                return false;
            }
            out.push_back({is_float ? ExprTok::K::Float : ExprTok::K::Int, s.substr(start, i - start)});
            continue;
        }
        if (std::isalpha(static_cast<unsigned char>(c)) || c == '_') {
            size_t start = i;
            while (i < n && (std::isalnum(static_cast<unsigned char>(s[i])) || s[i] == '_')) ++i;
            std::string id = s.substr(start, i - start);
            if (python_keywords().count(id)) {
                err = "invalid syntax";
                return false;
            }
            out.push_back({ExprTok::K::Ident, std::move(id)});
            continue;
        }
        err = "invalid syntax";
        return false;
    }
    if (paren_depth != 0) {
        err = "'(' was never closed";
        return false;
    }
    out.push_back({ExprTok::K::End, ""});
    return true;
}

std::string binop_pyname(std::string_view op) {
    if (op == "+") return "Add";
    if (op == "-") return "Sub";
    if (op == "*") return "Mult";
    if (op == "/") return "Div";
    if (op == "//") return "FloorDiv";
    if (op == "%") return "Mod";
    if (op == "**") return "Pow";
    if (op == "<<") return "LShift";
    if (op == ">>") return "RShift";
    if (op == "|") return "BitOr";
    if (op == "^") return "BitXor";
    if (op == "&") return "BitAnd";
    return "UnknownOp";
}

struct ExprParser {
    const std::vector<ExprTok> &toks;
    size_t pos = 0;
    size_t depth = 0;
    std::string err;

    const ExprTok &peek() const { return toks[pos]; }
    bool at_op(std::string_view op) const { return peek().kind == ExprTok::K::Op && peek().text == op; }

    std::unique_ptr<ExprNode> parse_all() {
        auto node = parse_bitor();
        if (!node) return nullptr;
        if (peek().kind != ExprTok::K::End) {
            err = "invalid syntax";
            return nullptr;
        }
        return node;
    }

    std::unique_ptr<ExprNode> make_bin(const std::string &op, std::unique_ptr<ExprNode> l,
                                       std::unique_ptr<ExprNode> r) {
        auto n = std::make_unique<ExprNode>();
        n->kind = ExprNode::Kind::BinOp;
        n->text = op;
        n->op_pyname = binop_pyname(op);
        n->children.push_back(std::move(l));
        n->children.push_back(std::move(r));
        return n;
    }

    std::unique_ptr<ExprNode> parse_bitor() {
        auto l = parse_bitxor();
        while (l && at_op("|")) {
            std::string op = peek().text; ++pos;
            auto r = parse_bitxor();
            if (!r) return nullptr;
            l = make_bin(op, std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_bitxor() {
        auto l = parse_bitand();
        while (l && at_op("^")) {
            std::string op = peek().text; ++pos;
            auto r = parse_bitand();
            if (!r) return nullptr;
            l = make_bin(op, std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_bitand() {
        auto l = parse_shift();
        while (l && at_op("&")) {
            std::string op = peek().text; ++pos;
            auto r = parse_shift();
            if (!r) return nullptr;
            l = make_bin(op, std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_shift() {
        auto l = parse_add();
        while (l && (at_op("<<") || at_op(">>"))) {
            std::string op = peek().text; ++pos;
            auto r = parse_add();
            if (!r) return nullptr;
            l = make_bin(op, std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_add() {
        auto l = parse_mul();
        while (l && (at_op("+") || at_op("-"))) {
            std::string op = peek().text; ++pos;
            auto r = parse_mul();
            if (!r) return nullptr;
            l = make_bin(op, std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_mul() {
        auto l = parse_unary();
        while (l && (at_op("*") || at_op("/") || at_op("//") || at_op("%"))) {
            std::string op = peek().text; ++pos;
            auto r = parse_unary();
            if (!r) return nullptr;
            l = make_bin(op, std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_unary() {
        if (++depth > 128) { err = "expression too deeply nested"; return nullptr; }
        struct Guard { size_t &d; ~Guard() { --d; } } g{depth};
        if (at_op("+") || at_op("-") || at_op("~")) {
            std::string op = peek().text; ++pos;
            auto child = parse_unary();
            if (!child) return nullptr;
            auto n = std::make_unique<ExprNode>();
            n->kind = ExprNode::Kind::Unary;
            n->text = op;
            n->children.push_back(std::move(child));
            return n;
        }
        return parse_pow();
    }
    std::unique_ptr<ExprNode> parse_pow() {
        auto l = parse_primary();
        if (l && at_op("**")) {
            ++pos;
            auto r = parse_unary();
            if (!r) return nullptr;
            return make_bin("**", std::move(l), std::move(r));
        }
        return l;
    }
    std::unique_ptr<ExprNode> parse_primary() {
        if (peek().kind == ExprTok::K::Ident) {
            std::string name = peek().text; ++pos;
            if (peek().kind == ExprTok::K::LParen) {
                ++pos;
                auto call = std::make_unique<ExprNode>();
                call->kind = ExprNode::Kind::Call;
                call->text = name;
                if (peek().kind != ExprTok::K::RParen) {
                    while (true) {
                        auto arg = parse_bitor();
                        if (!arg) return nullptr;
                        call->children.push_back(std::move(arg));
                        if (peek().kind == ExprTok::K::Comma) {
                            ++pos;
                            if (peek().kind == ExprTok::K::RParen) break;
                        } else {
                            break;
                        }
                    }
                }
                if (peek().kind != ExprTok::K::RParen) {
                    err = "expected ')'";
                    return nullptr;
                }
                ++pos;
                return call;
            }
            auto n = std::make_unique<ExprNode>();
            n->kind = ExprNode::Kind::Name;
            n->text = std::move(name);
            return n;
        }
        if (peek().kind == ExprTok::K::Int || peek().kind == ExprTok::K::Float) {
            auto n = std::make_unique<ExprNode>();
            n->kind = (peek().kind == ExprTok::K::Int) ? ExprNode::Kind::Int : ExprNode::Kind::Float;
            n->text = peek().text;
            ++pos;
            return n;
        }
        if (peek().kind == ExprTok::K::LParen) {
            ++pos;
            auto inner = parse_bitor();
            if (!inner) return nullptr;
            if (peek().kind != ExprTok::K::RParen) {
                err = "expected ')'";
                return nullptr;
            }
            ++pos;
            return inner;
        }
        err = "invalid syntax";
        return nullptr;
    }
};

std::unique_ptr<ExprNode> parse_bare_expr(std::string_view raw, std::string &err) {
    std::vector<ExprTok> toks;
    if (!tokenize_expr(raw, toks, err)) return nullptr;
    ExprParser p{toks, 0, 0, {}};
    auto ast = p.parse_all();
    if (!ast) {
        err = p.err.empty() ? "invalid syntax" : p.err;
        return nullptr;
    }
    return ast;
}

std::string unparse_expr(const ExprNode &n) {
    switch (n.kind) {
        case ExprNode::Kind::Name:
        case ExprNode::Kind::Int:
        case ExprNode::Kind::Float:
            return n.text;
        case ExprNode::Kind::Unary:
            return "(" + n.text + unparse_expr(*n.children[0]) + ")";
        case ExprNode::Kind::BinOp:
            return "(" + unparse_expr(*n.children[0]) + " " + n.text + " " +
                   unparse_expr(*n.children[1]) + ")";
        case ExprNode::Kind::Call: {
            std::string s = n.text + "(";
            for (size_t i = 0; i < n.children.size(); ++i) {
                if (i) s += ", ";
                s += unparse_expr(*n.children[i]);
            }
            s += ")";
            return s;
        }
    }
    return "";
}

void walk_expr_diagnostics(const std::string &key, const ExprNode &n, std::vector<std::string> &issues) {
    if (n.kind == ExprNode::Kind::BinOp) {
        if (n.op_pyname != "Add" && n.op_pyname != "Sub" && n.op_pyname != "Mult" &&
            n.op_pyname != "FloorDiv") {
            issues.push_back(key + " uses " + n.op_pyname + ", which is outside the contract.");
        }
    } else if (n.kind == ExprNode::Kind::Call) {
        issues.push_back(key + " calls a function, which is outside the contract.");
    }
    for (const auto &ch : n.children) walk_expr_diagnostics(key, *ch, issues);
}

/* ---------- Integer Goods Compiler & Diagnostics ---------- */

Bytes compile_goods_function_call(const char *kind, const std::string &source) {
    uint8_t *raw = nullptr;
    size_t len = 0;
    if (anpm_goods_compile_function(kind, source.c_str(), &raw, &len) != 1)
        throw std::invalid_argument(anpm_store_last_error());
    Bytes out(raw, raw + len);
    anpm_store_free(raw);
    return out;
}

Bytes compile_integer_proposal(const std::string &kind, const json &proposal) {
    if (!proposal.is_object())
        throw std::invalid_argument("Proposal must be a JSON object");
    if (auto it = proposal.find("implementation"); it != proposal.end()) {
        if (!it->is_string())
            throw std::invalid_argument("Implementation must be a string");
        return compile_goods_function_call(kind.c_str(), it->get_ref<const std::string &>());
    }
    auto get_expr = [&](const char *key) -> std::string {
        auto it = proposal.find(key);
        if (it == proposal.end() || !it->is_string())
            throw std::invalid_argument(std::string("Missing expression field: ") + key);
        std::string err;
        auto ast = parse_bare_expr(it->get_ref<const std::string &>(), err);
        if (!ast)
            throw std::invalid_argument(std::string(key) + " has invalid expression syntax (" + err + ")");
        return unparse_expr(*ast);
    };
    if (kind == "math") {
        std::string src = "def extend(unit_price_cents, quantity):\n    return " + get_expr("subtotal_cents");
        return compile_goods_function_call("math", src);
    }
    std::string src = "def levy(subtotal_cents, rate_bps):\n    tax_cents = " + get_expr("tax_cents") +
                      "\n    return tax_cents, " + get_expr("total_cents");
    return compile_goods_function_call("economics", src);
}

json check_goods_math(const std::string &kind, const Bytes &blob) {
    char *raw = nullptr;
    if (anpm_goods_check_math(kind.c_str(), blob.data(), blob.size(), &raw) != 1)
        throw std::invalid_argument(anpm_store_last_error());
    std::string s(raw);
    anpm_store_free(raw);
    return json::parse(s);
}

bool eval_goods_integer_vals(const Bytes &blob, int64_t a, int64_t b, uint32_t out_count,
                             std::vector<int64_t> &vals_out) {
    char *raw = nullptr;
    if (anpm_goods_eval_integer(blob.data(), blob.size(), a, b, out_count, &raw) != 1)
        return false;
    std::string s(raw);
    anpm_store_free(raw);
    json arr = json::parse(s);
    if (!arr.is_array() || arr.size() != out_count) return false;
    vals_out.clear();
    vals_out.reserve(out_count);
    for (const auto &el : arr) {
        if (el.is_number_integer()) {
            vals_out.push_back(el.get<int64_t>());
        } else if (el.is_string()) {
            try {
                vals_out.push_back(std::stoll(el.get_ref<const std::string &>()));
            } catch (...) {
                return false;
            }
        } else {
            return false;
        }
    }
    return true;
}

std::string join_strings(const std::vector<std::string> &parts, std::string_view sep) {
    std::string out;
    for (size_t i = 0; i < parts.size(); ++i) {
        if (i) out += sep;
        out += parts[i];
    }
    return out;
}

bool has_single_slash(std::string_view code) {
    for (size_t i = 0; i < code.size(); ++i) {
        if (code[i] == '/') {
            bool prev = (i > 0 && code[i - 1] == '/');
            bool next = (i + 1 < code.size() && code[i + 1] == '/');
            if (!prev && !next) return true;
        }
    }
    return false;
}

std::optional<int> detect_python_syntax_line(const std::string &code) {
    int paren = 0, bracket = 0, brace = 0;
    std::istringstream iss(code);
    std::string line;
    int lineno = 0;
    bool in_str = false;
    char quote = 0;
    while (std::getline(iss, line)) {
        ++lineno;
        for (size_t i = 0; i < line.size(); ++i) {
            char c = line[i];
            if (in_str) {
                if (c == '\\' && i + 1 < line.size()) { ++i; continue; }
                if (c == quote) in_str = false;
                continue;
            }
            if (c == '#') break;
            if (c == '\'' || c == '"') { in_str = true; quote = c; continue; }
            if (c == '(') ++paren;
            else if (c == ')') { if (--paren < 0) return lineno; }
            else if (c == '[') ++bracket;
            else if (c == ']') { if (--bracket < 0) return lineno; }
            else if (c == '{') ++brace;
            else if (c == '}') { if (--brace < 0) return lineno; }
        }
        if (in_str) return lineno;
    }
    if (paren != 0 || bracket != 0 || brace != 0) return std::max(1, lineno);
    return std::nullopt;
}

std::string diagnose_integer_proposal(const std::string &kind, const json &proposal) {
    if (!proposal.is_object())
        throw std::invalid_argument("Proposal must be a JSON object");

    if (!proposal.contains("implementation")) {
        std::vector<std::string> issues;
        for (auto it = proposal.begin(); it != proposal.end(); ++it) {
            if (!it.value().is_string()) {
                issues.push_back(it.key() + " has invalid expression syntax (expected string).");
                continue;
            }
            std::string err;
            auto ast = parse_bare_expr(it.value().get_ref<const std::string &>(), err);
            if (!ast) {
                issues.push_back(it.key() + " has invalid expression syntax (" + err + ").");
                continue;
            }
            walk_expr_diagnostics(it.key(), *ast, issues);
        }
        if (kind == "math") {
            issues.push_back(
                "Give one expression that takes unit_price_cents and quantity to subtotal_cents.");
            return join_strings(issues, " ");
        }
        if (issues.empty()) {
            Bytes blob;
            bool compiled = false;
            try {
                blob = compile_integer_proposal("economics", proposal);
                compiled = !blob.empty();
            } catch (const std::exception &) {
                compiled = false;
            }
            if (compiled) {
                struct Case { int64_t base, rate, exp_tax, exp_tot; };
                const Case cases[2] = {{850, 1000, 85, 935}, {10, 2500, 3, 13}};
                for (const auto &c : cases) {
                    std::vector<int64_t> actual;
                    if (eval_goods_integer_vals(blob, c.base, c.rate, 2, actual) &&
                        (actual[0] != c.exp_tax || actual[1] != c.exp_tot)) {
                        std::ostringstream oss;
                        oss << "On the supplied example (" << c.base << ", " << c.rate
                            << ") your expressions yielded (" << actual[0] << ", " << actual[1]
                            << "); the expected output was (" << c.exp_tax << ", " << c.exp_tot
                            << ").";
                        issues.push_back(oss.str());
                    }
                }
            }
        }
        issues.push_back(
            "Keep the numerator exact through multiplication. Rounding the rate before "
            "multiplication loses the fractional rate. For half-up rounding of an integer "
            "ratio, the threshold lies halfway between consecutive multiples of the denominator. "
            "For example, 37 eighths rounds to 5: (37 + 4) // 8. "
            "Use only the declared variables and + - * // in your expressions.");
        return join_strings(issues, " ");
    }

    if (!proposal["implementation"].is_string())
        throw std::invalid_argument("Implementation must be a string");
    const std::string &code = proposal["implementation"].get_ref<const std::string &>();
    std::vector<std::string> issues;
    if (auto bad_line = detect_python_syntax_line(code)) {
        issues.push_back("Line " + std::to_string(*bad_line) + " is invalid Python (invalid syntax).");
    }
    if (has_single_slash(code)) {
        issues.push_back(
            "Single slash / produces a float and is forbidden. Use // for integer floor division.");
    }
    static const std::regex conv_re(R"(\b(?:int|float|round)\s*\()");
    static const std::regex float_re(R"(\b\d+\.\d+)");
    if (std::regex_search(code, conv_re) || std::regex_search(code, float_re)) {
        issues.push_back("Remove conversion calls, floating-point literals and rounding calls.");
    }
    issues.push_back(
        "For example, a different task, the rounded-up midpoint of whole numbers, can be written "
        "as def midpoint(a, b): followed by a newline and four spaces then return (a + b + 1) // 2. "
        "Use a closing brace only in the outer JSON, never in the Python function.");
    return join_strings(issues, " ");
}

/* ---------- Native C++20 CLI Actions Compiler & Verifier (NO PYTHON!) ---------- */

Bytes compile_cli_proposal(const json &proposal) {
    if (!proposal.is_object() || !proposal.contains("implementation") ||
        !proposal["implementation"].is_string()) {
        throw std::invalid_argument("Incomplete positional CLI instruction sequence");
    }
    const std::string &impl = proposal["implementation"].get_ref<const std::string &>();
    uint8_t *raw = nullptr;
    size_t len = 0;
    if (anpm_goods_compile_actions(impl.c_str(), &raw, &len) != 1)
        throw std::invalid_argument(anpm_store_last_error());
    Bytes out(raw, raw + len);
    anpm_store_free(raw);
    return out;
}

struct CliSimResult {
    int returncode = 0;
    std::vector<std::string> stdout_lines;
};

CliSimResult simulate_cli_geometry(const std::vector<std::string> &order,
                                   const std::vector<std::string> &argv) {
    // Exact native C++20 state machine for the geometry kernel in moc_goods_ir.check_actions:
    //   fields = ('side', 'depth')
    //   labels = ('area', 'perimeter')
    //   def calculate(a, b): return a * b, 2 * (a + b)
    CliSimResult res;
    bool has_tokens = false;
    std::vector<std::string> tokens;
    bool has_values = false;
    std::vector<int64_t> values;
    bool has_outputs = false;
    std::vector<int64_t> outputs;

    for (const auto &action : order) {
        if (action == "ARGS") {
            tokens = argv;
            has_tokens = true;
        } else if (action == "ARITY") {
            if (!has_tokens || tokens.size() != 2) {
                res.returncode = 1;
                return res;
            }
        } else if (action == "PARSE") {
            if (!has_tokens) {
                res.returncode = 1;
                return res;
            }
            values.clear();
            for (const auto &text : tokens) {
                bool ascii_ok = true;
                for (unsigned char ch : text) {
                    if (ch >= 128) { ascii_ok = false; break; }
                }
                if (!ascii_ok || text.empty()) {
                    res.returncode = 1;
                    return res;
                }
                std::string_view digits = (text[0] == '-') ? std::string_view(text).substr(1)
                                                           : std::string_view(text);
                if (digits.empty()) {
                    res.returncode = 1;
                    return res;
                }
                for (char ch : digits) {
                    if (ch < '0' || ch > '9') {
                        res.returncode = 1;
                        return res;
                    }
                }
                try {
                    size_t idx = 0;
                    long long v = std::stoll(text, &idx, 10);
                    if (idx != text.size()) {
                        res.returncode = 1;
                        return res;
                    }
                    values.push_back(static_cast<int64_t>(v));
                } catch (...) {
                    res.returncode = 1;
                    return res;
                }
            }
            has_values = true;
        } else if (action == "NATURAL") {
            if (!has_values) {
                res.returncode = 1;
                return res;
            }
            for (int64_t v : values) {
                if (v < 0) {
                    res.returncode = 1;
                    return res;
                }
            }
        } else if (action == "APPLY") {
            if (!has_values || values.size() != 2) {
                res.returncode = 1;
                return res;
            }
            int64_t a = values[0], b = values[1];
            outputs = {a * b, 2 * (a + b)};
            has_outputs = true;
        } else if (action == "LABEL") {
            if (!has_outputs || outputs.size() != 2) {
                res.returncode = 1;
                return res;
            }
            res.stdout_lines.push_back("area=" + std::to_string(outputs[0]));
            res.stdout_lines.push_back("perimeter=" + std::to_string(outputs[1]));
        } else {
            res.returncode = 1;
            return res;
        }
    }
    return res;
}

json check_cli_actions(const Bytes &blob) {
    char *raw = nullptr;
    if (anpm_goods_action_names(blob.data(), blob.size(), &raw) != 1)
        throw std::invalid_argument(anpm_store_last_error());
    std::string s(raw);
    anpm_store_free(raw);
    auto order = json::parse(s).get<std::vector<std::string>>();

    auto index_of = [&](const char *name) -> ptrdiff_t {
        for (size_t i = 0; i < order.size(); ++i)
            if (order[i] == name) return static_cast<ptrdiff_t>(i);
        return -1;
    };
    auto precedes = [&](const char *before, const char *after) -> bool {
        ptrdiff_t a = index_of(before);
        ptrdiff_t b = index_of(after);
        return a >= 0 && b >= 0 && a < b;
    };
    const bool static_ok = precedes("ARGS", "ARITY") && precedes("ARGS", "PARSE") &&
                           precedes("PARSE", "NATURAL") && precedes("ARITY", "APPLY") &&
                           precedes("NATURAL", "APPLY") && precedes("APPLY", "LABEL");
    if (!static_ok)
        return json{{"target", false}, {"control", false}};

    CliSimResult good = simulate_cli_geometry(order, {"7", "3"});
    CliSimResult zero = simulate_cli_geometry(order, {"0", "7"});
    const std::vector<std::vector<std::string>> invalid_cases = {
        {"-1", "3"}, {"3"}, {"1", "2", "3"}, {"1.2", "8"}, {"Hi", "1"},
    };
    bool invalid_ok = true;
    for (const auto &c : invalid_cases) {
        CliSimResult r = simulate_cli_geometry(order, c);
        if (r.returncode == 0 || !r.stdout_lines.empty()) {
            invalid_ok = false;
            break;
        }
    }
    const std::vector<std::string> exp_good = {"area=21", "perimeter=20"};
    const std::vector<std::string> exp_zero = {"area=0", "perimeter=14"};
    bool target = (good.returncode == 0 && good.stdout_lines == exp_good);
    bool control = (zero.returncode == 0 && zero.stdout_lines == exp_zero && invalid_ok);
    return json{{"target", target}, {"control", control}};
}

/* ---------- Built-in + Custom Capability Registry ---------- */

std::vector<CapabilityInfo> build_builtin_capabilities() {
    const json impl_schema = {
        {"type", "object"},
        {"properties", {{"implementation", {{"type", "string"}}}}},
        {"required", json::array({"implementation"})},
        {"additionalProperties", false},
    };
    const std::string integer_language =
        " Supply a single Python function as the implementation string. Two nonnegative integer parameters. "
        "Use integer literals up to 65535, local assignments, +, -, *, floor division by positive literal "
        "integers and a final return. No imports, annotation requirements, external tools or floating point.";

    std::vector<CapabilityInfo> out;

    {
        CapabilityInfo c;
        c.name = "line_subtotal";
        c.version = "goods-integer-v1";
        c.contract = goods_context_cpp("math");
        c.graph_id = id_of(c.contract);
        c.claim_domain = "goods_app_component";
        c.inputs = {"unit_price_cents", "quantity"};
        c.outputs = {"subtotal_cents"};
        c.instruction =
            "Teach extended line price. Define extend(unit_price_cents, quantity) returning the subtotal "
            "in integer cents for that many identical items." + integer_language;
        c.proposal_schema = impl_schema;
        c.revision_schema = json{
            {"type", "object"},
            {"properties", {{"subtotal_cents", {{"type", "string"}}}}},
            {"required", json::array({"subtotal_cents"})},
            {"additionalProperties", false},
        };
        c.revision_instruction =
            "Use the one-expression response format. The subtotal_cents field must contain "
            "only an arithmetic expression using unit_price_cents and quantity. Choose the "
            "operation that gives the extended line price. No assignment, function or return.";
        c.has_diagnose = true;
        c.compile_fn = [](const json &p) { return compile_integer_proposal("math", p); };
        c.check_fn = [](const Bytes &b) { return check_goods_math("math", b); };
        c.diagnose_fn = [](const json &p) { return diagnose_integer_proposal("math", p); };
        out.push_back(std::move(c));
    }

    {
        CapabilityInfo c;
        c.name = "exclusive_tax";
        c.version = "goods-integer-v1";
        c.contract = goods_context_cpp("economics");
        c.graph_id = id_of(c.contract);
        c.claim_domain = "goods_app_component";
        c.inputs = {"subtotal_cents", "rate_bps"};
        c.outputs = {"tax_cents", "total_cents"};
        c.instruction =
            "Teach a fictional exclusive sales tax. Define levy(subtotal_cents, rate_bps). "
            "The rate is given in basis points: 10000 means 100 percent. Calculate tax on the entire line, "
            "round to the nearest cent with exact halves rounded up, then return a tuple "
            "(tax_cents, total_cents_including_tax)." + integer_language;
        c.proposal_schema = impl_schema;
        c.teaching_examples = {
            "On 850 cents at 1000 basis points, tax is 85 cents and total is 935 cents.",
            "On 10 cents at 2500 basis points, tax is 3 cents and total is 13 cents.",
        };
        c.revision_schema = json{
            {"type", "object"},
            {"properties",
             {{"tax_cents", {{"type", "string"}}}, {"total_cents", {{"type", "string"}}}}},
            {"required", json::array({"tax_cents", "total_cents"})},
            {"additionalProperties", false},
        };
        c.revision_instruction =
            "Use the two-expression response format for this revision. Return one bare integer arithmetic "
            "expression string per output, with no assignment, function, prose or line breaks. "
            "Inputs are subtotal_cents and rate_bps. The second expression may also use tax_cents. "
            "Allowed operators: +, -, *, //, parentheses and integer literals. Write each output "
            "expression yourself. A basis point is one ten-thousandth. At exact half cents, round up.";
        c.has_diagnose = true;
        c.compile_fn = [](const json &p) { return compile_integer_proposal("economics", p); };
        c.check_fn = [](const Bytes &b) { return check_goods_math("economics", b); };
        c.diagnose_fn = [](const json &p) { return diagnose_integer_proposal("economics", p); };
        out.push_back(std::move(c));
    }

    {
        CapabilityInfo c;
        c.name = "receipt_cli";
        c.version = "goods-cli-v1";
        c.contract = goods_context_cpp("python");
        c.graph_id = id_of(c.contract);
        c.claim_domain = "goods_app_component";
        c.inputs = {"argv", "calculation", "labels"};
        c.outputs = {"stdout", "exit_status"};
        c.instruction =
            "Teach a positional command-line interface. Order these action names into a space-separated "
            "implementation: APPLY calculates, ARGS reads arguments, ARITY checks their count, LABEL prints "
            "the requested outputs, NATURAL checks nonnegative integers, PARSE converts arguments.";
        c.proposal_schema = impl_schema;
        c.has_diagnose = false;
        c.compile_fn = [](const json &p) { return compile_cli_proposal(p); };
        c.check_fn = [](const Bytes &b) { return check_cli_actions(b); };
        out.push_back(std::move(c));
    }

    return out;
}

std::mutex g_custom_caps_mutex;
std::vector<CapabilityInfo> g_custom_caps;

} // namespace

/* ---------- Shared Utility Implementations ---------- */

void clear_error() {
    g_portable_error.clear();
    g_portable_errno = 0;
}

void set_error(const std::string &msg, int err) {
    g_portable_error = msg;
    g_portable_errno = err;
}

const char *last_error() { return g_portable_error.c_str(); }
int last_errno() { return g_portable_errno; }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

uint8_t *dup_bytes(const uint8_t *src, size_t n) {
    uint8_t *p = static_cast<uint8_t *>(std::malloc(n ? n : 1));
    if (!p) throw std::bad_alloc();
    if (n && src) std::memcpy(p, src, n);
    return p;
}

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, d.data()))
        throw std::runtime_error("SHA-256 failed");
    return d;
}

Digest sha256_sv(std::string_view sv) { return sha256_bytes(sv.data(), sv.size()); }

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kDigits[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(kDigits[data[i] >> 4]);
        out.push_back(kDigits[data[i] & 0x0f]);
    }
    return out;
}

std::string to_hex(const Digest &d) { return to_hex(d.data(), d.size()); }

bool is_hex64(std::string_view s) {
    return s.size() == 64 && s.find_first_not_of("0123456789abcdef") == std::string_view::npos;
}

bool from_hex(std::string_view hex, Bytes &out) {
    if (hex.size() % 2 != 0) return false;
    out.clear();
    out.reserve(hex.size() / 2);
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    for (size_t i = 0; i < hex.size(); i += 2) {
        int hi = nib(hex[i]), lo = nib(hex[i + 1]);
        if (hi < 0 || lo < 0) return false;
        out.push_back(static_cast<uint8_t>((hi << 4) | lo));
    }
    return true;
}

bool from_hex32(std::string_view hex, Digest &out) {
    if (!is_hex64(hex)) return false;
    Bytes tmp;
    if (!from_hex(hex, tmp) || tmp.size() != 32) return false;
    std::memcpy(out.data(), tmp.data(), 32);
    return true;
}

uint32_t crc32_bytes(const uint8_t *data, size_t len) {
    uLong crc = ::crc32(0L, Z_NULL, 0);
    size_t off = 0;
    while (off < len) {
        uInt chunk = static_cast<uInt>(std::min<size_t>(len - off, 1u << 30));
        crc = ::crc32(crc, data + off, chunk);
        off += chunk;
    }
    return static_cast<uint32_t>(crc);
}

void check_finite_json(const json &j) {
    if (j.is_number_float()) {
        if (!std::isfinite(j.get<double>()))
            throw std::invalid_argument("Out of range float values are not JSON compliant");
    } else if (j.is_array()) {
        for (const auto &v : j) check_finite_json(v);
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) check_finite_json(it.value());
    }
}

std::string canonical_json(const json &j) {
    check_finite_json(j);
    return j.dump(-1, ' ', true);
}

std::string id_of(const json &j) { return to_hex(sha256_sv(canonical_json(j))); }

size_t utf8_codepoints(std::string_view s) {
    size_t count = 0;
    for (unsigned char c : s)
        if ((c & 0xC0u) != 0x80u) ++count;
    return count;
}

bool has_non_space(std::string_view s) {
    for (unsigned char c : s)
        if (!std::isspace(c)) return true;
    return false;
}

json strict_json_parse(std::string_view input) {
    StrictJsonSax sax;
    bool ok = json::sax_parse(input.begin(), input.end(), &sax, json::input_format_t::json, true);
    if (!ok || !sax.has_root || !sax.stack.empty()) {
        throw std::invalid_argument(sax.error_msg.empty() ? "Malformed JSON" : sax.error_msg);
    }
    return std::move(sax.root);
}

void validate_json_schema(const json &value, const json &schema) {
    try {
        check_finite_json(value);
    } catch (const std::exception &) {
        throw std::invalid_argument("Teacher values must be finite JSON data");
    }
    if (!schema.is_object())
        throw std::invalid_argument("Invalid or oversized teacher response schema");
    try {
        check_finite_json(schema);
        if (schema.dump().size() > 32768)
            throw std::invalid_argument("Invalid or oversized teacher response schema");
    } catch (const std::invalid_argument &) {
        throw;
    } catch (const std::exception &) {
        throw std::invalid_argument("Invalid or oversized teacher response schema");
    }
    check_schema_local_only(schema, 0);
    if (!validate_against_schema(value, schema, schema, 0))
        throw std::invalid_argument("Teacher JSON did not satisfy the supplied schema");
}

bool is_valid_lesson_id(std::string_view s) {
    if (s.empty() || s.size() > 80) return false;
    unsigned char first = static_cast<unsigned char>(s[0]);
    if (!((first >= 'A' && first <= 'Z') || (first >= 'a' && first <= 'z') ||
          (first >= '0' && first <= '9')))
        return false;
    for (size_t i = 1; i < s.size(); ++i) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        bool ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
                  c == '_' || c == '.' || c == '-';
        if (!ok) return false;
    }
    return true;
}

bool is_valid_capability_name(std::string_view s) {
    if (s.empty() || s.size() > 64) return false;
    unsigned char first = static_cast<unsigned char>(s[0]);
    if (!(first >= 'a' && first <= 'z')) return false;
    for (size_t i = 1; i < s.size(); ++i) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        bool ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-';
        if (!ok) return false;
    }
    return true;
}

fs::path expand_home(std::string_view raw) {
    if (raw.empty()) throw std::invalid_argument("Empty path");
    std::string s(raw);
    if (s[0] == '~' && (s.size() == 1 || s[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home && *home) s = std::string(home) + s.substr(1);
    }
    return fs::path(s);
}

fs::path expand_and_resolve(std::string_view raw) {
    fs::path p = expand_home(raw);
    std::error_code ec;
    fs::path abs = fs::absolute(p, ec);
    if (ec) throw OsError(ec.value(), "Cannot resolve path: " + ec.message());
    fs::path resolved = fs::weakly_canonical(abs, ec);
    if (ec) throw OsError(ec.value(), "Cannot canonicalize path: " + ec.message());
    return resolved;
}

void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot open directory " + dir.string() + ": " + std::strerror(errno));
    int rc = ::fsync(fd);
    int e = errno;
    ::close(fd);
    if (rc != 0)
        throw OsError(e, "Cannot sync directory " + dir.string() + ": " + std::strerror(e));
}

void ensure_dir_synced(const fs::path &p) {
    if (fs::is_directory(p)) return;
    if (p.has_parent_path() && p.parent_path() != p)
        ensure_dir_synced(p.parent_path());
    std::error_code ec;
    fs::create_directory(p, ec);
    if (ec && !fs::is_directory(p))
        throw OsError(ec.value(), "Cannot create directory " + p.string() + ": " + ec.message());
    if (p.has_parent_path() && p.parent_path() != p)
        fsync_dir(p.parent_path());
}

void atomic_write_bytes(const fs::path &target, std::string_view prefix,
                        const uint8_t *data, size_t len) {
    ensure_dir_synced(target.parent_path());
    std::string tmpl = (target.parent_path() / (std::string(prefix) + "XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkostemp(buf.data(), O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot create temp file for " + target.string());
    fs::path tmp_path(buf.data());
    try {
        size_t done = 0;
        while (done < len) {
            ssize_t n = ::write(fd, data + done, len - done);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0)
                throw OsError(n < 0 ? errno : EIO, "Failed writing " + tmp_path.string());
            done += static_cast<size_t>(n);
        }
        if (::fsync(fd) != 0)
            throw OsError(errno, "Cannot fsync " + tmp_path.string());
        if (::close(fd) != 0) {
            fd = -1;
            throw OsError(errno, "Cannot close " + tmp_path.string());
        }
        fd = -1;
        if (::rename(tmp_path.c_str(), target.c_str()) != 0)
            throw OsError(errno, "Cannot rename " + tmp_path.string() + " to " + target.string());
        fsync_dir(target.parent_path());
    } catch (...) {
        if (fd >= 0) ::close(fd);
        ::unlink(tmp_path.c_str());
        throw;
    }
}

void save_json_atomic(const fs::path &target, const json &obj) {
    check_finite_json(obj);
    std::string text = obj.dump(2, ' ', false) + "\n";
    atomic_write_bytes(target, target.filename().string() + ".",
                       reinterpret_cast<const uint8_t *>(text.data()), text.size());
}

Bytes read_file_bytes(const fs::path &p, bool &found) {
    int fd = ::open(p.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        if (errno == ENOENT) {
            found = false;
            return {};
        }
        throw OsError(errno, "Cannot open " + p.string() + ": " + std::strerror(errno));
    }
    found = true;
    struct stat st {};
    if (::fstat(fd, &st) != 0) {
        int e = errno;
        ::close(fd);
        throw OsError(e, "Cannot stat " + p.string());
    }
    Bytes out(static_cast<size_t>(st.st_size));
    size_t pos = 0;
    while (pos < out.size()) {
        ssize_t n = ::read(fd, out.data() + pos, out.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int e = n < 0 ? errno : EIO;
            ::close(fd);
            throw OsError(e, "Incomplete read of " + p.string());
        }
        pos += static_cast<size_t>(n);
    }
    ::close(fd);
    return out;
}

json read_json_file(const fs::path &p) {
    bool found = false;
    auto bytes = read_file_bytes(p, found);
    if (!found) throw OsError(ENOENT, "File not found: " + p.string());
    return json::parse(bytes.begin(), bytes.end());
}

FileLock::FileLock(const fs::path &lock_path) {
    ensure_dir_synced(lock_path.parent_path());
    fd = ::open(lock_path.c_str(), O_CREAT | O_APPEND | O_WRONLY | O_CLOEXEC, 0644);
    if (fd < 0)
        throw OsError(errno, "Cannot open lock " + lock_path.string());
    while (::flock(fd, LOCK_EX) != 0) {
        if (errno == EINTR) continue;
        int e = errno;
        ::close(fd);
        fd = -1;
        throw OsError(e, "Cannot acquire lock " + lock_path.string());
    }
}

FileLock::~FileLock() {
    if (fd >= 0) {
        ::flock(fd, LOCK_UN);
        ::close(fd);
    }
}

StoreGuard::StoreGuard(const fs::path &store_dir, uint64_t budget_bytes) : dir(store_dir) {
    handle = anpm_store_open(dir.c_str(), budget_bytes, "always", 16, nullptr, nullptr);
    if (!handle) {
        int e = anpm_store_last_errno();
        std::string msg = anpm_store_last_error();
        if (e) throw OsError(e, msg);
        throw std::invalid_argument(msg);
    }
}

StoreGuard::~StoreGuard() {
    if (handle) anpm_store_close(handle);
}

static void throw_store_error() {
    int e = anpm_store_last_errno();
    std::string msg = anpm_store_last_error();
    if (e) throw OsError(e, msg);
    throw std::invalid_argument(msg);
}

static void throw_claims_error() {
    int e = anpm_claims_last_errno();
    std::string msg = anpm_claims_last_error();
    if (e) throw OsError(e, msg);
    throw std::invalid_argument(msg);
}

std::optional<json> store_lookup_cpp(anpm_store *store, const json &contract) {
    char *raw = nullptr;
    std::string cstr = canonical_json(contract);
    int rc = anpm_store_lookup(store, cstr.c_str(), &raw);
    if (rc < 0) throw_store_error();
    if (rc == 0) return std::nullopt;
    std::string s(raw);
    anpm_store_free(raw);
    return json::parse(s);
}

std::optional<json> store_lookup_execution_cpp(anpm_store *store, const json &contract) {
    char *raw = nullptr;
    std::string cstr = canonical_json(contract);
    int rc = anpm_store_lookup_execution(store, cstr.c_str(), &raw);
    if (rc < 0) throw_store_error();
    if (rc == 0) return std::nullopt;
    std::string s(raw);
    anpm_store_free(raw);
    return json::parse(s);
}

std::optional<json> store_lookup_id_cpp(anpm_store *store, const std::string &hex_id,
                                        bool include_evidence) {
    char *raw = nullptr;
    int rc = anpm_store_lookup_id(store, hex_id.c_str(), include_evidence ? 1 : 0, &raw);
    if (rc < 0) throw_store_error();
    if (rc == 0) return std::nullopt;
    std::string s(raw);
    anpm_store_free(raw);
    return json::parse(s);
}

std::optional<json> store_lookup_execution_id_cpp(anpm_store *store, const std::string &hex_id) {
    char *raw = nullptr;
    int rc = anpm_store_lookup_execution_id(store, hex_id.c_str(), &raw);
    if (rc < 0) throw_store_error();
    if (rc == 0) return std::nullopt;
    std::string s(raw);
    anpm_store_free(raw);
    return json::parse(s);
}

json store_admit_cpp(anpm_store *store, const json &contract, const json &program,
                     const json &evidence) {
    char *raw = nullptr;
    std::string cstr = canonical_json(contract);
    std::string pstr = canonical_json(program);
    std::string estr = canonical_json(evidence);
    int rc = anpm_store_admit(store, cstr.c_str(), pstr.c_str(), estr.c_str(), nullptr, &raw);
    if (rc < 0) throw_store_error();
    std::string s(raw);
    anpm_store_free(raw);
    return json::parse(s);
}

void store_flush_cpp(anpm_store *store, const json &contract) {
    std::string cstr = canonical_json(contract);
    int flushed = 0;
    if (anpm_store_flush(store, cstr.c_str(), &flushed) < 0)
        throw_store_error();
}

std::pair<std::string, fs::path> claims_where_cpp(const fs::path &store_dir,
                                                  const std::string &domain,
                                                  const std::string &relation) {
    char *cid = nullptr;
    char *dir = nullptr;
    if (anpm_claims_where(store_dir.c_str(), domain.c_str(), relation.c_str(), &cid, &dir) != 1)
        throw_claims_error();
    std::string key(cid);
    fs::path p(dir);
    anpm_claims_free(cid);
    anpm_claims_free(dir);
    return {key, p};
}

Digest claims_source_hash_cpp(const std::string &source_id) {
    Digest d{};
    if (anpm_claims_source_hash(source_id.c_str(), d.data()) != 1)
        throw_claims_error();
    return d;
}

json claims_status_cpp(const fs::path &store_dir, const std::string &domain,
                       const std::string &relation, const std::string &source_id) {
    char *raw = nullptr;
    if (anpm_claims_status(store_dir.c_str(), domain.c_str(), relation.c_str(),
                           source_id.c_str(), &raw) != 1)
        throw_claims_error();
    std::string s(raw);
    anpm_claims_free(raw);
    return json::parse(s);
}

json claims_record_trial_cpp(const fs::path &store_dir, const json &trial) {
    char *raw = nullptr;
    std::string tstr = canonical_json(trial);
    if (anpm_claims_record_trial(store_dir.c_str(), tstr.c_str(), &raw) != 1)
        throw_claims_error();
    std::string s(raw);
    anpm_claims_free(raw);
    return json::parse(s);
}

json goods_context_cpp(std::string_view kind) {
    if (kind == "math") {
        return json{
            {"domain", "basic_math"},
            {"operation", "extend_units"},
            {"policy", "typed-component-v1"},
        };
    }
    if (kind == "economics") {
        return json{
            {"domain", "basic_economics"},
            {"operation", "exclusive_transaction_levy"},
            {"policy", "typed-component-v1"},
        };
    }
    if (kind == "python") {
        return json{
            {"domain", "python_coding"},
            {"operation", "positional_integer_cli"},
            {"policy", "typed-component-v1"},
        };
    }
    throw std::invalid_argument("Unknown goods component kind: " + std::string(kind));
}

std::string goods_identifier_cpp(std::string_view kind) {
    return id_of(goods_context_cpp(kind));
}

/* ---------- CapabilityInfo Methods & Registry ---------- */

json CapabilityInfo::accepted_schema() const {
    if (revision_schema.has_value())
        return json{{"anyOf", json::array({proposal_schema, *revision_schema})}};
    return proposal_schema;
}

json CapabilityInfo::description() const {
    return json{
        {"capability", name},
        {"version", version},
        {"graph_id", graph_id},
        {"contract", contract},
        {"inputs", inputs},
        {"outputs", outputs},
        {"task", instruction},
        {"proposal_schema", accepted_schema()},
        {"teaching_examples", teaching_examples},
    };
}

std::vector<CapabilityInfo> get_registry_ordered() {
    auto out = build_builtin_capabilities();
    std::lock_guard g(g_custom_caps_mutex);
    for (const auto &c : g_custom_caps) out.push_back(c);
    return out;
}

std::optional<CapabilityInfo> find_capability(std::string_view name) {
    auto all = get_registry_ordered();
    for (auto &c : all) {
        if (c.name == name) return std::move(c);
    }
    return std::nullopt;
}

CapabilityInfo require_capability(std::string_view name) {
    auto opt = find_capability(name);
    if (!opt.has_value())
        throw std::invalid_argument("Unknown registered capability: " + std::string(name));
    return std::move(*opt);
}

} // namespace anpm::portable_detail

extern "C" {

using namespace anpm::portable_detail;

const char *anpm_portable_last_error(void) { return last_error(); }
int anpm_portable_last_errno(void) { return last_errno(); }
void anpm_portable_free(void *ptr) { std::free(ptr); }

int anpm_portable_register_capability(const anpm_portable_capability_def *def) {
    clear_error();
    try {
        if (!def || !def->name || !def->version || !def->contract_json || !def->claim_domain ||
            !def->inputs_json || !def->outputs_json || !def->instruction ||
            !def->proposal_schema_json || !def->compile || !def->check) {
            throw std::invalid_argument(
                "Capability needs executable verification and a versioned claim domain");
        }
        if (!is_valid_capability_name(def->name))
            throw std::invalid_argument("Invalid registered teaching capability");
        if (!*def->version || !*def->claim_domain)
            throw std::invalid_argument(
                "Capability needs executable verification and a versioned claim domain");

        CapabilityInfo c;
        c.name = def->name;
        c.version = def->version;
        c.contract = strict_json_parse(def->contract_json);
        if (!c.contract.is_object())
            throw std::invalid_argument("Invalid registered teaching capability");
        c.graph_id = id_of(c.contract);
        c.claim_domain = def->claim_domain;
        c.inputs = strict_json_parse(def->inputs_json).get<std::vector<std::string>>();
        c.outputs = strict_json_parse(def->outputs_json).get<std::vector<std::string>>();
        c.instruction = def->instruction;
        c.proposal_schema = strict_json_parse(def->proposal_schema_json);
        if (!c.proposal_schema.is_object())
            throw std::invalid_argument("Invalid teacher response schema");
        if (def->teaching_examples_json && *def->teaching_examples_json) {
            c.teaching_examples =
                strict_json_parse(def->teaching_examples_json).get<std::vector<std::string>>();
        }
        if (def->revision_schema_json && *def->revision_schema_json) {
            json rs = strict_json_parse(def->revision_schema_json);
            if (!rs.is_object())
                throw std::invalid_argument("Invalid teacher response schema");
            c.revision_schema = std::move(rs);
        }
        if (def->revision_instruction) c.revision_instruction = def->revision_instruction;

        auto compile_cb = def->compile;
        auto check_cb = def->check;
        auto diag_cb = def->diagnose;
        void *user_ctx = def->ctx;

        c.compile_fn = [compile_cb, user_ctx](const json &proposal) -> Bytes {
            std::string pstr = canonical_json(proposal);
            uint8_t *out_b = nullptr;
            size_t out_n = 0;
            char *err_s = nullptr;
            int rc = compile_cb(pstr.c_str(), user_ctx, &out_b, &out_n, &err_s);
            if (rc != 1) {
                std::string msg = err_s ? std::string(err_s) : "Custom capability compile failed";
                std::free(err_s);
                std::free(out_b);
                throw std::invalid_argument(msg);
            }
            std::free(err_s);
            Bytes res;
            if (out_b && out_n > 0) res.assign(out_b, out_b + out_n);
            std::free(out_b);
            return res;
        };
        c.check_fn = [check_cb, user_ctx](const Bytes &blob) -> json {
            char *chk_s = nullptr;
            char *err_s = nullptr;
            int rc = check_cb(blob.data(), blob.size(), user_ctx, &chk_s, &err_s);
            if (rc != 1) {
                std::string msg = err_s ? std::string(err_s) : "Custom capability check failed";
                std::free(err_s);
                std::free(chk_s);
                throw std::invalid_argument(msg);
            }
            std::free(err_s);
            if (!chk_s) throw std::invalid_argument("Incomplete target or control validation");
            std::string s(chk_s);
            std::free(chk_s);
            return strict_json_parse(s);
        };
        if (diag_cb) {
            c.has_diagnose = true;
            c.diagnose_fn = [diag_cb, user_ctx](const json &proposal) -> std::string {
                std::string pstr = canonical_json(proposal);
                char *text = nullptr;
                int rc = diag_cb(pstr.c_str(), user_ctx, &text);
                if (rc <= 0 || !text) {
                    std::free(text);
                    return "";
                }
                std::string res(text);
                std::free(text);
                return res;
            };
        }

        auto builtins = build_builtin_capabilities();
        std::lock_guard g(g_custom_caps_mutex);
        for (const auto &b : builtins) {
            if (b.name == c.name || b.graph_id == c.graph_id)
                throw std::invalid_argument("Duplicate portable capability name or contract");
        }
        for (const auto &ex : g_custom_caps) {
            if (ex.name == c.name || ex.graph_id == c.graph_id)
                throw std::invalid_argument("Duplicate portable capability name or contract");
        }
        g_custom_caps.push_back(std::move(c));
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_unregister_capability(const char *name) {
    clear_error();
    try {
        if (!name || !*name) throw std::invalid_argument("Invalid capability name");
        std::lock_guard g(g_custom_caps_mutex);
        auto it = std::find_if(g_custom_caps.begin(), g_custom_caps.end(),
                               [&](const CapabilityInfo &c) { return c.name == name; });
        if (it == g_custom_caps.end())
            throw std::invalid_argument("Unknown custom capability: " + std::string(name));
        g_custom_caps.erase(it);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_registry_json(char **json_out) {
    clear_error();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        json arr = json::array();
        for (const auto &c : get_registry_ordered()) arr.push_back(c.description());
        *json_out = dup_string(arr.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_compile(const char *capability, const char *proposal_json,
                          uint8_t **out, size_t *out_len) {
    clear_error();
    try {
        if (!capability || !proposal_json || !out || !out_len)
            throw std::invalid_argument("Null argument");
        auto cap = require_capability(capability);
        json proposal = strict_json_parse(proposal_json);
        Bytes blob = cap.compile_fn(proposal);
        *out = dup_bytes(blob.data(), blob.size());
        *out_len = blob.size();
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_check(const char *capability, const uint8_t *blob,
                        size_t blob_len, char **json_out) {
    clear_error();
    try {
        if (!capability || !json_out || (!blob && blob_len > 0))
            throw std::invalid_argument("Null argument");
        auto cap = require_capability(capability);
        Bytes buf;
        if (blob && blob_len > 0) buf.assign(blob, blob + blob_len);
        json res = cap.check_fn(buf);
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_diagnose(const char *capability, const char *proposal_json,
                           char **text_out) {
    clear_error();
    try {
        if (!capability || !proposal_json || !text_out)
            throw std::invalid_argument("Null argument");
        auto cap = require_capability(capability);
        if (!cap.has_diagnose) {
            *text_out = nullptr;
            return 0;
        }
        json proposal = strict_json_parse(proposal_json);
        std::string text = cap.diagnose_fn(proposal);
        *text_out = dup_string(text);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
