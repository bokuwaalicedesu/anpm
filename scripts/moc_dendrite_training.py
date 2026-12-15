"""Post-qualification dendrite discovery (backed by C++20 libanpm_sleep.so & libanpm_grounded.so)."""
import ctypes as C
import os
from pathlib import Path
from time import perf_counter_ns

from moc_native_sleep import (
    ANPM_SLEEP_ERR_FOREGROUND,
    ANPM_SLEEP_ERR_LOW_MEMORY,
    SLEEP_CHECK_FN,
    lib as _sleep_lib,
    raise_sleep,
    take_json as _sleep_take_json,
)
from moc_ram_guard import LowMemoryError, require_headroom


def discover(store, lesson=None, changed_contract=None, check=require_headroom):
    """Scan verified roots on the learning side via C++20."""
    root = Path(getattr(store, "path", store)).expanduser().resolve()
    if lesson is None and changed_contract is None:
        captured = []
        if check is require_headroom:
            cb = SLEEP_CHECK_FN(0)
        else:
            @SLEEP_CHECK_FN
            def cb(_ctx):
                try:
                    check()
                    return 0
                except LowMemoryError as exc:
                    captured.append(exc)
                    return ANPM_SLEEP_ERR_LOW_MEMORY
                except Exception as exc:
                    captured.append(exc)
                    return ANPM_SLEEP_ERR_FOREGROUND

        out = C.c_void_p()
        rc = _sleep_lib().anpm_dendrite_discover(os.fsencode(root), cb, None, C.byref(out))
        if captured:
            raise captured[0]
        if rc != 1:
            raise_sleep(rc, ValueError)
        return _sleep_take_json(out)

    start = perf_counter_ns()
    check()
    out = C.c_void_p()
    rc = _sleep_lib().anpm_dendrite_discover_numeric(os.fsencode(root), SLEEP_CHECK_FN(0), None, C.byref(out))
    if rc != 1:
        raise_sleep(rc, ValueError)
    numerical = _sleep_take_json(out)
    check()
    from moc_grounded_dendrites import discover as grounded_discover

    grounded = grounded_discover(store, lesson, changed_contract, check=check)
    check()
    return dict(
        schema="anpm.dendrite-discovery.v1",
        numerical=numerical,
        grounded=grounded,
        elapsed_ms=(perf_counter_ns() - start) / 1e6,
    )
