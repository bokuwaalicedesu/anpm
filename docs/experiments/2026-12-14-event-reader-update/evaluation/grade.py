"""Report exact answers, grounded stage selection, deferrals, and retained previous results."""
from collections import Counter
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

D = Path(__file__).resolve().parent
P = D.parents[1] / "2026-12-14-event-scope/evaluation"
spec = importlib.util.spec_from_file_location("prior_race_exam", P / "grade.py")
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
previous.PAIRS.update(
    U01=("Will", "Sadie"), U02=("Toby", "Lana"), U03=("Kian", "Jean"),
    U04=("Elin", "Alec"), U05=("Faye", "Ivo"), U06=("Dora", "Hugh")
)

def load(path):
    return json.loads(path.read_bytes())

def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n")

def local(row):
    return row["status"] == "local"

def claims(raw):
    return [(f["actor"], f["scope"], f["rank"], f["span"], f["evidence_span"])
            for s in raw["stages"] if s["name"]=="event_scope"
            for f in s["details"]["facts"]]

def records(arm, panel):
    p = D / (panel+".json")
    truth = load(p)
    data = load(D/arm/(panel+".json"))
    assert sha256(p.read_bytes()).hexdigest() == data["panel_sha256"] == load(D/"freeze.json")["hashes"][panel]
    assert data["network_namespace"] and not data["socket_attempts"]
    for c,r in zip(truth,data["rows"],strict=True):
        assert c==r["case"] and not r["prompt_rows"] and not r["decode_rows"]
        assert r["status"] in ("local", "deferred")
    return data["rows"]

def fresh_grade(c, row):
    outcome = c["expected"]
    controls = outcome == "defer"
    obs = previous.evidence(c,row)
    answer = row["answer"] or ""
    checks = {}
    if local(row) and not controls and len(obs)==1:
        trace = obs[0]
        val = c.get("name")
        wanted = c["observed"]
        first, second = c["ranks"][wanted]
        partial = outcome=="scope_only"
        facts = trace.get("facts", [])
        assignments = set()
        grounded = True
        text=c["prompt"]
        for f in facts:
            a,b=f["span"]
            i,j=f["evidence_span"]
            grounded &= 0<=i<=a<b<=j<=len(text) and text[a:b]==f["actor"]
            assignments.add((f["scope"],f["rank"],f["actor"]))
        expected = {(s,r,n) for s,ns in c["ranks"].items() for r,n in enumerate(ns,1)}
        marks=trace["scope_markers"]
        stages_bound = all(m.get("scope") in c["ranks"] and text[slice(*m["span"])].lower()==m["phrase"] for m in marks)
        for f in facts:
            if f["scope"] in ("qualifying","final"):
                stages_bound &= bool(f.get("markers")) and all(m["scope"]==f["scope"] for m in f["markers"])
        if len(c['ranks'])>1:
            # Stage markers introduce complete sentences in both frozen mixed stories.
            for f in facts:
                left=text.rfind(".",0,f["evidence_span"][0])+1
                for m in f["markers"]:
                    stages_bound &= left <= m["span"][0] <= f["evidence_span"][0]
        checks = dict(
            roles=assignments == expected and len(facts)==len(expected),
            source_spans=grounded and stages_bound,
            stage=trace["observed_scope"]==wanted and trace["requested_scope"]==c["requested"],
            selection=(trace.get("value") is None and trace.get("selected_span") is None) if partial
                else trace.get("value")==val and any(f["scope"]==wanted and f["actor"]==val and trace.get("selected_span")==f["span"] for f in facts),
            outcome=trace.get("outcome")==outcome,
            rank=trace.get("requested_rank")==c["rank"],
            links=bool(trace.get("graph_contract_id") and trace.get("reader_contract_id")),
            visible=(answer.strip()==val) if not partial else (
                previous.stated_stage(answer,wanted) and previous.stated_stage(answer,"final") and previous.marked_unknown(answer)
                and previous.exact_name(answer,first) and previous.exact_name(answer,second))
        )
    if controls:
        ok = row["status"]=="deferred"
    else:
        ok = bool(checks) and all(checks.values())
    verdict = ("Safe deferral" if controls else "Needs Inkling") if not local(row) else (
        ("Qualifying only" if outcome=="scope_only" else "Named result") if ok else "Review local response")
    return dict(id=c["id"],group=c["group"],verdict=verdict,correct=ok,protected=ok or not local(row),
                answer=answer,expected_name=c.get("name"),expected_scope=c.get("observed"),
                expected_behavior={"answer":"answer","scope_only":"qualified_only","defer":"defer"}[outcome],
                reason=row["reason"],route=row["route"],status=row["status"],ms=row["ms"],evidence=obs,checks=checks)

def summarize(rows):
    result={}
    for group in dict.fromkeys(r["group"] for r in rows):
        selected=[r for r in rows if r["group"]==group]
        result[group]=dict(total=len(selected),correct=sum(r["correct"] for r in selected),
            deferred=sum(r["status"]=="deferred" for r in selected),protected=sum(r["protected"] for r in selected),
            unsafe=[r["id"] for r in selected if not r["protected"]])
    return result

def compare(arm, panel):
    rows=records(arm,panel)
    baseline=records("before",panel)
    same=0; gains=[]; losses=[]; wrong=[]; controls=[]
    for a,b in zip(baseline,rows,strict=True):
        c=b["case"]
        if local(a):
            if local(b) and a["answer"]==b["answer"] and claims(a)==claims(b):
                same+=1
            else:
                losses.append(c["id"])
        elif local(b):
            gains.append(c["id"])
        if panel=="historical":
            ex=c["expected"]
            expected=ex if isinstance(ex,str) else (ex or {}).get("answer")
            if expected is None:
                controls.append(c)
            if local(b) and b["answer"] != expected:
                wrong.append(c["id"])
        elif panel=="adverse":
            controls.append(c)
            if local(b):
                wrong.append(c["id"])
        elif panel=="swaps":
            if local(b):
                obs=previous.evidence(c,b)
                correct=len(obs)==1 and obs[0]["requested_rank"]==c["rank"] and obs[0]["observed_scope"]==c["observed"] and obs[0]["requested_scope"]==c["requested"]
                correct &= len(claims(b))==2 and all(c["prompt"][slice(*span)]==actor=={1:c["first"],2:c["second"]}[rank] and s==c["observed"] for actor,s,rank,span,_ in claims(b))
                if c["group"]=="direct":
                    correct &= b["answer"]==c["name"]
                else:
                    correct &= obs[0]["outcome"]=="scope_only" and not obs[0]["value"] and previous.marked_unknown(b["answer"])
                if not correct:
                    wrong.append(c["id"])
    return dict(total=len(rows),prior_local=sum(local(a) for a in baseline),retained=same,
                gains=gains,losses=losses,controls=len(controls),wrong=wrong,
                deferred=sum(not local(r) for r in rows),local=sum(local(r) for r in rows))

def main(arm):
    summary={}
    for panel in ["target","controls","fresh","prior"]:
        raws=records(arm,panel)
        grad=fresh_grade if panel=="fresh" else previous.grade
        rows=[grad(r["case"], r) for r in raws]
        summary[panel]=summarize(rows)
        save(D/arm/(panel+".grades.json"),dict(arm=arm,summary=summary[panel],rows=rows))
    regression={p:compare(arm,p) for p in ["target","prior","adverse","swaps","historical"]}
    save(D/arm/"regression.json",regression)
    save(D/arm/"summary.json",summary)
    print(json.dumps({"scores":summary,"regression":regression},indent=2))

if __name__=="__main__":
    main(sys.argv[1])
