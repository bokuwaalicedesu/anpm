"""Central ctypes FFI loader for libanpm_engine.so (conversation, conditional plan, router text, phrase memory/learning, next concept, interval induction, full request engine)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.POINTER(C.c_char_p), C.POINTER(C.c_char_p))
EVENT_CB_TYPE = C.CFUNCTYPE(None, C.c_void_p, C.c_char_p)
HANDLER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.c_char_p, C.POINTER(C.c_char_p))


def engine_library_path():
    if env := os.getenv("ANPM_ENGINE_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_engine.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_engine.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    tcb = TEACHER_CB_TYPE
    ecb = EVENT_CB_TYPE
    hcb = HANDLER_CB_TYPE

    protos = {
        "anpm_engine_last_error": (cp, []),
        "anpm_engine_free": (None, [vp]),
        "anpm_conversation_teacher_messages": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_conversation_resolve": (C.c_int, [cp, cp, cp, tcb, vp, C.POINTER(vp), C.POINTER(vp)]),
        "anpm_attachment_inspect": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_execution_route_classify": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_request_plan_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_conditional_plan_handle": (C.c_int, [cp, cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_plan_inspect": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_router_text_frame": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_router_text_serve": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_router_text_nomination": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_phrase_memory_match": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_phrase_memory_save": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_phrase_learn": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_phrase_probe": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_next_concept_rank": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_interval_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_interval_bind_qualify": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_interval_induction_qualify": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_engine_register_handler": (C.c_int, [cp, C.c_int, hcb, vp]),
        "anpm_engine_ask": (C.c_int, [cp, cp, cp, tcb, vp, ecb, vp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(engine_library_path()))


def last_error():
    raw = lib().anpm_engine_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_engine(default_exc=ValueError):
    raise default_exc(last_error() or "Native engine error")


def take_string(ptr):
    if not ptr.value:
        raise_engine(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_engine_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


NULL_TEACHER_CB = TEACHER_CB_TYPE(0)
NULL_EVENT_CB = EVENT_CB_TYPE(0)
