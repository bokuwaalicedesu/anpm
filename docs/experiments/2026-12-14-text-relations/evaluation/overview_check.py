"""Check the opening view and its study links at the requested window dimensions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json, sys
import tkinter as tk
from importlib.util import module_from_spec, spec_from_file_location

HERE=Path(__file__).resolve().parent
D=HERE.parent
ROOT=D.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_admission import ram_admission_store
from path_desktop import Desktop

spec=spec_from_file_location("native",D.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py")
native=module_from_spec(spec)
spec.loader.exec_module(native)
dest=HERE/"native"
root=tk.Tk()
errors=[]
root.report_callback_exception=lambda typ,error,trace:errors.append(str(error))
path=str((D/"overview/desktop-study.json").relative_to(D.parent))
with TemporaryDirectory() as temp, patch("path_desktop.admission_store",return_value=ram_admission_store(temp)):
    app=Desktop(root,history=lambda:[])
    try:
        root.geometry("1280x800");root.update()
        app.open_study("Experiments",path);root.update()
        subject=app.research.current
        titles=[]
        for i,r in enumerate(subject.cases):
            reader=app.research
            reader.coverage_table.selection_set(str(i))
            reader.coverage_table.see(str(i));root.update()
            assert str(reader.coverage_open.cget("state"))=="normal"
            reader.coverage_open.invoke();root.update()
            assert reader.current.title==r["details"]["study"]
            titles.append(reader.current.title)
            app.open_study("Experiments",path);root.update()
        native.capture(root,dest/"overview-1280x800.png",min_colors=10)
        assert not errors and root.winfo_width()==1280 and root.winfo_height()==800
        (dest/"overview-links.json").write_text(json.dumps(dict(size=[1280,800],opened=titles),indent=2)+"\n")
        print("Verified",len(titles),"clickable links at 1280x800.")
    finally:app.close()
