# Inkling versus native ANPM on an exact repeated date prompt

**December 6, 2026 · Asia/Tokyo · RTX 4070, WSL2**

The first request to an empty graph returned “Today is Sunday, December 6, 2026.” in **1,715.86 ms** and persisted one path. The second took **3.31 ms**, returned the same 92 sampled IDs and stop reason, and evaluated **zero** model positions. All 90 primary assertions passed. One secondary output-quality assertion failed and is preserved in the original report. [Paired raw measurements](paired-01.json) · [Independent provenance and count of checks](paired-01-provenance.json)

![Native desktop displaying the measured second request](desktop.png)

## Measurement

| Case | Samples | Completion, ms | p95, ms | Prompt / continuation positions evaluated |
| --- | ---: | ---: | ---: | --- |
| First Inkling request, including graph recording | 1 | 1,715.86 | — | 38 / 91 |
| Immediate native ANPM repeat | 1 | 3.31 | — | 0 / 0 |
| Ordinary inference, same binary, ANPM bypass | 20 | 1,710.93 median | 1,783.66 | 38 / 91 per run |
| Native ANPM full hit | 20 | 3.24 median | 3.62 | 0 / 0 per run |
| Pristine upstream, prompt cache disabled | 5 | 1,858.64 median | 1,871.85 | 38 prompt positions per run |
| Pristine upstream, primed native prompt cache | 5 | 1,639.12 median | 1,650.31 | 4 prompt positions per run, 34 reused |

The first-to-second latency ratio was 517.95×. The ratio of the two 20-run medians was 528.70×. Each completion still ran the chat frontend, tokenization, CPU-side result handling, trace reporting and local transport. The native slot reported 4 µs for lookup and 146 µs for saving the first path; the immediate hit reported 6 µs for lookup and 414 µs from native lookup entry to the end of the graph operation. The 3.31 ms client measurement includes more of the request. The independent upstream sample was collected in a separate process and time window. [Native trace events](native-events.jsonl.gz) · [Pristine cache controls](upstream-cache-profiles.json)

## Memory

| Quantity | Before first date | After recording | After immediate repeat |
| --- | ---: | ---: | ---: |
| Paths / logical nodes / edges | 0 / 0 / 0 | 1 / 93 / 92 | 1 / 93 / 92 |
| Graph payload, bytes | 0 | 920 | 920 |
| Native record and vector capacity, bytes | 0 | 968 | 968 |
| Snapshot file length, bytes | 0 | 972 | 972 |
| Filesystem allocation for snapshot, bytes | 0 | 4,096 | 4,096 |
| Whole server RSS, KiB | 1,152,348 | 1,155,164 | 1,155,164 |
| Device-wide GPU memory used, MiB | 8,821 | 8,821 | 8,821 |

The 920-byte payload consists of a 32-byte configuration digest, 38 four-byte input token IDs and 92 eight-byte token/successor records. Framing and the SHA-256 checksum take the file to 972 bytes. The 968-byte figure covers the record container and its vector capacities. Process RSS also includes the model runtime, working buffers and allocators. Its 2,816 KiB increase cannot be attributed solely to the graph. The model stayed loaded. The aggregate GPU readings are snapshots taken outside the timed interval. The archived [binary graph](graph-after-controls.bin) was copied after the punctuation control added a second path and therefore occupies 1,880 bytes.

## Protocol and implementation

- Ran on Ubuntu 20.04.6 under WSL2, Linux `6.6.87.2-microsoft-standard-WSL2`, Intel Core i5-14400F and RTX 4070 with 12,282 MiB reported. NVIDIA driver 621.24, CUDA toolchain 12.8.1, target SM 89, Release build and Python 3.12.16. Inkling 2 Mini 8GB-32K GGUF was 7,324,162,368 bytes. The engine reported 49/49 layers offloaded. The exact startup arguments, hash of the GGUF, native libraries, source and compiler settings are archived. [Build and runtime identity](build-and-runtime.json) · [Server log](bench-server.log.gz)
- Kept one server slot and a resident model. Used context 2,048, logical batch 64, microbatch 16, FP16 K/V, greedy sampling, seed 42 and a request budget of 256. The question was the exact lowercase string `what day is today` without a leading space or question mark. The harness rendered the actual Tokyo weekday and date into the prompt. The final sample was EOG ID 200006. The last prompt position produced the first output choice, explaining the 91 continuation rows for 92 sampled IDs.
- Warmed ordinary inference on an unrelated arithmetic request using explicit ANPM bypass. Started the measured date pair with an empty graph. Then ran 20 paired requests alternating the order of ordinary inference and native replay. The client used a monotonic clock from opening the completion request through reading the HTTP response bytes. Vocabulary label lookup, desktop rendering, memory probes and writing the benchmark report were outside the timer. Native event logging and recording the first graph were inside it. p95 uses nearest rank. An untimed comparison verified raw input and output IDs, visible reply, finish reason and rendered prompt.
- In the C++ server the lookup occurs after the request has its exact prompt IDs and before adding its prompt to a neural batch. A hit traverses native records and supplies each ID to the normal token and stopping logic. A miss lets Inkling compute the result; completed eligible EOG paths are saved. The model profile, execution options, experiment namespace and exact prompt IDs constrain reuse. Successful calls to the native decoder count prompt and continuation rows. The file and the engine carry numerical token paths, without persisted answer strings or neural checkpoints. The current in-memory lookup scans the small list of roots. [Pinned engine modification](../../../native/llama.cpp-b12622-anpm.patch)
- The desktop app uses native Tk widgets and a Canvas under WSLg. Its route indicator follows request-correlated events written by the C++ engine. **Ask twice · fresh pair** uses a new namespace for each pair so the first request learns even when another experiment already recorded the words. Measurements of graph growth compare sizes within a pair. The default single-request namespace persists between uses.

## Correctness and limits

- Every repeated ordinary and ANPM run reproduced all 92 raw IDs, parsed text and native EOG reason. On each of the 20 full hits the server counted zero neural rows. The pristine control with its own prefix cache also returned the same IDs.
- Adding only a question mark correctly caused a miss. Inkling answered “Today is Sunday.” The original negative test required the full calendar date as well as the weekday. That criterion **failed**; the raw run retains its failed status. An admitted path reproduces the model's output quality, including omissions. The native admission checks a complete EOG path and eligibility; calendar correctness is independently evaluated by the experiment.
- A separate server opened a copy of the graph with the clock fixed to Monday, December 7. The identical user text now had different prompt IDs. Inkling computed “Today is Monday, December 7, 2026.” and its immediate repeat hit ANPM. Returning to the real Tokyo clock and restarting the production server yielded the original Sunday path directly from disk with zero neural positions. A two-token budget twice stopped on the limit and did not grow the store. A non-greedy request also ran on Inkling. [Date change](changed-date.json) · [Restart](restart.json) · [Admission guards](admission-guards.json)
- A separate end-to-end test clicked the native desktop pair on the Monday clock fixture. Its two outputs had the same 93 IDs, from 38 + 92 neural positions on recording to zero on replay. [Desktop observations](desktop-fixture.jsonl) · [Fixture screenshot](desktop-fixture.png)
- These timings describe one full, exact, warm hit. This version admits only completed paths and uses Inkling for new roots. Reuse across paraphrases, resuming from a middle-path miss, checkpoint cost and the advantage over a packed vector of token IDs remain unmeasured.

## Reproduce

From `/home/david/projects/anpm` in Ubuntu WSL, build the pristine pinned CUDA runtime first on a fresh installation. On the existing installation the control and native builds are already available. The overlay helper preserves the compiled control and links the changed server implementation into a separate directory.

```bash
# Fresh installation only, from the clean pinned source
bash scripts/dev.sh run bash scripts/setup-inkling-engine.sh cuda
# Apply the checked-in patch and build the separate experimental binary
bash scripts/build-native-path.sh
# Open the native desktop using the persistent live store
bash scripts/launch-path-desktop.sh
```

To repeat the isolated benchmark, use a fresh output directory and graph file on an idle GPU with room for one resident model. The following two commands run in separate WSL terminals. The fixed clock reproduces the published model input on later dates. If running on the same RTX 4070, stop the interactive model during this separate measurement. Set `trial` to the same absolute directory in both shells.

```bash
trial=$(mktemp -d "$HOME/anpm-date-trial.XXXXXX")
printf '%s\n' "$trial"
bash scripts/dev.sh run python scripts/inkling.py serve --anpm-store "$trial/graph.anpm" \
  --event-log "$trial/events.jsonl" --clock-date 2026-12-06 --port 18771
```

```bash
pid=$(ss -H -ltnp sport = :18771 | sed -n 's/.*pid=\([0-9]*\).*/\1/p')
ANPM_HISTORY="$trial/history.jsonl" bash scripts/dev.sh run python scripts/bench-native-path.py \
  --base-url http://127.0.0.1:18771 --expected-date 2026-12-06 --pid "$pid" \
  --store "$trial/graph.anpm" --output "$trial/paired.json" --repeats 20
```

The runner retains the original secondary full-date requirement and preserves evidence when a check fails. For the independent cache comparison on a pristine server on port 18767, run `bash scripts/dev.sh run python scripts/bench-native-upstream.py --output "$trial/upstream.json"`. [Native benchmark](../../../scripts/bench-native-path.py) · [Pristine benchmark](../../../scripts/bench-native-upstream.py) · [Persistence and calendar checks](../../../scripts/check-native-date.py)
