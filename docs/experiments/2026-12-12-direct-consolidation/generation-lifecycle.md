# Publishing and retiring a qualified arrangement

Each growing store can have a `consolidated-v1` directory. An immutable arena holds the packed programs and helper definitions. The qualification receipt identifies its content and the learned source through SHA-256. A small atomic head selects the active arena and its rollback predecessor. Previous learning records and teacher evidence remain accessible by their original contract IDs.

Publication takes an expected head revision and source identity. It checks the behavioral, held-out, measured resident-byte and p95 gates. The native reader opens the actual candidate and recovers every canonical contract's ordered instructions, inputs, output, and qualification bit. The writer syncs the complete image and its receipt before replacing the head. The admission lock orders the head switch against normal pathway checkpoints. If learning changes the source before the switch, publication rejects the stale candidate. Later learning continues in the canonical store. A changed admitted source causes the next reader to recheck its identity and return to canonical serving when they differ. Current routing and applicability guards run on each request.

Set `ANPM_SLEEP_GENERATIONS=on` for a process to follow the selected generation. The request holds a shared file lease and its own reference to the resident C++ adapter. The same canonical store instance can reuse the adapter. A new head changes the selection for later requests. An existing request can finish on its earlier layout. Selecting a layout does disk metadata work for each request, including checking the head and leasing the image. Its effect on public latency belongs in the publication decision. Qualification can explicitly authorize retiring duplicate clean resident records. Teacher evidence, canonical checkpoints, and pending learning stay recoverable.

The maintenance commands below use the WSL checkout. Replace `STORE` with the path of the intended store. The inspect output must be captured when choosing a source for the candidate. The publish command requires an eligible non-fixture decision and verifies the primary benchmark digest, exact source identity, arena checksum and all logical instructions independently. A rejected decision cannot activate an arena. Use the actual arena and finalized reports produced by the study.

```bash
bash scripts/dev.sh run python scripts/moc_sleep_generation.py inspect --store "$STORE" > /tmp/sleep-baseline.json
bash scripts/dev.sh run python scripts/moc_sleep_generation.py publish --store "$STORE" --baseline /tmp/sleep-baseline.json --arena "$IMAGE" --report "$DECISION" --primary "$PRIMARY"
```

Rollback restores the predecessor or returns to canonical serving when the first published layout is withdrawn. Collection examines the dedicated arena directory. It retains the active generation, its predecessor, and all leased images. It leaves the qualification history on SSD. Inspect the current head again before rollback.

```bash
bash scripts/dev.sh run python scripts/moc_sleep_generation.py inspect --store "$STORE" > /tmp/sleep-current.json
bash scripts/dev.sh run python scripts/moc_sleep_generation.py rollback --store "$STORE" --baseline /tmp/sleep-current.json
bash scripts/dev.sh run python scripts/moc_sleep_generation.py collect --store "$STORE"
```

The isolated transition drill used deliberately synthetic performance gates to exercise each state. It is independent of the benchmark's eligibility decision. Its five real public requests all returned 20 and 220 litres with zero teacher positions and the teacher endpoint unreachable. The activated and restarted clients used the direct C++ backend. A pinned reader continued to use it through rollback while the next reader used the original C++ arena. All source identities matched before and after. [Recorded drill](generation-trial.json) · [Runnable drill](generation_trial.py)

Nine focused tests exercise crash points on both sides of the atomic head switch, cross-process reader leases, concurrent learning, stale source and revision rejection, independent bytecode equivalence, the 10% available-RAM guard, rollback, command-line qualification and safe reclamation. Abruptly terminated processes were tested. Host power failure is covered by the file and directory fsync protocol and was not simulated on this PC. [Test output](generation-tests.log) · [Tests](../../../tests/test_sleep_generation.py)

## Where time went in a warm public request

A separate diagnostic interleaved 256 samples per arm on CPU 2, using four numerical prompts and the measured primary-study arena in a disposable store. The public growing route took 460.9 µs at the median. Direct execution with its generation already pinned took 452.4 µs. The public route that acquired and checked a generation on every request took 655.6 µs. The entire selection and lease context around no computation took 206.3 µs. Looking up and leasing the selected arena alone took 93.0 µs. The unchanged source-epoch check alone took 105.1 µs. These are observations from differently bounded calls in a diagnostic run. Their individual p95 values are not additive.

Two fresh worker processes measured retained Python allocations after the same warmed workload. The growing arm retained 904,129 traced bytes and the leased arm retained 1,059,759 bytes. The largest positive differences by allocation site were 83,796 bytes in Python’s bytecode loader and 40,605 bytes at locations in the direct execution module. Three extra application modules loaded in the leased arm after tracing began. Tracing shows where Python allocated bytes, while references held by other objects can keep them alive. The native allocation was 2,176 bytes for the growing worker and 760 bytes for the leased worker. The diagnostic does not change the preregistered deployment decision. [Diagnostic script](diagnose-lease.py) · [Timings, allocation sites and module inventory](lease-diagnostic.json)
