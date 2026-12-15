"""FFI for a session-owned C++ pathway store. The native service opens and interprets checkpoints."""
import ctypes as C
import json
import os
from functools import lru_cache
from threading import Lock
import weakref

from moc_packed_index import library_path


class Stats(C.Structure):
    _fields_ = [(name, C.c_uint64) for name in (
        "builds", "requests", "records", "index_bytes", "payload_bytes", "extensions",
        "reader_available", "extensions_rejected")]


@lru_cache(maxsize=2)
def _library(path):
    lib = C.CDLL(str(path))
    ptr = C.c_void_p
    lib.anpm_race_new.argtypes = []
    lib.anpm_race_new.restype = ptr
    lib.anpm_race_add.argtypes = [ptr, C.c_char_p, C.c_char_p, C.c_size_t]
    lib.anpm_race_add.restype = C.c_int
    lib.anpm_race_seal.argtypes = [ptr]
    lib.anpm_race_seal.restype = C.c_int
    lib.anpm_race_ask.argtypes = [ptr, C.c_char_p, C.c_size_t, C.POINTER(ptr)]
    lib.anpm_race_ask.restype = C.c_int
    lib.anpm_race_delete.argtypes = [ptr]
    lib.anpm_race_delete.restype = None
    lib.anpm_race_error.argtypes = []
    lib.anpm_race_error.restype = C.c_char_p
    lib.anpm_race_store_open.argtypes = [C.c_char_p]
    lib.anpm_race_store_open.restype = ptr
    lib.anpm_race_store_close.argtypes = [ptr]
    lib.anpm_race_store_close.restype = None
    lib.anpm_race_store_ask.argtypes = [ptr, C.c_char_p, C.c_size_t, C.POINTER(ptr)]
    lib.anpm_race_store_ask.restype = C.c_int
    lib.anpm_race_store_measure.argtypes = [ptr]
    lib.anpm_race_store_measure.restype = Stats
    lib.anpm_race_store_error.argtypes = []
    lib.anpm_race_store_error.restype = C.c_char_p
    lib.anpm_race_free_text.argtypes = [ptr]
    lib.anpm_race_free_text.restype = None
    return lib


def _runtime():
    return _library(os.environ.get("ANPM_RACE_LIBRARY") or library_path().with_name("libanpm_race.so"))


def decode_trace(lib, code, out, error):
    if code < 0:
        raise ValueError(error().decode())
    if not code:
        return None
    try:
        return json.loads(C.string_at(out.value))
    finally:
        lib.anpm_race_free_text(out)


def replay_recorded(programs, prompt):
    """Recheck a displayed trace against its source records in the native executor."""
    from moc_ram import encode
    lib = _runtime()
    reader = lib.anpm_race_new()
    if not reader:
        raise ValueError(lib.anpm_race_error().decode())
    try:
        for owner, program in programs:
            data = encode(program)
            if lib.anpm_race_add(reader, owner.encode("ascii"), data, len(data)) < 1:
                raise ValueError(lib.anpm_race_error().decode())
        if lib.anpm_race_seal(reader) < 1:
            raise ValueError(lib.anpm_race_error().decode())
        raw = prompt.encode("utf-8")
        out = C.c_void_p()
        return decode_trace(lib, lib.anpm_race_ask(reader, raw, len(raw), C.byref(out)), out, lib.anpm_race_error)
    finally:
        lib.anpm_race_delete(reader)


class NativeRaceStore:
    def __init__(self, path):
        self.lib = _runtime()
        self.ptr = self.lib.anpm_race_store_open(os.fsencode(path))
        if not self.ptr:
            raise ValueError(self.lib.anpm_race_store_error().decode())
        self.lifetime = weakref.finalize(self, self.lib.anpm_race_store_close, self.ptr)

    def ask(self, prompt):
        raw = prompt.encode("utf-8")
        out = C.c_void_p()
        code = self.lib.anpm_race_store_ask(self.ptr, raw, len(raw), C.byref(out))
        return decode_trace(self.lib, code, out, self.lib.anpm_race_store_error)

    def measure(self):
        m = self.lib.anpm_race_store_measure(self.ptr)
        return {name:getattr(m,name) for name,_ in m._fields_}


_init_lock = Lock()


def session(store):
    # The canonical store owns the native handle; its compiled reader is shared by
    # all conversations using this instance. This lock protects first use only.
    owner = getattr(store, "canonical", store)
    cached = getattr(owner, "_race_native", None)
    if cached is not None:
        return cached
    with _init_lock:
        if getattr(owner, "_race_native", None) is None:
            owner._race_native = NativeRaceStore(owner.path)
        return owner._race_native


def measure_resident(store):
    owner = getattr(store, "canonical", store)
    cached = getattr(owner, "_race_native", None)
    return cached.measure() if cached else None
