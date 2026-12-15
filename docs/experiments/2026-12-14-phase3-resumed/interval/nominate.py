"""Check only source-derived interventions. The independent panel remains sealed."""
import json,os,sys,shutil
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from time import perf_counter_ns
from qualify import D,item,root
import moc_interval_induction as m
from moc_context_links import contract_id
from moc_ram import RamAdmissions
from moc_router_cycle import _save
def digest(f):return sha256(f.read_bytes()).hexdigest()
def read(f):return json.loads(f.read_bytes())
def decisions(store,cases):
    def log(*args,**kwargs):pass
    trace=[]
    for q,target in cases:
        run={}
        start=perf_counter_ns()
        ok=m.handle(q,store,run,log,log)
        ns=perf_counter_ns()-start
        value=run['answer'] if ok else None
        assert value==target,(value,target,q)
        trace.append(dict(prompt=q,answer=value,expected=target,ns=ns))
    return trace
def tests(proof):
    result=[]
    for f in proof['frames']:
        q=f['prompt']
        for v in ((80,30,15),(93,24,24),(72,35,37),(59,29,29),(120,35,61)):
            order=f['perm'];values=[v[order.index(i)] for i in range(3)]
            out=len(set(range(v[0]))-set(range(v[1]))-set(range(v[1],v[1]+v[2])))
            result.append((m.substitute(q,values),str(out)+(' minute' if out==1 else ' minutes')))
        for text in (m.substitute(q,[70,30,44]),m.substitute(q,[80,0,15]),q.replace('90-','-90-'),
                     q.replace('90-','090-'),q.replace('90-','90.5-'),q.replace('20 minutes','20 seconds'),
                     q.replace('played 20','watched 20'),q.replace('another','a total of'),
                     q.replace('sideline','field'),q+' Include extra time.',q.replace('20 minutes','20 minutes twice'),
                     q.replace('another 35 minutes','another 35 minutes including the original 20')):
            assert text!=q
            result.append((text,None))
    return result
def filemap(store):
    return {str(p.relative_to(store.path)):digest(p) for g in ('*.apm','context-links/*.acl') for p in store.path.glob(g)}
def execute(mode):
    assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
    cand=read(D/'candidate.json')
    proof=read(D/'evidence/proof.json')
    cases=tests(proof)
    code=digest(Path(m.__file__))
    assert code==cand["module_sha256"]
    store=RamAdmissions(Path(cand["candidate"]))
    receipts=[]
    for f in sorted((D/'evidence').glob('*.json')):
        n=read(f).get('native')
        if not n: continue
        assert n['route']=='inkling' and n['finish_reason']=='eos'
        receipts.append(dict(id=n['id'],file=f.name,sha256=digest(f),
                             prompt=n['prompt_rows'],decode=n['decode_rows'],elapsed_ms=n['elapsed_ms']))
    calls=dict(calls=len(receipts),positions=sum(n['prompt']+n['decode'] for n in receipts),
               elapsed_ms=round(sum(n['elapsed_ms'] for n in receipts),3),receipts=receipts)
    evidence_hash=digest(D/'evidence/proof.json')
    frozen=RamAdmissions(root/'161-169/after')
    old,filehash=filemap(frozen),filemap(store)
    changed={f:h for f,h in filehash.items() if f not in old}
    assert len(changed)==1+2*len(proof['frames'])
    def save_panel(path,pre,post,tests):
        _save(path,dict(candidate=str(post.path),module_sha256=code,cost=calls,
             evidence_sha256=evidence_hash,checks=tests,files=changed,
             memory_before=pre.measure(scene_disk=True),memory_after=post.measure(scene_disk=True),
             numerical_bytes=len(bytes.fromhex(proof['postfix'])),binding_bytes=sum(len(f['perm']) for f in proof['frames'])))
    if mode=='nominate':
        checks=decisions(store,cases)
        save_panel(D/'nominate.json',frozen,store,checks)
        print('Passed',len(checks),'cost',calls['calls'],calls['positions'])
        return
    assert mode=='activate'
    sealed=read(D/'nominate.json')
    assert sealed['cost']==calls and sealed['evidence_sha256']==evidence_hash and sealed['files']==changed
    actual=Path.home()/'.local/state/anpm/pathways'
    before=root/'interval-before-activation';after=root/'interval-after-activation'
    shutil.copytree(actual,before)
    live=RamAdmissions(actual);pre=RamAdmissions(before)
    prior=filemap(pre)
    assert not(set(changed)&set(prior)) and filemap(live)==prior
    dst=m.teacher_directory(item,live)
    dst.mkdir(parents=True,exist_ok=True)
    for r in receipts:
        src=D/'evidence'/r["file"];f=dst/src.name
        if f.exists():assert digest(f)==digest(src)
        else:shutil.copyfile(src,f)
    with patch('socket.socket.connect',side_effect=AssertionError('Teacher unavailable')), \
         patch("moc_connected_teacher._complete",side_effect=AssertionError('Teacher unavailable')):
        decision=m.qualify(item,live,item['proposed_domain'])
    assert decision['decision']=='admitted' and filemap(live)==prior|changed
    shutil.copytree(actual,after)
    post=RamAdmissions(after)
    assert filemap(post)==prior|changed
    save_panel(D/'activated.json',pre,post,decisions(post,cases))
    print('Offline activation matched all reviewed files.')
if __name__=='__main__':execute(sys.argv[1])
