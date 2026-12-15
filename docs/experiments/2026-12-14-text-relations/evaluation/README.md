# Independent test of names, roles and source positions

## Questions and evidence

Each input asks one question and supplies one sentence of evidence. Six file-transfer cases and six sporting outcomes each ask for a sender, recipient, winner or loser. The person must be identified by a name occurring verbatim in the sentence. For every positive case, one matched control changes the outcome, evidence, confidence or requested output. A second set of four questions and four controls stayed closed for later testing. The two tests must retain separate first-contact scores.

A name without a source position is insufficient. The reference grader checks the exact answer, index of the person, and the original end-exclusive interval of characters beginning at offset zero. It also verifies both name spans, the two recorded role codes and the identity of the reader and selection procedure. A protected control is an offline deferral. An unaudited local response to a control requires review.

### Freeze and independence

An evaluator separate from the implementer authored the questions and answer keys. The evaluator had access to the task, intended input format and prior study results. This is a small researcher-authored study. It has no independent human annotation. Two initial drafts used a verb that could describe dispatch without receipt. Before evaluating any system, the evaluator replaced that verb with a completed handover and updated the offsets. Each panel folder retains its original draft, final panel and SHA-256 time records. Neither panel is supplied to the teaching procedure before its first scoring.

### Disconnection and timing

The evaluator copies the persistent store in WSL, verifies checkpoint digests, then asks each question in its own conversation through the ordinary application entry point. The operating-system network namespace contains only the loopback interface. A Python audit hook rejects socket connections and the teacher adapter is blocked. Online learning and automatic consolidation are off during scoring. The serving copy can be discarded after the arm. Every test asserts zero teacher positions and zero network attempts. An offline deferral measures only time until ANPM asks for help. Teacher timing comparisons use separate bypass measurements.

The full public stream is measured separately. Its questions have broader objectives and cannot be counted as additional two-person examples.

### Reproducing a scored pass

From the Linux checkout, choose a fresh result label and an immutable snapshot directory. Supply the same serving code identified by that arm’s harness digests. The runner will refuse to replace an existing trace.

```bash
D=docs/experiments/2026-12-14-text-relations/evaluation
bash "$D/run.sh" replay /path/to/copied/checkpoints first
```

[Request pipeline](../../2026-12-12-prompt-flow/text-relations.png)

## First independent result

Before the two text lessons ANPM declined every request. It then selected the correct name in **5/12** previously unseen questions and returned no local name on all **12/12** paired controls. It identified the person in five of six file transfers and none of the six sporting results. In P01 the sentence says Tom received the file from Anna. The question asks who sent it. ANPM selected **Anna** at characters `[46, 50)`. P03 used a learned substitution for a verb. Four other passing cases matched known question and event forms directly.

The remaining seven questions passed the name and input checks. The reader lacked just the requested role wording for two, just the event wording for four, and both for one. This result isolates a gap in the reader’s language coverage. The examiner released the seven missed question texts for additional teaching **after** saving the first grades. The file contains no reference answers, answer positions or controls.

[First grades](first/taught.grades.json) · [Question and evidence coverage](first/taught.measurements.json) · [Released questions](first/coaching-inputs.json) · [Desktop comparison](native/offline-pairs.png)

### Why accuracy and abstention are separate

A different diagnostic varied only the question opening and the event verb. The initial reader served 8/32 without substitutions, 16/32 with just either type and 32/32 with both active. It also selected a name for eight malformed sentences such as “Leona given the file to Rafi.” It failed to preserve grammatical voice. After requiring evidence for the preceding word together with the verb, ANPM still served 32/32 eligible requests and declined all 64 changed-scope and all eight malformed sentences. This change was tested with the same learned records before new lessons were added. The experiment tests a specific substitution mechanism on researcher-constructed changes.

[Initial settings and failures](../stress/ablate-first/summary.json) · [After checking grammar](../stress/grammar-fix/summary.json) · [Native measurements](native/substitutions-metrics.png)

## Additional numerical study

The next sixteen public examples could not be answered offline immediately after their ordinary review. A more focused experiment used the two-traveler problem #194. A solution must distinguish opposite directions from the same direction. When the two travelers start together at the same place and have constant speeds, their separation is the elapsed time multiplied by the sum or absolute difference of their speeds.

A new reader served the original #194 correctly at **9 miles**. It missed the paired public variant and all four independent questions, while declining four near misses with missing information. The reviewer checked the reported unit and answer, source positions for all three quantities and the formula’s behavior under reversed speeds. The five-byte codes describe the arithmetic. The stored language, units, indexes and associations add to that footprint.

[Travel study freeze](distance/freeze.json) · [Graded results](distance/after.grades.json) · [Separate final freeze](distance-last/freeze.json) · [Desktop comparison](native/distance-pairs.png)

The four scored misses then supplied additional lessons. On the coached repeat, ANPM answered **4/4** of them correctly and protected the same **4/4** controls. D01 uses one shared unit for two speeds. A supplemental audit verified the observed units against their printed locations, including the shared unit, without changing any reference or score. On the separately frozen four new questions, the reader still answered **0/4** and protected all **4/4** other controls. The public variant F194 still required the teacher. This is evidence for recalling and executing a verified language pattern, with low coverage of new descriptions.

[Repeat](distance/coached.grades.json) · [Supplemental unit audit](distance/unit-audit.json) · [New wording after teaching](distance-last/coached.grades.json) · [Native graph](native/distance-3D.png)

## What changed after seven text misses

| Closed test or published retest | Earlier | Later | Controls protected |
| --- | ---: | ---: | ---: |
| Initial 12 prompts, before either lesson and after learning both topics | 0/12 | 5/12 | 12/12 |
| Same prompts after Inkling reviewed the seven misses | 5/12 | 12/12 | 12/12 |
| Four new questions after that coaching, relative to the original baseline | 0/4 | 1/4 | 4/4 |
| Repeat those four after rechecking two teacher-originated event phrases | 1/4 | 3/4 | 4/4 |
| Six further questions, earlier reader versus the corrected package | 4/6 | 4/6 | 6/6 |

The twelve correct repeat answers used **nine readers and one selection table**. Each of the seven newly served prompts used one additional reader. The one success on the next independent four used the *original* file reader’s substitution for a verb. These outcomes show how much of the improvement required direct coaching on the wording.

The next review tested alternative descriptions one question at a time. The first nomination accidentally imported an archived teaching module and contained neither new confirmation. The result on the six new questions was 4/6. We inspected the executable records, repeated packaging with the intended source and verified that the corrected file and sport readers contained the confirmed equivalents. The evaluator saw the six new questions before testing that corrected package, so its score is a retest. On the original four, “got the file from” and “was beaten by” now worked. A race described in two connected clauses with a competitor named Will still triggered conservative parsing. Both recovered questions were already open. The six additional questions remained 4/6 across the packaging change.

[Coached name and span results](first/coached.grades.json) · [First four](last/coached.grades.json) · [First recheck package](last/reviewed.grades.json) · [Corrected recheck](last/isolated.grades.json) · [Six-question freeze](verbal/freeze.json) · [Latest six-question score](verbal/isolated.grades.json)

## Separate topic and public stream

An independent empty memory learned to identify the taller or shorter of two people. It answered 4/6 changed questions and withheld all 6 controls after 29 teacher calls using 12,174 prompt and decode positions. One post-admission call added 272 positions. A subsequent scope audit found that the initial reader selected names on **72/84** unsupported comparisons. Tighter checks retained 24/24 supported cases and deferred 84/84 controls, while the original six-question test remained 4/6. [Height case study](../comparison/desktop-study.json) · [Scope audit before and after](../height-audit/checked-results.json)

The 16 public examples and follow-up teaching across other topics consumed 201 calls and 75,280 positions. After further targeted teaching, 1/16 originals and 0/16 changes returned local answers, while all 8 scope controls deferred. Four separate travel questions built from combinations of **familiar** statements and questions moved from 0/4 to 4/4 through the ordinary conversation entry point. Their four altered-condition controls still deferred. All four fully reworded travel questions continued to need Inkling. [Ordinary public stream](../public/activated-checks.json) · [Crossed statement and question scores](distance-combine/linked.grades.json)

## Native app and reproducibility

[Overview at 1280 × 800](native/overview-1280x800.png) · [Matched timings](native/timing-pairs.png) · [Name-selection graph](native/rechecked-3D.png) · [Travel composition graph](native/crossed-3D.png) · [Height graph](native/height-3D.png) · [Pipeline](native/people-pipeline.png)

The six warm measurements each discard the first bypass and the first local request. The measured time for Inkling is its second call. ANPM time is the median of five further local calls. All six measured bypasses report zero cached prompt positions. The comparison uses the same prompt with a fresh conversation for each trial. It does not benchmark an arbitrary request or include teacher time for a local deferral.

The overview has 13 selectable comparisons. Each one was opened by an automated Tk verification at 1280 × 800. The seven memory snapshots came from actual offline requests issued on a copy of the activated personal ANPM. [Window and study evidence](native/live-window.json) · [Overview checks](native/overview-links.json) · [Selected nodes and connections](native/verified-graphs.json)
