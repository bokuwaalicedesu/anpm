"""Post-exam. Read only the user prompt of each eligible miss."""

import os, json
from pathlib import Path
from moc_ram import RamAdmissions
from moc_router_cycle import _save
from moc_two_port_teacher import directory, propose, exercise
from moc_two_port_frames import parse, parts, inputs
from moc_connected_teacher import request_teacher, teacher_configuration
from moc_ram_guard import require_headroom
import moc_fixed_price as fixed

D = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache/anpm/study/2026-12-14-phase3-resumed/relative"
store = RamAdmissions(CACHE)
assert str(os.getppid()) == os.environ.get("ANPM_RAM_SUPERVISOR_PID")
texts = {
    c["id"]: c["prompt"]
    for c in json.loads((D.parent / "panel.json").read_text())
    if c["id"].startswith("L")
}
texts["F187"] = next(
    c["prompt"]
    for c in json.loads((D.parents[1] / "follow-on/186-193/fresh.json").read_bytes())
    if c["ordinal"] == 187
)
for label, q in texts.items():
    folder = directory(store, q)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "answer.json"
    if f.exists():
        n = json.loads(f.read_text())["native"]
    else:
        require_headroom()
        n = request_teacher([dict(role="user", content=q)], max_tokens=1800)
        _save(f, dict(prompt=q, native=n))
    item = dict(
        prompt=q,
        teacher_answer=n["answer"],
        teacher_finish=n["finish_reason"],
        teacher_id=n["id"],
        teacher_adapter="native",
        teacher_identity=teacher_configuration(),
        proposed_domain="basic_math",
    )
    _save(folder / "input.json", item)
    p = parse(q)
    uid, a = propose(folder, q, True)
    print(label, q, a, item["teacher_answer"], flush=True)
    if not p:
        qid, quote = fixed.propose(folder, q)
        print(qid, quote, flush=True)
        try:
            print(
                fixed.exercise(folder, q, quote["word"], int(quote["value"])),
                flush=True,
            )
        except ValueError as e:
            print(e, flush=True)
    elif a["task"] == "BOTH":
        try:
            ports, values = inputs(p, a["task"], int(a["first"]) != parts(p[1][0])[0])
            print(exercise(folder, a["task"], q, ports), flush=True)
        except ValueError as e:
            print(e, flush=True)
