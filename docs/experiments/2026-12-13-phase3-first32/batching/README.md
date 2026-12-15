# How many prompts should Inkling teach before ANPM reviews them?

**One prompt at a time gave the earliest review decisions.** Across the same eight inputs, review throughput was too close to establish a fastest window. None of the three sizes added an executable pathway. These measurements can guide when to give Inkling time to review an observation. They do not establish the best batch size for acquiring reusable knowledge.

| Prompts per window | Review time, block 1 | Review time, block 2 | Median review time for all eight | Estimated median wait after each answer until its review finished |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 37.71 s | 37.36 s | 37.54 s | 4.75 s |
| 4 | 39.23 s | 37.34 s | 38.29 s | 35.74 s |
| 8 | 37.47 s | 40.66 s | 39.06 s | 81.78 s |

Each cell in the two block columns times a live run of the production ANPM teaching worker. Every run completed the same eight binding reviews and eight five-W reviews. Every run used exactly 7,610 Inkling review positions. Each began with the same graph and routing rules and processed the same original teacher evidence. The order was 8, 4, 1 followed by 1, 4, 8. The fastest median led the runner-up by 1.96%. The preregistered rule required a lead of at least 5% and a win in both blocks. A one-prompt window therefore makes sense when a user is waiting for a review, while throughput remains unresolved on these inputs. [Frozen method](protocol.md) · [Budget amendment](amendment.md) · [Measured results](summary.json)

### What the growing ANPM received

We used train ordinals 33–40 after the first-32 study. These cover arithmetic with coins and food prices, two Python requests, a constrained list, text revision, summarization, and an explanation based on a supplied passage. We acquired the foreground answers once on the personal store. Inkling completed 8/8 using its available context and 7,298 positions. The foreground calls took 97.43 s in total. The full personal run from the first prompt through the final review took **135.23 s**. Its worker review took 37.47 s. That wall time includes both acquisition and teaching. The other five arms repeat only the teaching reviews on isolated copies. [Eight acquisition records](acquisition.json) · [Live personal arm](arms/1.json)

The teacher nominated basic math for two requests, Python coding for two, and the explanation domain for four. The verifier found no independently admitted matching contract for any of them. The subsequent five-W proposals recorded useful questions to investigate. The serving bank retained 44 rules and the 45 pathway checkpoints retained the same content and size, 30,372 bytes. The full personal checkpoint directory grew by 54,379 logical file bytes from saved evidence and bookkeeping. The observed ANPM RAM accounting at the end of the personal arm was 15,916 bytes. All 16 reviews were durable, with zero outstanding work. The monitored available memory minima were 18.094% on Windows and 81.154% under Linux. [Worker evidence](arms/1.json) · [Physical memory monitor](ram.json)

### Did the eight lessons transfer?

We froze eight fresh variants using new numbers, wording and source passages, plus two questions missing a necessary input. On the post-32 starting checkpoint ANPM deferred all ten. On the personal checkpoint after these eight additional lessons it again deferred all ten. The panels ran in independent Linux network namespaces. Both runs recorded zero attempted teacher connections. Finishing more reviews sooner therefore did not improve the number of fresh questions answered by this set of pathways. [Held-out questions and rubrics](transfer-frozen.json) · [Before](transfer-before.json) · [After](transfer-after.json)

### Timing boundaries

Workload identity and model identity were checked before acquisition. Across all six arms, stable hashes matched for the full pathway checkpoints, auxiliary binary components and semantic content of the active router bank. New done-receipt IDs matched the IDs published by the measured workers in every arm. On the persistent store the runner held the production service lease through acquisition and the first review. Detached worker reviews accounted for zero receipts. Each scratch arm shared the exact original observations and made independent native calls for all eight reviews and their children.

The last table column estimates a per-prompt wait by adding the measured time for subsequent foreground answers within the same window to measured review completion after release. Each estimate uses actual acquisition durations. Only the personal group-of-eight arm observed the entire prompt-to-review timeline live. A different prompt mix, a batch that yields executable graphs, concurrent requests or a second model slot could change these results.
