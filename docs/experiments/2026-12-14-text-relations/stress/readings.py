"""Audit each archived test result in both development panels without consulting serving code."""
from collections import Counter,defaultdict
from pathlib import Path
from hashlib import sha256
import argparse
import json,gzip,re
from common import new_path,save,D

def analyze(paths):
    ambiguous_ids={"S0184","S0185","S0224","S0225"}
    strict=Counter()
    receipts={}
    observed=defaultdict(lambda:dict(questions=set(),bodies=set()))
    results=[]
    records={}
    for label,tag in paths.items():
        source=D/label
        prior=json.loads((tag/"summary.json").read_bytes())
        assert prior["panel_sha256"]==sha256(source.read_bytes()).hexdigest()
        inputs=json.loads(source.read_bytes())
        rows=list(map(json.loads,gzip.open(tag/"traces.jsonl.gz","rt")))
        assert len(inputs)==len(rows)
        records[label]=prior
        system="chat" if "chat" in prior["results"] else "raw"
        tally=Counter()
        for case,row in zip(inputs,rows):
            assert case['id']==row['id']
            status=row[system]['score']
            tally[status]+=1
            if label=="panel.json":
                if case["id"] in ambiguous_ids:
                    receipts[case["id"]]=dict(prompt=case["prompt"],status=status)
                else:strict[status]+=1
            if not case['expected']:continue
            prompt=case['prompt']
            q,story=prompt.splitlines()
            names=('Anika','Tomas') if label=="panel.json" else ('Kiran','Zelda')
            selected=case['expected']['answer']
            assert selected in names and all(prompt.count(n)==1 for n in names)
            a,b=sorted(names,key=prompt.index)
            pos=prompt.index(selected)
            # Independent oracle for the source interval and actor index.
            oracle=dict(answer=selected,index=int(selected==b),span=[pos,pos+len(selected)])
            assert oracle==case['expected']
            flat=story.replace(a,"[0]").replace(b,"[1]")
            item=observed[case['domain']]
            if status=='correct':
                proof=row[system]["projection"]
                assert all(proof.get(k)==v for k,v in oracle.items())
                item["questions"].add(q)
                item["bodies"].add(flat)
            results.append((label,case['domain'],case['id'],q,flat,status))
        assert tally==prior["results"][system]
    assert all(r['checkpoints']==records['panel.json']['checkpoints'] for r in records.values())
    frontier=defaultdict(Counter)
    incomplete=[]
    for label,domain,cid,q,story,status in results:
        if status!='missed':continue
        found=observed[domain]
        has_q=q in found["questions"]
        has_s=story in found["bodies"]
        key="both_seen" if has_q and has_s else "question_only" if has_q else "event_only" if has_s else "neither"
        frontier[label][key]+=1
        if key=='both_seen':incomplete.append(dict(panel=label,id=cid))
    inventory={k:{kind:sorted(vals) for kind,vals in v.items()} for k,v in observed.items()}
    return dict(recipients_after_sending=receipts,strict_primary=strict,panels={k:dict(fingerprint=r['panel_sha256'],counts=r['results'],blocks=r['blocks'],
                  raw_chat_disagreements=len(r['mismatches'])) for k,r in records.items()},
                missing=frontier,reused_but_incomplete=incomplete,answered_fragments=inventory)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("primary")
    p.add_argument("supplement")
    p.add_argument("report")
    args=p.parse_args()
    result=analyze({"panel.json":new_path(args.primary),"authored.json":new_path(args.supplement)})
    save(new_path(args.report).with_suffix(".json"),result)
    for k,v in result["panels"].items():
        print(k,v["counts"],v["raw_chat_disagreements"],result["missing"].get(k,{}))
