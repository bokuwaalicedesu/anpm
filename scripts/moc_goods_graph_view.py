"""Read-only projection of the compact components consumed by moc_goods_apps.link."""
import re

from moc_goods_apps import context
from moc_goods_ir import PORTS, ADD, DIV, MUL, SUB, ARG0, ARG1, CONST, action_names, decode_integer, expressions

TITLES = {
    "math": "Subtotal from unit price and quantity",
    "economics": "Tax and total from a pre-tax price",
    "python": "Python command-line inputs and results",
}
PORT_LABELS = {
    "price": ("Unit price", "Integer cents per item."),
    "quantity": ("Quantity", "Number of items on the line."),
    "subtotal": ("Subtotal", "Line price in cents before tax."),
    "rate": ("Tax rate", "Basis points. A rate of 100 basis points equals 1%."),
    "tax": ("Tax amount", "Line tax in integer cents."),
    "total": ("Total with tax", "Line price plus tax in integer cents."),
    "argv": ("Command-line arguments", "The strings supplied after the script name."),
    "fields": ("Declared input fields", "The linker supplies the app's ordered input names."),
    "calculate": ("Linked calculation", "The callable assembled for this app’s requested outputs."),
    "labels": ("Requested result labels", "The linker supplies the selected outputs in the user's order."),
    "stdout": ("Printed results", "One labeled integer result per output line."),
}
OPS = {
    ADD: ("add","Add","Sum the left and right operands."),
    SUB: ("subtract","Subtract","Subtract the right operand from the left operand."),
    MUL: ("multiply","Multiply","Multiply the two integer operands."),
    DIV: ("floor_divide","Integer division","Divide the left operand by the positive right operand and round down."),
}
CLI_STEPS = {
    "ARGS": ("Read arguments", "Read command-line strings after the script name."),
    "ARITY": ("Check field count", "Compare the number of strings with the declared fields. A mismatch ends the program."),
    "PARSE": ("Parse integers", "Check that each token is a decimal integer and convert it. Invalid text ends the program."),
    "NATURAL": ("Check nonnegative values", "Reject parsed values below zero."),
    "APPLY": ("Run the calculation", "Call the linked calculation with the parsed integer values."),
    "LABEL": ("Print labeled results", "Check the output count, then print each label and returned value in the requested order."),
}


class _Projection:
    def __init__(self):
        self.nodes=[]
        self.edges=[]
        self.inputs={}
        self.outputs={}
        self.actions={}

    def node(self, kind, op, label, description, **fields):
        index=len(self.nodes)
        self.nodes.append(dict(id=index,kind=kind,op=op,label=label,description=description,**fields))
        return index

    def port(self, name, direction):
        label, description = PORT_LABELS[name]
        index=self.node(direction,direction,label,description,port=name)
        ports=self.inputs if direction=="input" else self.outputs
        ports[name]=index
        return index

    def edge(self, source, target, kind, label, **fields):
        self.edges.append(dict(source=source,target=target,kind=kind,label=label,**fields))


def _integer_graph(view, kind, blob):
    input_names, output_names=PORTS[kind]
    graph=decode_integer(blob,len(output_names))
    for name in input_names:
        view.port(name,"input")
    producers={}

    def connect(use, target, kind, label, side=None):
        fields = {"offset":use.offset}
        if side is not None:
            fields["operand_side"] = side
        if use.shared:
            fields["producer_offset"] = use.producer
            view.edge(producers[use.producer],target,"shared",label + " · shared",**fields)
        else:
            view.edge(producers[use.producer],target,kind,label,**fields)

    # Emit each result port after its tree to preserve legacy viewer IDs.
    # An encoded reference has an edge to the existing producer, without a copied node.
    def walk(offset):
        if offset in producers:
            return producers[offset]
        term=terms[offset]
        if term.opcode in (ARG0,ARG1):
            index=view.inputs[input_names[term.opcode]]
        elif term.opcode==CONST:
            index=view.node("constant","literal",f"Constant {term.value}",
                            f"Integer literal {term.value} in this expression.",offset=offset,value=term.value)
        else:
            left,right=term.operands
            walk(left.producer)
            walk(right.producer)
            op,label,description=OPS[term.opcode]
            index=view.node("operation",op,label,description,offset=offset)
            connect(left,index,"operand","Left operand","left")
            connect(right,index,"operand","Right operand","right")
        producers[offset]=index
        return index

    terms={t.offset:t for t in graph.terms}
    for name,use in zip(output_names,graph.outputs,strict=True):
        walk(use.producer)
        connect(use,view.port(name,"output"),"result","Produces "+name)
    return dict(zip(output_names,expressions(blob,input_names,len(output_names)),strict=True))


def _cli_graph(view, blob):
    actions=action_names(blob)
    for name in ("argv","fields","calculate","labels"):
        view.port(name,"input")
    # The emitter has ordinary Python locals. These labels trace their producers
    # independently of the order of validly interchangeable validation steps.
    dependencies = {
        "ARGS": (("argv","Argument strings"),),
        "ARITY": (("ARGS","Argument strings"),("fields","Expected field count")),
        "PARSE": (("ARGS","Argument strings"),),
        "NATURAL": (("PARSE","Parsed integers"),),
        "APPLY": (("calculate","Callable"),("PARSE","Parsed integers")),
        "LABEL": (("labels","Output names"),("APPLY","Returned values")),
    }
    previous=None
    for offset, action in enumerate(actions):
        title,description=CLI_STEPS[action]
        index=view.node("operation",action,title,description,offset=offset)
        for name,label in dependencies[action]:
            source=view.inputs.get(name,view.actions.get(name))
            if source is None:
                raise ValueError("A goods CLI step reads a value before its producer")
            view.edge(source,index,"data",label)
        if previous is not None:
            view.edge(previous,index,"control","Next step on success")
        view.actions[action]=index
        previous=index
    view.edge(view.actions["LABEL"],view.port("stdout","output"),"result","Writes output lines")


def decode_component(contract, program):
    """Decode a supported record without consulting disk, asking a model or executing a program.

    Unknown contracts return None. Invalid fields or bytecode on a known contract raise ValueError.
    All graph edges point from producer to consumer; node IDs are local to this displayed component.
    """
    kind=next((key for key in TITLES if contract==context(key)),None)
    if kind is None:
        return None
    if not (isinstance(program,list) and len(program)==2 and
            isinstance(program[0],str) and re.fullmatch(r"[0-9a-f]{64}",program[0]) and
            isinstance(program[1],str) and re.fullmatch(r"(?:[0-9a-fA-F]{2}){1,250}",program[1])):
        raise ValueError("Invalid goods component evidence ID or hexadecimal instruction field")
    blob=bytes.fromhex(program[1])
    view=_Projection()
    formulas={}
    if kind=="python":
        _cli_graph(view,blob)
        summary=("Six stored CLI instructions specify execution order. Data edges show which step supplies each "
                 "value. The app linker supplies the calculation, argument names and output labels.")
    else:
        formulas=_integer_graph(view,kind,blob)
        summary=("The stored integer expressions bind inputs to outputs. "
                 + ("Shared arrows reference an existing calculation, which the emitted app evaluates once."
                    if any(edge["kind"]=="shared" for edge in view.edges)
                    else "Each encoded operator occurrence is shown separately."))
    return dict(kind=kind,title=TITLES[kind],summary=summary,source_id=program[0],code_bytes=len(blob),
                nodes=view.nodes,edges=view.edges,input_ports=view.inputs,output_ports=view.outputs,
                action_nodes=view.actions,output_expressions=formulas,
                storage="The first program field identifies the teacher source. The second encodes the instructions in hexadecimal.")
