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

def main():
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
                s=manifest(source)
                assert all((source.parent/name).is_file() for name in s.sources)
                ui.iteration.current(ui.iteration_ids.index("quantity-teaching"))
                ui.choose_iteration(preferred=s.title);draw()
                assert ui.current.folder==source.parent
                ui.select_section("Overview");draw()
                label="transfer" if source.parent==STUDY else source.parent.name
                cap.capture(root,native/f"{label}-overview.png",min_colors=8)
                if s.pairs:
                    ui.select_section("Paired timings");draw()
                    assert len(ui.pair_table.get_children())==len(s.pairs)
                    selected=next((i for i,r in enumerate(s.pairs) if r["id"]=="F03"),0)
                    ui.pair_table.selection_set(str(selected));ui.select_pair();draw()
                    assert all(t.get("1.0","end-1c") for t in ui.pair_answers)
                    cap.capture(root,native/f"{label}-pair.png",min_colors=8)
                verified.append(dict(study=s.title,cases=len(s.cases),pairs=len(s.pairs)))
    finally:
        root.destroy()
    (native/"verified.json").write_text(json.dumps(verified,indent=2)+"\n")
    print(verified)
if __name__=="__main__":main()
