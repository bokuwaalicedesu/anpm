# Can offline teacher examples teach a scene router new relation wording?

A single supervised batch improved reuse on an independent cone-and-box fixture. The existing material binder served **1 of 10** compatible requests. A router that required a verified relation and a matching typed graph served **6 of 10**. It deferred all **12** incompatible requests. Removing the verified-relation requirement raised coverage to **7 of 10**, but the router also accepted two incompatible requests.

## Experiment and separation

The synthetic source has a blue cone at x = −1.4 and red box at x = +1.4. Both have unique materials and the same depth. The camera faces the origin from +Z. We compiled the source into 231 bytes with the existing scene compiler and read the actual mesh→material links, x coordinates and camera from the resulting graph. The source was written for this controlled experiment. It supplies no studio or lighthouse examples, and was never installed in personal ANPM.

Before querying Inkling, we froze the source, 16 training prompts, 22 held-out prompts, independent expected meanings and comparison method. The experimenter wrote both panels. The training program sent only the rubric and the **16 training prompts** to Inkling. The held-out file supplied no words, labels, thresholds or routing rules during fitting. The fixed English input skeleton accepts one rendering command, two colored known geometry roles and one contiguous relation. It uses existing color and shape vocabulary. The pilot supplies that skeleton and camera interpretation. Inkling supplied labels for relation wording. [Protocol and SHA-256 manifest](frozen.sha256)

1. Inkling labelled the first named object's requested horizontal relation as *left*, *right* or *other/additional condition*. Two training examples swapped the named objects. The output grammar constrained answer format and permitted all three answers in every position.
2. Labels had to agree with the independently authored meanings. Fourteen of sixteen agreed. Inkling labelled “directly above” as right and rejected a reversed example where the first object was indeed to the right. Both judgments were withheld. The retained set contained 13 unique relation strings.
3. We compared the current binder with two small supervised alternatives. The lexical candidate used the project's router unigram/bigram features and nearest labelled phrase by Jaccard similarity at the frozen 0.24 cutoff. The verified version additionally required the **entire relation phrase** to have been observed with that label. Both evaluated the actual role order and required unique material IDs before binding colors. No model ran at test time.
4. A pass required both correct role–color assignments and a successful ES-module emission by the real compiler. We ran no PNG jobs and measured no image fidelity here. [Teacher receipt](teacher.json) · [Per-request results and learned mappings](evaluation.json)

| Frozen arm | Correct bindings / 10 supported | Supported deferred | False accepts / 12 controls | Wrong material values |
| --- | ---: | ---: | ---: | ---: |
| Current exact-template binder | 1 | 9 | 0 | 0 |
| Lexical nomination and typed ports/order | 7 | 3 | 2 | 0 |
| Verified wording plus typed ports/order | 6 | 4 | 0 | 0 |

“Draw a pink box right of a navy cone” selected the correct materials with the named objects presented in reverse order. For “not to the left of” and “touching the left side of,” lexical overlap suggested *left*. Even with correct material and x-order checks, the unchanged graph could not satisfy those relations. Only the whole-phrase check deferred both. It also deferred the valid but unseen “to the left-hand side of.” Other supported misses used “display,” introduced the second object using “with … to its right,” or separated the role from its color.

## Cost and interpretation

One ordinary local Inkling 2 Mini control request used **401 prompt positions and 16 additional decode positions**, with zero cached prompt positions. llama.cpp reported 17 sampled tokens including the first token selected from prefill. Measured request latency was **2,017.6 ms**. There were no held-out teacher calls. On this exact panel, five additional supported bindings cost 417 teacher positions at nomination time. These figures exclude human authoring, label verification, and earlier costs of learning an actual scene. Precision on twelve controls cannot establish deployment reliability.

The pilot supports using **offline contrasts to propose language bindings**. A typed graph can check ownership, colors and orientation. It cannot certify that an unrecognized word such as “touching” imposes no additional requirement. For online learning, an unfamiliar relation should still fall back. A future lesson could compare the teacher's generated geometry under controlled direction, contact and negation changes, record which constraints are observable, and retain the existing graph only after agreement. This pilot relied on a human-authored independent oracle; it did not demonstrate automatic semantic verification or general image understanding.

## Reproduction

Run in the WSL checkout. Re-evaluating the stored receipt uses no inference. The optional second command performs a new real batch with a separate receipt.

```bash
P=docs/experiments/2026-12-12-scene-router-transfer/teacher-pilot
bash scripts/dev.sh run python "$P/pilot.py" evaluate --output repeat.json
bash scripts/dev.sh run python "$P/pilot.py" label --receipt new-teacher.json
bash scripts/dev.sh run python "$P/pilot.py" evaluate --receipt new-teacher.json --output new-results.json
```
