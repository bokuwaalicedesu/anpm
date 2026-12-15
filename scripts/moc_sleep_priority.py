"""Order a sleep scan using recent records, observed connections and older roots."""
from collections import Counter, deque
from heapq import nlargest
import json
from pathlib import Path
import re

from moc_context_links import inventory

def trace_uses(path, check=lambda: None, limit=1024):
    if type(limit) is not int or limit < 0:
        raise ValueError("Receipt limit must be a nonnegative integer")
    def recent():
        for i, file in enumerate((Path(path)/"requests").glob("*.json")):
            if i % 32 == 0:
                check()
            try:
                yield (file.stat().st_mtime_ns, file.name, file)
            except FileNotFoundError:
                continue
    files = [row[2] for row in nlargest(limit, recent())]
    counts = Counter()
    unreadable = 0
    for file in files:
        check()
        try:
            trace = json.loads(file.read_bytes())["trace"]
            used = set()
            for stage in trace["stages"]:
                details = stage.get("details", {})
                if stage["name"] != "plan" or not details.get("dendrite"):
                    continue
                link=details["dendrite"]
                if type(link["used"]) is not bool:
                    raise ValueError("Dendrite use must be a boolean")
                if not link["used"]:
                    continue
                for edge in details.get("edges", ()):
                    if edge.get("role") and edge["role"] == link["role"]:
                        endpoints=[]
                        for node in (edge["from"],edge["to"]):
                            match=re.fullmatch(r"([0-9a-f]{64})/(?:0|[1-9][0-9]*)",node)
                            if not match:
                                raise ValueError("Invalid logical node in dendrite receipt")
                            endpoints.append(match[1])
                        used.add((*endpoints,edge["role"]))
            counts.update(used)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            unreadable += 1
    return dict(receipts_examined=len(files), unreadable=unreadable, limit=limit,
                edges=[dict(sender=a, receiver=b, role=r, requests=n)
                       for (a,b,r),n in sorted(counts.items())])

def plan_scan(roots, path, heat):
    links, errors = inventory(path)
    certified = {(link.parent, link.target, link.role) for link in links}
    frequency = Counter()
    for row in heat["edges"]:
        a,b,r = row["sender"], row["receiver"], row["role"]
        if (a,b,r) in certified or (b,a,r) in certified:
            frequency[a] += row["requests"]
            frequency[b] += row["requests"]
    if len({r.key for r in roots}) != len(roots):
        raise ValueError("Duplicate contract identity in consolidation scan")
    recent = sorted(roots, key=lambda r: (-r.changed,r.key))
    hot = sorted((r for r in roots if frequency[r.key.hex()]),
                 key=lambda r: (-frequency[r.key.hex()],-r.changed,r.key))
    queues = {"recent":deque(recent), "dendrite use":deque(hot), "older":deque(reversed(recent))}
    seen, ordered = set(), []
    while len(ordered) < len(roots):
        for reason in ("recent", "dendrite use", "recent", "older"):
            queue=queues[reason]
            while queue and queue[0].key in seen:
                queue.popleft()
            if queue:
                root=queue.popleft()
                seen.add(root.key)
                ordered.append(dict(contract=root.key.hex(), operation=root.contract.get("operation"),
                                    domain=root.contract.get("domain"), reference=root.contract.get("reference"),
                                    priority=reason, observed_link_requests=frequency[root.key.hex()]))
    return dict(roots=ordered, invalid_certificates=errors, trace_heat=heat)
