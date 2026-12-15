"""Central ctypes FFI loader for libanpm_retail.so (money composition, learned order, offer scope, retail context/live, fixed price, linear factor, goods apps)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path


def retail_library_path():
    if env := os.getenv("ANPM_RETAIL_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_retail.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_retail.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p

    protos = {
        "anpm_retail_last_error": (cp, []),
        "anpm_retail_free": (None, [vp]),
        "anpm_money_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_money_learn": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_order_checkpoint_load": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_order_checkpoint_save": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_learned_order_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_learned_order_train": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_offer_scope_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_offer_scope_eval": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_retail_phrasing_parse": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_retail_context_lookup": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_retail_context_compile": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_retail_live_serve": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_fixed_price_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_fixed_price_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_linear_factor_serve": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_linear_factor_teach": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_goods_subject": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_goods_bind": (C.c_int, [cp, C.POINTER(vp), C.POINTER(vp)]),
        "anpm_goods_link": (C.c_int, [cp, cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(retail_library_path()))


def last_error():
    raw = lib().anpm_retail_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_retail(default_exc=ValueError):
    raise default_exc(last_error() or "Native retail error")


def take_string(ptr):
    if not ptr.value:
        raise_retail(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_retail_free(ptr)


def take_optional_string(ptr):
    if not ptr.value:
        return None
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_retail_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
