"""Aggregate unique teacher receipts belonging to the 24 observations and the clarified example."""
import json,sys,hashlib,statistics
from pathlib import Path
from datetime import datetime
d=Path(__file__).resolve().parent
sys.path.insert(0,str(d.parents[3]/'scripts'))
from moc_router_cycle import _save,FOLDER
base=Path.home()/'.local/state/anpm/pathways'/FOLDER/'role-probes'
prompts={p.stem:json.loads(p.read_bytes())['source'] for p in (d/'lessons').glob('*.json')}
prompts['clarified_badge']=json.loads((d/'clarified-badge.json').read_bytes())['source']
calls={}
def add(r,source,kind):
    if r.get('id'):
        calls[r['id']]=dict(id=r['id'],source=source,kind=kind,prompt=r.get('prompt_rows') or 0,
                            decode=r.get('decode_rows') or 0,ms=r.get('elapsed_ms') or 0)
for key,prompt in prompts.items():
    folder=base/hashlib.sha256(prompt.encode()).hexdigest()
    for f in folder.glob('*'):
        if f.suffix not in ('.json','.incomplete'):continue
        rr=json.loads(f.read_bytes());add(rr,key,'structured')
        for row in rr.get('incomplete_attempts',[]):add(row,key,'incomplete')
for r in json.loads((d/'reference-conversation.json').read_bytes()):
    add(r['teacher'],'H05','ordinary control')
floors={p.name:json.loads(p.read_bytes()).get('minimum_percent') for p in d.glob('*-ram.json')}
result={'counts':{'calls':len(calls),'prefill':sum(r['prompt'] for r in calls.values()),'decode':sum(r['decode'] for r in calls.values()),
        'teacher_ms_sum':round(sum(r['ms'] for r in calls.values()),1)},
        'ram_guard_observations':floors,'receipts':sorted(calls.values(),key=lambda x:(x['source'],x['kind'],x['id']))}
_save(d/'costs.json',result)
print(result['counts'])
for file in ('before','after-clarifications'):
    data=json.loads((d/(file+'.json')).read_bytes())
    rows=[r for r in data['records'] if r['group']=='Independent eligible']
    print(file,statistics.median(r['ms'] for r in rows),[(r['id'],r['variant'],r['answer']) for r in rows if r['id'] in ('H05','H08')])
