"""Read a frozen question panel, then compare actual local API and ordinary desktop execution offline."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from urllib.request import ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent.parent/'2026-12-13-example-induction'
sys.path.insert(0,str(PREVIOUS))
from grade import isolation, ordinary_deferral, public_info, service, timing, verify_composition
from snapshot import dump

TESSEL_ID = 'c34949f3e7b0bc903e4eb23b1f6c1a9d64139227db8923f423898c2258b656c8'


def load(name, expected):
    b = (HERE/name).read_bytes()
    if sha256(b).hexdigest()!=expected:
        raise RuntimeError(f"Frozen {name} changed")
    return json.loads(b)


def verified_purchase(receipt, target, math_id):
    graphs = receipt.get('pathways',[])
    if not (verify_composition(receipt,target,math_id) and len(graphs)==2 and graphs[0].get('graph_id')==TESSEL_ID):
        return False
    return (graphs[0].get('inputs')=={'unit_count':target['count']} and
            graphs[1].get('inputs')=={'unit_price_cents':target['price_cents'],'quantity':target['items']})


def worker(args):
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED, ask_moc
    from moc_goods_apps import identifier

    freeze = json.loads((HERE/'freeze.json').read_bytes())
    rows = load('panel.json',freeze['panels']['prompts'])
    oracle = load('oracle.json',freeze['panels']['oracle'])
    state = args.store.resolve()
    net = isolation()
    reader = ram_admission_store(state)
    client = build_opener(ProxyHandler({}))
    outside, local = [], []
    results = []
    with service(state) as port:
        def audit(event,arguments):
            if event != 'socket.connect' or arguments[0].family not in (socket.AF_INET,socket.AF_INET6):
                return
            addr = arguments[1]
            if addr!=('127.0.0.1',port):
                outside.append(str(addr))
                raise RuntimeError('Unexpected external connection in the scoring worker')
            local.append(addr[1])
        sys.addaudithook(audit)
        disabled=TEACHER_BLOCKED.set(True)
        try:
            for question in rows:
                def http():
                    req=Request(f'http://127.0.0.1:{port}/v1/ask',data=json.dumps({'prompt':question['prompt']}).encode(),
                                headers={'Content-Type':'application/json'})
                    with client.open(req,timeout=10) as res: return json.load(res)
                payload,http_ms = timing(http)
                desk,desk_ms = timing(lambda:public_info(ask_moc(question['prompt'],admissions_path=reader,save=False)))
                expected=oracle[question['id']]
                abstained=payload['status']=='deferred' and ordinary_deferral(desk)
                approved=payload['status']=='answered' or desk['route']=='moc'
                if expected['action']=='price':
                    computed=desk.get('discovery') or {}
                    passed=(desk['route']=='moc' and desk['answer']==payload.get('answer') and
                            verified_purchase(payload,expected,identifier('math')) and
                            verified_purchase(computed,expected,identifier('math')) and
                            desk['prompt_positions']==0 and desk['decode_positions']==0)
                    result='Correct price' if passed else 'Deferred' if abstained else 'Wrong price or route'
                else:
                    passed=abstained
                    result='Correct deferral' if passed else 'False acceptance' if approved else 'Route disagreement'
                results.append(dict(**question,expected=expected,passed=bool(passed),result=result,
                                    desktop_ms=desk_ms,http_ms=http_ms,desktop=desk,http=payload))
        finally:
            TEACHER_BLOCKED.reset(disabled)
    assert not outside and len(local)==len(results)
    dump(args.out,dict(arm=args.arm,store=str(state),checksums=freeze['panels'],namespace=net,
                       teacher_socket_attempts=outside,local_http_requests=len(local),results=results))
    for label in dict.fromkeys(x['group'] for x in rows):
        subset=[r for r in results if r['group']==label]
        print(label,sum(r['passed'] for r in subset),len(subset),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm');parser.add_argument('store',type=Path);parser.add_argument('out',type=Path)
    parser.add_argument('--worker',action='store_true');args=parser.parse_args()
    if args.worker:
        worker(args)
    else:
        env=dict(os.environ,ANPM_ROUTER_TEACHING='off',ANPM_AUTO_SLEEP='off',ANPM_TOPIC_TEACHING='off',
                 ANPM_EVALUATION_HOST_NET=os.readlink('/proc/self/ns/net'),ANPM_TEACHER_ADAPTER='disconnected')
        subprocess.run(['unshare','-Urn','--',sys.executable,'-B',__file__,*sys.argv[1:],'--worker'],check=True,env=env)
