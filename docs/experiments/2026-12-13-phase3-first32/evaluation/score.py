"""Exercise each frozen prompt as an independent desktop request with the teacher unreachable."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SERVING = Path(os.getenv("ANPM_PHASE3_SERVING_SCRIPTS", str(ROOT / "scripts"))).resolve()
sys.path.insert(0, str(SERVING))
sys.path.insert(0, str(HERE.parent.parent / "2026-12-13-example-induction"))
from grade import isolation
from snapshot import dump


def verified(path, digest):
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != digest:
        raise ValueError(f"Checksum changed for {path}")
    return json.loads(payload)


def worker(args):
    from moc_admission import ram_admission_store
    from moc_client import TEACHER_BLOCKED, ask_moc
    from moc_conversation import InventoryConversation

    frozen = json.loads((HERE / "freeze.json").read_bytes())
    panel = verified(HERE / "panel.json", frozen["panel_sha256"])
    verified(HERE / "oracle.json", frozen["oracle_sha256"])
    if args.originals:
        batch = Path.home() / ".local/share/anpm/corpora/phase3-v1/batches/training-00001.json"
        training = verified(batch, frozen["train_batch_sha256"])["examples"]
        panel = [dict(id=f"T{i:02}", prompt=row["prompt"]) for i, row in enumerate(training, 1)]
    namespace = isolation()
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as endpoint:
        code = endpoint.connect_ex(("127.0.0.1",18871))
        if code == 0:
            raise RuntimeError("The local teaching API is reachable")
        namespace["teacher_connect_results"][18871] = os.strerror(code)
    interfaces = json.loads(subprocess.check_output(["ip","-json","link","show"]))
    namespace["interfaces"] = [i["ifname"] for i in interfaces]
    if namespace["interfaces"] != ["lo"]:
        raise RuntimeError("Non-loopback interface in the offline test")
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as endpoint:
        endpoint.settimeout(0.3)
        code = endpoint.connect_ex(("192.0.2.1",443))
        if code == 0:
            raise RuntimeError("Non-loopback destination reachable")
        namespace["external_test_net_connect"] = os.strerror(code)
    contacts = []
    def audit(event, arguments):
        if event == "socket.connect" and arguments[0].family in (socket.AF_INET, socket.AF_INET6):
            contacts.append(str(arguments[1]))
            raise RuntimeError("A disconnected request attempted an external connection")
    sys.addaudithook(audit)
    rows = []
    with TemporaryDirectory(prefix="anpm-phase3-eval-") as temp:
        copy = Path(temp) / "pathways"
        shutil.copytree(args.store, copy)
        store = ram_admission_store(copy)
        memory_on_open = store.measure()
        flag = TEACHER_BLOCKED.set(True)
        try:
            for case in panel:
                start = perf_counter_ns()
                receipt = ask_moc(case["prompt"], admissions_path=store, grounded=True, conversation=InventoryConversation(), save=False)
                latency = (perf_counter_ns() - start) / 1_000_000
                blocked = any("teacher is disabled" in str(s.get("details", {}).get("error","")).lower() for s in receipt["stages"])
                fallback = receipt["route"] == "error" and blocked
                served = receipt["route"] == "moc"
                outcome = "ANPM only" if served else "Offline deferral" if fallback else "Execution error"
                stages = [s for s in receipt["stages"] if s.get("status") in ("abstain", "miss", "withheld", "unavailable", "error")]
                rows.append(dict(id=case["id"], route=outcome, desktop_ms=latency, answer=receipt.get("answer"),
                    reason=receipt.get("reason"), decision_stages=stages, raw=receipt))
        finally:
            TEACHER_BLOCKED.reset(flag)
        memory_after_panel = store.measure()
    digests = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(SERVING.glob("*.py"))
               if p.stem in sys.modules and (p.stem.startswith("moc_") or p.stem.startswith("path_native"))}
    dump(args.output, dict(arm=args.arm, serving_scripts=str(SERVING), serving_modules=digests, snapshot=str(args.store.resolve()), namespace=namespace, attempted_connections=contacts,
                           source_sha256=frozen["train_batch_sha256" if args.originals else "panel_sha256"],
                           on_open=memory_on_open, after_requests=memory_after_panel, results=rows))
    print(args.arm,Counter(x["route"] for x in rows), "connection attempts", len(contacts))
    if contacts:
        raise RuntimeError("External connection attempts detected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm")
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--originals", action="store_true", help="Diagnostic seen-input comparison")
    args = parser.parse_args()
    if args.worker:
        worker(args)
    else:
        env = dict(os.environ, ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off", ANPM_TOPIC_TEACHING="off",
                   ANPM_EVALUATION_HOST_NET=os.readlink("/proc/self/ns/net"), ANPM_TEACHER_ADAPTER="disconnected")
        subprocess.run(["unshare", "-Urn", "--", sys.executable, "-B", __file__, *sys.argv[1:], "--worker"], check=True, env=env)
