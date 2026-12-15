"""Install a trained order checkpoint and measure the distinct objects it retains (C++20 libanpm_retail.so)."""
import ctypes as C
import json
from pathlib import Path
import sys
from moc_curriculum import write_durable
from moc_native_retail import lib as _retail_lib, raise_retail, take_json, to_json_bytes


def install(path, model):
    p = Path(path)
    if p.name == "money-order-v1.json" and p.parent.name == "routers":
        out = C.c_void_p()
        rc = _retail_lib().anpm_order_checkpoint_save(
            str(p.parent.parent).encode("utf-8"), to_json_bytes(model), C.byref(out)
        )
        if rc != 1:
            raise_retail(OSError)
        return bool(take_json(out)["changed"])
    try:
        existing = json.loads(p.read_bytes())
    except (FileNotFoundError, ValueError):
        existing = None
    if existing == model:
        return False
    write_durable(p, model)
    return True


def owned_bytes(model):
    if model is None:
        return 0
    sizes = {}
    def visit(value):
        key=id(value)
        if key not in sizes:
            sizes[key]=sys.getsizeof(value)
            if isinstance(value,dict):
                for k,v in value.items():
                    visit(k)
                    visit(v)
            elif isinstance(value,(list,tuple)):
                for child in value:
                    visit(child)
    visit(model)
    return sum(sizes.values())
