"""Requalify one ordinary source on an isolated snapshot with known teacher receipts."""

from hashlib import sha256
import json
import os
import shutil
import socket
import time
from source import D, S, PROMPT
from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom
from moc_event_scope import key, select_key, unpack
from moc_event_teacher import lesson_folder
from moc_router_cycle import _save, _read, _teach, FOLDER


def digest_program(program):
    encoded = json.dumps(
        program, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return sha256(encoded.encode()).hexdigest()


def rebuild(evidence_source, target_name, offline=False):
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    if offline:
        assert {name for i, name in socket.if_nameindex()} == {"lo"}
    dst = S / target_name
    if not dst.exists():
        require_headroom()
        shutil.copytree(S / "train", dst)
    store = RamAdmissions(dst)
    assert store.lookup_execution(key()) is None
    root = lesson_folder(store, PROMPT)
    receipts = lesson_folder(RamAdmissions(S / evidence_source), PROMPT)
    for p in sorted(receipts.rglob("*.json")):
        if p.name == "qualification.json":
            continue
        target = root / p.relative_to(receipts)
        if target.exists():
            assert p.read_bytes() == target.read_bytes()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, target)

    feed = _read(D / "source.json")["request"]["router_feedback"]["id"]
    item = _read(dst / FOLDER / "done" / (feed + ".json"))
    label = item["probes"][0]["label"]
    start = time.monotonic()
    decision = _teach(dict(item, store=str(dst)), lambda *args: label)
    elapsed = time.monotonic() - start
    out = dict(
        source_review_id=item["id"],
        source_teacher_id=item["teacher_id"],
        source_prompt=item["prompt"],
        visible_teacher_answer=item["teacher_answer"],
        decision=decision,
        wall_ms=elapsed * 1000,
        directory=str(dst),
    )
    if decision["decision"] == "admitted":
        model = _read(root / "qualification.json")["model"]
        served = RamAdmissions(dst)
        assert unpack(served.lookup_execution(key())["program"]) == model
        assert served.lookup_execution(select_key())
        out.update(
            proof_sha256=sha256((root / "qualification.json").read_bytes()).hexdigest(),
            reader_sha256=digest_program(served.lookup_execution(key())["program"]),
            sizes={s: len(model[s]) for s in ["pred", "q", "scopes", "joins"]},
            excluded=_read(root / "qualification.json")["readings"][
                "compatible_with_other_result"
            ],
        )
    _save(D / (target_name + ".json"), out)
    print(json.dumps(out), flush=True)
