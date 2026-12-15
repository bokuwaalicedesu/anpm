"""Check the same prompt against a reopened native store and its server's clock."""
import argparse
import json
from pathlib import Path
from path_native_client import ask


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("changed-date", "restart"))
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--expected-date", required=True)
    args = parser.parse_args()
    with args.reference.open() as file:
        baseline = next(s["run"] for s in json.load(file)["samples"] if s["case"] == "first_date_record")
    ids = lambda run: [t["token_id"] for t in run["tokens"]]
    captured = []
    run = ask(baseline["prompt"], mode="auto", base_url=args.base_url, namespace=baseline["namespace"],
              on_event=captured.append, save=False)
    changed = args.scenario == "changed-date"
    checks = {
        "native_profile_and_namespace_reopened_existing_paths": run["before"]["paths"] >= 1,
        "expected_clock_in_rendered_prompt": args.expected_date in run["rendered_prompt"],
        "rendered_ids_changed_as_expected": (run["native"]["prompt_ids"] != baseline["native"]["prompt_ids"]) == changed,
        "route": run["route"] == ("inkling" if changed else "anpm"),
        "neural_work": (run["prompt_rows"] > 0 and run["decode_rows"] > 0) if changed else run["prompt_rows"] == run["decode_rows"] == 0,
        "path_growth": run["after"]["paths"] == run["before"]["paths"] + int(changed),
        "native_observer_tokens": [e["token_id"] for e in captured if e["kind"] == "token"] == ids(run),
        "native_observer_route": bool(captured) and captured[0]["kind"] == "route" and captured[0]["route"] == run["route"],
        "native_observer_finish": bool(captured) and captured[-1]["kind"] == "finish",
    }
    if not changed:
        checks["persisted_output_matches_first_run"] = (baseline["answer"], baseline["finish_reason"], ids(baseline)) == (run["answer"], run["finish_reason"], ids(run))
    else:
        import datetime
        fixture = datetime.date.fromisoformat(args.expected_date)
        checks["correct_weekday"] = fixture.strftime("%A").lower() in run["answer"].lower()
        checks["correct_date"] = (fixture.isoformat() in run["answer"] or
                                  f"{fixture:%B} {fixture.day}, {fixture.year}".lower() in run["answer"].lower())
        repeated = ask(baseline["prompt"], mode="auto", base_url=args.base_url, namespace=baseline["namespace"],save=False)
        checks["changed_date_learned_and_replayed"] = (
            repeated["route"] == "anpm" and repeated["prompt_rows"] == repeated["decode_rows"] == 0 and
            (ids(repeated), repeated["answer"], repeated["finish_reason"]) == (ids(run), run["answer"], run["finish_reason"]))
    evidence = {"scenario": args.scenario, "reference_request": baseline["id"], "expected_date": args.expected_date,
                "run": run, "events": captured, "checks": checks}
    if changed:
        evidence["repeat"] = repeated
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(evidence, out, indent=2, ensure_ascii=False)
        out.write("\n")
    print(run["answer"], run["route"], checks)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
