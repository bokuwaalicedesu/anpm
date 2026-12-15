# Can sleep share the tax calculation on a real receipt?

The goods economics component returns two integers, the tax in cents and the total including tax. Inkling taught one valid formula. Its original encoding expanded the expression for tax twice, once for each output. Both expansions had the same input ports, operand order, rounding constant and integer division. The earlier sleep scanner looked for known numerical patterns across separate pathway roots. It did not inspect repeated instructions inside this component.

## What changed in the personal store

Sleep now decodes the bounded, pure integer program, compares ordered operation trees across its outputs, and proposes backward references to existing producers. A dendrite in this format is one byte naming the earlier producer by its instruction offset. On the selected layout both branches consume the same multiplication result. Each branch still rounds and divides separately. The emitted Python has a single assignment for the shared product. Checkpoint publication preserves the teacher-source digest, contract, claim and proof. The original checksum-addressed checkpoint is on SSD for recovery. A reader that already had the record open observed the promoted program. [Before](sleep/before.json) · [After](sleep/after.json) · [Generated receipt](receipts/after/receipt-results.json)

| Layout | Instruction bytes | Economics checkpoint | Attributed resident entry | Public median | Public p95 | Confirmation p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 24 | 394 B | 289 B | 380.12 µs | 577.65 µs | 815.65 µs |
| Share the product, deployed | 22 | 390 B | 285 B | 390.60 µs | 576.83 µs | 715.03 µs |
| Share the rounded numerator | 18 | 382 B | 277 B | 377.17 µs | 623.82 µs | Ineligible |
| Share the entire rounded tax | 14 | 374 B | 269 B | 380.03 µs | 808.85 µs | Ineligible |

The nested program occupies a hexadecimal field in this checkpoint format, so two instruction bytes saved four bytes in the file and the resident program. Across all 42 canonical records, matching the reader, warmup order and lookup procedure gave **13,467 → 13,463 bytes of attributed resident RAM** and **28,485 → 28,481 bytes of active SSD checkpoints**. Only the economics record changed digest. The first live snapshots also sampled Python containers at different points in their lifetimes. Their raw heap totals are unsuitable for a paired comparison. Compiler process RSS, the recovery archive and the research logs are accounted separately from active graph size. [Paired memory inventory](sleep/same-reader-memory.json)

## How the selection was measured

The desktop sleep worker ran on the personal WSL store with its existing manual scheduling policy. The production protocol was written before the selection. Each candidate had to reproduce every ordered output tree for the same source and pass actual emitted-program execution. Each timing arm invoked the ordinary public app-generation path in a warmed store containing the same three signed component records. The timer starts before the public call and stops after receipt source is generated. Execution of that source in a fresh interpreter is graded separately. There were 320 interleaved requests per eligible arm per phase, two short app briefs and fixed randomization seeds. Both phases cap p95 at 105% of their concurrent baseline. Selection uses serialized graph size and timing. Python heap and process RSS do not enter its score. All measured receipt requests used zero teacher positions. [Production protocol](sleep/production-protocol.json) · [Raw samples](sleep/decision.json) · [Earlier 80-round rehearsal](sleep/rehearsal.json)

The whole-tax arrangement passed correctness and missed the first p95 limit of 606.53 µs. Its near-identical median makes it inappropriate to infer that sharing an additional instruction intrinsically slows inference. The public request timings include routing and source generation, and the baseline p95 varied considerably between phases. The incumbent also remains eligible in every round.

## Rerun and automatic triggering

Three receipt briefs produced runnable notebook, button and plant CLI programs. Each layout passed the original 27 checks and nine additional cases frozen before the rewrite. The tests cover cent rounding, requested output order and invalid arguments. The two unselected layouts were executed only in shadow copies. In the native console, open **Experiments → 22 · Teach concepts before application → Consolidating a goods-tax calculation → Compare layouts**. The purple arrow identifies the instruction that consumes the shared result. Measurements includes all 42 records, and Assets includes the generated programs. [Desktop graph](deployed.png) · [Whole-tax alternative](whole-tax-alternative.png) · [Receipt results](receipt-comparison.json) · [UI checks](desktop-check.json)

A separate WSL run started with two independently admitted components, then admitted the third through the normal store API. With a one-change/idle policy the ordinary worker automatically evaluated all four layouts. It completed one cycle with zero pending changes after reconciliation. The physical rewrite did not enqueue another learning event. This isolated run selected a different eligible layout; its timings never changed the personal deployment. The user can set the idle delay, change threshold and window under Training. [Automatic trigger receipt](sleep/automatic-trigger.json) · [Reproduction script](verify_automatic.py)

The new sharing pass applies to the bounded integer components in the growing store. Other serving generations retain their existing publication and validation rules.

## Reproduce the paired comparison

The local fixture contains the original 42 checkpoints and the three signed component indexes. The second layout replaces one checkpoint. The other 41 files are shared across the fixtures. All serving-state inputs have SHA-256 digests in the manifest. Study output goes to a fresh directory.

```bash
export PYTHONPATH=scripts
study=docs/experiments/2026-12-13-tax-consolidation
work=$(mktemp -d)
mkdir "$work/before"
tar -xzf "$study/fixtures/before.tar.gz" -C "$work/before"
cp -a "$work/before" "$work/after"
cp "$study"/fixtures/*.apm "$work/after/"
bash scripts/dev.sh run python "$study/compare_memory.py" "$work/before" "$work/after" "$work/memory.json"
bash scripts/dev.sh run python "$study/receipt_check.py" "$work/before" "$work/receipts-before"
bash scripts/dev.sh run python "$study/receipt_check.py" "$work/after" "$work/receipts-after"
bash scripts/dev.sh run python "$study/verify_automatic.py" "$work/before" "$work/automatic.json"
```

The live Memory viewer also exposes the deployed reference in both projections. Selecting the shared wire identifies the multiplication at byte 2 as the left operand of the addition with 5000. [2D](memory-2d.png) · [3D](memory-3d.png) · [Observed connection fields](memory-check.json)
