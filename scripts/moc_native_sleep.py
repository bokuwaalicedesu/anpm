"""Central ctypes FFI loader for libanpm_sleep.so (generations, direct images, sleep cycle, auto-sleep, component sleep, numeric dendrites)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

SLEEP_CHECK_FN = C.CFUNCTYPE(C.c_int, C.c_void_p)

ANPM_SLEEP_OK = 1
ANPM_SLEEP_NONE = 0
ANPM_SLEEP_ERR = -1
ANPM_SLEEP_ERR_STALE = -2
ANPM_SLEEP_ERR_LOW_MEMORY = -3
ANPM_SLEEP_ERR_FOREGROUND = -4
ANPM_SLEEP_ERR_MISMATCH = -5
ANPM_SLEEP_ERR_RANGE = -6


def sleep_library_path():
    if env := os.getenv("ANPM_SLEEP_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_sleep.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_sleep.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    sz = C.c_size_t
    szp = C.POINTER(C.c_size_t)
    u32 = C.c_uint32
    u32p = C.POINTER(C.c_uint32)
    u64 = C.c_uint64
    u64p = C.POINTER(C.c_uint64)
    hex65 = C.c_char * 65

    protos = {
        "anpm_sleep_last_error": (cp, []),
        "anpm_sleep_last_errno": (C.c_int, []),
        "anpm_sleep_free": (None, [vp]),
        "anpm_sleep_selection_policy": (cp, []),
        # 1. Packed selection
        "anpm_packed_qualified_slot": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_packed_ranked_challengers": (C.c_int, [cp, cp, C.c_double, C.POINTER(vp)]),
        "anpm_packed_select_layout": (C.c_int, [cp, cp, C.c_double, C.POINTER(vp)]),
        # 2. Priority
        "anpm_sleep_priority_enter": (C.c_int, [cp, u64p]),
        "anpm_sleep_priority_leave": (C.c_int, [cp, u64]),
        "anpm_sleep_priority_busy": (C.c_int, [cp]),
        "anpm_sleep_priority_wait_idle": (C.c_int, [cp, C.c_double]),
        "anpm_sleep_trace_uses": (C.c_int, [cp, C.c_int, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_sleep_plan_scan": (C.c_int, [cp, cp, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        # 3. Generations & dispatch
        "anpm_sleep_source_identity": (C.c_int, [cp, SLEEP_CHECK_FN, vp, hex65]),
        "anpm_sleep_read_head": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_sleep_incumbent_image": (C.c_int, [cp, cp, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp), szp]),
        "anpm_sleep_benchmark_workspace_mark": (C.c_int, [cp]),
        "anpm_sleep_stage_generation": (C.c_int, [cp, vp, sz, cp, cp, cp, SLEEP_CHECK_FN, vp, hex65]),
        "anpm_sleep_publish_generation": (C.c_int, [cp, vp, sz, cp, cp, cp, SLEEP_CHECK_FN, vp, hex65]),
        "anpm_sleep_rollback_generation": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_sleep_acquire_lease": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_sleep_lease_info": (C.c_int, [vp, C.POINTER(vp)]),
        "anpm_sleep_lease_read": (C.c_int, [vp, C.POINTER(vp), szp]),
        "anpm_sleep_release_lease": (None, [vp]),
        "anpm_sleep_prune_generations": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_sleep_serving_image_for_store": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_sleep_dispatch_close": (None, [vp]),
        "anpm_sleep_dispatch_info": (C.c_int, [vp, C.POINTER(vp)]),
        "anpm_sleep_dispatch_lookup": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_sleep_dispatch_lookup_id": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_sleep_dispatch_execute": (C.c_int, [vp, cp, cp, C.POINTER(vp)]),
        # 4. Direct & packing
        "anpm_sleep_direct_open": (C.c_int, [vp, sz, C.POINTER(vp)]),
        "anpm_sleep_direct_close": (None, [vp]),
        "anpm_sleep_direct_lookup": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_sleep_direct_lookup_id": (C.c_int, [vp, cp, C.POINTER(vp)]),
        "anpm_sleep_direct_stats": (C.c_int, [vp, C.POINTER(vp)]),
        "anpm_sleep_direct_ports": (C.c_int, [vp, cp, cp, cp, u32p, u32p]),
        "anpm_sleep_direct_run": (C.c_int, [vp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_sleep_direct_clock": (C.c_int, [vp, cp, cp, cp, u32, u64p]),
        "anpm_sleep_discover": (C.c_int, [cp, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_sleep_pack": (C.c_int, [cp, cp, C.c_int, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp), szp, C.POINTER(vp)]),
        "anpm_sleep_scan": (C.c_int, [cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_sleep_teacher_augmented_population": (C.c_int, [cp, cp, C.POINTER(vp)]),
        # 5. Sleep cycle
        "anpm_sleep_runtime_identity": (C.c_int, [hex65]),
        "anpm_sleep_tracked_deployment": (C.c_int, [cp]),
        "anpm_sleep_run_cycle": (C.c_int, [cp, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        # 6. Auto-sleep & learning hooks
        "anpm_auto_sleep_enabled": (C.c_int, [cp]),
        "anpm_auto_sleep_prepare": (C.c_int, [cp]),
        "anpm_auto_sleep_notify": (C.c_int, [cp, cp, cp]),
        "anpm_auto_sleep_resume": (C.c_int, [cp]),
        "anpm_auto_sleep_status": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_auto_sleep_trigger": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_auto_sleep_pause": (C.c_int, [cp, C.c_int]),
        "anpm_auto_sleep_set_policy": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_auto_sleep_get_policy": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_auto_sleep_settle": (C.c_int, [cp, C.c_double]),
        "anpm_auto_sleep_wait_idle": (C.c_int, [cp, C.c_double]),
        "anpm_auto_sleep_shutdown": (C.c_int, [cp]),
        "anpm_learning_before_commit": (None, [cp]),
        "anpm_learning_committed": (None, [cp, cp, cp]),
        "anpm_learning_resume": (None, [cp]),
        # 7. Component sleep
        "anpm_component_consolidate": (C.c_int, [cp, cp, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_component_commit": (C.c_int, [cp, cp, cp, cp, cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_component_recover_intent": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_component_claim_status": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_component_record_trial": (C.c_int, [cp, cp, cp, cp, cp, cp, cp, C.POINTER(vp)]),
        # 8. Numeric dendrites & handoff
        "anpm_dendrite_analyze_numeric": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_dendrite_numeric_ports": (C.c_int, [cp, cp, cp, cp, cp, u32p, u32p]),
        "anpm_dendrite_discover_numeric": (C.c_int, [cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_dendrite_evaluate_numeric": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_dendrite_discover": (C.c_int, [cp, SLEEP_CHECK_FN, vp, C.POINTER(vp)]),
        "anpm_dendrite_handoff_enqueue": (C.c_int, [cp, cp]),
        "anpm_dendrite_handoff_resume": (C.c_int, [cp]),
        "anpm_dendrite_handoff_wait": (C.c_int, [cp, C.c_double]),
        "anpm_dendrite_handoff_shutdown": (None, []),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(sleep_library_path()))


def raise_sleep(rc=-1, default_exc=ValueError):
    dll = lib()
    raw = dll.anpm_sleep_last_error()
    msg = raw.decode("utf-8", errors="replace") if raw else "Native sleep error"
    err = dll.anpm_sleep_last_errno()
    if rc == ANPM_SLEEP_ERR_LOW_MEMORY:
        from moc_ram_guard import LowMemoryError

        raise LowMemoryError(msg)
    if err:
        raise OSError(err, msg or os.strerror(err))
    raise default_exc(msg)


def take_string(ptr):
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_sleep_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def take_bytes(ptr, length):
    dll = lib()
    try:
        return C.string_at(ptr.value, length.value)
    finally:
        dll.anpm_sleep_free(ptr)


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
