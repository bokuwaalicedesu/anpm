from pathlib import Path
import os,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import dependency_words
from moc_ram import RamAdmissions
from moc_router_cycle import _save
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
s=RamAdmissions(Path.home()/".local/state/anpm/pathways")
data=dependency_words(s)
_save(HERE/"cardinal.json",data)
print(data)
