"""Cross-domain operator diagnostic. Neither observed J nor V text enters training."""
import json,sys,os
from pathlib import Path
d=Path(__file__).resolve().parent;sys.path.insert(0,str(d.parents[4]/'scripts'))
from moc_count_finite_relations import build,match
from moc_count_scope_teacher import reviewed_rows
from moc_ram import RamAdmissions
from moc_count_meaning import stem
from moc_router_cycle import _save
from moc_count_tiles import Assertions,from_sources,VERSION
s=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/after')
rows=reviewed_rows(s);audit=d.parents[1]/'evaluation'
tests=json.loads((audit/'panel.json').read_bytes())['rows']
for x in tests:
 if x['id'].startswith(('J','V')):assert all(x['prompt']!=r['prompt'] for r in rows)
sel=json.loads((d.parents[1]/'transfer/lexicon/verified.json').read_bytes())['selection']
sem=json.loads((d/'finite-operators.json').read_bytes());sem['different']=json.loads((d/'equality-resolved.json').read_bytes())
# Probe receipts are durable before the grouped worker writes its index.
if not sem.get("repeat"):
 p=d/'finite-operator-receipts';b={}
 for f in p.glob('repeat-*-0.json'):
    alt=f.with_name(f.name.replace('-0.json','-1.json'))
    if alt.is_file():
       reads=[json.loads(g.read_bytes())['native'] for g in (f,alt)]
       if [v['structured']['reply'] for v in reads]==['YES','NO']:b[stem(f.name.split('-')[1])]=[v['id'] for v in reads]
 sem["repeat"]=b
sem["repeat"].update(json.loads((d/"event-counts.json").read_bytes()))
op=build(rows,json.loads((d/'change-operators.json').read_bytes()),sem,{stem(w):id for w,id in sel})
_save(d/'finite-model.json',op)
result=[]
for x in tests:
 observed=match(op,x['prompt'])
 result.append(dict(id=x['id'],pair=[observed[0].choices,observed[0].slots] if observed else None,
                    expected=[x['choices'],x['slots']] if x.get('policy')=='count' else None))
controls=json.loads((d/'finite-controls.json').read_bytes())
for x in controls:
 observed=match(op,x['q'])
 result.append(dict(id=x['id'],pair=[observed[0].choices,observed[0].slots] if observed else None,expected=x['expected']))
_save(d/'finite-audit.json',result)
print('surfaces',{k:sorted(op[k]) for k in ('perturb','ordering','effect','repeat','question','permit','select')})
wins=[x for x in result if x['pair'] is not None];print(wins)
