"""Carry one verified workload requirement into an adjacent hypothetical capacity question."""
from contextvars import ContextVar
from dataclasses import dataclass
import re

from moc_capacity_lesson import AMOUNT, CANON, Frame, UNITS, _amount


# Each ordinary request sees only the owning conversation's previous verified comparison.
PREVIOUS = ContextVar("anpm_previous_capacity", default=None)


@dataclass(frozen=True)
class Demand:
    resource: str
    quantity: str
    basis: str
    source_turn: int


def observed(run, turn):
    details = run.get("capacity_comparison")
    if not details or (run.get("admission") or {}).get("decision") not in {"hit", "admitted"}:
        return None
    if details.get("basis") not in {"installed", "available"} or details.get("result") not in {"SHORTAGE", "EXACT", "SPARE"}:
        return None
    return Demand(details["resource"], details["demand"], details["basis"], details.get("demand_source_turn", turn))


# A change *to* a stated capacity has an absolute value. Relative changes, changes
# to the workload, multiple quantities and other requested outputs remain unresolved.
_CHANGE = re.compile(
    rf"(?:if|suppose) (?:my |our |the )?(?P<resource>[a-z]+(?: [a-z]+)?)"
    rf"(?: capacity)? (?:drops|falls|rises|increases|decreases|changes) to {AMOUNT}"
    r"\s*[,;]?\s+what (?:would|will) happen\s*[?.!]?", re.I | re.ASCII)


def bind(prompt):
    previous = PREVIOUS.get()
    if not previous or not isinstance(prompt, str) or len(prompt) > 300:
        return None
    match = _CHANGE.fullmatch(" ".join(prompt.split()))
    if not match:
        return None
    name = match["resource"].casefold().removesuffix(" capacity")
    if CANON.get(name, name) != previous.resource:
        return None
    demand = re.fullmatch(AMOUNT, previous.quantity, re.I | re.ASCII)
    if not demand:
        return None
    try:
        capacity, unit = _amount(match)
        required, _ = _amount(demand)
    except ValueError:
        return None
    if unit not in UNITS:
        return None
    return Frame(previous.resource, capacity, required, unit, previous.basis), previous.source_turn
