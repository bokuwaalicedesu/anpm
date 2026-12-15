# Adaptive Neural Pathway Memory

The [race wording and C++ migration study](docs/experiments/2026-12-14-race-wording/README.md) teaches the six freely phrased race misses from study 38 (`0/6 → 6/6` evidence-based, `0/6 → 5/6` original key) while introducing the persistent C++ race serving store (`libanpm_race.so`, `anpm-race`), atomic C++ lesson publisher, and C++ teacher verifier (`libanpm_report_teacher.so`) under an observed-language-only publication policy (`163 → 169` records). Open **Experiments → 39 · Race wording and evidence** for before-and-after answers, the `F10` official-versus-crossing evidence boundary, 3D wording links and memory accounting. [Implementation-language inventory and migration handoff](docs/implementation-language.md)

The [incremental race study](docs/experiments/2026-12-14-event-reader-update/README.md) measures what Inkling can add to a published reader after four fallbacks. Open **Experiments → 38 · Teaching an existing race reader** for individual before-and-after answers, the untouched wording panel and storage measurements.

The [race study](docs/experiments/2026-12-14-event-scope/README.md) follows two placings through teaching, offline inference and a check of which round the passage describes. Open **Experiments → 37 · Race results and qualifying** to inspect the answers and their source evidence.

The [relationship-learning study](docs/experiments/2026-12-14-text-relations/README.md) follows how the local teacher taught ANPM to identify people from the wording of an event and a comparison. [Phase 3 through prompt 209](docs/experiments/2026-12-14-text-relations/public/README.md) tests travel and savings calculations. Open **Experiments → 36 · People and events in text** for disconnected evaluations and matched timing comparisons.

The earlier [purchase study](docs/experiments/2026-12-14-purchase-transfer/README.md) measures clause recombination, teacher-assisted learning and memory. [Phase 3 through prompt 193](docs/experiments/2026-12-14-phase3-resumed/README.md) includes all 128 offline results and the next public source. Both are in desktop experiment group **35 · Transfer and public lessons**.

The [experiment index](docs/experiment-index.md) links the archived studies, including their failures and raw evidence. The [example-induction study](docs/experiments/2026-12-13-example-induction/README.md) tests a new concept learned through Inkling’s API against an existing price pathway. The [unit-pricing study](docs/experiments/2026-12-13-topic-distillation/README.md) follows wording acquisition and source verification. The [Phase 3 corpus](docs/experiments/2026-12-13-phase3-corpus/README.md) contains prepared teacher inputs. The [first live Phase 3 study](docs/experiments/2026-12-13-phase3-first32/README.md) follows 32 inputs from teacher observation through disconnected testing and compares teaching intervals.

The [automatic quantity teaching study](docs/experiments/2026-12-13-quantity-teaching/README.md) follows one ordinary request from empty memory through background qualification to disconnected numerical inference. The [container-reference study](docs/experiments/2026-12-13-scope-teaching/README.md) tests whether Inkling can teach the same arithmetic graph to serve references to a box, an order and a roll. The [continued Phase 3 report](docs/experiments/2026-12-13-phase3-next-eight/README.md) includes the resumable acquisition and disconnected-probe commands. The [choice and slot study](docs/experiments/2026-12-13-choice-role-teaching/README.md) follows six ordinary fallbacks through router teaching, checks independent wording offline, and continues the public stream through prompt 96.

ANPM investigates when a validated numerical procedure can replace repeated model computation while retaining correct behavior on fresh inputs. This milestone establishes the local model, modifiable inference engine and measurement environment.

A model can teach a versioned ANPM capability through the native Inkling connector, a chat completions endpoint, or ANPM’s local submission API. The teaching guide includes commands for verified lessons, offline composition and transferring a checkpoint. [Portable teaching guide](docs/portable-teaching.md)

## Working in WSL

The working repository is `/home/david/projects/anpm` on Ubuntu 20.04.6 WSL2. The engine, weights and build trees live under `~/.local/share/anpm`. All commands below run in the Linux shell.

```bash
cd ~/projects/anpm
bash scripts/dev.sh info
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

New project code uses C++20 and GCC 13. The numerical experiment environment uses Python 3.12.16. The helper uses uv to install the packages in `uv.lock` into a per-checkout virtual environment on ext4. The host prerequisites are Bash, Git, uv, GCC/G++ 13 and access to the WSL NVIDIA driver. The source build helper provisions CUDA compiler components under the ANPM user directory. [Build and toolchain details](docs/engine-build.md)

## Local model

The checkpoint is **Inkling 2 Mini, 8GB-32K GGUF**. The desktop's native observer uses a 4,096-token context, one request slot and full GPU layer offload. The plain serving baseline uses 2,048 tokens. Pass `--ctx-size 2048` to the observer to reproduce earlier experiments. The 32K in the filename identifies the quantization variant. [Measured observer context and GPU buffers](docs/experiments/2026-12-12-floating-island/context.md)

Desktop general-text inference sizes the native answer allowance from the full conversation after chat formatting and tokenization. It reserves eight positions in the serving slot. Automatic mode can make one additional request if the model fills the slot before producing any visible answer. Both attempts and their costs appear in the trace. An explicit output cap still applies. The live text router accepts an entire prompt up to 4,096 characters. [Measured input and output limits](docs/experiments/2026-12-13-phase3-first32/limits/README.md)

To run a one-request smoke test from an idle GPU, use the following command. It starts its own server, checks the arithmetic result and placement, records the token and memory counters, and shuts down that process.

```bash
bash scripts/dev.sh run python scripts/inkling.py smoke --gpu-layers 99 --ctx-size 2048 --token-check
```

To serve the model interactively, start it in a WSL terminal. Its local API is at `http://127.0.0.1:18767/v1`. Use Ctrl-C in that terminal to release the GPU.

```bash
bash scripts/dev.sh run python scripts/inkling.py serve
```

In a second WSL terminal, send a plain user message. The server reads its local calendar date and weekday when it formats each chat request. The default timezone is `Asia/Tokyo`. Set a different IANA timezone with `serve --timezone Pacific/Honolulu`. Use `serve --raw-prompt` to reproduce the earlier control without clock context. The `smoke` command uses the original template.

```bash
curl -fsS http://127.0.0.1:18767/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"anpm-inkling-2-mini","messages":[{"role":"user","content":"What day is today"}],"temperature":0}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["choices"][0]["message"]["content"])'
```

For a terminal-independent session, run the following from the project root. Stop this unit before measuring cold startup or running the native throughput benchmark.

```bash
systemd-run --user --collect --unit=anpm-inkling --working-directory="$PWD" \
  /bin/bash "$PWD/scripts/dev.sh" run python scripts/inkling.py serve
curl -fsS http://127.0.0.1:18767/health
systemctl --user stop anpm-inkling
```

## ANPM composition desktop

Open **Experiments → 22 · Teach concepts before application** for the RAM, goods-tax app and food-science studies. Each study teaches component relationships before attempting a fresh project. In **Inference → Full response**, a Python app emitted by the verified goods compiler can be saved as a runnable file. [Curriculum order, frozen test cases and generated applications](docs/experiments/2026-12-13-concept-first-studies/README.md) · [How the three components appear in Memory](docs/experiments/2026-12-13-semantic-memory-view/README.md)

Conversation is the default in **Inference**. Try “Generate a red house” and then “make it blue” in the same conversation. The rendered image inspector shows the parent revision, selected mesh and material, scope, and time spent in the renderer. Try “What is RAM?” and subsequent why or who questions for a text example. **Training → Router teaching** shows which subject relationships have passed their checks. [Automatic teaching experiment](docs/experiments/2026-12-13-automatic-teaching/README.md) · [Recovery of the sleep worker](docs/experiments/2026-12-13-sleep-recovery/README.md)

Open **Pipeline → Subtask study** to inspect a mixed request clause by clause, including the exact text Inkling received. The same study shows three learned clarification pathways, repeat timings, and what changed when the missing inputs were supplied. [Measured results and reproduction](docs/experiments/2026-12-12-subtask-learning/README.md)

In **Pipeline**, choose **Warmed comparison** to see the second-bypass control and the teacher-learning route. The first bypass in each trial is excluded. [Teaching rules, mixed-coverage handoff and matched timing study](docs/experiments/2026-12-12-fallback-audit/README.md)

Open **Pipeline** to follow a prompt through ANPM and the local Inkling service. Choose a measured route in the overview. **Layer visits** shows all 48 transformer visits and their state slots. **One reply** follows real prompt positions through sampling to the visible answer. Select an ANPM component to inspect binding, teacher admission or the arithmetic nodes. [Prompt-to-answer diagrams and recorded examples](docs/experiments/2026-12-12-prompt-flow/README.md)

Run `bash scripts/launch-path-desktop.sh` from WSL to open **ANPM · Composition console**. Enter a request or choose an example. Select a component in the architecture diagram to see its role. After running a prompt, inspect the predicted tasks, evidence words, scores, validation results, and the engine that answered. General live text prompts go to Inkling unless a compatible procedure has been admitted. The experimental task labels are observations. The admission store determines whether ANPM can execute a supported procedure.

Everyday requests on the **Inference** and **Memory** pages share **Persistent ANPM**. Opening the desktop again restores its admitted pathways. To watch the first encounter in a controlled empty store, open **Memory → New isolated experiment**. Press **Ask** on the suggested percentage question. Once Inkling answers and ANPM admits the equation, the nodes appear in dependency order. The next suggested question changes the phrasing, inputs and unit. Ask it and select an illuminated node for its recorded values. The **Live request** tab shows the answer and request time. Choose **Persistent ANPM** under **Source** to return to everyday learning. Earlier desktop sessions and isolated experiments remain available there. [Live walkthrough](docs/experiments/2026-12-07-live-memory/README.md)

In **Memory**, choose **Published · compiled percentage pathways** to explore the three procedures in 3D. Drag to orbit, scroll to zoom, and Shift-drag to pan. Click a node for its operands and teacher evidence. Select a single pathway for a closer view, or choose **2D** for the flat diagram. The flat view supports scroll-wheel zoom, **−**, **+**, **Fit view** and scrollbars. [3D overview](docs/experiments/2026-12-07-pathway-3d/overview.png)

**Memory use** shows retained pathway bytes after teaching, the packed node/edge allocation and checkpoint bytes. **Persistent ANPM** shows the same RAM store used by ordinary inference and its durable checkpoints. **Storage fields** displays the selected operation’s opcode and ordered operand bytes. [Desktop proof and node inspector](docs/experiments/2026-12-07-grounded-pairs/desktop.md) In **Experiments**, architecture **4 · RAM-resident numerical pathways** contains the before/after language-binding study and the matched inference timings. [Experiment and reproduction](docs/experiments/2026-12-07-ram-pathways/README.md)

For a committed pathway the RAM index keeps its 32-byte contract ID, packed executable graph or legacy program, and numerical qualification flag. The checkpoint holds the canonical contract and full teacher receipt. Warm execution looks up the graph by ID. Selecting a procedure in **Memory → Storage fields** opens its evidence for inspection. **Memory use** shows both the current index size and the recorded before/after comparison across the 12 saved pathways. A pending manual or batched admission keeps its metadata in RAM until a successful checkpoint. [Byte counts and reproduction](docs/experiments/2026-12-12-cold-evidence/README.md)

**Memory → Index benchmark** compares the current growing store, a frozen Python dictionary and a packed C++ read index for the same 12 saved pathways. The panel shows owned bytes and measured lookup times, including Python result decoding. **Experiments → 11 · Packed pathway index** contains the study overview. The live learning path continues to use the growing store. [Protocol and measured results](docs/experiments/2026-12-12-packed-index/README.md)

Open **Training → Learn execution order** for the current experiment. **Compare routes** measures ordinary Inkling, the earlier hand-written grammar and the currently installed learned router on the same prompt. Select **Routing evidence** for the observed cue, support and fallback reason. Select **Executed pathways** for the actual operands, intermediate values and timings. **Train / resume lessons** reuses durable teacher observations. A clean store first needs the two numerical lessons under **Learn fee and discount**. [Order acquisition](docs/experiments/2026-12-07-learned-order/induction.md) · [Fresh scope evaluation](docs/experiments/2026-12-07-order-scope-transfer/README.md) · [Original data availability and the system RAM stop](docs/experiments/2026-12-07-original-data/README.md)

Select **Training → Learn fee and discount** to teach or resume the original two money lessons in your existing personal ANPM. **Compare both** runs a fresh prompt through ordinary Inkling and the trained pathways. **Inkling only** runs the control. Select a recorded request to inspect the executed nodes, each operand and the measured value passed between the two pathways. **Teacher lessons and memory** shows the original evidence, handoff and worker times, and retained bytes. Under **Experiments**, select **6 · Continual pathway training** for the methodology, cases and measurements. Use **Assets** to inspect outputs from each engine side by side. [Training framework and CLI](docs/continual-training.md) · [Composition experiment](docs/experiments/2026-12-07-continual-composition/README.md) · [Background learning benchmark](docs/experiments/2026-12-07-grounded-background/README.md)

For the current six-task study, open **Experiments → 5 · Grounded computational pathways → Paired timings**. The **Mode** switch runs the six on an empty isolated ANPM twice, on the existing growing ANPM, or on **Inkling only (bypass ANPM)** with identical inputs. Each row identifies the answering route, acquisition time, repeat time and a matched independent bypass measurement when available. [Six-case study and desktop table](docs/experiments/2026-12-07-grounded-pairs/README.md) · [How graph edges are decided and stored](docs/pathway-relationships.md) · [Teacher curriculum design](docs/teacher-curriculum-plan.md)

Open **Experiments** and select an **Architecture**, then an **Experiment**. The overview names the research question, how the architecture works, both sides of the comparison, the method, and the result. Router training studies and skill admission experiments appear together under **3 · Teacher-first composition**. In **Six requests before and after skill admission**, open the paired timings to see who answered each request. Use the run button to repeat the comparison in a fresh private store. [Paired execution study](docs/experiments/2026-12-07-skill-pairs/README.md) · [Router training and validation](docs/experiments/2026-12-07-router-six/README.md)

Open **Benchmarks → Execution routes** to see who answered, how many requests took each route, total and median time, and the direct Inkling time for the same prompts. The paired table names the engine on each side. The separate assisted six-request study includes pricing, calendar and image inputs, with per-case artifacts and grades. [Route timings](docs/experiments/2026-12-07-pathway-latency/report.md) · [Six original requests with tools and images](docs/experiments/2026-12-07-six-supported/README.md) · [Percentage panels with the available token budget](docs/experiments/2026-12-07-percentage-budget/README.md)

Select **Memory** to inspect live admissions or choose a published experiment under **Source**. Select a concept, procedure or step to inspect its fields and connections. For a multi-branch example, choose **Published · percentage change**. Each request binds its own values to an admitted contract. The six-request study also explains each repeat route when you select a row under **Paired timings**. [Memory representation and fallback diagnosis](docs/experiments/2026-12-07-concept-memory/README.md) · [Percentage study](docs/experiments/2026-12-07-percentage/README.md)

**Examples** includes a numerical temperature conversion and the fixed Tokyo and Los Angeles calendar experiment. The live path supports validated calendar procedures, bounded Celsius/Fahrenheit conversion, and one-step percentage-change calculations. The learned observer can describe other work. After a grounded pathway has been admitted, both input pages can execute it on a new request. Use **Attach PNG** for an oven display, radio panel, or tabbed museum sketch. A retail request fetches a fresh Janie’s Mill one-pound oats quote. The calendar pathway uses the request instant and named timezone. A visual request that defers to the regular text-only Inkling service supplies OCR text and geometry from the selected PNG. **Transformer visits** exposes a separately captured model trace. [Article experiments and diagrams](docs/experiments/2026-12-07-inkling-article/README.md) · [Teacher-first admission](docs/experiments/2026-12-07-admission/README.md)

To start only the ordinary-inference service on port 18769 use `bash scripts/launch-path-desktop.sh --server-only`. Live admissions use a RAM index with binary checkpoints in `~/.local/state/anpm/pathways` by default. Each deliberate isolated experiment keeps its checkpoints under `pathways-experiments`. The persistent store carries forward compatible checkpoints from the earlier `pathways-sessions` layout. Original session checkpoints and traces stay available for inspection. Older studies with an explicit SQLite path retain their original storage format.

## Reproducing the control

The original source checkout is `~/.local/share/anpm/src/llama.cpp`. It is pinned to upstream `b12622` at `19bc41dbb41e858eebc269b49ccdec1f0d28880c`. A local branch named `codex/anpm-hybrid` marks the starting point for inference changes. Compare each experiment to the original revision and preserve its diff with the result.

```bash
bash scripts/dev.sh run bash scripts/setup-inkling-engine.sh cuda
bash scripts/dev.sh run python scripts/bench-inkling.py --output /tmp/anpm-baseline-new.json
```

On this machine the verified weights are already available at `~/.local/share/anpm/models/Inkling-2-Mini-8GB-32K.gguf`. On a fresh machine, place the published GGUF there and verify its hash. The launcher accepts `--model` and `--server` for alternative local paths.

```bash
cd ~/.local/share/anpm/models
echo 'b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699  Inkling-2-Mini-8GB-32K.gguf' | sha256sum --check
```

## Research record

- [Research log](docs/research-log.md) records the owner's hypothesis, engineering decisions and observed results by date.
- [Engine selection](docs/engine-research.md) records the model and quantization provenance, runtime alternatives and the state that matters for loop-aware experiments.
- [Research context](docs/research-context.md) connects prior work to falsifiable comparisons, controls and acceptance criteria.
- [Experiment records](docs/experiments/) hold the raw measurements. [The original handover](docs/HANDOVER.md) preserves the starting proposal.


The native 3D Memory view displays **dendrites**, the validated typed inputs one pathway receives from another. Select an oven-to-temperature connection to inspect its sending and receiving nodes, then run a labelled display image to see the value it carries. The retail scope study uses the same kind of connection to apply a learned percentage graph after eligibility checks. [Architecture, limitations and paired experiments](docs/experiments/2026-12-07-context-composition/README.md)

Accepted training lessons now trigger automatic dendrite discovery. The background worker searches qualified graphs for shared numerical operations and uses teacher observations to validate compatible grounded ports. The native study reports both saved arithmetic and measured CPU time. [Automatic discovery study](docs/experiments/2026-12-07-dendrite-discovery/README.md)

Independent numerical questions in the desktop app now use a prepared C++20 arena on supported graphs. Build it with `bash scripts/dev.sh check`. The normal `auto` setting uses exact Python arithmetic when the native rational range is exceeded or the shared library is unavailable. Set `ANPM_NUMERIC_BACKEND=python` to run the original numerical control. After a native request, **Memory → Memory use** reports native arena and prepared-plan capacities alongside pathway RAM. [Native benchmark](docs/experiments/2026-12-07-native-arena/README.md) · [Teacher evidence and future compaction](docs/teacher-and-node-lifecycle.md)

The native desktop can plan an oven-temperature condition followed by a shopping subtotal. **Inference → Examples → Oven photo and conditional oats subtotal** supplies the demo prompt and image. **Experiments → Conditional request planning** shows the two routes, individual decisions and timings. The **Offline consolidation** study compares five physical arrangements of the same 15-pathway snapshot. To scan the current store in report-only mode, run `bash scripts/dev.sh run python scripts/consolidate-anpm.py --output /tmp/anpm-sleep-current.json`. [Conditional experiment](docs/experiments/2026-12-12-conditional-planner/README.md) · [Consolidation experiment](docs/experiments/2026-12-12-sleep-selection/README.md)


The pre-acquisition conditional planner is archived for reproducible comparisons. The native **Pipeline → Conditional router** diagram follows a predicate through nomination, validation, branch selection and retail execution. The **Learned concept nomination** experiment shows the established route beside the opt-in model and records why the default was retained. [Architecture freeze and replay commands](docs/experiments/2026-12-12-next-concept/README.md) · [Updated request pipeline](docs/experiments/2026-12-12-prompt-flow/README.md)

The default desktop planner can learn a scoped comparison such as “falls below” from an ordinary Inkling fallback. Open **Experiments → Learning unfamiliar comparisons from fallback** for the original answer, background boundary checks and restarted local runs. Set `ANPM_PHRASE_LEARNING=off` to disable acquisition and use of these bindings. [Learning experiment and scope](docs/experiments/2026-12-12-fallback-phrases/README.md)

The native desktop **Experiments → Direct C++ consolidation** study compares the growing runtime, expanded shared definitions and direct calls on the same learned store. **Compare layouts** shows the actual shared calls, memory accounting, latency and the deployment decision. That historical study included serving-process memory in its deployment decision. [Experiment, reproduction and offline replay](docs/experiments/2026-12-12-direct-consolidation/README.md) · [Activation and rollback commands](docs/experiments/2026-12-12-direct-consolidation/generation-lifecycle.md)

## Choosing when ANPM sleeps

In the WSL desktop, open **Training → Consolidation**. **Sleep now** requests one background inspection, including when no new lessons are pending. **Manual** lets learning accumulate until you request a pass. **Automatic** waits for a minimum batch and a quiet interval. You can also restrict starts to a daily window in a timezone of your choice. The initial policy is eight checkpoint changes and sixty quiet seconds with no time restriction. Returning to inference gives the foreground request priority. The screen reports the reason for waiting, the number of pending changes and the last decision. Sleep now ranks complete packed graph bytes. A replacement must save graph bytes, preserve behavior and meet the public inference p95 limit. Process memory is diagnostic. [Selection rules](docs/sleep-qualification.md) · [Packed-graph experiment](docs/experiments/2026-12-12-packed-selection/README.md) [Method, measurements and reproduction](docs/experiments/2026-12-12-automatic-sleep/README.md)

**Inference** shows the path from the prompt to the answer. Its meter reports exact visible-answer tokens per second on every route, alongside Inkling prefill and decode throughput when the model runs. [How the three rates are measured](docs/experiments/2026-12-12-automatic-sleep/viewer-meter.md) Select a run to see which clauses executed locally, which went to Inkling, how the answer was gathered and what the teacher supplied for learning. Open **Pipeline** for the model layers and the offline candidate-selection diagram.

## Experimental image generation

Open **Inference → Render image…** to compare Inkling alone, ANPM with teacher fallback, or ANPM alone. All three use the same isolated Three.js renderer. Software WebGL2 is the default so the RTX 4070 remains available for inference. The personal WSL store contains the learned studio and lighthouse graphs. [Setup and commands](research/scene-renderer/README.md) · [Original renderer comparison](docs/experiments/2026-12-12-scene-rendering/README.md) · [Compiled graph measurements and PNGs](docs/experiments/2026-12-12-scene-pathways/README.md)

The serving binder first matches the saved material template. For supported two-object studio paraphrases, it can also match object roles, spatial relations, camera and lighting constraints against an admitted scene. A unique match can change the requested material colors. Ambiguous or unsupported changes defer. A separate offline pilot measured how well Inkling could teach relation wording for a cone and a box. Its learned rules were evaluated in the experimental harness. [Serving-route results](docs/experiments/2026-12-12-scene-router-transfer/evaluation.json) · [Offline teacher pilot](docs/experiments/2026-12-12-scene-router-transfer/teacher-pilot/README.md)

Recent desktop teaching studies cover [the user’s Inference-window tests](docs/experiments/2026-12-12-desktop-learning-audit/README.md), [automatic explanation paths](docs/experiments/2026-12-12-sky-explanations/README.md), [integer learning](docs/experiments/2026-12-12-count-induction/README.md) and [relative calendar routing](docs/experiments/2026-12-12-relative-day/README.md). The [teaching lifecycle](docs/teacher-and-node-lifecycle.md#ordinary-requests-and-teachable-evidence) shows how a completed teacher answer can become a persistent graph.

The [calendar composition study](docs/experiments/2026-12-12-calendar-compound/README.md) and [inventory wording study](docs/experiments/2026-12-12-inventory-phrasing/README.md) document the two December 12 Inference-window regressions.

**Training → Router teaching** shows what the persistent ANPM learns about routing after ordinary Inkling fallbacks, including requests outside image generation. **Render image → Run details** separates the reason Inkling was called from the reason ANPM accepted or withheld its scene. [Automatic router training and configuration](docs/continual-training.md#router-teaching-after-an-ordinary-fallback) · [Violet-ring repeat and timings](docs/experiments/2026-12-12-repeated-violet-scene/README.md)

### Teaching a transfer during a conversation

**Inference** opens a new conversation by default. Start with “I have 8 apples and give 3 to a friend.” Then try “Then I give 2 to a neighbor” and “How many apples do I have now?” The first unfamiliar construction goes to the connected teacher. The trace shows how ANPM verifies who gains or loses the items. Later turns can supply fresh amounts or refer to a verified holding. Use **Next turn** to continue. Select **New conversation** to start with empty holdings and keep the learned pathways. Turn **Conversation** off for a standalone request. The fixed comparison runs with its own inputs in either mode. [Learning and session diagram](docs/teacher-and-node-lifecycle.md#learning-who-gains-or-loses-an-item) · [Conversation experiment and timings](docs/experiments/2026-12-13-session-transfer/README.md)

The native Experiments panel includes diagrams of the same receipt graph before and after physical consolidation, paired memory measurements, and runnable receipt apps. Automatic teaching can also enroll a recognized introductory subject in a background applied lesson or qualify words observed during fallback. [Receipt consolidation](docs/experiments/2026-12-13-tax-consolidation/README.md) · [Teaching from introductions](docs/experiments/2026-12-13-foundation-to-components/README.md) · [Learning from wording misses](docs/experiments/2026-12-13-auto-food-recovery/README.md)

The native Experiments panel also includes the preservation study. Inkling taught how a request can grant write access to one object's paint while another object must stay unchanged. The held-out checks compare graph IDs, material overrides and every pixel outside the target. [Study](docs/experiments/2026-12-13-preserved-scene-edits/README.md) · [General model-pluggable teaching proposal](docs/portable-teacher-harness.md)

In **Experiments**, select **31 · Learning when ordered counting applies** for the before/after counting panel, repaired desktop requests and the next public training batches. Each comparison includes the source request, decision and elapsed time. [Study and traces](docs/experiments/2026-12-13-count-scope/README.md)

Select **32 · Understanding counting instructions** in the desktop Experiments tab to compare the original missed forms, changed numbers and independent questions. Each arm records the route, bound inputs, output, and elapsed time. [Counting language and clarification study](docs/experiments/2026-12-13-count-meaning/README.md)

Select **33 · Learning purchase roles** in the desktop Experiments tab to inspect which item owns each amount, the four historical purchase questions, and the independently written transfers and boundaries. [Purchase-role study](docs/experiments/2026-12-13-purchase-roles/README.md)

Open **Experiments → 34 · Connecting purchase facts** for the 0/8 purchase repair, independently written prices and controls, and two matched Inkling-only and ANPM-only timings. The additional coaching study tracks what the two fresh misses taught the persistent ANPM. [Study, frozen scores and reproduction](docs/experiments/2026-12-14-purchase-relations/README.md)

**V2 semantic routing and teaching (15 December 2026).** **Assist** is the desktop and native CLI default. Choose **Inference → V2 reader → off** for the original route or **shadow** to observe the semantic proposal without changing the answer. **Learning** shows model versions, new evidence, progress and lesson outcomes. The native teaching worker uses the existing queue policy and the connected teacher. See [V2 evidence and operating instructions](docs/experiments/2026-12-15-v2/README.md), [earlier opt-in results](docs/experiments/2026-12-15-semantic/README.md), and [which components still use Python](docs/implementation-language.md).
