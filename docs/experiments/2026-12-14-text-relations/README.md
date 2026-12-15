# Can Inkling teach ANPM to turn unfamiliar wording into an executable relationship?

**ANPM learned which person a question asks for and selected that name from a new passage.** File delivery and sporting outcomes share one numerical selector. A height comparison learned from an ordinary conversation selected a different truth table. All three ran on the same implementation. A separate numerical reader also learned to assemble a rate problem from a verified statement, question and unit. Fresh prose still frequently exceeds both readers' coverage.

All results were measured in Ubuntu-20.04 WSL2 with the local Inkling 2 Mini teacher and RTX 4070. Evaluation with the teacher disconnected used a separate network namespace. No external teacher or teacher weight updates were used. The independent panels were written by a separate AI evaluator with the task description. They are small and have no independent human annotation.

## What actually runs

Take “Who sent the file? Vera got the file from Imani.” ANPM locates the names in the original passage. It recognizes a question about the sender and a sentence told from the recipient's perspective. Together these select the second name. The answer is **Imani**, copied from character interval [42, 47). Different names in the same relationship produce a different answer.

The supplied machinery handles a short English question followed by one affirmative statement about two distinct, explicit names. It can copy either name according to a four-entry binary table. Inkling supplies role contrasts and candidate wordings. The verifier changes the name order and requested role and searches all 16 possible tables. The contract requires changing either role to reverse the selected person. This leaves two reversible tables. For file and contest the learned mask is 9. For height it is 6. The mask fits in a byte. Its language, contract, links and evidence take additional space.

![How the teacher and the learned relationship handle a question](evaluation/native/people-pipeline.png)

At execution the engine looks up the selector by contract and checks its program. A registered dendrite makes the dependency visible in the Memory inspector. This experiment does not recover transformer activations. The name extractor, closed grammar, candidate operations and dimensional checks delimit what the teacher can teach. Optional local WordNet morphology and direct entailment narrow proposals during acquisition. The text evaluator uses Python in the existing harness. Packed-index measurements below come from the C++ index.

## Separating transfer from exposure

| Evaluation | First relevant observation | After subsequent work | Interpretation |
|---|---:|---:|---|
| 12 independently authored file and contest questions | 5/12 after two seed lessons | 12/12 after coaching on seven misses | A coached repeat. All 12 controls deferred. |
| Four further independently worded questions | 1/4 after coaching | 3/4 after individual checks | The later result reuses an opened test. All four controls deferred. |
| Six more file and contest questions | 4/6 on the pre-review reader | 4/6 on the corrected reader | No observed gain on this panel. Six controls deferred. |
| Six height questions with an initially empty ANPM | 0/6 before, 4/6 after automatic teaching | 4/6 after tighter property checks | No exam wording was taught. Six paired controls deferred. |
| Four independent combinations of learned travel statements, goals and units | 0/4 with the original handlers | 4/4 with clause composition | Transfer across demonstrated parts. Four paired controls deferred. |
| Four freely written travel stories | 0/4 | 0/4 | Each has an unfamiliar statement. Three also express the goal in new language. |

In a separate ablation, enabling neither the question substitution nor the event substitution gave 8/32, enabling either alone gave 16/32, and enabling both gave **32/32**. Eight successes combined a whole question and a whole event frame both absent from the initial teaching receipts. On broader development panels the final reader served 44/56 mutation cases and 364/598 combinations of teacher drafts. Four of the 56 admit a disputed interpretation of “sent.” Excluding those gives 44/52. The 644 and 376 corresponding controls produced no wrong acceptances. The panels overlap and should not be pooled.

[Independent exam and exact spans](evaluation/README.md) · [Stress tests and ablation](stress/README.md) · [Height results](comparison/evaluation.md)

## Why the learner missed and what changed

1. **A modifier changed the event frame.** Adding “in the final” initially made a known sporting result unreadable. The worker now proposes a connection to a parent reader, keeps the literal modifier and tests the complete sentence with opposite questions and reversed names. Contextual readers can use the parent's selector. A mismatching qualifier still defers.
2. **Batched judgments could contradict one another.** Inkling gave inconsistent labels for “got the file from” and “was beaten by” when different questions shared one request. A second bounded test requires an independently supported substitution in another field. Inkling then answers one question at a time with four changed name assignments per role. All 20 individual checks agreed, including checks on a qualified opposite question. A separate “to whom” request survived on only one frame. Six readings supported that frame, while the opposite frame remained disputed. [File evidence](isolation/probe0.json) · [Contest evidence](isolation/probe1.json) · [Narrow admission](coaching)
3. **A loose substitution ignored grammar.** Earlier the reader accepted “was gave.” Substitutions now require the observed verb form in the same preceding grammatical position. All 32 valid combinations survived and 8/8 malformed cases deferred.
4. **Teacher agreement could erase a distinction in meaning.** The first height learner equated “smaller” with “shorter” and accepted “who is was taller.” The comparison verifier now requires a property word from its two verified poles and a declaration that preserves the tense. On 84 post-hoc controls, the initial reader made 72 invalid acceptances. After tightening it rejected all 84 while retaining 24/24 valid diagnostic cases.
5. **Knowing the numbers and units did not supply the missing relationship.** For public prompt 194, Inkling supplied changed conditions and independent quantities. ANPM learned to add two rates for opposite directions and take their absolute difference for the same direction, then multiply by the common duration. Reusing a goal across clauses required independent teacher checks and live, compatible source contracts. The active runner passed 72/72 crossed combinations, previously 5/72, and declined all 393 adverse developer cases. It still deferred on the four freely written travel stories. [Numerical induction](public/induction/README.md) · [Active composition and controls](public/induction/factoring/live/README.md)

One deployment rehearsal accidentally imported the archived teaching module from its script directory. Its two parent records contained no individual readings. We retained that failed third nomination, moved the archive under a subdirectory, asserted the imported module path and checked the decoded records before promoting the fourth. The intended production signatures did not change between the two runs. Scores on opened panels are identified as such. [Failed nomination](isolation/fit-third.json) · [Activated records](isolation/publish-fourth.json)

## Timings and teaching cost

| Matched task | Inkling only | ANPM only | Inkling positions on bypass / local |
|---|---:|---:|---:|
| Who lost the tennis match? Vera was beaten by Imani in the tennis match. | 1.787 s | 0.403 ms | 178 / 0 |
| Who sent the file? Vera got the file from Imani. | 2.417 s | 0.348 ms | 209 / 0 |

Each arm discarded its warm-up. Inkling timings are single measured bypass requests with zero cached prompt positions. Local timings are medians of five whole warm requests with the teacher inaccessible. Both identified the same person. Inkling phrased a sentence and ANPM returned the requested name. [Matched measurements](stress/matched-isolated.json) · [Four earlier comparisons](stress/matched.json)

The file and contest investigation used **224 recorded Inkling calls and 84,103 evaluated positions**, including unsuccessful verification attempts. The model request times sum to 529.2 s. The empty height test returned the first teacher answer in **2.428 s** and finished qualification **75.892 s** after the start. Through admission it consumed **29 calls and 12,174 positions**. A later five-W review cost one call and 272 positions. The public batch and numerical follow-ups used **201 calls and 75,280 positions**. Timing controls are separate. Positions count prompt and decode work and do not measure FLOPs. [Text ledger](isolation/cost.json) · [Height ledger](comparison/cost.json) · [Height worker](comparison/worker.json) · [Public batch](public/README.md)

## Memory and persistence

The persistent C++ serving image grew from **336.67 to 390.52 KiB**. The separately measured reopened RAM pathway store grew from **365.59 to 423.39 KiB** across **132 → 157** records. All original checkpoint files stayed byte-for-byte identical. The file and contest readers plus their shared selector account for 4,140 additional packed bytes, or **4.04 KiB**. The height reader and its selector add 383 packed bytes. Two new versions of previously learned counting rules explain most of the total increase. Proof archives, journals, interpreter caches and GPU memory are outside the packed figure. Resident and packed sizes are overlapping views. [Complete audit](memory.json) · [File and contest delta](isolation/memory.json) · [Height delta](comparison/memory.json)

## Phase 3 and the remaining question

Public records **194–209** ran in two eight-prompt windows. Immediately after training the score was 0/16 original and 0/16 changed questions. After investigating the missed travel relationship, ANPM correctly returned **9 miles** on the original. The final personal-store test yielded **1/16 original, 0/16 changed**, with eight incomplete or contradictory controls deferred. Offline deferral means a request still needs clarification or an online teacher. The next public ordinal is **210**. [Final offline results](public/activated-checks.json)

“Iris finished first and Will came second” can support a race result. The present reader rejects the conjunction and the ambiguous token “Will.” The next experiment should teach how to connect two grounded statements to one event, preserving whether each describes qualifying or the final race. A broader synonym list would leave that distinction unresolved.

## Reproduce and inspect

Open the native desktop's **Experiments → 36 · People and events in text**. Its overview and detail studies separate coached repeats, first-contact exams, teacher-only latency and local deferrals. [Desktop overview](evaluation/native/overview-1280x800.png) · [3D Memory view](evaluation/native/rechecked-3D.png) · [Timing comparison](evaluation/native/timing-pairs.png)

From the WSL checkout, rebuild the twelve approved text records from the archived native receipts and verify their full digests in an empty temporary store. This blocks model calls and checks the stored teacher identity. The live empty-store experiment and the disconnected reconstruction are separate. The RAM supervisor enforces the project's 10% floor. [Environment](verification/environment.log) · [Recovery log](verification/recovery.log)

```sh
D=docs/experiments/2026-12-14-text-relations
export PYTHONPATH=scripts:tests
bash scripts/dev.sh run python scripts/with-training-ram.py --report /tmp/anpm-role-ram.json -- unshare -Urn python "$D/reproduce.py"
python3 "$D/lesson_cost.py" isolation
python3 "$D/lesson_cost.py" comparison
```

Verification covered **836 Python tests** across all test modules present at completion. The module-isolated run covered 831, followed by the five new composition tests. All seven CTests passed in both release and sanitizer configurations. [Python run](verification/python.log) · [Additional composition tests](verification/python-late.log) · [Release](verification/release.log) · [Sanitizers](verification/sanitize.log)
