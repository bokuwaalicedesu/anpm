# Teaching applicability to the ordered-counting graph

The graph already had an integer power operation. The new question was whether the teacher could identify when a word problem permits every ordered arrangement of a fixed number of occupied positions, each drawing independently from the same choices. The experiment reopened the 12 previously missed new-wording questions and their 12 published boundary counterparts as development data. The separate prospective evaluation remained sealed until the candidate was published. [Protocol](protocol.md)

## What the teacher supplied

Inkling annotated the required conditions, pointed to the quantities or a named list, and identified the nouns referring to choices, positions and complete outputs. A separate call solved the problem. The learner sought counterexamples, changed one operand at a time, and compared the result with independent arithmetic. When a numerical answer differed from a proposed result, a further lesson asked for an unevaluated expression on the source and a changed input. ANPM parsed only integer powers or explicit repeated multiplication. A ratio such as `1/6` could not pass as a count.

This extra check mattered. On a question with four or five pulses, Inkling's structured field reported 16,807 while its own explanation summed two lengths to 19,208. On the probability of matching endpoint tiles, its counting field reported 216 and its explanation calculated 1/6. Neither became an executable counting rule. On a tasting card, a neutral prompt returned “UNDETERMINED.” Two independently produced expressions, `3**3` and `3**5`, verified the three named alternatives over the original and changed number of boxes. A different question was recovered when Inkling verified its equivalence to an already qualified rewording and supplied the right structure on three interventions. [Algebra checks](regrade.log) · [Equivalence and independently obtained formulas](equivalence/R2.json)

The source that said “both panels” exposed another issue. Changing only the numeral before “panels” could leave an incompatible later reference. From an earlier teacher-qualified “both positions” dependency, Inkling isolated the word carrying the count. Independent native checks confirmed its value with two different nouns. The constraint applies to an immediately following noun grounded in the same role. The training process wrote the evidence and guard automatically. [Cardinality evidence](cardinal.json)

## What the two candidates learned

The numerical route accepts a verified complete statement set with its bound inputs, or a composition in which every fragment and all four required conditions have support. Each understood noun belongs to a role. A single request must give those roles compatible values and referents. A changed number goes into the arithmetic graph. An additional unrecognized clause can prevent serving. The runtime can show which source supplied each fragment and condition.

A broader candidate learned word, character and local phrase features for each condition, together with role evidence and contrasting statements. Inkling also drafted affirmative and opposing descriptions. Only nine such pairs passed both the independent reading and concrete application tests. They covered order, unrestricted reuse and extra restrictions. The broader candidate earned one correct result when a training source group was held out. It served none of four additional development positives. The separate prospective panel found that lexical support could still authorize an answer when a condition was unresolved. Its two operands were correctly identified. [Development comparison and operating points](development.json) · [Qualified teacher-authored contrasts](guard-language/qualified-v3.json)

The serving release consequently gives lexical predictions nomination authority only. The trace can retain the two suggested operands and scores for the next teaching job. Only the verified statement or fragment route may execute this graph. This policy also applies to future generations and to a reopened historical store. The original candidate and checkpoint were preserved. A separate durable record documents the prospective failure and withdrawal. [Execution authority](execution-authority.json) · [Candidate implementation as scored](frozen-candidate/moc_count_scope.py)

## Measured cost and behavior

| Measurement | Result |
| --- | ---: |
| Previously missed development requests served after teaching | 12/12 |
| Previously published boundary controls deferred in this development gate | 20/20 |
| Additional independent development controls deferred | 12/12 |
| Additional development positives served | 0/4 |
| Unique native teaching requests, including failed and superseded reviews | 298 |
| Inkling prompt positions | 108,688 |
| Inkling decode positions | 20,778 |
| Compressed learned router payload | 9,838 B |
| Serialized program in the checkpoint | 12,338 B |
| Whole router checkpoint, including header, contract and evidence | 12,730 B |
| Additional authority checkpoint | 511 B |

Five disconnected desktop requests per taught case produced per-case medians from 0.421 to 0.666 ms. The median of those 12 medians was 0.503 ms. A separate novel request reordered statements about a lock, substituted “positions” for “slots” and used four colors across six positions. The verified fragments returned 4,096 in a median 1.104 ms. Changing only “two panels” to “three panels” where the source still said “both panels” deferred. The same 14 checks passed in a reopened RAM store, the C++ index and each of five C++ consolidation images. These timings measure the complete Python request and packed numerical route as instrumented in this setup. [Measured repetitions and route traces](serving-readback.json)

The archived teaching receipts span approximately 24 minutes 36 seconds of monitored acquisition and publication. Summing per-call elapsed times yields a longer interval because several clients waited on the single teacher slot. Linux free physical RAM stayed at or above 76.839%, and Windows at or above 38.63%; the stop threshold was 10%. The compressed native ledger preserves the exact requests, structured replies, model identity and positions, including rejected examples. [Cost breakdown](training-cost.json) · [Native teaching receipts](native-teaching-receipts.jsonl.gz)

## Reproduce the development readback

Run these in the WSL checkout against the personal store containing the admitted generation.

```bash
bash scripts/dev.sh run python docs/experiments/2026-12-13-count-scope/readback.py
bash scripts/dev.sh run python -m unittest discover -s tests -p 'test_count_scope*.py'
```

Learning can begin from an ordinary teacher fallback. When the counting graph has been admitted, the background worker can review an eligible source, audit changes and restrictions, reuse qualified role evidence and compare a candidate with saved controls. If the graph arrives after the wording, its role-admission review refers back to the original source. Conflicting or incomplete evidence is retained for inspection. The 24-source acquisition used the same teaching primitives via a supervised research runner to provide batch receipts. It did not time 24 separate user-facing conversations.
