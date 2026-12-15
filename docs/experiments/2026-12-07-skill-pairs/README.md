# Who answers the six compound requests on a second pass?

**Question.** Once Inkling has seen a request, can ANPM answer it the next time, how long does that take, and does the answer meet the request? The preceding [router study](../2026-12-07-router-six/README.md) scored whether the observer could name every requested action. This experiment times the path that actually delivers the answer.

We use the six previously published compound development prompts on which the revised observer scored 6/6. The independent six on which it scored 3/6 belong to the separate recognition study. The chosen prompts cover a live price and subtotal, an oven image, a numerical temperature conversion, a sketch-to-page request, a weekday on an SVG ticket, and arithmetic plus a script from a radio image.

## Architecture under test

This is the **teacher-first composition** design. The clause observer describes the work the prompt requests. A separate matcher can propose a skill when the full request is covered and its inputs can be bound. The temperature skill takes a numerical reading, source and target units, and the requested form of the answer. The skill supplies arithmetic and formatting operations. ANPM can persist a validated sequence of those operations and apply it to fresh arguments.

```mermaid
flowchart TD
    P["User prompt"] --> O["Observer labels requested actions"]
    O --> M{"Can a supported skill bind the whole request?"}
    M -->|No| T["Inkling generates the answer"]
    M -->|Yes| A{"Has ANPM admitted this procedure?"}
    A -->|Yes| X["Run its steps with the current inputs"]
    A -->|No| F["Inkling answers this first encounter"]
    F --> V["Check the teacher answer, procedure and changed inputs"]
    V -->|Pass| S["Store procedure for a later request"]
    F --> U["Answer to user"]
    T --> U
    X --> U
```

An admission identifies a reusable program and its input contract. In the transfer check, a single learned contract has to produce different numbers on subsequent requests. The source of the operations matters for the research claim. A successful execution demonstrates validated procedure reuse. Weight extraction, automatic skill induction and learning the arithmetic rule itself are outside this experiment.

## Timing and results

Run the six prompts in published order against one warm local Inkling server and an empty, private SQLite admission store. On the first pass, ordinary Inkling delivers every answer. The first timing column measures the model-client call inside that first encounter. The next column measures the entire same encounter, including routing, validating and storing a compatible skill. Those two times are nested. On the second pass, the timer covers the full application request through answer delivery, including any fallback.

Both passes used the same text, fixed clock (12:00 UTC on December 7, 2026), default timezone, greedy decoding, seed, model build and token budgets. Native counters showed zero cached prompt tokens on all 11 neural calls. The five comparable fallback pairs saw identical rendered prompts and token IDs. Total positions combine evaluated prefill and decode positions. They measure Inkling workload; exact operation counts, including CPU skill work, were unmeasured. Linux reported an Intel i5-14400F and an RTX 4070 with 12,282 MiB of VRAM. The 8GB-32K GGUF used a 2,048-token serving context on WSL2.

| Request | First ordinary call | First, including admission | Second, end to end | Second engine | Inkling positions, first → second |
|---|---:|---:|---:|---|---:|
| Price eight bags of oats | 5.791 s | 5.792 s | 5.384 s | Inkling fallback | 379 → 379 |
| Read and explain an oven dial | 6.537 s | 6.538 s | 6.501 s | Inkling fallback | 445 → 445 |
| Convert 175 °C and explain the calculation | 3.892 s | 3.914 s | 0.628 ms | ANPM skill | 285 → 0 |
| Build a page from a museum sketch | 8.396 s | 8.396 s | 8.392 s | Inkling fallback | 561 → 561 |
| Create a ticket with tomorrow’s weekday in Seoul | 4.908 s | 4.908 s | 4.515 s | Inkling fallback | 336 → 336 |
| Read a radio panel and log the difference | 12.336 s | 12.336 s | 12.239 s | Inkling fallback | 793 → 793 |
| **All six** | **41.860 s** | **41.883 s** | **37.033 s** | **1 skill, 5 Inkling** | **2,799 → 2,514** |

Both arms reported **347 °F** with the correct conversion method. On the repeat, ANPM bound the input, loaded the admitted operations and executed all three on the CPU. Neither call for the Seoul ticket finished a visible SVG within the 256-token clock-aware budget. The other four prompts lack the specified image or a price feed. Their response times are measured and their answer correctness is ungraded. Only one of the two gradable answers passed on either arm.

The admission store grew from **0 bytes, 0 procedures** to **8,192 bytes, 1 procedure** on the first pass. It ended the second pass at the same size and count. The combined time across all six decreased by 4.83 s in this run. The repeat avoided 285 model positions, all from the temperature case. The five fallbacks each evaluated exactly as many positions as they did on the first pass. Their timing differences reflect run-to-run variation and path overhead. Each cell is one observation.

## Checks on new inputs and additional requests

A separate live run started with another empty store and the same 175 °C teaching example. After the first answer, “Convert −12.5 Celsius to Fahrenheit and show your work” returned **9.5 °F** using the same contract. Changing the dial reading to **40.5 °C** produced **104.9 °F**. Both replies included the calculation and consumed zero Inkling positions. A prompt containing two possible readings and another adding a ticket-price request both returned to Inkling. This is evidence of reuse with changed numbers and one changed phrasing. The matcher currently recognizes a bounded English temperature grammar.

## Inspect or repeat the experiment

Open **Experiments → 3 · Teacher-first composition → Six requests before and after skill admission**. The **Overview** explains the comparison. **Paired timings** shows the six rows together. Selecting a row reveals both answers, their checks and the first encounter time including admission. **Run six pairs** runs both passes with a fresh private store and records a new result under the Run selector. The published record stays available. Repeated GUI runs live in `~/.local/state/anpm/experiments/` by default.

From the WSL repository, run the following against the ordinary service. Each command writes a fresh record. The transfer check uses a different temporary store.

```bash
cd ~/projects/anpm
bash scripts/launch-path-desktop.sh --server-only
out=$(mktemp -d)
bash scripts/dev.sh run python scripts/bench-skill-pairs.py --output "$out"
bash scripts/dev.sh run python scripts/check-temperature-transfer.py --output "$out/transfer.json"
```

All 65 Python regression tests and all four CTest groups passed. CTest ran in Release and in Debug with sanitizers. The published timings preceded a change to reject malformed teacher fractions and a runner guard against overwriting a study. The saved patches identify the measured versions. The transfer check ran against the updated client. [Raw paired requests and environment](paired.json) · [Changed inputs and scope checks](transfer.json) · [Paired timing screen](desktop-paired-timings.png) · [Architecture overview](desktop-architecture.png) · [Client version used for timing](measured-moc-client.patch) · [Runner version used for timing](measured-runner.patch)

## What to test next

The difficult part of implicit arithmetic is deciding what quantities the user supplied and what result they want. For “a tank held 125 litres and lost 38 percent,” the arithmetic skill can compute the remainder once the matcher binds the starting volume, fraction lost, requested quantity and unit. The same numbers can support a different question about the quantity lost. Multiplying indiscriminately or merely adding a compute label would produce plausible wrong answers.

For the next experiment, supply a percentage-change skill and test three paths on the same new prompts. Compare ordinary Inkling, an observer that only labels the task alongside ordinary inference, and ANPM with argument binding and validated execution. Set aside unseen phrasings and amounts before modifying the matcher. Include pairs asking for amount **lost** or **remaining**, a percentage **increase**, a missing starting volume, and a compound request with an additional unsupported output. Use exact decimal arithmetic as a numerical oracle. Record false accepts, eligible coverage, units and answer accuracy, first-pass acquisition cost, second-pass end-to-end latency, and model positions evaluated.

When a skill cannot bind the request, Inkling can ask for missing information or supply reasoning. A future extension could ask Inkling to propose typed arguments, validate them against the prompt and run the same arithmetic skill. Such a route still evaluates Inkling positions. It should have its own timing and label. Changed-input validation can precede admitting a reusable binder for later requests.
