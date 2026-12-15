# Teaching an existing race reader after four fallbacks

The published reader went from **2/6 to 6/6 offline** on the previous reserve. The six included two questions for which the passage established qualifying standings alone. All twelve original controls continued to defer. The learning transferred to six new combinations of familiar expressions. Six freely reworded questions still needed Inkling. [Evaluation and individual answers](evaluation/README.md)

## Before and after on the same six requests

| Case | Before teaching | Updated ANPM, Inkling disconnected | Updated time |
| --- | --- | --- | ---: |
| Sadie came in second and Will finished first | Inkling fallback, 2.238 s | Will | 0.590 ms |
| Which runner won the race? Toby took first place | Inkling fallback, 1.882 s | Toby | 0.589 ms |
| Kian came in first and Jean came in second in the final | Inkling fallback, 2.614 s | Kian | 0.575 ms |
| Elin and Alec in qualifying | ANPM answered Elin | Elin | 0.353 ms |
| Faye first and Ivo second in qualifying, asked who won the final | ANPM reported qualifying only | Faye first, Ivo second, final unknown | 0.341 ms |
| During qualifying, Dora finished first and Hugh finished second, asked who won the final | Inkling fallback, 3.197 s | Dora first, Hugh second, final unknown | 0.649 ms |

The four fallback times are the actual foreground wall times for those completed requests through ANPM and Inkling. Each updated time is the median of seven local requests after one warm-up. Each request began a new conversation. Training ran separately. The receipt includes the time to defer offline and the before time for the two questions ANPM already served. [All matched prompts, answers and timings](verification/request-times.json)

## What changed

Previously the publishing guard skipped teaching if the event reader existed. We added a way to publish incremental language lessons against the immutable base. In this run Inkling taught two placing expressions (“came in first” and “came in second”), two questions (“which runner won the race” and “which runner finished first”), and two qualifying-stage modifiers (“during qualifying” and “while qualifying”). Each verified record connects to the existing reader. Multiple records can supply language to one request. The stage-selection logic still uses the original two-rank representation. The desktop can identify the words supplied by each extension. [Teaching receipts and failed proposal](training/README.md) · [Publication protocol](method.md)

One proposed question asked who crossed the finish line first. A penalty can give the official win to another runner. The first candidate accepted that equivalence. We introduced checks that change the relationship between crossing order and official placing. Inkling then rejected the proposal before the personal store received the lesson. Across the foreground calls, domain nominations and verification probes, the experiment used **51 unique native calls**, **11,425 evaluated positions** and **57.707 seconds** of cumulative native elapsed time. [Acquisition cost](training/cost.json)

## How well did it transfer?

| Disconnected evaluation | Before | After |
| --- | ---: | ---: |
| Six target questions | 2/6 correct | 6/6 correct |
| Twelve original controls | 12/12 deferred | 12/12 deferred |
| Six fresh combinations of place, question and stage wording | 0/6 correct | 6/6 correct |
| Six freely phrased new questions | 0/6 correct | 0/6 correct |
| Six additional fresh controls | 6/6 deferred | 6/6 deferred |
| Sixteen changes of name or clause order in the four target constructions | 0/16 correct | 16/16 correct |

A fresh question asked who came first in qualifying. Orla came first in qualifying and Finn came first in the final. ANPM selected **Orla**. On “Nora was the runner-up and Ruben won. Who took the win?” it deferred. The free-wording diagnosis tested the question and the evidence independently. On all six it could locate both parts but could neither interpret the question nor bind every placing. [Fresh prompts](evaluation/fresh.json) · [Fresh outcomes](evaluation/after/fresh.grades.json)

The new code with the original 159 records reproduced the prior outputs across the 175 requests in the seven evaluation panels. The learned additions accounted for the new answers. All forty historical adverse cases and 22 earlier controls continued to defer. The acquired records and proofs were reproduced from archived Inkling responses with the model unavailable. [Code-only comparison](evaluation/attribution.json) · [Disconnected rebuild](verification/portable.log)

## What the memory counters measure

| Accounted storage | 159 records before | 163 records after | Growth |
| --- | ---: | ---: | ---: |
| Packed C++ index | 391.64 KiB | 392.13 KiB | 502 bytes |
| Python pathway RAM | 424.83 KiB | 425.95 KiB | 1,150 bytes |

The packed C++ index includes both a directory and the executable data. In the original screenshot its single 401,043-byte allocation comprised an 8-byte header, 159 directory entries of 40 bytes each and 394,675 bytes of programs and graph data. The desktop builds that snapshot on refresh and releases it after measuring. The active Python store retains the pathways as byte objects with digest keys, records and lookup structures. That representation accounted for 435,027 bytes. The **33.19 KiB difference** arose from the way those same records were held. Adding the counters would count the shared executable content twice. Teacher evidence on SSD, Inkling weights and total process memory are measured separately. The figures here use the same 159 fully reopened checkpoints before teaching, then 163 after. [Exact byte breakdown](memory/README.md)

Open **Experiments → 38 · Teaching an existing race reader** in the native desktop. **Paired timings** compares the old and updated answer to each prompt. In **Memory**, the highlighted extension nodes show the expressions that contributed to a selected request. [Before and after](desktop/target.png) · [Fresh wording](desktop/fresh.png) · [3D dendrites](desktop/learned-wording-3D.png)

## Reproduction

From the Ubuntu checkout, rebuild the four additions from the two original race checkpoints and the archived native evidence. The script checks the digest of each new checkpoint and proof and runs the six target prompts. The original full personal store is unnecessary for this isolated replay.

```sh
study=docs/experiments/2026-12-14-event-reader-update
PYTHONPATH="$PWD/scripts:$PWD/tests" unshare -Urn bash scripts/dev.sh run python scripts/with-training-ram.py --report /tmp/anpm-race-update-ram.json -- python "$study/verification/replay_archive.py"
```

The personal publication separately verified that all 159 original checkpoint digests were preserved. [Published checkpoint digests](verification/personal.json) · [Archive of native teaching responses](training/native.tar.gz) · [Desktop instructions](desktop/README.md)

The final test run passed 866 Python tests. Release and sanitizer CTest each passed 7/7. An earlier test caught the desktop renaming the existing pathway memory label. The revised label reads “Pathway RAM (Python)” and retains the existing terminology. The retry test also reproduced each worker decision after a simulated interruption between admission and completion, with Inkling offline. [Final Python suite](verification/python.log) · [Release CTest](verification/release.log) · [Sanitizer CTest](verification/sanitize.log) · [Recovered decisions](training/retry.json)
