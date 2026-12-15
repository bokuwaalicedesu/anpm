"""Immutable C++ execution index built from verified, committed ANPM checkpoints."""

import ctypes as C
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
import struct
import sys

from moc_ram import Packed, RamAdmissions, Resident, encode, executable_fields


UINT32_MAX = (1 << 32) - 1
ENTRY = struct.Struct("=32sII")  # Native endian, fixed-width C directory entry.


class _View(C.Structure):
    _fields_ = [("payload", C.c_void_p), ("size", C.c_uint32),
                ("node_size", C.c_uint32), ("qualified", C.c_uint32)]


class _Stats(C.Structure):
    _fields_ = [(name, C.c_uint64) for name in (
        "records", "header_bytes", "directory_bytes", "payload_bytes",
        "native_requested_bytes", "native_usable_bytes")]


def library_path():
    if name := os.getenv("ANPM_INDEX_LIBRARY"):
        return Path(name)
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache / "anpm" / checkout)))
    return state / "build-Release" / "libanpm_index.so"


@lru_cache(maxsize=4)
def _load(path):
    lib = C.CDLL(str(path))
    lib.anpm_index_abi_version.argtypes = []
    lib.anpm_index_abi_version.restype = C.c_uint32
    if lib.anpm_index_abi_version() != 1:
        raise RuntimeError(f"Incompatible execution index ABI in {path}")
    signatures = {
        "create": (C.c_int, [C.c_void_p, C.c_uint32, C.c_void_p, C.c_uint32, C.POINTER(C.c_void_p)]),
        "destroy": (None, [C.c_void_p]),
        "find": (C.c_int, [C.c_void_p, C.c_char_p, C.POINTER(_View)]),
        "measure": (_Stats, [C.c_void_p]),
        "probe": (C.c_uint64, [C.c_void_p, C.c_char_p, C.c_uint32, C.c_uint32]),
    }
    for name, (result, args) in signatures.items():
        fn = getattr(lib, "anpm_index_" + name)
        fn.argtypes, fn.restype = args, result
    return lib


class PackedIndex:
    """Read a fixed generation concurrently. Further admissions need a new snapshot."""

    __slots__ = ("_lib", "_ptr")

    @classmethod
    def from_store(cls, store):
        return cls(store)

    def __init__(self, store):
        if hasattr(self, "_ptr"):
            raise ValueError("The snapshot is already initialized")
        if not isinstance(store, RamAdmissions):
            raise TypeError("Expected a checkpoint-backed RamAdmissions store")
        self._lib = _load(library_path())
        # Pin the committed filenames while writers finish publishing. The store
        # never modifies a committed checkpoint. Pending admissions stay pending.
        with store._read_lock() as exists:
            files = sorted(store.path.glob("*.apm")) if exists else []

        if len(files) > UINT32_MAX:
            raise ValueError("Snapshot directory exceeds the 32-bit count range")
        directory, payload = bytearray(), bytearray()
        for path in files:
            key = RamAdmissions._digest_key(path.stem)
            record = Resident.from_packed(Packed.read(path, key))
            if len(record.nodes) > UINT32_MAX >> 1:
                raise ValueError("Graph node stream exceeds the 31-bit field")
            size = len(record.nodes) + len(record.edges) + len(record.program)
            if len(payload) + size > UINT32_MAX:
                raise ValueError("Snapshot payload exceeds the 32-bit offset range")
            directory.extend(ENTRY.pack(key, len(payload), len(record.nodes) << 1 | record.numeric_qualified))
            payload.extend(record.nodes)
            payload.extend(record.edges or record.program)

        # Byte buffers are build scratch. The C constructor copies both into one
        # owned allocation. The read handle retains neither the store nor the input.
        pointer = C.c_void_p()
        status = self._lib.anpm_index_create(
            (C.c_ubyte * len(directory)).from_buffer(directory), len(files),
            (C.c_ubyte * len(payload)).from_buffer(payload), len(payload), C.byref(pointer))
        if status == 2:
            raise MemoryError("Could not allocate execution index")
        if status:
            raise ValueError("Invalid execution index directory or payload")
        self._ptr = pointer.value

    def __del__(self):
        if ptr := getattr(self, "_ptr", None):
            self._lib.anpm_index_destroy(ptr)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        raise TypeError("A native index handle belongs to the current process")

    def _execution(self, key):
        view = _View()
        if not self._lib.anpm_index_find(self._ptr, key, C.byref(view)):
            return None
        if view.node_size:
            nodes = C.string_at(view.payload, view.node_size)
            edges = C.string_at(view.payload + view.node_size, view.size - view.node_size)
            row = Resident(b"", nodes, edges, bool(view.qualified))
        else:
            row = Resident(C.string_at(view.payload, view.size), b"", b"", bool(view.qualified))
        return {**executable_fields(row), "numeric_qualified": row.numeric_qualified}

    def lookup_execution(self, context):
        return self._execution(sha256(encode(context)).digest())

    def lookup_execution_id(self, digest):
        return self._execution(RamAdmissions._digest_key(digest))

    def batch_probe(self, keys, repeats=1):
        """Count full-key hits in packed groups of 32 bytes. Does not decode rows."""
        if not isinstance(keys, bytes) or len(keys) % 32 or len(keys) // 32 > UINT32_MAX:
            raise ValueError("Expected contiguous 32-byte keys")
        if type(repeats) is not int or not 0 <= repeats <= UINT32_MAX:
            raise ValueError("Invalid repetition count")
        return self._lib.anpm_index_probe(self._ptr, keys, len(keys) // 32, repeats)

    def measure(self):
        stats = self._lib.anpm_index_measure(self._ptr)
        values = {name: getattr(stats, name) for name, _ in stats._fields_}
        # The CDLL and ctypes function prototypes are shared by every snapshot.
        adapter = sys.getsizeof(self) + sys.getsizeof(self._ptr)
        return dict(values, python_adapter_bytes=adapter,
                    resident_bytes=stats.native_requested_bytes + adapter,
                    usable_plus_adapter_bytes=stats.native_usable_bytes + adapter)
