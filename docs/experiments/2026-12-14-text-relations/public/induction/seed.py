"""Create a study copy of the post-public store and stage teacher annotation."""
from pathlib import Path
import json, shutil
from moc_ram import RamAdmissions
from moc_three_port_teacher import directory, annotate, solve
import os
HERE = Path(__file__).resolve().parent
CACHE = Path.home()/".cache/anpm/study/2026-12-14-text-relations/public/induction"
if __name__ == "__main__":
    assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
    src = json.loads((HERE.parent/"194-201/batch/row-194.json").read_text())
    archive = json.loads((HERE.parent/"202-209/checkpoint-after.json").read_text())
    if not CACHE.exists():
        shutil.copytree(archive["snapshot"], CACHE)
    store = RamAdmissions(CACHE)
    q = src["prompt"]
    folder=directory(store,q)
    folder.mkdir(exist_ok=True,parents=True)
    print(annotate(folder,q), flush=True)
    print(solve(folder,"independent",q), flush=True)
