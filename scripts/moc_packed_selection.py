"""Rank eligible physical ANPM layouts and locate qualification records (backed by C++20 libanpm_sleep.so)."""
import ctypes as C
from pathlib import Path

from moc_native_sleep import lib, raise_sleep, take_json, take_string, to_json_bytes


def qualified_slot(base, source, baseline_head, runtime_hash):
    out = C.c_void_p()
    rc = lib().anpm_packed_qualified_slot(
        str(base).encode("utf-8"),
        str(source).encode("utf-8"),
        to_json_bytes(baseline_head),
        str(runtime_hash).encode("utf-8"),
        C.byref(out),
    )
    if rc != 1:
        raise_sleep(rc, ValueError)
    return Path(take_string(out))


def ranked_challengers(rows, baseline_id, limit):
    out = C.c_void_p()
    rc = lib().anpm_packed_ranked_challengers(
        to_json_bytes(rows), str(baseline_id).encode("utf-8"), float(limit), C.byref(out)
    )
    if rc != 1:
        raise_sleep(rc, ValueError)
    return take_json(out)


def select_layout(rows, baseline_id, limit):
    out = C.c_void_p()
    rc = lib().anpm_packed_select_layout(
        to_json_bytes(rows), str(baseline_id).encode("utf-8"), float(limit), C.byref(out)
    )
    if rc != 1:
        raise_sleep(rc, ValueError)
    chosen = take_json(out)
    return next((row for row in rows if row.get("id") == chosen.get("id")), chosen)
