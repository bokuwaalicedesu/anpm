"""Read a held-apart corpus partition and export a bounded batch. This program never calls a teacher."""

import argparse
from collections import defaultdict, deque
import gzip
import json
from pathlib import Path


def component_rows(folder, shards):
    for name in shards:
        with gzip.open(folder / name, "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                yield dict(
                    id=row["id"],
                    source_component=row["source"],
                    shard=name,
                    source_row=row["row"],
                    prompt=row["prompt"],
                    messages=[{"role": "user", "content": row["prompt"]}],
                )


def read_stimuli(folder, split="train"):
    if split not in ("train", "validation", "test"):
        raise ValueError("Choose an existing corpus split")
    meta = json.loads((folder / "manifest.json").read_bytes())
    grouped = defaultdict(list)
    for info in meta["sources"]:
        grouped[info["source"]["component"]].append(info["shards"][split]["path"])
    streams = deque(component_rows(folder, grouped[key]) for key in sorted(grouped))
    while streams:
        stream = streams.popleft()
        row = next(stream, None)
        if row is not None:
            streams.append(stream)
            yield row


if __name__ == "__main__":
    from itertools import islice

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepared", type=Path, default=Path.home() / ".local/share/anpm/corpora/phase3-v1/prepared"
    )
    parser.add_argument("--split", choices=("train", "validation", "test"), default="train")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--size", type=int, default=32)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.size <= 4096 or args.offset < 0:
        parser.error("Size must be 1–4,096 and offset must be nonnegative")
    rows = list(islice(read_stimuli(args.prepared, args.split), args.offset, args.offset + args.size))
    if not rows:
        parser.error("No records at this offset")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as out:
        json.dump(
            dict(
                schema="anpm.external-stimuli.v1",
                split=args.split,
                eligible_for_training=args.split == "train",
                teacher="Inkling 2 Mini",
                offset=args.offset,
                examples=rows,
            ),
            out,
            ensure_ascii=False,
        )
        out.write("\n")
    print(len(rows), args.split, "records exported; zero teacher calls")
