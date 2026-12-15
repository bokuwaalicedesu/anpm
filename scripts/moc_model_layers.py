"""Read the installed Inkling GGUF header and expand its pinned execution schedule."""
import ctypes as c
import os
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from inkling import DATA, MODEL


class _Init(c.Structure):
    _fields_ = [("no_alloc", c.c_bool), ("ctx", c.c_void_p)]


@lru_cache(maxsize=1)
def load_layer_map():
    model = Path(os.environ.get("ANPM_INKLING_MODEL", MODEL))
    lib = c.CDLL(str(DATA / "build/anpm-native/bin/libggml-base.so"))
    p, k = c.c_void_p, c.c_int64
    def fn(name, result, *args):
        return c.CFUNCTYPE(result, *args)((name, lib))
    ctx = fn("gguf_init_from_file", p, c.c_char_p, _Init)(os.fsencode(model), _Init(True, None))
    if not ctx:
        raise ValueError("Unable to open Inkling GGUF metadata.")
    try:
        find = fn("gguf_find_key", k, p, c.c_char_p)
        def value(field):
            key = find(ctx, ("inkling2_loop." + field).encode())
            if key < 0:
                raise ValueError(f"Checkpoint does not specify {field}.")
            kind = fn("gguf_get_kv_type", c.c_int, p, k)(ctx,key)
            if kind == 4:
                return fn("gguf_get_val_u32", c.c_uint32, p, k)(ctx,key)
            if kind != 9:
                raise ValueError(f"Unsupported metadata type for {field}.")
            subtype = fn("gguf_get_arr_type", c.c_int, p, k)(ctx,key)
            element = {4:c.c_uint32, 5:c.c_int32, 7:c.c_uint8}.get(subtype)
            if element is None:
                raise ValueError(f"Unsupported metadata array for {field}.")
            count = fn("gguf_get_arr_n", c.c_size_t, p, k)(ctx,key)
            data = fn("gguf_get_arr_data", c.POINTER(element), p, k)(ctx,key)
            return list(data[:count])
        blocks, start, end, passes = (value(x) for x in ("block_count", "loop.start", "loop.end", "loop.count"))
        active, experts = value("expert_used_count"), value("expert_count")
        sliding, window = value("attention.sliding_window_pattern"),value("attention.sliding_window")
        heads, kv_heads = value("attention.head_count"),value("attention.head_count_kv")
        tensor_name = fn("gguf_get_tensor_name", c.c_char_p,p,k)
        tensor_bytes = fn("gguf_get_tensor_size", c.c_size_t,p,k)
        tensor_type = fn("gguf_get_tensor_type", c.c_int,p,k)
        type_label = fn("ggml_type_name", c.c_char_p,c.c_int)
        extent = fn("gguf_get_tensor_ne", c.POINTER(c.c_int64),p,k)
        tensors = defaultdict(list)
        for j in range(fn("gguf_get_n_tensors", k, p)(ctx)):
            name = tensor_name(ctx,j).decode()
            match = re.fullmatch(r"blk\.(\d+)\.(.+)",name)
            if not match:
                continue
            shape = list(extent(ctx,j)[:4])
            while len(shape)>1 and shape[-1]==1:
                shape.pop()
            tensors[int(match[1])].append({"name":match[2],"shape":shape,"type":type_label(tensor_type(ctx,j)).decode(),
                                         "bytes":tensor_bytes(ctx,j)})
    finally:
        fn("gguf_free", None, p)(ctx)
    order = [(i,"Prelude",i) for i in range(start)]
    for n in range(passes):
        for block in range(start,end):
            cache_slot = block if n==0 else blocks+(n-1)*(end-start)+block-start
            order.append((block,f"Core pass {n+1}",cache_slot))
    order.extend((i,"Final",i) for i in range(end,blocks))
    visits=[]
    for i,(b,group,slot) in enumerate(order):
        named=tensors[b]
        visits.append({"visit":i+1,"block":b,"cache_slot":slot,"pass_name":group,
                       "attention":f"Sliding window ({window})" if sliding[b] else "Full attention",
                       "heads":heads[b],"kv_heads":kv_heads[b],
                       "selected_experts":active[b] if isinstance(active,list) else active,
                       "expert_count":experts,"weight_bytes":sum(t["bytes"] for t in named),
                       "weight_tensors":len(named),"example_shapes":named})
    return {"source": f"{model.name} · GGUF tensor directory and pinned Inkling loop builder",
            "kind":"checkpoint configuration","physical_blocks":blocks,"visits":visits,
            "weight_scope":"All tensors under each physical blk.* prefix including any loop controls. Shared weights counted once per block; these are stored bytes, not bytes read during a visit."}
