"""Durable teacher-validated calendar procedures and native-backed store selection."""
import ctypes as C
import datetime as dt
import hashlib
import json
import os
import subprocess
from pathlib import Path
import threading

from moc_learning_events import resume_after_startup
from moc_native_domains_core import lib as _core_lib, raise_core, take_json as _core_take_json, take_string as _core_take_string, to_json_bytes as _core_json
from moc_native_store import lib, raise_native, take_json, to_json_bytes
from moc_ram import RamAdmissions
from moc_sessions import recover_previous_sessions
from path_native_client import STATE


POLICY = "calendar-teacher-v1"
COUNTERFACTUALS = (
    ("2028-02-28T15:30:00+00:00", "Asia/Tokyo", "2028-02-29"),
    ("2026-12-31T15:30:00+00:00", "America/Los_Angeles", "2027-01-01"),
)


def contract(bank, bindings):
    out = C.c_void_p()
    if _core_lib().anpm_calendar_contract(str(bank).encode("utf-8"), _core_json(bindings), C.byref(out)) != 1:
        raise_core(ValueError)
    return _core_take_json(out)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


class Admissions:
    """Legacy SQLite admission store backed directly by C++ libanpm_store.so (libsqlite3)."""

    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("ANPM_MOC_ADMISSIONS", STATE / "calendar-admissions.sqlite3"))

    def lookup(self, context):
        out = C.c_void_p()
        rc = lib().anpm_sqlite_lookup(os.fsencode(self.path), to_json_bytes(context), C.byref(out))
        if rc < 0:
            raise_native()
        return take_json(out) if rc == 1 else None

    lookup_execution = lookup

    def admit(self, context, program, evidence):
        out = C.c_void_p()
        rc = lib().anpm_sqlite_admit(
            os.fsencode(self.path), to_json_bytes(context),
            to_json_bytes(program), to_json_bytes(evidence), C.byref(out)
        )
        if rc < 0:
            raise_native()
        return take_json(out)


_stores = {}
_stores_lock = threading.Lock()


def admission_store(path=None, *, native_owner=False):
    """One active RAM index per process and configuration; explicit SQLite studies stay isolated."""
    if isinstance(path, (RamAdmissions, Admissions)):
        return path
    if path is not None and str(path) and Path(path).expanduser().is_dir():
        return ram_admission_store(path, native_owner=native_owner)
    legacy_override = os.environ.get("ANPM_MOC_ADMISSIONS")
    if path is not None or legacy_override:
        return Admissions(path or legacy_override)
    return ram_admission_store(native_owner=native_owner)


def ram_admission_store(directory=None, *, native_owner=False):
    """Use the configured RAM and checkpoint policies in the selected directory."""
    if directory is None:
        directory = os.environ.get("ANPM_CHECKPOINT_DIR", STATE / "pathways")
    location = Path(directory).expanduser().resolve()
    budget = int(os.environ.get("ANPM_RAM_BUDGET_BYTES", 64 * 1024 * 1024))
    policy = os.environ.get("ANPM_SYNC_POLICY", "always")
    batch = int(os.environ.get("ANPM_SYNC_BATCH", 16))
    rules = json.loads(os.environ.get("ANPM_SYNC_RULES", "{}"))
    if not isinstance(rules, dict) or set(rules) - {"roots", "operations"}:
        raise ValueError("ANPM_SYNC_RULES must contain roots and/or operations")
    key = (os.getpid(), location, budget, policy, batch, canonical(rules))
    with _stores_lock:
        if key not in _stores:
            store = RamAdmissions(location, budget_bytes=budget, sync_policy=policy, batch_size=batch,
                                  root_policies=rules.get("roots"), operation_policies=rules.get("operations"))
            if not native_owner:
                resume_after_startup(store.path)
            legacy = STATE / "calendar-admissions.sqlite3"
            if location == (STATE / "pathways").resolve() and legacy.is_file():
                imported = C.c_int(0)
                if lib().anpm_store_import_sqlite(store._handle, os.fsencode(legacy), C.byref(imported)) < 0:
                    raise_native()
            recover_previous_sessions(store)
            _stores[key] = store
            if (store.path / "dendrite-training").is_dir():
                from moc_dendrite_handoff import resume
                resume(store)
        return _stores[key]


def execute(program, bindings, instant, observe=None):
    ref_iso = instant.isoformat() if isinstance(instant, dt.datetime) else str(instant)
    ans_out = C.c_void_p()
    trace_out = C.c_void_p()
    rc = _core_lib().anpm_calendar_execute(
        _core_json(list(program)),
        _core_json(bindings),
        ref_iso.encode("utf-8"),
        C.byref(ans_out),
        C.byref(trace_out) if observe else None,
    )
    if rc != 1:
        raise_core(ValueError)
    answer = _core_take_string(ans_out)
    if observe and trace_out.value:
        for step in _core_take_json(trace_out):
            observe(step["op"], step["details"])
    return answer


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


_ORIG_EXECUTE = execute


def validate(program, bindings, instant, teacher, observe):
    ref_iso = instant.isoformat() if isinstance(instant, dt.datetime) else str(instant)
    out = C.c_void_p()
    rc = _core_lib().anpm_calendar_validate(
        _core_json(list(program)),
        _core_json(bindings),
        ref_iso.encode("utf-8"),
        _core_json(teacher),
        C.byref(out),
    )
    if rc != 1:
        raise_core(ValueError)
    evidence = _core_take_json(out)
    if execute is not _ORIG_EXECUTE:
        expected = oracle(instant, bindings)
        if execute(program, bindings, instant, observe) != expected:
            raise ValueError("The candidate procedure differs from the oracle for this request.")
        for stamp, zone, literal in COUNTERFACTUALS:
            clock = dt.datetime.fromisoformat(stamp)
            args = {**bindings, "zone": zone}
            if args["reference"] == "explicit":
                args["literal_date"] = literal
            if execute(program, args, clock) != oracle(clock, args):
                raise ValueError("The candidate procedure failed a changed date or timezone.")
    elif observe:
        execute(program, bindings, instant, observe)
    return evidence
