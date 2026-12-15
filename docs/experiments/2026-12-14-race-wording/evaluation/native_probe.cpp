#include "anpm/race.h"
#include "anpm/race_store.h"
#include <iostream>
#include <memory>
#include <string>

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    using Store = std::unique_ptr<anpm_race_store, decltype(&anpm_race_store_close)>;
    Store store(anpm_race_store_open(argv[1]), &anpm_race_store_close);
    if (!store) {
        std::cerr << "Cannot open store: " << anpm_race_store_error() << '\n';
        return 3;
    }
    std::string prompt;
    while (std::getline(std::cin, prompt, '\0')) {
        char *raw = nullptr;
        int status = anpm_race_store_ask(store.get(), prompt.data(), prompt.size(), &raw);
        std::unique_ptr<char, decltype(&anpm_race_free_text)> response(raw, &anpm_race_free_text);
        if (status < 0) {
            std::cerr << anpm_race_store_error() << '\n';
            return 4;
        }
        std::cout << status << '\t' << (response ? response.get() : "{}") << '\n';
    }
    const auto s = anpm_race_store_measure(store.get());
    std::cerr << "{\"builds\":" << s.builds << ",\"requests\":" << s.requests
              << ",\"records\":" << s.records << ",\"index_bytes\":" << s.index_bytes
              << ",\"payload_bytes\":" << s.payload_bytes << ",\"extensions\":" << s.extensions
              << ",\"reader_available\":" << s.reader_available
              << ",\"extensions_rejected\":" << s.extensions_rejected << "}\n";
}
