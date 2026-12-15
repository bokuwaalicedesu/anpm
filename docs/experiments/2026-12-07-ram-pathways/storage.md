# How ANPM keeps learned pathways in RAM

Open **Memory → Published · compiled percentage pathways → Memory use** to inspect the measurement saved immediately after three teaching requests. Choose a pathway at the top of the graph. Select **All pathways** to inspect their common percentage-change root. **Node details** gives operand order, the node that produces the result, and the equation Inkling supplied. **Record fields** shows the corresponding raw data. **Live pathway memory** measures the running desktop's store.

![The published amount-lost graph and its memory accounting](desktop-memory.png)

## What one admission stores

A SHA-256 digest of the canonical contract indexes an immutable packed record. The store compares the full contract on lookup. Each numerical record holds the contract, teacher and validation evidence, a 32-bit result-node ID, one byte per numerical node, and two little-endian 32-bit source IDs per binary operator. Base, rate and the two allowed constants each have an opcode. Arithmetic nodes derive their values from their incoming operands. Older calendar and temperature records retain their original sequence of operation names. The record reader decodes fresh public objects, so changing a returned dictionary cannot mutate memory.

The experiment stored 18 nodes and 16 operand edges. After learning, the admission store retained **4,236 bytes** in the measuring Python process. The initial empty index and synchronization objects retained **408 bytes**. The incremental cost was **3,828 bytes**. The three SSD checkpoint files occupied **2,857 bytes of file contents**. See the timestamp, exact allocations and experiment PID's RSS in [the saved snapshot](learned-graph.json).

| What the saved RAM measurement counts | Bytes |
| --- | ---: |
| Contracts | 941 |
| Numerical node buffers, including result IDs | 129 |
| Ordered edge buffers | 163 |
| Teacher and validation evidence | 1,840 |
| Index, digests, record tuples, dirty set and lock | 1,163 |
| **Total** | **4,236** |

The total sums CPython's measured container and field sizes. It includes bytes-object headers and the full allocation of the resident index. Empty byte singletons contribute zero. The shared opcode table, executable code, configuration, allocator fragmentation, temporary decoded values, router parameters, viewer and separate Inkling process are outside this scope. New runs separately report the shared opcode table's Python size and current process RSS. RSS includes unrelated allocations and must not be added to pathway RAM. Checkpoint sizes exclude filesystem block rounding, lock files, temporary files and the OS page cache. Historical SQLite exports without a contemporaneous RAM reading display an unavailable measurement.

## Durability and recovery

An admission first constructs its packed record in RAM. By default it locks the checkpoint directory across processes, writes and fsyncs a private temporary file, atomically renames it, and fsyncs the directory before acknowledging the update. The store fsyncs the parent when creating checkpoint directories. Resident hits use the RAM index. Cold misses can find checkpoints admitted by other processes. Concurrent first observations of an equivalent graph keep the original provenance. Different operands for an occupied contract are rejected. Each file carries its own length fields and SHA-256 checksum. A healthy restore validates the checksum, digest and graph payload before admitting the record into RAM.

Restoring warms only records that fit the configured budget. Further lookups load addressed checkpoints on demand. Least-recently-used records spill when their retained payloads exceed the threshold. A dirty record must commit before eviction. A record larger than the budget can be executed from its checkpoint and released. The cap applies to digest, record tuple and field allocations. Global index/container capacity, temporary decoding and the OS page cache can add memory above that budget.

A damaged checkpoint remains intact. Other records keep working and the affected request can use Inkling. The Memory use tab identifies affected files. Replace a damaged checkpoint with a known-good backup while the desktop is closed to restore that learned computation. The default factory also imports the earlier user-state SQLite store read-only if it exists. Explicit SQLite paths and the historical experiment override remain available to reproduce archived studies.

## Configuration

Set environment variables in the WSL shell before launching the desktop. The same settings are available as constructor arguments for isolated experiments.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANPM_CHECKPOINT_DIR` | `$XDG_STATE_HOME/anpm/pathways` or `~/.local/state/anpm/pathways` | Permanent checkpoint directory. Choose a local Linux filesystem with advisory locking, atomic rename and fsync support. |
| `ANPM_RAM_BUDGET_BYTES` | `67108864` | Maximum resident record allocation in bytes. Zero keeps all records on disk between accesses. |
| `ANPM_SYNC_POLICY` | `always` | Global admission policy. Allowed values are `always`, `batch` and `manual`. |
| `ANPM_SYNC_BATCH` | `16` | Number of pending batch-policy admissions that triggers a commit of that group. |
| `ANPM_SYNC_RULES` | `{}` | JSON object containing optional `roots` and `operations` maps. Operations use `domain.operation` keys. |

An operation-specific policy wins over a root policy, which wins over the global default. The following configuration retains immediate commits for all operations except percentage change, batches percentage-change admissions, and restores immediate durability specifically for amount lost.

```bash
export ANPM_SYNC_POLICY=always
export ANPM_SYNC_RULES='{"roots":{"percentage_change":"batch"},"operations":{"percentage_change.amount_lost":"always"}}'
export ANPM_SYNC_BATCH=8
bash scripts/launch-path-desktop.sh
```

Pending batch and manual updates persist on explicit `store.flush()`, **Memory → Save pending**, memory-pressure eviction, or orderly process exit. An abrupt process exit or power loss may discard pending updates under these two opt-in policies. An acknowledged `always` admission has completed the file and directory syncs. Filesystem, device firmware and recovery from physical media failure remain the responsibility of the selected storage system.

The desktop and request worker share one RAM store per configuration in one process. Different processes manage their own resident copies and can discover one another's committed records. The published experiment uses an isolated store. Its records appear under the published source, and a new live store starts with its own learning history.

## Check the implementation

```bash
bash scripts/dev.sh run python -m unittest discover -s tests -p test_ram_admissions.py
bash scripts/dev.sh run python -m unittest discover -s tests -p test_moc_memory.py
```

The tests exercise real Linux file locking across processes, immediate exit after admission, normal versus forced exit for pending writes, sync failure and retry, corruption isolation, cold recovery, per-operation policy selection, spill, lookup without disk I/O on a resident hit and the desktop's shared store. Forced termination of a WSL process exercises the application's recovery boundary. It does not simulate physical SSD power failure.
