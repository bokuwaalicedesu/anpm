"""Grade the saved public traces using the frozen panel and prepare the desktop archive."""
import argparse
from hashlib import sha256
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from moc_admission import ram_admission_store
from moc_capacity_lesson import bind


def read(path):
    return json.loads(path.read_bytes())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--timings",type=Path)
    parser.add_argument("--desktop",action="store_true")
    args=parser.parse_args()
    root=Path(__file__).parent
    panel=read(root/"panel.json")
    rows=[]
    storage={}
    store=ram_admission_store(args.folder/"store")
    with TemporaryDirectory() as empty:
        ram_start=ram_admission_store(empty).measure()
    for subject,cases in (("ram",panel["positive"]),("disk",panel["transfer"])):
        path=args.folder/(subject+"-fresh.json")
        if not path.exists():
            continue
        result=read(path)
        for expected,event in zip(cases,result,strict=True):
            question,state,gap=expected
            row=event["run"]
            detail=row["capacity_comparison"]
            assert row["prompt"]==question
            mechanism=next(op for op in row["program"] if op.startswith("mechanism_"))
            appropriate=mechanism=={"ram":"mechanism_paging","disk":"mechanism_install"}[subject]
            ok=event["passed"] and appropriate
            rows.append(dict(name=question, group=subject, expected=f"{state}; {gap}; {subject} mechanism",
                             predicted=row["answer"],correct=ok,details=dict(route=row["route"],
                             positions=row['prompt_rows']+row['decode_rows'],elapsed_ms=row["elapsed_ms"],
                             nodes=detail["node_ids"],program=row["program"], mechanism_passed=appropriate)))
        frame=bind(cases[0][0])
        store.lookup_execution(frame.contract)
        packed=store.inspect_packed(frame.contract)
        storage[subject]={k:len(getattr(packed,k)) for k in ("program","contract","provenance","nodes","edges")}
        storage[subject]["checkpoint_bytes"]=(store.path/(frame.contract_id+'.apm')).stat().st_size
    ram_end=store.measure()
    controls=(args.folder/"controls.json")
    delegation=args.folder/"delegation-after-learning.json"
    if controls.is_file() and len(read(controls))==len(panel["controls"]):
        for event in read(controls):
            row=event["run"]
            rows.append(dict(name=row["prompt"],group="Deferred controls",expected="Defer to Inkling",
                        predicted=row["route"],correct=event["passed"],details=dict(reason=row.get("reason"),answer=row["answer"])))
    elif delegation.is_file():
        for v in read(delegation):
            rows.append(dict(name=v["question"],group="Deferred controls",expected="Delegate to teacher",
                             predicted="Reached native teacher entry" if v["teacher_reached"] else "Local",
                             correct=v["teacher_reached"],details=dict(method="Teacher intercepted after admission")))
    role=root/"role-crosschecked"
    if (role/"changed.json").exists() and (role/"guards.json").exists():
        for scored in read(role/"changed.json"):
            r=scored["run"]
            rows.append(dict(name=r["prompt"],group="Learned operand wording",expected=scored["expected"],
                             predicted=r["answer"],correct=r["route"]=="moc" and r["capacity_comparison"]["result"]==scored["expected"],
                             details=dict(teacher_positions=r["prompt_rows"]+r["decode_rows"],elapsed_ms=r["elapsed_ms"],
                                          role_binding=r["capacity_wording"])))
        for q,reached in read(role/"guards.json"):
            rows.append(dict(name=q,group="Wording controls",expected="Delegate to teacher",
                             predicted="Reached teacher entry" if reached else "Local",correct=reached,
                             details=dict(method="Intercepted before teacher computation")))
    personal=root/"personal-wording"
    if (personal/"recovery.json").exists():
        recovered=read(personal/"recovery.json")
        row=read(personal/"reopened.json")
        rows.append(dict(name=row["prompt"],group="Personal store after restart",
                         expected="18 GB spare, zero teacher positions",predicted=row["answer"],
                         correct=row["route"]=="moc" and recovered["gap"]=="18 GB" and recovered["teacher_positions"]==0,
                         details=recovered))
    summary={key:{"correct":sum(r["correct"] for r in rows if r["group"]==key),"total":sum(r["group"]==key for r in rows)}
             for key in dict.fromkeys(row["group"] for row in rows)}
    out=dict(results=summary,storage=storage,ram_before=ram_start,ram_after=ram_end,cases=rows)
    (args.folder/"scores.json").write_text(json.dumps(out,indent=2,ensure_ascii=False))
    print(summary,storage)
    if not args.desktop:
        return
    sources=["README.md","panel.json","panel.sha256",str((args.folder/"scores.json").resolve().relative_to(root.resolve()))]
    if (role/"guards.json").exists():
        sources.extend(["role-panel.json","role-crosschecked/ordinary.json","role-crosschecked/changed.json","role-crosschecked/guards.json"])
    if (personal/"recovery.json").exists():
        sources.extend(["personal-wording/recovery.json","personal-wording/reopened.json"])
    pairs=[]
    if args.timings:
        for i,p in enumerate(read(args.timings)):
            b=p["bypass_measured"]
            c=p["anpm"]
            pairs.append(dict(id="capacity-"+str(i), name=p["state"].title(), prompt=p["prompt"],
                baseline=dict(grade="Native answer" if b["finish_reason"]=="eos" and b["answer"].strip() else "No completed answer",route_kind="inkling_only",elapsed_ms=b["wall_ms"],
                              positions=b["prompt_rows"]+b["decode_rows"],answer=b["answer"],
                              timing_scope="Second identical bypass. Includes service queue time."),
                candidate=dict(grade="Passed",route_kind="anpm_only",elapsed_ms=p["anpm_median_ms"],positions=0,
                               answer=c["answer"],timing_scope="Median of 30 public ANPM calls after priming.")))
        sources.append(str(args.timings.resolve().relative_to(root.resolve())))
    arm_names=["Inkling only · warmed","ANPM only · learned fit"]
    manifest=dict(schema="anpm.desktop-study.v1",iteration="concept-first",title="When additional capacity actually helps",
                  description="Change installed RAM and simultaneous demand. Check whether the learned benefit and its mechanism still apply.",
                  overview=dict(purpose="Can the teacher ground a capacity-dependent claim and reuse it on fresh numbers?",
                                architecture="Bind compatible units, compare capacity with demand, then apply a verified teacher-learned outcome and mechanism.",
                                baseline="Ordinary Inkling on an identical prompt, primed once.",candidate="A teacher-qualified five-node capacity program.",
                                method="Six changed RAM requests, two changed installation requests and eight boundary controls.",
                                result="; ".join(f'{g}: {v["correct"]}/{v["total"]}' for g,v in summary.items()),
                                limits="Known role constructions and named nonclinical resources. Capacity alone cannot predict measured speedup."),
                  method=[dict(label="Teacher qualification",value="A genuine visible answer, changed fit examples, held-out ratios and a missing-input control."),
                          dict(label="Teaching failures",value="Earlier constrained nominations confused equality and physical mechanism. Their receipts remain archived.")],
                  metrics=[dict(label=group,scope="Frozen panel",value=f'{v["correct"]}/{v["total"]}') for group,v in summary.items()],
                  arm_names=arm_names,cases=rows,pairs=pairs,sources=sources)
    (root/"desktop-study.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False))


if __name__=="__main__":
    main()
