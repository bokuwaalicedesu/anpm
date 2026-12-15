"""Count native requests once and reconcile against route/token/finish events from the local engine."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re,time
import argparse
here=Path(__file__).resolve().parent; study=here.parent
personal=Path.home()/'.local/state/anpm/pathways'
baseline=Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/before'
cutover=baseline.stat().st_ctime
offset=time.time()-time.monotonic()
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--through-utc',help='Include service events only through this ISO 8601 timestamp.')
args=parser.parse_args()
stamp=(here/'cutoff-utc.txt')
explicit=args.through_utc or (stamp.read_text().strip() if stamp.is_file() else None)
end_epoch=datetime.fromisoformat(explicit).timestamp() if explicit else time.time()
begin_us=int((cutover-offset)*1e6)
end_us=int((end_epoch-offset)*1e6)
def read(p):
    try:return json.loads(p.read_bytes())
    except (OSError,ValueError):return None
def nodes(x):
    if isinstance(x,dict):
        yield x
        for y in x.values(): yield from nodes(y)
    elif isinstance(x,list):
        for y in x:yield from nodes(y)
valid=re.compile(r'^[a-f0-9]{32}$').fullmatch
ids={};docs=defaultdict(set);raw_service={}
def add(row,family,tag,src,prio=2):
    uid=row.get('id');a=row.get('prompt_rows');b=row.get('decode_rows');ms=row.get('elapsed_ms')
    if not isinstance(uid,str) or not valid(uid) or not isinstance(a,int) or not isinstance(b,int) or not a: return
    duration=ms if isinstance(ms,(int,float)) else None
    docs[uid].add(str(src))
    prior=ids.get(uid)
    if prior:
        assert (prior['prompt'],prior['decode'])==(a,b),(uid,a,b,prior)
        if prior['priority']<=prio:return
    ids[uid]=dict(id=uid,group=family,kind=tag,prompt=a,decode=b,ms=duration,priority=prio)
def absorb(x,family,tag,src,prio=2):
    for row in nodes(x):
        add(row,family,'incomplete' if row.get('finish_reason')=='limit' or row.get('qualification_incomplete') else tag,src,prio)
def lines(p):
    return [json.loads(line) for line in gzip.open(p,'rt') if line.strip()]
# Explicit provenance inventories take priority over generic duplicate references.
for r in lines(study/'acquisition/teacher-inventory.jsonl.gz'):
    add(dict(id=r['id'],prompt_rows=r['prompt'],decode_rows=r['decode'],elapsed_ms=r['ms']),
        {'operator curricula':'Cross-source assignment and relation curricula','assertions':'Qualification of assertion operators'}.get(r['source'],'Historical source and ambiguity qualification'),r['kind'],r['source'],1)
p=study/'language/native-receipts.jsonl.gz'
if p.is_file():
    for r in lines(p):add(r,'Teacher-authored language and full-question practice',r.get('group','language'),p.relative_to(study),1)
def family_for_prefix(s):
    return {'count-assertion-tiles.v1':'Predicate contrasts and relation alignment',
            'count-object-interventions-v1':'Entity and argument-scope interventions',
            'count-predicate-lexicon-v1':'Predicate vocabulary and independent verification',
            'count-typed-clause-contrasts-v1':'Typed-clause qualification',
            'count-operand-interventions.v1':'Teacher operand and role interventions',
            'meaning-examples':'Teacher-authored language and full-question practice',
            'independent-count-pairs-v1':'Teacher-authored language and full-question practice',
            'ordered-count-scope-v1':'Historical source and ambiguity qualification',
            'guard-language-v3':'Restored or repeated guard acquisition'}.get(s,'Other count-scope teaching · '+s)
# Reused historical receipts can be newly copied files; the native clock window excludes them.
for p in (personal/'count-scope-evidence').rglob('*'):
    if not p.is_file() or p.suffix not in ('.incomplete','.json'):continue
    src=p.relative_to(personal);prior=baseline/src
    if prior.is_file() and prior.read_bytes()==p.read_bytes():continue
    absorb(read(p),family_for_prefix(src.parts[1]),'verified or reviewed',src,5)
# Assign role-probe packets to the actual originating source job.
panel=read(study/'evaluation/panel.json')['rows'];keymap={}
for r in panel:keymap[sha256(r['prompt'].encode()).hexdigest()]=r['id']
for p in (personal/'router-teaching-v1/role-probes').rglob('*'):
    if p.suffix not in ('.json','.incomplete'):continue
    src=p.relative_to(personal);prior=baseline/src
    if prior.is_file() and prior.read_bytes()==p.read_bytes():continue
    key=keymap.get(p.parent.name,'')
    family='Later coaching on the opened J/V panel' if key.startswith(('J','V')) else 'Historical source and ambiguity qualification' if key else 'Other structured role probes'
    absorb(read(p),family,'incomplete' if p.suffix=='.incomplete' else 'structured role review',src,2)
# Cover teacher returns stored only in the project (ordinary controls and rejected calls included).
for folder,fam,prio in [('acquisition','Historical source and ambiguity qualification',2),
        ('role-transfer','Teacher operand and role interventions',3),('coaching','Later coaching on the opened J/V panel',1),
        ('transfer','Predicate vocabulary and predicate qualification',4),('language','Teacher-authored language and full-question practice',3),
        ('clarification','Grounded clarification',4),('symbols','Withheld alphabet interventions',1),('textbook','Finite-language constructor teaching',2)]:
    for p in (study/folder).rglob('*.json'):absorb(read(p),fam,'project receipt',p.relative_to(study),prio)
for p in (study/'evaluation').glob('*-teacher.json'):
    absorb(read(p),'Matched inference controls','bypass',p.relative_to(study),0)
# Avoid storing unrelated prompts. Only compare request IDs, counts, and boundary/finish events.
f=personal.parent/'native-events.jsonl'
with f.open('rb') as handle:
    for raw in handle:
        try:
            tick=int(raw.rsplit(b'"monotonic_us":',1)[1].split(b'}',1)[0].strip())
        except (ValueError,IndexError):continue
        if tick<begin_us or tick>end_us:continue
        row=json.loads(raw);uid=row.get('request_id')
        if not uid:continue
        rr=raw_service.setdefault(uid,{'id':uid,'tokens':0,'route_us':None,'finish_us':None,'finish':None})
        k=row.get('kind')
        if k=='route':rr.update(prompt=row.get('prompt_tokens'),route_us=tick)
        elif k=='token':rr['tokens']+=1
        elif k=='finish':rr.update(finish_us=tick,finish=row.get('reason'))
# Rejected symbol trials sometimes preserve IDs rather than duplicate full token receipts.
# Join these attributable IDs with the native route and sampled-token count, excluding partial streams.
for p in (study/'symbols').glob('*.json'):
    result=read(p)
    if not isinstance(result,dict):continue
    for uid in result.get('teacher_ids',()):
        ev=raw_service.get(uid,{})
        prior=ids.get(uid)
        if prior:
            add(dict(id=uid,prompt_rows=prior['prompt'],decode_rows=prior['decode'],elapsed_ms=prior['ms']),
                'Withheld alphabet interventions','rejected alphabet trial',p.relative_to(study),0)
        elif ev.get('route_us') and ev.get('finish_us') and ev.get('tokens'):
            add(dict(id=uid,prompt_rows=ev['prompt'],decode_rows=ev['tokens']-1,
                     elapsed_ms=(ev['finish_us']-ev['route_us'])/1000),
                'Withheld alphabet interventions','rejected alphabet trial, native events',p.relative_to(study),0)
new=[];reused=[];missing=[];control=[]
for uid,r in sorted(ids.items()):
    r=dict(r);r.pop('priority',None)
    ev=raw_service.get(uid)
    if not ev:
        reused.append(r);continue
    actual=ev['tokens']-1 if ev['finish']=='eos' else None
    r.update(samples_in_event_log=ev['tokens'],engine_finish=ev['finish'],event_prompt=ev.get('prompt'),
        route_to_finish_ms=(ev['finish_us']-ev['route_us'])/1000 if ev['finish_us'] and ev['route_us'] else None,
        evidence=sorted(docs[uid])[:6],evidence_count=len(docs[uid]))
    if ev.get('prompt')!=r['prompt'] or actual is not None and actual!=r['decode']:
        missing.append({'id':uid,'receipt_positions':[r['prompt'],r['decode']],'event_prompt':ev.get('prompt'),'event_sampled':ev['tokens'],'finish':ev['finish']})
    (control if r['group']=='Matched inference controls' else new).append(r)
unassigned=[r for uid,r in raw_service.items() if uid not in ids]
def aggregate(group):
    return dict(calls=len(group),prefill=sum(r['prompt'] for r in group),decode=sum(r['decode'] for r in group),
        positions=sum(r['prompt']+r['decode'] for r in group),native_elapsed_ms=sum(r['ms'] or 0 for r in group))
families=sorted(set(r['group'] for r in new))
doc=dict(time_utc=datetime.now(timezone.utc).isoformat(),window_begin_utc=datetime.fromtimestamp(cutover,tz=timezone.utc).isoformat(),
     end_monotonic_us=end_us,clock_offset_s=offset,study_known=aggregate(new),inference_controls=aggregate(control),
     window_end_utc=datetime.fromtimestamp(end_epoch,tz=timezone.utc).isoformat(),
     engine_position_basis='Receipt-reported prompt/decode positions. These include prompt positions when a serving backend reused KV state.',
     per_kind={g:aggregate([r for r in new if r['kind']==g]) for g in sorted(set(r['kind'] for r in new))},
     per_family={g:aggregate([r for r in new if r['group']==g]) for g in families},kinds=Counter(r['kind'] for r in new),
     known_completed=Counter(r['engine_finish'] for r in new),out_of_window_receipts=len(reused),
     differing_event_measurements=missing,service_window_ids=len(raw_service),unattributed_service_requests=len(unassigned),
     unmatched_complete=sum(r['finish'] is not None for r in unassigned),unmatched_finish=Counter(r['finish'] or 'in-flight' for r in unassigned),
     notes='Study totals include only attributable native IDs present in the engine clock window. Cache receipts outside the window and explicit bypass controls are excluded. Sum of native wall times may overlap. Service requests with no matching study receipt are not automatically attributed to ANPM teaching. EOS is ordinarily one sampled token beyond the recorded decode-row count.')
(here/'audit.json').write_text(json.dumps(doc,indent=2)+'\n')
with gzip.open(here/'known-calls.jsonl.gz','wt') as out:
    for r in new+control:out.write(json.dumps(r)+'\n')
with gzip.open(here/'unattributed-events.jsonl.gz','wt') as out:
    for r in unassigned:out.write(json.dumps(r)+'\n')
print({k:doc[k] for k in ['study_known','inference_controls','out_of_window_receipts','service_window_ids','unattributed_service_requests','known_completed']})
print('measurement mismatch',len(missing))
