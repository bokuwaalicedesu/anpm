"""Render both measured comparisons and inspect a real local inference trace under WSLg."""
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import tkinter as tk

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent
ROOT=HERE.parents[3]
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
            assert v.current.folder==s.folder
            name="offline" if src.parent==STUDY else src.parent.name
            v.select_section("Overview");draw();cap.capture(root,out/f"{name}-overview.png",min_colors=8)
            if s.pairs:
                v.select_section("Paired timings");draw()
                assert len(v.pair_table.get_children())==len(s.pairs)
                k=next((i for i,p in enumerate(s.pairs) if p["id"]=="P4"),0)
                v.pair_table.selection_set(str(k));v.select_pair();draw()
                assert all(widget.get("1.0","end-1c").strip() for widget in v.pair_answers)
                cap.capture(root,out/f"{name}-pairs.png",min_colors=8)
            if s.cases:
                v.select_section(s.cases_title);draw()
                assert len(v.cases.get_children())==len(s.cases)
                v.cases.selection_set(v.cases.get_children()[0]);v.select_case();draw()
                assert v.case_text.get("1.0","end-1c").strip()
            if s.metrics:
                v.select_section("Measurements");draw();cap.capture(root,out/f"{name}-metrics.png",min_colors=8)
            verified.append(dict(study=s.title,cases=len(s.cases),pairs=len(s.pairs),measurements=len(s.metrics)))
        source=HERE/("after-veto.json" if (HERE/"after-veto.json").is_file() else "after.json")
        rows=json.loads(source.read_bytes())["rows"] if source.exists() else []
        chosen=next((r for r in rows if any(s["name"]=="learned_choice_roles" for s in r["trace"]["stages"])),None)
        if chosen:
            trace=chosen["trace"]
            d.open_page("Inference");draw()
            d.composition.inspect_saved(trace)
            ix=next(i for i,s in enumerate(trace["stages"]) if s["name"]=="learned_choice_roles")
            d.composition.go_stage(ix);draw()
            inspector=d.composition.detail.get("1.0","end-1c")
            assert "Choices available per slot" in inspector and "Slots to fill" in inspector,inspector
            cap.capture(root,out/"inference-role-bindings.png",min_colors=8)
            verified.append(dict(inference_case=chosen["id"],teacher_positions=trace["prompt_rows"]+trace["decode_rows"],inspector=inspector))
finally:
    root.destroy()
(out/"verified.json").write_text(json.dumps(verified,indent=2,ensure_ascii=False)+"\n")
print(verified)
