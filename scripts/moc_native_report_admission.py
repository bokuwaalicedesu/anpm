"""Notify the legacy maintenance scheduler around a native race lesson publication."""
import ctypes as C
import json
import os

from moc_event_report import library
from moc_learning_events import before_commit, committed
from moc_ram import encode


def publish(store, delta, evidence):
    dll=library()
    writer=dll.anpm_race_publish_lesson
    writer.argtypes=[C.c_char_p,C.c_char_p,C.c_char_p,C.c_char_p,C.c_void_p,C.c_size_t]
    writer.restype=C.c_int
    dll.anpm_race_store_error.restype=C.c_char_p
    proof=json.loads((store.path/evidence["source_path"]/"proof.json").read_bytes())
    output=C.create_string_buffer(65)
    before_commit(store.path)
    status=writer(os.fsencode(store.path), encode(delta), encode(evidence), proof["source"].encode(), output, len(output))
    if status<0:
        raise ValueError(dll.anpm_race_store_error().decode())
    digest=output.value.decode("ascii")
    committed(store.path, "Verified race language and dendrite admitted", store.path/(digest+".apm"))
    return digest
