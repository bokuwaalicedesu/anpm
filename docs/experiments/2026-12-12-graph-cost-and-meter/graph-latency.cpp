#include "anpm/direct.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

using Key = std::array<uint8_t, 32>;
using Clock = std::chrono::steady_clock;
enum class Phase { complete, lookup, execute };
constexpr unsigned slots = 2;
constexpr unsigned case_count = 4;

void require(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

struct Image {
    std::unique_ptr<void, decltype(&anpm_direct_close)> data{nullptr, anpm_direct_close};
    size_t size;

    explicit Image(const char* path) {
        std::ifstream in(path, std::ios::binary);
        require(in.good(), "Cannot read image");
        std::vector<uint8_t> bytes{std::istreambuf_iterator<char>(in), {}};
        size = bytes.size();
        void* storage = nullptr;
        require(anpm_direct_open(bytes.data(), size, &storage) == ANPM_OK, "Cannot open image");
        data.reset(storage);
    }

    anpm_direct_view lookup(const Key& key) const {
        anpm_direct_view view;
        uint32_t found = 0;
        require(anpm_direct_lookup(data.get(), size, key.data(), &view, &found) == ANPM_OK && found,
                "Numerical contract missing");
        return view;
    }
};

struct Case {
    std::array<Key,slots> keys;
    std::array<anpm_binding,slots> bindings;
    std::array<anpm_direct_call,slots> calls;
    std::array<int64_t,slots> expected;
    std::vector<anpm_direct_wire> wires;
};

std::array<Case,case_count> read_cases(const char* path) {
    std::ifstream in(path);
    require(in.good(), "Cannot read cases");
    std::array<Case,case_count> cases{};
    for (auto& q: cases) {
        size_t wires;
        require(bool(in >> wires) && wires <= 64, "Invalid wire count");
        q.wires.resize(wires);
        for (unsigned s=0; s<slots; ++s) {
            std::string hex;
            auto& b=q.bindings[s];
            require(bool(in >> hex >> q.calls[s].kind >> b.base.num >> b.base.den >> b.param.num
                            >> b.param.den >> b.unit >> q.expected[s]) && hex.size()==64, "Invalid bound slot");
            for (size_t i=0; i<32; ++i) {
                const char* p=hex.data()+2*i;
                auto result=std::from_chars(p,p+2,q.keys[s][i],16);
                require(result.ec==std::errc{} && result.ptr==p+2, "Invalid digest");
            }
        }
        for (auto& w: q.wires)
            require(bool(in >> w.source >> w.source_node >> w.target >> w.target_node >> w.roles), "Invalid wire");
    }
    std::string extra;
    require(!(in >> extra), "Unexpected extra case");
    return cases;
}

struct Result {
    // Scratch contents after count are never read. Only the C ABI writes emitted rows.
    std::array<anpm_trace,64> trace;
    uint32_t count, ops, descents;
};

void execute(const Image& img, const Case& q, const std::array<anpm_direct_call,slots>& calls, Result& result) {
    require(anpm_direct_run(img.data.get(),img.size,calls.data(),slots,q.wires.data(),q.wires.size(),
                            q.bindings.data(),result.trace.data(),result.trace.size(),&result.count,
                            &result.ops,&result.descents)==ANPM_OK, "Native evaluation failed");
}

bool equivalent(const anpm_trace& a,const anpm_trace& b) {
    return a.value.num==b.value.num && a.value.den==b.value.den && a.slot==b.slot && a.node==b.node
        && a.from_slot==b.from_slot && a.from_node==b.from_node;
}

void validate(const std::array<Image,2>& images,std::array<Case,case_count>& cases) {
    for (unsigned ci=0;ci<cases.size();++ci) {
        auto& q=cases[ci];
        Result results[2];
        for (unsigned arm=0;arm<2;++arm) {
            const auto& img=images[arm];
            std::array<uint32_t,slots> output;
            for (unsigned s=0;s<slots;++s) {
                auto view=img.lookup(q.keys[s]);
                require(view.qualified!=0 && view.logical_count>0, "Root is not a checked numerical graph");
                if (arm==0) q.calls[s].row=view.row;
                else require(q.calls[s].row==view.row,"Root directory differs");
                output[s]=view.output;
            }
            auto& r=results[arm];
            execute(img,q,q.calls,r);
            std::array<bool,slots> seen{};
            for (unsigned i=0;i<r.count;++i) {
                const auto& e=r.trace[i];
                if (e.node==output.at(e.slot)) {
                    require(e.value.den==1 && e.value.num==q.expected[e.slot],"Wrong arithmetic answer");
                    seen[e.slot]=true;
                }
            }
            require(seen[0] && seen[1],"Missing answer");
        }
        const auto& a=results[0];
        const auto& b=results[1];
        require(a.count==b.count && a.ops==b.ops,"Logical work differs");
        require(std::equal(a.trace.begin(),a.trace.begin()+a.count,b.trace.begin(),equivalent),"Node trace differs");
        std::cout << "case " << ci << ' ' << a.count << ' ' << a.ops << ' ' << a.descents << ' ' << b.descents << '\n';
    }
}

uint64_t block(Phase phase,const Image& img,const std::array<Case,case_count>& cases,
               const std::array<unsigned,case_count>& order,unsigned passes) {
    uint64_t checksum=0;
    Result r;
    for (unsigned k=0;k<passes;++k) {
        for (auto i:order) {
            const Case& q=cases[i];
            auto calls=q.calls;
            if (phase!=Phase::execute) {
                for (unsigned s=0;s<slots;++s) {
                    const auto view=img.lookup(q.keys[s]);
                    calls[s].row=view.row;
                    checksum+=view.output+view.row;
                }
            }
            if (phase!=Phase::lookup) {
                execute(img,q,calls,r);
                checksum+=r.trace[r.count-1].value.num+r.count+r.ops;
            }
        }
    }
    return checksum;
}

int main(int argc,char** argv) try {
    require(argc==7,"Usage: worker local shared cases process_index pairs passes");
    unsigned process=std::stoul(argv[4]), pairs=std::stoul(argv[5]), passes=std::stoul(argv[6]);
    auto cases=read_cases(argv[3]);
    std::array<Image,2> images{Image(argv[1]),Image(argv[2])};
    for (unsigned arm=0;arm<2;++arm)
        std::cout << "image " << arm << ' ' << images[arm].size << ' '
                  << anpm_direct_capacity(images[arm].data.get()) << ' ' << anpm_direct_scratch() << '\n';
    validate(images,cases);
    std::array<unsigned,case_count> order{0,1,2,3};
    std::mt19937 rng(0x31ae9U + process);
    for (unsigned p=0;p<3;++p) {
        auto phase=static_cast<Phase>((p+process)%3);
        require(block(phase,images[0],cases,order,256)==block(phase,images[1],cases,order,256),"Warm-up mismatch");
        for (unsigned pair=0;pair<pairs;++pair) {
            std::shuffle(order.begin(),order.end(),rng);
            unsigned first=(process+pair)%2;
            std::array<int64_t,2> ns{};
            std::array<uint64_t,2> checks{};
            for (unsigned arm:{first,1U-first}) {
                const auto begin=Clock::now();
                checks[arm]=block(phase,images[arm],cases,order,passes);
                ns[arm]=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-begin).count();
            }
            require(checks[0]==checks[1],"Timed values differ");
            std::cout << "pair " << int(phase) << ' ' << pair << ' ' << first << ' ' << ns[0] << ' ' << ns[1]
                      << ' ' << checks[0] << '\n';
        }
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
