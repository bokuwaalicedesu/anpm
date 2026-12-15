"""Exercise the real Tk Run prompt, Next turn and New conversation controls."""
import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic, sleep
import tkinter as tk
from tkinter import ttk

import numpy as np

from grade import pixels
from moc_desktop import CompositionView


def invoke(view, dialog, root, prompt, output):
    view.set_prompt(prompt)
    previous_folder = dialog.folder
    start = monotonic()
    view.ask.invoke()
    root.update()
    if dialog.folder == previous_folder:
        raise RuntimeError(f"Run prompt did not open an image request: {prompt}")
    while dialog.process and monotonic() - start < 30:
        root.update()
        sleep(0.015)
    root.update()
    if dialog.process:
        raise RuntimeError(f"Desktop did not finish image request: {prompt}")
    working = dialog.folder
    png = working / "scene.png"
    return {
        "prompt": prompt,
        "artifacts": str(working.relative_to(output)),
        "visible_status": dialog.status.get(),
        "displayed_fields": dialog.details.get("1.0", "end-1c"),
        "program": json.loads((working / "inference.json").read_text()),
        "png_sha256": hashlib.sha256(png.read_bytes()).hexdigest() if png.exists() else None,
        "scope_after": view.conversation.scene_context(),
        "elapsed_ms": 1000 * (monotonic() - start),
    }


def check_results(report, output):
    red, blue, guard = report["cases"]
    edit = blue["program"].get("scene_edit", {})
    old_revision = red["program"].get("scene_revision", {}).get("revision_id")
    scope = edit.get("scope")
    text = blue["displayed_fields"]
    differences = np.any(
        pixels(output / red["artifacts"] / "scene.png") != pixels(output / blue["artifacts"] / "scene.png"), axis=2
    )
    report["changed_pixels"] = int(np.count_nonzero(differences))
    report["checks"] = {
        "two_local_pngs": all(
            c["png_sha256"] and c["program"].get("route") == "ANPM only" and c["visible_status"] == "Rendered PNG"
            for c in (red, blue)
        ),
        "different_pixels": report["changed_pixels"] > 0,
        "parent_revision": bool(old_revision) and edit.get("parent_revision") == old_revision,
        "part_link_visible": scope == "promoted" and all(field in text for field in (
            f"Validated scope\n{scope}", f"Target mesh node\n{edit.get('mesh_id')}",
            f"Target material node\n{edit.get('material_id')}", f"Source revision\n{old_revision}")),
        "explicit_mesh_and_material": type(edit.get("mesh_id")) is int and type(edit.get("material_id")) is int,
        "new_chat_missing_parent": (
            guard["scope_after"][1] is None and guard["scope_after"][0] != red["scope_after"][0]
            and not guard["png_sha256"] and guard["program"].get("status") == "deferred"
            and "Which image should I edit?" in guard["displayed_fields"]
        ),
        "teacher_positions_zero": all(c["program"].get("prompt_positions") == 0 and
                                      c["program"].get("decode_positions") == 0 for c in report["cases"]),
    }


def unexpected_text(*args, **kwargs):
    raise AssertionError("The desktop sent an image request to the text model")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--store", type=Path, default=Path.home() / ".local/state/anpm/pathways")
    options = parser.parse_args()
    output = options.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / "native-desktop.json"
    if destination.exists():
        raise FileExistsError(f"Choose a new output directory: {destination}")
    root = tk.Tk()
    root.title("ANPM · scene verification")
    page = ttk.Frame(root)
    page.pack(fill="both", expand=True)
    view = CompositionView(
        page, client=unexpected_text, history=lambda: [], scene_store=options.store, scene_run_root=output / "native-assets"
    )
    try:
        root.update()
        assert view.conversation_on.get()
        view.render_image.invoke()
        dialog = view.scene_dialog
        dialog.mode.set("ANPM only")
        dialog.mode.event_generate("<<ComboboxSelected>>")
        red = invoke(view, dialog, root, "Generate a red house", output)
        view.clear.invoke()
        blue = invoke(view, dialog, root, "make it blue", output)
        view.new_chat.invoke()
        assert view.conversation.scene_context()[1] is None
        guard = invoke(view, dialog, root, "make it blue", output)
        report = dict(
            interface="Native WSLg desktop, Conversation enabled by default", store=str(options.store),
            mode=dialog.mode.get(), cases=[red, blue, guard],
        )
        check_results(report, output)
        destination.write_text(json.dumps(report, indent=2) + "\n")
        print(report["checks"])
        if not all(report["checks"].values()):
            raise RuntimeError("Inspect the native desktop receipts")
    finally:
        view.close()
        root.destroy()


if __name__ == "__main__":
    main()
