# Does an ordinary food question teach the router new wording?

The two discovery questions were “I ate some rice. What happens to its starch and where do the resulting sugars get absorbed?” and “What part does the calcium in cheese play in building bone tissue?” The earlier independent test had correctly answered neither on ANPM. They became teaching examples in this study. Before the change, four separately worded questions using different foods also fell back. [Original results](../2026-12-13-concept-first-studies/third-food/scores.json) · [Frozen panel](panel.json) · [Pre-change scoring](before/scores.json)

## How the two misses taught ANPM

Both questions used the same public chat function as the native desktop. Inkling answered them normally. The foreground path recorded the actual user question, visible model answer, teacher identity and measured positions in the existing durable router queue. The gap was in the worker. It could previously nominate a broad domain for these questions, while the food route understood a fixed vocabulary. No verifier converted an unknown word into a reusable role on the source-backed food graph.

The worker now proposes a role only when one food and its grammatical arguments fit a supported relationship. Inkling judges the marked word in the original question and after a food substitution. It must also reject an opposing word in a contrast sentence. Separate probes check the purpose of each complete question, reversed direction, a request for a quantity and a clinical claim. A lexical rule requires three active source relationships in both the original and changed path and an affirmative, relevant relationship in the visible teacher answer. The receipt holds the decisions, food substitution and both sets of source identifiers. Publication uses the existing checksummed binary router bank. No teacher narrative is stored in a serving rule. [Digestion receipt](final-personal/qualification-0.json) · [Calcium receipt](final-personal/qualification-1.json)

Three bindings passed. In the food-consumption construction, **ate** identifies consumption. In “sugars get absorbed,” **get** supplies the passive construction. In a question about the part dietary calcium plays in supporting bones, **play** identifies a contribution. On a later request the particular food, its nutrient, the chemical relation and the anatomical destination must all agree again. These roles and allowable constructions were defined in code. Inkling supplied the judgments that associated new words with them. The renderer uses the existing verified source edges. This experiment covers these constructions and seven known foods.

## Results

| Test | Before | After ordinary learning in a reopened personal store |
|---|---:|---:|
| Previously missed discovery questions answered locally | 0/2 | 2/2 |
| New wording and changed foods answered locally | 0/4 | 4/4 |
| Unsupported controls deferred | 10/10 | 10/10 |
| Wrong local answers on the frozen panel | 0 | 0 |

The four fresh answers were about pasta, milk, bread and yogurt. They took 1.15–1.42 ms per public chat call after two discovery probes had primed the process. Each executed nutrition, chemistry and anatomy with zero Inkling positions. The first call after reopening the store took 24.27 ms. Each timing is one observation. The author froze the prompts and expected routes before writing the verifier. Their wording is independent of the two requests given to Inkling but the test author also implemented the verifier. [Personal scores and traversed edges](final-personal/scores.json)

The personal foreground answers took 21.83 and 6.39 seconds, with 556 and 312 teacher positions. The asynchronous digestion job used 11 additional validator calls and 1,770 positions. Calcium used 8 additional calls and 1,331 positions. Their queue-to-receipt times were 46.23 and 39.85 seconds, including waiting for the shared teacher. The experiment used the connected local Inkling 2 Mini, and the worker checked the existing 10% RAM reserve during probes. [Ordinary foreground calls](final-personal/observations.json) · [Finished background jobs](final-personal/learning.json)

The isolated reproduction started with the previously taught nutrition, chemistry and human-anatomy records and no router bank. Each discovery question was asked **once**. The worker published a 510-byte compressed router image for the three lexical rules. Fresh scoring in a new process produced the same 2/2, 4/4 and 10/10. The teacher function was blocked during scoring. Controls were counted as deferred when the normal route attempted fallback. Their model answers were never generated or graded. [Isolated results](contrast-isolated/scores.json) · [Isolated training](contrast-isolated/learning.json) · [Final verifier rechecked from saved votes](final-verifier-replay.json)

## What failed along the way

An initial whole-question teacher vote conflated **get** with **ate** in the same sentence. That worker withheld digestion and admitted calcium. It served two of the four fresh questions. A second worker used narrow fragments, which lost the syntactic context for both *play* and *get*. Both were withheld. The final verifier preserves the whole sentence, brackets the word and asks about its proposed meaning. It demands a negative verdict for an opposing word. The change was developed using the two discovery questions. [Whole-question results](first-after/scores.json) · [Fragment receipts](revised-isolated/learning.json) · [Diagnostic probes](diagnostic-lexical-entailment.json)

Two additional questions introduced after frozen scoring requested a second result, such as “and which foods provide calcium?” Initially, both returned only the first answer. The single-path grammar now defers both. It still handles the supported combined digestion question asking about breakdown and the absorption site. These two fixes are regression results with prior exposure. [Before the compound guard](posthoc-compounds-before.json) · [After the guard](posthoc-compounds-after.json) · [Tests](targeted-tests.log)

The generated answer uses only current validated nutritional, chemical and anatomical relationships. For example, it explains that calcium in yogurt is a constituent of hydroxyapatite, a mineral in bone. The broad teacher explanation of rice also discussed absorption of sugars from other foods. That detail does not enter the compiled starch pathway. [NIDDK on digestion and absorption](https://www.niddk.nih.gov/health-information/digestive-diseases/digestive-system-how-it-works) · [NIH on bone calcium](https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/) · [NHS on starchy foods](https://www.nhs.uk/live-well/eat-well/food-types/starchy-foods-and-carbohydrates/)

## Reproduction

From the WSL checkout, the run below copies the previously taught subject checkpoints into a fresh temporary directory. It uses the ordinary asynchronous router worker and reduces its batching wait for this isolated experiment. The personal run kept the default worker policy. Every grading invocation opens a new process.

```bash
export PYTHONPATH=scripts
study=docs/experiments/2026-12-13-auto-food-recovery
out=$(mktemp -d)
mkdir "$out/store"
cp -a docs/experiments/2026-12-13-food-science/checked/store/{food-science-v1,teaching-v1} "$out/store/"
ANPM_ROUTER_TEACHING=manual bash scripts/dev.sh run python "$study/run.py" score "$out/before" --store "$out/store"
ANPM_ROUTER_TEACHING=on ANPM_ROUTER_MAX_WAIT_S=0 bash scripts/dev.sh run python "$study/run.py" ask "$out" --store "$out/store"
ANPM_ROUTER_TEACHING=on bash scripts/dev.sh run python "$study/run.py" wait "$out" --store "$out/store"
ANPM_ROUTER_TEACHING=manual bash scripts/dev.sh run python "$study/run.py" score "$out/after" --store "$out/store"
```

A separate reviewer then tried four supported prompts and two controls with the teacher blocked in the reopened personal store. ANPM served three of four supported prompts and deferred both controls. “Where in the body do the simple sugars from digesting pasta starch end up being absorbed?” still deferred. This independently worded check took place after the 4/4 panel and was kept out of training. [Inputs and outcomes](independent-audit.json)
