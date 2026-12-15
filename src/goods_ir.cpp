#include "anpm/goods_ir.h"
#include "store_internal.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <tuple>
#include <unordered_map>
#include <unordered_set>

namespace anpm::store_detail {
namespace {

constexpr uint8_t OP_ARG0 = 0;
constexpr uint8_t OP_ARG1 = 1;
constexpr uint8_t OP_CONST = 2;
constexpr uint8_t OP_ADD = 3;
constexpr uint8_t OP_SUB = 4;
constexpr uint8_t OP_MUL = 5;
constexpr uint8_t OP_DIV = 6;
constexpr uint8_t REF_BASE = 8;
constexpr size_t MAX_CODE = 250;

bool is_binop(uint8_t op) { return op >= OP_ADD && op <= OP_DIV; }

const char *op_sign(uint8_t op) {
    switch (op) {
        case OP_ADD: return "+";
        case OP_SUB: return "-";
        case OP_MUL: return "*";
        case OP_DIV: return "//";
        default: return "";
    }
}

struct Use {
    uint32_t offset;
    uint32_t producer;
    bool shared() const { return offset != producer; }
};

struct Instruction {
    uint32_t offset;
    uint8_t opcode;
    int32_t value; // -1 if none
    std::vector<Use> operands;
};

struct IntegerProgram {
    std::vector<Instruction> terms;
    std::vector<Use> outputs;
    uint32_t operations = 0;
    uint32_t references = 0;
};

IntegerProgram decode_integer_cpp(const uint8_t *blob, size_t len, uint32_t output_count) {
    if (!blob || len == 0 || len > MAX_CODE || output_count == 0 || output_count > MAX_CODE)
        throw std::invalid_argument("Invalid integer program size");

    std::vector<Instruction> terms;
    std::unordered_map<uint32_t, size_t> closed_idx;
    std::unordered_map<uint32_t, size_t> expanded_sizes;
    size_t cursor = 0;
    uint32_t references = 0;

    auto read_node = [&](auto &&self) -> Use {
        if (cursor >= len)
            throw std::invalid_argument("Truncated integer node");
        const uint32_t offset = static_cast<uint32_t>(cursor);
        const uint8_t opcode = blob[cursor++];
        if (opcode >= REF_BASE) {
            const uint32_t source = static_cast<uint32_t>(opcode - REF_BASE);
            auto it = closed_idx.find(source);
            if (it == closed_idx.end() || !is_binop(terms[it->second].opcode))
                throw std::invalid_argument(
                    "Reference must point to an earlier completed arithmetic operation");
            ++references;
            return {offset, source};
        }
        int32_t value = -1;
        std::vector<Use> operands;
        size_t sz = 1;
        if (opcode == OP_CONST) {
            if (cursor + 2 > len)
                throw std::invalid_argument("Truncated integer literal");
            value = (static_cast<int32_t>(blob[cursor]) << 8) |
                    static_cast<int32_t>(blob[cursor + 1]);
            cursor += 2;
            sz = 3;
        } else if (is_binop(opcode)) {
            Use left = self(self);
            Use right = self(self);
            operands = {left, right};
            if (opcode == OP_DIV) {
                const auto &divisor = terms[closed_idx.at(right.producer)];
                if (divisor.opcode != OP_CONST || divisor.value == 0)
                    throw std::invalid_argument("Division needs a positive literal denominator");
            }
            sz += expanded_sizes.at(left.producer) + expanded_sizes.at(right.producer);
        } else if (opcode != OP_ARG0 && opcode != OP_ARG1) {
            throw std::invalid_argument("Invalid integer opcode");
        }
        if (sz > MAX_CODE)
            throw std::invalid_argument("Shared expression exceeds the original program bound");
        closed_idx[offset] = terms.size();
        terms.push_back(Instruction{offset, opcode, value, std::move(operands)});
        expanded_sizes[offset] = sz;
        return {offset, offset};
    };

    std::vector<Use> outputs;
    outputs.reserve(output_count);
    for (uint32_t i = 0; i < output_count; ++i)
        outputs.push_back(read_node(read_node));

    size_t total_expanded = 0;
    for (const auto &u : outputs)
        total_expanded += expanded_sizes.at(u.producer);
    if (cursor != len || total_expanded > MAX_CODE)
        throw std::invalid_argument("Unused bytes or oversized expanded program");

    uint32_t ops = 0;
    for (const auto &t : terms)
        if (is_binop(t.opcode))
            ++ops;
    return IntegerProgram{std::move(terms), std::move(outputs), ops, references};
}

__int128 floor_div_i128(__int128 a, __int128 b) {
    // Python floor division semantics (b > 0 guaranteed for OP_DIV)
    __int128 q = a / b;
    __int128 r = a % b;
    if (r != 0 && ((r < 0) != (b < 0)))
        q -= 1;
    return q;
}

std::vector<__int128> eval_integer_cpp(const IntegerProgram &graph, __int128 a0, __int128 a1) {
    std::unordered_map<uint32_t, __int128> values;
    for (const auto &t : graph.terms) {
        __int128 v = 0;
        if (t.opcode == OP_ARG0) v = a0;
        else if (t.opcode == OP_ARG1) v = a1;
        else if (t.opcode == OP_CONST) v = t.value;
        else {
            __int128 l = values.at(t.operands[0].producer);
            __int128 r = values.at(t.operands[1].producer);
            if (t.opcode == OP_ADD) v = l + r;
            else if (t.opcode == OP_SUB) v = l - r;
            else if (t.opcode == OP_MUL) v = l * r;
            else v = floor_div_i128(l, r);
        }
        values[t.offset] = v;
    }
    std::vector<__int128> out;
    out.reserve(graph.outputs.size());
    for (const auto &u : graph.outputs)
        out.push_back(values.at(u.producer));
    return out;
}

std::string i128_to_string(__int128 v) {
    if (v == 0) return "0";
    bool neg = v < 0;
    unsigned __int128 u = neg ? static_cast<unsigned __int128>(-(v + 1)) + 1 : static_cast<unsigned __int128>(v);
    std::string s;
    while (u > 0) {
        s.push_back(static_cast<char>('0' + (u % 10)));
        u /= 10;
    }
    if (neg) s.push_back('-');
    std::reverse(s.begin(), s.end());
    return s;
}

std::vector<std::string> eval_symbolic_cpp(const IntegerProgram &graph,
                                           const std::string &a0,
                                           const std::string &a1) {
    std::unordered_map<uint32_t, std::string> values;
    for (const auto &t : graph.terms) {
        std::string v;
        if (t.opcode == OP_ARG0) v = a0;
        else if (t.opcode == OP_ARG1) v = a1;
        else if (t.opcode == OP_CONST) v = std::to_string(t.value);
        else {
            const auto &l = values.at(t.operands[0].producer);
            const auto &r = values.at(t.operands[1].producer);
            v = "(" + l + " " + op_sign(t.opcode) + " " + r + ")";
        }
        values[t.offset] = std::move(v);
    }
    std::vector<std::string> out;
    out.reserve(graph.outputs.size());
    for (const auto &u : graph.outputs)
        out.push_back(values.at(u.producer));
    return out;
}

json goods_context(const std::string &kind) {
    if (kind == "math") {
        return json{
            {"domain", "basic_math"},
            {"operation", "extend_units"},
            {"policy", "typed-component-v1"},
        };
    }
    return json{
        {"domain", "basic_economics"},
        {"operation", "exclusive_transaction_levy"},
        {"policy", "typed-component-v1"},
    };
}

std::string kind_for_contract(const json &contract) {
    if (contract == goods_context("math")) return "math";
    if (contract == goods_context("economics")) return "economics";
    return {};
}

uint32_t outputs_for_kind(const std::string &kind) {
    return kind == "math" ? 1u : 2u;
}

bool parse_component_code(const json &program, Bytes &out_code, std::string &out_source_hash) {
    if (!program.is_array() || program.size() != 2 || !program[0].is_string() ||
        !program[1].is_string())
        return false;
    const auto &h = program[0].get_ref<const std::string &>();
    const auto &hex_str = program[1].get_ref<const std::string &>();
    if (h.size() != 64 || h.find_first_not_of("0123456789abcdef") != std::string::npos)
        return false;
    if (hex_str.empty() || (hex_str.size() % 2) != 0 || hex_str.size() > 500)
        return false;
    if (!from_hex(hex_str, out_code))
        return false;
    out_source_hash = h;
    return true;
}

using SigKey = std::tuple<uint8_t, int32_t, std::vector<int>>;

std::unordered_map<uint32_t, int> compute_signatures(const IntegerProgram &graph,
                                                     std::map<SigKey, int> &intern) {
    std::unordered_map<uint32_t, int> keys;
    for (const auto &term : graph.terms) {
        std::vector<int> ops;
        ops.reserve(term.operands.size());
        for (const auto &u : term.operands)
            ops.push_back(keys.at(u.producer));
        SigKey id{term.opcode, term.value, std::move(ops)};
        auto it = intern.find(id);
        int code = 0;
        if (it == intern.end()) {
            code = static_cast<int>(intern.size());
            intern.emplace(std::move(id), code);
        } else {
            code = it->second;
        }
        keys[term.offset] = code;
    }
    return keys;
}

Bytes serialize_shared(const IntegerProgram &graph,
                       const std::unordered_map<uint32_t, const Instruction *> &terms_by_offset,
                       const std::unordered_map<uint32_t, int> &keys,
                       const std::unordered_set<int> &selected,
                       size_t limit) {
    Bytes payload;
    std::unordered_map<uint32_t, uint32_t> locations;
    std::unordered_map<int, uint32_t> first_location;

    auto emit = [&](auto &&self, const Use &use) -> void {
        const uint32_t target = use.producer;
        const int key = keys.at(target);
        if (use.shared() || (selected.count(key) && first_location.count(key))) {
            auto it = locations.find(target);
            const uint32_t producer = (it != locations.end()) ? it->second : first_location.at(key);
            payload.push_back(static_cast<uint8_t>(REF_BASE + producer));
            return;
        }
        const Instruction *term = terms_by_offset.at(target);
        const uint32_t start = static_cast<uint32_t>(payload.size());
        payload.push_back(term->opcode);
        if (term->opcode == OP_CONST) {
            payload.push_back(static_cast<uint8_t>((term->value >> 8) & 0xff));
            payload.push_back(static_cast<uint8_t>(term->value & 0xff));
        }
        for (const auto &operand : term->operands)
            self(self, operand);
        if (is_binop(term->opcode)) {
            locations[target] = start;
            first_location.emplace(key, start);
        }
    };

    for (const auto &output : graph.outputs)
        emit(emit, output);
    if (payload.size() > limit)
        throw std::invalid_argument("Sharing increased the physical program size");
    return payload;
}

constexpr std::array<const char *, 6> CLI_ACTIONS = {
    "ARGS", "ARITY", "PARSE", "NATURAL", "APPLY", "LABEL"
};

Bytes compile_actions_cpp(const std::string &answer) {
    std::istringstream iss(answer);
    std::vector<std::string> words;
    std::string w;
    while (iss >> w) {
        for (char &c : w)
            c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
        words.push_back(std::move(w));
    }
    if (words.size() != CLI_ACTIONS.size())
        throw std::invalid_argument("Incomplete positional CLI instruction sequence");
    std::set<std::string> seen(words.begin(), words.end());
    if (seen.size() != CLI_ACTIONS.size())
        throw std::invalid_argument("Incomplete positional CLI instruction sequence");
    Bytes out;
    out.reserve(CLI_ACTIONS.size());
    for (const auto &word : words) {
        auto it = std::find(CLI_ACTIONS.begin(), CLI_ACTIONS.end(), word);
        if (it == CLI_ACTIONS.end())
            throw std::invalid_argument("Incomplete positional CLI instruction sequence");
        out.push_back(static_cast<uint8_t>(std::distance(CLI_ACTIONS.begin(), it)));
    }
    return out;
}

std::vector<std::string> action_names_cpp(const uint8_t *blob, size_t len) {
    if (!blob || len != CLI_ACTIONS.size())
        throw std::invalid_argument("Invalid CLI instructions");
    std::array<bool, 6> seen{};
    std::vector<std::string> names;
    names.reserve(len);
    for (size_t i = 0; i < len; ++i) {
        if (blob[i] >= CLI_ACTIONS.size() || seen[blob[i]])
            throw std::invalid_argument("Invalid CLI instructions");
        seen[blob[i]] = true;
        names.emplace_back(CLI_ACTIONS[blob[i]]);
    }
    return names;
}

} // namespace

bool goods_verify_program_cpp(const json &contract, const json &before, const json &after) {
    const std::string kind = kind_for_contract(contract);
    if (kind.empty())
        return false;
    try {
        Bytes b_code, a_code;
        std::string b_hash, a_hash;
        if (!parse_component_code(before, b_code, b_hash) ||
            !parse_component_code(after, a_code, a_hash))
            return false;
        if (b_hash != a_hash)
            return false;
        const uint32_t out_count = outputs_for_kind(kind);
        auto old_g = decode_integer_cpp(b_code.data(), b_code.size(), out_count);
        auto new_g = decode_integer_cpp(a_code.data(), a_code.size(), out_count);
        if (old_g.outputs.size() != new_g.outputs.size())
            return false;
        std::map<SigKey, int> intern;
        auto left = compute_signatures(old_g, intern);
        auto right = compute_signatures(new_g, intern);
        for (size_t i = 0; i < old_g.outputs.size(); ++i) {
            if (left.at(old_g.outputs[i].producer) != right.at(new_g.outputs[i].producer))
                return false;
        }
        return true;
    } catch (...) {
        return false;
    }
}

} // namespace anpm::store_detail

using namespace anpm::store_detail;

extern "C" {

int anpm_goods_verify_program(const char *contract_json,
                              const char *before_json,
                              const char *after_json) {
    clear_error();
    try {
        if (!contract_json || !before_json || !after_json)
            return 0;
        return goods_verify_program_cpp(json::parse(contract_json),
                                        json::parse(before_json),
                                        json::parse(after_json))
                   ? 1
                   : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_decode_integer(const uint8_t *blob, size_t blob_len,
                              uint32_t output_count, char **json_out) {
    clear_error();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        auto g = decode_integer_cpp(blob, blob_len, output_count);
        json terms = json::array();
        for (const auto &t : g.terms) {
            json ops = json::array();
            for (const auto &u : t.operands)
                ops.push_back(json{{"offset", u.offset}, {"producer", u.producer}});
            terms.push_back(json{
                {"offset", t.offset},
                {"opcode", t.opcode},
                {"value", t.value < 0 ? json(nullptr) : json(t.value)},
                {"operands", std::move(ops)},
            });
        }
        json outs = json::array();
        for (const auto &u : g.outputs)
            outs.push_back(json{{"offset", u.offset}, {"producer", u.producer}});
        json res = {
            {"terms", std::move(terms)},
            {"outputs", std::move(outs)},
            {"operations", g.operations},
            {"references", g.references},
        };
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_eval_integer(const uint8_t *blob, size_t blob_len,
                            int64_t arg0, int64_t arg1,
                            uint32_t output_count, char **json_out) {
    clear_error();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        auto g = decode_integer_cpp(blob, blob_len, output_count);
        auto vals = eval_integer_cpp(g, arg0, arg1);
        json arr = json::array();
        for (auto v : vals)
            arr.push_back(i128_to_string(v));
        *json_out = dup_string(arr.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_eval_symbolic(const uint8_t *blob, size_t blob_len,
                             const char *arg0, const char *arg1,
                             uint32_t output_count, char **json_out) {
    clear_error();
    try {
        if (!arg0 || !arg1 || !json_out) throw std::invalid_argument("Null argument");
        auto g = decode_integer_cpp(blob, blob_len, output_count);
        auto vals = eval_symbolic_cpp(g, arg0, arg1);
        *json_out = dup_string(json(vals).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_source_assignments(const uint8_t *blob, size_t blob_len,
                                  const char *arg0, const char *arg1,
                                  const char *output_names_json,
                                  char **json_out) {
    clear_error();
    try {
        if (!arg0 || !arg1 || !output_names_json || !json_out)
            throw std::invalid_argument("Null argument");
        auto names = json::parse(output_names_json).get<std::vector<std::string>>();
        auto g = decode_integer_cpp(blob, blob_len, static_cast<uint32_t>(names.size()));
        json stmts = json::array();
        if (g.references == 0) {
            auto vals = eval_symbolic_cpp(g, arg0, arg1);
            for (size_t i = 0; i < names.size(); ++i)
                stmts.push_back(json::array({names[i], vals[i]}));
        } else {
            std::unordered_set<uint32_t> referenced;
            for (const auto &t : g.terms)
                for (const auto &u : t.operands)
                    if (u.shared()) referenced.insert(u.producer);
            for (const auto &u : g.outputs)
                if (u.shared()) referenced.insert(u.producer);
            std::unordered_map<uint32_t, std::string> export_name;
            for (size_t i = 0; i < names.size(); ++i)
                export_name.emplace(g.outputs[i].producer, names[i]);
            std::unordered_map<uint32_t, std::string> values;
            for (const auto &t : g.terms) {
                std::string val;
                if (t.opcode == OP_ARG0) val = arg0;
                else if (t.opcode == OP_ARG1) val = arg1;
                else if (t.opcode == OP_CONST) val = std::to_string(t.value);
                else {
                    val = "(" + values.at(t.operands[0].producer) + " " +
                          op_sign(t.opcode) + " " + values.at(t.operands[1].producer) + ")";
                }
                if (referenced.count(t.offset)) {
                    auto it = export_name.find(t.offset);
                    std::string local = (it != export_name.end())
                                            ? it->second
                                            : ("_shared_" + std::to_string(t.offset));
                    stmts.push_back(json::array({local, val}));
                    val = std::move(local);
                }
                values[t.offset] = std::move(val);
            }
            for (size_t i = 0; i < names.size(); ++i) {
                const auto &val = values.at(g.outputs[i].producer);
                if (names[i] != val)
                    stmts.push_back(json::array({names[i], val}));
            }
        }
        *json_out = dup_string(stmts.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_iter_candidates(const char *contract_json,
                               const char *program_json,
                               char **json_out) {
    clear_error();
    try {
        if (!contract_json || !program_json || !json_out)
            throw std::invalid_argument("Null argument");
        const auto contract = json::parse(contract_json);
        const auto program = json::parse(program_json);
        const std::string kind = kind_for_contract(contract);
        json out = json::array();
        if (kind.empty()) {
            *json_out = dup_string(out.dump());
            return 1;
        }
        Bytes blob;
        std::string src_hash;
        if (!parse_component_code(program, blob, src_hash))
            throw std::invalid_argument("Invalid integer component envelope");
        auto graph = decode_integer_cpp(blob.data(), blob.size(), outputs_for_kind(kind));
        std::unordered_map<uint32_t, const Instruction *> terms_by_offset;
        for (const auto &t : graph.terms)
            terms_by_offset[t.offset] = &t;
        std::map<SigKey, int> intern;
        auto keys = compute_signatures(graph, intern);
        std::unordered_map<int, int> freq;
        std::unordered_map<int, uint32_t> first;
        for (const auto &t : graph.terms) {
            if (is_binop(t.opcode)) {
                int k = keys.at(t.offset);
                freq[k]++;
                auto it = first.find(k);
                if (it == first.end() || t.offset < it->second)
                    first[k] = t.offset;
            }
        }
        std::vector<int> repeated;
        for (const auto &[k, n] : freq)
            if (n > 1) repeated.push_back(k);
        if (!repeated.empty()) {
            std::sort(repeated.begin(), repeated.end(),
                      [&](int a, int b) { return first.at(a) < first.at(b); });
            std::vector<std::pair<std::string, std::unordered_set<int>>> proposals;
            for (int k : repeated)
                proposals.push_back({"Share operation at byte " + std::to_string(first.at(k)), {k}});
            if (repeated.size() > 1)
                proposals.push_back({"Share all repeated operations",
                                     std::unordered_set<int>(repeated.begin(), repeated.end())});
            std::map<std::string, std::string> layouts;
            for (const auto &[label, selected] : proposals) {
                auto code = serialize_shared(graph, terms_by_offset, keys, selected, blob.size());
                if (code.size() < blob.size())
                    layouts.emplace(std::string(reinterpret_cast<const char *>(code.data()), code.size()),
                                    label);
            }
            std::vector<std::pair<std::string, std::string>> sorted(layouts.begin(), layouts.end());
            std::sort(sorted.begin(), sorted.end(), [](const auto &a, const auto &b) {
                if (a.first.size() != b.first.size()) return a.first.size() < b.first.size();
                return a.second < b.second;
            });
            for (const auto &[code, label] : sorted) {
                out.push_back(json::array(
                    {label, json::array({src_hash, to_hex(reinterpret_cast<const uint8_t *>(code.data()),
                                                          code.size())})}));
            }
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_describe_program(const char *contract_json,
                                const char *program_json,
                                char **json_out) {
    clear_error();
    try {
        if (!contract_json || !program_json || !json_out)
            throw std::invalid_argument("Null argument");
        const auto contract = json::parse(contract_json);
        const std::string kind = kind_for_contract(contract);
        if (kind.empty()) {
            *json_out = dup_string("null");
            return 0;
        }
        Bytes blob;
        std::string src_hash;
        if (!parse_component_code(json::parse(program_json), blob, src_hash))
            throw std::invalid_argument("Invalid integer component envelope");
        auto graph = decode_integer_cpp(blob.data(), blob.size(), outputs_for_kind(kind));
        uint32_t divs = 0;
        for (const auto &t : graph.terms)
            if (t.opcode == OP_DIV) ++divs;
        json out = {
            {"code_bytes", blob.size()},
            {"operations", graph.operations},
            {"references", graph.references},
            {"divisions", divs},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_check_math(const char *kind_c, const uint8_t *blob,
                          size_t blob_len, char **json_out) {
    clear_error();
    try {
        if (!kind_c || !json_out) throw std::invalid_argument("Null argument");
        const std::string kind(kind_c);
        auto graph = decode_integer_cpp(blob, blob_len, outputs_for_kind(kind));
        auto check_cases = [&](const std::vector<std::pair<int64_t, int64_t>> &cases) {
            for (const auto &[a, b] : cases) {
                auto got = eval_integer_cpp(graph, a, b);
                if (kind == "math") {
                    if (got.size() != 1 || got[0] != static_cast<__int128>(a) * b)
                        return false;
                } else {
                    // Exact ROUND_HALF_UP for (a * b) / 10000 with nonnegative integers:
                    // (a * b + 5000) / 10000
                    __int128 prod = static_cast<__int128>(a) * b;
                    __int128 tax = (prod + 5000) / 10000;
                    if (got.size() != 2 || got[0] != tax || got[1] != a + tax)
                        return false;
                }
            }
            return true;
        };
        std::vector<std::pair<int64_t, int64_t>> target, control;
        if (kind == "math") {
            for (int64_t a : {1, 3, 15, 713})
                for (int64_t b : {2, 4, 19})
                    target.emplace_back(a, b);
            control = {{0, 7}, {13, 0}, {1, 1}};
        } else {
            for (int64_t a : {3, 100, 1349, 63007})
                for (int64_t b : {250, 733, 1250, 8350})
                    target.emplace_back(a, b);
            control = {{0, 750}, {83, 0}, {1, 5000}, {3, 5000}, {100, 10000}, {65, 9999}};
        }
        json out = {{"target", check_cases(target)}, {"control", check_cases(control)}};
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_order_for_ports(const char *requested_json,
                               const char *bound_json,
                               const char *interfaces_json,
                               char **json_out) {
    clear_error();
    try {
        if (!requested_json || !bound_json || !interfaces_json || !json_out)
            throw std::invalid_argument("Null argument");
        auto requested = json::parse(requested_json).get<std::vector<std::string>>();
        auto bound_vec = json::parse(bound_json).get<std::vector<std::string>>();
        std::unordered_set<std::string> bound(bound_vec.begin(), bound_vec.end());
        auto ifaces_j = json::parse(interfaces_json);

        std::unordered_map<std::string, std::pair<std::vector<std::string>, std::vector<std::string>>> ifaces;
        std::unordered_map<std::string, std::vector<std::string>> producers;
        for (auto it = ifaces_j.begin(); it != ifaces_j.end(); ++it) {
            auto ins = it.value().at(0).get<std::vector<std::string>>();
            auto outs = it.value().at(1).get<std::vector<std::string>>();
            for (const auto &p : outs)
                producers[p].push_back(it.key());
            ifaces.emplace(it.key(), std::make_pair(std::move(ins), std::move(outs)));
        }

        std::vector<std::string> order;
        std::unordered_set<std::string> done, visiting;

        auto require = [&](auto &&self, const std::string &port) -> void {
            if (bound.count(port)) return;
            auto pit = producers.find(port);
            if (pit == producers.end() || pit->second.size() != 1)
                throw std::invalid_argument("No unique component for " + port);
            const std::string &root = pit->second[0];
            if (visiting.count(root))
                throw std::invalid_argument("Cyclic component dependency at " + port);
            if (done.count(root)) return;
            visiting.insert(root);
            const auto &[ins, outs] = ifaces.at(root);
            for (const auto &output : outs) {
                if (bound.count(output) || producers.at(output).size() != 1)
                    throw std::invalid_argument("Ambiguous component output: " + output);
            }
            for (const auto &src : ins)
                self(self, src);
            visiting.erase(root);
            done.insert(root);
            order.push_back(root);
        };

        for (const auto &port : requested)
            require(require, port);

        *json_out = dup_string(json(order).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_compile_actions(const char *answer, uint8_t **out, size_t *out_len) {
    clear_error();
    try {
        if (!answer || !out || !out_len) throw std::invalid_argument("Null argument");
        auto bytes = compile_actions_cpp(answer);
        *out = dup_bytes(bytes.data(), bytes.size());
        *out_len = bytes.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_compile_function(const char *kind, const char *answer,
                                uint8_t **out, size_t *out_len) {
    clear_error();
    try {
        if (!kind || !answer || !out || !out_len)
            throw std::invalid_argument("Null argument");
        std::string kind_s(kind);
        std::string fn_name;
        size_t expected_outputs = 0;
        if (kind_s == "math") {
            fn_name = "extend";
            expected_outputs = 1;
        } else if (kind_s == "economics") {
            fn_name = "levy";
            expected_outputs = 2;
        } else {
            throw std::invalid_argument("Unknown goods function kind");
        }

        // Minimal exact tokenizer & recursive-descent parser for bounded integer Python functions.
        enum class TokKind { Ident, Int, Str, Op, LParen, RParen, Comma, Colon, Assign, Newline, End };
        struct Tok {
            TokKind kind;
            std::string text;
            uint64_t ival = 0;
        };

        auto is_id_start = [](unsigned char c) { return std::isalpha(c) || c == '_'; };
        auto is_id_cont = [](unsigned char c) { return std::isalnum(c) || c == '_'; };

        auto tokenize_line = [&](const std::string &line, std::vector<Tok> &toks) -> bool {
            size_t i = 0, n = line.size();
            while (i < n) {
                char c = line[i];
                if (c == ' ' || c == '\t' || c == '\r') { ++i; continue; }
                if (c == '#') break;
                if (c == '(') { toks.push_back({TokKind::LParen, "("}); ++i; continue; }
                if (c == ')') { toks.push_back({TokKind::RParen, ")"}); ++i; continue; }
                if (c == ',') { toks.push_back({TokKind::Comma, ","}); ++i; continue; }
                if (c == ':') { toks.push_back({TokKind::Colon, ":"}); ++i; continue; }
                if (c == '+' || c == '-' || c == '*' || c == '<') {
                    if (i + 1 < n && (line[i + 1] == '=' || (c == '*' && line[i + 1] == '*')))
                        return false;
                    toks.push_back({TokKind::Op, std::string(1, c)});
                    ++i; continue;
                }
                if (c == '/') {
                    if (i + 1 < n && line[i + 1] == '/') {
                        if (i + 2 < n && line[i + 2] == '=') return false;
                        toks.push_back({TokKind::Op, "//"});
                        i += 2; continue;
                    }
                    return false;
                }
                if (c == '=') {
                    if (i + 1 < n && line[i + 1] == '=') return false;
                    toks.push_back({TokKind::Assign, "="});
                    ++i; continue;
                }
                if (c == '"' || c == '\'') {
                    char q = c;
                    bool triple = (i + 2 < n && line[i + 1] == q && line[i + 2] == q);
                    size_t start = i;
                    i += triple ? 3 : 1;
                    bool closed = false;
                    while (i < n) {
                        if (line[i] == '\\' && !triple) { i += 2; continue; }
                        if (triple) {
                            if (i + 2 < n && line[i] == q && line[i + 1] == q && line[i + 2] == q) {
                                i += 3; closed = true; break;
                            }
                            ++i;
                        } else {
                            if (line[i] == q) { ++i; closed = true; break; }
                            ++i;
                        }
                    }
                    if (!closed) return false;
                    toks.push_back({TokKind::Str, line.substr(start, i - start)});
                    continue;
                }
                if (std::isdigit(static_cast<unsigned char>(c))) {
                    size_t start = i;
                    while (i < n && std::isdigit(static_cast<unsigned char>(line[i]))) ++i;
                    if (i < n && (line[i] == '.' || std::isalpha(static_cast<unsigned char>(line[i])) || line[i] == '_'))
                        return false;
                    std::string s = line.substr(start, i - start);
                    uint64_t val = 0;
                    for (char d : s) {
                        val = val * 10 + static_cast<uint64_t>(d - '0');
                        if (val > 65536) { val = 65536; break; }
                    }
                    toks.push_back({TokKind::Int, s, val});
                    continue;
                }
                if (is_id_start(static_cast<unsigned char>(c))) {
                    size_t start = i;
                    while (i < n && is_id_cont(static_cast<unsigned char>(line[i]))) ++i;
                    toks.push_back({TokKind::Ident, line.substr(start, i - start)});
                    continue;
                }
                return false;
            }
            return true;
        };

        // Extract candidate code blocks (fenced ```python...```, standalone def, or bare def blocks).
        std::string ans(answer);
        std::vector<std::string> blocks;
        {
            size_t pos = 0;
            while (pos < ans.size()) {
                size_t open = ans.find("```", pos);
                if (open == std::string::npos) break;
                size_t nl = ans.find('\n', open + 3);
                if (nl == std::string::npos) break;
                std::string lang = ans.substr(open + 3, nl - (open + 3));
                while (!lang.empty() && (lang.back() == ' ' || lang.back() == '\t' || lang.back() == '\r'))
                    lang.pop_back();
                std::string lang_low = lang;
                for (char &c : lang_low) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
                size_t close = ans.find("```", nl + 1);
                if (close == std::string::npos) break;
                if (lang_low.empty() || lang_low == "python" || lang_low == "py")
                    blocks.push_back(ans.substr(nl + 1, close - (nl + 1)));
                pos = close + 3;
            }
        }
        if (blocks.empty()) {
            size_t first_non_ws = ans.find_first_not_of(" \t\r\n");
            if (first_non_ws != std::string::npos && ans.compare(first_non_ws, 4, "def ") == 0) {
                blocks.push_back(ans.substr(first_non_ws));
            } else {
                // Scan bare def blocks at start of line
                std::istringstream iss(ans);
                std::string line, cur;
                bool in_def = false;
                while (std::getline(iss, line)) {
                    if (!line.empty() && line.back() == '\r') line.pop_back();
                    if (line.rfind("def ", 0) == 0) {
                        if (in_def) blocks.push_back(cur);
                        cur = line + "\n";
                        in_def = true;
                    } else if (in_def) {
                        if (line.empty() || line[0] == ' ' || line[0] == '\t') {
                            cur += line + "\n";
                        } else {
                            blocks.push_back(cur);
                            cur.clear();
                            in_def = false;
                        }
                    }
                }
                if (in_def) blocks.push_back(cur);
            }
        }

        // Split blocks into top-level `def <name>(...):` function definitions.
        struct FuncDef {
            std::string name;
            std::string header;
            std::vector<std::string> body_lines;
            bool has_decorator = false;
        };
        std::vector<FuncDef> matched_funcs;

        for (const auto &block : blocks) {
            std::vector<std::string> lines;
            {
                std::istringstream iss(block);
                std::string l;
                while (std::getline(iss, l)) {
                    if (!l.empty() && l.back() == '\r') l.pop_back();
                    lines.push_back(l);
                }
            }
            bool prev_decorator = false;
            size_t i = 0;
            while (i < lines.size()) {
                const std::string &l = lines[i];
                if (l.empty() || l.find_first_not_of(" \t") == std::string::npos) { ++i; continue; }
                if (l[0] == '@') { prev_decorator = true; ++i; continue; }
                if (l.rfind("def ", 0) == 0) {
                    size_t p = 4;
                    while (p < l.size() && l[p] == ' ') ++p;
                    size_t ns = p;
                    while (p < l.size() && is_id_cont(static_cast<unsigned char>(l[p]))) ++p;
                    std::string name = l.substr(ns, p - ns);
                    FuncDef fd;
                    fd.name = name;
                    fd.header = l;
                    fd.has_decorator = prev_decorator;
                    prev_decorator = false;
                    ++i;
                    while (i < lines.size()) {
                        const std::string &bl = lines[i];
                        if (bl.empty() || bl.find_first_not_of(" \t") == std::string::npos) {
                            ++i; continue;
                        }
                        if (bl[0] == ' ' || bl[0] == '\t') {
                            fd.body_lines.push_back(bl);
                            ++i;
                        } else {
                            break;
                        }
                    }
                    if (name == fn_name)
                        matched_funcs.push_back(std::move(fd));
                    continue;
                }
                prev_decorator = false;
                ++i;
            }
        }

        if (matched_funcs.size() != 1)
            throw std::invalid_argument("A single teacher function named " + fn_name + " is needed");

        const auto &fn = matched_funcs[0];
        // Parse header: `def <name>(arg0, arg1):` (with optional single-line body after `:`)
        size_t lp = fn.header.find('(');
        size_t rp = fn.header.find(')', lp == std::string::npos ? 0 : lp);
        size_t colon = fn.header.find(':', rp == std::string::npos ? 0 : rp);
        if (lp == std::string::npos || rp == std::string::npos || colon == std::string::npos)
            throw std::invalid_argument("The function must take two required positional arguments");
        std::vector<std::string> body_lines = fn.body_lines;
        if (colon + 1 < fn.header.size()) {
            std::string inline_suite = fn.header.substr(colon + 1);
            size_t ipos = inline_suite.find_first_not_of(" \t");
            if (ipos != std::string::npos && inline_suite[ipos] != '#') {
                if (!body_lines.empty())
                    throw std::invalid_argument("The function must take two required positional arguments");
                body_lines.push_back("    " + inline_suite.substr(ipos));
            }
        }
        if (fn.has_decorator || body_lines.empty() || body_lines.size() > 20)
            throw std::invalid_argument("The function must take two required positional arguments");
        std::string after_rp = fn.header.substr(rp + 1, colon - (rp + 1));
        if (after_rp.find_first_not_of(" \t") != std::string::npos)
            throw std::invalid_argument("The function must take two required positional arguments");
        std::string params_str = fn.header.substr(lp + 1, rp - lp - 1);
        std::vector<std::string> params;
        {
            std::istringstream pss(params_str);
            std::string part;
            while (std::getline(pss, part, ',')) {
                size_t a = part.find_first_not_of(" \t");
                if (a == std::string::npos)
                    throw std::invalid_argument("The function must take two required positional arguments");
                size_t b = part.find_last_not_of(" \t");
                std::string id = part.substr(a, b - a + 1);
                if (id.empty() || !is_id_start(static_cast<unsigned char>(id[0])))
                    throw std::invalid_argument("The function must take two required positional arguments");
                for (char ch : id)
                    if (!is_id_cont(static_cast<unsigned char>(ch)))
                        throw std::invalid_argument("The function must take two required positional arguments");
                params.push_back(id);
            }
        }
        if (params.size() != 2 || params[0] == params[1])
            throw std::invalid_argument("The function must take two required positional arguments");

        // Build statement list from body lines (handling indented blocks like `if ...:\n    raise ...` and multi-line docstrings).
        struct Stmt {
            size_t indent;
            std::string text;
        };
        std::vector<Stmt> stmts;
        size_t body_indent = std::string::npos;
        bool in_triple = false;
        char triple_q = 0;
        for (const auto &raw_line : body_lines) {
            size_t ind = 0;
            while (ind < raw_line.size() && (raw_line[ind] == ' ' || raw_line[ind] == '\t'))
                ind += (raw_line[ind] == '\t') ? 4 : 1;
            std::string trimmed = raw_line.substr(raw_line.find_first_not_of(" \t"));
            if (in_triple) {
                std::string q3(3, triple_q);
                if (trimmed.find(q3) != std::string::npos)
                    in_triple = false;
                continue;
            }
            if (trimmed.empty() || trimmed[0] == '#') continue;
            if (body_indent == std::string::npos) body_indent = ind;
            if ((trimmed.rfind("\"\"\"", 0) == 0 || trimmed.rfind("'''", 0) == 0) && ind == body_indent) {
                char q = trimmed[0];
                std::string q3(3, q);
                if (trimmed.find(q3, 3) == std::string::npos) {
                    in_triple = true;
                    triple_q = q;
                }
                stmts.push_back({ind, "\"doc\""});
                continue;
            }
            stmts.push_back({ind, trimmed});
        }
        if (stmts.empty() || stmts.size() > 20)
            throw std::invalid_argument("The function must take two required positional arguments");

        std::unordered_map<std::string, std::vector<uint8_t>> env;
        env[params[0]] = {OP_ARG0};
        env[params[1]] = {OP_ARG1};
        std::unordered_set<std::string> bound = {params[0], params[1]};

        // Arithmetic expression recursive-descent encoder matching Python precedence:
        // expr := term (('+'|'-') term)*
        // term := atom (('*'|'//') atom)*
        // atom := Ident | Int | '(' expr ')'
        auto encode_expr_tokens = [&](const std::vector<Tok> &toks, size_t &pos) -> std::vector<uint8_t> {
            auto parse_expr = [&](auto &&self_expr) -> std::vector<uint8_t> {
                auto parse_atom = [&]() -> std::vector<uint8_t> {
                    if (pos >= toks.size())
                        throw std::invalid_argument("Outside the bounded two-argument integer language");
                    const Tok &t = toks[pos];
                    if (t.kind == TokKind::Ident) {
                        auto it = env.find(t.text);
                        if (it == env.end())
                            throw std::invalid_argument("Outside the bounded two-argument integer language");
                        ++pos;
                        if (pos < toks.size() && toks[pos].kind == TokKind::LParen)
                            throw std::invalid_argument("Outside the bounded two-argument integer language");
                        return it->second;
                    }
                    if (t.kind == TokKind::Int) {
                        if (t.ival > 65535)
                            throw std::invalid_argument("Outside the bounded two-argument integer language");
                        ++pos;
                        return {OP_CONST, static_cast<uint8_t>((t.ival >> 8) & 0xFF),
                                static_cast<uint8_t>(t.ival & 0xFF)};
                    }
                    if (t.kind == TokKind::LParen) {
                        ++pos;
                        auto inner = self_expr(self_expr);
                        if (pos >= toks.size() || toks[pos].kind != TokKind::RParen)
                            throw std::invalid_argument("Outside the bounded two-argument integer language");
                        ++pos;
                        return inner;
                    }
                    throw std::invalid_argument("Outside the bounded two-argument integer language");
                };
                auto parse_term = [&]() -> std::vector<uint8_t> {
                    auto left = parse_atom();
                    while (pos < toks.size() && toks[pos].kind == TokKind::Op &&
                           (toks[pos].text == "*" || toks[pos].text == "//")) {
                        uint8_t op = (toks[pos].text == "*") ? OP_MUL : OP_DIV;
                        ++pos;
                        auto right = parse_atom();
                        if (op == OP_DIV) {
                            if (right.size() != 3 || right[0] != OP_CONST ||
                                ((static_cast<uint32_t>(right[1]) << 8) | right[2]) == 0)
                                throw std::invalid_argument("Division needs a positive literal denominator");
                        }
                        if (left.size() + right.size() > 120)
                            throw std::invalid_argument("Arithmetic expression exceeds the study bound");
                        std::vector<uint8_t> node;
                        node.reserve(1 + left.size() + right.size());
                        node.push_back(op);
                        node.insert(node.end(), left.begin(), left.end());
                        node.insert(node.end(), right.begin(), right.end());
                        left = std::move(node);
                    }
                    return left;
                };
                auto left = parse_term();
                while (pos < toks.size() && toks[pos].kind == TokKind::Op &&
                       (toks[pos].text == "+" || toks[pos].text == "-")) {
                    uint8_t op = (toks[pos].text == "+") ? OP_ADD : OP_SUB;
                    ++pos;
                    auto right = parse_term();
                    if (left.size() + right.size() > 120)
                        throw std::invalid_argument("Arithmetic expression exceeds the study bound");
                    std::vector<uint8_t> node;
                    node.reserve(1 + left.size() + right.size());
                    node.push_back(op);
                    node.insert(node.end(), left.begin(), left.end());
                    node.insert(node.end(), right.begin(), right.end());
                    left = std::move(node);
                }
                return left;
            };
            return parse_expr(parse_expr);
        };

        // Check inert guard: disjunction (`or`) of `not isinstance(x, int)` or `x < 0` for x in bound.
        auto check_inert_guard = [&](const std::string &cond_str) -> bool {
            std::vector<Tok> toks;
            if (!tokenize_line(cond_str, toks) || toks.empty()) return false;
            size_t pos = 0;
            auto parse_clause = [&]() -> bool {
                // Allow optional outer parens
                int parens = 0;
                while (pos < toks.size() && toks[pos].kind == TokKind::LParen) { ++parens; ++pos; }
                bool ok = false;
                if (pos + 6 < toks.size() &&
                    toks[pos].kind == TokKind::Ident && toks[pos].text == "not" &&
                    toks[pos + 1].kind == TokKind::Ident && toks[pos + 1].text == "isinstance" &&
                    toks[pos + 2].kind == TokKind::LParen &&
                    toks[pos + 3].kind == TokKind::Ident && bound.count(toks[pos + 3].text) &&
                    toks[pos + 4].kind == TokKind::Comma &&
                    toks[pos + 5].kind == TokKind::Ident && toks[pos + 5].text == "int" &&
                    toks[pos + 6].kind == TokKind::RParen) {
                    pos += 7;
                    ok = true;
                } else if (pos + 2 < toks.size() &&
                           toks[pos].kind == TokKind::Ident && bound.count(toks[pos].text) &&
                           toks[pos + 1].kind == TokKind::Op && toks[pos + 1].text == "<" &&
                           toks[pos + 2].kind == TokKind::Int && toks[pos + 2].ival == 0) {
                    pos += 3;
                    ok = true;
                }
                while (parens > 0) {
                    if (pos >= toks.size() || toks[pos].kind != TokKind::RParen) return false;
                    ++pos; --parens;
                }
                return ok;
            };
            if (!parse_clause()) return false;
            while (pos < toks.size()) {
                if (toks[pos].kind != TokKind::Ident || toks[pos].text != "or") return false;
                ++pos;
                if (!parse_clause()) return false;
            }
            return true;
        };

        // Walk statements; final statement must be `return ...`
        std::vector<uint8_t> final_code;
        bool saw_return = false;
        size_t si = 0;
        while (si < stmts.size()) {
            if (saw_return)
                throw std::invalid_argument("Missing final result");
            if (stmts[si].indent != body_indent)
                throw std::invalid_argument("Only integer assignments and a final return can enter a component");
            const std::string &st = stmts[si].text;

            // Docstring / string literal statement
            if ((st.front() == '"' || st.front() == '\'') && st.size() >= 2) {
                std::vector<Tok> toks;
                if (tokenize_line(st, toks) && toks.size() == 1 && toks[0].kind == TokKind::Str) {
                    ++si;
                    continue;
                }
            }

            // Inert `if <guard>: raise ...`
            if (st.rfind("if ", 0) == 0 || st.rfind("if(", 0) == 0) {
                size_t col = st.find(':');
                if (col == std::string::npos)
                    throw std::invalid_argument("Only integer assignments and a final return can enter a component");
                std::string cond = st.substr(2, col - 2);
                std::string rest = st.substr(col + 1);
                size_t rpos = rest.find_first_not_of(" \t");
                std::string raise_stmt;
                if (rpos != std::string::npos) {
                    raise_stmt = rest.substr(rpos);
                    ++si;
                } else {
                    if (si + 1 >= stmts.size() || stmts[si + 1].indent <= body_indent)
                        throw std::invalid_argument("Only integer assignments and a final return can enter a component");
                    raise_stmt = stmts[si + 1].text;
                    if (si + 2 < stmts.size() && stmts[si + 2].indent > body_indent)
                        throw std::invalid_argument("Only integer assignments and a final return can enter a component");
                    si += 2;
                }
                if (si < stmts.size() && (stmts[si].text.rfind("else", 0) == 0 || stmts[si].text.rfind("elif", 0) == 0))
                    throw std::invalid_argument("Only integer assignments and a final return can enter a component");
                if ((raise_stmt != "raise" && raise_stmt.rfind("raise ", 0) != 0) || !check_inert_guard(cond))
                    throw std::invalid_argument("Only integer assignments and a final return can enter a component");
                continue;
            }

            // Final `return ...`
            if (st.rfind("return ", 0) == 0 || st.rfind("return(", 0) == 0) {
                if (si + 1 != stmts.size())
                    throw std::invalid_argument("Missing final result");
                std::string exprs_str = st.substr(6);
                std::vector<Tok> toks;
                if (!tokenize_line(exprs_str, toks) || toks.empty())
                    throw std::invalid_argument("Outside the bounded two-argument integer language");
                // Strip a single pair of outer tuple parens if they wrap a top-level comma.
                if (toks.front().kind == TokKind::LParen && toks.back().kind == TokKind::RParen) {
                    int depth = 0;
                    bool wraps_whole = true;
                    bool has_top_comma = false;
                    for (size_t k = 0; k + 1 < toks.size(); ++k) {
                        if (toks[k].kind == TokKind::LParen) ++depth;
                        else if (toks[k].kind == TokKind::RParen) --depth;
                        if (depth == 0) { wraps_whole = false; break; }
                        if (depth == 1 && toks[k].kind == TokKind::Comma) has_top_comma = true;
                    }
                    if (wraps_whole && has_top_comma) {
                        toks.erase(toks.begin());
                        toks.pop_back();
                    }
                }
                std::vector<std::vector<uint8_t>> encoded_exprs;
                size_t pos = 0;
                while (pos < toks.size()) {
                    encoded_exprs.push_back(encode_expr_tokens(toks, pos));
                    if (pos < toks.size()) {
                        if (toks[pos].kind != TokKind::Comma)
                            throw std::invalid_argument("Outside the bounded two-argument integer language");
                        ++pos;
                        if (pos == toks.size()) break; // trailing comma in tuple
                    }
                }
                if (encoded_exprs.size() != expected_outputs)
                    throw std::invalid_argument("Teacher result count differs from the typed interface");
                for (const auto &e : encoded_exprs)
                    final_code.insert(final_code.end(), e.begin(), e.end());
                saw_return = true;
                ++si;
                continue;
            }

            // Assignment: `name = expr`
            std::vector<Tok> toks;
            if (!tokenize_line(st, toks))
                throw std::invalid_argument("Outside the bounded two-argument integer language");
            if (toks.size() >= 3 && toks[0].kind == TokKind::Ident && toks[1].kind == TokKind::Assign) {
                if (bound.count(toks[0].text))
                    throw std::invalid_argument("The input names cannot be reassigned");
                size_t pos = 2;
                auto val = encode_expr_tokens(toks, pos);
                if (pos != toks.size())
                    throw std::invalid_argument("Outside the bounded two-argument integer language");
                env[toks[0].text] = std::move(val);
                ++si;
                continue;
            }
            throw std::invalid_argument("Only integer assignments and a final return can enter a component");
        }

        if (!saw_return)
            throw std::invalid_argument("Missing final result");

        *out = dup_bytes(final_code.data(), final_code.size());
        *out_len = final_code.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_extract_actions(const char *answer, uint8_t **out, size_t *out_len) {
    clear_error();
    try {
        if (!answer || !out || !out_len) throw std::invalid_argument("Null argument");
        std::string text;
        for (const char *p = answer; *p; ++p)
            if (*p != '*' && *p != '`') text.push_back(*p);
        static const std::regex step_re(R"(^[ \t]*\d+[.)][ \t]+([^\n]+))");
        static const std::regex r_read(R"(^(?:read|collect|get|retrieve|capture)\b)");
        static const std::regex r_fields(R"(\b(?:fields|arguments|args|input)\b)");
        static const std::regex r_exact(R"(\b(?:exact|correct|expected|matches)\b)");
        static const std::regex r_count(R"(\b(?:count|number|arity|length)\b)");
        static const std::regex r_parse(R"(^(?:parse|convert|validate and parse)\b)");
        static const std::regex r_nonneg(R"(non[ -]?negative|reject.{0,40}negative|zero or greater)");
        static const std::regex r_reject(R"(^(?:reject|check|validate|ensure)\b)");
        static const std::regex r_apply(R"(^(?:invoke|call|run|execute|apply|perform)\b)");
        static const std::regex r_calc(R"(calculat|comput|function)");
        static const std::regex r_emit(R"(^(?:display|print|emit|output|report)\b)");

        std::vector<std::string> steps;
        std::istringstream lines(text);
        std::string line;
        while (std::getline(lines, line)) {
            std::smatch m;
            if (std::regex_search(line, m, step_re))
                steps.push_back(m[1].str());
        }
        if (steps.empty())
            throw std::invalid_argument("No numbered procedure");
        std::vector<std::string> actions;
        for (const auto &step : steps) {
            std::string low = step;
            for (char &c : low) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
            if (std::regex_search(low, r_read) && std::regex_search(low, r_fields)) {
                actions.push_back("ARGS");
            } else if (std::regex_search(low, r_exact) && std::regex_search(low, r_count)) {
                actions.push_back("ARITY");
            } else if (std::regex_search(low, r_parse) && low.find("integer") != std::string::npos) {
                actions.push_back("PARSE");
                if (std::regex_search(low, r_nonneg))
                    actions.push_back("NATURAL");
            } else if (std::regex_search(low, r_reject) && low.find("negative") != std::string::npos) {
                actions.push_back("NATURAL");
            } else if (std::regex_search(low, r_apply) && std::regex_search(low, r_calc)) {
                actions.push_back("APPLY");
            } else if (std::regex_search(low, r_emit) && low.find("order") != std::string::npos &&
                       (low.find("label") != std::string::npos || low.find("named") != std::string::npos)) {
                actions.push_back("LABEL");
            } else {
                throw std::invalid_argument("A numbered teacher step was outside the CLI instruction language");
            }
            if (std::find(actions.begin(), actions.end(), "LABEL") != actions.end())
                break;
        }
        std::string joined;
        for (size_t i = 0; i < actions.size(); ++i) {
            if (i) joined += ' ';
            joined += actions[i];
        }
        auto bytes = compile_actions_cpp(joined);
        *out = dup_bytes(bytes.data(), bytes.size());
        *out_len = bytes.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_action_names(const uint8_t *blob, size_t blob_len, char **json_out) {
    clear_error();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        auto names = action_names_cpp(blob, blob_len);
        *json_out = dup_string(json(names).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_goods_cli_lines(const uint8_t *blob, size_t blob_len, char **json_out) {
    clear_error();
    try {
        if (!json_out) throw std::invalid_argument("Null output pointer");
        auto names = action_names_cpp(blob, blob_len);
        static const std::unordered_map<std::string, std::vector<std::string>> table = {
            {"ARGS", {"tokens = sys.argv[1:]"}},
            {"ARITY", {"if len(tokens) != len(fields):", "    sys.exit('usage: ' + ' '.join(fields))"}},
            {"PARSE", {
                "if any(not text.isascii() or not (text[1:] if text.startswith('-') else text).isdecimal() for text in tokens):",
                "    sys.exit('expected unsigned decimal integers')",
                "values = tuple(map(int, tokens))"
            }},
            {"NATURAL", {"if any(value < 0 for value in values):", "    sys.exit('expected nonnegative values')"}},
            {"APPLY", {"outputs = calculate(*values)"}},
            {"LABEL", {
                "if len(labels) != len(outputs):",
                "    sys.exit('result count mismatch')",
                "for label, value in zip(labels, outputs):",
                "    print(f'{label}={value}')"
            }},
        };
        json out = json::array();
        for (const auto &n : names)
            for (const auto &line : table.at(n))
                out.push_back(line);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
