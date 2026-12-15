// Offline experiment on two disposable research snapshots. No writes to either source.
#include "anpm/engine.h"
#include "anpm/workers.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <nlohmann/json.hpp>

namespace fs = std::filesystem;
using json = nlohmann::json;
using Buf = std::unique_ptr<char, decltype(&anpm_workers_free)>;

json load(fs::path file) {
    auto stream = std::ifstream(file);
    if (!stream)
        throw std::runtime_error("Missing file " + file.string());
    return json::parse(stream);
}
void check(bool condition, std::string why) {
    if (!condition)
        throw std::runtime_error(why);
}
int no_teacher(const char *, const char *, void *ctx, char **error) {
    ++*static_cast<int *>(ctx);
    *error = strdup("Blocked in offline experiment");
    return -1;
}

json ask(fs::path root, std::string prompt) {
    char *p = nullptr;
    int rc = anpm_engine_ask(
        root.c_str(), prompt.c_str(),
        R"({"grounded":true,"read_only":true,"offline":true,"teacher_blocked":true})", nullptr,
        nullptr, nullptr, nullptr, &p);
    std::unique_ptr<char, decltype(&anpm_engine_free)> buf(p, anpm_engine_free);
    check(rc == 1 && p, "Native engine call failed");
    auto run = json::parse(p);
    json summary = json::object();
    for (auto f :
         {"route", "answer", "accepted", "reason", "elapsed_ms", "prompt_rows", "decode_rows"})
        if (run.contains(f))
            summary[f] = run[f];
    return summary;
}
json worker(const fs::path &root, int &calls) {
    char *p = nullptr;
    int rc = anpm_router_cycle_run_once(root.c_str(), R"({"enqueue_followups":false})", no_teacher,
                                        &calls, &p);
    Buf buf(p, anpm_workers_free);
    check(rc == 1 && p, anpm_workers_last_error());
    return json::parse(p);
}
json audit(fs::path root) {
    char *p = nullptr;
    int rc = anpm_evidence_audit_store(root.c_str(), nullptr, &p);
    Buf buf(p, anpm_workers_free);
    check(rc == 1 && p, anpm_workers_last_error());
    auto report = json::parse(p);
    return {{"valid", report["valid"]},
            {"language_proofs", report.at("summary").at("language_proofs_verified")},
            {"links", report.at("summary").at("links_total")},
            {"issues", report["issues"]}};
}
json sample(const fs::path &root, const std::string &name) {
    char *p = nullptr;
    int rc = anpm_router_cycle_verified_example(root.c_str(), name.c_str(), &p);
    Buf buf(p, anpm_workers_free);
    if (rc < 0)
        return {{"error", anpm_workers_last_error()}};
    check(rc == 1 && p, "Missing checked example");
    return json::parse(p);
}
json enqueue(const fs::path &root, const json &run) {
    char *p = nullptr;
    int rc = anpm_router_cycle_enqueue_text(
        root.c_str(), run.at("prompt").get<std::string>().c_str(), run.dump().c_str(), 0, &p);
    Buf buf(p, anpm_workers_free);
    check(rc == 1 && p, anpm_workers_last_error());
    return json::parse(p);
}
int main(int argc, char **argv) try {
    check(argc == 4, "usage: verify BEFORE AFTER ARTIFACTS");
    const fs::path before(argv[1]), after(argv[2]), docs(argv[3]);
    const auto obs = load(docs / "observation.json");
    const auto proof = load(docs / "proof.json");
    const auto id = obs.at("id").get<std::string>();
    json report;
    report["source"] = id;
    int training = 0;
    for (auto &[name, probe_id] : proof.at("receipts").items()) {
        auto native = load(docs / "probes" / name).at("native");
        check(native.at("id") == probe_id, "Probe identity mismatch");
        int rows = native.at("prompt_rows").get<int>() + native.at("decode_rows").get<int>();
        training += rows;
        report["probes"].push_back({{"name", name}, {"positions", rows}});
    }
    report["language_positions"] = training;
    for (const auto &p : load(docs / "staged.json").at("probes").get<json::array_t>())
        training += p.at("prompt_positions").get<int>() + p.at("decode_positions").get<int>();
    report["total_teaching_positions"] = training;
    report["foreground_positions"] =
        obs.at("prompt_positions").get<int>() + obs.at("decode_positions").get<int>();
    const auto cases = load(docs / "panel.json");
    for (const auto &c : cases) {
        const std::string text = c.at("prompt");
        auto first = ask(before, text);
        auto second = ask(after, text);
        report["panel"].push_back({{"id", c.at("id")}, {"before", first}, {"after", second}});
    }

    char scratch[] = "/tmp/anpm-semantic-test-XXXXXX";
    check(mkdtemp(scratch) != nullptr, "Could not make private scratch directory");
    fs::path root(scratch);
    struct Cleanup {
        fs::path dir;
        ~Cleanup() {
            std::error_code ec;
            fs::remove_all(dir, ec);
        }
    } cleanup{root};
    fs::path queue = root / "router-teaching-v1";
    for (auto &entry : fs::directory_iterator(after))
        if (entry.path().extension() == ".apm")
            fs::copy_file(entry.path(), root / entry.path().filename());
    for (auto name : {"context-links", "event-reader-extension.v1", "event-report-lesson.v1"})
        fs::copy(after / name, root / name, fs::copy_options::recursive);
    fs::create_directories(queue / "pending");
    fs::create_directories(queue / "prepared");
    fs::copy_file(after / "router-teaching-v1" / "model.bin", queue / "model.bin");
    fs::copy_file(docs / "observation.json", queue / "pending" / (id + ".json"));
    fs::copy_file(docs / "staged.json", queue / "prepared" / (id + ".json"));

    int calls = 0;
    report["resume"] = worker(root, calls);
    check(calls == 0 && report["resume"].at("items").at(0).at("teacher_positions") == training,
          "Staged replay missing cost or repeated a teacher call");
    auto receipt = load(queue / "done" / (id + ".json"));
    std::string name = fs::path(receipt.at("verified_example").get<std::string>()).stem().string();
    auto checked = sample(root, name);
    check(checked.at("prompt") == obs.at("prompt") && checked.at("facts").size() == 2,
          "Bad export");
    report["verified_example"] = name;
    auto run = load(docs / "foreground.json");
    run["native"]["id"] = "test-duplicate-observation";
    report["new"] = enqueue(root, run);
    report["duplicate"] = enqueue(root, run);
    report["repeat"] = worker(root, calls);
    check(calls == 0 && report["repeat"].at("items").size() == 1 &&
              report["repeat"].at("items").at(0).at("reuse") == "prior_verified_language",
          "No verified replay");
    report["teacher_attempts_during_resume_and_repeat"] = calls;
    report["clean_check"] = audit(root);
    check(report["clean_check"].at("valid") == true, "Clean audit failed");

    for (const auto &entry : fs::recursive_directory_iterator(root / "event-reader-extension.v1")) {
        if (entry.path().filename() != "proof.json")
            continue;
        auto p = load(entry.path());
        if (p.at("source_id") != proof.at("source_id"))
            continue;
        auto file = entry.path().parent_path() / p.at("receipts").begin().key();
        auto original = load(file);
        auto corrupt = original;
        corrupt["native"]["id"] = "test-mismatch";
        std::ofstream(file) << corrupt;
        report["tampered_example"] = sample(root, name);
        report["damaged_check"] = audit(root);
        std::ofstream(file) << original;
        break;
    }
    check(report["tampered_example"].contains("error") &&
              report["damaged_check"].at("valid") == false,
          "Changed proof dependency escaped audit");
    run["native"]["id"] = "test-scope-changed";
    run["prompt"] = "Who won the final? Dora finished in first place and Jules finished in second "
                    "place in qualifying.";
    report["changed_enqueue"] = enqueue(root, run);
    report["changed"] = worker(root, calls);
    report["teacher_attempts_for_changed_scope"] = calls;
    check(calls >= 1, "Changed scope incorrectly reused another example");
    std::cout << report.dump(2) << "\n";
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
