# Recovering a sleep worker on the growing personal ANPM

The desktop's sleep worker had tried the same maintenance job 20 times. It failed before it could compare a single layout. The personal calendar contained valid pathways for today and tomorrow. Their contracts identify a reference day and an offset, so they have no `operation` field. The sleep scanner required that field even to *list* a root. Every retry reached the same calendar root and raised `KeyError`. The calendar answers themselves remained usable. [State before repair](before-state.json) · [Reproduction on a disposable copy](before-scan.log)

## What changed

The scanner now identifies every root by its stable contract ID and reports domain, reference and operation when the contract supplies them. This preserves the original calendar records. The independent qualification harness also handles these contracts when searching for an arithmetic control. The desktop offers **Retry sleep now** after a failed job. It resumes the original durable job with its original ID and can process the work that arrived while the worker was paused. The worker checks the foreground and the RAM reserve before it runs.

Publishing a compact verified teaching index now counts as a durable learning change. On startup the scheduler also checks `teaching-v1/claims/*/index.bin` alongside the other checkpoints. A restart between publishing an index and notifying the scheduler recovers that event. A second notification for the same revision coalesces. Teaching records stay owned by the teaching subsystem. A competing executable arrangement cannot rewrite them.

## Recovery on the personal store

We compared hashes of all 33 learned pathway files before and after recovery. We preserved the personal **Manual** setting, resumed the eight changes in the paused job, and processed its 14 queued changes. The worker completed both cycles with zero teacher positions, zero pending changes at completion and all 33 checkpoint hashes unchanged. Two later admissions were correctly waiting for the next manual cycle when the desktop status was inspected. [Recovery and both receipts](recovery.json) · [Desktop controls and displayed result](desktop-status.json)

| Personal cycle | Changes | Unique layouts evaluated | Time | Incumbent packed graph | Smallest packed graph |
| --- | ---: | ---: | ---: | ---: | ---: |
| Resumed original job | 8 | 5 | 207.98 ms | 2,627 B | 2,613 B |
| Drained queued changes | 14 | 5 | 197.81 ms | 2,627 B | 2,613 B |

All five layouts reproduced all 33 roots and passed 20 native numerical probes each. The smallest shared the percentage amount and rate fraction. On the second cycle its arithmetic kernel took 117.7 ns per root versus 105.3 ns for the incumbent. These kernel medians exclude routing and answer assembly. The packed saving was 14 bytes. The worker kept serving the incumbent because the new learned snapshot had no independent public-request p95 qualification. Runtime allocations carry no weight in the graph-size score. In a separate behavior preflight each layout passed four public workloads without calling Inkling. That preflight did not measure deployment p95. [Per-layout public behavior](public-preflight.jsonl) · [Selection and qualification protocol](../../sleep-qualification.md)

## Automatic mode and reproduction

In a disposable copy of the same store, we admitted the two real calendar records while a foreground request was active. With the change threshold set to two, sleep queued both events. After the foreground activity ended and the idle interval elapsed, one automatic cycle evaluated all five layouts and drained the queue. This checks the automatic control without changing the owner's personal policy. The focused suite also tests teaching-index restart recovery, duplicate suppression, pending retry recovery, memory reserve, request-time foreground priority, and the real Tk control. [Automatic worker receipt](automatic.json) · [60 focused tests](targeted-tests.log)

From the WSL checkout, use a source store containing both calendar pathways. The study script writes its temporary copy outside that store and prints a JSON receipt.

```bash
PYTHONPATH=scripts bash scripts/dev.sh run python docs/experiments/2026-12-13-sleep-recovery/verify.py
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_learning_sleep_hooks test_sleep_selection test_sleep_cycle test_sleep_direct test_sleep_generation test_sleep_retirement test_auto_sleep test_request_map
```
