"""Reopen every coaching question through the packed reader and each candidate sleep layout."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from inkling import save_report
from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions
from moc_repeated_choices import handle
from moc_sleep import candidates, discover, load_roots, pack
from moc_sleep_direct import DirectImage


def check(reader, rows):
    evidence = []
    for case in rows:
        run = {}
        served = handle(case["prompt"], reader, run, lambda *args: None, lambda *args, **kwargs: None)
        if case["group"] == "eligible":
            if not served or int(run["answer"]) != case["expected"]:
                raise ValueError(f"Wrong decoded graph or answer for {case['id']}")
        elif served:
            raise ValueError(f"Unexpected counting route for control {case['id']}")
        evidence.append({"id": case["id"], "served": served, "answer": run.get("answer"),
                         "binding": run.get("router_binding")})
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = HERE.parent / "2026-12-13-phase3-next-eight/prospective/counting-confirmation/panel.json"
    panel = json.loads(source.read_bytes())["rows"]
    rows = load_roots(args.snapshot)
    graph_groups = discover(rows)
    reference = check(PackedIndex(RamAdmissions(args.snapshot)), panel)
    layouts = []
    for helpers, nested in candidates(graph_groups):
        data, *_ = pack(rows, graph_groups, helpers, nested)
        image = DirectImage(data)
        try:
            if check(image, panel) != reference:
                raise ValueError("Layout changed a binding or its result.")
            layouts.append({"helpers": helpers, "nested": nested, "bytes": len(data)})
        finally:
            image.close()
    save_report(args.output, {"records": len(rows), "cases": reference, "layouts": layouts,
                              "execution": "Native packed lookup with the existing Python numerical executor. No layout promotion."})


if __name__ == "__main__":
    main()
