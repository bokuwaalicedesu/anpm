"""Hash the serving checkpoint directory without copying unrelated teacher logs or prompts into the report."""
from hashlib import sha256
import json,sys
from pathlib import Path
here=Path(__file__).resolve().parent
arm,snapshot=sys.argv[1:];root=Path(snapshot);records={}
for p in sorted(root.glob('*.apm')):
 b=p.read_bytes();records[p.name]=dict(bytes=len(b),sha256=sha256(b).hexdigest())
wire=json.dumps(records,sort_keys=True,separators=(',',':')).encode()
photo=dict(snapshot=str(root.resolve()),serving_checkpoints=len(records),checkpoint_file_bytes=sum(r['bytes'] for r in records.values()),
           index_sha256=sha256(wire).hexdigest(),files=records)
if len(sys.argv)==3:
 out=here/(arm+'-checkpoints.json')
 if out.is_file():assert json.loads(out.read_bytes())==photo
 else:out.write_text(json.dumps(photo,indent=2)+'\n')
