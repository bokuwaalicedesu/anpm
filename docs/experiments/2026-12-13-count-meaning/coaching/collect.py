"""Re-teach a scored primary question, preserving the previous result and the separate final panels."""
from hashlib import sha256
import json,os
from pathlib import Path
from moc_count_scope_teacher import (VERSION,job_item,learn,enrich_report,refine,neutral_grade,
                                     confirm_neutral,equivalent_source)
from moc_count_scope_recheck import recheck,resolve_referents
from moc_choice_role_teaching import UnfinishedRoleProbe
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from inkling import save_report
here=Path(__file__).resolve().parent
if os.getenv('ANPM_RAM_SUPERVISOR_PID')!=str(os.getppid()):raise RuntimeError('Training under RAM supervision required')
study=here.parent
if not (study/'evaluation/after.json').exists():raise RuntimeError('First blind run must be recorded')
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
cases=json.loads((study/'evaluation/panel.json').read_bytes())['rows']
pos=[r for r in cases if r['group']=='Fresh independent wording']
neg=[r for r in cases if r['group']=='Fresh paired boundaries']
ledger=store.path/'count-scope-evidence'/VERSION
for pair in zip(pos,neg):
    for case in pair:
        require_headroom()
        dest=here/(case['id']+'.json')
        if dest.is_file():continue
        q=case['prompt'];item=job_item(store,q)
        try:
            audit=enrich_report(store,item,learn(store,item))
            result=resolve_referents(store,item,recheck(store,item,equivalent_source(store,item,
                    confirm_neutral(store,item,neutral_grade(store,item,refine(store,item,audit))))))
        except UnfinishedRoleProbe as e:
            result=dict(source=q,examples=[],reason=str(e))
        save_report(dest,result)
        conflict=(case['policy']!='count' and any(x.get('qualified') for x in result['examples']))
        if conflict:
            folder=store.path/'count-scope-evidence'/'rejected-coaching'/study.name
            folder.mkdir(parents=True,exist_ok=True)
        else:
            folder=ledger
        save_report(folder/(sha256(q.encode()).hexdigest()+'-final.json'),result)
        print(case['id'],[r['qualified'] for r in result['examples']],flush=True)
