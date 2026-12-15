#include "semantic.hpp"
#include "anpm/race.h"
#include <future>
#include <iomanip>
#include <sstream>
#include <set>
#include <chrono>

namespace anpm::semantic {
using eng::PlanValue;
using eng::RequestStep;
using Seeds = std::map<string, std::pair<string, PlanValue>>;
using Clock = std::chrono::steady_clock;

static string digest(const Json &contract) {
    char id[65]{};
    if (anpm_contract_id(contract.dump().c_str(), id) != 1)
        throw std::runtime_error(anpm_store_last_error());
    return id;
}

static string dollars(int64_t cents) {
    std::ostringstream out;
    out << "$" << cents / 100 << "." << std::setw(2) << std::setfill('0') << cents % 100;
    return out.str();
}

// The amount dimension is cents throughout. Leaf indices follow the published
// operand order. A projection cuts an entire multiplication out of that program.
static Json derive(const Json &cap) {
    const auto order = cap.at("operand_order").get<std::vector<string>>();
    const string code = cap.at("postfix");
    std::vector<string> stack;
    Json instructions = Json::array();
    for (size_t i = 0; i < code.size(); i += 2) {
        int op = std::stoi(code.substr(i, 2), nullptr, 16);
        if (op >= 0 && size_t(op) < order.size()) {
            stack.push_back(order.at(op));
            continue;
        }
        verify(stack.size() >= 2, "invalid_dependency", "Invalid packed operand order.");
        auto right = stack.back();
        stack.pop_back();
        auto left = stack.back();
        stack.pop_back();
        string result;
        if (op == 34 &&
            std::set<string>{left, right} == std::set<string>{"known_quantity", "known_unit_price"})
            result = "known_line";
        else if (op == 33 && left == "total" && right == "known_line")
            result = "target_line";
        else if (op == 35 && left == "target_line" && right == "unknown_quantity")
            result = "target_unit";
        else
            throw Failure{"invalid_dependency", "The stored arithmetic has incompatible units."};
        instructions.push_back({{"op", op}, {"output", result}, {"inputs", {left, right}}});
        stack.push_back(result);
    }
    verify(stack == std::vector<string>{"target_unit"} && instructions.size() == 3, "invalid_dependency",
           "Incomplete purchase expression.");
    return instructions;
}

static Json projection_contract(const Json &cap) {
    return {{"domain", "purchase"},
            {"operation", "known_line_to_balance"},
            {"policy", "anpm.projection.v1"},
            {"parent", cap.at("contract_id")},
            {"digest", cap.at("digest")}};
}
static Json line_program(const Json &cap) {
    auto code = derive(cap);
    code.erase(code.begin());
    return Json::array({"anpm.projection.v1", code.dump()});
}
static int64_t apply(int op, int64_t x, int64_t y) {
    verify(x >= 0 && y >= 0, "contradiction", "Negative receipt amount.");
    if (op == 34) {
        verify(!x || y <= INT64_MAX / x, "resource_limit", "Amount overflow.");
        return x * y;
    }
    if (op == 33) {
        verify(x >= y, "contradiction", "One line exceeds the total.");
        return x - y;
    }
    verify(op == 35 && y > 0 && (x % y) == 0, "contradiction", "No exact unit price in cents.");
    return x / y;
}

Json prepare_line_capability(const StoreHandle &store) {
    auto cap = purchase_capability(store.ptr, Json::object());
    verify(cap["status"] == "ok", "missing_capability", "Seed the verified purchase reader first.");
    Json key = projection_contract(cap), program = line_program(cap);
    // The candidate is created after model fitting. Its identity depends on the
    // actual program, not a label in the router or a language-model class.
    key["revision"] = digest(program);
    // Independently verify the projection by reconstructing the original total
    // from each trial, including zero prices and non-divisible known lines.
    auto code = Json::parse(program.at(1).get<string>());
    size_t checks = 0;
    for (int line : {0, 109, 701, 3600})
        for (int n : {1, 2, 5, 9})
            for (int unit : {0, 11, 195, 3011}) {
                int total = line + n * unit;
                auto difference = apply(code.at(0).at("op"), total, line);
                auto result = apply(code.at(1).at("op"), difference, n);
                verify(result == unit && difference == unit * n, "invalid_dependency",
                       "Projection rejected.");
                ++checks;
            }
    Json proof = {{"source", "anpm.projection.v1"},
                  {"parent", cap.at("contract_id")},
                  {"digest", cap.at("digest")},
                  {"checks", checks},
                  {"program_id", digest(program)}};
    if (!store.lookup(key)) store.admit(key, program, proof);
    auto record = store.lookup(key);
    verify(record && record->at("program") == program && record->at("provenance") == proof,
           "invalid_dependency", "Existing line projection failed validation.");
    char *raw = nullptr;
    int status =
        anpm_link_remember(store.path.c_str(), cap.at("contract").dump().c_str(), "bind_line",
                           key.dump().c_str(), "USD_line", "USD_unit", nullptr, nullptr, nullptr, &raw);
    if (status != 1) throw std::runtime_error(anpm_store_last_error());
    Json link = Json::parse(raw);
    anpm_store_free(raw);
    return {{"contract", key}, {"id", digest(key)}, {"checks", checks}, {"link", link}};
}

// A backward slice selects only requested nodes. The existing request scheduler
// checks all referenced types and runs every selected node once.
static string type_of(const string &field) {
    if (field.ends_with("quantity")) return "item_count";
    if (field == "known_unit_price" || field == "target_unit") return "USD_cent_per_item";
    return "USD_cent";
}
static Json schedule(const Seeds &seeds, const Json &instructions, const Json &goals, const Json &opts,
                     Json &trace) {
    std::map<string, Json> producers;
    for (const auto &row : instructions) {
        auto name = row.at("output").get<string>();
        verify(producers.emplace(name, row).second, "contradiction", "Multiple conflicting producers.");
    }
    const int max_work = std::clamp(opts.value("semantic_work_limit", 64), 0, 128);
    const auto end = Clock::now() + std::chrono::milliseconds(
                                        std::clamp(opts.value("semantic_timeout_ms", 250), 0, 5000));
    std::set<string> active, done;
    std::vector<RequestStep> order;
    int work = 0;
    std::function<void(const string &)> expand = [&](const string &slot) {
        verify(++work <= max_work && active.size() < 16 && Clock::now() < end, "resource_limit",
               "Plan exceeded its work, depth or time limit.");
        if (seeds.count(slot)) return;
        if (done.count(slot)) {
            trace["reused"].push_back(slot);
            return;
        }
        verify(active.insert(slot).second, "invalid_dependency", "Cyclic operand dependency.");
        verify(producers.count(slot), "missing_capability", "Unbound output " + slot);
        RequestStep step{};
        step.name = slot;
        step.output = type_of(slot);
        for (const string name : producers.at(slot).at("inputs")) {
            expand(name);
            step.inputs.emplace_back(name, type_of(name));
        }
        active.erase(slot);
        done.insert(slot);
        order.push_back(step);
    };
    for (const string goal : goals)
        expand(goal);
    auto values = eng::execute_request_plan(
        order, seeds, [&](const RequestStep &step, const std::vector<Json> &args) {
            verify(Clock::now() < end, "resource_limit", "Execution deadline reached.");
            int opcode = producers.at(step.name).at("op");
            auto v = apply(opcode, args.at(0).get<int64_t>(), args.at(1).get<int64_t>());
            trace["steps"].push_back({{"name", step.name},
                                      {"output", step.output},
                                      {"inputs", step.inputs},
                                      {"ordered_values", args},
                                      {"opcode", opcode},
                                      {"result", v}});
            return PlanValue::known(v);
        });
    Json result = Json::array();
    for (const string goal : goals)
        result.push_back(values.at(goal).val);
    trace["work"] = work;
    return result;
}

void execute_purchase(const StoreHandle &store, Json &trace, const Json &opts) {
    auto &graph = trace.at("graph");
    const auto &p = graph.at("fields");
    auto cap = purchase_capability(store.ptr, p);
    auto status = cap.at("status").get<string>();
    verify(status == "ok", status, "The installed reader, ownership or graph could not be verified.");
    auto ports = cap.at("binding").at("ports");
    auto owner = graph.at("owner").get<string>();
    verify(ports.at("known_quantity") == p.at("Q" + owner) &&
               cap.at("binding").at("items").at("known").at("quantity") == p.at("I" + owner),
           "contradiction", "Reader and language model disagree on item ownership.");
    trace["selected"] = cap;
    trace["checks"] = {"reader_generation", "graph_digest", "operand_order",
                       "price_owner",       "goal_owner",   "dimensions"};
    auto &goals = graph.at("goals");
    auto cents = [](const Json &port) { return port.at("minor").get<int64_t>(); };
    Seeds seeds;
    auto bind = [&](const string &name, int64_t value) {
        seeds[name] = {type_of(name), PlanValue::known(value)};
    };
    bind("total", cents(ports.at("total")));
    bind("unknown_quantity", ports.at("unknown_quantity").at("value"));
    Json code;
    if (graph.at("basis") == "line") {
        auto key = projection_contract(cap);
        auto record = store.lookup(key);
        trace["lookup"] = {{"kind", "exact"}, {"query", key}};
        if (!record) {
            // Direction and units constrain discovery. A nomination still has to
            // match the parent, policy, executable and independently checked proof.
            verify(!opts.value("semantic_disable_links", false), "invalid_dependency",
                   "Typed edges disabled.");
            char *raw = nullptr;
            int rc = anpm_link_matching_targets(store.path.c_str(), cap.at("contract").dump().c_str(),
                                                "bind_line", "USD_line", "USD_unit", &raw);
            std::unique_ptr<char, decltype(&anpm_store_free)> data(raw, anpm_store_free);
            verify(rc == 1 && raw, "invalid_dependency", "Could not inspect typed edges.");
            auto ids = Json::parse(raw);
            trace["lookup"]["kind"] = "typed_parent";
            trace["lookup"]["candidates"] = ids;
            verify(ids.size() <= 8, "resource_limit", "Too many interchangeable producers.");
            for (auto &id : ids) {
                auto proposal = store.lookup_id(id, true);
                verify(proposal.has_value(), "invalid_dependency", "Dangling capability link.");
                auto proposed_key = proposal->at("contract");
                auto base = proposed_key;
                base.erase("revision");
                verify(base == projection_contract(cap) && digest(proposed_key) == id.get<string>() &&
                           proposed_key.value("revision", "") == digest(proposal->at("program")),
                       "invalid_dependency", "Incompatible operation revision.");
                verify(!record, "contradiction", "Competing line-total producers require review.");
                record = std::move(proposal);
                key = std::move(proposed_key);
            }
        }
        verify(record.has_value(), "missing_capability",
               "The selected line-total composition is absent.");
        const Json expected = {{"source", "anpm.projection.v1"},
                               {"parent", cap.at("contract_id")},
                               {"digest", cap.at("digest")},
                               {"checks", 64},
                               {"program_id", digest(line_program(cap))}};
        verify(record->at("program") == line_program(cap) && record->at("provenance") == expected &&
                   key.contains("revision") && key.at("revision") == expected.at("program_id"),
               "invalid_dependency", "Invalid projection evidence.");
        verify(!opts.value("semantic_disable_links", false) &&
                   anpm_link_resolve(store.path.c_str(), cap.at("contract").dump().c_str(), "bind_line",
                                     key.dump().c_str(), "USD_line", "USD_unit") == 1,
               "invalid_dependency", "Missing or invalid typed line-total dendrite.");
        trace["dendrite"] = {
            {"role", "bind_line"}, {"parent", cap.at("contract_id")}, {"target", digest(key)}};
        trace["selected"]["contract_id"] = digest(key);
        trace["selected"]["contract"] = key;
        trace["selected"]["program"] = record->at("program");
        trace["selected"]["source_postfix"] = cap.at("postfix");
        trace["selected"].erase("postfix");
        trace["selected"]["operand_order"] = {"total", "known_line", "unknown_quantity"};
        trace["selected"]["binding"].erase("postfix");
        trace["selected"]["binding"]["operand_order"] = trace["selected"]["operand_order"];
        trace["selected"]["binding"]["graph_contract_id"] = digest(key);
        trace["selected"]["binding"]["ports"]["known_line"] = ports.at("known_unit_price");
        trace["selected"]["binding"]["ports"].erase("known_unit_price");
        bind("known_line", cents(ports.at("known_unit_price")));
        code = Json::parse(record->at("program").at(1).get<string>());
    } else {
        bind("known_quantity", ports.at("known_quantity").at("value"));
        bind("known_unit_price", cents(ports.at("known_unit_price")));
        code = derive(cap);
    }
    const auto result = schedule(seeds, code, goals, opts, trace["plan"]);
    string answer;
    for (size_t i = 0; i < goals.size(); ++i) {
        if (i) answer += ", ";
        answer += dollars(result.at(i));
        if (goals.size() > 1) answer += (goals[i] == "target_unit" ? " each" : " combined");
    }
    trace["answer"] = answer;
    trace["decision"] = "execute";
}

void execute_positions(const StoreHandle &store, Json &trace, const Json &opts) {
    const auto &graph = trace.at("graph");
    const auto &facts = graph.at("facts"), &goals = graph.at("goals");
    Json key = {
        {"domain", "event_scope"}, {"operation", "read_positions"}, {"policy", "event-order.v1"}};
    auto reader = store.lookup_execution(key);
    verify(reader && !reader->at("program").empty(), "missing_capability", "No admitted event reader.");
    auto bytes = reader->at("program").dump();
    std::unique_ptr<void, decltype(&anpm_race_delete)> validated(anpm_race_new(), anpm_race_delete);
    verify(validated && anpm_race_add(validated.get(), "", bytes.data(), bytes.size()) == 1 &&
               anpm_race_seal(validated.get()) == 1,
           "invalid_dependency", "Event reader program failed validation.");
    trace["reader"] = digest(key);
    key["operation"] = "resolve_positions";
    auto resolver = store.lookup_execution(key);
    verify(resolver.has_value(), "missing_capability", "No admitted selector.");
    verify(resolver->at("program") ==
               Json::array({"event-order.v1", "group-by-stage", "check-ranks", "select-rank"}),
           "invalid_dependency", "Event selector changed.");
    trace["selected"] = {
        {"contract", key}, {"contract_id", digest(key)}, {"program", resolver->at("program")}};
    verify(goals.size() <= 2 &&
               int(goals.size() + facts.size()) <= opts.value("semantic_work_limit", 64) &&
               opts.value("semantic_timeout_ms", 250) > 0,
           "resource_limit", "Event work limit.");
    const auto deadline =
        Clock::now() +
        std::chrono::milliseconds(std::clamp(opts.value("semantic_timeout_ms", 250), 0, 5000));
    std::vector<RequestStep> steps;
    Seeds seeds = {{"facts", {"positions", PlanValue::known(facts)}}};
    std::vector<std::future<Json>> tasks;
    for (const auto &q : goals) {
        auto id = std::to_string(steps.size());
        seeds["query" + id] = {"request", PlanValue::known(q)};
        RequestStep step{};
        step.name = "select" + id;
        step.output = "evidence_answer";
        step.inputs = {{"facts", "positions"}, {"query" + id, "request"}};
        steps.push_back(step);
    }
    // Only independent selectors can share this immutable set of observations.
    bool parallel = opts.value("semantic_parallel", false) && goals.size() == 2;
    if (parallel)
        for (const auto &q : goals)
            tasks.push_back(
                std::async(std::launch::async, [&facts, q] { return select_positions(facts, q); }));
    size_t index = 0;
    auto values = eng::execute_request_plan(
        steps, seeds, [&](const RequestStep &s, const std::vector<Json> &args) {
            auto result = parallel ? tasks.at(index++).get() : select_positions(args[0], args[1]);
            verify(Clock::now() < deadline, "resource_limit", "Selection deadline.");
            verify(result.contains("answer"), "contradiction", "Incompatible evidence for this event.");
            verify(result.at("graph_contract_id") == digest(key) &&
                       result.at("reader_contract_id") == trace.at("reader"),
                   "invalid_dependency", "Incompatible selector identity.");
            trace["plan"]["steps"].push_back(
                {{"name", s.name}, {"inputs", s.inputs}, {"result", result}});
            return PlanValue::known(result);
        });
    trace["plan"]["parallel"] = parallel;
    string answer;
    for (const auto &s : steps) {
        auto &value = values.at(s.name).val;
        if (!answer.empty()) answer += "; ";
        answer += value.at("answer").get<string>();
        trace["outcomes"].push_back(value.at("outcome"));
    }
    trace["answer"] = answer;
    trace["decision"] = "execute";
}
} // namespace anpm::semantic
