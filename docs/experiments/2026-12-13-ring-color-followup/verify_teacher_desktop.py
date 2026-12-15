"""Read the real pair's durable review in its native result window and Training tab."""
import importlib.util
import json
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace

from path_desktop import Desktop
from unittest.mock import patch
from tempfile import TemporaryDirectory
import shutil
from moc_admission import ram_admission_store
from moc_scene_desktop import SceneDialog

HERE=Path(__file__).resolve().parent
store=Path.home()/".local/state/anpm/pathways"
observed=Path.home()/".local/state/anpm/experiments/scene-images/20261213-135256-osi5a1uo/assets"
r=json.loads((observed/"inference.json").read_bytes())
task=SimpleNamespace(scene_context=lambda:(r["scene_revision"]["conversation_id"],observed))
spec=importlib.util.spec_from_file_location("capture_window",HERE.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py")
cap=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cap)
native=tk.Tk()
native.geometry("980x760+65+25")
errors=[]
native.report_callback_exception=lambda typ,exc,trace:errors.append(str(exc))
try:
    scratch=TemporaryDirectory()
    copy=Path(scratch.name)/"training-store"
    shutil.copytree(store,copy)
    with patch("path_desktop.admission_store",return_value=ram_admission_store(copy)):
        app=Desktop(native,history=lambda:[])
    app.open_page("Training")
    train=app.training.router_teaching
    train.store=store  # Display the real journal with its actual serving policy. This view is read-only.
    app.training.tabs.select(train)
    train.refresh()
    def settle():
        ready=tk.BooleanVar(native)
        native.after(120,ready.set,True)
        native.wait_variable(ready)
        native.update_idletasks()
    settle()
    t=train.detail.get("1.0","end-1c")
    assert all(phrase in t for phrase in ("Verified · edit connection admitted","mesh 17","mesh 31","Independent third scene","693,842"))
    cap.capture(native,HERE/"training-review.png",min_colors=6)
    dlg=SceneDialog(native,(observed/"prompt.txt").read_text(),store=store,conversation=lambda:task)
    dlg.window.geometry("1120x810+35+15")
    settle()
    text=dlg.details.get("1.0","end-1c")
    assert all(phrase in text for phrase in ("Verified · edit connection admitted","mesh 17","mesh 31","Independent third scene","693,842"))
    cap.capture(dlg.window,HERE/"image-review.png")
    assert not errors,errors
    (HERE/"native-review.json").write_text(json.dumps(dict(review=dict(dlg.teacher_display),training_displayed=True,
                reopened_original_result=True,errors=errors),indent=2,ensure_ascii=False)+"\n")
finally:
    native.destroy()
