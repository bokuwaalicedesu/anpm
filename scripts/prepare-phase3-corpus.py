"""Build sharded, prompt-only training stimuli in WSL. Each completed source shard is resumable."""

import argparse
from collections import Counter
from contextlib import ExitStack
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from time import perf_counter, sleep

from moc_stimulus_corpus import from_document, identity, instruction, split_for

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path.home() / ".local/share/anpm/corpora/phase3-v1"
STUDY = ROOT / "docs/experiments/2026-12-13-phase3-corpus"
SPLITS = ("train", "validation", "test")


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic_json(file, value):
    temp = file.with_suffix(".tmp")
    with temp.open("w") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, file)


def outputs(stack, folder, index):
    names, writers = {}, {}
    for split in SPLITS:
        name = f"{split}/{index:03d}.jsonl.gz"
        names[split] = name
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        handle = stack.enter_context(path.with_suffix(".partial").open("wb"))
        writers[split] = stack.enter_context(
            gzip.GzipFile(filename="", fileobj=handle, mode="wb", compresslevel=1, mtime=0)
        )
    return names, writers


def source_file(entry, root, wait_seconds):
    dataset, name = entry["dataset"], entry["path"]
    base = (root / "raw" / dataset).resolve()
    path = (base / name).resolve()
    if dataset not in ("smoltalk", "fineweb-edu") or base not in path.parents:
        raise ValueError("Unexpected source path")
    until = perf_counter() + wait_seconds
    while not path.is_file() and perf_counter() < until:
        sleep(2)
    if path.stat().st_size != entry["bytes"] or fingerprint(path) != entry["sha256"]:
        raise ValueError("Source file differs from pinned hash: " + name)
    return path


def process(db, folder, idx, entry, path, excluded):
    import pyarrow.parquet as pq

    kind = entry["dataset"]
    column = "messages" if kind == "smoltalk" else "text"
    classify = instruction if kind == "smoltalk" else from_document
    counts, rejects = Counter(), Counter()
    reader = pq.ParquetFile(path)
    cursor = db.cursor()
    row = 0
    with db:
        with ExitStack() as stack:
            names, writers = outputs(stack, folder, idx)
            for batch in reader.iter_batches(batch_size=128, columns=[column], use_threads=False):
                for value in batch.column(0).to_pylist():
                    idx_in_file = row
                    row += 1
                    normalized, error = classify(value)
                    if error:
                        rejects[error] += 1
                        continue
                    group, prompt = normalized
                    key = identity(group)
                    if key in excluded:
                        rejects["earlier_public_curriculum_stimulus"] += 1
                        continue
                    if not cursor.execute("insert or ignore into seen values (?)", (key,)).rowcount:
                        rejects["duplicate_normalized_input"] += 1
                        continue
                    split = split_for(key)
                    record = {
                        "id": key.hex(),
                        "source": entry["component"],
                        "row": idx_in_file,
                        "prompt": prompt,
                    }
                    writers[split].write(
                        (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
                    )
                    counts[split] += 1
        if row != reader.metadata.num_rows or sum(counts.values()) + sum(rejects.values()) != row:
            raise RuntimeError("Incomplete source accounting")
        shards = {}
        for split, name in names.items():
            final = folder / name
            tmp = final.with_suffix(".partial")
            with tmp.open("rb") as handle:
                os.fsync(handle.fileno())
            os.replace(tmp, final)
            shards[split] = {
                "path": name,
                "bytes": final.stat().st_size,
                "sha256": fingerprint(final),
                "rows": counts[split],
            }
            directory = os.open(final.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        report = {
            "source": entry,
            "source_rows": row,
            "splits": dict(counts),
            "excluded": dict(rejects),
            "shards": shards,
        }
        db.execute("insert into completed values (?,?)", (idx, json.dumps(report)))
    return report


def build(args):
    import pyarrow

    folder = args.root / "prepared"
    folder.mkdir(exist_ok=True, parents=True)
    manifest = json.loads(args.manifest.read_bytes())
    code = Path(__file__).with_name("moc_stimulus_corpus.py")
    prior = ROOT / "benchmarks/external-curriculum/smoltalk-pilot-v1.json"
    used = json.loads(prior.read_bytes())["examples"]
    excluded = {
        identity(next(m["content"] for m in event["messages"] if m["role"] == "user")) for event in used
    }
    recipe = {
        "excluded_previous_pilot_sha256": fingerprint(prior),
        "source_manifest_sha256": fingerprint(args.manifest),
        "normalizer_sha256": fingerprint(code),
        "builder_sha256": fingerprint(Path(__file__)),
        "pyarrow": pyarrow.__version__,
        "split": "SHA-256 of normalized user input or document passage, 980/10/10 buckets per 1000",
    }
    with (folder / "build.lock").open("a") as lock, sqlite3.connect(folder / "build-state.sqlite") as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db.executescript(
            "CREATE TABLE IF NOT EXISTS seen (id BLOB PRIMARY KEY) WITHOUT ROWID;"
            "CREATE TABLE IF NOT EXISTS completed (n INTEGER PRIMARY KEY, report TEXT NOT NULL);"
        )
        db.execute("pragma cache_size=-12288")
        pinned = folder / "recipe.json"
        if pinned.exists() and json.loads(pinned.read_bytes()) != recipe:
            raise ValueError("Different build recipe; use a separate versioned output directory")
        if not pinned.exists():
            if db.execute("select count(*) from completed").fetchone()[0]:
                raise ValueError("Missing recipe in existing build")
            atomic_json(pinned, recipe)
        records = []
        # Prefer the original user question when an educational passage duplicates it.
        ordered = sorted(enumerate(manifest["files"]), key=lambda pair: pair[1]["dataset"] != "smoltalk")
        for idx, entry in ordered:
            prev = db.execute("select report from completed where n=?", (idx,)).fetchone()
            if prev:
                info = json.loads(prev[0])
                for out in info["shards"].values():
                    file = folder / out["path"]
                    if file.stat().st_size != out["bytes"] or fingerprint(file) != out["sha256"]:
                        raise ValueError("A completed shard changed: " + str(file))
            else:
                start = perf_counter()
                path = source_file(entry, args.root, args.wait_for_sources)
                info = process(db, folder, idx, entry, path, excluded)
                print(idx, entry["component"], info["splits"], round(perf_counter() - start, 1), flush=True)
            records.append(info)
        splits = {s: sum(i["splits"].get(s, 0) for i in records) for s in SPLITS}
        summary = {
            "schema": "anpm.phase3.stimuli.v1",
            "recipe": recipe,
            "sources": records,
            "splits": splits,
            "source_rows": sum(i["source_rows"] for i in records),
            "prepared_bytes": sum(o["bytes"] for i in records for o in i["shards"].values()),
            "teacher_calls_in_preparation": 0,
            "admitted_graphs_in_preparation": 0,
        }
        atomic_json(folder / "manifest.json", summary)
        print("ready", splits, summary["prepared_bytes"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wait-for-sources", type=int, default=0, help="Wait this many seconds for each validated raw file"
    )
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--manifest", type=Path, default=STUDY / "sources.json")
    from moc_training_supervisor import training_cli
    import sys

    sys.exit(training_cli(lambda: build(parser.parse_args()) or 0, __file__))
