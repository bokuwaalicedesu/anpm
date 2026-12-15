#include "anpm/engine.h"
#include <nlohmann/json.hpp>
#include <filesystem>
#include <iostream>
#include <fstream>
using json = nlohmann::json;
namespace fs = std::filesystem;
int hits = 0;
int record(void *, const char *, const char *, char **) {
    ++hits;
    return 0;
}
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    std::string store = argv[1], mode = argc > 2 ? argv[2] : "off";
    anpm_engine_register_handler("audit-gap", 260, record, nullptr);
    auto dialogue = [&](std::string name, std::vector<std::string> turns) {
        json state = json::object();
        for (auto &s : turns) {
            json opts = {{"conversation", state},
                         {"semantic_mode", mode},
                         {"offline", true},
                         {"read_only", true}};
            hits = 0;
            char *raw = nullptr;
            if (anpm_engine_ask(store.c_str(), s.c_str(), opts.dump().c_str(), nullptr, nullptr, nullptr,
                                nullptr, &raw) != 1) {
                std::cerr << anpm_engine_last_error() << "\n";
                return;
            }
            auto row = json::parse(raw);
            anpm_engine_free(raw);
            state = row.at("conversation_state");
            json brief = {{"case", name},
                          {"prompt", s},
                          {"plugin_calls", hits},
                          {"route", row["route"]},
                          {"answer", row["answer"]},
                          {"pending_receipt", !state["receipt_question"].is_null()},
                          {"pending_count", !state["count_question"].is_null()},
                          {"timing_ms", row["elapsed_ms"]},
                          {"semantic", row["semantic"]}};
            std::cout << brief.dump() << "\n";
        }
    };
    for (auto &p : fs::recursive_directory_iterator(fs::path(store) / "purchase-role-evidence-v1")) {
        if (p.path().filename() == "clarification-admission.json") {
            std::ifstream in(p.path().parent_path() / "observations.json");
            if (in) {
                dialogue("legacy receipt", {json::parse(in).at("prompt"), "yes"});
                break;
            }
        }
    }
    dialogue("count", {"Every badge has two mandatory numbered fields. Both wheels can independently "
                       "receive any of eleven symbols. Using one symbol leaves the other wheel's "
                       "options intact. How many finished badges are there?",
                       "yes"});
    dialogue("price",
             {"I paid $46 for three pins and two shirts. The pins cost $2. How much was each shirt?",
              "Each pin."});
    dialogue("race",
             {"Who won the race? Iris finished first and Will came second.", "And who came second?"});
}
