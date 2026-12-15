"""Second interval study after scoring. Receives only observed questions."""
from hashlib import sha256
import json, os, shutil,sys
from pathlib import Path
from time import perf_counter_ns

os.environ.update(ANPM_ROUTER_TEACHING='off',ANPM_AUTO_SLEEP='off',ANPM_SLEEP_GENERATIONS='off')
import moc_interval_induction as m
from moc_client import ask_moc
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
D=Path(__file__).resolve().parent
root=Path.home()/'.cache/anpm/study/2026-12-14-phase3-resumed'
baseline=root/'186-193/after'
target=root/'interval-coaching'

def read(f):return json.loads(f.read_bytes())
def digest(f):return sha256(f.read_bytes()).hexdigest()
def item(q,fg):
    n=fg["native"]
    assert n and n["route"]=="inkling" and n["finish_reason"]=="eos"
    return dict(prompt=q,teacher_id=n["id"],teacher_adapter="native",
                teacher_answer=n["answer"],teacher_finish=n["finish_reason"])

def main():
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
    if not target.exists():shutil.copytree(baseline,target)
    store=RamAdmissions(target)
    for tag,q in read(D/'observed.json').items():
        w=D/tag;w.mkdir(exist_ok=True)
        require_headroom()
        first=w/'foreground.json'
        if not first.is_file():
            start=perf_counter_ns()
            run=ask_moc(q,admissions_path=target,grounded=True,save=False)
            elapsed=(perf_counter_ns()-start)/1e6
            _save(first,dict(native=run['native'],route=run['route'],answer=run['answer'],wall_ms=elapsed))
        obs=item(q,read(first))
        print(tag,obs["teacher_answer"][-110:],flush=True)
        if 'foreground' in sys.argv:continue
        if (w/'result.json').exists():continue
        start=perf_counter_ns()
        result=m.qualify(obs,store,"duration")
        elapsed=(perf_counter_ns()-start)/1e6
        folder=m.teacher_directory(obs,store)
        print(tag,result,flush=True)
        if folder.exists():shutil.copytree(folder,w/'evidence',dirs_exist_ok=True)
        _save(w/'result.json',dict(result=result,wall_ms=elapsed,module=digest(Path(m.__file__)),
                   binding=digest(Path(m.__file__).with_name("moc_interval_binding.py"))))
if __name__=='__main__':main()
