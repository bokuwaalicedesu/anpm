"""Create evidence-backed native views. Initial exams and coached arms have different names."""
from pathlib import Path
import sys

from grade import read, write, HERE, D, score, summarize


def metric(label, value, scope):
    return dict(label=label, value=value, scope=scope)


def explanation(row, case, reasons):
    if not row["eligible"]:
        return case["criterion"]
    if row["correct"]:
        evidence=row["evidence"]
        a,b=evidence["span"]
        order=("first","second")[evidence["index"]]
        acted = ("The teacher rechecked this event one question at a time. " if evidence.get("isolated_review") else "")
        return (acted + f"The question asks for the {case['role']}. "
                f"Codes Q{evidence['question_bit']} and E{evidence['event_bit']} select {row['answer']}, the {order} name "
                f"at [{a}, {b}) in the original input.")
    if row["local"]:
        return "The local answer or reported character positions failed the reference check."
    return reasons.get(row["id"],"No certified reading of this question and event was available.")


def arm(row,case,reasons):
    served=row["local"]
    return dict(route="ANPM only" if served else "Offline deferral",elapsed_ms=row["ms"],
                positions=0, grade=row["grade"],reason=explanation(row,case,reasons),
                timing_scope="Time through local answer" if served else "Time until the system needed Inkling",
                answer=row["answer"] if served else "Inkling disconnected.")


def report(title,description,arms):
    return dict(schema="anpm.desktop-study.v1",iteration="text-relations",title=title,description=description,
                arm_names=arms,method=[],metrics=[],pairs=[],cases=[],sources=[])


def collect(study,group,prior,new):
    source=HERE/group
    cases=read(source/"panel.json")
    left,right=score(source,prior),score(source,new)
    reasons={}
    for side in (prior,new):
        path=source/(side+".reasons.json")
        reasons[side]=read(path) if path.is_file() else {}
    for a,b,c in zip(left,right,cases,strict=True):
        name=b["id"]+" · "+(c["role"].capitalize() if b["eligible"] else "Scope control")
        cohort=c["domain"] if b["eligible"] else c["domain"]+" · boundary"
        question=c["prompt"]
        before,after=arm(a,c,reasons[prior]),arm(b,c,reasons[new])
        expected=(f"{c['expected']} at [{c['span'][0]}, {c['span'][1]})" if b["eligible"] else c["criterion"])
        study["pairs"].append(dict(id=b["id"],name=name,prompt=question,baseline=before,candidate=after))
        study["cases"].append(dict(name=name,group=cohort,predicted=b["answer"] or "Needs Inkling",
            expected=expected,outcome=b["grade"],correct=b["correct"],route_explanation=after["reason"],
            details=dict(case_id=c["id"],prompt=question,reference=c,observed=b["evidence"],checks=b["checks"])))
    for domain in ("File transfer","Sporting contest"):
        def hits(rows):
            eligible=[x for x in rows if x["eligible"] and x["group"]==domain]
            return f'{sum(x["correct"] for x in eligible)}/{len(eligible)}'
        study["metrics"].append(metric(domain,hits(left)+" → "+hits(right),
                        "Exact name and character range plus both participants and their order verified."))
    a,b=summarize(left),summarize(right)
    study["metrics"].append(metric("Protected controls",f"{b['declined']}/{b['controls']}",
                 "No name returned on these changed conditions or requests for different information."))
    study["metrics"].append(metric("Wrong or unverified responses",str(len(b["error_or_unsafe"])),
                 "Includes incorrect names or ranges and any local response to a control."))
    measured = source/(new+".measurements.json")
    if measured.is_file():
        info=read(measured)
        stages=info["by_stage"]
        readers=info["readers"]
        study["metrics"].append(metric("Readers → name selection tables",
                 f"{len(readers)} → {len(set(m['table'] for m in readers))}",
                 "Separate readers can call the same one-byte table. Contracts, links and language rules add to memory use."))
        extension=sum(r["evidence"].get("slot")!=r["evidence"].get("parent",r["evidence"].get("slot"))
                      for r in right if r["local"] and r["correct"])
        study["metrics"].append(metric("Answers through a later language lesson",str(extension),
                 "Eligible answers that used an extension of the original reader."))
        for key,reason in [("format","The grammar or names did not pass the input checks"),
                           ("question","Only the question was unfamiliar"),
                           ("event","Only the event was unfamiliar"),("both","Both were unfamiliar"),
                           ("different","No compatible pair of known parts"),
                           ("rejected","Declined after matching both parts")]:
            if stages.get(key):
                study["metrics"].append(metric(reason,str(stages[key]),
                         "Analysis of the eligible questions on the same disconnected checkpoint."))
    return a,b


def publish(group,prior,new,mode):
    folder=D if mode=="first" else D/mode
    folder.mkdir(exist_ok=True)
    assert group in ("first","last","verbal")
    unseen=mode in ("first","reserve","verbal")
    first=mode=="first"
    title=("Text questions · First independent exam" if first else
           "Text questions · Additional language check" if mode=="verbal" else
           "Text questions · Independent four after coaching" if unseen else
           "Text questions · Retest after coaching" if group=="first" else
           "Text questions · Repeat of the final four")
    description="Find a person’s name in one sentence about a file transfer or a sporting result."
    study=report(title,description,["Before teaching" if prior=="before" else "Earlier ANPM",
                    "Qualified reader" if unseen else "After coaching"])
    a,b=collect(study,group,prior,new)
    p=(f"Start with {a['verified']}/{a['eligible']} local answers. "
       f"Finish with {b['verified']}/{b['eligible']} verified names and "
       f"{b['declined']}/{b['controls']} safe deferrals on the controls.")
    study["overview"]=dict(
        purpose="Can ANPM work out which person the question asks for and copy the right name from the evidence?",
        architecture="One code describes the question and another the event. A table selects the first or second name in the sentence.",
        baseline="ANPM before either text lesson was taught." if prior=="before" else "The earlier reader on the same questions.",
        candidate=("Inkling taught the two relationships before the exam opened."
                   if unseen else "Inkling reviewed missed wording after the first test."),
        method="Run both passes with Inkling disconnected. Require the precise answer and its exact character range. Change the condition or goal in a paired control.",
        result=p, limits=("The questions were hidden until selection. The setting is limited to two people and one sentence."
                          if unseen else "This retest uses exposed questions. First-contact scores remain in the independent studies."))
    if mode=="reserve":
        study["overview"]["candidate"] = "Two original lessons plus seven readers for wording that was missed on the first exam."
        study["overview"]["limits"] = "The only local answer used the original file reader’s verb substitution. It did not require the seven coached lessons."
    if mode in ("recheck", "verbal"):
        failed=read(HERE/group/"reviewed.grades.json")["summary"]
        study["metrics"].append(metric("Intermediate packaging error",
            f"{failed['verified']}/{failed['eligible']}", "A local script imported an earlier teaching program. Neither rechecked phrase was installed."))
        count=sum(1 for x in score(HERE/group,new) if x["evidence"].get("isolated_review"))
        study["metrics"].append(metric("Rechecked event used", str(count), "Served from a formerly withheld event after reviewing separate questions."))
        study["arm_names"]=["After coaching","After rechecking"]
        study["overview"]["candidate"]="Verify two formerly withheld event descriptions individually, then apply those facts in the original topic readers."
        study["overview"]["limits"]="The first recheck package imported an older module. The corrected package was tested after these questions were open."
        if mode=="recheck":
            study["title"]="Text questions · Recheck the earlier four"
            study["overview"]["method"]="Repeat the four already opened questions and their controls. The earlier independent score remains separate."
    if mode=="verbal":
        study["overview"]["baseline"]="The qualified reader after the seven additional lessons."
        study["overview"]["candidate"]="Corrected package after the first scoring. Rechecked event phrases come from earlier teacher proposals."
        study["overview"]["method"]="Keep the previous exams intact. Compare both readers on six new questions and six separate boundary changes."
    study["method"]=[
        dict(label="Who is who?",value="The file questions ask who supplied or received the file. The contest questions ask who won or lost."),
        dict(label="How to read a position",value="Character positions start at zero and count from the start of the question. The second number points just beyond the name."),
        dict(label="What the times mean",value="Each column records one offline pass. A deferral timer stops before any teacher response."),
        dict(label="Teacher involvement",value="The model supplied lessons before scoring. All scored calls have zero teacher positions.")
    ]
    if mode in ("recheck", "verbal"):
        study["method"].append(dict(label="Why the intermediate pass missed the new facts",
          value="The two release manifests reported matching source digests, but the first run imported an archived copy of the learning code. The evaluator inspected the corrected package and confirmed the presence of two rechecked event descriptions."))
    for part in ("pairs","cases"):
        study[part].sort(key=lambda row:(row.get("candidate",{}).get("grade") or row.get("outcome"))!="Name + span")
    source=HERE/group
    if first:
        for f in ["freeze.json","panel.json",prior+".grades.json",new+".grades.json",prior+".json",new+".json"]:
            study["sources"].append(str((source/f).relative_to(folder)))
    else:
        write(folder/"paired-score.json",dict(before=a,after=b,freeze=read(source/"freeze.json")))
        study["sources"].append("paired-score.json")
    write(folder/"desktop-study.json",study)
    print(title,p)


if __name__=="__main__":
    publish(*sys.argv[1:])
