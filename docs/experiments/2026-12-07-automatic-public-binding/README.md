# Can Inkling teach ANPM how a percentage question binds to a pathway?

**Five of eight public questions produced verified language bindings without a person labelling any source spans.** Compared with the existing percentage binder, the trained router answered three more supported questions on an independently written panel. It also made two wrong acceptances on that panel and two more on a separate deployment check. The experimental router was archived and withheld from default inference.

## What counted as learning

The same frozen Inkling checkpoint received the original public question and a common instruction to quote its starting quantity, rate, unit and requested result, select an operation, and supply a numerical answer and equation. The public reference scalar stayed in the validator. Each proposed binding had to agree with the original text and a unique operation consistent with the public reference. The equation then had to prove the operation for varying base and rate. Accepted originals faced two further independent Inkling calls. One substituted new numbers in their original positions. The other changed the requested result while preserving the scenario.

Only evidence from authenticated original wording could teach a serving rule. Counterfactual questions checked the proposal. They did not seed training phrases. The fitted router combines predefined word families with literal action and question phrases extracted from qualified examples. Literal and percentage-unit recognition, the set of possible operations and the polynomial proof procedure were supplied by the experiment. The system reused the personal store's existing numerical graphs for these operations. No new numerical contract was added. [Learner and proof method](learner-method.md) · [Training protocol](../../../benchmarks/public-binding/protocol-v1.md)

## Why these public sources

OpenAI GSM8K contains natural word problems with final numeric answers. DeepMind AQuA-RAT supplies algebra problems with independently identified correct options. The importer verified the pinned sources, sampled their training splits, extracted the answer scalar separately and stripped worked answers and choices from the teacher inputs. Matching four source categories per corpus kept the acquisition small. All eight selected questions concern money, which limits cross-domain transfer. The previous manually annotated subscription problem was excluded. No train/evaluation pair matched exactly when numbers were masked. [Source selection and licenses](source-method.md) · [Overlap audit](split-overlap.json)

## Source comparison on fresh wording

Each arm started with the same RAM-store percentage graphs. No arm accessed the personal learned-order router or other task domains. Every check used the actual graph output, its unit, and the bound base, rate and requested operation. An arm could decline and leave the request to normal inference. A false acceptance is an incorrect answer delivered by the graph. The 10 guards have a correct decision to defer. There were 12 supported cases, with changed data, goals and phrasing. Two price cases share their wording and use different values.

| Language evidence | Qualified source examples | Training positions | Correct ANPM answers / 12 | Guards incorrectly accepted / 10 | Correct answers per 1,000 training positions |
|---|---:|---:|---:|---:|---:|
| Before training | 0 | 0 | 0 | 0 | Undefined |
| GSM8K | 3 / 4 | 8,891 | 3 | 2 | 0.337 |
| AQuA-RAT | 2 / 4 | 8,954 | 3 | 2 | 0.335 |
| Both sources together | 5 / 8 | 17,845 | 3 | 2 | 0.168 |

Both sources produced the **same three correct serves and the same two wrong accepts**. The two corpora had the same predeclared ceiling and independently consumed nearly equal actual positions, with ten calls apiece. All incomplete and rejected training calls are included. The pooled numerator counts unique evaluation cases once. There is no evidence of a source advantage from the third decimal place. The numerator is a count of this frozen panel's correct answers, so comparisons across studies require the same panel or an explicitly normalized design. [Scored arms and numerical traces](evaluation.json) · [Artifact seals and original graph inventory](seal.json)

The initial check admitted 3/8. While only training data were visible, we added a typed parser for a unit written beside the true base literal and a way to retain a verified source phrase outside the prewritten aliases. Rescoring those same saved calls admitted 5/8 with no new teacher traffic. The final three rejections were an incomplete inverse-price teacher response, a 50% loss for which the answer also equals the remaining quantity, and approximate tax wording outside the exact-price contract. [First qualification](qualification-strict.json) · [Final qualification](qualification.json)

## When correct arithmetic answered the wrong question

The learned router correctly handled a $160 coat with a 25% applicable discount, returning $120. It also returned $120 when the coat was explicitly excluded. Another answer applied a 25% share of blue designs as if it were a price reduction. Neither calculation had the required relationship between the rate and the purchased item.

The separate 10-case deployment panel contained three positives and seven guards. ANPM served two positives correctly and incorrectly accepted two guards. In one it applied a hat's offer to a scarf. In another it presumed the shopper had a voucher. Consequently the default desktop inference policy was retained. The previous ten numerical pathways still occupied 8,168 bytes of retained store RAM. The learned router's 343-byte binary, evidence for the five qualified source lessons, and study receipt survived a fresh process. The language checkpoint remains available under the study. [Deployment check design](../../../benchmarks/public-binding/deployment-check-v1.md) · [Publication decision](publication.json) · [Fresh-process check](restart.json)

## Time and workload

The twenty training requests consumed about 268.6 seconds of summed native request wall time on the RTX 4070. All requests used the pinned 8GB GGUF, 2,048 context, a single slot, temperature zero and disabled prompt reuse. The training output cap was 1,536. The minimum monitored fraction of available Windows physical RAM during original acquisition was 15.556%. The 10% reserve was enforced throughout. [Native identity](identity.json) · [Original collection monitor](originals-ram.json) · [Challenge collection monitor](qualification-ram.json)

| Fresh decision | Direct Inkling request | CPU routing, graph lookup and traced execution | Direct / graph Inkling positions |
|---|---:|---:|---:|
| $160 coat, 25% discount, asks price | 5.883 s | 0.331 ms, correct $120 | 476 / 0 |
| $84 coat, 12.5% discount, asks price | 10.117 s | 0.288 ms, correct $73.50 | 731 / 0 |

These are individual measurements. Direct Inkling time covers the independent full native client call. CPU timing includes both binder attempts, graph lookup and traced execution in the experiment worker. Desktop UI rendering, persistence, and normal inference after a deferral are outside the CPU timer. Two more direct controls were taken on deferred cases. Their CPU times measure the decision to defer. No complete hybrid fallback latency or FLOP-based avoidance rate is inferred from them. [Requests, outputs and timing scopes](controls.json)

## Next experiment

Teach and validate the **relationship between the quantity, the rate and the condition that makes the change apply**. Freeze paired examples with identical numbers and similar wording. Change only the affected item, an exclusion, whether a condition is satisfied, or whether the stated price is before or after the adjustment. Evaluate on new entities and new conditions and count wrong acceptances alongside correct transfer and teacher cost. Source selection can then prioritize examples that test a missing relationship.

## Reproduce and inspect

In the desktop open **Experiments → 6 · Continual pathway training → Learning percentage wording from public questions**. Paired timings, cases, measurements and method show the original and changed questions, accepted and rejected lessons, graph traces and comparison arms.

Run from the WSL checkout. The native control must be available on port 18769. Use a fresh study directory to preserve the published timing samples. Copy the published starting snapshot for an exact comparison as personal ANPM grows. On a resumed acquisition the trainer reuses durable observations identified by model, prompt, policy and source.

```bash
study=docs/experiments/2026-12-07-automatic-public-binding
repro=$(mktemp -d)
cp "$study/initial-memory.json" "$repro/initial-memory.json"
bash scripts/dev.sh run python scripts/prepare-public-binding.py
bash scripts/dev.sh run python scripts/train-public-binding.py --study "$repro"
bash scripts/dev.sh run python scripts/evaluate-public-binding.py evaluate --study "$repro"
bash scripts/dev.sh run python scripts/evaluate-public-binding.py controls --study "$repro"
bash scripts/dev.sh run python scripts/report-automatic-binding.py "$repro"
```

A CPU reproduction can copy the sealed acquisition records to the new directory under `observations/` before running the trainer. It checks the running teacher identity and uses the archived receipts. The native controls use real Inkling. Publication to personal memory is a separate command. [Python tests](unittest.log) · [Release CTest](ctest-release.log) · [Sanitizer CTest](ctest-sanitize.log)
