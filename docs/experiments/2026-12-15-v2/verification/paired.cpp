#include "semantic.hpp"
#include <fstream>
#include <iostream>
#include <sys/resource.h>

using json = nlohmann::json;
using namespace std;
using namespace anpm::semantic;
using Wall = chrono::steady_clock;
static double ms(Wall::time_point start) {
    return chrono::duration<double, milli>(Wall::now() - start).count();
}
static json ask(const string &store, const string &p, const string &mode, const string &model) {
    json opts = {{"semantic_mode", mode},
                 {"semantic_model", model},
                 {"offline", true},
                 {"read_only", true},
                 {"semantic_skip_fast", mode == "assist-no-reader"}};
    if (mode == "assist-no-reader")
        opts["semantic_mode"] = "assist";
    if (mode == "default") {
        opts.erase("semantic_mode");
        opts.erase("semantic_model");
    }
    char *raw = nullptr;
    auto t = Wall::now();
    if (anpm_engine_ask(store.c_str(), p.c_str(), opts.dump().c_str(), nullptr, nullptr, nullptr,
                        nullptr, &raw) != 1)
        throw runtime_error(anpm_engine_last_error());
    double elapsed = ms(t);
    auto row = json::parse(raw);
    anpm_engine_free(raw);
    if (!row.at("foreground_teacher_calls").empty() ||
        (row.value("accepted", false) && row.value("route", "") != "moc"))
        throw runtime_error("Unexpected teacher or route");
    auto s = row.value("semantic", json::object());
    auto b = row.value("bindings", json::object());
    json out = {{"wall_ms", elapsed},
                {"route", row.at("route")},
                {"answer", row.at("answer")},
                {"outcome", b.value("outcome", "")},
                {"lookups", row.value("store_lookups", 0)},
                {"reader_calls", row["reader_attempts"].size()},
                {"admission", row["admission"]},
                {"semantic", s},
                {"teacher_calls", row.at("foreground_teacher_calls").size()}};
    if (s.contains("outcomes"))
        out["outcome"] = s.at("outcomes")[0];
    return out;
}
static string grade(const json &r, const string &expected) {
    bool deferred = r["answer"].is_null();
    if (expected == "clarify")
        return deferred ? "defer"
                        : r.at("semantic").value("decision", "") == "clarify" ? "correct_question"
                                                                              : "wrong_accept";
    if (expected == "defer")
        return deferred ? "protected" : "wrong_accept";
    if (deferred)
        return "defer";
    if (r.at("answer") == expected.c_str())
        return "correct";
    if ((expected == "scope_only" || expected == "basis_only") &&
        r.at("outcome") == expected.c_str())
        return "partial";
    if (r.at("semantic").value("decision", "") == "clarify" &&
        r.at("answer") == r.at("semantic").at("answer"))
        return "clarify";
    return "wrong_accept";
}
int main(int argc, char **argv) {
    if (argc < 6)
        return 2;
    auto rows = json::parse(ifstream(argv[1]));
    string store = argv[2], model = argv[3], mode = argv[4];
    int n = stoi(argv[5]);
    vector<double> times;
    json stats = {{"mode", mode}, {"first", json::array()}, {"timings", json::array()}};
    long calls = 0, forwards = 0, loads = 0, steps = 0, lookups = 0;
    for (int pass = 0; pass < n; pass++) {
        for (size_t i = 0; i < rows.size(); i++) {
            string p = rows[i][0];
            json result;
            result = ask(store, p, mode, model);
            result["case"] = i;
            result["expected"] = rows[i][1];
            result["prompt"] = p;
            result["grade"] = grade(result, rows[i][1]);
            auto &s = result.at("semantic");
            if (!pass) {
                stats["first"].push_back(result);
                calls += result.value("reader_calls", 0);
                lookups += result.value("lookups", 0);
                forwards += s.value("forwards", 0);
                loads += s.value("loads", 0);
                if (s.contains("plan"))
                    steps += s.at("plan").at("steps").size();
            } else {
                auto &orig = stats["first"][i];
                if (orig["grade"] != result["grade"] || orig["answer"] != result["answer"])
                    throw runtime_error("Non-reproducible result");
                times.push_back(result.at("wall_ms"));
            }
        }
    }
    stats["reader_calls_first"] = calls;
    stats["lookups_first"] = lookups;
    stats["forwards_first"] = forwards;
    stats["loads_first"] = loads;
    stats["semantic_steps_first"] = steps;
    if (!times.empty()) {
        stats["timings"] = times;
        sort(times.begin(), times.end());
        stats["warm_p50_ms"] = times[(times.size() - 1) / 2];
        stats["warm_p95_ms"] = times.at((times.size() * 95 + 99) / 100 - 1);
    }
    rusage u{};
    getrusage(RUSAGE_SELF, &u);
    stats["max_rss_kib"] = u.ru_maxrss;
    cout << stats.dump(2) << endl;
}
