# Phase 3, public prompts 129 through 193

**Experiment 35 · Ubuntu WSL2 · 14 December 2026 JST.** We resumed from the growing personal ANPM. The goal was to measure what an ordinary fallback to Inkling teaches, identify the first missing relationships and repeat the test offline. The source is the prepared public curriculum. We make no claim about membership in Inkling's original training set.

## What we measured

Eight windows processed 64 eligible requests. We withheld one source before inference, ordinal 137, for weapon-related content. Progress is saved through **193**. The next eligible source to inspect is **194**. None of the earlier pathways was reset. The training supervisor retained the 10% minimum available memory policy. No model weights were updated. All model queries used the configured local Inkling 2 Mini.

Of 64 fully answered prompts, the background reviewer identified 56 missing verified bindings, four unclear requests and four compound tasks. One task did lead to new versions of two counting readers, without enabling a local answer to that task. A proposed lesson or a changed reader does not by itself count as a newly solved question. [Per-source categories and reasons](stream-miss-audit.md)

| Disconnected examination | Original prompt | Different wording and inputs |
|---|---:|---:|
| Immediately after the two streaming runs | 0/64 | 0/64 |
| After targeted lessons and follow-up coaching | 4/64 | 4/64 |

The four first interventions transferred to **1/4** paired variants before individual coaching. A separate examination of related requests first scored **3/14**. After teaching the eleven misses it scored **14/14** on repeat. All 16 accompanying controls deferred. Across the final 128 requests in the full stream, ANPM gave eight numerical answers and deferred 120 requests. Zero local answers were wrong. A disconnected deferral is an unanswered request.

[Original stream](stream-129-169.md) · [Next 24](follow-on/README.md) · [Independent exams](independent/README.md) · [128-request offline audit](final/README.md) · [Desktop study](evaluation/native/final-overview.png)

## Which conclusions can we draw?

The strongest result is transfer to different numbers after learning a precise relationship. Transfer to unfamiliar English remains limited. The supplied arithmetic language and validation policy are a substantial part of the result. We did not extract activations or an arbitrary procedure from the weights. Rewriting, passage comprehension and formatting together account for 37 of the 64 questions. Increasing the volume of these lessons without a verifier for their requested transformations is unlikely to teach ANPM the missing operations.

## Teaching after the first tests

- **131.** Which multiple of a divisor is greatest and *strictly* below the bound? Equality distinguishes competing rules. A bound of 20 and divisor of 4 give 16.
- **138.** Which two disjoint intervals should be subtracted from the full duration? The teacher must preserve the whole, the unit of both intervals and which portion the question asks for. [Initial lesson](interval/README.md), [two admitted phrasings](interval/coaching/README.md) and [ordinary queued learning](interval/post-exam/README.md)
- **145.** What is the units digit of a power? ANPM evaluates modular exponentiation, so it never constructs the potentially huge decimal expansion.
- **187.** If one item has a known price and another costs a multiple of it, what is their total? The first learned example establishes two numerical operands. On follow-up prompts, Inkling can also identify a written factor and its location. [Example of an executed link](independent/graphs/call-F187-3D.png)

### How an integer lesson is admitted

On a completed, compatible fallback, the background learner checks that the visible answer can be reproduced. Inkling identifies the requested operation and supplies the operands in order. Three changed-input solutions must distinguish the operation from specified competing programs. The first version of our vocabulary exercise often elicited the answer to the math problem instead of synonyms. We separated phrase authoring, classification and the practical consequence of each class. The new compiler requires evidence of a strict inequality and a specified decimal position. It discarded “not exceeding” and an unqualified “digit” even when teacher votes favored them. The verified language table and the numerical program are independent of the original input numbers.

The researchers defined the two families, the competing calculations, a narrow grammatical structure and the hypotheses to test. Inkling supplied the examples, role wording, operand order and independent answers. The program for strict multiples has seven postfix bytes. The units-digit program has four. These counts exclude the vocabulary table, record envelopes and the index. The supported inputs are bounded unsigned integers. The divisor must be positive and below the upper bound. The exponent must be positive.

### How a miss can acquire a link to an existing graph

When the general reader cannot consume the request, the next automatic qualification can replace the two integer spans by typed positions and retain a digest of the complete residual wording. The teacher proposes the order and target. New exercises independently change each operand. The controls demand equality, another digit, or the second purchase alone. Every worked answer has to agree with the correct result for the specific exercise, and the exercises must distinguish the target from competing operations. The guard stores one byte for the operation and permutation, plus an envelope and a typed connection. The arithmetic for both purchases is an ANPM graph with inputs for the first price and the factor, a multiply for the second price and an add for the total.

An additional learner handles an existing two-price graph when only one price is written in digits. The source has to quote a unique factor word, agree with two price interventions and produce a different, correct answer when that exact word is replaced. The binding stores the word index and factor in two bytes. Its remaining wording, **including that word**, is hashed. It can vary the price. A changed word or substantive wording requires its own verification. Whole dollar prices, explicit integer multipliers from 2 to 99 and complete matches are deliberate restrictions. Stored programs compute the answer at serving time. Earlier complete answers stay in SSD study evidence.

### Teacher errors and protections

In the first structured pass the teacher labeled the tens-place question as a units-digit request and permitted equality under a strict boundary. On some interventions its integer-only vote was wrong. Substituting a worked answer for the vote exposed conflicting result lines, including 20 followed by 16. A standalone final result normally suffices. An explicit nonterminal result or conflicting earlier result requires a second, independently prompted calculation agreeing with the final reading. No expected number is supplied to either call. Mismatched numbers, controls, IDs, scopes and conflicting decisions block admission.

We also found that a study passing only a checkpoint-directory path selected a legacy adapter. Drivers were corrected, the failed attempt was retained, and the application now routes an explicitly supplied existing directory to the RAM store. Legacy named files keep their previous adapter. This change does not affect the normal desktop configuration.

## Costs, receipts and reproducibility

| Work | Inkling calls | Evaluated prefill + decode positions |
|---|---:|---:|
| [64 public prompts and ordinary reviews](both-streams.json) | 199 | 124,956 |
| [Duration including extra coaching](interval/post-exam/README.md) | 51 | 21,568 |
| [Initial integer lessons](integers/cost.json) | 76 | 35,205 |
| [New wording and initial price lesson](ports/cost.json) | 65 | 13,232 |
| [Price follow-ups](relative-price/coaching/cost.json) | 28 | 5,151 |
| Total, including failed attempts | **419** | **200,112** |

These counts include foreground requests and researcher-led investigation. Reused counterexamples are charged once. They exclude the separate unit-price purchase study. We counted evaluated token positions. FLOPs were not measured. Development included edits to the generic verifiers, cached teacher responses, isolated nominations and explicit deployment. Routine requests can invoke the same qualifiers in the background through the existing router teaching switch. Domain selection and source-format checks still limit how often this works.

Verify the archived examples and receipts in WSL.

```sh
export PYTHONPATH=scripts:tests
D=docs/experiments/2026-12-14-phase3-resumed
for arm in integers ports relative; do python3 "$D/lesson_cost.py" "$arm"; done
bash scripts/dev.sh run python "$D/final/audit.py" verify
bash scripts/dev.sh run python -m unittest test_discrete_relation test_two_port_induction test_interval_induction test_numeric_graph_projection
```

Each cost report hashes its adjacent compressed native-response archive. [First candidate](integers/nominate.json), [integer activation](integers/activate.json), [frame nomination](ports/nominate-two.json), [frame activation](ports/activate-two.json), [price nomination](relative-price/coaching/nominate.json) and [price activation](relative-price/coaching/promote.json) identify the proof and reader versions. The earlier activated teacher is preserved in [ports](ports/activated-teacher.py). Activation matched the nominated records in a network-isolated environment with further teacher calls blocked. Keep these results unchanged for replication. Use fresh checkpoint and output folders for a new run.
