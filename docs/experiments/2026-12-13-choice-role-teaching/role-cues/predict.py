"""Shadow role predictions from teacher-labelled spans. Never authorizes a route."""
from collections import Counter, defaultdict
from itertools import permutations
from math import log
from pathlib import Path
import re
import sys

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from moc_choice_role_teaching import options


WORD = re.compile(r"[^\W\d_]+|\d+|[^\w\s]", re.UNICODE)
ROLES = ("choices", "slots")


def normal(token):
    token = token.casefold()
    if len(token) >= 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def features(text, span):
    left = [normal(x) for x in WORD.findall(text[:span["start"]])[-3:]][::-1]
    right = [normal(x) for x in WORD.findall(text[span["end"]:])[:3]]
    result = {"span:" + ("list" if span.get("kind") == "enumeration" else "number"): 1.0}
    for direction, context in (("L", left), ("R", right)):
        for i, word in enumerate(context):
            if not word.isalpha():
                break
            result[f"{direction}{i}:{word}"] = 1 / (i + 1)
            if i:
                result[f"{direction}{i - 1}/{i}:{context[i - 1]} {word}"] = 1 / i
    return result


def identity(span):
    return (span["start"], span["end"])


class RoleCues:
    def __init__(self):
        self.table = defaultdict(Counter)
        self.observations = Counter()

    def teach(self, prompt, annotated):
        nums, alternatives = options(prompt)
        labels = {identity(annotated[role]): role for role in ROLES}
        candidates = nums + alternatives
        if not set(labels) <= {identity(span) for span in candidates}:
            raise ValueError("Teacher span missing from tokenization")
        for span in candidates:
            key = labels.get(identity(span), "other")
            self.observations[key] += 1
            for feature in features(prompt, span):
                self.table[feature][key] += 1

    def score(self, prompt, span, role):
        total = 0
        for feature, weight in features(prompt, span).items():
            counts = self.table.get(feature)
            if counts:
                support = counts[role]
                competing = max(counts[label] for label in (*ROLES, "other") if label != role)
                total += weight * log((support + 1) / (competing + 1))
        return total

    def predict(self, prompt):
        nums, alternatives = options(prompt)
        # Score each distinct assignment independently of the requested answer.
        # Collapse repeated mentions giving the same operand values before checking ties.
        scores = {}
        for choices, slots in permutations(nums + alternatives, 2):
            if slots.get("kind") == "enumeration" or not (2 <= choices["value"] <= 32 and 1 <= slots["value"] <= 16):
                continue
            if choices["start"] < slots["end"] and slots["start"] < choices["end"]:
                continue
            pair = (choices["value"], slots["value"])
            a = self.score(prompt, choices, "choices")
            b = self.score(prompt, slots, "slots")
            if a > 0 and b > 0:
                scores[pair] = max(scores.get(pair, float("-inf")), a + b)
        viable = sorted(((score, pair) for pair, score in scores.items() if score > 0), reverse=True)
        if viable and (len(viable) == 1 or viable[0][0] > viable[1][0] + .5):
            return viable[0][1]
        return None
