"""Exercise the native Render PNG button on the personal store and inspect the training tab."""
from hashlib import sha256
import json
from pathlib import Path
import time
import tkinter as tk

from path_desktop import Desktop
from moc_scene_desktop import read_receipt

here = Path(__file__).resolve().parent
root = tk.Tk()
root.withdraw()
app = Desktop(root)
try:
    app.open_page("Training")
    view = app.training.router_teaching
    app.training.tabs.select(view)
    view.refresh()
    summary = view.overview.cget("text")
    details = view.detail.get("1.0","end-1c")
    assert "active rules" in summary and "integer_expression" in details
    app.open_page("Inference")
    app.composition.render_image.invoke()
    dialog = app.composition.scene_dialog
    dialog.window.withdraw()
    dialog.set_prompt(json.loads((here/"before.json").read_text())[2]["prompt"])
    assert dialog.mode.get() == "ANPM enabled"
    dialog.generate.invoke()
    end = time.monotonic()+45
    while dialog.process and time.monotonic() < end:
        root.update()
        time.sleep(.025)
    assert dialog.process is None and dialog.photo
    receipt = read_receipt(dialog.folder,"inference.json")
    pane = dialog.details.get("1.0","end-1c")
    assert receipt["engine_route"] == "moc" and receipt["decode_positions"] == receipt["prompt_positions"] == 0
    assert (dialog.folder/"scene.png").read_bytes() == (here/"recovered/red/scene.png").read_bytes()
    assert "0 / 0" in pane
    evidence = dict(training=summary, latest_review=details, mode=dialog.mode.get(), status=dialog.status.get(),
                    inspector=pane, preview=[dialog.photo.width(),dialog.photo.height()], folder=str(dialog.folder),
                    sha256=sha256((dialog.folder/"scene.png").read_bytes()).hexdigest())
    (here/"desktop.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print(summary,dialog.status.get(), receipt["wall_ms"])
finally:
    app.close()
