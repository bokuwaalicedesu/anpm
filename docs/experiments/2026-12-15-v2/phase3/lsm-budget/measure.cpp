// Standalone native LSM budget and throughput experiment. No teacher or store calls.
#include "anpm/lsm.hpp"
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <numeric>
#include <openssl/sha.h>
#include <sys/resource.h>
using namespace std;
using J = nlohmann::json;

string digest(const string &data) {
    unsigned char d[32];
    SHA256(reinterpret_cast<const unsigned char *>(data.data()), data.size(), d);
    string ret;
    constexpr char hex[] = "0123456789abcdef";
    for (auto b : d) {
        ret += hex[b >> 4];
        ret += hex[b & 15];
    }
    return ret;
}
void require(bool good, const string &what) {
    if (!good)
        throw runtime_error(what);
}
string words(size_t n) {
    string x;
    for (size_t i = 0; i < n; ++i)
        x += "z" + to_string(i) + " ";
    return x;
}
int main(int argc, char **argv) {
    try {
        require(argc == 4, "measure MODEL INPUTS LIMIT");
        string model = argv[1];
        int limit = stoi(argv[3]);
        auto read = J::parse(ifstream(argv[2]));
        auto predict = [&](const string &s) { return anpm::lsm::predict(model, s); };
        J out = {{"max_tokens", limit}, {"model", anpm::lsm::model_id(model)}, {"iterations", 41}};
        J cases = J::array();
        int number = read.at("offset").get<int>();
        for (const auto &item : read.at("examples"))
            cases.push_back({to_string(++number), item.at("prompt")});
        for (int x : {128, 129, 256, 512, 513})
            cases.push_back({"unique_" + to_string(x), words(x)});
        cases.push_back({"bytes_4096", string(4096, 'a')});
        cases.push_back({"bytes_4097", string(4097, 'a')});
        string repeated;
        for (int i = 0; i < 42; ++i)
            repeated += "Iris finished first. ";
        cases.push_back({"many_placements", repeated});
        auto reject = [&](const string &v, string why) {
            auto r = predict(v);
            require(r.at("status") == "resource_limit" && r.at("spans").empty() &&
                        r.at("relations").empty() && r.at("forwards") == 0 && r.at("reason") == why,
                    "expected rejection: " + why);
        };
        reject(string(4097, 'x'), "byte budget");
        reject(words(limit + 1), "token budget");
        require(anpm::lsm::tokens(words(limit)).size() == size_t(limit), "boundary mismatch");
        auto exactly = predict(words(limit));
        require(exactly.at("forwards") == 1, "limit was rejected");
        for (auto &entry : cases) {
            string label = entry[0], text = entry[1];
            auto ref = predict(text);
            ref.erase("loads");
            vector<double> us;
            for (int i = 0; i < 41; ++i) {
                auto a = chrono::steady_clock::now();
                auto r = predict(text);
                auto b = chrono::steady_clock::now();
                r.erase("loads");
                require(r == ref, "unstable prediction");
                us.push_back(chrono::duration<double, micro>(b - a).count());
            }
            sort(us.begin(), us.end());
            auto count = ref.at("spans").size();
            require(count <= 32 && ref.at("relations").size() <= count * count,
                    "unbounded spans/edges");
            if (ref.at("status") != "ok")
                require(!count && ref.at("relations").empty(), "partial evidence leaked");
            out["rows"].push_back({{"id", label},
                                   {"bytes", text.size()},
                                   {"status", ref.at("status")},
                                   {"reason", ref.value("reason", "")},
                                   {"tokens", ref.value("tokens", 0)},
                                   {"spans", count},
                                   {"uncertain", ref.value("uncertain", J::array()).size()},
                                   {"links", ref.at("relations").size()},
                                   {"p50_us", us[20]},
                                   {"p95_us", us[38]},
                                   {"prediction_digest", digest(ref.dump())}});
        }
        rusage u{};
        getrusage(RUSAGE_SELF, &u);
        out["process_maxrss_KiB"] = u.ru_maxrss;
        cout << out.dump(2) << "\n";
    } catch (const exception &e) {
        cerr << e.what() << "\n";
        return 1;
    }
}
