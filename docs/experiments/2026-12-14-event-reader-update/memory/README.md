# Reading the two pathway memory counters

The screenshot shows two ways to hold the same executable pathways. On refresh the desktop reads the running Python store and briefly builds a packed C++ snapshot from the committed checkpoints. It retains the native measurement and releases that snapshot. The counters describe different representations at the time of measurement. Adding them would count the executable bytes twice.

## The 159 pathways before this experiment

| Part of the C++ read-only snapshot | Bytes |
| --- | ---: |
| Fixed header | 8 |
| Sorted directory, 159 entries of 40 bytes each | 6,360 |
| Contiguous executable payload | 394,675 |
| **Single native allocation requested** | **401,043 (391.64 KiB)** |

Each directory entry comprises a 32-byte contract digest, a 4-byte offset into the payload and a 4-byte field encoding the node-stream length and a qualification flag. The executable payload is the actual graph node/edge streams or stored program bytes. The header and directory tell the lookup code which bytes belong to a pathway. This value excludes allocator rounding, the Python wrapper, build scratch space, teacher evidence and unrelated processes. All 159 committed records were represented. [Snapshot construction](../../../../scripts/moc_packed_index.py) · [Native measurement](../../../../src/packed_index.cpp)

| Part of the Python resident store | Bytes |
| --- | ---: |
| Program bytes objects | 398,813 |
| Graph node bytes objects | 1,015 |
| Graph edge bytes objects | 952 |
| Contract digest bytes objects | 10,335 |
| Layout version index | 296 |
| Store containers, record objects, lock and bookkeeping | 23,616 |
| **Accounted Python pathway RAM** | **435,027 (424.83 KiB)** |

The Python counter sums the owned objects that the store's accounting covers, including bytes-object headers. Cached auxiliary operands and pending teaching metadata also count when present. Neither contributed to this reading from the reopened store. With the same 159 records resident and committed, Python used 33,984 additional accounted bytes (33.19 KiB). Roughly 6 KiB of that difference came from storing executable byte sequences as Python objects. The remaining difference came from representing digests, records and lookup structures. The number of visible dendrites is a separate inventory. Its SSD link files and the 3D viewer's display objects are outside these totals. The complete Python process can use more memory than either counter. [Live counter](../../../../scripts/moc_ram.py) · [Desktop refresh](../../../../scripts/moc_memory_desktop.py) · [Measured breakdown](before.json)

When training keeps pending records in RAM, or the resident budget evicts cold records, the populations contributing to the two counters can differ. Compare both record counts before interpreting the difference. The original counts here match.

## Reproduction

Run from the Ubuntu checkout with an unused output path. The reader enumerates the checkpoints in a fresh process. It verifies the two sums and checks that the committed files kept their digests throughout measurement.

```sh
PYTHONPATH="$PWD/scripts" unshare -Urn bash scripts/dev.sh run python \
  docs/experiments/2026-12-14-event-reader-update/memory/measure.py \
  "$HOME/.local/state/anpm/pathways" /tmp/anpm-pathway-counters.json
```

## After the four fallback lessons

The published update retained every original record and added four immutable wording extensions. The packed allocation rose from 401,043 B to 401,545 B (391.64 to 392.13 KiB). Four directory entries cost 160 B. Their executable payload added 342 B. The resident Python store rose from 435,027 B to 436,177 B (424.83 to 425.95 KiB). Its 1,150 B increase came from program bytes objects (474 B), four digest objects (260 B) and bookkeeping (416 B). Both measurements were repeated on the reopened personal ANPM after promotion. [Frozen candidate](after.json) · [Promoted store](published.json)
