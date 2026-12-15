# Training a growing ANPM from Inkling

The trainer preserves ordinary Inkling answers as evidence. A background worker checks each answer and can add a reusable numerical pathway to the RAM graph. Future requests can bind new numbers to that pathway or connect its result to another pathway. Inkling's model weights stay fixed.

## Run and resume

From the Ubuntu checkout with the project's native Inkling service running, use the versioned example curriculum.

```sh
bash scripts/dev.sh run python scripts/train-anpm.py benchmarks/curriculum/money-v1.json
```

The CLI emits an answer receipt for each lesson, then one qualification record for each completed job. Run the same command again to resume. Existing answers and terminal qualification records survive a new process. A student graph missing a previously admitted contract can reconstruct that contract from the recorded evidence. Use `--retry-failed` to reattempt a failed worker job with its original answer. A rejected or ambiguous proposal requires changed evidence or a new versioned experiment.

The normal store location is `~/.local/state/anpm/pathways`. `ANPM_CHECKPOINT_DIR` selects a different persistent graph. `--journal` can override the default lesson journal under `<store>/curriculum/<manifest-stem>/`. Each journal records its store location. Keep both for recovery. The project-authored prompts, source and example IDs are in [the frozen manifest](../benchmarks/curriculum/money-v1.json). The manifest digest in the CLI refers to canonical sorted JSON. Access to Inkling's original pretraining corpus is unnecessary for this experiment. These two examples do not establish coverage of that corpus.

## Foreground and background boundaries

1. For a new lesson, Inkling answers through the ordinary native control route with the same prompt and decoding policy as the bypass baseline. The timer records queue wait separately from the teacher call.
2. The foreground writes the prompt, exact answer, model metadata and lesson content hash to a new journal entry using an atomic rename and file and directory synchronization. It enqueues the job and returns. The caller can now use the answer without waiting for graph qualification. The durable handoff is part of observed foreground latency.
3. A worker reads the preserved answer, calls the domain compiler, validates the candidate and admits supported graphs into the shared RAM store. For the money lessons, the compiler interprets Inkling's visible arithmetic, verifies the bound operands, checks the symbolic function and tests changed inputs. It abstains on unsupported evidence. The numerical graph contains operation and operand records. The larger training evidence stays on SSD.
4. The worker checkpoints the admitted contract before it marks the lesson complete, even under manual or batched ordinary checkpoint policy. Other pending contracts retain their configured policy. Both repeated lessons and requalification of an existing contract avoid duplicate allocation.

The lesson key is the SHA-256 digest of all canonical example fields. A second process cannot run the same journal concurrently. A crash after durable handoff resumes pending or interrupted qualification. A crash after graph commit and before the terminal journal update can repeat qualification. Admission is idempotent. A crash before the first answer was durably saved can require a new Inkling call. The original evidence and completed graph must be backed up together when migrating the experiment.

CPU-only validation can overlap foreground inference. Compiler calls that require Inkling use a priority gate in the trainer. Queued foreground calls take the next free GPU slot, and a burst of known foreground work can reserve the slot between requests. A background call that has already entered the native inference engine runs to completion. Separate clients using the same GPU are outside this in-process gate.

## Interpreting the measurements

On the first two live money lessons, Inkling's teacher calls took 2,860.752 and 7,052.673 ms. Durable foreground handoffs took 7.726 and 12.244 ms. End-to-end foreground times were 2,868.564 and 7,064.981 ms. Background qualification took 11.794 and 8.934 ms and made zero additional model calls. The foreground and background intervals can overlap. Training time includes qualification and the required graph checkpoint, and ends just before the final status journal write. Reopening the same journal reused both answers and the two one-attempt admissions. The saved receipts contain the original attempt's training times even on a resume. [Experiment record](experiments/2026-12-07-continual-composition/run.json) · [Independent CLI resume](experiments/2026-12-07-continual-composition/trainer-resume.jsonl)

The study grew an existing graph from seven to nine records. Its reported 6,932 bytes of final owned pathway RAM and 3,867 graph-checkpoint bytes exclude the lesson evidence journal and process-wide memory. The desktop Training page traces which stored graph nodes a subsequent request evaluated. Experiments → Assets pairs actual answer files, source outputs and rendered previews by filename, retaining the answering route when a candidate fell back. The receipts in this study are images rendered from the saved answers. [Study and paired timings](experiments/2026-12-07-continual-composition/README.md)

## Extending the curriculum

A new domain needs a teacher adapter and a qualification adapter. The teacher owns prompt formatting and an ordinary model control. The qualification adapter receives the frozen example, preserved teacher answer, graph store and a foreground-prioritized function for optional background model calls. It returns an explicit admitted, known or rejected decision and the contract identifier on success. This version supports the curated fee and discount curriculum, and the generic job runner can serve other registered adapters. Held-out composition prompts belong in the evaluation suite rather than the teaching stream. [Runner](../scripts/moc_curriculum.py) · [Money compiler](../scripts/moc_money_composition.py)


## Comparison nominations in a frozen planner

Inkling can teach a comparison label by evaluating a phrase below, exactly at, and above a stated threshold. The learner checks the complete response and compares the truth vector with an independent label before fitting. The released study pins the teaching receipts, compact scorer, ordering-sensitive modifier rules, serving guards and architecture. This training is offline. Changing the live graph or answering a prompt does not retrain the coefficients. [Training procedure](experiments/2026-12-12-next-concept/training-method.md) · [Freeze, evaluation and replay](experiments/2026-12-12-next-concept/README.md)

## Learning from a live language miss

The public conditional planner can acquire a scoped comparison from an ordinary Inkling fallback. A complete oven-and-oats request must bind its subject, temperature scale, threshold, two different quantities, price and requested outputs. The comparison slot accepts a bounded set of predicate forms. The form makes an observation eligible. Inkling supplies the evidence that selects one of four comparisons. The learned entry connects the entire predicate in this frame to an existing comparison. Its record has no prompt numbers or answer tokens.

The worker compares the completed teacher answer with the oven reading and price calculation. It checks the candidate meaning against two new thresholds, each with a reading below, at and above the boundary. Both trials must agree with the chosen branch in the original answer. Until a qualified mapping is published, another request can still go to Inkling. The durable queue, receipt and compact lookup record belong to the same growing store. Model parameters stay fixed. [Teaching and restart experiment](experiments/2026-12-12-fallback-phrases/README.md)

### Consolidation after learning

The foreground request can return its answer while a phrase lesson qualifies against Inkling. A successfully checkpointed change counts toward the growing store’s sleep policy. Open **Training → Consolidation** to inspect the queue, trigger a pass or choose the automatic batch size, idle duration, daily window and timezone. The worker compares shared numerical subgraphs under the existing memory reserve and yields when foreground work arrives. Each decision preserves its input identity, candidate measurements and the reason the serving arrangement won or changed. [Measured learning and sleep cycle](experiments/2026-12-12-automatic-sleep/README.md)

## Router teaching after an ordinary fallback

The persistent desktop store captures a missed request at its first ordinary Inkling call. A compound request can enqueue just the unresolved child. The capture includes the actual teacher request ID, completion boundary, positions and the admission decision. An unsuccessful, empty or truncated teacher response leaves an unanswered diagnostic. An unresolved scene with a complete teacher module can still be classified after render or qualification fails. A qualification probe, a local graph hit and an explicit control run produce no additional training observation.

```mermaid
flowchart LR
    M[Router misses a request or a clause] --> T[Ordinary Inkling inference]
    T --> A[Return answer to caller]
    T --> E{Complete teacher evidence?}
    E -->|No| D[Save unanswered diagnostic]
    E -->|Yes| Q[Durably queue observation on SSD]
    Q --> W[Batch worker asks Inkling for a label]
    W --> V{Independent verifier accepts?}
    V -->|No| H[Keep proposal and reason on SSD]
    V -->|Yes| R[Publish compact router generation]
    R --> B[Bind a later request against live graph guards]
```

Open **Training → Router teaching** to see the policy, queue count, unanswered attempts, deployed rules and the most recent batch. Inference traces show the observation ID. The PNG dialog also distinguishes the initial routing decision from a withheld scene qualification. The serving bank stores rule features and scoped bindings. Teacher answers and verification evidence stay on SSD. The bank's file size, decoded RAM, and retained scene graph bytes are distinct measurements.

| Setting | Default for the personal store |
| --- | --- |
| `ANPM_ROUTER_TEACHING` | `auto` enables the configured personal store. Use `on` for an isolated training experiment, `manual` to collect and drain explicitly, or `off` for a clean control. |
| `ANPM_ROUTER_BATCH_SIZE` | 8 observations |
| `ANPM_ROUTER_MAX_WAIT_S` | 12 seconds from the oldest observation |
| `ANPM_ROUTER_RETRY_S` | 60 seconds after a retryable failure |
| `ANPM_ROUTER_RESERVE_PERCENT` | 10% available RAM, with higher thresholds supported |

Every completed ordinary miss is eligible for **review**. The worker can suggest an existing domain, a new capability, ambiguity, or multiple tasks. A domain label helps identify a candidate. Executable wording also needs a verifier for its specific roles, conditions, and graph. A graph with no verifier keeps deferring. The first study tested neutral introductions for date and arithmetic and a spatial relation for scene composition. It does not establish open-domain routing accuracy. [Measured study and held-out cases](experiments/2026-12-12-automatic-scene-router/README.md)

### Using the connected text teacher

The ordinary inventory answer, the counterfactual transfer questions, and offline router nominations can share a teacher adapter. Inkling on the local llama.cpp service remains the default. For another text teacher, set `ANPM_TEACHER_ADAPTER=module_name:function_name` in the environment of the desktop and its worker. That function receives keyword arguments `messages`, `max_tokens`, `choices` and `grammar`. It returns a dictionary with a unique `id`, the actual `model`, visible `answer`, `finish_reason`, positive integer `prompt_rows` and nonnegative integer `decode_rows`. It may supply native phase measurements in `engine_timings`. A normal `stop` is recorded as a completed response, and the original provider stop reason is retained. Truncated responses cannot qualify a transfer. Each answer belongs to a request. One provider cannot complete another provider’s unfinished lesson.

A transfer lesson includes synthetic *questions*. The connected teacher supplies their answers. The verifier grades these against speaker and counterparty accounting. The optional cross-item check asks about a different physical item and tests that mismatched source and transferred units cannot bind. The serving gate uses a versioned list of count nouns derived from WordNet. Evidence from two items supports a limited generalization experiment. The admitted graph and router observation are stored separately, so a queued domain label alone never authorizes an arithmetic operation. Qualification runs during a cold transfer request. An acquired transfer runs on later inputs without those extra calls. The separate offline router worker follows the batch and RAM policies above. [Transfer verification and session flow](teacher-and-node-lifecycle.md#learning-who-gains-or-loses-an-item)

An accepted introductory subject lesson can also enqueue a source-bound specialist course through the ordinary background teaching worker. Six registered subjects have an applied course. The worker asks the connected teacher for an executable procedure or grounded relations and admits it after its subject-specific checks. Reopening the store recovers completed jobs. Ordinary fallback wording can enter separate, contrastive router qualification. These routes have different admission evidence and share the 10% RAM reserve. [Six automatic courses](experiments/2026-12-13-foundation-to-components/README.md) · [Word-level recovery and remaining misses](experiments/2026-12-13-auto-food-recovery/README.md)
