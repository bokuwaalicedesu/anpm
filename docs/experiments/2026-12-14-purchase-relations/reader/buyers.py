"""Run only the ordinary buyer probes on the connected teacher's signed observations."""
import json
from pathlib import Path
import sys
from moc_admission import ram_admission_store
from moc_purchase_actors import annotated
from moc_router_cycle import _save
from moc_training_supervisor import supervise
root=Path(__file__).resolve().parent
if len(sys.argv)==1:
    raise SystemExit(supervise([sys.executable,__file__,"work"],root/"buyers-ram.json"))
rows=[json.loads(p.read_bytes()) for p in sorted((root.parent/'acquisition/work').glob('*/qualified.json'))]
result=annotated(ram_admission_store(),rows)
_save(root/"buyers.json",{r['source_id']:r.get('actors') for r in result})
