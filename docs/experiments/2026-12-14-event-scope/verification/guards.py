"""Development controls on the actual candidate. Track the answers as well as the guards."""

import json, os, socket, sys
from pathlib import Path
from moc_event_scope import infer, unpack, key
from moc_ram import RamAdmissions
from moc_router_cycle import _save

d = Path(__file__).resolve().parent
target = RamAdmissions(Path(sys.argv[1]).expanduser())
assert socket.if_nameindex() == [(1, "lo")]
model = unpack(target.lookup_execution(key())["program"])
complete = []
protected = []
for question in [
    "Who won the race?",
    "Who finished first?",
    "Who won the final?",
    "Who came second?",
]:
    base = "Iris finished first and Will came second."
    for stem in [
        "Iris finished first and Will finished first.",
        "Iris came second and Will came second.",
        "Iris finished first and Iris came second.",
        "She finished first and Will came second.",
        "Iris finished first and a friend came second.",
        "Iris finished first and Will might have come second.",
        "Iris finished first and Will nearly came second.",
        "Iris had the lead and Will came second.",
        "Iris finished first in another race and Will came second.",
        "Iris finished first after the ruling was overturned and Will came second.",
        "Iris was disqualified and Will came second.",
        "Iris finished first in heat one and Will came second in heat two.",
        "In the final, Iris finished first and Will was expected to come second.",
        "In the semifinal, Iris finished first and Will came second.",
        "In qualifying, Iris finished first. However, Will came second before the finish.",
    ]:
        query = question + " " + stem
        protected.append(dict(query=query, result=infer(query, target)))
for expr in (
    "Iris finished first and Will came second.",
    "Will came second and Iris finished first.",
):
    for stage in ("", "In qualifying, ", "In the final, "):
        for question in (
            "Who won the race?",
            "Who won the final?",
            "Who finished first?",
        ):
            query = question + " " + stage + expr
            complete.append(dict(query=query, result=infer(query, target)))
_save(
    d / (sys.argv[2] + ".json"),
    dict(guards=protected, positive_probes=complete, model=model),
)
print("Controls", sum(not x["result"] for x in protected), len(protected))
assert all(not x["result"] for x in protected)
