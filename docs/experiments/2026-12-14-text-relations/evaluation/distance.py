"""Grade three-quantity separation distances on submitted offline evidence."""
from hashlib import sha256
from fractions import Fraction
import re
import sys

from grade import HERE, read, write

FOLDER=HERE/"distance"
UNIT={"mile": ("mi","mile","miles"), "km":("km","kilometer","kilometers","kilometre","kilometres")}


def correct_distance(case,row):
    match=re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)\.?\s*",row["answer"] or "")
    raw=case["prompt"]; expected=case["expected"]
    x,y,t=case["inputs"]
    assert (x+y if case["direction"]=="opposite" else abs(x-y))*t==expected
    checks=dict(answer=bool(match and Fraction(match[1])==expected and match[2].lower() in UNIT[case["unit"]]))
    stage=next((s for s in row["stages"] if s["name"]=="three_port_expression"), None)
    if stage is None:
        return {},dict(checks,stage=False)
    data=stage["details"]
    roles=data["roles"]
    reads={}
    for key in ("a","b","c"):
        p=roles[key]
        start,end=p["start"],p["end"]
        literal=raw[start:end].casefold()
        num=2 if literal=="two" else int(literal) if literal.isdigit() else None
        checks[key+"_span"]=0<=start<end<=len(raw) and p["value"]==num
        reads[key]=p["value"]
    checks["source_order"]=[v["value"] for v in sorted(roles.values(),key=lambda p:p["start"])]==[x,y,t]
    checks["result_unit"]=str(data["unit"]).lower() in UNIT[case["unit"]]
    checks["result"]=int(data["output"])==expected
    # Independently perturb the three positions and check the actual ordered formula.
    # Distinguish the two speeds from the time, and a difference from a sum even
    # when a sample happens to have colliding values.
    code=bytes.fromhex(data["postfix"])
    def formula(values):
        names=sorted("abc",key=lambda k:roles[k]["start"])
        inputs=dict(zip(names,values))
        stack=[]
        for op in code:
            if op<3:
                stack.append(inputs["abc"[op]])
            else:
                b=stack.pop();a=stack.pop()
                if op==32:stack.append(a+b)
                elif op==33:stack.append(a-b)
                elif op==34:stack.append(a*b)
                elif op==36:stack.append(abs(a-b))
                else:raise ValueError("Unsupported opcode")
        return stack
    checks["ordered_formula"]=all(
        formula((a,b,c))==[(a+b if case["direction"]=="opposite" else abs(a-b))*c]
        for a,b,c in [(x,y,t),(3,7,2),(7,3,2)]
    )
    return data,checks


def grade(name,FOLDER=FOLDER):
    doc=read(FOLDER/(name+".json"))
    assert doc["network_namespace"] and not doc["socket_attempts"]
    assert doc["panel_sha256"]==read(FOLDER/"freeze.json")["panel_sha256"]==sha256((FOLDER/"panel.json").read_bytes()).hexdigest()
    output=[]
    for c,row in zip(read(FOLDER/"panel.json"),doc["rows"],strict=True):
        assert c==row["case"] and row["status"] in ("local","deferred") and not row["decode_rows"] and not row["prompt_rows"]
        active=row["status"]=="local"; eligible=c["expected"] is not None
        detail,checks=correct_distance(c,row) if active and eligible else ({},{})
        ok=bool(checks and all(checks.values())) if eligible else not active
        outcome=("Distance + roles" if active and ok else "Inspect response" if active else "Needs Inkling" if eligible else "Safe deferral")
        output.append(dict(id=c["id"],question=c,correct=ok,grade=outcome,local=active,checks=checks,observation=detail,
                           answer=row["answer"],ms=row["ms"],reason=row["reason"]))
    write(FOLDER/(name+".grades.json"),output)
    print([(r["id"],r["grade"]) for r in output])


if __name__=="__main__":
    grade(sys.argv[1], HERE/sys.argv[2] if len(sys.argv)>2 else FOLDER)
