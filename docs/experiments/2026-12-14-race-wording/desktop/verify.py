"""Verify the receipts in the native desktop and the exact live wording links."""
import json
import os
import shutil
import socket
import sys
import tkinter as tk
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions
from path_desktop import Desktop, enable_wslg_fonts

HERE = Path(__file__).resolve().parent
D = HERE.parent
spec = spec_from_file_location("native_capture", D.parent / "2026-12-12-scene-router-transfer/verify-native-memory.py")
capture = module_from_spec(spec)
spec.loader.exec_module(capture)


def verify(store):
    root = tk.Tk()
    root.geometry("1280x800")
    errors = []
    root.report_callback_exception = lambda kind, value, trace: errors.append(str(value))
    checks = {}
    def image(name):
        root.update()
        capture.capture(root, HERE / (name + ".png"), min_colors=10)
    try:
        with patch("path_desktop.admission_store", return_value=store):
            app = Desktop(root, history=lambda: [])
            root.update()
            for kind, directory, count in (("target", D, 6), ("fresh", D/"fresh", 12), ("controls", D/"controls", 18), ("basis-controls", D/"basis-controls", 12)):
                study = (directory / "desktop-study.json").relative_to(D.parent)
                app.open_study("Experiments", str(study))
                root.update()
                app.research.select_section("Overview")
                root.update()
                current = app.research.current
                assert current.iteration == "race-wording"
                assert len(current.pairs) == len(current.cases) == count
                result = app.research.event_results
                for i, case in enumerate(current.cases):
                    result.table.selection_set(str(i))
                    result.select()
                    txt = result.text.get("1.0", "end")
                    assert case["details"]["prompt"] in txt and case["predicted"] in txt
                selected = "3" if kind == "target" else "0"
                result.table.selection_set(selected)
                result.table.see(selected)
                result.select()
                if kind == "target":
                    hit = next(c for c in current.cases if c["details"]["event_evidence"].get("used_language_extensions"))
                    image("evidence-boundary")
                    app.research.select_section("Paired timings")
                    root.update()
                    assert len(app.research.pair_table.get_children()) == count
                image(kind)
                checks[kind] = dict(records=count, summary=current.overview["result"])
            prompt = hit["details"]["prompt"]
            run = ask_moc(prompt, admissions_path=store, grounded=True, save=False, conversation=InventoryConversation())
            fields = run["bindings"]
            assert run["answer"] == hit["predicted"]
            assert fields["used_language_forms"] and fields["native_backend"] == "cpp-event-v1"
            app.open_page("Inference")
            comp = app.composition
            comp.set_prompt(prompt)
            comp.display(run)
            comp.latest_live_result = run
            index = next(i for i, s in enumerate(run["stages"]) if s.get("name") == "event_scope")
            comp.go_stage(index)
            image("inference")
            app.open_page("Memory")
            root.update()
            memory = app.memory
            active = set(fields["active_language_extensions"])
            used = set(fields["used_language_extensions"])
            assert (active & memory.lesson.lit) == used
            assert len(memory.lesson.transfers) == 1 + len(used)
            memory.set_mode("3D")
            memory.reset_camera()
            memory.inspector.select(memory.details.master)
            image("learned-wording-3D")
            checks["learning_links"] = dict(prompt=prompt, used=list(sorted(used)),
                                            registered=list(sorted(active)), forms=fields["used_language_forms"],
                                            transfers=memory.lesson.transfers)
            memory.inspector.select(memory.memory_fields.master)
            root.update()
            memory_text = memory.memory_fields.get("1.0","end")
            assert "40 B directory entry" in memory_text and "standalone C++ race process" in memory_text
            assert memory.packed_measurement["live_store"]["builds"] >= 1
            image("memory")
            checks["display"] = [root.winfo_width(), root.winfo_height()]
            assert not errors, errors
            (HERE / "native-checks.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False)+"\n")
    finally:
        root.destroy()


if __name__ == "__main__":
    assert socket.if_nameindex() == [(1, "lo")]
    TEACHER_BLOCKED.set(True)
    with TemporaryDirectory() as tmp:
        dst = shutil.copytree(Path(sys.argv[1]).expanduser(), Path(tmp)/"pathways")
        os.environ.update(ANPM_CHECKPOINT_DIR=str(dst), ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off", XDG_STATE_HOME=tmp)
        verify(RamAdmissions(dst))
