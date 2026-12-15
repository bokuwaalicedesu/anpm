"""Acquire user clarification as a new source; preserve the ambiguous original."""
import json,os,sys
from pathlib import Path
from hashlib import sha256
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_count_scope_teacher import (VERSION,job_item,learn,enrich_report,refine,neutral_grade,
                                    confirm_neutral,equivalent_source)
from moc_count_scope_recheck import recheck,resolve_referents
from moc_admission import ram_admission_store
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=ram_admission_store()
source=json.loads((d/'lessons/H05.json').read_bytes())['source']
prompt=source.replace("Both wheels","Those fields are the two wheels, one field per wheel. Both wheels")
require_headroom();item=job_item(store,prompt)
a=learn(store,item);b=enrich_report(store,item,a);c=refine(store,item,b)
d0=equivalent_source(store,item,confirm_neutral(store,item,neutral_grade(store,item,c)))
record=resolve_referents(store,item,recheck(store,item,d0))
_save(d/'clarified-badge.json',record)
_save(store.path/'count-scope-evidence'/VERSION/(sha256(prompt.encode()).hexdigest()+'-final.json'),record)
print(prompt,[(r['qualified'],r.get('referent_audit')) for r in record['examples']],flush=True)
