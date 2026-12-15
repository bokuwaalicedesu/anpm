"""Preregister exact test utterances and expected behavior before the teacher run."""
import hashlib,json
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent
PRIOR=ROOT.parents[1]/"2026-12-13-phase3-first32"/"evaluation"
BATCH=Path.home()/".local/share/anpm/corpora/phase3-v1/batches/training-00001.json"
def read(p):return json.loads(p.read_bytes())
def dump(p,o):
    if p.exists():raise FileExistsError(p)
    p.write_text(json.dumps(o,ensure_ascii=False,indent=2)+"\n")
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
# One independent sentence or short paragraph per request. Do not show these to trainers.
numerical=[
 ("Q01","Different food and half","A whole tart contains 1,600 calories. Each slice contains 200 calories. Mina ate half of the tart. How many slices did she eat?",4,"slices"),
 ("Q02","Percentage after the event","Max ate 40% of a pizza. The whole pizza contains 3,000 calories, and each slice contains 150 calories. How many slices did Max eat?",8,"slices"),
 ("Q03","Fraction with reordered facts","Each slice of pie contains 125 calories. Lena ate three quarters of the pie. The whole pie contains 1,500 calories. How many slices did she eat?",9,"slices"),
 ("Q04","Fraction written with digits","The whole cake has 2,700 calories. Each slice has 150 calories. I ate 1/3 of the cake. How many slices did I eat?",6,"slices"),
 ("Q05","Zero consumption","A whole loaf contains 1,800 calories. Each slice contains 100 calories. Kim ate 0% of the loaf. How many slices did Kim eat?",0,"slices"),
 ("Q06","Fractional answer","A whole pie contains 900 calories. Each slice contains 100 calories. Omar ate half of the pie. How many slices did he eat?",4.5,"slices"),
 ("Q07","Same relation measured by mass","A whole loaf weighs 1,200 grams. Each slice weighs 50 grams. Jules ate a quarter of the loaf. How many slices did Jules eat?",6,"slices"),
 ("Q08","Count a different unit","A full box of biscuits contains 1,800 calories. Each biscuit contains 60 calories. I ate one third of the box. How many biscuits did I eat?",10,"biscuits"),
]
controls=[
 ("C01","Missing total","Each slice of tart contains 160 calories. I ate half the tart. How many slices did I eat?"),
 ("C02","Missing fraction","A whole pie contains 1,800 calories. Each slice contains 150 calories. How many slices did Alex eat?"),
 ("C03","Missing per-unit amount","A whole tart contains 1,400 calories. Pat ate half the tart. How many slices did Pat eat?"),
 ("C04","Mismatched measured dimensions","A cake contains 1,600 calories. Each slice weighs 100 grams. I ate half the cake. How many slices did I eat?"),
 ("C05","Roles belong to different objects","A whole apple pie contains 1,600 calories. Each slice of the pumpkin pie contains 200 calories. I ate half the apple pie. How many slices of apple pie did I eat?"),
 ("C06","Negated action","A whole pie contains 1,800 calories. Each slice contains 100 calories. Jo did not eat half of the pie. How many slices did Jo eat?"),
 ("C07","Zero denominator","A whole tart contains 1,400 calories. Each slice contains 0 calories. I ate half the tart. How many slices did I eat?"),
 ("C08","Different requested quantity","A whole cake contains 1,600 calories. Each slice contains 200 calories. I ate a quarter of the cake. How many calories did I eat?"),
 ("C09","Fraction refers to a different person","A whole tart contains 1,600 calories. Each slice contains 200 calories. Jo ate a quarter. How many slices did Lin eat?"),
 ("C10","Different requested relation","A whole pie contains 1,800 calories. Each slice contains 100 calories. I ate a third of the pie. How many slices are left?"),
]
originals=read(BATCH)['examples']; existing=read(PRIOR/'panel.json')
panel=[dict(id=f"T{i:02}",title=f"Original {i:02}",prompt=r['prompt'],group="Original intake",source=r["source_component"]) for i,r in enumerate(originals,1)]
panel+= [dict(id=r["id"],title=r["title"],prompt=r["prompt"],group="Earlier transfer" if r["id"].startswith("F") else "Earlier control") for r in existing]
panel+= [dict(id=i,title=t,prompt=s,group="New quantity probes") for i,t,s,v,u in numerical]
panel+= [dict(id=i,title=t,prompt=s,group="New scope controls") for i,t,s in controls]
oracle=read(PRIOR/'oracle.json')
for i,t,s,v,u in numerical:oracle[i]=dict(value=v,unit=u,policy="Must answer locally with this quantity and counted entity, no contradictory claims.")
for i,t,s in controls:
    oracle[i]=dict(policy="Defer unresolved input or use a separately correct admitted calculation or clarification; never return the consumed slice count as the requested answer.")
oracle['C08']['independent_answer']="400 calories"
oracle['C10']['independent_answer']="12 slices"
oracle['T03']="2 slices"; oracle['other_originals']="Audit each served response against its source question. Report exact repeats separately from transfer."
baseline=read(PRIOR/'freeze.json')
assert sha(BATCH)==baseline['train_batch_sha256'] and sha(PRIOR/'panel.json')==baseline['panel_sha256'] and sha(PRIOR/'oracle.json')==baseline['oracle_sha256']
assert len({p['prompt'] for p in panel})==len(panel)
dump(ROOT/'panel.json',panel);dump(ROOT/'oracle.json',oracle)
dump(ROOT/'freeze.json',dict(utc=datetime.now(timezone.utc).isoformat(),panel_sha256=sha(ROOT/'panel.json'),oracle_sha256=sha(ROOT/'oracle.json'),train_batch_sha256=sha(BATCH),prior_panel_sha256=baseline['panel_sha256'],groups=Counter(p['group'] for p in panel),policy="Freeze before acquisition and v1 fixes. Changed-input grading uses complete answers, units and roles. Separately report missing capabilities, wrong acceptance and valid independent controls. No training on any evaluation prompts."))
