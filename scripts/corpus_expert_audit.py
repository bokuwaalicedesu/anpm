"""Prepare token-exact Inkling reference inputs and aggregate the observed routing histograms."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from inkling import save_report


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(manifest_path, observations, model_sha256):
    manifest = read(manifest_path)
    manifest_sha = digest(manifest_path)
    cases = []
    seen = set()
    for source in manifest["examples"]:
        item = source["id"]
        if item in seen or Path(item).name != item:
            raise ValueError(f"Invalid or duplicate example ID {item}")
        seen.add(item)
        file = observations / f"{item}.json"
        data = read(file)
        native = data["native"]
        if (data["source_id"] != item or data["prompt"] != source["prompt"] or native["route"] != "inkling"
                or data["policy"]["model_sha256"] != model_sha256 or data["policy"]["manifest_sha256"] != manifest_sha
                or data["id"] != native["request_id"] or data["policy"]["cache_prompt"] is not False):
            raise ValueError(f"Observer identity/route mismatch for {item}")
        cases.append({"id": item, "request_id": native["request_id"], "source_subset": source["source_subset"],
                      "observation_sha256": digest(file), "prompt_ids": native["prompt_ids"],
                      "output_ids": data["output_ids"], "prompt_rows": native["prompt_rows"],
                      "decode_rows": native["decode_rows"]})
    return {"schema": "anpm.expert-reference-input.v1", "model_sha256": model_sha256,
            "manifest_sha256": manifest_sha, "cases": cases}


def read_phase(data, visits, experts, selected):
    rows = data["rows"]
    checked, matched = data["argmax_checked"], data["argmax_matched"]
    if type(rows) is not int or rows < 0 or not (0 <= matched <= checked <= rows):
        raise ValueError("Invalid token/argmax counters")
    physical, logical = Counter(), Counter()
    counts = data["counts_by_cache_slot"]
    if len(counts) != len(visits):
        raise ValueError("Missing logical visit")
    for slot, histogram in enumerate(counts):
        if (len(histogram) != experts or any(type(v) is not int or v < 0 or v > rows for v in histogram)
                or sum(histogram) != selected * rows):
            raise ValueError(f"Invalid expert histogram at cache slot {slot}")
        for index, count in enumerate(histogram):
            if count:
                physical[visits[slot], index] += count
                logical[slot, index] += count
    return physical, logical


def summarize(report, inputs):
    if report["model_sha256"] != inputs["model_sha256"]:
        raise ValueError("Inconsistent model digest")
    experts, selected, slots = report["n_experts"], report["selected"], report["n_slots"]
    visits = {v["cache_index"]: v["physical_layer"] for v in report["visits"]}
    if (slots, experts, selected) != (48, 128, 8) or set(visits) != set(range(slots)) or set(visits.values()) != set(range(24)):
        raise ValueError("Unexpected Inkling checkpoint geometry")
    aggregate = {phase: {"physical": Counter(), "logical": Counter()} for phase in ("prompt", "decode", "both")}
    totals = {phase: Counter() for phase in aggregate}
    order = []
    if len(report["cases"]) != len(inputs["cases"]):
        raise ValueError("Missing corpus observations")
    for measured, source in zip(report["cases"], inputs["cases"], strict=True):
        if (measured["id"], measured["request_id"]) != (source["id"], source["request_id"]):
            raise ValueError("Corpus and reference IDs disagree")
        row = {k: source[k] for k in ("id", "source_subset", "request_id")}
        for phase in ("prompt", "decode"):
            data = measured[phase]
            if data["rows"] != source[f"{phase}_rows"]:
                raise ValueError("Reference and serving token counts disagree")
            physical, logical = read_phase(data, visits, experts, selected)
            detail = {"positions": data["rows"], "argmax_checked": data["argmax_checked"],
                      "argmax_matched": data["argmax_matched"],
                      "selected_assignments": data["rows"] * slots * selected}
            totals[phase].update(detail)
            totals["both"].update(detail)
            for label, counts in (("physical", physical), ("logical", logical)):
                combined = aggregate["both"][label]
                detail[label + "_pairs"] = len(counts)
                detail["first_seen_" + label] = sum(pair not in combined for pair in counts)
                combined.update(counts)
                aggregate[phase][label].update(counts)
                detail["cumulative_" + label] = len(combined)
            row[phase] = detail
        order.append(row)
    summary = {}
    for phase, spaces in aggregate.items():
        row = dict(totals[phase])
        for label, counts in spaces.items():
            universe = (len(set(visits.values())) if label == "physical" else slots) * experts
            row[label] = {"observed": len(counts), "possible": universe,
                          "never_selected": universe - len(counts),
                          "selected_once": sum(n == 1 for n in counts.values()),
                          "selected_at_least_10_times": sum(n >= 10 for n in counts.values()),
                          "largest_selection_count": max(counts.values(), default=0)}
        summary[phase] = row
    return {"schema": "anpm.expert-reference-summary.v1", "model_sha256": report["model_sha256"],
            "manifest_sha256": inputs["manifest_sha256"], "device": report["device"],
            "totals": summary, "in_corpus_order": order}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="command", required=True)
    a = command.add_parser("prepare")
    a.add_argument("manifest", type=Path)
    a.add_argument("observations", type=Path)
    a.add_argument("model", type=Path)
    a.add_argument("output", type=Path)
    b = command.add_parser("summarize")
    b.add_argument("reference", type=Path)
    b.add_argument("inputs", type=Path)
    b.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        data = prepare(args.manifest, args.observations, digest(args.model))
    else:
        data = summarize(read(args.reference), read(args.inputs))
    save_report(args.output, data)


if __name__ == "__main__":
    main()
