"""Replay previously frozen engineering checks on the final language curriculum."""
import hashlib
import json
from pathlib import Path

from moc_admission import ram_admission_store
from moc_purchase_roles import Reader, compile_model
from moc_router_cycle import _save
from qualify import gather

base=Path(__file__).resolve().parent
store=ram_admission_store()
model,errors=compile_model(store,gather(store))
assert not errors,errors
reader=Reader(model)
evidence={}
for name in ("frozen-mutations.json","composition.json"):
    file=base/name
    checked=[]
    for entry in json.loads(file.read_bytes()):
        result=reader.read(entry["prompt"])
        cents=result[0] if result else None
        checked.append({"id":entry["id"],"expected_cents":entry["expected_cents"],"observed_cents":cents,
                        "correct":cents==entry["expected_cents"]})
    evidence[name]={"fixture_sha256":hashlib.sha256(file.read_bytes()).hexdigest(),"total":len(checked),
                    "passed":sum(r["correct"] for r in checked),"results":checked}
_save(base/"final-regression.json",evidence)
for name,report in evidence.items():
    print(name,report["passed"],"/",report["total"])
    assert report["passed"]==report["total"]
