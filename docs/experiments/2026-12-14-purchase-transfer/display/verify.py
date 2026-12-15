"""Inspect the native Memory and Experiments tabs on a temporary store."""

from pathlib import Path
import json
import os
import runpy
import shutil
import sys
import tempfile
import tkinter as tk


out = Path(__file__).resolve().parent
archived = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp) / "pathways"
    db.mkdir()
    for path in archived.glob("*.apm"):
        shutil.copyfile(path, db / path.name)
    for folder in ("context-links", "retail-context", "scene-pathways-v1", "scene-edit-links-v1"):
        if (archived / folder).is_dir():
            shutil.copytree(archived / folder, db / folder)
    os.environ.update(
        ANPM_CHECKPOINT_DIR=str(db),
        ANPM_TEACHER_ADAPTER="disconnected",
        ANPM_ROUTER_TEACHING="off",
        ANPM_SLEEP_GENERATIONS="off",
    )
    from desktop_sizes import format_size
    from path_desktop import Desktop, enable_wslg_fonts
    from moc_packed_index import PackedIndex

    capture = runpy.run_path("scripts/verify-dendrite-view.py")["capture"]
    enable_wslg_fonts()
    root = tk.Tk()
    desktop = Desktop(root, history=lambda: ())
    desktop.open_page("Memory")
    memory = desktop.memory
    for category in memory.layer_picker.cget("values"):
        if "basic economics" in category.lower():
            memory.pick_layer(category)
            break
    memory.inspector.select(memory.memory_fields.master)
    root.update()
    native = PackedIndex(desktop.store).measure()
    header = memory.counts.cget("text")
    detail = memory.memory_fields.get("1.0", "end")
    amount = native["native_requested_bytes"]
    assert format_size(amount) in header
    assert format_size(amount, exact=True) in detail
    assert "Pathway RAM" in header and "SSD checkpoints" in detail
    capture(root, out / "memory.png")
    desktop.open_study("Experiments", "2026-12-14-purchase-relations/desktop-study.json")
    research = desktop.research
    research.select_section("Measurements")
    metrics = research.metrics
    row = next(
        i for i in metrics.get_children() if metrics.item(i, "values")[0] == "Packed C++ serving index"
    )
    metrics.selection_set(row)
    metrics.see(row)
    root.update()
    displayed = metrics.item(row, "values")[1]
    assert "KiB" in displayed
    raw = research.current.metrics[int(row)]["value"]
    assert "B" in raw and "KiB" not in raw
    assert raw.replace(" → ", " -> ") in research.measure_detail.cget("text")
    capture(root, out / "measurements.png")
    report = dict(
        source=str(archived),
        committed=native,
        header=header,
        memory=detail,
        formatted_measurement=displayed,
        archived_measurement=raw,
    )
    (out / "display.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    desktop.close()
