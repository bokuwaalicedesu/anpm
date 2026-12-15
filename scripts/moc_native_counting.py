"""Central ctypes FFI loader for libanpm_counting.so (all 41 moc_count_*.py counting domain modules)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.POINTER(C.c_char_p), C.POINTER(C.c_char_p))


def counting_library_path():
    if env := os.getenv("ANPM_COUNTING_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_counting.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_counting.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    cb = TEACHER_CB_TYPE

    protos = {
        "anpm_counting_last_error": (cp, []),
        "anpm_counting_free": (None, [vp]),
        "anpm_count_numerical_handoff": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_count_clarification_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_count_clarification_set_selected": (C.c_int, [cp]),
        "anpm_count_clarification_resolve_reply": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_count_clarification_qualify": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_lesson_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_count_lesson_teach": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_scope_parse": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_count_scope_classify": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_count_predicate_store_query": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_relational_scope_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_tiles_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_set_language_parse": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_meaning_eval": (C.c_int, [cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_code_domain_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_correspondence_check": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_equivalence_check": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_sequence_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_finite_relation_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_narrative_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_constructors_eval": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_operand_relations": (C.c_int, [cp, cb, vp, C.POINTER(vp)]),
        "anpm_count_slot_interventions": (C.c_int, [cp, cp, cb, vp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(counting_library_path()))


def last_error():
    raw = lib().anpm_counting_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_counting(default_exc=ValueError):
    raise default_exc(last_error() or "Native counting error")


def take_string(ptr):
    if not ptr.value:
        raise_counting(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_counting_free(ptr)


def take_optional_json(ptr):
    if not ptr.value:
        return None
    return json.loads(take_string(ptr))


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def store_is_native_ready(store):
    return (hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0))


def apply_serve(data, run, stage, admission):
    adm = data.get("admission")
    if adm:
        kw = {k: v for k, v in adm.items() if k not in ("decision", "label", "status")}
        admission(adm["decision"], adm.get("label", ""), adm.get("status", "ok"), **kw)
    for st in data.get("stages", ()):
        stage(st["name"], st["label"], st["status"], st.get("details", st.get("detail", {})))
    skip = {"admission", "stage", "stages"}
    run.update({k: v for k, v in data.items() if k not in skip})


NULL_TEACHER_CB = TEACHER_CB_TYPE(0)
