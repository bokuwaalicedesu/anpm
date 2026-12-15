"""Central ctypes FFI loader for libanpm_domains_core.so (calendar, temperature, percentage, public binding, missing slot, clarification, numeric serving)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path


def domains_core_library_path():
    if env := os.getenv("ANPM_DOMAINS_CORE_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_domains_core.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_domains_core.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p

    protos = {
        "anpm_domains_core_last_error": (cp, []),
        "anpm_domains_core_free": (None, [vp]),
        # 1. Calendar / Task / Live / Compound
        "anpm_task_describe": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_calendar_contract": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_calendar_compose": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_calendar_execute": (C.c_int, [cp, cp, cp, C.POINTER(vp), C.POINTER(vp)]),
        "anpm_calendar_validate": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_live_router_bind": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_calendar_core_run": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_live_router_default_request": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_live_router_fingerprint": (C.c_int, [C.POINTER(vp)]),
        "anpm_calendar_compound_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_calendar_compound_format": (C.c_int, [cp, cp, C.POINTER(vp)]),
        # 2. Temperature
        "anpm_temp_bind": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_temp_contract": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_temp_compose": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_temp_execute": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_temp_validate": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        # 3. Percentage & teacher graph
        "anpm_pct_has_rate_mention": (C.c_int, [cp]),
        "anpm_pct_bind": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_pct_bind_part": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_pct_contract": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_pct_compose": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_pct_execute": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_pct_validate": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_teacher_graph_compile": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_teacher_graph_execute": (C.c_int, [cp, cp, C.POINTER(vp)]),
        # 4. Public binding
        "anpm_public_binding_admitted": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_public_binding_normalize": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_public_binding_match": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_public_binding_proposal": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_public_binding_challenges": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_public_binding_check_equation": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_public_binding_qualify": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_public_binding_router_load": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_public_binding_router_dump": (C.c_int, [cp, cp]),
        "anpm_public_binding_router_learn": (C.c_int, [cp, cp, C.POINTER(vp)]),
        # 5. Numeric, missing slot, clarification
        "anpm_missing_slot_handle": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_missing_slot_parts": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_missing_slot_contract": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_clarification_percentage_obs": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_clarification_oven_obs": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_clarification_absent_image_reply": (C.c_int, [cp]),
        "anpm_clarification_try_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_clarification_learn": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_numeric_bind_and_serve": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_numeric_sections": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_numeric_bind_parts": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_numeric_schedule": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_numeric_evaluate": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_numeric_evaluate_known": (C.c_int, [cp, cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_numeric_discover_links": (C.c_int, [cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(domains_core_library_path()))


def last_error():
    raw = lib().anpm_domains_core_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_core(default_exc=ValueError):
    raise default_exc(last_error() or "Native domains_core error")


def take_string(ptr):
    if not ptr.value:
        raise_core(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_domains_core_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
