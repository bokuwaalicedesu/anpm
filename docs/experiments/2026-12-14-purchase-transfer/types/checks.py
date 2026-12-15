"""Ablate the typed buyer and nominal total using opened prompts only."""
import json
import os
from time import perf_counter_ns
from pathlib import Path
import sys
from unittest.mock import patch
from nominate import ROOT, CACHE, digest, identity, RamAdmissions
from moc_purchase_roles import _latest,key,decode,Reader
from moc_router_cycle import _save

tag=sys.argv[1]
store=RamAdmissions(CACHE/tag)
assert identity(store)[0]==4

actors=["My sister","The mayor","Our team","The teacher","The club","My neighbors"]
base=" bought four pens and three pads for $29. Each pen cost $5. What did one pad cost?"
items=[(s+base,300) for s in actors]
items += [(s+base,None) for s in ("The partial team","Each neighbor","Each of my neighbors",
                                 "Neither neighbor","My neighbors never","Only my neighbors",
                                 "My tax","My bill","My club and their team","Both teams",
                                 "The annual dues of our team","The costs for the neighbor")]
items += [("My neighbors paid $29 altogether. Our team bought four pens and three pads. Each pen cost $5. What did one pad cost?",None)]
prefix="We bought four pens and three pads. "
suffix=" Each pen cost $5. What did one pad cost?"
for total in ("The entire order was $29.", "The entire purchase was $29.", "The whole order was $29."):
    items.append((prefix+total+suffix,300))
    for bad in (total.replace("was","was not"),total.replace("was","may be"),total.replace("was","before taxes was"),
                total.replace("$29","$29 including an extra fee"),total.replace("$29","at most $29")):
        items.append((prefix+bad+suffix,None))
filename=ROOT.parent/"evaluation"/"prospective"/"panel.json"
opened=json.loads(filename.read_bytes())
os.environ["ANPM_EXPLANATION_WORDNET"]=str(ROOT/"absent")
report={"sha":identity(store)[1],"opened_sha256":digest(filename.read_bytes()),"arms":{}}
with patch("moc_purchase_types._load",side_effect=AssertionError("WordNet disabled")), \
     patch("socket.socket.connect",side_effect=AssertionError("Network disabled")), \
     patch("moc_connected_teacher._complete",side_effect=AssertionError("Teacher disabled")):
    old=decode(store.lookup_execution(key(3))["program"][1])
    full=decode(_latest(store)[1])
    nominal=Reader(full.model | {"buyer_types":None})
    typed=Reader(full.model | {"nominal_total_scope":False})
    for title,reader in (("G3",old),("nominal",nominal),("typed",typed),("G4",full)):
        outputs={}
        for row in opened:
            start=perf_counter_ns()
            result=reader.read(row["prompt"])
            outputs[row["ordinal"]]=dict(answer=result,elapsed_ns=perf_counter_ns()-start)
        hits=sorted(int(k) for k,v in outputs.items() if v["answer"])
        report["arms"][title]=dict(hits=hits,rows=outputs)
        print(title,hits)
    report["interventions"]=[]
    for prompt,cents in items:
        result=full.read(prompt)
        passed=(result[0] if result else None)==cents
        if not passed:print("MISSING" if result is None else "FAIL",prompt)
        report["interventions"].append(dict(prompt=prompt,cents=cents,result=result,passed=passed))
    print(sum(x["passed"] for x in report["interventions"]),"of",len(report["interventions"]))
_save(ROOT/("checks-"+tag+".json"),report)
