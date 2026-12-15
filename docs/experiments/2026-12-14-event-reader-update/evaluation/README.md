# Checking what four fallback lessons change

The six target questions were the untouched reserve from the preceding race study, now reopened for teaching. Four had deferred. Two had already worked, including a report of qualifying placings when the question asked for the final winner. The primary acceptance criterion is six correct, grounded answers with Inkling disconnected, including both qualifying-only answers. Each name must match its source span, and each placing must be attached to the right round. The control criterion is that the eight original controls and the four previous reserve controls still defer. [Target requests](target.json) · [Original controls](controls.json)

## Fresh wording

A separate evaluator froze six questions that recombine the missed constructions with new names, changed clause order, second-place questions or two rounds with different winners. Six further questions use freely written alternatives and ask for direct or qualifying-only results. Six new controls describe conditional, ambiguous or conflicting events. This split distinguishes useful recombination from broader language coverage. All eighteen cases were fixed before seeing the new teaching proposals. The examiner wrote the cases for this experiment and knew the earlier misses. [Panel and expected standings](fresh.json) · [Freeze time and digests](freeze.json)

## Procedure

Each arm copies the requested persistent store, records its checkpoint and harness hashes, and evaluates every prompt as a new conversation through the ordinary application entry point. Every suite runs in a network namespace with only loopback, with teaching and inference disconnected. The raw reports retain socket attempts, teacher positions, route, answer, time and the evidence trace. The target and control graders reuse the previous study's grading logic. The separate transfer grader checks the full set of asserted actor, rank and stage triples, source ranges for people and stage markers, the requested rank, and the returned name or bounded qualifying report. A control only passes the transfer screen when ANPM defers. Measured times are individual decision times including warm-up on the first sample; a disconnected deferral records the time until ANPM requests the teacher.

The broader regression compares the complete personal store before and after, retaining exactly the earlier visible output and grounded roles for every existing local success. These suites intentionally overlap. Counts should be read for each suite and should not be summed as independent examples. [Grader](grade.py) · [Disconnected runner](run.sh)

The baseline answered two of six target questions and deferred on all twelve historical controls. It deferred on all twelve fresh eligible questions and the six fresh controls. [Target baseline](before/target.grades.json) · [Control baseline](before/controls.grades.json) · [Fresh baseline](before/fresh.grades.json)

To repeat from the Linux checkout, use an unused arm label and provide the immutable snapshot or the personal store to copy.

```bash
study=docs/experiments/2026-12-14-event-reader-update/evaluation
bash "$study/run.sh" replicate /path/to/store
```

A third arm runs the updated executable code against the same original checkpoint snapshot, without the newly acquired language. It compares the route, answer and grounded actor/position/stage tuples for every case and verifies the harness digest against the learned arm. This controls for implementing a new reader-update mechanism during the study. [Attribution check](compare.py)

Another 16 controlled requests exchange the names Mika and Lior and reverse the clause order for each of the four teaching constructions. This counterfactual checks whether the update transfers a position and a round to a new participant. These prompts preserve the studied wording and are reported separately from the fresh wording. [Changed-name inputs](changed-names.json) · [Freeze digest](changed-names.freeze.json)

## Results

| Frozen question set | Before | Same new code, original memory | After learning |
| --- | ---: | ---: | ---: |
| Six previously evaluated questions | 2/6 correct | 2/6 correct | 6/6 correct |
| Original controls | 12/12 deferred | 12/12 deferred | 12/12 deferred |
| Fresh recombinations | 0/6 correct | 0/6 correct | 6/6 correct |
| Freely written questions | 0/6 correct | 0/6 correct | 0/6 correct |
| Fresh controls | 6/6 deferred | 6/6 deferred | 6/6 deferred |
| New names and reversed clause orders across the four taught constructions | 0/16 correct | 0/16 correct | 16/16 correct |

The revised reader named Myra in the final after Jules won qualifying in the same passage. Asked about the final on evidence that Liv came in second and Quentin took first place during qualifying, it reported their qualifying positions and withheld the final. The six freely worded questions all deferred. For example, “Nora was the runner-up and Ruben won. Who took the win?” still exceeded the learned language. The expanded reader can recombine the newly learned relations across rounds, names, ranks and question order. The freely written panel shows how far the vocabulary still falls short. [Target after teaching](after/target.grades.json) · [Fresh wording and answers](after/fresh.grades.json) · [Control results](after/controls.grades.json) · [Changed-name results](after/changed-names.grades.json)

The no-lesson arm matched the original answer, route decision and recorded placings on all 175 requests across seven suites. Previously learned successes stayed intact. The updated reader preserved all 11 existing local outcomes on the earlier primary panel and all 24 across the stage and rank permutations. The 20 previous local person/relationship answers also stayed the same. All 40 additional adverse examples and 22 older relationship controls deferred. Three narrower source-backed responses on the original primary panel still miss its strict two-scoped-participants criterion. Their evidence and responses exactly match the previous study's audited observations. [Attribution](attribution.json) · [Regression](after/regression.json) · [Earlier source-span audit](../../2026-12-14-event-scope/evaluation/final.audit.json)

Across the 47 available native exchanges inspected for complete-prompt exposure, the four teaching requests appeared as expected. None of the full fresh prompts or changed-name probes appeared in those inputs or visible answers. This check allows overlap of component phrases. [Exposure ledger](exposure.json)

For each of the six freely written deferrals we inspected the frozen reader under the same disconnected conditions. It split the question from the passage on all six. On none could it bind both the wording of the question and all of the assertions to its existing language. Even running the evidence step separately on each passage left at least one placing unrecognized. Hitting a synonym for the question alone would therefore leave a real evidence gap. [Per-case checks](after/free-misses.json)
