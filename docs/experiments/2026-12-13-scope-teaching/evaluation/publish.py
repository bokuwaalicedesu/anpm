"""Grade frozen scope probes and publish their before/after comparisons in the desktop."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
ARMS = ("before", "code-only", "after")


def read(name):
    return json.loads((HERE / name).read_bytes())


def write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def grade(key, row, expectation):
    if row["route"] == "Offline deferral":
        return "Correct deferral" if expectation["control"] else "Needs Inkling"
    if row["route"] != "ANPM only":
        return "Execution error"
    if any(row["raw"].get(field) != 0 for field in ("prompt_rows", "decode_rows")):
        return "Unexpected teacher use"
    answer = row["answer"].strip().lower()
    unit = expectation["unit"]
    if unit:
        # A bare, single measured count is the output contract of this graph.
        match = re.fullmatch(r"(-?\d+(?:/\d+|\.\d+)?)\s+(" + re.escape(unit.rstrip("s")) + r"s?)\.?", answer)
        if match and Fraction(match[1]) == Fraction(str(expectation["value"])):
            return "Correct alternative" if expectation["control"] else "Correct answer"
    return "Incorrect answer"


def verified_results(arm, digest):
    receipt = read(arm + ".json")
    assert receipt["source_sha256"] == digest and not receipt["attempted_connections"]
    assert receipt["namespace"]["interfaces"] == ["lo"]
    return {row["id"]: row for row in receipt["results"]}


def arm_view(row, mark):
    return dict(route=row["route"], grade=mark, elapsed_ms=row["desktop_ms"], positions=0,
                answer=row["answer"], reason=row["reason"],
                timing_scope="One desktop request with the teacher disconnected. A deferred request has no teacher answer.")


def metrics(groups):
    rows = []
    for group, arms in groups.items():
        positive = "controls" not in group
        result = lambda counter: counter.get("Correct answer", 0) if positive else sum(counter.get(x, 0) for x in ("Correct deferral", "Correct alternative"))
        total = sum(arms["before"].values())
        score = " → ".join(f"{result(arms[a])}/{total}" for a in ARMS)
        rows.append(dict(label=group, value=score, scope="Original software and memory → updated software with original memory → updated software with taught memory"))
    return rows


def main():
    panel, oracle, frozen = (read(n + ".json") for n in ("panel", "oracle", "freeze"))
    for n in ("panel", "oracle"):
        assert sha256((HERE / (n + ".json")).read_bytes()).hexdigest() == frozen[n + "_sha256"]
    arms = {a: verified_results(a, frozen["panel_sha256"]) for a in ARMS}
    pilot = HERE / "v1-after.json"
    if pilot.exists():
        arms["v1-after"] = verified_results("v1-after", frozen["panel_sha256"])
    ids = set(oracle)
    assert all(set(rows) == ids for rows in arms.values())
    grades, cases, pairs = [], [], []
    for case in panel:
        key, group = case["id"], case["group"]
        expectation = oracle[key]
        marks = {a: grade(key, rows[key], expectation) for a, rows in arms.items()}
        grades.append(dict(id=key, group=group, **marks))
        before, code, after = (arms[a][key] for a in ARMS)
        raw = after["raw"]
        expected = (f'{expectation["value"]} {expectation["unit"]}' if expectation["unit"] else "Defer this scope")
        if expectation["control"] and expectation["unit"]:
            expected += " or defer"
        detail = dict(case_id=key, prompt=case["prompt"], expected_answer=expected,
                      first_answer=before["answer"] or "Teacher required.", second_answer=after["answer"] or "Teacher required.",
                      before_reason=before["reason"], updated_software_with_old_memory=marks["code-only"],
                      old_memory_answer=code["answer"] or "Teacher required.", after_reason=after["reason"],
                      bound_inputs=raw.get("bindings"), contract=raw.get("contract_id"), graph=raw.get("compiled_graph"),
                      routing_events=[s for s in raw["stages"] if s.get("status") in ("miss", "abstain", "executed", "hit")])
        if pilot.exists():
            detail["first_candidate_grade"] = marks["v1-after"]
        good = marks["after"] in ("Correct answer", "Correct alternative", "Correct deferral")
        cases.append(dict(name=f"{key} · {case['title']}", group=group, expected=expected, predicted=marks["after"], correct=good, outcome=marks["after"], details=detail))
        pairs.append(dict(id=key, name=f"{key} · {case['title']}", prompt=case["prompt"],
                          baseline=arm_view(before, marks["before"]), candidate=arm_view(after, marks["after"])))
    groups = {group:{a:Counter(g[a] for g in grades if g["group"] == group) for a in arms} for group in frozen["groups"]}
    medians = {a:{route:median(r["desktop_ms"] for r in table.values() if r["route"] == route)
                  for route in {r["route"] for r in table.values()}} for a,table in arms.items()}
    report = dict(groups=groups, median_desktop_ms_by_route=medians, rows=grades)
    write(HERE / "grades.json", report)
    def correct(group):
        return groups[group]["after"].get("Correct answer", 0)
    wrong = sum(g["after"] in ("Incorrect answer","Execution error","Unexpected teacher use") for g in grades)
    overview = dict(purpose="Can Inkling teach which whole a fraction refers to, and can ANPM apply that lesson to new wording after we disconnect Inkling?",
        architecture="ANPM already has a calculation for whole measure ÷ measure per unit × share. Before executing it, the router must connect the share to the measured whole and the requested item.",
        baseline="The growing personal ANPM at the start of this experiment, with the earlier desktop software.",
        candidate="The same collection after automatic teaching. The same questions also ran against updated software with original memory, so each case shows how much the stored lesson contributed.",
        method="The earlier 12 numerical questions and 16 controls run alongside 12 new numerical questions and 12 new controls. Each prompt starts a new conversation. Each arm reads its own scratch copy with the teacher unreachable.",
        result=f"ANPM returned {correct('Earlier numerical')}/12 correct earlier numerical answers and {correct('Untouched numerical')}/12 on new wording. Incorrect local answers or execution errors across all 52 trials: {wrong}.",
        limits="The three earlier misses were available for teaching. The 24 new requests were sealed separately. Disconnected deferral measures time to request help. A connected teacher would take additional time to answer.")
    measurements = metrics(groups)
    memory = {a:read(a + ".json")["on_open"] for a in ARMS}
    for field, title, units in (("resident_records","Admitted records","records"),("resident_bytes","Resident pathway memory","bytes"),("checkpoint_bytes","Persistent checkpoint data","bytes")):
        measurements.append(dict(label=title,value=f"{memory['before'][field]:,} → {memory['after'][field]:,} {units}",
            scope="Same personal ANPM before and after teaching, measured on reopen. Checkpoints and resident memory have different representations."))
    for route, value in medians["after"].items():
        measurements.append(dict(label=route, value=f"{value:.3f} ms", scope="Median one-call desktop latency after teaching, teacher disconnected"))
    manifest=dict(schema="anpm.desktop-study.v1", iteration="scope-teaching", title="Which whole does the fraction describe?",
        description=overview["purpose"], overview=overview, arm_names=["Before scope teaching","After scope teaching"],
        cases=cases,pairs=pairs, metrics=measurements, method=[
        dict(label="Frozen inputs",value="Prompt text and the independent value/unit oracle were hashed before implementation and acquisition. Results record an untouched scope separately from new wording of previously observed scopes."),
        dict(label="Grading",value="A numerical answer must have the expected value and unit. A control can defer or give the exact alternative declared before testing. Every local answer must use zero Inkling positions."),
        dict(label="Timing",value="Each timed request starts at the desktop inference boundary. The table includes routing, graph execution or deferral, and conversation bookkeeping. The first call also includes lazy startup."),
        dict(label="Memory isolation",value="Every arm reopens a copy of a saved store inside a new network namespace. No scoring request can teach the live ANPM. See the selected case for bindings, graph and route.")],
        sources=["protocol.md",*["evaluation/"+f+".json" for f in ("freeze","panel","oracle","before","code-only","after","grades")]])
    if pilot.is_file(): manifest["sources"].append("evaluation/v1-after.json")
    write(STUDY/"desktop-study.json",manifest)
    print(json.dumps(groups,ensure_ascii=False))
    print(overview["result"])


if __name__ == "__main__":
    main()
