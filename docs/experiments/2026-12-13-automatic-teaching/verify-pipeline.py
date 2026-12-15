"""Inspect the native Pipeline page in a disposable Desktop with an empty user store."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import tkinter as tk

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def verify():
    from path_desktop import Desktop, enable_wslg_fonts
    capture = runpy.run_path(str(ROOT / "scripts/verify-dendrite-view.py"))["capture"]
    enable_wslg_fonts()
    window = tk.Tk()
    app = Desktop(window, history=lambda: [], archive=HERE.parent)
    try:
        app.nav["Pipeline"].invoke()
        view = app.pipeline
        window.update()
        checks = {}
        for key, route, picked, name in (
            ("teaching", "inquiry", "fivew", "native-teaching"),
            ("teaching-examples", "house", "scope", "native-house"),
            ("teaching-examples", "concept", "agenda", "native-concept"),
        ):
            view.scene_buttons[key].invoke()
            view.route_box.current(list(view.routes).index(route))
            view.route_box.event_generate("<<ComboboxSelected>>")
            view.fit()
            window.update()
            left, top, right, bottom = view.canvas.coords(view.canvas.find_withtag("node." + picked)[0])
            x = round((left + right) / 2 - view.canvas.canvasx(0))
            y = round((top + bottom) / 2 - view.canvas.canvasy(0))
            view.canvas.event_generate("<Motion>", x=x, y=y)
            view.canvas.event_generate("<Button-1>", x=x, y=y)
            window.update()
            assert (view.scene_id, view.route, view.selected) == (key, route, picked)
            assert app.pipeline_page.winfo_ismapped() and view.detail_text.get("1.0", "end").strip()
            capture(window, HERE / (name + ".png"))
            checks[name] = {
                "scene": key, "node": picked, "route": view.route_box.get(),
                "inspector": view.detail_text.get("1.0", "end-1c"),
                "sample": view.example_text.get("1.0", "end-1c"),
                "size": [window.winfo_width(), window.winfo_height()],
            }
        return checks
    finally:
        app.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="anpm-pipeline-check-") as working:
        os.environ["ANPM_CHECKPOINT_DIR"] = str(Path(working) / "pathways")
        os.environ["XDG_STATE_HOME"] = working
        evidence = verify()
    (HERE / "native-pipeline.json").write_text(json.dumps(evidence, indent=2) + "\n")
