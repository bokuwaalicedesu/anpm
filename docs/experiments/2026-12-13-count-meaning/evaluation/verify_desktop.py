"""Render all measured comparisons and inspect the paired positive and its boundary control."""
import argparse,json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import tkinter as tk

ORIGINAL=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--study-dir',type=Path,default=ORIGINAL.parent)
args=parser.parse_args()
STUDY=args.study_dir.resolve()
HERE=STUDY/'evaluation'
ROOT=ORIGINAL.parents[3]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_admission import ram_admission_store
from moc_evidence import manifest
from path_desktop import Desktop

spec=spec_from_file_location("verified_capture",STUDY.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py")
cap=module_from_spec(spec);spec.loader.exec_module(cap)
out=HERE/"native";out.mkdir(exist_ok=True)
errors=[]
root=tk.Tk()
root.report_callback_exception=lambda typ,exc,trace:errors.append(str(exc))
def draw():
    gate=tk.BooleanVar(root)
    root.after(100,gate.set,True)
    root.wait_variable(gate)
    root.update()
    if errors:raise RuntimeError(str(errors))
verified=[]
try:
    with TemporaryDirectory() as temp,patch("path_desktop.admission_store",return_value=ram_admission_store(temp)):
        d=Desktop(root, history=lambda:[])
        for src in sorted(STUDY.rglob("desktop-study.json")):
            s=manifest(src)
            assert all((s.folder/name).is_file() for name in s.sources)
            d.open_study("Experiments",str(src.relative_to(STUDY.parent)));draw()
            v=d.research
            assert v.current.folder==s.folder, (src,v.current.folder)
            purchase=STUDY.name.endswith(("purchase-roles","purchase-relations","purchase-transfer"))
            name=(STUDY.name[11:] if purchase else "offline") if src.parent==STUDY else src.parent.name
            v.select_section("Overview");draw();cap.capture(root,out/f"{name}-overview.png",min_colors=8)
            if s.pairs:
                v.select_section("Paired timings");draw()
                assert len(v.pair_table.get_children())==len(s.pairs)
                k=next((i for prefix in ('MX','TX','EV','ST','W','U','J','RC') for i,p in enumerate(s.pairs) if p['id'].startswith(prefix) and p['candidate']['grade']=='Correct count and roles'), 0)
                if purchase:
                    good=[i for i,p in enumerate(s.pairs) if p['candidate']['grade'].startswith(('Correct amount','Price + roles'))]
                    k=next((i for prefix in ('RP','P','H') for i in good if s.pairs[i]['id'].startswith(prefix)),0)
                if purchase and (src.parent.name=="evaluation" or STUDY.name.endswith("purchase-transfer")) and s.pairs:
                    k=0
                picks=[(k,'pairs')]
                candidate_id=s.pairs[k]['id']
                prefix=next((v for v in ('MX','TX','EV','ST','W','U','J','RC') if candidate_id.startswith(v)),None)
                if prefix and not purchase:
                    other={'W':'BND','U':'Z','J':'V','MX':'MXB','TX':'TXB','EV':'EVB','ST':'STB','RC':'RN'}[prefix]+candidate_id[len(prefix):]
                    picks.extend((i,'paired-boundary') for i,p in enumerate(s.pairs) if p['id']==other)
                if purchase:
                    prefix='RP' if candidate_id.startswith('RP') else 'P' if candidate_id.startswith('P') else None
                    if prefix:
                        control=('RB' if prefix=='RP' else 'B')+candidate_id[len(prefix):]
                        picks.extend((i,'paired-boundary') for i,p in enumerate(s.pairs) if p['id']==control)
                    historic=next((i for i,p in enumerate(s.pairs) if p['id']=='H01'),None)
                    if historic is not None:picks.append((historic,'historical'))
                    unseen=next((i for i in good if s.pairs[i]['id'].startswith('U')
                                 and s.pairs[i]['baseline']['route']!='ANPM only'),None)
                    if unseen is not None:picks.append((unseen,'unseen'))
                    deferred=next((i for i,p in enumerate(s.pairs) if p['id'].startswith(('P','RP','U')) and not p['id'].startswith('UB') and p['candidate']['route']=='Offline deferral'),None)
                    if deferred is not None:picks.append((deferred,'deferral'))
                if STUDY.name.endswith("text-relations"):
                    examples=[(candidate_id+"C","boundary"),("contest","contest"),
                              ("P07","contest"),("P03","verb"),("F194","changed-words")]
                    for ref,suffix in examples:
                        picks.extend((i,suffix) for i,r in enumerate(s.pairs) if r["id"]==ref)
                if STUDY.name.endswith("purchase-transfer"):
                    for target,tag in [("X6","rephrase"),("P07","container"),("N04","new-amount"),("N08","new-buyer"),("NB08","new-control")]:
                        picks.extend((i,tag) for i,p in enumerate(s.pairs) if p["id"]==target)
                if STUDY.name.endswith("phase3-resumed") and src.parent==STUDY:
                    for target,tag in [("F131","multiple"),("F145","power"),("R145","power-repeat")]:
                        picks.extend((i,tag) for i,p in enumerate(s.pairs) if p["id"]==target)
                for index,section in picks:
                    key=str(index)
                    v.pair_table.see(key)
                    v.pair_table.selection_set(key);v.select_pair();draw()
                    assert all(widget.get("1.0","end-1c").strip() for widget in v.pair_answers)
                    if purchase:
                        for field, side in zip(v.pair_answers, ("baseline","candidate")):
                            response=s.pairs[index][side].get("answer")
                            if response:
                                assert response in field.get("1.0","end-1c"), f"Missing {side} answer in {s.title}"
                    cap.capture(root,out/f"{name}-{section}.png",min_colors=8)
            if s.cases:
                v.select_section(s.cases_title);draw()
                assert len(v.cases.get_children())==len(s.cases)
                v.cases.selection_set(v.cases.get_children()[0]);v.select_case();draw()
                assert v.case_text.get("1.0","end-1c").strip()
            if s.metrics:
                v.select_section("Measurements");draw();cap.capture(root,out/f"{name}-metrics.png",min_colors=8)
            verified.append(dict(study=s.title,cases=len(s.cases),pairs=len(s.pairs),measurements=len(s.metrics)))
finally:
    root.destroy()
(out/"verified.json").write_text(json.dumps(verified,indent=2,ensure_ascii=False)+"\n")
print(verified)
