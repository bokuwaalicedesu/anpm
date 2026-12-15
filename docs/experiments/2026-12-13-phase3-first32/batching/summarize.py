"""Compare completed scheduling arms under the frozen decision rule."""
import json
from pathlib import Path
from statistics import median
from collections import Counter
from inkling import save_report

HERE = Path(__file__).resolve().parent


def compare(acquisition, arms):
    def learning_signature(arm):
        state = arm["after"]
        fields = ("graph_digest","auxiliary_binary_digest","bank_semantics","rule_count","conflicts")
        outcomes = sorted((w["ordinal"],w["kind"],w["decision"],w["domain"] or "") for w in arm["work"])
        return [state[f] for f in fields], outcomes

    same_learning = all(learning_signature(a) == learning_signature(arms[0]) for a in arms)
    same_work = all(a["review_teacher_positions"] == arms[0]["review_teacher_positions"] and
        a["completed_reviews"] == arms[0]["completed_reviews"] and a["pending"] == 0 for a in arms)
    stats = []
    for size in (1,4,8):
        matching = sorted([a for a in arms if a["size"] == size], key=lambda a:a["block"])
        if len(matching)!=2 or [a["block"] for a in matching] != [1,2]:
            raise ValueError("The matching design requires two completed blocks")
        times = [a["review_wall_ms"] for a in matching]
        waits = [a["estimated_median_ms_from_answer_to_review"] for a in matching]
        stats.append({"size":size,"review_ms_by_block":times,"median_review_ms":median(times),
            "median_claim_to_review_ms_estimate":median(waits) if all(w is not None for w in waits) else None,
            "estimated_sequential_ms":median(times)+acquisition["foreground_sum_ms"],
            "worker_ms_by_block":[a["worker_ms"] for a in matching],
            "teaching_positions_by_block":[a["review_teacher_positions"] for a in matching],
            "completed_reviews_by_block":[a["completed_reviews"] for a in matching],
            "growing_graphs_by_block":[a["after"]["graphs"]-a["before"]["graphs"] for a in matching],
            "router_rules_by_block":[a["after"]["rule_count"]-a["before"]["rule_count"] for a in matching],
            "decisions_by_block":[a["decisions"] for a in matching]})
    ranking=sorted(stats,key=lambda a:a["median_review_ms"])
    fastest, runner = ranking[:2]
    gain = 1-fastest["median_review_ms"]/runner["median_review_ms"]
    beats_each_block = all(all(f < c for f,c in zip(fastest["review_ms_by_block"],a["review_ms_by_block"]))
                           for a in ranking[1:])
    winner = fastest["size"] if same_learning and same_work and gain>=.05 and beats_each_block else None
    actual = next(a for a in arms if a["personal"])
    return {"schema":"anpm.phase3.teaching-window.v1","prompt_range":[33,40],"prompt_count":8,
            "source_sha256":acquisition["batch_sha256"], "study_title":"How often should ANPM stop for teaching?",
            "arm_order":[a["size"] for a in arms],"same_decisions_and_state":same_learning,"same_work":same_work,
            "observed_fastest_size":fastest["size"],"observed_lead_percent":100*gain,"qualified_winner":winner,
            "consistent_fastest_in_both_blocks":beats_each_block,"windows":stats,
            "growing_store":{"foreground_input_ms":acquisition["foreground_sum_ms"],
                  "acquisition_wall_ms":acquisition["observed_wall_ms"],
                  "review_wall_ms":actual["review_wall_ms"],"observed_end_to_end_ms":actual["observed_end_to_end_ms"],
                  "before":acquisition["before"],"after":actual["after"],"receipts":actual["completed_reviews"],
                  "decisions":actual["decisions"],"foreground_routes":dict(Counter(a["route"] for a in acquisition["rows"])),
                  "foreground_teaching_positions":sum((c["prompt_rows"] or 0)+(c["decode_rows"] or 0)
                       for a in acquisition["rows"] for c in a["teacher_calls"]),
                  "review_teaching_positions":actual["review_teacher_positions"],"pending_receipts":actual["pending"],
                  "runtime_memory_observation":actual["ram"]},
            "input_cases":[{k:r[k] for k in ("ordinal","source","title","route","finish","ms","feedback")}
                           for r in acquisition["rows"]],
            "evidence":["protocol.md","acquisition.json",*[f"arms/{a['arm']}.json" for a in arms]],
            "availability_metric":"Estimated interval from the end of each foreground answer to completion of its reviews. Includes measured native time acquiring remaining prompts in its group. The personal arm also records the actual interval for each prompt.",
            "limits":"Two blocks, eight fixed source prompts, and one model slot. Fixed foreground evidence isolates the live reviews. Eligibility to select a worker-throughput winner requires identical stored content, decisions and native work. A batch with zero admitted pathways cannot identify an optimum for pathways learned per hour."}


if __name__=="__main__":
    acquisition=json.loads((HERE/"acquisition.json").read_bytes())
    arms=[json.loads((HERE/"arms"/f"{i}.json").read_bytes()) for i in range(1,7)]
    result=compare(acquisition,arms)
    transfer={}
    for phase in ("before","after"):
        test=json.loads((HERE/f"transfer-{phase}.json").read_bytes())
        transfer[phase]={"fresh_routes": dict(Counter(r["route"] for r in test["rows"] if not r["control"])),
                         "control_routes":dict(Counter(r["route"] for r in test["rows"] if r["control"])),
                         "network_attempts":len(test["attempted_connections"]),"frozen_sha256":test["frozen_sha256"]}
    result["disconnected_transfer"]=transfer
    result["evidence"]+=["amendment.md","transfer-frozen.json","transfer-before.json","transfer-after.json","ram.json"]
    save_report(HERE/"summary.json",result)
    print("Window | review seconds by block | median seconds | estimated median seconds until review")
    for row in result["windows"]:
        print(row["size"],*[round(t/1000,3) for t in row["review_ms_by_block"]],round(row["median_review_ms"]/1000,3),
              round(row["median_claim_to_review_ms_estimate"]/1000,3) if row["median_claim_to_review_ms_estimate"] is not None else None)
    print("Winner:",result["qualified_winner"],"same work:",result["same_work"],"same learning:",result["same_decisions_and_state"])
