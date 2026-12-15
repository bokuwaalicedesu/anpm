"""Bind a single purchase and connect the two admitted integer programs by subtotal."""

import re

from moc_admission import ram_admission_store
from moc_goods_apps import _load, context
from moc_goods_ir import PORTS, expressions, order_for_ports
from moc_ram import RamAdmissions

PURCHASE = re.compile(
    r"(?P<request>what is the total|how much tax and total) for "
    r"(?P<quantity>[0-9]{1,9}) (?P<item>[a-z]+(?:[ -][a-z]+){0,2}) at "
    r"\$(?P<price>[0-9]{1,9}(?:\.[0-9]{1,2})?) each with "
    r"(?P<rate>[0-9]{1,3}(?:\.[0-9]{1,2})?)% sales tax[?.]?",
    re.ASCII,
)


def _hundredths(value):
    whole, _, fraction = value.partition(".")
    return 100 * int(whole) + int(fraction.ljust(2, "0"))


def _money(cents):
    return f"${cents // 100}.{cents % 100:02d}"


def _purchase(prompt):
    if not isinstance(prompt, str) or len(prompt) > 512:
        return None
    match = PURCHASE.fullmatch(" ".join(prompt.casefold().split()))
    if not match:
        return None
    rate = _hundredths(match["rate"])
    if rate > 10000 or re.search(
        r"\b(exempt|untaxed|taxable|discounted|refunded|free|inclusive)\b", match["item"]
    ):
        return None
    return match["item"], (
        int(match["quantity"]),
        _hundredths(match["price"]),
        rate,
        match["request"] == "how much tax and total",
    )


def bind_purchase(prompt):
    result = _purchase(prompt)
    return result[1] if result is not None else None


def _defer(reason):
    return dict(
        status="deferred",
        answer=None,
        reason=reason,
        outputs={},
        pathways=[],
        connections=[],
        teacher_calls=0,
    )


# External trace and API names for the integer ABI. These are labels only; edge
# discovery and execution order use the canonical component port declarations.
TRACE_PORT = {
    "price": "unit_price_cents",
    "quantity": "quantity",
    "rate": "rate_bps",
    "subtotal": "subtotal_cents",
    "tax": "tax_cents",
    "total": "total_cents",
}
TRACE_ROOT = {"math": "line_subtotal", "economics": "exclusive_tax"}


def _run(store, purchase):
    quantity, price, rate, show_tax = purchase
    values = {"price": price, "quantity": quantity, "rate": rate}
    try:
        ordered = order_for_ports(("total", "tax", "subtotal"), values, PORTS)
        programs = {kind: _load(store, kind) for kind in ordered}
        missing = [TRACE_ROOT.get(kind, kind) for kind in ordered if not programs[kind]]
        if missing:
            return _defer("Missing verified pathway: " + ", ".join(missing))
        paths, connections, origin = [], [], {}
        for kind in ordered:
            blob, receipt = programs[kind]
            inputs, outputs = PORTS[kind]
            args = tuple(values[port] for port in inputs)
            computed = expressions(blob, args, len(outputs))
            graph = receipt["graph_id"]
            for port in inputs:
                if port in origin:
                    connections.append(
                        {"from": origin[port], "to": graph, "port": TRACE_PORT[port], "value": values[port]}
                    )
            produced = dict(zip(outputs, computed, strict=True))
            values.update(produced)
            origin.update(dict.fromkeys(outputs, graph))
            paths.append(
                dict(
                    **receipt,
                    capability=TRACE_ROOT.get(kind, kind),
                    inputs={TRACE_PORT[p]: values[p] for p in inputs},
                    outputs={TRACE_PORT[p]: values[p] for p in outputs},
                )
            )
    except (ValueError, KeyError) as exc:
        return _defer(str(exc))
    answer = f"Sales tax is {_money(values['tax'])}. " if show_tax else ""
    return dict(
        status="answered",
        answer=answer + f"The total is {_money(values['total'])}.",
        teacher_calls=0,
        outputs={TRACE_PORT[p]: values[p] for p in ("subtotal", "tax", "total")},
        pathways=paths,
        connections=connections,
    )


def _dispatch(store, prompt):
    purchase = _purchase(prompt)
    if purchase is not None:
        from moc_induced_route import contains_quantity_unit
        item,bound = purchase
        if contains_quantity_unit(store,item):
            return _defer("Specify an item-price calculation for this learned unit. The taxed pricing basis is unresolved."), True
        return _run(store, bound), False
    from moc_induced_route import bind, route

    request = bind(prompt)
    if request is not None:
        return route(store, request), True
    from moc_purchase_wording import learned_binding
    learned = learned_binding(store, prompt)
    if learned:
        bound, evidence = learned
        answer = route(store, bound)
        answer["wording"] = evidence
        return answer, True
    return None, False


def offline_answer(store, prompt):
    store = store if isinstance(store, RamAdmissions) else ram_admission_store(store)
    answer, _ = _dispatch(store, prompt)
    return answer or _defer("The item, price, quantity, tax basis or requested output could not be bound.")


def handle(prompt, store, run, stage, admission):
    result, induced = _dispatch(store, prompt)
    if result is None:
        return False
    if result["status"] != "answered":
        return False
    run.update(
        variant="induced_composition" if induced else "portable_composition",
        accepted=True,
        route="moc",
        route_kind="anpm_only",
        execution_route="ANPM only",
        answer=result["answer"],
        portable_composition=result,
    )
    for path in result["pathways"]:
        label = path.get("matched_alias") or path["capability"].replace("_", " ")
        contract = path.get("contract") or context(path["root"])
        admission("hit", "Load " + label, "ok", contract=contract, execution_route="ANPM only")
        stage("execute", "Execute " + label, "ok", path)
    stage(
        "finish",
        "Return purchase calculation",
        "ok",
        {"answer": result["answer"], "connections": result["connections"]},
    )
    return True
