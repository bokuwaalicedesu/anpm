"""Run unmodified public entry points. The HTTP recorder only observes real teacher responses."""
import argparse
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
from moc_client import ask_moc, native_control
from moc_admission import ram_admission_store
import path_native_client

def write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def panels():
    cases={}
    for name in ('panel.json','multiple-items.json','reserve.json'):
        cases.update({k:v for k,v in json.loads((HERE/name).read_text()).items() if k.startswith('session_')})
    return cases

@contextmanager
def observe_native():
    calls=[]
    original=path_native_client._post
    def capture(opener,url,body):
        if not url.endswith('/v1/chat/completions'):
            return original(opener,url,body)
        record={'messages':body.get('messages'), 'namespace':body.get('anpm_namespace'),
                'id':body.get('anpm_request_id'),'cache_prompt':body.get('cache_prompt')}
        calls.append(record)
        response,ms=original(opener,url,body)
        trace=response.get('__verbose',{})
        meta=response.get('anpm') or trace.get('anpm') or {}
        record.update(finish=trace.get('stop_type'),native_request_id=meta.get('request_id'),route=meta.get('route'),
                      prompt_rows=meta.get('prompt_rows'),decode_rows=meta.get('decode_rows'),teacher_ms=ms,
                      answer=response['choices'][0]['message']['content'])
        return response,ms
    with patch.object(path_native_client,'_post',side_effect=capture):
        yield calls

def durable(store):
    return sorted(p.name for p in store.path.glob('*.apm'))

def run_session(key,target):
    from moc_conversation import InventoryConversation
    c=InventoryConversation()
    notes={'session':key,'process':os.getpid(),'started':datetime.now().astimezone().isoformat(),
           'panel_sha256':{n:sha256((HERE/n).read_bytes()).hexdigest() for n in ('panel.json','multiple-items.json','oracle.json')},
           'rows':[]}
    store=ram_admission_store(target/'store')
    rows=panels()[key]
    notes['prior_checkpoints']=durable(store)
    out=target/(key+'.json')
    if out.exists(): raise FileExistsError(out)
    if key=='session_A' and notes['prior_checkpoints']:
        raise RuntimeError("Initial teaching session requires a new isolated store")
    for case,kind,prompt,*_ in rows:
        before=c.snapshot()
        started=perf_counter()
        with observe_native() as native:
            result=ask_moc(prompt,conversation=c,admissions_path=store,grounded=True,save=False,general_max_tokens=1024)
        wall_ms=(perf_counter()-started)*1000
        compact={k:v for k,v in result.items() if k not in ('native','stages','graph','artifacts','answer_tokens','tokens')}
        compact['stages']=[{k:v for k,v in stage.items() if k!='elapsed_us'} for stage in result.get('stages',[])]
        notes['rows'].append(dict(id=case,kind=kind,prompt=prompt,before=before,after=c.snapshot(),
                                  wall_ms=wall_ms,result=compact,native_calls=native))
        notes['final_checkpoints']=durable(store)
        write(out,notes)
        print(case,result.get('route'),repr(result.get('answer')),len(native),round(wall_ms,2),flush=True)

def run_bypass(target):
    rows=[]
    for case in ('A1','B2','C2'):
        prompt=next(r[2] for group in panels().values() for r in group if r[0]==case)
        for i in range(2):
            with observe_native() as calls:
                t=perf_counter()
                n=native_control(prompt,None,general_text=True,max_tokens=1024)
                ms=(perf_counter()-t)*1000
            rows.append(dict(id=case,pass_number=i+1,prompt=prompt,wall_ms=ms,native_counts=[n['prompt_rows'],n['decode_rows']],
                             answer=n['answer'],native_calls=calls))
            write(target/'bypass.json',rows)
            print(case,i+1,ms,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('session',choices=['session_A','session_B','session_C','session_D','session_E','bypass'])
    ap.add_argument('target',type=Path)
    args=ap.parse_args()
    args.target.mkdir(parents=True,exist_ok=True)
    if args.session=='bypass': run_bypass(args.target)
    else: run_session(args.session,args.target)
