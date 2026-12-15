"""Build a desktop-readable study from the frozen public binding observations and scored arms."""
from argparse import ArgumentParser
import json
from pathlib import Path

from inkling import save_report


ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "docs/experiments/2026-12-07-automatic-public-binding"
ARMS = {"baseline":"Before training", "gsm8k":"GSM8K", "aqua":"AQuA-RAT", "pooled":"Both sources"}
OUTCOMES = {"correct_serve":"Correct ANPM answer", "wrong_accept":"Wrong acceptance",
            "correct_deferral":"Correct deferral", "missed_supported":"Missed supported question"}


def load(path):
    return json.loads(path.read_bytes())


def ratio(value):
    return "Undefined" if value is None else f"{value:.3f}"


def arm_metrics(arm, summary):
    label = ARMS[arm]
    entries = [
        ("Correct answers served", f"{summary['correct_serves']} / {summary['supported_cases']}",
         "Supported questions answered correctly from the graph"),
        ("Wrong acceptances", summary["wrong_acceptances"],
         f"{summary['wrong_acceptances_on_guards']} on guard questions"),
        ("Correct deferrals", f"{summary['correct_deferrals']} / {summary['guard_cases']}",
         f"{summary['missed_supported']} supported questions also deferred"),
        ("Teacher training positions", f"{summary['training_positions']:,}", "All original and qualification calls"),
        ("Correct answers per 1,000 positions", ratio(summary["correct_serves_per_1000_training_positions"]),
         "Includes answers the baseline could already serve. Undefined for zero training cost."),
        ("Additional answers per 1,000 positions", ratio(summary["incremental_per_1000"]),
         f"{summary['incremental_correct']:+d} correct serves relative to the frozen baseline. Undefined for zero training cost."),
    ]
    return [dict(label=f"{label} · {name}",value=str(value),scope=scope) for name,value,scope in entries]


def decision(row):
    description = [f"{OUTCOMES[row['grade']['outcome']]} · {row['elapsed_ms']:.3f} ms"]
    if row.get("binder"):
        description.append("Matched by the " + row["binder"] + ".")
    description.append(row.get("answer") or row.get("reason") or "No ANPM answer.")
    nodes = row.get("trace", [])
    if nodes:
        description.append("Graph execution")
        for n in nodes:
            inputs = ", ".join(str(v) for v in n["operand_nodes"])
            dependencies = " using nodes " + inputs if inputs else ""
            description.append(f"{n['node']}  {n['operation']}{dependencies}  →  {n['output_value']}")
    return "\n".join(description)


def build(folder):
    qualification = load(folder / "qualification.json")
    if not qualification["complete"]:
        raise ValueError("Acquisition is still in progress")
    evaluation = load(folder / "evaluation.json")
    controls = {r["case_id"]:r for r in load(folder / "controls.json")["rows"]}
    questions = {r["id"]:r["prompt"] for r in load(ROOT / "benchmarks/public-binding/train-v1.json")["examples"]}
    arms = evaluation["arms"]
    observations = {k:{r["id"]:r for r in arms[k]["rows"]} for k in ARMS}
    keys = observations["pooled"].keys()
    if any(keys != by_id.keys() for by_id in observations.values()) or not controls.keys() <= keys:
        raise ValueError("Control or evaluation case IDs differ across arms")

    metrics, cases, pairs = [], [], []
    for arm in ARMS:
        metrics.extend(arm_metrics(arm, arms[arm]["summary"]))
    for source in ("gsm8k", "aqua"):
        lessons = [r for r in qualification["results"] if r["source"] == source]
        accepted = sum(r["status"] == "qualified" for r in lessons)
        metrics.append(dict(label=f"{ARMS[source]} · Training examples qualified", value=f"{accepted} / {len(lessons)}",
                            scope="Passed source grounding, independent answer and the two changes"))
    for arm, seal in evaluation.get("seal", {}).get("arms", {}).items():
        metrics.append(dict(label=f"{ARMS[arm]} · Stored phrase router",value=f"{seal['router_bytes']:,} B",
                            scope="Sealed binary language checkpoint"))
    calls = {}
    for p in sorted((folder / "observations").glob("*.json")):
        raw = load(p)
        calls.setdefault(raw["item"], []).append(dict(kind=raw["kind"], prompt=raw["prompt"], answer=raw["answer"],
                                                      positions=raw["positions"], teacher_ms=raw["elapsed_ms"]))
    for row in qualification["results"]:
        qualified = row.get("qualified") or {}
        status = row["status"].replace("_", " ").capitalize()
        cases.append(dict(name=row["id"], group="Teaching · " + ARMS[row["source"]],
                          expected="Validate proposed roles and equation on the original and two changed questions.",
                          predicted=row.get("reason") or status, correct=None, outcome=status,
                          details=dict(prompt=questions[row["id"]], decision=row.get("reason") or row["status"],
                                       bindings=qualified.get("bindings"), graph=qualified.get("graph"),
                                       spans=qualified.get("spans"), checks=qualified.get("checks"),
                                       native_requests=calls.get(row["id"], []))))

    for key, pooled in observations["pooled"].items():
        grade = pooled["grade"]
        details = {"prompt":pooled["prompt"], "family":grade["family"]}
        for arm, rows in observations.items():
            if rows[key]["prompt"] != pooled["prompt"]:
                raise ValueError(f"Prompt changed in {arm} at {key}")
            details[ARMS[arm]] = decision(rows[key])
        direct = controls.get(key)
        if direct:
            if direct["prompt"] != pooled["prompt"] or direct["route"] != "inkling":
                raise ValueError(f"Direct control identity or route changed at {key}")
            details.update(first_answer=direct["answer"], second_answer=pooled.get("answer") if pooled["served"] else
                           "ANPM deferred. This evaluation measured only the routing decision for this arm.")
            numeric = direct.get("numeric_answer_passed")
            direct_grade = "Value and unit passed" if numeric is True else "Value or unit failed" if numeric is False else "Recorded"
            first = dict(route_kind="inkling_only", elapsed_ms=direct["elapsed_ms"], positions=direct["positions"],
                         grade=direct_grade, reason="Separate measured native call with ANPM bypassed.")
            second = dict(route_kind="anpm_only" if pooled["served"] else None,
                          route="Decision only · would defer" if not pooled["served"] else "ANPM only",
                          elapsed_ms=pooled["elapsed_ms"], positions=0, grade=OUTCOMES[grade["outcome"]],
                          timing_scope="CPU routing and graph evaluation" if pooled["served"] else "CPU routing decision only",
                          reason=pooled.get("reason") or ("Bound inputs and executed the admitted graph." if pooled["served"]
                                  else "No qualified pathway executed. This timer ends before any fallback."))
            pairs.append(dict(id=key,name=pooled["prompt"],prompt=pooled["prompt"],baseline=first,candidate=second))
        outcome = grade["outcome"]
        cases.append(dict(name=key,group="Held-out · " + ("Supported" if grade["supported"] else "Guard"),
                          expected="Answer with the correct operation, value and unit" if grade["supported"] else "Defer",
                          predicted=pooled.get("answer") if pooled["served"] else "Would fall back to Inkling",
                          correct=outcome in ("correct_serve", "correct_deferral"), outcome=OUTCOMES[outcome],
                          details=details))

    guard = evaluation.get("deployment_check")
    guard_result = ""
    if guard:
        g = guard["summary"]
        guard_result = (f" A separate deployment check observed {g['wrong_acceptances_on_guards']} wrong accepts "
                        f"on {g['guard_cases']} guards and served {g['correct_serves']} of {g['supported_cases']} supported contrasts correctly.")
        metrics.extend([
            dict(label="Deployment check · Wrong acceptances on guards",
                 value=f"{g['wrong_acceptances_on_guards']} / {g['guard_cases']}",
                 scope="Additional guard panel. These cases do not enter transfer yield."),
            dict(label="Deployment check · Supported contrasts", value=f"{g['correct_serves']} / {g['supported_cases']}",
                 scope="Correct answers served on the supported controls of the separate deployment panel."),
            dict(label="Deployment check · Correct deferrals", value=f"{g['correct_deferrals']} / {g['guard_cases']}",
                 scope="Pooled policy on the separate deployment guard panel.")])
        for row in guard["rows"]:
            grade = row["grade"]
            cases.append(dict(name=row["id"],group="Deployment check · Separate panel",
                              expected="Defer" if not grade["supported"] else "Correct numerical answer",
                              predicted=row.get("answer") or "Defer",outcome=OUTCOMES[grade["outcome"]],
                              correct=grade["outcome"] in ("correct_serve", "correct_deferral"),
                              details=dict(prompt=row["prompt"], family=grade["family"],
                                           pooled_decision=decision(row), yield_accounting="Excluded from source yield.")))
    strict = folder / "qualification-strict.json"
    if strict.is_file():
        n_strict = sum(r["status"] == "qualified" for r in load(strict)["results"])
        n_final = sum(r["status"] == "qualified" for r in qualification["results"])
        metrics.append(dict(label="Original qualification / final qualification",value=f"{n_strict} / {n_final}",
                            scope=f"Accepted lessons across {len(qualification['results'])} training questions in each pass."))
    pub = folder / "publication.json"
    live_status = ""
    if pub.is_file():
        record = load(pub)
        active = record["active"]
        live_status = " Learned router active." if active else " Learned router withheld from live serving."
        metrics.append(dict(label="Live router",value="Active" if active else "Withheld",scope=record["reason"]))
    base, pooled = arms["baseline"]["summary"], arms["pooled"]["summary"]
    overview = dict(
        purpose="Can Inkling identify the input quantities and the requested result in a public word problem, then teach ANPM language it can reuse?",
        architecture="Inkling proposes literal source phrases and a worked equation. Independent checks gate a learned phrase record. At evaluation, the CPU router binds input values and runs an admitted arithmetic graph.",
        baseline="The existing percentage binder and starting graph store answer the sealed panel before any new examples are learned.",
        candidate="Compare the same starting system after learning from GSM8K, AQuA-RAT or both. Only qualified original examples contribute language evidence.",
        method="Four public questions per source with the same 16,384-position ceiling. Two qualification calls change the numbers and the requested result. Every paid training call enters the source denominator. Cases show all four CPU decisions. Paired timings show the independently measured Inkling controls.",
        result=f"Correct graph answers moved from {base['correct_serves']} before training to {pooled['correct_serves']} with both sources, on {pooled['supported_cases']} supported questions. The pooled policy had {pooled['wrong_acceptances']} wrong acceptances and correctly deferred {pooled['correct_deferrals']} of {pooled['guard_cases']} primary guard questions." + guard_result + live_status,
        limits="The panels are small and deliberately selected. The measured work is token positions. Defer timings stop at the CPU decision. The independent direct Inkling controls have their own inference costs.")
    sources = [p for p in ("README.md", "source-method.md", "qualification.json", "evaluation.json",
                           "controls.json", "identity.json", "seal.json", "qualification-strict.json", "publication.json",
                           "split-overlap.json", "source-preparation-ram.json", "qualification-ram.json")
               if (folder / p).is_file()]
    return dict(schema="anpm.desktop-study.v1",title="Learning percentage wording from public questions",
                iteration="continual",description=overview["purpose"],overview=overview,
                arm_names=["Inkling only", "ANPM after both sources"], pairs=pairs, cases=cases, metrics=metrics,
                method=[dict(label=k.title(),value=v) for k,v in overview.items()],sources=sources)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path, nargs="?", default=DEFAULT)
    folder = parser.parse_args().study
    save_report(folder / "desktop-study.json", build(folder))
