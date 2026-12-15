# Learning an oven-to-temperature connection

Can a trusted digital reading and an answer from Inkling establish which existing numerical pathway to call? We started with zero records and zero connections in an isolated ANPM. Four ordinary Inkling answers supervised discovery as the previously admitted oven and temperature records became available. All four prompts and images were development material. No previous held-out answer participated in link qualification.

The learning worker enumerates stored typed graphs. A supplied oven adapter recognizes the stored OCR export consumed by the oven readout. It requires a visible oven label, one SET TEMPERATURE field, a numerical reading and a unit. The actual consumer graph declares the unit of its input and its converted result in the typed operations feeding its renderer. A numerical candidate must take the unit provided by the parent and produce the unit requested in the question. Discovery obtains the stored contract ID from that candidate. An independently admitted compatible recipient with a different ID and operation name can receive the call. A regression test exercises this case end to end.

Each lesson binds a human-authored fixture value, user question, exact PNG digest, OCR text and coordinates, native request ID, and visible teacher answer. The system checks that the plain Inkling control finished, that its actual rendered request contains the same question, image digest and observations, and that the requested result, units, and teacher answer agree with an independent two-point physical oracle. The worker re-executes the available parent OCR and actual candidate graph. Two separate teacher requests, two PNG digests and two source values must agree. Indistinguishable eligible targets abstain. The resulting edge stores endpoint IDs, role and boundary types. Example values remain in the learning evidence and are absent from the serving edge.

## Observations and results

| Fixture | Ground truth | Inkling input positions | Inkling decode positions | Native call time |
|---|---|---:|---:|---:|
| Copper | 85 °C → 185 °F | 223 | 137 | 3.683 s |
| Linen | 194 °F → 90 °C | 227 | 172 | 4.153 s |
| Brass | 125 °C → 257 °F | 229 | 155 | 3.768 s |
| Clay | 266 °F → 130 °C | 230 | 157 | 3.877 s |

The four native calls used 1,530 evaluated positions in 15.481 s. The model saw only the OCR evidence and question, without the target labels from the manifest. The continuing RAM guard observed minimum available memory of 82.086% in WSL and 16.376% on Windows during acquisition. The four original PNGs occupy 54,695 bytes in the learning archive. Four canonical receipts occupy another 2,227 bytes. These are training evidence sizes, separate from the two serving links' total of 222 bytes.

1. Copper and linen arrived before any executable graph. Both receipts persisted and no connection formed.
2. Once the oven and forward temperature graphs were available, the one compatible observation left the candidate unregistered. The reverse graph exposed a second direction with the same one-observation limitation.
3. Brass supplied a second, changed Celsius reading. Exactly one forward candidate qualified. Clay then qualified one reverse candidate. Restarting from disk recovered both.
4. Two previously evaluated images with different numbers reproduced 205 °C → 401 °F and 356 °F → 180 °C. An image lacking its unit deferred. These are replay and transfer regression checks on known fixtures; this study did not run a new independent perception benchmark.
5. The same receipts in the personal ANPM identified the two existing historical links and kept their IDs. Before/after snapshots matched for all pre-existing graph and link files. Recoverable training receipts were the addition there.

The generic learning hook reproduced the standalone adapter's exact sequence of registrations and rejections. Its measured processing times for the two admissions were 396.7 ms and 498.7 ms including OCR rechecks. A clean restart with the four receipts took 493.9 ms. These are learning-side observations with single timings. Serving uses a directory-revision index over immutable typed links and validates its chosen endpoint. It does not scan the training receipt archive.

Four supervised examples can establish this bounded connection because a person supplied the trusted image labels, OCR adapter, typed numerical primitives, consumer rendering interface and compatibility checks. The evidence supports automatic choice among available typed recipients, including conservative deferral on duplicate compatible candidates. It leaves open how to learn new visual fields, language bindings or primitive types.

## Reproduce

From the WSL checkout, the following command replays the archived native evidence into a fresh temporary RAM store. The report includes every candidate decision, receipt digest, changed input and activated node.

~~~bash
study=docs/experiments/2026-12-07-dendrite-discovery/grounded
seed=docs/experiments/2026-12-07-context-composition/oven/checkpoints
run=$(mktemp -d)
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$run/ram.json" -- python scripts/study-grounded-discovery.py --out "$study" --store "$run/store" --seed "$seed" --report "$run/study.json"
bash scripts/dev.sh run python -m unittest discover -s tests -p test_grounded_dendrite_discovery.py
~~~

`study.json` is the initial adapter run, `unified.json` the generic worker run, and `personal.json` the additive personal-store replay. `publisher.json` records a separate new destination where the installed publisher reached two verified connections using the archived teacher observations. `teacher/` contains the full original model calls. The training manifest and actual PNGs are pinned by `development.sha256`.
