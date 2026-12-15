#include "anpm/race_store.h"
#include "anpm/race.h"
#include <cstring>
#include <iostream>
#include <memory>

int main(int argc, char **argv) {
    if (argc < 3) {
        std::cerr << "Usage: anpm-race STORE PROMPT [PROMPT ...]\n";
        return 2;
    }
    std::unique_ptr<anpm_race_store, decltype(&anpm_race_store_close)>
        store(anpm_race_store_open(argv[1]), anpm_race_store_close);
    if (!store) { std::cerr << anpm_race_store_error() << '\n'; return 1; }
    for (int i = 2; i < argc; ++i) {
        char *result = nullptr;
        int status = anpm_race_store_ask(store.get(), argv[i], std::strlen(argv[i]), &result);
        if (status < 0) { std::cerr << anpm_race_store_error() << '\n'; return 1; }
        std::cout << (status ? result : "null") << '\n';
        if (result) anpm_race_free_text(result);
    }
    auto s = anpm_race_store_measure(store.get());
    std::cerr << "{\"requests\":" << s.requests << ",\"builds\":" << s.builds
              << ",\"records\":" << s.records << ",\"index_bytes\":" << s.index_bytes
              << ",\"extensions\":" << s.extensions << ",\"extensions_rejected\":" << s.extensions_rejected
              << "}\n";
    return 0;
}
