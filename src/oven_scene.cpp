#include "scene_backend.hpp"
#include "grounded_internal.hpp"
#include "anpm/scene_qualification.h"

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <iomanip>
#include <map>
#include <set>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

namespace anpm::grounded_detail {

/* ==================== Oven Composition (moc_oven_composition.py) ==================== */

static bool match_oven_target_unit(std::string_view s, size_t pos, std::string &unit_out) {
    /* (?:degrees?\s+|°\s*)?(?:fahrenheit|celsius|[cf]) at exact end of string */
    auto ci_eq = [](std::string_view a, std::string_view b) {
        if (a.size() != b.size()) return false;
        for (size_t i = 0; i < a.size(); ++i)
            if (ascii_tolower_char(a[i]) != ascii_tolower_char(b[i])) return false;
        return true;
    };
    auto try_prefix = [&](std::string_view lit) {
        if (pos + lit.size() <= s.size() && ci_eq(s.substr(pos, lit.size()), lit)) {
            pos += lit.size();
            return true;
        }
        return false;
    };
    size_t saved = pos;
    if (try_prefix("degrees") || try_prefix("degree")) {
        size_t sp = pos;
        while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
        if (pos == sp) pos = saved;
    } else if (pos + 1 < s.size() && static_cast<unsigned char>(s[pos]) == 0xc2 &&
               static_cast<unsigned char>(s[pos + 1]) == 0xb0) {
        pos += 2;
        while (pos < s.size() && is_ascii_space(s[pos])) ++pos;
    }
    std::string_view rest = s.substr(pos);
    if (ci_eq(rest, "fahrenheit") || ci_eq(rest, "f")) {
        unit_out = "F";
        return true;
    }
    if (ci_eq(rest, "celsius") || ci_eq(rest, "c")) {
        unit_out = "C";
        return true;
    }
    return false;
}

std::optional<std::string> oven_bind_cpp(std::string_view prompt) {
    std::string text = rstrip_chars(collapse_ws(prompt), ".?!");
    text = replace_all(text, "\xe2\x80\x99", "'"); /* ’ -> ' */
    std::string low = ascii_lower(text);
    auto try_pfx = [&](size_t &pos, std::initializer_list<const char *> opts) {
        for (const char *o : opts) {
            size_t len = std::strlen(o);
            if (pos + len <= low.size() && low.compare(pos, len, o) == 0) {
                pos += len;
                return true;
            }
        }
        return false;
    };
    std::string unit;

    /* 1. (?:what is|what's) the oven(?:'s)? (?:setting|set temperature|temperature) in <TARGET> */
    {
        size_t pos = 0;
        if (try_pfx(pos, {"what is the oven", "what's the oven"})) {
            try_pfx(pos, {"'s"});
            if (try_pfx(pos, {" set temperature in ", " setting in ", " temperature in "}) &&
                match_oven_target_unit(text, pos, unit)) {
                return unit;
            }
        }
    }
    /* 2. how hot is the oven in <TARGET> */
    {
        size_t pos = 0;
        if (try_pfx(pos, {"how hot is the oven in "}) && match_oven_target_unit(text, pos, unit)) {
            return unit;
        }
    }
    /* 3. (?:please )?convert the oven(?:'s)? (?:setting|set temperature|temperature) (?:to|into) <TARGET> */
    {
        size_t pos = 0;
        try_pfx(pos, {"please "});
        if (try_pfx(pos, {"convert the oven"})) {
            try_pfx(pos, {"'s"});
            if (try_pfx(pos, {" set temperature ", " setting ", " temperature "}) &&
                try_pfx(pos, {"into ", "to "}) && match_oven_target_unit(text, pos, unit)) {
                return unit;
            }
        }
    }
    /* 4. read the oven (?:display|dial|setting) and (?:give|report|express) (?:its|the) (?:temperature|setting) in <TARGET> */
    {
        size_t pos = 0;
        if (try_pfx(pos, {"read the oven display and ", "read the oven dial and ",
                          "read the oven setting and "}) &&
            try_pfx(pos, {"give ", "report ", "express "}) && try_pfx(pos, {"its ", "the "}) &&
            try_pfx(pos, {"temperature in ", "setting in "}) &&
            match_oven_target_unit(text, pos, unit)) {
            return unit;
        }
    }
    return std::nullopt;
}

json oven_contract_cpp() {
    return json{{"domain", "oven"},
                {"operation", "explain_dual_scale"},
                {"format", "Oven report"},
                {"policy", GROUNDED_POLICY}};
}

OvenRef oven_reference_cpp(std::string_view source) {
    std::string src(source);
    std::string dst = (src == "C") ? "F" : "C";
    std::string in_t = (src == "C") ? "Celsius" : "Fahrenheit";
    std::string out_t = (dst == "C") ? "Celsius" : "Fahrenheit";
    json child = *grounded_contract_cpp(json{{"domain", "temperature"}, {"source_unit", src}});
    return OvenRef{oven_contract_cpp(), "convert_oven_" + src + "_to_" + dst, child, in_t, out_t};
}

static bool match_digital_oven(std::string_view text, std::string &num_out, std::string &unit_out) {
    /* ([+-]?[0-9]{1,5}(?:\.[0-9]{1,4})?)\s*°?\s*([CF]) */
    size_t pos = 0;
    if (pos < text.size() && (text[pos] == '+' || text[pos] == '-')) ++pos;
    size_t d0 = pos;
    while (pos < text.size() && is_ascii_digit(text[pos])) ++pos;
    if (pos - d0 < 1 || pos - d0 > 5) return false;
    if (pos < text.size() && text[pos] == '.') {
        ++pos;
        size_t f0 = pos;
        while (pos < text.size() && is_ascii_digit(text[pos])) ++pos;
        if (pos - f0 < 1 || pos - f0 > 4) return false;
    }
    std::string num(text.substr(0, pos));
    while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    if (pos + 1 < text.size() && static_cast<unsigned char>(text[pos]) == 0xc2 &&
        static_cast<unsigned char>(text[pos + 1]) == 0xb0) {
        pos += 2;
        while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    }
    if (pos + 1 != text.size()) return false;
    char c = text[pos];
    if (c == 'c' || c == 'C') unit_out = "C";
    else if (c == 'f' || c == 'F') unit_out = "F";
    else return false;
    num_out = std::move(num);
    return true;
}

std::map<std::string, std::string> oven_displayed_cpp(const std::vector<OcrLine> &lines) {
    bool has_oven = false;
    std::vector<const OcrLine *> headers;
    for (const auto &l : lines) {
        if (contains_word_ci(l.text, "oven")) has_oven = true;
        if (ascii_lower(l.text) == "set temperature") headers.push_back(&l);
    }
    if (!has_oven) throw GuardError("No oven label in the attachment");
    if (headers.size() != 1) throw GuardError("Missing or ambiguous SET TEMPERATURE caption");
    const OcrLine &header = *headers[0];
    std::map<std::string, std::string> values;
    for (const auto &l : lines) {
        if (l.top < header.bottom ||
            !(static_cast<double>(header.left) <= l.middle() &&
              l.middle() <= static_cast<double>(header.right))) {
            continue;
        }
        std::string num, unit;
        if (!match_digital_oven(l.text, num, unit)) {
            throw GuardError("Unrecognized value or unit under SET TEMPERATURE");
        }
        if (values.count(unit)) throw GuardError("Multiple settings printed in the same unit");
        values[unit] = std::move(num);
    }
    if (values.empty()) throw GuardError("No labelled digital temperature was readable");
    return values;
}

int oven_unique_op_cpp(const json &graph, std::string_view name) {
    std::vector<int> hits;
    const auto &nodes = graph.at("nodes");
    for (size_t i = 0; i < nodes.size(); ++i) {
        if (nodes[i].at("op").get<std::string>() == name) hits.push_back(static_cast<int>(i));
    }
    if (hits.size() != 1) throw GuardError("Missing or ambiguous " + std::string(name) + " node");
    return hits[0];
}

std::pair<int, int> oven_ports_cpp(const json &oven_graph, const json &temp_graph,
                                   std::string_view source) {
    int ocr = oven_unique_op_cpp(oven_graph, "read_ocr");
    int reading = oven_unique_op_cpp(oven_graph, "oven_readout");
    if (oven_graph["nodes"][static_cast<size_t>(reading)]["inputs"] != json::array({ocr})) {
        throw GuardError("Oven readout does not consume the stored OCR export");
    }
    int start = oven_unique_op_cpp(temp_graph, source == "C" ? "source_celsius" : "source_fahrenheit");
    const auto &out_node = temp_graph["nodes"][static_cast<size_t>(temp_graph["output"].get<int>())];
    std::string req_render = (source == "C") ? "worked_conversion" : "worked_reverse_conversion";
    if (out_node["op"].get<std::string>() != req_render ||
        out_node["inputs"].empty() || out_node["inputs"][0].get<int>() != start) {
        throw GuardError("Temperature graph exports incompatible input or output");
    }
    return {ocr, start};
}

static void extend_oven_trace(json &trace, const json &contract, const EvalResult &result) {
    std::string key = contract_id_cpp(contract);
    for (const auto &n : result.trace) {
        int index = n["node"].get<int>();
        std::string ident = key + "/" + std::to_string(index);
        json inputs = json::array();
        for (const auto &j : n["inputs"]) {
            std::string ref = key + "/" + std::to_string(j.get<int>());
            inputs.push_back(ref);
            trace["edges"].push_back({{"from", ref}, {"to", ident}, {"type", "operand"}});
        }
        trace["nodes"].push_back({{"id", ident},
                                  {"contract_id", key},
                                  {"local_index", index},
                                  {"op", n["op"]},
                                  {"inputs", inputs},
                                  {"value", n["output"]},
                                  {"execution_us", n.value("execution_us", 0.0)}});
    }
}

OvenComposeOut oven_compose_cpp(anpm_store *store, const std::filesystem::path &store_dir,
                                const ImageInput &img, std::string_view target, bool qualification,
                                bool allow_direct) {
    std::string tgt(target);
    std::string source = (tgt == "C") ? "F" : "C";
    OvenRef ref = oven_reference_cpp(source);
    json parent = ref.parent;
    json child = ref.child;

    OvenComposeOut out;
    out.trace = {{"pathways", json::array()},
                 {"nodes", json::array()},
                 {"edges", json::array()},
                 {"bindings", {{"source_unit", source}, {"target_unit", tgt}}},
                 {"candidate_only", qualification},
                 {"link",
                  {{"role", ref.role},
                   {"registered", nullptr},
                   {"used", false},
                   {"accepted", false}}}};

    try {
        if (!img.present) throw GuardError("The oven setting requires an attached PNG");
        bool did_pixels = false;
        std::map<std::string, std::string> scales;

        if (allow_direct) {
            auto entry = store_lookup_execution_cpp(store, parent);
            if (!entry || !entry->contains("graph") || (*entry)["graph"].is_null()) {
                throw GuardError("Missing admitted pathway: " +
                                 parent["operation"].get<std::string>());
            }
            const json &graph = (*entry)["graph"];
            grounded_validate_dag_cpp(graph, parent["format"].get<std::string>(), false);
            int ocr = oven_unique_op_cpp(graph, "read_ocr");
            int reading = oven_unique_op_cpp(graph, "oven_readout");
            if (graph["nodes"][static_cast<size_t>(reading)]["inputs"] != json::array({ocr})) {
                throw GuardError("Invalid OCR export");
            }
            EvalResult pix = grounded_execute_cpp(graph, json{{"domain", "oven"}}, json::object(),
                                                  ocr, true, &img);
            out.lines = pix.last_ocr_lines;
            out.has_lines = true;
            did_pixels = true;
            extend_oven_trace(out.trace, parent, pix);
            scales = oven_displayed_cpp(out.lines);
            if (scales.size() == 1 && scales.count(tgt)) {
                std::string value = scales[tgt];
                out.trace["bindings"]["source_unit"] = tgt;
                out.trace["bindings"]["number"] = value;
                out.trace["pathways"].push_back(
                    {{"role", "oven pixels"},
                     {"contract", parent},
                     {"contract_id", contract_id_cpp(parent)}});
                out.trace["result"] = value;
                out.answer = value + " \xc2\xb0" + tgt;
                out.reason = "Labelled oven reading already uses the requested unit";
                return out;
            }
        }

        if (!qualification) {
            std::string p_str = parent.dump();
            char *m_str = nullptr;
            int mrc = anpm_link_matching_targets(store_dir.c_str(), p_str.c_str(), ref.role.c_str(),
                                                 ref.input_type.c_str(), ref.output_type.c_str(),
                                                 &m_str);
            json matching = (mrc == 1 && m_str) ? json::parse(m_str) : json::array();
            if (m_str) anpm_store_free(m_str);
            if (matching.size() > 1) {
                throw GuardError("Several validated oven links match this request");
            }
            if (matching.size() == 1 && matching[0].is_string() &&
                matching[0].get<std::string>() != contract_id_cpp(child)) {
                auto ep = store_lookup_id_cpp(store, matching[0].get<std::string>(), false);
                if (!ep) {
                    throw GuardError("Missing admitted pathway for persisted temperature endpoint");
                }
                child = (*ep)["contract"];
            }
        }

        std::array<std::pair<json, std::string>, 2> tasks = {
            {{parent, "oven pixels"}, {child, "temperature conversion"}}};
        std::vector<json> records;
        for (const auto &[contract, task] : tasks) {
            auto rec = store_lookup_execution_cpp(store, contract);
            if (!rec || !rec->contains("graph") || (*rec)["graph"].is_null()) {
                throw GuardError("Missing admitted pathway: " +
                                 contract["operation"].get<std::string>());
            }
            grounded_validate_dag_cpp((*rec)["graph"], contract["format"].get<std::string>(), false);
            out.trace["pathways"].push_back(
                {{"role", task},
                 {"contract", contract},
                 {"contract_id", contract_id_cpp(contract)}});
            records.push_back((*rec)["graph"]);
        }

        std::string p_str = parent.dump();
        std::string c_str = child.dump();
        bool registered =
            (anpm_link_resolve(store_dir.c_str(), p_str.c_str(), ref.role.c_str(), c_str.c_str(),
                               ref.input_type.c_str(), ref.output_type.c_str()) == 1);
        out.trace["link"]["registered"] = registered;
        if (!qualification && !registered) {
            throw GuardError("No validated oven-to-temperature link for this direction");
        }
        const json &oven_g = records[0];
        const json &temp_g = records[1];
        auto [ocr, start] = oven_ports_cpp(oven_g, temp_g, source);
        const auto &out_node = temp_g["nodes"][static_cast<size_t>(temp_g["output"].get<int>())];

        if (!did_pixels) {
            EvalResult pix = grounded_execute_cpp(oven_g, json{{"domain", "oven"}}, json::object(),
                                                  ocr, true, &img);
            extend_oven_trace(out.trace, parent, pix);
            out.lines = pix.last_ocr_lines;
            out.has_lines = true;
            scales = oven_displayed_cpp(out.lines);
        }
        if (!scales.count(source)) {
            throw GuardError("Display lacks a reading in the source unit " + source);
        }
        json binding = {{"domain", "temperature"},
                        {"source_unit", source},
                        {"number", scales[source]}};
        out.trace["bindings"]["number"] = scales[source];
        EvalResult res = grounded_execute_cpp(temp_g, binding, json::object(), std::nullopt, true);
        int val_node = out_node["inputs"][1].get<int>();
        ExactRat number =
            ExactRat::parse(res.outputs[static_cast<size_t>(val_node)].get<std::string>());
        extend_oven_trace(out.trace, child, res);
        out.trace["edges"].push_back(
            {{"from", contract_id_cpp(parent) + "/" + std::to_string(ocr)},
             {"to", contract_id_cpp(child) + "/" + std::to_string(start)},
             {"type", ref.input_type},
             {"role", ref.role},
             {"adapter", "single labelled setting from OCR lines"}});
        out.trace["link"]["used"] = !qualification;
        if (scales.count(tgt) && ExactRat::parse(scales[tgt]) != number) {
            throw GuardError("The digital readouts disagree with the conversion");
        }
        out.trace["link"]["accepted"] = !qualification;
        out.trace["result"] = number.display_string();
        out.answer = res.answer.get<std::string>();
        out.reason =
            "The admitted oven OCR export supplied a labelled setting to the linked temperature graph";
        return out;
    } catch (const std::exception &e) {
        out.answer = std::nullopt;
        out.reason = e.what();
        return out;
    }
}

/* ==================== Scene Edit Intent (moc_scene_edit_intent.py) ==================== */

namespace {
bool has_color_mention(std::string_view prompt) {
    static const std::unordered_set<std::string> kColorWords = {
        "color",  "colour", "black",  "white",  "gray",   "grey",      "silver",
        "red",    "maroon", "orange", "gold",   "yellow", "olive",     "lime",
        "green",  "teal",   "cyan",   "aqua",   "blue",   "navy",      "purple",
        "violet", "magenta","fuchsia","pink",   "brown",  "coral",     "salmon",
        "turquoise","ivory","indigo", "lavender"};
    std::string low = ascii_lower(prompt);
    const size_t n = low.size();
    for (size_t i = 0; i < n; ++i) {
        if (low[i] == '#') {
            size_t j = i + 1;
            while (j < n && is_ascii_hex(low[j])) ++j;
            size_t len = j - (i + 1);
            if (len >= 3 && len <= 6 && (j == n || !(is_ascii_alnum(low[j]) || low[j] == '_'))) {
                return true;
            }
        } else if (is_ascii_alpha(low[i]) &&
                   (i == 0 || !(is_ascii_alnum(low[i - 1]) || low[i - 1] == '_'))) {
            size_t j = i;
            while (j < n && is_ascii_alpha(low[j])) ++j;
            if (j == n || !(is_ascii_alnum(low[j]) || low[j] == '_')) {
                if (kColorWords.count(low.substr(i, j - i))) return true;
            }
            i = j - 1;
        }
    }
    return false;
}

bool match_start_edit(std::string_view s) {
    /* ^(?:please\s+)?(?:make|paint|repaint|recolou?r|turn|change|set)\s+(?:(?:only|just)\s+)?(?:it\b|this\b|that\b|its\b|the\b|both\b|all\b) */
    std::string low = ascii_lower(s);
    size_t pos = 0;
    auto take_word = [&](std::initializer_list<const char *> opts) -> bool {
        for (const char *o : opts) {
            size_t len = std::strlen(o);
            if (pos + len <= low.size() && low.compare(pos, len, o) == 0 &&
                (pos + len == low.size() || !(is_ascii_alnum(low[pos + len]) || low[pos + len] == '_'))) {
                pos += len;
                return true;
            }
        }
        return false;
    };
    auto req_ws = [&]() {
        size_t p0 = pos;
        while (pos < low.size() && is_ascii_space(low[pos])) ++pos;
        return pos > p0;
    };
    {
        size_t saved = pos;
        if (take_word({"please"}) && !req_ws()) pos = saved;
    }
    if (!take_word({"make", "paint", "repaint", "recolor", "recolour", "turn", "change", "set"})) {
        return false;
    }
    if (!req_ws()) return false;
    {
        size_t saved = pos;
        if (take_word({"only", "just"}) && !req_ws()) pos = saved;
    }
    return take_word({"it", "this", "that", "its", "the", "both", "all"});
}

bool match_full_scene(std::string_view s) {
    /* ^(?:please\s+)?(?:make|render|create|draw|show)\s+the\s+same\s+(?:studio\s+still\s+life|still\s+life|scene|composition)\s*[:;,] */
    std::string low = ascii_lower(s);
    size_t pos = 0;
    auto req_ws = [&]() {
        size_t p0 = pos;
        while (pos < low.size() && is_ascii_space(low[pos])) ++pos;
        return pos > p0;
    };
    auto take_w = [&](std::initializer_list<const char *> opts) {
        for (const char *o : opts) {
            size_t len = std::strlen(o);
            if (pos + len <= low.size() && low.compare(pos, len, o) == 0 &&
                (pos + len == low.size() || !is_ascii_alnum(low[pos + len]))) {
                pos += len;
                return true;
            }
        }
        return false;
    };
    {
        size_t saved = pos;
        if (take_w({"please"}) && !req_ws()) pos = saved;
    }
    if (!take_w({"make", "render", "create", "draw", "show"})) return false;
    if (!req_ws() || !take_w({"the"}) || !req_ws() || !take_w({"same"}) || !req_ws()) return false;
    bool noun_ok = false;
    if (take_w({"studio"})) {
        noun_ok = req_ws() && take_w({"still"}) && req_ws() && take_w({"life"});
    } else if (take_w({"still"})) {
        noun_ok = req_ws() && take_w({"life"});
    } else if (take_w({"scene", "composition"})) {
        noun_ok = true;
    }
    if (!noun_ok) return false;
    while (pos < low.size() && is_ascii_space(low[pos])) ++pos;
    return pos < low.size() && (low[pos] == ':' || low[pos] == ';' || low[pos] == ',');
}

bool match_new_scene_prefix(std::string_view s) {
    /* ^(?:please\s+)?(?:render|draw|create|generate|show|build|sketch|add|make\s+(?:a|an))\b */
    std::string low = ascii_lower(s);
    size_t pos = 0;
    auto req_ws = [&]() {
        size_t p0 = pos;
        while (pos < low.size() && is_ascii_space(low[pos])) ++pos;
        return pos > p0;
    };
    auto take_w = [&](std::initializer_list<const char *> opts) {
        for (const char *o : opts) {
            size_t len = std::strlen(o);
            if (pos + len <= low.size() && low.compare(pos, len, o) == 0 &&
                (pos + len == low.size() || !(is_ascii_alnum(low[pos + len]) || low[pos + len] == '_'))) {
                pos += len;
                return true;
            }
        }
        return false;
    };
    {
        size_t saved = pos;
        if (take_w({"please"}) && !req_ws()) pos = saved;
    }
    if (take_w({"render", "draw", "create", "generate", "show", "build", "sketch", "add"})) {
        return true;
    }
    if (take_w({"make"}) && req_ws() && take_w({"a", "an"})) return true;
    return false;
}
} // namespace

bool scene_is_edit_request_cpp(std::string_view prompt) {
    if (!has_color_mention(prompt)) return false;
    std::string text = trim_ws(prompt);
    if (text.empty() || match_full_scene(text)) return false;
    if (match_start_edit(text)) return true;
    if (match_new_scene_prefix(text)) return false;

    /* Split text.rstrip(".!") on \s*(?:[.;,]\s*(?:and\s+)?|\band\s+|\bwhile\s+)\s* */
    std::string body = rstrip_chars(text, ".!");
    std::string low = ascii_lower(body);
    std::vector<std::string> parts;
    size_t seg_start = 0;
    size_t i = 0;
    while (i < body.size()) {
        size_t ws0 = i;
        while (ws0 < body.size() && is_ascii_space(body[ws0])) ++ws0;
        size_t sep_end = 0;
        if (ws0 < body.size() && (body[ws0] == '.' || body[ws0] == ';' || body[ws0] == ',')) {
            size_t p = ws0 + 1;
            while (p < body.size() && is_ascii_space(body[p])) ++p;
            if (p + 3 < body.size() && low.compare(p, 3, "and") == 0 && is_ascii_space(body[p + 3])) {
                p += 3;
                while (p < body.size() && is_ascii_space(body[p])) ++p;
            }
            sep_end = p;
        } else if ((ws0 == 0 || !is_ascii_alnum(body[ws0 - 1])) &&
                   ((ws0 + 3 < body.size() && low.compare(ws0, 3, "and") == 0 &&
                     is_ascii_space(body[ws0 + 3])) ||
                    (ws0 + 5 < body.size() && low.compare(ws0, 5, "while") == 0 &&
                     is_ascii_space(body[ws0 + 5])))) {
            size_t p = ws0 + (low[ws0] == 'a' ? 3 : 5);
            while (p < body.size() && is_ascii_space(body[p])) ++p;
            sep_end = p;
        }
        if (sep_end > 0) {
            parts.push_back(body.substr(seg_start, i - seg_start));
            seg_start = sep_end;
            i = sep_end;
        } else {
            ++i;
        }
    }
    parts.push_back(body.substr(seg_start));
    return parts.size() == 2 && match_start_edit(parts[1]);
}

/* ==================== Scene Contract, ASG1 Codec, Binding, Constraints, Pathways ==================== */

namespace {

constexpr const char *SCENE_FOLDER = "scene-pathways-v1";
constexpr const char *SCENE_OP = "execute_scene_ir";
constexpr size_t SCENE_HEADER_SIZE = 44; /* >4sHHI32s */
constexpr size_t SCENE_MAX_DESCRIPTOR = 65536;
constexpr size_t SCENE_MAX_IMAGE = 256 * 1024;
constexpr size_t ASG1_MAX_NODES = 1200;
constexpr size_t ASG1_MAX_BYTES = 96 * 1024;
constexpr const char *SCENE_BINDING_SCHEMA = "anpm.scene-color-binding.v1";
constexpr const char *SCENE_FIXED_SCHEMA = "anpm.scene-fixed-composition.v1";

constexpr const char *SCENE_CONTRACT_TEXT =
    "Write one JavaScript ES module for a static Three.js image. Export a synchronous function "
    "createScene(THREE) that returns { scene, camera }. The caller supplies THREE and renders at "
    "the requested aspect ratio. Choose the geometry, materials, lighting, poses and camera "
    "yourself. Compose the image so every requested feature is clearly recognizable. Check "
    "surface heights and overlap. Frame the whole subject including its underside with open space "
    "on all sides. Use clear silhouettes and distinct, material-appropriate colors. For variation "
    "use fixed coordinates or arithmetic on loop indices. Never use Math.random(), time or UUIDs. "
    "Use concise Three.js primitives and local procedural textures as needed. No imports, asset URLs, renderer, "
    "animation, HTML or explanatory prose. Start directly with export function createScene(THREE).";

std::string scene_request_text(const std::string &prompt, int width, int height) {
    if (trim_ws(prompt).empty()) throw GuardError("Enter a nonempty image request");
    if (width < 1 || width > 2048 || height < 1 || height > 2048 ||
        static_cast<int64_t>(width) * height > 2097152LL) {
        throw GuardError("Scene dimensions exceed the rendering budget");
    }
    std::string req = std::string(SCENE_CONTRACT_TEXT) + "\nFrame: " + std::to_string(width) +
                      " \xc3\x97 " + std::to_string(height) + " pixels.\nScene request:\n" + prompt;
    if (req.size() > 4096) {
        throw GuardError("The scene request and output contract must fit the harness's 4096-character input");
    }
    return req;
}

/* Exact ASG1 wire opcodes (51 ops, indices 0..50) */
const std::vector<std::string> &asg1_ops() {
    static const std::vector<std::string> kOps = {
        /* 0..8: OBJECTS */
        "Scene", "Group", "Mesh", "PerspectiveCamera", "OrthographicCamera",
        "DirectionalLight", "HemisphereLight", "PointLight", "AmbientLight",
        /* 9..16: GEOMETRIES (base) */
        "PlaneGeometry", "BoxGeometry", "SphereGeometry", "TorusGeometry",
        "CylinderGeometry", "ConeGeometry", "DodecahedronGeometry", "CircleGeometry",
        /* 17..20: MATERIALS */
        "MeshStandardMaterial", "MeshBasicMaterial", "MeshLambertMaterial", "MeshPhongMaterial",
        /* 21..22: Color, Fog */
        "Color", "Fog",
        /* 23..48: MUTATIONS (23..28 are METHODS) */
        "add", "lookAt", "position.set", "rotation.set", "scale.set", "shadow.mapSize.set",
        "background", "fog", "castShadow", "receiveShadow",
        "position.x", "position.y", "position.z",
        "rotation.x", "rotation.y", "rotation.z",
        "scale.x", "scale.y", "scale.z",
        "shadow.camera.near", "shadow.camera.far",
        "shadow.camera.left", "shadow.camera.right", "shadow.camera.top", "shadow.camera.bottom",
        "shadow.bias",
        /* 49..50: appended */
        "output", "OctahedronGeometry",
    };
    return kOps;
}

const std::vector<std::string> &asg1_options() {
    static const std::vector<std::string> kOpts = {
        "color",       "roughness", "metalness",  "emissive",  "emissiveIntensity",
        "transparent", "opacity",   "wireframe",  "shininess", "specular",
        "flatShading",
    };
    return kOpts;
}

bool is_geometry_op(const std::string &op) {
    static const std::unordered_set<std::string> s = {
        "PlaneGeometry",   "BoxGeometry",          "SphereGeometry",
        "TorusGeometry",   "CylinderGeometry",     "ConeGeometry",
        "DodecahedronGeometry", "CircleGeometry", "OctahedronGeometry"};
    return s.count(op) > 0;
}

bool is_material_op(const std::string &op) {
    static const std::unordered_set<std::string> s = {
        "MeshStandardMaterial", "MeshBasicMaterial", "MeshLambertMaterial", "MeshPhongMaterial"};
    return s.count(op) > 0;
}

bool is_camera_op(const std::string &op) {
    return op == "PerspectiveCamera" || op == "OrthographicCamera";
}

bool is_light_op(const std::string &op) {
    return op == "DirectionalLight" || op == "HemisphereLight" || op == "PointLight" ||
           op == "AmbientLight";
}

bool is_object_op(const std::string &op) {
    return op == "Scene" || op == "Group" || op == "Mesh" || is_camera_op(op) || is_light_op(op);
}

bool is_constructor_op(const std::string &op) {
    return is_object_op(op) || is_geometry_op(op) || is_material_op(op) || op == "Color" ||
           op == "Fog";
}

bool is_method_op(const std::string &op) {
    static const std::unordered_set<std::string> s = {
        "add", "lookAt", "position.set", "rotation.set", "scale.set", "shadow.mapSize.set"};
    return s.count(op) > 0;
}

bool is_mutation_op(const std::string &op) {
    static const std::unordered_set<std::string> s = {
        "add",                "lookAt",             "position.set",     "rotation.set",
        "scale.set",          "shadow.mapSize.set", "background",       "fog",
        "castShadow",         "receiveShadow",      "position.x",       "position.y",
        "position.z",         "rotation.x",         "rotation.y",       "rotation.z",
        "scale.x",            "scale.y",            "scale.z",          "shadow.camera.near",
        "shadow.camera.far",  "shadow.camera.left", "shadow.camera.right",
        "shadow.camera.top",  "shadow.camera.bottom", "shadow.bias"};
    return s.count(op) > 0;
}

std::string asg1_kind(const std::string &op) {
    if (is_geometry_op(op)) return "geometry";
    if (is_material_op(op)) return "material";
    if (is_camera_op(op)) return "camera";
    if (is_light_op(op)) return "light";
    if (op == "Mesh") return "mesh";
    if (op == "Group") return "group";
    if (op == "Scene") return "scene";
    if (op == "Color") return "color";
    if (op == "Fog") return "fog";
    if (op == "output") return "output";
    return "mutation";
}

bool valid_js_identifier(std::string_view s) {
    if (s.empty() || s.size() > 48) return false;
    auto is_start = [](char c) { return is_ascii_alpha(c) || c == '_' || c == '$'; };
    if (!is_start(s[0])) return false;
    for (size_t i = 1; i < s.size(); ++i) {
        if (!(is_start(s[i]) || is_ascii_digit(s[i]))) return false;
    }
    return true;
}

struct SceneVal {
    enum class Kind { Ref, Bool, Int, Double, Map };
    Kind kind = Kind::Int;
    uint16_t ref_id = 0;
    bool bval = false;
    int32_t ival = 0;
    double dval = 0.0;
    std::vector<std::pair<std::string, SceneVal>> mval;

    bool is_number() const {
        if (kind == Kind::Int) return true;
        if (kind == Kind::Double) return std::isfinite(dval) && std::abs(dval) <= 9007199254740991.0;
        return false;
    }
    double as_double() const { return (kind == Kind::Int) ? static_cast<double>(ival) : dval; }
    bool is_rgb() const {
        if (!is_number()) return false;
        double v = as_double();
        return std::floor(v) == v && v >= 0.0 && v <= 16777215.0;
    }
    int as_rgb() const { return static_cast<int>(as_double()); }

    json to_json() const {
        switch (kind) {
            case Kind::Ref: return json{{"ref", static_cast<int>(ref_id)}};
            case Kind::Bool: return bval;
            case Kind::Int: return ival;
            case Kind::Double: return dval;
            case Kind::Map: {
                json obj = json::object();
                for (const auto &[k, v] : mval) obj[k] = v.to_json();
                return obj;
            }
        }
        return nullptr;
    }

    std::string to_js() const {
        switch (kind) {
            case Kind::Ref: return "n" + std::to_string(ref_id);
            case Kind::Bool: return bval ? "true" : "false";
            case Kind::Int: return std::to_string(ival);
            case Kind::Double: return json(dval).dump();
            case Kind::Map: {
                std::string s = "{";
                for (size_t i = 0; i < mval.size(); ++i) {
                    if (i > 0) s.push_back(',');
                    s += json(mval[i].first).dump() + ":" + mval[i].second.to_js();
                }
                s.push_back('}');
                return s;
            }
        }
        return "null";
    }
};

struct SceneNode {
    std::string op;
    uint8_t opcode = 0;
    std::vector<SceneVal> args;
    std::string label;
    size_t packed_offset = 0;
    size_t encoded_bytes = 0;
};

struct Asg1Reader {
    const uint8_t *raw = nullptr;
    size_t len = 0;
    size_t offset = 0;

    const uint8_t *take(size_t count) {
        if (count > len - offset) throw GuardError("truncated scene graph");
        const uint8_t *p = raw + offset;
        offset += count;
        return p;
    }
    uint8_t u8() { return take(1)[0]; }
    uint16_t u16() {
        const uint8_t *p = take(2);
        return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
    }
    int32_t i32() {
        const uint8_t *p = take(4);
        uint32_t u = static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
                     (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
        int32_t v = 0;
        std::memcpy(&v, &u, sizeof(v));
        return v;
    }
    double f64() {
        const uint8_t *p = take(8);
        double d = 0.0;
        std::memcpy(&d, p, sizeof(d));
        return d;
    }

    SceneVal value(bool in_map = false) {
        uint8_t kind = u8();
        SceneVal v;
        if (kind == 0) {
            v.kind = SceneVal::Kind::Ref;
            v.ref_id = u16();
            return v;
        }
        if (kind == 1 || kind == 2) {
            v.kind = SceneVal::Kind::Bool;
            v.bval = (kind == 2);
            return v;
        }
        if (kind == 3) {
            v.kind = SceneVal::Kind::Int;
            v.ival = static_cast<int32_t>(u8());
            return v;
        }
        if (kind == 4) {
            v.kind = SceneVal::Kind::Int;
            v.ival = i32();
            return v;
        }
        if (kind == 5) {
            v.kind = SceneVal::Kind::Double;
            v.dval = f64();
            return v;
        }
        if (kind != 6 || in_map) throw GuardError("invalid parameter encoding");
        uint8_t num = u8();
        const auto &opts = asg1_options();
        if (num > opts.size()) throw GuardError("material option limit");
        v.kind = SceneVal::Kind::Map;
        std::set<std::string> seen;
        for (uint8_t k = 0; k < num; ++k) {
            uint8_t kid = u8();
            if (kid >= opts.size() || !seen.insert(opts[kid]).second) {
                throw GuardError("invalid material option ID");
            }
            v.mval.emplace_back(opts[kid], value(true));
        }
        return v;
    }
};

int64_t geometry_cost(const std::string &op, const std::vector<SceneVal> &args) {
    struct Spec {
        size_t max_args;
        std::vector<size_t> segs;
    };
    static const std::unordered_map<std::string, Spec> kSizes = {
        {"PlaneGeometry", {4, {2, 3}}},       {"BoxGeometry", {6, {3, 4, 5}}},
        {"SphereGeometry", {7, {1, 2}}},      {"TorusGeometry", {5, {2, 3}}},
        {"CylinderGeometry", {5, {3, 4}}},    {"ConeGeometry", {4, {2, 3}}},
        {"DodecahedronGeometry", {2, {}}},    {"OctahedronGeometry", {2, {}}},
        {"CircleGeometry", {4, {1}}},
    };
    const auto &spec = kSizes.at(op);
    if (args.size() > spec.max_args) throw GuardError("unsupported geometry arguments");
    for (const auto &v : args) {
        if (!v.is_number() || std::abs(v.as_double()) > 1e6) {
            throw GuardError("unsupported geometry arguments");
        }
    }
    if (op == "DodecahedronGeometry" || op == "OctahedronGeometry") {
        double d = args.size() >= 2 ? args[1].as_double() : 0.0;
        if (!(d == 0.0 || d == 1.0 || d == 2.0 || d == 3.0)) throw GuardError("detail budget");
        int di = static_cast<int>(d);
        return 100LL * (1 + di) * (1 + di);
    }
    std::vector<int64_t> divs;
    for (size_t idx : spec.segs) {
        double val = (idx < args.size())
                         ? args[idx].as_double()
                         : ((op == "SphereGeometry" || op == "TorusGeometry") ? 48.0 : 8.0);
        if (!(val >= 1.0 && val <= 256.0 && std::floor(val) == val)) {
            throw GuardError("segment budget");
        }
        divs.push_back(std::max<int64_t>(3, static_cast<int64_t>(val)));
    }
    if (op == "BoxGeometry") {
        int64_t a = divs[0], b = divs[1], c = divs[2];
        return 4 * (a * b + b * c + c * a);
    }
    int64_t prod = 1;
    for (int64_t d : divs) prod *= d;
    return 4 * prod;
}

std::map<int, int> validate_asg1(const std::vector<SceneNode> &nodes) {
    if (nodes.empty() || nodes.size() > ASG1_MAX_NODES || nodes.back().op != "output") {
        throw GuardError("missing scene output");
    }
    std::map<int, int> parents;
    int64_t triangles = 0;

    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        const auto &op = node.op;
        const auto &args = node.args;
        auto target_is = [&](const SceneVal &v, const std::function<bool(const std::string &)> &pred) {
            return v.kind == SceneVal::Kind::Ref && v.ref_id < i && pred(nodes[v.ref_id].op);
        };
        if (!node.label.empty() && !valid_js_identifier(node.label)) {
            throw GuardError("invalid scene instruction");
        }
        if (!node.label.empty() && !is_constructor_op(op)) {
            throw GuardError("invalid node label");
        }
        if (is_geometry_op(op)) {
            triangles += geometry_cost(op, args);
        } else if (is_material_op(op)) {
            if (args.size() > 1 || (!args.empty() && args[0].kind != SceneVal::Kind::Map)) {
                throw GuardError("material options");
            }
            std::unordered_set<std::string> allowed = {"color", "transparent", "opacity", "wireframe"};
            if (op == "MeshStandardMaterial") {
                allowed.insert({"roughness", "metalness", "emissive", "emissiveIntensity", "flatShading"});
            } else if (op == "MeshLambertMaterial" || op == "MeshPhongMaterial") {
                allowed.insert({"emissive", "emissiveIntensity", "flatShading"});
                if (op == "MeshPhongMaterial") allowed.insert({"specular", "shininess"});
            }
            if (!args.empty()) {
                for (const auto &[k, v] : args[0].mval) {
                    if (!allowed.count(k)) throw GuardError("unsupported material option");
                    bool ok = false;
                    if (k == "color" || k == "emissive" || k == "specular") ok = v.is_rgb();
                    else if (k == "transparent" || k == "wireframe" || k == "flatShading")
                        ok = (v.kind == SceneVal::Kind::Bool);
                    else ok = v.is_number();
                    if (!ok) throw GuardError("invalid material option value");
                }
            }
        } else if (op == "Scene" || op == "Group") {
            if (!args.empty()) throw GuardError("unexpected constructor parameters");
        } else if (op == "Mesh") {
            if (args.size() != 2 || !target_is(args[0], is_geometry_op) ||
                !target_is(args[1], is_material_op)) {
                throw GuardError("mesh needs explicit geometry and material");
            }
        } else if (op == "Color") {
            if (args.size() != 1 || !args[0].is_rgb()) throw GuardError("expected numerical color");
        } else if (op == "Fog") {
            if (args.size() != 3 || !args[0].is_rgb() || !args[1].is_number() ||
                !args[2].is_number()) {
                throw GuardError("invalid fog");
            }
        } else if (is_camera_op(op)) {
            size_t need = (op == "PerspectiveCamera") ? 4 : 6;
            if (args.size() != need ||
                !std::all_of(args.begin(), args.end(), [](const SceneVal &v) { return v.is_number(); })) {
                throw GuardError("invalid camera");
            }
        } else if (is_light_op(op)) {
            size_t lim = (op == "PointLight") ? 4 : (op == "HemisphereLight" ? 3 : 2);
            size_t ccnt = (op == "HemisphereLight") ? 2 : 1;
            if (args.size() > lim) throw GuardError("invalid light");
            for (size_t k = 0; k < args.size(); ++k) {
                if (k < ccnt ? !args[k].is_rgb() : !args[k].is_number()) {
                    throw GuardError("invalid light");
                }
            }
        } else if (op == "output") {
            if (i + 1 != nodes.size() || args.size() != 2 ||
                !target_is(args[0], [](const std::string &o) { return o == "Scene"; }) ||
                !target_is(args[1], is_camera_op)) {
                throw GuardError("invalid output references");
            }
        } else if (is_mutation_op(op)) {
            if (args.empty() || !target_is(args[0], is_object_op)) {
                throw GuardError("mutation requires a Three object");
            }
            int owner = args[0].ref_id;
            const std::string &owner_op = nodes[static_cast<size_t>(owner)].op;
            size_t vcnt = args.size() - 1;
            if (op == "add") {
                if ((owner_op != "Scene" && owner_op != "Group") || vcnt == 0 || vcnt > 32) {
                    throw GuardError("invalid scene children");
                }
                for (size_t k = 1; k < args.size(); ++k) {
                    if (!target_is(args[k], [](const std::string &o) {
                            return is_object_op(o) && o != "Scene";
                        })) {
                        throw GuardError("invalid scene children");
                    }
                    int cid = args[k].ref_id;
                    if (parents.count(cid)) throw GuardError("reparenting is unsupported");
                    int pid = owner;
                    while (parents.count(pid) && pid != cid) pid = parents[pid];
                    if (pid == cid) throw GuardError("scene graph cycle");
                    parents[cid] = owner;
                }
            } else if (op == "background" || op == "fog") {
                std::string need_ty = (op == "background") ? "Color" : "Fog";
                if (owner_op != "Scene" || vcnt != 1 ||
                    !target_is(args[1], [&](const std::string &o) { return o == need_ty; })) {
                    throw GuardError("invalid scene property");
                }
            } else if (op == "castShadow" || op == "receiveShadow") {
                if (vcnt != 1 || args[1].kind != SceneVal::Kind::Bool) {
                    throw GuardError("invalid shadow flag");
                }
            } else if (op.rfind("shadow.", 0) == 0) {
                if (owner_op != "DirectionalLight") throw GuardError("unsupported shadow light");
                if (op == "shadow.mapSize.set") {
                    if (vcnt != 2 || !args[1].is_number() || !args[2].is_number() ||
                        std::floor(args[1].as_double()) != args[1].as_double() ||
                        std::floor(args[2].as_double()) != args[2].as_double() ||
                        args[1].as_double() < 1 || args[1].as_double() > 2048 ||
                        args[2].as_double() < 1 || args[2].as_double() > 2048) {
                        throw GuardError("shadow map budget");
                    }
                } else if (vcnt != 1 || !args[1].is_number()) {
                    throw GuardError("invalid shadow setting");
                }
            } else {
                size_t need = is_method_op(op) ? 3 : 1;
                if (vcnt != need) throw GuardError("invalid vector property");
                for (size_t k = 1; k < args.size(); ++k) {
                    if (!args[k].is_number()) throw GuardError("invalid vector property");
                }
            }
        } else {
            throw GuardError("invalid scene instruction");
        }
        if (triangles > 400000) throw GuardError("combined geometry budget");
    }
    return parents;
}

std::pair<std::vector<SceneNode>, std::map<int, int>> unpack_asg1(const Bytes &program) {
    if (program.size() < 10 || program.size() > ASG1_MAX_BYTES) {
        throw GuardError("invalid graph size");
    }
    if (std::memcmp(program.data(), "ASG\x01", 4) != 0) {
        throw GuardError("invalid graph header or checksum");
    }
    uint32_t stored_crc = static_cast<uint32_t>(program[program.size() - 4]) |
                          (static_cast<uint32_t>(program[program.size() - 3]) << 8) |
                          (static_cast<uint32_t>(program[program.size() - 2]) << 16) |
                          (static_cast<uint32_t>(program[program.size() - 1]) << 24);
    if (crc32_bytes(program.data(), program.size() - 4) != stored_crc) {
        throw GuardError("invalid graph header or checksum");
    }
    Asg1Reader reader{program.data() + 4, program.size() - 8, 0};
    uint16_t count = reader.u16();
    if (count == 0 || count > ASG1_MAX_NODES) throw GuardError("invalid graph count");

    const auto &ops = asg1_ops();
    std::vector<SceneNode> nodes;
    nodes.reserve(count);
    for (uint16_t i = 0; i < count; ++i) {
        size_t start = reader.offset;
        const uint8_t *hdr = reader.take(3);
        uint8_t opcode = hdr[0], argc = hdr[1], name_len = hdr[2];
        if (opcode >= ops.size() || argc > 33 || name_len > 48) {
            throw GuardError("invalid record header");
        }
        const uint8_t *lbl = reader.take(name_len);
        for (uint8_t c = 0; c < name_len; ++c) {
            if (lbl[c] >= 0x80) throw GuardError("invalid label");
        }
        SceneNode node;
        node.op = ops[opcode];
        node.opcode = opcode;
        node.label.assign(reinterpret_cast<const char *>(lbl), name_len);
        node.args.reserve(argc);
        for (uint8_t a = 0; a < argc; ++a) node.args.push_back(reader.value(false));
        node.packed_offset = 4 + start;
        node.encoded_bytes = reader.offset - start;
        nodes.push_back(std::move(node));
    }
    if (reader.offset != reader.len) throw GuardError("unexpected packed data");
    auto parents = validate_asg1(nodes);
    return {std::move(nodes), std::move(parents)};
}

void pack_asg1_val(Bytes &dst, const SceneVal &v) {
    if (v.kind == SceneVal::Kind::Ref) {
        dst.push_back(0);
        dst.push_back(static_cast<uint8_t>(v.ref_id & 0xffu));
        dst.push_back(static_cast<uint8_t>((v.ref_id >> 8) & 0xffu));
    } else if (v.kind == SceneVal::Kind::Bool) {
        dst.push_back(v.bval ? 2 : 1);
    } else if (v.kind == SceneVal::Kind::Int) {
        if (v.ival >= 0 && v.ival <= 255) {
            dst.push_back(3);
            dst.push_back(static_cast<uint8_t>(v.ival));
        } else {
            dst.push_back(4);
            uint32_t u = 0;
            std::memcpy(&u, &v.ival, 4);
            for (int k = 0; k < 4; ++k) dst.push_back(static_cast<uint8_t>((u >> (8 * k)) & 0xffu));
        }
    } else if (v.kind == SceneVal::Kind::Double) {
        double d = v.dval;
        if (std::isfinite(d) && std::floor(d) == d && !(d == 0.0 && std::signbit(d))) {
            if (d >= 0.0 && d <= 255.0) {
                dst.push_back(3);
                dst.push_back(static_cast<uint8_t>(d));
                return;
            }
            if (d >= -2147483648.0 && d < 2147483648.0) {
                int32_t iv = static_cast<int32_t>(d);
                dst.push_back(4);
                uint32_t u = 0;
                std::memcpy(&u, &iv, 4);
                for (int k = 0; k < 4; ++k)
                    dst.push_back(static_cast<uint8_t>((u >> (8 * k)) & 0xffu));
                return;
            }
        }
        dst.push_back(5);
        uint8_t buf[8];
        std::memcpy(buf, &d, 8);
        dst.insert(dst.end(), buf, buf + 8);
    } else if (v.kind == SceneVal::Kind::Map) {
        const auto &opts = asg1_options();
        dst.push_back(6);
        dst.push_back(static_cast<uint8_t>(v.mval.size()));
        for (const auto &[k, val] : v.mval) {
            auto it = std::find(opts.begin(), opts.end(), k);
            if (it == opts.end()) throw GuardError("unsupported material option");
            dst.push_back(static_cast<uint8_t>(std::distance(opts.begin(), it)));
            pack_asg1_val(dst, val);
        }
    }
}

Bytes pack_asg1(const std::vector<SceneNode> &nodes) {
    (void)validate_asg1(nodes);
    const auto &ops = asg1_ops();
    Bytes data = {'A', 'S', 'G', 0x01};
    uint16_t cnt = static_cast<uint16_t>(nodes.size());
    data.push_back(static_cast<uint8_t>(cnt & 0xffu));
    data.push_back(static_cast<uint8_t>((cnt >> 8) & 0xffu));
    for (const auto &n : nodes) {
        auto it = std::find(ops.begin(), ops.end(), n.op);
        if (it == ops.end()) throw GuardError("invalid scene instruction");
        data.push_back(static_cast<uint8_t>(std::distance(ops.begin(), it)));
        data.push_back(static_cast<uint8_t>(n.args.size()));
        data.push_back(static_cast<uint8_t>(n.label.size()));
        data.insert(data.end(), n.label.begin(), n.label.end());
        for (const auto &a : n.args) pack_asg1_val(data, a);
    }
    if (data.size() + 4 > ASG1_MAX_BYTES) throw GuardError("packed graph size limit");
    uint32_t crc = crc32_bytes(data.data(), data.size());
    for (int k = 0; k < 4; ++k) data.push_back(static_cast<uint8_t>((crc >> (8 * k)) & 0xffu));
    return data;
}

SceneVal json_to_scene_val(const json &j) {
    SceneVal v;
    if (j.is_boolean()) {
        v.kind = SceneVal::Kind::Bool;
        v.bval = j.get<bool>();
    } else if (j.is_number_integer()) {
        int64_t iv = j.get<int64_t>();
        if (iv >= std::numeric_limits<int32_t>::min() && iv <= std::numeric_limits<int32_t>::max()) {
            v.kind = SceneVal::Kind::Int;
            v.ival = static_cast<int32_t>(iv);
        } else {
            v.kind = SceneVal::Kind::Double;
            v.dval = static_cast<double>(iv);
        }
    } else if (j.is_number_float()) {
        v.kind = SceneVal::Kind::Double;
        v.dval = j.get<double>();
    } else if (j.is_object()) {
        if (j.size() == 1 && j.contains("ref") && j["ref"].is_number_integer() &&
            !j["ref"].is_boolean()) {
            v.kind = SceneVal::Kind::Ref;
            v.ref_id = static_cast<uint16_t>(j["ref"].get<int>());
        } else {
            v.kind = SceneVal::Kind::Map;
            for (const auto &[k, val] : j.items()) v.mval.emplace_back(k, json_to_scene_val(val));
        }
    } else {
        throw GuardError("invalid graph parameter");
    }
    return v;
}

json material_meshes_from_nodes(const std::vector<SceneNode> &nodes,
                                const std::map<int, int> &parents) {
    int root = nodes.back().args[0].ref_id;
    json rows = json::array();
    for (size_t mesh_id = 0; mesh_id < nodes.size(); ++mesh_id) {
        if (nodes[mesh_id].op != "Mesh") continue;
        int p = static_cast<int>(mesh_id);
        while (parents.count(p)) p = parents.at(p);
        if (p != root) continue;
        int geom_id = nodes[mesh_id].args[0].ref_id;
        int mat_id = nodes[mesh_id].args[1].ref_id;
        const auto &mat = nodes[static_cast<size_t>(mat_id)];
        int color = 0xffffff;
        if (!mat.args.empty() && mat.args[0].kind == SceneVal::Kind::Map) {
            for (const auto &[k, val] : mat.args[0].mval) {
                if (k == "color") color = val.as_rgb();
            }
        }
        rows.push_back({{"object", nodes[mesh_id].label},
                        {"geometry", nodes[static_cast<size_t>(geom_id)].op},
                        {"mesh_id", static_cast<int>(mesh_id)},
                        {"material_id", mat_id},
                        {"material", mat.op},
                        {"color", color}});
    }
    return rows;
}

json inspect_asg1_nodes(const Bytes &program, const std::vector<SceneNode> &nodes,
                        const std::map<int, int> &parents) {
    json edges = json::array();
    std::map<int, int> latest;
    auto add_edge = [&](int src, int dst, const char *role) {
        edges.push_back({{"from", src}, {"to", dst}, {"role", role}});
    };
    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        const auto &op = node.op;
        for (size_t j = 0; j < node.args.size(); ++j) {
            const auto &arg = node.args[j];
            if (arg.kind != SceneVal::Kind::Ref) continue;
            const char *role = "operand";
            if (op == "Mesh") role = (j == 0) ? "geometry" : "material";
            else if (op == "output") role = (j == 0) ? "scene" : "camera";
            else if (op == "add") role = (j == 0) ? "parent" : "child";
            else if (is_mutation_op(op)) role = (j == 0) ? "receiver" : "value";
            add_edge(arg.ref_id, static_cast<int>(i), role);
            if (latest.count(arg.ref_id)) add_edge(latest[arg.ref_id], static_cast<int>(i), "prior_state");
        }
        if (is_mutation_op(op)) latest[node.args[0].ref_id] = static_cast<int>(i);
    }

    int output = static_cast<int>(nodes.size()) - 1;
    std::set<int> required = {output};
    std::map<int, std::vector<int>> upstream;
    for (const auto &e : edges) upstream[e["to"].get<int>()].push_back(e["from"].get<int>());
    auto visit = [&](int start) {
        std::vector<int> pending = {start};
        while (!pending.empty()) {
            int child = pending.back();
            pending.pop_back();
            for (int src : upstream[child]) {
                if (required.insert(src).second) pending.push_back(src);
            }
        }
    };
    visit(output);

    int root = nodes.back().args[0].ref_id;
    int camera = nodes.back().args[1].ref_id;
    std::vector<std::pair<int, int>> latest_sorted(latest.begin(), latest.end());
    std::sort(latest_sorted.begin(), latest_sorted.end(),
              [](const auto &a, const auto &b) { return a.second > b.second; });
    for (auto [obj, last] : latest_sorted) {
        if (required.count(last)) continue;
        int anc = obj;
        while (parents.count(anc)) anc = parents.at(anc);
        if (anc == root || obj == camera) {
            add_edge(last, output, "final_object_state");
            required.insert(last);
            visit(last);
        }
    }

    json jnodes = json::array();
    for (size_t i = 0; i < nodes.size(); ++i) {
        json inps = json::array();
        for (const auto &v : nodes[i].args) inps.push_back(v.to_json());
        jnodes.push_back({{"id", static_cast<int>(i)},
                          {"kind", asg1_kind(nodes[i].op)},
                          {"primitive", nodes[i].op},
                          {"label", nodes[i].label},
                          {"inputs", inps}});
    }
    return json{{"format", "ASG1"},
                {"bytes", program.size()},
                {"nodes", jnodes},
                {"edges", edges},
                {"ports", material_meshes_from_nodes(nodes, parents)}};
}

std::string emit_asg1_scene(const std::vector<SceneNode> &nodes, const std::map<int, int> &parents,
                            const std::map<int, int> &overrides) {
    json meshes = material_meshes_from_nodes(nodes, parents);
    std::set<int> ports;
    for (const auto &m : meshes) ports.insert(m["material_id"].get<int>());
    for (auto [mid, col] : overrides) {
        if (!ports.count(mid) || col < 0 || col > 0xffffff) {
            throw GuardError("invalid color or unreachable material port");
        }
    }
    std::string out = "export function createScene(THREE) {\n";
    for (size_t i = 0; i < nodes.size(); ++i) {
        const auto &node = nodes[i];
        std::vector<SceneVal> args = node.args;
        if (auto it = overrides.find(static_cast<int>(i)); it != overrides.end()) {
            SceneVal m;
            m.kind = SceneVal::Kind::Map;
            if (!args.empty() && args[0].kind == SceneVal::Kind::Map) m.mval = args[0].mval;
            SceneVal cv;
            cv.kind = SceneVal::Kind::Int;
            cv.ival = it->second;
            bool replaced = false;
            for (auto &[k, val] : m.mval) {
                if (k == "color") {
                    val = cv;
                    replaced = true;
                    break;
                }
            }
            if (!replaced) m.mval.emplace_back("color", cv);
            args = {std::move(m)};
        }
        std::vector<std::string> vals;
        vals.reserve(args.size());
        for (const auto &a : args) vals.push_back(a.to_js());
        auto join_from = [&](size_t s) {
            std::string r;
            for (size_t k = s; k < vals.size(); ++k) {
                if (k > s) r.push_back(',');
                r += vals[k];
            }
            return r;
        };
        std::string line;
        if (is_constructor_op(node.op)) {
            line = "const n" + std::to_string(i) + "=new THREE." + node.op + "(" + join_from(0) + ");";
        } else if (node.op == "output") {
            line = "return {scene:" + vals[0] + ",camera:" + vals[1] + "};";
        } else if (is_method_op(node.op)) {
            line = vals[0] + "." + node.op + "(" + join_from(1) + ");";
        } else {
            line = vals[0] + "." + node.op + "=" + vals[1] + ";";
        }
        out += "  " + line + "\n";
    }
    out += "}\n";
    return out;
}

/* ==================== Scene Binding (scene_binding.py) ==================== */

const std::unordered_map<std::string, int> &scene_colors() {
    static const std::unordered_map<std::string, int> kColors = {
        {"black", 0x000000},   {"white", 0xffffff},  {"gray", 0x808080},
        {"grey", 0x808080},    {"silver", 0xc0c0c0}, {"red", 0xff0000},
        {"maroon", 0x800000},  {"orange", 0xffa500}, {"gold", 0xffd700},
        {"yellow", 0xffff00},  {"olive", 0x808000},  {"lime", 0x00ff00},
        {"green", 0x008000},   {"teal", 0x008080},   {"cyan", 0x00ffff},
        {"aqua", 0x00ffff},    {"blue", 0x0000ff},   {"navy", 0x000080},
        {"purple", 0x800080},  {"violet", 0xee82ee}, {"magenta", 0xff00ff},
        {"fuchsia", 0xff00ff}, {"pink", 0xffc0cb},   {"brown", 0xa52a2a},
        {"coral", 0xff7f50},   {"salmon", 0xfa8072}, {"turquoise", 0x40e0d0},
        {"ivory", 0xfffff0},   {"indigo", 0x4b0082}, {"lavender", 0xe6e6fa},
    };
    return kColors;
}

std::optional<int> scene_rgb(std::string_view word) {
    if (!word.empty() && word[0] == '#' && (word.size() == 4 || word.size() == 7)) {
        bool ok = true;
        for (size_t i = 1; i < word.size(); ++i) {
            char c = word[i];
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
                ok = false;
                break;
            }
        }
        if (ok) {
            std::string d;
            if (word.size() == 7) d = std::string(word.substr(1));
            else {
                for (size_t i = 1; i < 4; ++i) {
                    d.push_back(word[i]);
                    d.push_back(word[i]);
                }
            }
            return std::stoi(d, nullptr, 16);
        }
    }
    const auto &m = scene_colors();
    if (auto it = m.find(std::string(word)); it != m.end()) return it->second;
    return std::nullopt;
}

bool is_hex_color(std::string_view w) {
    if (w.size() != 4 && w.size() != 7) return false;
    if (w[0] != '#') return false;
    for (size_t i = 1; i < w.size(); ++i) {
        if (!((w[i] >= '0' && w[i] <= '9') || (w[i] >= 'a' && w[i] <= 'f'))) return false;
    }
    return true;
}

std::array<double, 3> rgb_to_hsv(int rgb) {
    double r = ((rgb >> 16) & 255) / 255.0;
    double g = ((rgb >> 8) & 255) / 255.0;
    double b = (rgb & 255) / 255.0;
    double mx = std::max({r, g, b});
    double mn = std::min({r, g, b});
    double v = mx;
    if (mn == mx) return {0.0, 0.0, v};
    double s = (mx - mn) / mx;
    double rc = (mx - r) / (mx - mn);
    double gc = (mx - g) / (mx - mn);
    double bc = (mx - b) / (mx - mn);
    double h = 0.0;
    if (r == mx) h = bc - gc;
    else if (g == mx) h = 2.0 + rc - bc;
    else h = 4.0 + gc - rc;
    h = std::fmod(h / 6.0, 1.0);
    if (h < 0.0) h += 1.0;
    return {h, s, v};
}

bool scene_color_agrees(const std::string &hue, int actual) {
    auto claimed = scene_rgb(hue);
    if (!claimed) return false;
    if (is_hex_color(hue)) return *claimed == actual;
    auto [h, s, v] = rgb_to_hsv(*claimed);
    auto [ah, sat, val] = rgb_to_hsv(actual);
    (void)v;
    if (s < 0.10) {
        if (sat > 0.22) return false;
        if (hue == "white") return val >= 0.8;
        if (hue == "black") return val <= 0.25;
        return 0.15 < val && val < 1.0;
    }
    if (hue == "violet") {
        double deg = ah * 360.0;
        return sat >= 0.13 && val >= 0.12 &&
               ((255.0 <= deg && deg <= 280.0) || (280.0 < deg && deg <= 312.0 && sat <= 0.72));
    }
    double dist = std::abs(ah - h);
    return sat >= 0.13 && val >= 0.12 && std::min(dist, 1.0 - dist) * 360.0 <= 24.0;
}

std::set<std::string> shape_words_for_mesh(const json &mesh) {
    static const std::unordered_map<std::string, std::vector<std::string>> kAliases = {
        {"torus", {"ring"}},
        {"sphere", {"ball"}},
        {"box", {"cube", "cuboid"}},
        {"tetrahedron", {}},
        {"cylinder", {}},
        {"capsule", {}},
        {"cone", {}},
        {"circle", {}},
        {"plane", {}},
        {"octahedron", {}},
        {"dodecahedron", {}},
        {"icosahedron", {}},
    };
    if (!mesh.is_object() || !mesh.contains("geometry") || !mesh["geometry"].is_string()) return {};
    std::string geom = mesh["geometry"].get<std::string>();
    if (geom.size() <= 8 || geom.substr(geom.size() - 8) != "Geometry") return {};
    std::string base = ascii_lower(geom.substr(0, geom.size() - 8));
    std::set<std::string> out = {base};
    if (auto it = kAliases.find(base); it != kAliases.end()) {
        out.insert(it->second.begin(), it->second.end());
    }
    return out;
}

const std::set<std::string> &all_shape_words() {
    static const std::set<std::string> s = {
        "torus",      "ring",        "sphere",     "ball",       "box",
        "cube",       "cuboid",      "tetrahedron","cylinder",   "capsule",
        "cone",       "circle",      "plane",      "octahedron", "dodecahedron",
        "icosahedron"};
    return s;
}

const std::unordered_set<std::string> &diffuse_materials() {
    static const std::unordered_set<std::string> s = {
        "MeshBasicMaterial",   "MeshStandardMaterial", "MeshPhysicalMaterial",
        "MeshPhongMaterial",   "MeshLambertMaterial",  "MeshToonMaterial"};
    return s;
}

std::vector<std::string> scene_tokens(std::string_view prompt) {
    std::string trimmed = trim_ws(prompt);
    if (trimmed.empty() || trimmed.size() > 4096) return {};
    std::string low = ascii_lower(trimmed);
    /* TOKEN = #[\da-fA-F]+\b | [a-zA-Z]+(?:-[a-zA-Z]+)* | [0-9]+ | [^\s] */
    std::vector<std::string> words;
    size_t i = 0;
    const size_t n = low.size();
    while (i < n) {
        if (is_ascii_space(low[i])) {
            ++i;
            continue;
        }
        if (low[i] == '#') {
            size_t j = i + 1;
            while (j < n && is_ascii_hex(low[j])) ++j;
            if (j > i + 1 && (j == n || !(is_ascii_alnum(low[j]) || low[j] == '_'))) {
                words.push_back(low.substr(i, j - i));
                i = j;
                continue;
            }
        }
        if (is_ascii_alpha(low[i])) {
            size_t j = i;
            while (j < n && is_ascii_alpha(low[j])) ++j;
            while (j + 1 < n && low[j] == '-' && is_ascii_alpha(low[j + 1])) {
                ++j;
                while (j < n && is_ascii_alpha(low[j])) ++j;
            }
            words.push_back(low.substr(i, j - i));
            i = j;
            continue;
        }
        if (is_ascii_digit(low[i])) {
            size_t j = i;
            while (j < n && is_ascii_digit(low[j])) ++j;
            words.push_back(low.substr(i, j - i));
            i = j;
            continue;
        }
        /* Single UTF-8 character */
        unsigned char c = static_cast<unsigned char>(low[i]);
        size_t step = 1;
        if ((c & 0xe0u) == 0xc0u && i + 1 < n) step = 2;
        else if ((c & 0xf0u) == 0xe0u && i + 2 < n) step = 3;
        else if ((c & 0xf8u) == 0xf0u && i + 3 < n) step = 4;
        words.push_back(low.substr(i, step));
        i += step;
    }
    if (!words.empty() &&
        (words[0] == "create" || words[0] == "make" || words[0] == "draw" ||
         words[0] == "render" || words[0] == "show")) {
        words[0] = "<render>";
    }
    if (!words.empty() && words.back() == ".") words.pop_back();
    return words;
}

std::vector<std::string> split_hyphen(std::string_view s) {
    std::vector<std::string> out;
    size_t pos = 0;
    while (true) {
        size_t d = s.find('-', pos);
        if (d == std::string_view::npos) {
            out.emplace_back(s.substr(pos));
            break;
        }
        out.emplace_back(s.substr(pos, d - pos));
        pos = d + 1;
    }
    return out;
}

std::optional<json> scene_binding_learn(const std::string &prompt, const json &meshes) {
    auto words = scene_tokens(prompt);
    if (words.empty() || !meshes.is_array() || meshes.empty()) return std::nullopt;
    for (const auto &m : meshes) {
        if (!m.is_object() || !m.contains("material_id") || !m["material_id"].is_number_integer() ||
            m["material_id"].is_boolean()) {
            return std::nullopt;
        }
    }
    for (const auto &w : words) {
        if (w == "not" || w == "without" || w == "neither" || w == "either" || w == "or") {
            return std::nullopt;
        }
    }
    std::map<int, int> owners;
    for (const auto &m : meshes) owners[m["material_id"].get<int>()]++;

    std::set<std::string> shapes;
    std::map<std::string, std::vector<json>> names;
    for (const auto &m : meshes) {
        auto sw = shape_words_for_mesh(m);
        shapes.insert(sw.begin(), sw.end());
        std::string name = ascii_lower(m.value("object", ""));
        if (name.size() >= 2 && std::all_of(name.begin(), name.end(), is_ascii_alpha) && !sw.empty()) {
            names[name].push_back(m);
        }
    }
    for (const auto &w : words) {
        if (all_shape_words().count(w) && !shapes.count(w)) return std::nullopt;
    }

    static const std::unordered_set<std::string> kShades = {
        "pale", "dark", "light", "deep", "bright", "cobalt", "tangerine", "emerald"};
    json ports = json::array();
    std::map<size_t, std::pair<size_t, int>> holes;
    std::set<int> observed;

    for (size_t idx = 0; idx < words.size(); ++idx) {
        if (idx < 1) continue;
        const std::string &noun = words[idx];
        std::string color_w = words[idx - 1];
        auto cparts = split_hyphen(color_w);
        std::string hue = cparts.back();
        if (!scene_rgb(hue).has_value()) continue;
        size_t start = idx - 1;
        if (start > 0 && kShades.count(words[start - 1])) --start;
        std::vector<std::string> spelling(words.begin() + static_cast<ptrdiff_t>(start),
                                          words.begin() + static_cast<ptrdiff_t>(idx));

        std::vector<json> matches;
        std::string authority;
        if (shapes.count(noun)) {
            for (const auto &m : meshes) {
                if (shape_words_for_mesh(m).count(noun)) matches.push_back(m);
            }
            authority = "geometry";
        } else if (names.count(noun)) {
            matches = names[noun];
            authority = "teacher_mesh_name";
        } else {
            continue;
        }
        int rgb_frags = 0;
        for (const auto &sw : spelling) {
            for (const auto &p : split_hyphen(sw)) {
                if (p == "and" || p == "or" || p == "not") return std::nullopt;
                if (scene_rgb(p).has_value()) ++rgb_frags;
            }
        }
        if (rgb_frags > 1) return std::nullopt;
        if (start >= 2 && words[start - 1] == "and" &&
            scene_rgb(split_hyphen(words[start - 2]).back()).has_value()) {
            return std::nullopt;
        }
        if (matches.size() != 1) return std::nullopt;
        const json &mesh = matches[0];
        if (!diffuse_materials().count(mesh.value("material", "")) ||
            !mesh.contains("mesh_id") || !mesh["mesh_id"].is_number_integer() ||
            mesh["mesh_id"].is_boolean()) {
            return std::nullopt;
        }
        int mat_id = mesh["material_id"].get<int>();
        std::string mesh_name = ascii_lower(mesh.value("object", ""));
        if (all_shape_words().count(mesh_name) && !shape_words_for_mesh(mesh).count(mesh_name)) {
            return std::nullopt;
        }
        if (mat_id < 0 || observed.count(mat_id) || owners[mat_id] != 1) return std::nullopt;
        if (!mesh.contains("color") || !mesh["color"].is_number_integer() ||
            mesh["color"].is_boolean()) {
            return std::nullopt;
        }
        int actual = mesh["color"].get<int>();
        if (actual < 0 || actual > 0xffffff || !scene_color_agrees(hue, actual)) return std::nullopt;

        ports.push_back({{"noun", noun},
                         {"grounding", authority},
                         {"geometry", mesh["geometry"]},
                         {"object", mesh_name},
                         {"mesh_id", mesh["mesh_id"]},
                         {"material_id", mat_id},
                         {"teacher_rgb", actual},
                         {"wording", spelling}});
        holes[start] = {spelling.size(), mat_id};
        observed.insert(mat_id);
    }

    if (ports.empty()) {
        bool has_diffuse = false;
        for (const auto &m : meshes) {
            if (!shape_words_for_mesh(m).empty() && m.contains("mesh_id") &&
                m["mesh_id"].is_number_integer() && !m["mesh_id"].is_boolean() &&
                diffuse_materials().count(m.value("material", ""))) {
                has_diffuse = true;
                break;
            }
        }
        bool any_rgb = false;
        for (const auto &w : words) {
            for (const auto &p : split_hyphen(w)) {
                if (scene_rgb(p).has_value()) any_rgb = true;
            }
        }
        if ((words[0] != "generate" && words[0] != "<render>") || words.size() < 3 ||
            !has_diffuse || any_rgb) {
            return std::nullopt;
        }
        auto it_with = std::find(words.begin(), words.end(), "with");
        size_t end_i = (it_with != words.end())
                           ? static_cast<size_t>(std::distance(words.begin(), it_with))
                           : std::min<size_t>(words.size(), 9);
        if (end_i > 9) end_i = 9;
        json title = json::array();
        for (size_t k = 1; k < end_i && title.size() < 8; ++k) title.push_back(words[k]);
        return json{{"schema", SCENE_FIXED_SCHEMA},
                    {"prompt_digest", to_hex(sha256_sv(prompt))},
                    {"template", title},
                    {"ports", json::array()}};
    }

    json tmpl = json::array();
    size_t idx = 0;
    while (idx < words.size()) {
        if (auto it = holes.find(idx); it != holes.end()) {
            tmpl.push_back(it->second.second);
            idx += it->second.first;
        } else {
            tmpl.push_back(words[idx]);
            ++idx;
        }
    }
    return json{{"schema", SCENE_BINDING_SCHEMA}, {"template", tmpl}, {"ports", ports}};
}

std::optional<std::map<int, int>> template_bind(const std::vector<std::string> &words,
                                                const json &descriptor) {
    std::map<int, json> ports;
    std::map<std::vector<std::string>, std::set<int>> colors;
    for (const auto &p : descriptor.at("ports")) {
        int mid = p.at("material_id").get<int>();
        ports[mid] = p;
        std::vector<std::string> w = p.at("wording").get<std::vector<std::string>>();
        colors[w].insert(p.at("teacher_rgb").get<int>());
    }
    std::vector<std::pair<std::vector<std::string>, std::set<int>>> learned_colors(colors.begin(),
                                                                                   colors.end());
    std::stable_sort(learned_colors.begin(), learned_colors.end(),
                     [](const auto &a, const auto &b) { return a.first.size() > b.first.size(); });

    size_t idx = 0;
    std::map<int, int> overrides;
    for (const auto &item : descriptor.at("template")) {
        if (item.is_string()) {
            if (idx >= words.size() || words[idx] != item.get<std::string>()) return std::nullopt;
            ++idx;
        } else {
            int mid = item.get<int>();
            const auto &port = ports.at(mid);
            auto orig = port.at("wording").get<std::vector<std::string>>();
            std::optional<int> val;
            size_t len = 0;
            if (idx + orig.size() <= words.size() &&
                std::equal(orig.begin(), orig.end(), words.begin() + static_cast<ptrdiff_t>(idx))) {
                val = port.at("teacher_rgb").get<int>();
                len = orig.size();
            } else if (idx < words.size() && scene_rgb(words[idx]).has_value()) {
                val = *scene_rgb(words[idx]);
                len = 1;
            } else {
                for (const auto &[form, vals] : learned_colors) {
                    if (idx + form.size() <= words.size() &&
                        std::equal(form.begin(), form.end(),
                                   words.begin() + static_cast<ptrdiff_t>(idx))) {
                        if (vals.size() == 1) val = *vals.begin();
                        len = form.size();
                        break;
                    }
                }
            }
            if (!val.has_value()) return std::nullopt;
            if (*val != port.at("teacher_rgb").get<int>()) overrides[mid] = *val;
            idx += len;
        }
    }
    if (idx != words.size()) return std::nullopt;
    return overrides;
}

/* ==================== Scene Constraints Grammar (scene_constraints.py) ==================== */

struct OutsideGrammar : std::runtime_error {
    OutsideGrammar() : std::runtime_error("OutsideGrammar") {}
};

std::vector<std::string> color_form(std::string_view text) {
    std::string rep = replace_all(text, "-", " ");
    auto ws = split_ws(rep);
    for (auto &w : ws) {
        if (w == "grey") w = "gray";
    }
    return ws;
}

std::string without_article(std::string_view text) {
    for (const char *a : {"the ", "an ", "a "}) {
        size_t len = std::strlen(a);
        if (text.size() >= len && text.substr(0, len) == a) return std::string(text.substr(len));
    }
    return std::string(text);
}

struct ConstraintPortIndex {
    std::map<int, json> ids;
    std::map<std::string, std::set<int>> names;
    std::map<std::vector<std::string>, std::set<int>> spellings;

    explicit ConstraintPortIndex(const json &ports) {
        for (const auto &port : ports) {
            int mid = port.at("material_id").get<int>();
            ids[mid] = port;
            auto aliases = shape_words_for_mesh(port);
            std::string noun = port.at("noun").get<std::string>();
            std::set<std::string> nm = {noun};
            if (aliases.count(noun)) nm.insert(aliases.begin(), aliases.end());
            for (const auto &n : nm) names[n].insert(mid);
            std::string joined;
            for (const auto &w : port.at("wording")) {
                if (!joined.empty()) joined.push_back(' ');
                joined += w.get<std::string>();
            }
            spellings[color_form(joined)].insert(port.at("teacher_rgb").get<int>());
        }
    }

    int role(const std::string &noun) const {
        auto it = names.find(noun);
        if (it == names.end() || it->second.size() != 1) throw OutsideGrammar();
        return *it->second.begin();
    }

    int color(const std::vector<std::string> &words, int mid) const {
        std::string joined;
        for (const auto &w : words) {
            if (!joined.empty()) joined.push_back(' ');
            joined += w;
        }
        auto sp = color_form(joined);
        const auto &port = ids.at(mid);
        std::string pjoined;
        for (const auto &w : port.at("wording")) {
            if (!pjoined.empty()) pjoined.push_back(' ');
            pjoined += w.get<std::string>();
        }
        if (sp == color_form(pjoined)) return port.at("teacher_rgb").get<int>();
        if (sp.size() == 1) {
            if (auto v = scene_rgb(sp[0])) return *v;
        }
        auto it = spellings.find(sp);
        if (it != spellings.end() && it->second.size() == 1) return *it->second.begin();
        throw OutsideGrammar();
    }
};

struct ConstraintTarget {
    std::string type; /* "material" | "fixed surface" */
    int mid = -1;
    std::string surface;
    auto operator<=>(const ConstraintTarget &) const = default;
};

struct ConstraintRel {
    int subject = -1;
    std::string relation;
    ConstraintTarget target;
    auto operator<=>(const ConstraintRel &) const = default;
};

struct ConstraintView {
    bool set = false;
    std::vector<int> fg;
    bool has_goal = false;
    int goal_ring = -1;
    auto operator<=>(const ConstraintView &) const = default;
};

struct ConstraintFrame {
    std::string genre;
    std::map<int, std::map<std::string, std::string>> objects;
    std::map<int, int> colors;
    std::set<ConstraintRel> relations;
    ConstraintView view;
    std::string shadow;
    std::string background;

    bool same_invariant(const ConstraintFrame &o) const {
        return genre == o.genre && objects == o.objects && relations == o.relations &&
               view == o.view && shadow == o.shadow && background == o.background;
    }
};

int parse_constraint_subject(const std::string &text, const ConstraintPortIndex &index,
                             ConstraintFrame &frame) {
    static const std::unordered_map<std::string, std::string> kSize = {
        {"large", "large"}, {"big", "large"}, {"small", "small"},
        {"smaller", "smaller"}, {"larger", "larger"}, {"tiny", "tiny"}};
    static const std::unordered_map<std::string, std::string> kOrient = {
        {"upright", "upright"}, {"vertical", "upright"}, {"horizontal", "horizontal"},
        {"flat", "flat"}, {"tilted", "tilted"}};
    auto words = split_ws(without_article(text));
    if (words.size() < 2) throw OutsideGrammar();
    std::string noun = words.back();
    words.pop_back();
    int mid = index.role(noun);
    if (frame.objects.count(mid)) throw OutsideGrammar();
    std::map<std::string, std::string> attrs;
    std::vector<std::string> col;
    for (const auto &w : words) {
        if (auto it = kSize.find(w); it != kSize.end()) {
            if (attrs.count("size")) throw OutsideGrammar();
            attrs["size"] = it->second;
        } else if (auto it2 = kOrient.find(w); it2 != kOrient.end()) {
            if (attrs.count("orientation")) throw OutsideGrammar();
            attrs["orientation"] = it2->second;
        } else {
            col.push_back(w);
        }
    }
    if (col.empty()) throw OutsideGrammar();
    frame.objects[mid] = attrs;
    frame.colors[mid] = index.color(col, mid);
    return mid;
}

ConstraintTarget parse_constraint_support(const std::string &text, const ConstraintPortIndex &index,
                                          ConstraintFrame &frame) {
    auto words = split_ws(without_article(text));
    if (words.empty()) throw OutsideGrammar();
    if (index.names.count(words.back())) {
        int mid = parse_constraint_subject(text, index, frame);
        return ConstraintTarget{"material", mid, ""};
    }
    if (words.size() > 4) throw OutsideGrammar();
    for (size_t i = 0; i < words.size(); ++i) {
        const auto &w = words[i];
        if (i + 1 == words.size()) {
            if (w.empty() || !std::all_of(w.begin(), w.end(), is_ascii_alpha)) throw OutsideGrammar();
        } else {
            auto parts = split_hyphen(w);
            if (parts.size() > 2 ||
                std::any_of(parts.begin(), parts.end(), [](const std::string &p) {
                    return p.empty() || !std::all_of(p.begin(), p.end(), is_ascii_alpha);
                })) {
                throw OutsideGrammar();
            }
        }
    }
    std::string surf;
    for (size_t i = 0; i < words.size(); ++i) {
        if (i > 0) surf.push_back(' ');
        surf += (words[i] == "grey") ? "gray" : words[i];
    }
    return ConstraintTarget{"fixed surface", -1, surf};
}

std::pair<std::string, int> parse_constraint_relation(const std::string &text,
                                                      const ConstraintPortIndex &index,
                                                      int primary) {
    std::string dir, target;
    if (text == "in front" || text.rfind("in front ", 0) == 0) {
        dir = "front";
        target = (text.size() > 9) ? text.substr(9) : "";
        if (target.rfind("of ", 0) == 0) target = target.substr(3);
    } else if (text == "behind" || text.rfind("behind ", 0) == 0) {
        dir = "behind";
        target = (text.size() > 7) ? text.substr(7) : "";
        if (target.rfind("of ", 0) == 0) target = target.substr(3);
    } else {
        std::string_view rest = text;
        if (rest.rfind("to ", 0) == 0 || rest.rfind("on ", 0) == 0) rest = rest.substr(3);
        else throw OutsideGrammar();
        if (rest == "its right") {
            dir = "right";
        } else if (rest == "its left") {
            dir = "left";
        } else if (rest.rfind("the right ", 0) == 0 || rest.rfind("the left ", 0) == 0) {
            if (rest.rfind("the right ", 0) == 0) {
                dir = "right";
                rest = rest.substr(10);
            } else {
                dir = "left";
                rest = rest.substr(9);
            }
            if (rest.rfind("side ", 0) == 0) rest = rest.substr(5);
            if (rest.rfind("of ", 0) == 0) target = std::string(rest.substr(3));
            else throw OutsideGrammar();
            if (target.empty()) throw OutsideGrammar();
        } else {
            throw OutsideGrammar();
        }
    }
    if (target.empty() || target == "it") return {dir, primary};
    return {dir, index.role(without_article(target))};
}

bool parse_constraint_view(const std::string &text, ConstraintFrame &frame,
                           const std::vector<int> &fg, const ConstraintPortIndex &index) {
    std::string vis;
    bool matched = false;
    for (const char *pfx : {
             "view both objects at a slight angle",   "view both objects at slight angle",
             "view both objects from a slight angle", "view both objects from slight angle",
             "view both subjects at a slight angle",  "view both subjects at slight angle",
             "view both subjects from a slight angle","view both subjects from slight angle",
             "view the scene at a slight angle",      "view the scene at slight angle",
             "view the scene from a slight angle",    "view the scene from slight angle",
             "show both objects at a slight angle",   "show both objects at slight angle",
             "show both objects from a slight angle", "show both objects from slight angle",
             "show both subjects at a slight angle",  "show both subjects at slight angle",
             "show both subjects from a slight angle","show both subjects from slight angle",
             "show the scene at a slight angle",      "show the scene at slight angle",
             "show the scene from a slight angle",    "show the scene from slight angle",
             "frame both objects at a slight angle",  "frame both objects at slight angle",
             "frame both objects from a slight angle","frame both objects from slight angle",
             "frame both subjects at a slight angle", "frame both subjects at slight angle",
             "frame both subjects from a slight angle","frame both subjects from slight angle",
             "frame the scene at a slight angle",     "frame the scene at slight angle",
             "frame the scene from a slight angle",   "frame the scene from slight angle",
             "a slightly angled view",                "slightly angled view",
             "a slightly angled viewpoint",           "slightly angled viewpoint",
             "a slightly angled camera angle",        "slightly angled camera angle"}) {
        size_t len = std::strlen(pfx);
        if (text.size() >= len && text.compare(0, len, pfx) == 0) {
            vis = text.substr(len);
            matched = true;
            break;
        }
    }
    if (!matched) return false;
    if (frame.view.set) throw OutsideGrammar();
    ConstraintView vw;
    vw.set = true;
    vw.fg = fg;
    std::sort(vw.fg.begin(), vw.fg.end());
    if (!vis.empty()) {
        static const std::unordered_set<std::string> kHole = {
            " so the hole is visible",       " so the hole stays visible",
            " so the hole remains visible",  " so that the hole is visible",
            " so that the hole stays visible"," so that the hole remains visible",
            " so the opening is visible",    " so the opening stays visible",
            " so the opening remains visible"," so that the opening is visible",
            " so that the opening stays visible"," so that the opening remains visible",
            " to show the hole",             " to reveal the hole",
            " to show the opening",          " to reveal the opening",
            " with the hole visible",        " with the opening visible"};
        if (!kHole.count(vis)) throw OutsideGrammar();
        std::vector<int> rings;
        for (int mid : fg) {
            std::string g = index.ids.at(mid).at("geometry").get<std::string>();
            if (g == "TorusGeometry" || g == "RingGeometry") rings.push_back(mid);
        }
        if (rings.size() != 1) throw OutsideGrammar();
        vw.has_goal = true;
        vw.goal_ring = rings[0];
    }
    frame.view = std::move(vw);
    return true;
}

ConstraintFrame parse_constraint_frame(const std::vector<std::string> &tokens,
                                       const ConstraintPortIndex &index) {
    std::string text;
    for (size_t i = 0; i < tokens.size(); ++i) {
        if (i > 0) text.push_back(' ');
        text += tokens[i];
    }
    /* HEAD: <render> (?:a |an )?(?P<genre>(?:studio )?(?:still life|still-life|scene))(?: : | (?:with|of) | (?=[.;])|$) */
    if (text.rfind("<render> ", 0) != 0) throw OutsideGrammar();
    size_t pos = 9;
    if (text.compare(pos, 2, "a ") == 0) pos += 2;
    else if (text.compare(pos, 3, "an ") == 0) pos += 3;
    std::string genre;
    for (const char *g : {"studio still life", "studio still-life", "studio scene",
                          "still life", "still-life", "scene"}) {
        size_t len = std::strlen(g);
        if (text.compare(pos, len, g) == 0) {
            genre = replace_all(g, "-", " ");
            pos += len;
            break;
        }
    }
    if (genre.empty()) throw OutsideGrammar();
    if (text.compare(pos, 3, " : ") == 0) pos += 3;
    else if (text.compare(pos, 6, " with ") == 0) pos += 6;
    else if (text.compare(pos, 4, " of ") == 0) pos += 4;
    else if (pos == text.size()) {
    } else if (text.compare(pos, 2, " .") == 0 || text.compare(pos, 2, " ;") == 0) {
        ++pos;
    } else {
        throw OutsideGrammar();
    }

    std::string remaining = text.substr(pos);
    if (remaining.rfind(". ", 0) == 0 || remaining.rfind("; ", 0) == 0) {
        remaining = remaining.substr(2);
    }

    /* Split remaining on " . " or " ; " */
    std::vector<std::string> clauses;
    {
        size_t start = 0;
        for (size_t i = 0; i + 2 < remaining.size();) {
            if (remaining[i] == ' ' && (remaining[i + 1] == '.' || remaining[i + 1] == ';') &&
                remaining[i + 2] == ' ') {
                clauses.push_back(remaining.substr(start, i - start));
                i += 3;
                start = i;
            } else {
                ++i;
            }
        }
        clauses.push_back(remaining.substr(start));
    }
    if (clauses.size() < 2) throw OutsideGrammar();

    ConstraintFrame frame;
    frame.genre = genre;

    /* Clause 0: split on ON_SURFACE */
    size_t surf_pos = std::string::npos;
    size_t surf_len = 0;
    for (const char *os : {" stands on ", " standing on ", " rests on ", " resting on ",
                           " sits on ", " sitting on ", " is on ", " on "}) {
        size_t f = clauses[0].find(os);
        if (f != std::string::npos && (surf_pos == std::string::npos || f < surf_pos)) {
            surf_pos = f;
            surf_len = std::strlen(os);
        }
    }
    if (surf_pos == std::string::npos) throw OutsideGrammar();
    int primary = parse_constraint_subject(clauses[0].substr(0, surf_pos), index, frame);
    ConstraintTarget surface =
        parse_constraint_support(clauses[0].substr(surf_pos + surf_len), index, frame);
    frame.relations.insert(ConstraintRel{primary, "on", surface});

    /* Clause 1: POSITION + RELATION_START */
    std::string c1 = clauses[1];
    size_t p_len = 0;
    for (const char *p : {"put ", "place ", "position ", "set "}) {
        if (c1.rfind(p, 0) == 0) {
            p_len = std::strlen(p);
            break;
        }
    }
    if (p_len == 0) throw OutsideGrammar();
    std::string after_pos = c1.substr(p_len);

    size_t rel_pos = std::string::npos;
    for (size_t i = 0; i + 1 < after_pos.size(); ++i) {
        if (after_pos[i] != ' ') continue;
        std::string_view r(after_pos.data() + i + 1, after_pos.size() - i - 1);
        auto word_end = [&](size_t l) { return l == r.size() || !is_ascii_alnum(r[l]); };
        bool hit = (r.rfind("in front", 0) == 0 && word_end(8)) ||
                   (r.rfind("behind", 0) == 0 && word_end(6)) ||
                   (r.rfind("to right", 0) == 0 && word_end(8)) ||
                   (r.rfind("to left", 0) == 0 && word_end(7)) ||
                   (r.rfind("to the right", 0) == 0 && word_end(12)) ||
                   (r.rfind("to the left", 0) == 0 && word_end(11)) ||
                   (r.rfind("to its right", 0) == 0 && word_end(12)) ||
                   (r.rfind("to its left", 0) == 0 && word_end(11));
        if (hit) {
            rel_pos = i;
            break;
        }
    }
    if (rel_pos == std::string::npos) throw OutsideGrammar();
    int secondary = parse_constraint_subject(after_pos.substr(0, rel_pos), index, frame);
    std::string rel_str = after_pos.substr(rel_pos + 1);

    std::set<std::string> axes;
    size_t rp = 0;
    while (true) {
        size_t ap = rel_str.find(" and ", rp);
        std::string item = (ap == std::string::npos) ? rel_str.substr(rp)
                                                     : rel_str.substr(rp, ap - rp);
        auto [dir, target] = parse_constraint_relation(item, index, primary);
        std::string axis = (dir == "front" || dir == "behind") ? "depth" : "side";
        if (target != primary || !axes.insert(axis).second) throw OutsideGrammar();
        frame.relations.insert(ConstraintRel{secondary, dir, ConstraintTarget{"material", target, ""}});
        if (ap == std::string::npos) break;
        rp = ap + 5;
    }
    if (auto it = frame.objects[secondary].find("size");
        it != frame.objects[secondary].end() &&
        (it->second == "smaller" || it->second == "larger")) {
        frame.relations.insert(ConstraintRel{secondary, it->second + " than",
                                             ConstraintTarget{"material", primary, ""}});
    }

    /* Presentation clauses (clauses[2..]) */
    for (size_t ci = 2; ci < clauses.size(); ++ci) {
        std::string sent = clauses[ci];
        if (sent.rfind("use ", 0) == 0) sent = sent.substr(4);
        /* Split on " , and " | " , " | " and " */
        std::vector<std::string> parts;
        size_t s0 = 0;
        for (size_t i = 0; i < sent.size();) {
            if (sent.compare(i, 7, " , and ") == 0) {
                parts.push_back(sent.substr(s0, i - s0));
                i += 7;
                s0 = i;
            } else if (sent.compare(i, 3, " , ") == 0) {
                parts.push_back(sent.substr(s0, i - s0));
                i += 3;
                s0 = i;
            } else if (sent.compare(i, 5, " and ") == 0) {
                parts.push_back(sent.substr(s0, i - s0));
                i += 5;
                s0 = i;
            } else {
                ++i;
            }
        }
        parts.push_back(sent.substr(s0));
        for (const auto &cl : parts) {
            std::string sh;
            if (cl == "soft shadow" || cl == "soft shadows" || cl == "a soft shadow" ||
                cl == "a soft shadows")
                sh = "soft";
            else if (cl == "hard shadow" || cl == "hard shadows" || cl == "a hard shadow" ||
                     cl == "a hard shadows")
                sh = "hard";
            if (!sh.empty() && frame.shadow.empty()) {
                frame.shadow = sh;
                continue;
            }
            std::string bg;
            for (const char *tone : {"cool", "warm", "neutral"}) {
                std::string t(tone);
                if (cl == t + " background" || cl == t + " backdrop" ||
                    cl == "a " + t + " background" || cl == "a " + t + " backdrop" ||
                    cl == t + "-toned background" || cl == t + "-toned backdrop" ||
                    cl == "a " + t + "-toned background" || cl == "a " + t + "-toned backdrop") {
                    bg = t;
                    break;
                }
            }
            if (!bg.empty() && frame.background.empty()) {
                frame.background = bg;
                continue;
            }
            if (!parse_constraint_view(cl, frame, {primary, secondary}, index)) {
                throw OutsideGrammar();
            }
        }
    }
    return frame;
}

std::optional<std::pair<std::map<int, int>, json>> scene_constraints_equivalent(
    const std::vector<std::string> &tokens, const json &descriptor) {
    ConstraintPortIndex index(descriptor.at("ports"));
    std::vector<std::string> original;
    for (const auto &entry : descriptor.at("template")) {
        if (entry.is_number_integer()) {
            for (const auto &w : index.ids.at(entry.get<int>()).at("wording")) {
                original.push_back(w.get<std::string>());
            }
        } else if (entry.is_string()) {
            original.push_back(entry.get<std::string>());
        }
    }
    ConstraintFrame src, req;
    try {
        src = parse_constraint_frame(original, index);
        req = parse_constraint_frame(tokens, index);
    } catch (const OutsideGrammar &) {
        return std::nullopt;
    }
    if (!src.same_invariant(req) || src.colors.size() != req.colors.size()) return std::nullopt;
    for (const auto &[k, _] : src.colors) {
        if (!req.colors.count(k)) return std::nullopt;
    }
    std::map<int, int> changes;
    for (const auto &[mid, col] : req.colors) {
        if (col != index.ids.at(mid).at("teacher_rgb").get<int>()) changes[mid] = col;
    }
    json roles = json::array();
    for (const auto &[mid, attrs] : req.objects) {
        const auto &p = index.ids.at(mid);
        json obj = {{"noun", p["noun"]},
                    {"mesh_id", p["mesh_id"]},
                    {"material_id", mid},
                    {"geometry", p["geometry"]},
                    {"requested_rgb", req.colors.at(mid)}};
        for (const auto &[ak, av] : attrs) obj[ak] = av;
        roles.push_back(std::move(obj));
    }
    json rels = json::array();
    for (const auto &r : req.relations) {
        json tval = (r.target.type == "material") ? json(r.target.mid) : json(r.target.surface);
        rels.push_back({{"subject", r.subject},
                        {"relation", r.relation},
                        {"target_type", r.target.type},
                        {"target", tval}});
    }
    json view_j = nullptr;
    if (req.view.set) {
        json goal_j = nullptr;
        if (req.view.has_goal) goal_j = json::array({"opening visible", req.view.goal_ring});
        view_j = json::array({"slight angle", req.view.fg, goal_j});
    }
    json ev = {{"kind", "typed_constraints"},
               {"scene", req.genre},
               {"objects", roles},
               {"relations", rels},
               {"view", view_j},
               {"shadow", req.shadow.empty() ? json(nullptr) : json(req.shadow)},
               {"background", req.background.empty() ? json(nullptr) : json(req.background)}};
    return std::make_pair(std::move(changes), std::move(ev));
}

std::optional<std::pair<std::map<int, int>, json>> scene_bind_with_evidence(
    const std::string &prompt, const json &descriptor) {
    auto words = scene_tokens(prompt);
    if (words.empty() || !descriptor.is_object()) return std::nullopt;
    std::string schema = descriptor.value("schema", "");
    if (schema == SCENE_FIXED_SCHEMA) {
        if (descriptor.value("prompt_digest", "") == to_hex(sha256_sv(prompt))) {
            return std::make_pair(std::map<int, int>{}, json{{"kind", "fixed_composition"}});
        }
        return std::nullopt;
    }
    if (schema != SCENE_BINDING_SCHEMA) return std::nullopt;
    if (auto ov = template_bind(words, descriptor)) {
        return std::make_pair(std::move(*ov), json{{"kind", "material_template"}});
    }
    return scene_constraints_equivalent(words, descriptor);
}

/* ==================== SCN1 Container & Scene Memory Projection ==================== */

json scene_contract(const std::string &prompt_sha, int width, int height) {
    return json{{"domain", "scene_generation"},
                {"operation", SCENE_OP},
                {"source_context", prompt_sha},
                {"canvas", json::array({width, height})},
                {"format", "three187-scene-v1"}};
}

Bytes pack_scn1(const std::string &prompt, int width, int height, const json &binding,
                const Bytes &program) {
    std::string raw = canonical_json_cpp(binding);
    if (raw.size() > SCENE_MAX_DESCRIPTOR || program.empty() || program.size() >= SCENE_MAX_IMAGE) {
        throw GuardError("Scene descriptor or program exceeds its size limit");
    }
    Bytes meta = zlib_compress_default(reinterpret_cast<const uint8_t *>(raw.data()), raw.size());
    Digest psha = sha256_sv(prompt);
    Bytes blob;
    blob.reserve(SCENE_HEADER_SIZE + meta.size() + program.size());
    blob.insert(blob.end(), {'S', 'C', 'N', '1'});
    blob.push_back(static_cast<uint8_t>((width >> 8) & 0xff));
    blob.push_back(static_cast<uint8_t>(width & 0xff));
    blob.push_back(static_cast<uint8_t>((height >> 8) & 0xff));
    blob.push_back(static_cast<uint8_t>(height & 0xff));
    uint32_t mlen = static_cast<uint32_t>(meta.size());
    blob.push_back(static_cast<uint8_t>((mlen >> 24) & 0xff));
    blob.push_back(static_cast<uint8_t>((mlen >> 16) & 0xff));
    blob.push_back(static_cast<uint8_t>((mlen >> 8) & 0xff));
    blob.push_back(static_cast<uint8_t>(mlen & 0xff));
    blob.insert(blob.end(), psha.begin(), psha.end());
    blob.insert(blob.end(), meta.begin(), meta.end());
    blob.insert(blob.end(), program.begin(), program.end());
    if (blob.size() > SCENE_MAX_IMAGE) throw GuardError("Packed scene exceeds its size limit");
    return blob;
}

struct Scn1Decoded {
    json contract;
    json binding;
    Bytes program;
};

Scn1Decoded decode_scn1(const Bytes &blob) {
    if (blob.size() <= SCENE_HEADER_SIZE || blob.size() > SCENE_MAX_IMAGE) {
        throw GuardError("Invalid scene record size");
    }
    if (std::memcmp(blob.data(), "SCN1", 4) != 0) throw GuardError("Invalid scene image");
    int width = (static_cast<int>(blob[4]) << 8) | blob[5];
    int height = (static_cast<int>(blob[6]) << 8) | blob[7];
    uint32_t mlen = (static_cast<uint32_t>(blob[8]) << 24) |
                    (static_cast<uint32_t>(blob[9]) << 16) |
                    (static_cast<uint32_t>(blob[10]) << 8) | blob[11];
    if (mlen == 0 || mlen >= blob.size() - SCENE_HEADER_SIZE) {
        throw GuardError("Invalid scene image");
    }
    std::string prompt_sha = to_hex(blob.data() + 12, 32);
    Bytes raw = zlib_decompress_exact(blob.data() + SCENE_HEADER_SIZE, mlen, SCENE_MAX_DESCRIPTOR);
    json binding = json::parse(raw.begin(), raw.end());
    Bytes program(blob.begin() + static_cast<ptrdiff_t>(SCENE_HEADER_SIZE + mlen), blob.end());
    return Scn1Decoded{scene_contract(prompt_sha, width, height), std::move(binding),
                       std::move(program)};
}

Bytes read_scene_blob_strict(const std::filesystem::path &dir, const std::string &key) {
    if (!is_hex64(key)) throw GuardError("Invalid scene key");
    int dfd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (dfd < 0) throw GuardError("Cannot open scene directory");
    std::string fname = key + ".bin";
    int fd = ::openat(dfd, fname.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    ::close(dfd);
    if (fd < 0) throw GuardError("Cannot open scene operand file");
    struct Guard {
        int f;
        ~Guard() { ::close(f); }
    } g{fd};
    struct stat st {};
    if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size <= 0 ||
        static_cast<size_t>(st.st_size) > SCENE_MAX_IMAGE) {
        throw GuardError("Invalid scene operand file type or size");
    }
    Bytes data(static_cast<size_t>(st.st_size));
    size_t got = 0;
    while (got < data.size()) {
        ssize_t n = ::read(fd, data.data() + got, data.size() - got);
        if (n < 0) {
            if (errno == EINTR) continue;
            throw GuardError("Failed reading scene operand file");
        }
        if (n == 0) break;
        got += static_cast<size_t>(n);
    }
    uint8_t extra = 0;
    if (got != data.size() || ::read(fd, &extra, 1) > 0 ||
        to_hex(sha256_bytes(data.data(), data.size())) != key) {
        throw GuardError("Scene operand file failed its SHA-256 check");
    }
    return data;
}

Bytes load_scene_payload(anpm_store *store, const std::filesystem::path &store_dir,
                         const std::string &key) {
    Bytes key_bytes;
    if (!is_hex64(key) || !from_hex(key, key_bytes) || key_bytes.size() != 32) {
        throw GuardError("Invalid scene key");
    }
    uint8_t *cached = nullptr;
    size_t clen = 0;
    if (anpm_store_aux_get(store, "scene_payloads", key_bytes.data(), &cached, &clen) == 1 &&
        cached) {
        Bytes out(cached, cached + clen);
        anpm_store_free(cached);
        return out;
    }
    Bytes blob = read_scene_blob_strict(store_dir / SCENE_FOLDER, key);
    (void)anpm_store_aux_put(store, "scene_payloads", key_bytes.data(), blob.data(), blob.size(), 0);
    return blob;
}

std::string scene_description(const json &binding, const std::string &key) {
    std::vector<std::string> words;
    for (const auto &tok : binding.at("template")) {
        if (!tok.is_string()) break;
        std::string s = tok.get<std::string>();
        if (s == "<render>" || (words.empty() && (s == "a" || s == "an" || s == "the"))) continue;
        auto parts = split_hyphen(s);
        bool alpha_hy = !parts.empty() &&
                        std::all_of(parts.begin(), parts.end(), [](const std::string &p) {
                            return !p.empty() && std::all_of(p.begin(), p.end(), is_ascii_alpha);
                        });
        if (!alpha_hy) break;
        if (words.size() == 12 ||
            (!words.empty() && (s == "looking" || s == "standing" || s == "resting" || s == "facing"))) {
            break;
        }
        words.push_back(std::move(s));
    }
    auto it_with = std::find(words.begin(), words.end(), "with");
    if (it_with != words.end() &&
        static_cast<size_t>(std::distance(it_with + 1, words.end())) <= 3) {
        words.erase(it_with, words.end());
    }
    static const std::unordered_set<std::string> kTrail = {"a", "an", "the", "with", "on", "to", "of"};
    while (!words.empty() && kTrail.count(words.back())) words.pop_back();
    std::string lead;
    for (size_t i = 0; i < words.size(); ++i) {
        if (i > 0) lead.push_back(' ');
        lead += words[i];
    }
    if (lead.empty()) lead = "Compiled scene";
    else lead[0] = static_cast<char>(std::toupper(static_cast<unsigned char>(lead[0])));

    const auto &ports = binding.at("ports");
    if (!ports.empty()) {
        auto fmt_role = [](const json &p) {
            std::string r;
            for (const auto &w : p.at("wording")) {
                if (!r.empty()) r.push_back(' ');
                r += w.get<std::string>();
            }
            if (!r.empty()) r.push_back(' ');
            r += p.at("noun").get<std::string>();
            return r;
        };
        std::string roles = fmt_role(ports[0]);
        if (ports.size() > 1) roles += ", " + fmt_role(ports.back());
        lead += " \xc2\xb7 " + roles;
    }
    std::string prefix = rtrim_ws(utf8_prefix_chars(lead, 120));
    return prefix + " \xc2\xb7 " + key.substr(0, 8);
}

json project_scene_memory(const std::string &key, const Bytes &blob,
                          const std::optional<json> &expected_ctx) {
    Scn1Decoded dec = decode_scn1(blob);
    if (expected_ctx && dec.contract != *expected_ctx) {
        throw GuardError("Scene operand contract differs from the admission");
    }
    auto [nodes, parents] = unpack_asg1(dec.program);
    json graph = inspect_asg1_nodes(dec.program, nodes, parents);

    auto &jnodes = graph["nodes"];
    std::map<int, std::vector<std::string>> owners;
    for (const auto &item : graph["ports"]) {
        int mid = item["mesh_id"].get<int>();
        const auto &mesh = jnodes[static_cast<size_t>(mid)];
        std::string lbl = mesh["label"].get<std::string>();
        if (lbl.empty()) lbl = "mesh " + std::to_string(mid);
        for (const auto &ref : mesh["inputs"]) owners[ref["ref"].get<int>()].push_back(lbl);
    }

    for (size_t i = 0; i < nodes.size(); ++i) {
        auto &jn = jnodes[i];
        const auto &sn = nodes[i];
        std::string hex_spaced;
        static constexpr char kHex[] = "0123456789abcdef";
        for (size_t k = 0; k < sn.encoded_bytes; ++k) {
            if (k > 0) hex_spaced.push_back(' ');
            uint8_t b = dec.program[sn.packed_offset + k];
            hex_spaced.push_back(kHex[(b >> 4) & 0x0f]);
            hex_spaced.push_back(kHex[b & 0x0f]);
        }
        jn["opcode"] = static_cast<int>(sn.opcode);
        jn["packed_offset"] = sn.packed_offset;
        jn["encoded_bytes"] = sn.encoded_bytes;
        jn["hex"] = hex_spaced;

        std::string op = sn.op;
        std::string family, title;
        if (op == "output") {
            family = "return";
            title = "Return scene and camera";
        } else if (is_mutation_op(op)) {
            family = is_method_op(op) ? "call" : "set";
            const auto &recv = jnodes[static_cast<size_t>(jn["inputs"][0]["ref"].get<int>())];
            std::string rlbl = recv["label"].get<std::string>();
            if (rlbl.empty()) {
                rlbl = recv["primitive"].get<std::string>() + " #" +
                       std::to_string(recv["id"].get<int>());
            }
            title = rlbl + " \xc2\xb7 " + op;
        } else {
            family = "construct";
            std::string name = jn["label"].get<std::string>();
            if (name.empty()) {
                const auto &lbls = owners[static_cast<int>(i)];
                for (size_t k = 0; k < lbls.size() && k < 2; ++k) {
                    if (k > 0) name += ", ";
                    name += lbls[k];
                }
            }
            title = name.empty() ? op : (name + " \xc2\xb7 " + op);
        }
        jn["family"] = family;
        jn["title"] = title;
    }

    if (!dec.binding.is_object() || !dec.binding.contains("ports") ||
        !dec.binding["ports"].is_array() || !dec.binding.contains("template") ||
        !dec.binding["template"].is_array()) {
        throw GuardError("Malformed scene binding directory");
    }
    std::map<std::pair<int, int>, size_t> editable;
    for (size_t idx = 0; idx < graph["ports"].size(); ++idx) {
        const auto &p = graph["ports"][idx];
        editable[{p["mesh_id"].get<int>(), p["material_id"].get<int>()}] = idx;
    }
    std::set<std::pair<int, int>> seen;
    for (const auto &p : dec.binding["ports"]) {
        std::pair<int, int> pair{p.at("mesh_id").get<int>(), p.at("material_id").get<int>()};
        auto it = editable.find(pair);
        if (it == editable.end() || !seen.insert(pair).second) {
            throw GuardError("A binding does not match its compiled material and mesh");
        }
        auto &actual = graph["ports"][it->second];
        if (actual["color"] != p.at("teacher_rgb") || p.at("geometry") != actual["geometry"] ||
            !p.at("noun").is_string() || !p.at("wording").is_array()) {
            throw GuardError("A binding does not match its compiled material and mesh");
        }
        for (const auto &w : p["wording"]) {
            if (!w.is_string()) {
                throw GuardError("A binding does not match its compiled material and mesh");
            }
        }
        actual["noun"] = p["noun"];
        actual["wording"] = p["wording"];
        actual["grounding"] = p.value("grounding", json(nullptr));
        actual["bound"] = true;
    }

    const auto &returned = jnodes.back();
    int scene_id = returned["inputs"][0]["ref"].get<int>();
    int camera_id = returned["inputs"][1]["ref"].get<int>();
    graph["id"] = key;
    graph["packed_bytes"] = blob.size();
    graph["title"] = scene_description(dec.binding, key);
    graph["fixed_composition"] = (dec.binding.value("schema", "") == SCENE_FIXED_SCHEMA);
    graph["output"] = returned["id"];
    graph["scene_id"] = scene_id;
    graph["camera_id"] = camera_id;
    graph["contract"] = dec.contract;
    return graph;
}

std::vector<std::string> list_scene_bin_keys(const std::filesystem::path &dir) {
    std::vector<std::string> keys;
    if (!std::filesystem::is_directory(dir)) return keys;
    for (const auto &it : std::filesystem::directory_iterator(dir)) {
        std::string name = it.path().filename().string();
        if (name.size() == 68 && name.substr(64) == ".bin" &&
            is_hex64(std::string_view(name).substr(0, 64))) {
            keys.push_back(name.substr(0, 64));
        }
    }
    std::sort(keys.begin(), keys.end());
    return keys;
}

struct SceneHit {
    std::string key;
    Bytes program;
    std::map<int, int> overrides;
    json evidence;
};

std::optional<SceneHit> try_restated_material(anpm_store *store,
                                              const std::filesystem::path &store_dir,
                                              const std::string &prompt, int width, int height,
                                              const std::string &parent_run,
                                              const std::string &conversation_id) {
    if (parent_run.empty() || conversation_id.empty()) return std::nullopt;
    auto words = scene_tokens(prompt);
    if (words.empty()) return std::nullopt;
    static const std::unordered_set<std::string> kBlock = {
        "new", "fresh", "another", "different", "if", "unless", "not", "except"};
    for (const auto &w : words) {
        if (kBlock.count(w)) return std::nullopt;
    }
    try {
        std::filesystem::path folder(parent_run);
        Bytes inf_raw = read_file_bounded(folder / "inference.json", 4u << 20);
        json inf = json::parse(inf_raw.begin(), inf_raw.end());
        if (!inf.contains("scene_revision") || !inf["scene_revision"].is_object()) return std::nullopt;
        json old = inf["scene_revision"];
        if (old.value("conversation_id", "") != conversation_id) return std::nullopt;
        json rev_copy = old;
        std::string rev_id = rev_copy.value("revision_id", "");
        rev_copy.erase("revision_id");
        if (rev_copy.value("schema", 0) != 1 ||
            to_hex(sha256_sv(canonical_json_cpp(rev_copy))) != rev_id) {
            return std::nullopt;
        }
        Bytes png_bytes = read_file_bounded(folder / "scene.png", 16u << 20);
        if (to_hex(sha256_bytes(png_bytes.data(), png_bytes.size())) != old.value("png_sha256", "")) {
            return std::nullopt;
        }
        if (old.value("width", 0) != width || old.value("height", 0) != height) return std::nullopt;
        std::string gid = old.value("graph_id", "");
        if (!is_hex64(gid)) return std::nullopt;
        Scn1Decoded dec = decode_scn1(load_scene_payload(store, store_dir, gid));
        auto marker = store_lookup_execution_cpp(store, dec.contract);
        if (!marker || (*marker)["program"] != json::array({SCENE_OP, gid})) return std::nullopt;
        if (dec.binding.value("schema", "") != SCENE_BINDING_SCHEMA ||
            to_hex(sha256_bytes(dec.program.data(), dec.program.size())) != old.value("source_id", "")) {
            return std::nullopt;
        }
        auto current = template_bind(words, dec.binding);
        if (!current) return std::nullopt;

        std::set<int> permitted;
        for (const auto &p : dec.binding["ports"]) permitted.insert(p["material_id"].get<int>());
        std::map<int, int> previous;
        for (const auto &row : old.at("overrides")) {
            int mid = row.at("material_id").get<int>();
            int col = row.at("rgb").get<int>();
            if (!permitted.count(mid) || previous.count(mid) || col < 0 || col > 0xffffff) {
                return std::nullopt;
            }
            previous[mid] = col;
        }
        Bytes mod_bytes = read_file_bounded(folder / "scene.mjs", 1u << 20);
        if (to_hex(sha256_bytes(mod_bytes.data(), mod_bytes.size())) !=
            old.value("module_sha256", "")) {
            return std::nullopt;
        }
        auto [nodes, parents] = unpack_asg1(dec.program);
        json owners = material_meshes_from_nodes(nodes, parents);
        json changes = json::array();
        for (const auto &port : dec.binding["ports"]) {
            int key = port["material_id"].get<int>();
            int base = port["teacher_rgb"].get<int>();
            int before = previous.count(key) ? previous[key] : base;
            int after = current->count(key) ? (*current)[key] : base;
            if (before == after) continue;
            std::vector<json> uses;
            for (const auto &m : owners) {
                if (m["material_id"].get<int>() == key) uses.push_back(m);
            }
            if (uses.size() != 1 || uses[0]["mesh_id"] != port["mesh_id"] ||
                uses[0]["color"].get<int>() != base) {
                return std::nullopt;
            }
            changes.push_back({{"material_id", key},
                               {"mesh_id", port["mesh_id"]},
                               {"noun", port["noun"]},
                               {"before_rgb", before},
                               {"after_rgb", after}});
        }
        if (changes.size() > 1) return std::nullopt;
        json evidence = {{"kind", "conversation_material_template"},
                         {"parent_revision", rev_id},
                         {"changed_ports", changes},
                         {"preserved_ports", dec.binding["ports"].size() - changes.size()}};
        return SceneHit{gid, std::move(dec.program), std::move(*current), std::move(evidence)};
    } catch (const std::exception &) {
        return std::nullopt;
    }
}

std::pair<std::optional<json>, std::string> scene_pathways_lookup(
    anpm_store *store, const std::filesystem::path &store_dir, const std::string &prompt,
    int width, int height, std::vector<std::string> *candidates_out,
    const std::optional<std::pair<std::string, std::string>> &revision) {
    std::string source_id = to_hex(sha256_sv(prompt));
    json ctx = scene_contract(source_id, width, height);
    std::vector<SceneHit> selected;

    if (revision) {
        if (auto parent = try_restated_material(store, store_dir, prompt, width, height,
                                                revision->first, revision->second)) {
            selected.push_back(std::move(*parent));
        }
    }

    if (selected.empty()) {
        auto marker = store_lookup_execution_cpp(store, ctx);
        if (marker) {
            const auto &ops = marker->at("program");
            if (!ops.is_array() || ops.size() != 2 || ops[0] != SCENE_OP || !ops[1].is_string() ||
                !is_hex64(ops[1].get<std::string>())) {
                throw GuardError("Invalid admitted scene marker");
            }
            std::string key = ops[1].get<std::string>();
            Scn1Decoded dec = decode_scn1(load_scene_payload(store, store_dir, key));
            if (dec.contract != ctx) {
                throw GuardError("Scene checkpoint does not belong to its marker");
            }
            if (auto m = scene_bind_with_evidence(prompt, dec.binding)) {
                selected.push_back(
                    SceneHit{key, std::move(dec.program), std::move(m->first), std::move(m->second)});
            }
        }
    }

    if (selected.empty()) {
        auto keys = list_scene_bin_keys(store_dir / SCENE_FOLDER);
        for (const auto &key : keys) {
            Scn1Decoded dec = decode_scn1(load_scene_payload(store, store_dir, key));
            auto marker = store_lookup_execution_cpp(store, dec.contract);
            if (!marker || (*marker)["program"] != json::array({SCENE_OP, key})) continue;
            if (dec.contract["canvas"] == json::array({width, height})) {
                if (candidates_out) candidates_out->push_back(key);
                if (auto m = scene_bind_with_evidence(prompt, dec.binding)) {
                    selected.push_back(SceneHit{key, std::move(dec.program), std::move(m->first),
                                                std::move(m->second)});
                }
            }
        }
    }

    if (selected.size() != 1) {
        return {std::nullopt, selected.empty() ? "No admitted scene binds every requested feature."
                                               : "Several admitted scenes match this request."};
    }

    const auto &hit = selected[0];
    auto [nodes, parents] = unpack_asg1(hit.program);
    json structure = inspect_asg1_nodes(hit.program, nodes, parents);
    std::string js = emit_asg1_scene(nodes, parents, hit.overrides);
    json ov_arr = json::array();
    for (const auto &[mid, rgb] : hit.overrides) {
        ov_arr.push_back({{"material_id", mid}, {"rgb", rgb}});
    }
    json out = {{"answer", js},
                {"graph_id", hit.key},
                {"graph_bytes", hit.program.size()},
                {"nodes", structure["nodes"]},
                {"edges", structure["edges"]},
                {"ports", structure["ports"]},
                {"binding_evidence", hit.evidence},
                {"overrides", ov_arr}};
    return {std::move(out), ""};
}

} // namespace

} // namespace anpm::grounded_detail

/* ==================== Exported C ABI (Oven Composition & Scene Bridge/Memory) ==================== */

using namespace anpm::grounded_detail;

extern "C" {

int anpm_oven_compose(const char *store_path, const char *prompt, const char *image_json,
                      char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt || !json_out) {
            set_error("Null argument to anpm_oven_compose");
            return -1;
        }
        std::string pstr = trim_ws(prompt);
        std::optional<std::string> target;
        if (pstr == "C" || pstr == "F") target = pstr;
        else target = oven_bind_cpp(prompt);
        if (!target) {
            *json_out = dup_string(
                json{{"answer", nullptr},
                     {"reason", "Request does not bind an oven temperature target unit"}}
                    .dump());
            return 0;
        }
        ImageInput img = parse_image_json(image_json);
        StoreHandle store(store_path);
        OvenComposeOut res =
            oven_compose_cpp(store.ptr, store.path, img, *target, img.qualification, img.allow_direct);
        json out = {{"answer", res.answer ? json(*res.answer) : json(nullptr)},
                    {"trace", res.trace},
                    {"lines", res.has_lines ? ocr_lines_to_json(res.lines) : json(nullptr)},
                    {"reason", res.reason}};
        *json_out = dup_string(out.dump());
        return res.answer.has_value() ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_scene_edit_intent(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt) {
            set_error("Null prompt to anpm_scene_edit_intent");
            return -1;
        }
        bool is_edit = scene_is_edit_request_cpp(prompt);
        if (json_out) {
            *json_out = dup_string(json{{"is_edit", is_edit}, {"prompt", prompt}}.dump());
        }
        return is_edit ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_scene_memory_lookup(const char *store_path, const char *spec_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !spec_json || !json_out) {
            set_error("Null argument to anpm_scene_memory_lookup");
            return -1;
        }
        json spec = json::parse(spec_json);
        if (!spec.is_object()) {
            set_error("spec_json must be a JSON object");
            return -1;
        }
        StoreHandle store(store_path);

        /* Mode B1: List & project all admitted scenes (moc_scene_memory.from_store_row) */
        if (spec.value("list_all", false)) {
            json scenes = json::array();
            for (const auto &key : list_scene_bin_keys(store.path / SCENE_FOLDER)) {
                try {
                    Bytes blob = read_scene_blob_strict(store.path / SCENE_FOLDER, key);
                    Scn1Decoded dec = decode_scn1(blob);
                    auto marker = store_lookup_execution_cpp(store.ptr, dec.contract);
                    if (!marker || (*marker)["program"] != json::array({SCENE_OP, key})) continue;
                    scenes.push_back(project_scene_memory(key, blob, dec.contract));
                } catch (const std::exception &) {
                }
            }
            *json_out = dup_string(json{{"scenes", scenes}}.dump());
            return 1;
        }

        /* Mode B2: Project a specific graph_id or store row (moc_scene_memory.from_store_row) */
        if (spec.contains("graph_id") || (spec.contains("contract") && spec.contains("program"))) {
            std::string key;
            std::optional<json> expected_ctx;
            if (spec.contains("graph_id") && spec["graph_id"].is_string()) {
                key = spec["graph_id"].get<std::string>();
            } else {
                const auto &prog = spec["program"];
                if (prog.is_array() && prog.size() == 2 && prog[0] == SCENE_OP && prog[1].is_string()) {
                    key = prog[1].get<std::string>();
                }
            }
            if (spec.contains("contract") && spec["contract"].is_object()) {
                expected_ctx = spec["contract"];
            }
            try {
                if (!is_hex64(key)) throw GuardError("Missing or invalid scene admission marker");
                Bytes blob = read_scene_blob_strict(store.path / SCENE_FOLDER, key);
                json projected = project_scene_memory(key, blob, expected_ctx);
                *json_out = dup_string(projected.dump());
                return 1;
            } catch (const GuardError &ge) {
                set_error(ge.what());
                std::string vk = is_hex64(key) ? key : "";
                std::string title = "Unavailable scene" + (vk.empty() ? "" : (" \xc2\xb7 " + vk.substr(0, 8)));
                *json_out = dup_string(
                    json{{"id", vk}, {"error", ge.what()}, {"title", title}}.dump());
                return 0;
            }
        }

        /* Mode A: Lookup by prompt + width + height (scene_pathways.lookup) */
        if (!spec.contains("prompt") || !spec["prompt"].is_string() ||
            !spec.contains("width") || !spec["width"].is_number_integer() ||
            !spec.contains("height") || !spec["height"].is_number_integer()) {
            set_error("spec_json requires prompt/width/height, graph_id, or list_all");
            return -1;
        }
        std::string prompt = spec["prompt"].get<std::string>();
        int width = spec["width"].get<int>();
        int height = spec["height"].get<int>();
        std::vector<std::string> candidates;
        bool want_cands = spec.value("candidates", true);
        std::optional<std::pair<std::string, std::string>> revision;
        if (spec.contains("revision") && !spec["revision"].is_null()) {
            const auto &rev = spec["revision"];
            if (rev.is_array() && rev.size() == 2 && rev[0].is_string() && rev[1].is_string()) {
                revision = {rev[0].get<std::string>(), rev[1].get<std::string>()};
            } else if (rev.is_object() && rev.contains("parent_run") &&
                       rev.contains("conversation_id")) {
                revision = {rev["parent_run"].get<std::string>(),
                            rev["conversation_id"].get<std::string>()};
            }
        }

        try {
            auto [hit, reason] = scene_pathways_lookup(
                store.ptr, store.path, prompt, width, height, want_cands ? &candidates : nullptr,
                revision);
            if (!hit) {
                json miss = {{"found", false}, {"reason", reason}};
                if (want_cands) miss["prior_scene_ids"] = candidates;
                *json_out = dup_string(miss.dump());
                return 0;
            }
            (*hit)["found"] = true;
            *json_out = dup_string(hit->dump());
            return 1;
        } catch (const GuardError &ge) {
            set_error(ge.what());
            *json_out = dup_string(json{{"found", false}, {"reason", ge.what()}}.dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

static int scene_admit_impl(anpm_store *live, const char *store_path, const char *spec_json,
                            const char *program_json, const char *provenance_json,
                            char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !spec_json || !program_json || !json_out) {
            set_error("Null argument to anpm_scene_memory_admit");
            return -1;
        }
        json spec = json::parse(spec_json);
        json prog_j = json::parse(program_json);
        json evidence = (provenance_json && *provenance_json && std::strcmp(provenance_json, "null") != 0)
                            ? json::parse(provenance_json)
                            : json::object();
        if (!spec.is_object() || !spec.contains("prompt") || !spec["prompt"].is_string() ||
            !spec.contains("width") || !spec["width"].is_number_integer() ||
            !spec.contains("height") || !spec["height"].is_number_integer()) {
            set_error("spec_json requires prompt, width, and height");
            return -1;
        }
        std::string prompt = spec["prompt"].get<std::string>();
        int width = spec["width"].get<int>();
        int height = spec["height"].get<int>();

        Bytes program;
        if (prog_j.is_object() && prog_j.contains("asg1_hex") && prog_j["asg1_hex"].is_string()) {
            if (!from_hex(prog_j["asg1_hex"].get<std::string>(), program)) {
                set_error("Invalid asg1_hex in program_json");
                return -1;
            }
        } else if (prog_j.is_object() && prog_j.contains("nodes") && prog_j["nodes"].is_array()) {
            std::vector<SceneNode> nodes;
            for (const auto &jn : prog_j["nodes"]) {
                SceneNode sn;
                sn.op = jn.contains("op") ? jn.at("op").get<std::string>()
                                          : jn.at("primitive").get<std::string>();
                sn.label = jn.value("label", "");
                const auto &arr = jn.contains("args") ? jn["args"] : jn.at("inputs");
                for (const auto &a : arr) sn.args.push_back(json_to_scene_val(a));
                nodes.push_back(std::move(sn));
            }
            program = pack_asg1(nodes);
        } else {
            set_error("program_json requires asg1_hex or nodes array");
            return -1;
        }

        try {
            auto [nodes, parents] = unpack_asg1(program);
            json binding;
            if (spec.contains("binding") && spec["binding"].is_object()) {
                binding = spec["binding"];
            } else {
                auto learned = scene_binding_learn(prompt, material_meshes_from_nodes(nodes, parents));
                if (!learned) {
                    set_error("Could not learn a verified scene binding from prompt and meshes");
                    *json_out = dup_string(
                        json{{"admitted", false},
                             {"reason", "Could not learn a verified scene binding"}}
                            .dump());
                    return 0;
                }
                binding = std::move(*learned);
            }

            StoreHandle owned;
            if (!live) {
                owned = StoreHandle(store_path);
                live = owned.ptr;
            }
            Bytes blob = pack_scn1(prompt, width, height, binding, program);
            std::string key = to_hex(sha256_bytes(blob.data(), blob.size()));
            json ctx = scene_contract(to_hex(sha256_sv(prompt)), width, height);

            auto prior = store_lookup_execution_cpp(live, ctx);
            if (prior && (*prior)["program"] != json::array({SCENE_OP, key})) {
                throw GuardError("Another scene graph already occupies this admission");
            }

            std::filesystem::path dir = std::filesystem::path(store_path) / SCENE_FOLDER;
            atomic_packed_write(dir / (key + ".bin"), blob, "Conflicting immutable scene payload");
            (void)store_admit_cpp(live, ctx, json::array({SCENE_OP, key}), evidence, nullptr);

            Bytes key_bytes;
            (void)from_hex(key, key_bytes);
            if (key_bytes.size() == 32) {
                (void)anpm_store_aux_put(live, "scene_payloads", key_bytes.data(),
                                         blob.data(), blob.size(), 0);
            }
            json out = {{"admitted", true},
                        {"graph_id", key},
                        {"contract", ctx},
                        {"graph_bytes", program.size()},
                        {"packed_bytes", blob.size()},
                        {"descriptor_and_header_bytes", blob.size() - program.size()},
                        {"binding", binding}};
            *json_out = dup_string(out.dump());
            return 1;
        } catch (const GuardError &ge) {
            set_error(ge.what());
            *json_out = dup_string(json{{"admitted", false}, {"reason", ge.what()}}.dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}


int anpm_scene_memory_admit(const char *store_path, const char *spec_json,
                           const char *program_json, const char *provenance_json, char **out) {
    return scene_admit_impl(nullptr, store_path, spec_json, program_json, provenance_json, out);
}

int anpm_scene_qualify(anpm_store *store, const char *store_path,
                      const char *request_json, char **out) {
    clear_error();
    if (out) *out = nullptr;
    try {
        if (!store || !store_path || !*store_path || !request_json || !out)
            throw std::invalid_argument("Invalid scene qualification request");
        const auto req = json::parse(request_json);
        const auto &inf = req.at("receipt");
        const auto &report = req.at("renderer");
        const std::string action = req.at("action");
        const std::string prompt = req.at("prompt");
        const std::filesystem::path first = req.at("original").get<std::string>();
        const auto rendered = [](const json &r) {
            return r.at("ok") == true && r.at("status") == "rendered" &&
                   r.at("scene").is_object() && !r.at("scene").empty() &&
                   !r.at("three_revision").is_null() && !r.at("backend").is_null();
        };
        if (inf.at("engine_route") != "inkling" || inf.at("finish_reason") != "eos" ||
            inf.at("teacher_request_id").get<std::string>().empty() ||
            !inf.at("prompt_positions").is_number_integer() || inf.at("prompt_positions").get<int>() <= 0)
            throw GuardError("A completed native teacher observation is required");
        if (!rendered(report) || report.at("width") != inf.at("width") ||
            report.at("height") != inf.at("height")) throw GuardError("Teacher scene needs a successful render observation");
        const auto hash_file = [](const std::filesystem::path &file, size_t limit) {
            const auto data = read_file_bounded(file, limit);
            if (data.empty()) throw GuardError("Empty scene artifact");
            return to_hex(sha256_bytes(data.data(), data.size()));
        };
        if (hash_file(first / "scene.mjs", 128u << 10) != inf.at("module_sha256").get<std::string>())
            throw GuardError("Teacher module digest mismatch");
        const auto &payload = req.at("program");
        Bytes program;
        if (!from_hex(payload.at("asg1_hex").get<std::string>(), program))
            throw GuardError("Invalid scene program");
        auto [nodes, parents] = unpack_asg1(program);
        auto meshes = material_meshes_from_nodes(nodes, parents);
        auto binding = scene_binding_learn(prompt, meshes);
        const auto source = emit_asg1_scene(nodes, parents, {});
        if (action == "prepare") {
            if (!binding && !req.value("can_check_link", false))
                throw GuardError("The requested object and its material could not be grounded");
            *out = dup_string(json{{"module", source}}.dump());
            return 1;
        }
        const auto &check = req.at("reconstruction");
        const std::filesystem::path second = req.at("rebuilt").get<std::string>();
        if (!rendered(check) || check.at("width") != inf.at("width") ||
            check.at("height") != inf.at("height") || std::filesystem::equivalent(first, second) ||
            hash_file(second / "scene.mjs", 256u << 10) != to_hex(sha256_sv(source)))
            throw GuardError("A separate rendered native reconstruction is required");
        auto original_hash = hash_file(first / "scene.png", 16u << 20);
        auto rebuilt_hash = hash_file(second / "scene.png", 16u << 20);
        if (original_hash != rebuilt_hash || report.at("scene") != check.at("scene") ||
            report.at("three_revision") != check.at("three_revision") ||
            report.at("backend") != check.at("backend"))
            throw GuardError("Compiled graph did not reproduce the observed scene and image");
        json proof = {{"source", "Inkling visible scene and independent compiled render"},
                      {"teacher_request_id", inf.at("teacher_request_id")},
                      {"teacher_module_sha256", inf.at("module_sha256")},
                      {"original_png_sha256", original_hash},
                      {"reconstructed_png_sha256", rebuilt_hash},
                      {"renderer_revision", report.at("three_revision")},
                      {"backend", check.at("backend")}};
        if (action == "validate") {
            *out = dup_string(json{{"original_png_sha256", original_hash},
                                   {"reconstructed_png_sha256", rebuilt_hash}}.dump());
            return 1;
        }
        if (action != "admit") throw GuardError("Unknown scene qualification step");
        if (!binding && req.contains("connection") && req.at("connection").is_object()) {
            const auto &link = req.at("connection");
            if ((link.at("decision") == "verified" || link.at("decision") == "already_verified") &&
                link.at("source_id") == to_hex(sha256_bytes(program.data(), program.size())) &&
                !link.at("claim_id").get<std::string>().empty()) {
                for (auto &row : meshes) {
                    if (row.at("mesh_id") != link.at("mesh_id") ||
                        row.at("material_id") != link.at("material_id")) continue;
                    const auto original = row.at("object");
                    row["object"] = link.at("noun");
                    auto alias = scene_binding_learn(prompt, meshes);
                    if (alias && alias->at("ports").size() == 1 &&
                        alias->at("ports")[0].at("material_id") == link.at("material_id")) {
                        (*alias)["ports"][0]["object"] = original;
                        (*alias)["ports"][0]["grounding"] = "teacher_checked_source_and_mesh";
                        binding = std::move(alias);
                    }
                    break;
                }
            }
        }
        if (!binding) throw GuardError("Could not verify the primary material relationship");
        const json spec = {{"prompt", prompt}, {"width", inf.at("width")},
                           {"height", inf.at("height")}, {"binding", *binding}};
        return scene_admit_impl(store, store_path, spec.dump().c_str(), payload.dump().c_str(),
                                proof.dump().c_str(), out);
    } catch (const std::exception &e) {
        set_error(e.what());
        if (!out) return -1;
        *out = dup_string(json{{"admitted",false},{"reason",e.what()}}.dump());
        return 0;
    }
}
int anpm_scene_bridge_handle(const char *store_path, const char *scene_spec_json,
                             char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !scene_spec_json || !json_out) {
            set_error("Null argument to anpm_scene_bridge_handle");
            return -1;
        }
        json spec = json::parse(scene_spec_json);
        if (!spec.is_object() || !spec.contains("prompt") || !spec["prompt"].is_string() ||
            !spec.contains("width") || !spec["width"].is_number_integer() ||
            spec["width"].is_boolean() || !spec.contains("height") ||
            !spec["height"].is_number_integer() || spec["height"].is_boolean()) {
            set_error("Invalid scene request binding");
            return -1;
        }
        if (spec.contains("require_local") && !spec["require_local"].is_boolean()) {
            set_error("Invalid scene request binding");
            return -1;
        }
        std::string prompt = spec["prompt"].get<std::string>();
        int width = spec["width"].get<int>();
        int height = spec["height"].get<int>();
        bool require_local = spec.value("require_local", false);
        std::optional<std::pair<std::string, std::string>> revision;
        if (spec.contains("revision") && !spec["revision"].is_null()) {
            const auto &rev = spec["revision"];
            if (rev.is_array() && rev.size() == 2 && rev[0].is_string() && rev[1].is_string()) {
                revision = {rev[0].get<std::string>(), rev[1].get<std::string>()};
            } else if (rev.is_object() && rev.contains("parent_run") &&
                       rev["parent_run"].is_string() && rev.contains("conversation_id") &&
                       rev["conversation_id"].is_string()) {
                revision = {rev["parent_run"].get<std::string>(),
                            rev["conversation_id"].get<std::string>()};
            } else {
                set_error("Invalid scene revision binding");
                return -1;
            }
        }

        /* Enforce scene_contract.request_text validation (and optional submitted_prompt check) */
        std::string expected_req;
        try {
            expected_req = scene_request_text(prompt, width, height);
        } catch (const GuardError &ge) {
            set_error(ge.what());
            return -1;
        }
        if (spec.contains("submitted_prompt") && spec["submitted_prompt"].is_string() &&
            spec["submitted_prompt"].get<std::string>() != expected_req) {
            set_error("Scene arguments do not match the submitted prompt");
            return -1;
        }

        StoreHandle store(store_path);
        std::optional<json> graph;
        std::string reason;
        std::vector<std::string> candidates;
        try {
            auto [hit, rsn] = scene_pathways_lookup(store.ptr, store.path, prompt, width, height,
                                                    require_local ? nullptr : &candidates,
                                                    revision);
            graph = std::move(hit);
            reason = std::move(rsn);
        } catch (const std::exception &e) {
            reason = std::string("Scene graph unavailable: ") + e.what();
        }

        json stages = json::array();
        json admissions = json::array();
        auto add_stage = [&](const std::string &name, const std::string &label,
                             const std::string &status, const json &details) {
            stages.push_back(
                {{"name", name}, {"label", label}, {"status", status}, {"details", details}});
        };
        auto add_admission = [&](const std::string &kind, const std::string &label,
                                 const std::string &status, const json &details) {
            admissions.push_back(
                {{"kind", kind}, {"label", label}, {"status", status}, {"details", details}});
        };

        json run = {{"variant", "scene_generation"},
                    {"skill", "scene_generation"},
                    {"training_junctions", json::array()},
                    {"graph", {{"primitives", json::object()}}},
                    {"scene", {{"width", width}, {"height", height}}}};
        json binding = {{"prompt", prompt}, {"width", width}, {"height", height}};
        if (graph) binding["binding_evidence"] = (*graph)["binding_evidence"];
        add_stage("bind", "Match the scene context and requested object properties",
                  graph ? "ok" : "deferred", binding);

        if (!graph) {
            run["accepted"] = false;
            run["reason"] = reason;
            if (!require_local) run["scene"]["prior_scene_ids"] = candidates;
            add_admission("miss", "Check for an admitted scene graph", "miss", {{"reason", reason}});
            if (require_local) {
                run["route"] = "deferred";
                run["execution_route"] = "ANPM deferred";
                run["answer"] = nullptr;
                add_stage("native", "Inkling inference", "skipped",
                          {{"execution", "ANPM-only trial"}});
            }
            run["stages"] = stages;
            run["admissions"] = admissions;
            *json_out = dup_string(run.dump());
            return 0;
        }

        std::string source = (*graph)["answer"].get<std::string>();
        graph->erase("answer");
        run["accepted"] = true;
        run["route"] = "moc";
        run["route_kind"] = "anpm_only";
        run["execution_route"] = "ANPM only";
        run["program"] = json::array({SCENE_OP});
        run["answer"] = source;
        run["scene"] = *graph;
        add_admission("hit", "Admitted scene graph", "ok", {{"graph_id", (*graph)["graph_id"]}});
        add_stage("node_scene", "Evaluate scene operations and bind material ports", "ok",
                  {{"graph_id", (*graph)["graph_id"]},
                   {"nodes", (*graph)["nodes"].size()},
                   {"edges", (*graph)["edges"].size()},
                   {"overrides", (*graph)["overrides"]}});
        add_stage("native", "Inkling inference", "skipped", {{"teacher_positions", 0}});
        add_stage("finish", "Emit Three.js scene for the isolated renderer", "ok",
                  {{"graph_id", (*graph)["graph_id"]}});
        run["stages"] = stages;
        run["admissions"] = admissions;
        *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"

#include "scene_backend.inc"
