"""Schedule a small acyclic graph of typed request-local operations."""
from dataclasses import dataclass
from typing import Optional, Tuple

UNKNOWN = object()


@dataclass(frozen=True)
class Step:
    name: str
    output: str
    inputs: Tuple[Tuple[str, str], ...] = ()
    when: Optional[Tuple[str, bool]] = None
    select: Optional[Tuple[str, str, str]] = None


def _dependencies(step):
    if step.select is not None:
        if step.inputs or step.when:
            raise ValueError("A value selection takes only a predicate and two alternatives")
        predicate, yes, no = step.select
        return ((predicate, "Boolean"), (yes, step.output), (no, step.output))
    if step.when is None:
        return step.inputs
    predicate, target = step.when
    if type(target) is not bool:
        raise ValueError("A branch needs a true or false target")
    return ((predicate, "Boolean"), *step.inputs)


def _schedule(steps, seeds):
    types = {name: slot[0] for name, slot in seeds.items()}
    nodes = {}
    for step in steps:
        if not step.name or not step.output or step.name in types:
            raise ValueError(f"Invalid or duplicate plan slot {step.name!r}")
        types[step.name] = step.output
        nodes[step.name] = step

    # Validate even the unchosen branch before an operation is allowed to run.
    ordered = []
    done = set(seeds)
    active = set()
    def visit(name):
        if name in done:
            return
        if name in active:
            raise ValueError(f"Cycle in request plan at {name}")
        active.add(name)
        step = nodes[name]
        for ref, wanted in _dependencies(step):
            if types.get(ref) != wanted:
                raise ValueError(f"{name} requires {ref} of type {wanted}, found {types.get(ref)}")
            visit(ref)
        active.remove(name)
        done.add(name)
        ordered.append(step)
    for name in nodes:
        visit(name)
    return ordered


def execute_plan(steps, seeds, execute, observe=None):
    """Execute ready operations. A missing value blocks its dependents; a false guard skips its branch.

    Seeds map names to (type, value) pairs. An ordinary step receives the ordered
    values of its operands. A select step forwards the value from the chosen branch.
    Only UNKNOWN is missing: zero, False and an empty string can be valid results.
    """
    order = _schedule(steps, seeds)
    values = {name: slot[1] for name, slot in seeds.items()}
    def decide(name):
        value = values[name]
        if value is not UNKNOWN and type(value) is not bool:
            raise ValueError(f"Invalid predicate value at {name}")
        return value

    for step in order:
        value = UNKNOWN
        status = "blocked"
        if step.select is not None:
            predicate, yes, no = step.select
            choice = decide(predicate)
            if choice is not UNKNOWN:
                value = values[yes if choice else no]
        else:
            enabled = True
            if step.when:
                predicate, expected = step.when
                choice = decide(predicate)
                enabled = choice is not UNKNOWN and choice is expected
                if choice is not UNKNOWN and not enabled:
                    status = "skipped"
            if enabled:
                args = tuple(values[key] for key, _ in step.inputs)
                if all(arg is not UNKNOWN for arg in args):
                    value = execute(step, args)
        if value is not UNKNOWN:
            if step.output == "Boolean" and type(value) is not bool:
                raise ValueError(f"Invalid Boolean result at {step.name}")
            status = "executed"
        values[step.name] = value
        if observe:
            observe(step, status, value)
    return values
