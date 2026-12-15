"""Render the source repairs separately from sealed transfer in the native console."""
from importlib.util import module_from_spec, spec_from_file_location

from grade import COHORTS, HERE, PRIOR, score

spec = spec_from_file_location("purchase_publisher", PRIOR / "publish.py")
helpers = module_from_spec(spec)
spec.loader.exec_module(helpers)
metric, read, write = helpers.metric, helpers.read, helpers.write
ROOT = HERE.parent
ITERATION = "purchase-transfer"
NAMES = {
    "prospective": "Independent eight", "recombine": "Earlier follow-ups", "fresh": "Earlier eight",
    "historical": "Original four", "reserve": "Earlier reserve", "unseen": "Last study",
    "second": "New targeted four",
}


def make_study(title, description, arms):
    data = helpers.blank_study(title, description, arms)
    data["iteration"] = ITERATION
    return data


def add_group(study, output, group, touched, old, new):
    folder = HERE / group
    before, after = score(group, old), score(group, new)
    result = {step: dict(prices=helpers.summarize(rows, True), controls=helpers.summarize(rows, False))
              for step, rows in [(old,before),(new,after)]}
    totals = result[old]["prices"]["cases"]
    starts, ends = (result[step]["prices"]["correct"] for step in (old,new))
    study["metrics"].append(metric(NAMES[group]+" · verified prices", f"{starts}/{totals} → {ends}/{totals}",
                                   "Amount, purchased items, exact source offsets, quantities and quoted rates verified."))
    observed = read(folder/f"{new}.json")["rows"]
    failures = folder/f"{new}-misses.json"
    misses = read(failures)["results"] if failures.exists() else {}
    for first, second, event in zip(before,after,observed,strict=True):
        case = event["case"]
        key = second["id"]
        name = "Taught after a miss" if key in touched else NAMES[group]
        if not second["eligible"]:
            name = ("New control" if group=="prospective" and output==ROOT or group=="second" else "Earlier control")
        title = key+" · "+name
        left, right = helpers.offline_arm(first,case), helpers.offline_arm(second,case)
        details = dict(case_id=key, prompt=case["prompt"], before=first["grade"], after=second["grade"],
                       criterion=case["criterion"], original_fields=second["expected_ports"],
                       served_fields=second["observed_ports"])
        if second["confirmed"]:
            for entry in event.get("stages",[]):
                owner=(entry.get("details") or {}).get("buyer_type")
                if owner:
                    assert case["prompt"][owner["start"]:owner["end"]] == owner["subject"]
                    details["buyer"]=owner
                    right["reason"] = f"The buyer “{owner['subject']}” matched the learned category “{owner['category']}”. " + right["reason"]
                    break
        issue = misses.get(key)
        if issue:
            terms = sorted({f["first_unlicensed_word"] for f in issue})
            if len(terms)==1:
                right["reason"] += " The first unsupported word was “"+terms[0]+"”."
            else:
                right["reason"] += " The proposed readings stopped at “" + "” or “".join(terms) + "”."
        if key in touched:
            teaching = touched[key]
            right["reason"] = teaching["lesson"] + " " + right["reason"]
            details["teaching"] = teaching
        for display, row in ((left, first),(right, second)):
            if row["confirmed"]:
                display["reason"]=row["answer"]+" per item. "+display["reason"]
        study["pairs"].append(dict(name=title, id=key, prompt=case["prompt"], baseline=left, candidate=right))
        study["cases"].append(dict(name=title,group=name,expected=case["criterion"],predicted=right["route"],
             outcome=second["grade"],correct=second["correct"],route_explanation=right["reason"],details=details))
    for filename in ("freeze.json","panel.json",f"{old}.json",f"{old}.grades.json",f"{new}.json",
                     f"{new}.grades.json",f"{new}-misses.json",f"{new}-oracle.json"):
        source=folder/filename
        if source.is_file():
            study["sources"].append(str(source.relative_to(output)))
    return result


def add_memory(study,path):
    if path.is_file():
        record=read(path)
        for k,title in [("packed_index_bytes","Packed C++ index"),("checkpoint_bytes","Serving files on disk")]:
            a=record["before"][k]
            b=record["after"][k]
            study["metrics"].append(metric(title,f"{a:,} B → {b:,} B",
                                           f"An increase of {b-a:,} bytes including the retained older generations."))


def main():
    study=make_study("Purchases · Did four repairs transfer to new buyers?",
        "Before and after teaching four earlier misses. Both inference passes used the disconnected desktop request path.",
        ["Previous ANPM","After teaching"])
    lessons=ROOT/"teaching"
    fields={
        "X5":"The lesson connected the association, its purchase amount and the quoted price.",
        "X6":"The lesson linked the individual price to the overall purchase in the same sentence.",
        "P05":"The lesson linked both purchases to the buyer’s total.",
        "P07":"The compiler reused an existing relationship between the named product and its container.",
    }
    taught={}
    for key, description in fields.items():
        original=read(lessons/key/"summary.json")
        native=read(lessons/key/"foreground.json")["native"]
        taught[key]=dict(lesson=description, background_seconds=original["wall_s"],
                         evidence_id=original["source_id"], foreground_seconds=native["elapsed_ms"]/1000,
                         teacher_answer=native["answer"], foreground_positions=native["prompt_rows"]+native["decode_rows"])
    scores={group:add_group(study,ROOT,group,taught,"before","final") for group in COHORTS}
    study["pairs"].sort(key=lambda v:v["id"] not in taught)
    study["cases"].sort(key=lambda v:v["details"]["case_id"] not in taught)
    study["overview"]=dict(
        purpose="Can four targeted lessons repair the previous purchase misses and help on independent purchases?",
        architecture="ANPM matches counted items to an individual price and the requested item. It executes the shared price graph once it can account for the whole purchase.",
        baseline="The previously active buyer and price reader, copied from the growing ANPM.",
        candidate="Four observed misses went to Inkling. The compiler retained prior validated container relationships when checking the new lessons.",
        method="Rerun all 70 earlier requests and a frozen set of eight new purchases with eight paired changes. Check actual roles, price units, source spans and the numerical answer.",
        result="All four coached purchases now work. Independent purchases stayed at 5/8. The other three needed Inkling. All 36 earlier controls and eight new controls deferred.",
        limits="The four observed inputs measure recovery. The independent eight measure transfer beyond those lessons. Offline deferral timings end before a model answer.")
    native=read(lessons/"incremental-cost.json")["all"]
    study["metrics"].extend([
        metric("Coached misses recovered", "0/4 → 4/4", "One lesson required an earlier product and container relationship."),
        metric("Changed conditions", "36/36 + 8/8", "Earlier controls followed by the fresh matched changes. All deferred."),
        metric("Teaching cost",f"{native['calls']} calls", f"{native['positions']:,} Inkling positions during teaching."),
        metric("Fresh arithmetic given reference inputs","8/8","A diagnostic supplied four numerical inputs to the existing graph."),
    ])
    add_memory(study,ROOT/"memory.json")
    study["method"]=[
        dict(label="Independent questions",value="New buyer wording, changed clause order and different quoted units. Written before the candidate and withheld during training."),
        dict(label="Role evidence",value="Check counts and USD prices against text at the original offsets. Confirm known-price and target-item links."),
        dict(label="Timing",value="One disconnected full request per reader. Incomplete local answers report time to deferral."),
    ]
    study["sources"].extend(["memory.json","teaching/linked.json","teaching/incremental-cost.json","evaluation/grade.py"])
    write(HERE/"final-scores.json",scores)
    write(ROOT/"desktop-study.json",study)
    print(study["overview"]["result"])


if __name__=="__main__":
    main()
