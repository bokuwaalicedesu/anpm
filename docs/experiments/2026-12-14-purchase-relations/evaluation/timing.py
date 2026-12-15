"""Time the first purchase solved with verified input roles in each evaluation group."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from grade import HERE, money, score

sys.path.insert(0, str(HERE.parents[3] / "scripts"))
from inkling import save_report


def select(cohort, arm):
    previous = {v["id"]: v["confirmed"] for v in score(cohort, "before")}
    accepted = [v for v in score(cohort, arm) if v["confirmed"]]
    # With no new result, retain an existing hit only as an identified control.
    preferred = next((v for v in accepted if not previous[v["id"]]), None)
    measured = preferred or (accepted[0] if accepted else None)
    if measured is None:
        raise RuntimeError("No verified local price in this group.")
    cases = json.loads((HERE / cohort / "panel.json").read_bytes())
    case = next(c for c in cases if c["id"] == measured["id"])
    return dict(case=case, target_cents=measured["target_cents"], newly_solved=bool(preferred))


def local(path, evidence, snapshot):
    assert socket.if_nameindex() == [(1, "lo")]
    assert os.readlink("/proc/self/ns/net") != os.environ["PARENT_NET"]
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected", ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off")
    from moc_client import TEACHER_BLOCKED, ask_moc
    from moc_conversation import InventoryConversation
    from moc_ram import RamAdmissions
    TEACHER_BLOCKED.set(True)
    contacts = []

    def guard(event, args):
        if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
            contacts.append(str(args[1]))
            raise RuntimeError("Unexpected network call during offline timing")

    sys.addaudithook(guard)
    rows = []
    with TemporaryDirectory() as tmp:
        copy = Path(tmp) / "pathways"
        shutil.copytree(snapshot, copy)
        os.environ["ANPM_CHECKPOINT_DIR"] = str(copy)
        opened = RamAdmissions(copy)
        for i in range(6):
            start = perf_counter()
            answer = ask_moc(evidence["case"]["prompt"], grounded=True, admissions_path=opened,
                             conversation=InventoryConversation(), save=False)
            measured = (perf_counter() - start) * 1000
            assert answer["route"] == "moc" and answer["prompt_rows"] == answer["decode_rows"] == 0
            assert money(answer["answer"]) == evidence["target_cents"]
            rows.append(dict(label="warm-up" if i == 0 else f"repeat {i}", wall_ms=measured,
                             answer=answer["answer"], prompt_rows=0, decode_rows=0))
    assert not contacts
    save_report(path, dict(**evidence, rows=rows, socket_attempts=contacts,
                           median_ms=median(v["wall_ms"] for v in rows[1:])))
    return rows


def native(path, evidence):
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    from moc_client import clock_value, native_control
    rows = json.loads(path.read_bytes())["rows"] if path.exists() else []
    for i in range(len(rows), 2):
        start = perf_counter()
        answer = native_control(evidence["case"]["prompt"], clock_value(None), general_text=True)
        measured = (perf_counter() - start) * 1000
        rows.append(dict(label="warm-up" if i == 0 else "measured bypass", wall_ms=measured, run=answer))
        save_report(path, dict(**evidence, rows=rows))
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arm")
    p.add_argument("route", choices=("offline", "inkling"))
    p.add_argument("cohort", choices=("reserve", "unseen"))
    args = p.parse_args()
    selected = select(args.cohort, args.arm)
    folder = HERE.parent / "matched"
    folder.mkdir(exist_ok=True)
    destination = folder / f"{args.arm}-{args.cohort}-{args.route}.json"
    if args.route == "offline":
        snapshot = json.loads((HERE / args.cohort / f"{args.arm}.json").read_bytes())["store"]
        results = local(destination, selected, snapshot)
    else:
        results = native(destination, selected)
    print(selected["case"]["id"], [(v["label"], round(v["wall_ms"], 3)) for v in results])
