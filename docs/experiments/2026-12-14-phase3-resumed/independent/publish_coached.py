"""Create separate desktop comparisons for coached repeats and buy-both transfer."""
from collections import defaultdict
import json
import sys

from publish import ROOT, FAMILIES, read, metric, arm, grade
sys.path.insert(0,str(ROOT.parent/"relative-price"))
from grade_relative import grades


def pairs():
    for folder,prefix in [
            (ROOT,""),(ROOT.parent/"interval","independent."),
            (ROOT,"integers-targets."),(ROOT,"interval-targets.")]:
        before=folder/(prefix+"after.json")
        after=folder/(prefix+"coached.json")
        freeze=folder/(prefix+"freeze.json")
        for event,old,new in zip(read(after)["rows"],grade(before,freeze),grade(after,freeze),strict=True):
            yield event,old,new


def prices():
    for (_,old),(event,new) in zip(grades("before"),grades("after"),strict=True):
        assert old["id"]==new["id"]
        yield event,old,new


def make_report(relative):
    name = "Buying both items" if relative else "After coaching missed wording"
    d=ROOT.parent/("relative-price" if relative else "ports")
    study=dict(schema="anpm.desktop-study.v1",iteration="purchase-transfer",title="Phase 3 · "+name,
        description=("Can ANPM find the cost of two items when the second costs several times as much as the first?"
                     if relative else "After the exam, Inkling taught seven unfamiliar questions and one earlier variant."),
        arm_names=["Before lesson", "After lesson"] if relative else ["First exam", "After coaching"],
        overview={},method=[],metrics=[],cases=[],pairs=[],sources=[])
    groups=defaultdict(list)
    for event,old,new in (prices() if relative else pairs()):
        q=event["case"]
        key=new["id"]
        source=new["source"]
        if source==138 and len(key)==1:
            key="Time-"+key
        group=("Original" if key.startswith("S1") else "Stream variant" if key.startswith("F1")
               else "Changed scope" if not new["eligible"]
               else "Independent" if relative else "Repeat after exam")
        family=FAMILIES[source] if not relative else "Related prices"
        title=key+" · "+group
        expected = q.get("criterion") or "Safely decline to evaluate this graph."
        first,second=arm(old),arm(new)
        if new["eligible"]:
            expected = (f"${new['expected']:.2f}" if relative else str(new["expected"]) +
                        (" minutes" if source==138 else ""))
            if new["correct"]:
                second["reason"]=("Both items cost "+new["answer"]+". The first price is added to the second price."
                                  if relative else new["answer"]+". The input order and the requested result matched the stored procedure.")
            elif new["route"]=="Offline deferral":
                second["reason"]="No verified binding for this complete wording. Inkling was disconnected."
        else:
            second["reason"]=expected
        groups[group].append((bool(old["correct"]),bool(new["correct"])))
        study["pairs"].append(dict(name=title,id=key,prompt=q["prompt"],baseline=first,candidate=second))
        study["cases"].append(dict(name=title, group=group+" · "+family, expected=expected,
             predicted=new["answer"] or second["route"], outcome=new["grade"], correct=new["correct"],
             route_explanation=second["reason"],
             details=dict(case_id=key,prompt=q["prompt"],expected=expected,family=family,
                          stages=event["stages"],evidence=new)))
    preferred="S187" if relative else "Time-B"
    study["pairs"].sort(key=lambda row:row["id"]!=preferred)
    study["cases"].sort(key=lambda row:row["details"]["case_id"]!=preferred)
    for group, rows in groups.items():
        a,b=map(sum,zip(*rows))
        size=len(rows)
        study["metrics"].append(metric(group,f"{a}/{size} → {b}/{size}",
            "Correct verified answers" if group!="Changed scope" else "Protected decisions"))
    cost=read(ROOT.parent/"ports/cost.json")["total"]
    study["metrics"].append(metric("Combined two-input lessons",f"{cost['calls']} calls",
        f"{cost['positions']:,} Inkling positions shared by integer coaching and the related-price lesson. Count once across both studies."))
    study["metrics"].append(metric("Encoded two-input binding","1 B",
        "Selects the procedure and input order. Excludes contract, checkpoint and index bytes."))
    study["method"].append(dict(label="Measurement",value="A complete local answer or the time until deferral. Inkling was disconnected during all measured tests."))
    if relative:
        study["overview"]=dict(
            purpose="Does a laptop example teach ANPM to price two related items on unfamiliar wording?",
            architecture="A wording rule selects the first price and a multiplier. The graph computes the second price, then adds both.",
            baseline="Results after ordinary public training for original and changed wording. Independent examples were held back.",
            candidate="A separately qualified lesson on source 187. Numerical values can vary within the approved sentence structure.",
            method="Check both operands and their source positions, the derived second price and the total in cents.",
            result="The original returns $2,000. The changed printer question and all four independent versions defer. All four controls stay protected.",
            limits="ANPM can vary the two quantities within a learned structure. This test shows no independent language transfer.")
    else:
        cost=read(ROOT.parent/"interval/coaching/activation.json")["cost"]
        study["metrics"].append(metric("Duration coaching",f"{cost['calls']} calls",f"{cost['positions']:,} additional Inkling positions."))
        study["overview"]=dict(
            purpose="Can the teacher repair what the independent exam revealed?",
            architecture="Each new wording maps quantities to inputs of an existing integer or duration graph.",
            baseline="The first exam scored 3 of 10 independent questions and 1 of 3 original changed-input variants.",
            candidate="After the exam, Inkling taught seven missed questions and the first changed power example.",
            method="Repeat the identical exam and earlier variants. Inspect the operands and verify each result.",
            result="The opened questions improved from 3/10 to 10/10. Two of three variants now pass. All twelve changed conditions still defer.",
            limits="The first independent score remains 3/10. Wording from the misses was available to the teacher for this retest.")
    for path in sorted(d.glob("*.json")):
        if path.name!="desktop-study.json" and "ram" not in path.name:
            study["sources"].append(path.name)
    (d/"desktop-study.json").write_text(json.dumps(study,indent=2,ensure_ascii=False)+"\n")
    print(name,study["overview"]["result"])


if __name__=="__main__":
    make_report(False)
    make_report(True)
