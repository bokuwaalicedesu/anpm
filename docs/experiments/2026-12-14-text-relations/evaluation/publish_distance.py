"""Compare the three-input separation lesson on source, variant, fresh questions and controls."""
from distance import FOLDER, read, write
from publish import D, metric, report
import sys


def study(old, new, output):
    crossed = output == "distance-linked"
    fresh = output == "distance-transfer" or crossed
    path = FOLDER.with_name("distance-combine" if crossed else "distance-last") if fresh else FOLDER
    unseen=old=="before"
    title="Two travelers · " + ("First independent exam" if unseen else "Retest after coaching")
    if fresh:
        title = "Two travelers · Independent wording after coaching"
    data=report(title, "How far apart are two people moving in the same or in opposite directions?",
                ["Before lesson","After lesson"] if unseen else ["First exam","After coaching"])
    if fresh:
        data['arm_names'] = ["First reader", "After coaching"]
    prior=read(path/(old+".grades.json"))
    after=read(path/(new+".grades.json"))
    assert len(prior)==len(after)==(8 if fresh else 10)
    totals={}
    for before,now in zip(prior,after,strict=True):
        key=now["id"]
        source=now["question"]
        assert before["question"]==source
        expected=source["expected"]
        if expected is None:
            group="Scope control"
            want=source["criterion"]
        else:
            group=("Source" if key=="S194" else "Stream variant" if key=="F194" else
                   "Independent" if unseen else "Opened exam")
            want=f"{expected} "+("miles" if source["unit"]=="mile" else "km")
        counts=totals.setdefault(group,[0,0,0])
        counts[0]+=bool(before["correct"])
        counts[1]+=bool(now["correct"])
        counts[2]+=1
        def arm(row):
            used=row["local"]
            reason=(source["criterion"] if expected is None else "The three quantities or the complete sentence did not match an approved reading.")
            if used:
                if row["correct"] and expected is not None:
                    method="Add the two speeds" if source["direction"]=="opposite" else "Take the absolute difference of the speeds"
                    reason=method+", then multiply by the shared time."
                else:
                    reason="The answer failed a distance, source position or role check."
            return dict(route="ANPM only" if used else "Offline deferral", elapsed_ms=row["ms"],positions=0,
                grade=row["grade"],answer=row["answer"] or "Inkling disconnected.",
                timing_scope="Offline time until completion or deferral",reason=reason)
        left,right=arm(before),arm(now)
        name=key+" · "+group
        data["pairs"].append(dict(id=key,name=name,prompt=source["prompt"],baseline=left,candidate=right))
        data["cases"].append(dict(name=name,group=group,expected=want,predicted=now["answer"] or "Needs Inkling",
                    correct=now["correct"],outcome=now["grade"], route_explanation=right["reason"],
                    details=dict(prompt=source["prompt"],case_id=key,actual=now["observation"],checks=now["checks"])))
    for name,(a,b,n) in totals.items():
        data["metrics"].append(metric(name,f"{a}/{n} → {b}/{n}","Verified responses or protected deferrals."))
    initial="Independent" if unseen else "Opened exam"
    source_result = "" if fresh else f"Original {totals['Source'][1]}/1. Paired variation {totals['Stream variant'][1]}/1. "
    data["overview"]=dict(
        purpose="Can ANPM learn from a public motion question to handle a common elapsed time and the rates of two travelers?",
        architecture="A wording-specific rule assigns three numbers to a compact arithmetic graph.",
        baseline="The growing memory before targeted math teaching." if unseen else "The same questions on the first reader.",
        candidate="Qualified lessons on how to combine the two rates and the time.",
        method="Separate the original and changed public inputs from four additional questions and four scope controls.",
        result=source_result+f"{initial} {totals[initial][1]}/4. Controls protected {totals['Scope control'][1]}/4.",
        limits="Exact numbers, units and input roles must match. Additional literal phrasings may still need teacher assistance.")
    if fresh:
        data["overview"].update(
            baseline="The first motion and savings reader.",
            candidate="Additional wording taught after the first exam.",
            method="Score four more questions and four paired controls. These are separate from the first exam and its coached repeat.")
    data["method"]=[
        dict(label="Direction matters",value="Two travelers leave the same place together. Separation depends on whether they travel in the same or opposite directions."),
        dict(label="Checks",value="Validate the numerical answer, unit, source spans and ordered formula. Decline when position, start time, elapsed time or direction is unspecified."),
        dict(label="Time",value="A deferred request measures the time required to ask for help. Inkling was disconnected for all scored calls."),
    ]
    if unseen and not fresh:
        data["pairs"].sort(key=lambda row:row["id"]!="S194")
        data["cases"].sort(key=lambda row:row["details"]["case_id"]!="S194")
    if not unseen:
        data["overview"]["limits"] = "The four questions in the opened exam supplied extra teaching after their original scores. See the independent wording after coaching study for another four questions."
        data["method"].append(dict(label="Extra teaching", value="Only the text of the four missed independent questions was released. Inkling proposed the roles without the examiner’s answers or controls."))
    out=D/output
    out.mkdir(exist_ok=True)
    write(out/"evidence.json",dict(before=prior,after=after,panel=read(path/"freeze.json")))
    data["sources"].append("evidence.json")
    cost=D/"public/induction/acquisition.json"
    if unseen and not fresh and cost.is_file():
        source=read(cost)
        c=source["summary"]
        checks=source["checks"]
        memory=read(D/"public/induction/activation.json")
        data["metrics"] += [
            metric("Teaching across three topics",f"{c['calls']} calls · {c['positions']:,} positions",
                "Motion and savings were admitted. The energy lesson was withheld."),
            metric("ANPM memory for stored pathways",f"{memory['before']['resident_bytes']:,} B → {memory['after']['resident_bytes']:,} B",
                "Before and after adding the motion and savings lessons to the continuing store."),
            metric("Changed numbers only", f"{checks['correct']}/24", "Developer checks of motion and savings. These are separate from the independent wording test."),
            metric("Developer controls", f"{checks['controls_deferred']}/16", "Withhold under changed assumptions."),
        ]
        data["method"].append(dict(label="Shared calculations",value="The savings and motion questions used the same five-byte programs. The separate language records map each quantity to its input. The energy rule failed to align the teacher’s alternate wording."))
        write(out/"teaching.json",dict(totals=c,checks=checks,by_arm=source["by_arm"]))
        data["sources"].append("teaching.json")
    if not unseen:
        cost_path=D/"public/induction/coaching"
        raw=read(cost_path/"acquisition.json")
        c=raw["summary"]
        check=raw["checks"]
        memory=read(cost_path/"activation.json")
        data["metrics"] += [
            metric("Coaching after the exam",f"{c['calls']} calls · {c['positions']:,} positions",
                "Additional examples covering the wording of four questions."),
            metric("ANPM memory for stored pathways",f"{memory['before']['resident_bytes']:,} B → {memory['after']['resident_bytes']:,} B",
                "Adds language lessons. Both five-byte arithmetic programs are reused."),
            metric("New quantities on taught language",f"{check['correct']}/24",
                "Developer checks use the same wording with changed values."),
            metric("Additional scope controls",f"{check['controls_deferred']}/16",
                "Developer checks under different conditions."),
        ]
        write(out/"teaching.json",dict(totals=c,checks=check,unit_check=read(path/"unit-audit.json")))
        data["sources"].append("teaching.json")
    if crossed:
        base=D/"public/induction/factoring/live"
        checks=read(base/"checks.json")
        memory=read(base/"activation.json")
        data["title"]="Two travelers · Learned statements and questions combined"
        data["arm_names"]=["Match entire request", "Match separate parts"]
        data["overview"].update(
            purpose="Can ANPM answer when the statement and the question come from different examples?",
            architecture="Require a complete description of the journey, a compatible question and a matching time and rate unit.",
            baseline="The earlier reader required one complete verified request.",
            candidate="Use a statement, question and unit borrowed from different compatible lessons.",
            method="Run both readers through the ordinary conversation path offline. All four combinations use changed quantities. The separate standalone test came first.",
            result="0/4 → 4/4 recombinations. All four changed-condition controls deferred. The other four new travel questions still scored 0/4.",
            limits="These descriptions and questions are familiar individually. Results on wholly new language are shown separately.")
        for x in data["cases"]+data["pairs"]:
            x["name"]=x["name"].replace("Independent","Recombination")
            if x.get("group")=="Independent":
                x["group"]="Recombination"
        data["metrics"][0]["label"]="Recombinations"
        c=checks["evidence"]
        data["metrics"] += [
            metric("Extra model work",f"{c['native_calls']} calls · {c['positions']:,} positions","Check compatibility across separate lessons."),
            metric("Extra retained RAM",f"{memory['after']['resident_bytes']-memory['before']['resident_bytes']:,} B",
                   "Includes 713 bytes of compressed evidence about compatible parts."),
            metric("Developer checks",f"{checks['correct']}/72","Combinations and earlier examples from the lessons."),
            metric("Developer controls",f"{checks['controls_deferred']}/393","Known tests with different conditions."),
        ]
    write(out/"desktop-study.json",data)


if __name__=="__main__":
    study(*sys.argv[1:])
