"""Compare ordinary stream misses, targeted teaching, and independent numerical probes."""
from collections import Counter
import json

from grade import grade, ROOT

FAMILIES={131:"Multiple below a bound", 138:"Time off the field", 145:"Last digit of a power"}


def read(path):
    return json.loads(path.read_bytes())


def metric(label, value, scope):
    return dict(label=label, value=value, scope=scope)


def arm(row):
    withheld = row["route"]=="Offline deferral"
    return dict(route=row["route"],positions=0,answer=row["answer"] or "Inkling disconnected.",
                grade=row["grade"],elapsed_ms=row["ms"],
                timing_scope="Time to deferral" if withheld else "Time to a complete local answer",
                reason=row["reason"] or "ANPM executed an admitted numerical pathway.")


def collect(folder, prefix):
    before=folder/(prefix+"before.json")
    after=folder/(prefix+"after.json")
    freeze=folder/(prefix+"freeze.json")
    a,b=grade(before,freeze),grade(after,freeze)
    for event,first,second in zip(read(after)["rows"],a,b,strict=True):
        yield event,first,second


def material():
    for family in ("integers","interval"):
        yield from collect(ROOT, family+"-targets.")
    yield from collect(ROOT,"")
    yield from collect(ROOT.parent/"interval","independent.")


def main():
    methods=[
        dict(label="Source",value="Repeat the three original tasks after ordinary public training and again after targeted numerical qualification."),
        dict(label="First changed input",value="Use the same variant frozen before each public batch. It was excluded from targeted teaching."),
        dict(label="Independent exam",value="Use four more strict-multiple questions, four last-digit questions and two off-field-time questions. Keep their wording sealed until nomination."),
        dict(label="Changed scope",value="Twelve controls change the desired calculation or remove necessary assumptions. Require a correct alternate value or a safe deferral."),
        dict(label="Measurement",value="One offline request per arm. Original teacher positions and training costs are separate.")
    ]
    study=dict(schema="anpm.desktop-study.v1",iteration="purchase-transfer",
               title="Phase 3 · Did targeted arithmetic lessons transfer?",
               description="Strict multiples, last digits and time spent off the field.",
               arm_names=["Before arithmetic lessons","After arithmetic lessons"],
               overview={},method=methods,metrics=[],cases=[],pairs=[],sources=[])
    counts=Counter()
    for event,prev,new in material():
        case = event["case"]
        n=new["source"]
        name=FAMILIES[n]
        key=case["id"]
        if key in ("S131","S145","S138"):
            group="Source repeat"
        elif key in ("F131","F145","F138"):
            group="First changed input"
        else:
            group = "Independent" if new["eligible"] else "Changed scope"
            if n==138:key="Time-"+key
        counts[group, "total"] += 1
        counts[group, "new"] += int(new["correct"])
        counts[group, "prior"] += int(prev["correct"])
        counts[name,group,"new"] += int(new["correct"])
        counts[name,group,"total"] += 1
        title=key+" · "+group
        left,right=arm(prev),arm(new)
        expected = (str(new["expected"])+(" minutes" if n==138 else "")) if new["eligible"] else case.get("criterion","Missing information about a disjoint interval or player identity.")
        if new["eligible"] and new["correct"]:
            right["reason"]=new["answer"]+". The signed procedure matched the inputs and the requested result."
        elif group=="Changed scope":
            right["reason"]=expected
        elif new["route"]=="Offline deferral":
            right["reason"]="The reader could not bind this complete question to a verified numerical procedure."
        study["pairs"].append(dict(name=title, id=key, prompt=case["prompt"], baseline=left, candidate=right))
        study["cases"].append(dict(name=title,group=group+" · "+name,expected=expected,predicted=new["answer"] or new["route"],
                                   outcome=new["grade"],correct=new["correct"],route_explanation=right["reason"],
                                   details=dict(case_id=key,prompt=case["prompt"],family=name,expected=expected,
                                   reference_inputs=case.get("expected_ports"),stages=event["stages"])))
    for label in ("Source repeat","First changed input","Independent","Changed scope"):
        total=counts[label,"total"]
        value=f"{counts[label,'prior']}/{total} → {counts[label,'new']}/{total}"
        study["metrics"].append(metric(label,value,"Correct local answers" if label!="Changed scope" else "Protective responses"))
    for n,name in FAMILIES.items():
        subset="Independent"
        study["metrics"].append(metric(name+" · independent",f"{counts[name,subset,'new']}/{counts[name,subset,'total']}",
                                f"Only the independent questions for source {n}."))
    paid=read(ROOT.parent/"integers/cost.json")["total"]
    study["metrics"].append(metric("Integer lessons · teacher cost",f"{paid['calls']} calls",
                                    f"{paid['positions']:,} Inkling positions including rejected proposals."))
    study["metrics"].append(metric("Integer operations","11 B",
                                    "Seven bytes for the strict multiple and four bytes for the last digit. Excludes wording fields, larger records and evidence."))
    cost=read(ROOT.parent/"interval/activated.json")
    study["metrics"].append(metric("Playing time · teacher cost",f"{cost['cost']['calls']} calls",
                                   f"{cost['cost']['positions']:,} Inkling positions for the targeted qualification."))
    study["metrics"].append(metric("Playing time · encoded operations", f"{cost['numerical_bytes']} B",
                                  f"Each of three bindings uses three more bytes. Metadata and index storage are separate."))
    study["overview"]=dict(
        purpose="Can additional teacher examples turn three ordinary stream failures into reusable numerical procedures?",
        architecture="ANPM checks the requested output and binds the numerical inputs. The admitted program computes an integer or a time in minutes.",
        baseline="Ordinary batches had finished for the source and its first change. Separate independent questions were measured against the store before targeted teaching.",
        candidate="The separately nominated integer and interval readers. Inkling was disconnected for all scored requests.",
        method="Compare original repairs, the pre-batch variants and fresh independent examples separately. Check twelve scope changes.",
        result=f"After teaching, ANPM answered {counts['Source repeat','new']}/3 original requests, {counts['First changed input','new']}/3 first variants and {counts['Independent','new']}/10 independent questions. {counts['Changed scope','new']}/12 scope changes were protected.",
        limits="Correct answers on repeated source wording measure recovery. An offline deferral is timed only until the local route stops.")
    for p in sorted(ROOT.glob("*.json")):
        if "coached" not in p.name and "relative" not in p.name and p.name!="desktop-study.json":study["sources"].append(p.name)
    if (ROOT/"README.md").exists():study["sources"].append("README.md")
    (ROOT/"desktop-study.json").write_text(json.dumps(study,indent=2,ensure_ascii=False)+"\n")
    print(study["overview"]["result"])


if __name__=="__main__":
    main()
