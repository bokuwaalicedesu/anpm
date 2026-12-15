"""Grade the additional sealed confirmation after the implementation has been finalized."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from publish import HERE, grade, write, arm_view


def main():
    folder=HERE/"confirmation"
    def read(name): return json.loads((folder/(name+".json")).read_bytes())
    freeze=read("freeze")
    for name in ("panel","oracle"):
        assert hashlib.sha256((folder/(name+".json")).read_bytes()).hexdigest()==freeze[name+"_sha256"]
    table={}
    for name in ("before","after"):
        row=read(name)
        assert row["source_sha256"]==freeze["panel_sha256"] and not row["attempted_connections"]
        table[name]={r["id"]:r for r in row["results"]}
    panel,oracle=read("panel"),read("oracle")
    cases,pairs,summary=[],[],Counter()
    for c in panel:
        k=c["id"];policy=oracle[k]
        old,new=(table[arm][k] for arm in ("before","after"))
        before,after=(grade(k,x,policy) for x in (old,new))
        summary[(c["group"],after)]+=1
        cases.append(dict(name=k+" · "+c["title"],group=c["group"],expected=policy,predicted=after,
                         correct=after in ("Correct answer","Correct alternative","Correct deferral"),outcome=after,
                         details=dict(case_id=k,prompt=c["prompt"],before_grade=before,first_answer=old["answer"] or "Teacher required.",
                                      second_answer=new["answer"] or "Teacher required.",source_bindings=new["raw"].get("bindings"),reason=new["reason"])))
        pairs.append(dict(id=k,name=cases[-1]["name"],prompt=c["prompt"],baseline=arm_view(old,before),candidate=arm_view(new,after)))
    result=dict(numerical_answers=summary[("Second numerical","Correct answer")],controls_held=summary[("Second controls","Correct deferral")]+summary[("Second controls","Correct alternative")],
                incorrect=sum(v for (g,mark),v in summary.items() if mark in ("Incorrect answer","Execution error","Unexpected teacher use")))
    write(folder/"grades.json",dict(**result,rows=[dict(id=c["name"].split(" · ")[0],group=c["group"],after=c["outcome"]) for c in cases]))
    overview=dict(purpose="Do previously sealed requests transfer after the final candidate is frozen?",
        baseline="Original code with original personal memory.",candidate="Frozen serving code with post-teaching memory.",
        method="Four additional answerable prompts and four controls. The evaluator sealed them before seeing the first candidate, then kept them separate from the teaching and primary results.",
        result=f"{result['numerical_answers']}/4 numerical answers. {result['controls_held']}/4 controls handled correctly. Incorrect local answers or execution errors: {result['incorrect']}.",
        limits="A small secondary sample. Each prompt uses a new conversation and an unreachable teacher.")
    write(folder/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title="Second sealed check on scope and meaning",
          description=overview["purpose"],overview=overview,arm_names=["Original ANPM","Final ANPM"],cases=cases,pairs=pairs,
          metrics=[dict(label=k.replace("_"," ").capitalize(),value=str(v),scope="Four numerical cases and four controls") for k,v in result.items()],
          method=[dict(label="Locked before grading",value=freeze["utc"])],sources=[x+".json" for x in ("freeze","panel","oracle","before","after","grades")]))
    print(overview["result"])


if __name__=="__main__":
    main()
