# How ANPM reads a race and reports a qualifying result

The source lesson was “Who won the race? Iris finished first and Will came second.” This study asks whether one Inkling answer can teach ANPM to join two placings in the same race, use them with other names and distinguish a preliminary result from a final. The offline baseline used the existing, populated ANPM. It deferred on the source and every fresh question. [Baseline grades](evaluation/baseline.grades.json)

## What the teaching loop learns

On the initial fallback Inkling answered “Iris won the race, since she finished first.” The application queued this ordinary request for teaching. From that example Inkling proposed placing expressions, questions for the requested rank and language for identifying the stage. The learner changed names, reversed clause order and made the same people occupy different places in qualifying and the final. A proposal can enter the reader only if its checks pass. Asking who won on evidence that someone “scored first” illustrates one of the failed checks. The first score and the final standings can have different leaders. [Source request](training/source.json) · [Method and original failure](method.md)

The implementation supplies a representation for participants, ranks one and two, an event stage, and the source of each assertion. It also supplies the scope-selection operation and the English format for reporting an unknown final result. The acquired content is the language that binds to these operations. The two records are linked by a dendrite. One reads the participants' placings and round. The other selects the requested placing in that round. The participants are bound anew from the text at request time. Their names and placings are transient. The persisted dendrite records the fixed reader-to-selector dependency. The Python executor looks up both contract keys in RAM and checks the selector program. A trace connects each assertion to its original characters. During local inference the reader checks the whole question and the whole placing clauses. [Reader and selector](../../../scripts/moc_event_scope.py) · [Automatic teaching entry point](../../../scripts/moc_router_text.py)

## How we tested

A separate evaluator froze the first panel before looking at the teacher proposals. It separated the source, eight fresh direct questions, four qualifying-only passages, two passages describing both stages, and eight controls. Its strict grade checks both grounded participants as well as the visible answer. After the first independent pass the primary panel became a regression set. A second sealed panel remained closed through the final candidate selection. All disconnected runs used the ordinary application entry point inside a network namespace and checked for teacher calls. [Panel design and grading](evaluation/README.md)

The first admitted reader returned Iris and answered three of four fresh unlabelled races. It deferred on all ten stage-related requests. Although the authoring model had proposed “in qualifying” and “in the final,” its batched grader lost the distinction. The verifier then asked a single question per story, changed the winners across rounds and explicitly checked what the story left unknown. [First scores](evaluation/first.grades.json) · [Misses by cause](evaluation/first.reasons.json)

## What the promoted reader did offline

| Evaluation | Direct answer or scoped report | What the other cases did |
| --- | --- | --- |
| Original teaching prompt | Iris | Both grounded placings refer to the same race. |
| Four fresh ordinary races on the first panel | 3 correct names | One unfamiliar question deferred. |
| Four questions explicitly asking about a stage | 3 correct names | One deferred. Only one of the three met the stricter requirement that both participants were explicitly tied to the same round. |
| Four final questions with qualifying evidence | 2 complete qualifying reports | One reported only the explicitly scoped runner-up and withheld the final. One deferred. |
| Two passages with separate qualifying and final standings | 1 correct name | One deferred. |
| Untouched reserve | 1 of 4 direct names and 1 of 2 complete qualifying reports | The other four answerable requests deferred. All four controls deferred. |

On the reserve, “In qualifying, Elin came first and Alec came second” supported the answer **Elin** when asked who came first in qualifying. When asked who won the final on evidence that Ivo placed second and Faye finished first in qualifying, ANPM reported their qualifying placings and said the final result was unknown. “Toby took first place and Lana finished second. Which runner won the race?” still deferred. The evidence clauses were readable, but the question form was unfamiliar. In the primary panel it correctly picked Ivan as the final winner after Hazel had won qualifying. [Untouched reserve](evaluation/reserve/final.grades.json) · [Primary source evidence](evaluation/final.audit.json)

The controlled swaps isolate stage selection using known language. ANPM selected the right participant on all 16 same-stage cases. On all eight final questions backed only by qualifying it gave the qualifying placings and withheld the final. The reverse eight deferred. All eight primary controls, four reserve controls and forty additional adverse cases deferred. The 19 historical local answers stayed available and the 22 historical controls continued to defer. No wrong winner was observed on these panels. [Stage swaps](evaluation/swaps/final.grade.json) · [Adverse cases](evaluation/adverse/final.grade.json) · [Historical regression](evaluation/prior36/final.grades.json)

## Cost to teach, store and answer

| Same prompt through each route | Inkling alone | ANPM with Inkling disconnected | ANPM with online fallback |
| --- | ---: | ---: | ---: |
| Iris and Will | 2,084.77 ms | 0.339 ms, Iris | |
| Different names and reversed clause order | 1,516.85 ms | 0.352 ms, Hugo | |
| Qualifying standings only | 4,172.92 ms | 0.409 ms, qualifying report | |
| Explicit final standings | 1,783.53 ms | 0.382 ms, Hugo | |
| Two claims to first place in the final | 3,225.63 ms | 1.110 ms to defer | 3,482.52 ms through Inkling |

Each teacher timing is one measured request after an excluded warm-up on that prompt. The engine reported zero cached prompt positions on the measured requests. Each local time is the median of five whole application calls following a warm-up. The table excludes the time for desktop painting. ANPM evaluated zero teacher positions on every disconnected request. In the conflicting case the online teacher described a possible tie. The text established no unique winner. [Raw route measurements](matched/timing.json) · [Timing harness](matched/measure.py)

Acquiring and revising the lesson took 294 unique Inkling calls and 125,749 evaluated positions, including the initial answer, the domain nomination and unsuccessful attempts. The calls sum to 646.205 seconds of reported native elapsed time. The teaching was far more expensive than answering a learned example. The receipt archive rebuilds both learned records with identical content digests in a fresh empty ANPM with networking disconnected. [Teaching history](training/README.md) · [Cost ledger](training/cost.json) · [Archived receipts](training/native.tar.gz) · [Verified records](verification/published.json)

The persistent ANPM grew from 157 to 159 records. The packed C++ index grew from 390.52 to 391.64 KiB, an increase of 1,149 bytes. The resident Python pathway store grew from 423.39 to 424.83 KiB, an increase of 1,473 bytes. The persisted dendrite added 116 bytes in the link store. Existing record checksums were preserved. Proof receipts live separately on disk. The reader and selector for this study execute in Python. [Before and after](memory.json)

## Desktop and reproduction

Open **Experiments → 37 · Race results and qualifying**. Select the reserve study for the first-contact grades or select the timing study to compare the three routes. The inspector highlights the source spans for people, positions and stages. The Memory tab shows the reader-to-selector dendrite and the data it carried for the selected request. [Qualifying-only screenshot](desktop/scope_only.png) · [3D graph](desktop/scope_only-3D.png) · [Route timings](desktop/route-timings.png)

Run the following from the Linux checkout. The first two commands use only the archived teaching evidence. The third uses the installed growing store to evaluate the 23 primary examples in new conversations. Choose a new result label on each rerun. For a clean numerical comparison, the two newly admitted records are identified in the nomination manifest.

```sh
study=docs/experiments/2026-12-14-event-scope
python3 "$study/training/meter.py" verify
PYTHONPATH="$PWD/scripts:$PWD/tests" unshare -Urn bash scripts/dev.sh run python scripts/with-training-ram.py --report /tmp/anpm-race-rebuild-ram.json -- python "$study/verification/transfer.py" archive
bash "$study/evaluation/run.sh" replication "$HOME/.local/state/anpm/pathways"
```

The reader currently acquires its first verified language bank for this event contract. Adding a phrase to an already published reader requires a versioned merge and regression check. The reserve failures are retained as evidence for that work. This experiment establishes a specific operation over two reported placings. Extending it to open-ended event understanding remains a research question. [Environment](verification/environment.log) · [Python suite](verification/final-python.log) · [Release CTest](verification/release.log) · [Sanitizer CTest](verification/sanitize.log)
