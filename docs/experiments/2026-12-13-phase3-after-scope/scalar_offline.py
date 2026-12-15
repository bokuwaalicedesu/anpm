"""Grade T47 and the frozen scalar positives and boundary cases with Inkling disconnected."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"scripts"))
from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import ask_moc, TEACHER_BLOCKED
from moc_conversation import InventoryConversation

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--store", type=Path, default=Path.home()/".local/state/anpm/pathways")
    parser.add_argument("--factor", action="store_true", help="Use the separately frozen integer factoring panel.")
    args = parser.parse_args()
    if os.readlink("/proc/self/ns/net") == os.environ["PARENT_NET"]:
        raise RuntimeError("Run in a network namespace isolated from the teacher.")
    if args.factor:
        path = HERE/"factor/panel.json"
        expected_hash = json.loads((HERE/"factor/freeze.json").read_bytes())["sha256"]
        source = json.loads((HERE/"factor/revisit-61.json").read_bytes())["examples"][0]
        first = {"id":"T61", "prompt":source["prompt"], "expected":"15(3x + 2)"}
    else:
        path = HERE/"scalar-panel.json"
        expected_hash = json.loads((HERE/"freeze.json").read_bytes())["sha256"][path.name]
        source = json.loads((HERE.parent/"2026-12-13-quantity-teaching/continued/row-47.json").read_bytes())
        first = {"id":"T47","prompt":source["prompt"],"expected":"16"}
    if sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError("Frozen cases changed")
    panel = [first, *json.loads(path.read_bytes())]
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected", ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off")
    TEACHER_BLOCKED.set(True)
    contacts = []
    def audit(event, data):
        if event == "socket.connect" and data[0].family in (socket.AF_INET, socket.AF_INET6):
            contacts.append(str(data[1]))
            raise RuntimeError("Teacher socket attempted during offline grading")
    sys.addaudithook(audit)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        store = ram_admission_store(shutil.copytree(args.store, Path(tmp)/"pathways"))
        for case in panel:
            started = time.perf_counter()
            result = ask_moc(case["prompt"], grounded=True, save=False, admissions_path=store,
                             conversation=InventoryConversation())
            elapsed = 1000*(time.perf_counter()-started)
            answer = result.get("answer") or ""
            match = re.match(r"([0-9]+(?:\.[0-9]+)?)(?:[. ]|$)", answer)
            actual = Fraction(match[1]) if match else None
            local = result["route"] == "moc"
            blocked = any("teacher is disabled" in str(s.get("details",{}).get("error", "")).lower() for s in result["stages"])
            if case["expected"] is None:
                correct = False
            elif args.factor:
                correct = answer.replace(" ","") == case["expected"].replace(" ","")
            else:
                correct = actual == Fraction(case["expected"])
            status = ("correct" if correct else "wrong") if local else "deferred" if blocked else "error"
            rows.append({**case,"answer":answer,"status":status,"ms":elapsed,"route":result["route"],
                         "prompt_rows":result.get("prompt_rows"), "decode_rows":result.get("decode_rows"),
                         "contract":result.get("contract_id"),"reason":result.get("reason"), "stages":result["stages"]})
    save_report(args.output, {"rows":rows,"contacts":contacts})
    if contacts or any(r["status"]=="error" for r in rows):
        raise RuntimeError("Unexpected error during offline grading")
    print([(r["id"],r["status"]) for r in rows])
if __name__ == "__main__":
    main()
