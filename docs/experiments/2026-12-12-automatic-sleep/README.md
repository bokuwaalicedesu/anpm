# When should a growing ANPM sleep?

A lesson can make an arrangement worth revisiting. The foreground cost of storing a learned fact, the time spent comparing arrangements, and the cost of using a winning arrangement on later requests are three separate measurements.

## Desktop controls and request path

Open **Training → Consolidation**. **Manual** accumulates changes. **Sleep now** requests one inspection, even with zero new changes. **Automatic** uses all of the selected conditions. The initial settings are eight durable changes and sixty seconds since the last change or foreground activity, with no time-of-day restriction. Set start, end and an IANA timezone for a daily window. For example, 23:00–05:00 in Asia/Tokyo spans midnight. A manual request overrides the count, quiet interval and clock window. Active foreground work and the 10% available-RAM reserve still have priority. Settings, pending work and completed decisions survive restarting the desktop. [Desktop controls on an isolated store](sleep-controls-1280.png)

**Inference** follows the request from binding and graph lookup through local execution, scoped or whole-request fallback, model prefill and token decoding, and answer assembly. Select a box to see its role and the actual trace evidence. In the archived mixed example the local clause returned 180 litres, the missing clause went to Inkling, and the combined answer included 220 litres. Its teacher call used 163 prompt positions and 330 decode positions. Background decisions are available in Training. [Mixed request in the WSL desktop](inference-mixed.png)

## Why the original 756-byte candidate lost

The original 766 B and 756 B numbers measure two *serialized layouts of the same 15 roots*. Both pay 8 B for a header and 600 B for a 15-entry contract directory. The local layout pays another 158 B for programs. The shared layout pays 18 B for the helper definitions and 130 B for programs plus references. This saves 10 B in the image. The allocator rounded these layouts to 776 B and 760 B. [Packed layout comparison](../2026-12-12-direct-consolidation/measured-comparison.md)

The deployment experiment used another comparison. A fresh process started serving identical arithmetic requests on the growing store or on a generation that could be independently updated and rolled back.

| Accounted live allocations after warm-up | Growing store | Published generation | Difference |
|---|---:|---:|---:|
| Traced Python heap growth | 890,225 B | 1,054,168 B | +163,943 B |
| Measured native capacities | 2,176 B | 760 B | −1,416 B |
| Total serving allocation growth | 892,401 B | 1,054,928 B | **+162,527 B** |

The Python line covers objects kept alive when loading modules, binding native execution, handling paths, validating the generation and retaining its adapter. A separate allocation-site diagnostic attributed roughly 84 kB of the difference to Python’s import machinery and 41 kB to the direct-reader module. These are observations from a separate worker with different instrumentation. They do not partition the 162,527-byte measurement exactly. The experiment measured the extra serving runtime once per worker. The measured PSS ranges also increased. [Deployment and worker profiles](../2026-12-12-direct-consolidation/decision.json) · [Allocation attribution](../2026-12-12-direct-consolidation/lease-diagnostic.json)

A warmed request still has to answer three questions. Which generation is active? Can that image stay available until this request finishes? Has learning changed a pathway, phrase decision or applicable guard since it was checked? The reader selects the head, takes a shared file lease, checks filesystem change stamps and reuses the validated adapter on an unchanged generation. Another process can publish, learn or reclaim an old image while the server is running. Those checks protect answers and readers in those races.

Across 256 interleaved observations, reading the head took 49.2 µs median, acquiring and releasing the lease including selection took 93.0 µs, checking the unchanged source epoch took 105.1 µs, and entering and leaving the complete selection context with an empty body took 206.3 µs. These scopes overlap. Real public requests took 452.4 µs with the direct image already pinned and 655.6 µs with selection inside each request. The timed hits did zero teaching and zero checkpoint writes. These timings describe the previous implementation and workload. [Diagnostic method](../2026-12-12-direct-consolidation/generation-lifecycle.md#where-time-went-in-a-warm-public-request)

## From a new checkpoint to a sleep decision

1. A successful SSD commit records a new pathway, dendrite certificate, active topology, router or phrase decision. Repeating an already admitted operation adds no event. Under a delayed pathway-checkpoint policy the durable commit time determines when it counts. A single lesson can produce multiple distinct changes.
2. A notification thread groups checkpoint observations. The checkpoint itself provides recoverable evidence. On restart, the scheduler reconciles file versions against its durable source manifest. Multiple overwrites of the same file during a crash gap can appear as one current revision. Explicit manual requests and policy updates are saved immediately.
3. At most one worker per store competes for arrangements. The foreground updates a per-process activity marker in shared memory. A foreground request can start immediately while an active worker yields at its next check. The batched work remains available to retry. File-version reconciliation takes work proportional to the number of tracked source files. The pending journal scales with outstanding changes.
4. The worker compares canonical outputs, ordered operands, deferrals and C++ execution on changed inputs before considering deployment evidence. Promotion requires an independent whole-serving measurement for the exact learned source, candidate, runtime and serving head. New source states without this evidence retain the incumbent. Full deployment qualification is a separate operator-triggered benchmark and may run teacher controls. [Qualification procedure](../../sleep-qualification.md)
5. Ordinary public serving follows a subsequently published head by default. With no head, the normal store serves directly. An explicit control can set `ANPM_SLEEP_GENERATIONS=off` to bypass generation serving. `ANPM_AUTO_SLEEP=off` disables scheduling for an experiment. A disposable research store can use `ANPM_AUTO_SLEEP=on`. The default persistent store is the one configured by `ANPM_CHECKPOINT_DIR`.

## Live learning and trigger experiment

We restored the published 35-file seed into disposable Linux directories. It holds 15 pathways, seven certificates and the “falls below” phrase. One manual request was held behind an active foreground marker. On release, it compared five distinct layouts and retained the serving store. We then asked about an oven whose reading **exceeds** 400 °F. Inkling supplied the answer, 400 °F, four bags and $7.00. Two changed-input teacher probes qualified the strict-greater-than phrase. The visible answer took 12.52 s and qualification completed 24.16 s after submission. The foreground used 692 model positions and the probes used 755. One pending change accumulated in manual mode. A changed photo, bag count and price produced **401 °F, six bags and $12.60** locally in 182.4 ms with zero teacher positions. A manual pass on that changed source retained it pending new deployment evidence. Each time here is a single observation. [Actual questions, answers, teacher receipt and worker results](results.json)

A second store started with two archived pathways held aside. We read their actual learned programs and teacher evidence, then admitted them through the normal API. Their checkpoint bytes matched the originals. With a two-change threshold and 1.5 s of required quiet, the first commit stayed pending, the second waited for the active request, and the worker then waited for the quiet period. The single automatic pass compared five layouts, ran 100 numerical checks across them, retained the incumbent and consumed **zero Inkling positions**. Its measured evaluation took **79.9 ms**. Waiting for the idle interval, launching the worker and delivering the result are outside this timer. The private demonstration left the personal store’s learned pathways intact. [Queue states and candidate scores](results.json)

## What scheduling costs the foreground

We pinned one Python process to WSL CPU 0 and alternated arm order using a fixed random seed. Both arms executed identical requests using the same RAM store and C++ numerical engine. After 16 warm-up pairs, each arm served 256 composite queries with matching answers and zero Inkling positions. A second test measured 90 first-time durable admissions in each arm using identical archived programs and teacher evidence. Both used the usual immediate pathway checkpoint. We prevented the sleep cycle from starting during these timings.

| Foreground operation | Scheduling off median / p95 | Scheduling on median / p95 |
|---|---:|---:|
| Entire local composite request | 410.9 / 627.3 µs | 422.3 / 592.3 µs |
| Empty activity marker context | 1.19 / 1.57 µs | 2.51 / 3.32 µs |
| Admit and checkpoint one new pathway | 5.28 / 8.38 ms | 5.40 / 8.31 ms |

The distributions overlap. Single-host p95 fluctuations do not establish that enabling scheduling improves tail time. Explicit status/barrier calls and the background flush occur outside the admission timer. Extra I/O can still contend on a loaded machine. In an earlier implementation a synchronous second journal write raised median admission from 5.15 to 10.63 ms. That observation led to the background notification writer. [Final per-call samples](overhead.json) · [Initial synchronous measurement](initial-notifier/overhead.json)

## Reproduce in Ubuntu-20.04

The live phrase study requires the project's Inkling observer server. The timing benchmark disables teacher access and checks zero teacher positions. Both scripts create their own temporary stores. Run in the WSL checkout.

```bash
cd ~/projects/anpm
p=docs/experiments/2026-12-12-automatic-sleep
PYTHONPATH=scripts bash scripts/dev.sh run python "$p/study.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$p/overhead.py"
PYTHONPATH=scripts bash scripts/dev.sh run python -m unittest discover -s tests
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

## Reading the tokens-per-second meter

**Visible answer / wall** counts the final displayed answer using Inkling's tokenizer with chat formatting and special-token insertion disabled. It divides that count by request execution seconds. The count runs afterwards. ANPM can deliver many output-equivalent tokens in one graph execution. **Inkling decode** measures the transformer's own timed continuation steps. The first sampled token comes from prefill logits. **Prefill** is the model’s prompt throughput. On mixed runs native rates sum timed work over foreground teacher calls and exclude background qualification. The meter can count an ANPM answer offline through the GGUF vocabulary. [Meter definitions, offline setup and screenshots](viewer-meter.md)

We asked the same two questions about 200 litres losing and gaining 10%. We warmed the ordinary Inkling control once and measured the second bypass. A private store initially knew the remaining-volume graph. The first composition used it and sent the increase clause to Inkling. The repeat served both clauses locally. All three returned 180 and 220 litres. Each row is one measured request.

| Answer route | Request time | Visible tokens | Visible output-equivalent tok/s | Inkling decode tok/s |
|---|---:|---:|---:|---:|
| Inkling alone, counted bypass | 14.156 s | 15 | 1.06 | 52.23 |
| ANPM and Inkling, missing clause | 7.145 s | 13 | 1.82 | 51.66 |
| ANPM alone, learned repeat | 0.815 ms | 13 | 15,959 | No model call |

The two ANPM-assisted answers have exactly the same visible text and token count. The model-only answer uses a different format. Inkling also spends generation steps on internal and formatting tokens that do not appear in the visible answer. This particular two-clause numerical answer is short enough for sub-millisecond formatting. The corresponding figure does not predict throughput on long prose or OCR requests. [Raw outputs and timing dictionaries](meter-results.json) · [ANPM-only meter on this answer](inference-tokens-anpm-study.png)

## Full deployment check and verification

We independently reran the complete deployment benchmark on a disposable copy of the 15-pathway seed. The final timed workers were enrolled in foreground tracking and had no pending sleep. All 33 behavioral checks passed. Five layouts produced 11 executor/layout combinations. The candidate sharing the rate fraction advanced. Whole-serving allocation growth was 905,965 B for the growing store and 924,938 B for the leased candidate, an additional 18,973 B on this run. Their median worker p95 values were 660.5 and 906.8 µs. Both resident-memory gates rejected the candidate. Selecting the smallest global byte count still requires measuring the whole execution path. The qualification took 30.45 seconds, including 1,226 held-out teacher-control positions. The next independent cycle read the decision and retained the incumbent in 78.94 ms with zero teacher positions. The earlier 162,527 B figure describes a different pair of runtimes, candidate and study revision. [Final decision and worker profiles](final-qualification/4ff8143b8a7836b33951482a515a15e9cf8a95e57f6ce60d5c16ac3dd88a4cb8/decision.json) · [Worker decision](final-qualified-cycle.json)

All 365 Python tests passed, and all seven CTests passed in each of Release and ASan/UBSan. The desktop and native service were running in WSL after the restart. The personal store retained 15 pathways and the original source identity, with zero pending changes and no active alternative generation. [Python suite](unittest.log) · [Release](ctest-release.log) · [Sanitizers](ctest-sanitize.log) · [Personal store and policy](personal-status.json)
