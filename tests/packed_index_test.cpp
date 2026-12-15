#include "anpm/packed_index.h"

#include <array>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>

namespace {
void require(bool ok) { if (!ok) std::abort(); }
}

int main() {
    anpm_index *index = nullptr;
    require(anpm_index_create(nullptr, 0, nullptr, 0, &index) == ANPM_INDEX_OK);
    uint8_t missing[32] = {};
    anpm_index_view view = {};
    require(!anpm_index_find(index, missing, &view));
    require(anpm_index_measure(index).count == 0);
    anpm_index_destroy(index);

    // All prefix bytes collide: binary search must compare the entire key.
    std::array<anpm_index_entry, 2> entries{};
    entries[0].key[31] = 1;
    entries[1].key[31] = 3;
    entries[0].node_size_flags = (2u << 1) | 1;
    entries[1].offset = 4;
    std::array<uint8_t, 6> data = {0x81, 0x00, 1, 2, '[', ']'};
    require(anpm_index_create(entries.data(), 2, data.data(), 6, &index) == ANPM_INDEX_OK);
    data.fill(0);
    for (uint8_t v : {0, 2, 4}) {
        missing[31] = v;
        require(!anpm_index_find(index, missing, &view));
    }
    require(anpm_index_find(index, entries[0].key, &view));
    require(view.size == 4 && view.node_size == 2 && view.qualified && view.payload[0] == 0x81);
    require(anpm_index_find(index, entries[1].key, &view));
    require(view.size == 2 && !view.node_size && !view.qualified && view.payload[1] == ']');
    const auto stats = anpm_index_measure(index);
    require(stats.header_bytes == 8 && stats.directory_bytes == 80 && stats.payload_bytes == 6);
    require(stats.requested_bytes == 94 && stats.usable_bytes >= stats.requested_bytes);
    std::array<uint8_t, 64> keys{};
    keys[31] = 1;
    keys[63] = 2;
    std::vector<std::thread> readers;
    for (unsigned i = 0; i < 4; ++i) {
        readers.emplace_back([&]() {
            require(anpm_index_probe(index, keys.data(), 2, 500) == 500);
        });
    }
    for (auto &thread : readers) thread.join();
    anpm_index_destroy(index);

    auto invalid = [&] {
        require(anpm_index_create(entries.data(), 2, data.data(), 6, &index) == ANPM_INDEX_INVALID);
        require(index == nullptr);
    };
    entries[0].key[31] = 3;
    invalid();
    entries[0].key[31] = 4;
    invalid();
    entries[0].key[31] = 1;
    entries[1].offset = 7;
    invalid();
    entries[1].offset = 1;
    invalid();
}
