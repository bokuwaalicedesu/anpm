"""Durable teacher-validated calendar procedures and their independent admission checks."""
import datetime as dt
import hashlib
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import threading

from moc_ram import RamAdmissions
from moc_core import TYPES, _apply, _display
from path_native_client import STATE


POLICY = "calendar-teacher-v1"
COUNTERFACTUALS = (
    ("2028-02-28T15:30:00+00:00", "Asia/Tokyo", "2028-02-29"),
    ("2026-12-31T15:30:00+00:00", "America/Los_Angeles", "2027-01-01"),
)


def contract(bank, bindings):
    return {
        "policy": POLICY, "bank": bank, "domain": "calendar",
        "reference": bindings["reference"], "offset_days": bindings["offset_days"],
        "format": bindings["format"],
        "arguments": ["iso_date"] if bindings["reference"] == "explicit" else ["utc_instant", "iana_zone"],
    }


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


class Admissions:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("ANPM_MOC_ADMISSIONS", STATE / "calendar-admissions.sqlite3"))

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def _ensure_table(db):
        db.execute("""CREATE TABLE IF NOT EXISTS procedures (
            contract TEXT PRIMARY KEY,
            program TEXT NOT NULL,
            provenance TEXT NOT NULL
        ) WITHOUT ROWID""")

    def lookup(self, context):
        with closing(self._open()) as db, db:
            self._ensure_table(db)
            row = db.execute("SELECT program, provenance FROM procedures WHERE contract = ?",
                             (canonical(context),)).fetchone()
        if row is None:
            return None
        return {"program": json.loads(row[0]), "provenance": json.loads(row[1])}

    def admit(self, context, program, evidence):
        # Competing first requests can each consult the teacher. One commits the first
        # validated procedure and provenance; readers see only committed records.
        key = canonical(context)
        with closing(self._open()) as db, db:
            self._ensure_table(db)
            db.execute("INSERT OR IGNORE INTO procedures VALUES (?, ?, ?)",
                       (key, canonical(program), canonical(evidence)))
            saved, provenance = db.execute(
                "SELECT program, provenance FROM procedures WHERE contract = ?", (key,)).fetchone()
            if json.loads(saved) != program:
                raise ValueError("A conflicting procedure already occupies this calendar contract.")
        return json.loads(provenance)


_stores = {}
_stores_lock = threading.Lock()


def admission_store(path=None):
    """One active RAM index per process and configuration; explicit SQLite studies stay isolated."""
    if isinstance(path, (RamAdmissions, Admissions)):
        return path
    legacy_override = os.environ.get("ANPM_MOC_ADMISSIONS")
    if path is not None or legacy_override:
        return Admissions(path or legacy_override)
    location = Path(os.environ.get("ANPM_CHECKPOINT_DIR", STATE / "pathways")).expanduser().resolve()
    budget = int(os.environ.get("ANPM_RAM_BUDGET_BYTES", 64 * 1024 * 1024))
    policy = os.environ.get("ANPM_SYNC_POLICY", "always")
    batch = int(os.environ.get("ANPM_SYNC_BATCH", 16))
    key = (os.getpid(), location, budget, policy, batch)
    with _stores_lock:
        if key not in _stores:
            store = RamAdmissions(location, budget_bytes=budget, sync_policy=policy, batch_size=batch)
            legacy = STATE / "calendar-admissions.sqlite3"
            if location == (STATE / "pathways").resolve() and legacy.is_file():
                from moc_memory import live_records
                for row in live_records(legacy):
                    store.admit(row.contract, row.program, row.provenance)
                store.flush()
            _stores[key] = store
        return _stores[key]


def execute(program, bindings, instant, observe=None):
    value = instant
    for op in program:
        if observe:
            if op == "local_date":
                prior = {"instant": instant.isoformat(), "zone": bindings["zone"]}
            elif op == "explicit_date":
                prior = bindings["literal_date"]
            elif op == "shift_days":
                prior = {"date": _display(value), "offset_days": bindings["offset_days"]}
            else:
                prior = _display(value)
        value = _apply(op, value, bindings)
        if observe:
            observe(op, {"primitive": op, "source": "supplied calendar primitive",
                         "input_type": TYPES[op][0], "input_value": prior,
                         "output_type": TYPES[op][1], "output_value": _display(value)})
    return value


def oracle(instant, bindings):
    """GNU date supplies an oracle independent of Python's datetime and zoneinfo."""
    def gnu_date(spec, fmt, zone):
        return subprocess.check_output(["date", "--date", spec, fmt], text=True,
            env={**os.environ, "LC_ALL": "C", "TZ": zone}, timeout=3).strip()

    if bindings["reference"] == "explicit":
        spec = bindings["literal_date"]
    else:
        day = gnu_date(instant.isoformat(), "+%F", bindings["zone"])
        spec = f"{day} {bindings['offset_days']:+d} day"
    fmt = "+%A, %F" if bindings["format"] == "weekday_iso" else "+%F"
    return gnu_date(spec, fmt, "UTC")


def validate(program, bindings, instant, teacher, observe):
    if teacher.get("route") != "inkling" or teacher["prompt_rows"] <= 0:
        raise ValueError("Expected a native Inkling inference with evaluated prompt positions.")
    expected = oracle(instant, bindings)
    if teacher["answer"].strip() != expected:
        raise ValueError("The completed Inkling answer differs from the calendar oracle or the requested format.")
    if execute(program, bindings, instant, observe) != expected:
        raise ValueError("The candidate procedure differs from the oracle for this request.")
    checks = []
    for stamp, zone, literal in COUNTERFACTUALS:
        clock = dt.datetime.fromisoformat(stamp)
        args = {**bindings, "zone": zone}
        if args["reference"] == "explicit":
            args["literal_date"] = literal
        if execute(program, args, clock) != oracle(clock, args):
            raise ValueError("The candidate procedure failed a changed date or timezone.")
        checks.append({"instant": stamp, "zone": zone, "literal_date": args["literal_date"]})
    return {"teacher_request_id": teacher["id"], "teacher_finish": "eos",
            "validated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "teacher_answer_sha256": hashlib.sha256(teacher["answer"].encode()).hexdigest(),
            "oracle": "GNU date, C locale", "request_check": "passed", "changed_inputs": checks}
