# One public problem teaches two equations

**The runners' problem (#194) now computes an answer locally.** The automatic learner also discovers the second reading when the runners move in the same direction. Separate questions about saving money reuse both five-byte equations. This result transfers to new amounts in those four learned wordings. None of the four independently written new motion questions was answered.

## What changed

One-hour travel conceals an ambiguity. Inkling answered 9 miles and wrote 5 + 4. Adding those two numbers would work on that example even if the learner discarded the elapsed time. We introduced a general learner for two quantities expressed per unit and a third quantity in that shared unit. Its serving code contains no runner names, words for direction, savings questions or expected numerical answers.

| Reading taught by Inkling | Two rates and a common multiplier | Learned operation |
|---|---|---|
| Runners, opposite directions | Miles per hour, miles per hour, hours | Add the rates and multiply by hours |
| Runners, same direction | Same three unit types | Take the absolute difference and multiply by hours |
| Savers, combined savings | Dollars per week, dollars per week, weeks | Call the same addition and multiplication graph |
| Savers, size of the gap | Same three unit types | Call the same absolute difference and multiplication graph |

We supplied the arithmetic hypothesis class. Dimension checking requires two equally dimensioned rates and a third input in their denominator unit. Four candidates combine the rates by addition, either order of subtraction, or the absolute difference, then multiply by the third input. This is finite program selection. It does not extract a neural activation or discover arbitrary mathematics. Each input must be a positive integer of at most six digits with a written unit.

## How qualification works

1. On a complete teacher answer, ask for distinct labels, the output unit, an explicit decisive condition and its opposite. Match the condition uniquely to the source. If neither proposed condition matches, ask for a reversible change to the final question while preserving the facts.
2. Ask for independent worked solutions to both readings. Compare the original with the actual displayed answer. Change one input at a time, include an equal-rate case and test order reversal. The recorded trials use explicit units. Exactly one of the four programs must survive for each reading.
3. Set aside a final vector, (1, 9, 4), to test the selected program. The reverse reading must produce a different program and confirm the inverse wording. When the required condition is explicitly unresolved, Inkling must decline to choose one result or give both verified alternatives.
4. Write both qualified programs and their bindings. At inference time the digest of the complete wording selects a binding. Amounts, spacing and the corresponding singular/plural forms of the quantity words can vary. Subject names, conditions, other clauses and the requested result remain fixed. The binding resolves a separate graph record, then executes on the current inputs. Per-call teacher evidence stays on disk.

Four directed links connect the four input bindings to the two numerical programs. Each program reads three input positions and makes two arithmetic operations. The frame stores the short opcode sequence as the key to the shared program. Execution verifies the target exists. The five-byte figure describes the numerical bytecode only. Each pathway also has identifiers, metadata and record overhead. A frame preserves the names and descriptive labels Inkling produced. Its role positions and numeric values are checked mechanically against the prompt spans. The displayed labels are not an independent truth guarantee.

## Failures preserved

- Inkling put the original direction in its “opposite” field. Checking which short clause appeared in the source resolved the orientation. The reverse question independently confirmed it. The new clause is literally “in same direction” without an article. Adding “the” is another wording unless that wording is qualified.
- Some worked answers duplicated the entire answer or the final result. Exact duplicate text after trailing whitespace normalization is collapsed. Different results remain grounds for refusal. An ambiguous answer listed 9 miles or 1 mile twice. Both quantities match their separately tested readings, so the answer supports the ambiguity check.
- Both non-motion examples initially failed because the proposed premise was absent or repeated. An early correction also selected whole embedded statements. The bounded repair asks the teacher to change the final question alone and mechanically isolates the changed spans. It then requires a reversible pair. On the savings problem, “absolute difference” and “sum” survived in both directions.
- The energy question **still deferred**. Its teacher changed “total” to “absolute difference in” and then used different words to request the sum. The reverse literal check failed. We retained the failed attempts and kept them out of the personal graph.
- The full question is part of the binding. A guard against unfamiliar language can also reject an ordinary rephrasing. Further experiments should separate invariance to actor names and sentence order from differences in starting points, elapsed times or directions. The checks here do not establish that an arbitrary new rate question is safe to answer.

## Outcomes

| Test | Result |
|---|---:|
| Source 194, disconnected | 9 miles, correct |
| Corresponding public changed wording F194 | Deferred |
| Independent motion wordings on first use | 0/4 answered |
| Independent motion controls | 4/4 deferred |
| Developer tests changing quantities across both motion readings | 12/12 correct |
| Developer tests changing quantities across both savings readings | 12/12 correct |
| Developer tests changing assumptions or units | 16/16 deferred |
| Isolated energy question | Deferred |

The separate evaluator prepared the independent panel. We did not use those questions in qualification. We prepared the developer quantities tests after seeing the two learned pairs. These 24 checks include ties, reversals, singular output, and values outside the teaching probes. A separate reference accumulates each contribution before combining them. Every accepted role's value and source offsets passed. Single-call medians were 2.645 ms for motion and 2.141 ms for savings with zero teacher positions. The checks used a separate network namespace and an explicit socket guard. These times are descriptive and do not establish a matched speedup.

## Costs and storage

| Arm | Additional Inkling calls | Evaluated positions | New pathways |
|---|---:|---:|---:|
| Motion | 21 | 5,643 | 2 bindings and 2 graphs |
| Savings | 26 | 7,165 | 2 bindings |
| Energy | 18 | 5,149 | 0 |
| Total | 65 | 17,957 | 6 |

Of the 17,957 positions, 12,792 were prefill and 5,165 decode. We counted failed experiments and deduplicated by native ID. Original public streaming costs are separate. Motion teaching was staged by precomputing the two source investigations before the ordinary queued lesson ran in the clone. Savings used its original queue receipt and re-ran the production qualifier after the goal-change repair. The coded qualifier invokes the same checks if the cache is empty. Publication replayed the approved evidence with native calls blocked. The lowest supervised samples were 72.219% available in WSL and 33.833% on Windows.

Personal-store RAM rose from **423,153 to 424,207 bytes** after motion, and to **424,821 bytes** after savings. Across these lessons the reopened resident store grew by 1,668 bytes and the record count grew from 134 to 140. Checkpoint files grew from 469,692 to 472,524 bytes. Four separate connection files added 384 bytes. The teacher journals and process memory are measured separately from pathway RAM. All earlier execution file hashes were preserved.

## Evidence and replication

[Teacher ledger](acquisition.json) · [Shadow release](nomination.json) · [Personal activation](activation.json) · [Changed quantities and safeguards](checks.json) · [Independent motion panel](../../evaluation/distance/after.grades.json) · [Unit test results](tests.log)

The ordinary entry points are in `scripts/moc_three_port_induction.py`. [Study worker](worker.py), [cached evidence replay](release.py), [offline checks](checks.py) and [call ledger verification](census.py) are study-local. To verify recorded results from the Linux checkout run the following commands. The quantity checks require the archived candidate at the path in the nomination manifest.

```sh
D=docs/experiments/2026-12-14-text-relations/public/induction
python3 "$D/census.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/checks.py"
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_three_port_induction
```

A separate [reconstruction from an empty catalog](replay.json) reused the archived proposals, votes and observations. It reproduced every approved program and link byte for byte, withheld the energy proposal and passed all 41 checks with the teacher disabled. The [later coaching round](coaching/README.md) and [offline recombination study](factoring/README.md) preserve the first independent results reported here.
