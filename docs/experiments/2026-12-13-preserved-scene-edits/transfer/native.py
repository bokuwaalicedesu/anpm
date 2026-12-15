"""Verify the actual desktop comparison, including its two native PNG previews."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_evidence import manifest
from moc_experiment_assets import asset_files
from path_desktop import Desktop
from desktop import HERE, STUDY, TITLE

CAPTURE=STUDY.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py"
spec=importlib.util.spec_from_file_location("capture_widget",CAPTURE)
capture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


def main():
    os.environ.update(ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
    study=manifest(STUDY/"desktop-study.json")
    assert study.title==TITLE
    files=asset_files(STUDY)
    root=tk.Tk()
    errors=[]
    root.report_callback_exception=lambda typ,exc,trace:errors.append(str(exc))
    def settle():
        state=tk.BooleanVar(root)
        root.after(90,state.set,True)
        root.wait_variable(state)
        root.update_idletasks()
        assert not errors,errors
    with tempfile.TemporaryDirectory() as tmp,patch("path_desktop.admission_store",return_value=ram_admission_store(tmp)):
        try:
            app=Desktop(root,history=lambda:[])
            app.open_page("Experiments")
            settle()
            ui=app.research
            ui.iteration.current(ui.iteration_ids.index("concept-first"))
            ui.choose_iteration(preferred=TITLE)
            settle()
            assert ui.current.folder==STUDY
            capture.capture(root,HERE/"desktop-overview.png",min_colors=8)
            ui.select_section("Assets")
            settle()
            compare=ui.asset_comparison
            # Prefer a successfully composed independent edit. Also verify an abstention's absent asset.
            scores=json.loads((HERE/"pixel-grades.json").read_bytes())
            example=next((r["case"] for r in scores if r["arm"]=="after" and r["case"]=="role-swap"),None)
            if example is None:
                example=next(r["case"] for r in scores if r["arm"]=="after")
            key="cases/"+example+"/scene.png"
            assert files[key].keys()>={"input","after"}
            compare.choice.set(key)
            compare.show()
            settle()
            assert len(compare.photos)==2
            capture.capture(root,HERE/"desktop-transfer.png",min_colors=12)
            compare.view_name.set("Same request before and after learning")
            compare.show()
            settle()
            traces=json.loads((HERE/"before-with-role-swap/results.json").read_bytes())
            before=next(r for r in traces["outcomes"] if r["id"]==example)
            assert len(compare.photos)==1+int(before["generated"])
            ui.select_section("Paired timings")
            settle()
            capture.capture(root,HERE/"desktop-timings.png",min_colors=8)
            out=dict(study=ui.current.title,cases=len(study.cases),timing_pairs=len(study.pairs),selected_artifact=key,
                     visible_images_parent_and_after=2,images_before_and_after=1+int(before["generated"]),errors=errors)
            (HERE/"desktop-verification.json").write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n")
        finally: root.destroy()

if __name__=="__main__": main()
