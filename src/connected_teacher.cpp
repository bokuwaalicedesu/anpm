#include "transport_internal.hpp"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace anpm::transport_detail {

namespace fs = std::filesystem;

namespace {

constexpr const char *kDefaultTeacherJsonGbnf =
    "root ::= value\n"
    "value ::= object | array | string | number | boolean | null\n"
    "object ::= \"{\" ws (string \":\" ws value (\",\" ws string \":\" ws value)*)? \"}\" ws\n"
    "array ::= \"[\" ws (value (\",\" ws value)*)? \"]\" ws\n"
    "string ::= \"\\\"\" ([^\"\\\\\\x00-\\x1f] | \"\\\\\" ([\"\\\\/bfnrt] | \"u\" "
    "[0-9a-fA-F]{4}))* \"\\\"\" ws\n"
    "integer ::= \"-\"? (\"0\" | [1-9] [0-9]*) ws\n"
    "number ::= \"-\"? (\"0\" | [1-9] [0-9]*) (\".\" [0-9]+)? ([eE] [-+]? [0-9]+)? ws\n"
    "boolean ::= (\"true\" | \"false\") ws\n"
    "null ::= \"null\" ws\n"
    "ws ::= [ \\t\\n\\r]{0,4}\n";

std::string adapter_id_cpp() {
    auto v = get_env_opt("ANPM_TEACHER_ADAPTER");
    if (!v || v->empty()) return "native";
    return *v;
}

bool is_valid_py_ident(std::string_view s) {
    if (s.empty()) return false;
    unsigned char first = static_cast<unsigned char>(s[0]);
    if (!(std::isalpha(first) || first == '_')) return false;
    for (size_t i = 1; i < s.size(); ++i) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (!(std::isalnum(c) || c == '_')) return false;
    }
    return true;
}

void validate_plugin_adapter_name(const std::string &key) {
    size_t colon = key.find(':');
    if (colon == std::string::npos || colon == 0 || colon + 1 >= key.size()) {
        throw TransportError(
            "ANPM_TEACHER_ADAPTER must name native, http or a Python module:function");
    }
    std::string_view mod = std::string_view(key).substr(0, colon);
    std::string_view fn = std::string_view(key).substr(colon + 1);
    if (!is_valid_py_ident(fn)) {
        throw TransportError(
            "ANPM_TEACHER_ADAPTER must name native, http or a Python module:function");
    }
    size_t start = 0;
    while (true) {
        size_t dot = mod.find('.', start);
        std::string_view part = (dot == std::string_view::npos) ? mod.substr(start)
                                                                : mod.substr(start, dot - start);
        if (!is_valid_py_ident(part)) {
            throw TransportError(
                "ANPM_TEACHER_ADAPTER must name native, http or a Python module:function");
        }
        if (dot == std::string_view::npos) break;
        start = dot + 1;
    }
}

bool is_nonneg_int_strict(const json &v) {
    if (v.is_boolean()) return false;
    if (v.is_number_unsigned()) return true;
    if (v.is_number_integer()) return v.get<int64_t>() >= 0;
    return false;
}

bool is_pos_int_strict(const json &v) {
    if (v.is_boolean()) return false;
    if (v.is_number_unsigned()) return v.get<uint64_t>() > 0;
    if (v.is_number_integer()) return v.get<int64_t>() > 0;
    return false;
}

bool is_json_integer_value(const json &v) {
    if (v.is_boolean()) return false;
    if (v.is_number_integer() || v.is_number_unsigned()) return true;
    if (v.is_number_float()) {
        double d = v.get<double>();
        return std::isfinite(d) && std::trunc(d) == d;
    }
    return false;
}

bool is_json_number_value(const json &v) {
    if (v.is_boolean()) return false;
    if (v.is_number_integer() || v.is_number_unsigned()) return true;
    if (v.is_number_float()) return std::isfinite(v.get<double>());
    return false;
}

bool is_schema_nonneg_int(const json &v, uint64_t &out) {
    if (v.is_boolean()) return false;
    if (v.is_number_unsigned()) {
        out = v.get<uint64_t>();
        return true;
    }
    if (v.is_number_integer()) {
        int64_t x = v.get<int64_t>();
        if (x < 0) return false;
        out = static_cast<uint64_t>(x);
        return true;
    }
    if (v.is_number_float()) {
        double d = v.get<double>();
        if (!std::isfinite(d) || d < 0.0 || std::trunc(d) != d || d > 9007199254740992.0) {
            return false;
        }
        out = static_cast<uint64_t>(d);
        return true;
    }
    return false;
}

/* Exact comparison of two JSON numbers (handling int64, uint64, double cleanly). */
int compare_json_numbers(const json &a, const json &b) {
    auto to_double = [](const json &x) -> double {
        if (x.is_number_integer()) return static_cast<double>(x.get<int64_t>());
        if (x.is_number_unsigned()) return static_cast<double>(x.get<uint64_t>());
        return x.get<double>();
    };
    if ((a.is_number_integer() || a.is_number_unsigned()) &&
        (b.is_number_integer() || b.is_number_unsigned())) {
        if (a.is_number_integer() && b.is_number_integer()) {
            int64_t x = a.get<int64_t>(), y = b.get<int64_t>();
            return (x < y) ? -1 : (x > y ? 1 : 0);
        }
        if (a.is_number_unsigned() && b.is_number_unsigned()) {
            uint64_t x = a.get<uint64_t>(), y = b.get<uint64_t>();
            return (x < y) ? -1 : (x > y ? 1 : 0);
        }
        if (a.is_number_integer() && b.is_number_unsigned()) {
            int64_t x = a.get<int64_t>();
            if (x < 0) return -1;
            uint64_t ux = static_cast<uint64_t>(x), uy = b.get<uint64_t>();
            return (ux < uy) ? -1 : (ux > uy ? 1 : 0);
        }
        if (a.is_number_unsigned() && b.is_number_integer()) {
            int64_t y = b.get<int64_t>();
            if (y < 0) return 1;
            uint64_t ux = a.get<uint64_t>(), uy = static_cast<uint64_t>(y);
            return (ux < uy) ? -1 : (ux > uy ? 1 : 0);
        }
    }
    double da = to_double(a), db = to_double(b);
    return (da < db) ? -1 : (da > db ? 1 : 0);
}

bool json_schema_equal(const json &a, const json &b) {
    if (a.is_null() || b.is_null()) return a.is_null() && b.is_null();
    if (a.is_boolean() || b.is_boolean()) {
        return a.is_boolean() && b.is_boolean() && a.get<bool>() == b.get<bool>();
    }
    if (is_json_number_value(a) || is_json_number_value(b)) {
        return is_json_number_value(a) && is_json_number_value(b) &&
               compare_json_numbers(a, b) == 0;
    }
    if (a.is_string() || b.is_string()) {
        return a.is_string() && b.is_string() &&
               a.get_ref<const std::string &>() == b.get_ref<const std::string &>();
    }
    if (a.is_array() || b.is_array()) {
        if (!a.is_array() || !b.is_array() || a.size() != b.size()) return false;
        for (size_t i = 0; i < a.size(); ++i) {
            if (!json_schema_equal(a[i], b[i])) return false;
        }
        return true;
    }
    if (a.is_object() || b.is_object()) {
        if (!a.is_object() || !b.is_object() || a.size() != b.size()) return false;
        for (auto it = a.begin(); it != a.end(); ++it) {
            auto bit = b.find(it.key());
            if (bit == b.end() || !json_schema_equal(it.value(), bit.value())) return false;
        }
        return true;
    }
    return false;
}

bool check_multiple_of(const json &val, const json &divisor) {
    if ((val.is_number_integer() || val.is_number_unsigned()) &&
        (divisor.is_number_integer() || divisor.is_number_unsigned())) {
        if (divisor.is_number_unsigned()) {
            uint64_t d = divisor.get<uint64_t>();
            if (d == 0) return false;
            if (val.is_number_unsigned()) return (val.get<uint64_t>() % d) == 0;
            int64_t v = val.get<int64_t>();
            uint64_t av = (v < 0) ? (static_cast<uint64_t>(-(v + 1)) + 1u)
                                  : static_cast<uint64_t>(v);
            return (av % d) == 0;
        } else {
            int64_t d = divisor.get<int64_t>();
            if (d <= 0) return false;
            uint64_t ud = static_cast<uint64_t>(d);
            if (val.is_number_unsigned()) return (val.get<uint64_t>() % ud) == 0;
            int64_t v = val.get<int64_t>();
            uint64_t av = (v < 0) ? (static_cast<uint64_t>(-(v + 1)) + 1u)
                                  : static_cast<uint64_t>(v);
            return (av % ud) == 0;
        }
    }
    double v = val.get<double>();
    double m = divisor.get<double>();
    if (!std::isfinite(v) || !std::isfinite(m) || m <= 0.0) return false;
    double q = v / m;
    if (!std::isfinite(q)) return false;
    double nearest = std::round(q);
    return std::fabs(q - nearest) <= 1e-12 * std::max(1.0, std::fabs(q));
}

bool is_valid_schema_type_name(std::string_view t) {
    return t == "null" || t == "boolean" || t == "object" || t == "array" || t == "number" ||
           t == "string" || t == "integer";
}

void check_local_refs_only(const json &obj) {
    if (obj.is_object()) {
        for (auto it = obj.begin(); it != obj.end(); ++it) {
            const std::string &k = it.key();
            const json &v = it.value();
            if (k == "$ref" || k == "$dynamicRef") {
                if (!v.is_string() || v.get_ref<const std::string &>().empty() ||
                    v.get_ref<const std::string &>()[0] != '#') {
                    throw TransportError("Teacher schemas permit only local references");
                }
            }
            if (k == "$id") {
                if (!v.is_string() || v.get_ref<const std::string &>().empty() ||
                    v.get_ref<const std::string &>()[0] != '#') {
                    throw TransportError("External schema identifiers are unsupported");
                }
            }
            check_local_refs_only(v);
        }
    } else if (obj.is_array()) {
        for (const auto &el : obj) check_local_refs_only(el);
    }
}

using AnchorMap = std::unordered_map<std::string, const json *>;

void validate_subschema_meta(const json &sub, AnchorMap &anchors, int depth) {
    if (depth > 128) {
        throw TransportError("Invalid teacher response schema");
    }
    if (sub.is_boolean()) return;
    if (!sub.is_object()) {
        throw TransportError("Invalid teacher response schema");
    }

    auto require_str_array_unique = [](const json &arr) {
        if (!arr.is_array()) throw TransportError("Invalid teacher response schema");
        std::unordered_set<std::string> seen;
        for (const auto &el : arr) {
            if (!el.is_string()) throw TransportError("Invalid teacher response schema");
            if (!seen.insert(el.get<std::string>()).second) {
                throw TransportError("Invalid teacher response schema");
            }
        }
    };

    for (auto it = sub.begin(); it != sub.end(); ++it) {
        const std::string &k = it.key();
        const json &v = it.value();

        if (k == "type") {
            if (v.is_string()) {
                if (!is_valid_schema_type_name(v.get_ref<const std::string &>())) {
                    throw TransportError("Invalid teacher response schema");
                }
            } else if (v.is_array() && !v.empty()) {
                std::unordered_set<std::string> seen;
                for (const auto &el : v) {
                    if (!el.is_string() ||
                        !is_valid_schema_type_name(el.get_ref<const std::string &>()) ||
                        !seen.insert(el.get<std::string>()).second) {
                        throw TransportError("Invalid teacher response schema");
                    }
                }
            } else {
                throw TransportError("Invalid teacher response schema");
            }
        } else if (k == "properties" || k == "$defs" || k == "definitions" ||
                   k == "dependentSchemas") {
            if (!v.is_object()) throw TransportError("Invalid teacher response schema");
            for (auto pit = v.begin(); pit != v.end(); ++pit) {
                validate_subschema_meta(pit.value(), anchors, depth + 1);
            }
        } else if (k == "patternProperties") {
            if (!v.is_object()) throw TransportError("Invalid teacher response schema");
            for (auto pit = v.begin(); pit != v.end(); ++pit) {
                try {
                    std::regex re(pit.key(), std::regex::ECMAScript);
                    (void)re;
                } catch (...) {
                    throw TransportError("Invalid teacher response schema");
                }
                validate_subschema_meta(pit.value(), anchors, depth + 1);
            }
        } else if (k == "required") {
            require_str_array_unique(v);
        } else if (k == "dependentRequired") {
            if (!v.is_object()) throw TransportError("Invalid teacher response schema");
            for (auto dit = v.begin(); dit != v.end(); ++dit) {
                require_str_array_unique(dit.value());
            }
        } else if (k == "additionalProperties" || k == "items" || k == "contains" ||
                   k == "propertyNames" || k == "not" || k == "if" || k == "then" ||
                   k == "else" || k == "unevaluatedProperties" || k == "unevaluatedItems") {
            validate_subschema_meta(v, anchors, depth + 1);
        } else if (k == "prefixItems" || k == "anyOf" || k == "oneOf" || k == "allOf") {
            if (!v.is_array() || v.empty()) {
                throw TransportError("Invalid teacher response schema");
            }
            for (const auto &el : v) {
                validate_subschema_meta(el, anchors, depth + 1);
            }
        } else if (k == "minItems" || k == "maxItems" || k == "minLength" || k == "maxLength" ||
                   k == "minProperties" || k == "maxProperties" || k == "minContains" ||
                   k == "maxContains") {
            uint64_t dummy = 0;
            if (!is_schema_nonneg_int(v, dummy)) {
                throw TransportError("Invalid teacher response schema");
            }
        } else if (k == "uniqueItems" || k == "readOnly" || k == "writeOnly" ||
                   k == "deprecated") {
            if (!v.is_boolean()) throw TransportError("Invalid teacher response schema");
        } else if (k == "enum" || k == "examples") {
            if (!v.is_array()) throw TransportError("Invalid teacher response schema");
        } else if (k == "minimum" || k == "maximum" || k == "exclusiveMinimum" ||
                   k == "exclusiveMaximum") {
            if (!is_json_number_value(v)) throw TransportError("Invalid teacher response schema");
        } else if (k == "multipleOf") {
            if (!is_json_number_value(v) || compare_json_numbers(v, json(0)) <= 0) {
                throw TransportError("Invalid teacher response schema");
            }
        } else if (k == "pattern") {
            if (!v.is_string()) throw TransportError("Invalid teacher response schema");
            try {
                std::regex re(v.get_ref<const std::string &>(), std::regex::ECMAScript);
                (void)re;
            } catch (...) {
                throw TransportError("Invalid teacher response schema");
            }
        } else if (k == "$anchor" || k == "$dynamicAnchor") {
            if (!v.is_string() || v.get_ref<const std::string &>().empty()) {
                throw TransportError("Invalid teacher response schema");
            }
            anchors[v.get<std::string>()] = &sub;
        } else if (k == "$ref" || k == "$dynamicRef" || k == "$id" || k == "$schema" ||
                   k == "$comment" || k == "title" || k == "description" || k == "format" ||
                   k == "contentEncoding" || k == "contentMediaType") {
            if (!v.is_string()) throw TransportError("Invalid teacher response schema");
        }
    }
}

std::string percent_decode(std::string_view s) {
    auto hex_nibble = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
        if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
        return -1;
    };
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        if (s[i] == '%' && i + 2 < s.size()) {
            int hi = hex_nibble(s[i + 1]);
            int lo = hex_nibble(s[i + 2]);
            if (hi >= 0 && lo >= 0) {
                out.push_back(static_cast<char>((hi << 4) | lo));
                i += 2;
                continue;
            }
        }
        out.push_back(s[i]);
    }
    return out;
}

std::string unescape_json_pointer_token(std::string_view raw) {
    std::string dec = percent_decode(raw);
    std::string out;
    out.reserve(dec.size());
    for (size_t i = 0; i < dec.size(); ++i) {
        if (dec[i] == '~' && i + 1 < dec.size()) {
            if (dec[i + 1] == '1') {
                out.push_back('/');
                ++i;
                continue;
            }
            if (dec[i + 1] == '0') {
                out.push_back('~');
                ++i;
                continue;
            }
        }
        out.push_back(dec[i]);
    }
    return out;
}

const json *resolve_local_ref(const json &root, const AnchorMap &anchors, std::string_view ref) {
    if (ref == "#") return &root;
    if (ref.empty() || ref[0] != '#') return nullptr;
    if (ref.size() >= 2 && ref[1] != '/') {
        std::string anchor = percent_decode(ref.substr(1));
        auto it = anchors.find(anchor);
        return (it != anchors.end()) ? it->second : nullptr;
    }
    const json *cur = &root;
    size_t pos = 2; // after "#/"
    while (true) {
        size_t slash = ref.find('/', pos);
        std::string_view seg = (slash == std::string_view::npos)
                                   ? ref.substr(pos)
                                   : ref.substr(pos, slash - pos);
        std::string key = unescape_json_pointer_token(seg);
        if (cur->is_object()) {
            auto it = cur->find(key);
            if (it == cur->end()) return nullptr;
            cur = &(*it);
        } else if (cur->is_array()) {
            if (key.empty() || (key.size() > 1 && key[0] == '0')) return nullptr;
            size_t idx = 0;
            for (char c : key) {
                if (c < '0' || c > '9') return nullptr;
                idx = idx * 10 + static_cast<size_t>(c - '0');
            }
            if (idx >= cur->size()) return nullptr;
            cur = &((*cur)[idx]);
        } else {
            return nullptr;
        }
        if (slash == std::string_view::npos) break;
        pos = slash + 1;
    }
    return cur;
}

bool matches_single_type(const json &val, std::string_view t) {
    if (t == "null") return val.is_null();
    if (t == "boolean") return val.is_boolean();
    if (t == "object") return val.is_object();
    if (t == "array") return val.is_array();
    if (t == "string") return val.is_string();
    if (t == "number") return is_json_number_value(val);
    if (t == "integer") return is_json_integer_value(val);
    return false;
}

bool validate_node(const json &val, const json &schema, const json &root,
                   const AnchorMap &anchors, int depth) {
    if (depth > 128) return false;
    if (schema.is_boolean()) return schema.get<bool>();
    if (!schema.is_object()) return false;

    /* $ref and $dynamicRef (Draft 2020-12: sibling keywords also apply!) */
    for (const char *rk : {"$ref", "$dynamicRef"}) {
        if (schema.contains(rk)) {
            const std::string &ref = schema[rk].get_ref<const std::string &>();
            const json *target = resolve_local_ref(root, anchors, ref);
            if (!target) {
                throw TransportError("Unresolvable local schema reference: " + ref);
            }
            if (!validate_node(val, *target, root, anchors, depth + 1)) return false;
        }
    }

    if (schema.contains("type")) {
        const json &t = schema["type"];
        if (t.is_string()) {
            if (!matches_single_type(val, t.get_ref<const std::string &>())) return false;
        } else if (t.is_array()) {
            bool any = false;
            for (const auto &el : t) {
                if (matches_single_type(val, el.get_ref<const std::string &>())) {
                    any = true;
                    break;
                }
            }
            if (!any) return false;
        }
    }

    if (schema.contains("const")) {
        if (!json_schema_equal(val, schema["const"])) return false;
    }

    if (schema.contains("enum")) {
        bool found = false;
        for (const auto &el : schema["enum"]) {
            if (json_schema_equal(val, el)) {
                found = true;
                break;
            }
        }
        if (!found) return false;
    }

    if (is_json_number_value(val)) {
        if (schema.contains("minimum") && compare_json_numbers(val, schema["minimum"]) < 0) {
            return false;
        }
        if (schema.contains("maximum") && compare_json_numbers(val, schema["maximum"]) > 0) {
            return false;
        }
        if (schema.contains("exclusiveMinimum") &&
            compare_json_numbers(val, schema["exclusiveMinimum"]) <= 0) {
            return false;
        }
        if (schema.contains("exclusiveMaximum") &&
            compare_json_numbers(val, schema["exclusiveMaximum"]) >= 0) {
            return false;
        }
        if (schema.contains("multipleOf") && !check_multiple_of(val, schema["multipleOf"])) {
            return false;
        }
    }

    if (val.is_string()) {
        const std::string &s = val.get_ref<const std::string &>();
        if (schema.contains("minLength")) {
            uint64_t ml = 0;
            is_schema_nonneg_int(schema["minLength"], ml);
            if (utf8_codepoint_count(s) < ml) return false;
        }
        if (schema.contains("maxLength")) {
            uint64_t ml = 0;
            is_schema_nonneg_int(schema["maxLength"], ml);
            if (utf8_codepoint_count(s) > ml) return false;
        }
        if (schema.contains("pattern")) {
            std::regex re(schema["pattern"].get_ref<const std::string &>(), std::regex::ECMAScript);
            if (!std::regex_search(s, re)) return false;
        }
    }

    if (val.is_array()) {
        if (schema.contains("minItems")) {
            uint64_t mi = 0;
            is_schema_nonneg_int(schema["minItems"], mi);
            if (val.size() < mi) return false;
        }
        if (schema.contains("maxItems")) {
            uint64_t mi = 0;
            is_schema_nonneg_int(schema["maxItems"], mi);
            if (val.size() > mi) return false;
        }
        if (schema.contains("uniqueItems") && schema["uniqueItems"].get<bool>()) {
            for (size_t i = 0; i < val.size(); ++i) {
                for (size_t j = i + 1; j < val.size(); ++j) {
                    if (json_schema_equal(val[i], val[j])) return false;
                }
            }
        }
        size_t prefix_count = 0;
        if (schema.contains("prefixItems")) {
            const json &pi = schema["prefixItems"];
            prefix_count = pi.size();
            size_t lim = std::min(pi.size(), val.size());
            for (size_t i = 0; i < lim; ++i) {
                if (!validate_node(val[i], pi[i], root, anchors, depth + 1)) return false;
            }
        }
        if (schema.contains("items")) {
            const json &it_schema = schema["items"];
            for (size_t i = prefix_count; i < val.size(); ++i) {
                if (!validate_node(val[i], it_schema, root, anchors, depth + 1)) return false;
            }
        }
        if (schema.contains("contains")) {
            const json &c_schema = schema["contains"];
            size_t matches = 0;
            for (const auto &el : val) {
                if (validate_node(el, c_schema, root, anchors, depth + 1)) ++matches;
            }
            uint64_t min_c = 1;
            if (schema.contains("minContains")) {
                is_schema_nonneg_int(schema["minContains"], min_c);
            }
            if (matches < min_c) return false;
            if (schema.contains("maxContains")) {
                uint64_t max_c = 0;
                is_schema_nonneg_int(schema["maxContains"], max_c);
                if (matches > max_c) return false;
            }
        }
    }

    if (val.is_object()) {
        if (schema.contains("minProperties")) {
            uint64_t mp = 0;
            is_schema_nonneg_int(schema["minProperties"], mp);
            if (val.size() < mp) return false;
        }
        if (schema.contains("maxProperties")) {
            uint64_t mp = 0;
            is_schema_nonneg_int(schema["maxProperties"], mp);
            if (val.size() > mp) return false;
        }
        if (schema.contains("required")) {
            for (const auto &rk : schema["required"]) {
                if (!val.contains(rk.get_ref<const std::string &>())) return false;
            }
        }
        if (schema.contains("propertyNames")) {
            const json &pn = schema["propertyNames"];
            for (auto it = val.begin(); it != val.end(); ++it) {
                if (!validate_node(json(it.key()), pn, root, anchors, depth + 1)) return false;
            }
        }
        std::vector<std::pair<std::regex, const json *>> compiled_patterns;
        if (schema.contains("patternProperties")) {
            const json &pp = schema["patternProperties"];
            for (auto pit = pp.begin(); pit != pp.end(); ++pit) {
                compiled_patterns.emplace_back(std::regex(pit.key(), std::regex::ECMAScript),
                                               &pit.value());
            }
        }
        const json *props = schema.contains("properties") ? &schema["properties"] : nullptr;
        const json *addl =
            schema.contains("additionalProperties") ? &schema["additionalProperties"] : nullptr;

        for (auto it = val.begin(); it != val.end(); ++it) {
            bool matched = false;
            if (props && props->contains(it.key())) {
                matched = true;
                if (!validate_node(it.value(), (*props)[it.key()], root, anchors, depth + 1)) {
                    return false;
                }
            }
            for (const auto &[re, sub] : compiled_patterns) {
                if (std::regex_search(it.key(), re)) {
                    matched = true;
                    if (!validate_node(it.value(), *sub, root, anchors, depth + 1)) {
                        return false;
                    }
                }
            }
            if (!matched && addl) {
                if (!validate_node(it.value(), *addl, root, anchors, depth + 1)) return false;
            }
        }

        if (schema.contains("dependentRequired")) {
            const json &dr = schema["dependentRequired"];
            for (auto dit = dr.begin(); dit != dr.end(); ++dit) {
                if (val.contains(dit.key())) {
                    for (const auto &req_k : dit.value()) {
                        if (!val.contains(req_k.get_ref<const std::string &>())) return false;
                    }
                }
            }
        }
        if (schema.contains("dependentSchemas")) {
            const json &ds = schema["dependentSchemas"];
            for (auto dit = ds.begin(); dit != ds.end(); ++dit) {
                if (val.contains(dit.key())) {
                    if (!validate_node(val, dit.value(), root, anchors, depth + 1)) return false;
                }
            }
        }
    }

    if (schema.contains("allOf")) {
        for (const auto &sub : schema["allOf"]) {
            if (!validate_node(val, sub, root, anchors, depth + 1)) return false;
        }
    }
    if (schema.contains("anyOf")) {
        bool ok = false;
        for (const auto &sub : schema["anyOf"]) {
            if (validate_node(val, sub, root, anchors, depth + 1)) {
                ok = true;
                break;
            }
        }
        if (!ok) return false;
    }
    if (schema.contains("oneOf")) {
        int passed = 0;
        for (const auto &sub : schema["oneOf"]) {
            if (validate_node(val, sub, root, anchors, depth + 1)) ++passed;
        }
        if (passed != 1) return false;
    }
    if (schema.contains("not")) {
        if (validate_node(val, schema["not"], root, anchors, depth + 1)) return false;
    }
    if (schema.contains("if")) {
        bool cond = validate_node(val, schema["if"], root, anchors, depth + 1);
        if (cond && schema.contains("then")) {
            if (!validate_node(val, schema["then"], root, anchors, depth + 1)) return false;
        } else if (!cond && schema.contains("else")) {
            if (!validate_node(val, schema["else"], root, anchors, depth + 1)) return false;
        }
    }

    return true;
}

json teacher_configuration_cpp() {
    std::string key = adapter_id_cpp();
    if (key == "http") {
        return teacher_http_config_cpp().identity;
    }
    if (key == "native") {
        std::string endpoint = get_env_default("ANPM_NATIVE_URL", DEFAULT_NATIVE_URL);
        while (!endpoint.empty() && endpoint.back() == '/') endpoint.pop_back();
        return json{
            {"adapter", "native"},
            {"model", INKLING_ALIAS},
            {"endpoint_sha256", sha256_hex(endpoint)},
            {"revision", nullptr},
        };
    }
    auto model_env = get_env_opt("ANPM_TEACHER_MODEL");
    json model_val = (model_env && !model_env->empty()) ? json(*model_env) : json(nullptr);
    return json{
        {"adapter", key},
        {"model", model_val},
        {"endpoint_sha256", nullptr},
        {"revision", nullptr},
    };
}

json teacher_capabilities_cpp() {
    std::string key = adapter_id_cpp();
    std::string mode;
    std::string gbnf;
    if (key == "http") {
        TeacherHttpConfig cfg = teacher_http_config_cpp();
        mode = cfg.structured;
        gbnf = cfg.grammar;
    } else if (key == "native") {
        mode = "json_grammar_and_local_schema";
        gbnf = "on";
    } else {
        mode = "prompt";
        gbnf = "adapter";
    }
    std::string usage_mode = (key == "native") ? "native_positions"
                             : (key == "http") ? "provider_tokens_if_reported"
                                               : "adapter_reported";
    return json{
        {"input", json::array({"text"})},
        {"output", json::array({"text"})},
        {"structured", mode},
        {"choice_validation", "local"},
        {"gbnf", gbnf},
        {"usage", usage_mode},
    };
}

} // namespace

bool valid_meter_cpp(const json &result) {
    if (!result.is_object()) return false;
    json p = result.contains("prompt_rows") ? result["prompt_rows"] : json(nullptr);
    json d = result.contains("decode_rows") ? result["decode_rows"] : json(nullptr);
    if (result.contains("teacher_adapter") && result["teacher_adapter"].is_string() &&
        result["teacher_adapter"].get_ref<const std::string &>() == "http") {
        json usage = (result.contains("usage") && !result["usage"].is_null()) ? result["usage"]
                                                                              : json::object();
        if (!p.is_null() || !d.is_null() || !usage.is_object()) return false;
        if (!usage.contains("kind") || !usage["kind"].is_string()) return false;
        const std::string &kind = usage["kind"].get_ref<const std::string &>();
        if (kind != "provider_tokens" && kind != "unavailable") return false;
        for (const char *k : {"input", "output", "total"}) {
            if (usage.contains(k) && !usage[k].is_null() && !is_nonneg_int_strict(usage[k])) {
                return false;
            }
        }
        return true;
    }
    return is_pos_int_strict(p) && is_nonneg_int_strict(d);
}

void validate_schema_cpp(const json &schema) {
    if (!schema.is_object()) {
        throw TransportError("Invalid or oversized teacher response schema");
    }
    check_finite_json(schema);
    if (dump_json_py_default(schema, true).size() > MAX_SCHEMA_BYTES) {
        throw TransportError("Invalid or oversized teacher response schema");
    }
    check_local_refs_only(schema);
    AnchorMap anchors;
    validate_subschema_meta(schema, anchors, 0);
}

bool validate_value_against_schema_cpp(const json &value, const json &schema) {
    check_finite_json(value);
    if (!schema.is_object()) {
        throw TransportError("Invalid or oversized teacher response schema");
    }
    check_finite_json(schema);
    if (dump_json_py_default(schema, true).size() > MAX_SCHEMA_BYTES) {
        throw TransportError("Invalid or oversized teacher response schema");
    }
    check_local_refs_only(schema);
    AnchorMap anchors;
    validate_subschema_meta(schema, anchors, 0);
    return validate_node(value, schema, schema, anchors, 0);
}

std::string native_grammar_cpp(const std::string &schema_raw,
                               const std::optional<std::string> &gbnf_path) {
    std::string grammar;
    if (gbnf_path && !gbnf_path->empty()) {
        std::ifstream in(*gbnf_path);
        if (!in) {
            throw TransportError("Cannot open GBNF template file: " + *gbnf_path, errno);
        }
        std::ostringstream ss;
        ss << in.rdbuf();
        grammar = ss.str();
    } else {
        grammar = kDefaultTeacherJsonGbnf;
    }

    ordered_json schema;
    try {
        schema = ordered_json::parse(schema_raw);
    } catch (...) {
        throw TransportError("Invalid teacher response schema");
    }
    if (!schema.is_object()) {
        throw TransportError("Invalid teacher response schema");
    }

    bool is_obj_type = schema.contains("type") && schema["type"].is_string() &&
                       schema["type"].get_ref<const std::string &>() == "object";
    bool no_addl = schema.contains("additionalProperties") &&
                   schema["additionalProperties"].is_boolean() &&
                   schema["additionalProperties"].get<bool>() == false;

    ordered_json props = ordered_json::object();
    if (schema.contains("properties")) {
        if (!schema["properties"].is_object()) return grammar;
        props = schema["properties"];
    }

    std::set<std::string> prop_keys;
    for (auto it = props.begin(); it != props.end(); ++it) {
        prop_keys.insert(it.key());
    }
    std::set<std::string> req_keys;
    if (schema.contains("required")) {
        if (!schema["required"].is_array()) return grammar;
        for (const auto &r : schema["required"]) {
            if (!r.is_string()) return grammar;
            req_keys.insert(r.get<std::string>());
        }
    }

    if (is_obj_type && no_addl && prop_keys == req_keys) {
        std::vector<std::string> names;
        names.reserve(props.size());
        for (auto it = props.begin(); it != props.end(); ++it) {
            std::string rule = "value";
            if (it.value().is_object() && it.value().contains("type") &&
                it.value()["type"].is_string()) {
                const std::string &t = it.value()["type"].get_ref<const std::string &>();
                if (t == "object" || t == "array" || t == "string" || t == "number" ||
                    t == "integer" || t == "boolean" || t == "null") {
                    rule = t;
                }
            }
            std::string inner_key = dump_json_ascii_compact(json(it.key()));
            std::string outer_key = dump_json_ascii_compact(json(inner_key));
            names.push_back(outer_key + " ws \":\" ws " + rule);
        }
        std::string body = "\"{\" ws ";
        for (size_t i = 0; i < names.size(); ++i) {
            if (i > 0) body += " \",\" ws ";
            body += names[i];
        }
        body += " \"}\"";

        const std::string needle = "root ::= value";
        size_t pos = grammar.find(needle);
        if (pos != std::string::npos) {
            grammar.replace(pos, needle.size(), "root ::= " + body);
        }
    }
    return grammar;
}

} // namespace anpm::transport_detail

using namespace anpm::transport_detail;

extern "C" {

int anpm_teacher_configuration(char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!json_out) throw TransportError("Null output pointer");
        json cfg = teacher_configuration_cpp();
        *json_out = dup_string(cfg.dump(-1, ' ', false, json::error_handler_t::strict));
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_capabilities(char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!json_out) throw TransportError("Null output pointer");
        json caps = teacher_capabilities_cpp();
        *json_out = dup_string(caps.dump(-1, ' ', false, json::error_handler_t::strict));
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_valid_meter(const char *result_json) {
    clear_error();
    try {
        if (!result_json) throw TransportError("Null result_json");
        json parsed = json::parse(result_json);
        return valid_meter_cpp(parsed) ? 1 : 0;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_validate_structured(const char *value_json, const char *schema_json) {
    clear_error();
    try {
        if (!value_json || !schema_json) {
            throw TransportError("Null argument to anpm_teacher_validate_structured");
        }
        json value;
        try {
            value = parse_strict_json(value_json);
        } catch (const TransportError &) {
            throw TransportError("Teacher values must be finite JSON data");
        }
        json schema;
        try {
            schema = parse_strict_json(schema_json);
        } catch (const TransportError &) {
            throw TransportError("Invalid or oversized teacher response schema");
        }
        if (!validate_value_against_schema_cpp(value, schema)) {
            set_error("Teacher JSON did not satisfy the supplied schema");
            return 0;
        }
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_native_grammar(const char *schema_json, const char *gbnf_path,
                                char **grammar_out) {
    clear_error();
    if (grammar_out) *grammar_out = nullptr;
    try {
        if (!schema_json || !grammar_out) {
            throw TransportError("Null argument to anpm_teacher_native_grammar");
        }
        std::optional<std::string> gp;
        if (gbnf_path && gbnf_path[0] != '\0') gp = std::string(gbnf_path);
        std::string g = native_grammar_cpp(schema_json, gp);
        *grammar_out = dup_string(g);
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_complete(const char *req_json, anpm_plugin_teacher_cb plugin_cb, void *ctx,
                          char **resp_json_out, char **incomplete_receipt_out) {
    clear_error();
    if (resp_json_out) *resp_json_out = nullptr;
    if (incomplete_receipt_out) *incomplete_receipt_out = nullptr;
    try {
        if (!req_json || !resp_json_out) {
            throw TransportError("Null argument to anpm_teacher_complete");
        }
        ordered_json req_ord;
        try {
            req_ord = ordered_json::parse(req_json);
        } catch (const std::exception &e) {
            throw TransportError(std::string("Invalid request JSON: ") + e.what());
        }
        json req = json::parse(req_json);
        if (!req.is_object()) {
            throw TransportError("Request must be a JSON object");
        }

        bool require_messages = false;
        if (req.contains("require_messages") && req["require_messages"].is_boolean()) {
            require_messages = req["require_messages"].get<bool>();
        }
        if (require_messages) {
            if (!req.contains("messages") || !req["messages"].is_array() ||
                req["messages"].empty()) {
                throw TransportError("At least one text teacher message is required");
            }
        }

        std::string key = adapter_id_cpp();
        json identity = teacher_configuration_cpp();

        std::optional<std::pair<std::string, json>> expected;
        if (req.contains("expected_teacher") && !req["expected_teacher"].is_null()) {
            const json &et = req["expected_teacher"];
            if (!et.is_array() || et.size() != 2 || !et[0].is_string()) {
                throw TransportError("expected_teacher must be a [adapter, model] pair");
            }
            expected = {et[0].get<std::string>(), et[1]};
            if (expected->first != key || (key == "http" && expected->second != identity["model"])) {
                throw TransportError("The connected teacher changed since the source definition.");
            }
        }

        int64_t max_tokens = 512;
        if (req.contains("max_tokens") && !req["max_tokens"].is_null()) {
            const json &mt = req["max_tokens"];
            if (mt.is_boolean() || !mt.is_number_integer()) {
                throw TransportError(
                    "Teacher token budget must be an integer from 1 to 131072");
            }
            max_tokens = mt.get<int64_t>();
        }
        if (max_tokens < 1 || max_tokens > 131072) {
            throw TransportError("Teacher token budget must be an integer from 1 to 131072");
        }

        if (!req.contains("messages") || !req["messages"].is_array() ||
            (req["messages"].empty() && (key == "native" || key == "http"))) {
            throw TransportError("Teacher transport accepts text messages with role and content");
        }
        json messages = req["messages"];
        for (const auto &m : messages) {
            if (!m.is_object() || m.size() != 2 || !m.contains("role") || !m.contains("content") ||
                !m["role"].is_string() || !m["content"].is_string()) {
                throw TransportError(
                    "Teacher transport accepts text messages with role and content");
            }
            const std::string &role = m["role"].get_ref<const std::string &>();
            if (role != "system" && role != "user" && role != "assistant") {
                throw TransportError(
                    "Teacher transport accepts text messages with role and content");
            }
        }

        std::vector<std::string> choices;
        if (req.contains("choices") && !req["choices"].is_null()) {
            if (!req["choices"].is_array()) {
                throw TransportError("Teacher choices must be distinct nonempty strings");
            }
            std::unordered_set<std::string> seen;
            for (const auto &c : req["choices"]) {
                if (!c.is_string() || is_blank(c.get_ref<const std::string &>())) {
                    throw TransportError("Teacher choices must be distinct nonempty strings");
                }
                std::string s = c.get<std::string>();
                if (!seen.insert(s).second) {
                    throw TransportError("Teacher choices must be distinct nonempty strings");
                }
                choices.push_back(std::move(s));
            }
        }

        std::optional<std::string> grammar;
        if (req.contains("grammar") && !req["grammar"].is_null()) {
            if (!req["grammar"].is_string()) {
                throw TransportError("grammar must be a string");
            }
            grammar = req["grammar"].get<std::string>();
        }

        std::optional<json> response_schema;
        std::string response_schema_ordered_raw;
        if (req.contains("response_schema") && !req["response_schema"].is_null()) {
            response_schema = req["response_schema"];
            response_schema_ordered_raw = req_ord["response_schema"].dump();
        }

        bool has_grammar_truthy = grammar.has_value() && !grammar->empty();
        if (response_schema.has_value() && (!choices.empty() || has_grammar_truthy)) {
            throw TransportError("A structured response must use a single response contract");
        }

        if (response_schema.has_value()) {
            validate_schema_cpp(*response_schema);
            const std::string instruction =
                "Return only one JSON value matching this schema. Use actual values, without a "
                "Markdown fence. Schema: ";
            json sys_msg = {
                {"role", "system"},
                {"content", instruction + dump_json_py_default(*response_schema, false)},
            };
            json new_msgs = json::array();
            new_msgs.push_back(std::move(sys_msg));
            for (const auto &m : messages) new_msgs.push_back(m);
            messages = std::move(new_msgs);
        }

        std::optional<std::string> gbnf_path;
        if (req.contains("gbnf_path") && !req["gbnf_path"].is_null()) {
            if (!req["gbnf_path"].is_string()) throw TransportError("gbnf_path must be a string");
            gbnf_path = req["gbnf_path"].get<std::string>();
        }

        auto started = std::chrono::steady_clock::now();
        json result;

        if (key == "native") {
            std::string prompt;
            for (auto it = messages.rbegin(); it != messages.rend(); ++it) {
                if ((*it)["role"].get_ref<const std::string &>() == "user") {
                    prompt = (*it)["content"].get<std::string>();
                    break;
                }
            }
            if (prompt.empty()) {
                throw TransportError("Native lessons require a user message");
            }
            std::optional<std::string> effective_grammar = grammar;
            if (!choices.empty()) {
                std::string g = "root ::= ";
                for (size_t i = 0; i < choices.size(); ++i) {
                    if (i > 0) g += " | ";
                    g += dump_json_ascii_compact(json(choices[i]));
                }
                effective_grammar = std::move(g);
            }
            if (response_schema.has_value()) {
                effective_grammar = native_grammar_cpp(response_schema_ordered_raw, gbnf_path);
            }

            json ask_req = {
                {"prompt", prompt},
                {"namespace", "anpm-portable-teaching"},
                {"mode", "control"},
                {"messages", messages},
                {"save", false},
                {"pieces", false},
                {"max_tokens", max_tokens},
                {"assistant_prefix", "\n"},
            };
            if (effective_grammar.has_value()) {
                ask_req["output_grammar"] = *effective_grammar;
            }
            result = native_ask_cpp(ask_req, nullptr, nullptr);
            if (!result.contains("response_model") ||
                result["response_model"] != identity["model"]) {
                throw TransportError(
                    "The native response model differs from the instrumented Inkling alias");
            }
            result["model"] = identity["model"];
        } else if (key == "http") {
            result =
                teacher_http_complete_cpp(messages, max_tokens, choices, grammar, response_schema);
            if (!result.contains("teacher_identity") || result["teacher_identity"] != identity) {
                throw TransportError(
                    "The configured teacher changed while the request was being prepared");
            }
        } else {
            validate_plugin_adapter_name(key);
            if (!plugin_cb) {
                throw TransportError("Could not load the configured teacher adapter " + key);
            }
            json choices_arr = json::array();
            for (const auto &c : choices) choices_arr.push_back(c);
            json call_obj = {
                {"messages", messages},
                {"max_tokens", max_tokens},
                {"choices", choices_arr},
                {"grammar", grammar.has_value() ? json(*grammar) : json(nullptr)},
            };
            std::string call_str = call_obj.dump(-1, ' ', false, json::error_handler_t::strict);
            char *res_cstr = nullptr;
            char *err_cstr = nullptr;
            int cb_rc = plugin_cb(ctx, key.c_str(), call_str.c_str(), &res_cstr, &err_cstr);
            std::string err_copy;
            if (err_cstr) {
                err_copy = err_cstr;
                std::free(err_cstr);
            }
            if (cb_rc <= 0 || !res_cstr) {
                if (res_cstr) std::free(res_cstr);
                throw TransportError(err_copy.empty()
                                         ? ("Plugin teacher adapter failed: " + key)
                                         : err_copy);
            }
            std::string res_copy(res_cstr);
            std::free(res_cstr);
            result = json::parse(res_copy);
        }

        if (!result.is_object()) {
            throw TransportError(
                "Teacher receipt requires a request ID, model identity and stop reason");
        }
        for (const char *k : {"id", "finish_reason", "model"}) {
            if (!result.contains(k) || !result[k].is_string() ||
                is_blank(result[k].get_ref<const std::string &>())) {
                throw TransportError(
                    "Teacher receipt requires a request ID, model identity and stop reason");
            }
        }

        const std::string model = result["model"].get<std::string>();
        if (key != "native" && expected.has_value() &&
            (key != expected->first || json(model) != expected->second)) {
            throw TransportError("The connected teacher changed since the source definition.");
        }
        if (!identity["model"].is_null() && identity["model"] != json(model)) {
            throw TransportError("Teacher returned a different model from its configuration");
        }
        identity["model"] = model;

        if (!result.contains("answer") || !result["answer"].is_string()) {
            throw TransportError("Teacher receipt requires visible text");
        }
        const std::string answer = result["answer"].get<std::string>();
        const std::string stop = result["finish_reason"].get<std::string>();
        const std::string finish = (stop == "eos" || stop == "stop") ? "eos" : stop;

        if (!choices.empty() && finish == "eos") {
            std::string trimmed = trim_ws(answer);
            if (std::find(choices.begin(), choices.end(), trimmed) == choices.end()) {
                throw TransportError("Teacher answer is outside the allowed choices");
            }
        }

        auto elapsed_ms_now = [&]() -> double {
            return std::chrono::duration<double, std::milli>(
                       std::chrono::steady_clock::now() - started)
                .count();
        };

        json structured = nullptr;
        if (response_schema.has_value()) {
            if (is_blank(answer) || finish != "eos") {
                json receipt = {
                    {"id", result.contains("id") ? result["id"] : json(nullptr)},
                    {"prompt_rows",
                     result.contains("prompt_rows") ? result["prompt_rows"] : json(nullptr)},
                    {"decode_rows",
                     result.contains("decode_rows") ? result["decode_rows"] : json(nullptr)},
                    {"usage", result.contains("usage") ? result["usage"] : json(nullptr)},
                    {"finish_reason",
                     result.contains("finish_reason") ? result["finish_reason"] : json(nullptr)},
                    {"teacher_identity", identity},
                    {"elapsed_ms", elapsed_ms_now()},
                };
                throw IncompleteStructuredError(std::move(receipt));
            }
            structured = parse_strict_json(answer);
            if (!validate_value_against_schema_cpp(structured, *response_schema)) {
                throw TransportError("Teacher JSON did not satisfy the supplied schema");
            }
        }

        json usage;
        if (key == "http") {
            if (!result.contains("usage")) {
                throw TransportError("Invalid provider usage object");
            }
            usage = result["usage"];
        } else {
            json pr = result.contains("prompt_rows") ? result["prompt_rows"] : json(nullptr);
            json dr = result.contains("decode_rows") ? result["decode_rows"] : json(nullptr);
            if (!is_pos_int_strict(pr) || !is_nonneg_int_strict(dr)) {
                throw TransportError("Invalid teacher position counts");
            }
            int64_t p_val = pr.get<int64_t>();
            int64_t d_val = dr.get<int64_t>();
            usage = json{
                {"kind", (key == "native") ? "native_positions" : "adapter_reported"},
                {"input", p_val},
                {"output", d_val},
                {"total", p_val + d_val},
            };
        }

        json timings = json::object();
        if (result.contains("engine_timings") && result["engine_timings"].is_object() &&
            !result["engine_timings"].empty()) {
            timings = result["engine_timings"];
        }

        result["mode"] = "control";
        result["route"] = (key == "native") ? "inkling" : "teacher";
        result["teacher_provider"] = (key == "native") ? "Inkling 2 Mini" : model;
        result["teacher_adapter"] = key;
        result["teacher_identity"] = identity;
        result["usage"] = usage;
        result["structured"] = structured;
        result["provider_finish_reason"] = stop;
        result["finish_reason"] = finish;
        result["elapsed_ms"] = elapsed_ms_now();
        result["engine_timings"] = timings;

        *resp_json_out = dup_string(result.dump(-1, ' ', false, json::error_handler_t::strict));
        return 1;
    } catch (const IncompleteStructuredError &e) {
        set_error(e.what());
        if (incomplete_receipt_out) {
            try {
                *incomplete_receipt_out =
                    dup_string(e.receipt.dump(-1, ' ', false, json::error_handler_t::strict));
            } catch (...) {
                *incomplete_receipt_out = nullptr;
            }
        }
        return -2;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
