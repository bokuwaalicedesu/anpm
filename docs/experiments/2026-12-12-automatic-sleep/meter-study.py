"""Measure the visible-output rate and native decode rate independently on three actual routes."""
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter_ns

from study import HERE, ROOT
from desktop_throughput import foreground_calls, throughput
from moc_client import ask_moc, clock_value, native_control
from moc_dendrite_handoff import resume as finish_dendrites
from moc_auto_sleep import settle_notifications
from moc_memory import export_records
from moc_output_tokens import answer_equivalent
from moc_ram import RamAdmissions
from moc_ram_guard import guarded_training

panel = json.loads((HERE.parent/"2026-12-12-subtask-learning/panel.json").read_bytes())
prompt, clock = panel["mixed"], panel["clock"]

def record(run):
    calls = foreground_calls(run)
    visible = answer_equivalent(run["answer"], run["elapsed_ms"])
    assert visible["rate"] is not None and visible["tokens"] > 0
    return dict(prompt=prompt, answer=run["answer"], route=run["route"], elapsed_ms=run["elapsed_ms"],
                visible=visible, engine_calls=run.get("foreground_teacher_calls"), engine_timings=calls,
                prefill_tok_s=throughput(calls,"prompt"), decode_tok_s=throughput(calls,"predicted"),
                prompt_rows=run["prompt_rows"], decode_rows=run["decode_rows"])

def main():
    os.environ.update(ANPM_AUTO_SLEEP="on", ANPM_SLEEP_GENERATIONS="auto")
    original = HERE.parent / "2026-12-07-ram-pathways/learned-graph.json"
    src = next(r for r in export_records(original) if r.contract["operation"] == "remaining")
    with tempfile.TemporaryDirectory(prefix="anpm-meter-") as temp, guarded_training() as guard:
        store = RamAdmissions(Path(temp)/"pathways")
        store.admit(src.contract,src.program,src.provenance,graph=src.graph)
        def bypass():
            start = perf_counter_ns()
            run = native_control(prompt, clock_value(clock), general_text=True, max_tokens=2048)
            run["elapsed_ms"] = (perf_counter_ns()-start)/1e6
            return run
        guard.check()
        warmup = bypass()
        direct = record(bypass())
        def run():
            guard.check()
            return ask_moc(prompt,desktop_clock=clock,admissions_path=store,grounded=True,save=False)
        mixed = record(run())
        local = record(run())
        assert len(mixed["engine_calls"]) == 1 and mixed["decode_tok_s"] > 0 and mixed["route"] == "hybrid", mixed
        assert local["engine_calls"] == [] and local["decode_tok_s"] is None and local["route"] == "moc"
        pending = finish_dendrites(store)
        if pending:
            assert pending.result(timeout=60), "Dendrite discovery did not finish"
        settle_notifications(store.path, timeout=10)
        for row in (direct, mixed, local):
            assert "180" in row["answer"] and "220" in row["answer"]
        out = dict(prompt=prompt, bypass_warmup_ms=warmup["elapsed_ms"], counted_bypass=direct,
                   mixed_first=mixed,local_repeat=local,clock=clock,
                   answer_timing="Visible text counted after request completion with Inkling GGUF; no BOS/EOS or chat template")
        (HERE/"meter-results.json").write_text(json.dumps(out, indent=2)+"\n")
        for row in (direct,mixed,local):
            print(row["route"], row["elapsed_ms"], row["visible"], row["decode_tok_s"], flush=True)

if __name__=="__main__":
    main()
