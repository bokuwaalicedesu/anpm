"""Attribute the delta of two C++ snapshot measurements to immutable records."""
import json
from collections import defaultdict
from pathlib import Path
from hashlib import sha256
import sys
from moc_ram import Packed,Resident
from moc_packed_index import ENTRY
folder=Path(__file__).resolve().parent
root=Path(sys.argv[1])
report=json.loads((folder.parent/"memory-final.json").read_text())
assert not report["removed"] and not report["changed"]
stats=defaultdict(lambda:dict(records=0,requested_bytes=0))
records=[]
for name in report["added"]:
    path=root/name
    assert sha256(path.read_bytes()).hexdigest()==report["after"]["top_level_checkpoints"][name]
    packed=Packed.read(path,bytes.fromhex(path.stem))
    data=Resident.from_packed(packed)
    ctx=json.loads(packed.contract)
    size=ENTRY.size+len(data.nodes)+len(data.edges)+len(data.program)
    group=ctx.get("policy",ctx.get("domain"))
    records.append(dict(context=ctx,checkpoint=name,header=ENTRY.size,requested_bytes=size))
    stats[group]['records']+=1
    stats[group]['requested_bytes']+=size
assert sum(row["requested_bytes"] for row in records)==report["delta_bytes"]["packed_index_bytes"]
print(json.dumps(stats,indent=2))
out=dict(aggregated=stats,records=records)
file=folder/"growth.json"
if file.exists():assert json.loads(file.read_bytes())==out
else:file.write_text(json.dumps(out,indent=2)+"\n")
