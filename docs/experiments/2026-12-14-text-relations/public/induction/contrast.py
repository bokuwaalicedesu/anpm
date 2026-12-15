from seed import CACHE, HERE
from moc_ram import RamAdmissions
from moc_three_port_teacher import directory, annotate, polarity, contrast
import json,os
assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
q=json.loads((HERE.parent/"194-201/batch/row-194.json").read_text())["prompt"]
store=RamAdmissions(CACHE)
folder=directory(store,q)
_,reply=annotate(folder,q)
yes,no=polarity(q,reply)
print(contrast(folder,q,yes,no), flush=True)
