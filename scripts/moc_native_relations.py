"""Central ctypes FFI loader for libanpm_relations.so (role projection/bridge/language/isolation/teacher, events, discrete & scalar relations)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.POINTER(C.c_char_p), C.POINTER(C.c_char_p))


def relations_library_path():
    if env := os.getenv("ANPM_RELATIONS_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_relations.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_relations.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    cb = TEACHER_CB_TYPE

    protos = {
        "anpm_relations_last_error": (cp, []),
        "anpm_relations_free": (None, [vp]),
        "anpm_role_projection_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_role_bridge_resolve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_role_language_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_role_isolation_check": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_role_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_event_count_bind": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_event_scope_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_event_updates_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_event_updates_apply": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_event_paraphrases_match": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_event_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_event_update_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_event_report_teach_and_admit": (C.c_int, [cp, cp, cb, vp, C.c_int, C.POINTER(vp)]),
        "anpm_discrete_relation_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_discrete_relation_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_scalar_relation_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_scalar_relation_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(relations_library_path()))


def last_error():
    raw = lib().anpm_relations_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_relations(default_exc=ValueError):
    raise default_exc(last_error() or "Native relations error")


def take_string(ptr):
    if not ptr.value:
        raise_relations(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_relations_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


NULL_TEACHER_CB = TEACHER_CB_TYPE(0)
