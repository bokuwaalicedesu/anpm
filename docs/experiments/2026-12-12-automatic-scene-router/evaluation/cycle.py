"""Capture ordinary requests and wait for the autonomously launched offline teacher, without calling worker APIs."""
import json
import os
from pathlib import Path
import shutil
import sys
import time

from exercise import HERE,ROOT,STUDY,check_freeze,read,write
from generate import run_scene
from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_router_cycle import status

def setup(dest):
    shutil.copytree(HERE/'seed-store',dest)
    for entry in (HERE/'text-seed').glob('*.apm'):
        shutil.copyfile(entry,dest/entry.name)

def train_text(case,prompt,store,clock,requested_budget=640):
    r=ask_moc(prompt,instant=clock,default_zone='Asia/Tokyo',admissions_path=ram_admission_store(store),
              grounded=True,save=False, general_max_tokens=requested_budget)
    return {'case':case,'requested_general_max_tokens':requested_budget,**{k:r.get(k) for k in ('id','prompt','instant','route','variant','answer','reason','elapsed_ms','prompt_rows','decode_rows','admission','router_feedback','router_teaching','router_learning')},
            'native':{k:(r.get('native') or {}).get(k) for k in ('id','route','finish_reason','answer','prompt_rows','decode_rows')},
            'stages':[s for s in r.get('stages',[]) if 'router' in s['name'] or 'learn' in s['name']]}

def sample(store):
    service=store/'router-teaching-v1'
    data=status(store)
    return {k:data.get(k) for k in ('pending','finished','generation','rules','policy')} | {
        'jobs_done':len(list((service/'done').glob('*.json'))),
        'jobs_pending':len(list((service/'pending').glob('*.json'))),
        'teacher_probes':len(list((service/'probes').glob('*/*.json')))}

def run(tag):
    check_freeze()
    target=STUDY/'runs'/tag
    target.mkdir(exist_ok=False)
    store=target/'store'
    setup(store)
    # ANPM_ROUTER_TEACHING=on authorizes this non-personal isolated store's automatic worker.
    # Keep nominations out of the latency interval for the series of foreground requests.
    env=dict(ANPM_ROUTER_TEACHING='on',ANPM_ROUTER_BATCH_SIZE='30',ANPM_ROUTER_MAX_WAIT_S='65',ANPM_ROUTER_RETRY_S='5')
    os.environ.update(env)
    st=time.perf_counter()
    capture={'settings':env,'events':[],'text':[]}
    def record(name):
        capture['events'].append({'name':name,'s':time.perf_counter()-st,'state':sample(store)})
        write(target/'cycle.json',capture)
    record('initialized')
    case=read(HERE/'panel.json')
    rr=run_scene(case['teach'],'anpm-enabled',target/'scene-fallback',1024,768,'software',store,1728)
    capture['scene']={k:rr.get(k) for k in ('request_id','teacher_request_id','engine_route','prompt_positions','decode_positions','wall_ms','status','router_feedback')}
    record('scene returned')
    data=read(HERE/'text-panel.json')
    for name in ['wrapped-arithmetic','wrapped-date','truncated','unsupported']:
        c=next(c for c in data['cases'] if c[0]==name)
        capture['text'].append(train_text(c[0],c[1],store,c[2]))
        record(name+' returned')
    pending=sample(store)['jobs_pending']
    if sample(store)['jobs_done']+pending<4:
        raise RuntimeError('Four prior foreground observations missing from durable journal')
    last=None
    while time.perf_counter()-st<330:
        snap=sample(store)
        if snap!=last:
            record('scheduled worker observation');last=snap
        if snap['jobs_pending']==0 and snap['jobs_done']>=4:
            break
        time.sleep(.5)
    record('training wait ended')
    print(json.dumps(capture['events'][-1]))
    if sample(store)['jobs_pending']:
        raise SystemExit(2)
if __name__=='__main__':
    run(sys.argv[1])
