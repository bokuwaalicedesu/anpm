# Study 39 handoff audit

The installed 169-record ANPM matched the published checkpoint manifest byte for byte. It contained all 163 original records and all six added records, each linked to its verified teaching proof. In a temporary directory the current teacher verifier and writer rebuilt those six from archived observations, reproducing the published checkpoint and proof hashes with zero teacher requests. Replaying the archived native writer concurrency, interrupted-edge retry and tamper checks also passed on all six. The live checkpoint hashes were unchanged. [Checkpoint and alias checks](checkpoint-and-alias.json) · [Receipt reconstruction](receipt-rebuild.json) · [Writer checks](writer.log)

## Offline question coverage

Each arm ran all 211 questions in ten frozen panels through the ordinary first-turn application under WSL network isolation, using a disposable copy, fresh conversations and a blocked teacher. All 422 outcomes matched the corresponding earlier arm on answer, route, measurement, rank, stage and participant evidence. Independent standalone C++ checks agreed with the application on all 60 checked cases per arm with legacy Python race semantic evaluation and race-specific Python lookup helpers blocked. The scope of the independent binary is the race reader. [Scores](scores.json) · [Initial raw traces](no-lesson-probes.json.gz) · [Published raw traces](after-probes.json.gz)

| Panel | Before | Published |
| --- | --- | --- |
| Six previously missed questions, evidence-based key | 0/6 | 6/6 |
| Same questions, original answer key | 0/6 | 5/6 |
| Fresh combinations of previously observed wording | 0/6 | 6/6 |
| Freely written fresh wording | 0/6 | 0/6 |
| Participant substitutions | 0/12 | 12/12 |
| Earlier negative controls deferred | 18/18 | 18/18 |
| Basis controls meeting all expectations | 10/12 | 10/12 |
| Basis controls without an unsupported answer | 12/12 | 12/12 |

F10 gives official results for the final and asks about physical crossing order. The published answer reports Perry and Lina in the official standings and leaves crossing order unknown. Each of the six freely rephrased cases deferred. The experimental expansion answered “Who won the game?” when given race standings. The installed observed-only reader deferred, and answered “Ruben” on “Who took the win?” with the very same standings. [Both target keys](two-target-keys.json) · [Game control and neighboring positive](checkpoint-and-alias.json)

## Timings and memory on the current runtime

The archived warmed *application* medians of 0.328–0.399 ms did not reproduce. Today's per-question medians on the six published hits were **21.114–24.684 ms** in the same seven-measurement protocol. Six offline misses on the baseline store took 43.398–49.836 ms. All timings here exclude teacher work. This was a concurrent handoff audit on the same WSL machine. Today's verification reused the original teacher receipts rather than timing fresh Inkling calls. [Per-case raw samples](timing.json)

For a separate 21-pair test of F07, the ordinary conversation route took **22.555 ms median**, and the already resident C++ race endpoint called through its thin FFI took **0.086 ms**. Both returned Ruben. Across ten additional instrumented application requests, counting scope checks consumed 94 ms cumulative, the counting clarification handler 89 ms cumulative, and 120 store measurement calls 77 ms cumulative. These are inclusive profiler measurements. Adding them would double-count nested work. [Paired samples](paired-profile.json) · [Profile](profile.log)

The native race index exactly reproduced **401,545 → 402,976 B** on the 163 and 169 checkpoints. The canonical store's current structural estimate was **427,105 → 429,448 B**, compared with **436,177 → 438,580 B** historically in the Python store. The current adapter owns a C++ store. The desktop still describes that second live figure as “Pathway RAM (Python).” Current code adds byte payloads, a digest budget and estimated structural sizes in the native store. This accounting excludes parts of allocator and process overhead. [Current measure implementation](../../../../src/store.cpp) · [Current desktop labels](../../../../scripts/moc_memory_desktop.py) · [Observed counters](scores.json)

Five freshly launched standalone C++ processes built the 402,976-byte packed race index on the first request, retained it for 101 requests and released it on close. The median private-mapping increase after 101 queries was 740 KiB, compared with 968 KiB in the earlier run. The median glibc in-use plus mapped delta after 101 queries was 490,272 bytes. These OS and allocator measurements vary between executions. [Five new process records](lifetime.json)

The observed publication used 127 distinct structured teacher receipts. With the six original fallbacks and six nomination calls, the saved evidence represents **139** unique calls, **35,067** positions and **187.029 s** cumulative native time. The complete archive, including explored candidates, verifies at 268 unique calls, 73,192 positions and 369.028 s. [Observed receipt identifiers](observed-calls.json) · [Full archive verification](receipt-ledger.log)

[Reproduce panels and counters](verify.py) · [Reproduce latency profile](profile_routes.py) · [Reproduce receipt replay](replay.py)
