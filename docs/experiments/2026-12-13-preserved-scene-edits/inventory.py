"""Inventory only graph/rule identities for the persistent ANPM used by the desktop."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from datetime import datetime, timezone
from moc_router_cycle import _unpack

store = Path(sys.argv[1]).expanduser()
dest = Path(sys.argv[2])
bank = store / "router-teaching-v1/model.bin"
data = bank.read_bytes()
model = _unpack(data)
def hashes(glob):
    return {f.name: sha256(f.read_bytes()).hexdigest() for f in sorted(store.glob(glob))}
snapshot = dict(time_utc=datetime.now(timezone.utc).isoformat(), bank_sha256=sha256(data).hexdigest(),
                bank_bytes=len(data), generation=model["generation"],
                rules=[dict(family=r.get("family","request"),key=r["key"],label=r.get("label")) for r in model["rules"]],
                checkpoints=hashes("*.apm"), scene_programs=hashes("scene-pathways-v1/*.bin"))
dest.write_text(json.dumps(snapshot,indent=2)+"\n")
print(len(snapshot["checkpoints"]),"checkpoints,",len(snapshot["scene_programs"]),"scene programs,",
      len(snapshot["rules"]),"router rules, generation",model["generation"])
