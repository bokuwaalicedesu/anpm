# Where does ANPM time go?

The nine graph hits consumed 4.293 ms combined. Fifteen neural fallbacks consumed 133.780 s. A warm graph hit took 0.298 ms median without history and 3.678 ms with immediate trace persistence.

## The published workload

Of 133.785 seconds on the percentage workload, Inkling fallback occupied 99.9968%. The engine recorded 9.344 s of prompt processing and 124.357 s of token generation. The remaining 79.0 ms across all 15 fallbacks includes client, server and other request work outside those engine counters. The nine fully served answers together used 4.293 ms and zero Inkling positions. Only the three earlier teaching calls admitted pathways. These took 15.822 s combined and were timed before the 24 requests. [Paired inference report](../2026-12-07-ram-inference/report.md)

In the earlier six-compound study, the five unrecognized requests took 37.032 s on their second pass. Only temperature conversion used a learned procedure, taking 0.628 ms. [Original six-request traces](../2026-12-07-skill-pairs/paired.json)

## Current warm measurements

| Work measured | Median | P95 | Observations |
| --- | ---: | ---: | ---: |
| Full hit with history off | 0.298 ms | 0.430 ms | 360 |
| Full hit with history on | 3.678 ms | 5.756 ms | 360 |
| Reopen three checkpoints, warm OS cache | 0.196 ms | 0.316 ms | 20 |
| Compile and validate a teacher equation | 0.188 ms | 0.246 ms | 60 |
| Admit a new graph under immediate durability | 6.245 ms | 9.571 ms | 60 |
| Execute an already decoded graph with rendering, node events off | 0.014 ms | 0.041 ms | 180 |

The two history arms use the same questions in interleaved order. In the history-on arm, the median internal request timer was 0.271 ms. That timer ends before appending the trace and calling fsync. The external wall timer captures the entire call. Hardware load, operation ordering, trace instrumentation and scheduler effects can move these submillisecond measurements. The service time in this diagnostic excludes GUI animation.

### A separate instrumented run of 360 warm hits

| Component | Mean elapsed | Share of measured request |
| --- | ---: | ---: |
| Task observer | 104.5 µs | 46.5% |
| Temperature matcher | 2.3 µs | 1.0% |
| Percentage binder | 22.9 µs | 10.2% |
| RAM lookup | 11.0 µs | 4.9% |
| Record materialization | 12.4 µs | 5.5% |
| Execute and trace graph | 40.2 µs | 17.9% |
| Remaining request work | 31.6 µs | 14.1% |

Disjoint buckets sum to 224.8 µs mean in this run. The trained task observer consumed the largest measured share of the hit path. It provides task labels and evidence. The percentage binder supplies the actual operation and its operands. Suppressing this observer would change the labels and evidence that the desktop presents.

## File activity on Linux

| Request | File activity inside the audit window |
| --- | --- |
| Warm hit, history disabled | Zero monitored calls. |
| Warm hit, history enabled | One history open, lock, write and fsync. |
| First admission into an absent new directory | File fsync, atomic rename, directory fsync, plus a parent-directory fsync when creating the directory. |

Scope includes the eight syscall categories named below. Sampled syscall windows run separately from latency collection. The raw audit lists the actual file targets and counts.

## Method and reproduction

### Why the hybrid took seconds

The published 24-request trial asked 12 eligible prompts and 12 controls. Three eligible prompts could not bind. Those three and the 12 controls went to Inkling. Both arms ran once per prompt. The original benchmark disabled request history.

### How the hit test works

Recover the three real archived equations from files into a newly constructed RAM store. Warm each of the nine served prompts once per mode. In each of 40 rounds, shuffle prompts with seed 1743 and alternate which history setting runs first per case. Check the graph answer, hit decision, and zero evaluated positions after each timed call. Disable neural fallback in this timed loop.

### Which clock measures what

Use perf_counter_ns around the entire Python request. It includes input normalization, initialization lookups, task observation, binding, record decode, arithmetic, answer formatting, trace construction and any history write. The internal elapsed_ms stops before writing history. Both use wall time.

### How stages were separated

Repeat nine prompts for 40 rounds without history. Place interval timers around five normal functions. Inside the lookup, measure packed record decoding separately and subtract that nested time from lookup. Subtract these disjoint components from whole-call time for the remainder. This separate run has different instrumentation, timing order and system load.

### How durability was measured

In 20 private fresh stores compile each of the three archived ordinary Inkling equations and separately time admitting each resulting graph using the default always policy. Each file and directory sync completes before admit returns. Timers for these two operations exclude the original teacher inference.

### How disk access was audited

Run a new interpreter under Linux strace with tagged windows. Trace one real warm hit in each history mode and a new admission into an absent directory. Count openat, flock, write, fsync, fdatasync and rename-family calls inside the windows. Startup and audit marker writes are excluded.

### Environment

Python 3.12.16. WSL kernel 6.6.87.2-microsoft-standard-WSL2. Scratch filesystem ext4 on the WSL root filesystem. Source digests and samples are in profile.json. Prior GPU timings came from the published RTX 4070 trial. Quantiles use nearest-rank P95 and sample median.

Generate another run in WSL with a fresh output directory and the local Python environment. The driver requires Linux strace and the archived trial.

```bash
bash scripts/dev.sh run python scripts/bench-pathway-latency.py --output /tmp/anpm-latency-rerun
```

[Raw timings, file calls, source hashes and all samples](profile.json)

## Reading route times in the desktop

Open **Benchmarks**, select **4 · RAM-resident numerical pathways**, then **Inkling versus the learned RAM graph**. Select a route to see the individual prompts and the reference time for each one. Each row uses its own arm and timer scope. One original ordinary trial is available per prompt. The 360 warm repeats in each history setting are a separate CPU experiment.

| Published RAM trial | Requests | Route total | Median | Ordinary total on the same requests | Ordinary median on the same requests |
|---|---:|---:|---:|---:|---:|
| ANPM only | 9 | 4.293 ms | 0.509 ms | 59.689 s | 6.400 s |
| ANPM → Inkling fallback | 15 | 133.780 s | 8.230 s | 134.563 s | 8.213 s |
| Inkling + pathway learning | 3 teaching prompts | 15.822 s | 5.612 s | Unmeasured | Unmeasured |

The ordinary reference arm took 194.252 s across all 24 prompts. The three acquisition requests ran before the 24 comparisons. In the original six compound tests, ordinary time came from the model call within the first encounter. The full first-encounter row includes that same call and any validation and admission work. The tool and vision measurements preserve their own input-processing and model-call scopes. Each percentage budget retains a separate Inkling-only arm, including the failed capped T4 attempt.

[Native desktop showing individual requests and the matched Inkling comparisons](desktop-routes.png)
