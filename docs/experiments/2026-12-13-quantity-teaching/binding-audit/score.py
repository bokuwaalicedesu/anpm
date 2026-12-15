"""Grade deliberate role-binding controls against an isolated copy of a candidate store."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.update(ANPM_ROUTER_TEACHING="manual", ANPM_TOPIC_TEACHING="off", ANPM_AUTO_SLEEP="off",
                  ANPM_TEACHER_ADAPTER="disconnected")
from moc_admission import ram_admission_store
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation
from moc_part_quantity import bind


def main():
    if socket.if_nameindex() != [(1, "lo")]:
        raise RuntimeError("Run under unshare -Urn")
    candidates = json.loads((HERE/"controls.json").read_text())
    contacts = []

    def audit(event, args):
        if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
            contacts.append(str(args[1]))
            raise RuntimeError("Unexpected network access")

    sys.addaudithook(audit)
    with tempfile.TemporaryDirectory(prefix="anpm-quantity-binding-") as tmp:
        path = Path(tmp)/"pathways"
        shutil.copytree(Path(sys.argv[1]).expanduser(), path)
        store = ram_admission_store(path)
        token = TEACHER_BLOCKED.set(True)
        out = []
        try:
            for key, prompt, expected in candidates:
                frame = bind(prompt)
                receipt = ask_moc(prompt, admissions_path=store, grounded=True, conversation=InventoryConversation(),
                                  save=False)
                out.append(dict(case=key, expected=expected, bound=frame is not None,
                                source=frame.bindings() if frame else None, route=receipt["route"],
                                answer=receipt.get("answer"), reason=receipt.get("reason"),
                                variant=receipt.get("variant"), elapsed_ms=receipt.get("elapsed_ms")))
        finally:
            TEACHER_BLOCKED.reset(token)
    output = dict(cases=out, contacts=contacts, network=os.readlink("/proc/self/ns/net"),
                  controls_sha256=hashlib.sha256((HERE/"controls.json").read_bytes()).hexdigest(),
                  binder_sha256=hashlib.sha256((ROOT/"scripts/moc_part_quantity.py").read_bytes()).hexdigest())
    (HERE/"results-v2.json").write_text(json.dumps(output, indent=2)+"\n")
    print("Binding disagreements:", [r["case"] for r in out if r["bound"] != r["expected"]])
    print("Dispatch disagreements:", [r["case"] for r in out if (r["route"] == "moc") != r["expected"]])
    print("Teacher connections:", contacts)


if __name__ == "__main__":
    main()
