"""Portable teaching transactions (backed by C++20 libanpm_portable.so)."""
from contextlib import contextmanager
import ctypes as C
import errno
import json
import math
import os
from pathlib import Path

from moc_admission import ram_admission_store
from moc_native_portable import (
    TEACHER_CB,
    TRIAL_HOOK_CB,
    alloc_c_string,
    lib,
    raise_portable,
    take_json,
    to_json_bytes,
)
from moc_portable_capabilities import registry, sync_native_plugins
from moc_ram import RamAdmissions, encode
from moc_ram_guard import guarded_training
from moc_teaching_loop import record_trial

_ORIG_RECORD_TRIAL = record_trial


def _cap(name):
    try:
        return registry()[name]
    except KeyError as exc:
        raise ValueError(f"Unknown registered capability: {name}") from exc


@contextmanager
def _trial_fault_hook_if_patched():
    if record_trial is _ORIG_RECORD_TRIAL:
        yield []
        return
    captured = []

    @TRIAL_HOOK_CB
    def hook(_ctx):
        try:
            record_trial(None, None, None, None, None, None)
            return 0
        except Exception as exc:
            captured.append(exc)
            return getattr(exc, "errno", None) or errno.EIO

    dll = lib()
    dll.anpm_portable_set_record_trial_hook(hook, None)
    try:
        yield captured
    finally:
        dll.anpm_portable_set_record_trial_hook(TRIAL_HOOK_CB(0), None)

ROOT = "portable-teaching-v1"
GUIDE = (
    "ANPM stores validated executable relationships. Teach a reusable computation on typed inputs, "
    "using the requested proposal format and the listed operations. ANPM compiles your proposal, "
    "checks changed inputs and counterexamples, then admits or withholds it. Each lesson concerns "
    "one capability. Other capabilities can later consume its output. Return a proposal for this "
    "contract only. The verifier, its tests, the graph index and deployment decisions belong to ANPM."
)


def _store(store):
    return store if isinstance(store, RamAdmissions) else ram_admission_store(store)


def _store_root(store):
    return Path(getattr(store, "path", store)).expanduser().resolve()


def _observation(proposal, receipt, identity):
    if not isinstance(receipt, dict):
        raise ValueError("The teacher receipt must be an object")
    if not isinstance(identity, dict) or not all(
        isinstance(identity.get(k), str) and identity[k].strip() for k in ("adapter", "model")
    ):
        raise ValueError("Teacher identity requires a named model")
    if (
        not isinstance(receipt.get("id"), str)
        or not 0 < len(receipt["id"]) <= 256
        or receipt.get("teacher_identity") != identity
    ):
        raise ValueError("Teacher identity or request ID differs from the lesson")
    if receipt.get("finish_reason") not in ("stop", "eos"):
        raise ValueError("The teacher response was incomplete")
    elapsed = receipt.get("elapsed_ms")
    if elapsed is not None and (type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0):
        raise ValueError("Invalid elapsed time in teacher receipt")
    usage = receipt.get("usage")
    if usage is not None and (
        not isinstance(usage, dict)
        or any(
            value is not None and (type(value) is not int or value < 0)
            for key, value in usage.items()
            if key in ("input", "output", "total")
        )
    ):
        raise ValueError("Invalid token counts in teacher receipt")
    raw = receipt.get("answer")
    if raw is not None and (not isinstance(raw, str) or len(raw.encode()) > 131072):
        raise ValueError("Invalid teacher response payload")
    if raw is not None:
        from moc_teacher_http import strict_json

        if encode(strict_json(raw)) != encode(proposal):
            raise ValueError("Teacher answer describes a different proposal")
    if receipt.get("structured") is not None and encode(receipt["structured"]) != encode(proposal):
        raise ValueError("Normalized teacher response describes a different proposal")
    fields = ("id", "teacher_identity", "finish_reason", "usage", "elapsed_ms", "answer")
    return dict(proposal=proposal, receipt={k: receipt.get(k) for k in fields})


def recover(store):
    root = _store_root(store)
    with sync_native_plugins():
        out = C.c_void_p()
        rc = lib().anpm_portable_recover(os.fsencode(root), C.byref(out))
        if rc < 0:
            raise_portable(ValueError)
        return take_json(out) if rc == 1 and out.value else None


def describe(store):
    root = _store_root(store)
    with sync_native_plugins():
        out = C.c_void_p()
        if lib().anpm_portable_describe(os.fsencode(root), C.byref(out)) != 1:
            raise_portable(ValueError)
        return take_json(out)


def get_result(store, lesson_id):
    root = _store_root(store)
    if not isinstance(lesson_id, str):
        raise ValueError("Invalid portable lesson ID")
    out = C.c_void_p()
    if lib().anpm_portable_get_result(os.fsencode(root), lesson_id.encode("utf-8"), C.byref(out)) != 1:
        raise_portable(ValueError)
    return take_json(out)


def verify_installed(store, lesson_id):
    root = _store_root(store)
    if not isinstance(lesson_id, str):
        raise ValueError("Invalid portable lesson ID")
    with sync_native_plugins():
        if lib().anpm_portable_verify_installed(os.fsencode(root), lesson_id.encode("utf-8")) != 1:
            raise_portable(ValueError)
        return True


def submit_lesson(store, capability, lesson_id, proposal, receipt, *, expected_generation=None):
    root = _store_root(store)
    req = {
        "capability": capability,
        "lesson_id": lesson_id,
        "proposal": proposal,
        "receipt": receipt,
    }
    if expected_generation is not None:
        req["expected_generation"] = expected_generation
    with guarded_training() as guard, sync_native_plugins(), _trial_fault_hook_if_patched() as captured:
        guard.check()
        out = C.c_void_p()
        rc = lib().anpm_portable_submit_lesson(os.fsencode(root), to_json_bytes(req), C.byref(out))
        if captured:
            raise captured[0]
        if rc != 1:
            raise_portable(ValueError)
        res = take_json(out)
        if res.get("status") == "admitted" and isinstance(store, RamAdmissions):
            # Keep resident store synced with C++ checkpoint written to disk.
            store.lookup_id(res["graph_id"])
        return res


def _run_teach_native(store, capability, lesson_id, *, expected_generation=None, attempts=1, revise=None):
    from moc_connected_teacher import request_teacher, teacher_configuration

    root = _store_root(store)
    identity = teacher_configuration()
    req = {
        "capability": capability,
        "lesson_id": lesson_id,
        "teacher_identity": identity,
        "attempts": attempts,
    }
    if expected_generation is not None:
        req["expected_generation"] = expected_generation
    if revise is not None:
        req["revise"] = revise

    cb_exc = []

    @TEACHER_CB
    def teacher_cb(messages_b, schema_b, max_tokens, _ctx, receipt_out):
        try:
            with guarded_training() as guard:
                guard.check()
                messages = json.loads(messages_b.decode("utf-8"))
                schema = json.loads(schema_b.decode("utf-8"))
                rec = request_teacher(messages, max_tokens=int(max_tokens), response_schema=schema)
                guard.check()
                receipt_out[0] = alloc_c_string(json.dumps(rec, ensure_ascii=False, allow_nan=False))
                return 1
        except Exception as exc:
            cb_exc.append(exc)
            return -1

    with guarded_training() as guard, sync_native_plugins(), _trial_fault_hook_if_patched() as captured:
        guard.check()
        out = C.c_void_p()
        rc = lib().anpm_portable_teach_capability(
            os.fsencode(root), to_json_bytes(req), teacher_cb, None, C.byref(out)
        )
        if captured:
            raise captured[0]
        if rc != 1:
            if cb_exc:
                raise cb_exc[0]
            raise_portable(ValueError)
        res = take_json(out)
        final = res.get("result") or {}
        if final.get("status") == "admitted" and isinstance(store, RamAdmissions) and final.get("graph_id"):
            store.lookup_id(final["graph_id"])
        return res


def teach(store, capability, lesson_id, *, expected_generation=None, revise=None):
    res = _run_teach_native(
        store, capability, lesson_id, expected_generation=expected_generation, attempts=1, revise=revise
    )
    return res["result"]


def train(store, capability, lesson_id, *, expected_generation=None, attempts=3):
    if type(attempts) is not int or not 1 <= attempts <= 8:
        raise ValueError("Training allows one to eight attempts")
    return _run_teach_native(
        store, capability, lesson_id, expected_generation=expected_generation, attempts=attempts
    )


from moc_portable_answers import offline_answer


def export_store(store, path):
    from moc_portable_bundle import export_store as export_bundle

    store = _store(store)
    recover(store)
    return export_bundle(store, path)


def import_store(path, destination):
    from moc_portable_bundle import import_store as import_bundle

    return import_bundle(path, destination)
