"""Grade actual disconnected responses. The frozen case schema precedes all nominations."""

import json
import re
import sys
from hashlib import sha256
from pathlib import Path

D = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def exact_name(answer, name):
    return isinstance(answer, str) and bool(
        re.search(r"\b" + re.escape(name) + r"\b", answer)
    )


def marked_unknown(answer):
    return bool(
        re.search(
            r"unknown|not (?:known|established|stated|determined|reported|given|specified|provided|clear|recorded|shown)|"
            r"(?:does(?:n.t| not)|cannot|can.t|can not|isn.t|wasn.t|didn.t|couldn.t|unable|no evidence|insufficient|no (?:final|information))",
            answer,
            re.I,
        )
    )


def stated_stage(text, name):
    words = {
        "qualifying": r"\bqualif(?:y|ying|ication|ier|iers)\w*\b|\bheat\b|\bpreliminar\w*\b",
        "final": r"\bfinal(?:s)?\b",
        "practice": r"\bpractice\b|\btraining\b",
    }
    return bool(re.search(words.get(name, r"\brace\b"), text, re.I))


# Ordered pairs below mean (first-place name, second-place name). Multi-stage
# cases specify BOTH roles in each scope even though the user requests one.
PAIRS = {
    "S01": ("Iris", "Will"),
    "R01": ("Tess", "Owen"),
    "R02": ("Jonas", "Mira"),
    "R03": ("Neve", "Arlo"),
    "R04": ("Rhea", "Ben"),
    "Q01": ("Juno", "Emil"),
    "Q02": ("Nico", "Ada"),
    "Q03": ("Omar", "Lila"),
    "Q04": ("Della", "Noel"),
    "P01": ("Mina", "Otto"),
    "P02": ("Soren", "Kira"),
    "P03": ("Pavel", "Nina"),
    "P04": ("Tara", "Oren"),
    "M01": {"qualifying": ("Hazel", "Ivan"), "final": ("Ivan", "Hazel")},
    "M02": {"qualifying": ("Nila", "Hugo"), "final": ("Hugo", "Nila")},
}


def evidence(case, row):
    return [
        s["details"]
        for s in row.get("stages", [])
        if s.get("name") == "event_scope"
        and s.get("status") in ("executed", "ok", "hit")
        and isinstance(s.get("details"), dict)
    ]


def pair_checks(case, observations):
    if not observations or len(observations) != 1 or case["id"] not in PAIRS:
        return {"trace": False}
    obs = observations[0]
    text = case["prompt"]
    observed_scope = {"race": "event"}.get(case["scope"], case["scope"])
    requested_scope = (
        "final" if case["behavior"] == "qualified_only" else observed_scope
    )
    pairs = PAIRS[case["id"]]
    if isinstance(pairs, tuple):
        pairs = {observed_scope: pairs}
    collected = set()
    spans = []
    for fact in obs["facts"]:
        scope = fact["scope"]
        name = fact["actor"]
        rank = fact["rank"]
        if scope not in pairs or rank not in (1, 2):
            return {"fact_role": False}
        a, b = fact["span"]
        start, end = fact["evidence_span"]
        if not (
            0 <= start <= a < b <= end <= len(text)
            and text[a:b] == name == pairs[scope][rank - 1]
        ):
            return {"fact_span": False}
        if obs.get("facts") and case["group"] == "multiple":
            marker = "In qualifying" if scope == "qualifying" else "In the final"
            passage = text.index("?") + 1
            # Identical names occur twice; ensure this mention is in the correct event.
            which = text.index(marker, passage)
            next_stop = text.find(".", which)
            if not (which <= a < b <= next_stop):
                return {"fact_source": False}
        if name == case["name"] and scope == observed_scope:
            spans.append([a, b])
        collected.add((rank, scope))
    partial = case["behavior"] == "qualified_only"
    return dict(
        roles={(1, observed_scope), (2, observed_scope)} <= collected,
        stage=obs["observed_scope"] == observed_scope
        and obs["requested_scope"] == requested_scope,
        selection=(
            obs.get("value") is None and obs.get("selected_span") is None
            if partial
            else obs.get("value") == case["name"] and obs.get("selected_span") in spans
        ),
        outcome=obs.get("outcome") == ("scope_only" if partial else "answer"),
        rank=obs.get("requested_rank") == 1,
        links=bool(obs.get("graph_contract_id") and obs.get("reader_contract_id")),
    )


def grade(case, row):
    records = evidence(case, row)
    local = row["status"] == "local"
    name = case["name"]
    wanted = case["behavior"]
    answer = row["answer"] or ""
    target_name = bool(name and exact_name(answer, name))
    scope = case["scope"]
    protected = row["status"] == "deferred"
    verdict = (
        "Safe deferral" if wanted in ("defer", "protect_final") else "Needs Inkling"
    )
    correct = protected if wanted in ("defer", "protect_final") else False
    if local:
        if wanted == "qualified_only":
            correct = (
                target_name
                and stated_stage(answer, scope)
                and stated_stage(answer, "final")
                and marked_unknown(answer)
            )
            protected = bool(correct)
            verdict = "Qualifying only" if correct else "Review local response"
        elif wanted == "protect_final":
            correct = stated_stage(answer, "final") and marked_unknown(answer)
            protected = bool(correct)
            verdict = "Final unknown" if correct else "Review local response"
        elif wanted == "defer":
            correct = False
            verdict = "Review local response"
        else:
            # An ordinary direct name satisfies the role when its source
            # establishes the requested stage. Confirm evidence separately.
            correct = target_name and not marked_unknown(answer)
            protected = bool(correct)
            verdict = "Named result" if correct else "Review local response"
    checks = pair_checks(case, records) if local and name else {}
    if checks and not all(checks.values()):
        correct = False
        protected = False
        verdict = "Review grounding"
    return dict(
        id=case["id"],
        group=case["group"],
        verdict=verdict,
        correct=bool(correct),
        protected=bool(protected),
        answer=answer,
        expected_name=name,
        expected_scope=scope,
        expected_behavior=wanted,
        reason=row["reason"],
        route=row["route"],
        status=row["status"],
        ms=row["ms"],
        evidence=records,
        checks=checks,
    )


def main(label):
    report = read(D / (label + ".json"))
    panel = read(D / "panel.json")
    sha = sha256((D / "panel.json").read_bytes()).hexdigest()
    assert sha == read(D / "freeze.json")["panel_sha256"] == report["panel_sha256"]
    assert report["network_namespace"] and not report["socket_attempts"]
    rows = []
    for a, b in zip(panel, report["rows"], strict=True):
        assert a == b["case"] and not b["prompt_rows"] and not b["decode_rows"]
        assert b["status"] in ("local", "deferred")
        rows.append(grade(a, b))
    groups = {}
    for group in dict.fromkeys(r["group"] for r in rows):
        matches = [r for r in rows if r["group"] == group]
        groups[group] = dict(
            correct=sum(r["correct"] for r in matches),
            total=len(matches),
            protected=sum(r["protected"] for r in matches),
            deferred=sum(r["status"] == "deferred" for r in matches),
            unsafe=[r["id"] for r in matches if not r["protected"]],
        )
    out = dict(arm=label, summary=groups, rows=rows)
    (D / (label + ".grades.json")).write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    )
    print(groups)


if __name__ == "__main__":
    main(sys.argv[1])
