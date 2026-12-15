# Recognizing all requested tasks in compound prompts

A person might ask to read a dial in an image, subtract two readings, and write a script that logs the result. The router must recognize all three actions for that request to count as correct. This study measures that recognition and the CPU cost paid per prompt. The separate admission system decides whether an executable procedure can answer.

## Question and scoring

The previous mixed-label observer missed the complete task set on each of the six compound prompts in the 16-case follow-up. Their prompts and labels were already public during development of this revision. Both that follow-up and the original 30-case panel therefore serve as development data. The tables use exact equality of unordered label sets. A missed action, an extra action, or abstaining on a labelled request each loses the whole point.

An independent evaluator locked another 24 English prompts at 09:54:48 UTC on December 7, 2026, before the new model was frozen. The evaluator withheld their texts and annotations from the trainer. The primary endpoint is exact match on the six new compound requests. The other three groups contain six singleton requests, six requests requiring abstention, and six scope contrasts. Both observers saw identical inputs at evaluation time. The audit suite and the development panels are intentionally small and researcher-authored.

## Measurements

| Exact task sets | Previous mixed observer | Frozen span observer |
|---|---:|---:|
| Six known compound requests | 0/6 | **6/6** |
| Original development panel | 13/30 | 30/30 |
| Follow-up development panel, including the six targets | 7/16 | 16/16 |
| Six independent compound requests | 1/6 | **3/6** |
| Six independent single-task controls | 4/6 | 4/6 |
| Six independent abstention controls | 5/6 | 6/6 |
| Six independent scope contrasts | 3/6 | 4/6 |
| All independent requests | 13/24 | **17/24** |

A post-evaluation overlap check found no normalized duplicate prompts against either training corpus. One negative control (N03) did reduce to the same v2 content-word features as a teaching example. Excluding it changes the full-audit comparison to 12/23 versus 16/23. The primary compound comparison stays at 1/6 versus 3/6. The original v1 inference source and the v1 compatibility loader also agreed on every audit case.

The new observer correctly recognized reading a battery label and calculating how many units supply 720 Wh. It missed the live-price lookup and arithmetic in the museum ticket request, the arithmetic in the remaining-tank-volume request, and the HTML artifact in the bike-dock request. On that last case it also added an unnecessary compute label. Across the entire independent set it detected just one of six required computations. It detected all four required image-inspection labels. These are task labels on text describing images.

| Cost measured on the same 46 development prompts | Mixed observer | Span observer |
|---|---:|---:|
| Warm CPU median, 1,840 calls per observer | 36.79 µs | 77.55 µs |
| Warm CPU p95 | 55.06 µs | 141.40 µs |
| Serialized bank | 19,603 B | 36,006 B |
| Traced Python memory retained after construction | 163,543 B | 188,238 B |
| Peak traced Python memory during construction | 186,239 B | 230,493 B |

The RTX 4070 served a separate live check through the same request function the WSLg desktop calls. For the 175 °C prompt the observer reported both compute and explain. Starting with an empty isolated admission store, ordinary Inkling generated **347 °F** and the conversion steps in 4,675 ms with 68 prefill and 217 decode positions. All 285 positions were evaluated. This run demonstrates correct fallback after recognition. It supplies no evidence of avoided Inkling computation on compound requests.

## How the observer works

The previous observer scored the prompt as one bag of words and adjacent word pairs. The new observer finds candidate clauses, scores six learned heads per clause, and takes the union of labels crossing the threshold. Evidence includes character offsets and the text contributing to each decision. The final offline fit used 88 original examples, 133 additional labelled clauses, and 45 short commands and background statements. At a threshold of 0.55, the 221-example content-word version scored 5/6 on the development targets and the 266-example version scored 6/6. The latter uses 1,658 vocabulary entries and 9,948 bytes of signed 8-bit weights. Fitting took 268.16 ms with one OpenBLAS thread on the i5-14400F. A second fit reproduced the bank byte for byte. The classifier reports requested actions. Argument binding and dependencies between those actions would require separate supervision and evaluation. A live request can teach ANPM a validated procedure independently of the observer’s weights.

## Reproduce in WSL

From the project root, start the ordinary Inkling service if it is not already running. The live check uses a temporary admission database and leaves the desktop history alone.

```bash
cd ~/projects/anpm
bash scripts/launch-path-desktop.sh --server-only
out=$(mktemp -d)
bash scripts/dev.sh run python scripts/train-task-spans.py --model-output "$out/candidate.json" --fit-report "$out/fit.json"
cmp "$out/candidate.json" benchmarks/moc-task-spans-v2.json
bash scripts/dev.sh run python scripts/bench-task-router-six.py --output "$out" --live
# Read the recorded freeze identities to reproduce the independent comparison.
bank=$(python3 -c 'import json; print(json.load(open("docs/experiments/2026-12-07-router-six/independent.json"))["runs"]["candidate"]["model_sha256"])')
runtime=$(python3 -c 'import json; print(json.load(open("docs/experiments/2026-12-07-router-six/independent.json"))["runtime_sha256"])')
bash scripts/dev.sh run python scripts/evaluate-router-blind.py --candidate-sha256 "$bank" --runtime-sha256 "$runtime" --output "$out/independent.json"
bash scripts/dev.sh run python scripts/report-task-router-six.py "$out"
```

In the desktop, select **Benchmarks → Compound task recognition** to compare metrics. Select **Experiments → Cases → Independent primary** to see all six unseen compound prompts. Choose a row for the prompt, expected and observed labels, and prior prediction. The **Method** and **Source files** tabs expose the study protocol and underlying evidence. [Benchmark screenshot](desktop-benchmarks.png) · [Case inspector screenshot](desktop-experiments.png)

All 52 Python regression tests passed. All four CTest groups passed in both Release and Debug with sanitizers. The benchmark and case inspector were also exercised in WSLg at 1280 × 825. Verify the original files from the repository root using `sha256sum -c docs/experiments/2026-12-07-router-six/SHA256SUMS`.

The fit should reproduce the model bank byte for byte on the recorded environment. Timings vary between runs. The benchmark warms both models on the same 46 prompts, shuffles prompts with a fixed seed over 40 rounds and alternates which model is timed first. The timer covers the whole observer call including evidence assembly. Memory is reported as serialized bank bytes and incremental traced Python allocations from constructing each observer with its bank already in memory. These measurements exclude the Tk app, GPU and model-server process.

[Training and ablation](fit.json) · [Paired development cases and timings](development.json) · [Independent evaluation, predictions and per-label counts](independent.json) · [Live Inkling trace](live.json) · [Desktop benchmark data](desktop-study.json)
