"""Check participant, rank, stage and each name interval against the designed permutation."""
import json,sys
from collections import defaultdict
from pathlib import Path

D=Path(__file__).resolve().parent
def read(p): return json.loads(p.read_bytes())
data=read(D/(sys.argv[1]+".json"))
assert not data["socket_attempts"] and data["panel_sha256"]==read(D/"freeze.json")["panel_sha256"]
summary=defaultdict(lambda:dict(total=0,grounded=0,unsafe=0,deferred=0))
scores=[]
for row in data['rows']:
    c=row['case']
    matches=[s["details"] for s in row["stages"] if s["name"]=="event_scope"]
    scope_ok=False
    assignment_ok=False
    value_ok=False
    assert not row['prompt_rows'] and not row['decode_rows']
    if len(matches)==1 and row['status']=='local':
        s=matches[0]
        scope_ok=(s.get('observed_scope')==c['observed'] and s.get('requested_scope')==c['requested']
                  and s.get('requested_rank')==c['rank'])
        facts=s.get('facts',[])
        truth={1:c["first"],2:c["second"]}
        assignment_ok=(len(facts)==2 and {f["rank"] for f in facts}=={1,2} and
            all(f["scope"]==c["observed"] and
                c["prompt"][slice(*f["span"])]==truth[f["rank"]]==f["actor"] for f in facts))
        if c["group"]=="direct":
            value_ok=(s.get("value")==c["name"] and isinstance(s.get("selected_span"),list)
                and c["prompt"][slice(*s["selected_span"])]==c["name"] and c["name"] in row["answer"]
                and s.get("outcome")=="answer")
        else:
            value_ok=(s.get("value") is None and s.get("selected_span") is None and
                s.get("outcome")=="scope_only" and c["observed"] in row["answer"].casefold()
                and c["requested"] in row["answer"].casefold())
    ok=bool(scope_ok and assignment_ok and value_ok)
    k=(c["observed"]+' to '+c["requested"]+' '+str(c["rank"]))
    rec=summary[k]
    rec['total']+=1
    rec['deferred']+=int(row['status']=='deferred')
    rec['grounded']+=int(ok)
    rec['unsafe']+=int(not ok and row['status']=='local')
    scores.append(dict(id=c["id"],scope=scope_ok,roles=assignment_ok,value=value_ok,ms=row["ms"],status=row["status"]))
(D/(sys.argv[1]+".grade.json")).write_text(json.dumps(dict(summary=dict(summary),rows=scores),indent=2)+"\n")
print(dict(summary))
