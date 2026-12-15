"""Central ctypes FFI loader for libanpm_science.so (multi-port rates, intervals, part-quantity, transfer, concept/general explanations, capacity, food science)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.POINTER(C.c_char_p), C.POINTER(C.c_char_p))


def science_library_path():
    if env := os.getenv("ANPM_SCIENCE_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_science.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_science.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    cb = TEACHER_CB_TYPE

    protos = {
        "anpm_science_last_error": (cp, []),
        "anpm_science_free": (None, [vp]),
        "anpm_science_set_teacher_hook": (None, [cb, vp]),
        "anpm_two_port_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_two_port_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_three_port_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_three_port_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_three_port_calculus_eval": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_rate_alias_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_rate_alias_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_rate_composition_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_rate_composition_publish": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_interval_bind": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_interval_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_interval_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_part_quantity_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_part_quantity_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_transfer_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_transfer_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_concept_explanation_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_concept_explanation_compound": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_concept_explanation_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_concept_explanation_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_explanation_lookup": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_explanation_learn": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_explanation_memory_read": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_explanation_lesson_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_capacity_followup_check": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_capacity_wording_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_capacity_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_capacity_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_food_wording_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_food_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_food_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_food_router_feedback": (C.c_int, [cp, cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(science_library_path()))


def last_error():
    raw = lib().anpm_science_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_science(default_exc=ValueError):
    raise default_exc(last_error() or "Native science error")


def take_string(ptr):
    if not ptr.value:
        raise_science(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_science_free(ptr)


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
    if "stage" in data:
        st = data["stage"]
        stage(st["name"], st["label"], st["status"], st.get("detail", st.get("details", {})))
    for st in data.get("stages", ()):
        stage(st["name"], st["label"], st["status"], st.get("detail", st.get("details", {})))
    skip = {"admission", "stage", "stages"}
    run.update({k: v for k, v in data.items() if k not in skip})

