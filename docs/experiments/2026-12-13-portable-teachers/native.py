"""Verify visibility and contents through the real WSLg desktop Experiment panel."""
import importlib.util
from pathlib import Path
import tempfile
import tkinter as tk
from unittest.mock import patch

from grade import HERE
from publish import TITLE,read,write
from moc_admission import ram_admission_store
from moc_evidence import manifest
from path_desktop import Desktop

module=HERE.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py"
spec=importlib.util.spec_from_file_location("native_widget_capture",module)
screen=importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)

def main():
    study=manifest(HERE/"desktop-study.json")
    assert all((HERE/p).is_file() for p in study.sources)
    assert len(study.pairs)==4 and len(study.cases)==54
    root=tk.Tk()
    errors=[]
    root.report_callback_exception=lambda kind,err,trace:errors.append(str(err))
    def settle():
        latch=tk.BooleanVar(root)
        root.after(85,latch.set,True)
        root.wait_variable(latch)
        root.update_idletasks()
        assert not errors,errors
    try:
        with tempfile.TemporaryDirectory() as scratch,patch("path_desktop.admission_store",return_value=ram_admission_store(scratch)):
            app=Desktop(root,history=lambda:[])
            app.open_page("Experiments")
            settle()
            ui=app.research
            ui.iteration.current(ui.iteration_ids.index("portable-teachers"))
            ui.choose_iteration(preferred=TITLE)
            settle()
            assert ui.current.folder==HERE and ui.current.title==TITLE
            for tab,file in (("Overview","overview.png"),("Paired timings","timings.png"),("Assets","execution.png")):
                ui.select_section(tab)
                settle()
                if tab=="Paired timings":
                    values=[field.get("1.0","end-1c") for field in ui.pair_answers]
                    assert "$8.15625" in values[0] and "$8.16" in values[1],values
                if tab=="Assets":
                    widget=ui.asset_comparison
                    widget.choice.set("cases/folders/execution.png")
                    widget.show()
                    settle()
                    assert len(widget.photos)==2
                screen.capture(root,HERE/"native"/file,min_colors=8)
            write(HERE/"native/verified.json",dict(study=ui.current.title,cases=len(study.cases),pairs=len(study.pairs),
                views=["Overview","Paired timings","Assets"],visible_flow="cases/folders/execution.png",compared_images=2,paired_answers_checked=True,callback_errors=errors))
    finally:
        root.destroy()

if __name__=="__main__":
    (HERE/"native").mkdir(exist_ok=True)
    main()
