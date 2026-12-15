"""Generate and verify exact integer common-subexpression rewrites for sleep."""
from collections import Counter
import re

from moc_goods_apps import context
from moc_goods_ir import CONST, DIV, PORTS, REF_BASE, SIGNS, decode_integer


def _kind(contract):
    return next((kind for kind in PORTS if context(kind)==contract),None)


def _code(program):
    if (not isinstance(program,list) or len(program)!=2 or not isinstance(program[0],str)
            or not re.fullmatch(r"[0-9a-f]{64}",program[0]) or not isinstance(program[1],str)
            or not re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,250}",program[1])):
        raise ValueError("Invalid integer component envelope")
    return bytes.fromhex(program[1])


def _signatures(graph, intern):
    """Intern exact structural keys. No algebraic simplification or commutative sorting."""
    keys = {}
    for term in graph.terms:
        identity = term.opcode, term.value, tuple(keys[u.producer] for u in term.operands)
        keys[term.offset] = intern.setdefault(identity,len(intern))
    return keys


def verify_program(contract, before, after):
    """Equality of all ordered output trees over the same signed source and typed inputs."""
    kind = _kind(contract)
    if not kind:
        return False
    try:
        count = len(PORTS[kind][1])
        old = decode_integer(_code(before),count)
        new = decode_integer(_code(after),count)
        keys = {}
        left = _signatures(old,keys)
        right = _signatures(new,keys)
        return before[0] == after[0] and all(
            left[a.producer] == right[b.producer] for a,b in zip(old.outputs,new.outputs,strict=True))
    except (ValueError, TypeError, RecursionError):
        return False


def _serialize(graph, terms, keys, selected, limit):
    """Visit each physical use at most once, retaining all existing references."""
    payload = bytearray()
    locations = {}
    first_location = {}

    def emit(use):
        target = use.producer
        key = keys[target]
        if use.shared or key in selected and key in first_location:
            # A parent newly merged above this definition may have skipped the
            # old producer. Its structurally identical earlier copy has finished.
            producer = locations.get(target, first_location[key])
            payload.append(REF_BASE + producer)
            return
        term = terms[target]
        start = len(payload)
        payload.append(term.opcode)
        if term.opcode == CONST:
            payload.extend(term.value.to_bytes(2, "big"))
        for operand in term.operands:
            emit(operand)
        if term.opcode in SIGNS:
            locations[target] = start
            first_location.setdefault(key, start)

    for output in graph.outputs:
        emit(output)
    if len(payload) > limit:
        raise ValueError("Sharing increased the physical program size")
    return bytes(payload)


def iter_candidates(contract, program):
    """Try each multiply defined operation and all of them, on the physical DAG."""
    kind = _kind(contract)
    if not kind:
        return
    blob = _code(program)
    graph = decode_integer(blob,len(PORTS[kind][1]))
    terms = {n.offset:n for n in graph.terms}
    keys = _signatures(graph,{})
    frequency = Counter()
    first = {}
    for term in graph.terms:
        if term.opcode in SIGNS:
            key = keys[term.offset]
            frequency[key] += 1
            first[key] = min(first.get(key,term.offset),term.offset)
    repeated = {k for k,n in frequency.items() if n>1}
    if not repeated:
        return
    proposals = [(f"Share operation at byte {first[k]}",{k}) for k in sorted(repeated,key=first.get)]
    if len(repeated)>1:
        proposals.append(("Share all repeated operations",repeated))
    layouts = {}
    for label,selected in proposals:
        code = _serialize(graph,terms,keys,selected,len(blob))
        if len(code)<len(blob):
            # A nested duplicate can already be covered by its enclosing operation.
            layouts.setdefault(code,label)
    for code,label in sorted(layouts.items(),key=lambda row:(len(row[0]),row[1])):
        yield label,[program[0],code.hex()]


def rewrite_program(contract, program):
    return next((p for _,p in iter_candidates(contract,program)),None)


def describe_program(contract,program):
    kind = _kind(contract)
    if not kind:
        return None
    blob = _code(program)
    graph = decode_integer(blob,len(PORTS[kind][1]))
    return dict(code_bytes=len(blob),operations=graph.operations,references=graph.references,
                divisions=sum(n.opcode==DIV for n in graph.terms))
