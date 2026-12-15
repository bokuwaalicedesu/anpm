"""Verify whether selecting per carrier determines the requested output ports, then remove that relation."""
import json,os,sys
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_count_scope_teacher import _json_schema,job_item,_messages
from moc_choice_role_teaching import _read_or_ask
from moc_admission import ram_admission_store
from moc_router_cycle import _save
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
r=json.loads((d/'lessons/H05.json').read_bytes())['examples'][0];p=r['prompt'];item=job_item(ram_admission_store(),p)
schema=_json_schema({"assigned_things":{"type":"string"},"requested_fields":{"type":"string"},"relationship":{"type":"string"},
                     "complete_without_another_choice":{"type":"boolean"}})
cue='First solve the story as worded. Identify what receives each chosen symbol, what parts form a completed output, and whether the assignments fully specify those parts. Explain their relationship. If the text leaves extra parts with no assignments, mark false.'
queries=[('source',p),('changed_count',p.replace('two mandatory','five mandatory')),
         ('different_role',p.replace('Both wheels','Two nearby unrelated clocks'))]
out=[];cache=[]
for name,task in queries:
    q=_read_or_ask(item,_messages('Interpret referring expressions in the user’s actual word problem. Ground the answer in the text.',task+'\n\n'+cue),schema,cache)
    out.append(dict(case=name,prompt=task,id=q['id'],answer=q['structured']))
    _save(d/'role-witness.json',out)
    print(name,q['structured'],flush=True)
