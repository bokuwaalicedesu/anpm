"""Coach with user text only in a separate folder. No answer key goes to Inkling."""

import os, json
from pathlib import Path
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_two_port_teacher import directory, propose, exercise
from moc_two_port_frames import parse, parts, inputs
from moc_connected_teacher import request_teacher, teacher_configuration
from moc_ram_guard import require_headroom

D = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed/ports"
store = RamAdmissions(CACHE)
assert str(os.getppid()) == os.environ.get("ANPM_RAM_SUPERVISOR_PID")
public = json.loads(next(D.parent.glob("follow-on/*/batch/row-187.json")).read_text())[
    "review"
]
texts = {"S187": public["prompt"]}
for name in ("after.json", "integers-targets.after.json"):
    for r in json.loads((D.parent / "independent" / name).read_text())["rows"]:
        c = r["case"]
        if r["status"] == "deferred" and c["id"] in [
            "M02",
            "M03",
            "M04",
            "M06",
            "M08",
            "F145",
        ]:
            texts[c["id"]] = c["prompt"]
for label, q in texts.items():
    folder = directory(store, q)
    folder.mkdir(parents=True, exist_ok=True)
    if label == "S187":
        item = public
    else:
        f = folder / "answer.json"
        if f.exists():
            n = json.loads(f.read_text())["native"]
        else:
            require_headroom()
            n = request_teacher([dict(role="user", content=q)], max_tokens=1900)
            _save(f, dict(prompt=q, native=n))
        item = dict(
            prompt=q,
            teacher_answer=n["answer"],
            teacher_finish=n["finish_reason"],
            teacher_id=n["id"],
            teacher_adapter="native",
            teacher_identity=teacher_configuration(),
            proposed_domain="integer_expression",
        )
    _save(folder / "input.json", item)
    p = parse(q)
    if not p:
        print("unbound", label)
        continue
    uid, a = propose(folder, q, p[2])
    print(label, q, a, item["teacher_answer"][-100:], flush=True)
    if a["task"] == "OTHER":
        continue
    try:
        ports, values = inputs(p, a["task"], int(a["first"]) != parts(p[1][0])[0])
        print(exercise(folder, a["task"], q, ports), flush=True)
    except ValueError as e:
        print(e, flush=True)
