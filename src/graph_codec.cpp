#include "anpm/graph_codec.h"
#include "store_internal.hpp"

#include <cstring>
#include <iomanip>
#include <sstream>
#include <unordered_map>

namespace anpm::store_detail {
namespace {

struct OpSig {
    const char *name;
    std::vector<const char *> inputs;
    const char *output;
};

struct DialectTable {
    const char *schema;
    uint8_t tag;
    std::vector<OpSig> ops;
};

const std::vector<DialectTable> &dialects() {
    static const std::vector<DialectTable> tables = {
        {
            "anpm.expression-dag.v1",
            0,
            {
                {"base", {}, "number"},
                {"rate", {}, "number"},
                {"1", {}, "number"},
                {"100", {}, "number"},
                {"add", {"number", "number"}, "number"},
                {"subtract", {"number", "number"}, "number"},
                {"multiply", {"number", "number"}, "number"},
                {"divide", {"number", "number"}, "number"},
                {"parameter", {}, "number"},
                {"whole", {}, "number"},
                {"per_unit", {}, "number"},
                {"share", {}, "number"},
            },
        },
        {
            "anpm.grounded-dag.v1",
            128,
            {
                {"bag_count", {}, "Count"},
                {"retail_quote", {}, "Quote"},
                {"unit_price", {"Quote"}, "Price"},
                {"multiply_price", {"Price", "Count"}, "Subtotal"},
                {"quote_receipt", {"Quote", "Count", "Subtotal"}, "Receipt"},
                {"source_png", {}, "Image"},
                {"read_ocr", {"Image"}, "OCR lines"},
                {"oven_readout", {"OCR lines"}, "Display pair"},
                {"equivalent_scales", {"Display pair"}, "Oven report"},
                {"source_celsius", {}, "Celsius"},
                {"scale_nine_fifths", {"Celsius"}, "Fahrenheit difference"},
                {"plus_32", {"Fahrenheit difference"}, "Fahrenheit"},
                {"worked_conversion", {"Celsius", "Fahrenheit"}, "Conversion"},
                {"sketch_tabs", {"OCR lines"}, "Tab specification"},
                {"render_tabs", {"Tab specification"}, "Tabbed page"},
                {"reference_instant", {}, "Instant"},
                {"request_zone", {}, "Zone"},
                {"local_date", {"Instant", "Zone"}, "Local date"},
                {"add_one_day", {"Local date"}, "Requested date"},
                {"weekday", {"Requested date"}, "Weekday"},
                {"svg_ticket", {"Zone", "Weekday"}, "Ticket"},
                {"tuner_readouts", {"OCR lines"}, "Tuner pair"},
                {"first_operand", {"Tuner pair"}, "Frequency"},
                {"second_operand", {"Tuner pair"}, "Frequency"},
                {"subtract_mhz", {"Frequency", "Frequency"}, "Difference"},
                {"render_logger", {"Tuner pair", "Difference"}, "Radio script"},
                {"source_fahrenheit", {}, "Fahrenheit"},
                {"minus_32", {"Fahrenheit"}, "Fahrenheit difference"},
                {"scale_five_ninths", {"Fahrenheit difference"}, "Celsius"},
                {"worked_reverse_conversion", {"Fahrenheit", "Celsius"}, "Reverse conversion"},
                {"linear_coefficient", {}, "Integer"},
                {"constant_term", {}, "Integer"},
                {"integer_gcd", {"Integer", "Integer"}, "Integer"},
                {"exact_quotient", {"Integer", "Integer"}, "Integer"},
                {"factor_form", {"Integer", "Integer", "Integer"}, "Factor tuple"},
                {"choices_per_position", {}, "Count"},
                {"ordered_position_count", {}, "Count"},
                {"integer_power", {"Count", "Count"}, "Count"},
            },
        },
        {
            "anpm.clarification-dag.v1",
            64,
            {
                {"missing_percentage_inputs", {}, "Missing change inputs"},
                {"ask_change_inputs", {"Missing change inputs"}, "Clarification"},
                {"absent_oven_image", {}, "Missing oven image"},
                {"ask_oven_image", {"Missing oven image"}, "Clarification"},
                {"unreadable_oven_setting", {}, "Unreadable oven setting"},
                {"ask_legible_setting", {"Unreadable oven setting"}, "Clarification"},
                {"distinct_daily_increments", {}, "Unresolved event count"},
                {"ask_daily_event_count", {"Unresolved event count"}, "Clarification"},
            },
        },
    };
    return tables;
}

const DialectTable &by_schema(std::string_view schema) {
    for (const auto &d : dialects())
        if (schema == d.schema)
            return d;
    throw std::invalid_argument("Unknown graph schema");
}

const DialectTable &by_tag(uint8_t tag) {
    for (const auto &d : dialects())
        if (tag == d.tag)
            return d;
    throw std::invalid_argument("Unknown packed graph dialect");
}

uint32_t width_for(size_t count) {
    if (count >= 1 && count <= 256)
        return 1;
    if (count > 256 && count <= 65536)
        return 2;
    if (count > 65536 && count <= 0x100000000ULL)
        return 4;
    throw std::invalid_argument("Invalid graph size");
}

void write_uint_le(Bytes &dst, uint32_t val, uint32_t width) {
    for (uint32_t i = 0; i < width; ++i)
        dst.push_back(static_cast<uint8_t>((val >> (8 * i)) & 0xffu));
}

uint32_t read_uint_le(const uint8_t *src, uint32_t width) {
    uint32_t v = 0;
    for (uint32_t i = 0; i < width; ++i)
        v |= static_cast<uint32_t>(src[i]) << (8 * i);
    return v;
}

} // namespace

void layout_graph_cpp(const uint8_t *codes, size_t codes_len, const uint8_t *edges,
                      size_t edges_len, uint32_t &width, uint32_t &node_count,
                      uint32_t &edge_count) {
    if (!codes || codes_len == 0)
        throw std::invalid_argument("Missing graph header");
    const uint8_t tag = codes[0] & 192u;
    (void)by_tag(tag);
    width = codes[0] & 63u;
    if ((width != 1 && width != 2 && width != 4) || codes_len <= 1 + width ||
        (edges_len % width) != 0)
        throw std::invalid_argument("Invalid packed graph dimensions");
    node_count = static_cast<uint32_t>(codes_len - 1 - width);
    edge_count = static_cast<uint32_t>(edges_len / width);
}

std::pair<Bytes, Bytes> pack_graph_cpp(const json &graph, const json &program) {
    if (!graph.is_object() || !graph.contains("schema") || !graph["schema"].is_string() ||
        !graph.contains("nodes") || !graph["nodes"].is_array() || !graph.contains("output") ||
        !graph["output"].is_number_integer() || graph["output"].is_boolean() ||
        !program.is_array())
        throw std::invalid_argument("Invalid graph output or operation sequence");

    const std::string schema = graph["schema"].get<std::string>();
    const auto &dialect = by_schema(schema);
    const bool is_expr = (schema == "anpm.expression-dag.v1");

    std::unordered_map<std::string, uint8_t> indices;
    for (size_t i = 0; i < dialect.ops.size(); ++i)
        indices.emplace(dialect.ops[i].name, static_cast<uint8_t>(i));

    const auto &nodes = graph["nodes"];
    const int64_t output = graph["output"].get<int64_t>();
    if (output < 0 || static_cast<size_t>(output) >= nodes.size() ||
        program.size() != nodes.size())
        throw std::invalid_argument("Invalid graph output or operation sequence");

    for (size_t i = 0; i < nodes.size(); ++i) {
        if (!nodes[i].is_object() || !nodes[i].contains("op") || !nodes[i]["op"].is_string() ||
            !program[i].is_string() || program[i].get_ref<const std::string &>() !=
                                           nodes[i]["op"].get_ref<const std::string &>())
            throw std::invalid_argument("Invalid graph output or operation sequence");
    }

    const uint32_t width = width_for(nodes.size());
    Bytes codes;
    codes.reserve(1 + width + nodes.size());
    codes.push_back(static_cast<uint8_t>(width | dialect.tag));
    write_uint_le(codes, static_cast<uint32_t>(output), width);

    Bytes edges;
    std::vector<const char *> types;
    types.reserve(nodes.size());

    for (size_t index = 0; index < nodes.size(); ++index) {
        const auto &node = nodes[index];
        std::string name = node["op"].get<std::string>();
        if (is_expr && name == "constant") {
            if (node.size() != 3 || !node.contains("inputs") || !node.contains("value") ||
                !node["value"].is_string())
                throw std::invalid_argument("Unsupported expression literal");
            const std::string val = node["value"].get<std::string>();
            if (val != "1" && val != "100")
                throw std::invalid_argument("Unsupported expression literal");
            name = val;
        } else {
            if (node.size() != 2 || !node.contains("inputs") ||
                (is_expr && (name == "1" || name == "100")))
                throw std::invalid_argument("Unexpected node fields");
        }

        auto it = indices.find(name);
        if (it == indices.end())
            throw std::invalid_argument("Unsupported operation");
        const auto &sig = dialect.ops[it->second];

        const auto &refs = node["inputs"];
        if (!refs.is_array() || refs.size() != sig.inputs.size())
            throw std::invalid_argument("Incorrect number of operands");

        for (size_t j = 0; j < refs.size(); ++j) {
            if (!refs[j].is_number_integer() || refs[j].is_boolean())
                throw std::invalid_argument("Invalid operand reference or type");
            const int64_t ref = refs[j].get<int64_t>();
            if (ref < 0 || static_cast<size_t>(ref) >= index ||
                std::strcmp(types[static_cast<size_t>(ref)], sig.inputs[j]) != 0)
                throw std::invalid_argument("Invalid operand reference or type");
            write_uint_le(edges, static_cast<uint32_t>(ref), width);
        }
        types.push_back(sig.output);
        codes.push_back(it->second);
    }

    return {std::move(codes), std::move(edges)};
}

json unpack_graph_cpp(const uint8_t *codes, size_t codes_len, const uint8_t *edges,
                      size_t edges_len) {
    uint32_t width = 0, count = 0, edge_count = 0;
    layout_graph_cpp(codes, codes_len, edges, edges_len, width, count, edge_count);
    const auto &dialect = by_tag(codes[0] & 192u);
    const bool is_expr = (std::strcmp(dialect.schema, "anpm.expression-dag.v1") == 0);

    const uint32_t output = read_uint_le(codes + 1, width);
    if (output >= count)
        throw std::invalid_argument("Invalid graph output");

    json nodes = json::array();
    size_t cursor = 0;
    for (size_t i = 0; i < count; ++i) {
        const uint8_t opcode = codes[1 + width + i];
        if (opcode >= dialect.ops.size())
            throw std::invalid_argument("Unknown opcode");
        const auto &sig = dialect.ops[opcode];
        const size_t need = sig.inputs.size() * width;
        if (cursor + need > edges_len)
            throw std::invalid_argument("Truncated operands");
        json refs = json::array();
        for (size_t j = 0; j < sig.inputs.size(); ++j) {
            refs.push_back(read_uint_le(edges + cursor + j * width, width));
        }
        cursor += need;
        json node;
        if (is_expr && (std::strcmp(sig.name, "1") == 0 || std::strcmp(sig.name, "100") == 0)) {
            node["op"] = "constant";
            node["inputs"] = std::move(refs);
            node["value"] = sig.name;
        } else {
            node["op"] = sig.name;
            node["inputs"] = std::move(refs);
        }
        nodes.push_back(std::move(node));
    }
    if (cursor != edges_len)
        throw std::invalid_argument("Surplus operand bytes");

    return json{{"schema", dialect.schema}, {"output", output}, {"nodes", std::move(nodes)}};
}

json read_v1_graph_cpp(const uint8_t *codes, size_t codes_len, const uint8_t *edges,
                       size_t edges_len) {
    if (!codes || codes_len < 4)
        throw std::invalid_argument("Truncated v1 graph");
    const auto &expr = by_schema("anpm.expression-dag.v1");
    const uint32_t output = read_u32le(codes);
    json nodes = json::array();
    size_t cursor = 0;
    for (size_t i = 4; i < codes_len; ++i) {
        const uint8_t code = codes[i];
        if (code >= expr.ops.size())
            throw std::invalid_argument("Unknown v1 opcode");
        const char *name = expr.ops[code].name;
        json node = {{"op", name}, {"inputs", json::array()}};
        if (code == 2 || code == 3) {
            node["op"] = "constant";
            node["value"] = name;
        }
        if (code >= 4 && code < 8) {
            if (cursor + 8 > edges_len)
                throw std::invalid_argument("Truncated v1 operands");
            node["inputs"] = json::array({read_u32le(edges + cursor),
                                          read_u32le(edges + cursor + 4)});
            cursor += 8;
        }
        nodes.push_back(std::move(node));
    }
    if (cursor != edges_len)
        throw std::invalid_argument("Unused v1 operand data");
    return json{{"schema", "anpm.expression-dag.v1"}, {"output", output}, {"nodes", std::move(nodes)}};
}

} // namespace anpm::store_detail

using namespace anpm::store_detail;

extern "C" {

int anpm_graph_pack(const char *graph_json, const char *program_json,
                    uint8_t **codes_out, size_t *codes_len,
                    uint8_t **edges_out, size_t *edges_len) {
    clear_error();
    try {
        if (!graph_json || !program_json || !codes_out || !codes_len || !edges_out || !edges_len)
            throw std::invalid_argument("Null argument to anpm_graph_pack");
        auto [codes, edges] = pack_graph_cpp(json::parse(graph_json), json::parse(program_json));
        *codes_out = dup_bytes(codes.data(), codes.size());
        *codes_len = codes.size();
        *edges_out = dup_bytes(edges.data(), edges.size());
        *edges_len = edges.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_graph_unpack(const uint8_t *codes, size_t codes_len,
                      const uint8_t *edges, size_t edges_len,
                      char **graph_json_out) {
    clear_error();
    try {
        if (!graph_json_out)
            throw std::invalid_argument("Null output pointer");
        auto g = unpack_graph_cpp(codes, codes_len, edges, edges_len);
        *graph_json_out = dup_string(g.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_graph_read_v1(const uint8_t *codes, size_t codes_len,
                       const uint8_t *edges, size_t edges_len,
                       char **graph_json_out) {
    clear_error();
    try {
        if (!graph_json_out)
            throw std::invalid_argument("Null output pointer");
        auto g = read_v1_graph_cpp(codes, codes_len, edges, edges_len);
        *graph_json_out = dup_string(g.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_graph_layout(const uint8_t *codes, size_t codes_len,
                      const uint8_t *edges, size_t edges_len,
                      uint32_t *width_out, uint32_t *nodes_out,
                      uint32_t *edges_out) {
    clear_error();
    try {
        uint32_t w = 0, n = 0, e = 0;
        layout_graph_cpp(codes, codes_len, edges, edges_len, w, n, e);
        if (width_out) *width_out = w;
        if (nodes_out) *nodes_out = n;
        if (edges_out) *edges_out = e;
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_graph_node_encoding(const char *graph_json, uint32_t index, char **json_out) {
    clear_error();
    try {
        if (!graph_json || !json_out)
            throw std::invalid_argument("Null argument to anpm_graph_node_encoding");
        auto g = json::parse(graph_json);
        const auto &nodes = g.at("nodes");
        json prog = json::array();
        for (const auto &n : nodes)
            prog.push_back(n.at("op"));
        auto [codes, edges] = pack_graph_cpp(g, prog);
        uint32_t width = 0, count = 0, edge_count = 0;
        layout_graph_cpp(codes.data(), codes.size(), edges.data(), edges.size(), width, count, edge_count);
        if (index >= count)
            throw std::out_of_range("Node index out of range");
        size_t first_edges = 0;
        for (uint32_t i = 0; i < index; ++i)
            first_edges += nodes[i].at("inputs").size();
        const size_t first = width * first_edges;
        const size_t size = width * nodes[index].at("inputs").size();
        std::ostringstream hex_ss;
        hex_ss << std::hex << std::setfill('0');
        for (size_t i = 0; i < size; ++i) {
            if (i > 0) hex_ss << ' ';
            hex_ss << std::setw(2) << static_cast<unsigned>(edges[first + i]);
        }
        json out = {
            {"opcode", static_cast<unsigned>(codes[1 + width + index])},
            {"operand_width_bytes", width},
            {"edge_bytes_hex", hex_ss.str()},
            {"storage_bytes", 1 + size},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_graph_registry_json(const char *schema, char **json_out) {
    clear_error();
    try {
        if (!schema || !json_out)
            throw std::invalid_argument("Null argument");
        const auto &d = by_schema(schema);
        json arr = json::array();
        for (const auto &op : d.ops) {
            json ins = json::array();
            for (const char *t : op.inputs)
                ins.push_back(t);
            arr.push_back(json{{"name", op.name}, {"inputs", std::move(ins)}, {"output", op.output}});
        }
        *json_out = dup_string(arr.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
