# Automatic router teaching from ordinary Inkling fallback

After automatic publication and a fresh process, ANPM reused the original scene for **two of three previously unseen color-and-wording variants**. It also answered a new subtraction and two new date cases without Inkling. All **seven scene controls** deferred and all **four text controls** reached the teacher boundary.

| Frozen measure | Before | After |
|---|---:|---:|
| Scene positives accepted with requested roles and colors in a rendered PNG | 1/5 | 5/5 |
| Scene positives preserving the original graph, layout and correct pixels | 1/5 | 3/5 |
| Scene negative controls deferred | 7/7 | 7/7 |
| Correct local text positives | 2/7 | 7/7 |
| Text negative controls preserved | 4/4 | 4/4 |

The stricter scene score was **8/12 → 10/12**, counting required deferrals. Text improved **6/11 → 11/11**. Every accepted output in the after panels used zero Inkling prompt and decode positions. Each comparison represents one observation per case.

## What trained the router

1. We asked Inkling to draw a blue cone to the left of a red cube, starting with an empty isolated scene store. It emitted a 37-operation, 54-edge scene. The teacher module and compiled 635-byte graph rendered identical PNGs. The 909-byte record includes bindings and header. The first model request used 199 prompt and 685 decode positions in 13.29 seconds. This scene plus three previously validated calendar and integer checkpoints seeded the experiment. [Seed receipt](runs/seed/learning.json)
2. Next we submitted “Draw a blue cone on the left-hand side of a red cube.” The router missed. Ordinary Inkling took 10.25 seconds (202 prompt and 512 decode positions) and generated a different composition and framing. The new graph passed independent re-emission and PNG comparison. Persisting the router observation and waking its worker took 11.43 ms. [Fallback and queue receipt](runs/binary-cycle/scene-fallback/inference.json)
3. The shared queue captured five more genuine foreground observations, including two attempts at the same calendar prompt. With a batch threshold of 30 and maximum wait of 65 seconds, the detached worker processed these six automatically. All foreground requests returned before the first saved offline classification. The worker made eight additional local Inkling calls (1,072 prompt and 14 decode positions), verified three observations, withheld three, and published five serving rules in a **981-byte binary generation**. That size measures the packed router head. Graph checkpoints, the evidence journal and in-process objects occupy additional space. [Timeline](runs/binary-cycle/cycle.json) · [Job outcomes and probe IDs](evaluation/results.json)
4. We started fresh Python processes to evaluate the frozen prompts against persisted memory. Scene tests used ANPM-only mode and actual isolated software WebGL at 1024 × 768. Text tests used the desktop's public ask_moc entry point. During the text evaluation a test instrument stopped and recorded any call to the native teacher, so a deferred row carries no generated answer. The foreground training calls used real Inkling.

## Which graph drew each image?

| Request | Graph | Route time | PNG render | Strict result |
|---|---|---:|---:|---|
| Original blue cone, red cube | Original | 5.65 ms | 954 ms | Pass |
| Exact wording from teaching fallback | Second graph | 1.01 ms | 846 ms | Different layout |
| Render the yellow cone on the left-hand side of the green box | Original | 5.88 ms | 845 ms | Pass |
| Show a red cone on the left-hand side of a blue cube | Second graph | 1.67 ms | 827 ms | Different layout |
| Make a green cone on the left-hand side of a yellow box | Original | 1.75 ms | 875 ms | Pass |

For the two fresh original-graph passes, the learned relation bound the cone and box to mesh IDs **22 and 27**, with material IDs **21 and 26**. Both fixed object masks had 100% requested hue coverage; 100% of measured background pixels retained their original colors. The seven controls swapped roles, reversed direction, negated the spatial claim, required touching, left direction unspecified, substituted a sphere, or added a colored object. [Frozen wording](evaluation/panel.json) · [Per-case routes and pixels](runs/scene-after/verified.json)

The original graph starts with 840de12b. The second starts with f85d7950. The exact teaching request has a direct checkpoint for the second composition. The red-cone/blue-cube variant also matched the second checkpoint's existing material template, which took precedence over the original graph's learned relation. Both images had correct roles and colors when independently graded against the second layout. Their changed framing failed the preregistered original-image comparison. [Secondary image-space diagnostic](evaluation/secondary-graph-pixels.json)

[Original scene](runs/seed/scene.png) · [Second teacher scene](runs/binary-cycle/scene-fallback/scene.png) · [Fresh yellow cone and green box using the original](runs/scene-after/fresh_1/scene.png) · [Fresh red cone and blue cube using the second graph](runs/scene-after/fresh_2/scene.png)

## What the text router learned

The plain questions had working admitted pathways before the experiment. The new rules associated the “Quick question” introduction separately with integer subtraction and calendar requests. The router checked the bound inner task for each answer.

| After restart | Observed result | Route time |
|---|---|---:|
| Wrapped subtraction, 23 minus 5 | 18 | 0.39 ms |
| Same introduction, fresh 41 minus 13 | 28 | 0.40 ms |
| Tomorrow from a December 12 Tokyo reference | Sunday, 2026-12-13 | 2.71 ms |
| Tomorrow from a December 13 Tokyo reference | Monday, 2026-12-14 | 0.68 ms |
| Today from that December 13 reference | Sunday, 2026-12-13 | 0.62 ms |

The first calendar fallback used its 256-token ceiling, consumed 255 decode positions and ended with no visible answer. The worker classified it as calendar and withheld the lesson. A second public request with an explicit 1,728-token limit produced the correct weekday and ISO date at EOS after 776 decode positions (15.12 seconds end-to-end), enabling verification against the clock. Real arithmetic returned “18” in 1.56 seconds at EOS. [Calendar receipt](runs/binary-cycle/calendar-expanded.json) · [Text before](runs/text-before/verified.json) · [Text after](runs/text-after/verified.json)

The incomplete subtraction received the offline nomination UNCLEAR and was withheld. A request to invent an alphabet was incorrectly nominated as scene generation; its foreground answer also exhausted the budget. No serving rule was admitted. The other controls included negation and an added operation. These measurements cover one spatial relation and two text domains. Open-domain accuracy remains unmeasured.

## Reproduction

[Method and thresholds](evaluation/METHOD.md) · [Freeze fingerprints](evaluation/frozen.sha256) · [Pixel grader](evaluation/grade.py) · [Machine-readable summary](evaluation/results.json) · [Binary generation](runs/binary-cycle/store/router-teaching-v1/model.bin)

The authoritative run is in runs/binary-cycle. Its ask_moc process had loaded the older 256-token fallback policy when that policy was updated on disk. The second calendar call ran in a new process with the explicit allowance. An earlier engineering attempt in runs/automatic used a worker launched during development that published an experimental JSON head. The binary study started from untouched seed files and real new teacher observations.

The input panel was frozen before training. The image grader was finalized using only the cold seed before any post-training renders. It verifies spatially anchored color and silhouettes, stability of surrounding pixels and graph identity. Reverse-color checks confirm that it rejects an untouched reference passed off as a recoloring. Artistic quality was outside this experiment. [Oracle controls](evaluation/oracle-controls.json)

From the WSL checkout use the repository Python environment. For live replication, run evaluation/cycle.py with a new run name and the local Inkling service. If the first calendar answer is empty, evaluation/long_calendar.py submits the same question with the larger allowance. The automatic worker schedules itself. A larger-budget calendar call submitted after the first worker finishes may create a second generation. Wait for zero pending jobs before testing. Run exercise.py and grade.py for each domain; use ANPM_ROUTER_TEACHING=manual to read the published head in an isolated evaluation store. The model and offline renderer use the checkout's configuration.

## Installed desktop and regression checks

The personal store learned an integer-expression introduction through the ordinary request entry point. Inkling answered the first question, “Quick question: what is 23 minus 5?”, in 1,689.95 ms. Its background lesson used 255 offline teacher positions. In a fresh process, “Quick question: what is 41 minus 13?” returned **28** in 8.28 ms with zero Inkling positions. This is a single transfer observation. The Training tab displayed its verified domain and generation. [First request](personal/first.json) · [Changed operands](personal/transfer.json) · [Native Training inspector](../2026-12-12-repeated-violet-scene/desktop.json)

440 project Python tests passed across 89 modules in separate interpreters. The per-module harness avoids a Tk teardown failure observed when running all GUI modules inside one interpreter. Both the Release and ASan/UBSan CTest configurations passed 7/7. The independent renderer suite passed 48 tests with software rendering enabled. [435 project tests](project-tests.log) · [Five text verifier tests](text-router-tests.log) · [Release](ctest-release.log) · [Sanitizers](ctest-sanitize.log) · [Renderer](../2026-12-12-repeated-violet-scene/renderer-suite.log)

Final text checks also reject teacher answers that name a different relative day despite giving the same numeric date. Temperature and percentage introductions require counterfactual checks against independent oracles and their verified operation contract. These two domains have local regression coverage. The live held-out measurement above covers the calendar, integer and scene domains.
