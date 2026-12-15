#ifndef ANPM_PACKED_INDEX_H
#define ANPM_PACKED_INDEX_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct anpm_index anpm_index;
typedef struct {
    uint8_t key[32];
    uint32_t offset;
    /* High 31 bits: bytes of graph header + opcodes (zero for a legacy program).
       Low bit: numerical qualification derived from the verified receipt. */
    uint32_t node_size_flags;
} anpm_index_entry;

typedef struct {
    const uint8_t *payload;
    uint32_t size, node_size, qualified;
} anpm_index_view;

typedef struct {
    uint64_t count, header_bytes, directory_bytes, payload_bytes, requested_bytes, usable_bytes;
} anpm_index_stats;

enum anpm_index_status { ANPM_INDEX_OK, ANPM_INDEX_INVALID, ANPM_INDEX_NO_MEMORY };
uint32_t anpm_index_abi_version(void);
/* The caller supplies validated execution bytes, contiguous offsets and strictly
   increasing full keys. The index takes a private copy on success. */
int anpm_index_create(const anpm_index_entry *entries, uint32_t count,
                      const uint8_t *payload, uint32_t size, anpm_index **out);
void anpm_index_destroy(anpm_index *index);
/* Concurrent reads are allowed. A returned view is valid until index destruction.
   The caller synchronizes destruction with its last outstanding read. */
int anpm_index_find(const anpm_index *index, const uint8_t key[32], anpm_index_view *out);
anpm_index_stats anpm_index_measure(const anpm_index *index);
/* Count hits for count consecutive 32-byte keys, in order, repeated in native code. */
uint64_t anpm_index_probe(const anpm_index *index, const uint8_t *keys,
                          uint32_t count, uint32_t repeats);

#ifdef __cplusplus
}
#endif
#endif
