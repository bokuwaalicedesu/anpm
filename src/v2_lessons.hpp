#pragma once
#include "anpm/sleep.h"
#include "anpm/transport.h"
#include "workers_internal.hpp"
#include <algorithm>
#include <chrono>
#include <filesystem>
#include <sstream>
#include <vector>
namespace anpm::learning {
namespace fs = std::filesystem;
namespace worker = anpm::workers_detail;
using json = nlohmann::json;
using std::runtime_error;
using std::string;
using std::vector;
inline string digest(const json &j) { return worker::sha256_hex(j.dump()); }
struct Bad : runtime_error {
    using runtime_error::runtime_error;
};
struct Paused : runtime_error {
    using runtime_error::runtime_error;
};
inline void need(bool ok, const string &msg) {
    if (!ok)
        throw Bad(msg);
}
inline string lower(string s) {
    for (char &c : s)
        if (c >= 'A' && c <= 'Z')
            c += 'a' - 'A';
    return s;
}
inline vector<string> split(const string &s, char sep = '|') {
    std::istringstream in(s);
    vector<string> ret;
    string field;
    while (std::getline(in, field, sep))
        ret.push_back(field);
    return ret;
}
inline void headroom(const fs::path &store) {
    if (anpm_sleep_priority_busy(store.c_str()) != 0)
        throw Paused("Foreground or sleep lease active");
    try {
        worker::check_ram_reserve(worker::router_policy(store.string()).reserve);
    } catch (const std::exception &ex) {
        throw Paused(ex.what());
    }
}
struct Session {
    fs::path store, dir;
    json observation, teacher;
    int calls = 0, input = 0, output = 0, spent = 0;
    vector<string> proofs;
    Session(fs::path path, const json &j)
        : store(path), observation(j), teacher(worker::current_teacher_config()) {
        need(observation.at("teacher_adapter") == worker::current_adapter_id(), "Adapter changed");
        if (j.contains("teacher_identity"))
            need(j.at("teacher_identity") == teacher, "Teacher changed");
        need(j.at("teacher_finish") == "eos" && !j.at("teacher_answer").get<string>().empty(),
             "No complete answer");
        dir = store / "learning-v2" / "proofs" /
              digest(json::array({teacher, j.at("prompt"), j.at("teacher_answer")}));
    }
    string ask(const string &purpose, const string &instruction, const string &grammar,
               int limit = 192);
    string annotate(const string &prompt, const string &answer);
    string challenge(const string &prompt);
    string variations(const string &prompt);
};
} // namespace anpm::learning
