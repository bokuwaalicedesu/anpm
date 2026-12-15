"""Post-exam request and automatic teaching job, using only the observed user text."""
from pathlib import Path
import os,shutil,json,runpy
from hashlib import sha256
from time import sleep,monotonic
from inkling import save_report
from moc_ram_guard import require_headroom
import moc_router_cycle as cycle
import moc_interval_induction as m
from moc_ram import RamAdmissions
from moc_client import ask_moc
from moc_conversation import InventoryConversation
D=Path(__file__).resolve().parent
ROOT=Path.home()/".cache/anpm/study/2026-12-14-phase3-resumed"
old=ROOT/'coached-interval-after'
shadow=ROOT/'F138-coaching'
def read(f):return json.loads(f.read_bytes())
def digest(f):return sha256(f.read_bytes()).hexdigest()
def main():
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
    require_headroom()
    if not shadow.exists():shutil.copytree(old,shadow)
    os.environ['ANPM_CHECKPOINT_DIR']=str(shadow)
    receipt=D/'answer.json'
    q=read(D/'observed.json')['F138']
    if not receipt.exists():
        start=monotonic()
        run=ask_moc(q,admissions_path=RamAdmissions(shadow),grounded=True,conversation=InventoryConversation(),save=False)
        elapsed=(monotonic()-start)*1000
        save_report(receipt,dict(answer=run["answer"],wall_ms=elapsed,route=run['route'],native=run['native'],
                                 feedback=run.get("router_feedback")))
    first=read(receipt)
    feed=first['feedback']
    assert feed['decision'] in ('queued','duplicate')
    journal=shadow/cycle.FOLDER
    review=runpy.run_path('scripts/run-phase3-batch.py')['wait_for_job'](journal,feed['id'],420)
    save_report(D/'worker.json',review)
    print(review['decision'],review['reason'],flush=True)
    deadline=monotonic()+120
    while list((journal/'pending').glob('*.json')):
        require_headroom();assert monotonic()<deadline
        sleep(.25)
    records=[]
    for f in (journal/"done").glob("*.json"):
        x=read(f)
        if x.get('teacher_id')==first["native"]["id"] and x.get('id')!=feed["id"]:
            records.append(x)
    save_report(D/"auxiliary.json",records)
    store=RamAdmissions(shadow); proof=m.teacher_directory(review,store)
    if proof.is_dir():shutil.copytree(proof,D/'evidence',dirs_exist_ok=True)
    print("Resolved all pending jobs.")
if __name__=='__main__':main()
