"""Grade the independently frozen shop source repair and per-basis public requests."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from urllib.request import ProxyHandler,Request,build_opener

HERE=Path(__file__).resolve().parent
FIX=HERE.parent
STUDY=FIX.parent.parent
PRIOR=STUDY.parent/'2026-12-13-example-induction'
sys.path.insert(0,str(PRIOR))
from grade import isolation,ordinary_deferral,public_info,service,timing,verify_composition
from snapshot import dump

def load(f):
    return json.loads(f.read_bytes())

def assert_frozen():
    freeze=load(HERE/'freeze.json')
    for filename,digest in freeze['hashes'].items():
        if sha256((FIX/filename).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Frozen source or evaluation input changed')

def source_panel(args):
    # Load the before arm from the exact archived source code and WordNet teaching data.
    if args.arm=='before':
        sys.path.insert(0,str(HERE/'prechange'))
    from moc_induced_grounding import check_source
    from moc_induced_program import synthesize
    rows=[]
    for ix,case in enumerate(load(HERE/'role-oracle.json'),1):
        (_,a),(_,b),_=case['table'];factor=b-a;offset=a-factor
        assert all(factor*x+offset==y for x,y in case['table'])
        examples=[(x,factor*x+offset) for x in (1,4,17,41)]
        challenges=[(x,factor*x+offset) for x in (2,13,59)]
        code,stats=synthesize(examples,challenges,minimum=1,maximum=64)
        audit=dict(rule='uniform',per_unit_quote=case['unit'],once_per_order_quote=case['bonus'])
        try:
            kwargs={'singular':'cormon','aliases':['cormon']} if args.mode=='roles-bound' else {}
            check_source(case['source'],audit,code,(1,64),**kwargs);ok=True;why='Accepted'
        except ValueError as exc:ok=False;why=str(exc)
        rows.append(dict(id=f'R{ix}',expected=case['valid'],observed=ok,correct=ok==case['valid'],reason=why,synthetic_audit=audit,
                         formula=dict(factor=factor,offset=offset)))
    dump(HERE/(args.arm+'-'+args.mode+'.json'),dict(arm=args.arm,rows=rows,correct=sum(r['correct'] for r in rows)))
    print('Source admission controls',sum(r['correct'] for r in rows),'/',len(rows))

def public(args):
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED,ask_moc
    from moc_goods_apps import identifier
    from moc_induced_teaching import active_records,FOLDER
    from moc_induced_program import evaluate
    net=isolation()
    p=args.store.resolve();ram=ram_admission_store(p)
    fresh=(FIX/'sources/fresh.txt').read_text().strip()
    if args.set=='original':
        data=load(FIX.parent/'protocol.json')['evaluation']
        old=FIX.parent
        sources={load(old/name).get('proposed_source','').strip() for name in ('acquisition.json','repair-acquisition.json')}
        unit,factor,bonus='kelvo',5,2
        cases=[dict(id=x['id'],prompt=x['prompt'],kind='positive' if 'items' in x else 'control') for x in data]
        targets={x['id']:dict(action='price',count=(x['items']-bonus)//factor,items=x['items'],price_cents=x['cents']//x['items'],total_cents=x['cents'])
                 if 'items' in x else dict(action='defer') for x in data}
    else:
        unit,factor,bonus='velnit',8,1
        sources={fresh}
        cases=load(HERE/'panel.json')
        targets=load(HERE/'oracle.json')
    records=[r for r in active_records(ram) if unit in r['aliases'] and
             load(p/FOLDER/'jobs'/r['lesson_id']/'request.json')['lesson'].strip() in sources]
    if len(records)>1:raise RuntimeError('Unexpected multiple source matches')
    real=records[0] if records else None
    if any('dullin'in r['aliases'] for r in active_records(ram)):
        print('Unexpected admission on conditional source',flush=True)
    results=[];outside=[];allowed=[]
    client=build_opener(ProxyHandler({}));oracle=targets
    with service(p) as port:
        def audit(e,a):
            if e!='socket.connect' or a[0].family not in (socket.AF_INET,socket.AF_INET6):return
            if a[1]!=('127.0.0.1',port):
                outside.append(str(a[1]));raise RuntimeError('Unexpected outbound network request')
            allowed.append(a[1])
        sys.addaudithook(audit)
        token=TEACHER_BLOCKED.set(True)
        try:
            for case in cases:
                prompt=case['prompt']; expected=oracle[case['id']]
                def query():
                    req=Request(f'http://127.0.0.1:{port}/v1/ask',data=json.dumps(dict(prompt=prompt)).encode(),headers={'Content-Type':'application/json'})
                    with client.open(req,timeout=10) as res:return json.load(res)
                http,http_ms=timing(query)
                desk,desk_ms=timing(lambda:public_info(ask_moc(prompt,admissions_path=ram,save=False)))
                slipped=http.get('status')=='deferred' and ordinary_deferral(desk)
                shaped=desk['discovery'] or {}
                if expected['action']=='price':
                    def right(data):
                        return (real is not None and verify_composition(data,expected,identifier('math')) and
                                data['pathways'][0]['graph_id']==real['id'] and
                                data['pathways'][0]['inputs']=={'unit_count':expected['count']} and
                                data['pathways'][1]['inputs']=={'quantity':expected['items'],'unit_price_cents':expected['price_cents']})
                    correct=(right(http) and right(shaped) and desk['answer']==http.get('answer') and desk['route']=='moc'
                             and desk['prompt_positions']==0 and desk['decode_positions']==0)
                    outcome='Correct price' if correct else 'Deferred' if slipped else 'Wrong price or route'
                else:
                    correct=slipped;outcome='Correct deferral' if correct else 'False acceptance or route error'
                results.append(dict(**case,expected=expected,correct=bool(correct),outcome=outcome,desk=desk,http=http,desktop_ms=desk_ms,http_ms=http_ms))
        finally:TEACHER_BLOCKED.reset(token)
    assert not outside and len(allowed)==len(results)
    direct=[dict(count=i,correct=evaluate(real['program'],i)==factor*i+bonus) for i in range(1,65)] if real else []
    dump(HERE/(args.arm+('-original' if args.set=='original' else '')+'-public.json'),dict(namespace=net,store=str(p),results=results,outbound_model_connections=outside,
       local_http_connections=len(allowed),active_positive=real['id'] if real else None,direct=direct))
    for g in ('positive','controls'):
        selected=[r for r in results if (r['kind']=='positive')==(g=='positive')]
        print(g,sum(r['correct'] for r in selected),len(selected))

if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('arm',choices=['before','before-native','after','personal']);cli.add_argument('mode',choices=['roles','roles-bound','public']);cli.add_argument('--store',type=Path)
    cli.add_argument('--set',choices=['fresh','original'],default='fresh')
    cli.add_argument('--inside',action='store_true');args=cli.parse_args()
    assert_frozen()
    if args.mode.startswith('roles'):source_panel(args)
    elif args.inside:public(args)
    else:
        env=dict(os.environ,ANPM_AUTO_SLEEP='off',ANPM_ROUTER_TEACHING='off',ANPM_TOPIC_TEACHING='off',ANPM_TEACHER_ADAPTER='disconnected',ANPM_EVALUATION_HOST_NET=os.readlink('/proc/self/ns/net'))
        subprocess.run(['unshare','-Urn','--',sys.executable,'-B',__file__,*sys.argv[1:],'--inside'],check=True,env=env)
