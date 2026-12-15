# The public request with shared numerical definitions

The study compares the growing ANPM to two implementations of five layouts. The expansion implementation restores a caller's original instruction sequence at lookup and uses its prepared C++ plan. The direct implementation keeps one relocatable image, follows compact references to helpers and evaluates checked rationals in native code. The control uses the default RamAdmissions store and native arithmetic. All three retain the current teacher-admission state. The primary experiment ranks isolated serving views; a separate deployment trial must account for generation leases, concurrent admissions and the actual reader lifecycle.

## How we measured

The snapshot contained fifteen executable contracts, seven certified dendrites and the personal “falls below” binding. Recent and frequently visited roots and older matching roots fed a structural scan. We built a local layout, a shared percentage-amount layout, a shared rate-fraction layout, a layout with both independent helpers and one with nested helpers. New teacher work during search was zero positions. The 11 configurations shared the same four-request mix with equal counts, including requests with and without a valid transfer and reversed display order. Each configuration received 128 timed requests after warm-up on CPU 2. Timings include the normal dispatcher, binding, verification of applicable dendrites, native execution and output/trace construction. The numerical microbenchmark timed only repeated calls through a prepared native execution interface. [Prospective protocol](protocol.md) · [Inputs](workload.json) · [Frozen additional checks](sealed.json)

| Configuration | Permanent native capacities charged | Serving heap growth plus native capacities | Public median | Public p95 | Native-only median |
|---|---:|---:|---:|---:|---:|
| Existing growing ANPM | 2,176 B | 649,811 B | 426.73 µs | 543.09 µs | 0.058 µs |
| Expand both independent helpers | 2,936 B | 650,909 B | 431.79 µs | 535.99 µs | 0.058 µs |
| Direct execution, local definitions | 776 B | 625,767 B | 406.79 µs | 551.97 µs | 0.134 µs |
| Direct execution, both independent helpers | 760 B | 625,761 B | 412.25 µs | 608.24 µs | 0.140 µs |

The growing control held 4,915 B in the canonical Python pathway store, as did every primary challenger. “Permanent native capacities” adds allocator capacity for the physical image, reserved nodes in the canonical native arena and any retained plans. The kernel uses additional request-local space. The winning direct reader reported 5,080 bytes of bounded native scratch and 480 bytes of ABI buffers on the sampled workload, excluding call frames. A control request used 440 bytes of ABI buffers. The direct implementation incurred five helper traversals during this numerical execution. Logical graph visits, numeric results, operand order and certified value transfers matched the control. A shared definition saves a stored copy; it can execute again for fresh arguments.

The winner ranked first on traced heap growth plus separately measured native capacities within the tolerance. We used an independent fresh interpreter for each traced heap sample and three untraced interpreters per arm for Linux PSS and RSS deltas. The control PSS increase was 795,648 B. The winner’s range was 758,784–763,904 B. The 24,050 B difference in the combined heap/native metric includes changes in dispatcher caches and avoided retained preparation metadata. The amount attributable to **interleaving both helpers in this direct image** was 10 requested image bytes (766 to 756) or 16 glibc usable bytes (776 to 760). Several direct layouts tied at 760 usable bytes. Their single traced-heap samples can differ by more than the difference between layouts. The exact order of the closely ranked layouts warrants repeated measurements. Benchmarks do not establish a 24 kB saving from deduplicating a handful of arithmetic instructions.

The winning p95 was about 12% higher than the control and its native kernel was slower. Its public p95 passed a permissive predeclared gate because five warm control calibration p95s ranged from 486.45 to 656.09 µs. The resulting 67.64% allowance gave a limit of 910.43 µs. The process containing all primary candidates peaked at 37,504 KiB RSS, including the Python harness. Timings do not measure speed with large stores or unrelated request mixes. [All samples, configurations and memory profiles](results.json)

## Did semantics survive?

The ordinary four public requests matched the whole reference trace under all eleven configurations. Each challenger also reproduced every logical execution record. The selected layout passed all 33 additional checks. These included changed and overflow operands for each of five qualified roots, strict equality and a new true-branch case for the persisted phrase. A new photo with a reading of 401 °F against 402 °F selected three bags at USD 2.34 and returned USD 7.02. The equality case returned two bags and USD 7.34. Both used zero Inkling positions.

We tested actual teacher boundaries with the current service twice. The vague “approximately” request sent the complete question plus grounded evidence to Inkling. The grade is for preserving that deferral, and assumes no universally correct interpretation of “approximately.” With the increase pathway deliberately absent on an isolated copy, ANPM computed 70 litres locally and sent only the separate 48-litre increase calculation to Inkling, which returned 60 litres. The two controls used 637 and 589 Inkling positions, respectively. Challengers received the observed teacher responses after verifying exact request payloads. The additional measured teacher work attributed to a challenger is zero. [Measured model calls](pilot.json) · [Verified replies, admitted record, dendrites and scope](results.json)

The first harness passed 32 of 33 gates. It treated the byte digest of the newly admitted checkpoint as deterministic across two teaching events. A second harness replayed the exact same two teacher responses into fresh copies and decoded both new checkpoints. The validated-at UTC timestamps differed. All four remaining packed components, every other evidence field including the teacher request identifier and answer digest, every prior graph digest, and the final certified dendrite set matched. The complete replies, routing and partial fallback payload had already matched on the first run. The repair waits for the actual background dendrite job before removing each temporary store. No candidate ranking or serving parameters were tuned during this recheck. [Preserved first result](pilot.json) · [Timestamp verification](verify-pilot.log)

## Reproduce

From the WSL checkout, enable the ordinary Inkling service. Restore the documented serving seed into a disposable directory, or use the isolated snapshot captured for this study. Use the measured compiler and required C++ Release library.

```bash
bash scripts/dev.sh check
study=docs/experiments/2026-12-12-direct-consolidation
work=$(mktemp -d)
tar -xf "$study/serving-seed.tar.gz" -C "$work"
bash scripts/dev.sh run python "$study/study.py" --cpu 2 --store "$work" --output /tmp/primary-sleep.json
bash scripts/dev.sh run python "$study/verify-pilot.py" --store "$work" --output /tmp/primary-sleep-replay.json
```

The first run acquires two fresh real controls. The second command rechecks the published pilot with its captured teacher replies and needs no GPU inference. The snapshot includes the portable serving data. The full acquisition inventory records the source path hashes and counts. [Snapshot inventory](input.json)
