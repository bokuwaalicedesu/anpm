# What did moving teacher receipts out of RAM save?

The 12 saved pathways occupied **10,188 B** in the hydrated checkpoint index and **4,195 B** in the compact index. The measured saving was **5,993 B (58.8%)**. All 12 already used a full 32-byte SHA-256 digest as their key. The compact index reuses that digest as the contract ID and retains the instructions, operands and a numerical qualification flag. The durable files still contain the full contract and teacher receipt, available by ID.

## Where the bytes went

| Retained index component | Before | After |
|---|---:|---:|
| Canonical contract JSON, Python bytes objects | 2,289 B | 0 B |
| Teacher evidence, Python bytes objects | 3,608 B | 0 B |
| Contract IDs including Python bytes objects | 780 B | 780 B |
| Opcodes, graph headers and operands including Python bytes objects | 935 B | 935 B |
| Entry tuples, ordered index, dirty set and lock | 2,576 B | 2,480 B |
| **Total** | **10,188 B** | **4,195 B** |

The baseline meter grouped the 780 B of IDs under bookkeeping. The table separates them for both versions. The 12 IDs contain 384 payload bytes. In the old index, the contract text occupied 1,893 payload bytes and stored evidence occupied 3,212 payload bytes. The larger figures above include their Python object headers. The smaller entry tuples save the remaining 96 B.

The table below allocates a key, tuple and its owned fields to each pathway. A further 1,616 B in each version is shared by the index, dirty set and lock. The oven's 9 B of packed instructions and its unchanged 355 B checkpoint describe different boundaries from its 212 B in-memory entry.

| Pathway | Before | After | Saved |
|---|---:|---:|---:|
| Retail subtotal | 573 | 216 | 357 |
| Oven dual scale | 572 | 212 | 360 |
| Museum tabbed page | 575 | 212 | 363 |
| Radio signed difference | 584 | 220 | 364 |
| Tomorrow's weekday ticket | 583 | 217 | 366 |
| Worked Celsius conversion | 585 | 213 | 372 |
| Worked Fahrenheit conversion | 600 | 213 | 387 |
| Flat fee | 685 | 210 | 475 |
| Discount | 705 | 217 | 488 |
| Percentage amount lost | 948 | 214 | 734 |
| Percentage increase | 958 | 217 | 741 |
| Percentage remaining | 1,204 | 218 | 986 |

## What happens on a request?

On a fresh load both versions opened 12 pathway files to recover and validate the records. The compact loader reads evidence during validation, retains its numerical qualification flag, and releases the temporary evidence. After loading, neither version opened a pathway file for the 12 graph lookups. Explicitly reading all 12 complete receipts opened 12 files in the compact version and zero in the hydrated version. The compact index measured 4,195 B again after inspection. A warmed request through the desktop's native percentage evaluator crossed one dendrite with 20 litres, returned 20 litres and 220 litres, and opened zero pathway files. These are application-level opens of `.apm` files. Linux can serve a read from its page cache. No physical-device latency or system-wide free RAM was inferred.

Opening the Memory page uses a different boundary from reading all receipts. The old listing decoded twelve receipts and returned all twelve in its projection. The revised listing opened twelve files for their contract prefixes, performed zero full checkpoint reads, decoded zero receipts, and returned twelve records with empty provenance. Selecting a receipt can still retrieve its full contents.

Every full lookup by contract and full lookup by digest recovered the same provenance, operation list and graph as enumeration. A new store instance recovered identical full records. A copy of the oven checkpoint with one checksum byte changed was rejected on recovery. The original 12 pathway file digests and the seven active certificate/manifest file digests were preserved. The 12 pathway files still total 5,968 B.

## Measurement and reproduction

We froze the 12 personal pathway files, six active certificates and active-set manifest before changing the store. Each implementation ran in a fresh Python process against its own copy. The primary measure uses the store's CPython `sys.getsizeof` index accounting. As an independent check we warmed the constructor, started `tracemalloc`, created one store and collected garbage, then measured the allocations released when that store's only reference was dropped. That wider boundary includes the store object and per-instance configuration. It showed the same 5,993 B difference. The desktop's decoded projection, temporary objects while reading a receipt, C++ execution plans, Linux page cache and whole-process RSS fall outside the index measurement.

Run the following in the WSL checkout with the native arena available. The reverse patch reconstructs the previous implementation in a temporary directory. The archived data lets this measurement run even after the personal store grows.

```bash
study=docs/experiments/2026-12-12-cold-evidence
work=$(mktemp -d)
mkdir -p "$work/before" "$work/frozen"
cp scripts/moc_ram.py "$work/before/"
patch -R "$work/before/moc_ram.py" < "$study/store.patch"
python3 -m zipfile -e "$study/pathways.zip" "$work/frozen"
bash scripts/dev.sh run python "$study/measure.py" \
  --store "$work/frozen" --before "$work/before" --output "$work/results.json"
```

[Raw measurements and file digests](results.json) · [Measurement code](measure.py) · [Frozen checkpoint corpus](pathways.zip) · [Baseline reconstruction](store.patch)
