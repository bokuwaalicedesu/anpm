"""Regenerate the frozen English container vocabulary from its licensed Princeton release."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tarfile import open as tar_open

URL = "https://wordnetcode.princeton.edu/3.0/WNdb-3.0.tar.gz"
ROOT = "03094503"
ARCHIVE_SHA = "658b1ba191f5f98c2e9bae3e25c186013158f30ef779f191d2a44e5d25046dc8"
NOUN_SHA = "489f145e0f68877c0be5bd0eb4117adaaac52f38f6204eb8d85dbe2158b614cc"


def parse_database(data):
    synsets = {}
    notice = []
    for line in data.decode().splitlines():
        if not line[:8].isdigit():
            if line.startswith(" "):
                notice.append(line[4:].strip())
            continue
        fields = line.partition("|")[0].split()
        end = 4 + int(fields[3], 16)*2
        names = fields[4:end:2]
        pointer_count = int(fields[end])
        children = [fields[i+1] for i in range(end+1, end+1+pointer_count*4, 4) if fields[i]=="~"]
        synsets[fields[0]] = names, children
    if synsets[ROOT][0] != ["container"]:
        raise ValueError("Source synset differs from container.n.01")
    remaining = [ROOT]
    seen, heads = set(), set()
    while remaining:
        key = remaining.pop()
        if key in seen:
            continue
        seen.add(key)
        words, children = synsets[key]
        heads.update(w for w in words if w.isascii() and w.islower() and w.isalpha())
        remaining.extend(children)
    return sorted(heads), len(seen), notice


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--compare-local", type=Path, help="Check an additional local WordNet data.noun")
    args = parser.parse_args()
    if sha256(args.archive.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("The archive differs from the pinned Princeton release")
    with tar_open(args.archive) as archive:
        data = archive.extractfile("dict/data.noun").read()
    if sha256(data).hexdigest() != NOUN_SHA:
        raise ValueError("Unexpected Princeton noun database")
    heads, count, notice = parse_database(data)
    header = [
        f"# Source: {URL}", f"# Archive SHA-256: {ARCHIVE_SHA}",
        f"# Derived from dict/data.noun, starting at container.n.01 ({ROOT}).",
        "# Follow all noun hyponym (~) links recursively, including the root.",
        "# Retain every lowercase, alphabetic, single-word ASCII lemma; sort and deduplicate.",
        f"# {count} synsets, {len(heads)} distinct heads; zero additions or removals by hand.", "#",
    ]
    lines = header + ["# "+line if line else "#" for line in notice] + heads
    output = ("\n".join(lines)+"\n").encode()
    args.output.write_bytes(output)
    summary = dict(archive_sha256=ARCHIVE_SHA, noun_data_sha256=NOUN_SHA, reachable_synsets=count,
                   distinct_heads=len(heads), vocabulary_bytes=len(output), vocabulary_sha256=sha256(output).hexdigest())
    if args.compare_local:
        local = args.compare_local.read_bytes()
        local_heads, local_count, _ = parse_database(local)
        summary["preexisting_local_sha256"] = sha256(local).hexdigest()
        summary["preexisting_local_synsets"] = local_count
        summary["local_vocabulary_identical"] = local_heads == heads
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    main()
