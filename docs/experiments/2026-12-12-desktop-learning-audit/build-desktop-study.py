"""Rebuild the desktop audit using the frozen historical records and measured reruns."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ITERATION = "desktop-learning"
COUNT = "../2026-12-12-count-induction"
DAY = "../2026-12-12-relative-day"
SKY = "../2026-12-12-sky-explanations"
ARCHIVE = "desktop-traces.json"


def read(path):
    return json.loads((HERE / path).read_text())


def positions(row):
    return row["prompt_rows"] + row["decode_rows"]


def decision(row):
    gate = row.get("admission", {})
    return gate.get("decision") if isinstance(gate, dict) else gate


def gate_reason(row):
    gate = row.get("admission")
    if isinstance(gate, dict) and gate.get("reason"):
        return gate["reason"]
    return row.get("reason") or "See the recorded gate decision."


def record(name, group, outcome, details, *, expected=None, predicted=None, correct=None):
    return dict(name=name, group=group, outcome=outcome, expected=expected, predicted=predicted,
                correct=correct, details=details)


def metric(label, value, scope):
    return dict(label=label, value=str(value), scope=scope)


def build():
    archive = read(ARCHIVE)["rows"]
    retests = {row["source_id"]: row for row in read("all-personal-retests.json")}
    assert set(retests) == {row["id"] for row in archive}
    verbatim = (HERE / SKY / "verbatim-original.txt").read_text()
    for old in archive:
        if old["answer"] is None:
            assert hashlib.sha256(verbatim.encode()).hexdigest() == old["answer_sha256"]
            old["answer"] = verbatim
    pct = read("percentage-results.json")
    day = read(f"{DAY}/results.json")["cases"]
    count = read(f"{COUNT}/personal.json")
    induction = read(f"{COUNT}/results.json")
    sky = read(f"{SKY}/personal-replay.json")
    cases, pairs = [], []
    targets = [(sky["whole"], "Sky and sunset", f"{SKY}/personal-replay.json",
                f"Compose {len(sky['whole']['explanation']['node_ids'])} selected clause nodes into "
                f"{len(sky['whole']['explanation']['groups'])} answer groups.")]
    for replay, title in zip(count["reopened_personal_store"][:3],
                             ("Apples eaten", "Subtract named quantities", "Subtract bare integers"), strict=True):
        targets.append((replay, title, f"{COUNT}/personal.json", " → ".join(replay["program"])))
    personal_pct = next(row for row in pct if row["mode"] == "personal")
    targets.extend([(personal_pct, "Percentage of a quantity", "percentage-results.json",
                     " → ".join(personal_pct["program"])),
                    (day["personal"], "Tomorrow in the local timezone", f"{DAY}/results.json",
                     " → ".join(day["personal"]["program"]))])

    for run, title, source, graph in targets:
        matches = [old for old in archive if old["prompt"] == run["prompt"]]
        earlier = matches[-1]
        assert decision(earlier) == "unrecognized", earlier
        assert run["route"] in ("moc", "ANPM only") and positions(run) == 0
        pair_id = f"repeat-{len(pairs) + 1:02d}"
        old_answer = earlier.get("answer", "")
        details = dict(case_id=pair_id, prompt=run["prompt"], first_answer=old_answer, second_answer=run["answer"],
                       first_admission={"decision": decision(earlier)}, second_admission={"decision": "hit"},
                       recorded_reason=gate_reason(earlier), learned_graph=graph,
                       executed_program=run.get("program", []), historical_request_id=earlier["id"],
                       exact_original_matches=len(matches), historical_source=ARCHIVE, corrected_source=source)
        first = dict(elapsed_ms=earlier["elapsed_ms"], positions=positions(earlier), route_kind="fallback",
                     grade="No admission", timing_scope="Historical full desktop request")
        latest = dict(elapsed_ms=run["elapsed_ms"], positions=positions(run), route_kind="anpm_only",
                      grade="Graph served", timing_scope="Separate measured request on the corrected personal store")
        pairs.append(dict(id=pair_id, name=title, prompt=run["prompt"], baseline=first, candidate=latest))
        cases.append(record(pair_id, "Historical / corrected pair", "Graph served", details,
                            expected="ANPM on the corrected repeat", predicted="ANPM only", correct=True))
        cases[-1]["title"] = title

    for i, old in enumerate(archive, start=1):
        gate = decision(old)
        matched = retests[old["id"]]
        assert matched["prompt"] == old["prompt"]
        historic = {"unrecognized": "Inkling fallback", "admitted": "Inkling and learning", "hit": "ANPM only"}.get(gate, gate)
        details = dict(prompt=old["prompt"], request_id=old["id"], gate_reason=gate_reason(old),
                       admission_decision=gate, answer=old.get("answer", ""), elapsed_ms=old["elapsed_ms"],
                       inkling_prompt_positions=old["prompt_rows"], inkling_decode_positions=old["decode_rows"], source=ARCHIVE,
                       corrected_ms=matched["elapsed_ms"], corrected_route=matched["route"],
                       corrected_prompt_decode_positions=matched["teacher_positions"],
                       corrected_check=matched["check"], corrected_passed=matched["passed"],
                       corrected_source="all-personal-retests.json")
        cases.append(record(f"History {i:02d}", "Original desktop history", historic, details, predicted=historic))
        cases[-1]["title"] = f"{i:02d}  {old['prompt'][:61]}"

    for run in induction:
        gate = decision(run)
        probe = run.get("qualification") or {}
        details = dict(prompt=run["prompt"], answer=run["answer"], route=run["route"],
                       foreground_teacher_positions=positions(run), request_ms=run["elapsed_ms"],
                       qualification_ms=probe.get("elapsed_ms", 0), additional_teacher_calls=probe.get("teacher_calls", 0),
                       additional_teacher_positions=probe.get("prompt_positions", 0) + probe.get("decode_positions", 0),
                       ordinary_teacher_ms=run.get("ordinary_wall_ms"), records_before=run["graphs_before"],
                       records_after=run["graphs_after"], reason=gate_reason(run), source=f"{COUNT}/results.json")
        cases.append(record(run["id"], "Count acquisition and guards", gate.capitalize(), details, predicted=run["answer"]))
        cases[-1]["title"] = run["prompt"]

    for family, rows, source in (("Percentage transfer", pct, "percentage-results.json"),
                                ("Calendar transfer", day.values(), f"{DAY}/results.json"),
                                ("Sky explanation subsets", sky["natural_queries"], f"{SKY}/personal-replay.json")):
        for run in rows:
            gate = decision(run) or "hit"
            exp = run.get("explanation", {})
            details = dict(prompt=run["prompt"], mode=run.get("mode", "Measured request"), answer=run["answer"],
                           route=run["route"], elapsed_ms=run["elapsed_ms"], foreground_teacher_positions=positions(run),
                           source=source)
            if run.get("bindings"):
                details["bindings"] = run["bindings"]
            if exp:
                details["nodes_used"] = exp["node_ids"]
                details["answer_groups"] = len(exp["groups"])
            if run.get("program") or run.get("candidate_program"):
                details["graph"] = " → ".join(run.get("program") or run["candidate_program"])
            cases.append(record(run["id"], family, gate.capitalize(), details, predicted=run["answer"]))
            cases[-1]["title"] = run["prompt"]
    probes = [r["qualification"] for r in induction if decision(r) == "admitted"]
    calls = sum(p["teacher_calls"] for p in probes)
    extra_positions = sum(p["prompt_positions"] + p["decode_positions"] for p in probes)
    archive_misses = sum(decision(r) == "unrecognized" for r in archive)
    sealed_passes = sum(row["passed"] and row["route"] == "moc" and row["teacher_positions"] == [0,0]
                        for row in retests.values())
    return dict(schema="anpm.desktop-study.v1", iteration=ITERATION, title="What did ANPM learn from my desktop requests?",
                description="Trace the original fallbacks, the qualification work and the corrected personal repeats.",
                arm_names=["Original desktop history", "Corrected personal ANPM"], overview=dict(
                    purpose="Why did six familiar questions still need Inkling, and which ones now use a durable graph?",
                    architecture="The calendar and percentage binders can select existing typed graphs. Teaching can also extract explanation clauses and qualify integer operations from ordinary Inkling answers.",
                    baseline=f"Inspect {len(archive)} original desktop events, including {archive_misses} with unrecognized requests. Paired timings use the last historical event with exactly the same prompt.",
                    candidate="Ask the same six questions against the corrected personal ANPM. Inspect the separate empty-store and transfer runs to see what learning required.",
                    method="Match by exact prompt. Record each measured request and its Inkling positions. Changed count inputs and calendar clocks test whether the graph computes again.",
                    result=f"{len(pairs)} of {len(pairs)} corrected personal repeats used ANPM, each with zero Inkling positions. Replaying the entire historical set with Inkling unavailable passed {sealed_passes}/{len(retests)} checks.",
                    limits="These are individual observations from different sessions. The pairs describe routing and wall time; they cannot establish controlled speedups. Scope and answer checks vary by pathway."),
                metrics=[
                    metric("Full history on corrected ANPM", f"{sealed_passes} / {len(retests)}", "One replay per historical ID, using its original instant and reopened personal store. Inkling was unavailable. Cases shows each original decision beside the retest."),
                    metric("Unrecognized original requests", f"{archive_misses} / {len(archive)}", "Individual events in the original personal history, including repeated questions."),
                    metric("Corrected personal repeats using ANPM", f"{len(pairs)} / {len(pairs)}", "The identical prompt from each timing pair. Every corrected repeat evaluated zero Inkling positions."),
                    metric("Count qualification on two admitted graphs", f"{calls} extra calls · {extra_positions} positions",
                           "Two changed-input teacher probes per newly qualified count graph in the isolated study. Foreground answer positions are listed separately under Cases."),
                    metric("Sky and sunset graph", f"{len(sky['whole']['explanation']['node_ids'])} nodes · {len(sky['whole']['explanation']['edges'])} edges",
                           f"{sky['whole']['explanation']['packed_bytes']} bytes for the selected packed graph. The full answer composes three groups. Smaller queries select a subset."),
                    metric("Calendar year boundary", f"{day['tokyo']['answer']} / {day['los_angeles']['answer']}",
                           "Tokyo and Los Angeles, at exactly the same UTC instant. Both used the same persisted tomorrow procedure."),
                    metric("Percentage transfer after recovery", f"{sum(r['mode'] == 'reopened' and positions(r) == 0 for r in pct)} requests",
                           "Reopened the private store between requests, tested new quantities and units, and executed with zero teacher positions.")],
                cases=cases, pairs=pairs, method=[
                    {"label":"Historical evidence","value":f"{ARCHIVE} contains the original desktop events. Each of the six matched rows uses the last exact original spelling, including whitespace."},
                    {"label":"Personal results","value":f"{COUNT}/personal.json, {DAY}/results.json, {SKY}/personal-replay.json and percentage-results.json."},
                    {"label":"Teacher qualification","value":f"{COUNT}/results.json records the first answer and changed-input probe timings separately. The full acquisition wall time includes both. Percentage curves were verified by algebraic identity, and the calendar used GNU date."},
                    {"label":"Failure cases","value":"The count study preserves rejected acquisition attempts for buy. Empty output or multiple plausible results cannot establish a unique operation. The percentage development files preserve early rejected equation-format trials."},
                    {"label":"Timing scope","value":"The two columns are historical and corrected end-to-end observations on a shared system. They were not run consecutively under controlled KV-cache or load conditions."}],
                sources=[ARCHIVE, "all-personal-retests.json", "percentage-results.json", "percentage-unconstrained.json", "percentage-unbounded-grammar.json",
                         "desktop-study.json", "build-desktop-study.py"])


if __name__ == "__main__":
    (HERE / "desktop-study.json").write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n")
