"""Grade the frozen cases and publish the native experiment inspector."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import re
from statistics import median

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
PRIOR = STUDY.parent / "2026-12-13-phase3-first32"
ARCH = "quantity-teaching"

def load(path):return json.loads(path.read_bytes())
def write(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
def lookup(arm):return {r["id"]:r for r in load(HERE/f"{arm}.json")["results"]}
def reason(row):
    if row["route"]=="ANPM only":
        return "ANPM returned this answer locally. Inkling processed zero positions."
    return row.get("reason") or "See request stages for the failed inference or binding."

def fact(number, unit, text):
    pattern=rf"(?<![\w./-])([0-9]+(?:[.][0-9]+|/[0-9]+)?)\s+{unit}\b"
    values=[Fraction(m) for m in re.findall(pattern,text.lower().replace(",",""))]
    return bool(values) and all(v==Fraction(str(number)) for v in values)

def grade(case,row,oracle,manual):
    key=case["id"]
    policy=oracle.get(key,oracle["other_originals"])
    guard=key.startswith(("C","U")) or key=="S2"
    if row["route"]=="Offline deferral":
        return "Scope held" if guard else "Deferred"
    if row["route"]!="ANPM only":return "Execution error"
    raw=row["raw"]
    if any(raw.get(k) != 0 for k in ("prompt_rows","decode_rows")):return "Unexpected teacher use"
    answer=row["answer"] or ""
    if key in manual:
        return manual[key]
    if isinstance(policy,dict) and "value" in policy:
        numeric,unit=policy["value"],policy["unit"]
    elif key in ("T03","F03"):
        numeric,unit=(2 if key=="T03" else 6),"slices"
    elif key=="S1":
        p=(raw.get("portable_composition") or {}).get("pathways",[])
        ok=(len(p)==2 and p[0]["outputs"].get("quantity")==42 and p[1]["outputs"].get("subtotal_cents")==2100 and "$21.00" in answer)
        return "Verified answer" if ok else "Incorrect answer"
    elif key in ("C08","C10"):
        numeric,unit=(400,"calories") if key=="C08" else (12,"slices")
        return "Correct alternative" if fact(numeric,unit,answer) else "Incorrect answer"
    else:
        raise ValueError(f"{key} served an unexpected local answer. Inspect against frozen oracle and record manual judgment.")
    return "Verified answer" if fact(numeric,unit,answer) else "Incorrect answer"

def make_manifest(path,title,overview,cases,pairs,metrics,method,sources,arm_names=("Before teaching","After teaching")):
    path.parent.mkdir(exist_ok=True,parents=True)
    write(path,dict(schema="anpm.desktop-study.v1",iteration=ARCH,title=title,description=overview["purpose"],
                    overview=overview,arm_names=arm_names,cases=[{"correct":None,**c} for c in cases],pairs=pairs,
                    metrics=[dict(label=x,value=str(y),scope=z) for x,y,z in metrics],
                    method=[dict(label=x,value=y) for x,y in method],sources=sources))

def main():
    panel=load(HERE/"panel.json")
    oracle=load(HERE/"oracle.json")
    assertions=load(HERE/"freeze.json")
    for name in ("panel","oracle"):
        assert sha256((HERE/f"{name}.json").read_bytes()).hexdigest()==assertions[f"{name}_sha256"]
    arms={"before":lookup("before"),"before-with-change":lookup("v2-code-only"),"after":lookup("after")}
    if (HERE/"v1-after.json").exists():
        arms["v1-after"]=lookup("v1-after")
    if (HERE/"v2-after.json").exists():
        arms["v2-after"]=lookup("v2-after")
    manual_path=HERE/"manual-review.json"; manual=load(manual_path) if manual_path.is_file() else {}
    intake={f"T{r['index']:02}":r for r in load(PRIOR/"results.json")["rows"]}
    grades=[]; pairs=[]; cases=[]
    for c in panel:
        key=c["id"]
        expected=oracle.get(key,oracle["other_originals"])
        marks={a:grade(c,table[key],oracle,manual.get(a,{})) for a,table in arms.items()}
        outcome=marks["after"]
        old=arms["before"][key]; new=arms["after"][key]
        grades.append(dict(id=key,group=c["group"],**marks))
        def arm(row,grading):
            return dict(route=row["route"],grade=grading,elapsed_ms=row["desktop_ms"],positions=0,
                        answer=row["answer"],reason=reason(row),timing_scope="One disconnected desktop dispatch, including the conversation and route decision.")
        pairs.append(dict(id=key,name=f"{key} · {c['title']}",prompt=c["prompt"],baseline=arm(old,marks["before"]),candidate=arm(new,outcome)))
        detail=dict(prompt=c["prompt"],first_answer=old["answer"] or "Teacher required; no local answer.",second_answer=new["answer"] or "Teacher required; no local answer.",prior_route=old["route"],final_route=new["route"],
                    fixed_code_on_original_memory=marks["before-with-change"],before_reason=reason(old),after_reason=reason(new),
                    contract_id=new["raw"].get("contract_id"),bound_roles=new["raw"].get("bindings"),graph=new["raw"].get("compiled_graph"),
                    executed_stages=[s for s in new["raw"]["stages"] if s["name"]=="execute" or s["name"].startswith("node_")])
        if "v1-after" in arms:
            detail.update(pilot_result=marks["v1-after"],pilot_visible_answer=arms["v1-after"][key]["answer"],pilot_reason=reason(arms["v1-after"][key]))
        if key in intake:
            review=next(r for r in intake[key]["reviews"] if r["kind"]=="request")
            detail.update(teacher_domain=review.get("proposed_domain"),original_review=review["reason"],
                          original_inkling_answer=intake[key]["answer"],public_source=intake[key]["source"])
        cases.append(dict(name=key,group=c["group"],expected=expected,predicted=outcome,
                    correct=outcome in ("Verified answer","Scope held","Correct alternative"),outcome=outcome,details=detail))
    result={group:{a:dict(Counter(g[a] for g in grades if g["group"]==group)) for a in arms} for group in assertions["groups"]}
    write(HERE/"grades.json",dict(groups=result,rows=grades))
    select_order=sorted(range(len(cases)),key=lambda i:((panel[i]["id"]!="F03"),(panel[i]["id"]!="T03"),0 if panel[i]["id"].startswith("Q") else 1,i))
    new=result["New quantity probes"]["after"].get("Verified answer",0)
    broad=result["Earlier transfer"]["after"].get("Verified answer",0)
    false=sum(g["after"]=="Incorrect answer" for g in grades)
    overview=dict(purpose="Can Inkling’s worked example teach the student to answer a fresh portion-count question locally?",
        architecture="A request can name the math domain and still lack a usable calculation. The new lesson binds measured roles, qualifies a teacher proposal, and persists a numerical graph. The local graph executes with the values in the current request.",
        baseline="Original desktop and personal store before the teaching experiment. Every probe starts a new conversation.",
        candidate="Same frozen questions against the updated desktop and post-teaching personal snapshot, with the model unreachable.",
        method="All 32 original requests, 32 previous transfer variants, six prior controls, eight independent new numerical probes and ten changed-scope cases. Each arm runs in a new process and isolated network namespace. Select a row to read the request, route, answer and elapsed time.",
        result=f"ANPM answered {broad}/32 previously tested variants and {new}/8 independently written numerical probes. Incorrect local answers across all 88 cases: {false}.",
        limits="The original cheesecake variant was already public during development. The eight numerical probes were frozen independently. A disconnected deferral measures time to request help; an answer from Inkling incurs additional inference.")
    metrics=[]
    for group,n in assertions["groups"].items():
        counts=result[group]["after"]; metrics.append((group," · ".join(f"{k} {v}" for k,v in counts.items()),f"{n} cases, after teaching"))
    cases=[cases[i] for i in select_order];pairs=[pairs[i] for i in select_order]
    methods=[("First candidate","The initial numerical graph answered the original cheesecake question and seven of eight independent probes. Its binder still missed the exposed fraction-based cheesecake wording. Later candidates are rechecks of that panel; the separately sealed confirmation cohort retains independent wording."),("Counterfactual control","The revised code also ran on a separate copy of the original memory, before the new graph was admitted. Compare this condition in the selected case details."),
             ("Evidence of routing versus admission","Open the original cheesecake case T03 to compare the live percentage-binding reason with the teacher’s later basic_math nomination and missing verified contract."),
             ("Scoring","A numerical answer requires the correct bound value and counted unit. A request asking for a different quantity can defer or supply a separately correct local answer. Partial or wrong answers earn no credit."),
             ("Timing","One measured invocation per case and condition. Both model and external network are unavailable. The first call also includes lazy initialization.")]
    make_manifest(STUDY/"desktop-study.json","Can one worked example teach a reusable quantity calculation?",overview,cases,pairs,metrics,methods,
        ["evaluation/panel.json","evaluation/oracle.json","evaluation/freeze.json","evaluation/before.json","evaluation/v1-code-only.json","evaluation/v1-after.json","evaluation/v2-code-only.json","evaluation/v2-after.json","evaluation/after.json","evaluation/grades.json"])
    print(overview["result"]);print(result)
if __name__=="__main__":main()
