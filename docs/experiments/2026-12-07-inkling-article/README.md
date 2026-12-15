# Beyond calendar prompts

The owner asked us to exercise Hugging Face's examples, make the architecture visible, and investigate how a context router could learn more complex tasks. The desktop now starts with a general request editor and an architecture diagram. The calendar comparison is available from **Examples**. Selecting **Requested work** on a trace shows which labels the experimental observer predicted and the words that contributed. The ordinary fallback can use a 1,024-token response budget for general live text. Calendar acquisition and the earlier fixed controls keep their budgets. [Updated console](desktop.png) · [Pinned Hugging Face article](https://github.com/huggingface/blog/blob/6ac82d0f6e0a1a3bb23ac11b50b41622adb61a00/inkling2mini.md)

## Two different routing decisions

![Current request, observational classifier, admission check and teacher](anpm-flow.png)

The task observer classifies a whole request. The executable router separately binds supported calendar arguments and checks for an admitted procedure. A confidence score cannot authorize a new computation. A miss asks Inkling. A supported candidate can enter ANPM after teacher and oracle checks. Complex requests in this study went through ordinary Inkling or an explicit experimental tool harness. [Editable Mermaid source](anpm-flow.mmd)

![Fixed-loop Inkling decoder with shared core and cross-pass messages](inkling-visits.png)

Inside Inkling, each token makes 48 logical visits to 24 physical blocks. Each of the three middle passes starts from the early-block output. Later passes also read learned messages from the previous pass. Within each visit Inkling chooses eight of 128 experts for the token. Our request-level labels such as “lookup” and “compute” have a different job from the expert choices inside the model. [Mermaid source](inkling-visits.mmd) · [Article architecture figure and explanation](https://github.com/huggingface/blog/blob/6ac82d0f6e0a1a3bb23ac11b50b41622adb61a00/inkling2mini.md#what-is-new-with-inkling-2-mini)

## What we ran

The primary text trials used our ordinary 2,048-context llama.cpp observer, the locally installed 8GB-32K fixed-loop GGUF, one RTX 4070, seed 42, greedy sampling and prompt caching disabled. Public example prompts were extracted from the pinned article. The weather fixture returned 22.0 for an actual model-emitted Paris/Celsius call. The follow-up used the same tool schema with a changed value of 10.0. Neither value is a report of live weather. Each trial is a single observation. [Text and tool receipts](text-tools-code/native.json) · [Changed fixture](temperature-transfer/native.json) · [Correctness checks](text-checks.json)

| Example | Local observation |
|---|---|
| Sky explanation | The response named Rayleigh scattering and connected air molecules to stronger scattering of shorter wavelengths. One native request took 5.83 s. These were content checks, without a complete physics grading rubric. |
| Integer multiplication | Inkling returned 408 for 17 × 24 in 2.05 s. |
| Paris temperature | One native turn requested the correct tool and bound Paris and Celsius. The second turn reported 22°C after receiving the fixture. Together the two calls took 3.77 s. |
| Plant Therapy website | The initial completion stopped at 1,792 sampled tokens. The document was incomplete. |
| Mountain shader | The initial completion ended in 17.03 s and described a file. It returned no HTML to the text-only harness. |
| Describe an image | With a compatible vision projector, Inkling identified the Trip Split sketch, the three screens and $405 total. At a 384-token cap it completed in 10.23 s. A visual audit found support for 18 of 24 fields, six omissions and zero contradictions. |
| App from a sketch and animated painting | We supplied each of the two article images with its corresponding task in a single turn. Each exhausted a 4,050-token budget before returning any visible HTML. The authors' coding harness had screenshot feedback and multiple turns. |

For image and extended-code tests we temporarily used a separate pinned upstream llama.cpp process, the same local text weights, an 8,192-token context, and a 345,910,944-byte Q8 vision projector. The projector digest is `233287272ec5ac39b4168677aba54a4c024f202410f5629fac1830e1059f8abb`. Input images were checked against recorded digests. The desktop service on port 18769 serves text. Our observations do not benchmark the Transformers variable-loop checkpoint, MLX on Apple silicon, the B300 speculative throughput comparison, the hosted browser-agent environment, or the original model quantization in the article. [Projector release](https://huggingface.co/ggml-org/Inkling-2-Mini-GGUF/tree/0bdc580634ceac4c4d921f452777bf44228de9af) · [Vision receipts](vision/results.json) · [Sketch ground truth](vision-checks.json)

In the extended delivery trial we allowed 4,200 output tokens and explicitly requested complete source in the chat response. Plant Therapy returned an incomplete visible prefix. A 784-token continuation completed the document. In isolated Chromium, a missing selection triggered a validation message, and two different plant/stress selections produced different matching results. No page errors or blocked subrequests were observed. This is a fictional generated demo. The shader again hit the cap without visible HTML. These follow-ups used a different context size and delivery instructions from the primary pass. [Follow-up receipts](code-delivery/native.json) · [Continuation](code-continuation/native.json) · [Actual browser checks](code-browser/browser.json) · [Plant Therapy screenshot](code-browser/plant-match.png)

The desktop integration check asked for multiplication and an explanation by splitting a factor. Inkling returned 408 and checked it as 204 + 204. The observer selected computation and missed explanation. No calendar procedure or test tool served this request. [Live trace](desktop-complex.json) · [Desktop stage inspector](desktop-trace.png)

### Separate visual transfer probes

We used the same sketch to ask for the new total and settlement if the pictured dinner were saved. The expected total is $495, with Ana paying Cleo $30 and Ben paying Cleo $135. The three named output fields supplied the intended payees. On the first attempt, native JSON constraints with a zero reasoning budget produced repeated message delimiters and exhausted 768 tokens. A second attempt requested JSON in the prompt with a 1,536-token budget and yielded no visible value. Both failed the arithmetic check. A model that correctly describes the starting sketch can still fail to deliver the derived amounts. [First receipt](visual-transfer/sketch-math.json) · [Retry](visual-transfer-retry/sketch-math.json)

We adapted the article's browser demo to one action on a fixed, offline local page. Inkling received a screenshot of three buttons and the goal of seeing what travelers owed. The structured-format attempt hit its budget, returned no usable label and left the initial Notes view visible. The prompt-only JSON retry returned **Balances** in 2.33 s. Playwright clicked the matching button and checked the resulting heading. The second attempt also had a larger budget (512 vs 256), so this comparison cannot identify the cause of the improvement. The page, label-based action and local Chromium harness test one interaction. [Screenshot](visual-transfer-retry/screen.png) · [First attempt](visual-transfer/one-action.json) · [Executed action](visual-transfer-retry/one-action.json)

## How a complex request should teach the router

![The same temperature request seen by the learned router and by Inkling with the fixture](temperature-trace.png)

In the changed-input trial the model requested a reading, received 10°C, calculated 50°F and explained the conversion. The observer predicted only a lookup. At the frozen 0.60 threshold its scores were 0.768 for lookup, 0.447 for computation and 0.205 for explanation. A tool event provides evidence that a lookup happened. We can independently verify the arithmetic with a unit conversion and check the explanation against that calculation. A successful tool invocation alone gives no label for the other two requirements. [Mermaid source](temperature-trace.mmd) · [Actual predicted labels](compound-observation.json) · [Recorded compound request](temperature-transfer/native.json)

The CPU pilot used six labels: explanation, computation, current lookup, artifact creation, image inspection, and calendar work. With 88 labelled teaching utterances, the first model recovered the full label set on 11 of 30 tests. After adding 264 synthetic combined lessons it scored 13 of 30. Both models scored 7 of 16 on a fresh comparison and 0 of 6 on its multi-requirement subset. The mixed classifier is 19,603 serialized bytes. Its warm CPU call took 31.51 μs median over 600 observations in the experiment. It runs in the desktop as an observer. Its authority and error rate are displayed separately from whether ANPM served the answer. [Training, failures, reproducible fits and splits](router-training.md)

For the next training set, label each requested action, the input it needs and where that input comes from. In the Paris case, the temperature is obtained externally, the converter consumes that temperature, and the explanation must use the computed value. Construct minimal pairs from different underlying tasks: (1) convert a supplied temperature, (2) look up and convert a fresh one, (3) write code that would convert one, (4) explain a formula without a lookup. Reserve entire wording and operation-combination families for testing. Include ambiguous and missing-input requests plus a deliberately changed provider value. Measure exact requirements, missing/spurious actions, argument and dependency accuracy, abstentions and teacher fallback. Model responses or traces supply candidates for review. Verified work and human-corrected labels are the supervision. Chat history does not automatically change model weights.

## Reproduce

From the WSL repository root start the ordinary model with `bash scripts/launch-path-desktop.sh --server-only`. Use new output folders for each run. Some trials can occupy the shared GPU for several minutes. Check the pinned sources in each runner and use one model service at a time.

```bash
cd ~/projects/anpm
out=$(mktemp -d)
bash scripts/launch-path-desktop.sh --server-only
bash scripts/dev.sh run python scripts/try-inkling-article.py --output "$out/text-tools-code"
bash scripts/dev.sh run python scripts/try-inkling-article.py --transfer-only --output "$out/temperature-transfer"
bash scripts/dev.sh run python scripts/grade-inkling-article.py "$out" --output "$out/text-checks.json"
```

On the study machine the projector is under `~/.local/share/anpm/models/`. An independent copy can be fetched from the pinned release. The wrapper verifies its SHA-256. The vision runner obtains the two pinned-by-digest article images and source Markdown, then sends the images as local data to the model. `with-article-vision.sh` starts the isolated native server on port 18773 and restores an initially active desktop model at exit. The browser commands below use the existing WSL research Playwright environment.

```bash
bash scripts/with-article-vision.sh bash scripts/dev.sh run python scripts/try-inkling-vision.py --output "$out/vision"
bash scripts/with-article-vision.sh bash scripts/dev.sh run python scripts/try-inkling-article.py --compact-code --endpoint http://127.0.0.1:18773 --output "$out/code-delivery"
bash scripts/with-article-vision.sh bash scripts/dev.sh run python scripts/try-inkling-article.py --continue-code "$out/code-delivery" --endpoint http://127.0.0.1:18773 --output "$out/code-continuation"
browser_python="$HOME/.cache/anpm/viewer-browser-test/bin/python"
"$browser_python" scripts/check-article-code.py "$out/code-continuation" --output-dir "$out/code-browser"
bash scripts/with-article-vision.sh "$browser_python" scripts/check-inkling-screen.py --mode native-schema --output "$out/visual-transfer"
bash scripts/with-article-vision.sh "$browser_python" scripts/check-inkling-screen.py --mode prompt-json --output "$out/visual-transfer-retry"
```

For the router fits and held-out evaluation, see [router protocol](router-training.md). The WSL host, text checkpoint and original upstream engine are identified in [the engine notes](../../engine-research.md) and [system environment](../2026-12-07-moc/environment.txt). The diagrams were rendered from their adjacent Mermaid source using Mermaid 11.12.0 in Chromium.

Release and sanitizer builds passed all four CTest groups. Python discovery passed all 44 tests with WSLg present. The 2,048-context text observer and general-purpose desktop were restored after the isolated vision runs. [Artifact and source hashes](SHA256SUMS)
