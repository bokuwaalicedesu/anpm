"""Qualify and bind public percentage-change phrasings (backed by C++20 libanpm_domains_core.so)."""
import ctypes as C
from fractions import Fraction
import json
import os
from pathlib import Path

from moc_native_domains_core import (
    lib,
    raise_core,
    take_json,
    to_json_bytes,
)

PROPOSAL_POLICY = """Solve the user's one-step percentage-change question. Return a single JSON object with these string fields:
"operation": "amount_lost" (part or reduction amount), "remaining" (value after reduction), or "increased_final" (value after increase);
"base": exact starting number copied from the question;
"rate": exact percentage number copied from the question;
"unit": output unit word ("dollars", "euros", "litres", "millilitres", "kg", "grams", "metres", "units", "items", "boxes", "books", "tickets", "bags", "bottles", or "people");
"base_span": exact phrase in the question naming the starting value;
"rate_span": exact phrase in the question naming the percentage;
"question_span": exact phrase in the question asking for the result.
If the question is outside this one-step percentage-change scope, return {"operation": "abstain", "base": "", "rate": "", "unit": "", "base_span": "", "rate_span": "", "question_span": ""}."""

CHECK_POLICY = """Solve the user's question independently. If it is a fully specified one-step percentage change, answer in exactly two lines. First line: final decimal number and its unit (spell out dollars and euros). Second line: an arithmetic equation using the original numbers or their decimal fractions, +, -, *, / and parentheses, ending with = and the decimal result. No percent signs, variables or commentary. If the result is ambiguous, say so instead."""

OPERATIONS = ("amount_lost", "remaining", "increased_final")


def _norm(prompt):
    out = C.c_void_p()
    rc = lib().anpm_public_binding_normalize(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    return rc, take_json(out)


def slots(prompt):
    _, d = _norm(prompt)
    if d.get("slots") is None:
        raise ValueError("Unable to bind numerical percentage slots")
    offs = d["offsets"]
    return d["slots"], {"base": tuple(offs["base"]), "rate": tuple(offs["rate"])}, d["unit_span"]


def question(prompt):
    _, d = _norm(prompt)
    return d.get("question")


def scalar(value):
    return Fraction(str(value).replace(",", "").strip())


def scope(prompt):
    _, d = _norm(prompt)
    return d.get("scope")


def features(prompt, quoted=None):
    _, d = _norm(prompt)
    return d.get("features")


def lexical_features(prompt, quoted=None):
    _, d = _norm(prompt)
    return d.get("lexical_features")


def proposal(prompt, public_scalar, native_run):
    out = C.c_void_p()
    rc = lib().anpm_public_binding_proposal(
        prompt.encode("utf-8"),
        str(public_scalar).encode("utf-8"),
        to_json_bytes(native_run),
        C.byref(out),
    )
    if rc != 1:
        raise_core(ValueError)
    return take_json(out)


def challenges(prompt, proposed):
    out = C.c_void_p()
    rc = lib().anpm_public_binding_challenges(
        prompt.encode("utf-8"), to_json_bytes(proposed), C.byref(out)
    )
    if rc != 1:
        raise_core(ValueError)
    return take_json(out)


def check_equation(run, bindings):
    out = C.c_void_p()
    rc = lib().anpm_public_binding_check_equation(
        to_json_bytes(run), to_json_bytes(bindings), C.byref(out)
    )
    if rc != 1:
        raise_core(ValueError)
    d = take_json(out)
    return d["graph"], d["evidence"]


def qualify(prompt, proposed, challenge_list, check_runs):
    out = C.c_void_p()
    rc = lib().anpm_public_binding_qualify(
        prompt.encode("utf-8"),
        to_json_bytes(proposed),
        to_json_bytes(challenge_list),
        to_json_bytes(check_runs),
        C.byref(out),
    )
    if rc != 1:
        raise_core(ValueError)
    return take_json(out)


class Router:
    """Native-backed public percentage-change phrasing router (APBR\\x02)."""

    def __init__(self, model=None):
        self._model = model if model is not None else {"rules": []}

    @property
    def rules(self):
        return {
            (r["direction"], r["family"], r["head"], r["operation"]): {bytes.fromhex(o) for o in r["origins"]}
            for r in self._model.get("rules", ())
        }

    def learn(self, qualified):
        out = C.c_void_p()
        rc = lib().anpm_public_binding_router_learn(
            to_json_bytes(self._model), to_json_bytes(qualified), C.byref(out)
        )
        if rc < 0:
            raise_core(ValueError)
        self._model = take_json(out)
        return self

    def bind(self, prompt):
        if not isinstance(prompt, str):
            return None
        out = C.c_void_p()
        rc = lib().anpm_public_binding_match(
            to_json_bytes(self._model), prompt.encode("utf-8"), C.byref(out)
        )
        if rc < 0:
            raise_core(ValueError)
        return take_json(out) if rc == 1 else None

    def dump(self, path):
        if lib().anpm_public_binding_router_dump(to_json_bytes(self._model), os.fsencode(Path(path))) != 1:
            raise_core(ValueError)
        return Path(path)

    @classmethod
    def load(cls, path):
        out = C.c_void_p()
        if lib().anpm_public_binding_router_load(os.fsencode(Path(path)), C.byref(out)) != 1:
            raise_core(ValueError)
        return cls(take_json(out))
