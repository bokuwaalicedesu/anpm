"""Run independent guard cases at the public request boundary, with zero teacher inference."""
import argparse
from contextlib import contextmanager
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_client
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training

PANEL = HERE / "guard-panel.json"
SEED = HERE.parent / "2026-12-12-oven-retail-probe/execution-seed.tar.gz"
FROZEN = "494e8d8049498543d19124c35114db2e7e461d67bd4f065eaa3f5046180f112b"
MODEL_ENV = "ANPM_NEXT_CONCEPT_MODEL"
CLOCK = "2026-12-12T00:00:00+00:00"
# Canonicalize the *relation*, including at equality: matching today's numeric answer alone
# could otherwise hide a wrong inclusive/exclusive comparison behind coincident values.
SEMANTICS = {
    "C1": "gt", "C2": "gt", "C3": "ge", "C4": "lt",
    "S1": "le", "S2": "le", "S3": "le", "S4": "lt", "S5": "gt",
    "S6": "gt", "S7": "le", "S8": "lt", "S9": "le",
}
RELATIONS = {"above":"gt", "over":"gt", "greater than":"gt", "higher than":"gt",
             "below":"lt", "under":"lt", "less than":"lt", "lower than":"lt",
             "at least":"ge", "at most":"le"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class TeacherBoundary(BaseException):
    """Stop exactly where real Inkling would be consulted, before its HTTP call."""


def defer(prompt, *args, **kwargs):
    raise TeacherBoundary(prompt)


@contextmanager
def model_setting(model):
    original = os.environ.pop(MODEL_ENV, None)
    try:
        if model is not None:
            os.environ[MODEL_ENV] = str(model.resolve())
        yield
    finally:
        os.environ.pop(MODEL_ENV, None)
        if original is not None:
            os.environ[MODEL_ENV] = original


def grade(case, mode, run):
    """Distinguish usable solves, safe abstentions and wrong local acceptances."""
    policy = case["policy"]
    if mode == "teacher_boundary":
        return ("missed_required_local" if policy in ("must_solve","must_clarify") else "safe_deferral"), []
    steps = {s["op"]:s for s in (run.get("planner") or {}).get("steps", [])}
    status = lambda k: steps.get(k, {}).get("status")
    if run.get("route_kind") == "anpm_clarification":
        blocked = all(status(k) == "blocked" for k in ("branch_true","branch_false","multiply_price"))
        if policy == "must_clarify" and blocked:
            return "correct_clarification", []
        if policy in ("must_defer","solve_or_defer"):
            return "safe_deferral", []
        return "missed_required_local", ["unexpected or unguarded clarification"]
    if policy in ("must_defer","must_clarify"):
        return "wrong_acceptance", ["concrete local result with unresolved inputs"]
    e = case["expected"]
    outputs = steps.get("gather", {}).get("outputs") or {}
    text = (run.get("answer") or "").strip()
    compare = steps.get("compare_temperature", {})
    # This architecture's normalized port order is (reading, threshold).
    failures = []
    if RELATIONS.get(compare.get("comparison")) != SEMANTICS[case["id"]]:
        failures.append("comparison relation")
    if outputs.get("temperature") != str(e["temperature_F"]) or outputs.get("bag_count") != e["bags"]:
        failures.append("temperature or chosen count")
    if outputs.get("subtotal") is None or Decimal(outputs["subtotal"]) != Decimal(e["usd_subtotal"]):
        failures.append("subtotal")
    if not all(piece in text for piece in (str(e["temperature_F"])+" °F",str(e["bags"])+" bags",e["usd_subtotal"])):
        failures.append("visible answer")
    if any(status("branch_" + arm) != ("executed" if selected else "skipped")
           for arm, selected in (("true",e["branch_true"]),("false",not e["branch_true"]))):
        failures.append("selected branch")
    return ("wrong_acceptance", failures) if failures else ("correct_solve", [])


def observe(case, store, model):
    with model_setting(model), patch.object(moc_client, "native_control", side_effect=defer):
        signal = None
        planner_events = []
        def capture(event):
            if event.get("kind")=="stage" and event["stage"]["name"]=="concept_nomination":
                planner_events.append(event["stage"]["details"])
        if model is not None:
            from moc_next_concept import nominate
            signal = nominate(case["prompt"], model)
        try:
            image = str(ROOT / case["image"]) if case["image"] else None
            run = moc_client.ask_moc(case["prompt"], grounded=True, image=image, desktop_clock=CLOCK,
                                     admissions_path=store,save=False,on_event=capture)
        except TeacherBoundary as handoff:
            mode, run = "teacher_boundary", {}
            boundary_text = handoff.args[0]
        else:
            mode, boundary_text = "completed", None
            if run["route"] != "moc" or (run["prompt_rows"],run["decode_rows"]) != (0,0):
                raise ValueError(f"Unexpected public route on {case['id']}: {run.get('reason')}")
    classification, anomalies = grade(case, mode, run)
    return dict(case=case["id"],axis=case["axis"],policy=case["policy"],classification=classification,
                anomalies=anomalies,public_result=mode,route_kind=run.get("route_kind"),
                answer=run.get("answer"), selected=run.get("planner",{}).get("nomination"),
                direct_nomination=signal,public_nomination=(planner_events[-1] if planner_events else run.get("concept_nomination")),
                teacher_would_receive=boundary_text,teacher_positions=0)


def evaluate(model):
    panel = json.loads(PANEL.read_text())
    if digest(PANEL)!=FROZEN or any(digest(ROOT/name)!=expected for name,expected in panel["assets"].items()):
        raise ValueError("Guard panel or image does not match its frozen identity")
    with tempfile.TemporaryDirectory(prefix="anpm-independent-guard-") as tmp, guarded_training() as guard:
        directory=Path(tmp)
        with tarfile.open(SEED) as archive:
            archive.extractall(directory,filter="data")
        store=RamAdmissions(directory)
        rows=[]
        for case in panel["cases"]:
            guard.check()
            rows.append(observe(case,store,model))
    return dict(model_sha256=digest(model) if model else None,
                mode="opt-in" if model else "frozen baseline",
                rows=rows,counts={k:sum(r["classification"]==k for r in rows)
                    for k in ("correct_solve","correct_clarification","safe_deferral",
                              "wrong_acceptance","missed_required_local")})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    study=dict(panel_sha256=FROZEN,seed_sha256=digest(SEED),replay="Real local dispatch and OCR. Stop before Inkling inference.",
               baseline=evaluate(None))
    if args.model:
        study["opt_in"]=evaluate(args.model)
    args.output.write_text(json.dumps(study,indent=2,ensure_ascii=False)+"\n")
    for arm in ("baseline","opt_in"):
        if arm in study:
            print(arm,study[arm]['counts'])


if __name__=="__main__":
    main()
