"""Rebuild the six approved external stimuli from pinned SmolTalk training rows."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DATASET = "HuggingFaceTB/smoltalk"
REVISION = "5feaf2fd3ffca7c237fc38d1861bc30365d48ffa"
HUB = "https://huggingface.co"
OUTPUT = Path(__file__).resolve().parents[1] / "benchmarks/external-curriculum/smoltalk-pilot-v1.json"
FROZEN_MANIFEST = "7d5d2830aaa7d713f43d73772ca8a023b313075ea03fff35ea487dcd9da56952"
LIMIT = 256 * 1024
# Prompts only. Each tuple pins source component, source revision, upstream license and selected row indices.
STRATA = {
    "everyday-conversations": (
        "HuggingFaceTB/everyday-conversations-llama3.1-2k",
        "14f543216b9ba42b6b951dc5bd199460d193b162",
        "apache-2.0",
        (0, 1),
    ),
    "metamathqa-50k": ("meta-math/MetaMathQA", "aa4f34d3d2d3231299b5b03d9b3e5a20da45aa18", "mit", (0, 1)),
    "self-oss-instruct": (
        "bigcode/self-oss-instruct-sc2-exec-filter-50k",
        "356bb069eee815daa6e23e9a282eeefe1490ad44",
        "odc-by",
        (0, 2),
    ),
}


def remote(url, pinned_rows=False):
    req = Request(
        url, headers={"Accept": "application/json", "User-Agent": "ANPM-public-corpus-research/1"}
    )
    with urlopen(req, timeout=30) as stream:
        if pinned_rows and stream.headers.get("X-Revision") != REVISION:
            raise ValueError("Dataset viewer did not serve the pinned source revision")
        body = stream.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError("Source response exceeded the acquisition budget")
    return json.loads(body), len(body)


def build():
    sources = []
    examples = []
    row_bytes = 0
    metadata_bytes = 0
    for config, (upstream, upstream_rev, license_id, indices) in STRATA.items():
        path = f"data/{config}/train-00000-of-00001.parquet"
        tree_url = f"{HUB}/api/datasets/{DATASET}/tree/{REVISION}/data/{config}"
        files, size = remote(tree_url)
        metadata_bytes += size
        shard = next(f for f in files if f["path"] == path)
        source = {
            "config": config,
            "split": "train",
            "path": path,
            "url": f"{HUB}/datasets/{DATASET}/resolve/{REVISION}/{path}",
            "sha256": shard["lfs"]["oid"],
            "shard_bytes": shard["size"],
            "downloaded_shard": False,
            "upstream": upstream,
            "license_reported_by_upstream": license_id,
            "upstream_card": f"{HUB}/datasets/{upstream}/blob/{upstream_rev}/README.md",
        }
        sources.append(source)
        params = {
            "dataset": DATASET,
            "config": config,
            "split": "train",
            "revision": REVISION,
            "offset": 0,
            "length": max(indices) + 1,
        }
        row_url = "https://datasets-server.huggingface.co/rows?" + urlencode(params)
        page, size = remote(row_url, pinned_rows=True)
        row_bytes += size
        by_index = {r["row_idx"]: r for r in page["rows"]}
        for i in indices:
            record = by_index[i]
            messages = record["row"]["messages"]
            if record.get("truncated_cells") or messages[0]["role"] != "user":
                raise ValueError(f"Unexpected conversation at {config}/{i}")
            prompt = messages[0]["content"]
            if not isinstance(prompt, str) or not 0 < len(prompt) <= 1600:
                raise ValueError(f"Unexpected prompt at {config}/{i}")
            examples.append(
                {
                    "id": f"{config}-{i:04d}",
                    "source_subset": config,
                    "split": "train",
                    "row_index": i,
                    "turn_index": 0,
                    "prompt": prompt,
                    "messages": [{"role": "user", "content": prompt}],
                    "prompt_sha256": sha256(prompt.encode("utf-8")).hexdigest(),
                }
            )
    return {
        "schema": "anpm.external-stimuli.v1",
        "dataset": DATASET,
        "revision": REVISION,
        "provenance_class": "external instruction-tuning stimuli",
        "teacher": "Inkling 2 Mini",
        "source_card": f"{HUB}/datasets/{DATASET}/blob/{REVISION}/README.md",
        "attributed_training_family": "HuggingFaceTB/SmolLM2-1.7B-Instruct",
        "selection": "Two first-turn user prompts per named training subset. Use the first two rows for everyday and math. For code use the first two self-contained arithmetic tasks in the three-row prefix (indices 0 and 2). Index 1 requires an external pickle file. This is a fixed, stratified convenience sample.",
        "source_assistant_messages_included": False,
        "source_bytes": {"dataset_viewer_rows": row_bytes, "shard_metadata": metadata_bytes},
        "sources": sources,
        "examples": examples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--verify-remote",
        action="store_true",
        help="Fetch the pinned rows again even when the frozen local artifact is intact",
    )
    args = parser.parse_args()
    if args.output.exists():
        if sha256(args.output.read_bytes()).hexdigest() != FROZEN_MANIFEST:
            raise ValueError("The existing manifest differs from the frozen inputs")
        if not args.verify_remote:
            print(args.output, FROZEN_MANIFEST, "verified locally")
            return
    result = json.dumps(build(), ensure_ascii=False, indent=2) + "\n"
    if sha256(result.encode()).hexdigest() != FROZEN_MANIFEST:
        raise ValueError(
            "The pinned metadata or source responses changed; audit before replacing the frozen inputs"
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not args.output.is_file():
        args.output.write_text(result, encoding="utf-8")
    print(args.output, FROZEN_MANIFEST, "verified remotely")


if __name__ == "__main__":
    from moc_training_supervisor import training_cli

    raise SystemExit(training_cli(main, Path(__file__).resolve()))
