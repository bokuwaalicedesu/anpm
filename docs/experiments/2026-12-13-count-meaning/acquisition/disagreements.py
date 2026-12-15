"""Obtain independent concrete scope judgments for contested scalar answers and incomplete source audits."""
import json, os, sys
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[3]
sys.path.insert(0,str(root/'scripts'))
from moc_count_scope_teacher import job_item, _messages, _json_schema
from moc_choice_role_teaching import _read_or_ask
from moc_router_cycle import _save
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
assert os.environ.get('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
directory=here/'disagreements'
directory.mkdir(exist_ok=True)
for file in sorted((here/'lessons').glob('*.json')):
    event=json.loads(file.read_bytes());source=event['source']
    if (directory/file.name).is_file():continue
    if event['examples'] and not any(r.get('neutral_check',{}).get('final_answer')=='UNDETERMINED' for r in event['examples']):continue
    require_headroom()
    item=job_item(store,source);cache=[]
    tests=[
      ('reuse', 'Under the literal rules of the supplied task, take any one available choice. Could every position receive that same choice? Give GUARANTEED only when the task supplies permission, IMPOSSIBLE for an explicit ban, and UNRESOLVED when either policy fits. Do not silently set a default.', ['GUARANTEED','IMPOSSIBLE','UNRESOLVED']),
      ('models', 'Compare two imaginary rule sheets: on one, a used alternative stays available at every position; on the other, using an alternative removes it from all future choices. Read the supplied problem: which sheets are consistent with what it explicitly says about availability? Use your judgment of the actual wording, not counting conventions.', ['BOTH_POSSIBLE','STAYS_ONLY','REMOVED_ONLY','NEITHER']),
    ]
    results={}
    for name,system,values in tests:
        receipt=_read_or_ask(item,_messages(system,source),_json_schema({'reading':{'type':'string','enum':values}}),cache)
        results[name]={'label':receipt['structured']['reading'],'native_id':receipt['id']}
    _save(directory/file.name,{'source':source,'results':results})
    print(file.stem,results,flush=True)
