"""Scored receipts from the final coaching release, distinct from all sealed exams."""
from publish import ROOT, HERE, NAMES, COHORTS, make_study, metric, add_group, add_memory, read, write


def main():
    NAMES.update(third="Third exam repeat",second="Second exam repeat",prospective="First exam repeat")
    output=ROOT/"final-coaching"
    lessons={key: dict(lesson="Inkling taught which buyer owns this entire purchase after the third exam closed.")
             for key in read(output/"inputs.json")}
    study=make_study("Purchases · Final coaching",
                    "The two remaining purchase questions involved a local club and a local school.",
                    ["Before final coaching","After final coaching"])
    scores={k:add_group(study,HERE,k,lessons,"g5","g6") for k in ("third","second",*COHORTS)}
    controls=sum(row["g6"]["controls"]["correct"] for row in scores.values())
    hits=sum(row["g6"]["prices"]["correct"] for row in scores.values())
    assert controls==52 and hits==49
    for rows in ("pairs","cases"):
        study[rows].sort(key=lambda e:(e.get("id") or e.get("details",{}).get("case_id")) not in lessons)
    c=read(output/"incremental-cost.json")["all"]
    size=read(output/"automatic.json")["qualification"]["raw_bytes"]
    study["metrics"] += [
        metric("Changed conditions",f"{controls}/52 protected","Each changed condition tests when the two-item formula does not apply."),
        metric("Additional teacher cost",f"{c['calls']} calls",f"{c['positions']:,} prompt and decode positions for final coaching."),
        metric("New reader",f"{size:,} B","Compiled component only. Excludes index, older generations and evidence."),
    ]
    add_memory(study,output/"memory.json")
    study["overview"]=dict(
        purpose="Can ordinary teacher feedback resolve the last two buyers while protecting every earlier answer?",
        architecture="The same arithmetic graph runs on the total, each quantity and a price that belongs to the other item.",
        baseline="The third independently written test had two correct prices and two deferrals.",
        candidate="The final reader learned purchase relationships from the two missed questions.",
        method="Repeat all 102 opened questions. Check the price, items, quantities and source positions for every numerical answer.",
        result="The last four reached 4/4 on repeat. The 50 purchase questions now return 49 verified prices and one clarification. All 52 controls remain protected.",
        limits="All questions were open during final coaching. The first scores on the three independent exams remain 5/8, 1/4 and 2/4.")
    study["method"]=[
        dict(label="Question with missing information",value="H03 omits what a quoted price covers. A clarification is recorded separately from an answered price."),
        dict(label="Timing",value="Both passes disconnect Inkling. A deferral only measures the time until ANPM asks for help."),
    ]
    write(output/"scores.json",scores)
    study["sources"]=["scores.json","inputs.json","incremental-cost.json","automatic.json","changes-automatic.json"]
    write(output/"desktop-study.json",study)


if __name__=="__main__":
    main()
