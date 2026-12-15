# Can a smaller graph win when worker memory grows?

Sleep now uses the byte length of the executable graph as its sole memory score. The artifacts below exercise the release scheduler on two copies of the same 15 pathways. The ordinary growing-store control includes the cost of moving to a leased generation. The second control already uses a lease, so both sides pay that cost.

## Results on the final implementation

All four smaller layouts passed the 33 primary held-out checks and both fresh deployment behavior cases. The smallest graph occupies **752 B**, saving **14 B** from the 766 B unshared image. Both final trials retained their incumbents on latency. Both served the test answer “1. 20 litres / 2. 220 litres” before and after sleep, using zero Inkling positions per answer. The independent teacher behavior control used 1,226 positions per trial. Sleep itself used zero.

The table gives median worker p95 in microseconds across three untraced workers per serving arm. The candidate must pass **both** limits. The primary ceiling comes from the direct-layout timing panel. The serving ceiling comes from the real incumbent measured alongside the challenger. Both use the preregistered calibration method.

| Starting service | Candidate | Graph B | Incumbent p95 µs | Candidate p95 µs | Primary ceiling µs | Serving ceiling µs | Outcome |
|---|---|---:|---:|---:|---:|---:|---|
| Ordinary growing store | Nest both shared calculations | 752 | 547.5 | 899.3 | 712.4 | 757.2 | Failed tail latency |
| Ordinary growing store | Share the percentage amount | 753 | 646.6 | 842.7 | 712.4 | 894.4 | Failed tail latency |
| Ordinary growing store | Share both calculations | 756 | 602.2 | 898.8 | 712.4 | 832.9 | Failed tail latency |
| Ordinary growing store | Share the rate fraction | 757 | 587.0 | 921.8 | 712.4 | 811.9 | Failed tail latency |
| Already serving a packed graph | Nest both shared calculations | 752 | 853.9 | 892.5 | 692.2 | 981.7 | Failed tail latency |
| Already serving a packed graph | Share the percentage amount | 753 | 877.7 | 866.3 | 692.2 | 1009.0 | Failed tail latency |
| Already serving a packed graph | Share both calculations | 756 | 776.8 | 736.4 | 692.2 | 893.0 | Failed tail latency |
| Already serving a packed graph | Share the rate fraction | 757 | 779.3 | 764.4 | 692.2 | 895.9 | Failed tail latency |

For the ordinary growing store, the 752 B graph missed both limits. For the already-packed store it met the serving-relative limit (892.5 µs against 981.7 µs), but the primary ceiling was 692.2 µs. Even the already-packed incumbent took 853.9 µs on that full public path. The primary microbenchmark uses a preconstructed direct store. Its absolute ceiling can therefore retain an incumbent even when a smaller layout performs comparably or faster under actual serving. The two ceilings remain explicit so the effect of the existing latency policy is visible.

A development run on the same source published the 752 B graph on an already-packed fixture. Its candidate p95 was 902.8 µs and its effective ceiling was 1,210.6 µs. The final run used live scan priorities and the desktop’s automatic generation-selection path. The tolerance of these short host measurements varied. Each run is preserved and each decision uses its own measured ceiling. A regression independently checks successful publication with a deliberately huge runtime-memory diagnostic and other diagnostics absent.

## Artifacts and reproduction

The [protocol](protocol.md) names both baselines and the fixed workload. Each outcome links by path to its immutable evidence directory. The reports contain all candidate byte counts, raw timing samples, held-out outcomes and diagnostic memory measurements. The [growing-store outcome](growing/outcome.json), [already-packed outcome](active-flat/outcome.json), [development results](development/) and [desktop study](desktop-study.json) preserve the decisions. The first full-suite attempt hit a Tkinter teardown failure in the shared test interpreter. [Initial log](unittest-single-process.log) · [Per-module run](unittest.log)

On Ubuntu-20.04 WSL2 the host was an Intel Core i5-14400F. The timing workers used CPU 2 and the normal Inkling service supplied the teacher control. From the project checkout, run the two commands sequentially with unused output directories:

```bash
study=docs/experiments/2026-12-12-packed-selection
bash scripts/dev.sh run python "$study/exercise.py" --mode growing --output /tmp/anpm-packed-growing
bash scripts/dev.sh run python "$study/exercise.py" --mode active-flat --output /tmp/anpm-packed-active
```

Both the canonical learning store and generation state in this exercise are disposable. A repeated manual sleep verified the same head remained active after each decision. In the WSL desktop open **Experiments → 18 · Automatic consolidation → Selecting a smaller packed graph** to inspect the decisions. Open **Training → Consolidation** for the live store.

All **375 Python tests** passed in the final run with one interpreter per test module. The first isolated pass encountered the known same-size fixture digest failure in the older curriculum benchmark. Its individual rerun and the second full per-module pass succeeded. All **7 CTests** passed in each of Release and ASan/UBSan. The desktop check selected this experiment and inspected the measured bytes and latency for the nested candidate. [Initial isolated run](unittest-per-module-first.log) · [Final Python tests](unittest.log) · [Release](ctest-release.log) · [Sanitizers](ctest-sanitize.log) · [Desktop check](desktop-check.log)
