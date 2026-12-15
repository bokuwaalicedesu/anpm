# Phase 3 · Prepare a public corpus for future Inkling teaching

The verified corpus contains **2,031,525 training prompts**, **20,738 validation prompts** and **20,787 test prompts**. A first round-robin batch of 32 training prompts is available in WSL. Building, auditing and exporting the corpus made **zero teacher calls** and admitted **zero ANPM graphs**. These are ready inputs for an experiment on behavioral transfer. A statement about how much Inkling behavior ANPM reproduces requires teacher answers, validated pathways and fresh tests. [Prepared manifest](prepared-manifest.json) · [Independent audit](integrity.json) · [First batch receipt](ready-batch.json)

## Sources and measured output

We verified the byte length and SHA-256 of all 12 train shards in seven SmolTalk components and the first two entire FineWeb-Edu sample/10BT shards. The **5,918,939,397 source bytes** contain 691,546 conversations and 1,455,000 web documents. Source revisions, filenames, hashes, original authors and component-specific license terms are archived. The sources were chosen to stimulate a frozen teacher across instruction following, mathematics, coding, rewriting, summarization, dialogue and explanations. There is no original Inkling training manifest here. [Attribution and licensing](SOURCES.md) · [Row counts from Parquet footers](source-footers.json) · [Independent raw checksums](source-verification.json)

| Input component | Source rows | Prepared across all partitions | Eligible training prompts |
|---|---:|---:|---:|
| FineWeb-Edu | 1,455,000 | 1,445,597 | 1,416,541 |
| Smol-Magpie-Ultra | 409,537 | 396,214 | 388,221 |
| Smol Summarize | 96,356 | 68,563 | 67,234 |
| Smol Rewrite | 53,342 | 48,133 | 47,231 |
| Self-OSS-Instruct | 48,127 | 48,110 | 47,167 |
| MetaMathQA | 47,500 | 34,518 | 33,852 |
| Smol Constraints | 34,424 | 31,912 | 31,276 |
| Everyday Conversations | 2,260 | 3 | 3 |
| **Total** | **2,146,546** | **2,073,050** | **2,031,525** |

The prepared gzip JSONL files occupy **1,319,743,492 bytes** across 42 shards. Source selection and filtering excluded 73,496 rows: 46,846 duplicate normalized inputs, 24,776 oversized instructions, 1,478 matches to previously used pilot inputs, 332 document prefixes with no suitable boundary, and 64 short passages. For Everyday Conversations the first-user-turn rule and the earlier-pilot exclusion removed 1,474 previously observed inputs and 783 duplicates. Only three prompts remain from that component. Raw volume overstates the range of dialogue this construction covers. [Per-source counts and exclusions](prepared-manifest.json)

## How a source becomes a stimulus

- **SmolTalk.** The builder extracts the first user message after any opening system messages. Source system text is embedded as quoted task context inside a user stimulus. The builder omits subsequent turns and supplied answers. Inputs over 2,500 UTF-8 bytes are dropped. The raw donor file remains intact for verification.
- **FineWeb-Edu.** The builder extracts one leading passage per document, capped at 1,850 UTF-8 bytes. When truncating it chooses the last matching punctuation or paragraph boundary within the prefix. It drops short passages and oversized prefixes without a usable boundary. One of four fixed prompts asks for a summary, an illustrated concept, an evidence-backed relationship or a passage-grounded question and answer. The four wrappers are selected deterministically. A source row supplies one prompt.
- **Partitioning.** The group key is the SHA-256 of the user’s original first-turn text or the source passage, after NFKC Unicode normalization, case folding and whitespace normalization. Prompt wrappers and source system context do not affect group identity. Exact group hashes are deduplicated across all source components and excluded if used in the earlier public curriculum pilot. A deterministic 1,000-bucket assignment targets 98% train, 1% validation and 1% test. Each row retains its component, source row index, group ID and prompt. [Normalization and partition rules](../../../scripts/moc_stimulus_corpus.py) · [Builder](../../../scripts/prepare-phase3-corpus.py)

The integrity audit opened every prepared shard in a separate process and verified its length, digest and row count. It scanned all **2,073,050 records** for the exact field set, correct partition, source pointer, positive bounded length and globally unique ID. **Zero duplicate IDs** occurred. The largest prompt was exactly **2,500 bytes**. For **80 records** selected from the shards, the auditor reopened the raw source, reapplied the normalizer, and matched both the prompt and its group ID. The exported 32-record batch contains only user messages. This audit detects exact normalized overlap and schema leakage. Paraphrases, shared background facts, duplicated passages with different prefixes or answers that an author included inside a user message can still cross the partitions. No semantic decontamination or evaluation against Inkling’s unknown original data was performed. [Audit receipt](integrity.json) · [Source-row reconstruction and scan](../../../scripts/audit-phase3-corpus.py)

## Runtime and reproduction

All work ran in Ubuntu WSL2. The builder streams at most 128 Parquet rows per batch and writes compressed outputs per source. Its on-disk SQLite uniqueness index and completion records support restart; SQLite here is a build tool for preparing examples. The resident ANPM and its checkpoint format are independent. Completed partitions and recipes are checked on restart. The RAM supervisor samples Linux, the Windows host and applicable cgroups, stopping a worker at or below 10% available physical RAM. In this run the lowest host sample was **10.322%** during preparation and **12.017%** during the integrity audit. The lowest Linux samples were 79.794% and 81.417%. Neither run triggered the stop. [Build RAM samples](build-ram.json) · [Audit RAM samples](audit-ram.json) · [Build and resume fixture tests](fixture-tests.log)

From the WSL project root, the following reproduces acquisition and the recipe with Python 3.12.16 and PyArrow 20.0.0. The three acquisition commands verify or resume existing inputs. The archived audit uses a fresh output path because its receipts are write-once. The sample export defaults to the training partition and interleaves available components. Do not feed validation or test exports into teaching.

```bash
D=docs/experiments/2026-12-13-phase3-corpus
CHECK=$(mktemp -d)
export PYTHONPATH="$PWD/scripts"
bash scripts/dev.sh run python scripts/phase3_sources.py pin
bash scripts/dev.sh run python scripts/phase3_sources.py download --jobs 3
bash scripts/dev.sh run python scripts/phase3_sources.py verify
~/.local/bin/uv run --no-project --python 3.12.16 --with pyarrow==20.0.0 python scripts/with-training-ram.py --report "$CHECK/build-ram.json" -- python scripts/prepare-phase3-corpus.py
~/.local/bin/uv run --no-project --python 3.12.16 --with pyarrow==20.0.0 python scripts/with-training-ram.py --report "$CHECK/audit-ram.json" -- python scripts/audit-phase3-corpus.py --output "$CHECK/integrity.json"
bash scripts/dev.sh run python scripts/export-phase3-batch.py --split train --offset 0 --size 32 --output "$CHECK/train-32.json"
sha256sum "$CHECK/train-32.json"
```

The verified corpus directory is `~/.local/share/anpm/corpora/phase3-v1/prepared/`. The existing local batch is `~/.local/share/anpm/corpora/phase3-v1/batches/training-00001.json`. Its SHA-256 is `fe62368fe7f9c838d817f3f05f6da230be727a4f8a7b8f337fdd31f188f18ffe`. [First batch provenance](ready-batch.json) · [Exporter](../../../scripts/export-phase3-batch.py)
