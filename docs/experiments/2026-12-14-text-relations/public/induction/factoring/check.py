"""Exercise all observed fragment crosses with a separate arithmetic reference."""
import json
import os
import socket
from pathlib import Path
from hashlib import sha256
from itertools import product
from statistics import median
import time
import zlib

import candidate as c
from moc_ram import RamAdmissions
from moc_three_port_induction import handle
from moc_rate_alias import handle as alias
from moc_count_lesson import unit_forms
from inkling import save_report

D=Path(__file__).resolve().parent

def main():
    assert socket.if_nameindex()==[(1,"lo")]
    assert os.environ.get("PARENT_NET")!=os.readlink("/proc/self/ns/net")
    store=RamAdmissions(Path(c.read(D.parent/'coaching/nomination.json')['store']))
    group, = c.build(store)
    assert len(group['rows'])==6
    starts={}
    for claim in group['rows']:
        # Only synthesize statements directly witnessed by a signed frame.
        starts[claim['claim']]=claim
    units={row["basis"]:row["unit"] for row in group["rows"]}
    questions=sorted({row["goal"] for row in group["rows"]})
    refs={}
    scores=[]
    for (start,rule),goal,(basis,unit) in product(starts.items(),questions,units.items()):
        # Assign rate words grammatical number when the input is not abbreviated.
        if " per " in basis:
            before,after=basis.split(" per ")
            basis=unit_forms(before)[1]+" per "+after
        q=(start+". "+goal).format("13 "+basis,"8 "+basis,"7 "+unit_forms(rule["duration"])[1])
        sign = -1 if rule["source"] in ("public0","D01","D02") else 1
        value=abs(sum([13]*7) - sign*sum([8]*7))
        expected=f"{value} {unit_forms(unit)[1]}"
        tic=time.perf_counter_ns()
        got=c.probe([group],store,q)
        us=(time.perf_counter_ns()-tic)/1000
        use={}
        for reader in (handle,alias):
            if reader(q,store,use,lambda *a,**k:None,lambda *a,**k:None):break
        assert got and got["answer"]==expected and use.get("answer") in (None,expected)
        for slot,y in zip(got["roles"].values(),(13,8,7)):
            assert int(q[slot["start"]:slot["end"]])==y==slot['value']
        refs[q]=dict(passed=True,expected=expected,prior=bool(use),grounds=got["grounds"])
        scores.append(us)
    negatives={}
    changes=[
        "The second participant stopped partway.",
        "The time spent has an unknown pause.",
        "Correction: one person began later.",
        "The two rates might be estimates and one may change.",
        "Return the result in feet.",
    ]
    for q in refs:
        for condition in changes:
            transformed=condition+" "+q
            assert not c.probe([group], store, transformed)
            negatives[transformed]='deferred'
    observed={}
    for doc in ["distance/misses.json","distance-last/misses.json","distance/control-texts.json"]:
        for ident,q in c.read(D.parents[2]/"evaluation"/doc).items():
            _,status=c.matching([group],q)
            got=c.probe([group],store,q)
            observed[ident]=dict(status=status,result=(got or {}).get("answer"))
    altered=[]
    for panel in [D.parent/"quantities.json",D.parent/"coaching/quantities.json"]:
        for case in c.read(panel):
            if case.get("expected") is None:
                assert not c.probe([group],store,case["prompt"])
                altered.append(case["prompt"])
    data=zlib.compress(json.dumps(group,sort_keys=True).encode())
    summary=dict(original_local=sum(bool(i["prior"]) for i in refs.values()),
        crossed_local=len(refs),conditional_boundaries=len(negatives),other_held=len(altered),
        program_bytes=len(data),code_sha256=sha256((D/"candidate.py").read_bytes()).hexdigest(),
        seen=observed,teacher_calls=0)
    if not (D/"summary.json").exists():
        save_report(D/"summary.json",summary)
        save_report(D/"cases.json",dict(positive=refs,negative=negatives,other_held=altered))
        save_report(D/"timing.json",dict(median_us=median(scores),probe_times_us=scores))
        save_report(D/"clauses.json",group)
    assert c.read(D/"summary.json")==summary
    print(summary)

if __name__=="__main__":main()
