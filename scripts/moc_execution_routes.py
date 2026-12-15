"""Classify measured request paths using traces and preserve comparison arms and timer scopes."""
from collections import defaultdict
import math
from statistics import median


NAMES = {"inkling_only": "Inkling only", "anpm_only": "ANPM only",
         "fallback": "ANPM → Inkling fallback", "teacher_learning": "Inkling + pathway learning",
         "inkling_tools": "Inkling + tools"}
ARCHIVED = {"Inkling": "inkling_only", "ANPM skill": "anpm_only", "ANPM graph": "anpm_only",
            "ANPM composition": "anpm_only", "Inkling fallback": "fallback"}


def route_label(arm):
    recorded = arm.get("route", "")
    kind = arm.get("route_kind") or ARCHIVED.get(recorded)
    if kind == "inkling_tools":
        return recorded or NAMES[kind]
    return NAMES.get(kind, recorded or "Unrecorded route")


def timing_scope(arm, *, inside_first_encounter=False):
    if arm.get("timing_scope"):
        return arm["timing_scope"]
    if route_label(arm) == NAMES["inkling_only"]:
        return "Ordinary call within first encounter" if inside_first_encounter else "Full ordinary request"
    return "Full request"


def trace_label(trace):
    if trace.get("route_kind") in ("hybrid_subtasks", "anpm_clarification") and trace.get("execution_route"):
        return trace["execution_route"]
    if trace.get("route") == "moc":
        return NAMES["anpm_only"]
    if trace.get("route") == "inkling":
        return NAMES["teacher_learning"] if trace["admission"]["decision"] == "admitted" else NAMES["fallback"]
    return "Unrecorded route"


def observation(series, route, scope, case_id, prompt, ms, reference=None, reference_scope=None):
    if not isinstance(ms, (float, int)) or not math.isfinite(ms) or ms < 0:
        raise ValueError("Expected a finite, nonnegative request duration")
    return dict(series=series, route=route, scope=scope, id=case_id, prompt=prompt, elapsed_ms=ms,
                reference_ms=reference, reference_scope=reference_scope)


def recover_percentage_pairs(study):
    """The original percentage archive carried both measured arms in each case record."""
    pairs = []
    required = {"ordinary_ms", "hybrid_ms", "second_route", "ordinary_positions",
                "hybrid_positions", "admission", "prompt"}
    for row in study.cases:
        details = row.get("details")
        if not isinstance(details, dict) or not required.issubset(details):
            return []
        passed = (details.get("ordinary_answer_check") or {}).get("pass")
        direct = dict(route_kind="inkling_only", elapsed_ms=details["ordinary_ms"],
                      positions=details["ordinary_positions"], grade="Value + unit OK" if passed else "See case")
        route = trace_label({"route": details["second_route"], "admission": details["admission"]})
        hybrid = dict(route=route, elapsed_ms=details["hybrid_ms"], positions=details["hybrid_positions"],
                      grade=row.get("outcome"))
        pairs.append(dict(name=row["name"], id=row["name"], prompt=details["prompt"], baseline=direct, candidate=hybrid))
    return pairs


def pair_observations(study):
    if not study.pairs:
        return
    details = {r["details"].get("case_id", r["name"]): r["details"] for r in study.cases
               if isinstance(r.get("details"), dict)}
    for row in study.pairs:
        d = details.get(row["id"], {})
        title = row.get("prompt") or d.get("prompt") or row["name"]
        direct = row["baseline"]
        nested = d.get("first_encounter_total_ms")
        direct_scope = timing_scope(direct, inside_first_encounter=nested is not None)
        baseline = direct.get("elapsed_ms") if route_label(direct) == NAMES["inkling_only"] else None
        independent_ms = row.get("inkling_control_ms")
        independent_scope = "Independent Inkling bypass on matched evidence and prompt"
        if independent_ms is not None:
            baseline = independent_ms
        if direct.get("elapsed_ms") is not None:
            yield observation(study.arm_names[0], route_label(direct), direct_scope, row["id"], title, direct["elapsed_ms"],
                              independent_ms, independent_scope if independent_ms is not None else None)
        candidate = row["candidate"]
        if candidate.get("elapsed_ms") is not None:
            yield observation(study.arm_names[1], route_label(candidate), timing_scope(candidate),
                              row["id"], title, candidate["elapsed_ms"], baseline,
                              independent_scope if independent_ms is not None else direct_scope)
        if nested is not None and "first_admission" in d:
            first = trace_label({"route": "inkling", "admission": d["first_admission"]})
            yield observation("First encounter", first, "Full request including the ordinary call",
                              row["id"], title, nested, baseline, direct_scope)


def primers(rows, *, condensed):
    for row in rows:
        raw = row["sample"] if condensed else row["trace"]
        yield observation("Acquisition", trace_label(raw), "Full teaching request", row["operation"], row["prompt"],
                          raw["elapsed_ms"] if condensed else row["ms"])


def route_groups(observations):
    """Reference values belong only to the corresponding measured rows in this bucket."""
    groups = defaultdict(list)
    for row in observations:
        groups[(row["series"], row["route"], row["scope"], row["reference_scope"])].append(row)
    result = []
    for (series, route, scope, ref_scope), rows in groups.items():
        values = [r["elapsed_ms"] for r in rows]
        refs = [r["reference_ms"] for r in rows if r["reference_ms"] is not None]
        result.append(dict(series=series, route=route, scope=scope, reference_scope=ref_scope, count=len(rows),
                           total_ms=sum(values), median_ms=median(values), rows=rows, matched=len(refs),
                           ref_total_ms=sum(refs) if refs else None, ref_median_ms=median(refs) if refs else None))
    return result
