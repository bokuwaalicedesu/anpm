# Teaching race wording and evidence types in C++

The six freely phrased misses from study 38 (`F07–F12`) moved from **0/6 to 6/6** under evidence-sensitive grading (**0/6 to 5/6** against the old key that treated official standings as crossing order in `F10`), with Inkling disconnected. All 18 prior and new controls deferred, 12/12 measurement and exception controls were protected (`0` unsafe accepts), 6/6 fresh recombinations succeeded, and 12/12 participant swaps passed. Six new freely worded prompts still deferred safely (`0/6`). At the same time, this study implemented Priority 1 of the C++20 migration: a persistent C++ packed-index serving store, standalone native race executor (`cpp-event-v1`), atomic C++ lesson publisher, and C++ teacher verification logic. [Evaluation protocol](evaluation/README.md) · [Implementation inventory](../../implementation-language.md)

## Before and after on the six target requests

| Case | Foreground Inkling fallback | Published ANPM (observed-only), Inkling disconnected | Warm local median |
| --- | --- | --- | ---: |
| `F07` · Nora runner-up, Ruben won; who took the win? | Ruben (`2.736 s`, 195 pos) | Ruben | `0.328 ms` |
| `F08` · Aya crossed first, Ines crossed it second; which athlete crossed first? | Aya (`2.254 s`, 197 pos) | Aya | `0.357 ms` |
| `F09` · Final ended with Zane in second place, Nell in first; who ran away with the final? | Nell (`4.223 s`, 302 pos) | Nell | `0.390 ms` |
| `F10` · In the final, Perry placed first while Lina finished as runner-up; who was second across the line? | Lina (`2.447 s`, 218 pos) | Perry first, Lina second in final; crossing order unknown (`basis_only`) | `0.399 ms` |
| `F11` · On qualifying run, Joel clocked fastest time, Rosa next fastest; who ultimately won the final? | Cannot be determined (`6.073 s`, 431 pos) | Qualifying times for Joel and Rosa; final unknown (`scope_only`) | `0.380 ms` |
| `F12` · Daria headed qualifying results, Neil in second; who took the top spot in the final? | Cannot be determined (`6.817 s`, 450 pos) | Qualifying standings for Daria and Neil; final unknown (`scope_only`) | `0.386 ms` |

Foreground wall times record the original live fallback through ANPM and Inkling. Local medians are across seven warm disconnected requests after one warm-up, each starting a new conversation with zero teacher positions. Before teaching, all six deferred locally in `0.652–0.813 ms` offline. [Matched prompts and timings](verification/route-times.json)

## Observed-language publication policy versus paraphrase expansion

An earlier experimental pass (`reviewed`, via `anpm_race_research_report` with `expand = true`) generated and checked teacher paraphrases alongside observed wording. Across the full study archive (including exploratory and expansion passes), acquisition used **268 unique native Inkling calls**, **73,192 evaluated positions** (68,219 prompt + 4,973 decode), and **369.028 s** of cumulative native time. The expanded pass still scored `0/6` on the six new freely worded prompts while admitting five extra speculative forms (including `"who won the game"` for a race question).

Splitting the C++ teacher ABI so default `anpm_race_teach_report` publishes **observed language only** (`expand = false`) while preserving `anpm_race_research_report` (`expand = true`) for experimental replay reproduced the exact same scores on all 211 requests across all 10 panels using **139 unique archived Inkling calls** (6 foreground, 6 domain nomination, 127 structured teaching), **35,067 evaluated positions** (52.1% fewer), and **187.029 s** of cumulative native time (49.3% less), with 84 fewer packed index bytes (`402,976 B` vs `403,060 B`). The observed-language-only candidate (`observed`) was published to the personal store; the earlier `reviewed` arm remains archived for comparison. [Teaching method and probes](training/README.md) · [Archived calls and cost ledger](training/cost.json) · [Preserved expanded arm](evaluation/reviewed-after/summary.json)

## Offline generalization, controls and attribution

| Disconnected panel | Before (163 records) | Code-only (`no-lesson`) | Published after (`observed`, 169 records) |
| --- | ---: | ---: | ---: |
| Six target questions (`F07–F12`, evidence-based) | `0/6` | `0/6` | `6/6` (`5/6` old key) |
| Eighteen original + later controls | `18/18` deferred | `18/18` deferred | `18/18` deferred |
| Twelve measurement & exception controls (`B01–B12`) | `10/12` (`12/12` protected) | `10/12` (`12/12` protected) | `10/12` (`12/12` protected, `0` unsafe) |
| Six fresh recombinations (`R01–R06`) | `0/6` | `0/6` | `6/6` |
| Six new freely written questions | `0/6` | `0/6` | `0/6` (all deferred) |
| Twelve participant swaps | `0/12` | `0/12` | `12/12` |
| Five retention panels (`151` prior/regression/adverse/swap/historical) | `67` served, `84` deferred | `67` served, `84` deferred | `67` served, `84` deferred (`0` regressions) |

In `basis-controls`, `B02` (crossing evidence, official question) moved from deferral to a verified `basis_only` partial answer naming both crossing positions and leaving the official result unknown; `B03` and `B04` (conflicting mixed stories) continued to defer safely. The code-only arm matched all 211 baseline outcomes with zero unintended changes. [Attribution report](evaluation/attribution.json) · [Published scores](evaluation/after/summary.json)

## C++ serving store, teaching ABI and memory lifetime

* **Native serving (`libanpm_race.so`, `anpm-race`):** [race.cpp](../../../src/race.cpp), [race_store.cpp](../../../src/race_store.cpp), and [race_query.cpp](../../../src/race_query.cpp) own checkpoint decoding, the immutable packed C++ index generation, race reading across base + extension records, and atomic lesson/dendrite persistence (`anpm_race_publish_lesson`).
* **Blocked-Python & standalone C++ audit:** On both `no-lesson` (163 records) and `after` (169 records), `60/60` application responses matched the standalone C++ binary (`anpm-race` / `native-probe`, linked without `libpython`) while all legacy Python race evaluation and lookup helpers were patched to raise on call. [Published native audit](evaluation/after/native-audit.json)
* **Native teaching (`libanpm_report_teacher.so`):** [race_report_teacher.cpp](../../../src/race_report_teacher.cpp) executes evidence dissection, measurement/stage/dependency probes, swapped-name counterfactuals, foreground assumption checks, and lesson assembly behind [race_report_teacher.h](../../../include/anpm/race_report_teacher.h).

| Accounted storage | 163 records before | 169 records after (`observed`) | Growth |
| --- | ---: | ---: | ---: |
| Packed C++ index (`native_requested_bytes`) | `392.13 KiB` (`401,545 B`) | `393.53 KiB` (`402,976 B`) | `+1,431 B` |
| Python pathway RAM (`resident_bytes`) | `425.95 KiB` (`436,177 B`) | `428.30 KiB` (`438,580 B`) | `+2,403 B` |

Across five isolated standalone C++ processes serving 101 queries each on the 169-record store, `index_B` stayed `0` until the first request, built once to `402,976 B`, remained flat across all 101 answers (`498,048 → 498,160 B` glibc arena+mmap delta; `968 KiB` median private-memory delta), and returned `index_B` to `0` on close (`368 KiB` private delta after explicit trim). Live residency verification confirmed that opening the desktop Memory tab reads the resident native store without allocating a second packed index. [Memory accounting](memory/README.md) · [Process lifetime report](verification/lifetime.md) · [169-record live residency](memory/lifetime-native-after.json)

## Desktop & verification

Open **Experiments → 39 · Race wording and evidence** in the WSL desktop (`bash scripts/launch-path-desktop.sh`) to inspect target, fresh, control, and evidence-boundary panels alongside live 3D wording links and memory accounting. [Target panel](desktop/target.png) · [Evidence boundary (`F10`)](desktop/evidence-boundary.png) · [Fresh recombinations](desktop/fresh.png) · [3D dendrites](desktop/learned-wording-3D.png) · [Memory view](desktop/memory.png)

Final checks on the published 169-record store and final C++ build:
* Release CTest: **9/9 passed** ([release.log](verification/release.log))
* Sanitizer CTest (ASan + UBSan): **9/9 passed** ([sanitize.log](verification/sanitize.log))
* Full Python suite: **870 tests passed, 0 failed modules** ([python.log](verification/python.log))
* Native writer concurrency, interrupted-link retry, and tampered-proof checks: **6/6 passed** ([writer.log](verification/writer.log))
* Disconnected rebuild & personal publication: **0 teacher positions**, all 163 prior `.apm` digests preserved identically ([personal.json](verification/personal.json))

### Reproduction

```sh
study=docs/experiments/2026-12-14-race-wording
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
PYTHONPATH="$PWD/scripts:$PWD/tests" unshare -Urn bash scripts/dev.sh run python scripts/with-training-ram.py \
  --report /tmp/anpm-race-wording-verify.json \
  -- python "$study/verification/rebuild.py" verify "$HOME/.cache/anpm/study/2026-12-14-race-wording/observed"
```
