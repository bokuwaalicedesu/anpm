"""Independently inspect every prepared file and replay representative source rows in WSL."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from moc_stimulus_corpus import MAX_BYTES, from_document, identity, instruction, split_for
from moc_training_supervisor import training_cli


def trace_examples(raw, source, examples):
    import pyarrow.parquet as pq

    is_chat = source["dataset"] == "smoltalk"
    col = "messages" if is_chat else "text"
    parquet = pq.ParquetFile(raw / source["dataset"] / source["path"])
    cursor = 0
    for i in range(parquet.num_row_groups):
        end = cursor + parquet.metadata.row_group(i).num_rows
        selected = {k: v for k, v in examples.items() if cursor <= k < end}
        if selected:
            offset = cursor
            for batch in parquet.iter_batches(
                row_groups=[i], batch_size=128, columns=[col], use_threads=False
            ):
                for k, row in selected.items():
                    if offset <= k < offset + batch.num_rows:
                        value = batch.column(0)[k - offset].as_py()
                        (group, text), err = instruction(value) if is_chat else from_document(value)
                        if err or text != row["prompt"] or identity(group).hex() != row["id"]:
                            raise ValueError("Failed to reconstruct normalized source row")
                offset += batch.num_rows
        cursor = end
    return len(examples)


def audit():
    opts = argparse.ArgumentParser(description=__doc__)
    opts.add_argument("--root", type=Path, default=Path.home() / ".local/share/anpm/corpora/phase3-v1")
    opts.add_argument("--output", type=Path, required=True)
    args = opts.parse_args()
    folder = args.root / "prepared"
    manifest = folder / "manifest.json"
    meta = json.loads(manifest.read_bytes())
    counts = Counter()
    source_rows = 0
    high = 0
    replayed = 0
    with (
        tempfile.TemporaryDirectory(dir=args.root) as directory,
        sqlite3.connect(Path(directory) / "ids.db") as db,
    ):
        db.execute("create table ids (id blob primary key) without rowid")
        db.execute("pragma cache_size=-12288")
        for info in meta["sources"]:
            chosen = {}
            for split, part in info["shards"].items():
                file = folder / part["path"]
                with file.open("rb") as direct:
                    if fingerprint(direct) != part["sha256"] or file.stat().st_size != part["bytes"]:
                        raise ValueError("Incorrect prepared file fingerprint")
                n = 0
                last = -1
                with gzip.open(file, "rt", encoding="utf-8") as stream, db:
                    for line in stream:
                        row = json.loads(line)
                        key = bytes.fromhex(row["id"])
                        size = len(row["prompt"].encode())
                        if (
                            set(row) != {"id", "source", "row", "prompt"}
                            or len(key) != 32
                            or not 0 < size <= MAX_BYTES
                            or split_for(key) != split
                            or row["source"] != info["source"]["component"]
                            or not last < row["row"] < info["source_rows"]
                        ):
                            raise ValueError("Invalid prepared input, assignment or provenance")
                        db.execute("insert into ids values (?)", (key,))
                        if n == 0 or n == part["rows"] // 2:
                            chosen[row["row"]] = row
                        last = row["row"]
                        high = max(size, high)
                        n += 1
                if n != part["rows"]:
                    raise ValueError("Prepared row count mismatch")
                counts[split] += n
            replayed += trace_examples(args.root / "raw", info["source"], chosen)
            source_rows += info["source_rows"]
    if dict(counts) != meta["splits"] or source_rows != meta["source_rows"]:
        raise ValueError("Manifest totals differ")
    summary = dict(
        status="verified",
        manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        records_checked=sum(counts.values()),
        splits=dict(counts),
        duplicate_ids=0,
        maximum_prompt_bytes=high,
        prepared_shards_checked=sum(len(s["shards"]) for s in meta["sources"]),
        prompts_reconstructed_from_original_source_rows=replayed,
        source_rows=source_rows,
        teacher_calls=0,
    )
    with args.output.open("x") as out:
        json.dump(summary, out, indent=2)
        out.write("\n")
    print(summary, flush=True)
    return 0


def fingerprint(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    import sys

    sys.exit(training_cli(audit, __file__))
