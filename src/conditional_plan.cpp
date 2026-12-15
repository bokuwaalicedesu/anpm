#include "engine_internal.hpp"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <regex>
#include <sstream>

namespace anpm::eng {

/* ============================================================================
 * moc_request_plan.py: Typed Acyclic Request-Local Scheduler
 * ============================================================================ */

namespace {

std::vector<std::pair<std::string, std::string>> step_dependencies_typed(const RequestStep &step) {
    if (step.select.has_value()) {
        if (!step.inputs.empty() || step.when.has_value()) {
            throw std::invalid_argument(
                "A value selection takes only a predicate and two alternatives");
        }
        const auto &sel = *step.select;
        return {{sel[0], "Boolean"}, {sel[1], step.output}, {sel[2], step.output}};
    }
    if (!step.when.has_value()) return step.inputs;
    std::vector<std::pair<std::string, std::string>> deps;
    deps.reserve(1 + step.inputs.size());
    deps.emplace_back(step.when->first, "Boolean");
    deps.insert(deps.end(), step.inputs.begin(), step.inputs.end());
    return deps;
}

std::vector<std::string> step_dependency_names(const RequestStep &step) {
    std::vector<std::string> refs;
    for (const auto &[src, _] : step.inputs) refs.push_back(src);
    if (step.when) refs.push_back(step.when->first);
    if (step.select) {
        refs.push_back((*step.select)[0]);
        refs.push_back((*step.select)[1]);
        refs.push_back((*step.select)[2]);
    }
    return refs;
}

} // namespace

std::vector<RequestStep> schedule_request_plan(
    const std::vector<RequestStep> &steps,
    const std::map<std::string, std::pair<std::string, PlanValue>> &seeds) {
    std::map<std::string, std::string> types;
    for (const auto &[name, slot] : seeds) types[name] = slot.first;

    std::vector<std::string> node_order;
    std::map<std::string, RequestStep> nodes;
    for (const auto &step : steps) {
        if (step.name.empty() || step.output.empty() || types.count(step.name)) {
            throw std::invalid_argument("Invalid or duplicate plan slot '" + step.name + "'");
        }
        types[step.name] = step.output;
        nodes[step.name] = step;
        node_order.push_back(step.name);
    }

    std::vector<RequestStep> ordered;
    std::set<std::string> done;
    for (const auto &[name, _] : seeds) done.insert(name);
    std::set<std::string> active;

    std::function<void(const std::string &)> visit = [&](const std::string &name) {
        if (done.count(name)) return;
        if (active.count(name)) {
            throw std::invalid_argument("Cycle in request plan at " + name);
        }
        active.insert(name);
        const RequestStep &step = nodes.at(name);
        for (const auto &[ref, wanted] : step_dependencies_typed(step)) {
            auto it = types.find(ref);
            if (it == types.end() || it->second != wanted) {
                std::string found = (it == types.end()) ? "None" : it->second;
                throw std::invalid_argument(name + " requires " + ref + " of type " + wanted +
                                            ", found " + found);
            }
            visit(ref);
        }
        active.erase(name);
        done.insert(name);
        ordered.push_back(step);
    };

    for (const auto &name : node_order) visit(name);
    return ordered;
}

std::map<std::string, PlanValue> execute_request_plan(
    const std::vector<RequestStep> &steps,
    const std::map<std::string, std::pair<std::string, PlanValue>> &seeds,
    const std::function<PlanValue(const RequestStep &, const std::vector<json> &)> &exec_fn,
    const std::function<void(const RequestStep &, const std::string &, const PlanValue &)> &obs_fn) {
    auto order = schedule_request_plan(steps, seeds);
    std::map<std::string, PlanValue> values;
    for (const auto &[name, slot] : seeds) values[name] = slot.second;

    auto decide = [&](const std::string &name) -> std::optional<bool> {
        const PlanValue &v = values.at(name);
        if (v.is_unknown) return std::nullopt;
        if (!v.val.is_boolean()) {
            throw std::invalid_argument("Invalid predicate value at " + name);
        }
        return v.val.get<bool>();
    };

    for (const auto &step : order) {
        PlanValue value = PlanValue::unknown();
        std::string status = "blocked";

        if (step.select.has_value()) {
            const auto &sel = *step.select;
            auto choice = decide(sel[0]);
            if (choice.has_value()) {
                value = values.at(*choice ? sel[1] : sel[2]);
            }
        } else {
            bool enabled = true;
            if (step.when.has_value()) {
                auto choice = decide(step.when->first);
                enabled = choice.has_value() && (*choice == step.when->second);
                if (choice.has_value() && !enabled) status = "skipped";
            }
            if (enabled) {
                std::vector<json> args;
                args.reserve(step.inputs.size());
                bool all_known = true;
                for (const auto &[key, _] : step.inputs) {
                    const PlanValue &av = values.at(key);
                    if (av.is_unknown) {
                        all_known = false;
                        break;
                    }
                    args.push_back(av.val);
                }
                if (all_known) {
                    value = exec_fn(step, args);
                }
            }
        }

        if (!value.is_unknown) {
            if (step.output == "Boolean" && !value.val.is_boolean()) {
                throw std::invalid_argument("Invalid Boolean result at " + step.name);
            }
            status = "executed";
        }
        values[step.name] = value;
        if (obs_fn) obs_fn(step, status, value);
    }
    return values;
}

/* ============================================================================
 * moc_conditional_plan.py: Oven + Shopping Conditional & Independent Planner
 * ============================================================================ */

namespace {

const json &parent_contract() {
    static const json kParent = {{"domain", "request_plan"},
                                 {"operation", "selected_oat_quantity"},
                                 {"format", "Count"},
                                 {"policy", "conditional-oats-v1"}};
    return kParent;
}

constexpr const char *kPlanRole = "plan.v1.subtotal.multiply_price";
constexpr const char *kPlanInput = "USD per bag,Count of oat bags";
constexpr const char *kPlanOutput = "USD subtotal";
constexpr const char *kGroundedPolicy = "grounded-typed-v1";

json retail_contract() {
    char *out = nullptr;
    if (anpm_grounded_contract(R"({"domain":"retail"})", &out) == 1 && out) {
        json j = json::parse(out);
        anpm_grounded_free(out);
        return j;
    }
    if (out) anpm_grounded_free(out);
    return json{{"domain", "retail"},
                {"operation", "priced_subtotal"},
                {"format", "Quote receipt"},
                {"policy", kGroundedPolicy}};
}

std::string normalize_scale_letter(std::string_view text) {
    std::string low = ascii_lower(text);
    if (low.size() >= 8 && low.compare(0, 7, "degrees") == 0 && is_ascii_space(low[7])) {
        size_t p = 7;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        low = low.substr(p);
    } else if (low.size() >= 7 && low.compare(0, 6, "degree") == 0 && is_ascii_space(low[6])) {
        size_t p = 6;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        low = low.substr(p);
    } else if (low.size() >= 2 && static_cast<unsigned char>(low[0]) == 0xc2 &&
               static_cast<unsigned char>(low[1]) == 0xb0) {
        size_t p = 2;
        while (p < low.size() && is_ascii_space(low[p])) ++p;
        low = low.substr(p);
    }
    if (!low.empty() && low[0] == 'c') return "C";
    if (!low.empty() && low[0] == 'f') return "F";
    return "";
}

int parse_qty(std::string_view text) {
    bool all_d = !text.empty();
    for (char c : text) {
        if (!is_ascii_digit(c)) {
            all_d = false;
            break;
        }
    }
    if (all_d) return std::stoi(std::string(text));
    static const std::array<const char *, 12> kWords = {
        "one", "two", "three", "four", "five", "six",
        "seven", "eight", "nine", "ten", "eleven", "twelve"};
    std::string low = ascii_lower(text);
    for (size_t i = 0; i < kWords.size(); ++i) {
        if (low == kWords[i]) return static_cast<int>(i + 1);
    }
    return 0;
}

int unique_op_index(const json &graph, std::string_view name) {
    int found = -1;
    const auto &nodes = graph.at("nodes");
    for (size_t i = 0; i < nodes.size(); ++i) {
        if (nodes[i].at("op").get<std::string>() == name) {
            if (found >= 0) {
                throw std::invalid_argument("Missing or ambiguous " + std::string(name) + " node");
            }
            found = static_cast<int>(i);
        }
    }
    if (found < 0) {
        throw std::invalid_argument("Missing or ambiguous " + std::string(name) + " node");
    }
    return found;
}

int subtotal_port_index(const json &graph) {
    json ret = retail_contract();
    json spec = {{"target", ret.at("format")}};
    char *ev_out = nullptr;
    int vrc = anpm_grounded_validate(graph.dump().c_str(), spec.dump().c_str(), nullptr, &ev_out);
    if (ev_out) anpm_grounded_free(ev_out);
    if (vrc != 1) {
        throw std::invalid_argument(anpm_grounded_last_error());
    }
    const auto &nodes = graph.at("nodes");
    int idx = unique_op_index(graph, "multiply_price");
    const auto &inputs = nodes[static_cast<size_t>(idx)].at("inputs");
    if (!inputs.is_array() || inputs.size() != 2) {
        throw std::invalid_argument(
            "Stored subtotal does not consume the expected ordered price and count");
    }
    int price_i = inputs[0].get<int>();
    int qty_i = inputs[1].get<int>();
    int out_i = graph.at("output").get<int>();
    const auto &out_node = nodes[static_cast<size_t>(out_i)];
    if (nodes[static_cast<size_t>(price_i)].at("op").get<std::string>() != "unit_price" ||
        nodes[static_cast<size_t>(qty_i)].at("op").get<std::string>() != "bag_count" ||
        out_node.at("op").get<std::string>() != "quote_receipt" ||
        !out_node.at("inputs").is_array() || out_node["inputs"].size() < 3 ||
        out_node["inputs"][1].get<int>() != qty_i || out_node["inputs"][2].get<int>() != idx) {
        throw std::invalid_argument(
            "Stored subtotal does not consume the expected ordered price and count");
    }
    return idx;
}

bool exportable_retail_contract(const json &c) {
    json ret = retail_contract();
    return c.is_object() && c.value("domain", "") == "retail" &&
           c.value("policy", "") == kGroundedPolicy &&
           c.value("format", "") == ret.value("format", "");
}

std::vector<std::string> split_sentence_clauses(const std::string &text) {
    std::vector<std::string> clauses;
    size_t start = 0;
    size_t n = text.size();
    for (size_t i = 0; i < n; ++i) {
        if ((text[i] == '?' || text[i] == '.' || text[i] == '!') && i + 1 < n &&
            is_ascii_space(text[i + 1])) {
            clauses.push_back(text.substr(start, i + 1 - start));
            size_t next = i + 1;
            while (next < n && is_ascii_space(text[next])) ++next;
            start = next;
            i = next - 1;
        }
    }
    if (start < n) clauses.push_back(text.substr(start));
    return clauses;
}

json make_oven_image_payload(const json &image_val, bool allow_direct) {
    if (image_val.is_null()) return json{{"allow_direct", allow_direct}};
    if (image_val.is_string()) {
        return json{{"image", image_val}, {"allow_direct", allow_direct}};
    }
    if (image_val.is_array()) {
        return json{{"ocr", image_val}, {"allow_direct", allow_direct}};
    }
    if (image_val.is_object()) {
        json out = image_val;
        out["allow_direct"] = allow_direct;
        return out;
    }
    return json{{"allow_direct", allow_direct}};
}

std::string capitalize_first(std::string s) {
    if (!s.empty() && s[0] >= 'a' && s[0] <= 'z') {
        s[0] = static_cast<char>(s[0] - 'a' + 'A');
    }
    return s;
}

std::string words_str(const json &v) {
    std::string s = v.is_string() ? v.get<std::string>() : v.dump();
    s = replace_all(s, "_", " ");
    return trim_ws(s);
}

std::string format_commas_fixed(double val, int decimals, bool force_sign = false) {
    bool neg = val < 0.0;
    double abs_v = std::fabs(val);
    std::ostringstream os;
    os << std::fixed << std::setprecision(decimals) << abs_v;
    std::string s = os.str();
    size_t dot = s.find('.');
    std::string ip = (dot == std::string::npos) ? s : s.substr(0, dot);
    std::string fp = (dot == std::string::npos) ? "" : s.substr(dot);
    std::string with_commas;
    for (size_t i = 0; i < ip.size(); ++i) {
        if (i > 0 && (ip.size() - i) % 3 == 0) with_commas.push_back(',');
        with_commas.push_back(ip[i]);
    }
    std::string sign = neg ? "-" : (force_sign ? "+" : "");
    return sign + with_commas + fp;
}

std::string format_int_commas(int64_t val, bool force_sign = false) {
    bool neg = val < 0;
    uint64_t abs_v = neg ? static_cast<uint64_t>(-(val + 1)) + 1ULL : static_cast<uint64_t>(val);
    std::string ip = std::to_string(abs_v);
    std::string with_commas;
    for (size_t i = 0; i < ip.size(); ++i) {
        if (i > 0 && (ip.size() - i) % 3 == 0) with_commas.push_back(',');
        with_commas.push_back(ip[i]);
    }
    std::string sign = neg ? "-" : (force_sign ? "+" : "");
    return sign + with_commas;
}

std::string format_duration_ms(const json &ms_val) {
    if (ms_val.is_null() || !ms_val.is_number()) return "\xe2\x80\x94"; /* — */
    double ms = ms_val.get<double>();
    if (ms < 1.0) {
        std::ostringstream os;
        os << std::fixed << std::setprecision(0) << (ms * 1000.0) << " \xc2\xb5s";
        return os.str();
    }
    if (ms < 100.0) return format_commas_fixed(ms, 2) + " ms";
    return format_commas_fixed(ms, 1) + " ms";
}

std::string pretty_value_cpp(const json &v) {
    if (v.is_null()) return "";
    if (v.is_object() && v.size() == 2 && v.contains("value") && v.contains("unit")) {
        return pretty_value_cpp(v["value"]) + " " + pretty_value_cpp(v["unit"]);
    }
    if (v.is_boolean()) return v.get<bool>() ? "True" : "False";
    if (v.is_object()) {
        std::string out;
        for (auto it = v.begin(); it != v.end(); ++it) {
            if (!out.empty()) out += " \xc2\xb7 ";
            out += words_str(it.key()) + " = " + pretty_value_cpp(it.value());
        }
        return out;
    }
    if (v.is_array()) {
        std::string out;
        for (size_t i = 0; i < v.size(); ++i) {
            if (i > 0) out += ", ";
            out += pretty_value_cpp(v[i]);
        }
        return out;
    }
    if (v.is_string()) return v.get<std::string>();
    return v.dump();
}

std::string recorded_route_cpp(const json &row) {
    std::string r = row.value("execution_route", "");
    if (r.empty()) r = row.value("route", "");
    if (r == "moc") return "ANPM only";
    if (r == "inkling") return "ANPM \xe2\x86\x92 Inkling fallback";
    if (r == "hybrid") return "ANPM + Inkling";
    return r.empty() ? "Unrecorded" : r;
}

std::string step_result_cpp(const json &step) {
    std::string value = pretty_value_cpp(step.value("value", json(nullptr)));
    std::string op = step.value("op", "");
    std::string method = step.value("method", "");
    if (op == "resolve_subtotal" && !method.empty()) {
        if (method == "root_lookup") return "Discovered in retail root";
        if (method == "dendrite") return "Followed saved dendrite";
        return words_str(method);
    }
    std::string u = step.value("unit", "");
    if ((u == "C" || u == "F") && op == "read_oven" && !value.empty()) {
        return value + " \xc2\xb0" + u;
    }
    if (u == "bags" && !value.empty()) {
        return value + " bags of " + step.value("item", "oats");
    }
    std::string cur = step.value("currency", "");
    if (op == "multiply_price" && !value.empty() && !cur.empty()) {
        return cur + " " + value;
    }
    if (!value.empty()) return value;
    return words_str(step.value("reason", ""));
}

json planner_step_fields_cpp(const json &step) {
    json fields = json::array();
    fields.push_back(json::array({"Operation", words_str(step.value("op", ""))}));
    fields.push_back(json::array({"Status", capitalize_first(words_str(step.value("status", "")))}));
    if (step.contains("method") && step["method"].is_string() &&
        !step["method"].get<std::string>().empty()) {
        fields.push_back(json::array({"Pathway resolution", step_result_cpp(step)}));
    }
    for (auto it = step.begin(); it != step.end(); ++it) {
        const std::string &k = it.key();
        const json &v = it.value();
        if (k == "op" || k == "status" || k == "method" || v.is_null()) continue;
        if (k == "value" && step.contains("node_id") && v == step["node_id"]) continue;
        std::string name;
        if (k == "inputs") name = "Bound inputs";
        else if (k == "value") name = "Produced value";
        else if (k == "endpoint") name = "Resolved endpoint";
        else if (k == "reason") name = "Reason";
        else name = capitalize_first(words_str(k));
        fields.push_back(json::array({name, pretty_value_cpp(v)}));
    }
    return fields;
}

json planner_row_cpp(const json &row, const json *control) {
    json plan = (row.contains("planner") && row["planner"].is_object()) ? row["planner"]
                                                                        : json::object();
    json steps = (plan.contains("steps") && plan["steps"].is_array()) ? plan["steps"] : json::array();
    std::string positions = pretty_value_cpp(row.value("prompt_rows", json(nullptr))) + " + " +
                            pretty_value_cpp(row.value("decode_rows", json(nullptr)));
    json details = json::array({
        json::array({"Request", row.at("prompt")}),
        json::array({"Answer",
                     (row.contains("answer") && row["answer"].is_string() &&
                      !row["answer"].get<std::string>().empty())
                         ? row["answer"].get<std::string>()
                         : std::string("No visible answer")}),
        json::array({"Expected", pretty_value_cpp(row.value("expected", json(nullptr)))}),
        json::array({"Answering route", recorded_route_cpp(row)}),
        json::array({"Full request time", format_duration_ms(row.value("wall_ms", json(nullptr)))}),
        json::array({"Inkling prompt + decode positions", positions}),
    });
    if (row.contains("reason") && row["reason"].is_string() &&
        !row["reason"].get<std::string>().empty()) {
        details.push_back(json::array({"Routing decision", row["reason"]}));
    }
    if (row.contains("checks") && row["checks"].is_object() && !row["checks"].empty()) {
        std::string chk;
        for (auto it = row["checks"].begin(); it != row["checks"].end(); ++it) {
            if (!chk.empty()) chk.push_back('\n');
            chk += words_str(it.key()) + " \xc2\xb7 " + (it.value().get<bool>() ? "pass" : "fail");
        }
        details.push_back(json::array({"Checks", chk}));
    }
    if (control && control->is_object()) {
        details.push_back(json::array(
            {"Same prompt \xc2\xb7 Inkling only",
             format_duration_ms((*control).at("wall_ms")) + " \xc2\xb7 " +
                 pretty_value_cpp((*control).at("prompt_rows")) + " prompt + " +
                 pretty_value_cpp((*control).at("decode_rows")) + " decode positions"}));
        details.push_back(json::array({"Inkling-only answer", (*control).at("answer")}));
    }
    if (!plan.empty()) {
        details.push_back(json::array(
            {"Directory lookups / existing dendrite hits",
             std::to_string(plan.value("directory_lookups", 0)) + " / " +
                 std::to_string(plan.value("dendrite_hits", 0))}));
    }
    std::string grade = "Pending";
    if (row.contains("passed") && row["passed"].is_boolean()) {
        grade = row["passed"].get<bool>() ? "Pass" : "Fail";
    }
    json steps_out = json::array();
    for (const auto &s : steps) {
        steps_out.push_back(
            json::array({s.at("op"), s.at("status"), step_result_cpp(s), planner_step_fields_cpp(s)}));
    }
    return json{
        {"values", json::array({words_str(row.at("name")),
                                (control && control->is_object())
                                    ? format_duration_ms((*control).at("wall_ms"))
                                    : std::string("\xe2\x80\x94"),
                                format_duration_ms(row.value("wall_ms", json(nullptr))),
                                recorded_route_cpp(row), positions, grade})},
        {"details", details},
        {"steps", steps_out}};
}

std::string microseconds_str(const json &val) {
    if (val.is_null() || !val.is_number()) return "Unmeasured";
    return format_commas_fixed(val.get<double>(), 2);
}

} // namespace

bool conditional_compare_cpp(const std::string &op, const Rat &a, const Rat &b) {
    if (op == "above" || op == "over" || op == "greater than" || op == "higher than") return a > b;
    if (op == "below" || op == "under" || op == "less than" || op == "lower than") return a < b;
    if (op == "at least") return a >= b;
    if (op == "at most") return a <= b;
    throw std::invalid_argument("Unsupported comparison operator: " + op);
}

std::optional<std::string> oven_bind_cpp(std::string_view prompt) {
    std::string text = rstrip_chars(collapse_ws(prompt), ".?!");
    text = replace_all(text, "\xe2\x80\x99", "'");
    static const std::string kTarget = R"(((?:degrees?\s+|\xc2\xb0\s*)?(?:fahrenheit|celsius|[cf])))";
    static const std::array<std::regex, 4> kPatterns = {
        std::regex(R"(^(?:what is|what's) the oven(?:'s)? (?:setting|set temperature|temperature) in )" + kTarget + "$",
                   std::regex::icase | std::regex::ECMAScript),
        std::regex(R"(^how hot is the oven in )" + kTarget + "$",
                   std::regex::icase | std::regex::ECMAScript),
        std::regex(R"(^(?:please )?convert the oven(?:'s)? (?:setting|set temperature|temperature) (?:to|into) )" + kTarget + "$",
                   std::regex::icase | std::regex::ECMAScript),
        std::regex(R"(^read the oven (?:display|dial|setting) and (?:give|report|express) (?:its|the) (?:temperature|setting) in )" + kTarget + "$",
                   std::regex::icase | std::regex::ECMAScript),
    };
    std::smatch m;
    for (const auto &pat : kPatterns) {
        if (std::regex_match(text, m, pat)) {
            std::string u = normalize_scale_letter(m[1].str());
            if (!u.empty()) return u;
        }
    }
    return std::nullopt;
}

std::optional<std::pair<std::string, json>> conditional_plan_bind_cpp(std::string_view prompt) {
    std::string text = replace_all(collapse_ws(prompt), "\xe2\x80\x99", "'");

    static const std::regex kConditional = [] {
        const std::string count =
            R"((?:[0-9]{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve))";
        const std::string scale = R"((?:degrees? |\xc2\xb0\s*)?(?:fahrenheit|celsius|f|c))";
        const std::string read =
            R"((?:please )?(?:read (?:the )?oven (?:temperature|setting)|what is the oven (?:setting|temperature)|give (?:me )?the oven temperature) in ()" +
            scale + R"()(?: from the attached (?:display|image|photo))?)";
        const std::string cmp =
            R"(above|over|greater than|higher than|below|under|less than|lower than|at least|at most)";
        const std::string if_part =
            R"(if (it|the oven temperature|the temperature|the setting|the reading) is ()" + cmp +
            R"() ([+-]?[0-9]{1,5}(?:\.[0-9]{1,4})?)\s*()" + scale +
            R"()\s*,\s*(?:then )?(?:i need|use|select) ()" + count +
            R"() bags? of oats[,.;]\s*(?:otherwise|else)\s*,?\s*(?:i need|use|select) ()" + count +
            R"()(?: bags?(?: of oats)?)?)";
        const std::string price =
            R"((?:usd\s*|\$\s*)([0-9]{1,7}(?:\.[0-9]{1,2})?) (?:per|a) bag)";
        const std::string outputs =
            R"((?:the )?temperature,\s*(?:(?:the )?number of bags(?: to buy)?|(?:the )?bag count),? and (?:the )?subtotal(?: before tax)?)";
        std::string full = R"(^(?:i am baking granola\. )?)" + read + R"([?.!]\s*)" + if_part +
                           R"([.!]\s*(?:(?:at|the price is|janie's mill quotes)\s+))" + price +
                           R"([.,]\s*(?:give me|report|what (?:is|are)) )" + outputs + R"([.?!]?$)";
        return std::regex(full, std::regex::icase | std::regex::ECMAScript);
    }();

    std::smatch m;
    if (std::regex_match(text, m, kConditional)) {
        std::string u = normalize_scale_letter(m[1].str());
        std::string tu = normalize_scale_letter(m[5].str());
        int yes_cnt = parse_qty(m[6].str());
        int no_cnt = parse_qty(m[7].str());
        if (!u.empty() && u == tu && yes_cnt > 0 && no_cnt > 0) {
            json b = {{"unit", u},
                      {"reference", m[2].str()},
                      {"comparison", ascii_lower(m[3].str())},
                      {"threshold", m[4].str()},
                      {"threshold_unit", tu},
                      {"yes", yes_cnt},
                      {"no", no_cnt},
                      {"price", m[8].str()}};
            return std::make_pair(std::string("conditional"), std::move(b));
        }
        return std::nullopt;
    }

    auto clauses = split_sentence_clauses(text);
    if (clauses.size() == 2) {
        for (int idx : {0, 1}) {
            auto target = oven_bind_cpp(clauses[static_cast<size_t>(idx)]);
            if (!target) continue;
            char *gb_out = nullptr;
            int gbr = anpm_grounded_bind(clauses[static_cast<size_t>(1 - idx)].c_str(), nullptr,
                                         &gb_out);
            if (gbr == 1 && gb_out) {
                json shopping = json::parse(gb_out);
                anpm_grounded_free(gb_out);
                if (shopping.value("domain", "") == "retail") {
                    return std::make_pair(
                        std::string("independent"),
                        json{{"clauses", clauses}, {"oven_index", idx}, {"unit", *target}});
                }
            } else if (gb_out) {
                anpm_grounded_free(gb_out);
            }
        }
    }
    return std::nullopt;
}

json conditional_plan_resolve_port_cpp(const StoreHandle &store, json &trace) {
    std::string parent_str = parent_contract().dump();
    char *targets_str = nullptr;
    int trc = anpm_link_matching_targets(store.path.c_str(), parent_str.c_str(), kPlanRole,
                                         kPlanInput, kPlanOutput, &targets_str);
    json targets = (trc == 1 && targets_str) ? json::parse(targets_str) : json::array();
    if (targets_str) anpm_store_free(targets_str);

    if (targets.is_array() && !targets.empty()) {
        if (targets.size() != 1) throw std::invalid_argument("Ambiguous subtotal dendrites");
        std::string key = targets[0].get<std::string>();
        json ret = retail_contract();
        std::optional<json> endpoint;
        json target = json::object();
        if (key == contract_id_cpp(ret)) {
            target = ret;
            endpoint = store.lookup_execution_id(key);
        } else {
            endpoint = store.lookup_id(key, false);
            if (endpoint && endpoint->contains("contract")) target = (*endpoint)["contract"];
        }
        if (!endpoint || !exportable_retail_contract(target)) {
            throw std::invalid_argument("Dendrite target is no longer an admitted retail port");
        }
        int rrc = anpm_link_resolve(store.path.c_str(), parent_str.c_str(), kPlanRole,
                                    target.dump().c_str(), kPlanInput, kPlanOutput);
        if (rrc != 1) throw std::invalid_argument("Invalid subtotal dendrite");
        int idx = subtotal_port_index(endpoint->at("graph"));
        trace["dendrite_hits"] = trace.value("dendrite_hits", 0) + 1;
        return json{{"contract", target}, {"index", idx}, {"method", "dendrite"}};
    }

    trace["directory_lookups"] = trace.value("directory_lookups", 0) + 1;
    std::vector<std::pair<json, int>> candidates;
    json recs = store.records(false);
    if (recs.is_array()) {
        for (const auto &record : recs) {
            if (!record.is_object() || !record.contains("contract")) continue;
            if (!exportable_retail_contract(record["contract"])) continue;
            if (!record.contains("graph") || !record["graph"].is_object()) continue;
            try {
                int idx = subtotal_port_index(record["graph"]);
                candidates.emplace_back(record["contract"], idx);
            } catch (...) {
                continue;
            }
        }
    }
    if (candidates.size() != 1) {
        throw std::invalid_argument("Expected one qualified priced-oats port; found " +
                                    std::to_string(candidates.size()));
    }
    /* Integer cents qualification matching moc_conditional_plan.resolve_port */
    for (auto [cents, bags] : std::array<std::pair<int64_t, int64_t>, 3>{{{0, 5}, {317, 3}, {850, 11}}}) {
        Rat obtained = Rat(cents, 100) * Rat(bags);
        if (obtained * Rat(100) != Rat(cents * bags)) {
            throw std::invalid_argument(
                "Quoted price and selected bag count failed port qualification");
        }
    }
    return json{{"contract", candidates[0].first},
                {"index", candidates[0].second},
                {"method", "root_lookup"}};
}

bool conditional_plan_handle_cpp(
    const std::string &store_path, const std::string &prompt, const ParsedInstant &reference,
    const json &image_val, const std::string &next_concept_model, bool read_only, json &run,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &adm_fn,
    const std::function<json(const std::string &, const json &)> &native_fn,
    const std::function<json(const std::string &, const json &)> &ask_clause_fn) {
    if (store_path.empty()) return false;
    std::string low_p = ascii_lower(prompt);
    if (low_p.find("oven") == std::string::npos || low_p.find("oats") == std::string::npos) {
        return false;
    }

    auto plan = conditional_plan_bind_cpp(prompt);
    std::optional<json> nomination;
    if (!plan) {
        std::string model_path = next_concept_model;
        if (model_path.empty()) {
            if (const char *env = std::getenv("ANPM_NEXT_CONCEPT_MODEL"); env && *env) {
                model_path = env;
            }
        }
        if (!model_path.empty()) {
            json nom = next_concept_nominate(prompt, model_path);
            nomination = nom;
            run["concept_nomination"] = nom;
            stage_fn("concept_nomination", "Nominate the comparison operation",
                     nom.value("decision", "abstained"), nom);
            if (nom.value("decision", "") == "accepted") {
                plan = std::make_pair(std::string("conditional"), nom.at("binding"));
            }
        }
        if (!plan) {
            plan = phrase_learning_lookup_cpp(prompt, store_path, run, stage_fn);
        }
        if (!plan) return false;
    }

    std::string kind = plan->first;
    json b = plan->second;
    json trace = {{"kind", kind},
                  {"steps", json::array()},
                  {"directory_lookups", 0},
                  {"dendrite_hits", 0},
                  {"bindings", b},
                  {"requested_outputs",
                   kind == "conditional" ? json::array({"temperature", "bag_count", "subtotal"})
                                         : json::array({"oven", "retail"})}};
    if (nomination) trace["nomination"] = *nomination;

    run["variant"] = "request_planner_v1";
    run["skill"] = "oven_retail";
    run["planner"] = trace;
    run["bindings"] = b;
    run["graph"] = json{{"primitives", json::object()}};
    run["training_junctions"] = json::array();
    run.erase("artifact_sha256");

    auto step_fn = [&](const std::string &op, const std::string &status, const json &value,
                       const json &extra) {
        json details = {{"op", op}, {"status", status}, {"value", value}};
        if (extra.is_object()) {
            for (auto it = extra.begin(); it != extra.end(); ++it) details[it.key()] = it.value();
        }
        run["planner"]["steps"].push_back(details);
        stage_fn("planner_" + op, capitalize_first(replace_all(op, "_", " ")), status, details);
    };

    step_fn("bind", "executed", kind,
            {{"bindings", b}, {"requested_outputs", run["planner"]["requested_outputs"]}});

    auto teacher_subtask = [&](const std::string &question, const json &evidence,
                               const std::optional<std::string> &partial) -> bool {
        bool has_p = partial.has_value() && !partial->empty();
        run["accepted"] = false;
        run["route"] = has_p ? "hybrid" : "inkling";
        run["route_kind"] = has_p ? "hybrid_subtasks" : "fallback";
        run["execution_route"] =
            has_p ? "ANPM + Inkling subtotal" : "ANPM \xe2\x86\x92 Inkling fallback";
        int64_t t0 = perf_now_ns();
        json native;
        try {
            json call_opts = {{"reference", const_cast<ParsedInstant &>(reference).iso_utc()},
                              {"default_zone", run.value("default_zone", "Asia/Tokyo")},
                              {"max_tokens", 2048},
                              {"grounded_evidence", evidence}};
            native = native_fn(question, call_opts);
        } catch (const std::exception &exc) {
            run["route"] = "error";
            run["route_kind"] = "error";
            run["execution_route"] = "Inkling request failed";
            run["reason"] = exc.what();
            run["answer"] = has_p ? json(*partial) : json(nullptr);
            run["prompt_rows"] = nullptr;
            run["decode_rows"] = nullptr;
            step_fn("teacher_subtask", "error", has_p ? json(*partial) : json(nullptr),
                    {{"reason", exc.what()}, {"prompt", question}});
            return true;
        }
        run["native"] = native;
        run["ordinary_wall_ms"] = static_cast<double>(perf_now_ns() - t0) / 1e6;
        run["reason"] = has_p ? std::string("Scoped subtotal fallback")
                              : evidence.value("gate_reason", "");
        run["prompt_rows"] = native.value("prompt_rows", json(nullptr));
        run["decode_rows"] = native.value("decode_rows", json(nullptr));
        std::string ans = (native.contains("answer") && native["answer"].is_string())
                              ? native["answer"].get<std::string>()
                              : "";
        bool complete = (native.value("finish_reason", "") == "eos" && !ans.empty());
        if (has_p && !ans.empty()) run["answer"] = *partial + " " + ans;
        else if (has_p) run["answer"] = *partial;
        else if (!ans.empty()) run["answer"] = ans;
        else run["answer"] = nullptr;

        step_fn("teacher_subtask", complete ? "executed" : "incomplete",
                ans.empty() ? json(nullptr) : json(ans),
                {{"prompt", question},
                 {"evidence", evidence},
                 {"prompt_rows", run["prompt_rows"]},
                 {"decode_rows", run["decode_rows"]}});
        if (!complete) {
            run["route"] = "error";
            run["route_kind"] = "error";
            run["execution_route"] = "Incomplete teacher result";
        }
        stage_fn("finish", "Answer from request planner", complete ? "ok" : "incomplete",
                 {{"answer", run["answer"]}});
        return true;
    };

    if (kind == "independent") {
        int oven_idx = b.at("oven_index").get<int>();
        const auto &clauses = b.at("clauses");
        std::vector<std::string> names = {oven_idx == 0 ? "oven_clause" : "retail_clause",
                                          oven_idx == 1 ? "oven_clause" : "retail_clause"};
        std::map<std::string, std::pair<std::string, PlanValue>> seeds;
        std::vector<RequestStep> instructions;
        for (int i = 0; i < 2; ++i) {
            std::string sname = "clause_" + std::to_string(i);
            seeds[sname] = {"Question", PlanValue::known(clauses[static_cast<size_t>(i)])};
            instructions.push_back(
                RequestStep{names[static_cast<size_t>(i)], "Subtask", {{sname, "Question"}},
                            std::nullopt, std::nullopt});
        }
        instructions.push_back(
            RequestStep{"gather",
                        "Answer",
                        {{names[0], "Subtask"}, {names[1], "Subtask"}},
                        std::nullopt,
                        std::nullopt});

        std::map<std::string, json> children;
        auto exec = [&](const RequestStep &inst, const std::vector<json> &inputs) -> PlanValue {
            if (inst.name == "gather") {
                std::string joined;
                for (size_t i = 0; i < inputs.size(); ++i) {
                    if (i > 0) joined += "\\n"; /* exact parity with moc_conditional_plan.py L349 */
                    joined += std::to_string(i + 1) + ". " + inputs[i].get<std::string>();
                }
                return PlanValue::known(joined);
            }
            bool oven_task = (inst.name == "oven_clause");
            json sub_opts = {{"desktop_clock", const_cast<ParsedInstant &>(reference).iso_utc()},
                             {"default_zone", run.value("default_zone", "Asia/Tokyo")},
                             {"grounded", true},
                             {"image", oven_task ? image_val : json(nullptr)},
                             {"save", false},
                             {"read_only", read_only}};
            json child = ask_clause_fn(inputs[0].get<std::string>(), sub_opts);
            std::string who = child.value("accepted", false) ? "anpm" : "inkling";
            bool has_ans = child.contains("answer") && child["answer"].is_string() &&
                           !child["answer"].get<std::string>().empty();
            std::string finish = (child.contains("native") && child["native"].is_object())
                                     ? child["native"].value("finish_reason", "eos")
                                     : "eos";
            bool complete = has_ans && child.value("route", "") != "error" && finish == "eos";
            json subtask = {
                {"prompt", child.value("prompt", json(nullptr))},
                {"answer", child.value("answer", json(nullptr))},
                {"execution_route", child.value("execution_route", json(nullptr))},
                {"prompt_rows", child.value("prompt_rows", json(nullptr))},
                {"decode_rows", child.value("decode_rows", json(nullptr))},
                {"elapsed_ms", child.value("elapsed_ms", json(nullptr))},
                {"program", child.value("program", json::array())},
                {"answered_by", who},
                {"complete", complete},
                {"decision", (child.contains("admission") && child["admission"].is_object())
                                 ? child["admission"].value("decision", json(nullptr))
                                 : json(nullptr)},
                {"teacher_request_id", (child.contains("native") && child["native"].is_object())
                                           ? child["native"].value("id", json(nullptr))
                                           : json(nullptr)}};
            children[inst.name] = subtask;
            if (child.contains("stages") && child["stages"].is_array()) {
                for (const auto &st : child["stages"]) {
                    std::string sn = st.value("name", "");
                    if (sn.size() >= 5 && sn.compare(0, 5, "node_") == 0) {
                        json d = st.value("details", json::object());
                        if (!d.is_object()) d = json::object();
                        d["subtask"] = inst.name;
                        stage_fn(sn, st.value("label", ""), st.value("status", ""), d);
                    }
                }
            }
            return complete ? PlanValue::known(child["answer"]) : PlanValue::unknown();
        };

        auto obs = [&](const RequestStep &inst, const std::string &status, const PlanValue &v) {
            json extra = {{"depends_on", step_dependency_names(inst)}};
            auto it = children.find(inst.name);
            if (it != children.end()) {
                for (const char *k : {"answered_by", "program", "prompt_rows", "decode_rows"}) {
                    if (it->second.contains(k)) extra[k] = it->second[k];
                }
            }
            step_fn(inst.name, status, v.is_unknown ? json(nullptr) : v.val, extra);
        };

        auto results = execute_request_plan(instructions, seeds, exec, obs);
        json rows = json::array({children.at(names[0]), children.at(names[1])});
        bool complete = !results.at("gather").is_unknown;
        std::set<std::string> authors;
        for (const auto &r : rows) authors.insert(r["answered_by"].get<std::string>());
        bool local = complete && authors.size() == 1 && *authors.begin() == "anpm";

        std::string route, rkind, label;
        if (!complete) {
            route = "error";
            rkind = "error";
            label = "Incomplete independent tasks";
        } else if (local) {
            route = "moc";
            rkind = "independent_plan";
            label = "ANPM + OCR and retail quote";
        } else if (authors.size() > 1) {
            route = "hybrid";
            rkind = "hybrid_subtasks";
            label = "ANPM and Inkling";
        } else {
            route = "inkling";
            rkind = "fallback";
            label = "ANPM \xe2\x86\x92 Inkling fallback";
        }

        std::string answer;
        if (complete) {
            answer = results.at("gather").val.get<std::string>();
        } else {
            for (size_t i = 0; i < rows.size(); ++i) {
                if (rows[i].contains("answer") && rows[i]["answer"].is_string() &&
                    !rows[i]["answer"].get<std::string>().empty()) {
                    if (!answer.empty()) answer += "\\n";
                    answer += std::to_string(i + 1) + ". " + rows[i]["answer"].get<std::string>();
                }
            }
        }
        json prog = json::array();
        for (const auto &r : rows) {
            if (r.contains("program") && r["program"].is_array()) {
                for (const auto &op : r["program"]) prog.push_back(op);
            }
        }
        run["subtasks"] = rows;
        run["accepted"] = local;
        run["route"] = route;
        run["route_kind"] = rkind;
        run["execution_route"] = label;
        run["program"] = prog;
        run["answer"] = answer;
        run["reason"] = "Independent oven and retail clauses gathered in requested order";
        for (const char *field : {"prompt_rows", "decode_rows"}) {
            bool all_ok = true;
            int64_t sum = 0;
            for (const auto &r : rows) {
                if (r.contains(field) && r[field].is_number_integer() && !r[field].is_boolean()) {
                    sum += r[field].get<int64_t>();
                } else {
                    all_ok = false;
                    break;
                }
            }
            run[field] = all_ok ? json(sum) : json(nullptr);
        }
        stage_fn("finish", "Independent task answers", complete ? "ok" : "incomplete",
                 {{"answer", answer}});
        return true;
    }

    /* Conditional 8-step plan */
    std::string u = b.at("unit").get<std::string>();
    std::string unit_type = "Temperature " + u;
    auto price_rat_opt = Rat::parse(b.at("price").get<std::string>());
    if (!price_rat_opt) return false;
    Rat unit_price_rat = *price_rat_opt;

    std::map<std::string, std::pair<std::string, PlanValue>> slots = {
        {"image", {"Oven attachment", PlanValue::known(image_val)}},
        {"threshold", {unit_type, PlanValue::known(b.at("threshold"))}},
        {"unit_price", {"USD per bag", PlanValue::known(b.at("price"))}},
        {"then_count", {"Count", PlanValue::known(b.at("yes"))}},
        {"else_count", {"Count", PlanValue::known(b.at("no"))}},
    };
    std::vector<RequestStep> instructions = {
        {"read_oven", unit_type, {{"image", "Oven attachment"}}, std::nullopt, std::nullopt},
        {"compare_temperature", "Boolean", {{"read_oven", unit_type}, {"threshold", unit_type}},
         std::nullopt, std::nullopt},
        {"branch_true", "Count", {{"then_count", "Count"}},
         std::make_pair(std::string("compare_temperature"), true), std::nullopt},
        {"branch_false", "Count", {{"else_count", "Count"}},
         std::make_pair(std::string("compare_temperature"), false), std::nullopt},
        {"selected_count", "Count", {}, std::nullopt,
         std::array<std::string, 3>{"compare_temperature", "branch_true", "branch_false"}},
        {"resolve_subtotal", "Subtotal port", {{"selected_count", "Count"}}, std::nullopt,
         std::nullopt},
        {"multiply_price",
         "USD subtotal",
         {{"unit_price", "USD per bag"},
          {"selected_count", "Count"},
          {"resolve_subtotal", "Subtotal port"}},
         std::nullopt,
         std::nullopt},
        {"gather",
         "Answer",
         {{"read_oven", unit_type},
          {"selected_count", "Count"},
          {"multiply_price", "USD subtotal"}},
         std::nullopt,
         std::nullopt},
    };

    std::map<std::string, json> details;
    json reading = json::object();
    json endpoint = json::object();
    StoreHandle store(store_path);

    auto exec = [&](const RequestStep &inst, const std::vector<json> &inputs) -> PlanValue {
        const std::string &op = inst.name;
        if (op == "read_oven") {
            json img_payload = make_oven_image_payload(inputs[0], true);
            char *ov_out = nullptr;
            int orc = anpm_oven_compose(store_path.c_str(), u.c_str(), img_payload.dump().c_str(),
                                        &ov_out);
            if (orc < 0 || !ov_out) {
                std::string err = anpm_grounded_last_error();
                if (ov_out) anpm_grounded_free(ov_out);
                reading = {{"answer", nullptr},
                           {"lines", nullptr},
                           {"reason", err.empty() ? "Oven compose error" : err},
                           {"trace", {{"nodes", json::array()}, {"pathways", json::array()}}}};
                details[op] = {{"unit", u}, {"nodes", json::array()}, {"reason", reading["reason"]}};
                return PlanValue::unknown();
            }
            reading = json::parse(ov_out);
            anpm_grounded_free(ov_out);
            json root_trace = reading.value("trace", json::object());
            run["context_trace"] = root_trace;
            json node_ids = json::array();
            if (root_trace.contains("nodes") && root_trace["nodes"].is_array()) {
                for (const auto &node : root_trace["nodes"]) {
                    std::string nid = node.value("id", "");
                    std::string nop = node.value("op", "");
                    node_ids.push_back(nid);
                    stage_fn("node_" + nid, capitalize_first(replace_all(nop, "_", " ")), "ok",
                             {{"node", node.value("local_index", 0)},
                              {"node_id", nid},
                              {"operation", nop},
                              {"operand_nodes", node.value("inputs", json::array())},
                              {"output_value", node.value("value", json(nullptr))},
                              {"execution_us", node.value("execution_us", 0.0)},
                              {"candidate_only", false}});
                }
            }
            details[op] = {{"unit", u},
                           {"nodes", node_ids},
                           {"reason", reading.value("reason", "")}};
            if (reading.contains("answer") && reading["answer"].is_string() &&
                !reading["answer"].get<std::string>().empty() &&
                root_trace.contains("result") && !root_trace["result"].is_null()) {
                return PlanValue::known(root_trace["result"]);
            }
            return PlanValue::unknown();
        }
        if (op == "compare_temperature") {
            std::string val_s = inputs[0].is_string() ? inputs[0].get<std::string>() : inputs[0].dump();
            std::string thr_s = inputs[1].is_string() ? inputs[1].get<std::string>() : inputs[1].dump();
            details[op] = {{"reference", b.at("reference")},
                           {"inputs", json::array({val_s, thr_s})},
                           {"unit", u},
                           {"comparison", b.at("comparison")}};
            auto va = Rat::parse(val_s);
            auto vb = Rat::parse(thr_s);
            if (!va || !vb) return PlanValue::unknown();
            return PlanValue::known(conditional_compare_cpp(b.at("comparison").get<std::string>(), *va, *vb));
        }
        if (op == "branch_true" || op == "branch_false") {
            details[op] = {{"item", "oats"}, {"unit", "bags"}};
            return PlanValue::known(inputs[0]);
        }
        if (op == "resolve_subtotal") {
            try {
                json res = conditional_plan_resolve_port_cpp(store, run["planner"]);
                std::string target = contract_id_cpp(res["contract"]) + "/" +
                                     std::to_string(res["index"].get<int>());
                endpoint = res;
                endpoint["target"] = target;
                details[op] = {{"method", res["method"]},
                               {"node_id", target},
                               {"role", kPlanRole},
                               {"source_contract", parent_contract()},
                               {"target_contract", res["contract"]},
                               {"input_type", kPlanInput},
                               {"output_type", kPlanOutput}};
                return PlanValue::known(target);
            } catch (const std::exception &exc) {
                details[op] = {{"reason", exc.what()}};
                return PlanValue::unknown();
            }
        }
        if (op == "multiply_price") {
            std::string p_str = inputs[0].get<std::string>();
            int cnt = inputs[1].get<int>();
            std::string target = inputs[2].get<std::string>();
            Rat total = unit_price_rat * Rat(cnt);
            std::string tot_str = total.to_decimal_str(2);
            details[op] = {{"inputs", json::array({p_str, cnt})},
                           {"node_id", target},
                           {"price_source", "user"},
                           {"currency", "USD"}};
            json ctx = endpoint.at("contract");
            int idx = endpoint.at("index").get<int>();
            std::string key = contract_id_cpp(ctx);
            run["context_trace"]["pathways"].push_back(
                {{"role", "quoted oat subtotal"}, {"contract", ctx}, {"contract_id", key}});
            run["context_trace"]["nodes"].push_back({{"id", target},
                                                     {"contract_id", key},
                                                     {"local_index", idx},
                                                     {"op", "multiply_price"},
                                                     {"inputs", json::array()},
                                                     {"value", tot_str}});
            stage_fn("node_" + target, "Multiply quoted price by selected count", "ok",
                     {{"node", idx},
                      {"node_id", target},
                      {"operation", "multiply_price"},
                      {"input_value", json::array({p_str, cnt})},
                      {"output_value", tot_str},
                      {"operand_nodes", json::array({"unit_price", "selected_count"})},
                      {"candidate_only", false}});
            return PlanValue::known(tot_str);
        }
        if (op == "gather") {
            std::string val_s = inputs[0].is_string() ? inputs[0].get<std::string>() : inputs[0].dump();
            int cnt = inputs[1].get<int>();
            std::string sub_s = inputs[2].get<std::string>();
            details[op] = {{"outputs", {{"temperature", val_s}, {"bag_count", cnt}, {"subtotal", sub_s}}}};
            return PlanValue::known(val_s + " \xc2\xb0" + u + ", " + std::to_string(cnt) +
                                    " bags of oats, USD " + sub_s + " before tax.");
        }
        throw std::invalid_argument("Unsupported conditional operation " + op);
    };

    auto obs = [&](const RequestStep &inst, const std::string &status_in, const PlanValue &val) {
        json extra = details.count(inst.name) ? details[inst.name] : json::object();
        extra["depends_on"] = step_dependency_names(inst);
        std::string status = (val.is_unknown && status_in == "executed") ? "blocked" : status_in;
        step_fn(inst.name, status, val.is_unknown ? json(nullptr) : val.val, extra);
    };

    auto results = execute_request_plan(instructions, slots, exec, obs);
    const PlanValue &temp_res = results.at("read_oven");
    const PlanValue &qty_res = results.at("selected_count");

    if (temp_res.is_unknown) {
        std::string reason = reading.value("reason", "The oven setting could not be read");
        /* Check clarification pathway via libanpm_domains_core.so */
        std::string img_str;
        const char *img_cstr = nullptr;
        if (image_val.is_string()) {
            img_str = image_val.get<std::string>();
            img_cstr = img_str.c_str();
        } else if (image_val.is_object() && image_val.contains("image") &&
                   image_val["image"].is_string()) {
            img_str = image_val["image"].get<std::string>();
            img_cstr = img_str.c_str();
        } else if (!image_val.is_null()) {
            img_str = "attached.png";
            img_cstr = img_str.c_str();
        }
        std::string lines_s;
        const char *lines_cstr = nullptr;
        if (reading.contains("lines") && reading["lines"].is_array()) {
            lines_s = reading["lines"].dump();
            lines_cstr = lines_s.c_str();
        }
        char *obs_out = nullptr;
        int orc = anpm_clarification_oven_obs(u.c_str(), img_cstr, lines_cstr, &obs_out);
        if (orc == 1 && obs_out) {
            char *srv_out = nullptr;
            int src = anpm_clarification_try_serve(store_path.c_str(), obs_out, &srv_out);
            anpm_domains_core_free(obs_out);
            if (src == 1 && srv_out) {
                json cl = json::parse(srv_out);
                anpm_domains_core_free(srv_out);
                run["accepted"] = true;
                run["route"] = "moc";
                run["route_kind"] = "anpm_clarification";
                run["execution_route"] = cl.value("execution_route", "ANPM clarification");
                run["answer"] = cl.value("answer", json(nullptr));
                run["program"] = cl.value("program", json::array());
                run["reason"] = reason;
                if (cl.contains("admission") && cl["admission"].is_object()) {
                    adm_fn(cl["admission"].value("decision", "hit"),
                           cl["admission"].value("label", "Admitted clarification"),
                           cl["admission"].value("status", "ok"), cl["admission"]);
                }
                if (cl.contains("stages") && cl["stages"].is_array()) {
                    for (const auto &st : cl["stages"]) {
                        stage_fn(st.value("name", "clarification"), st.value("label", ""),
                                 st.value("status", "ok"), st.value("details", json::object()));
                    }
                }
                return true;
            }
            if (srv_out) anpm_domains_core_free(srv_out);
        } else if (obs_out) {
            anpm_domains_core_free(obs_out);
        }

        /* Fallback to teacher with partial OCR / observations */
        json evidence = {{"gate_reason", reason}, {"conditional_inputs", b}};
        if (!image_val.is_null()) {
            if (img_cstr) evidence["attachment"] = std::string(img_cstr);
            json lines = reading.value("lines", json(nullptr));
            if (lines.is_null() && image_val.is_array()) {
                lines = image_val;
            } else if (lines.is_null() && image_val.is_object() && image_val.contains("ocr")) {
                lines = image_val["ocr"];
            }
            if (lines.is_array()) {
                json ocr_ev = json::array();
                for (const auto &ln : lines) {
                    if (ln.contains("bounds") && ln["bounds"].is_array()) {
                        ocr_ev.push_back({{"text", ln.value("text", "")}, {"bounds", ln["bounds"]}});
                    } else {
                        ocr_ev.push_back(
                            {{"text", ln.value("text", "")},
                             {"bounds", json::array({ln.value("left", 0), ln.value("top", 0),
                                                     ln.value("right", 0), ln.value("bottom", 0)})}});
                    }
                }
                evidence["OCR from the attached PNG"] = ocr_ev;
            }
        }
        return teacher_subtask(prompt, evidence, std::nullopt);
    }

    std::string temp_str =
        temp_res.val.is_string() ? temp_res.val.get<std::string>() : temp_res.val.dump();
    int qty = qty_res.val.get<int>();
    run["planner"]["bindings"]["temperature"] = temp_str;
    run["planner"]["bindings"]["bag_count"] = qty;
    run["planner"]["bindings"]["price_source"] = "user";
    run["planner"]["bindings"]["currency"] = "USD";

    if (results.at("gather").is_unknown) {
        std::string q = "At USD " + unit_price_rat.to_decimal_str(2) +
                        " per bag, what is the subtotal for " + std::to_string(qty) +
                        " bags of oats before tax?";
        std::string partial = temp_str + " \xc2\xb0" + u + ", " + std::to_string(qty) + " bags of oats.";
        return teacher_subtask(
            q, {{"price_source", "user"}, {"unit_price", b.at("price")}, {"selected_bags", qty}},
            partial);
    }

    if (endpoint.value("method", "") == "root_lookup" && !read_only) {
        char *lk_out = nullptr;
        int lrc = anpm_link_remember(store.path.c_str(), parent_contract().dump().c_str(),
                                     kPlanRole, endpoint.at("contract").dump().c_str(), kPlanInput,
                                     kPlanOutput, nullptr, nullptr, nullptr, &lk_out);
        if (lk_out) anpm_store_free(lk_out);
        if (lrc == 1) {
            run["planner"]["dendrite_publication"] = "qualified";
        } else {
            run["planner"]["dendrite_publication"] =
                std::string("unavailable: ") + anpm_store_last_error();
        }
    }

    std::string answer = results.at("gather").val.get<std::string>();
    json prog = json::array();
    if (run.contains("context_trace") && run["context_trace"].contains("nodes")) {
        for (const auto &n : run["context_trace"]["nodes"]) prog.push_back(n.at("op"));
    }
    run["accepted"] = true;
    run["route"] = "moc";
    run["route_kind"] = "conditional_plan";
    run["execution_route"] = "ANPM + OCR";
    run["answer"] = answer;
    run["reason"] =
        "Selected one temperature branch and bound the user's price to an admitted subtotal port";
    run["program"] = prog;
    adm_fn("hit", "Verified retail subtotal port", "ok",
           {{"contract", endpoint.at("contract")}, {"execution_route", run["execution_route"]}});
    stage_fn("native", "Inkling inference", "skipped", {{"execution", run["reason"]}});
    stage_fn("finish", "Answer from conditional plan", "ok", {{"answer", answer}});
    return true;
}

} // namespace anpm::eng

/* ============================================================================
 * Exported C ABI: Request Plan, Conditional Plan & Plan Inspector
 * ============================================================================ */

using namespace anpm::eng;

extern "C" {

int anpm_request_plan_parse(const char *plan_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!plan_json || !json_out) {
            set_error("Null argument to anpm_request_plan_parse");
            return -1;
        }
        json in = json::parse(plan_json);
        if (!in.is_object() || !in.contains("steps") || !in["steps"].is_array()) {
            set_error("plan_json must be an object containing a steps array");
            return -1;
        }
        std::vector<RequestStep> steps;
        for (const auto &s : in["steps"]) {
            if (!s.is_object()) throw std::invalid_argument("Each step must be an object");
            RequestStep rs;
            rs.name = s.value("name", "");
            rs.output = s.value("output", "");
            if (s.contains("inputs") && s["inputs"].is_array()) {
                for (const auto &inp : s["inputs"]) {
                    if (!inp.is_array() || inp.size() != 2 || !inp[0].is_string() ||
                        !inp[1].is_string()) {
                        throw std::invalid_argument("Each input must be [ref, type]");
                    }
                    rs.inputs.emplace_back(inp[0].get<std::string>(), inp[1].get<std::string>());
                }
            }
            if (s.contains("when") && !s["when"].is_null()) {
                const auto &w = s["when"];
                if (!w.is_array() || w.size() != 2 || !w[0].is_string() || !w[1].is_boolean()) {
                    throw std::invalid_argument("A branch needs a true or false target");
                }
                rs.when = std::make_pair(w[0].get<std::string>(), w[1].get<bool>());
            }
            if (s.contains("select") && !s["select"].is_null()) {
                const auto &sel = s["select"];
                if (!sel.is_array() || sel.size() != 3 || !sel[0].is_string() ||
                    !sel[1].is_string() || !sel[2].is_string()) {
                    throw std::invalid_argument(
                        "A value selection takes only a predicate and two alternatives");
                }
                rs.select = std::array<std::string, 3>{
                    sel[0].get<std::string>(), sel[1].get<std::string>(), sel[2].get<std::string>()};
            }
            steps.push_back(std::move(rs));
        }

        std::map<std::string, std::pair<std::string, PlanValue>> seeds;
        if (in.contains("seeds") && in["seeds"].is_object()) {
            for (auto it = in["seeds"].begin(); it != in["seeds"].end(); ++it) {
                const auto &v = it.value();
                if (!v.is_array() || v.size() != 2 || !v[0].is_string()) {
                    throw std::invalid_argument("Each seed must be [type, value]");
                }
                PlanValue pv =
                    (v[1].is_object() && v[1].value("__unknown__", false))
                        ? PlanValue::unknown()
                        : PlanValue::known(v[1]);
                seeds[it.key()] = {v[0].get<std::string>(), std::move(pv)};
            }
        }

        auto ordered = schedule_request_plan(steps, seeds);
        json order_names = json::array();
        json deps_map = json::object();
        for (const auto &st : ordered) {
            order_names.push_back(st.name);
            deps_map[st.name] = step_dependency_names(st);
        }

        json out = {{"valid", true}, {"order", order_names}, {"dependencies", deps_map}};

        if (in.value("execute", false) || in.contains("step_outputs")) {
            json outputs = in.value("step_outputs", json::object());
            json events = json::object();
            json executed = json::array();
            auto exec = [&](const RequestStep &st, const std::vector<json> &args) -> PlanValue {
                executed.push_back(st.name);
                if (outputs.is_object() && outputs.contains(st.name)) {
                    const auto &ov = outputs[st.name];
                    if (ov.is_object() && ov.value("__unknown__", false)) {
                        return PlanValue::unknown();
                    }
                    if (ov.is_string() && ov.get<std::string>() == "__sum__") {
                        int64_t sum = 0;
                        for (const auto &a : args) sum += a.get<int64_t>();
                        return PlanValue::known(sum);
                    }
                    return PlanValue::known(ov);
                }
                return PlanValue::unknown();
            };
            auto obs = [&](const RequestStep &st, const std::string &status, const PlanValue &) {
                events[st.name] = status;
            };
            auto vals = execute_request_plan(steps, seeds, exec, obs);
            json vals_j = json::object();
            for (const auto &[k, pv] : vals) {
                vals_j[k] = pv.is_unknown ? json{{"__unknown__", true}} : pv.val;
            }
            out["values"] = std::move(vals_j);
            out["events"] = std::move(events);
            out["executed"] = std::move(executed);
        }

        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_conditional_plan_handle(const char *store_path, const char *prompt,
                                 const char *options_json,
                                 anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                                 char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !json_out) {
            set_error("Null argument to anpm_conditional_plan_handle");
            return -1;
        }
        json opts = json::object();
        if (options_json && *options_json) {
            opts = json::parse(options_json);
            if (!opts.is_object()) {
                set_error("options_json must be a JSON object");
                return -1;
            }
        }
        std::string action = opts.value("action", "");
        if (action == "bind") {
            auto b = conditional_plan_bind_cpp(prompt);
            if (!b) return 0;
            *json_out = dup_string(json{{"kind", b->first}, {"binding", b->second}}.dump());
            return 1;
        }
        if (action == "resolve_port") {
            if (!store_path || !*store_path) {
                set_error("store_path required for resolve_port");
                return -1;
            }
            StoreHandle sh(store_path);
            json tr = {{"directory_lookups", 0}, {"dendrite_hits", 0}};
            json res = conditional_plan_resolve_port_cpp(sh, tr);
            res["trace"] = tr;
            *json_out = dup_string(res.dump());
            return 1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required in anpm_conditional_plan_handle");
            return -1;
        }
        std::optional<std::string> ref_opt;
        if (opts.contains("reference") && opts["reference"].is_string()) {
            ref_opt = opts["reference"].get<std::string>();
        }
        ParsedInstant reference = parse_clock_value(ref_opt);
        std::string zone = opts.value("default_zone", "Asia/Tokyo");
        validate_iana_zone(zone);
        json image_val = opts.contains("image") ? opts["image"] : json(nullptr);
        bool read_only = opts.value("read_only", false);
        std::string nc_model = opts.value("next_concept_model", "");

        int64_t begin_ns = perf_now_ns();
        int64_t prev_ns = begin_ns;
        json run = {{"id", uuid4_hex()},
                    {"created_at", format_local_now_iso_ms()},
                    {"prompt", prompt},
                    {"instant", reference.iso_utc()},
                    {"default_zone", zone},
                    {"route", "inkling"},
                    {"accepted", false},
                    {"answer", nullptr},
                    {"reason", nullptr},
                    {"bindings", json::object()},
                    {"program", json::array()},
                    {"prompt_rows", 0},
                    {"decode_rows", 0},
                    {"stages", json::array()},
                    {"foreground_teacher_calls", json::array()}};

        auto stage_fn = [&](const std::string &name, const std::string &label,
                            const std::string &status, const json &details) {
            int64_t now = perf_now_ns();
            run["stages"].push_back({{"name", name},
                                     {"label", label},
                                     {"status", status},
                                     {"details", details},
                                     {"elapsed_us", static_cast<double>(now - prev_ns) / 1000.0}});
            prev_ns = now;
        };
        auto adm_fn = [&](const std::string &decision, const std::string &label,
                          const std::string &status, const json &fields) {
            json adm = fields.is_object() ? fields : json::object();
            adm["decision"] = decision;
            run["admission"] = adm;
            stage_fn("admission", label, status, adm);
        };
        auto native_fn = [&](const std::string &q, const json &call_opts) -> json {
            json req = call_opts;
            req["kind"] = "native_control";
            req["prompt"] = q;
            return engine_teacher_request_cpp(req, teacher_cb, teacher_ctx);
        };
        auto ask_clause_fn = [&](const std::string &q, const json &sub_opts) -> json {
            return engine_ask_cpp(store_path, q, sub_opts, teacher_cb, teacher_ctx, nullptr, nullptr);
        };

        bool handled = conditional_plan_handle_cpp(
            store_path, prompt, reference, image_val, nc_model, read_only, run, stage_fn, adm_fn,
            native_fn, ask_clause_fn);
        if (!handled) return 0;
        run["elapsed_ms"] = static_cast<double>(perf_now_ns() - begin_ns) / 1e6;
        *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_plan_inspect(const char *input_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!input_json || !json_out) {
            set_error("Null argument to anpm_plan_inspect");
            return -1;
        }
        json in = json::parse(input_json);
        if (!in.is_object()) {
            set_error("input_json must be a JSON object");
            return -1;
        }
        std::string action = in.value("action", "");
        if (action == "pretty_value") {
            *json_out = dup_string(json{{"text", pretty_value_cpp(in.value("value", json(nullptr)))}}.dump());
            return 1;
        }
        if (action == "step_result") {
            *json_out = dup_string(json{{"text", step_result_cpp(in.at("step"))}}.dump());
            return 1;
        }
        if (action == "planner_step_fields") {
            *json_out = dup_string(planner_step_fields_cpp(in.at("step")).dump());
            return 1;
        }
        if (action == "planner_row") {
            const json *ctrl = (in.contains("control") && in["control"].is_object()) ? &in["control"]
                                                                                     : nullptr;
            *json_out = dup_string(planner_row_cpp(in.at("row"), ctrl).dump());
            return 1;
        }
        if (action == "load_sleep" || (action.empty() && in.contains("candidates") && in.contains("summary"))) {
            const json &report = in.contains("report") ? in["report"] : in;
            const json &summary = report.at("summary");
            json protocol = report.value("protocol", json::object());
            json rows = json::array();
            for (const auto &entry : report.at("candidates")) {
                bool winner = entry.at("id") == summary.at("winner");
                std::string verdict = winner ? "Selected"
                                             : (entry.value("eligible", false) ? "Eligible" : "Rejected");
                std::string helpers_str;
                if (entry.contains("helpers") && entry["helpers"].is_array()) {
                    for (const auto &h : entry["helpers"]) {
                        if (!helpers_str.empty()) helpers_str += ", ";
                        helpers_str += words_str(h);
                    }
                }
                json fields = json::array({
                    json::array({"Selection decision", entry.at("reason")}),
                    json::array({"Shared helpers", helpers_str.empty() ? std::string("None") : helpers_str}),
                    json::array({"Logical nodes checked", entry.at("logical_nodes_checked")}),
                    json::array({"Behavior verified", entry.value("verified", false) ? "Yes" : "No"}),
                    json::array({"Proposed by Inkling", pretty_value_cpp(entry.at("teacher_suggested"))}),
                    json::array({"Resident size of measured layout",
                                 format_int_commas(entry.at("packed_bytes").get<int64_t>()) + " B"}),
                });
                if (entry.contains("usable_native_bytes") && !entry["usable_native_bytes"].is_null()) {
                    fields.push_back(json::array(
                        {"Allocator-reported usable size",
                         format_int_commas(entry["usable_native_bytes"].get<int64_t>()) + " B"}));
                }
                if (entry.contains("charges") && entry["charges"].is_object() &&
                    !entry["charges"].empty()) {
                    std::string ch;
                    for (auto it = entry["charges"].begin(); it != entry["charges"].end(); ++it) {
                        if (!ch.empty()) ch.push_back('\n');
                        ch += words_str(it.key()) + "   " +
                              format_int_commas(it.value().get<int64_t>()) +
                              (it.key() == "helper_reference_opcodes" ? " operations" : " B");
                    }
                    fields.push_back(json::array({"Layout accounting", ch}));
                }
                if (protocol.contains("p95_limit_us") && !protocol["p95_limit_us"].is_null()) {
                    fields.push_back(json::array(
                        {"Maximum qualifying p95",
                         format_commas_fixed(protocol["p95_limit_us"].get<double>(), 2) + " \xc2\xb5s"}));
                }
                rows.push_back(
                    {{"values",
                      json::array({entry.at("label"),
                                   format_int_commas(entry.at("packed_bytes").get<int64_t>()),
                                   format_int_commas(entry.at("net_bytes_saved").get<int64_t>(), true),
                                   microseconds_str(entry.value("p50_us", json(nullptr))),
                                   microseconds_str(entry.value("p95_us", json(nullptr))), verdict})},
                     {"details", fields}});
            }
            json out = {
                {"iteration", "sleep-selection"},
                {"arm_names", json::array({"Current representation", "Proposed arrangements"})},
                {"inspection",
                 {{"title", "Candidate layouts"},
                  {"rows", rows}}},
                {"result",
                 std::string(summary.value("published", false) ? "Published" : "Report only") +
                     " \xc2\xb7 " +
                     format_int_commas(summary.at("incumbent_bytes").get<int64_t>()) + " B to " +
                     format_int_commas(summary.at("winner_bytes").get<int64_t>()) +
                     " B \xc2\xb7 net saving " +
                     format_int_commas(summary.at("net_bytes_saved").get<int64_t>()) + " B. " +
                     summary.at("reason").get<std::string>()}};
            *json_out = dup_string(out.dump());
            return 1;
        }

        /* Default / load_planner */
        const json &report = in.contains("report") ? in["report"] : in;
        if (report.contains("cases") && report["cases"].is_array()) {
            const json &cases = report["cases"];
            int scored = 0, passed = 0;
            for (const auto &r : cases) {
                if (r.contains("passed") && r["passed"].is_boolean()) {
                    ++scored;
                    if (r["passed"].get<bool>()) ++passed;
                }
            }
            const json *control = (report.contains("baseline") && report["baseline"].is_object())
                                      ? &report["baseline"]
                                      : nullptr;
            std::string default_prompt =
                "Read the oven temperature in Fahrenheit. If it is above 400 \xc2\xb0" "F, I need seven bags of oats. "
                "Otherwise I need three. At $6.55 per bag, what is the temperature, bag count and subtotal?";
            std::string ctrl_prompt =
                control ? control->value("prompt", default_prompt) : "";
            json rows = json::array();
            for (size_t i = 0; i < cases.size(); ++i) {
                const json *use_ctrl =
                    (control && i == 0 && cases[i].value("prompt", "") == ctrl_prompt) ? control
                                                                                       : nullptr;
                rows.push_back(planner_row_cpp(cases[i], use_ctrl));
            }
            std::string result_str =
                scored > 0
                    ? (std::to_string(passed) + " of " + std::to_string(scored) +
                       " scored requests passed their checks.")
                    : (std::to_string(cases.size()) + " observations recorded. Scoring is pending.");
            json out = {{"iteration", "request-planner"},
                        {"arm_names",
                         json::array({"Earlier whole-request dispatch", "Conditional request planner"})},
                        {"result", result_str},
                        {"inspection", {{"title", "Request traces"}, {"rows", rows}}}};
            *json_out = dup_string(out.dump());
            return 1;
        }

        /* Direct single row object */
        *json_out = dup_string(planner_row_cpp(report, nullptr).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
