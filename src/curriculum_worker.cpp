#include "percentage_keys.hpp"
#include "workers_internal.hpp"

#include "anpm/domains_core.h"
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/retail.h"
#include "anpm/sleep.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"
#include "anpm/transport.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdlib>
#include <deque>
#include <iomanip>
#include <map>
#include <mutex>
#include <regex>
#include <set>
#include <sstream>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>

namespace anpm::workers_detail {

namespace {

constexpr const char *kMoneyPolicy =
    "Answer the user's question. If the calculation is fully specified, respond with exactly two lines. "
    "On line one write USD followed by the final monetary amount. On line two show the arithmetic equation. "
    "Use the original input numbers on the left of the equals sign, ordinary +, -, *, / and parentheses "
    "as needed, and the final number on the right. Do not add currency symbols to the arithmetic expression. "
    "If the request is ambiguous or incomplete, ask for clarification instead.";

constexpr const char *kPercentPolicy =
    "If this is a single, fully specified percentage-change question, answer in exactly two plain-text lines. "
    "Put the numerical result followed by its unit on line one. On line two give one arithmetic equation using "
    "the supplied numbers, +, -, *, / and parentheses, ending with = and the result. "
    "Use decimal numerals without markdown or commentary. If the question is ambiguous, missing inputs, "
    "or asks for something else, address that request normally.";

constexpr const char *kEmbeddedComponentCatalog = R"JSON({
  "version": 1,
  "courses": [
    {
      "component": "math",
      "subjects": ["basic arithmetic", "arithmetic", "basic math"],
      "family": "goods",
      "lesson": "Teach the basic math of extending a unit value by an item count. Express the repeated-unit relationship in Python as def extend(unit, count), with one return expression. Explain a check with zero units."
    },
    {
      "component": "economics",
      "subjects": ["economics", "basic economics"],
      "family": "goods",
      "lesson": "Teach the economics of an add-on transaction tax on a tax-exclusive base. Use an invented levy only. Amounts are nonnegative integer cents and the supplied rate is in basis points. Round once to cents, nearest with ties up. Write def levy(net, bps) returning a pair of tax cents and total cents. Use integer arithmetic and show both a half-cent tie and a zero-rate example."
    },
    {
      "component": "python",
      "subjects": ["python programming"],
      "family": "goods",
      "lesson": "Teach a reusable Python command-line coding skill. The caller describes its positional fields, result labels and calculation. Read all fields, check the exact argument count, parse nonnegative integers including zero, reject invalid input, invoke the supplied calculation and display its named integer results in the requested order. Describe these steps as a reusable procedure for an unrelated geometry tool."
    },
    {
      "component": "human anatomy",
      "subjects": ["human anatomy"],
      "family": "food",
      "lesson": "Teach ANPM basic human anatomy for food science."
    },
    {
      "component": "chemistry",
      "subjects": ["chemistry"],
      "family": "food",
      "lesson": "Teach ANPM basic chemistry for food science."
    },
    {
      "component": "nutrition",
      "subjects": ["nutrition"],
      "family": "food",
      "lesson": "Teach ANPM basic nutrition for food science."
    }
  ]
})JSON";

json validate_curriculum_manifest(const json &manifest) {
    if (!manifest.is_object() ||
        manifest.value("schema", "") != "anpm.curriculum.v1" ||
        !manifest.contains("id") || !manifest["id"].is_string() || trim_ascii(manifest["id"].get<std::string>()).empty() ||
        !manifest.contains("source") || !manifest["source"].is_string() || trim_ascii(manifest["source"].get<std::string>()).empty() ||
        !manifest.contains("examples") || !manifest["examples"].is_array() || manifest["examples"].empty()) {
        throw std::invalid_argument("Expected an anpm.curriculum.v1 manifest with id, source and examples");
    }
    std::set<std::string> ids;
    for (const auto &example : manifest["examples"]) {
        if (!example.is_object()) {
            throw std::invalid_argument("A curriculum example must be an object");
        }
        bool percentage = (example.value("domain", "") == "percentage_change");
        std::vector<const char *> req_keys = percentage
                                                 ? std::vector<const char *>{"id", "prompt"}
                                                 : std::vector<const char *>{"id", "prompt", "base", "parameter", "operation"};
        for (const char *k : req_keys) {
            if (!example.contains(k) || !example[k].is_string() ||
                trim_ascii(example[k].get<std::string>()).empty()) {
                throw std::invalid_argument(std::string("A curriculum example needs a nonempty ") + k);
            }
        }
        if (!percentage) {
            std::string op = example["operation"].get<std::string>();
            if (op != "flat_fee" && op != "discount") {
                throw std::invalid_argument("No installed money compiler for '" + op + "'");
            }
        }
        std::string eid = example["id"].get<std::string>();
        if (ids.count(eid)) {
            throw std::invalid_argument("Duplicate lesson id '" + eid + "'");
        }
        if (example.value("split", "train") != "train") {
            throw std::invalid_argument("Lesson '" + eid + "' is in the evaluation split");
        }
        ids.insert(eid);
    }
    return manifest;
}

json call_curriculum_teacher(const json &example,
                             const std::optional<std::string> &endpoint,
                             anpm_worker_teacher_cb teacher_cb,
                             void *teacher_ctx) {
    bool is_pct = (example.value("domain", "") == "percentage_change");
    std::string policy = is_pct ? std::string(kPercentPolicy) : std::string(kMoneyPolicy);
    std::string prompt = example.at("prompt").get<std::string>();
    int64_t start = monotonic_ns();

    json run = call_general_teacher(prompt, 2048, policy, std::nullopt, std::nullopt,
                                    endpoint, "continual-composition", std::nullopt,
                                    teacher_cb, teacher_ctx);
    if (!teacher_cb && current_adapter_id() == "native") {
        std::string nroute = run.contains("native") && run["native"].is_object()
                                 ? run["native"].value("route", "")
                                 : run.value("route", "");
        int cache_n = run.contains("engine_timings") && run["engine_timings"].is_object()
                          ? run["engine_timings"].value("cache_n", 0)
                          : 0;
        if (nroute != "inkling" || cache_n != 0) {
            throw std::runtime_error("Unexpected neural route or prompt-cache reuse");
        }
    }
    json result = json::object();
    for (const char *k : {"id", "created_at", "route", "answer", "finish_reason",
                          "prompt_rows", "decode_rows", "engine_timings", "rendered_prompt"}) {
        if (run.contains(k)) result[k] = run[k];
    }
    if (!result.contains("route")) result["route"] = "inkling";
    if (!result.contains("finish_reason")) result["finish_reason"] = "eos";
    int64_t pr = result.value("prompt_rows", int64_t(0));
    int64_t dr = result.value("decode_rows", int64_t(0));
    result["positions"] = pr + dr;
    if (run.contains("native") && run["native"].is_object() && run["native"].contains("prompt_ids")) {
        result["prompt_ids_sha256"] = sha256_hex(run["native"]["prompt_ids"].dump());
    }
    if (run.contains("tokens") && run["tokens"].is_array()) {
        json tids = json::array();
        for (const auto &t : run["tokens"]) {
            if (t.is_object() && t.contains("token_id")) tids.push_back(t["token_id"]);
        }
        result["output_ids_sha256"] = sha256_hex(tids.dump());
    }
    result["elapsed_ms"] = elapsed_ms_since(start);
    return result;
}

json compile_curriculum_numeric(const json &example,
                                const json &answer,
                                anpm_store *store,
                                const std::string &store_path) {
    if (example.value("domain", "") != "percentage_change") {
        json req = {{"example", example}, {"response", answer}, {"compile_only", false}};
        char *out_c = nullptr;
        int rc = anpm_money_learn(store_path.c_str(), req.dump().c_str(), &out_c);
        if (rc != 1 || !out_c) {
            return {{"status", "rejected"},
                    {"reason", std::string("Money compiler failed: ") + anpm_retail_last_error()}};
        }
        json res = json::parse(out_c);
        anpm_retail_free(out_c);
        return res;
    }

    std::string prompt = example.at("prompt").get<std::string>();
    char *bind_c = nullptr;
    if (anpm_pct_bind(prompt.c_str(), &bind_c) != 1 || !bind_c) {
        return {{"status", "rejected"}, {"reason", "Could not verify the supplied percentage bindings"}};
    }
    json binding = json::parse(bind_c);
    anpm_domains_core_free(bind_c);
    for (const char *k : {"operation", "base", "rate", "unit"}) {
        if (example.contains(k) && example[k] != binding.value(k, json(nullptr))) {
            return {{"status", "rejected"}, {"reason", "Could not verify the supplied percentage bindings"}};
        }
    }
    char *ctx_c = nullptr;
    if (anpm_pct_contract(binding.dump().c_str(), &ctx_c) != 1 || !ctx_c) {
        return {{"status", "rejected"}, {"reason", "Could not construct percentage contract"}};
    }
    json context = json::parse(ctx_c);
    anpm_domains_core_free(ctx_c);
    context = anpm::pct_keys::canonical(std::move(context));

    json ord = answer;
    if (!ord.contains("route")) ord["route"] = "inkling";
    if (!ord.contains("id")) ord["id"] = example.value("id", "curriculum");
    if (!ord.contains("finish_reason")) ord["finish_reason"] = "eos";
    if (!ord.contains("prompt_rows")) ord["prompt_rows"] = 1;
    char *comp_c = nullptr;
    int crc = anpm_teacher_graph_compile(ord.dump().c_str(), binding.dump().c_str(), &comp_c);
    if (crc != 1 || !comp_c) {
        std::string reason = anpm_domains_core_last_error();
        if (reason.empty()) reason = "Could not compile teacher percentage graph";
        return {{"status", "rejected"}, {"contract", context}, {"reason", reason}};
    }
    json compiled = json::parse(comp_c);
    anpm_domains_core_free(comp_c);
    json graph = compiled.at("graph");
    json evidence = compiled.at("evidence");

    char *old_c = nullptr;
    int found = anpm_store_lookup_execution(store, context.dump().c_str(), &old_c);
    json old_rec;
    if (found == 1 && old_c) {
        old_rec = json::parse(old_c);
        anpm_store_free(old_c);
    } else {
        json prog = json::array();
        for (const auto &n : graph.at("nodes")) prog.push_back(n.at("op"));
        char *prov_c = nullptr;
        int arc = anpm_store_admit(store, context.dump().c_str(), prog.dump().c_str(),
                                   evidence.dump().c_str(), graph.dump().c_str(), &prov_c);
        if (prov_c) anpm_store_free(prov_c);
        if (arc != 1) {
            return {{"status", "rejected"}, {"contract", context},
                    {"reason", std::string("Store admit failed: ") + anpm_store_last_error()}};
        }
    }
    return {
        {"status", (found == 1) ? "known" : "admitted"},
        {"contract", context},
        {"compiler_positions", 0},
        {"graph", (found == 1 && old_rec.contains("graph")) ? old_rec["graph"] : graph},
        {"teacher_evidence", evidence}
    };
}

/* --------------------- Component Curriculum Helpers --------------------- */

std::map<std::string, json> load_component_courses() {
    json catalog;
    fs::path repo_catalog = "/home/david/projects/anpm/research/component-curriculum/catalog.json";
    if (fs::is_regular_file(repo_catalog)) {
        try {
            catalog = read_json_file(repo_catalog);
        } catch (...) {
            catalog = json::parse(kEmbeddedComponentCatalog);
        }
    } else {
        catalog = json::parse(kEmbeddedComponentCatalog);
    }
    std::map<std::string, json> out;
    if (catalog.is_object() && catalog.contains("courses") && catalog["courses"].is_array()) {
        for (const auto &course : catalog["courses"]) {
            if (!course.is_object() || !course.contains("subjects")) continue;
            for (const auto &alias : course["subjects"]) {
                if (alias.is_string()) {
                    out[to_lower_ascii(alias.get<std::string>())] = course;
                }
            }
        }
    }
    return out;
}

std::optional<json> component_origin(const std::string &store_path,
                                     const ConceptRequest &frame,
                                     const std::string &source) {
    char *st_c = nullptr;
    if (anpm_claims_status(store_path.c_str(), "explanation", frame.relation().c_str(),
                           source.c_str(), &st_c) != 1 || !st_c) {
        return std::nullopt;
    }
    json status = json::parse(st_c);
    anpm_claims_free(st_c);
    if (!status.value("active", false)) return std::nullopt;

    std::string cid = status.value("claim_id", "");
    std::string eid = status.value("evidence_id", "");
    if (cid.empty() || eid.empty()) return std::nullopt;

    fs::path receipt = resolve_path(store_path) / "teaching-v1" / "claims" / cid / (eid + ".json");
    /* Let OSError propagate when witness file is missing (matching test_component_curriculum.py:48) */
    json proof = read_json_file(receipt);
    if (digest_json(proof) != eid ||
        proof.value("domain", "") != "explanation" ||
        proof.value("relation", "") != frame.relation()) {
        return std::nullopt;
    }
    if (!proof.contains("evidence") || !proof["evidence"].is_object()) return std::nullopt;
    const json &ev = proof["evidence"];
    std::string provider = ev.contains("teacher_provider") && ev["teacher_provider"].is_string()
                               ? ev["teacher_provider"].get<std::string>() : "";
    std::string adapter;
    if (ev.contains("teacher_adapter") && ev["teacher_adapter"].is_string() &&
        !ev["teacher_adapter"].get<std::string>().empty()) {
        adapter = ev["teacher_adapter"].get<std::string>();
    } else if (provider == "Inkling 2 Mini") {
        adapter = "native";
    }
    if (!proof.contains("checks") || !proof["checks"].is_object()) return std::nullopt;
    const json &checks = proof["checks"];
    bool checks_ok = checks.contains("target") && checks.contains("control");
    for (auto it = checks.begin(); it != checks.end(); ++it) {
        if (!it.value().is_boolean() || !it.value().get<bool>()) checks_ok = false;
    }
    std::string tid = proof.value("teacher_id", "");
    if (adapter != current_adapter_id() || provider.empty() ||
        proof.value("source_id", "") != source || tid.empty() || !checks_ok) {
        return std::nullopt;
    }
    return json{
        {"source_id", source},
        {"claim_id", cid},
        {"evidence_id", eid},
        {"teacher_id", tid},
        {"teacher_provider", provider},
        {"teacher_adapter", adapter}
    };
}

/* --------------------- Capacity & Boundary Helpers --------------------- */

struct UnitInfo {
    const char *canon;
    int64_t mult;
};

const std::vector<UnitInfo> &byte_units() {
    static const std::vector<UnitInfo> kUnits = {
        {"KB", 1000LL},
        {"MB", 1000LL * 1000LL},
        {"GB", 1000LL * 1000LL * 1000LL},
        {"TB", 1000LL * 1000LL * 1000LL * 1000LL},
        {"KiB", 1024LL},
        {"MiB", 1024LL * 1024LL},
        {"GiB", 1024LL * 1024LL * 1024LL},
        {"TiB", 1024LL * 1024LL * 1024LL * 1024LL}
    };
    return kUnits;
}

int64_t unit_multiplier(const std::string &u) {
    for (const auto &ui : byte_units()) {
        if (u == ui.canon) return ui.mult;
    }
    return 1;
}

bool parse_decimal_scaled(const std::string &num_s, int64_t &scaled_out, int64_t scale) {
    auto dot = num_s.find('.');
    std::string whole = (dot == std::string::npos) ? num_s : num_s.substr(0, dot);
    std::string frac = (dot == std::string::npos) ? "" : num_s.substr(dot + 1);
    if (whole.empty() || frac.size() > 6) return false;
    int64_t w = std::stoll(whole);
    int64_t f = 0;
    if (!frac.empty()) {
        while (frac.size() < 6) frac.push_back('0');
        f = std::stoll(frac);
    }
    if (scale == 1) {
        if (f != 0) return false; /* fractional count capacity */
        scaled_out = w;
        return true;
    }
    /* Exact for multiples of 1000 / 1024 when frac <= 6 digits: compute via __int128 */
    __int128 num = static_cast<__int128>(w) * 1000000 + f;
    __int128 prod = num * scale;
    if (prod % 1000000 != 0) {
        /* Keep rounded exact micro-bytes if needed, or exact division */
        scaled_out = static_cast<int64_t>(prod / 1000000);
    } else {
        scaled_out = static_cast<int64_t>(prod / 1000000);
    }
    return true;
}

std::string canon_resource(const std::string &raw) {
    if (raw == "memory" || raw == "system memory" || raw == "physical memory") return "ram";
    if (raw == "disk storage" || raw == "storage space") return "disk space";
    return raw;
}

json boundary_contract(const ConceptRequest &frame, const std::string &source) {
    return {
        {"domain", "explanation_boundary"},
        {"operation", "compare_available_and_required"},
        {"explanation", frame.graph_id()},
        {"source", source},
        {"policy", "contrasting-inputs-v1"}
    };
}

std::vector<std::pair<std::string, CapacityFrame>> boundary_examples(const std::string &subject) {
    for (const char *unit : {"GB", "count"}) {
        std::vector<std::pair<std::string, CapacityFrame>> pair;
        for (int avail : {13, 27}) {
            std::string q;
            if (std::string(unit) == "count") {
                q = "I have " + std::to_string(avail) + " available " + subject +
                    ". The event needs 19 " + subject + " in total. Would more " + subject + " help?";
            } else {
                q = "I have " + std::to_string(avail) + " GB of available " + subject +
                    ". The workload needs 19 GB of " + subject + " in total. Would more " + subject + " help?";
            }
            auto parsed = capacity_bind(q);
            if (!parsed.has_value()) break;
            pair.emplace_back(q, *parsed);
        }
        if (pair.size() == 2 && pair[0].second.contract() == pair[1].second.contract()) {
            return pair;
        }
    }
    return {};
}

} // namespace

/* --------------------- CapacityFrame & capacity_bind / evaluate --------------------- */

std::string CapacityFrame::label() const {
    return (resource == "ram") ? "RAM" : resource;
}

json CapacityFrame::contract() const {
    return {
        {"domain", "capacity_comparison"},
        {"operation", "resource_fit"},
        {"resource", resource},
        {"dimension", (unit == "count") ? "count" : "bytes"},
        {"policy", "role-contrast-v1"}
    };
}

std::string CapacityFrame::contract_id() const {
    return digest_json(contract());
}

int CapacityFrame::rank() const {
    return (capacity_num > demand_num ? 1 : 0) - (capacity_num < demand_num ? 1 : 0);
}

std::string CapacityFrame::show_value(int64_t val) const {
    int64_t mult = unit_multiplier(unit);
    double v = static_cast<double>(val) / static_cast<double>(mult);
    std::ostringstream oss;
    oss << std::fixed << std::setprecision(6) << v;
    std::string s = oss.str();
    if (s.find('.') != std::string::npos) {
        while (!s.empty() && s.back() == '0') s.pop_back();
        if (!s.empty() && s.back() == '.') s.pop_back();
    }
    return s + " " + ((unit == "count") ? resource : unit);
}

std::optional<CapacityFrame> capacity_bind(const std::string &prompt) {
    if (prompt.size() > 1500) return std::nullopt;
    std::string compact;
    {
        std::istringstream iss(prompt);
        std::string w;
        while (iss >> w) {
            if (!compact.empty()) compact.push_back(' ');
            compact += w;
        }
    }
    static const std::regex kQ(
        R"(^(.+)[\s,.;!?]+(?:(?:would|will|can|could|does|would it help to) (.+?) (?:help|be useful)|is (.+?) useful)\s*[?.!]*$)",
        std::regex::icase);
    std::smatch qm;
    if (!std::regex_match(compact, qm, kQ)) return std::nullopt;
    std::string body = qm[1].str();
    std::string req = to_lower_ascii(qm[2].matched ? qm[2].str() : qm[3].str());
    static const std::regex kSlot(
        R"(^(?:(?:adding|installing|getting) )?(?:more|extra|additional)(?: ([a-z][a-z -]*))?$|^(?:adding|installing) ([a-z][a-z -]*)$)");
    std::smatch sm;
    if (!std::regex_match(req, sm, kSlot)) return std::nullopt;
    std::string goal = sm[1].matched ? sm[1].str() : (sm[2].matched ? sm[2].str() : "");

    while (!body.empty() && std::string(" .,;!?").find(body.back()) != std::string::npos) body.pop_back();

    /* Split body into 2 clauses on " and ", ",", ";", or sentence "." */
    std::vector<std::string> clauses;
    {
        std::string cur;
        for (size_t i = 0; i < body.size();) {
            if (body[i] == ',' || body[i] == ';') {
                clauses.push_back(trim_ascii(cur));
                cur.clear();
                ++i;
                while (i < body.size() && body[i] == ' ') ++i;
                continue;
            }
            if (body[i] == '.') {
                bool prev_dig = (i > 0 && std::isdigit(static_cast<unsigned char>(body[i - 1])));
                bool next_dig = (i + 1 < body.size() && std::isdigit(static_cast<unsigned char>(body[i + 1])));
                if (!(prev_dig && next_dig)) {
                    clauses.push_back(trim_ascii(cur));
                    cur.clear();
                    ++i;
                    while (i < body.size() && body[i] == ' ') ++i;
                    continue;
                }
            }
            if (i + 5 <= body.size() && to_lower_ascii(body.substr(i, 5)) == " and ") {
                clauses.push_back(trim_ascii(cur));
                cur.clear();
                i += 5;
                continue;
            }
            cur.push_back(body[i++]);
        }
        if (!trim_ascii(cur).empty()) clauses.push_back(trim_ascii(cur));
    }
    if (clauses.size() != 2) return std::nullopt;

    static const std::string kNum = R"(((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?))";
    static const std::string kAmt = kNum + R"(\s*([kmgt]i?b))";
    static const std::string kName = R"(([a-z][a-z-]*(?: [a-z][a-z-]*){0,2}?))";
    static const std::string kSubj =
        R"((?:there (?:is|are)|(?:i|we|it) (?:have|has)|(?:my |our |the )?(?:pc|computer|laptop|desktop|system|server|machine|venue) has))";

    static const std::vector<std::regex> kResPats = {
        std::regex("^" + kSubj + " " + kAmt + R"( (?:of )?(?:(?:installed|available|usable) )?)" + kName + R"((?: installed| available)?$)", std::regex::icase),
        std::regex(R"(^(?:my |the )?(?:installed|available|usable) )" + kName + R"((?: capacity)? (?:is|totals) )" + kAmt + "$", std::regex::icase),
        std::regex(R"(^(?:my |the )?(?:machine|laptop|system|computer) (?:has|is equipped with) )" + kAmt + R"( (?:of )?)" + kName + "$", std::regex::icase)
    };
    static const std::vector<std::regex> kDemPats = {
        std::regex(R"(^(?:my |its |the |our )?(?:total )?peak (?:working set|footprint)(?: for the workload)? (?:is|reaches) )" + kAmt + "$", std::regex::icase),
        std::regex(R"(^(?:my |the |our )?(?:total |entire )?(?:workload|installation|install|job) (?:needs|requires|uses) )" + kAmt + R"((?: of )" + kName + R"RE()?(?: in total| total)?$)RE", std::regex::icase),
        std::regex(R"(^(?:my |the |our |its )?(?:total|combined) (?:active |peak )?(?:memory usage|memory demand|working set) (?:peaks at|is|reaches) )" + kAmt + "$", std::regex::icase),
        std::regex(R"(^(?:my |the |our |its )?(?:entire|combined) workload (?:peaks at|reaches) )" + kAmt + R"((?: of )" + kName + R"RE()?$)RE", std::regex::icase)
    };
    static const std::regex kCntSup("^" + kSubj + " " + kNum + R"( (?:available|usable) )" + kName + "$", std::regex::icase);
    static const std::regex kCntDem(R"(^(?:the |my |our )?(?:event|job|workload|group) (?:needs|requires) )" + kNum + " " + kName + R"((?: in total| total)?$)", std::regex::icase);

    static const std::set<std::string> kDigital = {
        "ram", "memory", "physical memory", "system memory", "disk space", "storage space",
        "storage", "disk storage", "cache space", "buffer space", "available memory"
    };
    static const std::set<std::string> kStop = {
        "and", "or", "not", "but", "to", "than", "total", "need", "needs", "for", "extra"
    };
    static const std::set<std::string> kCountRes = {
        "seats", "chairs", "desks", "slots", "parking spaces", "lockers", "shelves",
        "rooms", "tickets", "berths", "storage bins"
    };

    auto parse_unit = [](const std::string &raw_u) -> std::optional<std::string> {
        if (raw_u.empty()) return "count";
        bool all_lower = true;
        for (unsigned char c : raw_u) if (std::isalpha(c) && !std::islower(c)) all_lower = false;
        if (raw_u.back() != 'B' && !all_lower) return std::nullopt; /* reject Mb/Gb bit units */
        std::string lo = to_lower_ascii(raw_u);
        for (const auto &ui : byte_units()) {
            if (to_lower_ascii(ui.canon) == lo) return std::string(ui.canon);
        }
        return std::nullopt;
    };

    std::array<std::pair<std::string, std::string>, 2> orders = {
        std::make_pair(clauses[0], clauses[1]),
        std::make_pair(clauses[1], clauses[0])
    };
    for (const auto &[a, b] : orders) {
        std::string cap_num, cap_unit, raw_res, dem_num, dem_unit, wanted_res;
        bool matched = false;
        bool is_count = false;
        for (size_t ri = 0; ri < kResPats.size(); ++ri) {
            std::smatch rm;
            if (!std::regex_match(a, rm, kResPats[ri])) continue;
            if (ri == 1) {
                raw_res = rm[1].str();
                cap_num = rm[2].str();
                cap_unit = rm[3].str();
            } else {
                cap_num = rm[1].str();
                cap_unit = rm[2].str();
                raw_res = rm[3].str();
            }
            for (const auto &dp : kDemPats) {
                std::smatch dm;
                if (std::regex_match(b, dm, dp)) {
                    dem_num = dm[1].str();
                    dem_unit = dm[2].str();
                    if (dm.size() > 3 && dm[3].matched) wanted_res = dm[3].str();
                    matched = true;
                    break;
                }
            }
            if (matched) break;
        }
        if (!matched) {
            std::smatch rm, dm;
            if (std::regex_match(a, rm, kCntSup) && std::regex_match(b, dm, kCntDem)) {
                cap_num = rm[1].str();
                raw_res = rm[2].str();
                dem_num = dm[1].str();
                wanted_res = dm[2].str();
                matched = true;
                is_count = true;
            }
        }
        if (!matched) continue;
        std::string raw_lo = to_lower_ascii(raw_res);
        bool has_stop = false;
        {
            std::istringstream iss(raw_lo);
            std::string w;
            while (iss >> w) if (kStop.count(w)) has_stop = true;
        }
        if (has_stop) continue;
        if (is_count ? !kCountRes.count(raw_lo) : !kDigital.count(raw_lo)) continue;
        std::string resource = canon_resource(raw_lo);
        if (!wanted_res.empty() && canon_resource(to_lower_ascii(wanted_res)) != resource) continue;
        static const std::regex kMemHint(R"(working set|peak footprint|memory usage|memory demand)", std::regex::icase);
        if (wanted_res.empty() && std::regex_search(b, kMemHint) && resource != "ram") continue;
        if (!goal.empty()) {
            std::string cg = canon_resource(goal);
            bool space_ok = (goal == "space" && resource.size() > 6 &&
                             resource.substr(resource.size() - 6) == " space");
            if (cg != resource && cg != raw_lo && !space_ok) continue;
        }
        auto cu = parse_unit(cap_unit);
        auto du = parse_unit(dem_unit);
        if (!cu.has_value() || !du.has_value()) return std::nullopt;
        int64_t cap_val = 0, dem_val = 0;
        if (!parse_decimal_scaled(cap_num, cap_val, unit_multiplier(*cu)) ||
            !parse_decimal_scaled(dem_num, dem_val, unit_multiplier(*du))) {
            return std::nullopt;
        }
        static const std::regex kAvail(R"(\b(?:available|usable)\b)", std::regex::icase);
        bool nominal = (resource == "ram" && !std::regex_search(a, kAvail));
        CapacityFrame fr;
        fr.resource = resource;
        fr.capacity_num = cap_val;
        fr.demand_num = dem_val;
        fr.unit = *cu;
        fr.basis = nominal ? "installed" : "available";
        return fr;
    }
    return std::nullopt;
}

CapacityEvalResult capacity_evaluate(const CapacityFrame &frame, const json &program) {
    static const std::vector<std::string> kSteps = {"read_capacity", "read_requirement", "compare_capacity"};
    static const std::map<std::string, std::string> kMechs = {
        {"PAGING", "If memory pressure is causing paging, enough additional RAM can reduce paging. It cannot guarantee a speedup."},
        {"INSTALL", "Sufficient additional free space could allow the data to fit. Installation can also have other requirements."},
        {"ROOM", "Enough additional places could accommodate the unmet demand."},
        {"OTHER", "This comparison only establishes the stated capacity limit."}
    };
    static const std::array<const char *, 3> kState = {"SHORTAGE", "EXACT", "SPARE"};
    static const std::array<const char *, 4> kEffects = {"HELP", "HEADROOM", "UNNEEDED", "UNKNOWN"};

    if (!program.is_array() || program.size() != 5) {
        throw std::invalid_argument("Invalid learned capacity program");
    }
    for (size_t i = 0; i < 3; ++i) {
        if (!program[i].is_string() || program[i].get<std::string>() != kSteps[i]) {
            throw std::invalid_argument("Invalid learned capacity program");
        }
    }
    if (!program[3].is_string() || !program[4].is_string()) {
        throw std::invalid_argument("Invalid learned capacity program");
    }
    std::string p3 = program[3].get<std::string>();
    std::string p4 = program[4].get<std::string>();
    static const std::regex kEffPat(R"(^choose_effect_[0-2]{3}$)");
    if (!std::regex_match(p3, kEffPat) || p4.rfind("mechanism_", 0) != 0) {
        throw std::invalid_argument("Invalid learned capacity program");
    }
    std::string mech = to_upper_ascii(p4.substr(10));
    if (!kMechs.count(mech)) throw std::invalid_argument("Invalid learned capacity program");
    std::string codes = p3.substr(p3.size() - 3);
    std::set<char> uniq(codes.begin(), codes.end());
    if (uniq.size() < 2 || codes[1] == '0' || codes[2] == '0' || codes[0] == '2') {
        throw std::invalid_argument("Capacity benefit contradicts the comparison guards");
    }
    int r = frame.rank();
    std::string effect = kEffects[static_cast<size_t>(codes[static_cast<size_t>(r + 1)] - '0')];
    int64_t diff = std::llabs(frame.capacity_num - frame.demand_num);
    std::string delta = frame.show_value(diff);
    std::string res_name = (frame.resource == "ram") ? "RAM" : frame.resource;
    std::string rel = (r == -1) ? ("The shortfall is " + delta + ".")
                      : (r == 0) ? "The stated requirement fits exactly, with zero headroom."
                                 : ("There is " + delta + " of spare capacity.");
    std::string eff_text;
    if (effect == "HELP") eff_text = "Extra capacity could ease this constraint. " + kMechs.at(mech);
    else if (effect == "HEADROOM") eff_text = "Extra capacity provides a margin for a larger demand.";
    else eff_text = "For the stated demand, extra capacity is unnecessary.";

    std::string basis_cap = frame.basis;
    if (!basis_cap.empty()) basis_cap[0] = static_cast<char>(std::toupper(static_cast<unsigned char>(basis_cap[0])));
    std::string answer = basis_cap + " " + res_name + ": " + frame.show_value(frame.capacity_num) +
                         ". Total requirement: " + frame.show_value(frame.demand_num) + ". " +
                         rel + " " + eff_text;
    if (frame.basis == "installed") {
        answer += " This comparison uses installed capacity. Hardware reservations can reduce usable RAM.";
    }
    return {kState[static_cast<size_t>(r + 1)], delta, answer};
}

/* --------------------- Component & Boundary Study Internals --------------------- */

json component_curriculum_study_internal(const std::string &store_path,
                                         const json &item,
                                         anpm_worker_teacher_cb teacher_cb,
                                         void *teacher_ctx) {
    ConceptRequest frame{item.value("subject", ""), "what", "", ""};
    auto courses = load_component_courses();
    auto cit = courses.find(to_lower_ascii(frame.subject));
    json base = {
        {"rules", json::array()},
        {"component", item.value("component", "")},
        {"source_id", item.value("source_id", "")},
        {"root_id", frame.root_id()},
        {"facet", frame.facet},
        {"target_facet", "applied component"},
        {"claim_id", item.value("claim_id", "")},
        {"source_teacher_id", item.value("teacher_id", "")}
    };
    auto withheld = [&](const std::string &reason, const json &extra = json::object()) -> json {
        json out = base;
        out["decision"] = "withheld";
        out["reason"] = reason;
        out["teaching_issue"] = "unverified applied component";
        for (auto it = extra.begin(); it != extra.end(); ++it) out[it.key()] = it.value();
        return out;
    };

    if (env_str("ANPM_COMPONENT_CURRICULUM", "on") == "off") {
        throw std::runtime_error("Applied curriculum paused by configuration");
    }
    if (cit == courses.end()) {
        return withheld("The registered applied lesson changed.");
    }
    const json &course = cit->second;
    std::string cver = digest_json(course);
    if (item.value("course_version", "") != cver ||
        item.value("component", "") != course.value("component", "") ||
        item.value("prompt", "") != course.value("lesson", "") ||
        item.value("root_id", "") != frame.root_id() ||
        item.value("facet", "") != "what") {
        return withheld("The registered applied lesson changed.");
    }

    auto authentic = [&]() -> bool {
        auto match = concept_stored(store_path, frame);
        if (!match.has_value() || match->source_id != item.value("source_id", "")) return false;
        try {
            auto proof = component_origin(store_path, frame, item.value("source_id", ""));
            if (!proof.has_value()) return false;
            for (auto it = proof->begin(); it != proof->end(); ++it) {
                if (!item.contains(it.key()) || item[it.key()] != it.value()) return false;
            }
            return true;
        } catch (...) {
            return false;
        }
    };

    if (!authentic()) {
        return withheld("The introductory source, confirmation or teacher changed.");
    }

    struct BgGuard {
        bool prev;
        BgGuard() : prev(agenda_background_ref()) { agenda_background_ref() = true; }
        ~BgGuard() { agenda_background_ref() = prev; }
    } bg_guard;

    int64_t start = monotonic_ns();
    std::pair<std::string, std::string> expected_t{
        item.value("teacher_adapter", "native"),
        item.value("teacher_provider", "Inkling 2 Mini")
    };
    json run = call_general_teacher(item.at("prompt").get<std::string>(), 1600,
                                    std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                                    "anpm-component-curriculum", expected_t,
                                    teacher_cb, teacher_ctx);
    if (run.value("route", "") == "error") {
        throw std::runtime_error(run.value("reason", "Model temporarily unavailable for applied lesson"));
    }
    double ms = run.value("elapsed_ms", elapsed_ms_since(start));
    int64_t counts = run.value("prompt_rows", int64_t(0)) + run.value("decode_rows", int64_t(0));
    json info = {
        {"answer_request_id", run.value("id", "")},
        {"applied_route", run.value("route", "inkling")},
        {"admission", "rejected"},
        {"teacher_request_ids", json::array({run.value("id", "")})},
        {"facet_positions", counts},
        {"elapsed_ms", ms}
    };

    std::string family = course.value("family", "");
    std::string comp_name = course.value("component", "");
    json targets = json::array();

    if (family == "goods") {
        std::string ans = run.value("answer", "");
        uint8_t *blob = nullptr;
        size_t blen = 0;
        int comp_rc = 0;
        if (comp_name == "python") {
            comp_rc = anpm_goods_compile_actions(ans.c_str(), &blob, &blen);
        } else {
            comp_rc = anpm_goods_compile_function(comp_name.c_str(), ans.c_str(), &blob, &blen);
        }
        if (comp_rc == 1 && blob && blen > 0) {
            bool passed = true;
            json checks = {{"target", true}, {"control", true}};
            if (comp_name != "python") {
                char *chk_c = nullptr;
                int chk_rc = anpm_goods_check_math(comp_name.c_str(), blob, blen, &chk_c);
                if (chk_rc == 1 && chk_c) {
                    checks = json::parse(chk_c);
                    anpm_store_free(chk_c);
                    for (auto it = checks.begin(); it != checks.end(); ++it) {
                        if (!it.value().is_boolean() || !it.value().get<bool>()) passed = false;
                    }
                } else {
                    passed = false;
                }
            }
            if (passed && authentic()) {
                std::string hex_prog = to_hex(blob, blen);
                std::string gid = to_hex(sha256_bytes(blob, blen));
                json contract = {{"domain", "goods_component"}, {"component", comp_name}, {"policy", "goods-ir-v1"}};
                json ev = {{"teacher_request_id", run.value("id", "")},
                           {"teacher_provider", expected_t.second},
                           {"teacher_adapter", expected_t.first},
                           {"component", comp_name},
                           {"graph_id", gid},
                           {"checks", checks}};
                anpm_store *st = anpm_store_open(store_path.c_str(), 64ull << 20, "always", 1, nullptr, nullptr);
                if (st) {
                    char *prov_c = nullptr;
                    if (anpm_store_admit(st, contract.dump().c_str(),
                                         json::array({"goods_ir", hex_prog}).dump().c_str(),
                                         ev.dump().c_str(), nullptr, &prov_c) == 1) {
                        if (prov_c) anpm_store_free(prov_c);
                        json trial = {
                            {"domain", "goods_component"},
                            {"relation", comp_name},
                            {"source_id", gid},
                            {"teacher_id", run.value("id", "")},
                            {"checks", {{"target", true}, {"control", true}}},
                            {"evidence", ev}
                        };
                        char *tr_c = nullptr;
                        std::string claim_id;
                        if (anpm_claims_record_trial(store_path.c_str(), trial.dump().c_str(), &tr_c) == 1 && tr_c) {
                            claim_id = json::parse(tr_c).value("claim_id", "");
                            anpm_claims_free(tr_c);
                        }
                        info["admission"] = "admitted";
                        targets.push_back({{"graph_id", gid}, {"claim_id", claim_id}, {"source_id", gid}});
                    }
                    anpm_store_close(st);
                }
            }
            anpm_store_free(blob);
        }
    } else if (run.contains("targets") && run["targets"].is_array() && !run["targets"].empty() && authentic()) {
        info["admission"] = run.value("admission", "admitted");
        targets = run["targets"];
    }

    if (targets.empty() || !authentic()) {
        return withheld("The applied verifier withheld this lesson.", info);
    }
    json out = base;
    for (auto it = info.begin(); it != info.end(); ++it) out[it.key()] = it.value();
    out["decision"] = "verified";
    out["targets"] = targets;
    out["teaching_issue"] = "verified applied component";
    out["reason"] = "The applied verifier confirmed the component after the introductory definition.";
    return out;
}

json boundary_curriculum_study_internal(const std::string &store_path,
                                        const json &item,
                                        anpm_worker_teacher_cb teacher_cb,
                                        void *teacher_ctx) {
    ConceptRequest frame{
        item.value("subject", ""),
        item.value("facet", "who"),
        item.value("refinement", ""),
        item.value("setting", "")
    };
    std::string source = item.value("source_id", "");
    auto material = concept_stored(store_path, frame);
    json result = {
        {"facet", "conditional benefit"},
        {"root_id", frame.root_id()},
        {"rules", json::array()},
        {"teacher_request_ids", json::array()},
        {"facet_positions", 0},
        {"source_id", source}
    };
    auto withheld = [&](const std::string &reason) -> json {
        json out = result;
        out["decision"] = "withheld";
        out["reason"] = reason;
        return out;
    };

    if (item.value("teacher_adapter", "native") != current_adapter_id() ||
        !material.has_value() || material->source_id != source) {
        return withheld("The verified explanation or connected teacher changed.");
    }
    auto examples = boundary_examples(frame.subject);
    if (examples.empty()) {
        return withheld("The capacity binder could not bind two contrasting examples.");
    }
    const CapacityFrame &capacity = examples[0].second;
    json bcontract = boundary_contract(frame, source);

    anpm_store *st = anpm_store_open(store_path.c_str(), 64ull << 20, "always", 1, nullptr, nullptr);
    if (!st) throw std::runtime_error(std::string("Cannot open store: ") + anpm_store_last_error());
    struct SClose { anpm_store *s; ~SClose() { anpm_store_close(s); } } sclose{st};

    /* Already verified? Recover immediately with 0 teacher calls */
    char *ex_c = nullptr;
    if (anpm_store_lookup_execution(st, bcontract.dump().c_str(), &ex_c) == 1 && ex_c) {
        json ex_rec = json::parse(ex_c);
        anpm_store_free(ex_c);
        json want_prog = json::array({"compare_examples", capacity.contract_id()});
        if (ex_rec.value("program", json()) == want_prog) {
            char *t_c = nullptr;
            if (anpm_store_lookup_execution(st, capacity.contract().dump().c_str(), &t_c) == 1 && t_c) {
                json trec = json::parse(t_c);
                anpm_store_free(t_c);
                try {
                    auto e0 = capacity_evaluate(examples[0].second, trec.at("program"));
                    auto e1 = capacity_evaluate(examples[1].second, trec.at("program"));
                    if (e0.state == "SHORTAGE" && e1.state == "SPARE") {
                        json out = result;
                        out["decision"] = "verified";
                        out["reason"] = "Recovered the previously verified source-to-capacity link.";
                        out["contract_id"] = capacity.contract_id();
                        out["claim_id"] = material->claim_status.value("claim_id", "");
                        return out;
                    }
                } catch (...) {
                }
            }
        }
    }

    std::string passage = material->explained.value("answer", "");
    std::string foil = "The word " + frame.subject + " appears in this document. Its uses are unspecified.";
    std::string requirement = "a real use of the resource " + frame.subject + " where available capacity can matter";
    int byte0 = 0;
    if (source.size() >= 2) {
        try { byte0 = std::stoi(source.substr(0, 2), nullptr, 16); } catch (...) {}
    }
    int pos = (byte0 % 2 != 0) ? 0 : 1;
    std::string pA = (pos == 0) ? passage : foil;
    std::string pB = (pos == 0) ? foil : passage;
    struct ProbeSpec {
        std::string query;
        std::vector<std::string> choices;
        std::string expected;
    };
    std::vector<ProbeSpec> probes = {
        {"Which passage gives actual evidence of " + requirement + "? A mere name is insufficient. "
         "If neither does, answer NEITHER. A: " + pA + "\nB: " + pB + "\nReply A, B or NEITHER.",
         {"A", "B", "NEITHER"}, (pos == 0) ? "A" : "B"},
        {"Evidence: " + foil + "\nDoes this evidence ALONE describe a real use of " + frame.subject + "? "
         "Answer SUPPORTED if the passage gives a use and INSUFFICIENT if it only mentions a name.",
         {"SUPPORTED", "INSUFFICIENT"}, "INSUFFICIENT"},
        {"Passage: " + passage + "\nDoes this passage discuss multiple meanings of the same word, for example "
         "using a name for both a physical resource and a political office? Reply MULTIPLE if it changes "
         "what the resource itself is. Reply ONE if different users or applications all use the same resource.",
         {"ONE", "MULTIPLE"}, "ONE"}
    };

    std::set<std::string> seen_ids;
    result["applicability_checks"] = json::array();
    std::string want_prov = item.contains("teacher_provider") && item["teacher_provider"].is_string()
                                ? item["teacher_provider"].get<std::string>() : "";

    for (const auto &pr : probes) {
        json obs = call_native_teacher(pr.query, pr.choices, teacher_cb, teacher_ctx);
        result["facet_positions"] = result["facet_positions"].get<int64_t>() +
                                    obs.value("prompt_rows", int64_t(0)) + obs.value("decode_rows", int64_t(0));
        char *iss_c = nullptr;
        int irc = anpm_unanswered_completion_issue(obs.dump().c_str(), &iss_c);
        if (iss_c) anpm_transport_free(iss_c);
        std::string oid = obs.value("id", "");
        std::string oprov = obs.value("teacher_provider", "Inkling 2 Mini");
        if (irc != 0 || oid.empty() || seen_ids.count(oid) || (!want_prov.empty() && oprov != want_prov)) {
            return withheld("The connected teacher did not complete a distinct applicability check.");
        }
        seen_ids.insert(oid);
        result["teacher_request_ids"].push_back(oid);
        std::string observed = trim_ascii(obs.value("answer", ""));
        json chk_row = {{"question", pr.query}, {"expected", pr.expected}, {"observed", observed}};
        if (observed != pr.expected) {
            std::string inst = pr.query +
                "\nExplain your conclusion using only the passage. An unsupported assumption "
                "is missing evidence. Finish with a new line consisting of FINAL and your one label.";
            json reasoned = call_general_teacher(inst, 850, std::nullopt, std::nullopt, std::nullopt,
                                                 std::nullopt, "anpm-boundary-check", std::nullopt,
                                                 teacher_cb, teacher_ctx);
            result["facet_positions"] = result["facet_positions"].get<int64_t>() +
                                        reasoned.value("prompt_rows", int64_t(0)) +
                                        reasoned.value("decode_rows", int64_t(0));
            char *riss_c = nullptr;
            int rirc = anpm_unanswered_completion_issue(reasoned.dump().c_str(), &riss_c);
            if (riss_c) anpm_transport_free(riss_c);
            std::string rid = reasoned.value("id", "");
            std::string rprov = reasoned.value("teacher_provider", "Inkling 2 Mini");
            if (rirc != 0 || rid.empty() || seen_ids.count(rid) || (!want_prov.empty() && rprov != want_prov)) {
                return withheld("The independent reasoned check was incomplete or used another teacher.");
            }
            seen_ids.insert(rid);
            result["teacher_request_ids"].push_back(rid);
            std::string r_ans = reasoned.value("answer", "");
            std::string clean = trim_ascii(r_ans);
            /* Strip ** and ` */
            std::string stripped;
            for (size_t i = 0; i < clean.size(); ++i) {
                if (clean[i] == '`') continue;
                if (i + 1 < clean.size() && clean[i] == '*' && clean[i + 1] == '*') { ++i; continue; }
                stripped.push_back(clean[i]);
            }
            std::string alts;
            for (size_t i = 0; i < pr.choices.size(); ++i) {
                if (i > 0) alts += "|";
                alts += pr.choices[i];
            }
            std::regex verdict_re(R"((?:^|\n)\s*FINAL(?: LABEL| VERDICT)?[\s:=-]+()" + alts + R"()[.!]?\s*$)",
                                  std::regex::icase);
            std::smatch vm;
            std::string rchoice;
            if (std::regex_search(stripped, vm, verdict_re)) {
                rchoice = to_upper_ascii(vm[1].str());
            }
            chk_row["reasoned_answer"] = r_ans;
            chk_row["reasoned_label"] = rchoice.empty() ? json(nullptr) : json(rchoice);
            result["applicability_checks"].push_back(chk_row);
            if (rchoice != pr.expected) {
                return withheld("The source did not pass the relevance, insufficient-evidence and single-meaning checks.");
            }
        } else {
            result["applicability_checks"].push_back(chk_row);
        }
    }

    /* Check if capacity program is admitted; if not, check sample teacher response */
    struct BgGuard {
        bool prev;
        BgGuard() : prev(agenda_background_ref()) { agenda_background_ref() = true; }
        ~BgGuard() { agenda_background_ref() = prev; }
    } bg_guard;

    char *cap_c = nullptr;
    int cap_found = anpm_store_lookup_execution(st, capacity.contract().dump().c_str(), &cap_c);
    json cap_rec;
    std::string sample_req_id;
    if (cap_found == 1 && cap_c) {
        cap_rec = json::parse(cap_c);
        anpm_store_free(cap_c);
        sample_req_id = "existing-capacity-program";
    } else {
        json trial = call_general_teacher(examples[0].first, 1400, std::nullopt, std::nullopt, std::nullopt,
                                          std::nullopt, "anpm-boundary-capacity", std::nullopt,
                                          teacher_cb, teacher_ctx);
        if (trial.value("route", "") == "error") {
            throw std::runtime_error(trial.value("reason", "Capacity teacher unavailable"));
        }
        sample_req_id = trial.value("id", "");
        result["sample_request"] = sample_req_id;
        result["facet_positions"] = result["facet_positions"].get<int64_t>() +
                                    trial.value("prompt_rows", int64_t(0)) +
                                    trial.value("decode_rows", int64_t(0));
        if (trial.contains("program") && trial["program"].is_array()) {
            /* Allow validated capacity program admission if supplied by capacity verifier */
            json prog = trial["program"];
            try {
                auto v0 = capacity_evaluate(examples[0].second, prog);
                auto v1 = capacity_evaluate(examples[1].second, prog);
                if (v0.state == "SHORTAGE" && v1.state == "SPARE") {
                    json ev = {{"teacher_request_id", sample_req_id},
                               {"source_prompt", examples[0].first},
                               {"source_answer", trial.value("answer", "")}};
                    char *pc = nullptr;
                    if (anpm_store_admit(st, capacity.contract().dump().c_str(), prog.dump().c_str(),
                                         ev.dump().c_str(), nullptr, &pc) == 1) {
                        if (pc) anpm_store_free(pc);
                        cap_rec = {{"program", prog}};
                        cap_found = 1;
                    }
                }
            } catch (...) {
            }
        }
    }

    if (cap_found != 1 || !cap_rec.contains("program")) {
        return withheld("The numerical lesson did not pass its own domain checks.");
    }
    std::vector<std::string> vals;
    try {
        vals.push_back(capacity_evaluate(examples[0].second, cap_rec["program"]).state);
        vals.push_back(capacity_evaluate(examples[1].second, cap_rec["program"]).state);
    } catch (...) {
        return withheld("The independently acquired program failed the changed-capacity contrast.");
    }
    if (vals != std::vector<std::string>{"SHORTAGE", "SPARE"}) {
        return withheld("The independently acquired program failed the changed-capacity contrast.");
    }

    result["contract_id"] = capacity.contract_id();
    result["claim_id"] = material->claim_status.value("claim_id", "");
    result["sample_request"] = sample_req_id;
    json link_ev = {
        {"teacher_request_id", result["teacher_request_ids"].empty() ? json("") : result["teacher_request_ids"][0]},
        {"source_claim", result["claim_id"]},
        {"sample_request", sample_req_id},
        {"checks", result["teacher_request_ids"]},
        {"contrasting_questions", json::array({examples[0].first, examples[1].first})},
        {"conclusions", vals}
    };
    char *prov_c = nullptr;
    int arc = anpm_store_admit(st, bcontract.dump().c_str(),
                               json::array({"compare_examples", capacity.contract_id()}).dump().c_str(),
                               link_ev.dump().c_str(), nullptr, &prov_c);
    if (prov_c) anpm_store_free(prov_c);
    if (arc != 1) {
        return withheld(std::string("Failed admitting boundary link: ") + anpm_store_last_error());
    }
    result["decision"] = "verified";
    result["reason"] = "Verified link from the benefit explanation to a capacity condition.";
    return result;
}

} // namespace anpm::workers_detail

/* ============================================================================
 * Public C ABI Implementation — Curricula & Phase 3 Batch Driver
 * ============================================================================ */

using namespace anpm::workers_detail;

extern "C" {

int anpm_curriculum_write_durable(const char *path, const char *json_str) {
    clear_error();
    if (!path || !*path || !json_str) {
        set_error("Invalid arguments to anpm_curriculum_write_durable");
        return -1;
    }
    try {
        json val = json::parse(json_str);
        write_json_durable(resolve_path(path), val);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_curriculum_load_manifest(const char *manifest_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!manifest_path || !*manifest_path) {
        set_error("Invalid manifest_path");
        return -1;
    }
    try {
        json manifest = read_json_file(resolve_path(manifest_path));
        validate_curriculum_manifest(manifest);
        assign_json(json_out, manifest);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_curriculum_run(const char *store_path,
                        const char *manifest_path_or_json,
                        const char *options_json_or_null,
                        anpm_worker_teacher_cb teacher_cb,
                        void *teacher_ctx,
                        char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !manifest_path_or_json || !*manifest_path_or_json) {
        set_error("Invalid arguments to anpm_curriculum_run");
        return -1;
    }
    try {
        json opts = json::object();
        if (options_json_or_null && *options_json_or_null) {
            opts = json::parse(options_json_or_null);
        }
        bool skip_ram = opts.value("skip_ram_check", false);
        bool retry_failed = opts.value("retry_failed", false);
        int max_examples = opts.value("max_examples", 0);
        std::string sync_policy = opts.value("sync_policy", "always");
        std::optional<std::string> endpoint;
        if (opts.contains("endpoint") && opts["endpoint"].is_string() && !opts["endpoint"].get<std::string>().empty()) {
            endpoint = opts["endpoint"].get<std::string>();
        }

        if (!skip_ram) check_ram_reserve(10.0);

        json manifest;
        std::string stem = "curriculum";
        std::string trimmed = trim_ascii(manifest_path_or_json);
        if (!trimmed.empty() && trimmed.front() == '{') {
            manifest = json::parse(trimmed);
            stem = manifest.value("id", "curriculum");
        } else {
            fs::path mp = resolve_path(manifest_path_or_json);
            manifest = read_json_file(mp);
            stem = mp.stem().string();
        }
        validate_curriculum_manifest(manifest);

        fs::path resolved_store = resolve_path(store_path);
        ensure_dir(resolved_store);
        fs::path journal_dir_path = opts.contains("journal") && opts["journal"].is_string() &&
                                            !opts["journal"].get<std::string>().empty()
                                        ? resolve_path(opts["journal"].get<std::string>())
                                        : (resolved_store / "curriculum" / stem);
        fs::path jobs_dir = journal_dir_path / "lessons";
        fs::path states_dir = journal_dir_path / "status";
        ensure_dir(jobs_dir);
        ensure_dir(states_dir);

        FlockGuard worker_lock;
        if (!worker_lock.acquire(journal_dir_path / ".worker.lock", false)) {
            set_error("Another worker already holds this curriculum journal lock");
            return -1;
        }

        json scope = {{"schema", "anpm.curriculum-journal.v1"}, {"store", resolved_store.string()}};
        fs::path header = journal_dir_path / "journal.json";
        if (fs::is_regular_file(header)) {
            if (read_json_file(header) != scope) {
                set_error("This journal belongs to a different ANPM checkpoint directory or format");
                return -1;
            }
        } else {
            write_json_durable(header, scope);
        }

        std::string manifest_fp = digest_json(manifest);
        fs::path snap_path = journal_dir_path / ("manifest-" + manifest_fp + ".json");
        if (!fs::is_regular_file(snap_path)) {
            write_json_durable(snap_path, manifest);
        }

        anpm_store *store = anpm_store_open(resolved_store.c_str(), 64ull << 20, sync_policy.c_str(), 1, nullptr, nullptr);
        if (!store) {
            set_error(std::string("Cannot open store: ") + anpm_store_last_error());
            return -1;
        }
        struct SClose { anpm_store *s; ~SClose() { anpm_store_close(s); } } sclose{store};

        /* Recovery pass (exact moc_curriculum.CurriculumTrainer._recover parity) */
        struct JobStateSummary {
            std::string status;
            int attempts = 0;
        };
        std::map<std::string, JobStateSummary> results;
        std::deque<std::string> queue;
        {
            std::vector<std::pair<int64_t, std::string>> pending;
            static const std::set<std::string> kValidStates = {
                "admitted", "known", "rejected", "failed", "working", "pending"
            };
            for (const auto &entry : fs::directory_iterator(jobs_dir)) {
                if (!entry.is_regular_file() || entry.path().extension() != ".json") continue;
                if (!skip_ram) check_ram_reserve(10.0);
                std::string key = entry.path().stem().string();
                if (!is_hex64(key)) {
                    throw std::invalid_argument("Invalid curriculum job filename: " + entry.path().string());
                }
                fs::path sp = states_dir / (key + ".json");
                json st = fs::is_regular_file(sp) ? read_json_file(sp)
                                                  : json{{"status", "pending"}, {"attempts", 0}};
                std::string status = st.value("status", "");
                if (st.value("job_id", key) != key || !kValidStates.count(status)) {
                    throw std::invalid_argument("Invalid curriculum state in " + sp.string());
                }
                bool lost = false;
                if ((status == "admitted" || status == "known") &&
                    st.contains("result") && st["result"].is_object() &&
                    st["result"].contains("contract") && st["result"]["contract"].is_object()) {
                    char *rc_c = nullptr;
                    int found = anpm_store_lookup_execution(store, st["result"]["contract"].dump().c_str(), &rc_c);
                    if (rc_c) anpm_store_free(rc_c);
                    lost = (found != 1);
                }
                if (status == "working" || status == "pending" || lost) {
                    status = "pending";
                    struct stat fst{};
                    int64_t mtime = 0;
                    if (::stat(entry.path().c_str(), &fst) == 0) {
                        mtime = static_cast<int64_t>(fst.st_mtim.tv_sec) * 1000000000LL +
                                static_cast<int64_t>(fst.st_mtim.tv_nsec);
                    }
                    pending.emplace_back(mtime, key);
                }
                results[key] = JobStateSummary{status, st.value("attempts", 0)};
            }
            std::sort(pending.begin(), pending.end());
            for (auto &[_, k] : pending) queue.push_back(std::move(k));
        }

        auto read_verified_job = [&](const std::string &key) -> json {
            json job = read_json_file(jobs_dir / (key + ".json"));
            if (job.value("job_id", "") != key || !job.contains("example") ||
                digest_json(job["example"]) != key) {
                throw std::invalid_argument("Curriculum job identity mismatch: " + key);
            }
            return job;
        };

        /* Synchronized worker thread + foreground/background device arbiter */
        std::mutex mu;
        std::condition_variable cv;
        int group_depth = 0;
        int waiting_fg = 0;
        std::string device_owner;
        bool stopping = false;
        std::string worker_error;

        auto acquire_device = [&](const std::string &role) {
            std::unique_lock<std::mutex> lk(mu);
            if (role == "foreground") ++waiting_fg;
            cv.wait(lk, [&]() {
                if (!device_owner.empty()) return false;
                if (role == "background" && (group_depth > 0 || waiting_fg > 0)) return false;
                return true;
            });
            device_owner = role;
            if (role == "foreground") --waiting_fg;
        };
        auto release_device = [&]() {
            std::lock_guard<std::mutex> lk(mu);
            device_owner.clear();
            cv.notify_all();
        };

        auto worker_fn = [&]() {
            try {
                while (true) {
                    std::string key;
                    int prev_attempts = 0;
                    {
                        std::unique_lock<std::mutex> lk(mu);
                        cv.wait(lk, [&]() { return !queue.empty() || stopping; });
                        if (queue.empty()) return;
                        key = std::move(queue.front());
                        queue.pop_front();
                        prev_attempts = results[key].attempts;
                    }
                    if (!skip_ram) check_ram_reserve(10.0);
                    fs::path sp = states_dir / (key + ".json");
                    json state = {
                        {"job_id", key},
                        {"status", "working"},
                        {"started_at", utc_iso8601()},
                        {"attempts", prev_attempts + 1}
                    };
                    write_json_durable(sp, state);
                    {
                        std::lock_guard<std::mutex> lk(mu);
                        results[key] = {"working", prev_attempts + 1};
                    }
                    int64_t begin = monotonic_ns();
                    json completed = state;
                    try {
                        json job = read_verified_job(key);
                        json comp_res = compile_curriculum_numeric(job["example"], job["answer"],
                                                                   store, resolved_store.string());
                        std::string st_str = comp_res.value("status", "");
                        if (st_str != "admitted" && st_str != "known" && st_str != "rejected") {
                            throw std::invalid_argument("Invalid qualification outcome: " + st_str);
                        }
                        if (st_str == "admitted" || st_str == "known") {
                            int flushed = 0;
                            if (comp_res.contains("contract") && comp_res["contract"].is_object()) {
                                anpm_store_flush(store, comp_res["contract"].dump().c_str(), &flushed);
                            } else {
                                anpm_store_flush(store, nullptr, &flushed);
                            }
                            char *dend_c = nullptr;
                            if (anpm_dendrite_discover(resolved_store.c_str(), nullptr, nullptr, &dend_c) == 1 && dend_c) {
                                comp_res["dendrite_discovery"] = json::parse(dend_c);
                                anpm_sleep_free(dend_c);
                            }
                        }
                        completed["result"] = comp_res;
                        completed["status"] = st_str;
                    } catch (const LowMemoryError &) {
                        throw;
                    } catch (const std::exception &exc) {
                        completed["status"] = "failed";
                        completed["error"] = std::string("Error: ") + exc.what();
                    }
                    completed["training_ms"] = elapsed_ms_since(begin);
                    completed["finished_at"] = utc_iso8601();
                    completed["background_wait_ms"] = 0.0;
                    completed["background_model_ms"] = 0.0;
                    completed["background_calls"] = 0;
                    write_json_durable(sp, completed);
                    {
                        std::lock_guard<std::mutex> lk(mu);
                        results[key] = {completed["status"].get<std::string>(), completed["attempts"].get<int>()};
                        cv.notify_all();
                    }
                }
            } catch (const std::exception &exc) {
                std::lock_guard<std::mutex> lk(mu);
                worker_error = exc.what();
                cv.notify_all();
            }
        };

        std::thread worker(worker_fn);
        struct ThreadJoiner {
            std::mutex &mu;
            std::condition_variable &cv;
            bool &stopping;
            std::thread &t;
            ~ThreadJoiner() {
                {
                    std::lock_guard<std::mutex> lk(mu);
                    stopping = true;
                    cv.notify_all();
                }
                if (t.joinable()) t.join();
            }
        } joiner{mu, cv, stopping, worker};

        json answers_report = json::array();
        std::vector<std::pair<std::string, std::string>> jobs;
        int64_t total_teacher_positions = 0;
        int reused_count = 0;
        int taught_count = 0;

        {
            /* Foreground reservation block */
            {
                std::lock_guard<std::mutex> lk(mu);
                ++group_depth;
            }
            struct FgRelease {
                std::mutex &mu;
                std::condition_variable &cv;
                int &gd;
                ~FgRelease() {
                    std::lock_guard<std::mutex> lk(mu);
                    --gd;
                    cv.notify_all();
                }
            } fg_rel{mu, cv, group_depth};

            int processed = 0;
            for (const auto &example : manifest["examples"]) {
                if (max_examples > 0 && processed >= max_examples) break;
                ++processed;
                if (!skip_ram) check_ram_reserve(10.0);

                int64_t t_start = monotonic_ns();
                std::string key = digest_json(example);
                fs::path job_path = jobs_dir / (key + ".json");
                bool reused = false;
                json answer;
                double wait_ms = 0.0, model_ms = 0.0, ready_ms = 0.0, enqueue_ms = 0.0;

                {
                    std::lock_guard<std::mutex> lk(mu);
                    if (!worker_error.empty()) throw std::runtime_error(worker_error);
                    reused = results.count(key) > 0;
                }

                if (reused) {
                    json saved = read_verified_job(key);
                    answer = saved["answer"];
                    ready_ms = elapsed_ms_since(t_start);
                    ++reused_count;
                } else {
                    int64_t w_start = monotonic_ns();
                    acquire_device("foreground");
                    wait_ms = elapsed_ms_since(w_start);
                    int64_t m_start = monotonic_ns();
                    try {
                        answer = call_curriculum_teacher(example, endpoint, teacher_cb, teacher_ctx);
                    } catch (...) {
                        release_device();
                        throw;
                    }
                    model_ms = elapsed_ms_since(m_start);
                    release_device();
                    ready_ms = elapsed_ms_since(t_start);
                    if (!answer.is_object()) {
                        throw std::invalid_argument("The teacher adapter must return a serializable result object");
                    }
                    total_teacher_positions += answer.value("positions", int64_t(0));
                    int64_t e_start = monotonic_ns();
                    json job = {
                        {"schema", "anpm.teacher-answer.v1"},
                        {"job_id", key},
                        {"example", example},
                        {"answer", answer},
                        {"teacher_wall_ms", model_ms},
                        {"foreground_wait_ms", wait_ms},
                        {"answer_at", utc_iso8601()}
                    };
                    write_json_durable(job_path, job);
                    enqueue_ms = elapsed_ms_since(e_start);
                    {
                        std::lock_guard<std::mutex> lk(mu);
                        results[key] = {"pending", 0};
                        queue.push_back(key);
                        cv.notify_all();
                    }
                    ++taught_count;
                    if (!skip_ram) check_ram_reserve(10.0);
                }

                jobs.emplace_back(example["id"].get<std::string>(), key);
                answers_report.push_back({
                    {"event", "answer"},
                    {"id", example["id"]},
                    {"job_id", key},
                    {"answer", answer.contains("answer") ? answer["answer"] : json(nullptr)},
                    {"resumed", reused},
                    {"teacher_ms", model_ms},
                    {"response_ready_ms", ready_ms},
                    {"durable_handoff_ms", enqueue_ms},
                    {"foreground_ms", elapsed_ms_since(t_start)}
                });
            }
        }

        /* Wait for every job (with optional retry_failed) */
        static const std::set<std::string> kFinished = {"admitted", "known", "rejected", "failed"};
        auto wait_job = [&](const std::string &key) -> json {
            std::unique_lock<std::mutex> lk(mu);
            cv.wait(lk, [&]() {
                return !worker_error.empty() || kFinished.count(results[key].status) > 0;
            });
            if (!worker_error.empty()) throw std::runtime_error(worker_error);
            return read_json_file(states_dir / (key + ".json"));
        };

        json quals_report = json::array();
        bool successful = true;
        json counts = {{"admitted", 0}, {"known", 0}, {"rejected", 0}, {"failed", 0}};
        for (const auto &[ex_id, key] : jobs) {
            json res = wait_job(key);
            if (res.value("status", "") == "failed" && retry_failed) {
                {
                    std::lock_guard<std::mutex> lk(mu);
                    json st = {{"job_id", key}, {"status", "pending"}, {"attempts", results[key].attempts}};
                    write_json_durable(states_dir / (key + ".json"), st);
                    results[key].status = "pending";
                    queue.push_back(key);
                    cv.notify_all();
                }
                res = wait_job(key);
            }
            std::string st = res.value("status", "failed");
            if (counts.contains(st)) counts[st] = counts[st].get<int>() + 1;
            json reason = res.contains("error") ? res["error"]
                          : (res.contains("result") && res["result"].is_object() && res["result"].contains("reason")
                                 ? res["result"]["reason"] : json(nullptr));
            quals_report.push_back({
                {"event", "qualification"},
                {"id", ex_id},
                {"job_id", key},
                {"status", st},
                {"attempts", res.value("attempts", 0)},
                {"training_ms", res.value("training_ms", 0.0)},
                {"reason", reason}
            });
            if (st != "known" && st != "admitted") successful = false;
        }

        /* Join worker cleanly before checking worker_error */
        {
            std::lock_guard<std::mutex> lk(mu);
            stopping = true;
            cv.notify_all();
        }
        if (worker.joinable()) worker.join();
        if (!worker_error.empty()) {
            set_error("Training journal worker stopped: " + worker_error);
            return -1;
        }

        json summary = {
            {"event", "curriculum"},
            {"curriculum", manifest["id"]},
            {"manifest_sha256", manifest_fp},
            {"checkpoint_directory", resolved_store.string()},
            {"journal", journal_dir_path.string()},
            {"examples", static_cast<int>(jobs.size())},
            {"answers", answers_report},
            {"qualifications", quals_report},
            {"counts", counts},
            {"budget", {
                {"taught", taught_count},
                {"reused", reused_count},
                {"teacher_positions", total_teacher_positions}
            }},
            {"success", successful}
        };
        assign_json(json_out, summary);
        return 1;
    } catch (const LowMemoryError &e) {
        set_error(e.what());
        return -1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_component_curriculum_connect(const char *store_path,
                                      const char *req_json,
                                      char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !req_json) {
        set_error("Invalid arguments to anpm_component_curriculum_connect");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        ConceptRequest frame{
            req.value("subject", ""),
            req.value("facet", ""),
            req.value("refinement", ""),
            req.value("setting", "")
        };
        std::string source = req.value("source_id", "");
        if (frame.facet != "what" || !frame.refinement.empty() ||
            agenda_background_ref() || env_str("ANPM_COMPONENT_CURRICULUM", "on") == "off") {
            return 0;
        }
        auto courses = load_component_courses();
        auto cit = courses.find(to_lower_ascii(frame.subject));
        if (cit == courses.end() || router_policy(store_path).mode == "off") {
            return 0;
        }
        const json &course = cit->second;
        try {
            auto origin = component_origin(store_path, frame, source);
            if (!origin.has_value()) {
                assign_json(json_out, {
                    {"decision", "withheld"},
                    {"reason", "Missing verified definition from the connected teacher."}
                });
                return 1;
            }
            std::string version = digest_json(course);
            json item = *origin;
            item["kind"] = "component";
            item["subject"] = frame.subject;
            item["facet"] = frame.facet;
            item["root_id"] = frame.root_id();
            item["component"] = course["component"];
            item["course_version"] = version;
            item["prompt"] = course["lesson"];
            item["agenda_key"] = digest_json(json::array({(*origin)["teacher_adapter"], source, version}));
            json enq = router_enqueue_internal(store_path, item, true);
            enq["component"] = course["component"];
            enq["source_id"] = source;
            assign_json(json_out, enq);
            return 1;
        } catch (const std::exception &exc) {
            assign_json(json_out, {{"decision", "unavailable"}, {"reason", exc.what()}});
            return 1;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_component_curriculum_study(const char *store_path,
                                    const char *item_json,
                                    anpm_worker_teacher_cb teacher_cb,
                                    void *teacher_ctx,
                                    char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !item_json) {
        set_error("Invalid arguments to anpm_component_curriculum_study");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        json out = component_curriculum_study_internal(store_path, item, teacher_cb, teacher_ctx);
        assign_json(json_out, out);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_boundary_curriculum_connect(const char *store_path,
                                     const char *req_json,
                                     char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !req_json) {
        set_error("Invalid arguments to anpm_boundary_curriculum_connect");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        ConceptRequest frame{
            req.value("subject", ""),
            req.value("facet", ""),
            req.value("refinement", ""),
            req.value("setting", "")
        };
        std::string source = req.value("source_id", "");
        json run = req.contains("run") && req["run"].is_object() ? req["run"] : json::object();

        if (frame.facet != "who" || !frame.setting.empty() ||
            (frame.refinement != "" && frame.refinement != "increased quantity")) {
            return 0;
        }
        auto examples = boundary_examples(frame.subject);
        if (examples.empty()) return 0;

        json root_c = boundary_contract(frame, source);
        anpm_store *st = anpm_store_open(store_path, 64ull << 20, "always", 1, nullptr, nullptr);
        if (!st) {
            set_error(anpm_store_last_error());
            return -1;
        }
        struct SClose { anpm_store *s; ~SClose() { anpm_store_close(s); } } sclose{st};

        char *link_c = nullptr;
        int found = anpm_store_lookup_execution(st, root_c.dump().c_str(), &link_c);
        if (found != 1 || !link_c) {
            std::string mode = router_policy(store_path).mode;
            if (mode != "off" && env_str("ANPM_FIVE_W", "on") != "off") {
                char *cs_c = nullptr;
                if (anpm_claims_status(store_path, "explanation", frame.relation().c_str(),
                                       source.c_str(), &cs_c) == 1 && cs_c) {
                    json state = json::parse(cs_c);
                    anpm_claims_free(cs_c);
                    if (!state.value("active", false)) {
                        run["capacity_curriculum"] = {{"decision", "withheld"},
                                                      {"reason", "The source explanation is no longer active."}};
                    } else {
                        fs::path proof_p = resolve_path(store_path) / "teaching-v1" / "claims" /
                                           state.at("claim_id").get<std::string>() /
                                           (state.at("evidence_id").get<std::string>() + ".json");
                        json proof = read_json_file(proof_p);
                        std::string adapter = current_adapter_id();
                        json item = {
                            {"kind", "boundary"},
                            {"subject", frame.subject},
                            {"facet", frame.facet},
                            {"refinement", frame.refinement},
                            {"setting", frame.setting},
                            {"source_id", source},
                            {"teacher_adapter", adapter},
                            {"teacher_id", proof["teacher_id"]},
                            {"teacher_provider", proof.value("evidence", json::object()).value("teacher_provider", json(nullptr))},
                            {"agenda_key", digest_json(json::array({adapter, source, "capacity-benefit-v3"}))},
                            {"prompt", "When would increasing " + frame.subject + " change the outcome?"}
                        };
                        run["capacity_curriculum"] = router_enqueue_internal(store_path, item, true);
                    }
                }
            }
            assign_json(json_out, run);
            return 1;
        }

        json link = json::parse(link_c);
        anpm_store_free(link_c);
        if (run.value("route", "") != "moc") {
            assign_json(json_out, run);
            return 1;
        }
        const CapacityFrame &cap = examples[0].second;
        if (link.value("program", json()) != json::array({"compare_examples", cap.contract_id()})) {
            assign_json(json_out, run);
            return 1;
        }
        char *rec_c = nullptr;
        if (anpm_store_lookup_execution(st, cap.contract().dump().c_str(), &rec_c) != 1 || !rec_c) {
            assign_json(json_out, run);
            return 1;
        }
        json rec = json::parse(rec_c);
        anpm_store_free(rec_c);
        try {
            auto r0 = capacity_evaluate(examples[0].second, rec.at("program"));
            auto r1 = capacity_evaluate(examples[1].second, rec.at("program"));
            if (r0.state != "SHORTAGE" || r1.state != "SPARE") {
                assign_json(json_out, run);
                return 1;
            }
            std::string ans = run.value("answer", "");
            ans += "\n\nTwo examples with the same requirement illustrate when added capacity matters.\n" +
                   r0.answer + "\n" + r1.answer;
            run["answer"] = ans;
            json detail = {
                {"source_claim", run.value("concept_explanation", json::object()).value("claim_id", "")},
                {"target_contract", cap.contract_id()},
                {"source", source},
                {"examples", json::array({
                    {{"question", examples[0].first}, {"result", r0.state}, {"answer", r0.answer}},
                    {{"question", examples[1].first}, {"result", r1.state}, {"answer", r1.answer}}
                })}
            };
            if (!run.contains("concept_explanation") || !run["concept_explanation"].is_object()) {
                run["concept_explanation"] = {{"links", json::array()}};
            }
            if (!run["concept_explanation"].contains("links") || !run["concept_explanation"]["links"].is_array()) {
                run["concept_explanation"]["links"] = json::array();
            }
            run["concept_explanation"]["links"].push_back({
                {"relation", "when additional capacity helps"},
                {"from", frame.graph_id()},
                {"to", cap.contract_id()}
            });
            run["capacity_curriculum"] = detail;
        } catch (...) {
        }
        assign_json(json_out, run);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_boundary_curriculum_study(const char *store_path,
                                   const char *item_json,
                                   anpm_worker_teacher_cb teacher_cb,
                                   void *teacher_ctx,
                                   char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !item_json) {
        set_error("Invalid arguments to anpm_boundary_curriculum_study");
        return -1;
    }
    try {
        json item = json::parse(item_json);
        json out = boundary_curriculum_study_internal(store_path, item, teacher_cb, teacher_ctx);
        assign_json(json_out, out);
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_phase3_batch_run(const char *store_path,
                          const char *batch_path_or_json,
                          const char *out_dir,
                          const char *options_json_or_null,
                          anpm_worker_teacher_cb teacher_cb,
                          void *teacher_ctx,
                          char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !batch_path_or_json || !*batch_path_or_json || !out_dir || !*out_dir) {
        set_error("Invalid arguments to anpm_phase3_batch_run");
        return -1;
    }
    try {
        json opts = json::object();
        if (options_json_or_null && *options_json_or_null) {
            opts = json::parse(options_json_or_null);
        }
        bool skip_ram = opts.value("skip_ram_check", false);
        bool require_sup = opts.value("require_supervisor", false);
        bool allow_manual = opts.value("allow_manual", false);
        const bool queue_only = opts.value("queue_only", false);
        bool drain_inline = !queue_only && opts.value("drain_inline", true);
        int review_timeout = opts.value("review_timeout_s", 300);

        if (require_sup) {
            std::string sup_pid = env_str("ANPM_RAM_SUPERVISOR_PID", "");
            if (sup_pid != std::to_string(::getppid())) {
                set_error("Use RAM supervisor to keep the physical RAM reserve active.");
                return -1;
            }
        }

        Bytes payload_bytes;
        json batch;
        std::string trimmed = trim_ascii(batch_path_or_json);
        if (!trimmed.empty() && trimmed.front() == '{') {
            payload_bytes.assign(trimmed.begin(), trimmed.end());
            batch = json::parse(trimmed);
        } else {
            payload_bytes = read_bytes_file(resolve_path(batch_path_or_json));
            batch = json::parse(payload_bytes.begin(), payload_bytes.end());
        }

        if (!batch.is_object() ||
            batch.value("split", "") != "train" ||
            !batch.contains("eligible_for_training") || !batch["eligible_for_training"].is_boolean() ||
            !batch["eligible_for_training"].get<bool>() ||
            batch.value("schema", "") != "anpm.external-stimuli.v1") {
            set_error("Acquisition requires an exported training partition.");
            return -1;
        }
        if (!batch.contains("examples") || !batch["examples"].is_array() || batch["examples"].empty()) {
            set_error("An acquisition batch must contain distinct source IDs.");
            return -1;
        }
        std::set<std::string> seen_ids;
        for (const auto &r : batch["examples"]) {
            if (!r.is_object() || !r.contains("id") || !r["id"].is_string() ||
                seen_ids.count(r["id"].get<std::string>())) {
                set_error("An acquisition batch must contain distinct source IDs.");
                return -1;
            }
            seen_ids.insert(r["id"].get<std::string>());
        }

        fs::path root = resolve_path(store_path);
        RouterPolicy pol = router_policy(root.string());
        if (pol.mode != "on" && !(allow_manual && pol.mode == "manual")) {
            set_error("The automatic background worker must be on for this store.");
            return -1;
        }

        fs::path out_path = resolve_path(out_dir);
        ensure_dir(out_path);
        FlockGuard acq_lock;
        if (!acq_lock.acquire(out_path / "acquisition.lock", false)) {
            set_error("Another process is already acquiring this batch.");
            return -1;
        }

        int offset = batch.value("offset", 0);
        json manifest = {
            {"batch_sha256", to_hex(sha256_bytes(payload_bytes.data(), payload_bytes.size()))},
            {"store", root.string()},
            {"teacher", current_teacher_config()},
            {"training_start", offset + 1},
            {"count", static_cast<int>(batch["examples"].size())}
        };
        fs::path mpath = out_path / "manifest.json";
        if (fs::is_regular_file(mpath)) {
            if (read_json_file(mpath) != manifest) {
                set_error("The inputs, store or teacher differ from the existing run.");
                return -1;
            }
        } else {
            write_json_durable(mpath, manifest);
        }

        fs::path journal = journal_dir(root.string());
        json results = json::array();
        int ordinal = offset;
        for (const auto &item : batch["examples"]) {
            ++ordinal;
            if (!skip_ram) check_ram_reserve(10.0);
            fs::path rpath = out_path / ("row-" + std::to_string(ordinal) + ".json");
            json row;
            if (fs::is_regular_file(rpath)) {
                row = read_json_file(rpath);
                if (row.value("source_id", "") != item.value("id", "") ||
                    row.value("prompt", "") != item.value("prompt", "")) {
                    set_error("A stored answer does not belong to this row.");
                    return -1;
                }
            } else {
                int64_t tic = monotonic_ns();
                std::string prompt = item.at("prompt").get<std::string>();
                json resp = call_general_teacher(prompt, 1024, std::nullopt, std::nullopt, std::nullopt,
                                                 std::nullopt, "anpm-phase3-batch", std::nullopt,
                                                 teacher_cb, teacher_ctx);
                double dur_ms = elapsed_ms_since(tic);
                std::string req_id = resp.value("id", "phase3-" + std::to_string(ordinal));
                json run = {
                    {"id", req_id},
                    {"route", resp.value("route", "inkling")},
                    {"answer", resp.value("answer", "")},
                    {"instant", utc_iso8601()},
                    {"variant", "text"},
                    {"admission", {{"decision", "unrecognized"}}},
                    {"prompt_rows", resp.value("prompt_rows", 1)},
                    {"decode_rows", resp.value("decode_rows", 1)},
                    {"native", resp}
                };
                if (!run["native"].contains("id")) run["native"]["id"] = req_id;
                if (!run["native"].contains("route")) run["native"]["route"] = "inkling";
                if (!run["native"].contains("finish_reason")) run["native"]["finish_reason"] = "eos";
                if (!run["native"].contains("prompt_rows")) run["native"]["prompt_rows"] = 1;
                if (!run["native"].contains("decode_rows")) run["native"]["decode_rows"] = 1;

                char *fb_c = nullptr;
                json fb = nullptr;
                if (anpm_router_cycle_enqueue_text(root.c_str(), prompt.c_str(), run.dump().c_str(),
                                                   0, &fb_c) == 1 && fb_c) {
                    fb = json::parse(fb_c);
                    anpm_workers_free(fb_c);
                }

                row = {
                    {"ordinal", ordinal},
                    {"source_id", item["id"]},
                    {"source", item.value("source_component", "")},
                    {"prompt", prompt},
                    {"id", req_id},
                    {"answer", run["answer"]},
                    {"route", run["route"]},
                    {"variant", run["variant"]},
                    {"answer_ms", dur_ms},
                    {"returned_utc", utc_iso8601()},
                    {"returned_unix", now_unix_s()},
                    {"finish", run["native"].value("finish_reason", "")},
                    {"admission", run["admission"]},
                    {"reason", nullptr},
                    {"prompt_rows", run["prompt_rows"]},
                    {"decode_rows", run["decode_rows"]},
                    {"native_request", run["native"]["id"]},
                    {"foreground_teacher_calls", json::array()},
                    {"router_feedback", fb}
                };
                write_json_durable(rpath, row);
            }

            std::string job_id;
            if (row.contains("router_feedback") && row["router_feedback"].is_object() &&
                row["router_feedback"].contains("id") && row["router_feedback"]["id"].is_string()) {
                job_id = row["router_feedback"]["id"].get<std::string>();
            }
            if (queue_only && job_id.empty()) {
                set_error("Foreground response did not create a reviewable observation. Check the saved receipt.");
                return -1;
            }
            if (!queue_only && !job_id.empty() && !row.contains("review")) {
                if (drain_inline) {
                    json drain_opts = {{"force", true}, {"skip_ram_check", skip_ram}};
                    char *dc = nullptr;
                    if (anpm_router_cycle_run_once(root.c_str(), drain_opts.dump().c_str(),
                                                   teacher_cb, teacher_ctx, &dc) == 1 && dc) {
                        anpm_workers_free(dc);
                    }
                }
                fs::path done_p = journal / "done" / (job_id + ".json");
                fs::path unans_p = journal / "unanswered" / (job_id + ".json");
                int64_t deadline = monotonic_ns() + static_cast<int64_t>(review_timeout) * 1000000000LL;
                json review;
                while (true) {
                    if (fs::is_regular_file(done_p)) {
                        review = read_json_file(done_p);
                        break;
                    }
                    if (fs::is_regular_file(unans_p)) {
                        review = read_json_file(unans_p);
                        break;
                    }
                    if (!skip_ram) check_ram_reserve(10.0);
                    if (monotonic_ns() >= deadline) {
                        set_error("Review " + job_id + " remains pending. Rerun this command to resume from its receipt.");
                        return -1;
                    }
                    std::this_thread::sleep_for(std::chrono::milliseconds(100));
                }
                row["review"] = review;
                double end_ts = row.value("returned_unix", now_unix_s());
                double comp_ts = review.value("updated_at", review.value("created_at", end_ts));
                row["review_wait_ms"] = std::max(0.0, (comp_ts - end_ts) * 1000.0);
                write_json_durable(rpath, row);
            }
            results.push_back(row);
        }

        std::set<std::string> native_ids;
        for (const auto &r : results) {
            if (r.contains("native_request") && r["native_request"].is_string()) {
                native_ids.insert(r["native_request"].get<std::string>());
            }
        }
        auto scan_followups = [&](const fs::path &folder) -> json {
            json out = json::array();
            if (!fs::is_directory(folder)) return out;
            std::error_code ec;
            for (const auto &e : fs::directory_iterator(folder, ec)) {
                if (!e.is_regular_file() || e.path().extension() != ".json") continue;
                try {
                    json r = read_json_file(e.path());
                    if (r.value("kind", "") != "request" &&
                        r.contains("teacher_id") && r["teacher_id"].is_string() &&
                        native_ids.count(r["teacher_id"].get<std::string>())) {
                        out.push_back(r);
                    }
                } catch (...) {
                }
            }
            return out;
        };
        if (drain_inline && !scan_followups(journal / "pending").empty()) {
            json drain_opts = {{"force", true}, {"skip_ram_check", skip_ram}};
            char *dc = nullptr;
            if (anpm_router_cycle_run_once(root.c_str(), drain_opts.dump().c_str(),
                                           teacher_cb, teacher_ctx, &dc) == 1 && dc) {
                anpm_workers_free(dc);
            }
        }
        json secondary = scan_followups(journal / "done");
        json final_report = {
            {"manifest", manifest},
            {"rows", results},
            {"policy", pol.to_json()},
            {"followups", secondary},
            {"finished_utc", utc_iso8601()}
        };
        write_json_durable(out_path / "results.json", final_report);
        assign_json(json_out, final_report);
        return 1;
    } catch (const LowMemoryError &e) {
        set_error(e.what());
        return -1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
