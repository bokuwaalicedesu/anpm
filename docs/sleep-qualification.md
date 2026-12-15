# How idle consolidation qualifies a candidate

The memory score is the byte length of the complete packed executable graph. It includes the header, contract directory, helper definitions, executable nodes, ordered operands and calls through dendrites. A shared calculation saves space only when removing its copies saves more bytes than encoding its definition and references.

The worker snapshots the durable pathways. Recent roots, verified usage of dendrites and older roots all receive scan slots. Only checked arithmetic expressions with matching typed input roles and ordered operands become candidates for sharing. An oven reader or a purchase policy keeps its own contract. Each image includes the entire contract directory and all unchanged roots. A capacity bound limits this search to 24 layouts and three helper expressions per layout. Identical packed images count once.

## How a layout wins

1. Establish the incumbent. For the ordinary growing store, encode the current canonical pathways without sharing. If a generation actively serves the same learned source, use its actual packed image and measure its serving mode. A new admission can make an older generation stale.
2. Check that each candidate recovers the same logical nodes, output index, operations, ordered inputs and qualification bits. On admitted arithmetic roots, run changed bindings through both numerical engines. Cover zero, 100%, fractional inputs, large integers, trace equality and a missing contract. A separate native kernel timer helps diagnose graph execution.
3. Run public requests against the direct layouts. Keep challengers with strictly fewer packed bytes, matching behavior on independent cases, and public p95 within the calibrated limit. Order these by graph bytes, then by public p95 and a deterministic identifier. An equal-size challenger keeps the incumbent in place.
4. Starting with the smallest qualified graph, compare the actual serving modes on matched public requests. This includes binding, graph execution, generation lookup and lease management when applicable, tracing and answer assembly. A growing-store incumbent gets a growing-store control. An already leased incumbent gets a leased control. Require matching held-out behavior and candidate p95 within both the primary limit and the matched control's calibrated tolerance. If a challenger fails, consider the next eligible layout.
5. Publish a passing image under the existing writer and admission locks. Recheck the baseline head, learned source, executable equivalence, image digests and actual packed byte lengths before switching. Inference continues on the incumbent whenever no challenger qualifies. Prior published generations remain readable and rollbackable.

Python allocations, native spare capacity, process RSS and PSS are diagnostics. They have zero weight in selection and never break a tie. The 10% available-RAM floor still stops a background job under memory pressure. This protects foreground work and leaves the decision pending. It gives no preference to any graph.

## Measuring a deployment

Use the WSL project environment, native library, running Inkling service and fixture inputs. Substitute the directory that contains the durable admission files.

```bash
cd ~/projects/anpm
bash scripts/dev.sh run python scripts/qualify-sleep-deployment.py \
  --store /path/to/pathways
```

The independent qualifier measures a snapshot in disposable workers. It uses the same store enrollment as the desktop so both sides pay foreground activity tracking. Three untraced profiles per arm supply the deployment median worker p95. A separate traced profile supplies diagnostic memory counts. Primary timings exclude teacher calls. Held-out fallback controls can invoke the teacher. The ordinary sleep cycle itself consumes zero teacher positions. Stores outside the current behavior corpus can still undergo the structural scan.

By default the qualifier stores evidence under `~/.local/state/anpm/sleep-qualifications` (or the configured XDG state directory). The subdirectory identifies the source digest, selection policy, serving head and runtime fingerprint. The primary report, deployment decision, logs and winning image are saved together. Set `ANPM_SLEEP_QUALIFICATION_DIR` to place the bundle outside the learned store. The bundle includes the scan order captured from the live roots and dendrite use. Its publication path preserves the serving head for the control, including stale generations that the desktop must check after new learning. The producer checks source, head and runtime before and after measurement and installs the completed directory atomically. Old decisions used different rules and cannot authorize a new publication.

The next manual or automatic sleep can consume a matching bundle. To inspect a cycle on a disposable copy:

```bash
bash scripts/dev.sh run python scripts/moc_sleep_cycle.py --store /path/to/copied-pathways
```

The cycle checks the independent report, candidate coverage, behavior, raw public timing samples and the checksums against the current snapshot. The desktop distinguishes the smallest verified proposal from the layout actually serving. See the [15-pathway exercise](experiments/2026-12-12-packed-selection/README.md) for the outcomes on a growing store and a store already using generation leases.

## Queued learning and recovery

A newly published teaching index also counts toward a sleep trigger. The scheduler reconciles committed teaching indexes after restart and groups duplicate notifications for the same saved revision. A serving layout only changes executable graph storage. The separate teaching index survives every candidate comparison. When a paused worker reports an error, the desktop's **Retry sleep now** action resumes its original durable job, then processes work queued during the pause. Foreground activity and the configured RAM floor still take priority. [Calendar failure, personal recovery and automatic-mode test](experiments/2026-12-13-sleep-recovery/README.md)

## Repeated operations inside a goods component

When the growing store serves the receipt pathways, the ordinary sleep worker also scans the ordered, typed integer programs in the goods components. It can replace repeated pure subtrees with a backward operand reference. It compares source identity and every expanded output, qualifies the candidate through public app generation and executes the resulting CLI. The smallest checkpoint must satisfy both interleaved public p95 comparisons. RAM overhead remains a diagnostic. The worker archives the previous checkpoint and atomically replaces the economics record under its original contract ID. Readers already using that record detect the change. One automatic cycle follows the configured learning-change and idle policy. Publishing a physical rewrite alone does not schedule another cycle. [Measured example, limits and reproduction](experiments/2026-12-13-tax-consolidation/README.md)
