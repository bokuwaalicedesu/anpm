#ifndef ANPM_DIRECT_H
#define ANPM_DIRECT_H
#include "anpm/arena.h"
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
/* The whole unmodified sleep image occupies one allocation. All views and
   ordinal handles are immutable and tied to the owner. No request writes to it. */
typedef struct { uint32_t row, qualified, logical_count, output, node_bytes, edge_bytes, arithmetic_mask; const uint8_t *data; } anpm_direct_view;
typedef struct { uint32_t row, kind; } anpm_direct_call; /* quantity=0, discount=1, fee=2 */
typedef struct { uint32_t source, source_node, target, target_node, roles; } anpm_direct_wire;
int anpm_direct_open(const uint8_t *, size_t, void **);
void anpm_direct_close(void *);
size_t anpm_direct_capacity(const void *);
size_t anpm_direct_scratch(void);
int anpm_direct_lookup(const void *, size_t, const uint8_t key[32], anpm_direct_view *, uint32_t *found);
int anpm_direct_node(const void *, size_t, uint32_t row, uint32_t ordinal, anpm_node *);
int anpm_direct_run(const void *, size_t, const anpm_direct_call *, uint32_t calls,
                    const anpm_direct_wire *, uint32_t wires, const anpm_binding *,
                    anpm_trace *, uint32_t capacity, uint32_t *count, uint32_t *operations, uint32_t *helper_descents);
int anpm_direct_clock(const void *, size_t, const anpm_direct_call *, uint32_t calls,
                      const anpm_direct_wire *, uint32_t wires, const anpm_binding *, anpm_trace *, uint32_t capacity,
                      uint32_t repetitions, uint64_t *elapsed_ns);
#ifdef __cplusplus
}
#endif
#endif
