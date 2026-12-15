"""Verify the live inference inspector using a stored two-clause teacher recombination."""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
import tkinter as tk

STUDY = Path(__file__).resolve().parent
sys.path.insert(0, str(STUDY.parents[2] / "scripts"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if os.readlink("/proc/self/ns/net") == os.environ["PARENT_NET"]:
        raise RuntimeError("The captured inference must use the offline namespace.")
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected", ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off")
    from inkling import save_report
    from moc_admission import ram_admission_store
    from moc_client import ask_moc, TEACHER_BLOCKED
    from moc_desktop import CompositionView
    capture = runpy.run_path(str(STUDY.parent / "2026-12-12-scene-router-transfer/verify-native-memory.py"))["capture"]
    prompt = json.loads((STUDY / "clause-composition/worker-panel.json").read_bytes())[2]["prompt"]
    TEACHER_BLOCKED.set(True)
    with TemporaryDirectory() as tmp:
        copy = shutil.copytree(args.store, Path(tmp) / "pathways")
        os.environ["ANPM_CHECKPOINT_DIR"] = str(copy)
        run = ask_moc(prompt, grounded=True, admissions_path=ram_admission_store(copy), save=False)
        assert run["route"] == "moc" and run["answer"] == "125" and not run.get("foreground_teacher_calls")
        root = tk.Tk()
        root.title("ANPM · Choices and slots")
        root.geometry("1200x900")
        try:
            view = CompositionView(root, history=lambda: [])
            view.display(run)
            root.update()
            view.inspect_component("route")
            root.update()
            text = view.detail.get("1.0", "end")
            for expected in ("Choices available per slot", "Slots to fill", "5 raised to the power 3",
                             "Checks permitted assignments (teacher rewrite)"):
                assert expected in text, (expected, text)
            args.output.mkdir(parents=True, exist_ok=True)
            capture(root, args.output / "inference-roles.png", min_colors=8)
            save_report(args.output / "inference-roles.json", {"run": run, "shown": text})
            view.close()
        finally:
            root.destroy()


if __name__ == "__main__":
    main()
