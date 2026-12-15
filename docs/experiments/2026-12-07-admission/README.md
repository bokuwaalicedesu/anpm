# Teacher-first admission of calendar procedures

The owner specified that Inkling must answer the first request for a context that ANPM has yet to learn. Recognizing a context and having a validated procedure for it are two different events. In the earlier frozen experiment we deliberately seeded a trained router and a bank of functions, then allowed a new combination of those functions to answer immediately. That tested whether composition was possible. This experiment starts with an empty store of admitted procedures and measures acquiring and reusing them. [Earlier experiment](../2026-12-07-moc/README.md)

![How ANPM handles a calendar request](composition.png)

[Editable draw.io diagram](composition.drawio)

## What learns

The active lightweight router has three supervised logistic classifiers. They predict the task family (calendar or other), temporal reference (today, tomorrow, yesterday or explicit date), and format (ISO date or weekday with ISO date). They use word features, including adjacent word pairs for reference and format. The original experiment fitted weights on 80 templated calendar requests and 16 negative examples. The active version adds six labelled ordinary current-day questions, for 102 training examples. For the supported short “what day is today” forms, an explicit desktop convention requests the weekday and ISO date. The trace exposes this default and the effective text. Timezone parsing, guards, type signatures and the five primitive calendar functions are supplied. The fitted bank loads before the first request. It is distinct from the initially empty admission database. [Training source](../../../scripts/moc_live_router.py) · [Classifier and supplied operations](../../../scripts/moc_core.py) · [Fitted weights and supervision](../../../benchmarks/moc-calendar-bank-v2.json)

A first encounter sends the original user text to Inkling. A system message supplies the clock-grounded calendar date in the bound zone and the required output format. For “tomorrow” it supplies today's date in that zone. Inkling computes the requested answer. If supported, the planner then constructs a candidate program. Admission requires a completed visible native answer, agreement with an independent GNU date calculation and checks on the procedure at two changed inputs. A failed check leaves the procedure unavailable. Unsupported contexts still get ordinary inference and a run trace. The published record contains the typed operation sequence, scope, teacher request identity, answer digest and validation evidence. Dates, zones and answer strings are not used as reusable outputs. [Serving path](../../../scripts/moc_client.py) · [Admission and oracle](../../../scripts/moc_admission.py)

On a compatible later request, the store looks up the procedure by router/policy version, task, temporal reference, offset, format and argument schema. It binds the current values, then executes the stored operations. Changing the place or date can change the answer without a new admission. Changing today to tomorrow requires another admission in this prototype. Live learning currently adds procedure records. The router weights change during explicit offline training. The prototype has yet to learn a new primitive from Inkling's activations or automatically train on unsupported chat messages.

## Measured with an empty store

Each request ran in a fresh Python process against the same isolated SQLite database and a resident Inkling 2 Mini 8GB model on the RTX 4070. Greedy generation used 256 tokens maximum. A monotonic clock inside `ask_moc` timed each request including candidate validation and synchronous database admission where applicable. Python process startup, desktop rendering and run-history writes were outside this interval. The two “today” calls changed wording, instant and zone. The two “tomorrow” calls used December 31, 2026 at 15:30 UTC. The check used hard-coded expected answers independently of model output.

| Request | Answer | Served by | Evaluated positions, prompt + continuation | Duration |
|---|---|---|---:|---:|
| “what day is today”, Tokyo default | Friday, 2027-01-01 | Inkling, first encounter | 61 + 84 | 1,956.63 ms |
| “What day of the week is it today in Los Angeles?”, later fixture | Monday, 2028-02-28 | ANPM, prior procedure | 0 + 0 | 1.23 ms |
| Tomorrow’s weekday and date in Tokyo | Saturday, 2027-01-02 | Inkling, first encounter | 70 + 181 | 3,265.54 ms |
| Tomorrow’s weekday and date in Los Angeles | Friday, 2027-01-01 | ANPM, prior procedure | 0 + 0 | 1.15 ms |

The two warm requests inherited the corresponding teacher request IDs from durable records. For Tokyo tomorrow the admitted program was `local_date → shift_days → weekday_iso`. In Los Angeles the same program returned a different answer. All four labeled outputs matched. The database grew from an absent file (zero bytes) to 8,192 bytes holding two procedures, including SQLite pages. Each row in the table is one observation. No aggregate speedup or operation-level NCAR was estimated. The first implementation run and the subsequent verification both produced these route and correctness outcomes. In the verified implementation the first native answer precedes even candidate planning. [Verified timings and counts](verified/summary.json) · [Earlier integration run](first-pass/summary.json) · [Cold trace](verified/tomorrow-first.json) · [Warm trace](verified/tomorrow-second.json)

We also submitted the exact original question twice through the WSLg form using the live Asia/Tokyo clock and another isolated empty store. Both displays read **Monday, 2026-12-07**. The first request used Inkling (61 prompt + 84 continuation positions, 2,218.27 ms) and admitted the procedure. The repeat executed that procedure (zero positions, 0.79 ms). [Live desktop traces](desktop-live-pair.json)

## Desktop and runtime checks

The only live desktop mode is composition. Its first-encounter view identifies who answered, the proposed operations and evidence for admission. The warm view shows the executed operations and their current input/output values. The observer on port 18769 is compiled separately from the prior token-replay experiment. Two identical direct ordinary requests both performed 38 prompt and 92 continuation positions, and explicit replay requests were rejected. The older raw studies are retained as research history. [Entry screen](desktop-entry.png) · [First encounter](desktop-cold.png) · [Reused procedure](desktop-warm.png) · [Native endpoint acceptance checks](native-observer.json)

## Reproduce in WSL

The study uses the same physical model, RTX 4070, CPU, WSL distribution, Python and GCC versions as the previous experiment. The new native observer is built against pinned llama.cpp b12622. The launcher checks the active backend identity. Release and sanitizer CTest runs passed all four groups and Python discovery passed all 38 tests. [Implementation and evidence checksums](SHA256SUMS) [Hardware and environment](../2026-12-07-moc/environment.txt) · [Observer overlay](../../../native/llama.cpp-b12622-observe.patch)

```bash
cd ~/projects/anpm
bash scripts/launch-path-desktop.sh --server-only
bash scripts/dev.sh check
study_dir=$(mktemp -d)
bash scripts/dev.sh run python scripts/check-moc-admission.py --output-dir "$study_dir/results"
bash scripts/dev.sh run python scripts/check-inkling-observer.py --output "$study_dir/observer.json"
bash scripts/dev.sh run python scripts/moc_live_router.py --train "$study_dir/router.json"
cmp "$study_dir/router.json" benchmarks/moc-calendar-bank-v2.json
```

The script opens a new database in the requested output directory. Regular desktop sessions keep their admissions and history. [Reproduction script](../../../scripts/check-moc-admission.py)
