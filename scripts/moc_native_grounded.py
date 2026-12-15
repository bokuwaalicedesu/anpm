"""Central ctypes FFI loader for libanpm_grounded.so (grounded ops, vision, dendrites, oven, scene memory/bridge)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path


def grounded_library_path():
    if env := os.getenv("ANPM_GROUNDED_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_grounded.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_grounded.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p

    protos = {
        "anpm_grounded_last_error": (cp, []),
        "anpm_grounded_free": (None, [vp]),
        "anpm_grounded_bind": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_grounded_contract": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_grounded_compile": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_grounded_execute": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_grounded_validate": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_grounded_vision_parse": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_grounded_dendrites_discover": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_grounded_dendrites_resolve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_grounded_handle": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_museum_perceive": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_oven_compose": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_scene_edit_intent": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_scene_memory_lookup": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_scene_memory_admit": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_scene_bridge_handle": (C.c_int, [cp, cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(grounded_library_path()))


def last_error():
    raw = lib().anpm_grounded_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_grounded(default_exc=ValueError):
    raise default_exc(last_error() or "Native grounded error")


def take_string(ptr):
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_grounded_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def qualify_scene(store, action, **request):
    """Marshal an independent render observation to the C++ admission gate."""
    try:
        function = lib().anpm_scene_qualify
    except AttributeError as exc:
        raise RuntimeError("The native scene qualifier is unavailable. Rebuild anpm_grounded.") from exc
    function.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, C.POINTER(C.c_void_p)]
    function.restype = C.c_int
    result = C.c_void_p()
    code = function(store._handle, os.fsencode(store.path), to_json_bytes(dict(action=action, **request)),
                    C.byref(result))
    payload = take_json(result) if result.value else {}
    if code != 1:
        raise ValueError(payload.get("reason") or last_error() or "Native scene qualification failed")
    return payload
