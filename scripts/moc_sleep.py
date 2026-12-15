"""Propose immutable physical arrangements of verified numerical subgraphs."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import struct

from moc_dendrite_numeric import analyze, family, semantic_leaf
from moc_graph_codec import EXPRESSION, NAMES
from moc_ram import Packed, Resident

ENTRY = struct.Struct("<32sII")
HEADER = struct.Struct("<II")
MAX_CANDIDATES = 24
MAX_GROUPS = 12
MAX_HELPERS = 3


@dataclass(frozen=True)
class Root:
    key: bytes
    contract: dict
    record: Resident
    changed: int
    pattern: tuple


def load_roots(path, check=lambda: None):
    roots = []
    for file in sorted(Path(path).glob("*.apm")):
        check()
        key = bytes.fromhex(file.stem)
        packed = Packed.read(file, key)
        record = Resident.from_packed(packed)
        contract = json.loads(packed.contract)
        graph = packed.public(include_evidence=False).get("graph")
        pattern = ()
        if graph and graph["schema"] == EXPRESSION and record.numeric_qualified:
            try:
                analyze(contract, graph)  # Verifies the complete contract polynomial and node reachability.
                rows = []
                for node in graph["nodes"]:
                    op = node["op"]
                    if op == "constant":
                        op = node["value"]
                    elif op == "parameter" and semantic_leaf(op, contract) == "rate":
                        op = "rate"
                    rows.append((NAMES.index(op), tuple(node["inputs"])))
                pattern = tuple(rows)
            except ValueError:
                # A future dialect or operation may have no checked semantic role table yet.
                pattern = ()
        roots.append(Root(key, contract, record, file.stat().st_mtime_ns, pattern))
    return roots


def discover(roots, check=lambda: None, *, priority=None):
    """Index exact contiguous, closed typed expressions in recency order. No writes."""
    groups = defaultdict(list)
    scan = (sorted(roots, key=lambda r: (-r.changed, r.key)) if priority is None
            else sorted(roots, key=lambda r: priority[r.key.hex()]))
    for root in scan:
        check()
        dependencies = []
        for i, (_, refs) in enumerate(root.pattern):
            closure = {i}
            for j in refs:
                closure.update(dependencies[j])
            dependencies.append(closure)
            first = min(closure)
            if not refs or len(closure) != i - first + 1:
                continue
            # The tuple itself is the comparison key, not just its digest. For these checked
            # schemas base is a caller-supplied quantity, rate a percent, parameter a fee.
            pattern = tuple(
                (op, tuple(j - first for j in inputs)) for op, inputs in root.pattern[first : i + 1]
            )
            groups[pattern].append((root, first, i))
    supported = {}
    for pattern, sites in groups.items():
        if len({r.key for r, _, _ in sites}) < 2:
            continue
        if pattern == ((1, ()), (3, ()), (7, (0, 1))):
            name = "rate_fraction"
        elif pattern == ((0, ()), (1, ()), (3, ()), (7, (1, 2)), (6, (0, 3))):
            name = "percentage_amount"
        else:
            name = "expression_" + sha256(repr(pattern).encode()).hexdigest()[:12]
        supported[name] = (pattern, sites)
    # Prioritize by newest participant, then gross repeated byte count, then stable name.
    names = sorted(
        supported,
        key=lambda k: (
            (-max(s[0].changed for s in supported[k][1]) if priority is None
             else min(priority[s[0].key.hex()] for s in supported[k][1])),
            -len(supported[k][0]) * len(supported[k][1]),
            k,
        ),
    )
    return {k: supported[k] for k in names[:MAX_GROUPS]}


def candidates(groups):
    yield (), False
    emitted = 1
    for n in range(1, min(MAX_HELPERS, len(groups)) + 1):
        for names in combinations(groups, n):
            for nested in [False, True] if n > 1 else [False]:
                if emitted >= MAX_CANDIDATES:
                    return
                yield names, nested
                emitted += 1


def match_at(pattern, index, template):
    if index + len(template) > len(pattern):
        return False
    return all(
        (op, tuple(index + j for j in refs)) == observed
        for (op, refs), observed in zip(template, pattern[index : index + len(template)])
    )


def encode_sequence(canonical, original, available, templates):
    ops, edges, calls = bytearray(), bytearray(), 0
    i = 0
    while i < len(canonical):
        eligible = [j for j in available if match_at(canonical, i, templates[j])]
        if eligible:
            j = max(eligible, key=lambda j: len(templates[j]))
            n = len(templates[j])
            # Resolve the formal percentage source to the caller's original logical opcode.
            parameter = any(canonical[k][0] == 1 and original[k] == 8 for k in range(i, i + n))
            ops.append(128 | (64 if parameter else 0) | j)
            calls += 1
            i += n
        else:
            ops.append(original[i])
            edges.extend(canonical[i][1])
            i += 1
    return bytes(ops), bytes(edges), calls


def pack(roots, groups, names=(), nested=False, *, check=None):
    """Materialize a complete sortable directory and its data. No reader-side alias map."""
    names = sorted(names, key=lambda k: (len(groups[k][0]), k))
    if len(names) > MAX_HELPERS or len(set(names)) != len(names):
        raise ValueError("Too many or duplicate helpers")
    templates = [groups[name][0] for name in names]
    bank = bytearray()
    calls = 0
    for i, t in enumerate(templates):
        ops, edges, count = encode_sequence(t, [op for op, _ in t], range(i) if nested else (), templates)
        bank.extend((len(ops), len(edges)))
        bank.extend(ops)
        bank.extend(edges)
        calls += count
    data, directory = bytearray(), bytearray()
    for index, root in enumerate(sorted(roots, key=lambda r: r.key)):
        if check is not None and index % 32 == 0:
            check()
        rec = root.record
        if templates and root.pattern and len(root.pattern) <= 32 and rec.nodes[0] == 1:
            ops, edges, count = encode_sequence(
                root.pattern, rec.nodes[2:], range(len(templates)), templates
            )
            nodes = rec.nodes[:2] + ops
            calls += count
        else:
            nodes, edges = rec.nodes, rec.edges or rec.program
        directory.extend(ENTRY.pack(root.key, len(data), len(nodes) << 1 | rec.numeric_qualified))
        data.extend(nodes)
        data.extend(edges)
    blob = HEADER.pack(len(roots), len(bank)) + directory + bank + data
    charges = dict(
        header=HEADER.size,
        directory=len(directory),
        helper_bank=len(bank),
        program_payload=len(data),
        helper_reference_opcodes=calls,
    )
    return blob, charges


def describe(groups):
    return {
        name: dict(
            parent="mathematics",
            pattern=[(NAMES[n], refs) for n, refs in pattern],
            sites=[
                dict(
                    contract=r.key.hex(),
                    operation=r.contract["operation"],
                    domain=family(r.contract),
                    first=first,
                    last=last,
                )
                for r, first, last in sites
            ],
        )
        for name, (pattern, sites) in groups.items()
    }


def teacher_augmented_population(groups, proposals):
    """Reserve a search slot for eligible teacher layouts when the deterministic budget fills."""
    promoted = []
    for item in proposals:
        if not item.get("executable"):
            continue
        names = tuple(k for k in groups if k in item["helpers"])
        if names and (names, False) not in promoted:
            promoted.append((names, False))
    seen = set()
    for spec in [((), False), *promoted, *candidates(groups)]:
        if spec not in seen:
            seen.add(spec)
            yield spec
            if len(seen) == MAX_CANDIDATES:
                return
