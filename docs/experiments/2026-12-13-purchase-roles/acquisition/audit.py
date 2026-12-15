"""Inventory the study's native calls by request ID. Reused evidence counts once."""
from collections import Counter
from pathlib import Path
from statistics import median
import json
from moc_admission import ram_admission_store
from moc_purchase_operator_lessons import folder
from moc_router_cycle import _save

d=Path(__file__).resolve().parent
roots={'original_and_scope':d/'work','operators':folder(ram_admission_store()),'second_round':d.parent/'second-round/work'}
summary={};seen=set();req=[]
for kind,root in roots.items():
    ids=set();inputs=outputs=elapsed=0
    for file in sorted(root.rglob('*.json')):
        record=json.loads(file.read_bytes())
        if not isinstance(record,dict):continue
        n=record.get('native')
        if not isinstance(n,dict) or n.get('id') in seen or not n.get('id'):continue
        usage=n.get('usage') or {};i=usage.get('input',n.get('prompt_rows'));o=usage.get('output',n.get('decode_rows'))
        if type(i) is not int or type(o) is not int:continue
        i,o=int(i),int(o);uid=n['id'];ids.add(uid);seen.add(uid);inputs+=i;outputs+=o
        ms=n.get('elapsed_ms') or n.get('wall_ms') or 0;elapsed+=ms
        req.append(dict(id=uid,kind=kind,input=i,output=o,wall_ms=ms,finish=n.get('finish_reason'),location=str(file.relative_to(root))))
    summary[kind]=dict(requests=len(ids),prompt_positions=inputs,output_positions=outputs,summed_native_ms=round(elapsed,2))
_save(d/'native-costs.json',dict(measure='One native receipt per distinct teacher request ID, including unfinished calls and disagreements.',
                                  categories=summary,requests=req))
print(summary)
