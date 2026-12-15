"""Reproduce the native experiment with the original studio selected from the dialog."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import tkinter as tk

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_desktop import CompositionView
from moc_scene_desktop import STUDIO_CHECKPOINT, STUDY_MODE, read_receipt


def tree_state(directory):
    return {str(file.relative_to(directory)): {
                "type":"directory" if file.is_dir() else "file", "mtime_ns":file.stat().st_mtime_ns,
                "sha256":None if file.is_dir() else sha256(file.read_bytes()).hexdigest()}
            for file in (directory, *sorted(directory.rglob("*")))}


def choose_example(widget, title):
    if isinstance(widget, tk.Menu):
        for i in range((widget.index("end") or 0)+1):
            if widget.type(i) == "command" and widget.entrycget(i, "label") == title:
                widget.invoke(i)
                return True
    return any(choose_example(child, title) for child in widget.winfo_children())


def wait(window, dialog):
    end = time.monotonic()+60
    while dialog.process is not None and time.monotonic() < end:
        window.update()
        time.sleep(.02)
    assert dialog.process is None and dialog.photo is not None, dialog.status.get()


def main():
    reference = next(row for row in json.loads((HERE/"evaluation.json").read_text())["rows"] if row["id"]=="reworded")
    graph = json.loads((HERE/"after-routing.json").read_text())["graph_ids"][0]
    example = "Green ring · different wording"
    original = tree_state(STUDIO_CHECKPOINT)
    with tempfile.TemporaryDirectory(prefix="anpm-original-dialog-") as tmp:
        private = Path(tmp)/"private"
        shutil.copytree(STUDIO_CHECKPOINT, private)
        copy_before = tree_state(private)
        callbacks = []
        def observe(key):
            callbacks.append(key)
            return True
        root = tk.Tk()
        root.withdraw()
        view = CompositionView(root, history=lambda:[], client=lambda *_:None, scene_store=private,
                               scene_run_root=HERE/"desktop-dialog-runs", open_scene_graph=observe)
        try:
            view.render_image.invoke()
            dialog = view.scene_dialog
            assert choose_example(dialog.window, example)
            assert dialog.prompt.get("1.0","end-1c") == reference["prompt"]
            dialog.mode.current(list(dialog.mode["values"]).index(STUDY_MODE))
            dialog.generate.invoke()
            wait(root,dialog)
            inf = read_receipt(dialog.folder,"inference.json")
            ren = read_receipt(dialog.folder,"renderer.json")
            png_sha=sha256((dialog.folder/"scene.png").read_bytes()).hexdigest()
            assert inf["route"]=="ANPM only" and inf["prompt_positions"]==inf["decode_positions"]==0 and not inf["teacher_request_id"]
            assert inf["scene"]["graph_id"] == graph and inf["scene"]["binding_evidence"]["kind"] == "typed_constraints"
            assert png_sha == reference["png_sha256"]
            assert not (dialog.folder/"learning.json").exists()
            shown = dialog.details.get("1.0", "end-1c")
            checks=["sphere in front of ring","sphere to the right of ring","sphere smaller than ring","on",
                    "Same objects, placement, camera, shadow and background", "#008000", graph]
            assert all(text in shown for text in checks), shown
            assert dialog.inspect_graph["state"] == "disabled"
            assert not callbacks
            result = dict(study_mode=STUDY_MODE, example=example, prompt=reference["prompt"],
                          assets=str(dialog.folder.relative_to(HERE)), teacher_positions=[0,0], graph_id=graph,
                          png_sha256=png_sha, measured_scene_ms=inf["wall_ms"], renderer_ms=ren["sandbox"]["wall_ms"],
                          overrides=inf["scene"]["overrides"], visible_details=shown, preview_size=[dialog.photo.width(),dialog.photo.height()],
                          study_graph_button_state=dialog.inspect_graph["state"], no_learning_receipt=True,
                          frozen_checkpoint_unchanged=tree_state(STUDIO_CHECKPOINT)==original,
                          checkpoint_files={k:v["sha256"] for k,v in original.items() if v["type"]=="file"})
            assert result["frozen_checkpoint_unchanged"]
            # The frozen study deliberately has no link into personal memory. In the ordinary
            # mode, verify handoff using an independent callback and a private copy of that graph.
            dialog.mode.set("ANPM only")
            dialog.generate.invoke()
            wait(root,dialog)
            assert dialog.inspect_graph["state"]=="normal"
            dialog.inspect_graph.invoke()
            assert callbacks==[graph] and dialog.window.state()=="withdrawn"
            result["private_graph_handoff"] = dict(mode="ANPM only", callback_id=callbacks[0],
                window_state=dialog.window.state(), assets=str(dialog.folder.relative_to(HERE)),
                unchanged=tree_state(private)==copy_before)
            assert result["private_graph_handoff"]["unchanged"]
        finally:
            view.close()
            root.destroy()
    (HERE/"native-original-studio-dialog.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print(result["png_sha256"],result["measured_scene_ms"],result["renderer_ms"],result["assets"],result["private_graph_handoff"])


if __name__ == "__main__":
    main()
