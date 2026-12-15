import os, json, shutil
from pathlib import Path
from moc_ram import RamAdmissions
from moc_three_port_teacher import directory, annotate, solve
HERE = Path(__file__).resolve().parent
BASE = Path.home()/'.cache/anpm/study/2026-12-14-text-relations/public'
TRAIN = BASE/'coached'
CASES = json.loads((HERE.parents[2]/'evaluation/distance/misses.json').read_bytes())
assert set(CASES)=={"D01","D02","D03","D04"}
if __name__=="__main__":
    assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
    if not TRAIN.is_dir():
        shutil.copytree(BASE/"nominee", TRAIN)
    store=RamAdmissions(TRAIN)
    for key,q in CASES.items():
        path=directory(store,q)
        path.mkdir(parents=True,exist_ok=True)
        try:
            print(key, annotate(path,q),flush=True)
            print(key, solve(path,"independent",q),flush=True)
        except Exception as e: print(e,flush=True)
