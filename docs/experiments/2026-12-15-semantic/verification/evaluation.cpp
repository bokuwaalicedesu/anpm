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
    if (mode == "assist-no-reader") opts["semantic_mode"] = "assist";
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
    if (mode.starts_with("assist") && s.contains("outcomes")) out["outcome"] = s.at("outcomes")[0];
    return out;
}
// Gold evidence supplied only to an internal test entry. Each row follows the
// frozen source from left to right. No operation IDs or numerical outputs.
static json labels(const string &p, size_t index) {
    using Pair = pair<string, string>;
    const vector<vector<Pair>> roles = {
        {{"$73", "TOTAL"},
         {"4", "QTY"},
         {"journals", "ITEM"},
         {"5", "QTY"},
         {"mugs", "ITEM"},
         {"Each", "UNIT"},
         {"journal", "OWNER"},
         {"$7", "PRICE"},
         {"per", "GOAL_UNIT"},
         {"mug", "TARGET"}},
        {{"six", "QTY"},
         {"caps", "ITEM"},
         {"two", "QTY"},
         {"aprons", "ITEM"},
         {"$64", "TOTAL"},
         {"apron", "OWNER"},
         {"$8", "PRICE"},
         {"apiece", "UNIT"},
         {"one", "GOAL_UNIT"},
         {"cap", "TARGET"}},
        {{"8", "QTY"},
         {"brushes", "ITEM"},
         {"3", "QTY"},
         {"pads", "ITEM"},
         {"$53", "TOTAL"},
         {"pads", "OWNER"},
         {"$7", "PRICE"},
         {"each", "UNIT"},
         {"unit", "GOAL_UNIT"},
         {"brush", "TARGET"}},
        {{"$84", "TOTAL"},
         {"4", "QTY"},
         {"ropes", "ITEM"},
         {"6", "QTY"},
         {"belts", "ITEM"},
         {"One", "UNIT"},
         {"belt", "OWNER"},
         {"$10", "PRICE"},
         {"each", "GOAL_UNIT"},
         {"rope", "TARGET"}},
        {{"Zoya", "ACTOR"},
         {"first", "PLACE1"},
         {"Gil", "ACTOR"},
         {"runner-up", "PLACE2"},
         {"won", "ASK1"}},
        {{"runner-up", "ASK2"},
         {"Dev", "ACTOR"},
         {"second", "PLACE2"},
         {"Mira", "ACTOR"},
         {"victorious", "PLACE1"}},
        {{"won", "ASK1"},
         {"final", "FINAL"},
         {"qualifying", "QUALIFYING"},
         {"Quin", "ACTOR"},
         {"fastest", "PLACE1"},
         {"Bess", "ACTOR"},
         {"second", "PLACE2"},
         {"time", "TIME"}},
        {{"second", "ASK2"},
         {"across", "CROSSING"},
         {"Officially", "OFFICIAL"},
         {"Leo", "ACTOR"},
         {"first", "PLACE1"},
         {"Eve", "ACTOR"},
         {"second", "PLACE2"}},
        {{"$62", "TOTAL"},
         {"two", "QTY"},
         {"coats", "ITEM"},
         {"three", "QTY"},
         {"hats", "ITEM"},
         {"coats", "OWNER"},
         {"$10", "PRICE"},
         {"each", "UNIT"},
         {"rebate", "VETO"},
         {"each", "GOAL_UNIT"},
         {"hat", "TARGET"}},
        {{"If", "VETO"},
         {"Kai", "ACTOR"},
         {"won", "PLACE1"},
         {"Eva", "ACTOR"},
         {"second", "PLACE2"},
         {"won", "ASK1"}},
        {{"$60", "TOTAL"},
         {"3", "QTY"},
         {"bags", "ITEM"},
         {"2", "QTY"},
         {"caps", "ITEM"},
         {"Coats", "OWNER"},
         {"$6", "PRICE"},
         {"each", "UNIT"},
         {"each", "GOAL_UNIT"},
         {"cap", "TARGET"}},
        {{"won", "ASK1"}, {"Luis", "ACTOR"}, {"Kai", "ACTOR"}, {"could", "VETO"}, {"first", "PLACE1"}}};
    json r = {{"status", "ok"},
              {"model_id", "offline-role-oracle"},
              {"spans", json::array()},
              {"relations", json::array()}};
    size_t cursor = 0;
    map<string, vector<int>> ids;
    for (auto &[word, label] : roles.at(index)) {
        size_t start = p.find(word, cursor);
        if (start == string::npos) throw runtime_error(word);
        cursor = start + word.size();
        int sentence =
            count_if(p.begin(), p.begin() + start, [](char x) { return x == '?' || x == '.'; });
        ids[label].push_back(int(r["spans"].size()));
        r["spans"].push_back({{"label", label},
                              {"begin", start},
                              {"end", cursor},
                              {"text", word},
                              {"confidence", 1.0},
                              {"sentence", sentence}});
    }
    auto edge = [&](int a, int b, string role) {
        r["relations"].push_back({{"label", role}, {"from", a}, {"to", b}, {"confidence", 1.0}});
    };
    if (index < 4 || index == 8 || index == 10) {
        int owner = (index > 0 && index < 4) ? 1 : 0;
        for (int i : {0, 1})
            edge(ids["QTY"][i], ids["ITEM"][i], "quantity_of");
        edge(ids["PRICE"][0], ids["OWNER"][0], "price_of");
        if (index != 10) edge(ids["OWNER"][0], ids["ITEM"][owner], "refers_to");
        edge(ids["TARGET"][0], ids["ITEM"][1 - owner], "asks_about");
    } else if (index < 8) {
        for (int i : {0, 1})
            edge(ids["ACTOR"][i], ids[i == (index == 5 ? 1 : 0) ? "PLACE1" : "PLACE2"][0], "placed");
    }
    return r;
}
static string grade(const json &r, const string &expected) {
    bool deferred = r["answer"].is_null();
    if (expected == "defer") return deferred ? "protected" : "wrong_accept";
    if (deferred) return "defer";
    if (r.at("answer") == expected.c_str()) return "correct";
    if ((expected == "scope_only" || expected == "basis_only") && r.at("outcome") == expected.c_str())
        return "partial";
    if (r.at("semantic").value("decision", "") == "clarify" &&
        r.at("answer") == r.at("semantic").at("answer"))
        return "clarify";
    return "wrong_accept";
}
int main(int argc, char **argv) {
    if (argc < 6) return 2;
    auto rows = json::parse(ifstream(argv[1]));
    string store = argv[2], model = argv[3], mode = argv[4];
    int n = stoi(argv[5]);
    if (mode == "counterfactual") {
        StoreHandle fixture(store);
        auto check = [&](size_t i, string name, json graph, const string &want) {
            auto result = semantic_request(fixture, rows[i][0], {{"semantic_mode", "assist"}}, &graph);
            bool pass = result.at("decision") == want.c_str() && !result.contains("answer");
            cout << json{{"test", name},
                         {"pass", pass},
                         {"decision", result["decision"]},
                         {"reason", result["reason"]}}
                        .dump()
                 << endl;
            if (!pass) throw runtime_error("Evidence control failed");
        };
        auto r = labels(rows[0][0], 0);
        swap(r["relations"][0]["to"], r["relations"][1]["to"]);
        check(0, "swap quantity owners", r, "contradiction");
        r = labels(rows[0][0], 0);
        swap(r["relations"][3]["to"], r["relations"][4]["to"]);
        check(0, "swap price and target", r, "contradiction");
        r = labels(rows[0][0], 0);
        r["spans"][0]["begin"] = 0;
        check(0, "invalid source offsets", r, "language_gap");
        r = labels(rows[6][0], 6);
        r["uncertain"] = json::array({r["spans"][2]});
        r["uncertain"][0]["confidence"] = 0.31;
        check(6, "uncertain qualifier", r, "language_gap");
        r = labels(rows[4][0], 4);
        r["relations"][1]["to"] = r["relations"][0]["to"];
        check(4, "two people assigned one placing", r, "contradiction");
        return 0;
    }
    if (argc == 7) {
        auto i = stoul(argv[6]);
        auto row = ask(store, rows.at(i)[0], mode, model);
        cout << json{{"case", i},
                     {"wall_ms", row["wall_ms"]},
                     {"grade", grade(row, rows[i][1])},
                     {"model_loads", row.at("semantic").value("loads", 0)}}
                    .dump()
             << endl;
        return 0;
    }
    vector<double> times;
    json stats = {{"mode", mode}, {"first", json::array()}, {"timings", json::array()}};
    unique_ptr<StoreHandle> oracle;
    if (mode == "manual") oracle = make_unique<StoreHandle>(store);
    long calls = 0, forwards = 0, loads = 0, steps = 0, lookups = 0;
    for (int pass = 0; pass < n; pass++) {
        for (size_t i = 0; i < rows.size(); i++) {
            string p = rows[i][0];
            json result;
            if (mode == "manual") {
                auto evidence = labels(p, i);
                auto t = Wall::now();
                auto s = semantic_request(*oracle, p, {{"semantic_mode", "assist"}}, &evidence);
                result = {{"semantic", s},
                          {"answer", s.value("answer", json(nullptr))},
                          {"wall_ms", ms(t)},
                          {"outcome", s.contains("outcomes") ? s["outcomes"][0] : json("")}};
            } else
                result = ask(store, p, mode, model);
            result["case"] = i;
            result["grade"] = grade(result, rows[i][1]);
            auto &s = result.at("semantic");
            if (!pass) {
                stats["first"].push_back(result);
                calls += result.value("reader_calls", 0);
                lookups += result.value("lookups", 0);
                forwards += s.value("forwards", 0);
                loads += s.value("loads", 0);
                if (s.contains("plan")) steps += s.at("plan").at("steps").size();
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
