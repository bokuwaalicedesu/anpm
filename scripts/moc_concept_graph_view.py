"""Read-only projections of concept checkpoints whose fields have different roles.

Node IDs match positions in the stored program. A referenced contract or evidence
digest is never an instruction. Local arrows describe the interpreter's dependency
order. The checkpoint stores opcodes, without a separately encoded edge array.
"""
import re

from moc_capacity_lesson import EFFECTS, MECHANISMS, STEPS


SCHEMAS = {
    "capacity_comparison": ("resource_fit", "role-contrast-v1"),
    "capacity_wording": ("bind_role_order", "two-slot-v1"),
    "explanation_boundary": ("compare_available_and_required", "contrasting-inputs-v1"),
}
EFFECT_NAMES = {
    "HELP": "extra capacity can help",
    "HEADROOM": "extra capacity adds headroom",
    "UNNEEDED": "extra capacity is unnecessary for this demand",
}
MECHANISM_NAMES = {
    "PAGING": "Explain paging",
    "INSTALL": "Explain storage space",
    "ROOM": "Explain available places",
    "OTHER": "Explain the capacity limit",
}


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _node(index, kind, op, label, description):
    return dict(id=index, kind=kind, op=op, label=label, description=description)


def _edge(source, target, kind, label):
    return dict(source=source, target=target, kind=kind, label=label)


def _capacity(resource, program):
    if len(program) != 5 or program[:3] != STEPS or not re.fullmatch(r"choose_effect_[0-2]{3}", program[3]):
        raise ValueError("Invalid capacity instructions")
    codes = program[3][-3:]
    if len(set(codes)) < 2 or "0" in codes[1:] or codes[0] == "2":
        raise ValueError("Capacity effects contradict the comparison guards")
    mechanism = next((key for key in MECHANISMS if program[4] == "mechanism_" + key.lower()), None)
    if mechanism is None:
        raise ValueError("Unknown capacity mechanism")

    outcomes = [f"{state} means {EFFECT_NAMES[EFFECTS[int(code)]]}."
                for state, code in zip(("Shortfall", "Exact fit", "Spare capacity"), codes)]
    return dict(
        title=f"Compare {resource} capacity and demand",
        summary=("The record stores five instructions. Arrows show which values the interpreter passes "
                 "between them. Capacity and requirement are independent inputs."),
        nodes=[
            _node(0, "input", program[0], "Read capacity", f"Read the stated available or installed amount of {resource}."),
            _node(1, "input", program[1], "Read requirement", f"Read the stated total demand for {resource}."),
            _node(2, "operation", program[2], "Compare the amounts",
                  "Compare capacity with requirement in a common unit. The result distinguishes a shortfall, an exact fit and spare capacity."),
            _node(3, "operation", program[3], "Select the learned effect", " ".join(outcomes)),
            _node(4, "operation", program[4], MECHANISM_NAMES[mechanism],
                  "When the selected effect is that extra capacity can help, include this explanation. " + MECHANISMS[mechanism]),
        ],
        edges=[
            _edge(0, 2, "operand", "Available or installed capacity"),
            _edge(1, 2, "operand", "Total requirement"),
            _edge(2, 3, "data", "Comparison outcome"),
            _edge(3, 4, "control", "Include mechanism when extra capacity can help"),
        ],
    )


def decode_component(contract, program):
    """Return a pure view of a supported contract, or None for other domains."""
    if not isinstance(contract, dict):
        return None
    domain = contract.get("domain")
    if not isinstance(domain, str) or domain not in SCHEMAS:
        return None
    if (contract.get("operation"), contract.get("policy")) != SCHEMAS[domain]:
        raise ValueError("Unknown concept contract operation or policy")
    if not isinstance(program, list) or any(not isinstance(op, str) for op in program):
        raise ValueError("Invalid concept program fields")
    if domain == "explanation_boundary":
        if (not all(_digest(contract.get(key)) for key in ("explanation", "source"))
                or len(program) != 2 or program[0] != "compare_examples" or not _digest(program[1])):
            raise ValueError("Invalid explanation boundary or referenced contract")
        return dict(
            title="Explain two contrasting capacity examples",
            summary=("This record contains one instruction and the identifier of the capacity contract it uses. "
                     "The interpreter looks up that contract and evaluates two examples before appending their answers."),
            nodes=[_node(0, "operation", program[0], "Compare examples",
                         "Evaluate a shortfall and spare capacity with the same requirement using the referenced pathway.")],
            edges=[],
            references=[dict(kind="contract", target=program[1], label="Required capacity pathway")],
        )

    resource = contract.get("resource")
    if (contract.get("dimension") not in ("count", "bytes") or not isinstance(resource, str)
            or not re.fullmatch(r"[a-z][a-z-]*( [a-z][a-z-]*){0,2}", resource)):
        raise ValueError("Invalid capacity resource or dimension")
    name = "RAM" if resource == "ram" else resource
    if domain == "capacity_comparison":
        return _capacity(name, program)
    if not _digest(contract.get("shape")) or program not in (["demand_first"], ["capacity_first"]):
        raise ValueError("Invalid capacity wording construction or role instruction")
    first, second = ("requirement", "capacity") if program[0] == "demand_first" else ("capacity", "requirement")
    return dict(
        title=f"Bind the two {name} amounts",
        summary=("The checkpoint stores one instruction for this wording. The wording fingerprint identifies "
                 "the construction. The bound amounts are inputs to a separate capacity pathway."),
        nodes=[_node(0, "operation", program[0], f"Bind {first} first",
                     f"Read the first stated amount as {first} and the second as {second}.")],
        edges=[],
    )
