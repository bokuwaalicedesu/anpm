"""Central ctypes FFI loader for libanpm_purchase.so (purchase roles, lexicon, semantics, fact chart, wording, curriculum, receipt engine)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.POINTER(C.c_char_p), C.POINTER(C.c_char_p))


def purchase_library_path():
    if env := os.getenv("ANPM_PURCHASE_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_purchase.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_purchase.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    cb = TEACHER_CB_TYPE

    protos = {
        "anpm_purchase_last_error": (cp, []),
        "anpm_purchase_free": (None, [vp]),
        "anpm_receipt_eval_postfix": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_receipt_algebra_alternatives": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_receipt_algebra_rebind": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_receipt_ports_compile": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_receipt_ports_interpret": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_receipt_observations_money": (C.c_int, [cp, cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_receipt_language_qualify": (C.c_int, [cp, cp, cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_receipt_equation_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_receipt_equation_qualify": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_receipt_role_clarification_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_receipt_role_clarification_serve_ex": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_receipt_role_clarification_frame": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_receipt_role_clarification_selected_reply": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_receipt_role_clarification_generic_followup": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_receipt_role_clarification_acquire": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_receipt_role_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_purchase_roles_lookup": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_roles_read_model": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_roles_publish": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_wording_learned_binding": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_wording_signature": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_wording_build_patterns": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_purchase_wording_match": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_wording_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_purchase_wording_teach_ex": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_purchase_semantics_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_purchase_fact_chart": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_purchase_relation_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_purchase_operator_lesson_run": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_purchase_curriculum_run": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_purchase_units_eval": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_purchase_types_learn": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_purchase_relationships_eval": (C.c_int, [cp, cb, vp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(purchase_library_path()))


def last_error():
    raw = lib().anpm_purchase_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_purchase(default_exc=ValueError):
    raise default_exc(last_error() or "Native purchase error")


def take_string(ptr):
    if not ptr.value:
        raise_purchase(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_purchase_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


NULL_TEACHER_CB = TEACHER_CB_TYPE(0)
