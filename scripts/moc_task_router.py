"""Small supervised observer for the work requested in a prompt."""

import base64
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import struct


MAX_REQUEST_CHARS = 4096
MODEL_PATH = Path(__file__).resolve().parents[1] / "benchmarks/moc-task-spans-v2.json"
FACETS = ("explain", "compute", "current_lookup", "create_artifact", "inspect_image", "calendar")
TOKENS = re.compile(r"[a-z]+|\d+(?:\.\d+)?", re.ASCII)


def features(text):
    words = ["<num>" if word[0].isdigit() else word
             for word in TOKENS.findall(text[:MAX_REQUEST_CHARS].lower().replace("’", "'"))]
    return set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}


class TaskRouter:
    def __init__(self, data):
        self.digest = hashlib.sha256(data).hexdigest()
        model = json.loads(data)
        if model["schema"] != "moc-task-heads-v1" or tuple(model["facets"]) != FACETS:
            raise ValueError("Incompatible task router bank")
        self.threshold = model["threshold"]
        self.teaching = "mixed" if "compound_spec_sha256" in model else "single-task"
        self.ids = {token: i for i, token in enumerate(model["vocab"])}
        self.scale = tuple(model["scales"])
        self.bias = tuple(model["bias"])
        raw = base64.b64decode(model["weights"], validate=True)
        self.weights = struct.unpack(f"{len(self.ids) * len(FACETS)}b", raw)

    def describe(self, prompt):
        present = sorted(features(prompt).intersection(self.ids))
        scores = {}
        evidence = {}
        for head, label in enumerate(FACETS):
            offset = head * len(self.ids)
            contributions = [(self.weights[offset + self.ids[word]], word) for word in present]
            logit = self.bias[head] + self.scale[head] * sum(v for v, _ in contributions)
            scores[label] = 1 / (1 + math.exp(-logit))
            if scores[label] >= self.threshold:
                evidence[label] = [word for v, word in sorted(contributions, reverse=True)[:3] if v > 0]
        return {
            "facets": list(evidence),
            "scores": {label: round(value, 6) for label, value in scores.items()},
            "threshold": self.threshold,
            "abstained": not evidence,
            "evidence": evidence,
            "model_sha256": self.digest,
            "source": f"offline supervised task router v1 · {self.teaching} teaching · int8",
            "scope": "Observed task requirements. Serving eligibility is decided independently.",
        }


# Apostrophes inside words and possessives are not quotation boundaries. Hide paired
# quoted arguments from the action observer while keeping original character offsets.
QUOTED = re.compile(r'''"[^"\n]*"|“[^”\n]*”|(?<!\w)'[^'\n]+'(?!\w)|(?<!\w)‘[^’\n]+’''')
BOUNDARY = re.compile(r"(?:[;!?\n]+|(?<!\d)[.,]|[.,](?!\d)|\b(?:and|then|also)\b)", re.I)
WORD = re.compile(r"[a-z]+|\d+(?:\.\d+)?", re.ASCII)


def action_spans(prompt):
    """Yield bounded clause candidates and their character offsets."""
    text = prompt[:MAX_REQUEST_CHARS]
    masked = QUOTED.sub(lambda m: " " * len(m.group()), text)
    left = 0
    for end, following in [(m.start(), m.end()) for m in BOUNDARY.finditer(masked)] + [(len(text), len(text))]:
        value = masked[left:end].strip()
        if value and WORD.search(value.lower()):
            start = left + len(masked[left:end]) - len(masked[left:end].lstrip())
            yield start, start + len(value), value
        left = following


FUNCTION_WORDS = frozenset(
    "a an the this these that those some any both your our my their its it them me us "
    "of for in with from at on to as by into per is are was were be been will would "
    "has have had can could do does did s please".split()
)


def span_features(clause):
    terms = ["#" if w[0].isdigit() else w for w in WORD.findall(clause.lower())]
    # Very common function words occur in every task. A dependency on an input is
    # visible in its content words; a preposition alone carries little information.
    words = [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w
             for w in terms if w not in FUNCTION_WORDS]
    if not words:
        return set()
    result = set(words)
    result.update(f"{a} {b}" for a, b in zip(words, words[1:]))
    result.add("^" + words[0])
    if len(words) > 1:
        result.add("^" + words[0] + " " + words[1])
    return result


class SpanRouter:
    """Independently classify each candidate clause, then union its passing heads."""

    extract_features = staticmethod(span_features)

    def __init__(self, data):
        model = json.loads(data)
        if model["schema"] != "moc-task-spans-v2" or tuple(model["facets"]) != FACETS:
            raise ValueError("Incompatible task span bank")
        self.digest = hashlib.sha256(data).hexdigest()
        self.ids = {word: i for i, word in enumerate(model["vocab"])}
        self.threshold = model["threshold"]
        self.scale = model["scales"]
        self.bias = model["bias"]
        raw = base64.b64decode(model["weights"], validate=True)
        self.weights = memoryview(raw).cast("b")
        if len(self.weights) != len(self.ids) * len(FACETS):
            raise ValueError("Invalid task span weight layout")

    def describe(self, prompt):
        best = [0.0] * len(FACETS)
        evidence = {}
        spans = []
        for start, end, clause in action_spans(prompt):
            words = sorted(self.extract_features(clause).intersection(self.ids))
            ids = [self.ids[word] for word in words]
            values = {}
            passed = []
            for head, label in enumerate(FACETS):
                offset = head * len(self.ids)
                logit = self.bias[head] + self.scale[head] * sum(self.weights[offset+i] for i in ids)
                score = 1 / (1 + math.exp(-logit))
                values[label] = round(score, 6)
                if score >= self.threshold:
                    passed.append(label)
                    if score > best[head]:
                        strongest = sorted(zip(ids, words), key=lambda pair: -self.weights[offset+pair[0]])
                        evidence[label] = [word for i, word in strongest[:3] if self.weights[offset+i] > 0]
                best[head] = max(best[head], score)
            spans.append({"start":start, "end":end, "text":prompt[start:end], "facets":passed, "scores":values})
        return {
            "facets": [label for label in FACETS if label in evidence],
            "scores": {label: round(value, 6) for label, value in zip(FACETS, best)},
            "threshold": self.threshold,
            "abstained": not evidence,
            "evidence": evidence,
            "spans": spans,
            "truncated": len(prompt) > MAX_REQUEST_CHARS,
            "model_sha256": self.digest,
            "source": "offline supervised action clauses v2 · int8",
            "scope": "Observed task requirements. Serving eligibility is decided independently.",
        }


@lru_cache(maxsize=1)
def load_router():
    return SpanRouter(MODEL_PATH.read_bytes())


def describe_task(prompt):
    return load_router().describe(prompt)
