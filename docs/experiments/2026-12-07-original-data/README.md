# Can we train ANPM on Inkling’s original stream?

**Release audit, December 7, 2026.** We found zero individually verified original pretraining records and zero ordered shards in the model publisher’s public release. The frozen local model is available for teaching from new examples. Replaying its original training stream requires additional source data. We made zero original-corpus training calls. [Source audit with revision, file inventory, timestamps and response hashes](provenance.json)

The model-specific card describes public, third-party, internal and synthetic sources together with cleaning and filtering. The linked data documentation describes company-wide practices. The release article explains pretraining, subsequent training and expert pruning. These descriptions provide no record-level identifiers, per-stage sample order or post-curation shard hashes. [Model card](https://thinkingmachines.ai/model-card/inkling-2-mini/) · [Training data documentation](https://thinkingmachines.ai/training-data-documentation/) · [Release article](https://thinkingmachines.ai/news/inkling-2-mini/)

The 15 artifacts in the pinned publisher repository include the model weights, tokenizer, processing configuration and an evaluation YAML. The public dataset API returned an empty list for this publisher, with no additional result page. A file listed in an evaluation, a release demonstration or a similarly named third-party dataset alone cannot establish original training membership. This audit covers public sources identifiable from the release. [Pinned release files](https://huggingface.co/thinkingmachines/Inkling-2-Mini/tree/fcd43a4241eb71e9f56f5f4d4bb125438cc613d9) · [Publisher dataset index](https://huggingface.co/api/datasets?author=thinkingmachines&limit=100)

## What the weights establish

A frozen checkpoint fixes the model parameters for inference. Those parameters do not encode an accessible ledger of the original examples or their order. For example, permuting examples within a batch preserves its averaged gradient in exact arithmetic. More than one input stream can therefore lead to the same parameter update. Even with the original token stream, querying a final quantized checkpoint would measure its current predictions. The original gradients, intermediate checkpoints and evolving teacher behavior are different research objects. ANPM currently qualifies specific computations against explicit evidence; arbitrary pretraining passages will require an applicable objective and validator.

## Prepare an authenticated future release

The WSL verifier accepts a small ordered-source manifest and streams the original local shards in 1 MiB chunks. It verifies the manifest against an independently obtained digest and verifies each shard’s byte length and SHA-256 in the supplied order. It writes an inventory to a new file once all checks pass. Preserve a publisher source record for membership, the exact tokenizer/preprocessing revision, modality attachments, training stage and ordering or sampling recipe as applicable. A byte-integrity match alone establishes identity with the referenced manifest. A publisher-authenticated subset can be labeled and used as a subset. The release audit contains no candidate shard to ingest today.

The manifest schema is `anpm.ordered-source.v1`. Required fields are `model` (the publisher model ID), `stage`, `source_reference`, `selection_and_order`, `encoding`, and an ordered `shards` array. Each shard specifies a relative `file`, `bytes`, and lowercase `sha256`. The verifier leaves original shard files in place. A synthetic two-shard regression verifies ordering, digest mismatch and byte corruption independently of any real corpus claim.

```bash
bash scripts/dev.sh run python scripts/prepare-inkling-source.py \
    /path/to/source-manifest.json --manifest-sha256 "$SOURCE_MANIFEST_SHA256" \
    --output /path/to/new-inventory.json
```

## Physical RAM stop and recovery

At or below **10% available physical RAM** in any applicable scope, a dedicated supervised training command stops. The supervisor samples before launching the child and about every 0.5 seconds while it runs. A missing or invalid counter also stops acquisition. Windows interop supplies physical host availability to WSL through a small persistent counter reader. Linux uses `MemAvailable / MemTotal`. The cgroup check also considers the unused portion of each finite enclosing memory cap and conservatively counts charged cache as used. Swap and GPU VRAM do not contribute to this fraction. A short excursion between samples can escape observation. In the supervised smoke run the lowest measured headroom was 19.881% on Windows and 83.170% in WSL. [Sampled preflight](preflight.json)

Both the manifest teaching CLI and the shard verifier apply the supervisor automatically. For other standalone experiments, launch the driver under the same supervisor. It terminates its own acquisition process group on a breach. The shared Inkling server and unrelated applications have independent lifetimes. A request already submitted to that server may need to finish or observe the client disconnect. A fresh process can resume the existing journal when the reserve is available. Uncommitted requests may require a fresh teacher call. A completed durable teacher receipt can resume validation without another model request. Library users get admission-boundary checks and a latching monitor through `CurriculumTrainer`. To interrupt long blocking work as well, use a supervised process.

```bash
bash scripts/dev.sh run python scripts/with-training-ram.py \
    --report /tmp/anpm-memory-observation.json -- python scripts/train-anpm.py benchmarks/curriculum/money-v1.json
bash scripts/dev.sh run python -m unittest discover -s tests -p test_training_reserve.py
```

The controlled stop test injected a 10% host reading while an actual child process was working on its compiler step. The supervisor stopped the process with exit 75. A new trainer reopened the same journal, reused the single saved simulated answer and completed its second qualification attempt. This test did not create memory pressure or call Inkling. [Controlled stop and recovered receipt](recovery-test.json)
