# Can ANPM recognize the same two-item purchase in different words?

In the first teacher-disconnected test, ANPM recovered all eight previous misses. It answered six of eight independently written purchases, up from two before training. It issued zero wrong prices, and deferred on all 22 earlier controls and all eight new controls. After the independent test, we taught the two misses and repaired a loss of verified buyer information in the compiler. The personal ANPM now solves all eight on repeat. Phase 3 stayed at source 128.

## Which results measure generalization?

| Offline requests | Previous reader | After teaching the previous misses | After teaching the two new misses with the code frozen | After the compiler repair |
|---|---:|---:|---:|---:|
| Previous eight misses | 0/8 | 8/8 | 8/8 | 8/8 |
| Independently written purchases | 2/8 | **6/8** | 7/8 | **8/8 on repeat** |
| Earlier eight purchases | 4/8 | 6/8 | 6/8 | 6/8 |
| First four purchase questions | 3 prices, 1 clarification | 3 prices, 1 clarification | 3 prices, 1 clarification | 3 prices, 1 clarification |
| Original 22 controls deferred | 22/22 | 22/22 | 22/22 | 22/22 |
| New controls deferred | 8/8 | 8/8 | 8/8 | 8/8 |
| Six developer-written follow-ups | — | 0/6 | 2/6 | 4/6 |
| Their matched controls deferred | — | 6/6 | 6/6 | 6/6 |

The new panel and its expected item relationships were sealed before training. An evaluator kept the questions out of the teacher's and implementers' inputs until nomination. **6/8 is the first independent result.** Only after scoring did U05 and U07 become teaching examples. The follow-ups are deliberate substitutions and recombinations made after opening the exam, held out of all lessons. The first two change goods and numbers, and the next two change which line owns the price or how the question is asked. All four worked. Two that rephrase additional parts of the situation still require the teacher. The small, related cohorts give limited evidence about other purchases.

A correct price requires exact source spans and values for both quantities, the owner and basis of the supplied price, the total and the requested item. Missing inputs, unknown charges, mismatched packages, bundle prices and extra requests can all invalidate the calculation. An offline deferral means the normal route would need Inkling. The offline runs use a separate Linux network namespace, a disabled teacher adapter and a socket audit. Each case starts a new conversation with the same persistent pathways. The personal checkpoints reproduced all 58 primary decisions, bound inputs and answers after reopening. [Independent evaluation](evaluation/README.md) · [Primary records](evaluation/final-scores.json) · [Personal replication](verification/personal.log)

## What caused 0/8?

Supplying the annotated operands made the existing arithmetic graph solve all eight. The earlier language reader recognized just 11 of the 24 clauses. It lacked reliable connections between different ways of naming the buyer, goods, count, unit of price and requested quantity. Even the old teaching worker could qualify only four of the eight. In one case, three pies and three loaves had equal counts. In another, the price referred to paint by the tin. A literal number or either noun alone was insufficient to determine who owned the price.

For the eight purchase examples Inkling supplied the answer, source spans and readings of counterfactual prompts. ANPM changed quantities and prices, exchanged the priced and requested goods, and tested a different price basis. The worker required agreement between those responses and the existing numerical graph. It learned currency denominations, singular forms and container references from evidence. It also elicited and relabelled purchase language in mixed batches. It retained 189 lexical entries and 41 contextual entries, some of which overlap. The teacher proposed all purchase vocabulary for this study. The researchers supplied the role types, general grammatical constraints, contrast tests and numerical verification policy. No purchase-specific sentence or synonym was entered by hand into the router. [Acquisition failures and repairs](acquisition/README.md) · [Teacher vocabulary](semantics/lexicon.json)

## What runs on a new question?

```mermaid
flowchart TD
    Q[New purchase request] --> C[Identify amounts and quantities in the original text]
    C --> W[Try previously verified sentence and clause structures]
    W -->|incomplete| R[Connect named goods to their rates and to the question]
    W -->|complete| V{One complete assignment and applicable scope?}
    R --> V
    V -->|yes| G[Execute the existing receipt graph and check the amount in cents]
    G --> A[Return price and inspectable source spans]
    V -->|no| D[Clarify when supported or ask Inkling]
    D -->|eligible teacher answer| T[Check source and changed examples in the background]
    T --> P[Recheck earlier lessons and controls before publishing]
```

For the fresh bagel question the reader attached $3.50 to each of three coffees, $17.50 to the entire purchase and the requested individual price to four bagels. The seven-byte program computed ($17.50 − 3 × $3.50) ÷ 4 = $1.75. The procedure has the same identity in all arms. The new information teaches the reader how to supply inputs to that procedure. Inkling's weights are frozen. This study measures reuse of a learned numerical program, without capturing or reusing transformer activations.

Ablation on the already-opened panel helps locate the gain. Using the same 62 lessons, sentence and clause matching alone answered 2/8 fresh questions. Adding the relationship reader raised that to 5/8. Enabling the contextual vocabulary raised it to 6/8. The development prototype initially mistook a group price for a unit price and a partial bill for a complete total. Requiring selectors to attach to the right named item and checking completeness removed 11 incorrect acceptances on that grid. The nominated and deployed versions each passed 37 eligible and 364 adverse development cases. [Ablation](semantics/ablation.json) · [Initial failures and final checks](reader/README.md)

## What happened after the two fresh deferrals?

The ordinary qualifier learned the pickup of stamps and cards directly. Inkling identified “Our club” as the buyer of tickets and programs and validated two participant substitutions. The compiler created a buyer slot, then omitted its name because it started with a possessive. We now retain the whole verified multiword name. A source withheld during a successful batch receives its own withheld status. A new control for an identical serving image can be persisted on SSD without allocating another generation.

Offline recompilation of the same signed evidence gave $11.00 per ticket and $2.80 per card. Follow-ups gave $10.00 per helmet, $3.75 per folder, $5.00 per banner and $3.25 per muffin. A new buyer description and a more extensively reordered purchase still deferred. Each control changing the basis, completeness or requested quantity deferred as well. [Unmodified worker and repair](recovery/README.md) · [Follow-up cases and verified roles](evaluation/recombine/coached.verified.json)

The independent grader's ordinary English plural heuristic misread “pies” and later “cookies”. Both flags, original spans and amounts are preserved. The grader verified the literal singular plus s in the follow-up set. These adjudications only affect the scoring of noun references. [Original exam flag](evaluation/reserve/final.pre-adjudication.grades.json) · [Follow-up flag](evaluation/recombine/taught.grades.json) · [Follow-up grading](evaluation/recombine/score.py)

## Time, training work and storage

| Same standalone prompt, first nominated reader | Inkling only | Warm ANPM only | Inkling positions on the two routes |
|---|---:|---:|---:|
| One rack, previously missed | 2.710 s | 2.631 ms | 243 / 0 |
| One bagel, first independent test | 3.798 s | 4.207 ms | 317 / 0 |

Each native measurement used the second identical bypass. The server reported no reused prompt positions. ANPM timings are the median of five ordinary warm requests after one warm-up. Inkling wrote a short explanation. ANPM returned the price and an inspectable trace. The large latency difference applies to these two solved questions. Deferred cases have only a decision time when the teacher is disconnected. [Desktop comparison](evaluation/native/matched-unseen.png) · [Matched measurements](matched/)

Training before the exam consumed 291 Inkling calls and 163,900 evaluated positions. The two post-exam lessons consumed another 34 calls and 10,766 positions. The total was 325 calls and 174,666 positions, including 2,909 positions for the ten original answers. Existing curriculum evidence was reused. Earlier curriculum costs and the timing controls are separate. The extra verification and vocabulary acquisition make initial training expensive. Training used the 10% available-memory floor. [Primary cost ledger](acquisition/study-native-census.json) · [Follow-up cost ledger](recovery/incremental-cost.json)

| Data scope | Before | First nomination | Deployed after coaching |
|---|---:|---:|---:|
| Active compressed purchase reader | 6,444 B | 8,747 B | 8,888 B |
| Complete packed C++ serving index | 196,215 B | 207,226 B | 218,413 B |
| Existing numerical program | 7 B | 7 B | 7 B |
| Verified purchase sources | 54 | 62 | 64 |

The index includes prior generations and one additional immutable checkpoint per promotion. All 102 original checkpoints retained their hashes. Unpacked Python objects, the teacher, desktop and SSD evidence are outside that packed-index measurement. The two personal activations matched their nominated payloads exactly. [First activation](reader/activation.json) · [First memory measurement](memory.json) · [Second activation](recovery/fixed-activation.json) · [Second memory measurement](recovery/memory.json)

## Reproduce in Ubuntu-20.04 WSL

Use the checkout's pinned environment. The recorded teacher was the local Inkling 2 Mini on the RTX 4070 through llama.cpp. The original serving modules are archived with a hash manifest for exact reproduction of the first nomination. The second nomination's manifest identifies the compiler repair. Use a new arm name for each repeat.

```bash
cd /home/david/projects/anpm
export PYTHONPATH="$PWD/scripts:$PWD/tests"
D=docs/experiments/2026-12-14-purchase-relations
bash "$D/evaluation/run.sh" replicate-current "$HOME/.local/state/anpm/pathways"
unshare -Urn bash scripts/dev.sh run python "$D/reader/verify_release.py" replicate-current "$D/recovery/fixed.json"
```

The full Python regression run passed 782 tests. Release and sanitizer CTest each passed all seven. [Sealed source archive](reader/sealed-code.tar.gz) · [Primary nomination](reader/sealed-production.json) · [Final nomination](recovery/fixed.json) · [Python tests](verification/final-python.log) · [Release](verification/check.log) · [Sanitizers](verification/sanitize.log)
