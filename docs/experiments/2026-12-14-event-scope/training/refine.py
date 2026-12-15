"""Submit the signed source from the earlier withheld review to the updated ordinary verifier."""
import os, time
from source import S,D
from moc_router_cycle import _save,_read,_teach,FOLDER
assert os.environ.get("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
snap=S/"augmented"
feed=_read(D/"source.json")["request"]["router_feedback"]["id"]
item=_read(snap/FOLDER/"done"/(feed+".json"))
label=item["probes"][0]["label"]
tic=time.monotonic()
res=_teach(dict(item,store=str(snap)),lambda *args:label)
print(res,flush=True)
_save(D/"refined.json",dict(source_review_id=item["id"],decision=res,wall_ms=(time.monotonic()-tic)*1000))
