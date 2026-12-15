"""Challenge the signed code on a third relation from a completely empty store."""
import os,runpy,time
from pathlib import Path
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_conversation import InventoryConversation
from moc_router_cycle import _save,FOLDER
from moc_ram_guard import require_headroom
D=Path(__file__).resolve().parent
C=Path.home()/'.cache/anpm/study/2026-12-14-text-relations/comparison'
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid()) and not C.exists()
os.environ.update(ANPM_CHECKPOINT_DIR=str(C),ANPM_ROUTER_TEACHING="auto",ANPM_ROUTER_MAX_WAIT_S="0", ANPM_AUTO_SLEEP="off")
store=ram_admission_store(C)
q="Who is taller?\nIvy is taller than Leon."
start=time.perf_counter()
a=ask_moc(q,admissions_path=store,conversation=InventoryConversation(),grounded=True,save=False)
ms=(time.perf_counter()-start)*1000
_save(D/'foreground.json',dict(prompt=q,wall_ms=ms,request=a))
print(a['answer'],a.get('router_feedback'),flush=True)
feed=a['router_feedback']
assert feed['decision']=='queued'
reply=runpy.run_path('scripts/run-phase3-batch.py')['wait_for_job'](C/FOLDER,feed['id'],500)
_save(D/'worker.json',dict(feedback=reply,elapsed_s=time.perf_counter()-start))
print(reply['decision'],reply['reason'],flush=True)
deadline=time.monotonic()+210
while list((C/FOLDER/"pending").glob("*.json")):
    require_headroom()
    assert time.monotonic()<deadline
    time.sleep(.2)
