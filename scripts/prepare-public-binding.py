"""Freeze two stratified, independently scored public training samples for the binding study."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "benchmarks/public-binding/train-v1.json"
SOURCES = {
    "gsm8k": ("openai/grade-school-math", "3101c7d5072418e28b9008a6636bde82a006892c",
              "grade_school_math/data/train.jsonl", 7473, "MIT"),
    "aqua": ("google-deepmind/AQuA", "26b64ed1f22208c6742f47df547dfd65088ec30d",
             "train.json", 25000, "Apache-2.0"),
}
PREFIXES = {
    "gsm8k": "17f347dc51477c50d4efb83959dbb7c56297aba886e5544ee2aaed3024813465",
    "aqua": "51fd8294238b2f4d194ebbad7b776745aa4b211242f2391e79ce7fe752eca367",
}
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
RATE = re.compile(r"\d\s*(?:%|percent\b|per cent\b)", re.I)
UNIT = re.compile(r"\$\s*\d|\d[\d,.]*[- ]*(?:dollars?|litres?|liters?|kg|kilograms?|metres?|meters?|people|persons|tickets?|bags?|bottles?|books?|boxes)\b", re.I)
# Target distinct vocabulary families. These bins are for balanced acquisition only.
BINS = {
    "price language": r"\bdiscount\w*|\bon sale\b|\bmarked down\b",
    "quantity reduction": r"\bat a loss\b|\blost\b|\bleak\w*\b|\bgave away\b|\bdonat\w*",
    "addition language": r"\bincreas\w*|\braise\b|\btip(?:s|ped)?\b|\bprofit\b",
    "change amount question": r"how much[^?]{0,28}\b(?:save|taken out|donate|was lost)\b|how much less\b",
}
# Prefer acquisition questions with one requested result and no second operation encoded in words.
MULTI = re.compile(r"\b(?:twice|triple|double|half|quarter|dozen|two|three|four|five|eight|split|each month|each year|per person|after the increase|before the increase|per annum)\b", re.I)


def hexdigest(data):
    return hashlib.sha256(data).hexdigest()


def scalar(source, row):
    if source == "gsm8k":
        field = row["answer"].rsplit("#### ", 1)[-1].strip()
    else:
        choice = row["correct"].strip().upper()
        if choice not in {"A", "B", "C", "D", "E"}:
            return None
        field = row["options"][ord(choice) - ord("A")].strip()
        prefix = re.compile(r"^(?:" + choice + r"\)\s*)+", re.I)
        if not prefix.match(field):
            return None
        field = prefix.sub("", field).strip()
    match = re.fullmatch(r"\$?\s*([0-9]+(?:,[0-9]{3})*(?:\.\d+)?)\s*(?:dollars?)?", field, re.I)
    return match[1].replace(",", "") if match else None


def load_source(source, local):
    owner, revision, file, count, license_id = SOURCES[source]
    url = f"https://raw.githubusercontent.com/{owner}/{revision}/{file}"
    handle = (local / (source + ".jsonl")).open("rb") if local else urlopen(
        Request(url, headers={"Range":"bytes=0-19999999"}), timeout=30)
    candidates = {k: [] for k in BINS}
    digest = hashlib.sha256()
    scanned = size = 0
    with handle:
        for index in range(count):
            line = handle.readline(16385)
            if not line:
                break
            if len(line) > 16384 or not line.endswith(b"\n"):
                raise ValueError(f"Unexpected source row boundary in {source}")
            digest.update(line)
            scanned += 1
            size += len(line)
            row = json.loads(line)
            q = row["question"]
            if (len(q) > 240 or q.count("?") != 1 or len(NUMBER.findall(q)) != 2 or
                    len(RATE.findall(q)) != 1 or not UNIT.search(q) or MULTI.search(q) or
                    (source == "gsm8k" and index == 152) or
                    re.search(r"subscription|subscribe|newspaper|magazine", q, re.I)):
                continue
            bins = [key for key, regex in BINS.items() if re.search(regex, q, re.I)]
            if not bins:
                continue
            reference = scalar(source, row)
            if reference is None:
                continue
            for key in bins:
                candidates[key].append((len(q), index, q, reference, hexdigest(line)))
    if digest.hexdigest() != PREFIXES[source]:
        raise ValueError(f"Source prefix digest changed for {source}")
    if scanned != count:
        raise ValueError(f"Wrong {source} row count: {scanned} != {count}")
    used, items = set(), []
    for key in BINS:
        ranked = sorted(candidates[key])
        for length, index, prompt, reference, row_sha in ranked:
            skeleton = re.sub(r"\W+", " ", NUMBER.sub("NUM", prompt.casefold())).strip()
            if skeleton in used:
                continue
            used.add(skeleton)
            items.append(dict(id=f"{source}-{index:05d}", source=source, split="train", row_index=index,
                              prompt=prompt, expected_scalar=reference, prompt_sha256=hexdigest(prompt.encode()),
                              source_row_sha256=row_sha, sampling_stratum=key))
            break
        else:
            raise ValueError(f"No distinct {source} example for {key}")
    provenance = dict(repository=owner, revision=revision, file=file, split="train", license=license_id,
                      url=url, scanned_rows=scanned, prefix_bytes=size, prefix_sha256=digest.hexdigest(),
                      candidate_counts={k: len(v) for k,v in candidates.items()})
    return provenance, items


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-prefix-dir", type=Path, help="Two exact source prefixes named gsm8k.jsonl and aqua.jsonl")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    manifest = dict(schema="anpm.public-binding-training.v1", selection="Shortest distinct eligible question in each shared lexical stratum, breaking ties by train index. Source wording and choice parsing were explored during design. No evaluation data, model responses, arithmetic outcomes or admission results were used to rank questions.",
                    sources={}, examples=[])
    for key in SOURCES:
        metadata, items = load_source(key, args.local_prefix_dir)
        manifest["sources"][key] = metadata
        manifest["examples"].extend(items)
    data = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    if args.output.is_file() and args.output.read_bytes() != data:
        raise ValueError("Cannot overwrite a different frozen manifest")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not args.output.exists():
        args.output.write_bytes(data)
    print(hexdigest(data), args.output)


if __name__ == "__main__":
    main()
