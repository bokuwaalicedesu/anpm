"""Capture the native empty Inference window, then restore an actual local timing receipt."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import tkinter as tk

from path_desktop import Desktop, enable_wslg_fonts

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
capture = runpy.run_path(str(ROOT / "scripts/verify-dendrite-view.py"))["capture"]
previous = json.loads((HERE.parent / "2026-12-12-automatic-sleep/meter-results.json").read_bytes())
receipt = {**previous["local_repeat"], "id": "two-volumes", "stages": [], "foreground_teacher_calls": []}

with tempfile.TemporaryDirectory() as folder:
    os.environ.update(ANPM_CHECKPOINT_DIR=str(Path(folder)/"pathways"), ANPM_AUTO_SLEEP="off")
    enable_wslg_fonts()
    root = tk.Tk()
    app = Desktop(root, history=lambda: [receipt])
    view = app.composition
    meter = view.throughput
    cells = (meter.title, meter.answer, meter.decode, meter.prefill)
    try:
        for width, height in ((1280,825),(910,700)):
            root.geometry(f"{width}x{height}")
            root.update()
            assert not view.traces.get() and not view.summary.winfo_viewable()
            for cell in cells:
                assert cell.winfo_viewable()
                assert cell.winfo_width() >= cell.winfo_reqwidth(), cell["text"]
                assert cell.winfo_rootx() + cell.winfo_width() <= meter.frame.winfo_rootx() + meter.frame.winfo_width()
            assert all("— tok/s" in cell["text"] for cell in cells[1:])
            capture(root, HERE/f"inference-idle-{width}.png")
            print(width,height,*[cell["text"] for cell in cells],sep="  |  ")
        root.geometry("1280x825")
        view.traces.current(0)
        view.pick_run()
        deadline = time.monotonic()+15
        while "13 tokens)" not in meter.answer["text"]:
            root.update()
            time.sleep(.01)
            assert time.monotonic() < deadline, meter.answer["text"]
        assert "no model call" in meter.decode["text"]
        root.update()
        capture(root, HERE/"inference-restored-1280.png")
        print("Restored",*[cell["text"] for cell in cells],sep="  |  ")
        view.new_request()
        root.update()
        assert all("— tok/s" in cell["text"] and cell.winfo_viewable() for cell in cells[1:])
    finally:
        app.close()
