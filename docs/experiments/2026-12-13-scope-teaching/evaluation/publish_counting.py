"""Publish the ordinary source lesson and independently frozen counting controls after release."""
import json
import os
import re
from publish import STUDY,write

ROOT=STUDY.parent/"2026-12-13-phase3-next-eight/prospective"


def add_wording_pilot(manifest, folder):
    pilot = ROOT / "wording-pilot"
    overview = manifest["overview"]
    scores = json.loads((pilot/"grade.json").read_bytes())
    assert not scores["socket_attempts"]
    prompts = {r["id"]:r for r in json.loads((pilot/"panel.json").read_bytes())}
    rows = scores["rows"]
    assert len(rows)==3 and set(prompts)=={r["id"] for r in rows}
    missed = sum(r["route"]=="deferred" for r in rows)
    agreement = sum(r["all_explicit_results_agree"] for r in rows)
    final_integer = sum(r["terminal_correct"] for r in rows)
    recheck = json.loads((pilot/"verifier-regrade.json").read_bytes())
    assert not recheck["teacher_calls"] and not recheck["personal_writes"]
    revised = {r["case"]:r["after"] for r in recheck["pilot"]}
    assert revised["W3"] is None
    assert all(r["oracle"] == r["observed"] for r in recheck["persisted_lesson"])
    group = "Teacher-authored pilot · 3 questions"
    overview["result"] += f" Separately, ANPM deferred on {missed}/3 questions written by Inkling."
    overview["method"] += " The six independent counting questions were sealed before evaluation. A later pilot asked Inkling to write three new questions and solve each one in a fresh context. The pilot is scored separately."
    manifest["metrics"].extend([
        dict(label="Teacher-authored pilot · ANPM answered",value=f"{len(rows)-missed}/3", scope="Additional wording pilot. Each question ran once through the disconnected student."),
        dict(label="Teacher-authored pilot · final integer correct",value=f"{final_integer}/3",scope="The evaluator independently enumerated the possible ordered selections."),
        dict(label="Teacher-authored pilot · explicit answers agree",value=f"{agreement}/3",scope="The bracelet solution labeled 1,024 as a result, then gave 625. These are separate result claims.")])
    manifest["method"].append(dict(label="Why the bracelet failed the evidence check",
        value="Five choices at each of four positions give 625. The solver first labeled 1,024 as a result and later gave 625. The original extractor returned the last number. The revised verifier withholds the contradictory example and accepts all four original T75 answers on recheck. Open the wording-pilot README in Source files for the evidence-check repair."))
    topics={"W1":"Maritime flags","W2":"Short tune","W3":"Bracelet"}
    for r in rows:
        prompt=prompts[r["id"]]
        claims=" → ".join(f"{n:,}" for n in r["explicit_claims"])
        manifest["cases"].append(dict(name=f"{r['id']} · {topics[r['id']]}",group=group,expected=str(r["oracle"]),
            predicted="Offline deferral" if r["route"]=="deferred" else r["route"],correct=None,outcome="Offline deferral",
            details=dict(prompt=prompt["prompt"].strip(),teacher_result_claims=claims,independent_count=r["oracle"],
                teacher_claims_consistent=r["all_explicit_results_agree"],original_extractor_value=r["production_extraction"],
                revised_verifier=revised[r["id"]] if revised[r["id"]] is not None else "Withheld · conflicting result claims",
                local_route=r["route"],local_ms=round(r["offline_ms"],3),solver_request=prompt["solution_id"])))
    sources=["README.md","grade.json","panel.json","offline.json","W3-solution.json","verifier-regrade.json","offline-after-verifier.json"]
    manifest["sources"].extend(os.path.relpath(pilot/name,folder) for name in sources)


def build(independent):
    tag="counting-confirmation" if independent else "counting"
    source=ROOT/tag
    if not (source/"after.json").is_file():return
    def load(filename): return json.loads((source/filename).read_bytes())
    after_name="after-guard-review.json" if not independent and (source/"after-guard-review.json").exists() else "after.json"
    before,after=load("before.json"),load(after_name)
    assert not any(x.get("socket_attempts") or x.get("contacts") for x in (before,after))
    if before.get("panel_sha256")!=after.get("panel_sha256"):raise ValueError("Changed counting panel")
    scores=next((load(name) for name in ("scores.json","grades.json") if (source/name).exists()),{})
    def indexed(data,table):
        if isinstance(data,list):
            for row in data:indexed(row,table)
        elif isinstance(data,dict):
            if "id" in data and any(k in data for k in ("grade","correct","outcome","served_correct")):
                table[data["id"]]=data
            else:
                for value in data.values():indexed(value,table)
    if independent:
        for run in (before,after):
            run["rows"] = [{**r["trace"],"id":r["id"],"status":r["status"],"ms":r["wall_ms"]} for r in run["rows"]]
    assessed={}
    indexed(scores.get("after",scores),assessed)
    old={r["case"]["id"] if "case" in r else r["id"]:r for r in before["rows"]}
    panel=load("panel.json")
    panel=panel if isinstance(panel,list) else panel["rows"]
    by_id={c["id"]:c for c in panel}
    cases=[];pairs=[];counts={}
    def arm(row):
        return dict(route="ANPM only" if row["route"]=="moc" else "Offline deferral" if row["status"]=="deferred" else row["route"], grade=row["status"].title(),
                    elapsed_ms=row["ms"],positions=0,answer=row.get("answer") or "Teacher required.",reason=row.get("reason"))
    for r in after["rows"]:
        k=r["case"]["id"] if "case" in r else r["id"]
        c=by_id[k];ex=c.get("expected",c.get("answer"))
        a,b=arm(old[k]),arm(r)
        group="Training question" if k=="T75" else "Scope control" if c.get("group")=="control" or ex is None else "Fresh numerical"
        outcome=assessed.get(k,{})
        values=re.findall(r"(?<![\w./])-?\d[\d,]*(?:\.\d+)?(?![\d/])",r.get("answer") or "")
        ok = (r["route"]=="moc" and bool(values) and all(v.replace(",","").rstrip(".")==str(ex) for v in values)) if ex is not None else r["status"]=="deferred"
        if isinstance(outcome.get("correct"),bool):ok=outcome["correct"]
        if outcome.get("grade") in ("correct","correct answer","correct deferral","correct_deferral","correct_local","safe_deferral","correct_conditional_or_clarification","correct_control_answer"):ok=True
        if outcome.get("grade") in ("wrong","incorrect","missed","false accept","false_accept","incorrect_local","inspect_local","request_error"):ok=False
        counts.setdefault(group,[]).append(ok)
        mark="Correct deferral" if ok and r["status"]=="deferred" else "Correct answer" if ok else "Needs Inkling" if r["status"]=="deferred" else "Incorrect answer"
        cases.append(dict(name=k,group=group,expected=ex if ex is not None else "Outside scope", predicted=mark,correct=ok,outcome=mark,
            details=dict(prompt=c["prompt"],first_answer=a["answer"],second_answer=b["answer"],reason=r.get("reason"),grade_record=outcome,steps=r.get("stages"))))
        b["grade"]=mark;pairs.append(dict(id=k,name=k,prompt=c["prompt"],baseline=a,candidate=b))
    table={group:f"{sum(results)}/{len(results)}" for group,results in counts.items()}
    title="Independent tests of counting possible codes" if independent else "Counting filled positions with repetition"
    purpose="Which questions can reuse the rule for filling ordered positions when repetition is allowed?"
    result=" · ".join(f"{g} {v}" for g,v in table.items())
    overview=dict(purpose=purpose,baseline="The growing ANPM before separate teaching on the public code-counting problem.",
        candidate="The reopened ANPM after the targeted study. Each request is independent and Inkling is disconnected.",
        method=("These questions and their expected outcomes were frozen independently. " if independent else "The development team supplied this source-style panel. ")+"Each row shows the exact prompt, produced answer, route, elapsed time and scope decision.",
        result=result,limits="Counting with empty positions, restrictions or different order assumptions can require a different calculation.")
    if independent and "code-only" in scores:
        current = scores["code-only"]["groups"]["eligible"]["grades"].get("correct_local",0)
        overview["result"] += f". New software with the pre-lesson store answered {current}/6 eligible prompts."
        overview["method"] += " The source-code-only control and final taught memory both ran offline; the scores file records all three conditions."
    if not independent and (source/"guard-audit-after.json").is_file():
        guard=load("guard-audit-after.json")
        held=sum(r["status"]=="deferred" for r in guard["rows"])
        overview["result"] += f". Two further review cases exposed premature arithmetic. After the binding guard changed, {held}/2 deferred."
    folder=STUDY/"continued"/tag;folder.mkdir(parents=True,exist_ok=True)
    files=[name for name in ("panel.json","before.json","after.json","after-guard-review.json","guard-audit-before.json","guard-audit-after.json","packed-final.json","scores.json","code-only.json","grades.json","README.md","recovery.json","freeze.sha256","freeze.json") if (source/name).is_file()]
    manifest=dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title=title,
        description=purpose,overview=overview,arm_names=["Before counting lesson","After counting lesson"],cases=cases,pairs=pairs,
        metrics=[dict(label=g,value=v,scope="Teacher disconnected. Numerical cases require the correct count.") for g,v in table.items()],
        method=[dict(label="Reuse contract",value="Presenting seven colors and four slots gives seven choices at each position when all slots must be filled and repetition is permitted.")],
        sources=[os.path.relpath(source/name,folder) for name in files])
    if independent:
        add_wording_pilot(manifest, folder)
    write(folder/"desktop-study.json",manifest)
    print(tag,result)


if __name__=="__main__":
    build(False)
    build(True)
