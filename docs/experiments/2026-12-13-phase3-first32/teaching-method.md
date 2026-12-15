# Teaching the first 32 prompts

The input was the first prepared training shard in its original order. Each row supplied an independent request to the desktop inference entry point, `moc_client.ask_moc`, with grounded inference enabled. The same personal RAM-backed ANPM and its usual persistent checkpoints served every request. Request history started empty for each example so one source author's conversation could not change the meaning of another author's question.

The native adapter used frozen Inkling 2 Mini through the WSL llama.cpp server. The runner verified the model file, running executable and source batch before acquisition. The original prompts contain no donor assistant turns. The study captures Inkling's generated code as text. Every source row passed a topical review for this text-only experiment. No generated programs ran.

The first attempt allowed 1,024 output tokens. If the teacher hit the limit or lacked a visible answer, a separate pass requested the original prompt again using the space left after template and prompt tokenization in the 4,096-position slot. On two rows the full slot also ended without visible text. Inkling's default inference path now permits one visible-channel continuation after that specific failure. The continuation supplied only whitespace and the original source prompt, then tokenized the new template to determine its actual remaining space. The experiment resumed the durable full-slot receipt under its original clock for these two cases. All attempts, including their positions, costs and completion reasons, are retained. A native bypass observation is required only if the ordinary route did not request the full original question from Inkling. Such an observation has its own flag and cannot count as ANPM answering the user or as a verified admission.

The production learning policy captured every eligible fallback in the persistent router journal. The study requested manual scheduling and processed the first 52 qualification calls in seven bounded worker batches of up to eight. During the recovery pass the independently running personal desktop service acquired the same durable queue. It processed the remaining 12 qualification calls. Two supervised runs exited on a busy lock, after persisting their answers. The resumed collector waited for completion and recovered all 64 review decisions. Durations for those 12 calls come from actual native events. The complete end-to-end CPU time of the independently managed worker was not measured. The study disabled consolidation for its duration and left existing promotion criteria in force. A five-W proposal is advisory. A reusable change requires its own validated rule or executable pathway.

## Reading the records

- `teaching-before.json` and `teaching-after.json` list the SHA-256 and bytes of each top-level APM checkpoint plus the size and SHA-256 of the packed router model. Checkpoint/evidence bytes and process RAM are different measurements.
- `rows/NN.json` records the original attempt, route, native ID, visible answer, stop reason, prompt and decode positions, graph count, byte count, content changes, and request timings. `recovery/NN.json` retains any context-sized retry.
- `review/batch-*.json` records production review decisions, updated IDs, teacher positions and batch wall time. Reviews can confirm a binding, withhold it, or retain an advisory inquiry. The journal stores original supporting evidence under the personal store.
- `answer_wall_ms` covers the ordinary public request through its returned trace, including foreground admission and queue capture. When the durable study evidence hook runs, it also includes that hook's write. `primary_teacher.elapsed_ms` covers the native teacher HTTP completion. `acquisition_ms` covers the study's foreground call and any supplemental control. Offline router and five-W review time is recorded separately. Fresh offline request latencies appear in the evaluation panel.
- The RAM supervisor sampled the minimum available physical memory across the Windows host, WSL VM and any applicable cgroup. It stops the acquisition worker at 10% available in any applicable scope. Measured minima are in the RAM reports.

The runner resumes from completed rows and local teacher-call receipts. Repeating this study from scratch requires a new directory and an independent copy of the original store. Reusing a completed study directory resumes its evidence.

## Results

All 32 source prompts ultimately received a completed visible Inkling answer. The original 1,024-token policy completed 26. Four more completed at the context-derived budget. The last two completed with visible continuation. Visible completion verifies the transport and evidence gate. The study did not independently certify every statement in these teacher answers.

The router returned 32 withheld decisions and saved 32 advisory five-W proposals. The original and final executable graph inventories have identical content hashes. The 45 top-level checkpoints occupied 30,372 bytes and the packed router occupied 6,796 bytes in both snapshots. Reconstructing the C++ index required 4,079 bytes for either snapshot, including an 8-byte header, 1,800-byte directory and 2,271 bytes of payload. Allocator usable capacity varied between constructions and is recorded separately.

| Native work | Calls | Prompt positions | Decode positions | Engine time, seconds |
| --- | ---: | ---: | ---: | ---: |
| Initial source requests | 32 | 9,187 | 19,375 | 411.557 |
| Full-slot retries | 6 | 1,871 | 17,076 | 342.434 |
| Visible continuations | 2 | 548 | 665 | 14.218 |
| Router verification | 32 | 11,058 | 93 | 53.327 |
| Five-W reviews | 32 | 15,442 | 3,180 | 141.264 |

The 104 distinct calls used 78,495 native positions and 962.801 seconds of engine work. Foreground acquisition attempts took a cumulative 779.998 seconds including harness and research hooks. The 52 reviewer calls scheduled by the acquisition had 164.126 seconds of measured worker-batch wall time. The other 12 had 36.382 seconds of measured native engine time. These clocks measure overlapping activities and must not be added to estimate elapsed experiment wall time.

The accounting script joins the local native server's per-request start and finish journal to physical teacher request IDs and records each ID once, including the two exhausted receipts later resumed from disk. Every role and every source row can be audited in [teaching-totals.json](teaching-totals.json). The isolated training requests use a recorded UTC reference instant to allow deterministic recovery. The harness uses its reference-clock policy for unbound requests in that mode. This differs from the live conversation system prompt used for ordinary undated chat and is part of the experiment configuration.
