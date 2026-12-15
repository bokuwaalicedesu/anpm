# Public training continued through question 209

All 16 new teacher answers reached the end of generation. **ANPM answered none of the 16 originals or their 16 changed variants** with Inkling disconnected immediately after the two training windows. All eight deliberately incomplete or contradictory prompts deferred. Deferral keeps a doubtful answer from the user. The system would still need Inkling or a clarification.

No input in these windows explicitly asks for the name of one person in a two-person transaction. This study measures transfer to a mixed public workload. The separate [text-relation study](../README.md) measures learning that narrower operation.

## What happened

We took the next 16 training records from the existing round-robin stream. Screening found no further exclusions. We verified the preceding eight sources against the earlier receipts and checked all 209 IDs for uniqueness. The next ordinal is **210** (zero-based offset 209).

| Public sources | Native Inkling calls | Prompt + decode positions | Supervised elapsed time |
|---|---:|---:|---:|
| 194–201 | 27 | 14,931 | 125.761 s |
| 202–209 | 25 | 17,755 | 180.376 s |
| Total | 52 | 32,686 | 306.137 s |

The automatic worker issued 16 teaching proposals. Thirteen first reviews reported no verified connection between the requested task and an executable procedure. Two others classified the task as unclear and one classified it as compound. Those classifications are the teacher's judgments. They do not prove that the user's question is unclear. For instance, 204 makes a comprehensible request for creative workplace ideas.

| Representative source | What the teacher did | What ANPM still lacks |
|---|---|---|
| 194, two runners | Added their speeds for one hour and answered 9 miles. The reviewer selected basic math. | A checked relation between direction, duration and separation. For same-direction motion the rate of separation would change. |
| 199, travel story | Produced three sentences. The summary says the traveler used two languages to signal. The passage only says he spoke them and was able to signal. | A check that each asserted link actually follows from the supplied text. |
| 202, letter extraction | Wrote Python to filter letters, uppercase them and concatenate the result. | A procedure for composing and testing code. Returning just the transformed example wouldn't satisfy the request. |
| 207, historical passage | Chose a question and answered it from the passage. | Selecting a question, linking each quoted number to its year and producing an answer supported by those links. |
| 208, building heights | Correctly combined three heights for 340 feet. | A dependency graph connecting a percentage, a stacked height, a deficit and a final sum. |

The [teacher's follow-up on 194](194-201/batch/results.json) identified the runners, location, opposite directions and one-hour interval. It still gave just the sum, 5 + 4. One hour makes the numerical result of adding the speeds look identical to the result of multiplying their sum by elapsed hours. A useful future teaching intervention holds both speeds fixed, varies elapsed time and then changes the direction. This separates the competing procedures and checks when an answer is impossible. The 16 changed variants here remain outside training.

Source 209 reached the generation limit in the first foreground call. The second completed. Its reply described a more memory-efficient alternative, then repeated the code that builds the entire collection. It also chose with replacement and returned tuple hands, whereas the example requested lists. No generated programs were executed. These spot checks explain why a completed response or a plausible domain label is insufficient for promotion.

## Method and scoring

Each eight-input window ran against the growing WSL store. A new conversation began for each source. The driver waited for each first review and drained the derivative work before taking a snapshot. The process-local worker had a batch target of eight, a zero maximum queue wait and automatic consolidation disabled. This preserves the prior stream's protocol and does not change the desktop settings.

One researcher prepared all changed questions and scoring criteria before either training window. The challenges cover the same broad tasks with altered content or constraints. They are held out from Inkling and router training. This small authored set cannot estimate population coverage. Each window also has four missing-evidence or conflicting-requirement controls. Input hashes are frozen alongside the separate corpus slices. Only the original training records went to the connected worker.

For each disconnected measurement we reopened a cache copy of that window's store in a fresh network namespace, disabled the teacher, and blocked and counted network attempts. We graded a missing answer as a deferral only when the route explicitly reported the disabled teacher. Every offline arm had zero teacher positions and socket attempts. The timers include initialization where it occurs. Each question ran once per arm.

| Disconnected measurement | Before its window | After its window |
|---|---:|---:|
| Originals answered | 0/16 | 0/16 |
| Changed variants answered | 0/16 | 0/16 |
| Controls deferred | 8/8 | 8/8 |
| Median decision time for a changed question | 9.368 ms | 9.285 ms |

The median connected foreground request took 10.749 s. Median additional wait for the first background review was 2.306 s. Deferral time measures how quickly ANPM declines to serve a request. It cannot be used to claim a speedup for a completed answer or avoided neural work.

## Cost and memory

| Stage | Native calls | Evaluated positions |
|---|---:|---:|
| Foreground, including recovery of 209 | 17 | 15,492 |
| First domain review | 16 | 5,751 |
| Follow-up proposal | 16 | 9,951 |
| Additional counting review on 194 | 3 | 1,492 |

The total includes 19,051 prompt and 13,635 decode positions. None were cached. Requests can wait on the same serving slot, so summing their individual wall timers overcounts elapsed training time. These numbers exclude separate teaching studies. The study did not measure FLOPs. The physical-memory supervisor sampled a minimum of 71.969% available in WSL and 34.876% on Windows. It enforced the 10% floor.

Why did memory grow despite zero answers? Source 194 triggered an automatic review of repeating-choice counting. That review withheld 194 but published two versions of prior counting language procedures. Their encoded programs occupy 37,929 and 10,455 bytes. Existing versions remain available. Reopened pathway RAM increased from 374,365 to 423,153 bytes, including index and bookkeeping. Checkpoint bytes rose from 420,549 to 469,692, with 132 → 134 records. Numerical nodes and edges remained at 105 and 94. Comparing the two snapshots on 287 earlier counting cases gave identical answers, execution variants and deferrals. Both produced 67 local responses and 220 deferrals. This comparison checks stability on those cases only.

## Verification

[Public source identities](preflight.json) · [Teacher call ledger](measured.json) · [Offline baseline](before-checks.json) · [After the public windows](after-checks.json) · [Counting regression](renewal/summary.json)

The second window overlapped work on viewer and new study modules. The per-window measurements list changes to source hashes. The primary classifier and request dispatcher were unchanged within both windows. Supervised training and the later regression are separate runs.

From the Linux checkout, verify the receipts without contacting Inkling.

```sh
D=docs/experiments/2026-12-14-text-relations/public
python3 "$D/measure.py" --verify
python3 "$D/verify.py"
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/renewal.py" --verify
```

The [launcher](batch.sh) resumes recorded work. For an independent replication use a separate clone of the initial store, new output directories and matching code. The [original setup and prepared training stream](../../2026-12-13-phase3-corpus/README.md) document the public material. The checkpoint manifests identify local cache paths and hashed modules.

## After the new procedures were activated

Following the [three-input study](induction/README.md), [coaching round](induction/coaching/README.md) and [deployment of guarded clause composition](induction/factoring/live/README.md), we repeated this public workload on the personal store. We collected the [final disconnected measurements](activated-checks.json) after the other text-relationship modules had also been activated.

| Result across both final windows | Count |
|---|---:|
| Original questions correctly answered | 1/16 |
| Changed questions correctly answered | 0/16 |
| Insufficient or conflicting context deferred | 8/8 |
| Wrong local answers | 0 |
| Teacher attempts and positions | 0 |

The sole answer was **9 miles** on source 194. Its first call took 29.826 ms in a newly started measurement process. The question about cyclists with a different wording, F194, still deferred. The small time to decline such an input does not count as a saved answer. The [numeric work](induction/factoring/live/README.md) showed successful transfer on novel combinations of learned fragments despite this limitation. The reopened personal store held 157 execution records at 433,554 bytes during this scan.

Public acquisition used 52 Inkling calls and 32,686 positions. Follow-up numerical and wording investigations used 149 additional calls and 42,594 positions. **Combined across these arms, 201 calls and 75,280 positions.** The separate actor-role experiment and bypass comparisons are outside this total. To verify the final offline arm add `--activated` to `verify.py`.
