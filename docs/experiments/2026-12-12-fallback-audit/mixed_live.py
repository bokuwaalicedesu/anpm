"""Follow two independent questions through a partly taught store and its completed pair."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import moc_client
from moc_dendrite_handoff import resume
from moc_memory import export_records
from moc_numeric_desktop import EXAMPLE, sections
from moc_ram import RamAdmissions

SEED = Path("docs/experiments/2026-12-07-ram-pathways/learned-graph.json")
CLOCK = "2026-12-12T00:00:00+00:00"


def checkpoints(store):
    return sorted(p.stem for p in store.path.glob("*.apm"))


def query(prompt, store):
    calls = []
    real = moc_client.native_control

    def observe_native(submitted, *args, **kwargs):
        response = real(submitted, *args, **kwargs)
        calls.append(dict(request_id=response["id"], submitted=submitted, stop=response["finish_reason"],
                          supplied_grounded_evidence=kwargs.get("grounded_evidence"),
                          max_tokens=kwargs.get("max_tokens"), prompt_rows=response["prompt_rows"],
                          decode_rows=response["decode_rows"]))
        return response

    initial = checkpoints(store)
    with patch.object(moc_client, "native_control", observe_native):
        run = moc_client.ask_moc(prompt, desktop_clock=CLOCK, admissions_path=store, grounded=True, save=False)
    return dict(prompt=prompt, answer=run["answer"], route=run["route"], reason=run.get("reason"),
                decision=run.get("admission",{}).get("decision"), model_calls=calls, elapsed_ms=run["elapsed_ms"],
                prompt_rows=run["prompt_rows"], decode_rows=run["decode_rows"],
                checkpoints_before=initial, checkpoints_after=checkpoints(store),
                stages=[dict(name=s["name"], status=s["status"]) for s in run["stages"]],
                compound_contract_visits=[v["contract_id"] for v in run.get("context_trace",{}).get("visits",[])],
                compound_node_events=[dict(question=v["question_number"], node_id=n["node_id"], execution=n["execution"])
                                for v in run.get("context_trace",{}).get("visits",[]) for n in v["nodes"]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    first, second = sections(EXAMPLE)
    source = next(r for r in export_records(ROOT / SEED) if r.contract["operation"] == "remaining")
    with TemporaryDirectory(prefix="anpm-mixed-") as temp:
        store = RamAdmissions(Path(temp) / "pathways")
        store.admit(source.contract, source.program, source.provenance, graph=source.graph)
        known = query(first, store)
        partial = query(EXAMPLE, store)
        teach = query(second, store)
        worker = resume(store)
        if worker is not None:
            worker.result(timeout=30)
        combined = query(EXAMPLE, store) if teach["decision"] == "admitted" else None
        report = dict(schema=1, seed_source=str(SEED), seed_contract_id=source.key, clock=CLOCK,
                      known=known, partial=partial, teach_missing_alone=teach, combined=combined)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        assert known["route"] == "moc" and known["answer"].startswith("180 litres")
        assert partial["route"] == "inkling" and len(partial["model_calls"]) == 1
        assert partial["model_calls"][0]["submitted"] == EXAMPLE
        assert not partial["compound_node_events"] and partial["checkpoints_before"] == partial["checkpoints_after"] == [source.key]
        assert teach["decision"] == "admitted" and len(teach["checkpoints_after"]) == 2
        assert combined["route"] == "moc" and not combined["model_calls"]
        assert combined["answer"].splitlines() == ["1. 180 litres", "2. 220 litres"]
        print("Confirmed whole-request fallback with one pathway, and local execution with both.")


if __name__ == "__main__":
    main()
