#include "semantic.hpp"
#include <iostream>
#include <fstream>
using namespace anpm::semantic;
namespace fs = std::filesystem;
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    Json rows = Json::array();
    for (int i = 1; i < argc; ++i) {
        StoreHandle store(argv[i]);
        anpm_index *image = nullptr;
        if (anpm_store_build_packed_index(store.ptr, &image) != 1 || !image) return 1;
        auto packed = anpm_index_measure(image);
        anpm_index_destroy(image);
        char *raw = nullptr;
        if (anpm_store_measure(store.ptr, 0, &raw) != 1) return 1;
        auto m = Json::parse(raw);
        anpm_store_free(raw);
        Json r = {{"store", fs::path(argv[i]).filename().string()},
                  {"index", packed.requested_bytes},
                  {"payload", packed.payload_bytes},
                  {"records", packed.count},
                  {"measure", m}};
        uint64_t apm = 0, acl = 0, links = 0, evidence = 0;
        for (const auto &entry : fs::directory_iterator(argv[i]))
            if (entry.path().extension() == ".apm") {
                apm += entry.file_size();
                std::ifstream in(entry.path(), std::ios::binary);
                uint8_t buf[28]{};
                if (!in.read(reinterpret_cast<char *>(buf), 28)) return 1;
                auto word = [&](int i) {
                    return buf[i] + 256u * buf[i + 1] + 65536u * buf[i + 2] + 16777216u * buf[i + 3];
                };
                if (28ull + word(8) + word(12) + word(16) + word(20) + word(24) + 32 !=
                    entry.file_size())
                    return 1;
                evidence += word(16);
            }
        for (const auto &entry : fs::directory_iterator(fs::path(argv[i]) / "context-links"))
            if (entry.path().extension() == ".acl") {
                acl += entry.file_size();
                links++;
            }
        r["apm_bytes"] = apm;
        r["evidence_in_apm"] = evidence;
        r["acl_bytes"] = acl;
        r["acl_files"] = links;
        rows.push_back(r);
    }
    std::cout << rows.dump(2) << std::endl;
}
