# Reading the desktop memory figures

The Memory header shows two measurements of the selected source. Open **Memory use** for exact byte counts and a breakdown. **Benchmarks** and **Experiments → Measurements** also show compact sizes. Select a measurement to see its exact value. Binary units use powers of 1,024. Rounded sizes have up to two decimal places. The study files keep the original byte counts.

## Snapshot before the new purchase study

We opened a temporary copy of the 104 archived pathway checkpoints from the previous study in Ubuntu-20.04 WSL. The copy also included the scene files and context links. The teacher adapter was disconnected. [Memory tab](memory.png) · [Study measurements](measurements.png) · [Recorded values](display.json)

| Measurement | Desktop | Exact value | What it counts |
|---|---:|---:|---|
| Packed C++ index | 213.29 KiB | 218,413 B | Complete committed execution snapshot, including earlier versions. Its header is 8 B, its directory 4,160 B and its programs and graph data 214,245 B. |
| Pathway RAM | 237.75 KiB | 243,454 B | Python store in this viewer process, including resident records, cached inputs and bookkeeping. This changes as programs enter and leave RAM. |
| SSD checkpoints | 275.62 KiB | 282,233 B | Size of the 104 top-level pathway files, including their contract and validation fields. |

The packed index is about **218.41 kB** in decimal units. Packed and Python storage represent overlapping data. The desktop temporarily constructs a native snapshot when the committed store changes, reads its size and releases it. Navigation reuses those statistics. The native value is the requested allocation size. The allocator, Python adapter, scene files, teacher archive and Inkling weights have separate costs. The process RSS further down **Memory use** measures the entire viewer process.

## Reproduce

Run in the Linux checkout with the earlier archive in the study cache. The verification script creates an isolated copy, compares the displayed value with a second native measurement and checks the compact and raw forms of an archived experiment result. It captures the two WSLg views and closes its own window.

```bash
cd /home/david/projects/anpm
export PYTHONPATH="$PWD/scripts:$PWD/tests"
D=docs/experiments/2026-12-14-purchase-transfer/display
bash scripts/dev.sh run python "$D/verify.py" "$HOME/.cache/anpm/study/2026-12-14-purchase-relations/personal"
bash scripts/dev.sh run python -m unittest test_index_benchmark_desktop
```

The focused desktop and memory regression run passed 121 tests in 26 modules. [Test log](tests.log)
