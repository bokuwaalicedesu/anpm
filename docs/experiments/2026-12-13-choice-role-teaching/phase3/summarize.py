"""Grade the observed routes separately from the proposals made after foreground inference."""
from collections import Counter
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
summarize_window = runpy.run_path(str(HERE.parents[1] / "2026-12-13-phase3-next-eight/batch_summary.py"))["summarize"]


def read(path):
    return json.loads(path.read_bytes())


def main():
    windows = []
    local = []
    candidates = []
    for folder in (HERE, HERE / "89-96"):
        summary = summarize_window(folder)
        (folder / "batch-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        windows.append(summary)
        receipts = read(folder / "batch/results.json")
        for row in receipts["rows"]:
            review = row.get("review") or {}
            candidates.append({"ordinal": row["ordinal"], "route": row["route"], "teacher_finish": row["finish"],
                               "review": review.get("decision"), "domain": review.get("proposed_domain"),
                               "role_form": bool(review.get("role_form")), "reason": review.get("reason")})
        for row in read(folder / "offline-after.json")["rows"]:
            if row["status"] == "local":
                local.append({"ordinal": row["case"]["ordinal"], "answer": row["answer"],
                              "criterion": row["case"]["criterion"], "ms": row["ms"]})
    results = {"first": windows[0]["first"], "last": windows[-1]["last"], "n": len(candidates),
               "source_routes": dict(Counter(c["route"] for c in candidates)),
               "primary_reviews": dict(Counter(c["review"] or "none" for c in candidates)),
               "domain_nominations": dict(Counter(c["domain"] or "none" for c in candidates)),
               "role_forms_admitted": sum(c["role_form"] for c in candidates),
               "foreground_seconds": sum(w["answer_seconds"] for w in windows),
               "summed_wait_after_answer_seconds": sum(w["primary_review_wait_seconds"] for w in windows),
               "foreground_positions": sum(w["foreground_positions"] for w in windows),
               "window_offline_routes": [w["offline_routes"] for w in windows],
               "minimum_available_percent": {key: min(w["ram"]["minimum_percent"][key] for w in windows)
                                             for key in ("linux", "windows_host")},
               "local_outputs_for_grading": local, "rows": candidates}
    (HERE / "totals.json").write_text(json.dumps(results, indent=2) + "\n")
    print(results["source_routes"], results["primary_reviews"], results["window_offline_routes"])


if __name__ == "__main__":
    main()
