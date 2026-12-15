"""Bounded, in-memory observations for the ANPM path viewer."""

from copy import deepcopy
from threading import RLock
from time import monotonic
from uuid import uuid4


ROUTES = ("anpm", "inkling")
SOURCES = ("live", "fixture", "import", "replay")


def _text(value, field, limit, *, empty=False):
    if not isinstance(value, str) or (not empty and not value) or len(value) > limit:
        raise ValueError(f"invalid {field} (limit {limit} characters)")
    return value


def _number(value, field):
    if type(value) is not int or not 0 <= value <= 2**31 - 1:
        raise ValueError(f"{field} must be a nonnegative int32")
    return value


def _choice(value, choices, field):
    if value not in choices:
        raise ValueError(f"{field} must be one of {', '.join(choices)}")
    return value


class _Run:
    def __init__(self, label, prompt, source, limit):
        self.id = uuid4().hex[:16]
        self.label = _text(label, "label", 256)
        self.prompt = _text(prompt, "prompt", 16384, empty=True)
        self.source = _choice(source, SOURCES, "source")
        self.status = "running"
        self.route = "idle"
        self.answer = ""
        self.finish_reason = None
        self.events = []
        self.nodes = {}
        self.edges = {}
        self.start_time = monotonic()
        self.limit = limit

    def snapshot(self):
        return deepcopy({
            "id": self.id, "label": self.label, "prompt": self.prompt, "source": self.source,
            "status": self.status, "route": self.route, "answer": self.answer,
            "finish_reason": self.finish_reason, "events": self.events,
            "nodes": list(self.nodes.values()), "edges": list(self.edges.values()),
        })

    def node_id(self, value, *, existing=True):
        identifier = _text(value, "node ID", 96)
        if existing and identifier not in self.nodes:
            raise ValueError(f"unknown node {identifier}")
        return identifier

    def node(self, raw):
        identifier = self.node_id(raw.get("node_id"), existing=False)
        node = dict(self.nodes.get(identifier, {
            "id": identifier, "label": identifier, "terminal": False,
            "finish_reason": None, "resume": "unknown",
        }))
        if "label" in raw:
            node["label"] = _text(raw["label"], "node label", 256)
        if "resume" in raw:
            node["resume"] = _choice(raw["resume"], ("unknown", "prefix", "checkpoint"), "resume")
        if "terminal" in raw:
            if type(raw["terminal"]) is not bool:
                raise ValueError("terminal must be boolean")
            if node["terminal"] and not raw["terminal"]:
                raise ValueError("a terminal observation cannot be reopened")
            node["terminal"] = raw["terminal"]
        if raw.get("finish_reason") is not None:
            node["finish_reason"] = _text(raw["finish_reason"], "finish_reason", 256)
        if node["terminal"] != bool(node["finish_reason"]):
            raise ValueError("a terminal node requires its finish reason")
        self.nodes[identifier] = node
        return {"node_id": identifier, **{k: v for k, v in node.items() if k != "id"}}

    def token(self, raw):
        token = {"token_id": _number(raw.get("token_id"), "token_id")}
        if raw.get("piece") is not None:
            token["piece"] = _text(raw["piece"], "piece", 4096, empty=True)
        if raw.get("position") is not None:
            token["position"] = _number(raw["position"], "position")
        return token

    def endpoints(self, raw):
        return {name: self.node_id(raw.get(name)) for name in ("from_id", "to_id")}

    def record(self, raw):
        if self.status != "running":
            raise ValueError("run is already closed")
        if not isinstance(raw, dict):
            raise ValueError("event must be an object")
        kind = raw.get("kind")
        if len(self.events) >= self.limit and kind not in ("finish", "error"):
            raise ValueError("trace event limit reached")
        data = {}
        if kind == "route":
            data["route"] = _choice(raw.get("route"), ROUTES, "route")
            if "reason" in raw:
                data["reason"] = _text(raw["reason"], "reason", 1024)
            self.route = data["route"]
        elif kind == "node":
            data = self.node(raw)
        elif kind == "edge":
            data = {**self.endpoints(raw), **self.token(raw)}
            key = (data["from_id"], data["token_id"], data["to_id"])
            self.edges[key] = data
        elif kind == "token":
            data = self.token(raw)
            data["route"] = _choice(raw.get("route", self.route), ROUTES, "route")
            if "from_id" in raw or "to_id" in raw:
                data.update(self.endpoints(raw))
                if (data["from_id"], data["token_id"], data["to_id"]) not in self.edges:
                    raise ValueError("linked token requires a matching edge")
            self.route = data["route"]
        elif kind == "miss":
            if "node_id" in raw:
                data["node_id"] = self.node_id(raw["node_id"])
            if "reason" in raw:
                data["reason"] = _text(raw["reason"], "reason", 1024)
        elif kind == "text":
            data["text"] = _text(raw.get("text"), "text", 65536, empty=True)
            if len(self.answer) + len(data["text"]) > 65536:
                raise ValueError("answer length limit reached")
            self.answer += data["text"]
        elif kind in ("error", "finish"):
            data["reason"] = _text(raw.get("reason"), "reason", 1024)
            self.status = "error" if kind == "error" else "finished"
            self.finish_reason = data["reason"]
        else:
            raise ValueError("unknown event kind")
        self.events.append({"kind": kind, **data, "ms": round((monotonic() - self.start_time) * 1000, 2)})


class PathStore:
    """A run owns its graph. IDs from separate sources/runs never share nodes."""

    def __init__(self, max_runs=16, max_events=2048):
        if max_runs < 1 or max_events < 1:
            raise ValueError("limits must be positive")
        self.max_runs = max_runs
        self.max_events = max_events
        self._runs = {}
        self._revision = 0
        self._lock = RLock()

    def _publish(self, run):
        if len(self._runs) >= self.max_runs:
            oldest_closed = next((r.id for r in self._runs.values() if r.status != "running"), None)
            if oldest_closed is None:
                raise ValueError("run limit reached (all retained runs are active)")
            del self._runs[oldest_closed]
        self._runs[run.id] = run
        self._revision += 1
        return run.id

    def start(self, label, prompt, source):
        run = _Run(label, prompt, source, self.max_events)
        with self._lock:
            return self._publish(run)

    def record(self, run_id, event, *, require_source=None):
        with self._lock:
            run = self._runs[run_id]
            if require_source is not None and run.source != require_source:
                raise ValueError("Only producer-created traces accept posted events.")
            run.record(event)
            self._revision += 1

    def get(self, run_id):
        with self._lock:
            return self._runs[run_id].snapshot()

    def snapshot(self, if_revision=None):
        with self._lock:
            if if_revision == self._revision:
                return None
            return {"revision": self._revision, "runs": [r.snapshot() for r in self._runs.values()]}

    def _load(self, label, prompt, events, source):
        if not isinstance(events, list) or len(events) > self.max_events + 1:
            raise ValueError("invalid event list or trace exceeds event limit")
        run = _Run(label, prompt, source, self.max_events)
        for event in events:
            run.record(event)
        if run.status == "running":
            raise ValueError("an imported or fixture trace must end with finish or error")
        with self._lock:
            return self._publish(run)

    def import_trace(self, label, prompt, events):
        return self._load(label, prompt, events, "import")

    def demo(self):
        # All IDs and nodes below are fixture values, independent of every live run.
        pieces = ["Today", " is", " Saturday", ",", " ", "202", "6", "-12", "-05", "."]
        events = [{"kind": "node", "node_id": "n0", "label": "Date prompt", "resume": "prefix"},
                  {"kind": "route", "route": "anpm", "reason": "Illustrative exact-prefix match"}]
        for i, piece in enumerate(pieces):
            if i == 5:
                events.extend([{"kind": "miss", "node_id": "n5", "reason": "Sixth transition absent"},
                               {"kind": "route", "route": "inkling", "reason": "Fallback from the known prefix"}])
            source, target = f"n{i}", f"n{i + 1}"
            step = {"from_id": source, "to_id": target, "token_id": 101 + i, "piece": piece}
            events.extend([{"kind": "node", "node_id": target, "label": f"After token {i + 1}", "resume": "prefix"},
                           {"kind": "edge", **step},
                           {"kind": "token", "route": "anpm" if i < 5 else "inkling", **step}])
        events.extend([{"kind": "node", "node_id": "n10", "terminal": True, "finish_reason": "fixture stop at period"},
                       {"kind": "text", "text": "".join(pieces)},
                       {"kind": "finish", "reason": "fixture stop at period"}])
        return self._load("Five hits, then fallback", "What day is today?", events, "fixture")
