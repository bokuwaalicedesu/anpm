#include "anpm/arena.h"
#include "checked_ratio.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <limits>
#include <memory>
#include <mutex>
#include <new>
#include <numeric>
#include <vector>

namespace {
constexpr uint32_t max_nodes = 32;
constexpr uint32_t max_calls = 32;
constexpr uint32_t max_cells = max_nodes * max_calls;
constexpr uint32_t max_links = 1024;
constexpr uint32_t slab_capacity = 256;
constexpr uint32_t no_node = UINT32_MAX;
constexpr uint16_t no_trace = UINT16_MAX;
enum Role : uint8_t { base_role = 1, rate_role = 2, fee_role = 4 };

// Operand indices are local to a graph. Compact contiguous nodes never move
// once published; only the vector of slab owners can move on append.
struct Node {
    uint8_t op, lhs, rhs, roles, local_index;
};
static_assert(sizeof(Node) == 5);

struct Graph {
    const Node *nodes;
    uint32_t count;
    bool usd;
};

struct Storage {
    std::mutex mutex;
    std::vector<std::unique_ptr<Node[]>> slabs;
    std::vector<Graph> graphs;
    uint64_t node_count = 0;
    uint32_t tail = slab_capacity;
};

bool arithmetic(uint32_t op) { return op >= ANPM_ADD && op <= ANPM_DIV; }
uint32_t normalized_op(uint32_t op) { return op == ANPM_USD_BASE ? uint32_t(ANPM_BASE) : op; }

// Prove ordered structural identity at plan construction, including the roles
// at every leaf. Memoization bounds the comparison for graphs with fan-out.
bool same_term(Graph source, uint32_t si, Graph target, uint32_t ti,
               std::array<uint32_t, max_nodes> &seen) {
    if (seen[si] & (uint32_t(1) << ti)) return true;
    const Node &a = source.nodes[si];
    const Node &b = target.nodes[ti];
    if (normalized_op(a.op) != normalized_op(b.op)) return false;
    if (arithmetic(a.op) &&
        (!same_term(source, a.lhs, target, b.lhs, seen) ||
         !same_term(source, a.rhs, target, b.rhs, seen))) return false;
    seen[si] |= uint32_t(1) << ti;
    return true;
}

// Dendrites carry a direct immutable port pointer and a compiled index into
// the request's trace map. No request values are stored in the shared arena.
struct Sender {
    const Node *port;
    uint16_t call, cell;
};
struct Input {
    uint32_t first, count;
};
struct Call {
    Graph graph;
    uint32_t start;
};

using anpm_numeric::reduce;
using anpm_numeric::calculate;
using anpm_numeric::equal;

bool compatible(const Node &port, const anpm_binding &a, const anpm_binding &b) {
    if ((port.roles & (base_role | fee_role)) && a.unit != b.unit) return false;
    if ((port.roles & base_role) && !equal(a.base, b.base)) return false;
    return !(port.roles & (rate_role | fee_role)) || equal(a.param, b.param);
}

template<class Function>
int guarded(Function function) noexcept {
    try {
        function();
        return ANPM_OK;
    } catch (anpm_status error) {
        return error;
    } catch (const std::bad_alloc &) {
        return ANPM_ALLOCATION;
    } catch (...) {
        return ANPM_INVALID;
    }
}
}

struct anpm_arena {
    std::shared_ptr<Storage> storage = std::make_shared<Storage>();
};
struct anpm_plan {
    std::shared_ptr<Storage> owner;
    std::vector<Call> calls;
    std::vector<Input> inputs;
    std::vector<Sender> senders;
};

uint32_t anpm_arena_abi_version() { return 1; }

anpm_arena *anpm_arena_create() {
    try { return new anpm_arena; } catch (...) { return nullptr; }
}
void anpm_arena_destroy(anpm_arena *arena) { delete arena; }
void anpm_plan_destroy(anpm_plan *plan) { delete plan; }

int anpm_arena_add(anpm_arena *arena, const anpm_node *input, uint32_t count, uint32_t *handle) {
    if (!handle) return ANPM_INVALID;
    *handle = no_node;
    if (!arena || !input || !count || count > max_nodes) return ANPM_INVALID;
    return guarded([&] {
        std::array<Node, max_nodes> packed;
        std::array<uint32_t, max_nodes> dependencies{};
        bool usd = false, generic = false, fee = false;
        for (uint32_t i = 0; i < count; ++i) {
            const auto &node = input[i];
            if (node.op > ANPM_USD_BASE) throw ANPM_INVALID;
            uint8_t roles = 0;
            uint8_t lhs = 0, rhs = 0;
            if (arithmetic(node.op)) {
                if (node.lhs >= i || node.rhs >= i) throw ANPM_INVALID;
                lhs = static_cast<uint8_t>(node.lhs);
                rhs = static_cast<uint8_t>(node.rhs);
                roles = packed[lhs].roles | packed[rhs].roles;
                dependencies[i] = dependencies[lhs] | dependencies[rhs];
            } else if (node.op == ANPM_BASE || node.op == ANPM_USD_BASE) {
                usd |= node.op == ANPM_USD_BASE;
                generic |= node.op == ANPM_BASE;
                roles = base_role;
            } else if (node.op == ANPM_FEE) {
                fee = true;
                roles = fee_role;
            } else if (node.op == ANPM_RATE) {
                roles = rate_role;
            }
            dependencies[i] |= uint32_t(1) << i;
            packed[i] = Node{static_cast<uint8_t>(node.op), lhs, rhs, roles, static_cast<uint8_t>(i)};
        }
        const uint32_t all = UINT32_MAX >> (max_nodes - count);
        if (dependencies[count-1] != all || (usd && generic) || (fee && !usd)) throw ANPM_INVALID;
        Storage &pool = *arena->storage;
        std::lock_guard guard(pool.mutex);
        if (pool.graphs.size() >= no_node) throw ANPM_INVALID;
        if (slab_capacity - pool.tail < count) {
            pool.slabs.push_back(std::make_unique<Node[]>(slab_capacity));
            pool.tail = 0;
        }
        Node *start = pool.slabs.back().get() + pool.tail;
        pool.graphs.push_back(Graph{start, count, usd});
        std::copy_n(packed.begin(), count, start);
        pool.tail += count;
        pool.node_count += count;
        *handle = static_cast<uint32_t>(pool.graphs.size()-1);
    });
}

int anpm_plan_create(anpm_arena *arena, const uint32_t *handles, uint32_t count,
                     const anpm_link *links, uint32_t link_count, anpm_plan **out) {
    if (!out) return ANPM_INVALID;
    *out = nullptr;
    if (!arena || !handles || !count || count > max_calls ||
        link_count > max_links || (link_count && !links)) return ANPM_INVALID;
    return guarded([&] {
        auto plan = std::make_unique<anpm_plan>();
        plan->owner = arena->storage;
        Storage &pool = *plan->owner;
        std::lock_guard guard(pool.mutex);
        uint32_t cells = 0;
        plan->calls.reserve(count);
        for (uint32_t i = 0; i < count; ++i) {
            if (handles[i] >= pool.graphs.size()) throw ANPM_INVALID;
            Graph graph = pool.graphs[handles[i]];
            plan->calls.push_back({graph, cells});
            cells += graph.count;
        }
        plan->inputs.resize(cells);
        // Bucket by receiving cell during preparation. At execution one bound
        // range supplies all live predecessor candidates for a site.
        std::vector<std::vector<Sender>> buckets(cells);
        for (uint32_t k = 0; k < link_count; ++k) {
            const auto &link = links[k];
            if (link.source_handle == link.target_handle ||
                link.source_handle >= pool.graphs.size() || link.target_handle >= pool.graphs.size()) throw ANPM_INVALID;
            Graph source = pool.graphs[link.source_handle], target = pool.graphs[link.target_handle];
            if (link.source_node >= source.count || link.target_node >= target.count) throw ANPM_INVALID;
            const Node *port = source.nodes + link.source_node;
            std::array<uint32_t, max_nodes> seen{};
            if (!arithmetic(port->op) || !port->roles ||
                (source.usd && !target.usd && (port->roles & base_role)) ||
                !same_term(source, link.source_node, target, link.target_node, seen)) throw ANPM_INVALID;
            for (uint32_t t = 0; t < count; ++t) {
                if (handles[t] != link.target_handle) continue;
                auto &bucket = buckets[plan->calls[t].start + link.target_node];
                for (uint32_t s = t; s-- > 0;) {
                    if (handles[s] != link.source_handle) continue;
                    // Repeating an identical supplied link cannot duplicate a transfer.
                    if (std::any_of(bucket.begin(), bucket.end(), [&](const Sender &e) {
                        return e.call == s && e.port == port;
                    })) continue;
                    auto cell = plan->calls[s].start + link.source_node;
                    bucket.push_back({port, static_cast<uint16_t>(s), static_cast<uint16_t>(cell)});
                }
            }
        }
        for (uint32_t i = 0; i < cells; ++i) {
            auto &bucket = buckets[i];
            plan->inputs[i] = {static_cast<uint32_t>(plan->senders.size()), static_cast<uint32_t>(bucket.size())};
            plan->senders.insert(plan->senders.end(), bucket.begin(), bucket.end());
        }
        *out = plan.release();
    });
}

namespace {
struct Execution {
    const anpm_plan &plan;
    anpm_trace *events;
    std::array<uint16_t, max_cells> visited;
    std::array<anpm_binding, max_calls> bindings;
    uint32_t count = 0, operations = 0;

    Execution(const anpm_plan &p, anpm_trace *e) : plan(p), events(e) {
        std::fill_n(visited.begin(), plan.inputs.size(), no_trace);
    }

    anpm_ratio visit(uint32_t slot, uint32_t i) {
        const Call &call = plan.calls[slot];
        uint32_t cell = call.start + i;
        if (visited[cell] != no_trace) return events[visited[cell]].value;
        const Node &node = call.graph.nodes[i];
        Input input = plan.inputs[cell];
        for (uint32_t j = 0; j < input.count; ++j) {
            const Sender &sender = plan.senders[input.first + j];
            if (visited[sender.cell] == no_trace ||
                !compatible(*sender.port, bindings[sender.call], bindings[slot])) continue;
            anpm_ratio value = events[visited[sender.cell]].value;
            visited[cell] = static_cast<uint16_t>(count);
            events[count++] = {value, slot, i, sender.call, sender.port->local_index};
            return value;
        }
        anpm_ratio value;
        if (arithmetic(node.op)) {
            // Preserve the observable left-to-right dependency traversal.
            anpm_ratio left = visit(slot, node.lhs);
            anpm_ratio right = visit(slot, node.rhs);
            value = calculate(node.op, left, right);
            ++operations;
        } else {
            switch (node.op) {
                case ANPM_BASE:
                case ANPM_USD_BASE: value = bindings[slot].base; break;
                case ANPM_FEE:
                case ANPM_RATE: value = bindings[slot].param; break;
                case ANPM_ONE: value = {1,1}; break;
                default: value = {100,1}; break;
            }
        }
        visited[cell] = static_cast<uint16_t>(count);
        events[count++] = {value, slot, i, no_node, no_node};
        return value;
    }
};
}

int anpm_plan_run(const anpm_plan *plan, const anpm_binding *bindings, anpm_trace *events,
                  uint32_t capacity, uint32_t *count, uint32_t *operations) {
    if (!count || !operations) return ANPM_INVALID;
    *count = 0;
    *operations = 0;
    if (!plan || !bindings || !events) return ANPM_INVALID;
    if (capacity < plan->inputs.size()) return ANPM_TRACE_CAPACITY;
    return guarded([&] {
        Execution run(*plan, events);
        for (uint32_t s = 0; s < plan->calls.size(); ++s) {
            const anpm_binding &b = bindings[s];
            if (!b.unit || (plan->calls[s].graph.usd && b.unit != 1) ||
                b.base.den <= 0 || b.param.den <= 0) throw ANPM_INVALID;
            run.bindings[s] = {reduce(b.base.num, b.base.den), reduce(b.param.num, b.param.den), b.unit};
            run.visit(s, plan->calls[s].graph.count-1);
        }
        *count = run.count;
        *operations = run.operations;
    });
}

int anpm_arena_stats(const anpm_arena *arena, anpm_stats *out) {
    if (!arena || !out) return ANPM_INVALID;
    return guarded([&] {
        Storage &s = *arena->storage;
        std::lock_guard guard(s.mutex);
        uint64_t fixed = sizeof(Storage) + sizeof(anpm_arena);
        *out = {s.node_count, 0,
                fixed + s.graphs.size()*sizeof(Graph) + s.slabs.size()*sizeof(void*) + s.node_count*sizeof(Node),
                fixed + s.graphs.capacity()*sizeof(Graph) + s.slabs.capacity()*sizeof(void*) +
                     s.slabs.size()*slab_capacity*sizeof(Node)};
    });
}

int anpm_plan_stats(const anpm_plan *p, anpm_stats *out) {
    if (!p || !out) return ANPM_INVALID;
    *out = {p->inputs.size(), p->senders.size(),
            sizeof(*p) + p->inputs.size()*sizeof(Input) + p->calls.size()*sizeof(Call) + p->senders.size()*sizeof(Sender),
            sizeof(*p) + p->inputs.capacity()*sizeof(Input) + p->calls.capacity()*sizeof(Call) +
                         p->senders.capacity()*sizeof(Sender)};
    return ANPM_OK;
}

int anpm_clock_runs(const anpm_plan *p, const anpm_binding *bindings, uint32_t repeats, uint64_t *elapsed) {
    if (!p || !bindings || !elapsed || !repeats) return ANPM_INVALID;
    std::array<anpm_trace, max_cells> events;
    auto start = std::chrono::steady_clock::now();
    for (uint32_t i = 0; i < repeats; ++i) {
        uint32_t count, ops;
        int status = anpm_plan_run(p, bindings, events.data(), max_cells, &count, &ops);
        if (status) return status;
        std::atomic_signal_fence(std::memory_order_seq_cst);
    }
    *elapsed = static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now()-start).count());
    return ANPM_OK;
}
