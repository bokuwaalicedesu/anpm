#include "retail_internal.hpp"
#include "anpm/order_lesson.h"

#include <chrono>
#include <mutex>

namespace anpm::retail {

namespace {

thread_local std::string g_last_error;

} // namespace

void clear_error() { g_last_error.clear(); }
void set_error(const std::string &msg) { g_last_error = msg; }
const char *last_error_cstr() { return g_last_error.c_str(); }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) return nullptr;
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

/* ============================================================================
 * Shared Symbolic Expression Tree, Polynomial, Packing & Teacher Graph Eval
 * ============================================================================ */

SymPtr make_leaf(std::string op, std::string value) {
    auto n = std::make_shared<SymTree>();
    n->op = std::move(op);
    n->value = std::move(value);
    return n;
}

SymPtr make_bin(std::string op, SymPtr lhs, SymPtr rhs) {
    auto n = std::make_shared<SymTree>();
    n->op = std::move(op);
    n->left = std::move(lhs);
    n->right = std::move(rhs);
    return n;
}

static BigRat apply_binop(std::string_view op, const BigRat &a, const BigRat &b) {
    if (op == "add") return a + b;
    if (op == "subtract") return a - b;
    if (op == "multiply") return a * b;
    if (op == "divide") return a / b;
    throw ValueError("Unsupported binary operator: " + std::string(op));
}

static bool is_binop(std::string_view op) {
    return op == "add" || op == "subtract" || op == "multiply" || op == "divide";
}

Poly compute_polynomial(const SymTree &tree) {
    const std::string &op = tree.op;
    if (op == "constant") {
        BigRat v = BigRat::parse(tree.value);
        Poly r;
        if (!v.is_zero()) r[{0, 0}] = std::move(v);
        return r;
    }
    if (op == "base") {
        Poly r;
        r[{1, 0}] = BigRat(1);
        return r;
    }
    if (op == "rate" || op == "parameter") {
        Poly r;
        r[{0, 1}] = BigRat(1);
        return r;
    }
    if (!tree.left || !tree.right) throw ValueError("Invalid symbolic node");
    Poly a = compute_polynomial(*tree.left);
    Poly b = compute_polynomial(*tree.right);
    Poly result;
    if (op == "divide") {
        if (b.size() != 1 || b.begin()->first != std::make_pair(0, 0)) {
            throw ValueError("Variable or zero divisor");
        }
        const BigRat &denom = b.begin()->second;
        for (const auto &[k, v] : a) {
            BigRat q = v / denom;
            if (!q.is_zero()) result[k] = std::move(q);
        }
        return result;
    }
    if (op == "multiply") {
        for (const auto &[ka, va] : a) {
            for (const auto &[kb, vb] : b) {
                std::pair<int, int> key{ka.first + kb.first, ka.second + kb.second};
                auto it = result.find(key);
                if (it == result.end()) result[key] = va * vb;
                else it->second = it->second + (va * vb);
            }
        }
    } else if (op == "add" || op == "subtract") {
        result = a;
        for (const auto &[k, v] : b) {
            auto it = result.find(k);
            BigRat lhs = (it == result.end()) ? BigRat(0) : it->second;
            result[k] = (op == "add") ? (lhs + v) : (lhs - v);
        }
    } else {
        throw ValueError("Unsupported symbolic operator: " + op);
    }
    for (auto it = result.begin(); it != result.end();) {
        if (it->second.is_zero()) it = result.erase(it);
        else ++it;
    }
    return result;
}

json pack_sym_tree(const SymTree &tree, bool rename_rate_to_parameter) {
    json nodes = json::array();
    std::map<SymTree, int> index;
    auto visit = [&](auto &&self, const SymTree &term) -> int {
        auto it = index.find(term);
        if (it != index.end()) return it->second;
        json rec = json::object();
        std::string out_op = (rename_rate_to_parameter && term.op == "rate") ? "parameter" : term.op;
        rec["op"] = out_op;
        if (is_binop(term.op)) {
            int l = self(self, *term.left);
            int r = self(self, *term.right);
            rec["inputs"] = json::array({l, r});
        } else {
            rec["inputs"] = json::array();
            if (term.op == "constant") rec["value"] = term.value;
        }
        int id = static_cast<int>(nodes.size());
        index.emplace(term, id);
        nodes.push_back(std::move(rec));
        return id;
    };
    int output = visit(visit, tree);
    return json{{"schema", kExprDagSchema}, {"nodes", std::move(nodes)}, {"output", output}};
}

static const char *teacher_sign(std::string_view op) {
    if (op == "add") return "+";
    if (op == "subtract") return "\xe2\x88\x92"; // Unicode minus U+2212
    if (op == "multiply") return "\xc3\x97";     // Unicode multiply U+00D7
    if (op == "divide") return "/";
    throw ValueError("Unsupported arithmetic op");
}

static BigRat json_to_bigrat(const json &v) {
    if (v.is_string()) return BigRat::parse(v.get_ref<const std::string &>());
    if (v.is_number_integer()) return BigRat(v.get<int64_t>());
    if (v.is_number_unsigned()) return BigRat(BigInt::from_u64(v.get<uint64_t>()), BigInt(1));
    if (v.is_number_float()) return BigRat::parse(v.dump());
    throw ValueError("Non-numeric binding value");
}

std::pair<std::string, BigRat> execute_teacher_graph(const json &graph, const json &bindings,
                                                     json *node_trace_out,
                                                     std::string_view target_id_for_trace) {
    if (!graph.is_object() || graph.value("schema", "") != kExprDagSchema ||
        !graph.contains("nodes") || !graph["nodes"].is_array() ||
        !graph.contains("output") || !graph["output"].is_number_integer()) {
        throw ValueError("Unsupported or incomplete numerical graph");
    }
    const auto &nodes = graph["nodes"];
    size_t n = nodes.size();
    if (n < 1 || n > 32 || graph["output"].get<int64_t>() != static_cast<int64_t>(n - 1)) {
        throw ValueError("Unsupported or incomplete numerical graph");
    }
    std::vector<BigRat> values;
    std::vector<std::string> exprs;
    values.reserve(n);
    exprs.reserve(n);
    for (size_t i = 0; i < n; ++i) {
        const auto &node = nodes[i];
        if (!node.is_object() || !node.contains("op") || !node["op"].is_string() ||
            !node.contains("inputs") || !node["inputs"].is_array()) {
            throw ValueError("Unsupported arithmetic node");
        }
        const std::string op = node["op"].get<std::string>();
        const auto &refs = node["inputs"];
        BigRat value;
        std::string expr;
        std::vector<int> ref_ints;
        ref_ints.reserve(refs.size());
        for (const auto &r : refs) {
            if (!r.is_number_integer() || r.is_boolean()) throw ValueError("Invalid operand edge");
            int64_t idx = r.get<int64_t>();
            if (idx < 0 || static_cast<size_t>(idx) >= i) throw ValueError("Invalid operand edge");
            ref_ints.push_back(static_cast<int>(idx));
        }
        if (is_binop(op)) {
            if (ref_ints.size() != 2) throw ValueError("Invalid operand edge");
            int a = ref_ints[0], b = ref_ints[1];
            value = apply_binop(op, values[a], values[b]);
            expr = "(" + exprs[a] + " " + teacher_sign(op) + " " + exprs[b] + ")";
        } else if (ref_ints.empty() &&
                   (op == "base" || op == "rate" ||
                    (op == "constant" && node.contains("value") && node["value"].is_string() &&
                     (node["value"] == "1" || node["value"] == "100")))) {
            if (op == "constant") {
                value = BigRat::parse(node["value"].get_ref<const std::string &>());
            } else {
                if (!bindings.contains(op)) throw ValueError("Missing binding: " + op);
                value = json_to_bigrat(bindings.at(op));
            }
            expr = value.display();
        } else {
            throw ValueError("Unsupported arithmetic node");
        }
        if (node_trace_out) {
            json iv = json::array();
            for (int r : ref_ints) iv.push_back(values[r].display());
            json entry = {
                {"name", "node_" + std::to_string(i) + "_" + op},
                {"node", static_cast<int>(i)},
                {"operation", op},
                {"operand_nodes", ref_ints},
                {"input_value", std::move(iv)},
                {"output_value", value.display()},
                {"source", "compiled Inkling equation"},
            };
            if (!target_id_for_trace.empty()) {
                entry["node_id"] = std::string(target_id_for_trace) + "/" + std::to_string(i);
            }
            node_trace_out->push_back(std::move(entry));
        }
        values.push_back(std::move(value));
        exprs.push_back(std::move(expr));
    }
    std::string amount = values.back().display();
    std::string unit = bindings.value("unit", std::string{});
    std::string ans = amount + (unit.empty() ? "" : (" " + unit)) + ". " + exprs.back() + " = " + amount + ".";
    return {std::move(ans), std::move(values.back())};
}

/* ============================================================================
 * Money Learning (moc_money_learning.py) & Money Composition (moc_money_composition.py)
 * ============================================================================ */

namespace {

struct OpMeta {
    const char *name;
    const char *quantity;
    const char *arg0;
    const char *arg1;
    const char *title;
};

constexpr std::array<OpMeta, 2> kMoneyOps = {{
    {"flat_fee", "USD", "amount", "fee", "Fixed handling fee"},
    {"discount", "percent", "amount", "percentage", "Percentage discount"},
}};

const OpMeta *find_money_op(std::string_view op) {
    for (const auto &m : kMoneyOps) {
        if (op == m.name) return &m;
    }
    return nullptr;
}

json money_contract(std::string_view op) {
    const OpMeta *m = find_money_op(op);
    if (!m) throw ValueError("Unknown monetary operation");
    return json{
        {"domain", "purchase_adjustment"},
        {"operation", m->name},
        {"policy", "observed-money-equation-v1"},
        {"format", "amount_USD"},
        {"arguments", json::array({m->arg0, m->arg1})},
    };
}

BigRat money_expected(std::string_view op, const BigRat &base, const BigRat &param) {
    if (op == "flat_fee") return base + param;
    if (op == "discount") return base * (BigRat(100) - param) / BigRat(100);
    throw ValueError("Unknown monetary operation");
}

bool match_decimal_len(std::string_view s, size_t max_int, size_t max_frac) {
    if (s.empty()) return false;
    size_t dot = s.find('.');
    std::string_view ip = (dot == std::string_view::npos) ? s : s.substr(0, dot);
    if (ip.empty() || ip.size() > max_int) return false;
    for (char c : ip) if (!is_ascii_digit(c)) return false;
    if (dot != std::string_view::npos) {
        std::string_view fp = s.substr(dot + 1);
        if (fp.empty() || fp.size() > max_frac) return false;
        for (char c : fp) if (!is_ascii_digit(c)) return false;
    }
    return true;
}

/* Exact moc_money_learning.scalar_answer(text). */
std::string money_scalar_answer(std::string_view text) {
    auto lines = split_lines(trim_ws(text));
    if (!lines.empty()) {
        std::string first = trim_ws(lines[0]);
        std::string_view sv = first;
        if (!sv.empty() && sv.back() == '.') sv.remove_suffix(1);
        std::string_view num;
        if (starts_with(sv, "$")) {
            num = sv.substr(1);
        } else if (sv.size() > 3 && iequals_ascii(sv.substr(0, 3), "usd") && is_ascii_space(sv[3])) {
            size_t p = 3;
            while (p < sv.size() && is_ascii_space(sv[p])) ++p;
            num = sv.substr(p);
        }
        if (!num.empty() && match_decimal_len(num, 9, 6)) {
            return BigRat::parse(num).cents();
        }
    }
    throw ValueError("Expected a visible USD total on the first answer line");
}

/* Exact moc_money_learning.scalar_tree(tree, base, parameter). */
BigRat eval_scalar_tree(const SymTree &tree, const BigRat &base, const BigRat &param) {
    if (tree.op == "base") return base;
    if (tree.op == "rate" || tree.op == "parameter") return param;
    if (tree.op == "constant") return BigRat::parse(tree.value);
    BigRat a = eval_scalar_tree(*tree.left, base, param);
    BigRat b = eval_scalar_tree(*tree.right, base, param);
    return apply_binop(tree.op, a, b);
}

/* Recursive descent parser matching Python ast.parse(expr, mode="eval").body for arithmetic. */
struct ExprAst {
    enum Kind { Constant, Name, Unary, BinOp } kind = Constant;
    std::string text;
    std::string op; // for BinOp: add/subtract/multiply/divide; for Unary: uadd/usub
    std::unique_ptr<ExprAst> left;
    std::unique_ptr<ExprAst> right;
    int ast_walk_count() const {
        if (kind == Constant || kind == Name) return 1;
        if (kind == Unary) return 2 + left->ast_walk_count();
        return 2 + left->ast_walk_count() + right->ast_walk_count();
    }
};

struct ExprParser {
    std::string_view s;
    size_t pos = 0;

    void skip_ws() {
        while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
    }

    std::unique_ptr<ExprAst> parse_all() {
        auto node = parse_add();
        skip_ws();
        if (pos != s.size()) throw ValueError("Unparseable teacher equation");
        return node;
    }

    std::unique_ptr<ExprAst> parse_add() {
        auto lhs = parse_mul();
        while (true) {
            skip_ws();
            if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
                char c = s[pos++];
                auto rhs = parse_mul();
                auto n = std::make_unique<ExprAst>();
                n->kind = ExprAst::BinOp;
                n->op = (c == '+') ? "add" : "subtract";
                n->left = std::move(lhs);
                n->right = std::move(rhs);
                lhs = std::move(n);
            } else {
                break;
            }
        }
        return lhs;
    }

    std::unique_ptr<ExprAst> parse_mul() {
        auto lhs = parse_unary();
        while (true) {
            skip_ws();
            if (pos < s.size() && (s[pos] == '*' || s[pos] == '/')) {
                char c = s[pos++];
                // Reject ** and // as unsupported ops (matching Python Pow/FloorDiv)
                if (pos < s.size() && s[pos] == c) {
                    ++pos;
                    auto rhs = parse_unary();
                    auto n = std::make_unique<ExprAst>();
                    n->kind = ExprAst::BinOp;
                    n->op = (c == '*') ? "pow" : "floordiv";
                    n->left = std::move(lhs);
                    n->right = std::move(rhs);
                    lhs = std::move(n);
                    continue;
                }
                auto rhs = parse_unary();
                auto n = std::make_unique<ExprAst>();
                n->kind = ExprAst::BinOp;
                n->op = (c == '*') ? "multiply" : "divide";
                n->left = std::move(lhs);
                n->right = std::move(rhs);
                lhs = std::move(n);
            } else {
                break;
            }
        }
        return lhs;
    }

    std::unique_ptr<ExprAst> parse_unary() {
        skip_ws();
        if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) {
            char c = s[pos++];
            auto operand = parse_unary();
            auto n = std::make_unique<ExprAst>();
            n->kind = ExprAst::Unary;
            n->op = (c == '+') ? "uadd" : "usub";
            n->left = std::move(operand);
            return n;
        }
        return parse_primary();
    }

    std::unique_ptr<ExprAst> parse_primary() {
        skip_ws();
        if (pos >= s.size()) throw ValueError("Unparseable teacher equation");
        if (s[pos] == '(') {
            ++pos;
            auto inner = parse_add();
            skip_ws();
            if (pos >= s.size() || s[pos] != ')') throw ValueError("Unparseable teacher equation");
            ++pos;
            return inner;
        }
        if (is_ascii_digit(s[pos]) || (s[pos] == '.' && pos + 1 < s.size() && is_ascii_digit(s[pos + 1]))) {
            size_t start = pos;
            while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            if (pos < s.size() && s[pos] == '.') {
                ++pos;
                while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            }
            if (pos < s.size() && (s[pos] == 'e' || s[pos] == 'E')) {
                ++pos;
                if (pos < s.size() && (s[pos] == '+' || s[pos] == '-')) ++pos;
                if (pos >= s.size() || !is_ascii_digit(s[pos])) throw ValueError("Unparseable teacher equation");
                while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
            }
            auto n = std::make_unique<ExprAst>();
            n->kind = ExprAst::Constant;
            n->text = std::string(s.substr(start, pos - start));
            return n;
        }
        if (is_ascii_alpha(s[pos]) || s[pos] == '_') {
            size_t start = pos;
            while (pos < s.size() && is_ascii_word(s[pos])) ++pos;
            auto n = std::make_unique<ExprAst>();
            n->kind = ExprAst::Name;
            n->text = std::string(s.substr(start, pos - start));
            return n;
        }
        throw ValueError("Unparseable teacher equation");
    }
};

std::vector<SymPtr> lift_interpretations(const ExprAst &node,
                                         const std::vector<std::pair<BigRat, SymPtr>> &roles) {
    if (node.kind == ExprAst::Constant && match_decimal_len(node.text, 9, 6)) {
        BigRat val = BigRat::parse(node.text);
        std::vector<SymPtr> out;
        for (const auto &[rv, tree] : roles) {
            if (rv == val) out.push_back(tree);
        }
        return out;
    }
    if (node.kind == ExprAst::BinOp && is_binop(node.op)) {
        auto left = lift_interpretations(*node.left, roles);
        auto right = lift_interpretations(*node.right, roles);
        if (left.size() * right.size() > 256) {
            throw ValueError("The equation has too many possible literal assignments");
        }
        std::vector<SymPtr> out;
        out.reserve(left.size() * right.size());
        for (const auto &a : left) {
            for (const auto &b : right) {
                out.push_back(make_bin(node.op, a, b));
            }
        }
        return out;
    }
    throw ValueError("The equation contains an unsupported term");
}

Poly target_money_polynomial(std::string_view op) {
    Poly p;
    if (op == "flat_fee") {
        p[{1, 0}] = BigRat(1);
        p[{0, 1}] = BigRat(1);
    } else {
        p[{1, 0}] = BigRat(1);
        p[{1, 1}] = BigRat(BigInt(-1), BigInt(100));
    }
    return p;
}

bool matches_money_proof(const SymTree &tree, std::string_view op) {
    try {
        return compute_polynomial(tree) == target_money_polynomial(op);
    } catch (const std::exception &) {
        return false;
    }
}

std::set<SymTree> local_alternatives(const SymTree &tree) {
    if (!is_binop(tree.op)) return {};
    static constexpr std::array<const char *, 4> kOps = {"add", "subtract", "multiply", "divide"};
    std::set<SymTree> pool;
    for (const char *choice : kOps) {
        pool.insert(*make_bin(choice, tree.left, tree.right));
        pool.insert(*make_bin(choice, tree.right, tree.left));
    }
    for (const auto &other : local_alternatives(*tree.left)) {
        pool.insert(*make_bin(tree.op, std::make_shared<SymTree>(other), tree.right));
    }
    for (const auto &other : local_alternatives(*tree.right)) {
        pool.insert(*make_bin(tree.op, tree.left, std::make_shared<SymTree>(other)));
    }
    return pool;
}

bool tree_matches_point(const SymTree &tree, const BigRat &x, const BigRat &p, const BigRat &ans) {
    try {
        return eval_scalar_tree(tree, x, p) == ans;
    } catch (const std::domain_error &) {
        return false;
    }
}

struct CompiledEquation {
    json graph;
    json provenance;
    json diagnostics;
};

CompiledEquation compile_money_equation(const json &example, const json &response) {
    if (!response.is_object()) {
        throw ValueError("A completed teacher call with model positions and request ID is required");
    }
    std::string finish = response.value("finish_reason", "");
    int64_t prompt_rows = response.contains("prompt_rows") && response["prompt_rows"].is_number_integer()
                              ? response["prompt_rows"].get<int64_t>()
                              : 0;
    std::string req_id = response.contains("id") && response["id"].is_string()
                             ? response["id"].get<std::string>()
                             : "";
    if ((finish != "eos" && finish != "stop") || prompt_rows <= 0 || req_id.empty()) {
        throw ValueError("A completed teacher call with model positions and request ID is required");
    }
    std::string op = example.at("operation").get<std::string>();
    std::string base_s = example.at("base").get<std::string>();
    std::string param_s = example.at("parameter").get<std::string>();
    BigRat base = BigRat::parse(base_s);
    BigRat param = BigRat::parse(param_s);
    std::string text = response.at("answer").get<std::string>();
    BigRat total = money_expected(op, base, param);
    if (money_scalar_answer(text) != total.cents()) {
        throw ValueError("Inkling's returned amount failed the independent currency check");
    }
    std::vector<std::string> lines;
    for (const auto &raw_line : split_lines(trim_ws(text))) {
        std::string t = trim_ws(raw_line);
        if (!t.empty()) lines.push_back(std::move(t));
    }
    if (lines.size() != 2 || utf8_length(lines[1]) > 200 ||
        std::count(lines[1].begin(), lines[1].end(), '=') != 1) {
        throw ValueError("Expected one visible arithmetic equation after the answer");
    }
    size_t eq_pos = lines[1].find('=');
    std::string expr = trim_ws(std::string_view(lines[1]).substr(0, eq_pos));
    std::string rhs = trim_ws(std::string_view(lines[1]).substr(eq_pos + 1));
    // Match (?:USD\s+|\$)?({NUMBER})(?:\s+USD)?\.? (case-insensitive)
    {
        std::string_view sv = rhs;
        if (!sv.empty() && sv.back() == '.') sv.remove_suffix(1);
        if (starts_with(sv, "$")) {
            sv.remove_prefix(1);
        } else if (sv.size() > 3 && iequals_ascii(sv.substr(0, 3), "usd") && is_ascii_space(sv[3])) {
            size_t p = 3;
            while (p < sv.size() && is_ascii_space(sv[p])) ++p;
            sv.remove_prefix(p);
        }
        if (sv.size() > 3 && iequals_ascii(sv.substr(sv.size() - 3), "usd") &&
            is_ascii_space(sv[sv.size() - 4])) {
            size_t p = sv.size() - 3;
            while (p > 0 && is_ascii_space(sv[p - 1])) --p;
            sv = sv.substr(0, p);
        }
        if (!match_decimal_len(sv, 9, 6) || BigRat::parse(sv) != total) {
            throw ValueError("The equation right-hand side failed the numerical check");
        }
    }
    expr = replace_all(expr, "\xc3\x97", "*");
    expr = replace_all(expr, "\xc3\xb7", "/");
    expr = replace_all(expr, "\xe2\x88\x92", "-");

    auto B = make_leaf("base");
    auto R = make_leaf("rate");
    auto ONE = make_leaf("constant", "1");
    auto HUNDRED = make_leaf("constant", "100");
    auto FRACTION = make_bin("divide", R, HUNDRED);

    std::vector<std::pair<BigRat, SymPtr>> roles = {
        {base, B},
        {param, R},
        {BigRat(1), ONE},
        {BigRat(100), HUNDRED},
    };
    if (op == "discount") {
        roles.emplace_back(param / BigRat(100), FRACTION);
        roles.emplace_back((BigRat(100) - param) / BigRat(100), make_bin("subtract", ONE, FRACTION));
    }

    ExprParser parser{expr, 0};
    auto ast_root = parser.parse_all();
    if (ast_root->ast_walk_count() > 32) {
        throw ValueError("Teacher equation exceeds the graph size budget");
    }
    auto lifts = lift_interpretations(*ast_root, roles);
    SymPtr chosen;
    for (const auto &t : lifts) {
        if (matches_money_proof(*t, op)) {
            chosen = t;
            break;
        }
    }
    if (!chosen) {
        throw ValueError("No role assignment for the observed equation proves the requested operation");
    }

    static constexpr std::array<std::pair<const char *, const char *>, 5> kChallenges = {{
        {"0", "0"}, {"41", "0"}, {"32", "5"}, {"17.50", "10"}, {"11", "100"},
    }};
    std::vector<std::pair<BigRat, BigRat>> probes;
    json checks = json::array();
    for (const auto &[xs, ps] : kChallenges) {
        BigRat x = BigRat::parse(xs), p = BigRat::parse(ps);
        probes.emplace_back(x, p);
        std::string exp_str = money_expected(op, x, p).display();
        std::string act_str = eval_scalar_tree(*chosen, x, p).display();
        checks.push_back({
            {"base", x.display()},
            {"parameter", p.display()},
            {"expected", exp_str},
            {"actual", act_str},
        });
        if (act_str != exp_str) {
            throw ValueError("Candidate failed the changed-input qualification");
        }
    }
    auto pool = local_alternatives(*chosen);
    pool.insert(*chosen);
    size_t fits_sample = 0;
    size_t fits_changed = 0;
    size_t poly_equiv = 0;
    for (const auto &t : pool) {
        if (tree_matches_point(t, base, param, total)) {
            ++fits_sample;
            bool all_ok = true;
            for (const auto &[x, p] : probes) {
                if (!tree_matches_point(t, x, p, money_expected(op, x, p))) {
                    all_ok = false;
                    break;
                }
            }
            if (all_ok) {
                ++fits_changed;
                if (matches_money_proof(t, op)) ++poly_equiv;
            }
        }
    }

    json diagnostics = {
        {"grammar", "Observed tree plus all single-operation substitutions and operand reversals"},
        {"type_compatible", pool.size()},
        {"fit_teacher_number", fits_sample},
        {"fit_changed_inputs", fits_changed},
        {"polynomial_equivalent", poly_equiv},
        {"literal_assignments", lifts.size()},
        {"checks", checks},
    };
    json graph = pack_sym_tree(*chosen, true);
    json provenance = {
        {"source", "visible Inkling equation"},
        {"teacher_request_id", req_id},
        {"teacher_answer_sha256", sha256_hex(text)},
        {"teacher_equation", lines[1]},
        {"teacher_inputs", json::array({base_s, param_s})},
        {"proof", "Exact rational polynomial identity in independent amount and parameter variables"},
        {"qualification_cases", checks.size()},
    };
    return {std::move(graph), std::move(provenance), std::move(diagnostics)};
}

/* Money composition parser (exact moc_money_composition.py). */
constexpr const char *kMoneyBoundary =
    "The requested sequence needs an explicit order (e.g. first charge the fee, then apply the discount).";

bool parse_money_amount_prefix(std::string_view s, size_t &pos, std::string &amt_out) {
    size_t p = pos;
    if (p < s.size() && s[p] == '$') {
        ++p;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
    } else if (p + 4 <= s.size() && s.substr(p, 3) == "usd" && is_ascii_space(s[p + 3])) {
        p += 3;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
    } else {
        return false;
    }
    size_t start = p;
    size_t icnt = 0;
    while (p < s.size() && is_ascii_digit(s[p]) && icnt < 8) { ++p; ++icnt; }
    if (icnt == 0) return false;
    if (p < s.size() && s[p] == '.' && p + 1 < s.size() && is_ascii_digit(s[p + 1])) {
        size_t q = p + 1;
        size_t fcnt = 0;
        while (q < s.size() && is_ascii_digit(s[q]) && fcnt < 2) { ++q; ++fcnt; }
        p = q;
    }
    amt_out.assign(s.substr(start, p - start));
    pos = p;
    return true;
}

std::optional<std::pair<std::string, std::string>> parse_money_action(std::string_view raw) {
    std::string text = trim_ws(raw);
    if (starts_with(text, "first ")) text = text.substr(6);
    std::string_view sv = text;

    // FEE: add (?:a |an )?(?:fixed handling|handling|fixed) fee of {MONEY}
    if (starts_with(sv, "add ")) {
        size_t p = 4;
        if (starts_with(sv.substr(p), "a ")) p += 2;
        else if (starts_with(sv.substr(p), "an ")) p += 3;
        bool matched_kind = false;
        for (std::string_view kind : {"fixed handling fee of ", "handling fee of ", "fixed fee of "}) {
            if (starts_with(sv.substr(p), kind)) {
                p += kind.size();
                matched_kind = true;
                break;
            }
        }
        if (matched_kind) {
            std::string amt;
            if (parse_money_amount_prefix(sv, p, amt) && p == sv.size()) {
                return std::make_pair(std::string("flat_fee"), std::move(amt));
            }
        }
    }

    // DISCOUNT:
    // 1. apply (?:a )?({AMOUNT})\s*(?:%|percent) discount
    // 2. take ({AMOUNT})\s*(?:%|percent) off
    // 3. apply a discount of ({AMOUNT})\s*(?:%|percent)
    auto parse_rate_unit = [&](size_t p, std::string &num, std::string_view tail) -> bool {
        size_t start = p;
        size_t icnt = 0;
        while (p < sv.size() && is_ascii_digit(sv[p]) && icnt < 8) { ++p; ++icnt; }
        if (icnt == 0) return false;
        if (p < sv.size() && sv[p] == '.' && p + 1 < sv.size() && is_ascii_digit(sv[p + 1])) {
            size_t q = p + 1;
            size_t fcnt = 0;
            while (q < sv.size() && is_ascii_digit(sv[q]) && fcnt < 2) { ++q; ++fcnt; }
            p = q;
        }
        num.assign(sv.substr(start, p - start));
        while (p < sv.size() && is_ascii_space(sv[p])) ++p;
        if (starts_with(sv.substr(p), "%")) p += 1;
        else if (starts_with(sv.substr(p), "percent")) p += 7;
        else return false;
        return sv.substr(p) == tail;
    };

    std::string num;
    if (starts_with(sv, "apply a discount of ")) {
        if (parse_rate_unit(20, num, "") && BigRat::parse(num) <= BigRat(100)) {
            return std::make_pair(std::string("discount"), std::move(num));
        }
    } else if (starts_with(sv, "apply ")) {
        size_t p = 6;
        if (starts_with(sv.substr(p), "a ")) p += 2;
        if (parse_rate_unit(p, num, " discount") && BigRat::parse(num) <= BigRat(100)) {
            return std::make_pair(std::string("discount"), std::move(num));
        }
    } else if (starts_with(sv, "take ")) {
        if (parse_rate_unit(5, num, " off") && BigRat::parse(num) <= BigRat(100)) {
            return std::make_pair(std::string("discount"), std::move(num));
        }
    }
    return std::nullopt;
}

/* Split by ORDER: \s*(?:,\s*(?:and )?then\s+|\s+(?:and then|then|followed by)\s+|,\s*followed by\s+) */
std::vector<std::string> split_money_order(std::string_view s) {
    std::vector<std::string> parts;
    size_t seg_start = 0;
    size_t i = 0;
    while (i < s.size()) {
        size_t p = i;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        size_t match_end = std::string_view::npos;
        if (p < s.size() && s[p] == ',') {
            size_t q = p + 1;
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            for (std::string_view kw : {"and then", "then", "followed by"}) {
                if (starts_with(s.substr(q), kw)) {
                    size_t r = q + kw.size();
                    if (r < s.size() && is_ascii_space(s[r])) {
                        while (r < s.size() && is_ascii_space(s[r])) ++r;
                        match_end = r;
                        break;
                    }
                }
            }
        } else if (p > i) {
            for (std::string_view kw : {"and then", "then", "followed by"}) {
                if (starts_with(s.substr(p), kw)) {
                    size_t r = p + kw.size();
                    if (r < s.size() && is_ascii_space(s[r])) {
                        while (r < s.size() && is_ascii_space(s[r])) ++r;
                        match_end = r;
                        break;
                    }
                }
            }
        }
        if (match_end != std::string_view::npos) {
            parts.emplace_back(s.substr(seg_start, i - seg_start));
            seg_start = match_end;
            i = match_end;
        } else {
            ++i;
        }
    }
    parts.emplace_back(s.substr(seg_start));
    return parts;
}

/* Split by UNORDERED: \s+and\s+|\s*,\s* */
std::pair<bool, std::vector<std::string>> split_money_unordered(std::string_view s) {
    std::vector<std::string> parts;
    bool found = false;
    size_t seg_start = 0;
    size_t i = 0;
    while (i < s.size()) {
        size_t p = i;
        while (p < s.size() && is_ascii_space(s[p])) ++p;
        size_t match_end = std::string_view::npos;
        if (p > i && starts_with(s.substr(p), "and") && p + 3 < s.size() && is_ascii_space(s[p + 3])) {
            size_t r = p + 3;
            while (r < s.size() && is_ascii_space(s[r])) ++r;
            match_end = r;
        } else if (p < s.size() && s[p] == ',') {
            size_t r = p + 1;
            while (r < s.size() && is_ascii_space(s[r])) ++r;
            match_end = r;
        }
        if (match_end != std::string_view::npos) {
            found = true;
            parts.emplace_back(s.substr(seg_start, i - seg_start));
            seg_start = match_end;
            i = match_end;
        } else {
            ++i;
        }
    }
    parts.emplace_back(s.substr(seg_start));
    return {found, std::move(parts)};
}

std::optional<json> parse_money_prompt(std::string_view prompt) {
    std::string text = collapse_ws(ascii_tolower(prompt));
    std::string_view sv = text;
    size_t p = 0;
    bool open_ok = false;
    for (std::string_view pfx : {"a purchase starts at ", "the starting price is ", "an item costs "}) {
        if (starts_with(sv, pfx)) {
            p = pfx.size();
            open_ok = true;
            break;
        }
    }
    if (!open_ok) return std::nullopt;
    std::string amount;
    if (!parse_money_amount_prefix(sv, p, amount)) return std::nullopt;
    if (p + 2 > sv.size() || sv[p] != '.' || !is_ascii_space(sv[p + 1])) return std::nullopt;
    ++p;
    while (p < sv.size() && is_ascii_space(sv[p])) ++p;
    if (p >= sv.size()) return std::nullopt;
    std::string_view body = sv.substr(p);

    // QUESTION: [.]\s+(?:what is the (?:new |final )?total|give the (?:final )?total)[?.!]?$
    std::string_view body_no_punct = body;
    if (!body_no_punct.empty() &&
        (body_no_punct.back() == '?' || body_no_punct.back() == '.' || body_no_punct.back() == '!')) {
        body_no_punct.remove_suffix(1);
    }
    size_t q_start = std::string_view::npos;
    for (std::string_view q_sfx : {"what is the new total", "what is the final total",
                                   "what is the total", "give the final total", "give the total"}) {
        if (ends_with(body_no_punct, q_sfx)) {
            size_t before = body_no_punct.size() - q_sfx.size();
            if (before >= 2 && is_ascii_space(body_no_punct[before - 1])) {
                size_t sp = before - 1;
                while (sp > 0 && is_ascii_space(body_no_punct[sp - 1])) --sp;
                if (sp > 0 && body_no_punct[sp - 1] == '.') {
                    q_start = sp - 1;
                    break;
                }
            }
        }
    }
    if (q_start == std::string_view::npos) {
        return json{{"reason", "The requested output or input clauses are outside the supported monetary contract."}};
    }
    std::string_view instructions = body.substr(0, q_start);
    auto steps = split_money_order(instructions);
    bool unordered = false;
    if (steps.size() == 1) {
        auto [u, usteps] = split_money_unordered(instructions);
        if (u) {
            unordered = true;
            steps = std::move(usteps);
        }
    }
    std::vector<std::pair<std::string, std::string>> actions;
    for (const auto &s : steps) {
        auto act = parse_money_action(s);
        if (!act) {
            return json{{"reason", "Unable to bind each adjustment, its unit and its numeric argument."}};
        }
        actions.push_back(std::move(*act));
    }
    if (actions.size() > 2) {
        return json{{"reason", "Unable to bind each adjustment, its unit and its numeric argument."}};
    }
    if (actions.size() == 2 && actions[0].first == actions[1].first) {
        return json{{"reason", "This composition version requires distinct adjustments."}};
    }
    std::vector<std::string> order;
    for (const auto &[op, _] : actions) order.push_back(op);
    json choices = json::array();
    if (order.size() == 1) {
        choices.push_back({{"order", order}, {"selected", !unordered}});
    } else if (order.size() == 2) {
        choices.push_back({{"order", json::array({order[0], order[1]})}, {"selected", !unordered}});
        choices.push_back({{"order", json::array({order[1], order[0]})}, {"selected", false}});
    }
    if (unordered) {
        return json{{"reason", kMoneyBoundary}, {"plan_candidates", std::move(choices)}};
    }
    json act_json = json::array();
    for (const auto &[op, num] : actions) act_json.push_back(json::array({op, num}));
    return json{
        {"base", amount},
        {"actions", std::move(act_json)},
        {"plan_candidates", std::move(choices)},
    };
}

/* Execute a single monetary graph via libanpm_arena.so when possible and produce
 * exact BigRat trace events/edges matching moc_money_composition.evaluate(). */
struct EvalResult {
    BigRat value;
    json events;
    json edges;
};

void verify_with_arena_if_fits(const json &nodes, const BigRat &amount, const BigRat &param,
                               const BigRat &expected_out) {
    if (!amount.fits_i64() || !param.fits_i64()) return;
    size_t n = nodes.size();
    std::vector<anpm_node> anpm_nodes(n);
    for (size_t i = 0; i < n; ++i) {
        const auto &nd = nodes[i];
        std::string op = nd["op"].get<std::string>();
        const auto &refs = nd["inputs"];
        if (op == "base") anpm_nodes[i] = {ANPM_BASE, 0, 0};
        else if (op == "parameter" || op == "rate") anpm_nodes[i] = {ANPM_RATE, 0, 0};
        else if (op == "constant" && nd.value("value", "") == "1") anpm_nodes[i] = {ANPM_ONE, 0, 0};
        else if (op == "constant" && nd.value("value", "") == "100") anpm_nodes[i] = {ANPM_HUNDRED, 0, 0};
        else if (op == "add") anpm_nodes[i] = {ANPM_ADD, refs[0].get<uint32_t>(), refs[1].get<uint32_t>()};
        else if (op == "subtract") anpm_nodes[i] = {ANPM_SUB, refs[0].get<uint32_t>(), refs[1].get<uint32_t>()};
        else if (op == "multiply") anpm_nodes[i] = {ANPM_MUL, refs[0].get<uint32_t>(), refs[1].get<uint32_t>()};
        else if (op == "divide") anpm_nodes[i] = {ANPM_DIV, refs[0].get<uint32_t>(), refs[1].get<uint32_t>()};
        else return;
    }
    anpm_arena *arena = anpm_arena_create();
    if (!arena) return;
    uint32_t handle = 0;
    if (anpm_arena_add(arena, anpm_nodes.data(), static_cast<uint32_t>(n), &handle) == ANPM_OK) {
        anpm_plan *plan = nullptr;
        if (anpm_plan_create(arena, &handle, 1, nullptr, 0, &plan) == ANPM_OK) {
            anpm_binding binding{
                {amount.num.to_i64(), amount.den.to_i64()},
                {param.num.to_i64(), param.den.to_i64()},
                1,
            };
            std::array<anpm_trace, 32> events{};
            uint32_t count = 0, ops = 0;
            int rc = anpm_plan_run(plan, &binding, events.data(), 32, &count, &ops);
            if (rc == ANPM_OK && count > 0) {
                const anpm_ratio &res = events[count - 1].value;
                BigRat arena_val(BigInt(res.num), BigInt(res.den));
                if (arena_val != expected_out) {
                    anpm_plan_destroy(plan);
                    anpm_arena_destroy(arena);
                    throw ValueError("Arena execution disagreed with exact rational evaluation");
                }
            }
            anpm_plan_destroy(plan);
        }
    }
    anpm_arena_destroy(arena);
}

EvalResult evaluate_money_graph(const json &graph, const BigRat &amount, const BigRat &param,
                                std::string_view record_id,
                                std::optional<std::string> input_source = std::nullopt) {
    if (!graph.is_object() || graph.value("schema", "") != kExprDagSchema ||
        !graph.contains("nodes") || !graph["nodes"].is_array() ||
        !graph.contains("output") || !graph["output"].is_number_integer()) {
        throw ValueError("Invalid monetary graph structure");
    }
    const auto &nodes = graph["nodes"];
    size_t n = nodes.size();
    if (n == 0 || n > 32 || graph["output"].get<int64_t>() != static_cast<int64_t>(n - 1)) {
        throw ValueError("Invalid monetary graph structure");
    }
    std::vector<BigRat> values;
    values.reserve(n);
    json events = json::array();
    json edges = json::array();
    for (size_t i = 0; i < n; ++i) {
        const auto &node = nodes[i];
        if (!node.is_object() || !node.contains("op") || !node["op"].is_string() ||
            !node.contains("inputs") || !node["inputs"].is_array()) {
            throw ValueError("Unsupported node or arity in admitted monetary computation");
        }
        std::string op = node["op"].get<std::string>();
        const auto &refs = node["inputs"];
        std::vector<BigRat> inputs;
        json producer_ids = json::array();
        std::string key = std::string(record_id) + "/" + std::to_string(i);
        for (size_t slot = 0; slot < refs.size(); ++slot) {
            const auto &r = refs[slot];
            if (!r.is_number_integer() || r.is_boolean()) throw ValueError("Invalid operand index");
            int64_t j = r.get<int64_t>();
            if (j < 0 || static_cast<size_t>(j) >= i) throw ValueError("Invalid operand index");
            inputs.push_back(values[static_cast<size_t>(j)]);
            std::string src = std::string(record_id) + "/" + std::to_string(j);
            producer_ids.push_back(src);
            edges.push_back({
                {"source", std::move(src)},
                {"target", key},
                {"slot", slot},
                {"kind", "operand"},
            });
        }
        BigRat output;
        if (is_binop(op) && inputs.size() == 2) {
            output = apply_binop(op, inputs[0], inputs[1]);
        } else if (op == "base" && refs.empty()) {
            output = amount;
            if (input_source && !input_source->empty()) {
                edges.push_back({
                    {"source", *input_source},
                    {"target", key},
                    {"slot", 0},
                    {"kind", "pathway"},
                });
                producer_ids = json::array({*input_source});
                inputs = {amount};
            }
        } else if (op == "parameter" && refs.empty()) {
            output = param;
        } else if (op == "constant" && refs.empty() && node.contains("value") &&
                   node["value"].is_string() && (node["value"] == "1" || node["value"] == "100")) {
            output = BigRat::parse(node["value"].get_ref<const std::string &>());
        } else {
            throw ValueError("Unsupported node or arity in admitted monetary computation");
        }
        json input_vals = json::array();
        for (const auto &v : inputs) input_vals.push_back(v.display());
        events.push_back({
            {"id", key},
            {"op", op},
            {"local_index", i},
            {"contract_id", std::string(record_id)},
            {"inputs", std::move(producer_ids)},
            {"input_values", std::move(input_vals)},
            {"value", output.display()},
        });
        values.push_back(std::move(output));
    }
    const BigRat &final_val = values[n - 1];
    verify_with_arena_if_fits(nodes, amount, param, final_val);
    return {final_val, std::move(events), std::move(edges)};
}

json serve_money_binding(anpm_store *store, const json &parsed,
                         std::chrono::steady_clock::time_point start_tp) {
    json result = {
        {"accepted", false},
        {"reason", parsed.contains("reason") ? parsed["reason"] : json(nullptr)},
        {"plan_candidates", parsed.contains("plan_candidates") ? parsed["plan_candidates"] : json::array()},
        {"nodes", json::array()},
        {"edges", json::array()},
        {"pathways", json::array()},
    };
    if (!result["reason"].is_null() &&
        !(result["reason"].is_string() && result["reason"].get_ref<const std::string &>().empty())) {
        return result;
    }
    auto bind_done = std::chrono::steady_clock::now();
    struct ResolvedStep {
        std::string op;
        BigRat param;
        json contract;
        json graph;
        std::string record_id;
    };
    std::vector<ResolvedStep> records;
    try {
        for (const auto &act : parsed.at("actions")) {
            std::string op = act[0].get<std::string>();
            std::string num = act[1].get<std::string>();
            json c = money_contract(op);
            auto rec = store_lookup_execution(store, c);
            if (!rec) {
                const OpMeta *meta = find_money_op(op);
                result["reason"] = "No admitted " + ascii_tolower(meta->title) + " pathway.";
                return result;
            }
            std::string rid = contract_id_hex(c);
            records.push_back({std::move(op), BigRat::parse(num), std::move(c), rec->at("graph"), std::move(rid)});
        }
        auto lookup_done = std::chrono::steady_clock::now();
        BigRat amount = BigRat::parse(parsed.at("base").get_ref<const std::string &>());
        std::optional<std::string> source;
        for (const auto &r : records) {
            BigRat arg = amount;
            auto ev = evaluate_money_graph(r.graph, amount, r.param, r.record_id, source);
            amount = std::move(ev.value);
            source = ev.events.back().at("id").get<std::string>();
            result["pathways"].push_back({
                {"contract", r.contract},
                {"contract_id", r.record_id},
                {"operation", r.op},
                {"input_value", arg.display()},
                {"parameter", r.param.display()},
                {"output_node", *source},
                {"output_value", amount.display()},
            });
            for (auto &n : ev.events) result["nodes"].push_back(std::move(n));
            for (auto &e : ev.edges) result["edges"].push_back(std::move(e));
        }
        auto stop_tp = std::chrono::steady_clock::now();
        auto ms_diff = [](auto a, auto b) -> double {
            return static_cast<double>(
                       std::chrono::duration_cast<std::chrono::nanoseconds>(b - a).count()) /
                   1e6;
        };
        std::string tot = amount.cents();
        result["accepted"] = true;
        result["total"] = tot;
        result["answer"] = "USD " + tot;
        result["reason"] = "All required pathways were admitted and the request specified their execution order.";
        result["timings_ms"] = {
            {"bind", ms_diff(start_tp, bind_done)},
            {"lookup", ms_diff(bind_done, lookup_done)},
            {"execute_with_trace", ms_diff(lookup_done, stop_tp)},
            {"total", ms_diff(start_tp, stop_tp)},
        };
        return result;
    } catch (const std::exception &exc) {
        result["reason"] = std::string("Could not execute an admitted graph: ") + exc.what();
        return result;
    }
}

/* ============================================================================
 * Learned Order Classifier & Checkpoint (moc_learned_order.py, moc_order_checkpoint.py)
 * ============================================================================ */

constexpr const char *kOrderSchema = "anpm.order-model.v1";

fs::path order_checkpoint_file(const char *store_path) {
    return fs::path(store_path) / "routers" / "money-order-v1.json";
}

struct CachedOrderModel {
    std::string path;
    ino_t inode = 0;
    off_t size = 0;
    int64_t mtime_ns = 0;
    json model;
};

std::mutex g_order_cache_mu;
std::vector<CachedOrderModel> g_order_cache;

std::optional<json> load_order_model_file(const fs::path &target) {
    struct stat st{};
    if (::stat(target.c_str(), &st) != 0) {
        if (errno == ENOENT || errno == ENOTDIR) return std::nullopt;
        throw std::runtime_error("Cannot stat order checkpoint: " + std::string(std::strerror(errno)));
    }
    int64_t mtime_ns = static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL +
                       static_cast<int64_t>(st.st_mtim.tv_nsec);
    std::string pstr = target.string();
    {
        std::lock_guard<std::mutex> lk(g_order_cache_mu);
        for (const auto &c : g_order_cache) {
            if (c.path == pstr && c.inode == st.st_ino && c.size == st.st_size && c.mtime_ns == mtime_ns) {
                return c.model;
            }
        }
    }
    Bytes raw = read_file_bytes(target);
    json model = json::parse(raw.begin(), raw.end());
    if (!model.is_object() || model.value("schema", "") != kOrderSchema ||
        !model.contains("features") || !model["features"].is_object()) {
        throw ValueError("Invalid learned order classifier");
    }
    {
        std::lock_guard<std::mutex> lk(g_order_cache_mu);
        if (g_order_cache.size() >= 12) g_order_cache.erase(g_order_cache.begin());
        g_order_cache.push_back({pstr, st.st_ino, st.st_size, mtime_ns, model});
    }
    return model;
}

const std::unordered_set<std::string> &order_fee_words() {
    static const std::unordered_set<std::string> k = {"fee", "surcharge", "charge"};
    return k;
}

const std::unordered_set<std::string> &order_discount_words() {
    static const std::unordered_set<std::string> k = {"discount", "markdown", "rebate", "reduction", "off"};
    return k;
}

const std::unordered_set<std::string> &order_cues() {
    static const std::unordered_set<std::string> k = [] {
        std::unordered_set<std::string> s;
        for (const auto &w : split_ws(
                 "before after then next first second last finally afterwards afterward subsequently once prior "
                 "following followed precede precedes preceding start begin finish initially later earlier "
                 "subsequent lastly beforehand ultimately finalise finalize")) {
            s.insert(w);
        }
        return s;
    }();
    return k;
}

const std::unordered_map<std::string, std::string> &order_morph() {
    static const std::unordered_map<std::string, std::string> k = {
        {"afterward", "afterwards"},
        {"lastly", "last"},
        {"preceding", "precede"},
        {"precedes", "precede"},
        {"initially", "first"},
        {"finally", "last"},
    };
    return k;
}

const std::unordered_set<std::string> &order_domain_words() {
    static const std::unordered_set<std::string> k = [] {
        std::unordered_set<std::string> s = order_cues();
        for (const auto &w : split_ws(
                 "a an the this that my your our its it i me we you us their they to on in of at so as "
                 "is are was be being been by and with from for into onto out once just only now "
                 "up how much what s do does would should could can will shall have has get gets "
                 "give tell find want like need use using calculate compute show quote total final "
                 "ending resulting new full amount balance price starting initial original base "
                 "cost costs costing purchase order cart bill billing checkout pay paid paying "
                 "owe owes owed spend money usd dollar dollars per cent percentage percent fixed "
                 "flat handling service processing fee fees charge charges surcharge discount discounts "
                 "deduction reduction markdown rebate off cut add adds added adding include includes "
                 "included including apply applies applied applying take takes taking taken deduct "
                 "deducts deducting deducted subtract subtracting subtracted remove removing removed "
                 "charge charging charged discounted discounting subtracts adjust adjustment "
                 "adjustments operations both complete exactly work current subtotal result answer "
                 "those these each them get this sequence step steps please figure tell after "
                 "doing out finish finished finishing until done right start begin follows followed "
                 "go goes comes last comes first assessed assessing assess billed original rates "
                 "usdnum pctnum very sum put puts")) {
            s.insert(w);
        }
        return s;
    }();
    return k;
}

const std::unordered_set<std::string> &order_glue_words() {
    static const std::unordered_set<std::string> k = [] {
        auto s = order_domain_words();
        s.erase("until");
        s.erase("doing");
        return s;
    }();
    return k;
}

bool match_order_unsupported_or_scoped(std::string_view s) {
    static constexpr std::string_view kUnsupported[] = {
        "tax", "taxes", "vat", "tip", "cashback", "coupon", "shipping tax", "refund",
        "round", "rounded", "rounding", "eur", "euro", "euros", "gbp", "pound", "pounds",
        "if", "unless", "either", "whether", "or", "unclear", "unspecified", "unknown",
        "possibly", "ambiguous", "depends", "maybe", "twice", "double", "multiple",
        "reverse", "ignore", "instead", "without", "never", "not", "both orders",
        "any order", "no order", "which order", "whichever", "regardless", "cheaper",
        "cheapest", "highest", "lowest", "compare", "uncertain", "undecided", "explain",
        "explanation", "itemize", "itemise", "breakdown", "write", "email",
    };
    static constexpr std::string_view kExtra[] = {
        "invoice number", "code", "calculate the difference",
        "but", "instead", "except", "however", "whereas",
    };
    for (auto w : kUnsupported) if (has_word_ci(s, w)) return true;
    for (auto w : kExtra) if (has_word_ci(s, w)) return true;
    return false;
}

bool match_order_negative_scope(std::string_view s) {
    static const std::array<std::string_view, 18> kNeg = {
        "even if", "only if", "ignore", "not", "rather than", "original price only",
        "except", "without", "undetermined", "no particular", "wrap", "compose", "email",
        "show your work", "show the work", "show your steps", "show the steps",
    };
    for (auto w : kNeg) if (has_word_ci(s, w)) return true;
    return false;
}

bool is_all_ascii_alpha(std::string_view s) {
    if (s.empty()) return false;
    for (char c : s) if (!is_ascii_alpha(c)) return false;
    return true;
}

/* Exact port of moc_learned_order.analyze(prompt). */
std::optional<json> analyze_order_prompt(std::string_view prompt, json *verify_slots_only = nullptr) {
    std::string s = ascii_tolower(prompt);
    s = replace_all(s, "\xe2\x80\x99", "'"); // right single quote
    s = replace_all(s, "\xe2\x80\x90", "-"); // Unicode hyphen U+2010

    std::vector<std::string> t;
    std::vector<std::pair<size_t, std::string>> cash;
    std::vector<std::pair<size_t, std::string>> rates;
    bool bad = false;

    auto read_number = [&](size_t p, std::string &num) -> size_t {
        size_t start = p;
        while (p < s.size() && is_ascii_digit(s[p])) ++p;
        if (p == start) return start;
        if (p + 1 < s.size() && s[p] == '.' && is_ascii_digit(s[p + 1])) {
            ++p;
            while (p < s.size() && is_ascii_digit(s[p])) ++p;
        }
        num.assign(s.substr(start, p - start));
        return p;
    };

    size_t pos = 0;
    while (pos < s.size()) {
        if (is_ascii_space(s[pos])) { ++pos; continue; }
        bool left_boundary = (pos == 0) || !is_ascii_word(s[pos - 1]);

        // Alt 1: (?:\$\s*|\busd\s*)(\d+(?:\.\d+)?)(?!\w)
        if (s[pos] == '$' || (left_boundary && starts_with(std::string_view(s).substr(pos), "usd"))) {
            size_t q = (s[pos] == '$') ? (pos + 1) : (pos + 3);
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            std::string num;
            size_t end = read_number(q, num);
            if (end > q && (end == s.size() || !is_ascii_word(s[end]))) {
                cash.emplace_back(t.size(), std::move(num));
                t.push_back("usdnum");
                pos = end;
                continue;
            }
        }
        // Alt 2: \b(\d+(?:\.\d+)?)\s*(?:dollars?|usd)\b
        // Alt 3: \b(\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b)
        if (left_boundary && is_ascii_digit(s[pos])) {
            std::string num;
            size_t end = read_number(pos, num);
            size_t q = end;
            while (q < s.size() && is_ascii_space(s[q])) ++q;
            std::string_view rem = std::string_view(s).substr(q);
            // Alt 2
            size_t unit_len = 0;
            if (starts_with(rem, "dollars") && (rem.size() == 7 || !is_ascii_word(rem[7]))) unit_len = 7;
            else if (starts_with(rem, "dollar") && (rem.size() == 6 || !is_ascii_word(rem[6]))) unit_len = 6;
            else if (starts_with(rem, "usd") && (rem.size() == 3 || !is_ascii_word(rem[3]))) unit_len = 3;
            if (unit_len > 0) {
                cash.emplace_back(t.size(), std::move(num));
                t.push_back("usdnum");
                pos = q + unit_len;
                continue;
            }
            // Alt 3
            if (starts_with(rem, "%")) {
                rates.emplace_back(t.size(), std::move(num));
                t.push_back("pctnum");
                pos = q + 1;
                continue;
            }
            if (starts_with(rem, "per")) {
                size_t r = q + 3;
                while (r < s.size() && is_ascii_space(s[r])) ++r;
                if (starts_with(std::string_view(s).substr(r), "cent") &&
                    (r + 4 == s.size() || !is_ascii_word(s[r + 4]))) {
                    rates.emplace_back(t.size(), std::move(num));
                    t.push_back("pctnum");
                    pos = r + 4;
                    continue;
                }
            }
        }
        // Alt 4: ([a-z]+)
        if (is_ascii_alpha(s[pos])) {
            size_t start = pos;
            while (pos < s.size() && is_ascii_alpha(s[pos])) ++pos;
            t.emplace_back(s.substr(start, pos - start));
            continue;
        }
        // Alt 5: (\d+(?:\.\d+)?)
        if (is_ascii_digit(s[pos])) {
            std::string num;
            pos = read_number(pos, num);
            t.push_back(std::move(num));
            bad = true;
            continue;
        }
        // Underscore is \w, not matched by [a-z]+ or [^\w\s]
        if (s[pos] == '_') { ++pos; continue; }
        // Alt 6: single non-word non-space UTF-8 codepoint
        unsigned char c = static_cast<unsigned char>(s[pos]);
        size_t len = 1;
        if ((c & 0xE0) == 0xC0 && pos + 1 < s.size()) len = 2;
        else if ((c & 0xF0) == 0xE0 && pos + 2 < s.size()) len = 3;
        else if ((c & 0xF8) == 0xF0 && pos + 3 < s.size()) len = 4;
        t.emplace_back(s.substr(pos, len));
        pos += len;
    }

    std::vector<size_t> fees, discs;
    for (size_t i = 0; i < t.size(); ++i) {
        if (order_fee_words().count(t[i])) fees.push_back(i);
        if (order_discount_words().count(t[i])) discs.push_back(i);
    }
    if (fees.empty() || (rates.empty() && discs.empty())) return std::nullopt;

    auto too_long = [](const auto &vec) {
        for (const auto &[_, v] : vec) if (v.size() > 12) return true;
        return false;
    };
    if (cash.size() != 2 || rates.size() != 1 || bad || too_long(cash) || too_long(rates)) {
        return json{{"reason", "Two distinct USD amounts and one percentage are required to bind both pathways."}};
    }
    auto has_neg_before = [&](const auto &vec) {
        for (const auto &[idx, _] : vec) {
            if (idx > 0 && (t[idx - 1] == "-" || t[idx - 1] == "\xe2\x88\x92")) return true;
        }
        return false;
    };
    if (has_neg_before(cash) || has_neg_before(rates) || BigRat::parse(rates[0].second) > BigRat(100)) {
        return json{{"reason", "The amounts or discount lie outside the admitted nonnegative price contract."}};
    }
    if (!verify_slots_only && match_order_unsupported_or_scoped(s)) {
        return json{{"reason", "An unresolved condition, alternative, ambiguity or additional task prevents safe composition."}};
    }

    auto fee_distance = [&](size_t i) -> size_t {
        size_t best = std::numeric_limits<size_t>::max();
        for (size_t j : fees) {
            size_t lo = std::min(i, j), hi = std::max(i, j);
            size_t puncts = 0;
            for (size_t k = lo + 1; k < hi; ++k) {
                if (t[k].size() == 1 && std::string_view(".,;!?").find(t[k][0]) != std::string_view::npos) {
                    ++puncts;
                }
            }
            best = std::min(best, (hi - lo) + 6 * puncts);
        }
        return best;
    };
    size_t d0 = fee_distance(cash[0].first);
    size_t d1 = fee_distance(cash[1].first);
    if (d0 == d1 || std::min(d0, d1) > 6) {
        return json{{"reason", "Cannot distinguish the fee amount from the initial balance."}};
    }
    size_t fi = (d0 < d1) ? 0 : 1;
    size_t base_index = cash[1 - fi].first;
    std::string base = cash[1 - fi].second;

    if (verify_slots_only) {
        // Negative lessons also have numeric slots. Their order must stay
        // unbound. This mode does not return a candidate serving decision.
        *verify_slots_only = {{"base", base}, {"flat_fee", cash[fi].second}, {"discount", rates[0].second}};
        return std::nullopt;
    }
    bool outside_scope = match_order_negative_scope(s);
    if (!outside_scope) {
        for (size_t k = base_index + 1; k < t.size(); ++k) {
            if (is_all_ascii_alpha(t[k]) && !order_domain_words().count(t[k])) {
                outside_scope = true;
                break;
            }
        }
    }
    if (!outside_scope) {
        for (const auto &w : t) {
            if (w == "%" || w == "$") {
                outside_scope = true;
                break;
            }
        }
    }
    if (outside_scope) {
        return json{{"reason", "The complete request or reference of an ordering cue falls outside the admitted price scope."}};
    }

    json args = {{"flat_fee", cash[fi].second}, {"discount", rates[0].second}};
    std::unordered_map<size_t, std::string> markers;
    for (size_t i : fees) markers[i] = "flat_fee";
    for (size_t i : discs) markers[i] = "discount";
    markers[rates[0].first] = "discount";

    struct Group {
        std::string kind;
        size_t first;
        size_t last;
        size_t sentence;
    };
    size_t sentence = 0;
    std::vector<Group> groups;
    for (size_t i = 0; i < t.size(); ++i) {
        if (t[i].size() == 1 && (t[i][0] == '.' || t[i][0] == '?' || t[i][0] == '!')) {
            sentence = i + 1;
        }
        auto it = markers.find(i);
        if (it != markers.end()) {
            const std::string &kind = it->second;
            bool repeated = false;
            if (!groups.empty()) {
                for (size_t k = groups.back().last + 1; k < i; ++k) {
                    if (order_cues().count(t[k]) || t[k] == "and" || t[k] == "again") {
                        repeated = true;
                        break;
                    }
                }
            }
            if (!groups.empty() && groups.back().kind == kind && groups.back().sentence == sentence && !repeated) {
                groups.back().last = i;
            } else {
                groups.push_back({kind, i, i, sentence});
            }
        }
    }

    size_t lo = 0, hi = 0;
    if (groups.size() > 2) {
        std::set<size_t> starts;
        for (const auto &g : groups) starts.insert(g.sentence);
        struct Span { std::vector<Group> local; size_t start; size_t end; };
        std::vector<Span> spans;
        for (size_t st : starts) {
            std::vector<Group> local;
            for (const auto &g : groups) if (g.sentence == st) local.push_back(g);
            size_t end = t.size();
            for (size_t i = st; i < t.size(); ++i) {
                if (t[i].size() == 1 && (t[i][0] == '.' || t[i][0] == '?' || t[i][0] == '!')) {
                    end = i;
                    break;
                }
            }
            bool has_cue = false;
            for (size_t i = st; i < end; ++i) {
                if (order_cues().count(t[i])) { has_cue = true; break; }
            }
            if (local.size() == 2 && local[0].kind != local[1].kind && has_cue) {
                spans.push_back({std::move(local), st, end});
            }
        }
        if (spans.size() != 1) {
            return json{{"reason", "The action references do not identify one complete ordering clause."}};
        }
        lo = spans[0].start;
        hi = spans[0].end;
        for (const auto &g : groups) {
            if (g.sentence > hi) {
                return json{{"reason", "Another action was requested after the identified ordering clause."}};
            }
        }
        groups = std::move(spans[0].local);
    } else if (!groups.empty()) {
        lo = groups[0].sentence;
        hi = t.size();
        for (size_t i = groups.back().last + 1; i < t.size(); ++i) {
            if (t[i].size() == 1 && (t[i][0] == '.' || t[i][0] == '?' || t[i][0] == '!')) {
                hi = i;
                break;
            }
        }
    }

    if (groups.size() != 2 || groups[0].kind == groups[1].kind) {
        return json{{"reason", "Could not locate both distinct action references."}};
    }
    const Group &a = groups[0];
    const Group &b = groups[1];
    std::set<std::string> feat_set;
    for (size_t i = lo; i < hi; ++i) {
        const std::string &word = t[i];
        if (!order_cues().count(word)) continue;
        std::string region = (i < a.first) ? "prefix" : (i > b.last) ? "suffix" : "between";
        if (region == "prefix" && base_index >= lo && i <= base_index && base_index < a.first) {
            continue;
        }
        size_t left = (region == "prefix") ? i : (region == "suffix") ? b.last : a.last;
        size_t right = (region == "prefix") ? a.first : (region == "suffix") ? i : b.first;
        bool non_glue = false;
        for (size_t k = left + 1; k < right; ++k) {
            if (is_all_ascii_alpha(t[k]) && !order_glue_words().count(t[k])) {
                non_glue = true;
                break;
            }
        }
        if (non_glue) continue;
        auto mit = order_morph().find(word);
        std::string lemma = (mit != order_morph().end()) ? mit->second : word;
        feat_set.insert(region + ":" + lemma);
    }
    json features = json::array();
    for (const auto &f : feat_set) features.push_back(f);
    return json{
        {"base", base},
        {"arguments", std::move(args)},
        {"mention_order", json::array({a.kind, b.kind})},
        {"features", std::move(features)},
    };
}

std::optional<json> bind_learned_order(std::string_view prompt, const std::optional<json> &model) {
    auto obs = analyze_order_prompt(prompt);
    if (!obs) return std::nullopt;
    json decision = {
        {"method", "teacher-learned relational feature votes"},
        {"model", (model && model->contains("version")) ? (*model)["version"] : json(nullptr)},
    };
    if (obs->contains("reason")) {
        json out = *obs;
        out["order_decision"] = std::move(decision);
        return out;
    }
    for (auto it = obs->begin(); it != obs->end(); ++it) {
        decision[it.key()] = it.value();
    }
    std::string m0 = (*obs)["mention_order"][0].get<std::string>();
    std::string m1 = (*obs)["mention_order"][1].get<std::string>();
    std::array<std::array<std::string, 2>, 2> orientations = {{{m0, m1}, {m1, m0}}};
    json choices = json::array({
        {{"order", json::array({m0, m1})}, {"selected", false}},
        {{"order", json::array({m1, m0})}, {"selected", false}},
    });
    json votes = json::object();
    std::set<std::string> active;
    if (model && model->contains("features") && (*model)["features"].is_object()) {
        const auto &mfeats = (*model)["features"];
        for (const auto &f : (*obs)["features"]) {
            std::string fs = f.get<std::string>();
            if (mfeats.contains(fs)) {
                votes[fs] = mfeats.at(fs);
                active.insert(mfeats.at(fs).at("direction").get<std::string>());
            }
        }
    }
    decision["votes"] = votes;
    std::string reason;
    if (!model) {
        reason = "The order router has no trained checkpoint.";
    } else if (votes.empty()) {
        reason = "No independently supported learned cue licenses an order.";
    } else if (active.size() != 1) {
        reason = "The observed ordering cues disagree.";
    } else {
        int rev = (*active.begin() == "reverse") ? 1 : 0;
        const auto &ord = orientations[rev];
        choices[rev]["selected"] = true;
        json actions = json::array({
            json::array({ord[0], (*obs)["arguments"][ord[0]]}),
            json::array({ord[1], (*obs)["arguments"][ord[1]]}),
        });
        return json{
            {"base", (*obs)["base"]},
            {"actions", std::move(actions)},
            {"order_decision", std::move(decision)},
            {"plan_candidates", std::move(choices)},
        };
    }
    return json{
        {"reason", std::move(reason)},
        {"plan_candidates", std::move(choices)},
        {"order_decision", std::move(decision)},
    };
}

std::pair<std::string, std::string> label_order_observation(const json &teacher,
                                                            const std::optional<json> &obs,
                                                            const json &expected_totals) {
    if (teacher.value("finish_reason", "") != "eos") {
        return {"rejected", "Truncated teacher response"};
    }
    std::string ans = teacher.value("answer", "");
    std::string upper = rstrip_chars(ascii_toupper(trim_ws(ans)), ".");
    if (upper == "CLARIFY") {
        return {"abstain", "Inkling requested clarification"};
    }
    std::string scalar;
    try {
        scalar = money_scalar_answer(ans);
    } catch (const ValueError &exc) {
        return {"rejected", exc.what()};
    }
    std::vector<std::pair<std::string, std::string>> orders;
    for (auto it = expected_totals.begin(); it != expected_totals.end(); ++it) {
        if (it.value().is_string() && it.value().get_ref<const std::string &>() == scalar) {
            // Key format: "flat_fee/discount" or "discount/flat_fee"
            std::string k = it.key();
            size_t slash = k.find('/');
            if (slash != std::string::npos) {
                orders.emplace_back(k.substr(0, slash), k.substr(slash + 1));
            }
        }
    }
    if (orders.size() != 1) {
        return {"rejected", "Teacher total failed to distinguish exactly one stored path order"};
    }
    if (!obs || !obs->contains("mention_order") || (*obs)["mention_order"].size() != 2) {
        return {"rejected", "The role binder could not locate both arguments reliably"};
    }
    bool forward = ((*obs)["mention_order"][0] == orders[0].first &&
                    (*obs)["mention_order"][1] == orders[0].second);
    return {forward ? "forward" : "reverse", "Unique match to executed paths"};
}

std::pair<json, json> fit_order_rows(const json &rows) {
    std::map<std::string, std::map<std::string, int>> counts;
    std::map<std::string, std::set<std::pair<std::string, std::string>>> role_coverage;
    for (const auto &row : rows) {
        std::string label = row.value("label", "rejected");
        if (label == "rejected") continue;
        if (!row.contains("features") || !row["features"].is_array()) continue;
        for (const auto &f : row["features"]) {
            std::string feat = f.get<std::string>();
            counts[feat][label] += 1;
            if ((label == "forward" || label == "reverse") &&
                row.contains("mention_order") && row["mention_order"].size() == 2) {
                role_coverage[feat].emplace(row["mention_order"][0].get<std::string>(),
                                            row["mention_order"][1].get<std::string>());
            }
        }
    }
    json selected = json::object();
    json all_counts = json::object();
    for (const auto &[feat, seen] : counts) {
        json cobj = json::object();
        for (const auto &[lbl, cnt] : seen) cobj[lbl] = cnt;
        all_counts[feat] = std::move(cobj);
        if (seen.size() == 1 && role_coverage[feat].size() == 2) {
            const auto &[lbl, num] = *seen.begin();
            if (num >= 2) {
                selected[feat] = {{"direction", lbl}, {"support", num}};
            }
        }
    }
    return {std::move(selected), std::move(all_counts)};
}

} // namespace

} // namespace anpm::retail

/* ============================================================================
 * C ABI Exports (src/money_order.cpp)
 * ============================================================================ */

using namespace anpm::retail;

extern "C" {

const char *anpm_retail_last_error(void) { return last_error_cstr(); }

void anpm_retail_free(void *ptr) { std::free(ptr); }

int anpm_money_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_money_serve");
        return -1;
    }
    try {
        auto start = std::chrono::steady_clock::now();
        auto parsed = parse_money_prompt(prompt);
        if (!parsed) return 0;
        StoreHandle store(store_path);
        json res = serve_money_binding(store.handle, *parsed, start);
        *json_out = dup_string(res.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_money_learn(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_money_learn");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        if (!req.is_object() || !req.contains("example") || !req.contains("response")) {
            set_error("anpm_money_learn requires JSON object with 'example' and 'response'");
            return -1;
        }
        const json &example = req["example"];
        const json &response = req["response"];
        bool compile_only = req.value("compile_only", false) || (!store_path || !*store_path);

        std::string op = example.value("operation", "");
        if (!find_money_op(op)) {
            json out = {{"status", "rejected"}, {"reason", "Unsupported curriculum operation"}};
            *json_out = dup_string(out.dump());
            return *json_out ? 1 : -1;
        }
        json c = money_contract(op);
        auto binding = parse_money_prompt(example.value("prompt", ""));
        bool slot_ok = false;
        if (binding && binding->contains("actions") && binding->contains("base")) {
            json expected_actions = json::array({json::array({op, example.value("parameter", "")})});
            slot_ok = ((*binding)["actions"] == expected_actions &&
                       (*binding)["base"] == example.value("base", ""));
        }
        if (!slot_ok) {
            json out = {
                {"status", "rejected"},
                {"contract", c},
                {"reason", "Declared training slots disagree with the request"},
            };
            *json_out = dup_string(out.dump());
            return *json_out ? 1 : -1;
        }

        CompiledEquation compiled;
        try {
            compiled = compile_money_equation(example, response);
        } catch (const std::exception &exc) {
            json out = {{"status", "rejected"}, {"contract", c}, {"reason", exc.what()}};
            *json_out = dup_string(out.dump());
            return *json_out ? 1 : -1;
        }

        if (compile_only) {
            json out = {
                {"status", "compiled"},
                {"contract", c},
                {"graph", compiled.graph},
                {"teacher_evidence", compiled.provenance},
                {"qualification", compiled.diagnostics},
                {"compiler_positions", 0},
            };
            *json_out = dup_string(out.dump());
            return *json_out ? 1 : -1;
        }

        StoreHandle store(store_path);
        auto prior = store_lookup_execution(store.handle, c);
        std::string status;
        json admitted;
        if (prior) {
            for (const auto &check : compiled.diagnostics.at("checks")) {
                auto ev = evaluate_money_graph(
                    prior->at("graph"),
                    BigRat::parse(check.at("base").get_ref<const std::string &>()),
                    BigRat::parse(check.at("parameter").get_ref<const std::string &>()),
                    "check");
                if (ev.value != BigRat::parse(check.at("expected").get_ref<const std::string &>())) {
                    json out = {
                        {"status", "rejected"},
                        {"contract", c},
                        {"reason", "Existing graph disagrees with qualification"},
                    };
                    *json_out = dup_string(out.dump());
                    return *json_out ? 1 : -1;
                }
            }
            status = "known";
            admitted = prior->at("graph");
        } else {
            json prog = json::array();
            for (const auto &nd : compiled.graph.at("nodes")) prog.push_back(nd.at("op"));
            store_admit(store.handle, c, prog, compiled.provenance, &compiled.graph);
            status = "admitted";
            admitted = compiled.graph;
        }
        json out = {
            {"status", status},
            {"contract", c},
            {"graph", admitted},
            {"teacher_evidence", compiled.provenance},
            {"qualification", compiled.diagnostics},
            {"compiler_positions", 0},
        };
        *json_out = dup_string(out.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_order_checkpoint_load(const char *store_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !json_out) {
        set_error("Invalid arguments to anpm_order_checkpoint_load");
        return -1;
    }
    try {
        auto model = load_order_model_file(order_checkpoint_file(store_path));
        if (!model) return 0;
        *json_out = dup_string(model->dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_order_checkpoint_save(const char *store_path, const char *model_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !model_json) {
        set_error("Invalid arguments to anpm_order_checkpoint_save");
        return -1;
    }
    try {
        json model = json::parse(model_json);
        if (!model.is_object() || model.value("schema", "") != kOrderSchema ||
            !model.contains("features") || !model["features"].is_object()) {
            set_error("Invalid learned order classifier");
            return -1;
        }
        fs::path target = order_checkpoint_file(store_path);
        std::optional<json> existing;
        {
            std::error_code ec;
            if (fs::is_regular_file(target, ec)) {
                try {
                    Bytes raw = read_file_bytes(target);
                    existing = json::parse(raw.begin(), raw.end());
                } catch (...) {
                    existing = std::nullopt;
                }
            }
        }
        bool changed = true;
        if (existing && *existing == model) {
            changed = false;
        } else {
            write_durable_json(target, model);
        }
        struct stat st{};
        int64_t bytes = (::stat(target.c_str(), &st) == 0) ? static_cast<int64_t>(st.st_size) : 0;
        if (json_out) {
            json out = {{"changed", changed}, {"path", target.string()}, {"model_bytes", bytes}};
            *json_out = dup_string(out.dump());
            if (!*json_out) { set_error("Out of memory"); return -1; }
        }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_learned_order_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_learned_order_serve");
        return -1;
    }
    try {
        auto start = std::chrono::steady_clock::now();
        auto model = load_order_model_file(order_checkpoint_file(store_path));
        auto binding = bind_learned_order(prompt, model);
        if (!binding) return 0;
        StoreHandle store(store_path);
        json res = serve_money_binding(store.handle, *binding, start);
        res["order_decision"] = binding->at("order_decision");
        *json_out = dup_string(res.dump());
        if (!*json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_order_verify_inputs(const char *store_path, const char *lessons_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !lessons_json || !json_out)
            throw ValueError("Invalid order verification request");
        auto lessons = json::parse(lessons_json);
        if (!lessons.is_array() || lessons.empty() || lessons.size() > 4096)
            throw ValueError("Invalid order curriculum length");
        StoreHandle store(store_path);
        json out = json::array();
        for (const auto &lesson : lessons) {
            const auto &operands = lesson.at("operands");
            json observed;
            analyze_order_prompt(lesson.at("prompt").get<std::string>(), &observed);
            if (!observed.is_object() || observed != operands)
                throw ValueError("Bound order operands disagree with the lesson");
            json totals = json::object();
            for (bool reverse : {false, true}) {
                std::string first = reverse ? "discount" : "flat_fee";
                std::string last = reverse ? "flat_fee" : "discount";
                auto actions = json::array({json::array({first, operands.at(first)}),
                                            json::array({last, operands.at(last)})});
                auto result = serve_money_binding(store.handle,
                    {{"base", operands.at("base")}, {"actions", actions}},
                    std::chrono::steady_clock::now());
                if (!result.at("accepted").get<bool>()) throw ValueError(result.at("reason").get<std::string>());
                totals[first + "/" + last] = result.at("total");
            }
            out.push_back(std::move(totals));
        }
        *json_out = dup_string(out.dump());
        if (!*json_out) throw std::bad_alloc();
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

int anpm_learned_order_train(const char *examples_json, char **model_json_out) {
    clear_error();
    if (model_json_out) *model_json_out = nullptr;
    if (!examples_json || !model_json_out) {
        set_error("Invalid arguments to anpm_learned_order_train");
        return -1;
    }
    try {
        json input = json::parse(examples_json);
        json raw_rows;
        std::string training_sha256;
        bool require_both = false;
        bool include_counts = false;

        if (input.is_array()) {
            raw_rows = input;
        } else if (input.is_object()) {
            if (input.contains("rows") && input["rows"].is_array()) raw_rows = input["rows"];
            else if (input.contains("examples") && input["examples"].is_array()) raw_rows = input["examples"];
            else if (input.contains("cases") && input["cases"].is_array()) raw_rows = input["cases"];
            else {
                set_error("examples_json object must contain 'rows', 'examples', or 'cases' array");
                return -1;
            }
            training_sha256 = input.value("training_sha256", "");
            require_both = input.value("require_both_directions", false);
            include_counts = input.value("include_counts", false);
        } else {
            set_error("examples_json must be a JSON array or object");
            return -1;
        }

        json normalized_rows = json::array();
        for (const auto &row : raw_rows) {
            if (!row.is_object()) {
                set_error("Each training example must be a JSON object");
                return -1;
            }
            if (row.contains("label") && row.contains("features")) {
                normalized_rows.push_back(row);
            } else if (row.contains("prompt") &&
                       (row.contains("teacher") || row.contains("response")) &&
                       (row.contains("expected_totals") || row.contains("totals"))) {
                std::string p = row["prompt"].get<std::string>();
                const json &teacher = row.contains("teacher") ? row["teacher"] : row["response"];
                const json &totals = row.contains("expected_totals") ? row["expected_totals"] : row["totals"];
                auto obs = analyze_order_prompt(p);
                auto [lbl, rsn] = label_order_observation(teacher, obs, totals);
                json nr = {
                    {"prompt", p},
                    {"features", (obs && obs->contains("features")) ? (*obs)["features"] : json::array()},
                    {"mention_order", (obs && obs->contains("mention_order")) ? (*obs)["mention_order"] : json::array()},
                    {"label", lbl},
                    {"label_reason", rsn},
                };
                normalized_rows.push_back(std::move(nr));
            } else if (row.contains("prompt") && row.contains("label")) {
                auto obs = analyze_order_prompt(row["prompt"].get<std::string>());
                json nr = {
                    {"features", (obs && obs->contains("features")) ? (*obs)["features"] : json::array()},
                    {"mention_order", (obs && obs->contains("mention_order")) ? (*obs)["mention_order"] : json::array()},
                    {"label", row["label"]},
                };
                normalized_rows.push_back(std::move(nr));
            } else {
                set_error("Training row missing required fields");
                return -1;
            }
        }

        auto [features, counts] = fit_order_rows(normalized_rows);
        if (require_both) {
            std::set<std::string> dirs;
            for (auto it = features.begin(); it != features.end(); ++it) {
                dirs.insert(it.value().at("direction").get<std::string>());
            }
            if (features.empty() || dirs != std::set<std::string>{"forward", "reverse"}) {
                set_error("The teacher supplied insufficient contrastive examples for both directions.");
                return -1;
            }
        }
        std::string version = sha256_hex(python_default_json_sorted(features));
        json model = {
            {"schema", kOrderSchema},
            {"version", version},
            {"training_sha256", training_sha256},
            {"features", features},
        };
        if (include_counts) {
            model["feature_counts"] = counts;
            model["cases"] = normalized_rows;
        }
        *model_json_out = dup_string(model.dump());
        if (!*model_json_out) { set_error("Out of memory"); return -1; }
        return 1;
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return -1;
    }
}

} // extern "C"
