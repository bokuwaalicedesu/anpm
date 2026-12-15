"""Desktop bindings only. Native owners hold queue, policy and scheduling state."""
import ctypes as C
import json
import os

import moc_native_sleep as sleep
import moc_native_workers as workers


class Maintenance:
    def __init__(self, store):
        self.handle = C.c_void_p()
        self.dll = C.CDLL(str(workers.workers_library_path().with_name("libanpm_maintenance.so")))
        ptr = C.c_void_p
        text = C.c_char_p
        for name, result, args in (
            ("start", C.c_int, (text, text, C.POINTER(ptr))),
            ("attach_store", None, (ptr,)),
            ("stop", None, (ptr,)),
            ("status", C.c_int, (ptr, C.POINTER(ptr))),
            ("free", None, (ptr,)),
            ("error", text, ()),
        ):
            fn = getattr(self.dll, "anpm_maintenance_" + name)
            fn.argtypes, fn.restype = args, result
        self.dll.anpm_maintenance_attach_store(store._handle)
        rc = self.dll.anpm_maintenance_start(os.fsencode(store.path), b"{}", C.byref(self.handle))
        if rc < 0:
            raise OSError(self.dll.anpm_maintenance_error().decode(errors="replace"))

    def close(self):
        if self.handle.value:
            self.dll.anpm_maintenance_stop(self.handle)
            self.handle = C.c_void_p()

    def status(self):
        if not self.handle.value:
            return {"decision": "disabled or owned by another process"}
        data = C.c_void_p()
        if self.dll.anpm_maintenance_status(self.handle, C.byref(data)) != 1:
            raise OSError(self.dll.anpm_maintenance_error().decode(errors="replace"))
        try:
            return json.loads(C.string_at(data))
        finally:
            self.dll.anpm_maintenance_free(data)


def router_status(path):
    out = C.c_void_p()
    if workers.lib().anpm_router_cycle_status(os.fsencode(path), None, C.byref(out)) != 1:
        workers.raise_workers()
    return workers.take_json(out)


def _sleep_request(method, path, *args):
    out = C.c_void_p()
    rc = method(os.fsencode(path), *args, C.byref(out))
    if rc != 1:
        sleep.raise_sleep(rc)
    return sleep.take_json(out)


def policy(path):
    return _sleep_request(sleep.lib().anpm_auto_sleep_get_policy, path)


def status(path):
    return _sleep_request(sleep.lib().anpm_auto_sleep_status, path)


def configure(path, **changes):
    return _sleep_request(sleep.lib().anpm_auto_sleep_set_policy, path, sleep.to_json_bytes(changes))


def request(path):
    return _sleep_request(sleep.lib().anpm_auto_sleep_trigger, path)


def learning_status(path):
    """Read one C++ coordinator snapshot without starting or advancing a cycle."""
    dll = C.CDLL(str(workers.workers_library_path().with_name("libanpm_maintenance.so")))
    ptr = C.c_void_p
    try:
        method = dll.anpm_learning_status
    except AttributeError as exc:
        raise OSError("The installed maintenance library lacks the V2 learning API.") from exc
    method.argtypes, method.restype = (C.c_char_p, C.POINTER(ptr)), C.c_int
    dll.anpm_maintenance_free.argtypes = (ptr,)
    dll.anpm_maintenance_free.restype = None
    dll.anpm_maintenance_error.argtypes = ()
    dll.anpm_maintenance_error.restype = C.c_char_p
    out = ptr()
    try:
        if method(os.fsencode(path), C.byref(out)) != 1 or not out.value:
            message = dll.anpm_maintenance_error() or b"No snapshot was returned"
            raise OSError(message.decode(errors="replace"))
        data = json.loads(C.string_at(out))
        if not isinstance(data, dict) or data.get("schema") != "anpm.learning.v2":
            raise ValueError("The installed learning API returned an unsupported format.")
        return data
    finally:
        if out.value:
            dll.anpm_maintenance_free(out)


def teaching_coverage(path):
    out = C.c_void_p()
    if workers.lib().anpm_agenda_status(os.fsencode(path), C.byref(out)) != 1:
        workers.raise_workers()
    return workers.take_json(out)["coverage"]
