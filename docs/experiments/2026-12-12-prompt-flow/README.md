# From a prompt to an answer

Where does ANPM get a chance to answer? The desktop harness can send a request straight to the local Inkling service, or give ANPM the prompt first. ANPM works with the requested operation and its arguments. A usable saved program can answer with fresh values. Falling back sends the original request and its applicable system instructions or supplied observations through a full model call.

![Complete request path. Inkling inference is on the left, ANPM execution on the right, and teacher admission below.](overview.png)

Open **Pipeline** in the native desktop and select a **Route** to highlight just the components used by that example. Select a box to inspect its inputs, output and role. Use the tabs above the diagram to go inside the engine, the graph, or learning. The examples are recorded requests. Opening the diagrams reads the study files and leaves the personal pathway store untouched. [Full-size vector diagram](overview.svg) · [Desktop screenshot](desktop.png)

## The default teaching loop

Open **Pipeline → Teaching loop**. Use the route menu to follow a house edit, an explanation, an unresolved five-W review or a sleep trigger. The foreground user can receive the teacher's answer. ANPM records the teacher identity, answer and reason for the miss. A domain verifier can turn supporting evidence into a source-local claim. The offline router worker reviews wording and unresolved cases. Its five-W review of a missing room sketch identified the missing room and shelf and produced an advisory observation. [Native five-W inspector](../2026-12-13-automatic-teaching/native-teaching.png) · [Actual teacher review](../2026-12-13-automatic-teaching/unresolved-first.log)

![A teacher fallback records its origin and evidence. Supported relationships pass through a verifier. Unresolved reviews can produce advisory five-W observations. Saved changes can queue sleep separately from serving the next request.](teaching.png)

**Pipeline → House & RAM** follows two relationships from teaching through reuse. A house revision identifies the scene that “it” refers to in the dialog. Inkling nominates a paintable part, and the verifier checks the target material and protected parts. A different house tests a prediction fixed before grading. The native “make it blue” run selected mesh 14 and material 13 and showed their promoted relationship in the inspector. Starting a new conversation cleared the active image. [House and RAM diagram](teaching-examples.svg) · [Native house inspector](../2026-12-13-automatic-teaching/native-house.png) · [Desktop conversation and PNGs](../2026-12-13-conversational-recolor/native-desktop.json)

A RAM explanation binds a subject **and** a facet. “What is RAM?”, “Why is RAM like that?” and “Who benefits most from RAM?” can share a subject and select different evidence. A successful lesson may queue the remaining five-W questions through the same verifier. This differs from the five-W review of an unresolved miss, which only proposes evidence for future work. A specific setting or property can require a narrower claim. The program reconstructs the requested verified answer spans. [Native subject-and-facet inspector](../2026-12-13-automatic-teaching/native-concept.png) · [Recorded RAM conversation](../2026-12-13-concept-explanations/final/conversation.json) · [Different scopes in the same subject](../2026-12-13-concept-explanations/final/scoped.log)

The published claim index can notify sleep after learning. The scheduler recovers a missed notification on restart and coalesces duplicate notifications. The personal manual trigger and the optional change-count and idle trigger keep consolidation separately configurable. Sleep compares the packed executable layouts, checks behavior and requires independent end-to-end latency evidence before promotion. The evidence and teaching indexes remain available under each arrangement. [Sleep recovery and actual receipts](../2026-12-13-sleep-recovery/README.md) · [Native Pipeline checks](../2026-12-13-automatic-teaching/native-pipeline.json)

## Follow a fallback into the next request

Open **Pipeline → Fallback learning**. The first row shows the ordinary answer, the second follows Inkling’s background comparison trials, and the third follows a later request through the existing oven and retail pathways. The learned association binds one predicate to an operator in a particular context. The next request supplies its own photograph, threshold, quantities and price. Select **Experiments → Learning from unfamiliar comparisons** for the actual requests, answers and the separate serving and qualification costs. [Vector diagram](phrase-learning.svg) · [Acquisition study](../2026-12-12-fallback-phrases/README.md)

![First response from Inkling, background probes with a rejection branch, then scoped reuse by ANPM](phrase-learning.png)

## Follow a mixed request through the conditional router

Select **Pipeline → Conditional router** to inspect the earlier frozen nomination experiment on the oven-and-oats path. The established binder runs first. With the experimental model explicitly enabled, an unfamiliar comparison phrase can nominate a strict or inclusive comparison. The executor still requires an unambiguous subject, compatible units, both branch counts and an appropriate retail input port. An unreadable temperature can clarify locally. If only the subtotal port is missing after reading the oven, the teacher can receive the outstanding price question separately. [Native atlas scene as SVG](conditional-router.svg) · [Router experiment and frozen architecture](../2026-12-12-next-concept/README.md)

![Teacher-labelled comparison nominations, request-time guards and the selected retail branch](conditional-router.png)

## Where to follow a message, a token and a layer

The **Overview** includes both the Inkling transformer and the separate ANPM execution path. Three scales are visible in the model lane.

| Scope | What enters it | What repeats or ends |
|---|---|---|
| One submitted request | The current desktop experiment sends a system message and the current user message. The template joins them into one prefix. | The prefix is evaluated in causal batches. A later submission starts another request. Prior desktop prompts are not automatically appended by this harness. |
| One generated token | At first, scores come from the final prompt position. On subsequent steps, the input is the ID just sampled, the next position and the accumulated sequence state. | A continuing token goes through embedding, transformer and output head. An end-of-generation ID can stop the request immediately. |
| One transformer evaluation | Each input position has an embedding. Many known prompt positions can travel through the layers in a batch. | Six early layers establish the prelude. The 12 middle layers run three passes, then the six final layers lead to the vocabulary head. |

[**Layer visits**](schedule.svg) shows each of the 48 visits in execution order. Read left to right on each row, then continue on the next row. Blocks 5, 11, 17 and 23 have full causal attention. The other physical blocks use a 1,024-position sliding window. Select the same physical block in different rows to inspect its sequence-state slot. For example, block 6 appears at visits 7, 19 and 31 with slots 6, 24 and 36. These visits reuse its block weights. On the second and third middle passes the engine starts again from the prelude and injects signals derived from the preceding pass. Those signals are internal numerical tensors. Chat messages enter at the request boundary. The block numbers and attention configurations come from the installed GGUF, and the visit and state-slot order comes from the pinned loop builder. [GGUF schedule reader](../../../scripts/moc_model_layers.py) · [Loop implementation](https://github.com/ggml-org/llama.cpp/blob/19bc41dbb41e858eebc269b49ccdec1f0d28880c/src/models/inkling2-loop.cpp#L65-L114)

[**One reply**](reply.svg) follows the archived 200-litre control and first-encounter requests. Their 163 prompt IDs occupied positions 0–162. The scores at 162 selected the first model-message marker. Feeding that ID at 163 selected the second ID. The first visible answer piece, `220`, was sample 312. Sample 330 was an end-of-message marker. The engine evaluated it at position 492 and sampled the end-of-generation marker as sample 331. That last selection finished the request after **330 decode evaluations**. Select **ANPM only** to compare: the warm graph executed arithmetic nodes with the supplied values and returned text directly. [Native request builder](../../../scripts/moc_client.py) · [Sampling settings and native trace collection](../../../scripts/path_native_client.py) · [Recorded IDs](examples.json)

The archived overview describes the original examples. In the current runtime the fourth request can teach its own missing-input clarification. A qualified portion of an independent compound request can also run locally. [Current route measurements](../2026-12-12-subtask-learning/README.md)

## Follow one question four ways

The first comparison below was a single observation per route. For a scored second bypass after an excluded warm-up, measured prompt-cache reuse, and a direct test of partial pathway coverage, see the [fallback and benchmark audit](../2026-12-12-fallback-audit/README.md).

| Request and starting condition | Who answered and what happened | Model positions, prompt + decode | Wall time |
|---|---|---:|---:|
| [Inkling only](overview-control.svg) · A 200-litre tank increased by 10%. Find its new volume. Explicit bypass. | Inkling answered **220 litres**. The harness skipped ANPM. | 163 + 330 | 7,124.51 ms |
| [Inkling + ANPM](overview-hybrid.svg) · Identical request and system policy. Empty isolated ANPM. | ANPM bound the inputs and found no admitted graph. Inkling answered **220 litres**. ANPM verified the visible equation and saved one graph. | 163 + 330 | 7,005.16 ms |
| [ANPM only](overview-hit.svg) · A container started with 60 kg and grew by 17.5%. Give the new weight. Same store. | The binder reached the same contract. Its six nodes calculated **70.5 kg**. The local formatter returned the answer and working. | 0 + 0 | 0.451 ms |
| [ANPM defers to Inkling](overview-defer.svg) · “A rate changed by 10 percent. How much?” Same store. | The base and requested quantity could not be bound. ANPM deferred before contract lookup. Inkling explained what information was missing. The store still held one graph. | 154 + 201 | 4,262.97 ms |

The first two calls had identical rendered-prompt hashes, all 163 prompt IDs matched, and the teacher returned the same visible equation. One wall-clock observation per request includes the Python harness and applicable synchronous admission. The server and weights were already loaded. The timers exclude GUI painting and history writes. Background discovery may finish outside the request. These observations identify which work ran. Repeated interleaved trials would be needed to estimate a latency difference between the two model calls. [Exact prompts, answers, sampled IDs, evaluated positions and graph events](examples.json)

## Reading the boxes in the sketch

| Box in the sketch | What it corresponds to in the running system |
|---|---|
| Prompt → decoder | The host receives a string, selected mode and available request context. On the ANPM route it passes text into the domain handlers. On the Inkling route it builds role messages, and the server applies the model chat template and tokenizer. A warm percentage hit needs no model tokens. |
| ANPM router → graph | Dispatch tries the supported handlers. On the single-percentage path the task observer can label the request. A binder separately identifies the base, rate, unit and requested result. The contract captures the reusable operation and its requirements. The full SHA-256 digest addresses the admitted program in RAM. |
| “Answer?” | There are several decisions. Can the inputs be bound? Is there a compatible admitted graph? Are its inputs and required observations valid at execution? A bind failure can skip lookup entirely. An admission miss can create a learning opportunity. An execution guard can still defer when evidence is inadequate. |
| Transformer → weights → result | Weight tensors load from GGUF when the server starts. Embedding lookup, attention projections, expert computations and the output head use them during forward evaluation. The immediate output is a vocabulary score vector. The sampler selects an ID, and generation proceeds until a stopping condition. |
| Result | Inkling returns parsed text. ANPM formats a graph result. On an eligible first encounter, the caller receives Inkling’s answer and future requests can use the separately validated graph. Both answering routes report a trace. |

### What happens inside Inkling?

1. The local HTTP service receives system and user messages. The chat template adds role delimiters. The tokenizer maps the resulting text to integer IDs. The server prepares a batch with token IDs, positions, sequence membership and requested outputs.
2. During **prefill**, the model reads token embeddings and evaluates prompt positions in batches with causal context. For this checkpoint each forward evaluation visits six early blocks, twelve middle blocks three times, then six final blocks. That gives **48 logical visits through 24 physical blocks**. Middle passes share weights and keep pass-specific sequence state.
3. Within a visit, learned projections form queries, keys and values. Causal attention uses the allowed earlier positions. The block also runs its feed-forward mixture of experts, selecting eight of 128 experts per position. The ANPM context router makes a host-side decision about a request. Inkling’s expert router makes a numerical decision *inside* its forward evaluation.
4. The final head supplies 200,058 vocabulary scores at the requested position. The last prompt position supplies the first generated token’s scores. The sampler selects an ID. If generation continues, the engine evaluates that ID at the next position, using the retained attention and short-convolution state. It then produces the next scores. The server assembles token pieces and returns visible text and the stop reason.
5. In the two matched model calls, 331 IDs were sampled, including the terminal ID. The engine evaluated 330 new decode positions. A sampled terminal ID can end the request without another evaluation. Neither count is the visible answer’s word count.

[Engine and token loop](engine.svg) · [Where the weights and sequence state enter](weights.svg) · [One transformer block](layer.svg) · [Pinned llama.cpp code, actual token IDs and measured tensor shapes](../../inkling-request-to-kernels.md)

### What happens inside ANPM?

On the second question the binder produced the same percentage-increase contract with new values. A local edge identifies which earlier output supplies a particular operand. For example, the multiply node reads the base and the rate fraction. The add node reads **that same base** again and the newly computed increase. The graph stores the operations and ordered dependencies. The numbers shown below belong to this execution.

![Warm numerical example. Input 60 feeds multiply and add. Rate 17.5 divided by 100 gives 0.175. Multiply gives 10.5. Add gives 70.5 kg.](worked.png)

The current single-percentage handler evaluates this graph using exact Python arithmetic. Supported compound numerical requests can use the prepared C++ executor. A **dendrite** links compatible ports of *different* admitted pathways and can carry a checked value between them. All operand edges in this six-node example are local. Dynamic-data handlers can also read fresh observations, such as a clock or an oven image. The packed C++ snapshot measured in the index study is a separate implementation of lookup. The desktop’s ordinary growing admissions use the RAM index and binary checkpoints. [ANPM routing and execution](anpm.svg) · [Warm graph at full size](worked.svg) · [Graph relationships and operand encoding](../../pathway-relationships.md)

### What actually crosses from the teacher into memory?

In the empty-store run, Inkling returned `200 + 200 * 0.10 = 220 litres`. The compiler matched the literals to the bound roles and built a candidate expression. The verifier checked the answer and unit, proved the percentage-increase identity for variable base and rate within its supported arithmetic grammar, and re-evaluated the graph on the teaching inputs. The store committed the accepted program under its contract. With the default sync policy the contract and evidence are recoverable from the binary checkpoint on SSD. The hot index retains the digest, program data and execution qualification.

Admission of this single percentage happened on the request thread before the function returned. The successful admission queued a separate worker to look for compatible pathways and verify potential dendrites. The isolated example had only one pathway. Its trace establishes graph admission and reuse. Other training flows can run validation asynchronously. This experiment’s teaching signal is the **visible equation and its validated dependencies**. The teacher’s hidden vectors, expert activations and token-generation state stay on the model side. [Learning and background discovery](learning.svg) · [Teacher compiler](../../../scripts/moc_teacher_graph.py) · [RAM and checkpoint implementation](../../../scripts/moc_ram.py) · [Worker handoff](../../../scripts/moc_dendrite_handoff.py)

## Reproduce in Ubuntu-20.04 WSL

Run from `/home/david/projects/anpm`. The first command ensures the pinned local observer service is available. The second runs the two model paths, an ANPM hit and an abstention against a new temporary store, verifies their outcomes, and writes a separate result. The third command checks the archived layer schedule against the installed checkpoint. The last command regenerates the diagrams without running inference.

```bash
bash scripts/launch-path-desktop.sh --server-only
bash scripts/dev.sh run python docs/experiments/2026-12-12-prompt-flow/examples.py --output /tmp/anpm-prompt-flow-rerun.json
bash scripts/dev.sh run python docs/experiments/2026-12-12-prompt-flow/schedule.py
python3 docs/experiments/2026-12-12-prompt-flow/render.py
```

The native viewer and the SVG/PNG exports read the same versioned diagram data. Model internals in the diagrams describe the pinned implementation. Timings, token counts, binding decisions and numerical node values in the examples come from the four requests. No per-kernel timing was measured by this study. [Diagram data](atlas.json) · [Trace recorder and assertions](examples.py) · [Host dispatch](../../../scripts/moc_client.py) · [Desktop page](../../../scripts/moc_pipeline_desktop.py)

### Where a live comparison lesson enters the pipeline

```mermaid
flowchart TD
    A["Oven photo and conditional oats question"] --> B{"Can the existing router bind the comparison?"}
    B -->|Yes| G["Read oven → compare → select bag count → price subtotal"]
    B -->|No| C{"Complete supported frame and a qualified phrase in this store?"}
    C -->|Hit| G
    C -->|Miss| D["Ordinary Inkling fallback with OCR evidence"]
    D --> E["Return Inkling's visible answer"]
    D --> F{"Can the answer and the observed inputs witness a branch?"}
    F -->|Yes| Q["Checkpoint the observation and queue teaching"]
    Q --> T["Inkling evaluates two new thresholds, below / equal / above"]
    T --> V{"Do both comparisons and the original branch agree?"}
    V -->|Yes| P["Persist scoped predicate → comparison"]
    P -.->|Available to a later request| C
    F -->|No| U["Keep deferring this wording"]
    V -->|No| U
    G --> R["Return the calculated answer"]
```

The desktop Pipeline tab shows the qualification alongside normal inference. The public study records foreground model positions and times separately from background qualification. [Experiment and receipts](../2026-12-12-fallback-phrases/README.md)

**Pipeline → Consolidation** follows a learned-store snapshot through candidate search, native execution, the deployment gate and reader-safe publication. Selecting a node explains what it checks. The diagram shows the current packed-graph size and public latency rules. The first deployment used an older runtime-memory rule. [Current criteria](../../sleep-qualification.md) [View the diagram](consolidation.svg) · [Public timings and memory](../2026-12-12-direct-consolidation/README.md)

Training → Consolidation shows the growing store’s automatic triggers, manual sleep control and last decision. The Inference page separates the foreground request, teacher and maintenance lanes. Select a component to inspect it, or choose Trace detail to inspect individual operations and clauses. [Automatic sleep experiment](../2026-12-12-automatic-sleep/)

## Image generation

Select **Pipeline → Image generation**. Use its Route menu to highlight the Inkling-only control, a first request, a graph hit, an enabled fallback or an ANPM-only miss. Click a box to inspect the data it receives and emits. The ordinary model box links to the existing Inkling engine diagram.

![The image request can reach Inkling or a compatible admitted graph. Both emit a scene module that the independent renderer executes. A teacher-backed request can compile a candidate, render it again, compare PNG hashes and commit the validated graph.](images.png)

The saved teacher PNG is evidence for qualification. On a later ANPM hit, the stored operations emit a fresh module using the requested material colors, and Chromium renders the PNG. An ANPM-only miss produces a trace and ends before the renderer. The example panel reports generation, primary rendering and qualification as separate measured intervals. The second render is included in qualification. [Scalable diagram](images.svg) · [Experiment and matched renders](../2026-12-12-scene-pathways/README.md)

## Two-person text relations

**People & events** shows how learned question and evidence forms select a literal name from the current prompt. The reader passes the roles and source positions to a small decision table. Missing or contradictory readings can fall back. An eligible teacher response can supply examples for a later validated lesson.

[Printable diagram](text-relations.png) · [Scalable version](text-relations.svg) · [Independent evaluation protocol](../2026-12-14-text-relations/evaluation/README.md)
