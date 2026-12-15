"""Central ctypes FFI loader for libanpm_induced.so (induced programs, scope, naming, grounding, route, teaching, transfer, choice clauses/roles, repeated choices)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_char_p, C.c_int, C.c_void_p, C.POINTER(C.c_char_p))


def induced_library_path():
    if env := os.getenv("ANPM_INDUCED_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_induced.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_induced.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    cb = TEACHER_CB_TYPE

    protos = {
        "anpm_induced_last_error": (cp, []),
        "anpm_induced_last_errno": (C.c_int, []),
        "anpm_induced_free": (None, [vp]),
        "anpm_induced_contains_quantity_unit": (C.c_int, [cp, cp]),
        "anpm_induced_bind": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_count_mention": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_route": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_induced_eval_program": (C.c_int, [cp, C.c_int64, C.POINTER(vp)]),
        "anpm_induced_describe_program": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_synthesize": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_validate_scope": (C.c_int, [cp, cp, cp]),
        "anpm_induced_naming_ones": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_check_source": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_active_records": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_induced_discovery_status": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_induced_discover": (C.c_int, [cp, cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_induced_export_evidence": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_induced_import_evidence": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_choice_clauses_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_choice_clauses_split": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_choice_clauses_compile": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_choice_clauses_bind": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_choice_clauses_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_choice_role_number_spans": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_choice_role_forms_admit": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_choice_role_forms_match": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_choice_role_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_choice_role_probe": (C.c_int, [cp, cb, vp, C.POINTER(vp)]),
        "anpm_choice_role_compatible": (C.c_int, [cp]),
        "anpm_choice_role_visible_count": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_choice_role_recover": (C.c_int, [cp, cp, C.c_int, cb, vp, C.POINTER(vp)]),
        "anpm_repeated_choices_bind": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_repeated_choices_conclusion": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_repeated_choices_qualify": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_repeated_choices_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(induced_library_path()))


def last_error():
    raw = lib().anpm_induced_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_induced(default_exc=ValueError):
    raise default_exc(last_error() or "Native induced error")


def take_string(ptr):
    if not ptr.value:
        raise_induced(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_induced_free(ptr)


def take_optional_json(ptr):
    if not ptr.value:
        return None
    return json.loads(take_string(ptr))


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


NULL_TEACHER_CB = TEACHER_CB_TYPE(0)
