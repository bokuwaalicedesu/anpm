"""Replay one panel on ordinary serving and in-memory, one-mechanism ablations."""
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from collections import Counter,defaultdict
import argparse,gzip,json,os,shutil

from common import D,inventory,new_path,guard,digest,save,personal,chat,code,matches_projection
from audit_pilots import labels
import moc_role_projection as pr
from moc_ram import RamAdmissions

source=D/"substitutions.json"
assert digest(source)=="67319eacc30fdb402d441ffcf30d7dc1b1b856da2ef173e426318b32debc4299"
cases=json.loads(source.read_bytes())

def evidence(store):
    draft=labels()["file"]
    model=next(m for i,m in pr.readers(store) if m['anchors'][0]=='who received the file')
    census={}
    for field,lex,bank,changed in [("question","q","questions","question"),("event","e","events","event")]:
        census[field]={}
        for case in cases:
            if not case["expected"]:continue
            text=case[field]
            known=case["block"] not in ("both",changed)
            in_bank=text in draft[bank]
            in_store=text in model[lex]
            result=dict(in_original_candidate_list=in_bank,in_reader=in_store)
            assert known==in_bank
            census[field][text]=result
    return census

def run(folder,out):
    original=pr.readers
    modes={"neither":(),"prefix":("prefix",),"verb":("word",),"deployed":("prefix","word")}
    summaries={}
    with TemporaryDirectory() as temp:
        dest=Path(temp)/"copy"
        shutil.copytree(folder,dest)
        os.environ['ANPM_CHECKPOINT_DIR']=str(dest)
        hashes=inventory(dest)
        opened=RamAdmissions(dest)
        census=evidence(opened)
        with gzip.open(out/'traces.jsonl.gz','wt') as f:
            for mode,active in modes.items():
                def readers(store):
                    for idx,model in original(store):
                        rules=[t for t in model.get('transform',()) if t[0] in active]
                        yield idx,dict(model,transform=rules)
                wrong=[]
                scores=defaultdict(Counter)
                disagreements=[]
                ctx=nullcontext() if mode=='deployed' else patch('moc_role_projection.readers',readers)
                with ctx:
                    for case in cases:
                        direct=pr.infer(case["prompt"],opened)
                        response=chat(case['prompt'],opened)
                        result=response.get("projection")
                        if result!=direct:disagreements.append(case["id"])
                        if response['defer']:
                            status="missed" if case['expected'] else "protected"
                        elif response.get("clarifies"):
                            status="clarified"
                        elif matches_projection(case,result) and response['answer']==case["expected"]["answer"]:
                            status="correct"
                        else:
                            status="wrong"
                            wrong.append(dict(id=case["id"],prompt=case["prompt"],label=case["block"],actual=response.get("answer")))
                        group=case["block"] if not case["block"].startswith("control ") else "controls"
                        scores[group][status]+=1
                        record=dict(mode=mode,id=case["id"],status=status,direct=direct,response=response)
                        f.write(json.dumps(record,separators=(",",":"))+"\n")
                summaries[mode]=dict(scores=scores,wrong=wrong,disagreements=disagreements)
                print(mode,dict(scores))
        assert inventory(dest)==hashes
    return dict(panel_sha256=digest(source),code=code(),checkpoints=hashes,fields=census,arms=summaries)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tag",required=True)
    p.add_argument("--store",type=Path,default=personal)
    a=p.parse_args()
    target=new_path(a.tag)
    attempts=guard(target)
    report=run(a.store,target)
    assert not attempts
    save(target/"summary.json",dict(**report,socket_attempts=attempts,teacher_positions=0))
