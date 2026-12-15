"""Check residency across ordinary application requests, Memory refreshes and an independent C++ process."""
import argparse
import json
from pathlib import Path
import os
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import tkinter
from unittest.mock import patch

from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_admission import admission_store
from moc_race_native_store import measure_resident
from moc_packed_index import library_path
from path_desktop import Desktop

PROMPT = "Which runner won the race? Mila came in first and Otis came in second."


def trace(source, output):
    assert socket.if_nameindex() == [(1, "lo")]
    TEACHER_BLOCKED.set(True)
    with TemporaryDirectory() as tmp:
        dest = shutil.copytree(source, Path(tmp) / "pathways")
        os.environ.update(ANPM_CHECKPOINT_DIR=str(dest), ANPM_ROUTER_TEACHING="off",
                          ANPM_AUTO_SLEEP="off", XDG_STATE_HOME=tmp)
        store = admission_store()
        assert not measure_resident(store)
        def request():
            observed = ask_moc(PROMPT, grounded=True, save=False, conversation=InventoryConversation())
            assert observed["variant"] == "event_scope" and observed["answer"] == "Mila"
            assert not observed.get("native")
            assert observed["bindings"]["native_backend"] == "cpp-event-v1"
            return measure_resident(store)
        first = request()
        root = tkinter.Tk()
        try:
            with patch("moc_memory_desktop.PackedIndex", side_effect=AssertionError("unexpected snapshot allocation")):
                app = Desktop(root, history=lambda: [])
                app.open_page("Memory")
                root.update()
                app.memory.measure_packed()
                assert app.memory.active_store is store
                shown = app.memory.packed_measurement
                assert shown["live_store"] == first
                footprint = app.memory.footprint["resident_bytes"]
                app.open_page("Inference")
                second = request()
        finally:
            root.destroy()
        assert second["requests"] == first["requests"]+1 and second["builds"] == first["builds"] == 1
        assert second["index_bytes"] == first["index_bytes"] == shown["native_requested_bytes"]
        binary = library_path().with_name("anpm-race")
        proc = subprocess.run([binary, dest, PROMPT, PROMPT], text=True, capture_output=True, check=True)
        answers = [json.loads(line) for line in proc.stdout.splitlines() if line]
        assert len(answers) == 2 and all("Mila" in str(record) for record in answers)
        deps = subprocess.run(["ldd", binary], capture_output=True, text=True, check=True).stdout
        assert "libpython" not in deps.lower()
        data = dict(source=str(source), after_first_request=first, after_second_request=second,
                    confirmed_backend="cpp-event-v1", before_first_request="no native handle",
                    frontend_refresh_allocated_second_index=False, pathway_python_bytes=footprint,
                    cli_process={"exe":str(binary), "answers":[r.get("answer") for r in answers],
                                 "stats":proc.stderr.strip(),"linked_libpython":False},
                    date_local=subprocess.check_output(["date","--iso-8601=seconds"],text=True).strip())
        output.write_text(json.dumps(data,indent=2)+"\n")
        print(json.dumps(data,indent=2))
if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("store",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    trace(args.store, args.output)
