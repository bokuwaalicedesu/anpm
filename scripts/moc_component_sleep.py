"""Select a physical layout for the pure integer components (backed by C++20 libanpm_sleep.so)."""
import ctypes as C
import json
import os
from pathlib import Path

from moc_goods_apps import context, identifier
from moc_goods_sharing import verify_program
from moc_native_sleep import (
    ANPM_SLEEP_ERR_FOREGROUND,
    ANPM_SLEEP_ERR_STALE,
    SLEEP_CHECK_FN,
    lib,
    raise_sleep,
    take_json,
    take_string,
    to_json_bytes,
)

BRIEFS = (
    "Build a Python CLI for paper sales with a fictional 5% add-on tax. The user enters a unit price in cents and a quantity. Print tax then total. Round tax once on the line to the nearest cent, half up.",
    "Build a Python CLI for ribbon sales with a fictional 8.25% add-on tax. The user enters a unit price in cents and a quantity. Print tax then total. Round tax once on the line to the nearest cent, half up.",
)
P95_RATIO = 1.05
ROUNDS = 320


def _make_check_cb(check):
    if check is None:
        return SLEEP_CHECK_FN(0), []
    captured = []

    @SLEEP_CHECK_FN
    def cb(_ctx):
        try:
            check()
            return 0
        except Exception as exc:
            captured.append(exc)
            return ANPM_SLEEP_ERR_FOREGROUND

    return cb, captured


def _recover_intent(file, store_path):
    if file is None:
        return None
    out = C.c_void_p()
    rc = lib().anpm_component_recover_intent(os.fsencode(Path(file)), os.fsencode(Path(store_path)), C.byref(out))
    if rc == 0:
        return None
    if rc != 1:
        raise_sleep(rc, ValueError)
    return take_json(out)


def _commit(store, key, prior, candidate, records, check, *, expected_head=None, prepare=None):
    from moc_sleep_generation import StaleGeneration

    if (
        candidate._replace(program=prior.program) != prior
        or len(candidate.program) >= len(prior.program)
        or not verify_program(json.loads(prior.contract), json.loads(prior.program), json.loads(candidate.program))
    ):
        raise ValueError("A component rewrite must preserve its contract, evidence and ordered outputs.")

    key_hex = key.hex() if isinstance(key, (bytes, bytearray)) else str(key)
    kind = next((k for k in ("math", "economics") if identifier(k) == key_hex), None)
    if kind is None:
        raise ValueError("Unexpected component key")

    from moc_ram import Packed

    store_dir = Path(getattr(store, "path", store))
    for k, expected in records.items():
        cur_file = store_dir / (identifier(k) + ".apm")
        if not cur_file.is_file() or Packed.read(cur_file, bytes.fromhex(identifier(k))) != expected:
            raise StaleGeneration("A component changed during qualification.")

    cb, captured = _make_check_cb(check)
    out = C.c_void_p()
    rc = lib().anpm_component_commit(
        os.fsencode(Path(getattr(store, "path", store))),
        kind.encode("utf-8"),
        to_json_bytes(json.loads(candidate.program)),
        to_json_bytes(expected_head) if expected_head is not None else None,
        None,
        cb,
        None,
        C.byref(out),
    )
    if captured:
        raise captured[0]
    if rc == ANPM_SLEEP_ERR_STALE:
        raise_sleep(rc, StaleGeneration)
    if rc != 1:
        raise_sleep(rc, ValueError)
    backup = take_string(out)
    if prepare is not None:
        prepare(Path(backup))
    return backup


def consolidate(store_path, check=lambda: None, *, expected_head=None, journal=None):
    from moc_sleep_generation import StaleGeneration

    cb, captured = _make_check_cb(check)
    out = C.c_void_p()
    rc = lib().anpm_component_consolidate(
        os.fsencode(Path(store_path)),
        to_json_bytes(expected_head) if expected_head is not None else None,
        os.fsencode(Path(journal)) if journal is not None else None,
        cb,
        None,
        C.byref(out),
    )
    if captured:
        raise captured[0]
    if rc == 0:
        return None
    if rc == ANPM_SLEEP_ERR_STALE:
        raise_sleep(rc, StaleGeneration)
    if rc != 1:
        raise_sleep(rc, ValueError)
    return take_json(out)
