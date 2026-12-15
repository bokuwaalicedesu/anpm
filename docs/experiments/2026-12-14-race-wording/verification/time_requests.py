"""Repeated whole-harness timings plus the four previously recorded foreground fallbacks."""

import argparse
import os
from pathlib import Path
import socket
from statistics import median
from time import perf_counter_ns
import shutil
from tempfile import TemporaryDirectory

from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions
from moc_router_cycle import _read, _save

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent


def measure(path, target):
    assert socket.if_nameindex() == [(1, "lo")]
    TEACHER_BLOCKED.set(True)
    os.environ.update(
        ANPM_AUTO_SLEEP="off", ANPM_ROUTER_TEACHING="off", ANPM_SLEEP_GENERATIONS="off"
    )
    out = {}
    with TemporaryDirectory() as tmp:
        clone = shutil.copytree(path, Path(tmp) / "store")
        os.environ["ANPM_CHECKPOINT_DIR"] = str(clone)
        store = RamAdmissions(clone)
        for case in _read(STUDY / "evaluation/target.json"):
            times = []
            for i in range(8):
                started = perf_counter_ns()
                try:
                    answer = ask_moc(
                        case["prompt"],
                        admissions_path=store,
                        grounded=True,
                        save=False,
                        conversation=InventoryConversation(),
                    )
                    route, value = answer["route"], answer.get("answer")
                    assert not answer.get("native") and not answer.get("decode_rows")
                    if route == "moc":
                        assert answer["bindings"]["native_backend"] == "cpp-event-v1"
                        decision = "anpm_only"
                    else:
                        assert (
                            route == "error"
                            and value is None
                            and answer.get("variant") == "teacher_first"
                        ), answer
                        decision = "offline_deferral"
                except RuntimeError as exc:
                    if "teacher" not in str(exc).lower():
                        raise
                    decision, value = "offline_deferral", None
                took_ms = (perf_counter_ns() - started) / 1000000
                if i == 0:
                    expected = decision, value
                else:
                    assert (decision, value) == expected
                    times.append(took_ms)
            out[case["id"]] = dict(
                prompt=case["prompt"],
                answer=value,
                route=decision,
                median_ms=median(times),
                samples_ms=times,
                teacher_positions=0,
            )
    _save(HERE / (target + "-times.json"), out)


def compare():
    before = _read(HERE / "before-times.json")
    after = _read(HERE / "after-times.json")
    paired = {}
    for id, entry in before.items():
        b, a = entry.copy(), after[id].copy()
        prompt = b.pop("prompt")
        assert a.pop("prompt") == prompt
        paired[id] = dict(prompt=prompt, before=b, after=a)
        path = STUDY / "training" / ("fallback-" + id + ".json")
        if path.exists():
            raw = _read(path)
            obs = raw["request"]
            native = obs["native"]
            paired[id]["foreground"] = dict(
                answer=obs["answer"],
                route="anpm_inkling_fallback",
                wall_ms=raw["wall_ms"],
                prompt_positions=native["prompt_rows"],
                decode_positions=native["decode_rows"],
            )
    _save(HERE / "route-times.json", paired)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["before", "after", "compare"])
    parser.add_argument("store", nargs="?", type=Path)
    args = parser.parse_args()
    if args.action == "compare":
        compare()
    else:
        measure(args.store, args.action)
