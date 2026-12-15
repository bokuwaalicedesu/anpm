"""Order a sleep scan using recent records, observed connections and older roots (backed by C++20 libanpm_sleep.so)."""
import ctypes as C
import os
from pathlib import Path

from moc_native_sleep import ANPM_SLEEP_ERR_FOREGROUND, SLEEP_CHECK_FN, lib, raise_sleep, take_json, to_json_bytes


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


def trace_uses(path, check=lambda: None, limit=1024):
    if type(limit) is not int or limit < 0:
        raise ValueError("Receipt limit must be a nonnegative integer")
    cb, captured = _make_check_cb(check)
    out = C.c_void_p()
    rc = lib().anpm_sleep_trace_uses(os.fsencode(Path(path)), int(limit), cb, None, C.byref(out))
    if captured:
        raise captured[0]
    if rc != 1:
        raise_sleep(rc, ValueError)
    return take_json(out)


def plan_scan(roots, path, heat):
    roots_json = [
        {
            "key_hex": r.key.hex() if isinstance(r.key, (bytes, bytearray)) else str(r.key),
            "changed_ns": r.changed,
            "contract": r.contract,
        }
        for r in roots
    ]
    out = C.c_void_p()
    rc = lib().anpm_sleep_plan_scan(
        os.fsencode(Path(path)),
        to_json_bytes(roots_json),
        to_json_bytes(heat),
        SLEEP_CHECK_FN(0),
        None,
        C.byref(out),
    )
    if rc != 1:
        raise_sleep(rc, ValueError)
    return take_json(out)
