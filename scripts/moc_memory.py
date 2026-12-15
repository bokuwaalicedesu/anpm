"""Read ANPM admission records and project their exact program order into a graph."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
import hashlib
import json
import re
from pathlib import Path
import sqlite3

from moc_admission import canonical
from moc_ram import pack_graph
from moc_context_layers import ContextIndex


@dataclass
class Record:
    contract: dict
    program: list
    provenance: dict
    observed: dict = field(default_factory=dict)

    graph: dict | None = None
    scene: dict | None = None  # Decoded visual inspection of a separate ASG1 operand file.

    decoded: dict | None = field(default=None, init=False, repr=False)
    _decoded_parents: list = field(default_factory=list, init=False, repr=False)

    def __post_init__(self):
        if (not isinstance(self.contract, dict) or not isinstance(self.contract.get("domain"), str)
                or not self.contract["domain"] or not isinstance(self.program, list) or not self.program
                or not all(isinstance(op, str) and op for op in self.program)
                or not isinstance(self.provenance, dict)):
            raise ValueError("Invalid procedure record")
        if self.graph is not None:
            pack_graph(self.graph, self.program)
        if self.scene is not None or self.graph is not None:
            return
        domain = self.contract["domain"]
        decoder = None
        if self.contract.get("policy") in ("discrete-integer-language.v1", "duration-remainder.v1", "typed-two-port.v1", "fixed-factor.v1", "three-port-expression.v1", "typed-rate-clause-set.v1"):
            from moc_numeric_graph_view import decode_component as decoder
        elif self.contract.get("policy") in ("event-order.v1", "event-language.v1"):
            from moc_event_graph_view import decode_component as decoder
        elif self.contract.get("policy") == "actor-projection.v1":
            from moc_role_graph_view import decode_component as decoder
        elif domain in ("basic_math", "basic_economics", "python_coding"):
            from moc_goods_graph_view import decode_component as decoder
        elif domain in ("capacity_comparison", "capacity_wording", "explanation_boundary"):
            from moc_concept_graph_view import decode_component as decoder
        try:
            self.decoded = decoder(self.contract, self.program) if decoder else None
            if self.decoded is None:
                if not any(re.fullmatch(r"[A-Fa-f0-9]{64}", x) for x in self.program):
                    return
                raise ValueError("This record contains a storage reference with no registered operation decoder.")
            self._decoded_parents = [[] for _ in self.decoded["nodes"]]
            for edge in self.decoded["edges"]:
                self._decoded_parents[edge["target"]].append(edge["source"])
        except ValueError as exc:
            self.decoded = dict(title=human(self.contract.get("operation", domain)),
                                summary="The stored fields could not be decoded.", error=str(exc), nodes=[], edges=[])
            self._decoded_parents = []

    @property
    def step_count(self):
        return len(self.decoded["nodes"]) if self.decoded is not None else len(self.program)

    def step_name(self, i):
        return self.decoded["nodes"][i]["op"] if self.decoded is not None else self.program[i]

    def parents(self, i):
        if self.decoded is not None:
            return self._decoded_parents[i]
        if self.graph is not None:
            return self.graph["nodes"][i]["inputs"]
        return [i - 1] if i else []

    @property
    def key(self):
        return hashlib.sha256(canonical(self.contract).encode()).hexdigest()

    @property
    def title(self):
        if self.scene is not None:
            return self.scene["title"]
        if self.decoded is not None:
            return self.decoded["title"]
        c = self.contract
        if self.graph and self.graph["schema"] == "anpm.grounded-dag.v1":
            return human(c.get("operation", c["domain"]))
        if c["domain"] == "calendar":
            return f"{human(c.get('reference', 'day'))} · {human(c.get('format', 'date'))}"
        if "source_unit" in c and "target_unit" in c:
            return f"°{c['source_unit']} to °{c['target_unit']} · {human(c.get('format', 'result'))}"
        if c["domain"] == "percentage_change":
            operation = c.get("operation", c["domain"])
            return {"amount_lost": "Amount lost", "remaining": "Remaining after loss",
                    "increased_final": "Total after increase"}.get(operation, human(operation))
        return human(c.get("operation", c.get("format", c["domain"])))


OP_LABELS = {
    "whole": "Whole measure",
    "per_unit": "Measure per counted unit",
    "share": "Selected fraction",
    "scale_to_fahrenheit": "Scale by 9/5",
    "add_fahrenheit_offset": "Add the 32-degree offset",
    "remove_fahrenheit_offset": "Subtract the 32-degree offset",
    "scale_to_celsius": "Scale by 5/9",
    "render_temperature": "Format the temperature",
    "render_conversion_work": "Explain the conversion",
    "render_quantity_work": "Show the quantity and working",
    "percent_to_fraction": "Convert percent to fraction",
    "multiply_base": "Multiply by the base",
    "subtract_change": "Subtract the change",
    "add_change": "Add the change",
}


def human(name):
    return str(name).replace("_", " ").capitalize()


def live_records(path):
    """A missing store or an existing empty SQLite file represents zero admissions."""
    path = path.resolve()
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='procedures'").fetchone():
            return []
        return [Record(*(json.loads(value) for value in row)) for row in
                db.execute("SELECT contract, program, provenance FROM procedures ORDER BY contract")]


def export_records(path):
    data = json.loads(path.read_bytes())
    if data.get("schema") != "anpm.admission-snapshot.v1" or not isinstance(data.get("rows"), list):
        raise ValueError("Unsupported admissions snapshot")
    return [Record(**row) for row in data["rows"]]


def from_traces(traces):
    result = {}
    for run in traces:
        gate = run.get("admission", {})
        decision = gate.get("decision")
        if decision not in ("admitted", "hit"):
            continue
        program = run["program"] if decision == "hit" else run["candidate_program"]
        observed = {s["name"]: s["details"] for s in run["stages"] if s["name"] in program}
        provenance = {k: v for k, v in gate.items() if k not in ("decision", "contract")}
        record = Record(gate["contract"], program, provenance,
                        {"decision": decision, "request_id": run["id"], "operations": observed})
        if record.key in result and result[record.key].program != program:
            raise ValueError("Trace contains conflicting programs for one admission contract")
        if decision == "hit" or record.key not in result:
            result[record.key] = record
    return list(result.values())


def paired_records(path):
    data = json.loads(path.read_bytes())
    if data.get("status") != "complete":
        raise ValueError("Pair experiment is incomplete")
    records = from_traces(side["trace"] for row in data["cases"] for side in (row["baseline"], row["candidate"]))
    if len(records) != data["state"]["after_second"]["procedures"]:
        raise ValueError("Trace admissions disagree with the recorded database count")
    return records


def calendar_records(path):
    return from_traces(item["run"] for item in json.loads(path.read_bytes())["samples"])


def op_types(record, op):
    trace = record.observed.get("operations", {}).get(op, {})
    if "input_type" in trace and "output_type" in trace:
        return trace["input_type"], trace["output_type"], "Recorded operation trace"
    if record.graph is not None:
        if record.contract["domain"] == "clarification":
            from moc_clarification import SIGNATURES
            inputs, output = SIGNATURES[op]
            return ", ".join(inputs) or "Current request evidence", output, "Clarification operation"
        if record.graph["schema"] == "anpm.grounded-dag.v1":
            from moc_grounded_ops import CODEC_OPS
            inputs, output = CODEC_OPS[op]
            return ", ".join(inputs) or "Request binding", output, "Typed operation signature"
        if op in ("base", "rate", "parameter", "whole", "per_unit", "share"):
            return "Request binding", "Rational quantity", "Compiled numerical node"
        if op == "constant":
            return "Stored literal", "Rational quantity", "Compiled numerical node"
        return "Two ordered operand edges", "Rational quantity", "Compiled numerical node"
    domain = record.contract["domain"]
    types = {}
    if domain == "calendar":
        from moc_core import TYPES as types
    elif domain == "temperature_conversion":
        import moc_temperature
        if record.contract.get("bank") == moc_temperature.BANK:
            types = {**moc_temperature.TYPES,
                     **{key: ("source and converted temperature", "text")
                        for key in ("render_conversion_work", "render_temperature")}}
    elif domain == "percentage_change":
        import moc_percentage
        if record.contract.get("bank") == moc_percentage.BANK:
            types = moc_percentage.TYPES
    if op in types:
        return (*types[op], "Installed operation definition")
    return None


@dataclass
class Node:
    key: str
    kind: str
    title: str
    domain: str
    record: Record | None = None
    index: int | None = None


@dataclass(frozen=True)
class Dendrite:
    link: object
    sender: str
    receiver: str
    policy: dict | None = None
    input_ports: tuple = ()
    expression: str | None = None
    planner: bool = False

    @property
    def key(self):
        return hashlib.sha256(self.link.pack()).hexdigest()

    @property
    def at_ports(self):
        return self.sender != self.link.parent

    @property
    def title(self):
        if self.planner:
            return "Selected oat quantity to retail subtotal"
        if self.expression:
            return f"Shared {self.expression} · {self.key[:5]}"
        if self.link.role == "evaluate":
            # Many wording records can call the same target with identical port
            # types. Keep the focused connection unique in the desktop picker.
            label = {
                "role,orientation": "Question and event",
                "a,b,c": "Three quantities",
                "price,factor": "Price and multiplier",
                "integer,integer": "Ordered integers",
                "whole,used_a,used_b": "Remaining time",
            }.get(self.link.input_type)
            if label:
                return f"{label} · {self.key[:8]}"
        return "Retail price and discount" if self.policy else f"{self.link.input_type} to {self.link.output_type}"


def verified_retail_policy(store_path):
    """Recover the identity accepted by the same publisher and reader as inference."""
    from moc_retail_live import load_active, token, source_digest
    import re
    base = Path(store_path)/"retail-context"
    marker = base/"active.json"
    try:
        info = json.loads(marker.read_bytes())
        readers = info["readers"]
        if set(readers)!={"moc_retail_phrasing.py","moc_retail_context.py","moc_retail_subcall.py"}:
            return None
        if any(source_digest(Path(__file__).with_name(name))!=sha for name,sha in readers.items()):
            return None
        key=info["parent"]["checkpoint_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}",key):
            return None
        checkpoint=base/key/"retail.bin"
        _,parent=load_active(marker,token(marker),checkpoint,token(checkpoint))
        return parent
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None


def retail_dendrite(link,policy,nodes):
    from moc_retail_subcall import INPUT,OUTPUT,ROLE,TARGET
    from moc_context_links import contract_id
    from moc_teacher_graph import SCHEMA
    if not policy or (link.parent,link.target,link.role,link.input_type,link.output_type) != (
            contract_id(policy),contract_id(TARGET),ROLE,INPUT,OUTPUT) or link.target not in nodes:
        return None
    rec = nodes[link.target].record
    if not rec.graph or rec.graph.get("schema")!=SCHEMA:
        return None
    ports=[]
    for op in ("base","rate"):
        matches=[i for i,row in enumerate(rec.graph["nodes"]) if row["op"]==op and row["inputs"]==[]]
        if len(matches)!=1:
            return None
        ports.append(f"{link.target}/{matches[0]}")
    return Dendrite(link,"policy:"+link.parent,link.target,policy,tuple(ports))


def planner_dendrite(link, nodes, links):
    from moc_conditional_plan import PARENT, ROLE, INPUT, OUTPUT, exportable, subtotal_port
    from moc_context_links import contract_id
    signature = (contract_id(PARENT), ROLE, INPUT, OUTPUT)
    if (link.parent, link.role, link.input_type, link.output_type) != signature:
        return None
    if sum((d.parent, d.role, d.input_type, d.output_type) == signature for d in links) != 1:
        return None
    target = nodes.get(link.target)
    if not target or not target.record or not exportable(target.record.contract):
        return None
    try:
        index = subtotal_port(target.record.graph)
    except (ValueError, KeyError, TypeError, IndexError):
        return None
    receiver = f"{target.key}/{index}"
    return Dendrite(link, "planner:" + link.parent, receiver, input_ports=(receiver,), planner=True)


def dendrite_ports(link, parent, child):
    """An ACL stores contract identities. Resolve ports only with its registered execution adapter."""
    if parent.graph and child.graph and parent.contract["domain"] == "oven":
        from moc_oven_composition import ports, reference
        from moc_context_links import reference as link_reference
        for source_unit in ("C", "F"):
            if link == link_reference(*reference(source_unit)):
                try:
                    a, b = ports(parent.graph, child.graph, source_unit)
                    return f"{parent.key}/{a}", f"{child.key}/{b}"
                except (ValueError, IndexError, KeyError, TypeError):
                    break
    return parent.key, child.key


class Projection:
    """Node identities are view keys. Each program occurrence keeps its contract and position."""
    def __init__(self, records, context_links=(), policy=None, *, compact_scenes=False):
        self.context_links = tuple(context_links)
        self.nodes = {}
        self.groups = defaultdict(list)
        self.edges = []
        self.decoded_edges = {}
        self.by_op = defaultdict(list)
        self.records = sorted(records, key=lambda r: (r.contract["domain"], r.title, r.key))
        self.contexts = ContextIndex(self.records)
        for record in self.records:
            domain = record.contract["domain"]
            root = "domain:" + domain
            if root not in self.nodes:
                self.nodes[root] = Node(root, "Concept", human(domain), domain)
            self.groups[root].append(record)
            key = record.key
            if key in self.nodes:
                raise ValueError("Duplicate admission contract")
            self.nodes[key] = Node(key, "Procedure", record.title, domain, record)
            self.edges.append((root, key, "Groups by domain"))
            if record.scene is not None:
                scene = record.scene
                if not compact_scenes and not scene.get("error"):
                    for op in scene["nodes"]:
                        i = op["id"]
                        step = f"{key}/{i}"
                        self.nodes[step] = Node(step, "Operation", op["title"], domain, record, i)
                        self.by_op[(domain, record.contract.get("bank"), op["primitive"])].append(step)
                    self.edges.append((key, f"{key}/{scene['scene_id']}", "Owns scene program"))
                    for link in scene["edges"]:
                        relation = link["role"].replace("_"," ").capitalize()
                        self.edges.append((f"{key}/{link['from']}", f"{key}/{link['to']}", relation))
                continue
            if record.decoded is not None:
                for item in record.decoded["nodes"]:
                    i = item["id"]
                    step = f"{key}/{i}"
                    self.nodes[step] = Node(step, "Operation", item["label"], domain, record, i)
                    self.by_op[(domain, record.contract.get("bank"), item["op"])].append(step)
                    if not record.parents(i):
                        self.edges.append((key, step, "Contains entry"))
                for edge in record.decoded["edges"]:
                    wire = (f"{key}/{edge['source']}", f"{key}/{edge['target']}", edge["label"])
                    self.edges.append(wire)
                    self.decoded_edges[wire] = edge
                continue
            previous = key
            for i, name in enumerate(record.program):
                step = f"{key}/{i}"
                title = OP_LABELS.get(name, human(name))
                if record.graph and record.contract.get("policy") == "typed-two-port.v1":
                    from moc_two_port_frames import BOTH, MONEY_GRAPH
                    if record.contract == BOTH and record.graph == MONEY_GRAPH:
                        title = ("First price", "Multiplier", "Second price", "Total for both")[i]
                if record.graph and name == "constant":
                    title = "Constant " + record.graph["nodes"][i]["value"]
                self.nodes[step] = Node(step, "Operation", title, domain, record, i)
                self.by_op[(domain, record.contract.get("bank"), name)].append(step)
                if record.graph:
                    inputs = record.graph["nodes"][i]["inputs"]
                    if not inputs:
                        self.edges.append((key, step, "Owns input"))
                    for ordinal, source in enumerate(inputs, 1):
                        self.edges.append((f"{key}/{source}", step, f"Operand {ordinal}"))
                else:
                    self.edges.append((previous, step, "First step" if i == 0 else "Next step"))
                previous = step
        self.dendrites = {}
        self.edge_links = {}
        for link in self.context_links:
            external = (retail_dendrite(link, policy, self.nodes)
                        or planner_dendrite(link, self.nodes, self.context_links))
            if external:
                self.nodes[external.sender] = (Node(external.sender, "Planner", "Conditional bag selection", "request_plan")
                                               if external.planner else Node(external.sender, "Policy", "Retail offer scope", "retail_offer_scope"))
                self.dendrites[external.key] = external
                for port in external.input_ports:
                    edge=(external.sender,port,"Calls "+self.nodes[port].title)
                    self.edges.append(edge)
                    self.edge_links[edge]=external
            elif link.parent in self.nodes and link.target in self.nodes:
                parent, child=self.nodes[link.parent].record,self.nodes[link.target].record
                if link.role.startswith("expr.v1."):
                    from moc_dendrite_numeric import numeric_ports
                    ports=numeric_ports(link,parent.contract,parent.graph,child.contract,child.graph)
                    if ports is None:
                        continue
                    a,b=ports
                    sender,receiver=f"{parent.key}/{a}",f"{child.key}/{b}"
                    dendrite=Dendrite(link,sender,receiver,expression=parent.program[a])
                else:
                    sender, receiver = dendrite_ports(link,parent,child)
                    dendrite = Dendrite(link, sender, receiver)
                label = "Calls shared " + human(dendrite.expression) if dendrite.expression else "Calls " + human(link.role)
                edge = (sender, receiver, label)
                self.edges.append(edge)
                self.dendrites[dendrite.key] = dendrite
                self.edge_links[edge] = dendrite

    def neighbors(self, key):
        return [(relation, self.nodes[left].title, self.nodes[right].title)
                for left, right, relation in self.edges if left == key or right == key]
