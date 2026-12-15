"""Small supervised observer for the work requested in a prompt (backed by C++20 libanpm_domains_core.so)."""
import base64
import ctypes as C
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re

from moc_native_domains_core import lib, raise_core, take_json

MAX_REQUEST_CHARS = 4096
MODEL_PATH = Path(__file__).resolve().parents[1] / "benchmarks/moc-task-spans-v2.json"
FACETS = ("explain", "compute", "current_lookup", "create_artifact", "inspect_image", "calendar")
TOKENS = re.compile(r"[a-z]+|\d+(?:\.\d+)?", re.ASCII)
QUOTED = re.compile(r'''"[^"\n]*"|“[^”\n]*”|(?<!\w)'[^'\n]+'(?!\w)|(?<!\w)‘[^’\n]+’''')
BOUNDARY = re.compile(r"(?:[;!?\n]+|(?<!\d)[.,]|[.,](?!\d)|\b(?:and|then|also)\b)", re.I)
WORD = re.compile(r"[a-z]+|\d+(?:\.\d+)?", re.ASCII)
FUNCTION_WORDS = frozenset(
    "a an the this these that those some any both your our my their its it them me us "
    "of for in with from at on to as by into per is are was were be been will would "
    "has have had can could do does did s please".split()
)


def features(text):
    words = [
        "<num>" if word[0].isdigit() else word
        for word in TOKENS.findall(text[:MAX_REQUEST_CHARS].lower().replace("’", "'"))
    ]
    return set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}


def action_spans(prompt):
    text = prompt[:MAX_REQUEST_CHARS]
    masked = QUOTED.sub(lambda m: " " * len(m.group()), text)
    left = 0
    for end, following in [(m.start(), m.end()) for m in BOUNDARY.finditer(masked)] + [(len(text), len(text))]:
        value = masked[left:end].strip()
        if value and WORD.search(value.lower()):
            start = left + len(masked[left:end]) - len(masked[left:end].lstrip())
            yield start, start + len(value), value
        left = following


def span_features(clause):
    terms = ["#" if w[0].isdigit() else w for w in WORD.findall(clause.lower())]
    words = [
        w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w
        for w in terms
        if w not in FUNCTION_WORDS
    ]
    if not words:
        return set()
    result = set(words)
    result.update(f"{a} {b}" for a, b in zip(words, words[1:]))
    result.add("^" + words[0])
    if len(words) > 1:
        result.add("^" + words[0] + " " + words[1])
    return result


class SpanRouter:
    extract_features = staticmethod(span_features)

    def __init__(self, data=None):
        if data is not None:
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
        else:
            self.digest = None

    def describe(self, prompt):
        return describe_task(prompt)


@lru_cache(maxsize=1)
def load_router():
    return SpanRouter()


def describe_task(prompt):
    if not isinstance(prompt, str):
        raise ValueError("Expected text prompt")
    out = C.c_void_p()
    if lib().anpm_task_describe(prompt.encode("utf-8"), C.byref(out)) != 1:
        raise_core(ValueError)
    res = take_json(out)
    res["scores"] = {label: res["scores"][label] for label in FACETS if label in res["scores"]}
    for span in res.get("spans", ()):
        if "scores" in span:
            span["scores"] = {label: span["scores"][label] for label in FACETS if label in span["scores"]}
    return res
