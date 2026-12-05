// Emit a fixed little-endian token-ID fixture for the Python integration check.
#include <array>
#include <bit>
#include <climits>
#include <cstdint>
#include <cstdio>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

int main() {
    static_assert(CHAR_BIT == 8);
    static_assert(std::bit_width(std::uint32_t{65536}) == 17);
#ifdef _WIN32
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) {
        return 1;
    }
#endif
    constexpr std::array<std::uint32_t, 5> tokens{0, 10, 255, 65536, 0xffffffffu};
    for (const auto token : tokens) {
        for (unsigned shift = 0; shift < 32; shift += 8) {
            if (std::fputc(static_cast<int>((token >> shift) & 0xffu), stdout) == EOF) {
                return 1;
            }
        }
    }
    return std::fflush(stdout) == 0 ? 0 : 1;
}
