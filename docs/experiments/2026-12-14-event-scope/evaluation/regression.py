"""Track saved responses and new interpretations on the three prior named-role panels."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

D=Path(__file__).resolve().parent
previous=D.parents[1]/"2026-12-14-text-relations"/"evaluation"
def read(p): return json.loads(p.read_bytes())
def write(p,obj): p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
dest=D/"prior36"
parser=argparse.ArgumentParser()
parser.add_argument("action",choices=("freeze","score"))
parser.add_argument("label",nargs="?")
args=parser.parse_args()
if args.action=="freeze":
    dest.mkdir(exist_ok=True)
    assert not (dest/"panel.json").exists()
    cases=[]
    for group in ("first","last","verbal"):
        for x in read(previous/group/"panel.json"):
            cases.append(dict(x,source=group))
    write(dest/"panel.json",cases)
    print(len(cases),sha256((dest/"panel.json").read_bytes()).hexdigest())
else:
    arm=read(dest/(args.label+".json"))
    before=read(dest/"baseline.json")
    assert before["panel_sha256"]==arm["panel_sha256"]==sha256((dest/"panel.json").read_bytes()).hexdigest()
    assert not arm['socket_attempts'] and arm['network_namespace']
    changed=[];retained=0;wrong=[];controls=0;original=0
    for a,b in zip(before["rows"],arm["rows"],strict=True):
        c=a["case"]
        assert c==b["case"] and not b["prompt_rows"] and not b["decode_rows"]
        expected=c.get("expected")
        native_expected=expected if isinstance(expected,str) else (expected or {}).get("answer")
        assert a["status"] in ("local","deferred") and b["status"] in ("local","deferred")
        if a['status']=='local':
            original+=1
            retained+=int(a['answer']==b['answer'])
        if native_expected is None:
            controls+=1
        if (b["status"],b["answer"])!=(a["status"],a["answer"]):
            stages=[s["details"] for s in b.get("stages",[]) if s["name"]=="event_scope"]
            changed.append(dict(id=c['id'],source=c["source"],prompt=c["prompt"],before=a["answer"],after=b["answer"],
                               evidence=stages,expected=native_expected,route=b['status']))
        if b["status"]=="local" and native_expected!=b["answer"]:
            wrong.append(c["id"])
    write(dest/(args.label+".grades.json"),dict(
        total=len(arm["rows"]),prior_answered=original,retained=retained,controls=controls,changes=changed,
        requiring_review=wrong))
    print(len(arm["rows"]),original,retained,controls,len(changed),wrong)
