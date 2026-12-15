"""Open each published study with Tk/WSLg and capture the actual desktop widgets."""
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_evidence import manifest
from path_desktop import Desktop

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent
spec=spec_from_file_location("capture_native",STUDY.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py")
cap=module_from_spec(spec);spec.loader.exec_module(cap)

def main(only_folder=None):
    root=tk.Tk()
    native=HERE/"native"
    native.mkdir(exist_ok=True)
    errors=[]
    root.report_callback_exception=lambda typ,exc,trace:errors.append(str(exc))
    def draw():
        latch=tk.BooleanVar(root)
        root.after(100,latch.set,True)
        root.wait_variable(latch)
        root.update()
        assert not errors,errors
    verified=[]
    try:
        with TemporaryDirectory() as temp,patch("path_desktop.admission_store",return_value=ram_admission_store(temp)):
            d=Desktop(root,history=lambda:[]);d.open_page("Experiments");draw()
            ui=d.research
            for source in sorted(STUDY.rglob("desktop-study.json")):
                if only_folder and source.parent.name!=only_folder:
                    continue
                s=manifest(source)
                assert all((source.parent/name).is_file() for name in s.sources)
                ui.iteration.current(ui.iteration_ids.index("scope-teaching"))
                ui.choose_iteration(preferred=s.title);draw()
                assert ui.current.folder==source.parent
                ui.select_section("Overview");draw()
                label="transfer" if source.parent==STUDY else source.parent.name
                cap.capture(root,native/f"{label}-overview.png",min_colors=8)
                if s.pairs:
                    ui.select_section("Paired timings");draw()
                    assert len(ui.pair_table.get_children())==len(s.pairs)
                    selected=next((i for i,r in enumerate(s.pairs) if r["id"]=="Q08"),0)
                    ui.pair_table.selection_set(str(selected));ui.select_pair();draw()
                    assert all(t.get("1.0","end-1c") for t in ui.pair_answers)
                    cap.capture(root,native/f"{label}-pair.png",min_colors=8)
                if s.cases:
                    ui.select_section(s.cases_title);draw()
                    assert len(ui.cases.get_children())==len(s.cases)
                    ui.cases.selection_set(ui.cases.get_children()[0]);ui.select_case();draw()
                    assert ui.case_text.get("1.0","end-1c").strip()
                if source.parent.name=="counting-confirmation" and any(c["name"].startswith("W3 ·") for c in s.cases):
                    bracelet=next(i for i,c in enumerate(s.cases) if c["name"].startswith("W3 ·"))
                    ui.cases.selection_set(str(bracelet));ui.cases.see(str(bracelet));ui.select_case();draw()
                    content=ui.case_text.get("1.0","end-1c")
                    assert "1,024 -> 625" in content.replace("→", "->") and "conflicting result claims" in content,repr(content[:3600])
                    cap.capture(root,native/"wording-pilot-bracelet.png",min_colors=8)
                    ui.select_section("Measurements");draw()
                    cap.capture(root,native/"wording-pilot-measurements.png",min_colors=8)
                verified.append(dict(study=s.title,cases=len(s.cases),pairs=len(s.pairs)))
    finally:
        root.destroy()
    assert verified
    destination=native/"verified.json"
    saved=verified
    if only_folder and destination.is_file():
        old=json.loads(destination.read_bytes())
        updated={row["study"]:row for row in verified}
        saved=[updated.get(row["study"],row) for row in old]
        assert len(saved)==len(old)
    destination.write_text(json.dumps(saved,indent=2)+"\n")
    print(verified)
if __name__=="__main__":
    from argparse import ArgumentParser
    parser=ArgumentParser()
    parser.add_argument("--folder",help="Check one named study within this architecture.")
    main(parser.parse_args().folder)
