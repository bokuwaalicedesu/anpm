#include "anpm/transport.h"
#include "anpm/ram_guard.h"
#include <nlohmann/json.hpp>
#include <fstream>
#include <iostream>
#include <chrono>
using json = nlohmann::json;
int main(int argc, char **argv) {
    if (argc < 2 || argc > 3) return 2;
    auto rows = json::parse(std::ifstream(argv[1]));
    for (size_t i = argc == 3 ? std::stoul(argv[2]) : 0; i < rows.size(); i++) {
        char *reason = nullptr;
        if (anpm_ram_require_headroom(10, 1, &reason) != 1) {
            std::cerr << (reason ? reason : "memory");
            return 3;
        }
        json req = {{"mode", "control"},
                    {"namespace", "semantic-eval"},
                    {"base_url", "http://127.0.0.1:18769"},
                    {"prompt", rows[i][0]},
                    {"pieces", false},
                    {"save", false},
                    {"max_tokens", 1400}};
        char *raw = nullptr;
        auto t = std::chrono::steady_clock::now();
        if (anpm_native_ask(req.dump().c_str(), nullptr, nullptr, &raw) != 1) {
            std::cerr << anpm_transport_last_error() << "\n";
            return 4;
        }
        auto r = json::parse(raw);
        anpm_transport_free(raw);
        json v = {
            {"case", i},
            {"ms",
             std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count()}};
        for (auto k : {"id", "answer", "prompt_rows", "decode_rows", "finish_reason", "engine_timings"})
            v[k] = r[k];
        std::cout << v.dump() << std::endl;
    }
}
