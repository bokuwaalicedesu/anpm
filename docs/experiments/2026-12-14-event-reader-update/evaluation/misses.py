"""Inspect which pieces of a deferred freely worded question the frozen reader recognized."""
import json
from pathlib import Path
import socket
import sys
from moc_event_scope import _split_request, _bind_question, _facts, _groups, _decision
from moc_event_updates import load_model
from moc_ram import RamAdmissions

assert socket.if_nameindex()==[(1,"lo")]
D=Path(__file__).resolve().parent
model=load_model(RamAdmissions(Path(sys.argv[1]).resolve()))
data=json.loads((D/"after/fresh.json").read_bytes())
rows=[]
for run in data["rows"]:
    case=run["case"]
    if case["group"]!="free" or run["status"]!="deferred":
        continue
    query=case["prompt"]
    split=_split_request(query)
    item=dict(id=case["id"],prompt=query,split=bool(split))
    if split:
        q,i,j=split
        reading=_bind_question(q,model)
        facts=_facts(query,i,j,model)
        groups=_groups(facts) if facts else None
        item.update(question=q,bound_question=reading,all_facts_read=bool(facts),event_groups_formed=bool(groups))
        if reading and groups:
            rank,scope=reading
            item["decision"]=_decision(groups,scope,rank)
        else:
            item["decision"]=None
    rows.append(item)
(D/"after/free-misses.json").write_text(json.dumps(rows,indent=2)+"\n")
print([(r["id"],r.get("bound_question"),r.get("all_facts_read")) for r in rows])
