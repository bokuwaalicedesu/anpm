"""Independently frozen post-revision wording. Never train from this scoring pass."""
import json
import hashlib
import argparse
import os
from pathlib import Path
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_cycle import _save
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("group",choices=("food","capacity"))
p.add_argument("store",type=Path)
p.add_argument("out",type=Path)
p.add_argument("--panel",default="final-language-panel")
a=p.parse_args()
base=Path(__file__).resolve().parent
raw=(base/(a.panel+".json")).read_bytes()
assert hashlib.sha256(raw).hexdigest()==(base/(a.panel+".sha256")).read_text().split()[0]
os.environ["ANPM_ROUTER_TEACHING"]="off"
store=ram_admission_store(a.store)
a.out.mkdir(exist_ok=False,parents=True)
rows=[]
for i,(q,*expected) in enumerate(json.loads(raw)[a.group],1):
    teacher=[]
    def blocked(*args,**kw):
        teacher.append(True)
        raise AssertionError("teacher requested")
    row=dict(prompt=q,expected=expected)
    with patch("moc_client.native_control",blocked):
        try:
            r=ask_moc(q,admissions_path=store,grounded=True,save=False,conversation=InventoryConversation())
            _save(a.out/f"request-{i}.json",r)
            if len(expected)==1:
                passed=False
            elif a.group=="food":
                passed=r.get("variant")=="food_science" and all(w.casefold() in r["answer"].casefold() for w in expected)
            else:
                trace=r.get("capacity_comparison") or {}
                passed=trace.get("result")==expected[0] and str(trace.get("gap","")).split()[:1]==[str(expected[1])]
            row.update(passed=passed,route=r['route'],answer=r['answer'],elapsed_ms=r['elapsed_ms'],
                       positions=r['prompt_rows']+r['decode_rows'])
        except AssertionError:
            if not teacher: raise
            row.update(passed=expected==['defer'],route='defer')
    rows.append(row)
    print(i,row['route'],row['passed'])
_save(a.out/"scores.json",rows)
