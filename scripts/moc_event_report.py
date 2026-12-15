"""Foreign-function adapter for teaching previews of the native race reader."""
import ctypes as c
from functools import lru_cache
import json
from pathlib import Path

from moc_ram import encode

@lru_cache(maxsize=1)
def library():
    from hashlib import sha256
    import os
    root = Path(__file__).resolve().parents[1]
    default = Path(os.environ.get("XDG_CACHE_HOME", Path.home()/".cache"))/"anpm"/sha256(str(root).encode()).hexdigest()[:12]
    lib = c.CDLL(str(Path(os.environ.get("ANPM_STATE_DIR", default))/"build-Release/libanpm_race.so"))
    lib.anpm_race_preview.argtypes = [c.c_char_p, c.c_size_t, c.c_char_p, c.c_size_t, c.POINTER(c.c_void_p)]
    lib.anpm_race_preview.restype = c.c_int
    lib.anpm_race_free_text.argtypes = [c.c_void_p]
    lib.anpm_race_free_text.restype = None
    lib.anpm_race_error.restype = c.c_char_p
    return lib


def evaluate_report(prompt, model):
    lib = library()
    payload, text = encode(model), prompt.encode()
    output = c.c_void_p()
    status = lib.anpm_race_preview(payload, len(payload), text, len(text), c.byref(output))
    if status < 0:
        raise ValueError(lib.anpm_race_error().decode())
    if not status:
        return None
    try:
        return json.loads(c.string_at(output))
    finally:
        lib.anpm_race_free_text(output)
