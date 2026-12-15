# Which Inkling experts did six public prompts exercise?

A CUDA reference run fed the 8GB-32K checkpoint the 385 rendered prompt tokens and 1,710 consumed answer tokens recorded by the ordinary Inkling server. Every token position visited 48 blocks and selected eight experts at each visit. Across 804,480 selections, 3,021 of 3,072 physical layer/expert pairs and 5,863 of 6,144 logical visit/expert pairs were observed. The reference run used the ordinary teacher's exact token sequence and an empty context for each example.

| Positions included | Positions | Physical layer/expert pairs | Logical visit/expert pairs |
|---|---:|---:|---:|
| Rendered prompts only | 385 | 2,847 / 3,072 (92.68%) | 5,298 / 6,144 (86.23%) |
| Consumed answer tokens only | 1,710 | 2,983 / 3,072 (97.10%) | 5,726 / 6,144 (93.20%) |
| Both, taking the union | 2,095 | 3,021 / 3,072 (98.34%) | 5,863 / 6,144 (95.43%) |

Physical coverage counts each expert index within its bank of weights. The checkpoint has 24 such banks with 128 experts each. For example, selecting expert 7 in two different weight blocks counts twice. Selecting expert 7 on two passes through the same weight block counts once in physical coverage and twice in logical coverage. The checkpoint's three passes through 12 core layers account for the 48 logical visits. Every reported pair was read directly from a top-eight routing tensor. Selection frequency ignores routing magnitude, activation values and experts outside the selected eight. Chat formatting contributes to prompt coverage.

## What each additional example contributed

The prompt and decode columns give physical pairs first observed at that point in the manifest order. Differences in the lengths of questions and answers matter. The second conversation added five new pairs while processing the question and fifty while consuming the answer. The final coding example added fifteen across both phases.

| SmolTalk example | Prompt positions | Decode positions | First seen during prompt | First seen during decode | Physical pairs so far | Logical pairs so far | Next-token disagreements |
|---|---:|---:|---:|---:|---:|---:|---:|
| everyday-conversations-0000 | 15 | 53 | 1,202 | 871 | 2,073 | 3,514 | 0 |
| everyday-conversations-0001 | 14 | 52 | 5 | 50 | 2,128 | 3,634 | 0 |
| metamathqa-50k-0000 | 49 | 231 | 297 | 239 | 2,664 | 4,822 | 2 |
| metamathqa-50k-0001 | 143 | 612 | 134 | 102 | 2,900 | 5,488 | 5 |
| self-oss-instruct-0000 | 106 | 370 | 78 | 28 | 3,006 | 5,802 | 5 |
| self-oss-instruct-0002 | 58 | 392 | 1 | 14 | 3,021 | 5,863 | 6 |

Twenty-seven physical pairs appeared just once and 51 went unobserved. Across all logical pairs, 107 appeared just once and 281 went unobserved. Seeing an expert once tells us that the gate selected it for one numerical state. What ANPM can execute must be measured separately with changed inputs, independent checks and a teacher-bypassed or fallback-accounted test. The 98.34% value therefore has a narrow denominator. It says nothing quantitative about the fraction of Inkling's skills that ANPM has learned.

## Acquisition and reproducibility

The native observer recorded exact input and generated IDs, the numbers of evaluated prompt/decode rows and the teacher's output. The separate diagnostic loaded the same SHA-256-verified GGUF under the pinned upstream engine revision `19bc41dbb41e858eebc269b49ccdec1f0d28880c`. The callback read every row of the actual `ffn_moe_topk-<cache index>` tensor as eight I32 indices, checked bounds and uniqueness, and verified the number of observed rows at each of 48 visits. The reference used one sequence, a 2,048-token context, 16-token prompt microbatches, one-token decode batches and four CPU threads with GPU offload on the RTX 4070. Histogram storage retains the counts per expert, example, phase and visit. Within-phase token order and expert co-selection patterns cannot be reconstructed from these counts.

The reference greedily predicted the same next token as the teacher on 6/6 prompt ends and 1,692/1,710 decode positions (1,698/1,716 overall). At each of the 18 differences it still consumed the original teacher token on the following step. The trace describes that teacher-forced reference trajectory. The serving engine did not expose its expert IDs, so their equality between the two runs could not be checked. The final emitted token needs no additional input evaluation to report the answer. Timing for serving comes from the original observations, since the reference inserts synchronization and host copies.

The 10% reserve covered the Windows host, WSL and applicable cgroups throughout acquisition. Across 97 samples the minimum free share was 19.155% on Windows and 83.895% in WSL. The initial service restart hit a temporarily occupied port. The retry restored the native observer, and its health endpoint returned OK. The re-run wrapper now waits for the local port to become available before restoration.

From the WSL checkout, use a new destination directory for an independent capture. Schedule an idle window for the local native server. The wrapper pauses the identified observer, runs the RAM-supervised diagnostic and restores the service.

```bash
study=docs/experiments/2026-12-07-public-curriculum
ref=$(mktemp -d)
model="$HOME/.local/share/anpm/models/Inkling-2-Mini-8GB-32K.gguf"
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$ref/prepare-ram.json" -- \
  python scripts/corpus_expert_audit.py prepare benchmarks/external-curriculum/smoltalk-pilot-v1.json \
  "$study/observations" "$model" "$ref/inputs.json"
bash scripts/profile-smoltalk-experts.sh "$ref"
```

For a CPU-only verification of the recorded histograms, execute the following in the checkout.

```bash
ref=docs/experiments/2026-12-07-public-curriculum/expert-exposure
out=$(mktemp)
bash scripts/dev.sh run python scripts/corpus_expert_audit.py summarize "$ref/raw.json" "$ref/inputs.json" "$out"
cmp "$out" "$ref/summary.json"
```

The files [inputs.json](inputs.json), [raw.json](raw.json), [summary.json](summary.json) and [acquisition-ram.json](acquisition-ram.json) hold the source bindings, actual counters, independent aggregation and RAM-watch result. The summary's per-phase totals pool each phase independently, while its per-example first-seen counters accumulate both phases in manifest order.
