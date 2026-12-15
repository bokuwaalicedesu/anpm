#include "anpm/direct.h"
#include "checked_ratio.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <malloc.h>
#include <span>

namespace {
using Byte = uint8_t;
using Bytes = std::span<const Byte>;
constexpr uint32_t max_nodes = 32, max_calls = 32, max_helpers = 3, max_wires = 1024;
constexpr uint32_t local = UINT32_MAX;
constexpr uint16_t unvisited = UINT16_MAX;
uint32_t word(const Byte* p) {
    return p[0] | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24;
}
void require(bool ok) { if (!ok) throw ANPM_INVALID; }

struct Body {
    Bytes ops, operands;
    uint32_t logical = 0, arithmetic_mask = 0;
    bool needs_quantity_bindings = false;
};
struct Entry {
    Bytes nodes, edges;
    bool qualified;
    bool direct() const { return qualified && nodes.size() > 2 && nodes.size() <= max_nodes + 2
                              && nodes[0] == 1 && nodes[1] < max_nodes; }
};

struct Image {
    Bytes directory, payload;
    std::array<Body,max_helpers> helpers{};
    unsigned helper_count = 0;
    Image(const void* raw, size_t size) {
        require(raw && size >= 8 && size <= UINT32_MAX);
        const auto *p = static_cast<const Byte*>(raw);
        const size_t rows = word(p), bank_bytes = word(p+4);
        require(rows <= (size-8)/40 && bank_bytes <= size-8-rows*40);
        directory = {p+8,rows*40};
        Bytes bank = {p+8+rows*40,bank_bytes};
        payload = {bank.data()+bank.size(),size-8-rows*40-bank.size()};
        while (!bank.empty()) {
            require(helper_count < max_helpers && bank.size() >= 2);
            auto n=bank[0], e=bank[1];
            require(n && size_t(2+n+e)<=bank.size());
            Body helper{bank.subspan(2,n),bank.subspan(2+n,e)};
            inspect(helper);
            helpers[helper_count++] = helper;
            bank=bank.subspan(2+n+e);
        }
    }
    // Validate operand references against local logical ordinals while counting
    // shared bodies. The image never stores a flattened caller instruction array.
    void inspect(Body& body) const {
        unsigned count=0;
        size_t index=0;
        for (auto op:body.ops) {
            if (op >= 128) {
                const unsigned id=op & 63;
                require(id < helper_count);
                require(count < max_nodes);
                body.arithmetic_mask |= helpers[id].arithmetic_mask << count;
                body.needs_quantity_bindings |= helpers[id].needs_quantity_bindings;
                count+=helpers[id].logical;
            } else {
                // Packed ports 9–11 represent whole, measure per unit and share.
                require(op <= 11);
                body.needs_quantity_bindings |= op >= 9;
                if (op>=4 && op<=7) {
                    require(count < max_nodes);
                    body.arithmetic_mask |= uint32_t(1) << count;
                    require(index+2<=body.operands.size() && body.operands[index]<count && body.operands[index+1]<count);
                    index+=2;
                }
                ++count;
            }
            require(count<=max_nodes);
        }
        require(count && index==body.operands.size());
        body.logical = count;
    }
    Entry entry(unsigned row) const {
        require(row<count());
        const auto* p=directory.data()+size_t(row)*40;
        const size_t start=word(p+32), flags=word(p+36), n=flags>>1;
        size_t end=(row+1==count()) ? payload.size() : word(p+72);
        require(start<end && end<=payload.size() && n<=end-start);
        return {payload.subspan(start,n),payload.subspan(start+n,end-start-n),bool(flags&1)};
    }
    unsigned count() const { return static_cast<unsigned>(directory.size()/40); }
    unsigned find(const uint8_t key[32]) const {
        size_t lo=0,hi=count();
        while (lo<hi) {
            size_t mid=lo+(hi-lo)/2;
            if (std::memcmp(directory.data()+mid*40,key,32)<0) lo=mid+1;
            else hi=mid;
        }
        return lo<count() && std::memcmp(directory.data()+lo*40,key,32)==0 ? static_cast<unsigned>(lo) : count();
    }
    Body root(Entry row) const {
        require(row.direct());
        Body body{row.nodes.subspan(2),row.edges};
        inspect(body);
        require(row.nodes[1]+1u==body.logical);
        return body;
    }
    // Resolve a single logical node directly inside the shared bank. Operands in
    // a helper are relative to the invoking site's logical base. Following a
    // nested handle changes that base without copying code or allocating a plan.
    anpm_node node(Body body, unsigned wanted, unsigned base, bool param, uint32_t& descents) const {
        unsigned at=base, edge=0;
        for (auto op:body.ops) {
            if (op>=128) {
                const auto& child=helpers[op & 63];
                if (wanted < at+child.logical) {
                    ++descents;
                    return node(child,wanted,at,param || (op & 64),descents);
                }
                at+=child.logical;
            } else {
                bool binary=op>=4 && op<=7;
                if (wanted==at) {
                    return {param && op==1 ? 8u : unsigned(op),
                            binary ? base+body.operands[edge] : local,
                            binary ? base+body.operands[edge+1] : local};
                }
                if (binary) edge+=2;
                ++at;
            }
        }
        throw ANPM_INVALID;
    }
};

template<class F> int checked(F fn) {
    try { fn(); return ANPM_OK; }
    catch (anpm_status e) { return e; }
    catch (...) { return ANPM_INVALID; }
}

struct Slot {
    Body body;
    anpm_binding input;
    std::array<uint16_t,max_nodes> visited;
    uint32_t kind;
};
struct Execution {
    const Image& image;
    std::span<const anpm_direct_wire> wires;
    std::span<anpm_trace> events;
    std::array<Slot,max_calls> slots;
    uint32_t count=0, operations=0, helper_descents=0;

    anpm_ratio visit(unsigned s,unsigned i) {
        Slot& slot=slots[s];
        if (slot.visited[i]!=unvisited) return events[slot.visited[i]].value;
        unsigned from=local, port=local;
        anpm_ratio value{};
        for (const auto& w:wires) {
            if (w.target!=s || w.target_node!=i) continue;
            const auto& src=slots[w.source];
            auto v=src.visited[w.source_node];
            if (v==unvisited || ((w.roles&5) && src.input.unit!=slot.input.unit)
                || ((w.roles&1) && !anpm_numeric::equal(src.input.base,slot.input.base))
                || ((w.roles&6) && !anpm_numeric::equal(src.input.param,slot.input.param))) continue;
            value=events[v].value;
            from=w.source; port=w.source_node;
            break;
        }
        if (from==local) {
            auto nd=image.node(slot.body,i,0,false,helper_descents);
            switch (nd.op) {
            case 0: value=slot.input.base; break;
            case 1: require(slot.kind==0); value=slot.input.param; break;
            case 8: require(slot.kind!=0); value=slot.input.param; break;
            case 2: value={1,1}; break;
            case 3: value={100,1}; break;
            default: {
                auto left=visit(s,nd.lhs);
                auto right=visit(s,nd.rhs);
                value=anpm_numeric::calculate(static_cast<uint8_t>(nd.op+1),left,right);
                ++operations;
                break;
            }}
        }
        slot.visited[i]=static_cast<uint16_t>(count);
        events[count++]={value,s,i,from,port};
        return value;
    }
};
}

int anpm_direct_open(const uint8_t *data,size_t size,void **out) {
    if (!out) return ANPM_INVALID;
    *out=nullptr;
    return checked([&] {
        Image im(data,size);
        require(im.count() || im.payload.empty());
        for (unsigned row=0;row<im.count();++row) {
            const auto* key=im.directory.data()+row*40;
            require(row ? std::memcmp(key-40,key,32)<0 : word(key+32)==0);
            auto e=im.entry(row);
            if (e.direct()) (void)im.root(e);
        }
        void* block=std::malloc(size);
        if (!block) throw ANPM_ALLOCATION;
        std::memcpy(block,data,size);
        *out=block;
    });
}
void anpm_direct_close(void* p) { std::free(p); }
size_t anpm_direct_capacity(const void* p) { return p ? malloc_usable_size(const_cast<void*>(p)) : 0; }
size_t anpm_direct_scratch() { return sizeof(Image)+sizeof(Execution); }

int anpm_direct_lookup(const void *raw,size_t size,const uint8_t *key,anpm_direct_view* out,uint32_t* found) {
    return checked([&] {
        require(key && out && found);
        *found=0;
        Image im(raw,size);
        unsigned index=im.find(key);
        if (index==im.count()) return;
        auto e=im.entry(index);
        unsigned n=0, output=0, mask=0;
        if (e.direct()) {
            auto body=im.root(e);
            n=body.logical; mask=body.arithmetic_mask; output=e.nodes[1];
        }
        *out={index,e.qualified,n,output,uint32_t(e.nodes.size()),uint32_t(e.edges.size()),mask,e.nodes.data()};
        *found=1;
    });
}
int anpm_direct_node(const void *raw,size_t size,uint32_t row,uint32_t ord,anpm_node* out) {
    return checked([&] {
        require(out);
        Image im(raw,size);
        auto b=im.root(im.entry(row));
        require(ord<b.logical);
        unsigned traversals=0;
        *out=im.node(b,ord,0,false,traversals);
    });
}
int anpm_direct_run(const void *raw,size_t size,const anpm_direct_call* calls,uint32_t n,
        const anpm_direct_wire* wires,uint32_t nw,const anpm_binding* inputs,anpm_trace* events,uint32_t cap,
        uint32_t* count,uint32_t* ops,uint32_t* descents) {
    return checked([&] {
        require(n && n<=max_calls && nw<=max_wires && calls && (!nw || wires) && inputs && events && count && ops && descents);
        *count=*ops=*descents=0;
        Image im(raw,size);
        Execution run{im,{wires,nw},{events,cap},{}};
        unsigned needed=0;
        for (unsigned s=0;s<n;++s) {
            auto& slot=run.slots[s];
            slot.body=im.root(im.entry(calls[s].row));
            // This ABI supplies only base and parameter. The generic quantity
            // reader executes the three-port graph after logical-node lookup.
            require(!slot.body.needs_quantity_bindings);
            const auto& in=inputs[s];
            slot.kind=calls[s].kind;
            require(slot.kind<=2 && in.unit && (!slot.kind || in.unit==1) && in.base.den>0 && in.param.den>0);
            slot.input={anpm_numeric::reduce(in.base.num,in.base.den),anpm_numeric::reduce(in.param.num,in.param.den),in.unit};
            slot.visited.fill(unvisited);
            needed+=slot.body.logical;
        }
        if (cap<needed) throw ANPM_TRACE_CAPACITY;
        // The Python binder verifies structural signatures and active certificates
        // at prepare time. Slots are request-local, in execution order.
        for (auto& w:run.wires)
            require(w.source<w.target && w.target<n && w.source_node<run.slots[w.source].body.logical
                && w.target_node<run.slots[w.target].body.logical && w.roles && w.roles<=7);
        for (unsigned s=0;s<n;++s) run.visit(s,run.slots[s].body.logical-1);
        *count=run.count; *ops=run.operations; *descents=run.helper_descents;
    });
}
int anpm_direct_clock(const void* raw,size_t size,const anpm_direct_call* calls,uint32_t n,
                      const anpm_direct_wire* wires,uint32_t nw,const anpm_binding* inputs,anpm_trace* events,
                      uint32_t cap,uint32_t reps,uint64_t* elapsed) {
    if (!reps || !elapsed) return ANPM_INVALID;
    auto start=std::chrono::steady_clock::now();
    for (uint32_t i=0;i<reps;++i) {
        uint32_t used,ops,desc;
        if (auto rc=anpm_direct_run(raw,size,calls,n,wires,nw,inputs,events,cap,&used,&ops,&desc)) return rc;
    }
    *elapsed=static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now()-start).count());
    return ANPM_OK;
}
