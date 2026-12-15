"""Whole-request costs for control, disconnected local and online fallback."""

import json, os, shutil, socket, sys, time
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from moc_ram import RamAdmissions
from moc_conversation import InventoryConversation
from moc_client import ask_moc, native_control, clock_value, TEACHER_BLOCKED
from moc_router_cycle import _save, _read

D = Path(__file__).resolve().parent
mode = sys.argv[1]
assert mode in ("bypass", "offline", "fallback")
assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
C = Path(sys.argv[2]).expanduser()
out = D / mode
out.mkdir(exist_ok=True)
os.environ.update(
    ANPM_AUTO_SLEEP="off", ANPM_ROUTER_TEACHING="off", ANPM_SLEEP_GENERATIONS="off"
)
cases = _read(D / "cases.json")
if mode == "offline":
    assert socket.if_nameindex() == [(1, "lo")]
    TEACHER_BLOCKED.set(True)
with TemporaryDirectory() as tmp:
    work = shutil.copytree(C, Path(tmp) / "pathways")
    os.environ["ANPM_CHECKPOINT_DIR"] = str(work)
    store = RamAdmissions(work)
    for label, prompt in cases.items():
        f = out / (label + ".json")
        if (
            f.exists()
            or mode == "fallback"
            and not (D / "offline" / (label + ".json")).exists()
        ):
            continue
        if (
            mode == "fallback"
            and _read(D / "offline" / (label + ".json"))["samples"][-1]["variant"]
            == "event_scope"
        ):
            continue
        samples = []
        for index in range(6 if mode == "offline" else 2):
            tic = time.perf_counter_ns()
            if mode == "bypass":
                run = native_control(prompt, clock_value(None), general_text=True)
            else:
                try:
                    run = ask_moc(
                        prompt,
                        admissions_path=store,
                        grounded=True,
                        save=False,
                        conversation=InventoryConversation(),
                    )
                except RuntimeError as exc:
                    if mode != "offline" or "teacher" not in str(exc).lower():
                        raise
                    run = dict(route="error", reason=str(exc))
            ms = (time.perf_counter_ns() - tic) / 1e6
            raw = run.get("native", {}) if mode != "bypass" else run
            raw = raw or {}
            p = raw.get("prompt_rows", 0)
            g = raw.get("decode_rows", 0)
            assert mode != "offline" or not (p or g)
            samples.append(
                dict(
                    index=index,
                    wall_ms=ms,
                    answer=run.get("answer"),
                    route=run.get("route"),
                    variant=run.get("variant"),
                    binding=run.get("bindings"),
                    reason=run.get("reason"),
                    id=raw.get("id"),
                    prompt=p,
                    decode=g,
                    cache=raw.get("engine_timings", {}).get("cache_n"),
                )
            )
        _save(
            f,
            dict(
                prompt=prompt,
                samples=samples,
                median_ms=median(s["wall_ms"] for s in samples[1:]),
            ),
        )
        print(label, round(_read(f)["median_ms"], 3), samples[-1]["answer"], flush=True)
