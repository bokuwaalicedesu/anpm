"""Exercise fresh first-turn prompts offline against a disposable copy of a persistent ANPM."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a fresh results path.")
    if not args.store.is_dir() or socket.if_nameindex() != [(1,"lo")] or os.readlink("/proc/self/ns/net") == os.getenv("PARENT_NET"):
        parser.error("Run under unshare -Urn with a valid store.")
    calls = []
    def guard(event, params):
        if event == "socket.connect" and params[0].family in (socket.AF_INET,socket.AF_INET6):
            calls.append(str(params[1]))
            raise RuntimeError("Unexpected network access in offline probe.")
    sys.addaudithook(guard)
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    from inkling import save_report
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED, ask_moc
    from moc_conversation import InventoryConversation
    panel = args.panel.read_bytes()
    TEACHER_BLOCKED.set(True)
    with TemporaryDirectory(prefix="anpm-phase3-offline-") as temp:
        copy = shutil.copytree(args.store,Path(temp)/"pathways")
        os.environ["ANPM_CHECKPOINT_DIR"] = str(copy)
        store = ram_admission_store(copy)
        rows = []
        for case in json.loads(panel):
            tic = perf_counter()
            r = ask_moc(case["prompt"],grounded=True,admissions_path=store,
                        conversation=InventoryConversation(),save=False)
            elapsed = (perf_counter()-tic)*1000
            reasons = [str(s.get("details",{}).get("error","")) for s in r.get("stages",[])]
            if r["route"] == "moc" and not r.get("foreground_teacher_calls"):
                status = "local"
            elif any("teacher is disabled" in x.lower() for x in reasons):
                status = "deferred"
            else:
                status = "error"
            rows.append(dict(case=case,status=status,route=r["route"],answer=r.get("answer"),
                             reason=r.get("reason"),ms=elapsed,variant=r.get("variant"),stages=r["stages"],
                             prompt_rows=r.get("prompt_rows"),decode_rows=r.get("decode_rows")))
    save_report(args.out,dict(panel_sha256=sha256(panel).hexdigest(),store=str(args.store.resolve()),rows=rows,
                              socket_attempts=calls,network_namespace=os.readlink("/proc/self/ns/net")))
    if calls or any(row["status"]=="error" for row in rows):
        raise SystemExit("Review unexpected offline routes in the saved report.")

if __name__ == "__main__":
    main()
