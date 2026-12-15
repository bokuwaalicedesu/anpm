"""Central ctypes FFI loader for libanpm_store.so (canonical C++20 store, codec, links, goods IR, RAM guard)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

COMMIT_HOOK = C.CFUNCTYPE(None, C.c_void_p, C.c_char_p, C.c_char_p, C.c_char_p)
FSYNC_FD_HOOK = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int)
FSYNC_DIR_HOOK = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_char_p)


class StoreHooks(C.Structure):
    _fields_ = [
        ("before_commit", COMMIT_HOOK),
        ("committed", COMMIT_HOOK),
        ("fsync_fd", FSYNC_FD_HOOK),
        ("fsync_dir", FSYNC_DIR_HOOK),
        ("ctx", C.c_void_p),
    ]


def store_library_path():
    if env := os.getenv("ANPM_STORE_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_store.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_store.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    u8p = C.POINTER(C.c_uint8)
    sz = C.c_size_t
    szp = C.POINTER(C.c_size_t)
    u32 = C.c_uint32
    u32p = C.POINTER(C.c_uint32)
    u64 = C.c_uint64
    u64p = C.POINTER(C.c_uint64)
    ip = C.POINTER(C.c_int)

    protos = {
        "anpm_store_last_error": (cp, []),
        "anpm_store_last_errno": (C.c_int, []),
        "anpm_store_free": (None, [vp]),
        # graph_codec
        "anpm_graph_pack": (C.c_int, [cp, cp, C.POINTER(vp), szp, C.POINTER(vp), szp]),
        "anpm_graph_unpack": (C.c_int, [vp, sz, vp, sz, C.POINTER(vp)]),
        "anpm_graph_read_v1": (C.c_int, [vp, sz, vp, sz, C.POINTER(vp)]),
        "anpm_graph_layout": (C.c_int, [vp, sz, vp, sz, u32p, u32p, u32p]),
        "anpm_graph_node_encoding": (C.c_int, [cp, u32, C.POINTER(vp)]),
        "anpm_graph_registry_json": (C.c_int, [cp, C.POINTER(vp)]),
        # goods_ir
        "anpm_goods_verify_program": (C.c_int, [cp, cp, cp]),
        "anpm_goods_decode_integer": (C.c_int, [vp, sz, u32, C.POINTER(vp)]),
        "anpm_goods_eval_integer": (C.c_int, [vp, sz, C.c_int64, C.c_int64, u32, C.POINTER(vp)]),
        "anpm_goods_eval_symbolic": (C.c_int, [vp, sz, cp, cp, u32, C.POINTER(vp)]),
        "anpm_goods_source_assignments": (C.c_int, [vp, sz, cp, cp, cp, C.POINTER(vp)]),
        "anpm_goods_iter_candidates": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_goods_describe_program": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_goods_check_math": (C.c_int, [cp, vp, sz, C.POINTER(vp)]),
        "anpm_goods_order_for_ports": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_goods_compile_function": (C.c_int, [cp, cp, C.POINTER(vp), szp]),
        "anpm_goods_extract_actions": (C.c_int, [cp, C.POINTER(vp), szp]),
        "anpm_goods_compile_actions": (C.c_int, [cp, C.POINTER(vp), szp]),
        "anpm_goods_action_names": (C.c_int, [vp, sz, C.POINTER(vp)]),
        "anpm_goods_cli_lines": (C.c_int, [vp, sz, C.POINTER(vp)]),
        # links
        "anpm_canonical_json": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_contract_id": (C.c_int, [cp, cp]),
        "anpm_link_pack": (C.c_int, [cp, cp, cp, cp, cp, C.POINTER(vp), szp]),
        "anpm_link_unpack": (C.c_int, [vp, sz, C.POINTER(vp)]),
        "anpm_link_remember": (C.c_int, [cp, cp, cp, cp, cp, cp, COMMIT_HOOK, COMMIT_HOOK, vp, C.POINTER(vp)]),
        "anpm_link_resolve": (C.c_int, [cp, cp, cp, cp, cp, cp]),
        "anpm_link_inventory": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_link_matching_targets": (C.c_int, [cp, cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_link_active_set": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_link_publish_active": (C.c_int, [cp, cp, COMMIT_HOOK, COMMIT_HOOK, vp, C.POINTER(vp)]),
        # ram_guard
        "anpm_ram_cgroup_limits": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_ram_host_memory": (C.c_int, [u64p, u64p]),
        "anpm_ram_snapshot": (C.c_int, [C.c_int, C.POINTER(vp)]),
        "anpm_ram_require_headroom": (C.c_int, [C.c_int, C.c_int, C.POINTER(vp)]),
        # store
        "anpm_store_open": (vp, [cp, u64, cp, u32, cp, cp]),
        "anpm_store_set_hooks": (None, [vp, C.POINTER(StoreHooks)]),
        "anpm_store_close": (None, [vp]),
        "anpm_store_evidence_pack": (C.c_int, [cp, C.POINTER(vp), szp]),
        "anpm_store_evidence_unpack": (C.c_int, [vp, sz, C.POINTER(vp)]),
        "anpm_store_numeric_qualified": (C.c_int, [cp]),
        "anpm_store_checkpoint_read": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_store_checkpoint_serialize": (C.c_int, [cp, cp, cp, vp, sz, vp, sz, C.POINTER(vp), szp]),
        "anpm_store_admit": (C.c_int, [vp, cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_store_lookup": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_store_lookup_execution": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_store_lookup_id": (C.c_int, [vp, cp, C.c_int, C.POINTER(vp)]),
        "anpm_store_lookup_execution_id": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_store_inspect_packed": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_store_metadata_residency": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_store_flush": (C.c_int, [vp, cp, ip]),
        "anpm_store_release_checkpointed": (C.c_int, [vp, cp, ip]),
        "anpm_store_records": (C.c_int, [vp, C.c_int, C.POINTER(vp)]),
        "anpm_store_snapshot": (C.c_int, [vp, C.c_int, C.c_int, C.POINTER(vp)]),
        "anpm_store_measure": (C.c_int, [vp, C.c_int, C.POINTER(vp)]),
        "anpm_store_checkpoint_errors": (C.c_int, [vp, C.POINTER(vp)]),
        "anpm_store_record_error": (C.c_int, [vp, cp, cp]),
        "anpm_store_recover_sessions": (C.c_int, [vp]),
        "anpm_store_aux_get": (C.c_int, [vp, cp, cp, C.POINTER(vp), szp]),
        "anpm_store_aux_put": (C.c_int, [vp, cp, cp, vp, sz, C.c_int]),
        "anpm_store_build_packed_index": (C.c_int, [vp, C.POINTER(vp)]),
        "anpm_store_import_sqlite": (C.c_int, [vp, cp, ip]),
        "anpm_sqlite_lookup": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_sqlite_admit": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_sqlite_list_all": (C.c_int, [cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(store_library_path()))


def raise_native(default_exc=ValueError):
    dll = lib()
    msg = dll.anpm_store_last_error().decode("utf-8", errors="replace")
    err = dll.anpm_store_last_errno()
    if err:
        raise OSError(err, msg or os.strerror(err))
    raise default_exc(msg or "Native store error")


def take_string(ptr):
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_store_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def take_bytes(ptr, length):
    dll = lib()
    try:
        return C.string_at(ptr.value, length.value)
    finally:
        dll.anpm_store_free(ptr)


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
