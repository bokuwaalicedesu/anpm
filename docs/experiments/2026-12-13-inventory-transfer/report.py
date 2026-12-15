"""Grade the teacher arithmetic and the frozen public traces using an independent count oracle."""
from pathlib import Path
import json
import re
from statistics import median
from hashlib import sha256

HERE=Path(__file__).resolve().parent
def read(file): return json.loads((HERE/file).read_text())
def write(file,d): (HERE/file).write_text(json.dumps(d,indent=2,ensure_ascii=False)+"\n")

def report():
    rows=read("after.json")["rows"]
    train=read("train.json")["rows"]
    old=read("prior-on-trained.json")["rows"]
    archived=read("original-history.json")
    panel=read("panel.json")
    assert {r['id'] for r in rows}=={r[0] for group in ('teaching','positive','negative') for r in panel[group]}
    assert len(rows)==len(old)==20
    assert read("after.json")['initial']==read("prior-on-trained.json")['initial']==read("train.json")['final']
    assert read("before.json")['panel_sha256']==sha256((HERE/'panel.json').read_bytes()).hexdigest()
    teacher_ids=set()
    source_cases=[]
    for i,lesson in enumerate(train):
        assert (lesson["initial_graphs"],lesson["final_graphs"])==(i,i+1)
        assert lesson["admission"]["decision"]=="admitted" and len(lesson["probes"])==2
        assert len(lesson["attempts"])==3 and lesson['attempts'][0]["id"]==lesson["native"]["id"]
        assert [p["details"]["teacher_request_id"] for p in lesson["probes"]]==[s["id"] for s in lesson["attempts"][1:]]
        nums=[]
        for call in lesson['attempts']:
            assert call["id"] not in teacher_ids and call["route"]=="inkling" and call["finish_reason"]=="eos"
            teacher_ids.add(call['id'])
            x,y=map(int,re.findall(r"\d+",call["prompt"]))
            n=x+y
            assert re.fullmatch(rf"You have {n} apples(?: now)? \({x} \+ {y} = {n}\)\.",call["answer"])
            assert call["prompt_rows"]>0 and call["decode_rows"]>0
            nums.append([x,y,n])
        assert len({tuple(t[:2]) for t in nums})==3
        source_cases.append(nums)
    source_counts=[]
    controls=[]
    for row in rows:
        assert row["initial_graphs"]==row["final_graphs"]==2
        if row['group']=='negative':
            assert row["attempts"]==[{"prompt":row["prompt"]}] and row['route']!='moc'
            assert not row['node_operations'] and not row['answer'] and row['admission']['decision']!='hit'
            controls.append(row['id'])
        else:
            x,y=map(int,re.findall(r"\d+",row["prompt"]))
            n=x+y
            assert row["route"]=="moc" and row["attempts"]==[] and row["prompt_rows"]==row["decode_rows"]==0
            assert row["answer"]==f"{n} {'apple' if n==1 else 'apples'} now." and row['expected']==n
            assert [(v["operation"],v["operand_nodes"],v["value"]) for v in row["node_operations"]]==[
                ("base",[],x),("rate",[],y),("add",[0,1],n)]
            if row['group']=='positive': source_counts.append(row['elapsed_ms'])
    assert all(row["attempts"]==[{"prompt":row["prompt"]}] and not row["node_operations"] for row in old)
    assert len(source_counts)==6 and len(controls)==12
    assert all(r["review"]["proposed_domain"]=="inventory_count" and r["review"]["decision"]=="withheld" for r in archived)
    result=dict(complete_verified_teacher_calls=len(teacher_ids),teacher_operands_results=source_cases,
                controls=controls,local_held=6,local_repeats=2,prior_local=0,
                fresh_local_min_ms=min(source_counts),fresh_local_median_ms=median(source_counts),
                fresh_local_max_ms=max(source_counts))
    write("verified.json",result)
    study={"schema":"anpm.desktop-study.v1","iteration":"desktop-learning","title":"Can ANPM learn apples received from another person?",
           "description":"Trace why the original question missed twice, how Inkling taught two transfer wordings, and which neighboring cases still defer.",
           "overview":{"purpose":"Can the user's apple transfer and freshly worded questions execute a learned addition?",
                       "architecture":"Bind the speaker as receiver, outside source, action, count unit and output. An admitted three-node graph computes the new holding.",
                       "baseline":"The old binder on the same two persisted graphs, plus the two genuine earlier personal misses.",
                       "candidate":"Teach get and receive independently in an empty store. Reopen both records in a new process.",
                       "method":"Six real Inkling calls for acquisition. Freeze six new positives and twelve out-of-scope prompts before the binder edit. Validate operands, graph traces and teacher boundaries independently.",
                       "result":"2/2 repeats and 6/6 new positives ran locally. All twelve controls deferred without evaluating addition.",
                       "limits":"English outside-source transfers of apples in a bounded grammar. Negative controls instrument the teacher boundary and have no timed model answer."},
           "arm_names":["First encounter · Inkling and qualification","Repeat · persisted ANPM"],
           "method":[{"label":"Clock","value":"Local request elapsed_ms includes qualification for first encounters. Native and verification time are listed separately in each case."},
                     {"label":"Isolation","value":"Offline router training disabled for these experimental requests. New acquired checkpoints and all native IDs preserved. The personal store stays separate."}],
           "metrics":[{"label":"Fresh local answers","value":"0/6 → 6/6","scope":"Previous and corrected binder against the same two learned graphs."},
                      {"label":"Guards preserved","value":"12/12","scope":"Original whole request reached the teacher boundary, zero accepted count operations or graph changes."},
                      {"label":"Fresh local timing, median","value":f"{median(source_counts):.3f} ms","scope":"One per case after the two repeats in a fresh process; request wall time."},
                      {"label":"Acquisition","value":"6 real teacher calls","scope":"Each of two actions required its own original and two changed counts."}],
           "sources":["README.md","panel.json","original-history.json","train.json","prior-on-trained.json","after.json","verified.json","freeze.sha256"],
           "cases":[],"pairs":[]}
    for r in rows:
        scope=r['group']
        study["cases"].append(dict(name=r['id'],group=scope,expected=str(r['expected']),
                         predicted=r['answer'] or 'Deferred to teacher',correct=True,
                         details={"Prompt":r["prompt"],"After execution":r['node_operations'],"Checked native boundary":r['attempts']},outcome='Deferred' if scope=='negative' else 'Local answer'))
    for first,repeat in zip(train,rows[:2]):
        positions=sum(c["prompt_rows"]+c["decode_rows"] for c in first["attempts"])
        study["pairs"].append(dict(id=first['id'],name=first['id'],prompt=first["prompt"],
            baseline=dict(elapsed_ms=first['elapsed_ms'],route_kind="fallback",positions=positions,grade=first["answer"],
                          timing_scope="Full primary and two changed-input teacher calls, validation and admission."),
            candidate=dict(elapsed_ms=repeat["elapsed_ms"],route_kind="anpm_only",positions=0,grade=repeat["answer"],
                           timing_scope="Reopened store; first measured local request includes lazy startup.")))
    write("desktop-study.json",study)
    print(json.dumps(result))
if __name__=="__main__": report()
