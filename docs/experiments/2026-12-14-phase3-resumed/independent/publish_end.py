"""Separate later coaching from the complete public-stream retest."""
import json

from publish_coached import ROOT, read, arm, grades, grade, metric
BASE=ROOT.parent


def new(title,description,arms):
    return dict(schema="anpm.desktop-study.v1",iteration="purchase-transfer",title="Phase 3 · "+title,
        description=description,arm_names=arms,metrics=[],cases=[],pairs=[],method=[
            dict(label="Timing",value="One offline request per arm. A deferral ends before Inkling would be called.")
        ])


def add(study,key,group,prompt,left,right,wanted,correct,evidence):
    title=key+" · "+group
    study["pairs"].append(dict(name=title,id=key,prompt=prompt,baseline=left,candidate=right))
    study["cases"].append(dict(name=title,group=group,expected=wanted,predicted=right["answer"],
        outcome=right["grade"],correct=correct,route_explanation=right["reason"],
        details=dict(prompt=prompt,evidence=evidence,case_id=key)))


def save(folder,study,first,sources):
    study["pairs"].sort(key=lambda p:p["id"]!=first)
    study["cases"].sort(key=lambda p:p["details"]["case_id"]!=first)
    study["sources"]=sources
    (folder/"desktop-study.json").write_text(json.dumps(study,indent=2,ensure_ascii=False)+"\n")


def last():
    study=new("Final price and time coaching",
              "Inkling taught the remaining printer, bike, camera, monitor, laptop and playing-time questions.",
              ["Before last lessons","After last lessons"])
    pairs=[(b,old,newrow) for (_,old),(b,newrow) in zip(grades("after"),grades("coached"),strict=True)]
    folder=BASE/"interval"
    for directory,p in ((ROOT,"interval-targets."),(folder,"independent.")):
        a=directory/(p+"coached.json")
        b=directory/(p+"final.json")
        sig=directory/(p+"freeze.json")
        pairs.extend(zip(read(b)["rows"],grade(a,sig),grade(b,sig),strict=True))
    assert len(pairs)==18
    for row,old,revised in pairs:
        key=revised["id"]
        if len(key)==1:key="Time-"+key
        group=("Control" if not revised["eligible"] else "Stream variant" if key.startswith("F1")
               else "Original" if key.startswith("S1") else "Opened exam")
        left,right=arm(old),arm(revised)
        assert revised["correct"]
        expected=revised["answer"] or row["case"].get("criterion","Do not infer disjoint play time.")
        right["reason"]="Verified operands and result · "+expected if revised["eligible"] else expected
        add(study,key,group,row["case"]["prompt"],left,right,expected,True,row["stages"])
    cost=read(BASE/"relative-price/coaching/cost.json")["total"]
    study["metrics"]=[
        metric("Two related prices","1/6 → 6/6","Includes the source and five taught wordings."),
        metric("Time off the field","3/4 → 4/4","The variant with an implied unit now binds to minutes."),
        metric("Negative controls","8/8 deferred","None used a graph on the changed condition."),
        metric("Additional price coaching",f"{cost['calls']} calls",f"{cost['positions']:,} teacher positions."),
        metric("Additional duration coaching","14 calls","5,425 positions."),
        metric("Written multiplier","2 B","One byte for the word index and one for the factor. Excludes the rest of the record.")
    ]
    study["overview"]=dict(
        purpose="Can ANPM learn the missing word references and preserve the circumstances in which it should ask for help?",
        architecture="The reader can bind a written multiplier or a duration whose unit is inherited from another phrase.",
        baseline="Price results on the independent exam. Playing-time results after the first two missed wordings were taught.",
        candidate="Further Inkling lessons supplied the remaining wording and the two stream variants.",
        method="Repeat the same 18 exposed requests. Inspect exact amounts, time units and input spans.",
        result="Six price questions and four playing-time questions now pass. All eight controls still defer.",
        limits="These are coached repetitions. The first unseen price and time scores remain 0/4 and 0/2.")
    save(folder,study,"F187",["independent.coached.json","independent.final.json","post-exam/activation.json"])


def complete():
    d=BASE/"final"
    data=read(d/"summary.json")
    memory=read(d/"snapshot.json")["memory"]
    q={r["id"]:r for r in read(d/"inputs.json")}
    study=new("Complete retest of all 64 public lessons",
              "Without Inkling, compare all 64 sources and 64 changed inputs after ordinary batches and after further coaching.",
              ["After ordinary batch","After further lessons"])
    assert len(q)==len(data["rows"])==128
    for row in data["rows"]:
        k=row["id"]
        prior=row["before"]
        assert prior["status"]=="deferred"
        local=row["status"]=="local"
        left=arm(dict(route="Offline deferral",grade="Needs Inkling",ms=prior["ms"],answer=None,
                      reason="The request had no approved answer after its ordinary public batch."))
        right=arm(dict(route="ANPM only" if local else "Offline deferral",
            grade="Verified" if local else "Needs Inkling", ms=row["ms"],answer=row["answer"],
            reason="Checked arithmetic and ordered inputs." if local else row["reason"]))
        add(study,k,"Source" if k.startswith("S") else "Changed",q[k]["prompt"],left,right,
            str(row["expected"] or "See the source study."),local,row)
    for kind,label in [("original","Source repeats"),("changed","First variants")]:
        group=data["aggregate"][kind]
        study["metrics"].append(metric(label,f"0/64 → {len(group['served'])}/64",
                                      "Answered "+", ".join(group["served"])))
    study["metrics"].extend([
        metric("Retained pathway RAM",f"{memory['resident_bytes']:,} B","Restored fully activated copy. No process-wide allocations."),
        metric("Teacher positions in retest","0","All 128 requests ran with the network blocked."),
    ])
    study["overview"]=dict(
        purpose="How much of the whole public sample can ANPM now answer?",
        architecture="After ordinary teaching, additional lessons repaired four narrow families and the wording of their variants.",
        baseline="Immediately after each original batch, ANPM deferred on every original and every paired variant.",
        candidate="A restored copy of the growing ANPM after all teaching and coaching for this study.",
        method="Re-run all 128 known questions offline. Check the four targeted calculations and their input roles.",
        result="4/64 originals and 4/64 changed inputs answered correctly. The other 60 in each group still needed help.",
        limits="The test was opened before the additional lessons. It measures coverage on known inputs. Cases 131, 138, 145 and 187 account for all answers.")
    save(d,study,"F187",["summary.json","snapshot.json","panel.freeze.json","inputs.json","offline.json"])


if __name__=="__main__":
    last()
    complete()
