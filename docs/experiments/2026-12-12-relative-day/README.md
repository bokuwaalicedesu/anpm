# Why “what day is tomorrow?” kept asking Inkling

The personal desktop history contains three unsuccessful attempts to recall tomorrow's calendar pathway. Each reached Inkling and returned a correct answer, “Tomorrow is Sunday, 2026-12-13.” Each recorded `unrecognized` with empty bindings. The same store had already admitted a tomorrow procedure when asked for the weekday and ISO date in Los Angeles. A subsequent Tokyo request used it. [Seven relevant historical requests](before.json)

## The missing step

The desktop assigned weekday plus ISO date as its default display for a plain **today** question. Other relative days needed explicit display wording. The frozen domain classifier rejected “what day is tomorrow?” before it could nominate the procedure. Appending “with weekday and ISO date” to that wording still failed the domain head in a diagnostic.

The desktop adapter now binds the relative reference on a small set of complete date questions, preserves any recognized zone, and passes an explicit field request to the existing domain, reference and format heads. Source and effective wording are both in the normalize trace. Inkling sees the original prompt on a miss. The typed contract includes the relative day, offset, output format and two inputs, UTC instant and zone. Every hit uses the current inputs to resolve the local calendar day, shift it and format it. A new admission requires a completed teacher answer matching the GNU date oracle and agreement of the candidate procedure on two changed clock/zone bindings. The frozen calendar bank still has its original digest. The test covers supported plain relative-day phrasings.

## What ran

The normal desktop entry point, `ask_moc(..., grounded=True)`, received the unedited user prompt against a new temporary RAM store with its standard durable checkpoint policy. The second request used the same store. A new RAM index reopened the checkpoint for the timezone and leap-day cases. The last request read the personal store. The calls used `save=False` to keep experimental prompts out of personal chat history. Every row is one observation on Ubuntu-20.04 WSL2, with the normal local Inkling 2 Mini service. [Receipts, bindings and node inputs and outputs](results.json)

| Case | Answer | Route | Request wall time | Inkling prompt / decode positions |
| --- | --- | --- | ---: | ---: |
| Empty store, “what day is tomorrow ?” | Sunday, 2026-12-13 | Inkling, followed by admission | 14,360.370 ms | 62 / 108 |
| Immediate repeat | Sunday, 2026-12-13 | ANPM | 0.508 ms | 0 / 0 |
| “What day will it be tomorrow in Tokyo?” | Saturday, 2027-01-02 | ANPM | 0.387 ms | 0 / 0 |
| “What's tomorrow's date in Los Angeles?” | Friday, 2027-01-01 | ANPM | 0.334 ms | 0 / 0 |
| “What day is tomorrow in UTC?” on 2028-02-28 | Tuesday, 2028-02-29 | ANPM | 0.408 ms | 0 / 0 |
| Original wording on personal ANPM | Sunday, 2026-12-13 | ANPM | 0.602 ms | 0 / 0 |

The two city requests used the same UTC instant, 2026-12-31 15:30. Tokyo had entered January 1. Los Angeles was still on December 31. The isolated store grew from zero to one checkpoint. The personal request found the already validated contract. The original Inkling request receipt reported 370.567 ms for prompt processing and 1,962.298 ms for generation. The ordinary call took 14,324.948 ms wall-clock on the shared service. These single observations include harness and service waiting and cannot measure isolated model throughput.

## Reproduction

From the WSL repository root with the normal local teacher running:

```bash
bash scripts/dev.sh run python docs/experiments/2026-12-12-relative-day/exercise.py /tmp/anpm-relative-day.json
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_moc_live_router test_moc_core test_moc_client
```

The live-clock answer depends on the day of execution. The independent year-boundary and leap-day cases use fixed instants. Add `--check-personal` if the personal ANPM already has a validated tomorrow procedure. The focused suite passed all 24 tests, including the frozen training-bank fingerprint and fallback on unknown locations, conflicting references or tenses, multiple zones, translations and holiday questions.
