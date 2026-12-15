"""Evaluate the full Cartesian product of first-pilot forms and name rebinding."""
from tempfile import TemporaryDirectory
from pathlib import Path
from collections import Counter
import os,argparse,shutil,gzip,json

from common import new_path,guard,D,digest,inventory,personal,save,code,chat,matches_projection
from audit_pilots import labels

def instances():
    # Human role labels were assigned to the two draft banks without seeing
    # the serving decision. Use relative direction, not a stored name.
    role_keys={'file':('recipient','originator'),'contest':('winner','loser')}
    for domain,oracle in labels().items():
        roles=role_keys[domain]
        for q,goal in oracle['questions'].items():
            for event,first_person in oracle['events'].items():
                for pair in [('Rina','Axel'),('Axel','Rina')]:
                    body=event.replace("@0",pair[0]).replace("@1",pair[1])
                    # Event bit 1 means the first named person is the recipient/winner.
                    name_by_role=dict(zip(roles,pair if first_person else pair[::-1]))
                    answer=name_by_role[roles[goal]]
                    prompt=q[0].upper()+q[1:]+'?\n'+body[0].upper()+body[1:]+'.'
                    start=prompt.index(answer)
                    expected=dict(answer=answer,index=pair.index(answer),span=[start,start+len(answer)])
                    yield dict(domain=domain,question=q,event=event,swapped=pair[0]=='Axel',prompt=prompt,
                               borderline=q in oracle["borderline_questions"],expected=expected)

def measure(source,out):
    from moc_ram import RamAdmissions
    from moc_role_projection import infer
    with TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/'copy'
        shutil.copytree(source,snapshot)
        os.environ['ANPM_CHECKPOINT_DIR']=str(snapshot)
        before=inventory(snapshot)
        assert before
        store=RamAdmissions(snapshot)
        records=[]
        with gzip.open(out/"traces.jsonl.gz","wt") as f:
            for item in instances():
                raw=infer(item["prompt"],store)
                local=chat(item["prompt"],store)
                if raw is None:
                    status="miss" if local["defer"] else "route_mismatch"
                elif not matches_projection(item,raw):
                    status="wrong"
                elif not matches_projection(item,local.get("projection")) or local.get("answer")!=item["expected"]["answer"]:
                    status="route_mismatch"
                else:status="correct"
                records.append(dict(**item,status=status))
                f.write(json.dumps(dict(**records[-1],direct=raw,chat=local),separators=(",",":"))+"\n")
        assert inventory(snapshot)==before
    def report(rows):
        yes=[r for r in rows if r["status"]=="correct"]
        matched_q={v['question'] for v in yes}
        matched_e={v['event'] for v in yes}
        return dict(counts=Counter(r['status'] for r in rows),questions=sorted(matched_q),events=sorted(matched_e),
             unrecombined=[r for r in rows if r["status"]=="miss" and r["question"] in matched_q and r["event"] in matched_e],
             wrong=[r for r in rows if r["status"] not in ("correct","miss")])
    results={k:{arm:report([r for r in records if r['borderline']==uncertain and r['domain']==k])
                  for arm,uncertain in [('general',False),('ambiguous',True)]}
                for k in ('file','contest')}
    return dict(oracle=digest(D/'pilot-label-audit.json'),total=len(records),results=results,code=code(),
                checkpoints=before,store=str(source),teacher_positions=0)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store',type=Path,default=personal)
    parser.add_argument('--tag',required=True)
    a=parser.parse_args()
    out=new_path(a.tag)
    contacts=guard(out)
    study=measure(a.store,out)
    assert not contacts
    save(out/'summary.json',dict(**study,socket_attempts=contacts))
    for domain,x in study['results'].items():
        print(domain,[(k,str(r['counts'])) for k,r in x.items()])
