# How ANPM represents a reusable context

The proposed **concept root** is a stable entry point for a family of related computations. For example, “how much of the tank was lost?” and “how much remains?” both belong to percentage change. They can share the calculation of the loss, then follow different edges to return the quantity requested. One root per paraphrase would lose that sharing. One answer per root would confuse two different questions.

## What the current desktop can show

Open **Memory** and select a source. The live source reads the admission database in that WSL session. The published run sources let you inspect earlier experiments that used isolated databases. A snapshot belongs to its named experiment. A live store can legitimately have zero procedures even after a successful benchmark.

The unit of persistence is a SQLite row in `procedures`. Its primary key is the complete canonical contract. The table below shows one real admission.

| Field in the database | Example from the published conversion | What it tells you |
|---|---|---|
| `contract` | Domain `temperature_conversion`, C → F, worked output, required argument, bank hash, policy revision | Which procedure was validated and which fresh inputs it accepts |
| `program` | `scale_to_fahrenheit`, `add_fahrenheit_offset`, `render_conversion_work` | Which operations execute and in what order |
| `provenance` | Teacher request ID, answer digest, validation time, oracle identity, changed-input checks | Why this procedure was allowed to answer |

A concept node groups equal domain values. A step node corresponds to an operation at a particular position in the program. A line between two steps represents their order. The viewer can derive all three from the row. The executable operation lives in code. The prompt value, intermediate results and model counters belong to a request trace. For example, 175 °C was the first input and 347 °F its result. The admission can be used again at 40.5 °C by binding a different value. There is no stored tensor coordinate, transformer activation or learned edge strength behind the diagram. [Admission schema and storage code](../../../scripts/moc_admission.py) · [Original six-pair traces](../2026-12-07-skill-pairs/paired.json)

In the published percentage snapshot, three SQLite records produce one displayed **Percentage change** root and eleven program-step occurrences. Click **Multiply by the base** to see all three uses of the same versioned operation. The lost-amount program goes directly to rendering. The remaining and increased programs consume the same kind of intermediate value and respectively subtract it from or add it to the initial amount. The graph displays the selected occurrence and outlines the other uses. [Percentage snapshot](../2026-12-07-percentage/admissions.json) · [Percentage graph screenshot](memory-percentage.png) · [Temperature step with actual execution values](memory.png)

## Why five second requests went back to Inkling

All six prompts in this published panel had the correct task labels. The serving gate separately needed a matcher capable of binding the **whole** request, then an admitted program. Five first encounters ended with the decision `unrecognized` and an empty candidate program. Those same five requests ended with `unrecognized` again. The grader later recorded missing inputs or a failed answer. Its verdict occurs after the routing decision.

| Request | Recorded gate decision on the repeat | Input or capability needed to complete it |
|---|---|---|
| Price eight bags of oats | Calendar matcher had insufficient reference score or margin | A current quote from an identified source, then a subtotal operation. The text harness had no price feed. |
| Read and explain an oven dial | Same score or margin check | An actual dial image, image inspection and an explanation. The attachment was absent. |
| Build a page from a museum sketch | Same score or margin check | The sketch and a pathway that translates its controls into a page. The attachment was absent. |
| Display tomorrow’s weekday on an SVG ticket | Calendar matcher classified the whole request as non-calendar | The clock was supplied. Returning a weekday only would leave the ticket unfinished. Both subsequent Inkling calls reached their 256-token budget before returning a visible SVG. |
| Subtract radio readings and write a logging script | Calendar matcher classified the whole request as non-calendar | The radio image or supplied readings and a pathway covering subtraction and code generation. The attachment was absent. |
| Convert 175 °C and explain | Admitted procedure hit | Value, both units and output form were bound. ANPM executed the three operations above and evaluated zero Inkling positions. |

In **Experiments → Six requests before and after skill admission → Paired timings**, select a row. The second column’s detail pane identifies the serving gate, the recorded reason, and any missing input or subsequent output limit. All five neural repeats had the same input and output token sequences as their respective first calls. The isolated store contained one admitted program after each pass. [Measured calls](../2026-12-07-skill-pairs/paired.json) · [Fallback inspector](fallback.png)

## Proposed next representation

Keep concept roots stable across wording and values. Give each variant a contract containing the requested result, typed argument slots, constraints, output form and implementation revision. Let the observer propose several roots when a request crosses domains. Each candidate must bind the original request and account for every requested output before serving.

In a future sparse graph, assign a stable ID to each operation definition and keep typed input and output ports. A program step references that definition and binds its ports. For a percentage decrease, the amount lost is `initial × rate / 100`. A remaining-amount program can consume that value along with the initial quantity. A percentage increase can share the magnitude calculation and use addition. Separate contracts can therefore call the same operation definition without granting one another permission to serve. Keep admission and changed-input evidence attached to the whole program. Reusing a validated multiplier alone does not validate a ticket generator or a complete percentage procedure.

The first measurable comparison would hold the skill bank, guards and prompts fixed, then compare scanning all matchers with retrieving candidate contracts through the concept index. Measure the retrieval time including verification, the fraction of correct programs retrieved, incorrect accepts, and bytes per admitted variant as the bank grows. The current viewer groups by domain for inspection. Independent root retrieval and per-edge learning remain design proposals.
