"""Interpret immutable, qualified arithmetic directly from ANPM's packed helper bank."""
from collections.abc import Sequence
import ctypes as C
from functools import lru_cache
from hashlib import sha256
import sys
from weakref import proxy

from moc_context_links import contract_id, resolve
from moc_dendrite_numeric import PREFIX, family, semantic_leaf
from moc_graph_codec import EXPRESSION, NAMES
from moc_native_arena import (Binding, BoundRun, NativeUnavailable, Node, PTR, Trace, U32, U64,
                              _load, check, library_path)
from moc_ram import Resident, encode, executable_fields

BYTE = C.c_uint8


class _View(C.Structure):
    _fields_ = [(k, U32) for k in ("row","qualified","logical_count","output","node_bytes","edge_bytes","arithmetic_mask")] + [("data", PTR)]


class _Call(C.Structure):
    _fields_ = [("row", U32), ("kind", U32)]


class _Wire(C.Structure):
    _fields_ = [(k,U32) for k in ("source","source_node","target","target_node","roles")]


@lru_cache(maxsize=4)
def _library(path):
    lib = _load(path)
    key = C.c_char_p
    abi = {
        "open": (C.c_int, [key,C.c_size_t,C.POINTER(PTR)]),
        "close": (None,[PTR]),
        "capacity": (C.c_size_t,[PTR]),
        "scratch": (C.c_size_t,[]),
        "lookup": (C.c_int,[PTR,C.c_size_t,key,C.POINTER(_View),C.POINTER(U32)]),
        "node": (C.c_int,[PTR,C.c_size_t,U32,U32,C.POINTER(Node)]),
    }
    args = [PTR,C.c_size_t,C.POINTER(_Call),U32,C.POINTER(_Wire),U32,C.POINTER(Binding),C.POINTER(Trace),U32]
    abi["run"] = (C.c_int,[*args,C.POINTER(U32),C.POINTER(U32),C.POINTER(U32)])
    abi["clock"] = (C.c_int,[*args,U32,C.POINTER(U64)])
    try:
        for name, (result, params) in abi.items():
            fn = getattr(lib, "anpm_direct_"+name)
            fn.argtypes, fn.restype = params, result
    except AttributeError as exc:
        raise NativeUnavailable("Rebuild the native arithmetic library for direct helper execution") from exc
    return lib


class _Owner:
    __slots__ = ("lib", "ptr", "size")
    def __init__(self, blob):
        self.lib = _library(library_path())
        self.size = len(blob)
        self.ptr = PTR()
        check(self.lib.anpm_direct_open(blob,len(blob),C.byref(self.ptr)))

    def __del__(self):
        if getattr(self, "ptr", None):
            self.lib.anpm_direct_close(self.ptr)


class _Nodes(Sequence):
    """A request-local logical view. Holding the owner pins its packed bytes."""
    __slots__ = ("owner", "row", "count", "mask", "digest", "signatures")
    def __init__(self, owner, view, key):
        self.owner, self.row, self.count = owner, view.row, view.logical_count
        self.mask, self.digest, self.signatures = view.arithmetic_mask, key, {}

    def __len__(self):
        return self.count

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(self.count))]
        if i < 0:
            i += self.count
        if not 0 <= i < self.count:
            raise IndexError(i)
        out = Node()
        check(self.owner.lib.anpm_direct_node(self.owner.ptr,self.owner.size,self.row,i,C.byref(out)))
        op = NAMES[out.op]
        if op in ("1", "100"):
            return dict(op="constant",value=op,inputs=[])
        return dict(op=op,inputs=[out.lhs,out.rhs] if 4 <= out.op <= 7 else [])


def logical_nodes(value):
    return isinstance(value,_Nodes)


class _Record(dict):
    """The paired serving path only asks for graph and qualification."""
    def __missing__(self, key):
        if key == "program":
            return [node["op"] for node in self["graph"]["nodes"]]
        raise KeyError(key)

    def get(self, key, default=None):
        return self[key] if key == "program" else super().get(key,default)


class DirectImage:
    """An immutable generation. Closing it releases this handle; outstanding views remain valid."""
    __slots__ = ("_owner",)
    def __init__(self, blob):
        self._owner = _Owner(blob)

    def close(self):
        self._owner = None

    def lookup_execution(self, contract):
        return self.lookup_execution_id(sha256(encode(contract)).digest())

    def lookup_execution_id(self, key):
        if isinstance(key,str):
            key = bytes.fromhex(key)
        if not isinstance(key,bytes) or len(key) != 32:
            raise ValueError("A contract digest requires exactly 32 bytes")
        owner=self._owner
        if owner is None:
            raise ValueError("Closed generation")
        view, found = _View(), U32()
        check(owner.lib.anpm_direct_lookup(owner.ptr,owner.size,key,C.byref(view),C.byref(found)))
        if not found.value:
            return None
        if view.logical_count:
            graph=dict(nodes=_Nodes(owner,view,key),schema=EXPRESSION,output=view.output)
            return _Record(graph=graph,numeric_qualified=True)
        # Grounded and clarification dialects retain their existing decoders.
        n=view.node_bytes
        raw=C.string_at(view.data,n+view.edge_bytes)
        record=Resident(b"" if n else raw,raw[:n],raw[n:] if n else b"",bool(view.qualified))
        return dict(**executable_fields(record), numeric_qualified=record.numeric_qualified)

    def owns_graph(self, graph):
        nodes=graph.get("nodes") if graph else None
        return isinstance(nodes,_Nodes) and nodes.owner is self._owner

    def stats(self):
        o=self._owner
        # CDLL/functions and Python code are process-shared. The original Python
        # bytes object is not retained once the image constructor returns.
        return dict(requested_bytes=o.size,usable_bytes=o.lib.anpm_direct_capacity(o.ptr),
                    python_owned_bytes=sum(sys.getsizeof(v) for v in (self,o,o.ptr,o.size)),
                    scratch_bytes=o.lib.anpm_direct_scratch(),plan_bytes=0)

    def ports(self, link, c, g, d, h):
        if not self.owns_graph(g) or not self.owns_graph(h) or not link.role.startswith(PREFIX):
            return None
        try:
            if g["nodes"].digest.hex()!=contract_id(c) or h["nodes"].digest.hex()!=contract_id(d):
                return None
            a,b,shape=link.role[len(PREFIX):].split(".")
            ai,bi=int(a),int(b)
            if a!=str(ai) or b!=str(bi) or not 0<=ai<len(g["nodes"]) or not 0<=bi<len(h["nodes"]):
                return None
            s,sroles,swork=_signature(c,g,ai)
            t,troles,twork=_signature(d,h,bi)
            if (s!=shape or t!=shape or not swork or not twork or not sroles or sroles!=troles
                or (family(c)=="USD" and family(d)!="USD" and "base" in sroles)
                or link.input_type!=",".join(sorted(sroles)) or link.output_type!=("quantity" if sroles & {"base","fee"} else "ratio")
                or link.parent!=contract_id(c) or link.target!=contract_id(d)):
                return None
            return ai,bi
        except (IndexError, KeyError, TypeError, ValueError):
            return None

    def prepare(self, ordered_parts, by_target, path):
        return _Prepared(self,ordered_parts,by_target,path)

    def run_direct(self, ordered_parts, by_target, path):
        return self.prepare(ordered_parts,by_target,path).run(), False


def _signature(contract, graph, output):
    # Match the signed certificate's structural fingerprint, preserving all
    # ordered operands and leaf roles. Cache only during this particular check.
    nodes=graph["nodes"]
    seen=nodes.signatures
    for i in range(len(seen),output+1):
        node=nodes[i]
        op=node["op"]
        if node["inputs"]:
            (left,lr,_),(right,rr,_)=(seen[j] for j in node["inputs"])
            shape=(op,left,right)
            roles=lr|rr
        elif op=="constant":
            shape=(op,node["value"])
            roles=frozenset()
        else:
            role=semantic_leaf(op,contract)
            shape=("slot",role)
            roles=frozenset([role])
        seen[i]=(sha256(encode(shape)).hexdigest(),roles,bool(node["inputs"]))
    return seen[output]


class _Prepared:
    """Bindings and wires are local to this request. No cached or expanded instruction plans."""
    def __init__(self,image,parts,by_target,path):
        self.owner=image._owner
        if not 1 <= len(parts) <= 32 or not all(image.owns_graph(g) for _,_,g in parts):
            raise ValueError("Direct request requires between one and 32 eligible roots in this generation")
        self.ids=[contract_id(c) for _,c,_ in parts]
        self.units=[family(c) for _,c,_ in parts]
        self.outputs=[g["output"] for _,_,g in parts]
        if any(key != g["nodes"].digest.hex() for key,(_,_,g) in zip(self.ids,parts)):
            raise ValueError("The graph digest and bound contract disagree")
        self.arithmetic=[g["nodes"].mask for _,_,g in parts]
        self.capacity=sum(len(g["nodes"]) for _,_,g in parts)
        self.links={}
        calls, wires=[],[]
        for ti,(_,target,graph) in enumerate(parts):
            kind=(0 if self.units[ti]=="quantity" else 2 if target["operation"]=="flat_fee" else 1)
            calls.append(_Call(graph["nodes"].row,kind))
            for link in by_target.get(self.ids[ti],()):
                for si in range(ti-1,-1,-1):
                    if self.ids[si]!=link.parent or self.ids[ti]==self.ids[si]:
                        continue
                    _,source,srcgraph=parts[si]
                    if not resolve(path,source,link.role,target,link.input_type,link.output_type):
                        continue
                    ports=image.ports(link,source,srcgraph,target,graph)
                    if ports:
                        a,b=ports
                        mask=sum({"base":1,"rate":2,"fee":4}[k] for k in link.input_type.split(","))
                        wires.append(_Wire(si,a,ti,b,mask))
                        self.links[self.ids[si],a,self.ids[ti],b]=link
        self.calls=(_Call*len(calls))(*calls)
        self.wires=(_Wire*len(wires))(*wires)
        self.bound=BoundRun(proxy(self),[b for b,_,_ in parts])
        self.descents=U32()

    def buffer_bytes(self):
        return sum(C.sizeof(v) for v in (self.calls,self.wires,self.bound.inputs,
                   self.bound.events,self.bound.count,self.bound.operations,self.descents))

    def _args(self):
        o=self.owner
        return (o.ptr,o.size,self.calls,len(self.calls),self.wires,len(self.wires),self.bound.inputs,
                self.bound.events,self.capacity)

    def run(self):
        b=self.bound
        b.complete=False
        check(self.owner.lib.anpm_direct_run(*self._args(),C.byref(b.count),C.byref(b.operations),C.byref(self.descents)))
        b.complete=True
        return b.results()

    def clock_runs(self, repetitions):
        if not 0 < repetitions < 2**32:
            raise ValueError("Invalid repeat count")
        ns=U64()
        check(self.owner.lib.anpm_direct_clock(*self._args(),repetitions,C.byref(ns)))
        return ns.value
