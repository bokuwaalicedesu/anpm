"""Verify the native case filters, source highlights and live dendrite on isolated records."""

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

from moc_ram import RamAdmissions
from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_event_scope_view import OUTCOMES
from path_desktop import Desktop, enable_wslg_fonts

HERE = Path(__file__).resolve().parent
D = HERE.parent

spec = spec_from_file_location(
    "window_capture",
    D.parent / "2026-12-12-scene-router-transfer/verify-native-memory.py",
)
native = module_from_spec(spec)
spec.loader.exec_module(native)


def capture(root, name):
    root.update()
    native.capture(root, HERE / (name + ".png"), min_colors=10)


def verify(store):
    root = tk.Tk()

    errors = []
    root.report_callback_exception = lambda kind, value, trace: errors.append(
        str(value)
    )
    report = str((D / "desktop-study.json").relative_to(D.parent))
    with patch("path_desktop.admission_store", return_value=store):
        app = Desktop(root, history=lambda: [])
        root.geometry("1280x800")
        try:
            app.open_study("Experiments", report)
            root.update()
            current = app.research.current
            assert current.iteration == "event-scope"
            result = app.research.event_results
            checks = {}
            for code, label in OUTCOMES.items():
                result.filter.set(label)
                result.refresh()
                root.update()
                wanted = [c for c in current.cases if c["details"]["observed"] == code]
                ids = result.table.get_children()
                assert len(ids) == len(wanted)
                if not ids:
                    continue
                for idx, case in zip(ids, wanted, strict=True):
                    result.table.selection_set(idx)
                    result.select()
                    text = result.text.get("1.0", "end")
                    assert case["details"]["prompt"] in text
                    assert case["predicted"] in text
                    if case["details"]["event_evidence"]:
                        assert (
                            result.text.tag_ranges("actor")
                            and "Recorded placings" in text
                        )
                # Contrast each route using one real result. Keep all selectable cases visible.
                pick = ids[0]
                result.filter.set("All outcomes")
                result.refresh()
                result.table.selection_set(pick)
                result.table.see(pick)
                result.select()
                capture(root, code)
                case = current.cases[int(pick)]
                checks[code] = dict(
                    case=case["name"],
                    visible_cases=len(ids),
                    response=case["predicted"],
                )
            app.research.select_section("Paired timings")
            root.update()
            assert len(app.research.pair_table.get_children()) == len(current.pairs)
            capture(root, "offline-timings")
            for name, rel in (
                ("first-candidate", "evaluation/first-review"),
                ("reserve", "evaluation/reserve"),
            ):
                study_path = D / rel / "desktop-study.json"
                if study_path.is_file():
                    app.open_study("Experiments", str(study_path.relative_to(D.parent)))
                    app.research.select_section("Overview")
                    root.update()
                    listing = app.research.event_results
                    assert len(listing.table.get_children()) == len(
                        app.research.current.cases
                    )
                    # Show an actual result if present on this panel.
                    for i, case in enumerate(app.research.current.cases):
                        if case["details"]["observed"] == (
                            "scope_only" if name == "reserve" else "answer"
                        ):
                            listing.table.selection_set(str(i))
                            listing.select()
                            break
                    capture(root, name)
            route_report = D / "matched/desktop-study.json"
            if route_report.is_file():
                app.open_study("Experiments", str(route_report.relative_to(D.parent)))
                app.research.select_section("Paired timings")
                root.update()
                assert len(app.research.pair_table.get_children()) == len(
                    app.research.current.pairs
                )
                capture(root, "route-timings")
            for code in ("answer", "scope_only"):
                hit = next(
                    (
                        c
                        for c in current.cases
                        if c["details"]["observed"] == code and c["correct"]
                    ),
                    None,
                )
                if not hit:
                    continue
                app.open_page("Inference")
                prompt = hit["details"]["prompt"]
                run = ask_moc(
                    prompt,
                    admissions_path=store,
                    grounded=True,
                    save=False,
                    conversation=InventoryConversation(),
                )
                assert (
                    run["variant"] == "event_scope"
                    and run["answer"] == hit["predicted"]
                )
                comp = app.composition
                comp.set_prompt(prompt)
                comp.display(run)
                comp.latest_live_result = run
                index, stage = next(
                    (i, s)
                    for i, s in enumerate(run["stages"])
                    if s.get("name") == "event_scope"
                )
                f = stage["details"]
                comp.go_stage(index)
                capture(root, code + "-inference")
                app.open_page("Memory")
                root.update()
                memory = app.memory
                assert (
                    set((f["reader_contract_id"], f["graph_contract_id"]))
                    <= memory.lesson.lit
                )
                assert len(memory.lesson.transfers) == 1
                memory.set_mode("3D")
                memory.reset_camera()
                memory.inspector.select(memory.details.master)
                capture(root, code + "-3D")
                checks[code]["link"] = memory.lesson.transfers
                checks[code]["actual_stages"] = [s["name"] for s in run["stages"]]
            assert not errors, errors
            assert (root.winfo_width(), root.winfo_height()) == (1280, 800)
            (HERE / "native-checks.json").write_text(
                json.dumps(checks, indent=2, ensure_ascii=False) + "\n"
            )
            print(
                "Verified",
                len(current.cases),
                "case selections and",
                list(checks),
                "native filters.",
            )
        finally:
            app.close()


if __name__ == "__main__":
    assert socket.if_nameindex() == [(1, "lo")]
    TEACHER_BLOCKED.set(True)
    enable_wslg_fonts()
    with TemporaryDirectory() as d:
        dst = Path(d) / "pathways"
        shutil.copytree(Path(sys.argv[1]).expanduser(), dst)
        os.environ.update(
            ANPM_ROUTER_TEACHING="off",
            ANPM_CHECKPOINT_DIR=str(dst),
            XDG_STATE_HOME=d,
            ANPM_AUTO_SLEEP="off",
        )
        verify(RamAdmissions(dst))
