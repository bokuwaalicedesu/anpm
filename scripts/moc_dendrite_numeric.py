"""Discover and consume typed common subexpressions in admitted numerical pathways."""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from functools import lru_cache
import json
import fcntl

from moc_graph_codec import pack_graph, unpack_graph
from moc_context_links import contract_id, inventory, reference, remember, resolve, publish_active
from moc_ram import encode, ensure_dir, numeric_receipt_qualified
from moc_teacher_graph import FUNCTION, SCHEMA, expected_coefficients, polynomial


PROBES = ((17,11),(73,19),(0,21),(53,0),(49,100),(Fraction(37,2),Fraction(15,2)))
PREFIX = "expr.v1."


@dataclass
class Port:
    shape: str
    roles: frozenset
    kind: str
    ancestors: frozenset
    work: int


def family(c):
    domain, op, args = c.get("domain"),c.get("operation"),c.get("arguments")
    if (domain=="percentage_change" and op in {"remaining","increased_final","amount_lost"}
            and args==["base quantity","percent rate","unit"]):
        return "quantity"
    if domain=="purchase_adjustment" and args==["amount",{"discount":"percentage","flat_fee":"fee"}.get(op)] and op in {"discount","flat_fee"}:
        return "USD"
    raise ValueError("No numeric port types declared for this contract")


def semantic_leaf(op,c):
    if op=="base":
        return "base"
    if c["domain"]=="purchase_adjustment" and op=="parameter":
        return "fee" if c["operation"]=="flat_fee" else "rate"
    if c["domain"]=="percentage_change" and op=="rate":
        return "rate"
    raise ValueError("Unbound numeric source")


def numeric_graph_bytes(graph):
    nodes = graph["nodes"]
    if graph["schema"] != SCHEMA or not 1 <= len(nodes) <= 32 or graph["output"] != len(nodes) - 1:
        raise ValueError("Unsupported graph")
    if not isinstance(nodes,list):
        # The reference verifier needs concrete bytecode only when the caller
        # explicitly selects it, exceeds the native range, or mixes generations.
        from moc_sleep_direct import logical_nodes
        if logical_nodes(nodes):
            nodes=list(nodes)
            graph={**graph,"nodes":nodes}
    return pack_graph(graph, [node["op"] for node in nodes])


def analyze(c,graph):
    codes, edges = numeric_graph_bytes(graph)
    return _verified_plan(encode(c), codes, edges)


@lru_cache(maxsize=512)
def _verified_plan(contract_bytes, codes, edges):
    c, graph = json.loads(contract_bytes), unpack_graph(codes, edges)
    family(c)
    nodes=graph["nodes"]
    sites, trees, sizes = [], [], []
    for i,n in enumerate(nodes):
        op, refs=n["op"],n["inputs"]
        if op in FUNCTION:
            if len(refs)!=2 or any(type(j)!=int or not 0<=j<i for j in refs):
                raise ValueError("Invalid ordered operands")
            a,b=(sites[j] for j in refs)
            roles=a.roles|b.roles
            ancestors=frozenset(refs)|a.ancestors|b.ancestors
            shape=(op,a.shape,b.shape)
            size=1+sum(sizes[j] for j in refs)
            if size>256:
                raise ValueError("Symbolic proof budget exceeded")
            tree=(op,trees[refs[0]],trees[refs[1]])
            kind="quantity" if roles & {"base","fee"} else "ratio"
        elif refs:
            raise ValueError("Unexpected source operands")
        elif op=="constant" and n.get("value") in {"1","100"}:
            tree=shape=(op,n["value"])
            roles,ancestors,kind,size=frozenset(),frozenset(),"scalar",1
        else:
            role=semantic_leaf(op,c)
            shape=("slot",role)
            tree=("rate" if role=="fee" else role,)
            roles,ancestors,kind,size=frozenset([role]),frozenset(),role,1
        sites.append(Port(sha256(encode(shape)).hexdigest(),roles,kind,ancestors,
                          sum(nodes[j]["op"] in FUNCTION for j in ancestors)+(op in FUNCTION)))
        trees.append(tree)
        sizes.append(size)
    operation=c["operation"]
    expected=({(1,0):Fraction(1),(0,1):Fraction(1)} if operation=="flat_fee" else
              expected_coefficients("remaining" if operation=="discount" else operation))
    if {k:v for k,v in polynomial(trees[-1]).items() if v}!=expected:
        raise ValueError("Complete graph fails the admitted operation's polynomial identity")
    if len(sites[-1].ancestors)+1!=len(sites):
        raise ValueError("Unreachable graph node")
    return sites


def values(graph,c,base,param):
    result=[]
    for n in graph["nodes"]:
        op=n["op"]
        if op in FUNCTION:
            value=FUNCTION[op](*(result[j] for j in n["inputs"]))
        elif op=="constant":
            value=Fraction(n["value"])
        else:
            value=Fraction(base if semantic_leaf(op,c)=="base" else param)
        result.append(value)
    return result


def trusted(row):
    return numeric_receipt_qualified(row.get("provenance", {}))


def make_link(a,ai,b,bi,site):
    role=f"{PREFIX}{ai}.{bi}.{site.shape}"
    inputs=",".join(sorted(site.roles))
    return reference(a,role,b,inputs,site.kind)


def numeric_ports(link,parent_contract,parent_graph,target_contract,target_graph):
    if not link.role.startswith(PREFIX):
        return None
    try:
        a,b,shape=link.role[len(PREFIX):].split(".")
        ai,bi=int(a),int(b)
        s,t=analyze(parent_contract,parent_graph),analyze(target_contract,target_graph)
        if (ai<0 or bi<0 or not s[ai].work or s[ai].shape!=t[bi].shape or s[ai].shape!=shape
            or (family(parent_contract)=="USD" and family(target_contract)!="USD" and "base" in s[ai].roles)
            or make_link(parent_contract,ai,target_contract,bi,s[ai])!=link):
            return None
        return ai,bi
    except (KeyError,TypeError,IndexError,ValueError,ArithmeticError):
        return None


def discover_numeric(store, check=lambda: None):
    """Index by structural hash and publish certified numeric dendrites (C++20 libanpm_sleep.so)."""
    import ctypes as C
    import os
    from pathlib import Path
    from moc_native_sleep import (
        ANPM_SLEEP_ERR_FOREGROUND,
        ANPM_SLEEP_ERR_LOW_MEMORY,
        SLEEP_CHECK_FN,
        lib as _sleep_lib,
        raise_sleep,
        take_json as _sleep_take_json,
    )
    from moc_ram_guard import LowMemoryError

    captured = []

    @SLEEP_CHECK_FN
    def cb(_ctx):
        try:
            check()
            return 0
        except LowMemoryError as exc:
            captured.append(exc)
            return ANPM_SLEEP_ERR_LOW_MEMORY
        except Exception as exc:
            captured.append(exc)
            return ANPM_SLEEP_ERR_FOREGROUND

    root = Path(getattr(store, "path", store)).expanduser().resolve()
    out = C.c_void_p()
    rc = _sleep_lib().anpm_dendrite_discover_numeric(os.fsencode(root), cb, None, C.byref(out))
    if captured:
        raise captured[0]
    if rc != 1:
        raise_sleep(rc, ValueError)
    return _sleep_take_json(out)


def _discover_locked(store,check):
    result={k:[] for k in ("candidates","registered","existing","rejected")}
    chosen=[]
    records,sites,matching={},{},defaultdict(list)
    for row in store.iter_records():
        check()
        c,graph=row["contract"],row.get("graph")
        if not graph or graph.get("schema")!=SCHEMA:
            continue
        key=contract_id(c)
        try:
            if not trusted(row):
                raise ValueError("Missing teacher qualification")
            ports=analyze(c,graph)
        except (KeyError,TypeError,ValueError,ArithmeticError) as exc:
            result["rejected"].append({"contract":key,"reason":str(exc)})
            continue
        sites[key]=ports
        records[key]=(c,graph)
        for i,p in enumerate(ports):
            if p.work and p.roles:
                matching[p.shape].append((family(c)=="USD",key,i))
    choices=defaultdict(list)
    for group in matching.values():
        group.sort()
        _,src,ai=group[0]
        for _,dst,bi in group[1:]:
            if src!=dst:
                choices[dst].append((sites[dst][bi].work,bi,src,ai))
    for dst,options in sorted(choices.items()):
        occupied=set()
        for _,bi,src,ai in sorted(options,key=lambda o:(-o[0],o[1],o[2],o[3])):
            check()
            ps=sites[dst][bi]
            if bi in occupied:
                continue
            c,g=records[src]
            d,h=records[dst]
            link=make_link(c,ai,d,bi,ps)
            if numeric_ports(link,c,g,d,h) is None:
                continue
            occupied.add(bi)
            occupied.update(ps.ancestors)
            evidence=dict(source_id=src,source_node=ai,target_id=dst,target_node=bi,role=link.role,
                          input_type=link.input_type,output_type=link.output_type,signature=ps.shape,
                          checks=len(PROBES),arithmetic_nodes=ps.work)
            result["candidates"].append(evidence)
            if any(values(g,c,x,y)[ai]!=values(h,d,x,y)[bi] for x,y in PROBES):
                result["rejected"].append({**evidence,"reason":"Changed bindings disagree"})
                continue
            existed=resolve(store.path,c,link.role,d,link.input_type,link.output_type)
            if not existed:
                remember(store.path,c,link.role,d,link.input_type,link.output_type)
            chosen.append(link)
            result["existing" if existed else "registered"].append(evidence)
    check()
    result["superseded"]=publish_active(store.path,chosen)
    result["graphs_checked"]=len(records)
    return result


@lru_cache(maxsize=16)
def _registered(path, device, inode, changed):
    result=defaultdict(list)
    for link in inventory(path)[0]:
        if link.role.startswith(PREFIX):
            result[link.target].append(link)
    return result


class NumericalRequest:
    """Reuse a proven value only within this request and with identical typed bindings."""
    def __init__(self,store):
        self.store=store
        try:
            st=(store.path/"context-links").stat()
            self.by_target=_registered(store.path,st.st_dev,st.st_ino,st.st_ctime_ns)
        except FileNotFoundError:
            self.by_target={}
        self.available={}

    def evaluate(self,contract,bindings):
        key=contract_id(contract)
        row=self.store.lookup_execution(contract)
        if not row or not row['numeric_qualified']:
            raise ValueError("An admitted teacher graph is required")
        graph=row["graph"]
        ports=analyze(contract,graph)
        base=Fraction(bindings["base"])
        param=Fraction(bindings["parameter"] if contract["domain"]=="purchase_adjustment" else bindings["rate"])
        currency=family(contract)
        unit=bindings.get("unit","USD" if currency=="USD" else None)
        if not unit or currency=="USD" and unit not in ("USD","dollars"):
            raise ValueError("Missing or incompatible quantity unit")
        unit="USD" if unit=="dollars" else unit
        env={"base":base,"rate":param,"fee":param}
        def operands(site):
            return (unit if site.roles & {"base","fee"} else "",tuple((r,env[r]) for r in sorted(site.roles)))
        switches={}
        for link in self.by_target.get(key,()):
            try:
                a,b,_=link.role[len(PREFIX):].split(".")
                ai,bi=int(a),int(b)
                if not 0<=bi<len(ports):
                    continue
                bound=self.available.get((link.parent,ai,operands(ports[bi])))
                if bound is None:
                    continue
                val,other,original=bound
                if (numeric_ports(link,other,original,contract,graph)==(ai,bi) and
                    resolve(self.store.path,other,link.role,contract,link.input_type,link.output_type)):
                    switches[bi]=(link,ai,val)
            except (ValueError,KeyError):
                continue
        done,transfers={},[]
        operations=0
        def visit(i):
            nonlocal operations
            if i in done:
                return done[i]
            n=graph["nodes"][i]
            op=n["op"]
            if i in switches:
                link,ai,value=switches[i]
                transfers.append(dict(parent=link.parent,target=key,role=link.role,source_node=ai,target_node=i,
                    source_id=f"{link.parent}/{ai}",target_id=f"{key}/{i}",value=str(value),
                    unit=unit if ports[i].kind=="quantity" else "ratio"))
            elif op in FUNCTION:
                value=FUNCTION[op](*(visit(j) for j in n["inputs"]))
                operations+=1
            elif op=="constant":
                value=Fraction(n["value"])
            else:
                value=env[semantic_leaf(op,contract)]
            done[i]=value
            if ports[i].work:
                self.available[(key,i,operands(ports[i]))]=(value,contract,graph)
            return value
        value=visit(graph["output"])
        return {"value":value,"operations":operations,"reused":transfers,"executed_nodes":list(done),"node_values":done}
