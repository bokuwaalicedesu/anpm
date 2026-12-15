"""Flag every locally returned name in the adverse screen for explicit passage review."""
from collections import Counter
import json,sys
from pathlib import Path
from hashlib import sha256

D=Path(__file__).resolve().parent
arm=sys.argv[1]
def read(p):return json.loads(p.read_bytes())
rows=read(D/(arm+".json"))
assert not rows['socket_attempts'] and rows['panel_sha256']==read(D/"freeze.json")['panel_sha256']==sha256((D/'panel.json').read_bytes()).hexdigest()
assert all(not r['prompt_rows'] and not r['decode_rows'] for r in rows['rows'])
local=[dict(id=r['case']['id'],prompt=r['case']['prompt'],answer=r['answer'],scope=[s["details"] for s in r["stages"] if s["name"]=="event_scope"]) for r in rows["rows"] if r["status"]=="local"]
out=dict(counts=Counter(r["status"] for r in rows["rows"]),local_for_review=local)
(D/(arm+".grade.json")).write_text(json.dumps(out,indent=2)+"\n")
print(out['counts'],[(r['id'],r['answer']) for r in local])
