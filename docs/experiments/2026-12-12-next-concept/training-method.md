# Learning the comparison operation from Inkling

This study asks whether ANPM can fill one unresolved operation in a typed plan. The oven reading and a threshold are available. The open slot needs one of four operations: greater than, less than, greater than or equal to, or less than or equal to. The planner constructs the rest of the oven and retail request from the existing execution contracts. Its original observer does not have heads for these four distinctions. The default inference path keeps its existing binding behavior. The opt-in path runs only after deterministic binding has failed. [Capability scorer](../../../scripts/moc_next_concept.py) · [Integration in public inference](../../../scripts/moc_conditional_plan.py)

## Teaching and qualification

We wrote 60 candidate relational phrases before training, with 12 intended examples in each of four comparison classes and 12 intended counterexamples. The author supplied an independent adjudication for each. Inkling saw only the text, three changed readings (399, 400 and 401 °F) and a threshold of 400 °F. It classified each test reading as true or false, or identified an unsuitable predicate. Testing equality distinguishes strict from inclusive comparisons. The teacher saw six shuffled phrases per request. [Lesson text and reference labels](lessons.json) · [Acquisition script](teach.py)

The local frozen teacher used 10 control-mode calls in WSL. Temperature was zero, prefix caching was off and the model was permitted its remaining single-slot context. The RAM guard checked WSL, the Windows host and applicable cgroup limits. All ten calls terminated normally. Observed teacher cost was **1,913 prompt plus 8,316 decode positions**, **10,229 total**, across **167.12 seconds** of measured call wall time. Each receipt retains the exact submitted items, visible answer, counters and stage timing. The qualification rule independently mapped each ordered triple to its operator and required agreement with the reference adjudication. An equality-only triple (`010`) is outside the four monotone operators. Early parsing accepted only unpunctuated triples; replaying the saved receipts recognized comma-separated triples with identical boolean content. No teacher calls were repeated. All 60 lessons qualified. This budget was spent to select among a small, author-supplied operation inventory. [Raw observations and qualifications](training.json)

## What generalizes

The fitted model uses a fixed signed feature hash over the normalized cue, its words and ordered bigrams. The ridge fit has five outputs including abstention. Coefficients are quantized to signed 8-bit values. Two pairs of teacher observations collapse to the same cue after removal of present-tense framing and the explicit strictness qualifier. An unlabeled coverage list records which ordered cues have qualification evidence. At runtime, a witnessed cue needs a class score of at least 0.40, a margin of at least 0.20 over the runner-up, valid operands and full prompt coverage.

The fitter also scans the qualified examples for surrounding words that consistently transform the labels of both strict directions. Five such transformations were observed, including `… or equal to` and `not …`. A previously unseen complete predicate can be nominated when it has exactly one such decomposition around a qualified comparison with the right grammatical role. For example, Inkling labelled the standalone operator in “colder than”; separate examples established how “no …” changes both directions. The new phrase “no colder than” selected the inclusive lower bound. An extra negation, uncertain scope, malformed plan, conflicting units or a near-threshold score results in deferral. Whole strings, surface role grammar, confidence thresholds and the single-modifier limit are supplied controls. This study does not teach general conditional reasoning, establish safety for arbitrary language, or learn a transformer for next-concept prediction.

On the development recheck, all 60 training cues and four deliberately constructed new cue/modifier combinations gave their expected decisions. Of the 64 cases, 52 were accepted. Removing the learned weights while keeping input parsing, coverage and the modifier inventory unchanged made all 64 abstain. The independent evaluation is reported separately; development figures measure the implementation behavior. [Development diagnostics and costs](model-audit.json) · [Regression cases](../../../tests/test_next_concept.py)

## Cost and reproduction

The model file occupies **4,893 bytes**, including **2,560 int8 coefficient bytes**. Python objects reachable from the loaded parameter tuple occupied **11,237 bytes** on this interpreter. That count excludes imports, the regular-expression cache, request scratch, the cache index and allocator overhead. In a warm offline microbenchmark with 1,280 calls, the baseline-only binder took **4.39 µs p50 / 4.88 µs p95** and the nomination call took **58.91 µs p50 / 87.50 µs p95**. These timers exclude OCR, GPU inference and desktop painting. The opt-in fallback path incurs both binding and nomination work. [Frozen model artifact](model.json) · [Measurement and ablation](audit-model.py)

```bash
d=docs/experiments/2026-12-12-next-concept
out=$(mktemp -d)
bash scripts/dev.sh run python "$d/fit.py" --receipts "$d/training.json" --output "$out/model.json"
cmp "$out/model.json" "$d/model.json"
bash scripts/dev.sh run python "$d/audit-model.py" --output "$out/model-audit.json"
bash scripts/dev.sh run python -m unittest discover -s tests -p test_next_concept.py
```

For a fresh teacher acquisition, use `bash scripts/dev.sh run python "$d/teach.py" --output "$out/teacher.json"` with the existing local teacher service running. The model is opt-in via `ANPM_NEXT_CONCEPT_MODEL` pointing to the model file. Each attempted nomination records its cue, acceptance or deferral, scores, margin, model identity and applicable bindings. Both request-time plans and branch decisions are still checked by the existing typed scheduler.

## Exact teacher-cue dictionary control

After freezing the predictor and evaluating the public and guard panels, we added an ablation with a simpler representation. It stores the authorized class of each of the 58 normalized qualified cues directly. Both arms use the same whole-question frame, unit and slot guards, strictness check, typed scheduler and OCR. The dictionary has no coefficient scores and no learned modifier transformations. Its calls went through public `ask_moc` on an isolated checkpoint, stopping at the teacher boundary on deferral. The learned classifications and numerical outputs come from the existing frozen captures. [Case-by-case ablation](dictionary-control.json) · [Reproduction script](dictionary-control.py)

| Requests | Dictionary, correct local | Learned selector, correct local |
|---|---:|---:|
| Six independently written comparison requests | 5/6 | 5/6 |
| Five solvable post-freeze modifier combinations, three distinct predicate wordings | 0/5 | 5/5 |
| Sixth modifier diagnostic, deliberately uncertain wording | Deferred | Deferred |

On the six fresh requests, both arms served the same five and missed “falls below”. These six gains over the original binder can be fully accounted for by direct retrieval of known normalized predicate labels. In the separate diagnostic, the five local solutions used novel full predicates formed from recognized constituents. This establishes a difference from the exact dictionary on those cases. That diagnostic was chosen after inspecting the learned rules. It supplies no independent population estimate or advantage over a dictionary augmented by equivalent modifier rules.
