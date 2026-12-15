"""Make both continuation windows inspectable from the native experiment selector."""
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def arm(row):
    served = row["status"] == "local"
    return {"route": "ANPM only" if served else "Offline deferral",
            "grade": "Local answer" if served else "Needs Inkling", "elapsed_ms": row["ms"],
            "positions": 0, "answer": row["answer"] or "Inkling was disconnected. No answer was returned.",
            "reason": row["reason"]}


def main():
    totals = read(HERE / "totals.json")
    cases, pairs = [], []
    sources = ["totals.json", "teacher-audit.md"]
    for folder in (HERE, HERE / "89-96"):
        training = read(folder / "batch/results.json")["rows"]
        before = read(folder / "offline-before.json")
        after = read(folder / "offline-after.json")
        assert before["panel_sha256"] == after["panel_sha256"] and not before["socket_attempts"] and not after["socket_attempts"]
        for source, original, current in zip(training, before["rows"], after["rows"], strict=True):
            case = current["case"]
            assert case == original["case"] and case["ordinal"] == source["ordinal"]
            title = f"{case['ordinal']} · {source['source']}"
            review = source.get("review") or {}
            details = {"prompt": case["prompt"], "frozen_criterion": case["criterion"],
                       "training_prompt": source["prompt"], "training_answer": source["answer"],
                       "foreground_seconds": round(source["answer_ms"]/1000, 3),
                       "wait_after_foreground_seconds": round((source.get("review_wait_ms") or 0)/1000, 3),
                       "review_outcome": review.get("decision"), "why": review.get("reason"),
                       "proposed_domain": review.get("proposed_domain"), "final_answer": arm(current)["answer"]}
            cases.append({"name": title, "group": "Ordinals 81–88" if folder == HERE else "Ordinals 89–96",
                          "expected": case["criterion"], "outcome": arm(current)["grade"], "predicted": arm(current)["grade"],
                          "correct": None, "details": details})
            pairs.append({"id": f"T{case['ordinal']}", "name": title, "prompt": case["prompt"],
                          "baseline": arm(original), "candidate": arm(current)})
        for name in ("batch/results.json","offline-before.json","offline-after.json","batch-ram.json"):
            sources.append(str((folder/name).relative_to(HERE)))
    local = len(totals["local_outputs_for_grading"])
    scope = "Each comparison uses the same fresh wording with the teacher disconnected in both arms."
    result = f"ANPM served {local}/16 changed questions after acquisition. {totals['role_forms_admitted']} original reviews produced a choice-role binding."
    overview = {"purpose":"Did the router training improve coverage on the next sixteen ordinary public prompts?",
                "architecture":"The same growing checkpoint serves each request. A fallback enters the normal Inkling teaching queue.",
                "baseline":"Reopened ANPM before the role study, with Inkling disconnected.",
                "candidate":"The updated growing ANPM after its eight-prompt training window.",
                "method":scope+" Original Inkling responses and review reasons are in Cases, alongside the foreground and background clocks.",
                "result":result, "limits":"Each timing is a single observed request. An offline deferral has no generated answer."}
    manifest = {"schema":"anpm.desktop-study.v1","iteration":"choice-role-teaching","title":"Phase 3 · public prompts 81–96",
                "description":overview["purpose"],"overview":overview,"arm_names":["Before study · offline","After batch · offline"],
                "cases":cases, "pairs":pairs,"sources":sources,
                "metrics":[{"label":"Fresh questions served","value":f"{local}/16","scope":scope},
                           {"label":"Foreground teacher time","value":f"{totals['foreground_seconds']:.2f} s","scope":"Sum over both eight-prompt batches"},
                           {"label":"Wait for primary review","value":f"{totals['summed_wait_after_answer_seconds']:.2f} s","scope":"Measured separately after the response, including queueing"}],
                "method":[{"label":"Separation of training and testing","value":"Public originals enter the teacher. Frozen variants run offline."}]}
    (HERE / "desktop-study.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
