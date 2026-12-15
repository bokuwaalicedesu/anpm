"""Central ctypes FFI loader for libanpm_transport.so (HTTP(S) teacher, native client, JSON Schema, supervisor, unanswered)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

NATIVE_EVENT_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_char_p)
PLUGIN_TEACHER_CB = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p, C.c_char_p, C.POINTER(C.c_void_p), C.POINTER(C.c_void_p))
HEADROOM_SAMPLE_CB = C.CFUNCTYPE(C.c_int, C.c_void_p, C.POINTER(C.c_void_p))

_libc = C.CDLL(None)
_libc.malloc.argtypes = [C.c_size_t]
_libc.malloc.restype = C.c_void_p


def alloc_c_string(text):
    data = text.encode("utf-8")
    ptr = _libc.malloc(len(data) + 1)
    if not ptr:
        raise MemoryError("malloc failed")
    C.memmove(ptr, data, len(data))
    C.memset(ptr + len(data), 0, 1)
    return ptr


def transport_library_path():
    if env := os.getenv("ANPM_TRANSPORT_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_transport.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_transport.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    sz = C.c_size_t
    ip = C.POINTER(C.c_int)

    protos = {
        "anpm_transport_last_error": (cp, []),
        "anpm_transport_last_errno": (C.c_int, []),
        "anpm_transport_free": (None, [vp]),
        "anpm_http_strict_json": (C.c_int, [C.c_char_p, sz, C.POINTER(vp)]),
        "anpm_teacher_http_config": (C.c_int, [C.POINTER(vp)]),
        "anpm_teacher_http_complete": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_native_load_runs": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_native_save_run": (C.c_int, [cp, cp]),
        "anpm_native_fit_budget": (C.c_int, [cp, cp, cp, C.POINTER(vp), C.POINTER(vp)]),
        "anpm_native_ask": (C.c_int, [cp, NATIVE_EVENT_CB, vp, C.POINTER(vp)]),
        "anpm_teacher_configuration": (C.c_int, [C.POINTER(vp)]),
        "anpm_teacher_capabilities": (C.c_int, [C.POINTER(vp)]),
        "anpm_teacher_valid_meter": (C.c_int, [cp]),
        "anpm_teacher_validate_structured": (C.c_int, [cp, cp]),
        "anpm_teacher_native_grammar": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_teacher_complete": (C.c_int, [cp, PLUGIN_TEACHER_CB, vp, C.POINTER(vp), C.POINTER(vp)]),
        "anpm_supervise_command": (C.c_int, [C.POINTER(cp), sz, cp, C.c_double, ip, C.POINTER(vp)]),
        "anpm_supervise_command_ex": (
            C.c_int,
            [C.POINTER(cp), sz, cp, C.c_double, C.c_int, C.c_int, HEADROOM_SAMPLE_CB, vp, ip, C.POINTER(vp)],
        ),
        "anpm_unanswered_completion_issue": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_unanswered_enqueue": (C.c_int, [cp, cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(transport_library_path()))


def last_error():
    raw = lib().anpm_transport_last_error()
    return raw.decode("utf-8", errors="replace") if raw else "Native transport error"


def raise_native(default_exc=ValueError):
    dll = lib()
    msg = last_error()
    err = dll.anpm_transport_last_errno()
    if err:
        raise OSError(err, msg or os.strerror(err))
    if (
        msg.startswith("Teacher HTTP status ")
        or msg.startswith("Teacher connection ")
        or msg.startswith("llama.cpp returned HTTP ")
        or msg.startswith("The response did not identify ")
        or msg.startswith("Could not load the configured teacher adapter ")
    ):
        raise RuntimeError(msg)
    raise default_exc(msg)


def take_string(ptr):
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_transport_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
