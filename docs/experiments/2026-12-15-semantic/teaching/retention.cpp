// Retention test of previously opened wording panels, excluding the new semantic planner.
#include "anpm/race.h"
#include "anpm/race_store.h"

#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <nlohmann/json.hpp>

using json = nlohmann::json;
namespace fs = std::filesystem;
using Reader = std::unique_ptr<anpm_race_store, decltype(&anpm_race_store_close)>;
json ask(Reader &reader, const std::string &prompt) {
    char *raw = nullptr;
    const auto rc = anpm_race_store_ask(reader.get(), prompt.c_str(), prompt.size(), &raw);
    std::unique_ptr<char, decltype(&anpm_race_free_text)> result(raw, anpm_race_free_text);
    if (rc == 0)
        return {{"outcome", "defer"}, {"answer", ""}};
    if (rc != 1 || !raw)
        throw std::runtime_error(anpm_race_store_error());
    auto trace = json::parse(raw);
    return {{"outcome", trace.at("outcome")}, {"answer", trace.at("answer")}};
}
json stats(Reader &reader) {
    auto s = anpm_race_store_measure(reader.get());
    return {{"records", s.records},
            {"index_bytes", s.index_bytes},
            {"payload_bytes", s.payload_bytes},
            {"extensions", s.extensions},
            {"rejected", s.extensions_rejected},
            {"requests", s.requests}};
}
int main(int argc, char **argv) try {
    if (argc != 4)
        throw std::runtime_error("Usage: retention BEFORE AFTER PREVIOUS_EVAL");
    Reader before(anpm_race_store_open(argv[1]), anpm_race_store_close);
    Reader after(anpm_race_store_open(argv[2]), anpm_race_store_close);
    if (!before || !after)
        throw std::runtime_error("Reader unavailable");
    fs::path data(argv[3]);
    int compared = 0, different = 0, archived = 0, mismatch = 0;
    json report;
    for (std::string name : {"target", "controls", "basis-controls", "fresh", "name-swaps", "prior",
                             "adverse", "historical", "regression", "swaps"}) {
        auto panel = json::parse(std::ifstream(data / (name + ".json")));
        fs::path key = data / "after" / (name + ".grades.json");
        json archived_answers;
        if (fs::is_regular_file(key)) {
            auto records = json::parse(std::ifstream(key));
            for (const auto &grade : records.at("rows"))
                archived_answers[grade.at("id").get<std::string>()] = grade.at("answer");
        }
        int served = 0, partial = 0, deferred = 0;
        for (auto &c : panel) {
            auto prior = ask(before, c.at("prompt"));
            auto observed = ask(after, c.at("prompt"));
            auto id = c.at("id").get<std::string>();
            ++compared;
            if (prior != observed)
                ++different;
            if (archived_answers.contains(id)) {
                ++archived;
                if (archived_answers.at(id) != observed.at("answer"))
                    ++mismatch;
            }
            if (observed.at("outcome") == "defer")
                ++deferred;
            else if (observed.at("outcome") == "answer")
                ++served;
            else
                ++partial;
            report["cases"][name].push_back({{"id", id}, {"prior", prior}, {"observed", observed}});
        }
        report["panels"][name] = {
            {"answered", served}, {"partial", partial}, {"deferred", deferred}};
    }
    report["before"] = stats(before);
    report["after"] = stats(after);
    report["summary"] = {{"compared", compared},
                         {"different", different},
                         {"archived", archived},
                         {"archive_mismatches", mismatch}};
    std::cout << report.dump(2) << '\n';
    return (different || mismatch) ? 1 : 0;
} catch (const std::exception &err) {
    std::cerr << err.what() << '\n';
    return 2;
}
