#include <anpm/graph_codec.h>
#include <anpm/store.h>
#include <filesystem>
#include <iostream>
#include <memory>
#include <nlohmann/json.hpp>
namespace fs = std::filesystem;
using J = nlohmann::json;
int main(int argc, char **argv) try {
    J stages = J::array();
    for (int i = 1; i < argc; ++i) {
        fs::path p(argv[i]);
        if (!fs::is_directory(p))
            throw std::runtime_error("No checkpoint");
        std::unique_ptr<anpm_store, decltype(&anpm_store_close)> st(
            anpm_store_open(argv[i], 67108864, "manual", 16, nullptr, nullptr), anpm_store_close);
        if (!st)
            throw std::runtime_error(anpm_store_last_error());
        char *raw = nullptr;
        if (anpm_store_measure(st.get(), 0, &raw) != 1)
            throw std::runtime_error(anpm_store_last_error());
        std::unique_ptr<char, decltype(&anpm_store_free)> guard(raw, anpm_store_free);
        anpm_index *idx = nullptr;
        if (anpm_store_build_packed_index(st.get(), &idx) != 1 || !idx)
            throw std::runtime_error(anpm_store_last_error());
        std::unique_ptr<anpm_index, decltype(&anpm_index_destroy)> owned(idx, anpm_index_destroy);
        auto s = anpm_index_measure(idx);
        size_t nlinks = 0;
        if (fs::is_directory(p / "context-links"))
            for (auto &e : fs::directory_iterator(p / "context-links"))
                if (e.path().extension() == ".acl")
                    ++nlinks;
        auto model = p / "semantic-model.v2" / "active.lsm";
        stages.push_back(
            {{"stage", p.filename().string()},
             {"store", J::parse(raw)},
             {"link_files", nlinks},
             {"index_records", s.count},
             {"local_lsm_file_bytes", fs::exists(model) ? J(fs::file_size(model)) : J(nullptr)},
             {"index_requested_bytes", s.requested_bytes},
             {"index_usable_bytes", s.usable_bytes}});
    }
    std::cout << stages.dump(2) << "\n";
} catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
}
