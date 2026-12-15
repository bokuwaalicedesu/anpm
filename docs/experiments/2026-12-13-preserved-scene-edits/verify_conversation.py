"""Submit the original missed edit through the native conversation and render dialog."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import shutil
from time import monotonic, sleep
import tkinter as tk
from tkinter import ttk

from moc_admission import ram_admission_store
from moc_desktop import CompositionView
from scene_program import emit_scene
from scene_revision import _graph, seal

here = Path(__file__).resolve().parent
parser = ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path)
parser.add_argument("expected", choices=("defer","serve"))
parser.add_argument("--store",type=Path,default=Path.home()/".local/state/anpm/pathways")
args = parser.parse_args()
out = args.output.resolve()
out.mkdir(parents=True,exist_ok=False)
reference = here.parent/"2026-12-13-ring-color-followup/independent/before/0/parent"
prompt = "Make the ring navy. Leave the sphere just as it is."
def unexpected_text(*args, **kwargs):
    raise AssertionError("The image edit was sent to the text UI.")
root = tk.Tk()
page = ttk.Frame(root)
page.pack(fill="both",expand=True)
view = CompositionView(page,client=unexpected_text,history=lambda:[], scene_store=args.store,scene_run_root=out/"renders")
try:
    root.update()
    assert view.conversation_on.get()
    view.render_image.invoke()
    dialog = view.scene_dialog
    # Exercise ANPM-only for the baseline so this measurement cannot teach its own answer.
    dialog.mode.set("ANPM only" if args.expected=="defer" else "ANPM enabled")
    parent = out/"source"
    shutil.copytree(reference,parent)
    store = ram_admission_store(args.store)
    source = json.loads((parent/"inference.json").read_bytes())
    graph = source["scene"]["graph_id"]
    _,program = _graph(store,graph)
    overrides = {row["material_id"]:row["rgb"] for row in source["scene"]["overrides"]}
    assert (parent/"scene.mjs").read_text() == emit_scene(program,overrides)
    current = view.conversation.scene_context()
    seal(store,parent,source,current[0])
    (parent/"inference.json").write_text(json.dumps(source,indent=2)+"\n")
    view.conversation.remember_render(current,parent)
    view.set_prompt(prompt)
    start = monotonic()
    view.ask.invoke()
    root.update()
    deadline = start+90
    while dialog.process and monotonic()<deadline:
        root.update()
        sleep(0.015)
    assert not dialog.process and dialog.folder
    result = json.loads((dialog.folder/"inference.json").read_bytes())
    evidence = dict(prompt=prompt, source_graph=graph, native_window=dialog.window.title(),
        displayed_status=dialog.status.get(), displayed_details=dialog.details.get("1.0","end-1c"),
        mode=dialog.mode.get(), render_route=result["route"], status=result["status"],
        scope_ok=(source["scene_revision"]["conversation_id"]==current[0]),
        elapsed_ms=1000*(monotonic()-start), positions=[result["prompt_positions"],result["decode_positions"]],
        edit=result.get("scene_edit"), render_directory=str(dialog.folder.relative_to(out)))
    (out/"result.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print(evidence["mode"],evidence["render_route"],evidence["positions"],evidence["displayed_status"])
    if args.expected == "serve":
        assert evidence["render_route"]=="ANPM only" and evidence["displayed_status"]=="Rendered PNG"
        assert evidence["edit"]["parent_revision"]==source["scene_revision"]["revision_id"]
        assert view.conversation.scene_context()[1]==str(dialog.folder.resolve())
        assert (dialog.folder/"scene.png").is_file()
    else:
        assert result["status"]=="deferred" and not (dialog.folder/"scene.png").exists()
    assert evidence["positions"] == [0,0]
finally:
    view.close()
    root.destroy()
