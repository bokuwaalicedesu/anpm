# Pinned sources and attribution

This study selects complete Parquet objects from two independently published resources. The sources can stimulate a new teacher, and do not establish what appeared in Inkling’s training data. The raw SmolTalk objects include supplied assistant turns. Acquiring and hashing those bytes for provenance is separate from choosing inputs for later ANPM training. The acquisition utility neither decodes the conversations nor uses any supplied answer as a teacher.

## SmolTalk

The seven components below are from **HuggingFaceTB / SmolTalk**, described in *SmolLM2: When Smol Goes Big — Data-Centric Training of a Small Language Model*, Loubna Ben Allal et al. (2025). The manifest includes every named train shard in each component, excluding the aggregate combination and test shards. This totals 12 raw Parquet files (1,613,897,851 bytes). The published top-level card distinguishes the newly generated Apache-licensed material from the upstream components that carry their own terms. Upstream card revisions below document attribution and license metadata. The byte-level study input is the pinned SmolTalk repackaging. [Pinned SmolTalk card and composition](https://huggingface.co/datasets/HuggingFaceTB/smoltalk/blob/5feaf2fd3ffca7c237fc38d1861bc30365d48ffa/README.md) · [SmolLM2 study](https://arxiv.org/abs/2502.02737)

| Component used | Provider and provenance | License recorded by publisher |
|---|---|---|
| smol-magpie-ultra, smol-constraints, smol-rewrite, smol-summarize | Hugging Face SmolLM team, generated and curated instruction data | [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| self-oss-instruct | BigCode, StarCoder2 self-OSS-instruction dataset, execution-filtered 50k | [Upstream ODC-By card](https://huggingface.co/datasets/bigcode/self-oss-instruct-sc2-exec-filter-50k/blob/356bb069eee815daa6e23e9a282eeefe1490ad44/README.md) |
| metamathqa-50k | MetaMath, questions bootstrapped from GSM8K and MATH training examples | [Upstream MIT card](https://huggingface.co/datasets/meta-math/MetaMathQA/blob/aa4f34d3d2d3231299b5b03d9b3e5a20da45aa18/README.md) |
| everyday-conversations | Hugging Face SmolLM team, multi-turn everyday conversations | [Upstream Apache 2.0 card](https://huggingface.co/datasets/HuggingFaceTB/everyday-conversations-llama3.1-2k/blob/14f543216b9ba42b6b951dc5bd199460d193b162/README.md) |

## FineWeb-Edu

**FineWeb-Edu: the Finest Collection of Educational Content**, Anton Lozhkov, Loubna Ben Allal, Leandro von Werra and Thomas Wolf (2024), Hugging Face, DOI 10.57967/hf/2497. The selection takes the first two entire shards in lexicographic order within the published sample/10BT split. The two files total 4,305,041,546 bytes; this selection covers only part of the ten-billion-token sample. Web documents retain their individual URL and crawl provenance in the raw Parquets. ODC-By 1.0 covers the published database. The publisher also identifies Common Crawl’s terms for underlying web content. [Pinned FineWeb-Edu card](https://huggingface.co/datasets/HuggingFaceFW/fineweb-edu/blob/87f09149ef4734204d70ed1d046ddc9ca3f2b8f9/README.md) · [Open Data Commons Attribution License 1.0](https://opendatacommons.org/licenses/by/1-0/) · [Common Crawl terms](https://commoncrawl.org/terms-of-use)

## Acquisition and integrity

The immutable source manifest records each repository, exact commit, relative path, split, component, license identifier, upstream pointer blob identifier, stored Parquet file length in bytes and upstream Git LFS SHA-256 of the original Parquet file. The total download is 5,918,939,397 bytes (5.51 GiB). The manifest SHA-256 is recorded separately. A new pin request checks the two revision-specific Hub metadata responses for all selected train shards. Reproducing the pin only reads metadata. [Selected files](sources.json) · [Manifest digest](sources.sha256) · [Acquisition utility](../../../scripts/phase3_sources.py)

Run these commands in the Ubuntu WSL checkout.

```bash
bash scripts/dev.sh run python scripts/phase3_sources.py pin
bash scripts/dev.sh run python scripts/phase3_sources.py download --jobs 2
bash scripts/dev.sh run python scripts/phase3_sources.py verify
```

Download uses up to two workers by default, a separate lock per source file and range requests in 48 MiB segments. Interruption leaves a .part next to the final file. A retry starts from its last durable bytes. Only a size- and SHA-verified complete file is published. An already finalized file is verified before reuse. Corrupt partials are retried from byte zero and a changed finalized file causes an error. The study checks both guest disk and WSL backing-volume space, preserving a 2 GiB disk reserve. The existing 10% available-RAM floor covers the Windows host, WSL and applicable cgroups. An interrupted download does not require reading the raw data into RAM. [Local resume, integrity and offline HTTP tests](downloader-tests.log)

## Measured acquisition

All 14 files were downloaded to the WSL ext4 source directory. The downloader verified every completed object against the pinned upstream SHA-256. A separate process then reread all **5,918,939,397 bytes** and compared each digest to both the acquisition receipt and the frozen manifest. [Acquisition log](download.log) · [Independent checksum receipts](source-verification.json)

The PyArrow 20.0.0 footer-only census counted **2,146,546 source rows**. They comprise 691,546 SmolTalk conversations and 1,455,000 FineWeb-Edu documents across the two selected shards. These counts precede prompt selection, byte limits and deduplication. No content values or assistant messages were read to count the rows. [Per-file row counts and schema fields](source-footers.json) · [Footer census](source-footers.py)
