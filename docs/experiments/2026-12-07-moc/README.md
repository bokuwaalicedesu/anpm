# Calendar pathway composition in Inkling's desktop harness

At the same instant, ANPM answered “Give me tomorrow’s weekday and ISO date in Tokyo” with **Saturday, 2027-01-02**. Changing the city to Los Angeles produced **Friday, 2027-01-01**. Neither complete answer nor the connection from a shifted day to the weekday-and-date renderer appeared in the teaching bank. Each run read the clock, bound the zone, executed the fragments and submitted zero positions to Inkling. Four of eight requests for the held-out composition met this criterion. [Per-case traces and membership checks](frozen-graph.json)

## What the desktop shows

Open **Composition → Compare Tokyo / LA**, then click either city. In Tokyo, the local date at 15:30 UTC on December 31 was already January 1. Selecting **Shift calendar days** exposes its input of January 1 and offset +1, and its output of January 2. The highlighted outgoing connection feeds that date to the renderer. Selecting the recognizer shows its scores and acceptance margins. **Ask · live clock** uses a fresh clock reading. The trace selector preserves earlier runs. In **Exact replay** the previous native C++ experiment still exposes individual token transitions.

![Actual execution of the Tokyo request in the WSLg desktop](desktop-stages.png)

Under **Transformer visits**, choose the current request to see model configuration and observed execution status. Graph-only completions have zero native positions. A normal fallback reports actual prompt and decode positions and engine timings. Select **Reference capture · prefill** or **Reference capture · decode** to inspect separately recorded numerical observations from the ordinary Tokyo control. Click a bar to inspect a visit. The header above the inspector continues to show the selected desktop request. The inspector names its own source request. **Study results** displays the archived workload separately from individual requests.

![Observed expert selection and residual statistics at logical visit 21](desktop-transformer.png)

### The original live date question

At the owner's original “what day is today”, the frozen classifier declined the request. Sending the benchmark's detailed clock instructions to the model in a desktop integration check used 130 prompt and 255 continuation positions, ending at the 256-token cap with an empty visible reply. We changed the interactive fallback to include the actual local weekday, local date and UTC instant from the same clock read. The form then displayed **“Today is Monday, December 7, 2026.”** through ordinary Inkling, with 71 prompt positions, 204 continuation positions and an end-of-generation stop. The measured request took 3.98 s. This is one live integration result. Fixture and benchmark requests retain the original policy, so these checks are outside every metric below. The native stage records which clock policy was used. [Initial desktop trace](desktop-live-smoke.json) · [Grounded desktop trace](desktop-live-grounded.json)

## Frozen experiment

- The learning set supplied 80 calendar requests with program labels and 16 negative utterances. Three CPU linear classifiers score domain, temporal reference and output format. Reference and format received span-level supervision. Binding uses a finite vocabulary, explicit zone and date parsing, confidence and margin gates. Calendar functions, type signatures, gates and planner were written by the researchers. The teaching programs determine which fragments are available and which connections have been observed.
- Five primitives cover local date, explicit date, calendar-day shift, ISO rendering and weekday-plus-ISO rendering. Four distinct complete programs and five junctions occurred in training. The typed planner can connect the output of a known fragment to the input of another when the values and requested fields are compatible. Removing permission to make a new junction is the whole-program ablation. The graph is frozen through evaluation. An abstention transfers the original request and clock to ordinary Inkling. Online admission from fallback and reuse of numerical activations remain open experiments.
- The corpus has eight requests across four wording families for the held-out program, four positive controls drawn from known program shapes, and eight required abstentions. The two New Year city probes were announced in advance. Two other cases cover leap day. The remaining held-out families cover daylight-saving boundaries and another year boundary. Paired city prompts share wording, so the eight probes are not eight independent forms of generalization. The English output contract is ISO date or English weekday followed by comma, space and ISO date.
- Test prompts, instants, zones, target strings and the 12-request native subset were fixed before scoring. The fixture digest is checked on each benchmark run. An independent GNU date calculation verifies the annotated outputs. The router sees text without the clock value. The planner reads the supplied clock at execution. Whole-answer controls draw from training answers at an earlier instant. The desktop restores the frozen bank from disk. The evaluation script rebuilds it from the teaching data and records its fingerprint before and after testing. [Frozen cases](../../../benchmarks/moc-calendar-v1.json) · [Frozen bank](../../../benchmarks/moc-calendar-bank-v1.json) · [Runner and oracle](../../../scripts/bench-moc.py)

## Correctness and ablations

| Method | Held-out correct / 8 | Known correct / 4 | Required abstentions / 8 | Wrong accepts across all 20 |
|---|---:|---:|---:|---:|
| Learned linear router and typed composer | 4 | 2 | 8 | 0 |
| Same router restricted to complete training programs | 0 | 2 | 8 | 0 |
| Same router and predefined calendar executor | 4 | 2 | 8 | 0 |
| Lexical rules and typed composer | 6 | 4 | 8 | 0 |
| Quantized pooled encoder and typed composer | 2 | 0 | 8 | 0 |
| Exact whole-answer lookup | 0 | 0 | 8 | 0 |
| Nearest whole answer | 0 | 0 | 8 | 6 |

The learned composer accepted both New Year and both leap-day cases. Both “following day” cases failed the reference margin. In both “identify” cases, the binding guard flagged unresolved words. Two requests for a familiar program were classified as non-calendar. The four held-out successes all used the same new junction. This shows runtime composition with hand-supplied semantics. The fixed executor tied it and the rule-based recognizer had greater coverage, which makes recognition the first error source to examine. Zero wrong accepts among six accepted requests gives limited evidence about false positives on open-ended traffic. [Per-case reasons and router work](frozen-graph.json) · [Post-primary compact encoder comparison](encoder.json)

## Neural work, latency and memory

The paired workload contains ten scorable calendar requests and two negative cases. Both paths used the same prompts, reference instant, zone and output contract. Ordinary Inkling received the instant and timezone in a system message. The graph received them as typed inputs. The template's independent wall clock was disabled for the controlled requests. The patched server ran its ordinary control mode with exact replay and prompt caching disabled, greedy sampling, seed 42 and a 256-token cap. The model was resident. The 12 ordinary controls ran as a block after warmup, followed by the matched hybrid workload. These are paired cases, with one observation per case per route.

| Measured across 12 matched requests | Ordinary Inkling | Hybrid |
|---|---:|---:|
| Evaluated prompt positions | 1,649 | 964 |
| Evaluated continuation positions | 3,060 | 1,785 |
| Total Inkling positions | 4,709 | 2,749 |
| End-to-end median | 4,767.52 ms | 4,778.65 ms |
| End-to-end p95 | 4,875.99 ms | 4,879.31 ms |
| Exact visible calendar answers / 10 | 0 | 5 |

Five requests took the graph route and seven used Inkling. All 12 ordinary controls and seven hybrid fallbacks reached the original cap before yielding visible text. A larger-budget follow-up kept the original results intact. Los Angeles completed correctly with 562 sampled tokens in 9.46 s. Tokyo reached 1,024 tokens in 17.32 s without a visible answer. Correctness under the smaller budget and the resulting row savings depend on this model and harness. [Ordinary request records](ordinary.json) · [Paired results](frozen-graph.json) · [Budget sensitivity](native-1024.json)

The **Inkling position reduction was 41.62%**. True neural-computation avoidance, defined as one minus total hybrid neural operations divided by total baseline neural operations, needs comparable arithmetic counters for the router and Inkling. Prefill and decode positions can have different costs. Neural-operation NCAR is unmeasured. The warm CPU-only composer, including abstentions and stage trace construction, had a median of 0.03565 ms and a p95 of 0.09207 ms over 240 executions. The first held-out graph execution took 0.791 ms after 41.83 ms for fitting and construction. UI rendering, persistence and native fallback are outside these CPU-only numbers. The paired end-to-end timings include fallback. [Timing scopes and samples](frozen-graph.json)

The compact serialized graph occupied **1,012 bytes**, the linear router **5,369 bytes**, and the complete artifact with teaching provenance **29,417 bytes**. Its fingerprint was identical before and after exposure. In a separate fresh Python process, RSS was 21,376 KiB before construction, 22,784 KiB after fitting and 23,296 KiB after 256 queries. These are whole-process readings. The isolated timing study measured median routing at 17.91 μs, binding at 39.59 μs and planning at 3.89 μs for the Tokyo anchor. Across teaching-set prefixes from 1 to 96 rows, serialized graph size grew from 381 to 1,012 bytes. Only five primitive types appeared. Larger-graph lookup costs are still unknown. [Memory and timing samples](graph-memory.json) · [Teaching-set size sweep](bank-growth.json)

## What was measured inside Inkling

A separate C++20 diagnostic replayed the exact 136-token prefix from the Tokyo control and one recorded continuation on the RTX 4070. It captured each visit's residual output and selected expert IDs using llama.cpp graph callbacks. The model has 24 physical transformer blocks. Six early blocks, three passes over twelve middle blocks, and six final blocks give 48 logical visits per phase. Each of the 96 observed residuals contained 2,304 values at the selected token position. All 96 expert selections contained eight distinct IDs from the 128 available. The final prompt position predicted token 200001 and the following decode predicted 200008, matching the original record.

For physical block 8 on the decode token, visits 9, 21 and 33 produced RMS amplitudes of 1.21177, 1.28571 and 1.80982. Weights can be shared across passes while activations and expert selection change. The inspector also reads tensor shapes, stored weight sizes and quantization types from the installed GGUF. Per-visit timings for normal chat and live activation streams for arbitrary prompts are still unmeasured. The diagnostic synchronizes device reads, so its instrumented durations have a different scope from the serving benchmark. [Exact diagnostic input](transformer-input.json) · [Numerical capture](transformer-reference.json) · [Probe source](../../../native/diagnostics/inkling-reference.cpp) · [Backend log](transformer-probe.log)

## Reproduction in WSL

Ubuntu 20.04.6 WSL2, i5-14400F, RTX 4070 with 12,282 MiB reported device memory, Python 3.12.16 and C++20. The engine is llama.cpp b12622 at `19bc41dbb41e858eebc269b49ccdec1f0d28880c`, and the checkpoint is Inkling-2-Mini-8GB-32K GGUF with SHA-256 `b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699`. The calendar prototype runs on CPU in Python. The fallback engine, exact replay hook and tensor diagnostics run in native code. The server uses one slot and a 2,048-token context. [Environment](environment.txt) · [Native build and engine details](../2026-12-06-native-path/README.md)

From the repository root, open the desktop with `bash scripts/launch-path-desktop.sh`. The launcher starts the native service if needed. In a second WSL shell, run the following with that service ready and idle. Use a new output directory for each replication.

```bash
cd ~/projects/anpm
out=$(mktemp -d /tmp/anpm-moc-XXXXXX)
bash scripts/dev.sh check
bash scripts/dev.sh run python scripts/bench-moc.py --native-control-only --output "$out/ordinary.json"
bash scripts/dev.sh run python scripts/bench-moc.py --repeats 12 --native-reference "$out/ordinary.json" --output "$out/frozen-graph.json"
bash scripts/dev.sh run python scripts/bench-moc-encoder.py --output "$out/encoder.json"
bash scripts/dev.sh run python scripts/bench-moc-supplement.py --memory-output "$out/graph-memory.json" --native-output "$out/native-1024.json"
bash scripts/dev.sh run python scripts/bench-moc-bank.py --output "$out/bank-growth.json"
```

To reproduce the archived numerical capture, use an otherwise idle GPU. On the study machine the service and diagnostic used the GPU separately. Restart the service after the capture. The diagnostic builds into the WSL user cache.

```bash
(
  set -e
  systemctl --user stop anpm-native
  restore_native() {
    systemd-run --user --collect --unit=anpm-native --working-directory="$PWD" \
      /bin/bash "$PWD/scripts/dev.sh" run python scripts/inkling.py serve \
      --anpm-store "${XDG_STATE_HOME:-$HOME/.local/state}/anpm/native-paths.anpm"
  }
  trap restore_native EXIT
  bash scripts/run-moc-probe.sh docs/experiments/2026-12-07-moc/transformer-input.json "$out/transformer-reference.json" > "$out/transformer-probe.log" 2>&1
)
```

The final release and sanitizer CTest runs passed all four groups, including the binary environment check. Python discovery passed all 32 tests with WSLg present. The two city buttons, real native fallback, 48-visit selector, captured statistics and legacy mode were also exercised on this machine. From the repository root use `sha256sum --check docs/experiments/2026-12-07-moc/SHA256SUMS` to verify the study artifacts and the final implementation files. [File checksums](SHA256SUMS)
