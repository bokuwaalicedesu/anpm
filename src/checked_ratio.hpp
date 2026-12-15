#pragma once
#include "anpm/arena.h"
#include <cstdint>
#include <numeric>

namespace anpm_numeric {
using Wide = __int128;
using UWide = unsigned __int128;

inline UWide magnitude(Wide n) {
    return n < 0 ? UWide(0) - static_cast<UWide>(n) : static_cast<UWide>(n);
}

inline anpm_ratio reduce(Wide num, Wide den) {
    if (den == 0) throw ANPM_NUMERIC_RANGE;
    if (num == 0) return {0, 1};
    if (den < 0) {
        num = -num;
        den = -den;
    }
    if (den != 1) {
        UWide a = magnitude(num);
        UWide b = static_cast<UWide>(den);
        if (a <= UINT64_MAX && b <= UINT64_MAX) {
            a = std::gcd(static_cast<uint64_t>(a), static_cast<uint64_t>(b));
        } else {
            while (b) {
                UWide rem = a % b;
                a = b;
                b = rem;
            }
        }
        num /= static_cast<Wide>(a);
        den /= static_cast<Wide>(a);
    }
    if (num < INT64_MIN || num > INT64_MAX || den > INT64_MAX) throw ANPM_NUMERIC_RANGE;
    return {static_cast<int64_t>(num), static_cast<int64_t>(den)};
}

inline anpm_ratio calculate(uint8_t op, anpm_ratio a, anpm_ratio b) {
    Wide x = a.num, y = b.num;
    switch (op) {
        case ANPM_ADD: return reduce(x*b.den + y*a.den, Wide(a.den)*b.den);
        case ANPM_SUB: return reduce(x*b.den - y*a.den, Wide(a.den)*b.den);
        case ANPM_MUL: return reduce(x*y, Wide(a.den)*b.den);
        case ANPM_DIV: return reduce(x*b.den, Wide(a.den)*y);
        default: throw ANPM_INVALID;
    }
}

inline bool equal(anpm_ratio a, anpm_ratio b) { return a.num == b.num && a.den == b.den; }

}
