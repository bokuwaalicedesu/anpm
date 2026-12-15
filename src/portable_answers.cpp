#include "portable_internal.hpp"

#include <cctype>
#include <cstdio>
#include <regex>
#include <unordered_map>

namespace anpm::portable_detail {

namespace {

int64_t parse_hundredths(std::string_view raw) {
    size_t dot = raw.find('.');
    std::string whole = (dot == std::string_view::npos) ? std::string(raw) : std::string(raw.substr(0, dot));
    std::string frac = (dot == std::string_view::npos) ? std::string() : std::string(raw.substr(dot + 1));
    while (frac.size() < 2) frac.push_back('0');
    return 100LL * std::stoll(whole) + std::stoll(frac);
}

std::string format_money(int64_t cents) {
    int64_t dollars = cents / 100;
    int64_t rem = cents % 100;
    if (rem < 0) {
        rem += 100;
        dollars -= 1;
    }
    char buf[64];
    std::snprintf(buf, sizeof(buf), "$%lld.%02lld",
                  static_cast<long long>(dollars), static_cast<long long>(rem));
    return std::string(buf);
}

std::string normalize_prompt(std::string_view prompt) {
    std::string out;
    out.reserve(prompt.size());
    bool in_ws = true;
    for (unsigned char c : prompt) {
        if (std::isspace(c)) {
            if (!in_ws) {
                out.push_back(' ');
                in_ws = true;
            }
        } else {
            out.push_back(static_cast<char>(std::tolower(c)));
            in_ws = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

json make_defer(const std::string &reason) {
    return json{
        {"status", "deferred"},
        {"answer", nullptr},
        {"reason", reason},
        {"outputs", json::object()},
        {"pathways", json::array()},
        {"connections", json::array()},
        {"teacher_calls", 0},
    };
}

struct PortSpec {
    std::vector<std::string> inputs;
    std::vector<std::string> outputs;
};

const std::unordered_map<std::string, PortSpec> &component_ports() {
    static const std::unordered_map<std::string, PortSpec> kPorts = {
        {"math", {{"price", "quantity"}, {"subtotal"}}},
        {"economics", {{"subtotal", "rate"}, {"tax", "total"}}},
    };
    return kPorts;
}

const std::string &trace_port(const std::string &port) {
    static const std::unordered_map<std::string, std::string> kMap = {
        {"price", "unit_price_cents"},
        {"quantity", "quantity"},
        {"rate", "rate_bps"},
        {"subtotal", "subtotal_cents"},
        {"tax", "tax_cents"},
        {"total", "total_cents"},
    };
    return kMap.at(port);
}

std::string trace_root(const std::string &kind) {
    if (kind == "math") return "line_subtotal";
    if (kind == "economics") return "exclusive_tax";
    return kind;
}

struct LoadedComponent {
    Bytes blob;
    json receipt;
};

std::optional<LoadedComponent> load_goods_component(const fs::path &store_dir, anpm_store *store,
                                                    const std::string &kind) {
    std::string key = goods_identifier_cpp(kind);
    auto record = store_lookup_execution_id_cpp(store, key);
    if (!record.has_value()) return std::nullopt;
    if (!record->contains("program") || !(*record)["program"].is_array() ||
        (*record)["program"].size() != 2 || !(*record)["program"][0].is_string() ||
        !(*record)["program"][1].is_string()) {
        throw std::invalid_argument("Invalid component checkpoint");
    }
    std::string source = (*record)["program"][0].get<std::string>();
    std::string code_hex = (*record)["program"][1].get<std::string>();
    json status = claims_status_cpp(store_dir, "goods_app_component", key, source);
    if (!status.value("active", false)) return std::nullopt;

    Bytes blob;
    if (!from_hex(code_hex, blob))
        throw std::invalid_argument("Invalid component checkpoint");

    json receipt = {
        {"root", kind},
        {"graph_id", key},
        {"claim_id", status.at("claim_id")},
        {"source_id", source},
    };

    const auto &ports = component_ports();
    if (auto pit = ports.find(kind); pit != ports.end()) {
        char *ir_raw = nullptr;
        if (anpm_goods_decode_integer(blob.data(), blob.size(),
                                      static_cast<uint32_t>(pit->second.outputs.size()),
                                      &ir_raw) != 1) {
            throw std::invalid_argument(anpm_store_last_error());
        }
        std::string ir_s(ir_raw);
        anpm_store_free(ir_raw);
        json ir = json::parse(ir_s);
        receipt["arithmetic_sharing"] = json{
            {"code_bytes", blob.size()},
            {"operations", ir.at("operations")},
            {"references", ir.at("references")},
        };
    }

    return LoadedComponent{std::move(blob), std::move(receipt)};
}

std::vector<int64_t> eval_component_integer(const Bytes &blob, int64_t arg0, int64_t arg1,
                                            uint32_t output_count) {
    char *raw = nullptr;
    if (anpm_goods_eval_integer(blob.data(), blob.size(), arg0, arg1, output_count, &raw) != 1)
        throw std::invalid_argument(anpm_store_last_error());
    std::string s(raw);
    anpm_store_free(raw);
    json arr = json::parse(s);
    if (!arr.is_array() || arr.size() != output_count)
        throw std::invalid_argument("Unexpected integer evaluation output count");
    std::vector<int64_t> out;
    out.reserve(output_count);
    for (const auto &el : arr) {
        if (el.is_number_integer()) {
            out.push_back(el.get<int64_t>());
        } else if (el.is_string()) {
            out.push_back(std::stoll(el.get_ref<const std::string &>()));
        } else {
            throw std::invalid_argument("Unexpected non-integer evaluation result");
        }
    }
    return out;
}

} // namespace

std::optional<BoundPurchase> bind_purchase_cpp(std::string_view prompt) {
    if (utf8_codepoints(prompt) > 512) return std::nullopt;
    std::string norm = normalize_prompt(prompt);
    static const std::regex kPurchaseRe(
        R"(^(what is the total|how much tax and total) for ([0-9]{1,9}) ([a-z]+(?:[ -][a-z]+){0,2}) at \$([0-9]{1,9}(?:\.[0-9]{1,2})?) each with ([0-9]{1,3}(?:\.[0-9]{1,2})?)% sales tax[?.]?$)");
    std::smatch m;
    if (!std::regex_match(norm, m, kPurchaseRe)) return std::nullopt;

    int64_t rate = parse_hundredths(m[5].str());
    std::string item = m[3].str();
    static const std::regex kExcludedRe(
        R"(\b(?:exempt|untaxed|taxable|discounted|refunded|free|inclusive)\b)");
    if (rate > 10000 || std::regex_search(item, kExcludedRe)) return std::nullopt;

    BoundPurchase bp;
    bp.item = std::move(item);
    bp.quantity = std::stoll(m[2].str());
    bp.unit_price_cents = parse_hundredths(m[4].str());
    bp.rate_bps = rate;
    bp.show_tax = (m[1].str() == "how much tax and total");
    return bp;
}

json offline_answer_cpp(const fs::path &store_dir, std::string_view prompt) {
    auto bound_opt = bind_purchase_cpp(prompt);
    if (!bound_opt.has_value()) {
        return make_defer(
            "The item, price, quantity, tax basis or requested output could not be bound.");
    }
    const BoundPurchase &bp = *bound_opt;
    StoreGuard store(store_dir, 0);

    std::unordered_map<std::string, int64_t> values = {
        {"price", bp.unit_price_cents},
        {"quantity", bp.quantity},
        {"rate", bp.rate_bps},
    };

    try {
        json requested = json::array({"total", "tax", "subtotal"});
        json bound_keys = json::array({"price", "quantity", "rate"});
        json ifaces = json::object();
        for (const auto &[k, spec] : component_ports())
            ifaces[k] = json::array({spec.inputs, spec.outputs});

        char *ord_raw = nullptr;
        if (anpm_goods_order_for_ports(requested.dump().c_str(), bound_keys.dump().c_str(),
                                       ifaces.dump().c_str(), &ord_raw) != 1) {
            return make_defer(anpm_store_last_error());
        }
        std::string ord_s(ord_raw);
        anpm_store_free(ord_raw);
        auto ordered = json::parse(ord_s).get<std::vector<std::string>>();

        std::unordered_map<std::string, std::optional<LoadedComponent>> programs;
        std::vector<std::string> missing;
        for (const auto &kind : ordered) {
            auto comp = load_goods_component(store_dir, store.handle, kind);
            if (!comp.has_value()) missing.push_back(trace_root(kind));
            programs.emplace(kind, std::move(comp));
        }
        if (!missing.empty()) {
            std::string msg = "Missing verified pathway: ";
            for (size_t i = 0; i < missing.size(); ++i) {
                if (i) msg += ", ";
                msg += missing[i];
            }
            return make_defer(msg);
        }

        json paths = json::array();
        json connections = json::array();
        std::unordered_map<std::string, std::string> origin;

        for (const auto &kind : ordered) {
            const auto &comp = *programs.at(kind);
            const auto &spec = component_ports().at(kind);
            if (spec.inputs.size() != 2)
                throw std::invalid_argument("Unsupported component arity");
            int64_t a0 = values.at(spec.inputs[0]);
            int64_t a1 = values.at(spec.inputs[1]);
            auto computed = eval_component_integer(comp.blob, a0, a1,
                                                   static_cast<uint32_t>(spec.outputs.size()));
            std::string graph = comp.receipt.at("graph_id").get<std::string>();
            for (const auto &port : spec.inputs) {
                auto oit = origin.find(port);
                if (oit != origin.end()) {
                    connections.push_back(json{
                        {"from", oit->second},
                        {"to", graph},
                        {"port", trace_port(port)},
                        {"value", values.at(port)},
                    });
                }
            }
            for (size_t i = 0; i < spec.outputs.size(); ++i) {
                values[spec.outputs[i]] = computed[i];
                origin[spec.outputs[i]] = graph;
            }
            json in_map = json::object();
            for (const auto &p : spec.inputs) in_map[trace_port(p)] = values.at(p);
            json out_map = json::object();
            for (const auto &p : spec.outputs) out_map[trace_port(p)] = values.at(p);

            json path_entry = comp.receipt;
            path_entry["capability"] = trace_root(kind);
            path_entry["inputs"] = std::move(in_map);
            path_entry["outputs"] = std::move(out_map);
            paths.push_back(std::move(path_entry));
        }

        std::string answer = bp.show_tax ? ("Sales tax is " + format_money(values.at("tax")) + ". ")
                                         : "";
        answer += "The total is " + format_money(values.at("total")) + ".";

        return json{
            {"status", "answered"},
            {"answer", answer},
            {"teacher_calls", 0},
            {"outputs",
             {
                 {"subtotal_cents", values.at("subtotal")},
                 {"tax_cents", values.at("tax")},
                 {"total_cents", values.at("total")},
             }},
            {"pathways", std::move(paths)},
            {"connections", std::move(connections)},
        };
    } catch (const OsError &) {
        throw;
    } catch (const std::exception &exc) {
        return make_defer(exc.what());
    }
}

} // namespace anpm::portable_detail

extern "C" {

using namespace anpm::portable_detail;

int anpm_portable_bind_purchase(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto bp = bind_purchase_cpp(prompt);
        if (!bp.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json j = {
            {"item", bp->item},
            {"quantity", bp->quantity},
            {"unit_price_cents", bp->unit_price_cents},
            {"rate_bps", bp->rate_bps},
            {"show_tax", bp->show_tax},
        };
        *json_out = dup_string(j.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_offline_answer(const char *store_path, const char *prompt,
                                 char **json_out) {
    clear_error();
    try {
        if (!store_path || !prompt || !json_out) throw std::invalid_argument("Null argument");
        json res = offline_answer_cpp(expand_and_resolve(store_path), prompt);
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

} // extern "C"
