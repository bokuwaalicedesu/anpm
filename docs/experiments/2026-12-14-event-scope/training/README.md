# Teaching an ordered event from one ordinary fallback

The source was the user's two-clause example, with a question added to identify the requested position.

> Who won the race?  
> Iris finished first and Will came second.

Inkling answered “Iris won the race, since she finished first.” ANPM's ordinary fallback recorded that visible answer, the complete prompt, the native request ID and the teacher identity. The offline worker took the same receipt through the teaching cycle. The two-clause parser, the two-position operation and the distinction between unconstrained, qualifying and final results are engineering choices. The teacher supplied and graded the language associated with those operations.

## How an expression earned its place

1. Inkling proposed positions for both clauses, identified the person answering the question, and proposed a different question for each position. The original answer had to identify the same person. A hedge or an answer naming both participants stopped this lesson.
2. Inkling proposed predicates, participant questions and stage names. Candidate word substitutions came from contrasting the two teacher-proposed position questions. We used separate model calls to classify each expression without passing it the proposed label. No held-out phrasing was supplied.
3. The worker changed participant names, reversed clause order, changed which person won, and asked for different positions. To test a scoped question it constructed a preliminary round and a final with opposite winners. The teacher had to select the correct person in both orientations. Negative probes demanded an insufficient-evidence response for duplicate placements, an unobserved final and facts split across two stages.
4. The worker asked if an apparent placing could still be true alongside a different official finishing place. Inkling said “scored first” could be true for someone who finished eighth. When two ordinal substitutions of the same phrase produced conflicting grades, the worker withheld both. “Scored second” and “stood first” were among the exclusions.
5. Short modifiers required additional evidence. Inkling had called “in the final” decisive but, when asked to fill two result fields, copied Nora's name into both. In separate questions about two new reports, it named Alva and Rene as the final winners and correctly marked both qualifying results unknown. It identified different winners in a passage reporting both stages. “Who won the final?” also had to pick the correct person from two conflicting results with the names and stage order swapped. These checks qualified “in qualifying”, “in the final” and three compact questions. Four additional checks qualified attachment of a stage to “who won”.
6. A grammar test removed incomplete proposed questions. A separate counterexample tested whether an apparently preliminary stage could decide the eventual title by itself. These checks withheld “who was the winning” and “in group stage”. Inkling also rejected grammatical questions, including “who won the qualifying round”. Conservative self-grading can lose valid coverage and supplies no independent proof of English semantics.

## What changed during qualification

| Checkpoint | Evidence | Decision |
| --- | --- | --- |
| Original verifier | An incidental fragment, “in finishers”, became the reference phrase used to distinguish stages. Contrasting stage questions disagreed. | Withheld the entire candidate. |
| Rebuilt stage verifier | A grammatical stage reference and different winners in separately named stages provided explicit semantic anchors. The original proof had to pass all three insufficient-evidence controls. | Admitted a draft into an experiment copy of the store. |
| Completed-position qualifier | Tested whether each claim could coexist with an official eighth-place result. | Retained 25 position predicates. Withheld 10 previously accepted surface forms, including some valid forms on which native grades disagreed. |
| Short-stage and scope checks | Tested individual reports and conflicting two-stage passages. Incomplete questions and ambiguous stage descriptions faced additional checks. | Final compiled reader contains 48 exact questions, 41 stage modifiers, 25 predicates and 13 base questions with certified stage attachment. |
| Disconnected rebuild | Re-ran the verifier against the original foreground receipt with all teacher responses on disk and no network interface except loopback. | Identical compiled reader and qualification proof to the nominated copy. |

The 292 distinct native structured exchanges, including failed attempts, used 125,344 model positions and 642.498 cumulative model seconds. These are development and qualification costs for this seed. The foreground answer and separate domain nomination are included in the [complete cost meter](cost.json). Reusing a cached native response did not add to the unique native call totals.

The in-memory reader holds compressed language tables and points to the executable selector through a typed dendrite. Teacher prompts, full answers and intervention grades live in checkpoint evidence. The current qualifier preserves a published reader on subsequent misses. Extending it with additional phrasings would require a versioned merge and another regression check.

## Reproducing the qualification

[The source receipt](source.json) preserves the actual foreground fallback and [the initial worker decision](worker.json) preserves the rejected review. [The nominated receipt](nomination.json) and [the disconnected replay](disconnected-rebuild.json) record the same proof and compiled-program SHA-256 digests. The separately authored offline exams and serving timings are reported in the parent study.

The project's WSL training command applies the 10% RAM guard. For an independent rerun, use a fresh scratch destination in the study directory. The stage scripts use the saved ordinary source and cached teacher evidence. Running the current verifier from scratch without these receipts invokes the configured teacher again and constitutes a new experiment.

```bash
D=docs/experiments/2026-12-14-event-scope/training
export PYTHONPATH=scripts:tests
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$D/replay-ram.json" -- \
  unshare -Urn python -c "import sys; sys.path.insert(0, '$D'); from rebuild import rebuild; rebuild('nomination', 'independent-replay', offline=True)"
```
