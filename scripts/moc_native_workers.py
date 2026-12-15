"""Central ctypes FFI loader for libanpm_workers.so (router teaching cycle, teaching agenda, curricula, phase3 batch, evidence audit)."""
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path

TEACHER_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_char_p, C.c_void_p, C.POINTER(C.c_char_p))
RAM_CHECK_CB_TYPE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.POINTER(C.c_char_p))
QUALIFIER_CB_TYPE = C.CFUNCTYPE(
    C.c_int, C.c_char_p, C.c_char_p, C.c_char_p, TEACHER_CB_TYPE, C.c_void_p, C.c_void_p, C.POINTER(C.c_char_p)
)


def workers_library_path():
    if env := os.getenv("ANPM_WORKERS_LIBRARY"):
        return Path(env)
    if idx := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(idx).with_name("libanpm_workers.so")
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_workers.so"


@lru_cache(maxsize=4)
def _load_lib(path_str):
    lib = C.CDLL(path_str)
    vp = C.c_void_p
    cp = C.c_char_p
    tcb = TEACHER_CB_TYPE
    rcb = RAM_CHECK_CB_TYPE
    qcb = QUALIFIER_CB_TYPE

    protos = {
        "anpm_workers_last_error": (cp, []),
        "anpm_workers_last_errno": (C.c_int, []),
        "anpm_workers_free": (None, [vp]),
        "anpm_workers_register_qualifier": (C.c_int, [cp, qcb, vp]),
        "anpm_workers_unregister_qualifier": (C.c_int, [cp]),
        "anpm_workers_list_qualifiers": (C.c_int, [C.POINTER(vp)]),
        "anpm_router_cycle_set_ram_check_hook": (None, [rcb, vp]),
        "anpm_router_cycle_enqueue_text": (C.c_int, [cp, cp, cp, C.c_int, C.POINTER(vp)]),
        "anpm_router_cycle_enqueue_scene": (C.c_int, [cp, cp, C.c_int, C.POINTER(vp)]),
        "anpm_router_cycle_active_model": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_router_cycle_status": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_router_cycle_run_once": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_router_cycle_run_worker": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_router_cycle_revisit": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_router_cycle_nomination": (C.c_int, [cp, cp, cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_router_text_nomination": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_router_text_serve": (C.c_int, [cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_agenda_background_get": (C.c_int, []),
        "anpm_agenda_background_set": (None, [C.c_int]),
        "anpm_agenda_enqueue_facets": (C.c_int, [cp, cp, cp, cp, cp, C.POINTER(vp)]),
        "anpm_agenda_enqueue_inquiry": (C.c_int, [cp, cp, cp, C.POINTER(vp)]),
        "anpm_agenda_review_issue": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_agenda_study_inquiry": (C.c_int, [cp, tcb, vp, C.POINTER(vp)]),
        "anpm_agenda_study_facet": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_agenda_teach_concept_wording": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_agenda_status": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_curriculum_write_durable": (C.c_int, [cp, cp]),
        "anpm_curriculum_load_manifest": (C.c_int, [cp, C.POINTER(vp)]),
        "anpm_curriculum_run": (C.c_int, [cp, cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_component_curriculum_connect": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_component_curriculum_study": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_boundary_curriculum_connect": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_boundary_curriculum_study": (C.c_int, [cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_phase3_batch_run": (C.c_int, [cp, cp, cp, cp, tcb, vp, C.POINTER(vp)]),
        "anpm_evidence_audit_store": (C.c_int, [cp, cp, C.POINTER(vp)]),
        "anpm_evidence_verify_record": (C.c_int, [cp, cp, C.POINTER(vp)]),
    }
    for name, (res, args) in protos.items():
        fn = getattr(lib, name)
        fn.restype = res
        fn.argtypes = args
    return lib


def lib():
    return _load_lib(str(workers_library_path()))


def last_error():
    raw = lib().anpm_workers_last_error()
    return raw.decode("utf-8", errors="replace") if raw is not None else ""


def raise_workers(default_exc=ValueError):
    raise default_exc(last_error() or "Native workers error")


def take_string(ptr):
    if not ptr.value:
        raise_workers(ValueError)
    dll = lib()
    try:
        return C.string_at(ptr.value).decode("utf-8")
    finally:
        dll.anpm_workers_free(ptr)


def take_json(ptr):
    return json.loads(take_string(ptr))


def to_json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


NULL_TEACHER_CB = TEACHER_CB_TYPE(0)
