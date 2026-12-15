"""Trace a real desktop reader request and the allocation lifetime of a real Memory refresh."""
from collections import Counter
from contextlib import ExitStack
import ctypes
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def trace(personal, output):
    assert socket.if_nameindex() == [(1, "lo")]
    with TemporaryDirectory() as tmp:
        clone = shutil.copytree(personal, Path(tmp) / "pathways")
        os.environ.update(ANPM_CHECKPOINT_DIR=str(clone), ANPM_ROUTER_TEACHING="off",
                          ANPM_AUTO_SLEEP="off", XDG_STATE_HOME=tmp)
        from moc_admission import admission_store
        from moc_client import ask_moc, TEACHER_BLOCKED
        from moc_conversation import InventoryConversation
        from moc_learning_events import GENERATION_DIRECTORY
        from moc_packed_index import library_path, _load

        TEACHER_BLOCKED.set(True)
        store = admission_store()
        counters = Counter()
        lifecycle = []
        live = set()
        stage = "headless application request"

        def profile(frame, event, arg):
            if event != "call":
                return
            name = frame.f_globals.get("__name__", "")
            func = frame.f_code.co_name
            seen = {
                "moc_ram": ("lookup_execution", "lookup_execution_id"),
                "moc_event_scope": ("infer", "evaluate"),
                "moc_event_updates": ("try_extensions",),
                "moc_sleep_dispatch": ("lookup_execution", "lookup_execution_id"),
                "moc_packed_index": ("__init__", "_execution", "measure", "__del__"),
                "moc_native_arena": ("evaluate", "execute"),
            }
            if func in seen.get(name, ()):
                counters[(stage, name+"."+func)] += 1

        def record_api(api, method):
            def wrapper(*args):
                ptr = args[0] if method != "create" else None
                ret = api(*args)
                entry = dict(stage=stage, function=method)
                if method == "create":
                    assert ret == 0
                    ptr = ctypes.cast(args[-1], ctypes.POINTER(ctypes.c_void_p))[0]
                    maps = [line for line in Path("/proc/self/maps").read_text().splitlines()
                            if int(line.split("-")[0],16) <= ptr < int(line.split()[0].split("-")[1],16)]
                    assert len(maps) == 1 and ptr not in live
                    live.add(ptr)
                    entry["user_memory_mapping"] = maps[0].split()[1]
                elif method == "destroy":
                    assert ptr in live
                    live.remove(ptr)
                elif method == "measure":
                    assert ptr in live
                    entry.update(records=ret.records, payload_bytes=ret.payload_bytes,
                                 allocation_bytes=ret.native_requested_bytes)
                lifecycle.append(entry)
                return ret
            return wrapper

        def request():
            obs = ask_moc("Which runner won the race? Mila came in first and Otis came in second.",
                          grounded=True, save=False, conversation=InventoryConversation())
            assert obs["route"] == "moc" and obs["answer"] == "Mila" and not obs.get("native")
            return {"variant": obs["variant"], "answer": obs["answer"],
                    "used_extensions": obs["bindings"].get("used_language_extensions"),
                    "teacher_positions": 0}

        # Wrap the genuine C ABI. Loading its shared library installs probes; it does not
        # create a PackedIndex. The same underlying allocation and destructor still run.
        lib = _load(library_path())
        with ExitStack() as stack:
            for method in ("create", "destroy", "measure", "find"):
                symbol = "anpm_index_"+method
                stack.enter_context(patch.object(lib, symbol, record_api(getattr(lib,symbol),method)))
            sys.setprofile(profile)
            try:
                before = request()
                assert not lifecycle
                stage = "desktop startup and Memory refresh"
                import tkinter as tk
                from path_desktop import Desktop
                root = tk.Tk()
                try:
                    app = Desktop(root, history=lambda: [])
                    app.open_page("Memory")
                    root.update()
                    assert app.memory.active_store is store
                    footprint = app.memory.footprint["resident_bytes"]
                    native = app.memory.packed_measurement["native_requested_bytes"]
                    assert not live and lifecycle
                    assert [e["function"] for e in lifecycle] == ["create","measure","destroy"]
                    stage = "unchanged Memory refresh"
                    app.memory.measure_packed()
                    assert len(lifecycle) == 3
                    stage = "request after closing Memory tab"
                    app.open_page("Inference")
                    after = request()
                    assert before == after and not live and len(lifecycle) == 3
                finally:
                    root.destroy()
            finally:
                sys.setprofile(None)
        data = dict(original_store=str(personal), store_type=type(store).__name__,
                    default_generation_mode=os.getenv("ANPM_SLEEP_GENERATIONS", "auto"),
                    checkpoint_records=len(list(clone.glob("*.apm"))),
                    active_generation_pointer=(clone/GENERATION_DIRECTORY/"head.json").is_file(),
                    same_python_store_for_memory_and_request=True, request=before, repeated_request=after,
                    foreground_and_refresh={s:{n:v for (q,n),v in counters.items() if q==s}
                                            for s in sorted({s for s,_ in counters})},
                    native_abi_events=lifecycle, after_refresh_live_packed_indexes=len(live),
                    reported_bytes={"packed_index":native, "pathway_ram":footprint})
        output.write_text(json.dumps(data, indent=2)+"\n")
        return data


if __name__ == "__main__":
    original = Path(sys.argv[1]).expanduser()
    print(json.dumps(trace(original, Path(sys.argv[2])), indent=2))
