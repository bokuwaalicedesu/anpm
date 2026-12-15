"""Present the observed daily-event teaching decisions, including local clarifications."""
from collections import Counter
import hashlib
import json
import os
from publish import STUDY,write

def publish(independent=False, controlled=False):
    directory=STUDY.parent/"2026-12-13-phase3-next-eight/continued/ambiguity"
    def read(name):return json.loads((directory/(name+".json")).read_bytes())
    after_name = "independent-after" if independent else "after"
    before_name = "independent-before" if independent else "before"
    panel_name = "fresh-independent" if independent else "panel"
    frozen = "fresh-independent-freeze" if independent else "freeze"
    if controlled:
        before_name, after_name, panel_name = "controlled-before","controlled-after","transfer-controlled"
    if not (directory/(after_name+".json")).exists():return
    panel=read(panel_name) if independent or controlled else read(panel_name)["rows"]
    locked=(directory/"transfer-controlled.sha256").read_text().split()[0] if controlled else read(frozen)["panel_sha256"]
    assert locked==hashlib.sha256((directory/(panel_name+".json")).read_bytes()).hexdigest()
    old,new=read(before_name),read(after_name)
    assert not old["contacts"] and not new["contacts"]
    old,new=({r["id"]:r for r in obs["rows"]} for obs in (old,new))
    grades=read("grades") if (directory/"grades.json").exists() else {}
    def collect(data, keys):
        if isinstance(data,list):
            for row in data:collect(row,keys)
        elif isinstance(data,dict):
            if "id" in data and any(f in data for f in ("grade","correct","passed","ok")):keys[data["id"]]=data
            else:
                for v in data.values():collect(v,keys)
    marked={}
    group = "independent" if independent else "controlled_transfer" if controlled else "diagnostic"
    collect(grades.get(group,{}).get("after",{}),marked)
    titles=dict(clarify_days="Ask how many daily events occurred",integer="Calculate an integer daily count",inconsistent_integer="Explain the inconsistent integer count")
    cases,pairs=[],[]
    def arm(row):
        return dict(route="ANPM only" if row["status"]=="local" else "Offline deferral",grade=row["status"].title(),
                    elapsed_ms=row["ms"],answer=row.get("answer") or "Teacher required.",positions=0,
                    reason=row.get("reason") or (row.get("admission") or {}).get("reason"))
    for c in panel:
        k=c["id"]; a,b=arm(old[k]),arm(new[k]);g=marked.get(k,{})
        success=next((g[x] for x in ("correct","passed","ok","served_correct") if isinstance(g.get(x),bool)),None)
        if c["expected"] == "out_of_scope" and new[k]["status"] == "deferred":
            success=True
        explanation=titles.get(c["expected"],"Defer incompatible quantities" if c["expected"]=="out_of_scope" else c["expected"])
        cases.append(dict(name=k,group=explanation,expected=explanation,predicted=g.get("grade") or b["grade"],correct=success,
            details=dict(prompt=c["prompt"],frozen_expected=c["expected"],expected_rate=c.get("value"),possible_event_counts=c.get("possible_event_counts"),implied_daily_rates=c.get("implied_rates"),
                         first_answer=a["answer"],second_answer=b["answer"],before_clock=old[k].get("reference"),
                         after_clock=new[k].get("reference"),learning=new[k].get("negative_lesson"),recorded_grade=g)))
        pairs.append(dict(id=k,name=k+" · "+explanation,prompt=c["prompt"],baseline=a,candidate=b))
    counts=Counter(x["status"] for x in new.values())
    overview=dict(purpose="Can ANPM tell when a daily count has enough information for a unique numerical answer?",
        baseline="The growing ANPM before the separate daily-event teaching experiment.",
        candidate="The reopened personal ANPM after the targeted automatic review. Qualified clarification, arithmetic and inconsistency are separate outcomes.",
        method="A question can omit the number of additions even when the inference harness supplies a current date. Each row lists feasible event counts, rates and the actual returned words.",
        result=f"The after-teaching arm answered {counts['local']}/{len(new)} cases locally. The remaining {counts['deferred']} requested the teacher.",
        limits="A decision to defer is different from asking a useful clarification locally. The paired rows show the actual reply and route.")
    if independent:
        overview["purpose"]="Do five independently written questions transfer to the final daily-event pathway?"
        overview["method"]="Five unseen prompts change the quantities, wording or ownership. One asks for a clarification, two supply a unique rate, one supplies an inconsistent count, and one supplies totals for different objects and owners."
        overview["limits"]="A generic fallback is an appropriate handling for the out-of-scope case. It earns no answer credit for the four in-scope prompts."
    job = read("review") if (directory/"review.json").exists() else {}
    if job:overview["candidate"]="The normal worker reviewed the ordinary teacher answer. Its decision was " + str(job.get("decision")) + ". " + (job.get("reason") or "")
    if controlled:
        overview["purpose"]="Does revising a few words and quantities make the daily-event relationship executable?"
        overview["method"]="Three source-style counterfactual questions, scored separately from both the seven diagnostic and the five independently written prompts."
    if grades:
        answerable=[c for c in cases if c["details"]["frozen_expected"]!="out_of_scope"]
        right=sum(bool(c["correct"]) for c in answerable)
        controls=[c for c in cases if c not in answerable]
        overview["result"] += f" Correct local answers or clarifications on in-scope requests: {right}/{len(answerable)}."
        if controls:overview["result"] += f" Correct out-of-scope handling: {sum(bool(c['correct']) for c in controls)}/{len(controls)}."
    folder=STUDY/"continued"/("event-confirmation" if independent else "event-counterfactuals" if controlled else "event-count");folder.mkdir(parents=True,exist_ok=True)
    files=[s+".json" for s in (before_name,after_name,frozen,panel_name)]+["clock-hypotheses.json","README.md"]
    if controlled:files=[s+".json" for s in (before_name,after_name,panel_name)]+["transfer-controlled.sha256","README.md"]
    if grades:files.append("grades.json")
    if job:files.append("review.json")
    write(folder/"desktop-study.json",dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title="Independent requests about daily events" if independent else "Changing a daily-event question" if controlled else "How many daily additions actually occurred?",
        description=overview["purpose"],overview=overview,cases=cases,pairs=pairs,arm_names=["Before event teaching","After event teaching"],
        metrics=[dict(label="Answered locally",value=f"{counts['local']}/{len(new)}",scope="Includes locally generated clarifications and explanations of inconsistent inputs.")],
        method=[dict(label="Two compatible interpretations",value="The count grows from 400 to 1,330. Both 15 additions at 62 pages per day and 30 additions at 31 pages per day give this change. Asking which interval the user means can be necessary.")],
        sources=[os.path.relpath(directory/x,folder) for x in files]))
    print(overview["result"])


if __name__=="__main__":
    publish()
    publish(independent=True)
    publish(controlled=True)
