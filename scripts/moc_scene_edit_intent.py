"""Recognize color-edit directives before normal text or new-scene generation (backed by C++20 libanpm_grounded.so)."""
import ctypes as C

from moc_native_grounded import lib, take_json


def is_edit_request(prompt):
    if not isinstance(prompt, str):
        return False
    out = C.c_void_p()
    rc = lib().anpm_scene_edit_intent(prompt.encode("utf-8"), C.byref(out))
    if out.value:
        take_json(out)
    return rc == 1
