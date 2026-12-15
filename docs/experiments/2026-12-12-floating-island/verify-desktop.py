"""Render the selected numerical graph through the personal WSLg dialog and inspect it by ID."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
import tkinter as tk

STUDY = Path(__file__).resolve().parent
ROOT = STUDY.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_admission import admission_store
from moc_scene_bridge import scene_modules
from moc_scene_desktop import read_receipt
from path_desktop import Desktop


def verify():
    source = STUDY / "reviewed"
    prompt = (source / "prompt.txt").read_text()
    expected = (source / "scene.png").read_bytes()
    store = admission_store()
    api = scene_modules()
    hit, why = api.lookup(store, prompt, 1024, 768)
    if not hit or hit["binding_evidence"]["kind"] != "fixed_composition":
        raise RuntimeError(f"The reviewed personal graph must be committed before this check. {why}")
    graph_id = hit["graph_id"]
    validation = store.lookup(api.contract(sha256(prompt.encode()).hexdigest(),1024,768))["provenance"]
    if validation.get("original_png_sha256") != sha256(expected).hexdigest():
        raise RuntimeError("The personal admission belongs to a different teacher render.")
    root = tk.Tk()
    app = Desktop(root)
    errors = []
    root.report_callback_exception = lambda typ, value, tb: errors.append(str(value))
    def settle():
        ready = tk.BooleanVar(root)
        root.after(80, ready.set, True)
        root.wait_variable(ready)
        root.update_idletasks()

    try:
        root.lower()
        root.update()
        app.composition.render_image.invoke()
        dialog = app.composition.scene_dialog
        dialog.window.withdraw()
        dialog.set_prompt(prompt)
        assert dialog.budget.get() == "Auto" and dialog.mode.get() == "ANPM enabled"
        dialog.generate.invoke()
        assert dialog.process is not None
        until = time.monotonic()+45
        while dialog.process and time.monotonic() < until:
            root.update()
            time.sleep(.025)
        assert dialog.process is None and dialog.photo and dialog.status.get() == "Rendered PNG"
        receipt = read_receipt(dialog.folder,"inference.json")
        assert receipt["engine_route"] == "moc" and receipt["teacher_request_id"] is None
        assert receipt["prompt_positions"] == receipt["decode_positions"] == 0
        assert receipt["scene"]["graph_id"] == graph_id
        assert (dialog.folder/"scene.png").read_bytes() == expected
        pane = dialog.details.get("1.0","end-1c")
        assert "Original prompt and canvas size" in pane
        dialog.inspect_graph.invoke()
        settle()
        mem = app.memory
        scene = mem.projection.records[0].scene
        assert app.current_page == "Memory" and scene["id"] == graph_id and scene["fixed_composition"]
        canvases = {}
        for mode, node_tag in (("3D","spatial-node"),("2D","flat-node")):
            mem.set_mode(mode)
            settle()
            mem.select(mem.projection.records[0].key)
            assert "Original prompt and canvas size" in mem.details.get("1.0","end-1c")
            count = len(mem.canvas.find_withtag(node_tag))
            assert count >= len(scene["nodes"])
            canvases[mode] = {"visible_shapes_in_node_tag":count, "projected_nodes":len(mem.projection.nodes)}
        assert not errors, errors
        result = dict(personal_store=str(store.path),assets=str(dialog.folder),route=receipt["route"],
                      requested_budget=dialog.budget.get(),prompt_positions=0,decode_positions=0,
                      teacher_request_id=None,graph_id=graph_id,nodes=len(scene["nodes"]),edges=len(scene["edges"]),
                      program_bytes=scene["bytes"],geometry_ms=receipt["wall_ms"],
                      renderer_ms=read_receipt(dialog.folder,"renderer.json")["sandbox"]["wall_ms"],
                      display="native Tk WSLg Render PNG → Show graph in Memory",canvases=canvases,
                      preview_size=[dialog.photo.width(),dialog.photo.height()],
                      png_identical=True,png_sha256=sha256(expected).hexdigest())
        (STUDY/"desktop-fixed-composition.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2))
    finally:
        app.close()

if __name__ == "__main__":
    verify()
