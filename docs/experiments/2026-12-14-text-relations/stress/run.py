"""Offline adversity and role reversal tests through direct lookup and ordinary chat."""
import argparse
from collections import Counter,defaultdict
from tempfile import TemporaryDirectory
from pathlib import Path
import os,shutil,gzip,json
from common import D,SHA,panel,personal,new_path,digest,guard,inventory,save,code,chat,matches_projection

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--store',type=Path,default=personal)
p.add_argument('--tag',required=True)
p.add_argument('--route',choices=('raw','chat','both'),default='both')
dataset=p.add_mutually_exclusive_group()
dataset.add_argument('--authored',action='store_true')
dataset.add_argument('--isolated',action='store_true')
dataset.add_argument('--sport',action='store_true')
args=p.parse_args()
out=new_path(args.tag)
attempts=guard(out)
routes=('raw','chat') if args.route=='both' else (args.route,)
assert args.store.is_dir()
if 'raw' in routes:
    from moc_role_projection import infer
from moc_ram import RamAdmissions
cases=panel()
if args.isolated:
    SHA='c3c4454e6aae514ff981e2f59d4f28f7c72e2ea598f3ef00c9a993f3c22d621e'
    assert digest(D/"isolated-panel.json")==SHA
    cases=json.loads((D/"isolated-panel.json").read_bytes())
if args.sport:
    SHA='3af13aef2bada19fc8263a57b8b5a61c2e79940da2005bdcb1714067f76d0ea1'
    assert digest(D/"sport-panel.json")==SHA
    cases=json.loads((D/"sport-panel.json").read_bytes())
if args.authored:
    SHA='29caedd306af3e33db82662088c2760ca7e16e560ea7b00ce888548aa26e9b50'
    assert digest(D/"authored.json")==SHA
    cases=json.loads((D/"authored.json").read_bytes())
counters=defaultdict(Counter)
blocks=defaultdict(lambda:defaultdict(Counter))
failures=defaultdict(list)
mismatches=[]
with TemporaryDirectory() as tmp:
    dest=Path(tmp)/"snapshot"
    shutil.copytree(args.store,dest)
    os.environ["ANPM_CHECKPOINT_DIR"]=str(dest)
    before=inventory(dest)
    assert before, "Empty checkpoint directory"
    opened=RamAdmissions(dest)
    stamps=code()
    with gzip.open(out/"traces.jsonl.gz","wt",compresslevel=6) as traces:
        for case in cases:
            row={"id":case["id"]}
            for route in routes:
                if route=="raw":
                    result=infer(case["prompt"],opened)
                    obs=dict(defer=result is None,projection=result)
                    if result:obs['answer']=result.get("answer")
                else:
                    obs=chat(case['prompt'],opened)
                if obs['defer']:
                    score='missed' if case['expected'] else 'protected'
                elif obs.get('clarifies'):
                    score='clarification'
                elif not case['expected']:
                    score='false_accept'
                elif (matches_projection(case,obs.get('projection'))
                     and obs['answer']==case['expected']['answer']):
                    score='correct'
                else:
                    score='wrong_answer_or_span'
                if score in ('wrong_answer_or_span','false_accept'):
                    failures[route].append(dict(id=case["id"],prompt=case['prompt'],expected=case["expected"],
                                                answer=obs.get("answer"),projection=obs.get("projection")))
                counters[route][score]+=1
                blocks[route][case["block"]][score]+=1
                row[route]=dict(score=score,**obs)
            if len(routes)==2 and row["raw"]["score"]!=row["chat"]["score"]:
                mismatches.append(case["id"])
            traces.write(json.dumps(row,separators=(',',':'),ensure_ascii=False)+"\n")
    assert inventory(dest)==before
assert not attempts
report=dict(panel_sha256=SHA,store=str(args.store),checkpoints=before,code=stamps,
            contacts=attempts,positions=0,results=counters,blocks=blocks,mismatches=mismatches)
save(out/"summary.json",report)
save(out/"violations.json",failures)
print("Checked",len(cases),"requests against",len(before),"checkpoints.")
print(json.dumps(counters,indent=2))
if failures:
    print("See",out/"violations.json")
    raise SystemExit(2)
