#include "semantic.hpp"
#include <fstream>
#include <iostream>
using json = nlohmann::json;
int errors = 0;
int main(int argc, char **argv) {
    if (argc != 5) return 2;
    std::string base = argv[1], fixture = argv[2], model = argv[3], empty = argv[4];
    auto ask = [&](const std::string &prompt, json &state, json opts = json::object(),
                   std::string store = "") {
        opts["conversation"] = state;
        opts["offline"] = true;
        opts["read_only"] = true;
        opts.emplace("semantic_mode", "assist");
        opts.emplace("semantic_model", model);
        char *raw = nullptr;
        if (store.empty()) store = fixture;
        int rc = anpm_engine_ask(store.c_str(), prompt.c_str(), opts.dump().c_str(), nullptr, nullptr,
                                 nullptr, nullptr, &raw);
        if (rc != 1) throw std::runtime_error(anpm_engine_last_error());
        auto row = json::parse(raw);
        anpm_engine_free(raw);
        state = row.at("conversation_state");
        if (!row.at("foreground_teacher_calls").empty()) ++errors;
        return row;
    };
    auto check = [](std::string name, json run, json expected, std::string decision = "") {
        auto sem = run.value("semantic", json::object());
        bool ok =
            expected == run.at("answer") && (decision.empty() || sem.value("decision", "") == decision);
        if (!ok) ++errors;
        std::cout << json{{"name", name},
                          {"ok", ok},
                          {"answer", run.at("answer")},
                          {"expected", expected},
                          {"reason", sem.value("reason", "")},
                          {"decision", sem.value("decision", "")},
                          {"semantic", sem}}
                         .dump()
                  << std::endl;
    };
    const std::string p =
        "I paid $46 for three pins and two shirts. The pins cost $2. How much was each shirt?";
    const std::string event = "Who won the race? Iris finished first and Will came second.";
    const std::string q = "Was $2 the price per item or for all pins together?";
    auto state = json::object();
    check("clarify", ask(p, state), q, "clarify");
    auto original = state;
    check("unit", ask("Each pin.", state), "$20.00", "execute");
    state = original;
    check("line", ask("For all three.", state), "$22.00", "execute");
    state = original;
    check("correction", ask("Actually, four pins, $2 each.", state), "$19.00", "execute");
    state = original;
    check("disabled link", ask("For all three.", state, {{"semantic_disable_links", true}}), nullptr,
          "invalid_dependency");
    state = json::object();
    check("basis without projection", ask(p, state, json::object(), base), q, "clarify");
    check("without projection", ask("For all three.", state, json::object(), base), nullptr,
          "missing_capability");
    state = original;
    check("budget", ask("Each pin.", state, {{"semantic_work_limit", 1}}), nullptr, "resource_limit");
    state = original;
    check("cancel", ask("Cancel.", state), "Cancelled.", "cancel");
    check("cancelled", ask("Each pin.", state), nullptr);
    state = original;
    state["id"] = "other";
    check("other", ask("Each pin.", state), nullptr);
    state = original;
    state["turn"] = 55;
    check("expired", ask("Each pin.", state), nullptr);
    state = original;
    state["semantic_context"]["graph"]["fields"]["T"]["minor"] = 10;
    check("tamper", ask("Each pin.", state), nullptr, "invalid_dependency");
    state = original;
    check("interrupting event", ask(event, state), "Iris", "execute");
    check("anaphora", ask("And who came second?", state), "Will", "execute");
    state = json::object();
    check("off", ask(p, state, {{"semantic_mode", "off"}}), "$20.00");
    check("shadow", ask(p, state, {{"semantic_mode", "shadow"}}), "$20.00", "clarify");
    check("shadow has no pending state", ask("Each pin.", state), nullptr);
    check("file absent", ask(p, state, {{"semantic_model", "/nonexistent/anpm-model"}}), "$20.00",
          "backend_failure");
    check("no teacher records", ask(event, state, {{"semantic_skip_fast", true}}, empty), nullptr,
          "missing_capability");
    auto two = "We spent $46 on three pins and two shirts. The pins cost $2 each. Find the combined "
               "price for the shirts and the unit price.";
    check("two outputs", ask(two, state), "$40.00 combined, $20.00 each", "execute");
    check("event no reader assist", ask(event, state, {{"semantic_skip_fast", true}}), "Iris",
          "execute");
    auto parallel = "Who won and who came second? Iris finished first and Will came second.";
    check("parallel", ask(parallel, state, {{"semantic_skip_fast", true}, {"semantic_parallel", true}}),
          "Iris; Will", "execute");
    check("serial", ask(parallel, state, {{"semantic_skip_fast", true}}), "Iris; Will", "execute");
    state = original;
    check("different store", ask("Each pin.", state, json::object(), base), nullptr,
          "invalid_dependency");
    state = json::object();
    check("zero time", ask(event, state, {{"semantic_timeout_ms", 0}}), nullptr, "resource_limit");
    check("zero work", ask(event, state, {{"semantic_work_limit", 0}}), nullptr, "resource_limit");
    check("no authority",
          ask("We spent $46 on three pins and two shirts. The pins cost $2 each. Find the combined "
              "price for the shirts and the unit price.",
              state, json::object(), empty),
          nullptr, "missing_capability");
    std::cerr << errors << " checks failed\n";
    return errors != 0;
}
