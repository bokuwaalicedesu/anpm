"""Acquire native observations for previously opened purchase questions, text only."""
from pathlib import Path
import json,os
from moc_client import ask_moc
from moc_receipt_role_teacher import observation,nominated
from moc_ram_guard import require_headroom
from moc_router_cycle import _save
os.environ['ANPM_ROUTER_TEACHING']='off'
D=Path(__file__).resolve().parent
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
prompts={r['id']:r['prompt'] for r in json.loads((D/'observed.json').read_bytes())}
for j in (2,5,4,8,1,3,6,7):
 tag='RP%02d'%j;prompt=prompts[tag]
 case=D/'work'/tag;case.mkdir(parents=True,exist_ok=True)
 if not (case/'foreground.json').exists():
    require_headroom()
    out=ask_moc(prompt,save=False,general_max_tokens=2600)
    _save(case/'foreground.json',{k:out.get(k) for k in ('id','prompt','native','route','route_kind','answer','request_us','prompt_rows','decode_rows')})
 hit=nominated(case,prompt);x=observation(case,prompt)
 print(tag,hit,x['ports'],x['items'],x['cents'],flush=True)
