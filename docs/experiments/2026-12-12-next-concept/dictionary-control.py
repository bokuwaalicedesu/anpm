"""Post-freeze comparison with an exact teacher-cue dictionary and real public dispatch."""
from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
import tarfile
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from moc_conditional_plan import count,unit
from moc_next_concept import COMPARISON,frame,normalize
from moc_client import ask_moc
from moc_ram import RamAdmissions
g=import_module("guard-evaluate")


def exact_map(receipts):
    values={}
    for row in receipts["examples"]:
        if row["qualified"]:
            cue,_=normalize(row["cue"])
            if cue in values and values[cue]!=row["label"]: raise ValueError("Inconsistent label")
            values[cue]=row["label"]
    return values


def dictionary(prompt,labels):
    result=dict(decision="abstained",reason="Frame or slot guard failed",label=None,comparison=None)
    text=" ".join(prompt.split()).replace("’","'")
    m=frame().fullmatch(text) if 0<len(text)<=4096 else None
    if not m: return result
    b=m.groupdict()
    b["unit"]=unit(b["unit"] or b.pop("other_unit"))
    b.pop("other_unit",None)
    b["threshold_unit"]=unit(b["threshold_unit"])
    b["price"]=b["price"] or b["each_price"]
    del b["each_price"]
    b["yes"],b["no"]=count(b["yes"]),count(b["no"])
    if b["threshold_unit"]!=b["unit"] or not (b["yes"] and b["no"]): return result
    raw=b.pop("cue")
    cue,strict=normalize(raw)
    result.update(cue=raw,normalized_cue=cue)
    label=labels.get(cue)
    if label not in COMPARISON or strict and label not in ("LT","GT"):
        result["reason"]="No authorized exact teacher-cue match"
        return result
    b["comparison"]=COMPARISON[label]
    result.update(decision="accepted",reason="Exact normalized qualified teacher cue",label=label,
                  comparison=COMPARISON[label],binding=b)
    return result


def run(panel,labels):
    rows=[]
    with tempfile.TemporaryDirectory() as tmp,g.guarded_training() as guard:
        directory=Path(tmp)
        with tarfile.open(g.SEED) as t:t.extractall(directory,filter="data")
        store=RamAdmissions(directory)
        with g.model_setting(HERE/'model.json'),patch("moc_next_concept.nominate",side_effect=lambda q,_:dictionary(q,labels)),patch("moc_client.native_control",side_effect=g.defer):
            for case in panel:
                guard.check()
                try:
                    out=ask_moc(case["prompt"],desktop_clock=g.CLOCK,admissions_path=store,grounded=True,
                                save=False,image=str(g.ROOT/case["image"]))
                except g.TeacherBoundary:
                    out={}
                n=out.get("concept_nomination") or dictionary(case['prompt'],labels)
                actual=(out.get("planner") or {}).get("steps",[])
                assembled=next((s.get('outputs') for s in actual if s['op']=='gather'),None)
                local=bool(out.get('accepted') and out['prompt_rows']==out['decode_rows']==0)
                correct=bool(local and n['label']==case['operator'] and assembled
                             and int(assembled['temperature'])==case['temperature'] and assembled['bag_count']==case['bags']
                             and assembled['subtotal']==case['subtotal'])
                rows.append(dict(id=case['id'],cue=n.get("normalized_cue"),dictionary_local=local,
                                 dictionary_correct=correct,dictionary_label=n['label'],
                                 dictionary_answer=out.get("answer"),actual_learned_grade=case["learned_grade"]))
    return rows


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--output",type=Path,required=True)
    a=cli.parse_args()
    src=json.loads((HERE/'training.json').read_text())
    labels=exact_map(src)
    e=json.loads((HERE/'evaluation.json').read_text())
    gc=json.loads((HERE/'guard-combinations.json').read_text())
    main_cases=[dict(**r['expected'],id=r['name'],prompt=r['prompt'],image=r['image'],learned_grade=r['after']['grade'])
                for r in e['cases'] if r['section']=="Fresh comparisons"]
    for r in main_cases:r['operator']=r['operator'].upper()
    diagnostic=[]
    for c,res in zip(gc['cases'],gc['opt_in']):
        expected=c['expected']
        # The guarded projection itself supplies the independently checked relationship for each diagnostic.
        actual={'N1':'LE','N2':'LE','N3':'LE','N4':'LE','N5':'GE'}.get(c['id'])
        diagnostic.append(dict(id=c['id'],prompt=c['prompt'],image=c['image'],operator=actual,
                           temperature=expected.get('temperature_F'),bags=expected.get('bags'),
                           subtotal=expected.get('usd_subtotal'),learned_grade=res['classification']))
    data=dict(method="Post-freeze ablation. Use the same checked frame and slots, normalized teacher cue -> reference-qualified teacher label, without score weights or modifier rules. Execute qualified matches using the actual typed planner and OCR. Intercept teacher handoffs. Compare to previously saved learned-path results on the same inputs.",unique_cues=len(labels),
              sealed_six=run(main_cases,labels), guard_combinations=run(diagnostic,labels),
              source_sha256={name:g.digest(HERE/name) for name in ('evaluation.json','guard-combinations.json','training.json','model.json')})
    for arm in ('sealed_six','guard_combinations'):
        rows=data[arm]
        print(arm,len(rows),sum(r['dictionary_correct'] for r in rows),sum(r['dictionary_local'] for r in rows),
              sum(r['actual_learned_grade'] in ('Correct local','correct_solve') for r in rows))
    a.output.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')

if __name__=='__main__': main()
