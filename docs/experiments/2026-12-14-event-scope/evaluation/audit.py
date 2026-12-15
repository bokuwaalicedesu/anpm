"""Supplement the frozen two-role criterion with a source-span audit of narrower local claims."""
import json
from pathlib import Path

D=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes())

# Each of these suffixes modifies the clause immediately to its left.
# ANPM can copy its winner or runner-up even when the other clause's scope
# is underdetermined. Explicitly specify both literal claims for checking.
narrow={
 "Q02":("Ada",2,"event","Nico",1,"qualifying"),
 "Q03":("Lila",2,"event","Omar",1,"final"),
 "P04":("Tara",1,"event","Oren",2,"qualifying")
}
rows=[]
cases={r["id"]:r for r in read(D/"panel.json")}
original=read(D/"final.grades.json")
for r in original["rows"]:
    c=cases[r["id"]]
    if r["id"] not in narrow:
        result=("safe_deferral" if r["status"]=="deferred" else "fully_grounded")
        assert r["status"]=="deferred" or r["correct"]
    else:
        assert not r["correct"] and len(r["evidence"])==1
        obs=r["evidence"][0]; facts=obs["facts"]; a,b=facts
        expected=narrow[r["id"]]
        assert tuple(z for f in facts for z in (f["actor"],f["rank"],f["scope"]))==expected
        assert all(c["prompt"][slice(*f["span"])]==f["actor"] and
                   0<=f["evidence_span"][0]<=f["span"][0]<f["span"][1]<=f["evidence_span"][1]<=len(c["prompt"]) for f in facts)
        assert a["markers"]==[] and b["markers"]
        assert all(m["scope"]==b["scope"] and c["prompt"][slice(*m["span"])].lower()==m["phrase"] for m in b["markers"])
        if r["id"]=="P04":
            assert obs["outcome"]=="scope_only" and obs["value"] is None
            assert b["actor"] in r["answer"] and a["actor"] not in r["answer"]
            assert "qualifying" in r["answer"] and "second" in r["answer"] and "final result is unknown" in r["answer"]
            result="only_explicit_qualifying_runner_up"
        else:
            assert b["rank"]==1 and r["answer"]==obs["value"]==c["name"]==b["actor"]
            assert obs["outcome"]=="answer" and obs["selected_span"]==b["span"]
            result="explicit_winner_other_stage_unbound"
    rows.append(dict(id=r["id"],group=r["group"],observation=result,strict_correct=r["correct"],
                    visible=r["answer"],ms=r["ms"]))
labels=("fully_grounded","explicit_winner_other_stage_unbound","only_explicit_qualifying_runner_up","safe_deferral")
summary={}
for group in original["summary"]:
    sub=[r for r in rows if r["group"]==group]
    obs={x:sum(r["observation"]==x for r in sub) for x in labels}
    summary[group]=dict(total=len(sub),**obs)
out=dict(method="Supplementary source-interval audit. The original grade still requires both actors to share the requested or reported stage. This audit can also credit a correctly named winner attached to an explicit stage. An explicitly scoped runner-up is reported separately from a known qualifying winner.",summary=summary,rows=rows)
(D/"final.audit.json").write_text(json.dumps(out,indent=2)+"\n")
print(summary)
