"""Teach one verified public GSM8K row and measure transfer through existing percentage pathways."""
import argparse
from functools import partial
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from time import perf_counter_ns
from urllib.request import urlopen

from inkling import save_report
from moc_admission import ram_admission_store
from moc_client import GENERAL_BUDGET, ask_moc, native_control
from moc_curriculum import CurriculumTrainer
from moc_curriculum_teacher import teacher
from moc_percentage import bind, contract, oracle
from moc_percentage_policy import PERCENT_POLICY
from moc_teacher_graph import POLICY, SCHEMA, compile_teacher, execute
from moc_training_supervisor import training_cli


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "benchmarks/public-gsm8k-percentage-v1.json"
INSTRUCTION = ("Answer the user's question. Spell out currency units, for example dollars. "
               + PERCENT_POLICY.strip())


def source_row(source, local_file):
    url = f"https://raw.githubusercontent.com/{source['repository']}/{source['revision']}/{source['file']}"
    with (local_file.open("rb") if local_file else urlopen(url, timeout=15)) as stream:
        for _ in range(source["row_index_zero_based"] + 1):
            line = stream.readline(16385)
            if not line.endswith(b"\n") or len(line) > 16384:
                raise ValueError("Missing or oversized source row")
    if hashlib.sha256(line).hexdigest() != source["raw_line_sha256_including_lf"]:
        raise ValueError("Public source row failed the pinned SHA-256")
    row = json.loads(line)
    if hashlib.sha256(row["question"].encode()).hexdigest() != source["question_utf8_sha256"]:
        raise ValueError("Question differs from the frozen training prompt")
    # The publisher's final scalar is an offline cross-check. Discard its worked solution.
    return row["question"], Fraction(row["answer"].rsplit("#### ", 1)[1].strip())


def context(binding):
    return {**contract(binding), "policy": POLICY, "graph_schema": SCHEMA}


def qualify(example, answer, store, background_call):
    bindings = example["bindings"]
    key = context(bindings)
    try:
        graph, evidence = compile_teacher(answer, bindings)
    except (ArithmeticError, ValueError) as exc:
        return {"status": "rejected", "reason": str(exc)}
    # The source records the question's provenance. The graph and proof come from Inkling.
    evidence["training_source"] = example["source"]
    evidence["binding_source"] = "human annotation of a published question"
    previous = store.lookup(key)
    if previous:
        if execute(previous["graph"], bindings)[1] != oracle(bindings):
            return {"status": "rejected", "reason": "Existing graph disagreed with source oracle"}
        return {"status": "known", "contract": key, "graph": previous["graph"]}
    store.admit(key, [n["op"] for n in graph["nodes"]], evidence, graph=graph)
    return {"status": "admitted", "contract": key, "graph": graph, "evidence": evidence}


def evaluate(probe, store):
    binding = bind(probe["prompt"])
    record = store.lookup(context(binding)) if binding else None
    result = {**probe, "binding": binding}
    if record is None:
        return {**result, "route": "would_fall_back", "ran_inference": False,
                "passed": binding is None and probe["expected"] is None}
    start = perf_counter_ns()
    trace = ask_moc(probe["prompt"], save=False, admissions_path=store)
    wall_ms = (perf_counter_ns() - start) / 1e6
    amount = str(execute(record["graph"], binding)[1])
    expected_text = f"{probe['expected']} {probe.get('unit')}. "
    matched = amount == probe["expected"] and trace.get("answer", "").startswith(expected_text)
    positions = trace["prompt_rows"] + trace["decode_rows"]
    return {**result, "route": trace["route"], "positions": positions, "answer": trace["answer"],
            "node_trace": [s for s in trace["stages"] if s["name"].startswith("node_")],
            "wall_ms": wall_ms, "passed": matched and trace["route"] == "moc" and positions == 0}


def direct_controls(panel, output):
    """Measure the ordinary request exactly as the live client's percentage fallback would send it."""
    rows = []
    report = {"schema": "anpm.gsm8k-transfer-controls.v1", "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
              "options": {"general_text": True, "max_tokens": GENERAL_BUDGET, "cache_prompt": False}, "rows": rows}
    for probe in panel["holdouts"]:
        if probe["expected"] is None:
            continue
        start = perf_counter_ns()
        run = native_control(probe["prompt"], None, general_text=True, max_tokens=GENERAL_BUDGET)
        wall_ms = (perf_counter_ns() - start) / 1e6
        if run["route"] != "inkling" or run["engine_timings"]["cache_n"] or run["prompt_rows"] <= 0:
            raise ValueError("Control did not execute independent ordinary Inkling inference")
        row = {k: run[k] for k in ("id", "created_at", "answer", "rendered_prompt", "prompt_rows",
                                   "decode_rows", "engine_timings", "finish_reason", "route")}
        row.update(prompt=probe["prompt"], expected=probe["expected"], unit=probe["unit"],
                   wall_ms=wall_ms, positions=run["prompt_rows"] + run["decode_rows"],
                   prompt_ids_sha256=hashlib.sha256(str(run["native"]["prompt_ids"]).encode()).hexdigest())
        # Grade the first, unit-qualified result independently of the teacher's equation.
        first_line = run["answer"].strip().splitlines()[0].strip().rstrip(".") if run["answer"].strip() else ""
        parts = first_line.split()
        try:
            row["passed"] = (len(parts) == 2 and Fraction(parts[0]) == Fraction(probe["expected"])
                             and parts[1] == probe["unit"] and run["finish_reason"] == "eos")
        except (ZeroDivisionError, ValueError):
            row["passed"] = False
        rows.append(row)
        save_report(output, report)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Optional local copy of the pinned train JSONL prefix")
    parser.add_argument("--report", required=True, type=Path, help="New output path for this run")
    parser.add_argument("--endpoint", help="Native ANPM llama.cpp endpoint")
    parser.add_argument("--controls-only", action="store_true", help="Time direct Inkling on the two supported transfer probes")
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Choose a new report path to preserve prior observations")
    panel = json.loads(FIXTURE.read_text())
    if args.controls_only:
        if args.endpoint:
            import os
            os.environ["ANPM_NATIVE_URL"] = args.endpoint
        return direct_controls(panel, args.report)
    question, reference = source_row(panel["source"], args.source)
    if oracle(panel["bindings"]) != reference:
        raise ValueError("Supervised slots disagree with publisher's final scalar")
    lesson = {k: panel[k] for k in ("source", "bindings", "id")}
    lesson["prompt"] = question
    store = ram_admission_store()
    key = context(lesson["bindings"])
    before = store.measure()
    existed = store.lookup(key) is not None
    journal = store.path / "curriculum" / panel["id"]
    with CurriculumTrainer(journal, store, partial(teacher, endpoint=args.endpoint, policy=INSTRUCTION), qualify) as trainer:
        receipt = trainer.teach(lesson)
        state = trainer.wait(receipt["job_id"])
    record = store.lookup(key)
    # Run the serving path only on qualified bound probes. An ambiguous probe is a decision-only check.
    holds = [evaluate(p, store) for p in panel["holdouts"]]
    data = {"schema": "anpm.public-gsm8k-lesson.v1", "source": panel["source"],
            "manifest_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
            "source_bind_via_percentage_grammar": bind(question), "supervised_bindings": panel["bindings"],
            "source_numeric_reference": str(reference), "native_system_policy": INSTRUCTION,
            "store_path": str(store.path), "journal": str(journal), "existed_before": existed,
            "before": before, "after": store.measure(), "receipt": receipt, "qualification": state,
            "holdouts": holds, "record_present_after": record is not None}
    save_report(args.report, data)
    label = "resumed receipt" if receipt["reused_job"] else state["status"]
    print(f"{label} · {sum(x['passed'] for x in holds)}/{len(holds)} transfer and guard checks",
          flush=True)
    return 0 if state["status"] in {"admitted", "known"} and all(x["passed"] for x in holds) else 1


if __name__ == "__main__":
    raise SystemExit(training_cli(main, Path(__file__).resolve()))
