"""Prepare teacher-qualified numerical graphs for the C++ arena and decode their actual traces."""
import ctypes as C
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
from threading import RLock
from weakref import WeakKeyDictionary

from moc_context_links import contract_id
from moc_dendrite_numeric import analyze, family, numeric_graph_bytes, numeric_ports, semantic_leaf
from moc_ram import encode
from moc_teacher_graph import FUNCTION

U32 = C.c_uint32
U64 = C.c_uint64
PTR = C.c_void_p
NO_NODE = 2**32-1
SMALL = -(2**63), 2**63-1
OPCODE = {"base":0, "rate":1, "fee":2, "1":3, "100":4, "add":5, "subtract":6,
          "multiply":7, "divide":8, "USD_base":9}


class Rat(C.Structure):
    _fields_ = [("num", C.c_int64), ("den", C.c_int64)]


class Node(C.Structure):
    _fields_ = [(k, U32) for k in ("op", "lhs", "rhs")]


class Wire(C.Structure):
    _fields_ = [(k, U32) for k in ("source_handle", "source_node", "target_handle", "target_node")]


class Binding(C.Structure):
    _fields_ = [("base", Rat), ("param", Rat), ("unit", U32)]


class Trace(C.Structure):
    _fields_ = [("value", Rat), *((k, U32) for k in ("slot", "node", "from_slot", "from_node"))]


class Stats(C.Structure):
    _fields_ = [(k, U64) for k in ("nodes", "links", "used_bytes", "reserved_bytes")]


class NativeUnavailable(RuntimeError):
    pass


class NativeRangeError(ArithmeticError):
    pass


def library_path():
    if name := os.getenv("ANPM_ARENA_LIBRARY"):
        return Path(name)
    root = Path(__file__).resolve().parents[1]
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home()/".cache")))
    checkout = sha256(str(root).encode()).hexdigest()[:12]
    state = Path(os.getenv("ANPM_STATE_DIR", str(cache/"anpm"/checkout)))
    return state/"build-Release"/"libanpm_arena.so"


@lru_cache(maxsize=4)
def _load(path):
    try:
        lib = C.CDLL(str(path))
        lib.anpm_arena_abi_version.argtypes = []
        lib.anpm_arena_abi_version.restype = U32
        if lib.anpm_arena_abi_version() != 1:
            raise NativeUnavailable(f"Unknown C++ arena ABI in {path}")
        abi = {
            "clock_runs": (C.c_int, [PTR, C.POINTER(Binding), U32, C.POINTER(U64)]),
            "arena_create": (PTR, []),
            "arena_destroy": (None, [PTR]),
            "plan_destroy": (None, [PTR]),
            "arena_add": (C.c_int, [PTR, C.POINTER(Node), U32, C.POINTER(U32)]),
            "arena_stats": (C.c_int, [PTR, C.POINTER(Stats)]),
            "plan_stats": (C.c_int, [PTR, C.POINTER(Stats)]),
            "plan_create": (C.c_int, [PTR, C.POINTER(U32), U32, C.POINTER(Wire), U32, C.POINTER(PTR)]),
            "plan_run": (C.c_int, [PTR, C.POINTER(Binding), C.POINTER(Trace), U32, C.POINTER(U32), C.POINTER(U32)]),
        }
        for name, (result, args) in abi.items():
            fn = getattr(lib, "anpm_"+name)
            fn.argtypes, fn.restype = args, result
    except (AttributeError, OSError) as exc:
        raise NativeUnavailable(f"Could not load the C++ arena from {path}: {exc}") from exc
    return lib


def check(status):
    if status == 2:
        raise NativeRangeError("The calculation requires the arbitrary-precision executor")
    if status:
        raise ValueError(f"C++ arena rejected the numerical request (status {status})")


def _stats(fn, ptr):
    s = Stats()
    check(fn(ptr, C.byref(s)))
    return {name: getattr(s, name) for name, _ in s._fields_}


def rat(value):
    f = Fraction(value)
    if not SMALL[0] <= f.numerator <= SMALL[1] or f.denominator > SMALL[1]:
        raise NativeRangeError("Operand outside the native rational range")
    return Rat(f.numerator, f.denominator)


class NativeArena:
    """Append-only native graph storage. A handle belongs to this arena generation."""
    def __init__(self):
        self.lib = _load(library_path())
        self.ptr = self.lib.anpm_arena_create()
        if not self.ptr:
            raise NativeUnavailable("Could not allocate the native graph arena")
        self.handles = {}
        self.lock = RLock()

    def __del__(self):
        if getattr(self, "ptr", None):
            self.lib.anpm_arena_destroy(self.ptr)

    def stats(self):
        return _stats(self.lib.anpm_arena_stats, self.ptr)

    def add(self, contract, graph):
        key = (sha256(encode(contract)).digest(), *numeric_graph_bytes(graph))
        with self.lock:
            existing = self.handles.get(key)
            if existing is not None:
                return existing
            analyze(contract, graph)
            kind = family(contract)
            nodes = []
            for cell in graph["nodes"]:
                op = cell["op"]
                if op in FUNCTION:
                    name, (a,b) = op, cell["inputs"]
                else:
                    name = cell["value"] if op == "constant" else semantic_leaf(op, contract)
                    if name == "base" and kind == "USD":
                        name = "USD_base"
                    a = b = NO_NODE
                nodes.append(Node(OPCODE[name], a, b))
            handle = U32()
            check(self.lib.anpm_arena_add(self.ptr, (Node*len(nodes))(*nodes), len(nodes), C.byref(handle)))
            self.handles[key] = handle.value
            return handle.value

    def prepare(self, parts, links):
        # The caller validates admission and active certificates at the request boundary.
        paths = [(c, g) for _, c, g in parts]
        handles = tuple(self.add(c, g) for c, g in paths)
        return self._prepare_resolved(paths, links, handles)

    def _prepare_resolved(self, paths, links, handles):
        members = {contract_id(c):(c,g,h) for (c,g),h in zip(paths, handles)}
        wires, used = [], {}
        for link in links:
            if link.parent not in members or link.target not in members:
                continue
            c,g,source = members[link.parent]
            d,h,target = members[link.target]
            ports = numeric_ports(link,c,g,d,h)
            if ports:
                a,b = ports
                wires.append(Wire(source,a,target,b))
                used[link.parent,a,link.target,b] = link
        ptr = PTR()
        check(self.lib.anpm_plan_create(self.ptr, (U32*len(handles))(*handles), len(handles),
              (Wire*len(wires))(*wires), len(wires), C.byref(ptr)))
        return NativePlan(self, ptr, paths, used)


class NativePlan:
    def __init__(self, arena, ptr, paths, links):
        self.arena, self.ptr, self.links = arena, ptr, links
        self.ids = [contract_id(c) for c,_ in paths]
        self.units = [family(c) for c,_ in paths]
        # The trace needs an output slot and an arithmetic-node mask per call.
        # Retaining the decoded DAG here would duplicate the arena instructions.
        self.outputs = tuple(g["output"] for _, g in paths)
        self.arithmetic = tuple(sum(1 << i for i, n in enumerate(g["nodes"]) if n["op"] in FUNCTION)
                                for _, g in paths)
        self.capacity = sum(len(g["nodes"]) for _,g in paths)

    def __del__(self):
        if getattr(self, "ptr", None):
            self.arena.lib.anpm_plan_destroy(self.ptr)

    def stats(self):
        return _stats(self.arena.lib.anpm_plan_stats, self.ptr)

    def bind(self, bindings):
        return BoundRun(self, bindings)

    def run(self, bindings):
        run = self.bind(bindings)
        run.execute()
        return run.results()


class BoundRun:
    """One request owns its bindings, output buffers and values. Plans are immutable."""
    def __init__(self, plan, bindings):
        self.plan = plan
        if len(bindings) != len(plan.ids):
            raise ValueError("Wrong number of bindings for the native plan")
        self.units = []
        unit_ids = {"USD":1}
        inputs = []
        for kind,b in zip(plan.units,bindings):
            default = "USD" if kind == "USD" else None
            unit = b.get("unit",default)
            unit = "USD" if unit == "dollars" else unit
            if not isinstance(unit,str) or not unit or kind == "USD" and unit != "USD":
                raise ValueError("Missing or incompatible quantity unit")
            self.units.append(unit)
            param = b["parameter"] if kind == "USD" else b["rate"]
            inputs.append(Binding(rat(b["base"]), rat(param), unit_ids.setdefault(unit,len(unit_ids)+1)))
        self.inputs = (Binding*len(inputs))(*inputs)
        self.events = (Trace*plan.capacity)()
        self.count, self.operations = U32(), U32()
        self.complete = False

    def execute(self):
        self.complete = False
        check(self.plan.arena.lib.anpm_plan_run(self.plan.ptr,self.inputs,self.events,len(self.events),
                                                C.byref(self.count),C.byref(self.operations)))
        self.complete = True

    def clock_runs(self, repetitions):
        if not 0 < repetitions < 2**32:
            raise ValueError("Invalid repeat count")
        elapsed = U64()
        check(self.plan.arena.lib.anpm_clock_runs(self.plan.ptr,self.inputs,repetitions,C.byref(elapsed)))
        return elapsed.value

    def results(self):
        if not self.complete:
            raise ValueError("No completed native execution")
        out = [dict(node_values={},executed_nodes=[],operations=0,reused=[]) for _ in self.plan.ids]
        for i in range(self.count.value):
            ev = self.events[i]
            slot, node = ev.slot, ev.node
            value = Fraction(ev.value.num,ev.value.den)
            row = out[slot]
            row["node_values"][node] = value
            row["executed_nodes"].append(node)
            if ev.from_slot != NO_NODE:
                source, target = self.plan.ids[ev.from_slot], self.plan.ids[slot]
                link = self.plan.links[source,ev.from_node,target,node]
                row["reused"].append(dict(parent=source,target=target,role=link.role,source_node=ev.from_node,
                    target_node=node,source_id=f"{source}/{ev.from_node}",target_id=f"{target}/{node}",
                    value=str(value),unit=self.units[slot] if link.output_type=="quantity" else "ratio"))
            elif self.plan.arithmetic[slot] & (1 << node):
                row["operations"] += 1
        for row, output in zip(out, self.plan.outputs):
            row["value"] = row["node_values"][output]
        return out


class ResidentPlans:
    """One arena per RAM store. Retain a bounded set of plans for previously seen execution orders."""
    def __init__(self):
        self.arena = NativeArena()
        self.plans = {}
        self.lock = RLock()

    def execute(self, parts, links):
        paths = [(c, g) for _, c, g in parts]
        handles = tuple(self.arena.add(c, g) for c, g in paths)
        key = (handles, tuple(links))
        with self.lock:
            plan = self.plans.pop(key, None)
            reused = plan is not None
            if plan is None:
                plan = self.arena._prepare_resolved(paths, links, handles)
            self.plans[key] = plan
            if len(self.plans) > 32:
                del self.plans[next(iter(self.plans))]
        return plan.run([b for b,_,_ in parts]), reused


_residents = WeakKeyDictionary()
_residents_lock = RLock()


def run_resident(store, ordered_parts, by_target):
    from moc_context_links import resolve
    contracts = {contract_id(c):c for _,c,_ in ordered_parts}
    # The checkpoint store publishes its active set under atomic replacement. Start
    # a request with verified certificates, then pin the selected immutable plan.
    links = []
    for target,c in contracts.items():
        for link in by_target.get(target, ()):
            other = contracts.get(link.parent)
            if other and resolve(store.path,other,link.role,c,link.input_type,link.output_type):
                links.append(link)
    with _residents_lock:
        resident = _residents.get(store)
        if resident is None:
            resident = _residents[store] = ResidentPlans()
    return resident.execute(ordered_parts, links)


def resident_stats(store):
    """Native capacities for this process and store, separate from its checkpoint index."""
    with _residents_lock:
        resident = _residents.get(store)
    if resident is None:
        return None
    with resident.lock:
        arena = resident.arena.stats()
        plans = [plan.stats() for plan in resident.plans.values()]
    return dict(nodes=arena["nodes"],arena_used=arena["used_bytes"],arena_reserved=arena["reserved_bytes"],
                plans=len(plans),plan_used=sum(p["used_bytes"] for p in plans),
                plan_reserved=sum(p["reserved_bytes"] for p in plans))
