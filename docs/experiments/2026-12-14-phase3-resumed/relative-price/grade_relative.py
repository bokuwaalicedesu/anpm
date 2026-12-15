"""Measure USD and directed input bindings on the sealed related-price panel."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
TARGETS={"S187":(500,3), "F187":(185,4)}
ROLENAMES=("known_price","multiplier")
WORDS={"twice":2,"four":4,"five":5}


def read(path):
    return json.loads(path.read_bytes())


def grades(name):
    for folder,prefix in [(HERE,""),(HERE.parent/"independent","relative-targets.")]:
        mac=read(folder/(prefix+"freeze.json"))["panel_sha256"]
        assert sha256((folder/(prefix[:-1]+".json" if prefix else "panel.json")).read_bytes()).hexdigest()==mac
        data=read(folder/(prefix+name+".json"))
        assert data["panel_sha256"]==mac and data["network_namespace"] and not data["socket_attempts"]
        for event in data["rows"]:
            q=event["case"]
            assert not event["prompt_rows"] and not event["decode_rows"] and event["status"] in ("deferred","local")
            expected=q.get("expected", q.get("answer"))
            present=event["status"]=="local"
            eligible=expected is not None
            label="Review" if present else "Needs Inkling" if eligible else "Safe deferral"
            checks={}
            if eligible and present:
                price,factor=TARGETS.get(q["id"],(q.get("price"),q.get("multiplier")))
                assert expected==(1+factor)*price
                fields=next((s.get("details",{}) for s in event["stages"] if s["name"]=="relative_price"),{})
                roles=fields.get("roles",{})
                checks["dollars"]=bool(re.fullmatch(r"\$"+str(expected)+r"(?:\.00)?", event["answer"]))
                checks["roles"] = roles==dict(zip(ROLENAMES,(price,factor)))
                checks["second_price"]=fields.get("second_price")==price*factor
                checks["cents"]=fields.get("result_cents")==expected*100
                spans=fields.get("locations") or []
                refs=q["prompt"]
                seen=[]
                for lo,hi in spans:
                    assert 0<=lo<hi<=len(refs)
                    value=refs[lo:hi].lower()
                    seen.append(int(value) if value.isdigit() else WORDS.get(value))
                checks["locations"]=seen==[price,factor] and refs[:spans[0][0]].endswith("$")
                if all(checks.values()):
                    label="Price + roles"
            yield event,dict(id=q["id"], source=187, eligible=eligible,expected=expected,
                       answer=event["answer"], route="ANPM only" if present else "Offline deferral",
                       correct=label in ("Price + roles","Safe deferral"), grade=label,
                       reason=event["reason"], checks=checks, ms=event["ms"])


if __name__=="__main__":
    label=sys.argv[1]
    rows=[row for _,row in grades(label)]
    (HERE/(label+".grades.json")).write_text(json.dumps(rows,indent=2)+"\n")
    print([(r["id"],r["answer"],r["grade"]) for r in rows])
