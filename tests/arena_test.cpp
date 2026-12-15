#include "anpm/arena.h"

#include <array>
#include <atomic>
#include <climits>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <thread>
#include <vector>

namespace {
void check(bool condition, const char *message) {
    if (!condition) {
        std::cerr << message << '\n';
        std::exit(1);
    }
}
using Arena = std::unique_ptr<anpm_arena, decltype(&anpm_arena_destroy)>;
using Plan = std::unique_ptr<anpm_plan, decltype(&anpm_plan_destroy)>;
using Nodes = std::vector<anpm_node>;

const Nodes change = {{ANPM_BASE},{ANPM_RATE},{ANPM_HUNDRED},{ANPM_DIV,1,2},{ANPM_MUL,0,3}};
Nodes increased() {
    auto nodes=change;
    nodes.push_back({ANPM_ADD,0,4});
    return nodes;
}
uint32_t add(anpm_arena *arena, const Nodes &nodes) {
    uint32_t handle = UINT32_MAX;
    check(anpm_arena_add(arena,nodes.data(),nodes.size(),&handle)==ANPM_OK,"add failed");
    return handle;
}
Plan plan(anpm_arena *arena, std::vector<uint32_t> handles, std::vector<anpm_link> links={}) {
    anpm_plan *result = nullptr;
    check(anpm_plan_create(arena,handles.data(),handles.size(),links.data(),links.size(),&result)==ANPM_OK,"plan failed");
    return Plan(result,anpm_plan_destroy);
}
struct Result {
    std::array<anpm_trace,32*32> events;
    uint32_t count=0, ops=0;
    anpm_trace last() const { return events[count-1]; }
};
void run(const anpm_plan *plan, const std::vector<anpm_binding> &bindings, Result &r) {
    check(anpm_plan_run(plan,bindings.data(),r.events.data(),r.events.size(),&r.count,&r.ops)==ANPM_OK,"run failed");
}
anpm_binding bind(int64_t base,int64_t rate,uint32_t unit) { return {{base,1},{rate,1},unit}; }

void interleaved_growth() {
    Arena arena(anpm_arena_create(),anpm_arena_destroy);
    uint32_t up=add(arena.get(),increased()),loss=add(arena.get(),change);
    auto linked=plan(arena.get(),{up,loss},{{up,4,loss,4}});
    auto separate=plan(arena.get(),{up,loss});
    std::vector<anpm_binding> bindings={bind(87,0,2),bind(87,0,2)};
    bindings[0].param={25,2};
    bindings[1].param={50,4};
    Result r;
    run(linked.get(),bindings,r);
    check(r.ops==3 && r.count==7 && r.last().from_slot==0 && r.last().from_node==4,"full transfer");
    check(r.last().value.num==87 && r.last().value.den==8,"exact reduced fraction");
    run(separate.get(),bindings,r);
    check(r.ops==5 && r.count==11 && r.last().value.num==87,"independent");
    bindings[1].unit=3;
    run(linked.get(),bindings,r);
    check(r.ops==5 && r.last().from_slot==UINT32_MAX,"unit guard");
    bindings[1]=bind(100,10,2);
    run(linked.get(),bindings,r);
    check(r.ops==5 && r.last().value.num==10,"different operands");

    // These reads overlap compaction-free append and cross multiple slab boundaries.
    std::atomic<bool> start=false;
    auto worker=[&](int64_t value) {
        while (!start.load()) std::this_thread::yield();
        Result local;
        for (int i=0;i<300;++i) {
            const auto b=bind(value+i,25,2);
            run(linked.get(),{b,b},local);
            check(local.ops==3 && local.last().from_node==4,"concurrent transfer");
            check(local.last().value.num*4==(value+i)*local.last().value.den,"request state isolation");
        }
    };
    std::thread a(worker,37),b(worker,97);
    start=true;
    for (int i=0;i<190;++i) add(arena.get(),change);
    a.join();
    b.join();
    anpm_stats stats;
    check(anpm_arena_stats(arena.get(),&stats)==ANPM_OK && stats.nodes==961 &&
          stats.reserved_bytes>=stats.used_bytes,"arena stats after growth");
    check(anpm_plan_stats(linked.get(),&stats)==ANPM_OK && stats.nodes==11 && stats.links==1,"plan stats");
    arena.reset();
    run(linked.get(),{bind(52,50,2),bind(52,50,2)},r);
    check(r.last().value.num==26 && r.ops==3,"plan retains arena storage");
}

void matching() {
    Arena arena(anpm_arena_create(),anpm_arena_destroy);
    const uint32_t up=add(arena.get(),increased()),amount=add(arena.get(),change);
    auto usd_nodes=change;
    usd_nodes[0].op=ANPM_USD_BASE;
    const uint32_t usd=add(arena.get(),usd_nodes);
    // A ratio depends only on rate. A unit change and unrelated base change are safe.
    auto ratio=plan(arena.get(),{usd,up},{{usd,3,up,3}});
    Result r;
    run(ratio.get(),{bind(80,25,1),bind(40,25,2)},r);
    check(r.ops==4 && r.last().value.num==50,"ratio reused across units");
    bool found=false;
    for (uint32_t i=0;i<r.count;++i)
        found |= r.events[i].slot==1 && r.events[i].from_node==3;
    check(found,"ratio transfer event");
    auto repeat=plan(arena.get(),{up,up,amount},{{up,4,amount,4}});
    run(repeat.get(),{bind(40,10,2),bind(40,20,2),bind(40,10,2)},r);
    check(r.last().from_slot==0 && r.last().value.num==4,"uses earlier matching execution");
    run(repeat.get(),{bind(40,10,2),bind(40,20,2),bind(20,20,2)},r);
    check(r.last().from_slot==UINT32_MAX && r.last().value.num==4,"equal output is insufficient");
    auto reverse=plan(arena.get(),{amount,up},{{up,4,amount,4}});
    run(reverse.get(),{bind(80,10,2),bind(80,10,2)},r);
    check(r.ops==5,"later producer cannot supply earlier consumer");
    anpm_plan *bad=nullptr;
    auto invalid=[&](anpm_link link) {
        uint32_t handles[]={link.source_handle,link.target_handle};
        check(anpm_plan_create(arena.get(),handles,2,&link,1,&bad)==ANPM_INVALID && !bad,"invalid link accepted");
    };
    invalid({usd,4,up,4}); // narrowed USD result cannot supply generic quantity
    invalid({up,4,amount,3});
    invalid({up,4,amount,99});
    Nodes swapped=change;
    swapped[4]={ANPM_MUL,3,0};
    invalid({up,4,add(arena.get(),swapped),4}); // preserve ordered identity, even for multiply
    uint32_t fee=add(arena.get(),{{ANPM_USD_BASE},{ANPM_FEE},{ANPM_HUNDRED},{ANPM_DIV,1,2},{ANPM_MUL,0,3}});
    invalid({up,3,fee,3});
    anpm_binding wrong[]={bind(40,25,3),bind(40,25,2)};
    check(anpm_plan_run(ratio.get(),wrong,r.events.data(),100,&r.count,&r.ops)==ANPM_INVALID,"USD source requires unit 1");
}

void checked_limits() {
    Arena arena(anpm_arena_create(),anpm_arena_destroy);
    uint32_t id;
    const anpm_node unreachable[]={{ANPM_BASE},{ANPM_RATE}};
    check(anpm_arena_add(arena.get(),unreachable,2,&id)==ANPM_INVALID && id==UINT32_MAX,"unreachable rejected");
    auto sum=plan(arena.get(),{add(arena.get(),{{ANPM_BASE},{ANPM_RATE},{ANPM_ADD,0,1}})});
    auto multiply=plan(arena.get(),{add(arena.get(),{{ANPM_BASE},{ANPM_RATE},{ANPM_MUL,0,1}})});
    auto divide=plan(arena.get(),{add(arena.get(),{{ANPM_BASE},{ANPM_RATE},{ANPM_DIV,0,1}})});
    Result r;
    auto b=bind(INT64_MAX,2,1);
    auto status=[&](const Plan &p) {
        return anpm_plan_run(p.get(),&b,r.events.data(),r.events.size(),&r.count,&r.ops);
    };
    check(status(sum)==ANPM_NUMERIC_RANGE && !r.count && !r.ops,"overflow signals fallback");
    b={{INT64_MAX,INT64_MAX-1},{INT64_MAX-1,INT64_MAX},2};
    check(status(multiply)==ANPM_OK && r.last().value.num==1 && r.last().value.den==1,"wide intermediates reduced");
    b=bind(INT64_MIN,1,2);
    check(status(multiply)==ANPM_OK && r.last().value.num==INT64_MIN,"minimum signed value");
    b=bind(INT64_MIN,-1,2);
    check(status(divide)==ANPM_NUMERIC_RANGE,"negating extreme value");
    b=bind(1,0,2);
    check(status(divide)==ANPM_NUMERIC_RANGE,"zero denominator result");
    b.base.den=0;
    check(status(sum)==ANPM_INVALID,"malformed binding");
    b=bind(1,2,2);
    check(anpm_plan_run(sum.get(),&b,r.events.data(),2,&r.count,&r.ops)==ANPM_TRACE_CAPACITY,"trace capacity");
    uint64_t nanoseconds=0;
    check(anpm_clock_runs(sum.get(),&b,1000,&nanoseconds)==ANPM_OK && nanoseconds>0,"batch benchmark");
}
}
int main() {
    check(anpm_arena_abi_version()==1,"ABI version");
    interleaved_growth();
    matching();
    checked_limits();
}
