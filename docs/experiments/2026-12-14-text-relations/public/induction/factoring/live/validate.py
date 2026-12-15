from moc_rate_composition import compile_groups,active_sources
from moc_ram import RamAdmissions
from pathlib import Path
import os,shutil
BASE=Path.home()/".cache/anpm/study/2026-12-14-text-relations/public"
SHADOW=BASE/"clause-nominee"
if __name__=="__main__":
 assert os.environ["ANPM_RAM_SUPERVISOR_PID"]==str(os.getppid())
 if not SHADOW.exists():shutil.copytree(BASE/"alias-nominee",SHADOW)
 store=RamAdmissions(SHADOW)
 print([len(x) for x in active_sources(store)],flush=True)
 groups,checks,key=compile_groups(store)
 print([len(g) for g in groups],checks,key,flush=True)
