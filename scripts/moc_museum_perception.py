"""Local museum-sign spatial perception (backed by C++20 libanpm_grounded.so native PNG/OCR)."""
import ctypes as C
import os
from pathlib import Path

from moc_native_grounded import lib, raise_grounded, take_json, to_json_bytes


def perceive(image_or_ocr):
    if isinstance(image_or_ocr, (str, os.PathLike)):
        payload = {"image": str(Path(image_or_ocr))}
    else:
        payload = image_or_ocr
    out = C.c_void_p()
    rc = lib().anpm_museum_perceive(to_json_bytes(payload), C.byref(out))
    if rc < 0:
        raise_grounded(ValueError)
    return take_json(out) if rc == 1 else None
