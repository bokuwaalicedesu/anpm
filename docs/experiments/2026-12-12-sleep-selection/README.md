# Which arrangement of the same learned programs costs least?

Five candidate arrangements of the same 15-pathway snapshot were physically built, read and executed in WSL. The smallest used **752 bytes** for its immutable index, down from **766 bytes**. It placed a shared rate fraction inside a shared percentage-amount helper. All callers kept their original contracts, ordered operands, arithmetic semantics, guards and logical node ordinals. No candidate was published. All fifteen growing-store records remain independent. [Candidate measurements, individual timings and checks](results.json)

| Persistent-description candidate, materialized in RAM | Native requested bytes | Native usable bytes (glibc) | Public request p50 | Public request p95 |
| --- | ---: | ---: | ---: | ---: |
| Incumbent, all operations local | 766 | 776 | 458.49 µs | 660.50 µs |
| Share percentage amount | 753 | 760 | 456.36 µs | 664.66 µs |
| Share rate fraction | 757 | 760 | 457.73 µs | 633.11 µs |
| Both helpers, independent descriptions | 756 | 760 | 452.36 µs | 596.82 µs |
| Both helpers, nested descriptions | **752** | **760** | 455.80 µs | 658.70 µs |

## What changed

The compiler matches closed, contiguous subexpressions of teacher-qualified, side-effect-free expression DAGs in recency order. The expression must pass its existing whole-equation verifier. Matches compare ordered operations, literal values, input roles and relative operand indices. The format supports a percentage helper with a quantity parameter bound at the caller. The USD discount's original local parameter opcode is restored when it calls the rate helper. A fee in dollars and a percentage rate are different roles. The consolidation pass keeps the conditional, grounded, clarification and other unrelated payloads opaque. [Structural search and candidate materialization](../../../scripts/moc_sleep.py) · [Fresh structural scan on the personal store](current-store.json)

The baseline single allocation has an 8-byte header, 600 directory bytes (15 contract IDs plus offsets/flags), and 158 program bytes. The nested arrangement has the same header and directory, **14 helper-bank bytes and 130 program bytes**. Its five helper-use opcodes include the nested call and are already charged. The helper bank and all per-root programs fit in one relocatable allocation. The C++20 reader expands references back to each root's exact previous bytecode at lookup; the existing C++ arithmetic arena then executes checked rational instructions. Thus this experiment interns persistent program definitions. It preserves existing value-transfer dendrites and does not eliminate repeated computations at inference beyond the already active native logic. [Candidate reader](expand.cpp)

Five allocations coexisted for 3,784 requested bytes. The benchmark process peaked at 29,568 KiB RSS including the Python harness, input snapshot reader, compiler metadata, per-request scratch and execution plans. Native allocator capacity fell from 776 to 760 bytes. The four alternatives all hit the same glibc size class. A different allocator, a larger store or a different layout may change the ordering. The default growing store's separate Python index, 7,324 bytes of checkpoints, receipts and existing dendrite certificates are outside this index comparison. The run measured no change in deployed RAM or SSD usage.

## How the winner was selected

The no-op, two individual mutations and their simultaneous or nested combination shared one frozen input. This exhausts the five distinct layouts admitted by the bounded search on this snapshot. Source programs and every operand were recovered byte for byte for all candidates, including all 67 logical nodes. Each candidate returned 20 and 220 litres through the desktop's public `ask_moc` request, with the same schedules, visit values and transfer receipt as the growing store. This public timing included binding, index lookup and expansion, calculation on the prepared native backend, formatting and trace construction. It excluded GUI painting and checkpoint persistence. Each candidate served 256 timed requests in randomized balanced blocks on CPU 2 after warm-up. A complete Inkling fallback would invalidate the workload.

Five baseline p95 samples before selection produced a **27.75% latency tolerance** using the preregistered formula. The resulting limit was 843.77 µs. All five passed. The objective was the smallest requested allocation within that limit. The similar public medians and substantial baseline variability do not establish a speed improvement. Each finalist was built on the same checked-out snapshot; the selected layout then passed all **33 sealed checks**. They included all five pure roots on changed, zero, fractional, 100-percent and very large inputs, with matching checked-native values or range errors (two overflows), a missing contract and two fresh public request orders. The source program's byte-for-byte recovery is the stronger preservation result; the finite panel exercises the actual execution path. [Frozen procedure](protocol.md) · [Sealed panel](sealed.json) · [Preliminary Python-buffer experiment](pilot.json) · [Exact measured sources](timed-sources.tar.gz)

Inkling's completed proposal cost 300 prompt plus 566 decode positions (12.40 s). It suggested the same rate and amount helpers that structure matching had already found, plus a currency/unit guard. The latter remained a semantic suggestion because the compiler found no matching reusable executable in its eligible domain. The teacher-only valid suggestions' smallest layout cost 753 bytes. The augmented search's smallest cost 752 bytes, also obtainable by the deterministic search alone. The first attempt stopped at the context limit after 284 prompt plus 1,763 decode positions (34.27 s). Total teacher acquisition was **2,913 evaluated positions**, with zero additional qualified helpers here. [Teacher request](teacher-prompt.txt) · [Completed receipt](teacher.json) · [Incomplete first proposal](teacher-pilot-limit.json)

## Run it

To scan the current store on demand, use the report-only command. An empty store, a store with one root, or a store with no eligible arithmetic yields the incumbent layout. The generic command materializes candidate descriptions and reports their size. It labels results from custom stores as unmeasured and makes no teacher calls. The output must be outside the source store.

```bash
cd ~/projects/anpm
bash scripts/dev.sh run python scripts/consolidate-anpm.py --output /tmp/anpm-sleep-current.json
```

For the published comparison, run the study against its archived 15-pathway execution seed. The optional teacher argument reuses the captured proposal receipt. The standalone scan and the measured study observe the 10% physical RAM floor.

```bash
study=docs/experiments/2026-12-12-sleep-selection
bash scripts/dev.sh run python "$study/study.py" --cpu 2 --blocks 256 --teacher "$study/teacher.json" --output /tmp/anpm-sleep-results.json
bash scripts/dev.sh run python -m unittest discover -s tests -p test_sleep_selection.py
```

The current study runner refuses incompatible custom checkpoints and prevents any benchmark teacher fallback. When the candidate budget is full it reserves slots for qualified teacher nominations. The timed version evaluated the full five-layout population and marked which proposals Inkling had nominated. A replay with the final controls produced the same five layouts, physical sizes and winning arrangement. [Study runner](study.py) · [Coverage and boundary tests](../../../tests/test_sleep_selection.py) · [Archived execution seed](../2026-12-12-oven-retail-probe/execution-seed.tar.gz)
