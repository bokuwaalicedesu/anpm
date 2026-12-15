// Small standalone WSL measurement of one native store and glibc process lifetime.
#include "anpm/race.h"
#include "anpm/race_store.h"
#include <array>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <malloc.h>
#include <stdexcept>
#include <sys/resource.h>
#include <unistd.h>

struct Sample {
    const char *stage;
    unsigned long long arena_in_use, malloc_mmaps;
    long private_kib, rss_kib, high_water_kib;
    anpm_race_store_stats stats;
};

long field(const char *buffer, const char *key) {
    const char *line = std::strstr(buffer, key);
    long result = -1;
    if (!line || std::sscanf(line + std::strlen(key), "%ld", &result) != 1)
        throw std::runtime_error("WSL smaps field absent");
    return result;
}

Sample capture(const char *stage, anpm_race_store *store) {
    const auto mi = mallinfo();
    if (mi.uordblks < 0 || mi.hblkhd < 0) throw std::runtime_error("mallinfo overflow");
    char buf[8192]{};
    int fd = open("/proc/self/smaps_rollup", O_RDONLY | O_CLOEXEC);
    if (fd < 0) throw std::runtime_error("WSL smaps_rollup unavailable");
    ssize_t n = read(fd, buf, sizeof(buf) - 1);
    close(fd);
    if (n <= 0) throw std::runtime_error("Cannot read smaps_rollup");
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage)) throw std::runtime_error("No resource stats");
    return {stage, static_cast<unsigned long long>(mi.uordblks), static_cast<unsigned long long>(mi.hblkhd),
            field(buf, "Private_Clean:") + field(buf,"Private_Dirty:"), field(buf,"Rss:"), usage.ru_maxrss,
            store ? anpm_race_store_measure(store) : anpm_race_store_stats{}};
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    constexpr char prompt[] = "Who won the race? Iris finished first and Will came second.";
    std::array<Sample,6> observations{};
    // Exercise instrumentation before establishing the process baseline.
    capture("calibrate", nullptr);
    observations[0] = capture("before_open", nullptr);
    auto *s = anpm_race_store_open(argv[1]);
    if (!s) return 3;
    observations[1] = capture("open_before_request", s);
    for (int i = 0; i < 101; ++i) {
        char *answer = nullptr;
        int status = anpm_race_store_ask(s, prompt, sizeof(prompt)-1, &answer);
        if (status != 1 || !answer) { std::fprintf(stderr,"%s",anpm_race_store_error());return 4; }
        anpm_race_free_text(answer);
        if (!i) observations[2] = capture("first_answer_freed", s);
    }
    observations[3] = capture("after_101_answers", s);
    anpm_race_store_close(s);
    observations[4] = capture("store_closed", nullptr);
    malloc_trim(0);
    observations[5] = capture("after_explicit_glibc_trim", nullptr);
    std::puts("stage\tarena_in_use_B\tmalloc_mmaps_B\tprivate_kib\trss_kib\thigh_water_kib\tnative_builds\trequests\tindex_B");
    for(const auto &m: observations)
        std::printf("%s\t%llu\t%llu\t%ld\t%ld\t%ld\t%llu\t%llu\t%llu\n",m.stage,m.arena_in_use,m.malloc_mmaps,
                    m.private_kib,m.rss_kib,m.high_water_kib,
                    static_cast<unsigned long long>(m.stats.builds),static_cast<unsigned long long>(m.stats.requests),
                    static_cast<unsigned long long>(m.stats.index_bytes));
}
