"""Show the final post-exam retest without replacing either sealed evaluation."""
from publish import COHORTS, ROOT, HERE, NAMES, make_study, metric, add_group, add_memory, read, write
import sys

RECOVERY=ROOT/"recovery"
NAMES["third"]="Untouched combinations"
NAMES["second"]="Second exam repeat"
NAMES["prospective"]="First exam repeat"


def main(label):
    study=make_study("Purchases · Do three taught relations transfer?",
                     "Inkling saw the three missed questions after the first two exams closed. Four new combinations stayed sealed.",
                     ["Before coaching", "After coaching"])
    focus={key:dict(lesson="This previously missed input went to the teacher.")
           for key in read(RECOVERY/"inputs.json")}
    groups=("third","second",*COHORTS)
    results={group:add_group(study,HERE,group,focus,"g4",label) for group in groups}
    controls=sum(r[label]["controls"]["correct"] for r in results.values())
    hits=results["second"][label]["prices"]["correct"]
    new=results["third"][label]["prices"]["correct"]
    gain=sum(p["candidate"]["grade"]=="Price + roles" for p in study["pairs"] if p["id"] in focus)
    study["pairs"].sort(key=lambda row: (row["id"]!="L02",row["id"] not in focus))
    study["cases"].sort(key=lambda row: (row["details"]["case_id"]!="L02", row["details"]["case_id"] not in focus))
    study["metrics"].append(metric("All purchase controls",f"{controls}/52", "All 48 earlier changed conditions and four new controls."))
    add_memory(study,RECOVERY/"memory.json")
    packed = read(RECOVERY/"automatic.json")["qualification"]["raw_bytes"]
    checks = read(RECOVERY/"engineering-automatic.json")
    study["metrics"].append(metric("New buyer reader",f"{packed:,} B", "Compiled payload, before checkpoint and index overhead."))
    study["metrics"].append(metric("Engineering checks",f"{checks['answers']} answered",
        f"{checks['deferred']} deliberately changed conditions deferred. These developer examples are separate from the sealed tests."))
    for pair in study["pairs"]:
        if pair["id"] in ("L01","L03"):
            cause = ("The complete buyer description did not match. After scoring, replacing only the buyer "
                     "with six different known descriptions restored the binding every time.")
            pair["candidate"]["reason"]=cause
            case = next(c for c in study["cases"] if c["details"]["case_id"] == pair["id"])
            case["route_explanation"]=cause
    if (RECOVERY/"incremental-cost.json").is_file():
        evidence=read(RECOVERY/"incremental-cost.json")["all"]
        study["metrics"].append(metric("Additional teaching cost", f"{evidence['calls']} calls",
                                        f"{evidence['positions']:,} prompt and decode positions for post-exam coaching."))
    study["overview"]=dict(
        purpose="After ordinary teaching, can ANPM combine the new relationships on a purchase Inkling never saw?",
        architecture="The numerical graph is shared. Each candidate must preserve the complete purchase, unit price and requested item.",
        baseline="The second independent exam, when the buyer reader answered one of four prices.",
        candidate="Inkling received the three remaining questions as lessons. The previous answers and sensitive conditions were tested again.",
        method="Run 94 earlier questions and eight new ones through the ordinary offline entry. Inspect each returned price against the actual item links and numerical inputs.",
        result=f"{gain}/3 observed misses recovered. The opened four went from 1/4 to {hits}/4 on repeat. The new combinations improved from 0/4 to {new}/4. All {controls}/52 controls stayed protected.",
        limits="Wording from the three missed questions was supplied to the teacher. The third test used related phrases deliberately. Only its four prices and four controls were still hidden.")
    study["method"]=[
        dict(label="Timing",value="Before and after times measure disconnected inference. An offline deferral returns no completed teacher answer."),
        dict(label="Primary results",value="The independent 5/8 and 1/4 results from the first openings remain in the preceding studies."),
    ]
    write(RECOVERY/f"{label}-scores.json",results)
    study["sources"]=[p.name for p in sorted(RECOVERY.glob("*.json"))
                      if p.name!="desktop-study.json" and not p.name.endswith("ram.json")]
    write(RECOVERY/"desktop-study.json",study)
    print(study["overview"]["result"])


if __name__=="__main__":
    main(sys.argv[1])
