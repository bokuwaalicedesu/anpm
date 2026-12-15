# Desktop and native maintenance verification

On December 15, 2026 JST, a new WSLg desktop process opened Study 39's four panels, Inference and Memory on a disposable copy of the user's 169-record store. All checks ran in a Linux network namespace with only loopback. Inkling was blocked during GUI evaluations. The store's 169 checkpoint hashes were checked again after maintenance. All remained unchanged. [Methods and integrity](maintenance.py) · [Source manifest digest](maintenance.json)

## What the desktop showed

- The window reported 6/6 grounded answers on the six teaching sources and 5/6 under the historical answer key. The independent wording panel remained 0/6 and the recombinations scored 6/6. The test selected each of the 48 case rows across the four panels. [Screens and actual widget assertions](native-checks.json) · [Paired times](target.png) · [New wording](fresh.png)
- On “Nora was the runner-up and Ruben won. Who took the win?”, Inference displayed the answer Ruben from the C++ race backend. In 3D Memory, the observed transfers lit the registered wording extension used by this request. [Inference](inference.png) · [3D view](learned-wording-3D.png)
- The packed C++ race index held 402,976 bytes. The first request built it once, Memory read the same handle without constructing another index, and the second request reused it. Five standalone processes each kept the same index across 101 requests and released it on close. In this rerun Linux private mappings were a median 1,172 KiB above pre-open after 101 requests and 776 KiB above pre-open after close. These process counters include the loaded libraries and allocator. [Two requests and desktop](residency.json) · [Five independent processes](lifetime/summary.json)
- The live Memory display still labels 429,448 bytes as “Pathway RAM (Python).” The current RamAdmissions adapter owns an anpm_store C++ handle. Its measure call returns the logical native store accounting using stored payload lengths and C++ bookkeeping estimates. The UI text and the retained historical verifier's JSON key pathway_python_bytes carry the previous ownership label. The historical Study 39 figure of 438,580 bytes measured the earlier Python implementation and remains stored in that study. [Current screen](memory.png) · [C++ accounting](../../../../src/store.cpp) · [Python adapter](../../../../scripts/moc_ram.py)

## Native maintenance checks

The general evidence auditor accepted all 169 checkpoints, 70 teaching claims, 75 claim witnesses and 54 explanation proofs. It found 715 finished and 151 unanswered router receipts. Flipping a checksum byte in a disposable checkpoint made the auditor report one invalid checkpoint and return exit code 1. These checks establish the integrity properties implemented by each artifact verifier. [Healthy audit](evidence-audit.json) · [Corrupted checkpoint](altered-checkpoint.json)

The general audit reports zero links. The lower-level link inventory actually returns an object containing 68 links and an empty error list. The auditor expects a top-level array and ignores the object's errors. Damaging a saved link made the inventory report a digest mismatch and only 67 valid links. The whole-store audit still returned success. Separately, modifying a Study 39 teaching proof's saved source also passed the general audit. Race-specific evidence needs its own verification. Both negative controls used a temporary copy. [Receipts](scope-checks.json) · [Experiment](link_controls.py) · [Evidence auditor](../../../../src/evidence_audit.cpp) · [Link inventory](../../../../src/links.cpp)

The native training command's status and agenda returned data, and one pass with an empty work queue returned idle with zero completed. This did not exercise new lesson acquisition. The native consolidation CLI scanned five qualified numerical roots and proposed five layouts. It reported the current 402,976 bytes and the smallest candidate at 402,962 bytes. It performed no inference or publication and did not establish the latency or eligibility of that candidate. [Agenda](teaching-agenda.json) · [Queue](router-status.json) · [Sleep report](sleep-scan.json) · [Consolidator entry point](../../../../src/consolidate_main.cpp)

## Reproduction

Run from the WSL checkout with the release libraries built and WSLg available.

```bash
D=docs/verification/2026-12-15-handoff/desktop
export PYTHONPATH="$PWD/scripts:$PWD/tests"
unshare -Urn bash scripts/dev.sh run python "$D/views.py"
unshare -Urn bash scripts/dev.sh run python "$D/maintenance.py"
unshare -Urn python3 "$D/link_controls.py"
unshare -Urn bash scripts/dev.sh run python docs/experiments/2026-12-14-race-wording/memory/resident.py "$HOME/.local/state/anpm/pathways" "$D/residency.json"
```
