"""Check both newly observed misses; a separate assessor grades unseen wordings."""
from acquire import D,target,root,baseline,read,digest,item
from pathlib import Path
from hashlib import sha256
import json,os,shutil,sys
from unittest.mock import patch
from moc_ram import RamAdmissions
from moc_router_cycle import _save
import moc_interval_binding as binding
import moc_interval_induction as m
sys.path.insert(0,str(D.parent))
from nominate import filemap,decisions,tests

def group():
    old=tests(read(D.parent/'evidence/proof.json'))
    new=[]
    for tag,q in read(D/'observed.json').items():
        vals=[s['value'] for s in binding.shape(q)[1]]
        for tail in (vals,(97,21,33),(65,32,32),(69,13,18),(72,33,20)):
            a,b,c=tail
            y=len(set(range(a))-set(range(b))-set(range(b,b+c)))
            new.append((m.substitute(q,tail),str(y)+" minute"+('' if y==1 else "s")))
        for tail in ((64,32,32),(45,20,30),(75,20,0),(11,40,57)):
            new.append((m.substitute(q,tail),None))
        src='19 minutes' if tag=='A' else '26 more'
        for issue in ('26 seconds','26 hours','26 minutes twice','26 minutes in total','26 minutes overlapping the first period'):
            assert src in q
            new.append((q.replace(src,issue),None))
    return old+new

def census():
    rows=[]
    for p in sorted(D.glob('*/**/*.json')):
        data=read(p)
        if not isinstance(data,dict):continue
        n=data.get('native')
        if not n:continue
        rows.append(dict(id=n['id'],sha256=digest(p),file=str(p.relative_to(D)),prompt=n['prompt_rows'],
                         decode=n['decode_rows'],elapsed_ms=n['elapsed_ms'],finish=n['finish_reason']))
    assert len(rows)==len({n['id'] for n in rows})
    return dict(calls=len(rows),positions=sum(n['prompt']+n['decode'] for n in rows),
                elapsed_ms=round(sum(n['elapsed_ms'] for n in rows),3),receipts=rows)

def run(mode):
    assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
    costs=census()
    pre,post=RamAdmissions(baseline),RamAdmissions(target)
    prev,after=filemap(pre),filemap(post)
    changed={k:v for k,v in after.items() if k not in prev}
    assert prev|changed==after and len(changed)==4
    checks=group()
    signature={Path(x.__file__).name:digest(Path(x.__file__)) for x in (m,binding)}
    def report(name,a,b):
        outcomes=decisions(b,checks)
        data=dict(candidate=str(b.path),modules=signature,checks=outcomes,cost=costs,
            fields=changed,memory_before=a.measure(),memory_after=b.measure())
        _save(D/(name+'.json'),data)
        print(name,len(checks),costs["calls"],costs["positions"])
    if mode=='nominate':return report("nominate",pre,post)
    assert mode=='activate'
    manifest=read(D/'nominate.json')
    assert costs==manifest['cost'] and changed==manifest['fields'] and signature==manifest['modules']
    base=Path.home()/'.local/state/anpm/pathways'
    before=root/'coached-interval-before'
    done=root/'coached-interval-after'
    shutil.copytree(base,before)
    a=RamAdmissions(before);store=RamAdmissions(base)
    old=filemap(a)
    assert filemap(store)==old and set(old).isdisjoint(changed)
    with patch("moc_connected_teacher._complete",side_effect=AssertionError('Offline activation')), \
         patch("socket.socket.connect",side_effect=AssertionError('Offline activation')):
        for tag,q in read(D/'observed.json').items():
            folder=D/tag
            obs=item(q,read(folder/'foreground.json'))
            dst=m.teacher_directory(obs,store)
            dst.mkdir(parents=True,exist_ok=True)
            for f in sorted((folder/'evidence').glob("*.json")):
                if not read(f).get('native'):continue
                dest=dst/f.name
                if dest.exists():assert digest(f)==digest(dest)
                else:shutil.copyfile(f,dest)
            result=m.qualify(obs,store,"duration")
            assert result['decision']=="admitted",result
    assert filemap(store)==old|changed
    shutil.copytree(base,done)
    b=RamAdmissions(done)
    assert filemap(b)==old|changed
    report('activation',a,b)

if __name__=='__main__':run(sys.argv[1])
