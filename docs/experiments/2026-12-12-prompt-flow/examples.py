"""Trace measured control, first encounter, reuse and abstention through the local desktop APIs."""
import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_client import ask_moc, native_control
from moc_context_links import contract_id
from moc_dendrite_handoff import resume
from moc_ram import RamAdmissions

INITIAL = "A tank held 200 litres and increased by 10 percent. What is the new volume?"
CHANGED = "A container started with 60 kg and grew by 17.5 percent. Give the new weight."
AMBIGUOUS = "A rate changed by 10 percent. How much?"
INSTANT = "2026-12-12T00:00:00+00:00"


def native_summary(native):
    metadata = native["native"]
    return dict(id=native["id"], stop=native["finish_reason"], answer=native["answer"],
                evaluated_prompt_positions=native["prompt_rows"], evaluated_decode_positions=native["decode_rows"],
                rendered_prompt_sha256=sha256(native["rendered_prompt"].encode()).hexdigest(),
                prompt_ids=metadata["prompt_ids"], sampled_ids=[t["token_id"] for t in native["tokens"]])


def routed(prompt, store):
    start = perf_counter_ns()
    run = ask_moc(prompt, desktop_clock=INSTANT, admissions_path=store, grounded=True, save=False)
    wall = (perf_counter_ns() - start) / 1e6
    stages = []
    for stage in run["stages"]:
        detail = stage["details"]
        retained = {key: detail[key] for key in ("decision", "authority", "operation", "output_value",
                    "input_value", "candidate_only", "origin", "input_ids", "operand_edges", "clock_policy")
                    if key in detail}
        stages.append({"name":stage["name"], "status":stage["status"], **retained})
    receipt = run.get("admission", {})
    return dict(prompt=prompt, wall_ms=wall, route=run["route"], accepted_for_execution=run["accepted"],
                answer=run["answer"], final_decision=receipt.get("decision"), reason=run.get("reason"),
                negative_lesson=run.get("negative_lesson"),
                contract_id=contract_id(receipt["contract"]) if "contract" in receipt else None,
                prompt_rows=run["prompt_rows"], decode_rows=run["decode_rows"], bindings=run.get("bindings"),
                teacher_equation=receipt.get("teacher_equation"), proof=receipt.get("proof"),
                graph=run.get("compiled_graph"), native=native_summary(run["native"]) if "native" in run else None,
                stages=stages, checkpoints_after=len(list(store.path.glob("*.apm"))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    with TemporaryDirectory(prefix="anpm-route-map-") as folder:
        store = RamAdmissions(Path(folder) / "pathways")
        assert not store.records()
        start = perf_counter_ns()
        direct = native_control(INITIAL, INSTANT, general_text=True, live_calendar=True, max_tokens=1024)
        elapsed = (perf_counter_ns() - start) / 1e6
        control = dict(prompt=INITIAL, wall_ms=elapsed, route=direct["route"], native=native_summary(direct),
                       checkpoints_after=len(list(store.path.glob("*.apm"))))
        cold = routed(INITIAL, store)
        warm = routed(CHANGED, store)
        ambiguous = routed(AMBIGUOUS, store)
        pending = resume(store)
        if pending is not None:
            assert pending.result(timeout=30), "Background discovery did not finish"
        report = dict(reference_clock=INSTANT,
            measurement="One wall-clock observation per public Python call including its harness, in execution order. No GUI painting or history writes. First routed call may initialize recognizers. Native server already loaded, greedy control, seed 42, prompt cache off. Background dendrite discovery is queued on admission and may finish outside the timer.",
            control=control, hybrid_first=cold, anpm_only=warm, abstention=ambiguous)
        validate(report)
        options.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
        for key in ("control", "hybrid_first", "anpm_only", "abstention"):
            item = report[key]
            answer = item.get("answer", direct["answer"])
            print(key, item["route"], item.get("final_decision"), answer, flush=True)


def validate(report):
    direct, cold, warm, ambiguous = (
        report[key] for key in ("control", "hybrid_first", "anpm_only", "abstention")
    )
    assert direct["checkpoints_after"] == 0 and direct["native"]["answer"].splitlines()[0] == "220 litres"
    assert cold["final_decision"] == "admitted" and cold["checkpoints_after"] == 1
    assert cold["answer"] == direct["native"]["answer"]
    assert direct["native"]["prompt_ids"] == cold["native"]["prompt_ids"]
    assert cold["native"]["rendered_prompt_sha256"] == direct["native"]["rendered_prompt_sha256"]
    assert warm["final_decision"] == "hit" and warm["contract_id"] == cold["contract_id"]
    assert warm["answer"].partition(". ")[0] == "70.5 kg" and warm["prompt_rows"] == warm["decode_rows"] == 0
    assert ambiguous["route"] == "inkling"
    # The original archive predates persistent clarification lessons.
    lesson = ambiguous.get("negative_lesson")
    if lesson:
        assert lesson["reason"] == "percentage_missing_base"
        assert lesson["decision"] == ambiguous["final_decision"]
        assert lesson["decision"] in ("admitted", "rejected")
        assert ambiguous["checkpoints_after"] == 1 + (lesson["decision"] == "admitted")
    else:
        assert ambiguous["final_decision"] == "unrecognized" and ambiguous["checkpoints_after"] == 1


if __name__ == "__main__":
    main()
