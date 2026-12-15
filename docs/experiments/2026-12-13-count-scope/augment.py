"""Run the same generic authoring policy once per applicability dimension."""
import json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_count_scope_teacher import *
from moc_count_scope_teacher import _messages,_read_or_ask,_save
from moc_ram import RamAdmissions
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
store=RamAdmissions(Path.home()/".local/state/anpm/pathways")
for i,g in enumerate(GUARDS):
    out=HERE/"augmentation"/(g+".json"); out.parent.mkdir(exist_ok=True)
    if out.is_file(): continue
    source=f"Independent authoring for property {g}."
    item=job_item(store,source)
    report=novel_pair(item,g,i+2)
    augmented=enrich_report(store,item,report)
    _save(out,{"raw":report,"grounded":augmented})
    print(g,[(x["qualified"],x["prompt"]) for x in augmented["examples"]],flush=True)
