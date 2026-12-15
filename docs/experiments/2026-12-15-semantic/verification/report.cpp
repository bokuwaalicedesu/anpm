// Summarize saved outputs. Run in the study's evaluation directory.
#include <algorithm>
#include <fstream>
#include <iostream>
#include <nlohmann/json.hpp>
#include <vector>
using namespace std;
using J = nlohmann::json;
static J read_rows(string path) {
    ifstream stream(path);
    J rows = J::array();
    for (string s; getline(stream, s);)
        rows.push_back(J::parse(s));
    if (rows.empty())
        throw runtime_error("missing data " + path);
    return rows;
}
static J distribution(vector<double> times) {
    sort(times.begin(), times.end());
    return {{"n", times.size()},
            {"p50_ms", times.at((times.size() - 1) / 2)},
            {"p95_ms", times.at((95 * times.size() + 99) / 100 - 1)}};
}
int main() {
    auto t = read_rows("teacher.jsonl");
    J out;
    for (string name : {"teacher", "teacher-interrupted", "teacher-interrupted-2"}) {
        vector<double> w;
        double total = 0;
        int in = 0, dec = 0;
        for (auto r : read_rows(name + ".jsonl")) {
            w.push_back(r["ms"]);
            total += w.back();
            in += r["prompt_rows"].get<int>();
            dec += r["decode_rows"].get<int>();
        }
        out[name] = distribution(w);
        out[name].update({{"prompt", in}, {"decode", dec}, {"ms", total}});
    }
    for (string mode : {"off", "assist", "shadow", "assist-no-reader"}) {
        auto r = J::parse(ifstream("timed-" + mode + ".json"));
        J &o = out[mode];
        vector<double> warm, served, teacher;
        int prompt = 0, decode = 0;
        for (size_t i = 0; i < r["timings"].size(); i++) {
            const auto j = i % t.size();
            if (t[j]["case"] != j || r["first"][j]["case"] != j)
                throw runtime_error("case order");
            warm.push_back(r["timings"][i]);
            const auto &grade = r["first"][j]["grade"];
            if (grade != "correct" && grade != "partial")
                continue;
            served.push_back(warm.back());
            if (i >= t.size())
                continue;
            prompt += t[j]["prompt_rows"].get<int>();
            decode += t[j]["decode_rows"].get<int>();
            teacher.push_back(t[j]["ms"]);
        }
        o["warm"] = distribution(warm);
        o["answered_or_partial"] = distribution(served);
        o["same_questions_inkling"] = distribution(teacher);
        o["same_questions_inkling"].update({{"prompt", prompt}, {"decode", decode}});
        if (mode == "off" || mode == "assist") {
            vector<double> times;
            for (auto x : read_rows("cold-" + mode + ".jsonl")) {
                if (x["grade"] != r["first"].at(x.at("case").get<size_t>()).at("grade"))
                    throw runtime_error("cold drift");
                times.push_back(x["wall_ms"]);
            }
            if (times.size() != t.size())
                throw runtime_error("incomplete cold");
            o["cold"] = distribution(times);
        }
    }
    cout << out.dump(2) << endl;
}
