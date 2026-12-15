// Read-only inspection of packed sleep candidates. All per-request output belongs to the caller.
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <malloc.h>
#include <span>

namespace {
using Byte = std::uint8_t;
using Bytes = std::span<const Byte>;
std::uint32_t word(const Byte* p) {
    return p[0] | (std::uint32_t{p[1]} << 8) | (std::uint32_t{p[2]} << 16) | (std::uint32_t{p[3]} << 24);
}

struct Decoder {
    Bytes dictionary;
    Byte* codes;
    Byte* edges;
    unsigned count = 0, operands = 0;

    bool program(Bytes operations, Bytes input, unsigned base, bool parameter, unsigned limit) {
        std::size_t pos = 0;
        for (auto op : operations) {
            if (op >= 128) {
                const unsigned id = op & 63;
                if (id >= limit) return false; // Helpers can only refer to earlier helpers.
                Bytes bank = dictionary;
                for (unsigned i = 0; ; ++i) {
                    if (bank.size() < 2) return false;
                    const unsigned n = bank[0], e = bank[1];
                    if (!n || bank.size() < 2 + n + e) return false;
                    if (i == id) {
                        if (!program(bank.subspan(2,n), bank.subspan(2+n,e), count, parameter || (op & 64), id))
                            return false;
                        break;
                    }
                    bank = bank.subspan(2+n+e);
                }
                continue;
            }
            if (op > 8 || count >= 256) return false;
            if (op >= 4 && op <= 7) {
                if (pos + 2 > input.size() || operands + 2 > 512) return false;
                for (unsigned j = 0; j < 2; ++j) {
                    const unsigned ref = base + input[pos++];
                    if (ref >= count) return false;
                    edges[operands++] = static_cast<Byte>(ref);
                }
            }
            codes[count++] = (parameter && op == 1) ? Byte{8} : op;
        }
        return pos == input.size();
    }
};
}

extern "C" void* sleep_snapshot(const Byte* source, std::size_t size) {
    if (!source || size < 8) return nullptr;
    void* block = std::malloc(size);
    if (block) std::memcpy(block,source,size);
    return block;
}
extern "C" std::size_t sleep_capacity(void* block) { return malloc_usable_size(block); }
extern "C" void sleep_release(void* block) { std::free(block); }

extern "C" int sleep_expand(const Byte* bytes, std::size_t size, const Byte* key,
                            Byte* codes, Byte* edges, unsigned capacity, unsigned* lengths) {
    if (!bytes || size < 8 || !key || !codes || !edges || !lengths) return -1;
    const std::size_t records = word(bytes), bank_size = word(bytes+4);
    if (records > (size-8)/40 || bank_size > size-8-40*records) return -1;
    const auto* directory = bytes + 8;
    const auto* bank = directory + 40*records;
    const auto* payload = bank + bank_size;
    const std::size_t total = size - 8 - 40*records - bank_size;
    std::size_t lo = 0, hi = records;
    while (lo < hi) {
        const auto mid = lo + (hi-lo)/2;
        if (std::memcmp(directory+40*mid,key,32)<0) lo = mid+1;
        else hi = mid;
    }
    if (lo==records || std::memcmp(directory+40*lo,key,32)) return 0;
    const auto* row = directory+lo*40;
    const auto start = word(row+32), flags = word(row+36);
    const std::size_t end = lo+1==records ? total : word(row+72);
    const unsigned count = flags >> 1;
    if (end < start || end>total || count>end-start) return -1;
    const auto* nodes = payload+start;
    const std::size_t edge_size = end-start-count;
    lengths[2] = flags & 1;
    if (count < 2 || nodes[0]!=1 || bank_size==0) {
        if (count>capacity || edge_size>capacity) return -2;
        std::memcpy(codes,nodes,count);
        std::memcpy(edges,nodes+count,edge_size);
        lengths[0] = count;
        lengths[1] = static_cast<unsigned>(edge_size);
    } else {
        if (capacity < 512) return -2;
        Decoder reader{{bank,bank_size},codes+2,edges};
        if (!reader.program({nodes+2,count-2},{nodes+count,edge_size},0,false,64)
            || nodes[1]>=reader.count) return -1;
        codes[0]=nodes[0]; codes[1]=nodes[1];
        lengths[0]=2+reader.count; lengths[1]=reader.operands;
    }
    return 1;
}
