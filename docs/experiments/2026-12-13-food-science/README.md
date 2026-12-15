# A food, a chemical change and an anatomical site

Can ANPM answer a fresh food question by following three independently taught relationships? The narrow scope covers starch digestion and calcium in bone structure. The curriculum uses seven familiar foods, two nutrients, two intermediate products or materials, and two anatomical destinations. **A test request must execute three verified relationships.** An inferred nutrient or body part without a verified middle link causes deferral.

## What was taught

| Subject | Question put to Inkling | Independent source for grading |
|---|---|---|
| Human anatomy | Which part of the body absorbs digested sugars, and where does hydroxyapatite form part of tissue structure? | [NIDDK on nutrient absorption](https://www.niddk.nih.gov/health-information/digestive-diseases/digestive-system-how-it-works), [NIH Office of Dietary Supplements on bone mineral](https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/) |
| Chemistry | What does digestion turn starch into, and which bone mineral includes calcium and phosphate? | [NIDDK on digestion](https://www.niddk.nih.gov/health-information/digestive-diseases/digestive-system-how-it-works), [NIH on calcium](https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/) |
| Nutrition | Which foods supply dietary starch, and which are familiar sources of calcium? | [NHS on starchy foods](https://www.nhs.uk/live-well/eat-well/food-types/starchy-foods-and-carbohydrates/), [NIH on dietary calcium sources](https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/) |

The ordinary teacher receives two short paraphrased source notes for **one subject at a time**. It writes a lesson. The verifier extracts a relationship from that lesson using an explicit relation and a choice of objects or “unspecified.” For each relation it asks whether the actual source supports the proposed connection and whether an unrelated passage supplies enough evidence. It also checks the typed result against the source card and that the teacher's lesson mentions every argument. The cards, ontology, accepted question forms and phrasing for individual edge types are supplied by the experimenter. The teacher supplies the observed lesson and selects each target. This study measures source-supervised learning and cross-subject execution. It does not measure independent ontology discovery or general understanding of medical questions. [Curriculum and grader inputs](../../../research/food-science/sources.json) · [Exact teaching prompts](curriculum-prompts.json)

The store checkpoints three compact root files. Each edge uses three one-byte IDs and a 32-byte source digest. Each root has 8 bytes of framing and checksum. Learning all 11 edges occupies **409 bytes** in these files: 7 nutrition edges, 2 chemistry edges and 2 anatomical edges. Each serving traversal also consults the existing teaching claim index, which points to its evidence on SSD. Disk evidence, resident Python structures and process RSS are distinct costs.

A new process opens the store after the last subject was taught. A food's outgoing link supplies the nutrient input for a chemical relation. The chemical result then becomes the input to the anatomical relation. The renderer realizes each edge separately, in order. When the question asks which foods supply the bone mineral, traversal collects converging paths sharing the same chemical and anatomical edges. The serving code reads a [citation-only catalog](../../../research/food-science/citations.json) that maps source digests to public URLs. It can run with the training cards and expected-target file reader disabled. A regression checks this separation.

The anatomy claim uses the introductory term hydroxyapatite. Bone mineral has biological substitutions, particularly carbonate. This exercise addresses the structural role of a calcium phosphate mineral and its food source. It does not predict an individual's absorption, bone density, treatment outcome or dosage. [Normal bone anatomy and physiology](https://pmc.ncbi.nlm.nih.gov/articles/PMC3152283/) · [Bone mineral composition](https://pubmed.ncbi.nlm.nih.gov/39892685/)

## What is held out

The six core prompts, two extra phrasings and reverse question were frozen before any teacher observations. None was submitted to the teacher during training. The question forms were visible to the implementer when writing the binder, so these are composition tests and do not independently estimate natural-language coverage. The parent study also froze a separate blind panel. Eight controls test requests for a treatment, a prediction for an individual, a quantity, incompatible concepts or multiple ingredients. On each positive request a native call is trapped before execution. On each control the grader requires that ordinary inference be reached. A fresh process and three independent copies each missing a subject root check recovery and functional dependence. [Predeclared panel](panel.json) · [Reverse question](reverse-panel.json) · [Executable grader](study.py)

## Observations

The first verifier selected an object twice, once from the teacher's lesson and once from a passage with no scientific evidence. On three of six cards, Inkling still supplied the factual object after the necessary evidence was removed. The gate withheld those candidates. This included the calcium-to-mineral connection; the model knew the fact but did not answer the question about **what this source established**. We retained all six outcomes. The revised verifier made object extraction and source entailment separate requests, including the actual reference and an insufficient passage. In a fresh empty store all six cards qualified. [First experiment](initial/lessons.json) · [Revised experiment](checked/lessons.json)

| Teacher lesson | New edges | Prompt positions | Decode positions | End-to-end teaching wall |
|---|---:|---:|---:|---:|
| Human anatomy | 2 | 1,075 | 653 | 127.13 s |
| Chemistry | 2 | 1,152 | 774 | 101.70 s |
| Nutrition | 7 | 1,085 | 548 | 104.84 s |

Each subject used one ordinary source summary and six short verification calls. The durations include queuing on the shared single-slot teacher while other live studies were running. Combined teaching used 5,287 positions. The 11 teaching indexes occupied 902 serialized bytes and the 11 evidence receipts used 12,773 bytes on SSD in this study, in addition to the 409 executable edge bytes.

After restart, the six core questions, two additional composed questions and the reverse request all ran locally with zero teacher positions. The eight exclusions reached teacher fallback. Removing any one subject stopped every core request, **18/18** trials. The first cold-process core request took 10.52 ms; subsequent core requests took 0.66–1.15 ms. A fresh process primed all six inputs and executed 120 further full public calls. Median wall time was 0.703 ms and the 95th percentile was 0.843 ms. [Question traces and node receipts](checked/fresh.json) · [Direction-sensitive regrade in another process](confirmed/fresh.json) · [Ablations](checked/ablations.json) · [Raw warm times](checked/bench.json) · [Regression tests](tests.log)

For bread, the trace linked bread to starch, starch to simple sugars, and simple sugars to the small intestine. For yogurt, it linked yogurt to calcium, calcium to hydroxyapatite, and this mineral to bones. Asking which foods can supply that mineral produced the three verified sources, cheese, milk and yogurt. The two answer mechanisms use different chemical relations: digestion transforms a substrate; calcium is a constituent of a mineral. The graph preserves that distinction.

## Measured routes

Each prompt was sent twice directly to the resident Inkling service. The first is excluded. Model-slot contention added queue time to the second calls, so the table also reports the engine's own prefill plus decode time. The retained receipts show how many prompt positions were actually cached. Every local answer used zero teacher positions. Inkling wrote its own free-form answer and often gave more detail than ANPM's short three-edge explanation. The timings include those output-length differences. [Direct controls](checked/bypass.json) · [ANPM calls](checked/fresh.json)

| Food | Inkling only, second call wall | Inkling core inference | Teacher positions | ANPM only, wall |
|---|---:|---:|---:|---:|
| Rice | 27.81 s | 9.86 s | 605 | 10.524 ms |
| Bread | 23.04 s | 4.95 s | 329 | 1.151 ms |
| Potatoes | 27.61 s | 10.08 s | 618 | 0.880 ms |
| Yogurt | 53.14 s | 5.47 s | 378 | 0.883 ms |
| Milk | 41.07 s | 4.23 s | 301 | 0.661 ms |
| Cheese | 80.49 s | 6.71 s | 391 | 0.825 ms |

## Learning wording after a real fallback

A separate blind assessment exposed two ordinary ways users expressed the task. Both initially deferred despite a complete pathway. After their release we used them as **development examples**. When an unfamiliar question has an identifiable source food, educational goal and complete verified chain, the teacher now answers and classifies it. It must distinguish explanation from an amount request. ANPM freezes the predicted meaning on a second food before asking the teacher to classify that version and a reversed-direction foil. Local execution on later phrasings requires a promoted question family, the correct source and target direction, and the active three-root path. Words or grammatical conditions outside the supported educational scope still require normal teacher inference.

The first digestion attempt withheld because Inkling wrote “small-intestinal” and the grounding check recognized only an ordinary space. Accepting the hyphenated anatomical term allowed both checks and the independent transfer to pass. For the initial bone lesson, Inkling categorized a “how many grams” control as a bone question. Adding a distinct **quantity** classification gave that control a verifiable target. Both classes qualified on the personal and isolated stores. Inkling placed the reversed bone-input foil in its catch-all out-of-scope class, which correctly prevents execution. [Initial failures](wording-personal/learn.json) · [Digestion transfer](wording-personal-retry/learn.json) · [Bone transfer and scope control](wording-personal-scoped/learn.json)

| Language test after these lessons | Local positives | Controls deferred | Interpretation |
|---|---:|---:|---|
| Changed food in the two teaching phrasings | 2/2 | — | Pasta and cheese were also used in transfer qualification. |
| Two additional researcher-authored constructions with previously unused rice and milk as transfer inputs | 2/2 | 10/10 | Local execution with the teacher blocked on both reopened stores. |
| Separately sealed third language reserve | 0/2 | 1/1 | Both supported scientific paths remained present. Truly independently authored natural language still exceeded the serving boundary. The reserve was not used to expand it. |

The two new personal-store rice and milk examples took **1.125 ms** and **1.132 ms** with zero teacher positions. The learner acquires permission to use a typed family after source and changed-input testing. The semantic vocabulary, excluded qualifiers and grammatical roles are supplied by code. This is a limited extension of an educational language interface. Broader question decomposition, competing goals and new words still need validated role learning. [Changed-food controls](wording-panel.json) · [Unused transfer foods](unused-foods.json) · [Reopened personal store](wording-personal-scoped/probe.json) · [Reopened isolated store](wording-isolated-scoped/probe.json)

## Reproduction

From the Ubuntu-20.04 WSL checkout, run with the native Inkling service listening. Use an empty output folder. Each invocation starts a new Python process.

```bash
study=docs/experiments/2026-12-13-food-science
out=$(mktemp -d)
export PYTHONPATH=scripts ANPM_ROUTER_TEACHING=off ANPM_AUTO_SLEEP=off
for stage in lessons evaluate ablate bypass; do
  bash scripts/dev.sh run python "$study/study.py" "$stage" "$out"
done
```

The study ran in Ubuntu-20.04 WSL2 with the project Python 3.12 environment and the 8GB-32K Inkling GGUF on one RTX 4070. The [environment receipt](environment.json) identifies the model bytes, project revision and source hashes. The isolated assessment disables unrelated background curriculum and consolidation. The normal WSL desktop retains its configured policies.
