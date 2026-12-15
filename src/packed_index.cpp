#include "anpm/packed_index.h"

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <malloc.h>
#include <new>

// One immutable allocation: this header, sorted directory, packed graph/program bytes.
struct anpm_index {
    uint32_t count;
    uint32_t payload_bytes;
};
static_assert(sizeof(anpm_index) == 8);
static_assert(sizeof(anpm_index_entry) == 40);
static_assert(sizeof(anpm_index) % alignof(anpm_index_entry) == 0);

namespace {
const anpm_index_entry *directory(const anpm_index *index) {
    return reinterpret_cast<const anpm_index_entry *>(index + 1);
}

const anpm_index_entry *lookup(const anpm_index *index, const uint8_t *key) {
    if (!index->count) return nullptr;
    const auto *begin = directory(index);
    const auto *end = begin + index->count;
    const auto *row = std::lower_bound(begin, end, key,
        [](const anpm_index_entry &entry, const uint8_t *needle) {
            return std::memcmp(entry.key, needle, sizeof(entry.key)) < 0;
        });
    return row != end && std::memcmp(row->key, key, sizeof(row->key)) == 0 ? row : nullptr;
}
}

uint32_t anpm_index_abi_version() { return 1; }

int anpm_index_create(const anpm_index_entry *rows, uint32_t count,
                      const uint8_t *payload, uint32_t size, anpm_index **out) {
    if (!out) return ANPM_INDEX_INVALID;
    *out = nullptr;
    if ((count && (!rows || !payload)) || (!count && size)) return ANPM_INDEX_INVALID;
    const uint64_t directory_size = uint64_t(count) * sizeof(anpm_index_entry);
    const uint64_t allocation = sizeof(anpm_index) + directory_size + size;
    if (allocation > std::numeric_limits<size_t>::max()) return ANPM_INDEX_INVALID;

    for (uint32_t i = 0; i < count; ++i) {
        const auto &row = rows[i];
        const uint32_t end = (i + 1 == count) ? size : rows[i + 1].offset;
        if ((!i && row.offset != 0) || end <= row.offset || end > size ||
            (row.node_size_flags >> 1) > end - row.offset ||
            (i && std::memcmp(rows[i - 1].key, row.key, sizeof(row.key)) >= 0))
            return ANPM_INDEX_INVALID;
    }
    void *storage = std::malloc(static_cast<size_t>(allocation));
    if (!storage) return ANPM_INDEX_NO_MEMORY;
    auto *index = new (storage) anpm_index{count, size};
    if (count) {
        auto *dest = reinterpret_cast<uint8_t *>(index + 1);
        std::memcpy(dest, rows, directory_size);
        std::memcpy(dest + directory_size, payload, size);
    }
    *out = index;
    return ANPM_INDEX_OK;
}

void anpm_index_destroy(anpm_index *index) { std::free(index); }

int anpm_index_find(const anpm_index *index, const uint8_t *key, anpm_index_view *out) {
    if (!index || !key || !out) return 0;
    const auto *row = lookup(index, key);
    if (!row) return 0;
    const auto *end = directory(index) + index->count;
    const uint32_t next = row + 1 == end ? index->payload_bytes : (row + 1)->offset;
    *out = {reinterpret_cast<const uint8_t *>(end) + row->offset, next - row->offset,
            row->node_size_flags >> 1, row->node_size_flags & 1u};
    return 1;
}

anpm_index_stats anpm_index_measure(const anpm_index *index) {
    if (!index) return {};
    const uint64_t table = uint64_t(index->count) * sizeof(anpm_index_entry);
    return {index->count, sizeof(anpm_index), table, index->payload_bytes,
            sizeof(anpm_index) + table + index->payload_bytes,
            malloc_usable_size(const_cast<anpm_index *>(index))};
}

uint64_t anpm_index_probe(const anpm_index *index, const uint8_t *keys,
                          uint32_t count, uint32_t repeats) {
    if (!index || !keys) return 0;
    uint64_t hits = 0;
    for (uint32_t r = 0; r < repeats; ++r)
        for (uint32_t i = 0; i < count; ++i)
            hits += lookup(index, keys + size_t(i) * 32) != nullptr;
    return hits;
}
