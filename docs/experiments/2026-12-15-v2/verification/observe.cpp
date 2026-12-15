#include "anpm/engine.h"
#include "anpm/maintenance.h"
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <nlohmann/json.hpp>
#include <set>
#include <thread>
using J = nlohmann::json;
namespace fs = std::filesystem;
using namespace std;
using namespace std::chrono_literals;
static J status(const string &path) {
    char *raw = nullptr;
    if (anpm_learning_status(path.c_str(), &raw) != 1)
        throw runtime_error(anpm_maintenance_error());
    unique_ptr<char, decltype(&anpm_maintenance_free)> guard(raw, anpm_maintenance_free);
    return J::parse(raw);
}
int main(int argc, char **argv) try {
    if (argc != 4)
        return 2;
    string path = argv[1];
    auto questions = J::parse(ifstream(argv[2]));
    fs::path out = argv[3];
    fs::create_directories(out);
    if (fs::is_directory(fs::path(path) / "router-teaching-v1/pending") &&
        !fs::is_empty(fs::path(path) / "router-teaching-v1/pending"))
        throw runtime_error("Use an isolated snapshot with an empty pending queue");
    ofstream(out / "start.json") << status(path).dump(2);
    set<string> ids;
    int i = 0;
    for (auto &p : questions) {
        auto prompt = p.get<string>();
        auto a = chrono::steady_clock::now();
        char *raw = nullptr;
        if (anpm_engine_ask(path.c_str(), prompt.c_str(),
                            R"({"general_max_tokens":1600,"save":false})", nullptr, nullptr,
                            nullptr, nullptr, &raw) != 1)
            throw runtime_error(anpm_engine_last_error());
        auto t = chrono::duration<double, milli>(chrono::steady_clock::now() - a).count();
        auto r = J::parse(raw);
        anpm_engine_free(raw);
        r["observed_wall_ms"] = t;
        ofstream(out / ("foreground-" + to_string(++i) + ".json")) << r.dump(2);
        cout << i << " " << r.at("route") << " " << t << " ms" << endl;
        if (!r.at("foreground_teacher_calls").empty()) {
            auto feedback = r.at("router_feedback");
            auto id = feedback.value("work_id", feedback.value("id", ""));
            if (feedback.at("decision") != "queued" || id.empty())
                throw runtime_error("Fallback did not queue");
            ids.insert(id);
        }
    }
    if (ids.empty())
        throw runtime_error("No fallback to test");
    void *h = nullptr;
    if (anpm_maintenance_start(path.c_str(), R"({"poll_ms":100})", &h) != 1)
        throw runtime_error(anpm_maintenance_error());
    unique_ptr<void, decltype(&anpm_maintenance_stop)> owner(h, anpm_maintenance_stop);
    auto until = chrono::steady_clock::now() + 12min;
    while (!ids.empty() && chrono::steady_clock::now() < until) {
        for (auto it = ids.begin(); it != ids.end();) {
            auto event = fs::path(path) / "learning-v2/events" / (*it + ".json");
            if (fs::is_regular_file(event)) {
                auto e = J::parse(ifstream(event));
                cout << *it << " " << e.at("decision") << " " << e.at("reason") << endl;
                it = ids.erase(it);
            } else
                ++it;
        }
        if (!ids.empty())
            this_thread::sleep_for(1s);
    }
    owner.reset();
    ofstream(out / "finish.json") << status(path).dump(2);
    return ids.empty() ? 0 : 1;
} catch (const exception &e) {
    cerr << e.what() << endl;
    return 1;
}
