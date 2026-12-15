#ifndef ANPM_ARENA_H
#define ANPM_ARENA_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct anpm_arena anpm_arena;
typedef struct anpm_plan anpm_plan;

enum anpm_opcode {
    ANPM_BASE, ANPM_RATE, ANPM_FEE, ANPM_ONE, ANPM_HUNDRED,
    ANPM_ADD, ANPM_SUB, ANPM_MUL, ANPM_DIV, ANPM_USD_BASE
};

enum anpm_status {
    ANPM_OK, ANPM_INVALID, ANPM_NUMERIC_RANGE, ANPM_ALLOCATION, ANPM_TRACE_CAPACITY
};

typedef struct { uint32_t op, lhs, rhs; } anpm_node;
typedef struct { uint32_t source_handle, source_node, target_handle, target_node; } anpm_link;
typedef struct { int64_t num, den; } anpm_ratio;
typedef struct { anpm_ratio base, param; uint32_t unit; } anpm_binding;
typedef struct { anpm_ratio value; uint32_t slot, node, from_slot, from_node; } anpm_trace;
typedef struct { uint64_t nodes, links, used_bytes, reserved_bytes; } anpm_stats;

uint32_t anpm_arena_abi_version(void);
anpm_arena *anpm_arena_create(void);
void anpm_arena_destroy(anpm_arena *arena);
/* Append an immutable DAG in dependency order. Its final node is the output.
 * The 0-based handle is meaningful within this arena. Counts are in [1,32].
 * USD_BASE restricts an entire graph to unit 1. FEE requires USD_BASE.
 * Caller validates teacher qualification and resolves persisted contract IDs. */
int anpm_arena_add(anpm_arena *arena, const anpm_node *nodes, uint32_t count, uint32_t *handle);
/* Handles are in execution order. Repeated graph handles are supported.
 * A plan retains the arena's slabs, including if the arena handle is closed.
 * Plans are immutable. Separate requests may run concurrently. */
int anpm_plan_create(anpm_arena *arena, const uint32_t *handles, uint32_t count,
                     const anpm_link *links, uint32_t link_count, anpm_plan **out);
void anpm_plan_destroy(anpm_plan *plan);
/* Supply one binding per scheduled slot, with a positive denominator and a
 * nonzero unit. Unit 1 means USD and other equal IDs denote identical units.
 * Reserve one event per possible graph node. On failure discard the trace.
 * UINT32_MAX in from_slot/from_node denotes a local computation. */
int anpm_plan_run(const anpm_plan *plan, const anpm_binding *bindings, anpm_trace *events,
                  uint32_t capacity, uint32_t *count, uint32_t *operations);
/* Byte counts include owned node/metadata storage and exclude allocator
 * overhead, shared ownership blocks and temporary request scratch.
 * Arena counts are append-only. Plan links count compiled sender references. */
int anpm_arena_stats(const anpm_arena *arena, anpm_stats *out);
int anpm_plan_stats(const anpm_plan *plan, anpm_stats *out);
/* Benchmark identical independent requests. Includes trace creation and
 * operand checks, excludes building the plan and crossing the FFI per run. */
int anpm_clock_runs(const anpm_plan *plan, const anpm_binding *bindings,
                    uint32_t repeats, uint64_t *nanoseconds);
#ifdef __cplusplus
}
#endif
#endif
