#include "anpm/direct.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <vector>

namespace {
void expect(bool ok) { if (!ok) { std::cerr << "Direct arena invariant failed\n"; std::abort(); } }
void append_word(std::vector<uint8_t>& v,uint32_t n) {
    for (unsigned i=0;i<4;++i) v.push_back(static_cast<uint8_t>(n >> (8*i)));
}
void row(std::vector<uint8_t>& v,uint8_t key,uint32_t pos,uint32_t n) {
    v.insert(v.end(),32,key);
    append_word(v,pos); append_word(v,(n<<1)|1);
}
}
int main() {
    std::vector<uint8_t> v;
    append_word(v,2); append_word(v,14);
    row(v,1,0,4); row(v,2,6,3);
    v.insert(v.end(),{3,2,1,3,7,0,1, 3,2,0,128,6,0,3});
    v.insert(v.end(),{1,5,129,4,0,4, 1,4,129});
    void* arena=nullptr;
    expect(anpm_direct_open(v.data(),v.size(),&arena)==ANPM_OK);
    std::array<uint8_t,32> key{};
    key.fill(2);
    anpm_direct_view info{};
    uint32_t found=0;
    expect(anpm_direct_lookup(arena,v.size(),key.data(),&info,&found)==ANPM_OK && found==1);
    expect(info.row==1 && info.output==4 && info.logical_count==5 && info.arithmetic_mask==24);
    anpm_node nd{};
    expect(anpm_direct_node(arena,v.size(),0,3,&nd)==ANPM_OK && nd.op==7 && nd.lhs==1 && nd.rhs==2);
    anpm_direct_call calls[2]={{0,0},{1,0}};
    anpm_binding bindings[2]={{{200,1},{10,1},2},{{200,1},{10,1},2}};
    anpm_trace events[11]{};
    uint32_t count=0,ops=0,desc=0;
    const anpm_direct_wire wire{0,4,1,4,3};
    auto run = [&] {
        return anpm_direct_run(arena,v.size(),calls,2,&wire,1,bindings,events,11,&count,&ops,&desc);
    };
    expect(run()==ANPM_OK && count==7 && ops==3 && desc>0);
    expect(events[5].value.num==220 && events[6].value.num==20 && events[6].from_slot==0);
    bindings[1].unit=7;
    expect(run()==ANPM_OK && count==11 && ops==5 && events[10].from_slot==UINT32_MAX);
    bindings[1].base={INT64_MAX,1}; bindings[1].param={101,1};
    expect(run()==ANPM_NUMERIC_RANGE && count==0);
    anpm_direct_close(arena);
    // A qualified three-port graph must survive opening a whole sleep image.
    std::vector<uint8_t> portion;
    append_word(portion,1); append_word(portion,0);
    row(portion,1,0,7);
    portion.insert(portion.end(),{1,4,9,10,7,11,6,0,1,2,3});
    expect(anpm_direct_open(portion.data(),portion.size(),&arena)==ANPM_OK);
    key.fill(1);
    expect(anpm_direct_lookup(arena,portion.size(),key.data(),&info,&found)==ANPM_OK && found==1);
    expect(info.logical_count==5 && info.qualified && info.output==4);
    expect(anpm_direct_node(arena,portion.size(),0,3,&nd)==ANPM_OK && nd.op==11);
    expect(anpm_direct_run(arena,portion.size(),calls,1,nullptr,0,bindings,events,11,&count,&ops,&desc)==ANPM_INVALID);
    anpm_direct_close(arena);
    // A nested helper may only call an earlier helper. Reject this self-reference.
    v[88+2]=128;
    expect(anpm_direct_open(v.data(),v.size(),&arena)==ANPM_INVALID && !arena);
    v[88+2]=1; v.back()=255;
    expect(anpm_direct_open(v.data(),v.size(),&arena)==ANPM_INVALID && !arena);
}
