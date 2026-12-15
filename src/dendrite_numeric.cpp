#include "sleep_internal.hpp"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <thread>
#include <unordered_map>

namespace anpm::sleep_detail {

/* ============================================================================
 * Arbitrary-precision BigInt & BigRat
 * ============================================================================ */

BigInt::BigInt(int64_t v) {
    if (v == 0) return;
    uint64_t mag = 0;
    if (v < 0) {
        neg = true;
        mag = static_cast<uint64_t>(-(v + 1)) + 1ULL;
    } else {
        mag = static_cast<uint64_t>(v);
    }
    while (mag > 0) {
        limbs.push_back(static_cast<uint32_t>(mag % kBase));
        mag /= kBase;
    }
}

void BigInt::normalize() {
    while (!limbs.empty() && limbs.back() == 0) limbs.pop_back();
    if (limbs.empty()) neg = false;
}

BigInt BigInt::from_string(std::string_view s) {
    size_t i = 0;
    while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) ++i;
    size_t end = s.size();
    while (end > i && std::isspace(static_cast<unsigned char>(s[end - 1]))) --end;
    if (i >= end) throw std::invalid_argument("Empty integer string");
    bool is_neg = false;
    if (s[i] == '-') {
        is_neg = true;
        ++i;
    } else if (s[i] == '+') {
        ++i;
    }
    if (i >= end) throw std::invalid_argument("Invalid integer string");
    BigInt res;
    for (size_t pos = end; pos > i;) {
        size_t chunk_start = (pos - i > 9) ? (pos - 9) : i;
        uint32_t val = 0;
        for (size_t k = chunk_start; k < pos; ++k) {
            if (!std::isdigit(static_cast<unsigned char>(s[k])))
                throw std::invalid_argument("Invalid digit in integer string");
            val = val * 10u + static_cast<uint32_t>(s[k] - '0');
        }
        res.limbs.push_back(val);
        pos = chunk_start;
    }
    res.neg = is_neg;
    res.normalize();
    return res;
}

std::string BigInt::to_string() const {
    if (limbs.empty()) return "0";
    std::ostringstream oss;
    if (neg) oss << '-';
    oss << limbs.back();
    for (size_t i = limbs.size() - 1; i-- > 0;) {
        oss << std::setw(9) << std::setfill('0') << limbs[i];
    }
    return oss.str();
}

bool BigInt::fits_i64(int64_t &out) const {
    if (limbs.empty()) {
        out = 0;
        return true;
    }
    if (limbs.size() > 3) return false;
    unsigned __int128 acc = 0;
    for (size_t i = limbs.size(); i-- > 0;) {
        acc = acc * kBase + limbs[i];
    }
    if (!neg) {
        if (acc > static_cast<unsigned __int128>(std::numeric_limits<int64_t>::max()))
            return false;
        out = static_cast<int64_t>(acc);
        return true;
    }
    constexpr unsigned __int128 max_neg =
        static_cast<unsigned __int128>(std::numeric_limits<int64_t>::max()) + 1;
    if (acc > max_neg) return false;
    if (acc == max_neg) {
        out = std::numeric_limits<int64_t>::min();
        return true;
    }
    out = -static_cast<int64_t>(acc);
    return true;
}

int BigInt::cmp_abs(const BigInt &a, const BigInt &b) {
    if (a.limbs.size() != b.limbs.size())
        return a.limbs.size() < b.limbs.size() ? -1 : 1;
    for (size_t i = a.limbs.size(); i-- > 0;) {
        if (a.limbs[i] != b.limbs[i])
            return a.limbs[i] < b.limbs[i] ? -1 : 1;
    }
    return 0;
}

int BigInt::cmp(const BigInt &a, const BigInt &b) {
    if (a.neg != b.neg) return a.neg ? -1 : 1;
    int c = cmp_abs(a, b);
    return a.neg ? -c : c;
}

BigInt BigInt::add_abs(const BigInt &a, const BigInt &b) {
    BigInt r;
    const size_t n = std::max(a.limbs.size(), b.limbs.size());
    r.limbs.resize(n, 0);
    uint64_t carry = 0;
    for (size_t i = 0; i < n; ++i) {
        uint64_t s = carry;
        if (i < a.limbs.size()) s += a.limbs[i];
        if (i < b.limbs.size()) s += b.limbs[i];
        if (s >= kBase) {
            r.limbs[i] = static_cast<uint32_t>(s - kBase);
            carry = 1;
        } else {
            r.limbs[i] = static_cast<uint32_t>(s);
            carry = 0;
        }
    }
    if (carry) r.limbs.push_back(static_cast<uint32_t>(carry));
    return r;
}

BigInt BigInt::sub_abs(const BigInt &a, const BigInt &b) {
    BigInt r;
    r.limbs.resize(a.limbs.size(), 0);
    int64_t borrow = 0;
    for (size_t i = 0; i < a.limbs.size(); ++i) {
        int64_t d = static_cast<int64_t>(a.limbs[i]) - borrow -
                    (i < b.limbs.size() ? static_cast<int64_t>(b.limbs[i]) : 0);
        if (d < 0) {
            d += kBase;
            borrow = 1;
        } else {
            borrow = 0;
        }
        r.limbs[i] = static_cast<uint32_t>(d);
    }
    r.normalize();
    return r;
}

static BigInt mul_u32(const BigInt &a, uint32_t m) {
    if (a.is_zero() || m == 0) return {};
    BigInt r;
    r.limbs.resize(a.limbs.size(), 0);
    uint64_t carry = 0;
    for (size_t i = 0; i < a.limbs.size(); ++i) {
        uint64_t prod = static_cast<uint64_t>(a.limbs[i]) * m + carry;
        r.limbs[i] = static_cast<uint32_t>(prod % BigInt::kBase);
        carry = prod / BigInt::kBase;
    }
    if (carry) r.limbs.push_back(static_cast<uint32_t>(carry));
    return r;
}

void BigInt::divmod_abs(const BigInt &a, const BigInt &b, BigInt &q, BigInt &r) {
    if (b.is_zero()) throw std::domain_error("Division by zero");
    q = BigInt();
    r = BigInt();
    if (cmp_abs(a, b) < 0) {
        r = a;
        r.neg = false;
        return;
    }
    if (b.limbs.size() == 1) {
        uint64_t div = b.limbs[0];
        q.limbs.resize(a.limbs.size(), 0);
        uint64_t rem = 0;
        for (size_t i = a.limbs.size(); i-- > 0;) {
            uint64_t cur = rem * kBase + a.limbs[i];
            q.limbs[i] = static_cast<uint32_t>(cur / div);
            rem = cur % div;
        }
        q.normalize();
        if (rem) r.limbs.push_back(static_cast<uint32_t>(rem));
        return;
    }
    BigInt abs_b = b;
    abs_b.neg = false;
    q.limbs.assign(a.limbs.size(), 0);
    for (size_t i = a.limbs.size(); i-- > 0;) {
        if (!r.limbs.empty() || a.limbs[i] != 0)
            r.limbs.insert(r.limbs.begin(), a.limbs[i]);
        uint32_t lo = 0, hi = kBase - 1, best = 0;
        if (cmp_abs(r, abs_b) >= 0) {
            while (lo <= hi) {
                uint32_t mid = lo + (hi - lo) / 2;
                BigInt prod = mul_u32(abs_b, mid);
                int c = cmp_abs(prod, r);
                if (c <= 0) {
                    best = mid;
                    lo = mid + 1;
                } else {
                    if (mid == 0) break;
                    hi = mid - 1;
                }
            }
            if (best > 0) r = sub_abs(r, mul_u32(abs_b, best));
        }
        q.limbs[i] = best;
    }
    q.normalize();
    r.normalize();
}

BigInt BigInt::gcd(BigInt a, BigInt b) {
    a.neg = false;
    b.neg = false;
    while (!b.is_zero()) {
        BigInt q, r;
        divmod_abs(a, b, q, r);
        a = std::move(b);
        b = std::move(r);
    }
    return a;
}

BigInt BigInt::operator-() const {
    BigInt r = *this;
    if (!r.is_zero()) r.neg = !r.neg;
    return r;
}

BigInt BigInt::operator+(const BigInt &o) const {
    if (neg == o.neg) {
        BigInt r = add_abs(*this, o);
        r.neg = neg;
        r.normalize();
        return r;
    }
    int c = cmp_abs(*this, o);
    if (c == 0) return {};
    if (c > 0) {
        BigInt r = sub_abs(*this, o);
        r.neg = neg;
        r.normalize();
        return r;
    }
    BigInt r = sub_abs(o, *this);
    r.neg = o.neg;
    r.normalize();
    return r;
}

BigInt BigInt::operator-(const BigInt &o) const { return *this + (-o); }

BigInt BigInt::operator*(const BigInt &o) const {
    if (is_zero() || o.is_zero()) return {};
    BigInt r;
    r.limbs.assign(limbs.size() + o.limbs.size(), 0);
    for (size_t i = 0; i < limbs.size(); ++i) {
        uint64_t carry = 0;
        for (size_t j = 0; j < o.limbs.size(); ++j) {
            uint64_t cur = static_cast<uint64_t>(r.limbs[i + j]) +
                           static_cast<uint64_t>(limbs[i]) * o.limbs[j] + carry;
            r.limbs[i + j] = static_cast<uint32_t>(cur % kBase);
            carry = cur / kBase;
        }
        size_t pos = i + o.limbs.size();
        while (carry > 0) {
            uint64_t cur = static_cast<uint64_t>(r.limbs[pos]) + carry;
            r.limbs[pos] = static_cast<uint32_t>(cur % kBase);
            carry = cur / kBase;
            ++pos;
        }
    }
    r.neg = (neg != o.neg);
    r.normalize();
    return r;
}

BigInt BigInt::operator/(const BigInt &o) const {
    BigInt q, r;
    divmod_abs(*this, o, q, r);
    q.neg = (neg != o.neg);
    q.normalize();
    return q;
}

BigInt BigInt::operator%(const BigInt &o) const {
    BigInt q, r;
    divmod_abs(*this, o, q, r);
    r.neg = neg;
    r.normalize();
    return r;
}

void BigRat::reduce() {
    if (den.is_zero()) throw std::domain_error("Rational denominator cannot be zero");
    if (num.is_zero()) {
        den = BigInt(1);
        return;
    }
    if (den.neg) {
        num = -num;
        den = -den;
    }
    BigInt g = BigInt::gcd(num, den);
    if (g != BigInt(1)) {
        num = num / g;
        den = den / g;
    }
}

BigRat BigRat::from_string(std::string_view s) {
    size_t i = 0;
    while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) ++i;
    size_t end = s.size();
    while (end > i && std::isspace(static_cast<unsigned char>(s[end - 1]))) --end;
    std::string_view sv = s.substr(i, end - i);
    if (sv.empty()) throw std::invalid_argument("Empty rational string");
    auto slash = sv.find('/');
    if (slash != std::string_view::npos) {
        BigInt n = BigInt::from_string(sv.substr(0, slash));
        BigInt d = BigInt::from_string(sv.substr(slash + 1));
        return BigRat(std::move(n), std::move(d));
    }
    auto dot = sv.find('.');
    if (dot != std::string_view::npos) {
        bool is_neg = false;
        size_t start = 0;
        if (sv[0] == '-') {
            is_neg = true;
            start = 1;
        } else if (sv[0] == '+') {
            start = 1;
        }
        std::string whole(sv.substr(start, dot - start));
        std::string frac(sv.substr(dot + 1));
        if (whole.empty() && frac.empty())
            throw std::invalid_argument("Invalid decimal rational");
        for (char c : whole)
            if (!std::isdigit(static_cast<unsigned char>(c)))
                throw std::invalid_argument("Invalid decimal rational");
        for (char c : frac)
            if (!std::isdigit(static_cast<unsigned char>(c)))
                throw std::invalid_argument("Invalid decimal rational");
        std::string digits = (is_neg ? "-" : "") + whole + frac;
        BigInt n = BigInt::from_string(digits);
        BigInt d(1);
        for (size_t k = 0; k < frac.size(); ++k) d = d * BigInt(10);
        return BigRat(std::move(n), std::move(d));
    }
    return BigRat(BigInt::from_string(sv), BigInt(1));
}

BigRat BigRat::from_json(const json &v) {
    if (v.is_number_integer()) return BigRat(v.get<int64_t>(), 1);
    if (v.is_number_unsigned()) {
        uint64_t u = v.get<uint64_t>();
        return BigRat::from_string(std::to_string(u));
    }
    if (v.is_string()) return BigRat::from_string(v.get_ref<const std::string &>());
    if (v.is_number_float()) {
        double d = v.get<double>();
        if (!std::isfinite(d)) throw std::invalid_argument("Non-finite rational operand");
        /* Convert IEEE-754 double exactly to m * 2^e */
        if (d == 0.0) return BigRat(0, 1);
        int exp = 0;
        double m = std::frexp(d, &exp);
        int64_t mant = static_cast<int64_t>(std::ldexp(m, 53));
        int shift = exp - 53;
        BigInt n(mant);
        BigInt den_v(1);
        if (shift >= 0) {
            for (int k = 0; k < shift; ++k) n = n * BigInt(2);
        } else {
            for (int k = 0; k < -shift; ++k) den_v = den_v * BigInt(2);
        }
        return BigRat(std::move(n), std::move(den_v));
    }
    throw std::invalid_argument("Unsupported rational JSON value");
}

std::string BigRat::to_string() const {
    if (den == BigInt(1)) return num.to_string();
    return num.to_string() + "/" + den.to_string();
}

bool BigRat::to_anpm_ratio(anpm_ratio &out) const {
    int64_t n = 0, d = 0;
    if (!num.fits_i64(n) || !den.fits_i64(d) || d <= 0) return false;
    out = anpm_ratio{n, d};
    return true;
}

BigRat BigRat::operator+(const BigRat &o) const {
    return BigRat(num * o.den + o.num * den, den * o.den);
}
BigRat BigRat::operator-(const BigRat &o) const {
    return BigRat(num * o.den - o.num * den, den * o.den);
}
BigRat BigRat::operator*(const BigRat &o) const { return BigRat(num * o.num, den * o.den); }
BigRat BigRat::operator/(const BigRat &o) const {
    if (o.is_zero()) throw std::domain_error("Division by zero");
    return BigRat(num * o.den, den * o.num);
}
bool BigRat::operator<(const BigRat &o) const { return (num * o.den) < (o.num * den); }

/* ============================================================================
 * Numeric Expression-DAG Analysis (moc_dendrite_numeric.py)
 * ============================================================================ */

namespace {

bool is_func_op(const std::string &op) {
    return op == "add" || op == "subtract" || op == "multiply" || op == "divide";
}

BigRat apply_func_op(const std::string &op, const BigRat &a, const BigRat &b) {
    if (op == "add") return a + b;
    if (op == "subtract") return a - b;
    if (op == "multiply") return a * b;
    if (op == "divide") return a / b;
    throw std::invalid_argument("Unsupported arithmetic op");
}

struct PolyTree {
    std::string op;
    std::string val;
    std::shared_ptr<PolyTree> lhs;
    std::shared_ptr<PolyTree> rhs;
};

using Poly = std::map<std::pair<int, int>, BigRat>;

Poly eval_polynomial(const PolyTree &tree) {
    if (tree.op == "constant") {
        Poly p;
        BigRat v = BigRat::from_string(tree.val);
        if (!v.is_zero()) p[{0, 0}] = std::move(v);
        return p;
    }
    if (tree.op == "base") return {{{1, 0}, BigRat(1)}};
    if (tree.op == "rate") return {{{0, 1}, BigRat(1)}};
    Poly a = eval_polynomial(*tree.lhs);
    Poly b = eval_polynomial(*tree.rhs);
    Poly res;
    if (tree.op == "divide") {
        if (b.size() != 1 || b.begin()->first != std::make_pair(0, 0) ||
            b.begin()->second.is_zero()) {
            throw std::invalid_argument("Variable or zero divisor");
        }
        const BigRat &denom = b.begin()->second;
        for (const auto &[k, v] : a) {
            BigRat q = v / denom;
            if (!q.is_zero()) res[k] = std::move(q);
        }
    } else if (tree.op == "multiply") {
        for (const auto &[k1, x] : a) {
            for (const auto &[k2, y] : b) {
                std::pair<int, int> key{k1.first + k2.first, k1.second + k2.second};
                auto it = res.find(key);
                if (it == res.end()) res.emplace(key, x * y);
                else it->second = it->second + (x * y);
            }
        }
    } else {
        res = a;
        for (const auto &[k, v] : b) {
            auto it = res.find(k);
            BigRat cur = (it == res.end()) ? BigRat(0) : it->second;
            res[k] = apply_func_op(tree.op, cur, v);
        }
    }
    for (auto it = res.begin(); it != res.end();) {
        if (it->second.is_zero()) it = res.erase(it);
        else ++it;
    }
    return res;
}

Poly expected_polynomial(const std::string &operation) {
    if (operation == "flat_fee") {
        return {{{1, 0}, BigRat(1)}, {{0, 1}, BigRat(1)}};
    }
    if (operation == "amount_lost") {
        return {{{1, 1}, BigRat(1, 100)}};
    }
    if (operation == "remaining" || operation == "discount") {
        return {{{1, 0}, BigRat(1)}, {{1, 1}, BigRat(-1, 100)}};
    }
    if (operation == "increased_final") {
        return {{{1, 0}, BigRat(1)}, {{1, 1}, BigRat(1, 100)}};
    }
    throw std::invalid_argument("Unknown numeric operation for polynomial proof");
}

uint32_t arena_opcode_for(const std::string &name) {
    if (name == "base") return ANPM_BASE;
    if (name == "rate") return ANPM_RATE;
    if (name == "fee") return ANPM_FEE;
    if (name == "1") return ANPM_ONE;
    if (name == "100") return ANPM_HUNDRED;
    if (name == "add") return ANPM_ADD;
    if (name == "subtract") return ANPM_SUB;
    if (name == "multiply") return ANPM_MUL;
    if (name == "divide") return ANPM_DIV;
    if (name == "USD_base") return ANPM_USD_BASE;
    throw std::invalid_argument("Unknown arena opcode: " + name);
}

std::vector<anpm_node> compile_arena_nodes(const json &contract, const json &graph) {
    analyze_numeric_graph(contract, graph);
    const std::string kind = numeric_family(contract);
    std::vector<anpm_node> nodes;
    const auto &gnodes = graph.at("nodes");
    nodes.reserve(gnodes.size());
    for (const auto &cell : gnodes) {
        std::string op = cell.at("op").get<std::string>();
        if (is_func_op(op)) {
            const auto &in = cell.at("inputs");
            nodes.push_back(anpm_node{arena_opcode_for(op), in.at(0).get<uint32_t>(),
                                      in.at(1).get<uint32_t>()});
        } else {
            std::string name =
                (op == "constant") ? cell.at("value").get<std::string>()
                                   : numeric_semantic_leaf(op, contract);
            if (name == "base" && kind == "USD") name = "USD_base";
            nodes.push_back(anpm_node{arena_opcode_for(name), kNoNode, kNoNode});
        }
    }
    return nodes;
}

void check_arena_status(int st) {
    if (st == ANPM_NUMERIC_RANGE)
        throw NativeRangeSleepError("The calculation requires the arbitrary-precision executor");
    if (st != ANPM_OK)
        throw std::invalid_argument("C++ arena rejected the numerical request (status " +
                                    std::to_string(st) + ")");
}

struct ArenaGuard {
    anpm_arena *ptr = nullptr;
    ArenaGuard() : ptr(anpm_arena_create()) {
        if (!ptr) throw std::runtime_error("Could not allocate the native graph arena");
    }
    ~ArenaGuard() {
        if (ptr) anpm_arena_destroy(ptr);
    }
    ArenaGuard(const ArenaGuard &) = delete;
    ArenaGuard &operator=(const ArenaGuard &) = delete;
};

struct PlanGuard {
    anpm_plan *ptr = nullptr;
    ~PlanGuard() {
        if (ptr) anpm_plan_destroy(ptr);
    }
    PlanGuard() = default;
    PlanGuard(const PlanGuard &) = delete;
    PlanGuard &operator=(const PlanGuard &) = delete;
};

bool certify_pair_via_arena(const json &parent_contract, const json &parent_graph, uint32_t ai,
                            const json &target_contract, const json &target_graph, uint32_t bi,
                            const std::vector<std::pair<BigRat, BigRat>> &probes) {
    ArenaGuard arena;
    auto src_nodes = compile_arena_nodes(parent_contract, parent_graph);
    auto dst_nodes = compile_arena_nodes(target_contract, target_graph);
    uint32_t h_src = 0, h_dst = 0;
    if (anpm_arena_add(arena.ptr, src_nodes.data(), static_cast<uint32_t>(src_nodes.size()), &h_src) != ANPM_OK)
        return false;
    if (anpm_arena_add(arena.ptr, dst_nodes.data(), static_cast<uint32_t>(dst_nodes.size()), &h_dst) != ANPM_OK)
        return false;
    std::array<uint32_t, 2> handles = {h_src, h_dst};
    anpm_link wire{h_src, ai, h_dst, bi};
    PlanGuard plan;
    if (anpm_plan_create(arena.ptr, handles.data(), 2, &wire, 1, &plan.ptr) != ANPM_OK)
        return false;
    const uint32_t cap = static_cast<uint32_t>(src_nodes.size() + dst_nodes.size());
    std::vector<anpm_trace> events(cap);
    for (const auto &[x, y] : probes) {
        anpm_ratio rx{}, ry{};
        if (!x.to_anpm_ratio(rx) || !y.to_anpm_ratio(ry)) continue;
        std::array<anpm_binding, 2> bindings = {
            anpm_binding{rx, ry, 1u},
            anpm_binding{rx, ry, 1u},
        };
        uint32_t count = 0, ops = 0;
        int rc = anpm_plan_run(plan.ptr, bindings.data(), events.data(), cap, &count, &ops);
        if (rc != ANPM_OK) return false;
        bool saw_transfer = false;
        anpm_ratio src_val{}, dst_val{};
        bool has_src = false, has_dst = false;
        for (uint32_t k = 0; k < count; ++k) {
            const auto &ev = events[k];
            if (ev.slot == 0 && ev.node == ai) {
                src_val = ev.value;
                has_src = true;
            }
            if (ev.slot == 1 && ev.node == bi) {
                dst_val = ev.value;
                has_dst = true;
                if (ev.from_slot == 0 && ev.from_node == ai) saw_transfer = true;
            }
        }
        if (!has_src || !has_dst || !saw_transfer ||
            src_val.num != dst_val.num || src_val.den != dst_val.den) {
            return false;
        }
    }
    return true;
}

} // namespace

std::string numeric_family(const json &c) {
    if (!c.is_object())
        throw std::invalid_argument("No numeric port types declared for this contract");
    const std::string domain = c.contains("domain") && c["domain"].is_string()
                                   ? c["domain"].get<std::string>()
                                   : "";
    const std::string op = c.contains("operation") && c["operation"].is_string()
                               ? c["operation"].get<std::string>()
                               : "";
    const json args = c.contains("arguments") ? c["arguments"] : json();
    if (domain == "percentage_change" &&
        (op == "remaining" || op == "increased_final" || op == "amount_lost") &&
        args == json::array({"base quantity", "percent rate", "unit"})) {
        return "quantity";
    }
    if (domain == "purchase_adjustment" &&
        ((op == "discount" && args == json::array({"amount", "percentage"})) ||
         (op == "flat_fee" && args == json::array({"amount", "fee"})))) {
        return "USD";
    }
    throw std::invalid_argument("No numeric port types declared for this contract");
}

std::string numeric_semantic_leaf(const std::string &op, const json &c) {
    if (op == "base") return "base";
    const std::string domain = c.contains("domain") && c["domain"].is_string()
                                   ? c["domain"].get<std::string>()
                                   : "";
    const std::string cop = c.contains("operation") && c["operation"].is_string()
                                ? c["operation"].get<std::string>()
                                : "";
    if (domain == "purchase_adjustment" && op == "parameter") {
        return cop == "flat_fee" ? "fee" : "rate";
    }
    if (domain == "percentage_change" && op == "rate") {
        return "rate";
    }
    throw std::invalid_argument("Unbound numeric source");
}

std::vector<NumericPort> analyze_numeric_graph(const json &c, const json &raw_graph) {
    if (!raw_graph.is_object() || !raw_graph.contains("nodes") || !raw_graph["nodes"].is_array() ||
        !raw_graph.contains("schema") || raw_graph["schema"] != kExprSchema ||
        !raw_graph.contains("output") || !is_strict_int(raw_graph["output"])) {
        throw std::invalid_argument("Unsupported graph");
    }
    const auto &raw_nodes = raw_graph["nodes"];
    if (raw_nodes.empty() || raw_nodes.size() > 32 ||
        raw_graph["output"].get<int64_t>() != static_cast<int64_t>(raw_nodes.size() - 1)) {
        throw std::invalid_argument("Unsupported graph");
    }
    /* Round-trip through canonical libanpm_store graph codec just like moc_dendrite_numeric */
    json prog = json::array();
    for (const auto &n : raw_nodes) {
        if (!n.is_object() || !n.contains("op") || !n["op"].is_string())
            throw std::invalid_argument("Unsupported graph");
        prog.push_back(n["op"]);
    }
    uint8_t *codes = nullptr, *edges = nullptr;
    size_t codes_len = 0, edges_len = 0;
    std::string g_str = canonical_json(raw_graph);
    std::string p_str = canonical_json(prog);
    if (anpm_graph_pack(g_str.c_str(), p_str.c_str(), &codes, &codes_len, &edges, &edges_len) != 1)
        throw_store_error("Unsupported graph");
    Bytes cb = take_store_bytes(codes, codes_len);
    Bytes eb = take_store_bytes(edges, edges_len);
    char *unpacked_c = nullptr;
    if (anpm_graph_unpack(cb.data(), cb.size(), eb.data(), eb.size(), &unpacked_c) != 1)
        throw_store_error("Unsupported graph");
    json graph = json::parse(take_store_string(unpacked_c));

    (void)numeric_family(c);
    const auto &nodes = graph.at("nodes");
    std::vector<NumericPort> sites;
    std::vector<std::shared_ptr<PolyTree>> trees;
    std::vector<size_t> sizes;
    sites.reserve(nodes.size());
    trees.reserve(nodes.size());
    sizes.reserve(nodes.size());

    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &n = nodes[i];
        std::string op = n.at("op").get<std::string>();
        const auto &refs = n.at("inputs");
        if (!refs.is_array()) throw std::invalid_argument("Invalid ordered operands");

        NumericPort port;
        std::shared_ptr<PolyTree> tree = std::make_shared<PolyTree>();
        size_t sz = 1;
        json shape_json;

        if (is_func_op(op)) {
            if (refs.size() != 2) throw std::invalid_argument("Invalid ordered operands");
            int64_t r0 = is_strict_int(refs[0]) ? refs[0].get<int64_t>() : -1;
            int64_t r1 = is_strict_int(refs[1]) ? refs[1].get<int64_t>() : -1;
            if (r0 < 0 || r0 >= static_cast<int64_t>(i) ||
                r1 < 0 || r1 >= static_cast<int64_t>(i)) {
                throw std::invalid_argument("Invalid ordered operands");
            }
            const auto &a = sites[static_cast<size_t>(r0)];
            const auto &b = sites[static_cast<size_t>(r1)];
            port.roles = a.roles;
            port.roles.insert(b.roles.begin(), b.roles.end());
            port.ancestors = a.ancestors;
            port.ancestors.insert(b.ancestors.begin(), b.ancestors.end());
            port.ancestors.insert(static_cast<uint32_t>(r0));
            port.ancestors.insert(static_cast<uint32_t>(r1));
            shape_json = json::array({op, a.shape, b.shape});
            sz = 1 + sizes[static_cast<size_t>(r0)] + sizes[static_cast<size_t>(r1)];
            if (sz > 256) throw std::invalid_argument("Symbolic proof budget exceeded");
            tree->op = op;
            tree->lhs = trees[static_cast<size_t>(r0)];
            tree->rhs = trees[static_cast<size_t>(r1)];
            port.kind = (port.roles.count("base") || port.roles.count("fee")) ? "quantity" : "ratio";
        } else if (!refs.empty()) {
            throw std::invalid_argument("Unexpected source operands");
        } else if (op == "constant" && n.contains("value") && n["value"].is_string() &&
                   (n["value"] == "1" || n["value"] == "100")) {
            std::string val = n["value"].get<std::string>();
            shape_json = json::array({"constant", val});
            tree->op = "constant";
            tree->val = val;
            port.kind = "scalar";
        } else {
            std::string role = numeric_semantic_leaf(op, c);
            shape_json = json::array({"slot", role});
            tree->op = (role == "fee") ? "rate" : role;
            port.roles.insert(role);
            port.kind = role;
        }
        port.shape = to_hex(sha256_sv(canonical_json(shape_json)));
        uint32_t work = is_func_op(op) ? 1u : 0u;
        for (uint32_t anc : port.ancestors) {
            if (is_func_op(nodes[anc].at("op").get<std::string>())) ++work;
        }
        port.work = work;
        sites.push_back(std::move(port));
        trees.push_back(std::move(tree));
        sizes.push_back(sz);
    }

    Poly got = eval_polynomial(*trees.back());
    Poly exp = expected_polynomial(c.at("operation").get<std::string>());
    if (got != exp)
        throw std::invalid_argument("Complete graph fails the admitted operation's polynomial identity");
    if (sites.back().ancestors.size() + 1 != sites.size())
        throw std::invalid_argument("Unreachable graph node");
    return sites;
}

std::vector<BigRat> eval_numeric_values(const json &graph, const json &c,
                                        const BigRat &base, const BigRat &param) {
    std::vector<BigRat> res;
    const auto &nodes = graph.at("nodes");
    res.reserve(nodes.size());
    for (const auto &n : nodes) {
        std::string op = n.at("op").get<std::string>();
        if (is_func_op(op)) {
            const auto &in = n.at("inputs");
            res.push_back(apply_func_op(op, res.at(in.at(0).get<size_t>()),
                                        res.at(in.at(1).get<size_t>())));
        } else if (op == "constant") {
            res.push_back(BigRat::from_string(n.at("value").get<std::string>()));
        } else {
            res.push_back(numeric_semantic_leaf(op, c) == "base" ? base : param);
        }
    }
    return res;
}

LinkRec make_numeric_link(const json &parent_contract, uint32_t ai,
                          const json &target_contract, uint32_t bi,
                          const NumericPort &site) {
    std::string role = std::string(kExprPrefix) + std::to_string(ai) + "." +
                       std::to_string(bi) + "." + site.shape;
    std::string inputs;
    for (const auto &r : site.roles) {
        if (!inputs.empty()) inputs.push_back(',');
        inputs += r;
    }
    return LinkRec{contract_id_hex(parent_contract), contract_id_hex(target_contract),
                   std::move(role), std::move(inputs), site.kind};
}

std::optional<std::pair<uint32_t, uint32_t>>
check_numeric_ports(const LinkRec &link, const json &parent_contract,
                    const json &parent_graph, const json &target_contract,
                    const json &target_graph) {
    if (link.role.rfind(kExprPrefix, 0) != 0) return std::nullopt;
    try {
        std::string rest = link.role.substr(std::strlen(kExprPrefix));
        auto d1 = rest.find('.');
        if (d1 == std::string::npos) return std::nullopt;
        auto d2 = rest.find('.', d1 + 1);
        if (d2 == std::string::npos || rest.find('.', d2 + 1) != std::string::npos)
            return std::nullopt;
        std::string sa = rest.substr(0, d1);
        std::string sb = rest.substr(d1 + 1, d2 - d1 - 1);
        std::string shape = rest.substr(d2 + 1);
        if (sa.empty() || sb.empty()) return std::nullopt;
        for (char ch : sa) if (!std::isdigit(static_cast<unsigned char>(ch))) return std::nullopt;
        for (char ch : sb) if (!std::isdigit(static_cast<unsigned char>(ch))) return std::nullopt;
        uint32_t ai = static_cast<uint32_t>(std::stoul(sa));
        uint32_t bi = static_cast<uint32_t>(std::stoul(sb));
        if (std::to_string(ai) != sa || std::to_string(bi) != sb) return std::nullopt;
        auto s = analyze_numeric_graph(parent_contract, parent_graph);
        auto t = analyze_numeric_graph(target_contract, target_graph);
        if (ai >= s.size() || bi >= t.size() || s[ai].work == 0 ||
            s[ai].shape != t[bi].shape || s[ai].shape != shape) {
            return std::nullopt;
        }
        if (numeric_family(parent_contract) == "USD" &&
            numeric_family(target_contract) != "USD" && s[ai].roles.count("base")) {
            return std::nullopt;
        }
        if (make_numeric_link(parent_contract, ai, target_contract, bi, s[ai]) != link)
            return std::nullopt;
        return std::make_pair(ai, bi);
    } catch (...) {
        return std::nullopt;
    }
}

/* Execute parts through libanpm_arena.so (matching moc_native_arena.NativeArena.prepare().run()) */
json run_native_arena_parts(const json &parts, const std::vector<LinkRec> &links) {
    if (!parts.is_array() || parts.empty() || parts.size() > 32)
        throw std::invalid_argument("Invalid number of parts for native arena");
    ArenaGuard arena;
    std::vector<uint32_t> handles;
    std::vector<std::string> ids;
    std::vector<std::string> families;
    std::vector<uint32_t> outputs;
    std::vector<uint32_t> arith_masks;
    std::vector<std::string> units;
    std::vector<anpm_binding> bindings;
    std::map<std::string, uint32_t> unit_ids = {{"USD", 1u}};
    std::map<std::string, std::tuple<json, json, uint32_t>> members;
    uint32_t capacity = 0;

    for (const auto &part : parts) {
        const auto &b = part.at("bindings");
        const auto &c = part.at("contract");
        const auto &g = part.at("graph");
        auto nodes = compile_arena_nodes(c, g);
        uint32_t h = 0;
        check_arena_status(
            anpm_arena_add(arena.ptr, nodes.data(), static_cast<uint32_t>(nodes.size()), &h));
        handles.push_back(h);
        std::string cid = contract_id_hex(c);
        std::string fam = numeric_family(c);
        ids.push_back(cid);
        families.push_back(fam);
        outputs.push_back(g.at("output").get<uint32_t>());
        uint32_t mask = 0;
        for (size_t i = 0; i < g.at("nodes").size(); ++i) {
            if (is_func_op(g["nodes"][i].at("op").get<std::string>()))
                mask |= (uint32_t(1) << i);
        }
        arith_masks.push_back(mask);
        capacity += static_cast<uint32_t>(nodes.size());
        members[cid] = {c, g, h};

        std::string unit;
        if (b.contains("unit") && b["unit"].is_string()) {
            unit = b["unit"].get<std::string>();
        } else if (fam == "USD") {
            unit = "USD";
        }
        if (unit == "dollars") unit = "USD";
        if (unit.empty() || (fam == "USD" && unit != "USD"))
            throw std::invalid_argument("Missing or incompatible quantity unit");
        units.push_back(unit);
        auto [uit, inserted] = unit_ids.emplace(unit, static_cast<uint32_t>(unit_ids.size() + 1));
        uint32_t uid = uit->second;
        BigRat base = BigRat::from_json(b.at("base"));
        BigRat param = BigRat::from_json(fam == "USD" ? b.at("parameter") : b.at("rate"));
        anpm_ratio rb{}, rp{};
        if (!base.to_anpm_ratio(rb) || !param.to_anpm_ratio(rp))
            throw NativeRangeSleepError("Operand outside the native rational range");
        bindings.push_back(anpm_binding{rb, rp, uid});
    }

    std::vector<anpm_link> wires;
    std::map<std::tuple<std::string, uint32_t, std::string, uint32_t>, LinkRec> used_links;
    for (const auto &link : links) {
        auto sit = members.find(link.parent);
        auto tit = members.find(link.target);
        if (sit == members.end() || tit == members.end()) continue;
        const auto &[c, g, sh] = sit->second;
        const auto &[d, h, th] = tit->second;
        auto ports = check_numeric_ports(link, c, g, d, h);
        if (ports) {
            wires.push_back(anpm_link{sh, ports->first, th, ports->second});
            used_links[{link.parent, ports->first, link.target, ports->second}] = link;
        }
    }

    PlanGuard plan;
    check_arena_status(anpm_plan_create(arena.ptr, handles.data(), static_cast<uint32_t>(handles.size()),
                                        wires.empty() ? nullptr : wires.data(),
                                        static_cast<uint32_t>(wires.size()), &plan.ptr));

    std::vector<anpm_trace> events(capacity);
    uint32_t count = 0, ops = 0;
    check_arena_status(anpm_plan_run(plan.ptr, bindings.data(), events.data(), capacity, &count, &ops));

    json out = json::array();
    for (size_t s = 0; s < ids.size(); ++s) {
        out.push_back({{"node_values", json::object()},
                       {"executed_nodes", json::array()},
                       {"operations", 0},
                       {"reused", json::array()}});
    }
    for (uint32_t i = 0; i < count; ++i) {
        const auto &ev = events[i];
        BigRat val(ev.value.num, ev.value.den);
        auto &row = out[ev.slot];
        row["node_values"][std::to_string(ev.node)] = val.to_string();
        row["executed_nodes"].push_back(ev.node);
        if (ev.from_slot != kNoNode) {
            const std::string &src = ids[ev.from_slot];
            const std::string &dst = ids[ev.slot];
            const auto &link = used_links.at({src, ev.from_node, dst, ev.node});
            row["reused"].push_back({
                {"parent", src},
                {"target", dst},
                {"role", link.role},
                {"source_node", ev.from_node},
                {"target_node", ev.node},
                {"source_id", src + "/" + std::to_string(ev.from_node)},
                {"target_id", dst + "/" + std::to_string(ev.node)},
                {"value", val.to_string()},
                {"unit", link.output_type == "quantity" ? units[ev.slot] : std::string("ratio")},
            });
        } else if (arith_masks[ev.slot] & (uint32_t(1) << ev.node)) {
            row["operations"] = row["operations"].get<int>() + 1;
        }
    }
    for (size_t s = 0; s < ids.size(); ++s) {
        out[s]["value"] = out[s]["node_values"].at(std::to_string(outputs[s]));
    }
    return out;
}

json discover_numeric_cpp(const fs::path &store_path, const CheckFn &check) {
    fs::path folder = store_path / "context-links";
    ensure_dir_synced(folder);
    FileLock lock(folder / ".numeric-discovery.lock", true, true);

    json result = {
        {"candidates", json::array()},
        {"registered", json::array()},
        {"existing", json::array()},
        {"rejected", json::array()},
    };

    anpm_store *store = anpm_store_open(store_path.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    if (!store) throw_store_error("Could not open canonical store for numeric discovery");
    char *recs_c = nullptr;
    int rc = anpm_store_records(store, 1, &recs_c);
    anpm_store_close(store);
    if (rc < 0) throw_store_error("Could not list store records");
    json rows = json::parse(take_store_string(recs_c));

    std::map<std::string, std::pair<json, json>> records;
    std::map<std::string, std::vector<NumericPort>> sites;
    std::map<std::string, std::vector<std::tuple<bool, std::string, uint32_t>>> matching;

    for (const auto &row : rows) {
        if (check) check();
        if (!row.contains("graph") || !row["graph"].is_object()) continue;
        const auto &c = row.at("contract");
        const auto &graph = row.at("graph");
        if (graph.value("schema", "") != kExprSchema) continue;
        std::string key = contract_id_hex(c);
        try {
            json prov = row.contains("provenance") ? row["provenance"] : json::object();
            std::string prov_s = canonical_json(prov);
            if (anpm_store_numeric_qualified(prov_s.c_str()) != 1)
                throw std::invalid_argument("Missing teacher qualification");
            auto ports = analyze_numeric_graph(c, graph);
            bool is_usd = (numeric_family(c) == "USD");
            for (uint32_t i = 0; i < ports.size(); ++i) {
                if (ports[i].work > 0 && !ports[i].roles.empty()) {
                    matching[ports[i].shape].emplace_back(is_usd, key, i);
                }
            }
            sites.emplace(key, std::move(ports));
            records.emplace(key, std::make_pair(c, graph));
        } catch (const std::exception &exc) {
            result["rejected"].push_back({{"contract", key}, {"reason", exc.what()}});
        }
    }

    std::map<std::string, std::vector<std::tuple<uint32_t, uint32_t, std::string, uint32_t>>> choices;
    for (auto &[shape, group] : matching) {
        std::sort(group.begin(), group.end());
        const auto &[src_usd, src, ai] = group[0];
        (void)src_usd;
        for (size_t k = 1; k < group.size(); ++k) {
            const auto &[dst_usd, dst, bi] = group[k];
            (void)dst_usd;
            if (src != dst) {
                choices[dst].emplace_back(sites.at(dst)[bi].work, bi, src, ai);
            }
        }
    }

    const std::vector<std::pair<BigRat, BigRat>> probes = {
        {BigRat(17), BigRat(11)},
        {BigRat(73), BigRat(19)},
        {BigRat(0), BigRat(21)},
        {BigRat(53), BigRat(0)},
        {BigRat(49), BigRat(100)},
        {BigRat(37, 2), BigRat(15, 2)},
    };

    std::vector<LinkRec> chosen;
    for (auto &[dst, options] : choices) {
        std::set<uint32_t> occupied;
        std::sort(options.begin(), options.end(), [](const auto &a, const auto &b) {
            if (std::get<0>(a) != std::get<0>(b)) return std::get<0>(a) > std::get<0>(b);
            if (std::get<1>(a) != std::get<1>(b)) return std::get<1>(a) < std::get<1>(b);
            if (std::get<2>(a) != std::get<2>(b)) return std::get<2>(a) < std::get<2>(b);
            return std::get<3>(a) < std::get<3>(b);
        });
        for (const auto &[work, bi, src, ai] : options) {
            (void)work;
            if (check) check();
            if (occupied.count(bi)) continue;
            const auto &ps = sites.at(dst)[bi];
            const auto &[c, g] = records.at(src);
            const auto &[d, h] = records.at(dst);
            LinkRec link = make_numeric_link(c, ai, d, bi, ps);
            if (!check_numeric_ports(link, c, g, d, h)) continue;
            occupied.insert(bi);
            occupied.insert(ps.ancestors.begin(), ps.ancestors.end());
            json evidence = {
                {"source_id", src},
                {"source_node", ai},
                {"target_id", dst},
                {"target_node", bi},
                {"role", link.role},
                {"input_type", link.input_type},
                {"output_type", link.output_type},
                {"signature", ps.shape},
                {"checks", probes.size()},
                {"arithmetic_nodes", ps.work},
            };
            result["candidates"].push_back(evidence);

            bool disagree = false;
            for (const auto &[x, y] : probes) {
                if (eval_numeric_values(g, c, x, y).at(ai) !=
                    eval_numeric_values(h, d, x, y).at(bi)) {
                    disagree = true;
                    break;
                }
            }
            if (!disagree && !certify_pair_via_arena(c, g, ai, d, h, bi, probes)) {
                disagree = true;
            }
            if (disagree) {
                json rej = evidence;
                rej["reason"] = "Changed bindings disagree";
                result["rejected"].push_back(std::move(rej));
                continue;
            }
            bool existed = link_resolve_cpp(store_path, c, link.role, d, link.input_type, link.output_type);
            if (!existed) {
                link_remember_cpp(store_path, c, link.role, d, link.input_type, link.output_type);
            }
            chosen.push_back(link);
            result[existed ? "existing" : "registered"].push_back(std::move(evidence));
        }
    }

    if (check) check();
    result["superseded"] = link_publish_active_cpp(store_path, chosen);
    result["graphs_checked"] = records.size();
    return result;
}

json evaluate_numeric_request_cpp(const fs::path &store_path, const json &requests) {
    if (!requests.is_array())
        throw std::invalid_argument("Expected an array of numeric evaluation requests");

    auto [all_links, _errs] = link_inventory_cpp(store_path);
    (void)_errs;
    std::map<std::string, std::vector<LinkRec>> by_target;
    for (const auto &l : all_links) {
        if (l.role.rfind(kExprPrefix, 0) == 0)
            by_target[l.target].push_back(l);
    }

    anpm_store *store = anpm_store_open(store_path.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    if (!store) throw_store_error("Could not open canonical store");
    struct StoreCloser {
        anpm_store *s;
        ~StoreCloser() { if (s) anpm_store_close(s); }
    } closer{store};

    using OpKey = std::pair<std::string, std::vector<std::pair<std::string, BigRat>>>;
    struct AvailEntry {
        BigRat value;
        json contract;
        json graph;
    };
    std::map<std::tuple<std::string, uint32_t, OpKey>, AvailEntry> available;

    json results = json::array();
    for (const auto &item : requests) {
        const auto &contract = item.at("contract");
        const auto &bindings = item.at("bindings");
        std::string key = contract_id_hex(contract);
        std::string c_str = canonical_json(contract);
        char *row_c = nullptr;
        int rc = anpm_store_lookup_execution(store, c_str.c_str(), &row_c);
        if (rc < 0) throw_store_error("Lookup failed");
        if (rc == 0) throw std::invalid_argument("An admitted teacher graph is required");
        json row = json::parse(take_store_string(row_c));
        if (!row.value("numeric_qualified", false) || !row.contains("graph"))
            throw std::invalid_argument("An admitted teacher graph is required");
        const json graph = row.at("graph");
        auto ports = analyze_numeric_graph(contract, graph);

        BigRat base = BigRat::from_json(bindings.at("base"));
        std::string currency = numeric_family(contract);
        BigRat param = BigRat::from_json(
            contract.at("domain") == "purchase_adjustment" ? bindings.at("parameter")
                                                           : bindings.at("rate"));
        std::string unit;
        if (bindings.contains("unit") && bindings["unit"].is_string()) {
            unit = bindings["unit"].get<std::string>();
        } else if (currency == "USD") {
            unit = "USD";
        }
        if (unit == "dollars") unit = "USD";
        if (unit.empty() || (currency == "USD" && unit != "USD"))
            throw std::invalid_argument("Missing or incompatible quantity unit");

        std::map<std::string, BigRat> env = {{"base", base}, {"rate", param}, {"fee", param}};
        auto operands_key = [&](const NumericPort &site) -> OpKey {
            std::string u = (site.roles.count("base") || site.roles.count("fee")) ? unit : "";
            std::vector<std::pair<std::string, BigRat>> vals;
            for (const auto &r : site.roles) vals.emplace_back(r, env.at(r));
            return {std::move(u), std::move(vals)};
        };

        std::map<uint32_t, std::tuple<LinkRec, uint32_t, BigRat>> switches;
        auto tit = by_target.find(key);
        if (tit != by_target.end()) {
            for (const auto &link : tit->second) {
                try {
                    std::string rest = link.role.substr(std::strlen(kExprPrefix));
                    auto d1 = rest.find('.');
                    auto d2 = rest.find('.', d1 + 1);
                    if (d1 == std::string::npos || d2 == std::string::npos) continue;
                    uint32_t ai = static_cast<uint32_t>(std::stoul(rest.substr(0, d1)));
                    uint32_t bi = static_cast<uint32_t>(std::stoul(rest.substr(d1 + 1, d2 - d1 - 1)));
                    if (bi >= ports.size()) continue;
                    auto ait = available.find({link.parent, ai, operands_key(ports[bi])});
                    if (ait == available.end()) continue;
                    const auto &bound = ait->second;
                    auto matched = check_numeric_ports(link, bound.contract, bound.graph, contract, graph);
                    if (matched && matched->first == ai && matched->second == bi &&
                        link_resolve_cpp(store_path, bound.contract, link.role, contract,
                                         link.input_type, link.output_type)) {
                        switches[bi] = {link, ai, bound.value};
                    }
                } catch (...) {
                    continue;
                }
            }
        }

        std::map<uint32_t, BigRat> done;
        std::vector<uint32_t> executed_nodes;
        json transfers = json::array();
        int operations = 0;

        const auto &gnodes = graph.at("nodes");
        std::function<BigRat(uint32_t)> visit = [&](uint32_t i) -> BigRat {
            auto dit = done.find(i);
            if (dit != done.end()) return dit->second;
            const auto &n = gnodes[i];
            std::string op = n.at("op").get<std::string>();
            BigRat value;
            auto sw = switches.find(i);
            if (sw != switches.end()) {
                const auto &[link, ai, val] = sw->second;
                value = val;
                transfers.push_back({
                    {"parent", link.parent},
                    {"target", key},
                    {"role", link.role},
                    {"source_node", ai},
                    {"target_node", i},
                    {"source_id", link.parent + "/" + std::to_string(ai)},
                    {"target_id", key + "/" + std::to_string(i)},
                    {"value", value.to_string()},
                    {"unit", ports[i].kind == "quantity" ? unit : std::string("ratio")},
                });
            } else if (is_func_op(op)) {
                const auto &in = n.at("inputs");
                BigRat lv = visit(in.at(0).get<uint32_t>());
                BigRat rv = visit(in.at(1).get<uint32_t>());
                value = apply_func_op(op, lv, rv);
                ++operations;
            } else if (op == "constant") {
                value = BigRat::from_string(n.at("value").get<std::string>());
            } else {
                value = env.at(numeric_semantic_leaf(op, contract));
            }
            done[i] = value;
            executed_nodes.push_back(i);
            if (ports[i].work > 0) {
                available[{key, i, operands_key(ports[i])}] = AvailEntry{value, contract, graph};
            }
            return value;
        };

        uint32_t out_idx = graph.at("output").get<uint32_t>();
        BigRat final_val = visit(out_idx);
        json node_vals = json::object();
        for (const auto &[idx, val] : done) node_vals[std::to_string(idx)] = val.to_string();
        results.push_back({
            {"value", final_val.to_string()},
            {"operations", operations},
            {"reused", std::move(transfers)},
            {"executed_nodes", std::move(executed_nodes)},
            {"node_values", std::move(node_vals)},
        });
    }
    return results;
}

/* ============================================================================
 * moc_dendrite_training.py & moc_dendrite_handoff.py
 * ============================================================================ */

json discover_training_cpp(const fs::path &store_path, const CheckFn &check) {
    auto start_ns = monotonic_ns();
    fs::path folder = store_path / "context-links";
    ensure_dir_synced(folder);
    FileLock lock(folder / ".discover.lock", true, true);

    double last_check = 0.0;
    auto do_check = [&]() {
        if (check) check();
        else require_ram_headroom_cpp();
    };
    auto headroom = [&]() {
        double now = monotonic_sec();
        if (last_check == 0.0 || now - last_check >= 0.25) {
            do_check();
            last_check = now;
        }
    };

    headroom();
    json numerical = discover_numeric_cpp(store_path, headroom);
    headroom();
    json grounded = {
        {"candidates", json::array()},
        {"registered", json::array()},
        {"existing", json::array()},
        {"rejected", json::array()},
    };
    do_check();
    double elapsed_ms = static_cast<double>(monotonic_ns() - start_ns) / 1e6;
    return {
        {"schema", "anpm.dendrite-discovery.v1"},
        {"numerical", std::move(numerical)},
        {"grounded", std::move(grounded)},
        {"elapsed_ms", elapsed_ms},
    };
}

namespace {

struct HandoffManager {
    std::mutex mu;
    std::condition_variable cv;
    std::set<fs::path> wake;
    std::set<fs::path> queued;
    std::map<fs::path, bool> last_ok;
    std::thread worker;
    bool running = false;
    bool stopping = false;

    static bool work_once(const fs::path &path) {
        fs::path pending = path / "dendrite-training";
        try {
            ensure_dir_synced(pending);
            FileLock lock(pending / ".worker.lock", true, true);
            while (true) {
                std::vector<fs::path> ready;
                std::error_code ec;
                for (const auto &entry : fs::directory_iterator(pending, ec)) {
                    if (entry.path().extension() == ".pending") {
                        std::string stem = entry.path().stem().string();
                        if (fs::is_regular_file(path / (stem + ".apm")))
                            ready.push_back(entry.path());
                    }
                }
                if (ready.empty()) break;
                json report = discover_training_cpp(path, nullptr);
                atomic_write_file(pending / "latest.json", canonical_json(report), ".writing-");
                for (const auto &marker : ready) {
                    std::error_code uec;
                    fs::remove(marker, uec);
                }
                fsync_dir(pending);
            }
            return true;
        } catch (...) {
            return false;
        }
    }

    void loop() {
        while (true) {
            fs::path target;
            {
                std::unique_lock lk(mu);
                cv.wait(lk, [&] { return stopping || !wake.empty(); });
                if (stopping && wake.empty()) {
                    running = false;
                    return;
                }
                target = *wake.begin();
                wake.erase(wake.begin());
            }
            bool ok = work_once(target);
            {
                std::lock_guard lk(mu);
                last_ok[target] = ok;
                if (!ok) wake.erase(target);
                if (!wake.count(target)) queued.erase(target);
                cv.notify_all();
            }
        }
    }

    bool schedule(const fs::path &path) {
        fs::path directory = path / "dendrite-training";
        std::error_code ec;
        if (!fs::is_directory(directory, ec)) return false;
        bool has_pending = false;
        for (const auto &entry : fs::directory_iterator(directory, ec)) {
            if (entry.path().extension() == ".pending") {
                has_pending = true;
                break;
            }
        }
        if (!has_pending) return false;
        std::lock_guard lk(mu);
        stopping = false;
        wake.insert(path);
        queued.insert(path);
        if (!running) {
            if (worker.joinable()) worker.join();
            running = true;
            worker = std::thread([this] { loop(); });
        }
        cv.notify_all();
        return true;
    }

    int wait_for(const fs::path &path, double timeout_s) {
        std::unique_lock lk(mu);
        auto pred = [&] { return !queued.count(path) && !wake.count(path); };
        if (timeout_s >= 0) {
            auto dur = std::chrono::duration<double>(timeout_s);
            if (!cv.wait_for(lk, dur, pred)) return 0;
        } else {
            cv.wait(lk, pred);
        }
        auto it = last_ok.find(path);
        return (it == last_ok.end() || it->second) ? 1 : 0;
    }

    void shutdown() {
        std::thread to_join;
        {
            std::lock_guard lk(mu);
            stopping = true;
            cv.notify_all();
            if (worker.joinable()) to_join = std::move(worker);
        }
        if (to_join.joinable()) to_join.join();
        std::lock_guard lk(mu);
        running = false;
        stopping = false;
        wake.clear();
        queued.clear();
    }

    ~HandoffManager() { shutdown(); }
};

HandoffManager &handoff_mgr() {
    static HandoffManager mgr;
    return mgr;
}

} // namespace

} // namespace anpm::sleep_detail

using namespace anpm::sleep_detail;

extern "C" {

int anpm_dendrite_analyze_numeric(const char *contract_json, const char *graph_json,
                                  char **ports_json_out) {
    return wrap_c_api([&]() -> int {
        if (!contract_json || !graph_json || !ports_json_out)
            throw std::invalid_argument("Null argument");
        auto ports = analyze_numeric_graph(json::parse(contract_json), json::parse(graph_json));
        json out = json::array();
        for (const auto &p : ports) {
            out.push_back({
                {"shape", p.shape},
                {"roles", std::vector<std::string>(p.roles.begin(), p.roles.end())},
                {"kind", p.kind},
                {"ancestors", std::vector<uint32_t>(p.ancestors.begin(), p.ancestors.end())},
                {"work", p.work},
            });
        }
        *ports_json_out = dup_string(out.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_dendrite_numeric_ports(const char *link_json, const char *parent_contract_json,
                                const char *parent_graph_json,
                                const char *target_contract_json,
                                const char *target_graph_json,
                                uint32_t *src_node_out, uint32_t *dst_node_out) {
    return wrap_c_api([&]() -> int {
        if (!link_json || !parent_contract_json || !parent_graph_json ||
            !target_contract_json || !target_graph_json || !src_node_out || !dst_node_out)
            throw std::invalid_argument("Null argument");
        auto res = check_numeric_ports(link_from_json(json::parse(link_json)),
                                       json::parse(parent_contract_json),
                                       json::parse(parent_graph_json),
                                       json::parse(target_contract_json),
                                       json::parse(target_graph_json));
        if (!res) return ANPM_SLEEP_NONE;
        *src_node_out = res->first;
        *dst_node_out = res->second;
        return ANPM_SLEEP_OK;
    });
}

int anpm_dendrite_discover_numeric(const char *store_path, anpm_sleep_check_fn check,
                                   void *ctx, char **report_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !report_json_out) throw std::invalid_argument("Null argument");
        auto res = discover_numeric_cpp(resolve_store_path(store_path), make_check(check, ctx));
        *report_json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_dendrite_evaluate_numeric(const char *store_path, const char *requests_json,
                                   char **results_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !requests_json || !results_json_out)
            throw std::invalid_argument("Null argument");
        auto res = evaluate_numeric_request_cpp(resolve_store_path(store_path),
                                                json::parse(requests_json));
        *results_json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_dendrite_discover(const char *store_path, anpm_sleep_check_fn check, void *ctx,
                           char **report_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !report_json_out) throw std::invalid_argument("Null argument");
        auto res = discover_training_cpp(resolve_store_path(store_path), make_check(check, ctx));
        *report_json_out = dup_string(res.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_dendrite_handoff_enqueue(const char *store_path, const char *contract_json) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !contract_json) throw std::invalid_argument("Null argument");
        fs::path sp = resolve_store_path(store_path);
        fs::path dir = sp / "dendrite-training";
        ensure_dir_synced(dir);
        std::string hex = contract_id_hex(json::parse(contract_json));
        fs::path marker = dir / (hex + ".pending");
        {
            std::ofstream out(marker, std::ios::binary | std::ios::app);
            if (!out) throw std::runtime_error("Could not touch pending handoff marker");
        }
        fsync_dir(dir);
        return handoff_mgr().schedule(sp) ? ANPM_SLEEP_OK : ANPM_SLEEP_NONE;
    });
}

int anpm_dendrite_handoff_resume(const char *store_path) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        return handoff_mgr().schedule(resolve_store_path(store_path)) ? ANPM_SLEEP_OK
                                                                      : ANPM_SLEEP_NONE;
    });
}

int anpm_dendrite_handoff_wait(const char *store_path, double timeout_s) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        return handoff_mgr().wait_for(resolve_store_path(store_path), timeout_s);
    });
}

void anpm_dendrite_handoff_shutdown(void) { handoff_mgr().shutdown(); }

} // extern "C"
