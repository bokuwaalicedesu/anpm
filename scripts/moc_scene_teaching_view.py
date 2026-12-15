"""Read validated and pending scene-edit lessons for the native viewer."""
import json
from pathlib import Path
import re

DIGEST = re.compile(r"[0-9a-f]{64}")
EXTERNAL_HOLDOUT = Path(__file__).resolve().parents[1]/"docs/experiments/2026-12-13-ring-color-followup/teaching/transfer.json"


def _read(path):
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _valid(key):
    return isinstance(key, str) and DIGEST.fullmatch(key) is not None


def scene_review(store, feedback=None, teacher=None, *, request_id=None, holdout=EXTERNAL_HOLDOUT):
    """Return only reviews that agree with the selected run or the explicit last-edit pointer."""
    if store is None:
        return None
    root = Path(getattr(store,"path",store))/"router-teaching-v1"
    latest = _read(root/"last-scene-edit.json").get("id")
    explicit = (feedback or {}).get("id") or (feedback or {}).get("work_id")
    if feedback is not None and not _valid(explicit):
        return None
    keys = [latest, explicit] if teacher or feedback is None else [explicit]
    for key in dict.fromkeys(k for k in keys if _valid(k)):
        for state in ("done", "pending"):
            record = _read(root/state/(key+".json"))
            if (record.get("kind") != "scene" or not record.get("parent_scene") or record.get("id") != key
                    or (teacher and record.get("teacher_id") != teacher)
                    or (request_id and record.get("request_id") != request_id)):
                continue
            verification = _read(root/"holdouts"/(key+".json")) or _read(holdout)
            if verification.get("work_id") != key:
                verification = {}
            return dict(state=state, record=record, holdout=verification)
    return None


def teaching_fields(review):
    record, state = review["record"], review["state"]
    decision = record.get("decision", "")
    status = "Observed · waiting for teacher review" if state == "pending" else {
        "verified":"Verified · edit connection admitted", "withheld":"Withheld · checks did not pass"
    }.get(decision, decision.capitalize() or "Reviewed")
    rows = [("Scene edit teaching", status), ("Observed fallback", record.get("prompt", ""))]
    preservation = record.get("variant") == "preservation"
    if preservation:
        binding = record.get("binding") or {}
        if binding.get("target") and binding.get("protected_target"):
            rows.append(("Proposed roles", f"Recolor {binding['target']} · preserve {binding['protected_target']}"))
        if binding.get("surface"):
            rows.append(("Observed wording", binding["surface"]))
    if state=="pending":
        return rows
    if record.get("property"):
        rows.append(("Verified property", record["property"]))
    endpoints = (("independent_write","Transfer target"),("independent_read","Protected in transfer scene")) if preservation else (
        ("source_endpoint","Original scene"),("changed_endpoint","Changed scene"))
    for field,title in endpoints:
        end=record.get(field)
        if isinstance(end,dict):
            value=end.get("color")
            rgb=f" · #{value:06x}" if type(value) is int else ""
            rows.append((title,f"{end.get('object','Object')} · {end.get('geometry','mesh')} · mesh {end.get('mesh_id')} · material {end.get('material_id')}{rgb}"))
    if record.get("reason"):
        rows.append(("Decision evidence",str(record["reason"])))
    held=review["holdout"]
    if held:
        passed=held.get("passed")
        rows.append(("Independent third scene","Passed" if passed is True else "Failed" if passed is False else "Recorded"))
        rows.append(("Holdout execution",f"{held.get('route','Unknown route')} · {held.get('teacher_positions','?')} teacher positions"))
        if "changed_outside" in held and "protected_pixels" in held:
            rows.append(("Protected holdout pixels",f"{held['changed_outside']:,} changed out of {held['protected_pixels']:,}"))
    else:
        rows.append(("Independent third scene","No separate held-out result linked to this review."))
    votes = record.get("votes") or {}
    if isinstance(votes, dict):
        labels={"request":"Edit proposal","wrong_object":"Different-object control",
                "single":"Single-change control","multiple":"Additional-change control",
                "original_mesh":"Original mesh","changed_mesh":"Independently generated mesh"}
        if preservation:
            labels.update(observed="Original request",roles_exchanged="Reversed roles",
                          conditional="Conditional change",second_edit="Two changes")
        for key,label in labels.items():
            vote = str(votes.get(key,""))
            if vote:
                human = {"COLOR":"Only the material color", "EXTRA":"Additional change or condition",
                         "UNCLEAR":"Unclear"}.get(vote,vote.replace("_"," ").lower())
                if re.fullmatch("M[0-9]+",vote):
                    human = "Mesh "+vote[1:]
                rows.append(("Teacher vote · "+label,human))
    return rows
