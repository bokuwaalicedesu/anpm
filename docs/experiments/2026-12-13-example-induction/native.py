"""Verify visibility and contents through the real WSLg desktop Experiment panel."""
import importlib.util
from pathlib import Path
import tempfile
import tkinter as tk
from unittest.mock import patch

from snapshot import HERE
from present import TITLE,read,write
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
    assert len(study.pairs)==10 and len(study.cases)>=100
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
            ui.iteration.current(ui.iteration_ids.index("example-induction"))
            ui.choose_iteration(preferred=TITLE)
            settle()
            assert ui.current.folder==HERE and ui.current.title==TITLE
            for tab,file in (("Overview","overview.png"),("Paired timings","timings.png"),("Assets","execution.png")):
                ui.select_section(tab)
                settle()
                if tab=="Paired timings":
                    values=[field.get("1.0","end-1c") for field in ui.pair_answers]
                    assert "No uniquely" in values[0] and "$77.70" in values[1],values
                if tab=="Assets":
                    widget=ui.asset_comparison
                    widget.view_name.set("First and repaired qualifications")
                    widget.choice.set("cases/primary-P1/path.png")
                    widget.show()
                    settle()
                    assert len(widget.photos)==2
                screen.capture(root,HERE/"native"/file,min_colors=8)
            widget.view_name.set("Before and after learning")
            widget.choice.set("cases/replication-T1/path.png")
            widget.show()
            settle()
            assert len(widget.photos)==2
            screen.capture(root,HERE/"native/replication.png",min_colors=8)
            ui.select_section("Paired timings")
            settle()
            final_pair=next(str(i) for i,pair in enumerate(ui.current.pairs) if pair["id"]=="teacher-vs-anpm")
            ui.pair_table.selection_set(final_pair)
            ui.pair_table.see(final_pair)
            ui.select_pair()
            settle()
            compared=[field.get("1.0","end-1c") for field in ui.pair_answers]
            assert "Inkling only" in compared[0] and "ANPM only" in compared[1] and all("$41.25" in a for a in compared)
            screen.capture(root,HERE/"native/bypass.png",min_colors=8)
            write(HERE/"native/verified.json",dict(study=ui.current.title,cases=len(study.cases),pairs=len(study.pairs),
                views=["Overview","Paired timings","Assets"],visible_flow="cases/primary-P1/path.png",compared_images=2,prospective_flow="cases/replication-T1/path.png",paired_answers_checked=True,teacher_comparison_checked=True,callback_errors=errors))
    finally:
        root.destroy()

if __name__=="__main__":
    (HERE/"native").mkdir(exist_ok=True)
    main()
