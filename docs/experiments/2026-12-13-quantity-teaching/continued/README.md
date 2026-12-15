# Continued Phase 3 acquisition, prompts 41–48

We ran the next eight ordered training prompts against the growing personal memory with native Inkling. We sealed the eight changed prompts and recorded their initial offline outcomes before acquisition. Each training prompt started its own conversation. The batch harness drained the normal review queue after each answer for separate timing. The [empty-profile study](../README.md#empty-profile-default-worker) used the default background scheduler.

All eight original requests used Inkling fallback and reached end of generation. Prompt 41 took two native calls to finish under the serving slot's token budget. The other seven took one each. Foreground requests totaled 192.819 s. Post-answer reviews took an additional 57.408 s. The receipts account for 9,785 foreground and 8,736 review positions.

| Prompt ordinal | Corpus source | ANPM with Inkling fallback | Separate review | Review nomination |
| --- | --- | ---: | ---: | --- |
| 41 | self-oss-instruct | 118.46 s | 12.65 s | python_coding |
| 42 | smol-constraints | 20.41 s | 4.87 s | clarification |
| 43 | smol-magpie-ultra | 11.27 s | 5.37 s | python_coding |
| 44 | smol-rewrite | 7.99 s | 6.47 s | explanation_boundary |
| 45 | smol-summarize | 12.70 s | 8.41 s | UNCLEAR |
| 46 | fineweb-edu | 9.48 s | 8.97 s | explanation_boundary |
| 47 | metamathqa-50k | 3.99 s | 4.35 s | basic_math |
| 48 | self-oss-instruct | 8.51 s | 6.32 s | python_coding |

The reviewer retained eight teaching proposals. No proposal qualified as a new executable pathway. Before and after training, ANPM deferred all eight original and all eight fresh prompts with Inkling disconnected. These prompts include writing, code, and other mathematical operations outside the selected-share calculation. End of generation measures teacher completion. Answer correctness on these eight teacher outputs was not independently graded.

The 10% RAM stop remained active. Available memory stayed above 80.36% in WSL and 43.75% on the Windows host across 501 samples. The study used a one-prompt review interval and does not compare alternative intervals. The [earlier counterbalanced batching study](../../2026-12-13-phase3-first32/batching/README.md) compares one, four and eight.

[Sealed probes](panel.json) · [Input hashes](freeze.sha256) · [Before](before.json) · [Acquisition and review receipts](results.json) · [After](after.json) · [RAM record](ram.json) · [Acquisition program](run.py) · [Offline evaluation](offline.py)
