"""Exercise the real WSLg dialog against a private copy of the admitted scene records."""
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
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "research/scene-renderer")]
from moc_desktop import CompositionView
from moc_ram import RamAdmissions, encode
from moc_scene_desktop import MODES, read_receipt
from path_native_client import STATE
from scene_pathways import FOLDER, records


def wait(window, dialog):
    deadline = time.monotonic() + 30
    while dialog.process and time.monotonic() < deadline:
        window.update()
        time.sleep(0.025)
    assert dialog.process is None, "Renderer did not finish"
    window.update()


def main():
    source = RamAdmissions(STATE / "pathways")
    output = {}
    with tempfile.TemporaryDirectory(prefix="anpm-scene-gui-") as tmp:
        private = Path(tmp) / "store"
        (private / FOLDER).mkdir(parents=True)
        for key, ctx, _, _ in records(source):
            digest = sha256(encode(ctx)).hexdigest()
            shutil.copy2(source.path / (digest + ".apm"), private / (digest + ".apm"))
            shutil.copy2(source.path / FOLDER / (key + ".bin"), private / FOLDER / (key + ".bin"))
        window = tk.Tk()
        window.withdraw()
        view = CompositionView(window, history=lambda: [], client=lambda *_: None,
                               scene_store=private, scene_run_root=Path(tmp) / "runs")
        try:
            view.new_request("My editable scene prompt")
            view.render_image.invoke()
            dialog = view.scene_dialog
            assert dialog.prompt.get("1.0", "end-1c") == "My editable scene prompt"
            assert list(dialog.mode["values"]) == list(MODES)
            dialog.mode.set("ANPM only")
            dialog.set_prompt(dialog.choices["Violet ring, yellow sphere"])
            dialog.generate.invoke()
            assert dialog.process is not None
            wait(window, dialog)
            inf = read_receipt(dialog.folder, "inference.json")
            render = read_receipt(dialog.folder, "renderer.json")
            inspected = dialog.details.get("1.0", "end-1c")
            assert dialog.status.get() == "Rendered PNG" and dialog.photo
            assert inf["route"] == "ANPM only" and inf["prompt_positions"] == inf["decode_positions"] == 0
            assert len(inf["scene"]["overrides"]) == 2 and "Selected graph" in inspected
            assert "#ee82ee" in inspected and "#ffff00" in inspected and "Rendering" in inspected
            assert Path(dialog.location.get(), "scene.png").is_file()
            output.update(mode=inf["route"], generation_ms=inf["wall_ms"], rendering_ms=render["sandbox"]["wall_ms"],
                          teacher_positions=[inf["prompt_positions"], inf["decode_positions"]],
                          material_overrides=inf["scene"]["overrides"], canvas=[render["width"],render["height"]],
                          preview_pixels=[dialog.photo.width(),dialog.photo.height()],
                          png_sha256=sha256((dialog.folder / "scene.png").read_bytes()).hexdigest())
            dialog.set_prompt("Render an unfamiliar spiral staircase with twelve glass landings.")
            dialog.generate.invoke()
            wait(window, dialog)
            assert dialog.status.get() == "ANPM deferred"
            assert not (dialog.folder / "scene.png").exists() and dialog.photo is None
            assert view.entry.get("1.0", "end-1c") == "My editable scene prompt"
            output.update(unseen_status=dialog.status.get(), text_entry_preserved=True)
        finally:
            view.close()
            window.destroy()
    (HERE / "native-scene-dialog-smoke.json").write_text(json.dumps(output, indent=2)+"\n")
    print(output)


if __name__ == "__main__":
    main()
