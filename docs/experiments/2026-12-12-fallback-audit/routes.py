"""Inspect routing boundaries without calling a model or touching the personal store."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_client import ask_moc
from moc_memory import export_records
from moc_numeric_desktop import EXAMPLE
from moc_ram import RamAdmissions
from moc_teacher_graph import compile_teacher

EXPERIMENTS = ROOT / "docs" / "experiments"
BASELINE = EXPERIMENTS / "2026-12-12-prompt-flow" / "examples.json"


class TeacherBoundary(Exception):
    """Stop immediately before a model call."""


def mixed_preflight():
    records = export_records(EXPERIMENTS / "2026-12-07-ram-pathways" / "learned-graph.json")
    known = next(r for r in records if r.contract["operation"] == "remaining")
    with TemporaryDirectory() as temp:
        store = RamAdmissions(Path(temp) / "pathways")
        store.admit(known.contract, known.program, known.provenance, graph=known.graph)
        original_lookup = store.lookup_execution
        inspected = []

        def lookup(contract):
            record = original_lookup(contract)
            inspected.append(dict(operation=contract["operation"], found=record is not None,
                                  qualified=bool(record and record["numeric_qualified"])))
            return record

        events = []
        with patch.object(store, "lookup_execution", side_effect=lookup), \
                patch("moc_numeric_desktop.schedule") as schedule, \
                patch("moc_client.native_control", side_effect=TeacherBoundary) as teacher:
            try:
                ask_moc(EXAMPLE, admissions_path=store, save=False, on_event=events.append)
            except TeacherBoundary:
                pass
            else:
                raise AssertionError("Expected a model handoff")
        teacher.assert_called_once()
        schedule.assert_not_called()
        forwarded = teacher.call_args.args[0]
        stages = [event["stage"] for event in events if event["kind"] == "stage"]
        assert forwarded == EXAMPLE
        assert [(r["operation"],r["found"],r["qualified"]) for r in inspected] == [
            ("remaining",True,True), ("increased_final",False,False)]
        assert not any(s["name"].startswith("node_") for s in stages)
        reason = next(s["details"]["reason"] for s in stages if s["name"] == "admission")
        assert not teacher.call_args.kwargs.get("grounded_evidence")
        return dict(method="Actual ANPM entry point with the teacher call intercepted before inference.",
                    prompt=EXAMPLE, lookups=inspected, reason=reason,
                    full_prompt_forwarded=forwarded == EXAMPLE, partial_result_forwarded=False,
                    scheduler_calls=schedule.call_count, native_boundary_calls=teacher.call_count,
                    stages_before_teacher=[s["name"] for s in stages])


def failed_proof(archive):
    cold = archive["hybrid_first"]
    negative = "220 litres\n200 + 10 + 10 = 220 litres"
    fixture = dict(id="counterexample", route="inkling", finish_reason="eos",
                   prompt_rows=cold["prompt_rows"], answer=negative)
    try:
        compile_teacher(fixture, cold["bindings"])
    except ValueError as err:
        reason = str(err)
        assert reason == "No argument assignment proves this operation for varying base and rate"
        return dict(method="Synthetic negative control supplied to the actual compiler. No teacher call.",
                    prompt=cold["prompt"], supplied_answer=negative, decision="rejected", reason=reason)
    raise AssertionError("The compiler accepted an expression that fails after changing the base")


def archived_oven(case):
    path = EXPERIMENTS / "2026-12-07-context-composition" / "oven" / "runs" / f"{case}-desktop.json"
    row = json.loads(path.read_text())
    native = next(step["details"] for step in row["stages"] if step["name"] == "native")
    result = dict(source=str(path.relative_to(ROOT)), prompt=row["prompt"], reason=row["reason"],
                  operations=[n["op"] for n in row["context_trace"]["nodes"]],
                  execution_route=row["execution_route"], teacher_input_fields=native["evidence_inputs"],
                  response=row["answer"], qualifying_pathway=native["qualifying_pathway"],
                  teacher_prompt_positions=row["prompt_rows"], teacher_decode_positions=row["decode_rows"])
    assert result["qualifying_pathway"] is False and result["teacher_prompt_positions"] > 0
    expected = {"M1": [], "C1": ["source_png", "read_ocr"]}
    assert result["operations"] == expected[case]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    archive = json.loads(BASELINE.read_text())
    report = dict(mixed_preflight=mixed_preflight(), failed_proof=failed_proof(archive),
                  missing_oven_image=archived_oven("M1"), unreadable_oven_value=archived_oven("C1"))
    options.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    main()
