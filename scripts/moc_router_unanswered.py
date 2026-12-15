"""Durable diagnostics for attempted user fallbacks with no complete teacher evidence (C++20)."""
import ctypes as C
import json
import os
from pathlib import Path

from moc_native_transport import lib, raise_native, take_json, take_string, to_json_bytes


def completion_issue(native):
    """Return None only for a complete visible ordinary teacher receipt (C++)."""
    if not isinstance(native, dict) or not native:
        return "The ordinary teacher returned no usable receipt."
    try:
        raw = json.dumps(native, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return "The ordinary teacher returned no usable receipt."
    out = C.c_void_p()
    rc = lib().anpm_unanswered_completion_issue(raw, C.byref(out))
    if rc < 0:
        raise_native(ValueError)
    if rc == 0:
        return None
    return take_string(out)


def enqueue_unanswered(store, *, prompt, request_id, reason, kind="request", image_present=False):
    """Record once per original request/kind via C++20 libanpm_transport.so."""
    root = Path(getattr(store, "path", store)).expanduser().resolve()
    req = {
        "prompt": prompt,
        "request_id": request_id,
        "reason": reason,
        "kind": kind,
        "image_present": bool(image_present),
    }
    out = C.c_void_p()
    if lib().anpm_unanswered_enqueue(os.fsencode(root), to_json_bytes(req), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)
