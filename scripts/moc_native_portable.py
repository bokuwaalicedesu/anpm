"""Central ctypes FFI loader for libanpm_portable.so (teaching claims, capabilities, bundles, portable teaching, answers, HTTP server)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

CAP_COMPILE_CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_void_p, C.POINTER(C.c_void_p), C.POINTER(C.c_size_t), C.POINTER(C.c_void_p))
CAP_CHECK_CB = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_size_t, C.c_void_p, C.POINTER(C.c_void_p), C.POINTER(C.c_void_p))
CAP_DIAGNOSE_CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_void_p, C.POINTER(C.c_void_p))
TEACHER_CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_char_p, C.c_int, C.c_void_p, C.POINTER(C.c_void_p))
TRIAL_HOOK_CB = C.CFUNCTYPE(C.c_int, C.c_void_p)

DISCOVER_CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_char_p, C.c_char_p, C.c_char_p, C.c_void_p, C.POINTER(C.c_int), C.POINTER(C.c_void_p))
CONCEPTS_CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_void_p, C.POINTER(C.c_void_p))
LESSON_FALLBACK_CB = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_char_p, C.c_void_p, C.POINTER(C.c_void_p))


class CapabilityDef(C.Structure):
    _fields_ = [
        ("name", C.c_char_p),
        ("version", C.c_char_p),
        ("contract_json", C.c_char_p),
        ("claim_domain", C.c_char_p),
        ("inputs_json", C.c_char_p),
        ("outputs_json", C.c_char_p),
        ("instruction", C.c_char_p),
        ("proposal_schema_json", C.c_char_p),
        ("teaching_examples_json", C.c_char_p),
        ("revision_schema_json", C.c_char_p),
        ("revision_instruction", C.c_char_p),
        ("compile", CAP_COMPILE_CB),
        ("check", CAP_CHECK_CB),
        ("diagnose", CAP_DIAGNOSE_CB),
        ("ctx", C.c_void_p),
    ]


class ServerHooks(C.Structure):
    _fields_ = [
        ("on_discover", DISCOVER_CB),
        ("on_describe_concepts", CONCEPTS_CB),
        ("on_lesson_fallback", LESSON_FALLBACK_CB),
        ("ctx", C.c_void_p),
    ]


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


def alloc_c_bytes(data):
    ptr = _libc.malloc(max(1, len(data)))
    if not ptr:
        raise MemoryError("malloc failed")
    if data:
        C.memmove(ptr, data, len(data))
    return ptr


def portable_library_path():
    if env := os.getenv("ANPM_PORTABLE_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_portable.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_portable.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    sz = C.c_size_t
    szp = C.POINTER(C.c_size_t)
    u16 = C.c_uint16
    u16p = C.POINTER(C.c_uint16)

    protos = {
        # teaching_claims
        "anpm_claims_last_error": (cp, []),
        "anpm_claims_last_errno": (C.c_int, []),
        "anpm_claims_free": (None, [vp]),
        "anpm_claims_where": (C.c_int, [cp, cp, cp, C.POINTER(vp), C.POINTER(vp)]),
        "anpm_claims_source_hash": (C.c_int, [cp, C.c_char * 32]),
        "anpm_claims_witness_id": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_claims_status": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_claims_freeze_challenge": (C.c_int, [cp, cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_claims_record_trial": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_claims_recent": (C.c_int, [cp, sz, C.POINTER(vp)]),
        # portable
        "anpm_portable_last_error": (cp, []),
        "anpm_portable_last_errno": (C.c_int, []),
        "anpm_portable_free": (None, [vp]),
        "anpm_portable_register_capability": (C.c_int, [C.POINTER(CapabilityDef)]),
        "anpm_portable_unregister_capability": (C.c_int, [cp]),
        "anpm_portable_registry_json": (C.c_int, [C.POINTER(vp)]),
        "anpm_portable_compile": (C.c_int, [cp, cp, C.POINTER(vp), szp]),
        "anpm_portable_check": (C.c_int, [cp, vp, sz, C.POINTER(vp)]),
        "anpm_portable_diagnose": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_portable_no_transport_secrets": (C.c_int, [cp]),
        "anpm_portable_export_store": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_portable_import_store": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_portable_describe": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_portable_set_record_trial_hook": (None, [TRIAL_HOOK_CB, vp]),
        "anpm_portable_recover": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_portable_get_result": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_portable_verify_installed": (C.c_int, [cp, cp]),
        "anpm_portable_submit_lesson": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_portable_teach_capability": (C.c_int, [cp, cp, TEACHER_CB, vp, C.POINTER(vp)]),
        "anpm_portable_bind_purchase": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_portable_offline_answer": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_portable_server_start": (C.c_int, [cp, cp, u16, C.POINTER(ServerHooks), C.POINTER(vp), u16p]),
        "anpm_portable_server_stop": (None, [vp]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(portable_library_path()))


def raise_claims(default_exc=ValueError):
    dll = lib()
    raw = dll.anpm_claims_last_error()
    msg = raw.decode("utf-8", errors="replace") if raw else "Native claims error"
    err = dll.anpm_claims_last_errno()
    if err:
        raise OSError(err, msg or os.strerror(err))
    raise default_exc(msg)


def raise_portable(default_exc=ValueError):
    dll = lib()
    raw = dll.anpm_portable_last_error()
    msg = raw.decode("utf-8", errors="replace") if raw else "Native portable error"
    err = dll.anpm_portable_last_errno()
    if err:
        raise OSError(err, msg or os.strerror(err))
    raise default_exc(msg)


def take_claims_string(ptr):
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_claims_free(ptr)


def take_claims_json(ptr):
    return json.loads(take_claims_string(ptr))


def take_string(ptr):
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_portable_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def take_bytes(ptr, length):
    dll = lib()
    try:
        return C.string_at(ptr.value, length.value)
    finally:
        dll.anpm_portable_free(ptr)


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
