"""Run ordinary source qualification against the existing graph, without serving publication."""
from pathlib import Path
from hashlib import sha256
import json,os,sys
from moc_receipt_role_teacher import applicable, nominated,observation,ground,repair_item_ownership,check_relationships,finalize,foreground_agrees
from moc_admission import ram_admission_store
from moc_router_cycle import _save
D=Path(__file__).resolve().parent
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
store=ram_admission_store()
for tag in sys.argv[1:]:
    case=D/'work'/tag
    fg=json.loads((case/'foreground.json').read_bytes());prompt=fg['prompt'];n=fg['native']
    if not n or n['finish_reason']!='eos':raise ValueError('Incomplete foreground answer: '+tag)
    info=dict(id=tag,source_id=sha256(prompt.encode()).hexdigest(),foreground_id=n['id'])
    item=dict(prompt=prompt,teacher_id=n['id'],teacher_finish=n['finish_reason'],teacher_answer=n['answer'])
    try:
        if not applicable(item) or not nominated(case,prompt):raise ValueError('Purchase intent was not established.')
        obs=repair_item_ownership(case,observation(case,prompt))
        row=ground(obs);_save(case/'grounded.json',row)
        if not foreground_agrees(item['teacher_answer'],row['cents']):raise ValueError('Conflicting foreground price')
        checks=check_relationships(row,case);result=finalize(obs,checks,store)
        result['foreground_teacher_id']=n['id'];_save(case/'qualified.json',result)
        info.update(status='qualified',cents=result['cents'],probes=len(checks))
    except ValueError as e:info.update(status='withheld',reason=str(e))
    if not (case/'initial-decision.json').exists():_save(case/'initial-decision.json',info)
    _save(case/'decision.json',info)
    print(info,flush=True)
