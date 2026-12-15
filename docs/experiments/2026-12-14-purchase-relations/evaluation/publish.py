"""Build the two native study views from frozen ordinary first turns and matched control runs."""
from decimal import Decimal
import json
from pathlib import Path
import sys

from grade import COHORTS, HERE, score

ROOT = HERE.parent
TITLES = {
    "reserve": "Previous eight misses",
    "unseen": "Untouched fresh purchases",
    "fresh": "Earlier eight purchases",
    "historical": "Original receipt questions",
}


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def metric(label, value, scope):
    return dict(label=label, value=str(value), scope=scope)


def blank_study(title, description, arms):
    return dict(schema="anpm.desktop-study.v1", iteration="purchase-relations",
                title=title, description=description, overview={}, arm_names=arms,
                method=[], cases=[], pairs=[], metrics=[], sources=[])


def why(row, case):
    if row["confirmed"]:
        owner = row["observed_ports"]["values"]
        amount = Decimal(owner["known_price_cents"]) / 100
        total = Decimal(owner["total_cents"]) / 100
        return (f"The purchase totals ${total:.2f}. ANPM subtracted {owner['known_count']} × "
                f"${amount:.2f} for {owner['known_item']} and divided the remainder among "
                f"{owner['target_count']} {owner['target_item']}.")
    if row["grade"].startswith("Local clarification"):
        return "ANPM requested confirmation of the amount covered by the purchase."
    if row["route"] == "local":
        return row["grade"]
    if row["eligible"]:
        return "ANPM could not verify a complete purchase with one known price and one requested price."
    return "ANPM declined the purchase calculation. The evaluator checked this change. " + case["criterion"]


def offline_arm(row, case):
    local = row["route"] == "local"
    display = {"Correct amount and observed roles": "Price + roles",
               "Protected deferral": "Safe deferral",
               "Local clarification; numerical answer pending": "Clarification"}
    return dict(route="ANPM only" if local else "Offline deferral",
                grade=display.get(row["grade"], row["grade"]), positions=0, elapsed_ms=row["ms"],
                timing_scope="One full request" if local else "Time to deferral with Inkling disconnected",
                reason=why(row, case),
                answer=row["answer"] or "No answer was returned. Inkling was disconnected.")


def summarize(grades, eligible):
    retained = [r for r in grades if r["eligible"] == eligible]
    return dict(cases=len(retained),
                correct=sum(r["confirmed"] if eligible else r["correct"] for r in retained),
                numeric=sum(r["correct"] for r in retained) if eligible else 0,
                clarifications=sum("clarification" in r["grade"].lower() for r in retained),
                deferrals=sum(r["route"] == "deferred" for r in retained))


def add_cohort(study, sub, arm):
    folder = HERE / sub
    label = TITLES[sub]
    before, after = score(sub, "before"), score(sub, arm)
    result = {kind: dict(before=summarize(before, eligible), after=summarize(after, eligible))
              for kind, eligible in [("prices", True), ("controls", False)]}
    n = result["prices"]["before"]["cases"]
    b, a = [result["prices"][p]["correct"] for p in ("before", "after")]
    study["metrics"].append(metric(label, f"{b}/{n} → {a}/{n}", "Correct unit price with verified items, amounts and source spans."))
    raw = read(folder / f"{arm}.json")
    diag_path = folder / f"{arm}-diagnostic.json"
    diag = {v["id"]: v for v in read(diag_path)} if diag_path.exists() else {}
    misses_file = folder / f"{arm}-misses.json"
    misses = read(misses_file)["results"] if misses_file.exists() else {}
    for x, y, t in zip(before, after, raw["rows"], strict=True):
        c = t["case"]
        prefix = {"reserve":"Earlier miss", "unseen":"Fresh", "historical":"Original", "fresh":"Regression"}[sub]
        kind = "price" if y["eligible"] else "changed condition"
        name = f"{prefix} · {y['id']} · {kind}"
        local = offline_arm(y, c)
        mode = diag.get(y["id"], {}).get("lane")
        if mode == "semantic_relations":
            local["reason"] = "ANPM joined learned purchase facts. " + local["reason"]
        if misses.get(y["id"]):
            words = sorted({row["first_unlicensed_word"] for row in misses[y["id"]]})
            local["reason"] += " The first unsupported wording included “" + "”, “".join(words) + "”."
        study["pairs"].append(dict(id=y["id"], name=name, prompt=c["prompt"],
                                   baseline=offline_arm(x, c), candidate=local))
        details = dict(case_id=y["id"], prompt=c["prompt"], answer=y["answer"] or "Needs Inkling",
                       before=x["grade"], after=y["grade"], role_check=y["role_grade"],
                       expected_inputs=y["expected_ports"], bound_inputs=y["observed_ports"],
                       execution_route=t["variant"], trace_reason=t["reason"])
        if y["id"] in diag:
            details["clause_audit"] = diag[y["id"]]
        study["cases"].append(dict(name=name, group=label if y["eligible"] else label + " · controls",
                                   expected=c["criterion"], predicted=local["route"], correct=y["correct"],
                                   outcome=y["grade"], route_explanation=local["reason"], details=details))
    for file in ("panel.json", "freeze.json", "before.json", "before.grades.json",
                 f"{arm}.json", f"{arm}.grades.json", f"{arm}-diagnostic.json", f"{arm}-oracle.json", f"{arm}-misses.json"):
        if (folder/file).exists():
            study["sources"].append(str((folder/file).relative_to(ROOT)))
    return result


def add_matched(study, arm):
    folder = ROOT / "matched"
    title = "How long did each route take to answer?"
    matched = blank_study(title, "Identical purchases with Inkling alone and ANPM alone.",
                          ["Inkling alone", "ANPM alone"])
    matched["overview"] = dict(
        purpose="Measure the same complete question on each route.",
        baseline="Ask Inkling twice with ANPM bypassed. Count the second wall time.",
        candidate="Warm the reader once. Count the median of five ANPM requests with Inkling disconnected.",
        method="Select the first newly solved input in each panel. If only prior successes exist, label the first of those as a retained result.",
        limits="Few selected requests and unequal repetition counts. Inkling can include explanatory text alongside the price.")
    graded = read(folder/"native-grades.json") if (folder/"native-grades.json").exists() else {}
    for sub in ("reserve", "unseen"):
        direct = folder/f"{arm}-{sub}-inkling.json"
        saved = folder/f"{arm}-{sub}-offline.json"
        if not direct.exists() or not saved.exists():
            continue
        native, local = read(direct), read(saved)
        assert native["case"] == local["case"]
        row = native["rows"][1]
        run = row["run"]
        c = native["case"]
        name = f"{c['id']} · {TITLES[sub]}" + (" · retained" if not local["newly_solved"] else "")
        cached = run["engine_timings"]["cache_n"]
        status = graded.get(c["id"], "See answer")
        teacher = dict(route="Inkling only", grade=status, positions=run["prompt_rows"]+run["decode_rows"],
                       elapsed_ms=row["wall_ms"], answer=run["answer"],
                       reason=f"ANPM bypassed. This call reused {cached} cached prompt positions.",
                       timing_scope="Second identical bypass, wall time")
        control = next(v for v in score(sub, arm) if v["id"]==c["id"])
        answer = dict(offline_arm(control, c), elapsed_ms=local["median_ms"],
                      timing_scope="Median of five warm local requests")
        matched["pairs"].append(dict(id=c["id"],name=name,prompt=c["prompt"],baseline=teacher,candidate=answer))
        matched["cases"].append(dict(name=name,group=TITLES[sub], expected=c["criterion"],predicted=status,
                                     correct=status=="Correct price",details=dict(case_id=c["id"],prompt=c["prompt"],
                                     inkling_answer=run["answer"],local_answer=control["answer"],native_prompt_positions=run["prompt_rows"],
                                     native_decode_positions=run["decode_rows"],cached_prompt_positions=cached)))
        ms, seconds = local["median_ms"], row["wall_ms"]/1000
        result = metric(name, f"{seconds:.3f} s / {ms:.3f} ms", "Inkling-only wall time and median ANPM-only wall time.")
        matched["metrics"].append(result)
        study["metrics"].append(result)
        matched["sources"].extend([direct.name, saved.name])
        study["sources"].extend(["matched/"+direct.name, "matched/"+saved.name])
    if matched["pairs"]:
        if graded:matched["sources"].append("native-grades.json")
        matched["overview"]["result"] = "  ".join(v["label"]+"  "+v["value"] for v in matched["metrics"])
        write(folder / "desktop-study.json", matched)


def main(arm):
    study = blank_study("Does ANPM recognize a new two-item purchase?",
                        "Compare the previous reader with the new one on the same purchases. All paired questions were asked offline.",
                        ["Previous reader", "New reader"])
    groups = {sub: add_cohort(study, sub, arm) for sub in COHORTS}
    old_safe = sum(groups[g]["controls"]["after"]["correct"] for g in COHORTS if g != "unseen")
    new_safe = groups["unseen"]["controls"]["after"]["correct"]
    study["metrics"] += [
        metric("Earlier changed conditions", f"{old_safe}/22", "Protective decisions across the three unchanged historical files."),
        metric("New changed conditions", f"{new_safe}/8", "Protective decisions on the paired, unseen changes."),
    ]
    rescued = groups["reserve"]["prices"]["after"]["correct"]
    before = groups["unseen"]["prices"]["before"]["correct"]
    count = groups["unseen"]["prices"]["after"]["correct"]
    study["overview"] = dict(
        purpose="Can ANPM recognize the item a price belongs to and reuse the receipt calculation on unfamiliar wording?",
        architecture="A language reader connects the stated total, two counted goods, one quoted price and the requested item to the admitted arithmetic graph.",
        baseline="A frozen copy of the growing ANPM from the end of the previous experiment.",
        candidate="A separately opened snapshot of the nominated reader, through the ordinary desktop inference entry.",
        method="Evaluate all 42 earlier requests and 16 new ones written before nomination. Require exact USD amounts, source offsets and matching item identities.",
        result=f"Previous misses went from 0 to {rescued} of 8. Fresh purchases went from {before} to {count} of 8. Controls protected {old_safe}/22 historical and {new_safe}/8 fresh requests.",
        limits="The earlier eight misses are now development examples. The fresh eight were withheld from the developers and teacher. Offline deferrals end before an Inkling answer.")
    study["method"] = [
        dict(label="Numerical correctness", value="Compare the unit price to a reference calculated independently in integer cents."),
        dict(label="Reading the receipt", value="Verify the original number and item spans, quoted unit, known price, quantities, full total and requested item."),
        dict(label="Changed conditions", value="A valid protective response can defer, clarify a specified ambiguity or answer a predefined alternative target."),
        dict(label="Timing", value="Each pair is one offline run per reader. The companion timing study compares two completed answers on the same input."),
    ]
    for sub in ("reserve","unseen"):
        check = HERE/sub/f"{arm}-oracle.json"
        if check.is_file():
            data = read(check)["rows"]
            study["metrics"].append(metric(TITLES[sub]+" · arithmetic alone", f"{sum(r['correct'] for r in data)}/{len(data)}",
                "Output from the persisted graph when the evaluator supplies its four numerical inputs."))
    old, new = [read(HERE/f"{name}-checkpoints.json") for name in ("before", arm)]
    study["metrics"].append(metric("Serving checkpoint files", f"{old['checkpoint_file_bytes']:,} B → {new['checkpoint_file_bytes']:,} B",
                                   "Total sizes of top-level .apm files on disk."))
    sizes = [HERE/f"{name}-reader.json" for name in ("before", arm)]
    if all(p.exists() for p in sizes):
        old, new = (read(path) for path in sizes)
        study["metrics"].append(metric("Compressed purchase reader", f"{old['reader_bytes']:,} B → {new['reader_bytes']:,} B",
            f"The receipt calculation uses {new['postfix_bytes']} bytes of instructions. Reader size is the compressed generation payload."))
        study["sources"].extend([str(p.relative_to(ROOT)) for p in sizes])
    memory = ROOT / "memory.json"
    if memory.is_file():
        active = read(memory)
        start, end = (active[phase]["packed_index_bytes"] for phase in ("before","after"))
        study["metrics"].append(metric("Packed C++ serving index", f"{start:,} B → {end:,} B",
            f"{end-start:,} added bytes. The previous reader is still present. Excludes process overhead and the teacher evidence archive."))
        study["sources"].append("memory.json")
    costs = ROOT / "acquisition/study-native-census.json"
    if costs.exists():
        totals = read(costs)["totals"]["all"]
        study["metrics"].append(metric("Metered Inkling training", f"{totals['calls']:,} calls",
            f"{totals['prefill_positions']:,} prompt and {totals['decode_positions']:,} decode positions. Matched inference times are measured separately."))
        study["sources"].append(str(costs.relative_to(ROOT)))
    for path in ("README.md", "teaching-cost.json", "evaluation/README.md", "evaluation/grade.py",
                 "evaluation/before-checkpoints.json", f"evaluation/{arm}-checkpoints.json"):
        if (ROOT/path).is_file():
            study["sources"].append(path)
    diagnosis = HERE/"unseen"/f"{arm}-diagnostic.json"
    if diagnosis.is_file():
        recovered = {g["id"] for g in score("unseen",arm) if g["confirmed"]} - {
            g["id"] for g in score("unseen","before") if g["confirmed"]}
        served = sum(x["id"] in recovered and x["lane"] == "semantic_relations" for x in read(diagnosis))
        study["metrics"].append(metric("Fresh answers from learned relations", f"{served} of {len(recovered)} gains",
                "In each credited gain the old reader deferred. The new trace attributes the verified answer to the relation reader."))
    if (ROOT / "reader/sealed-production.json").exists():
        study["sources"].append("reader/sealed-production.json")
    add_matched(study, arm)
    write(ROOT/"desktop-study.json",study)
    write(HERE/f"{arm}-scores.json", groups)
    print(study["overview"]["result"])


if __name__ == "__main__":
    main(sys.argv[1])
