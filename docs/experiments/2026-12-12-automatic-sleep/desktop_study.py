"""Build the native experiment and benchmark views from the recorded worker and timing runs."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def build():
    runs = read(HERE / "results.json")
    timing = read(HERE / "overhead.json")
    archived = read(HERE.parent / "2026-12-12-direct-consolidation/decision.json")["measured"]
    previous_delta = archived["leased"]["accounted_resident_bytes"] - archived["growing"]["accounted_resident_bytes"]
    metrics, cases = [], []

    def metric(label, value, scope):
        metrics.append(dict(label=label, value=value, scope=scope))

    def observed(name, group, expected, actual, details):
        cases.append(dict(name=name, group=group, expected=expected, predicted=actual,
                          correct=expected == actual, details=details))

    for key, title in (("public_hit", "Complete ANPM hit"), ("activity_only", "Foreground activity marker"),
                       ("checkpoint_and_notify", "Durable admission")):
        sides = timing["stats"][key]
        for stat, name in (("p50_us", "median"), ("p95_us", "p95")):
            off, on = (sides[mode][stat] for mode in ("off", "on"))
            metric(f"{title} · {name}", f"{off:,.2f} / {on:,.2f} µs",
                   f"Scheduler off / on. Difference {on-off:+,.2f} µs. "
                   f"{sides['off']['n']} off and {sides['on']['n']} on observations.")
    for key, label in (("manual_baseline", "Manual on original store"),
                       ("manual_after_learning", "Manual after Inkling lesson"),
                       ("automatic_batch", "Automatic after two admissions")):
        row = runs[key]["cycle"]
        metric(label, f"{row['elapsed_ms']:,.2f} ms", f"Background cycle over {row['pathways']} pathways "
               f"and {row['candidate_count']} candidate layouts. {row['reason']}")
        observed(label, "Worker decision", "retained", row["status"],
                 {"Reason":row["reason"], "Candidate layouts":row["candidate_count"],
                  "Changes in this cycle":runs[key]["status"]["last_result"]["changes"],
                  "Selected layout":row["selected"], "Teacher positions in cycle":row["teacher_positions"]})
    for key,label,wanted in (("teacher","First request with unfamiliar comparison","inkling"),
                             ("transfer","Changed-input request after teaching","moc")):
        r = runs[key]["row"]
        observed(label,"Teacher and transfer",wanted,r["route"],{"Request":r["prompt"],"Answer":r["answer"],
                 "Independent grade":r["grade"],"Grade passed":r["correct"],"Engine":r["execution_route"],
                 "Wall time (ms)":r["wall_ms"],"Prompt positions":r["prompt_rows"],"Decode positions":r["decode_rows"]})
        metric(label,f"{r['wall_ms']:,.2f} ms",f"{r['execution_route']} · {r['prompt_rows']} prompt + {r['decode_rows']} decode positions. One observation.")
    for label, state, expected in (
            ("Manual request while foreground active",runs["baseline_foreground"],"foreground active"),
            ("One of two required changes",runs["threshold_states"][0],"waiting for changes"),
            ("Two changes during foreground request",runs["threshold_states"][1],"foreground active"),
            ("Idle interval begins",runs["idle"],"waiting for idle")):
        observed(label,"Trigger conditions",expected,state["phase"],{"Pending changes":state["pending"],
                 "Manual request pending":state["manual_pending"],"Completed cycles":state["completed_cycles"]})
    meter_file = HERE / "meter-results.json"
    if meter_file.exists():
        checked = read(meter_file)
        for key,label in (("counted_bypass","Inkling only"),("mixed_first","ANPM + Inkling"),("local_repeat","ANPM only")):
            row = checked[key]
            rate = row["visible"]["rate"]
            value = f"{rate:,.2f} tok/s" if rate is not None else "Unavailable"
            native = (f"Inkling decode {row['decode_tok_s']:.2f} tok/s." if row["decode_tok_s"] is not None
                      else "Zero foreground Inkling positions." if row["prompt_rows"] == row["decode_rows"] == 0
                      else "Native timing unavailable.")
            metric(label + " · visible answer rate", value, f"{row['visible']['tokens']} output tokens divided by "
                   f"{row['elapsed_ms']:,.3f} ms full request time. {native} One measured request.")
    automatic = runs["automatic_batch"]["cycle"]
    result = (f"The changed-input request used zero Inkling positions. The automatic cycle examined "
              f"{automatic['candidate_count']} layouts across {automatic['pathways']} pathways and "
              f"{automatic['status']} the serving arrangement in {automatic['elapsed_ms']:.2f} ms.")
    ages = f"Iteration 17 measured a {previous_delta:,}-byte increase for the alternative serving runtime. This experiment measures scheduling and admission costs."
    methods = (
        ("Starting state", "Use separate private copies of the same 15-pathway snapshot. Preserve the personal store."),
        ("Manual trigger", "Queue sleep with a foreground request held open. Release the request and read the worker’s durable cycle receipt."),
        ("Acquire and transfer", "Send an unfamiliar oven comparison to Inkling. Exercise the learned wording with changed inputs, then rescan the changed source."),
        ("Automatic trigger", "Readmit two archived pathways through the durable admission API. Require two changes and 1.5 idle seconds. Observe the queue before and after releasing the foreground request."),
        ("Request timing", f"Pin the process to CPU {timing['cpu']}. Use seed {timing['seed']} to alternate comparison order. Time complete local requests and isolate the activity marker in a separate diagnostic."),
        ("Admission timing", "Use six fresh stores per arm to measure the durable checkpoint and additional notification cost. Manual scheduling prevents a background run from overlapping this benchmark."),
        ("Timing scope", f"The timing harness recorded {timing['teacher_positions']} teacher positions and {timing['sleep_cycles']} sleep cycles. Worker times come from separately recorded foreground/idle tests."),
        ("Historical comparison", ages))
    return dict(schema="anpm.desktop-study.v1", iteration="automatic-sleep",
                title="When does ANPM sleep, and what does it cost?",
                description="Foreground request overhead and background consolidation after new learning.",
                arm_names=["Scheduler off","Scheduler on"],
                overview=dict(purpose="Does validated learning schedule sleep at the right time, and how much does tracking it add to foreground work?",
                              architecture="Iteration 18 connects admitted changes in the growing store to a durable queue. An idle worker evaluates alternative layouts and records the decision.",
                              baseline="Serve the same local requests and durably checkpoint admissions with sleep scheduling disabled.",
                              candidate="Track foreground activity and validated changes. In a separate test, run a manual cycle and an automatic cycle after an idle threshold.",
                              method=methods[4][1],result=result,
                              limits=f"One host and one frozen seed store. Request and worker timing samples have different scopes. {ages}"),
                metrics=metrics,cases=cases,method=[dict(label=k,value=v) for k,v in methods],
                sources=[name for name in ("README.md","results.json","overhead.json","meter-results.json","meter-live.json","viewer-meter.md",
                         "study.py","overhead.py","meter-study.py","desktop_study.py","desktop-check.log") if (HERE / name).is_file()])


if __name__ == "__main__":
    (HERE / "desktop-study.json").write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n")
