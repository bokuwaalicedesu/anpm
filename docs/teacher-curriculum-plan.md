# Next experiment · Continual acquisition from frozen Inkling

**Question.** At a fixed quality threshold, does exposing one persistent ANPM to successive tasks reduce the total number of teacher positions and the time needed to serve later, previously unseen combinations? Count the model work spent acquiring pathways as well as the work saved by reuse.

**Teacher and curriculum.** Freeze the Inkling weights, engine revision, prompt policy and primitive vocabulary for each iteration. Keep a manifest of examples with a source, version, content digest, required inputs, checkable answer or behavior and split. The owner’s goal is to revisit information used to teach Inkling. The model release and model card describe the model and training. We have not identified an example-level manifest or established access to the original training stream. Start with documented public or project-authored tasks. Mark provenance explicitly if a verified portion of the original material becomes available. Sampling Inkling gives teacher-generated supervision. Its outputs alone cannot identify which passages trained it. [Thinking Machines release](https://thinkingmachines.ai/news/inkling-2-mini/) · [Publisher’s model card](https://huggingface.co/thinkingmachines/Inkling-2-Mini)

**Training loop.** Stream task families through the same durable RAM-backed ANPM. Bind a request, try the graph and compare the answer with an independent oracle when available. For a miss, ask Inkling, grade its answer, ask for a bounded candidate program and validate it. Check the proposed program on a changed-input qualification set before promoting it. Commit one validated record with its evidence and source digest. Use stable example IDs and a resumable cursor so an interrupted training epoch can continue after its last durable commit. Keep rejected proposals and their reasons in the training journal.

**Evaluation.** Freeze a disjoint test set before changing bindings or primitives. Include new quantities, changed observations, paraphrases, missing inputs and combinations of previously separate operations. Run three arms on identical evidence: ordinary Inkling with ANPM bypassed, a frozen pre-training ANPM snapshot, and an ANPM snapshot after a defined training prefix. During evaluation, disable admission so one test case cannot teach the next. Also measure continuous service with acquisition enabled as a distinct workload.

**Report for each prefix.** Track correct graph answers, false accepts, abstentions, fallback correctness, teacher answer and compiler positions, active OCR/tool time, acquisition and hit latency, added nodes/edges, retained bytes, checkpoint bytes and recovery. Measure non-Inkling computation separately. Quote a neural-operation avoidance rate only if the corresponding operation counts for both arms were measured. Find the observed break-even number of repeats for each reusable procedure.

**First falsifiable milestone.** Keep the six grounded task types, change the supplied inputs, and introduce at least one held-out operation combination with more than one plausible typed wiring. Compare empty and trained ANPM against a simple hand-wired operation dispatcher with the same input readers and renderers. Record any task that gains no coverage or loses correctness. Improving the renderer or expanding a grammar belongs to a new architecture iteration.

This is the next implementation milestone. The current six-case paired driver supplies the first acquisition and evaluation records.

## First implementation

The persistent trainer now journals real teacher answers, qualifies them on a worker, and resumes completed lessons without a new model call. Separate fee and discount lessons produced two numerical pathways that later ran in both orders. The fee–discount panel and the six grounded background trials are the first observations for this plan. [Trainer and CLI](continual-training.md) · [Composition and equations](experiments/2026-12-07-continual-composition/composition-method.md) · [Foreground latency experiment](experiments/2026-12-07-grounded-background/README.md)

## Ordering with teacher-supervised outcomes

Each lesson now compares two possible executions from the retained fee and discount graphs with the amount in the real teacher response. A unique match labels the direction. A router checkpoint records recurring agreement for a cue and its position relative to the two actions. Independent panels include changed values, both orders, tied numerical results and genuine reasons to defer. The public release audit covers the separate question of acquiring the original pretraining stream. [Induction and portable evidence](experiments/2026-12-07-learned-order/induction.md) · [Revised scope test](experiments/2026-12-07-order-scope-transfer/README.md) · [Public source audit](experiments/2026-12-07-original-data/README.md)

## Public input streams

Frozen Inkling can teach from another project's public user prompts. The first supervised GSM8K lesson transferred to two fresh inputs. Six broader SmolTalk inputs already reached most physical expert pairs in a diagnostic pass. Across a separate 1,000-row GSM8K prefix, the current percentage binder recognized zero published prompts. Prioritize externally verified argument binding and correct transfer per unit of teacher work when expanding the curriculum. [Pilot and reproducible comparison](experiments/2026-12-07-public-curriculum/README.md) · [Candidate sources](public-teacher-curricula.md)

## Machine-proposed source bindings

Five of eight published lessons qualified without human annotations of their input roles. The two independent corpora yielded the same three correctly served primary cases and the same two wrong acceptances. The next qualification protocol should test which entity a percentage describes and whether its effect applies, using unchanged numbers and new wording. Record the conditional relationship in the binding and verify it before a learned numerical graph can serve. [Source comparison and false acceptances](experiments/2026-12-07-automatic-public-binding/README.md)
