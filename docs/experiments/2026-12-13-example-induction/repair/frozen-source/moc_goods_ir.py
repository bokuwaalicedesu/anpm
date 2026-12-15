"""Typed integer expression and positional CLI components for the app-composition study.

The learner never imports or executes a teacher's Python. Only bounded integer trees
and command-line actions cross into the Python emitter.
"""
import ast
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from typing import NamedTuple
import itertools
import re

# Prefix-coded integer syntax. Constants are unsigned 16-bit; input references are bytes.
ARG0, ARG1, CONST, ADD, SUB, MUL, DIV = range(7)
BINOPS = {ast.Add: ADD, ast.Sub: SUB, ast.Mult: MUL, ast.FloorDiv: DIV}
SIGNS = {ADD: "+", SUB: "-", MUL: "*", DIV: "//"}
ACTIONS = ("ARGS", "ARITY", "PARSE", "NATURAL", "APPLY", "LABEL")
PORTS = {"math": (("price", "quantity"), ("subtotal",)),
         "economics": (("subtotal", "rate"), ("tax", "total"))}


def order_for_ports(requested, bound, interfaces):
    """Find one producer per required role and emit dependencies before each consumer."""
    order = []
    done = set()
    visiting = set()
    producers = {}
    for root, (_, outputs) in interfaces.items():
        for port in outputs:
            producers.setdefault(port, []).append(root)

    def require(port):
        if port in bound:
            return
        owners = producers.get(port, ())
        if len(owners) != 1:
            raise ValueError("No unique component for " + port)
        root, = owners
        if root in visiting:
            raise ValueError("Cyclic component dependency at " + port)
        if root in done:
            return
        visiting.add(root)
        inputs, outputs = interfaces[root]
        for output in outputs:
            if output in bound or len(producers[output]) != 1:
                raise ValueError("Ambiguous component output: " + output)
        for source in inputs:
            require(source)
        visiting.remove(root)
        done.add(root)
        order.append(root)

    for port in requested:
        require(port)
    return order


def _encode(expr, names):
    if isinstance(expr, ast.Name) and expr.id in names:
        return names[expr.id]
    if isinstance(expr, ast.Constant) and type(expr.value) is int and 0 <= expr.value <= 65535:
        return bytes([CONST]) + expr.value.to_bytes(2, "big")
    if isinstance(expr, ast.BinOp) and type(expr.op) in BINOPS:
        left, right = _encode(expr.left,names), _encode(expr.right,names)
        op = BINOPS[type(expr.op)]
        if op == DIV and (right[0] != CONST or int.from_bytes(right[1:], "big") == 0):
            raise ValueError("Division needs a positive literal denominator")
        if len(left) + len(right) > 120:
            raise ValueError("Arithmetic expression exceeds the study bound")
        return bytes([op]) + left + right
    raise ValueError("Outside the bounded two-argument integer language")


def _inert_guard(expr, names):
    """A guard is erasable only if false for every value in the nonnegative integer ABI."""
    if isinstance(expr,ast.BoolOp) and isinstance(expr.op,ast.Or):
        return all(_inert_guard(v,names) for v in expr.values)
    if isinstance(expr,ast.UnaryOp) and isinstance(expr.op,ast.Not):
        n=expr.operand
        return (isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="isinstance"
                and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Name)
                and n.args[0].id in names and isinstance(n.args[1],ast.Name) and n.args[1].id=="int")
    return (isinstance(expr,ast.Compare) and len(expr.ops)==1 and isinstance(expr.ops[0],ast.Lt)
            and isinstance(expr.left,ast.Name) and expr.left.id in names
            and isinstance(expr.comparators[0],ast.Constant)
            and type(expr.comparators[0].value) is int and expr.comparators[0].value==0)


def extract_functions(answer):
    blocks = re.findall(r"\x60{3}(?:python|py)?[ \t]*\n(.*?)\x60{3}", answer, re.S | re.I)
    if not blocks and answer.lstrip().startswith("def "):
        try:
            standalone = ast.parse(answer.strip())
        except SyntaxError:
            pass
        else:
            yield from (node for node in standalone.body if isinstance(node, ast.FunctionDef))
            return
    if not blocks:
        # A visible answer can contain a bare function followed by an explanatory paragraph.
        blocks = re.findall(r"^def [^\n]+\n(?:[ \t]+[^\n]*(?:\n|$)|\n)*", answer, re.M)
    for block in blocks:
        try:
            module = ast.parse(block)
        except SyntaxError:
            continue
        yield from (node for node in module.body if isinstance(node, ast.FunctionDef))


def compile_function(kind, answer):
    name = {"math":"extend","economics":"levy"}[kind]
    funcs = [node for node in extract_functions(answer) if node.name == name]
    if len(funcs)!=1:
        raise ValueError("A single teacher function named "+name+" is needed")
    fn=funcs[0]
    args=fn.args
    if (len(args.args)!=2 or fn.decorator_list or args.vararg or args.kwarg or args.kwonlyargs
            or args.posonlyargs or args.defaults or not fn.body or len(fn.body)>20):
        raise ValueError("The function must take two required positional arguments")
    names={arg.arg:bytes([i]) for i,arg in enumerate(args.args)}
    bound=set(names)
    for stmt in fn.body[:-1]:
        if isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.Constant) and isinstance(stmt.value.value,str):
            continue
        if (isinstance(stmt,ast.If) and not stmt.orelse and len(stmt.body)==1
                and isinstance(stmt.body[0],ast.Raise) and _inert_guard(stmt.test,bound)):
            continue
        if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):
            if stmt.targets[0].id in bound:
                raise ValueError("The input names cannot be reassigned")
            names[stmt.targets[0].id]=_encode(stmt.value,names)
            continue
        raise ValueError("Only integer assignments and a final return can enter a component")
    if not isinstance(fn.body[-1],ast.Return):
        raise ValueError("Missing final result")
    result=fn.body[-1].value
    exprs=result.elts if isinstance(result,ast.Tuple) else [result]
    if len(exprs)!=len(PORTS[kind][1]):
        raise ValueError("Teacher result count differs from the typed interface")
    return b"".join(_encode(expr,names) for expr in exprs)


# A byte >= 8 points at the byte offset of an earlier, fully computed pure operator.
# In a 250-byte program an operator with two encoded operands and a subsequent reference
# always begins below offset 248. The original opcodes and programs are unchanged.
REF_BASE = 8
MAX_CODE = 250


class Use(NamedTuple):
    offset: int
    producer: int

    @property
    def shared(self):
        return self.offset != self.producer


class Instruction(NamedTuple):
    offset: int
    opcode: int
    value: int | None
    operands: tuple


class IntegerProgram(NamedTuple):
    terms: tuple
    outputs: tuple
    operations: int
    references: int


@lru_cache(maxsize=128)
def decode_integer(blob, output_count):
    """Postorder definitions, ordered operand uses and output uses for either encoding."""
    if not isinstance(blob, bytes) or not 0 < len(blob) <= MAX_CODE or not 1 <= output_count <= MAX_CODE:
        raise ValueError("Invalid integer program size")
    closed = {}
    expanded_sizes = {}
    cursor = 0
    references = 0

    def read():
        nonlocal cursor, references
        if cursor >= len(blob):
            raise ValueError("Truncated integer node")
        offset = cursor
        opcode = blob[cursor]
        cursor += 1
        if opcode >= REF_BASE:
            source = opcode - REF_BASE
            if source not in closed or closed[source].opcode not in SIGNS:
                raise ValueError("Reference must point to an earlier completed arithmetic operation")
            references += 1
            return Use(offset, source)
        value = None
        operands = ()
        size = 1
        if opcode == CONST:
            if cursor + 2 > len(blob):
                raise ValueError("Truncated integer literal")
            value = int.from_bytes(blob[cursor:cursor+2], "big")
            cursor += 2
            size = 3
        elif opcode in SIGNS:
            left, right = read(), read()
            operands = (left, right)
            if opcode == DIV:
                divisor = closed[right.producer]
                if divisor.opcode != CONST or divisor.value == 0:
                    raise ValueError("Division needs a positive literal denominator")
            size += expanded_sizes[left.producer] + expanded_sizes[right.producer]
        elif opcode not in (ARG0, ARG1):
            raise ValueError("Invalid integer opcode")
        if size > MAX_CODE:
            raise ValueError("Shared expression exceeds the original program bound")
        closed[offset] = Instruction(offset, opcode, value, operands)
        expanded_sizes[offset] = size
        return Use(offset, offset)

    outputs = tuple(read() for _ in range(output_count))
    if cursor != len(blob) or sum(expanded_sizes[u.producer] for u in outputs) > MAX_CODE:
        raise ValueError("Unused bytes or oversized expanded program")
    terms = tuple(closed.values())
    return IntegerProgram(terms, outputs, sum(n.opcode in SIGNS for n in terms), references)


def _operation(op, a, b, symbolic):
    if symbolic:
        return f"({a} {SIGNS[op]} {b})"
    if op == ADD:
        return a+b
    if op == SUB:
        return a-b
    if op == MUL:
        return a*b
    return a//b


def _value(term, args, values, symbolic):
    if term.opcode in (ARG0,ARG1):
        return args[term.opcode]
    if term.opcode == CONST:
        return str(term.value) if symbolic else term.value
    left,right = term.operands
    return _operation(term.opcode,values[left.producer],values[right.producer],symbolic)


def expressions(blob,args,outputs):
    """Evaluate each stored operation once, or print its expanded formula for inspection."""
    graph = decode_integer(blob,outputs)
    values = {}
    symbolic = isinstance(args[0],str)
    for term in graph.terms:
        values[term.offset] = _value(term,args,values,symbolic)
    return tuple(values[u.producer] for u in graph.outputs)


@lru_cache(maxsize=128)
def source_assignments(blob, args, output_names):
    """Lower explicit references to real Python locals. The baseline still emits its two trees."""
    graph = decode_integer(blob,len(output_names))
    if not graph.references:
        return tuple(zip(output_names,expressions(blob,args,len(output_names)),strict=True))
    referenced = {u.producer for term in graph.terms for u in term.operands if u.shared}
    referenced.update(u.producer for u in graph.outputs if u.shared)
    export = {}
    for name,use in zip(output_names,graph.outputs,strict=True):
        export.setdefault(use.producer,name)
    statements = []
    values = {}
    for term in graph.terms:
        value = _value(term,args,values,True)
        if term.offset in referenced:
            name = export.get(term.offset,f"_shared_{term.offset}")
            statements.append((name,value))
            value = name
        values[term.offset] = value
    for name,use in zip(output_names,graph.outputs,strict=True):
        if name != values[use.producer]:
            statements.append((name,values[use.producer]))
    return tuple(statements)


def check_math(kind, blob):
    # Independent Decimal oracle. Odd half-cent ties distinguish floor and banker's rounding.
    if kind=="math":
        probes=list(itertools.product((1,3,15,713),(2,4,19)))
        boundary=[(0,7),(13,0),(1,1)]
        expected=lambda a,b:(a*b,)
    else:
        probes=list(itertools.product((3,100,1349,63007),(250,733,1250,8350)))
        boundary=[(0,750),(83,0),(1,5000),(3,5000),(100,10000),(65,9999)]
        def expected(a,b):
            tax=int((Decimal(a)*b/10000).quantize(Decimal(1),rounding=ROUND_HALF_UP))
            return tax, a+tax
    return {k:all(expressions(blob,(a,b),len(PORTS[kind][1]))==expected(a,b) for a,b in cases)
            for k,cases in (("target",probes),("control",boundary))}


def extract_actions(answer):
    """Lower a teacher's ordered prose procedure, retaining the original step order."""
    text=re.sub(r"[*\x60]", "", answer)
    steps=re.findall(r"^\s*\d+[.)]\s+([^\n]+)",text,re.M)
    if not steps: raise ValueError("No numbered procedure")
    actions=[]
    for step in steps:
        low=step.casefold()
        if re.match(r"(?:read|collect|get|retrieve|capture)\b",low) and re.search(r"\b(fields|arguments|args|input)\b",low):
            actions.append("ARGS")
        elif re.search(r"\b(exact|correct|expected|matches)\b",low) and re.search(r"\b(count|number|arity|length)\b",low):
            actions.append("ARITY")
        elif re.match(r"(?:parse|convert|validate and parse)\b",low) and "integer" in low:
            actions.append("PARSE")
            if re.search(r"non[ -]?negative|reject.{0,40}negative|zero or greater",low):
                actions.append("NATURAL")
        elif re.match(r"(?:reject|check|validate|ensure)\b",low) and "negative" in low:
            actions.append("NATURAL")
        elif re.match(r"(?:invoke|call|run|execute|apply|perform)\b",low) and re.search(r"calculat|comput|function",low):
            actions.append("APPLY")
        elif re.match(r"(?:display|print|emit|output|report)\b",low) and "order" in low and ("label" in low or "named" in low):
            actions.append("LABEL")
        else:
            raise ValueError("A numbered teacher step was outside the CLI instruction language")
        if "LABEL" in actions:
            break
    return compile_actions(" ".join(actions))


def compile_actions(answer):
    words=answer.strip().upper().split()
    if len(words)!=len(ACTIONS) or set(words)!=set(ACTIONS):
        raise ValueError("Incomplete positional CLI instruction sequence")
    return bytes(ACTIONS.index(word) for word in words)


def action_names(blob):
    if sorted(blob)!=list(range(len(ACTIONS))):
        raise ValueError("Invalid CLI instructions")
    return [ACTIONS[i] for i in blob]


def cli_lines(actions):
    # Each opcode emits one generic operation. Function, fields and demand-selected outputs are linked later.
    lines={"ARGS":["tokens = sys.argv[1:]"],
           "ARITY":["if len(tokens) != len(fields):", "    sys.exit('usage: ' + ' '.join(fields))"],
           "PARSE":["if any(not text.isascii() or not (text[1:] if text.startswith('-') else text).isdecimal() for text in tokens):",
                    "    sys.exit('expected unsigned decimal integers')","values = tuple(map(int, tokens))"],
           "NATURAL":["if any(value < 0 for value in values):","    sys.exit('expected nonnegative values')"],
           "APPLY":["outputs = calculate(*values)"],
           "LABEL":["if len(labels) != len(outputs):", "    sys.exit('result count mismatch')",
                    "for label, value in zip(labels, outputs):","    print(f'{label}={value}')"]}
    return [line for name in action_names(actions) for line in lines[name]]


def check_actions(blob):
    """Static effects plus dynamic checks with an unrelated two-input geometry kernel."""
    order=action_names(blob)
    precedes=lambda before,after:order.index(before)<order.index(after)
    target=all(precedes(x,y) for x,y in (("ARGS","ARITY"),("ARGS","PARSE"),("PARSE","NATURAL"),
                                          ("ARITY","APPLY"),("NATURAL","APPLY"),("APPLY","LABEL")))
    if not target:
        return {"target":False,"control":False}
    # Only emitter-owned instructions execute. Emitted apps can be run independently with system Python 3.8+.
    import subprocess, sys
    source=("import sys\nfields=('side','depth')\nlabels=('area','perimeter')\n"
            "def calculate(a,b): return a*b, 2*(a+b)\n"+"\n".join(cli_lines(blob))+"\n")
    def run(values):
        return subprocess.run([sys.executable,"-I","-c",source,*values],capture_output=True,text=True,timeout=3)
    good=run(("7","3")); zero=run(("0","7"))
    invalid=[run(x) for x in (("-1","3"),("3",),("1","2","3"),("1.2","8"),("Hi","1"))]
    return {"target":good.returncode==0 and good.stdout.splitlines()==["area=21","perimeter=20"],
            "control":zero.stdout.splitlines()==["area=0","perimeter=14"] and
                      all(x.returncode!=0 and not x.stdout for x in invalid)}
