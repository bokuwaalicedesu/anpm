"""Bind quantity language to an admitted concept, then link its typed result into a purchase."""
from dataclasses import dataclass
import re

from moc_goods_apps import _load
from moc_goods_ir import PORTS, expressions, order_for_ports


@dataclass(frozen=True)
class CountRequest:
    count: int
    alias: str
    cents: int | None = None


# Role grammar only. The word identifying the concept comes from learned records.
_COUNT = r"(?P<count>[0-9]{1,9}) (?P<alias>[a-z]+(?:[ -][a-z]+){0,3})"
_PRICE = r"\$(?P<dollars>[0-9]{1,9})(?:\.(?P<fraction>[0-9]{1,2}))?"
_PER_ITEM = r"(?:each|per (?:individual )?(?:item|unit|piece)|(?:an? |for each )(?:item|unit|piece))"
_QUANTITY = tuple(re.compile(pattern,re.ASCII) for pattern in (
    r"how many (?:items|units|pieces) (?:are (?:there )?in|come in|do i get (?:from|in)|will i get (?:from|in)) "+_COUNT,
    r"(?:count|give me the number of) (?:the )?(?:items|units|pieces) in "+_COUNT,
    r"what is the (?:item count|number of items|total quantity) (?:in|for) "+_COUNT,
    r"how many (?:items|units|pieces) (?:do|does) "+_COUNT+r" (?:contain|hold|make)",
))
_PURCHASE = tuple(re.compile(pattern,re.ASCII) for pattern in (
    r"how much (?:do|does|would|will) "+_COUNT+r" cost (?:at|when priced at) "+_PRICE+" "+_PER_ITEM,
    r"(?:what is|what's) the (?:total(?: cost| price)?|cost|price) (?:of|for) "+_COUNT+r" at "+_PRICE+" "+_PER_ITEM,
    r"at "+_PRICE+" "+_PER_ITEM+r",? (?:what is|what's) the (?:total(?: cost| price)?|cost|price) (?:of|for) "+_COUNT,
    r"at "+_PRICE+" "+_PER_ITEM+r",? how much (?:do|does|would|will) "+_COUNT+r" cost",
))
_SCOPE = frozenset("not no except excluding excluded additional extra fewer minus both or and fee fees tax taxable "
                   "exempt discount discounted inclusive free unless if other another".split())


def _bind(prompt,patterns):
    if not isinstance(prompt,str) or len(prompt)>512 or not prompt.isascii():
        return None
    text=" ".join(prompt.lower().split()).removesuffix("?").removesuffix(".")
    for pattern in patterns:
        match=pattern.fullmatch(text)
        if match:
            alias=match["alias"]
            if set(alias.replace("-"," ").split()) & _SCOPE:
                return None
            cents=None
            if "dollars" in match.groupdict():
                cents=100*int(match["dollars"])+int((match["fraction"] or "").ljust(2,"0"))
            return CountRequest(int(match["count"]),alias,cents)
    return None


def count_mention(prompt):
    """Return the counted source phrase and its explicit number on a full quantity question via C++20 libanpm_induced.so."""
    if not isinstance(prompt, str):
        return None
    import ctypes as _C
    from moc_native_induced import lib as _ind_lib, take_json
    out = _C.c_void_p()
    rc = _ind_lib().anpm_induced_count_mention(prompt.encode("utf-8"), _C.byref(out))
    if rc == 1:
        d = take_json(out)
        return int(d["count"]), d["alias"]
    return None


def bind(prompt):
    if not isinstance(prompt, str):
        return None
    import ctypes as _C
    from moc_native_induced import lib as _ind_lib, take_json
    out = _C.c_void_p()
    rc = _ind_lib().anpm_induced_bind(prompt.encode("utf-8"), _C.byref(out))
    if rc == 1:
        d = take_json(out)
        return CountRequest(int(d["count"]), d["alias"], d["cents"])
    return None


def _use_native_catalog():
    import sys
    mod = sys.modules.get("moc_induced_teaching")
    if mod is None:
        return True
    return bool(getattr(mod, "__file__", None))


def contains_quantity_unit(store, item):
    """Avoid pricing an admitted bundle as a single ordinary taxable item via C++20 libanpm_induced.so."""
    if _use_native_catalog():
        from moc_native_induced import lib as _ind_lib
        store_path = str(getattr(store, "path", store))
        return _ind_lib().anpm_induced_contains_quantity_unit(store_path.encode("utf-8"), item.encode("utf-8")) == 1
    from moc_induced_teaching import active_records
    words = " " + item + " "
    return any(" " + a + " " in words for row in active_records(store)
               if row["output_port"] == "quantity" for a in row["aliases"])


def route(store, request):
    if _use_native_catalog():
        import ctypes as _C
        from moc_native_induced import lib as _ind_lib, raise_induced, take_json, to_json_bytes
        store_path = str(getattr(store, "path", store))
        req = {"count": request.count, "alias": request.alias, "cents": request.cents}
        out = _C.c_void_p()
        rc = _ind_lib().anpm_induced_route(store_path.encode("utf-8"), to_json_bytes(req), _C.byref(out))
        if rc < 0:
            raise_induced(ValueError)
        return take_json(out)
    from moc_induced_teaching import active_records
    from moc_induced_program import evaluate
    from moc_portable_answers import TRACE_PORT, TRACE_ROOT, _defer, _money
    try:
        matching = [row for row in active_records(store) if request.alias in row["aliases"]]
        if len(matching) != 1:
            return _defer("No uniquely admitted concept binds this counted unit.")
        source, = matching
        input_port, output_port = source["input_port"], source["output_port"]
        lo, hi = source["domain"]
        if output_port != "quantity" or input_port in (output_port, "price") or not lo <= request.count <= hi:
            return _defer("The counted unit or input lies outside the admitted quantity contract.")
        source_id = source["id"]
        interfaces = {source_id: ((input_port,), (output_port,))}
        values = {input_port: request.count}
        wanted = output_port
        if request.cents is not None:
            interfaces.update(PORTS)
            values["price"] = request.cents
            wanted = "subtotal"
        order = order_for_ports((wanted,), values, interfaces)
        programs = {kind: _load(store, kind) for kind in order if kind != source_id}
        if any(program is None for program in programs.values()):
            return _defer("Missing verified pathway for the purchase subtotal.")
        paths, connections, origins = [], [], {}
        for kind in order:
            inputs, outputs = interfaces[kind]
            args = tuple(values[p] for p in inputs)
            if kind == source_id:
                payload = (evaluate(source["program"], args[0]),)
                if type(payload[0]) is not int or payload[0] < 0:
                    return _defer("The learned result does not fit the consumer's nonnegative quantity port.")
                receipt = dict(root=source_id, graph_id=source_id, source_id=source["source_id"],
                               contract=source["contract"], capability=source_id, matched_alias=request.alias)
            else:
                code, metadata = programs[kind]
                receipt = {**metadata, "capability": TRACE_ROOT.get(kind, kind)}
                payload = expressions(code, args, len(outputs))
            for p in inputs:
                if p in origins:
                    connections.append({"from": origins[p], "to": receipt["graph_id"], "port": p, "value": values[p]})
            bound = dict(zip(inputs, args, strict=True))
            generated = dict(zip(outputs, payload, strict=True))
            values.update(generated)
            origins.update(dict.fromkeys(outputs, receipt["graph_id"]))
            paths.append({**receipt, "inputs": {TRACE_PORT.get(p, p): v for p, v in bound.items()},
                          "outputs": {TRACE_PORT.get(p, p): v for p, v in generated.items()}})
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return _defer(str(exc))
    result = {"quantity": values[output_port]}
    if wanted == "subtotal":
        result["subtotal_cents"] = values[wanted]
        answer = f"The total is {_money(values[wanted])}."
    else:
        number = values[output_port]
        answer = f"{number} {'item' if number == 1 else 'items'}."
    return dict(status="answered", answer=answer, outputs=result, pathways=paths, connections=connections, teacher_calls=0)
