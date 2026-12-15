# Inkling with a larger window, tools and visual inputs

6/6 assisted cases passed all checks in 93.57 s of sequential request time.

| Original request | Text-only outcome | Earlier repeat route | Current route | Supported outcome | Generated tokens | Full request |
| --- | --- | --- | --- | --- | ---: | ---: |
| Price eight bags of oats | Missing input | ANPM → Inkling fallback | Inkling + tools | Pass | 355 | 7.52 s |
| Read and explain an oven dial | Missing input | ANPM → Inkling fallback | Inkling + vision | Pass | 443 | 8.90 s |
| Convert 175 °C and explain the calculation | Pass | ANPM only | Inkling only | Pass | 358 | 6.61 s |
| Build a page from a museum sketch | Missing input | ANPM → Inkling fallback | Inkling + vision | Pass | 2,172 | 41.51 s |
| Create a ticket with tomorrow’s weekday in Seoul | Failed check | ANPM → Inkling fallback | Inkling + tools | Pass | 720 | 13.81 s |
| Read a radio panel and log the difference | Missing input | ANPM → Inkling fallback | Inkling + vision | Pass | 786 | 15.22 s |

## Evidence and delivery

The retail query observed USD 6.55 per 1 pound bag at 2026-12-07T11:20:53.684544+00:00. It fetched the US retail variant and excluded tax and shipping. Reproduction can use the saved quote. [Merchant product page](https://www.janiesmill.com/products/organic-oat-flakes-rolled-oats) · [Quote receipt](quote.json)

The [oven dial](oven.png), [museum sketch](museum.png) and [radio panel](radio.png) are original benchmark fixtures created for this follow-up. The model received their PNG pixels. The clock tool used the prior study's fixed instant, December 7 at 12:00 UTC, to determine tomorrow in Seoul.

[Museum page](museum.html) · [Ticket](ticket.svg) · [Radio script](radio.js) · [Artifact checks and captured console log](grades.json)

## Method

**Original control.** Six original prompts in published order. Text-only teacher generated the first answer on a 2,048-token context. The generation ceilings were 1,024 tokens for ordinary prompts and 256 for the clock-aware request. The baseline column measures the model-client call. Earlier repeated-run routes and grades are also shown per case.

**Supported run.** One genuine Inkling call per prompt, same wording. The harness supplies task-specific delivery instructions and required evidence. Attachments are three new researcher-drawn fixtures; the original requests omitted them. No expected visual answers were sent as text.

**Model and token budget.** The GGUF declares 1,048,576 context positions. Pinned llama.cpp auto-fitted the single GPU slot with a Q8_0 KV cache and a 1,280 MiB fit target. max_tokens = -1 requests all remaining slot capacity, with no context shift; prompt and image tokens share the slot. Full available context and output capacity differ.

**Tool inputs.** The quote tool fetched a public one-pound rolled-oats retail variant and preserved metadata for replay. The calendar used the original fixed experiment instant in Asia/Seoul. Visual tasks used the pinned native Q8 vision projector. The model generated the arithmetic answers and artifact contents.

**Artifact checks.** A sandboxed offline Chromium instance switched both museum exhibits and verified the displayed content. The ticket was XML-parsed and rendered to check visible text. The generated radio logger ran in an isolated worker with the original pair and two changed inputs. Grades and accepted assertions are in grades.json.

**Timing.** Supported time covers evidence retrieval, model call and artifact extraction. Image creation, model startup and the independent grading are outside the timers. Each case has one observation. The earlier arm differs in backend build, prompt policy, context, KV precision, attachments and tools.

**Museum grading correction.** The first page-wide test scored 5/6 because the sketch itself asks for notes naming both exhibits. The corrected check selected each tab and read its visible exhibit panel. The first model answer and HTML were reused. Three deliberately broken artifact copies failed their corresponding probes. [First grading record](initial-grades.json) · [Fault controls](negative-controls.json) · [Exact grader change](grader-correction.diff)

The active window for this run was 63,232 positions. The supported runs ended after 355–2,172 generated tokens. Output time includes generation up to the model's stop signal.

## Reproduce in WSL

From the project root, run the collection and verification commands below. The installed article-study Playwright environment provides Chromium. The launcher temporarily lends the GPU to the study, then restores the earlier native service when it was active. Use a new output directory. Use the quote option to reproduce the archived quote, or omit it to obtain a current public quote.

```bash
out=$(mktemp -d /tmp/anpm-six-supported.XXXXXXXX)
py="$HOME/.cache/anpm/viewer-browser-test/bin/python"
ANPM_VISION_AUTO_FIT=1 bash scripts/with-article-vision.sh bash -ec '
  "$1" scripts/record-supported-six-env.py "$2/environment.json"
  "$1" scripts/bench-supported-six.py --output "$2" --replay-quote docs/experiments/2026-12-07-six-supported/quote.json
' _ "$py" "$out"
"$py" scripts/grade-supported-six.py "$out"
"$py" scripts/check-supported-six-controls.py "$out"
"$py" scripts/report-supported-six.py "$out"
```

The runtime records source hashes and exact per-case prompts, model arguments, receipts and native usage. [Runtime](run.json) · [Validation](grades.json) · [This run's hardware, model, projector and context](environment.json) · [Original six-request study](../2026-12-07-skill-pairs/README.md)
