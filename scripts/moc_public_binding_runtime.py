"""Load the latest verified public-binding router checkpoint for a store (backed by C++20 libanpm_domains_core.so)."""
import ctypes as C
import os
from pathlib import Path

from moc_native_domains_core import lib, raise_core, take_json


def admitted_binding(store, prompt):
    if not isinstance(prompt, str):
        return None
    root = Path(getattr(store, "path", store)).expanduser().resolve()
    out = C.c_void_p()
    rc = lib().anpm_public_binding_admitted(os.fsencode(root), prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    return take_json(out) if rc == 1 else None
