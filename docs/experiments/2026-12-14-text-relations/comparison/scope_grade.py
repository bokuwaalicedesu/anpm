"""Audit offline execution and source offsets. Writes to a new output folder."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from collections import Counter
import sys,os,shutil,json

d=Path(__file__).resolve().parent
sys.path[:0]=[str(Path("scripts").resolve()),str(d.parent/'stress')]
from common import guard,digest,inventory,chat,save,code,matches_projection
from moc_role_projection import infer
from moc_ram import RamAdmissions

tag,source,panel=sys.argv[1:]
import re
assert re.fullmatch(r'[A-Za-z0-9_-]{1,45}',tag)
assert panel in ("scope","panel")
p=d/(panel+".json")
out=d/tag
contacts=guard(out)
assert digest(p)=={'scope':'c5cbd3ea9885c24f87bb9f2575041c3d2eff5ea55b6877bfc167cd10be431780',
                    'panel':'6c88bf53ba2718594d74a1de5f2588410b7aa693d3bde9a119047b59da6dd261'}[panel]
f=json.loads((p).read_bytes())
rows=[]
with TemporaryDirectory() as tmp:
    dest=Path(tmp)/'store'
    if source=="empty":
        assert tag=="prelesson"
        dest.mkdir()
    else:
        src=Path(source).expanduser()
        assert src.is_dir()
        shutil.copytree(src,dest)
    os.environ['ANPM_CHECKPOINT_DIR']=str(dest)
    store=RamAdmissions(dest)
    hashes=inventory(dest)
    for item in f["inputs"]:
        prompt=item["prompt"];expected=item["expected"]
        assert prompt!=f["seed"]
        start=perf_counter_ns()
        response=chat(prompt,store)
        ms=(perf_counter_ns()-start)/1e6
        observed=response.get('projection')
        direct=infer(prompt,store)
        if response['defer']:score="missed" if expected else "protected"
        elif response.get('clarifies'):score="clarification"
        elif expected is None:score="false_accept"
        elif matches_projection(item,observed) and response['answer']==expected['answer']:
            score="correct"
        else:score="wrong_name_or_span"
        rows.append(dict(**item,chat=response,direct=direct,agreement=direct==observed,ms=ms,score=score))
    assert inventory(dest)==hashes
assert not contacts
counts=Counter(r['score'] for r in rows)
usage=code()
usage["scope_grade.py"]=digest(Path(__file__))
result=dict(source=source,panel=digest(p),checkpoints=hashes,code=usage,teacher_positions=0,
            socket_attempts=contacts,counts=counts,rows=rows,agreements=sum(r["agreement"] for r in rows))
save(out/'scores.json',result)
print(dict(counts),"agreements",result['agreements'],"of",len(rows))

for block in sorted({r["block"] for r in rows}):
    print(block,dict(Counter(r["score"] for r in rows if r["block"]==block)))
