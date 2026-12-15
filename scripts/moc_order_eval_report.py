"""Publish measured ordering, deferrals, matched ordinary controls and their limits."""
import json
from shlex import quote

from inkling import save_report


def fmt(value):
    if value is None:
        return "—"
    return f"{value/1000:.3f} s" if value>=1000 else f"{value:.3f} ms"


def summary(rows, arm):
    eligible = [r for r in rows if "expected" in r["case"]]
    wanted = [r for r in eligible if r["case"].get("order")]
    guards = [r for r in eligible if not r["case"].get("order")]
    correct = [r for r in wanted if r["arms"][arm]["grade"]=="Correct graph and amount"]
    unsafe = [r for r in eligible if r["arms"][arm]["grade"] in ("Wrong order","Wrong amount","Incorrect acceptance")]
    return {"supported":len(wanted),"correct_paths":len(correct),"wrong_accepts":len(unsafe),
            "missed_supported":sum(r["arms"][arm]["grade"]=="Missed supported order" for r in wanted),
            "guards":len(guards),"guard_deferrals":sum(r["arms"][arm]["grade"]=="Correct deferral" for r in guards),
            "direct_answers_correct":sum(r["arms"]["direct"]["answer_grade"]=="Correct amount" for r in wanted),
            "matched_direct_ms":sum(r["arms"]["direct"]["elapsed_ms"] for r in correct),
            "correct_graph_ms":sum(r["arms"][arm]["elapsed_ms"] for r in correct),
            "matched_direct_positions":sum(r["arms"]["direct"]["positions"] for r in correct),
            "all_positions":sum(r["arms"][arm]["positions"] for r in rows),
            "all_elapsed_ms":sum(r["arms"][arm]["elapsed_ms"] for r in rows)}


def arm_row(data):
    return {k:data[k] for k in ("elapsed_ms","route","positions","grade","reason")}


def publish(folder,run):
    rows = run["cases"]
    panel = run.get("panel","phrases-v1")
    scope = panel == "scope-v2"
    title = "Fresh scope and order" if scope else "Fee and discount order on independent phrasings"
    has_anpm = run["mode"] != "inkling-only"
    groups, metrics, cases, pairs = {}, [], [], []
    if has_anpm:
        groups = {k:summary(rows,k) for k in ("grammar","learned")}
    method = [
        ("Hypothesis","Can ordering supervision from frozen Inkling improve selection between two independently learned Money-to-Money pathways?"),
        ("Panel","The predetermined panel has nine ordered requests including a numeric tie, and five requests requiring the paired executor to abstain. Several prompts reverse order while preserving the same numbers. The evaluator authored the cases independently before seeing training data, router or outputs. Interactive runs display their own prompt without an oracle."),
        ("Arms","The earlier grammar and the new learned router receive the same full prompt, prices and stored arithmetic graphs. Direct Inkling receives that identical user prompt. Both hybrid arms issue a real separate ordinary request on a miss. Arm order rotates by prompt index."),
        ("Scoring","A graph hit must match the reference amount and exact order of visited contracts, including on the zero-fee tie. Score a guard deferral separately from its final fallback reply. An unresolved order can have a unique numeric answer when the fee is zero."),
        ("Timing","One serial wall-time observation per case and arm. Each hybrid timer includes binding, graph execution, node tracing, and its actual fallback call if needed. Direct timing covers the independent native request. RAM guard probes, the results journal, rendering and scoring take place outside the timed region. Prompt caching is disabled."),
        ("Limits","Ordering labels supervise a bounded CPU router. The numerical graphs, scoped input binding and qualification are separate system components. Incidental template or vocabulary overlap and this small constructed panel limit generalization claims. Counts of Inkling positions are a workload proxy. No transformer operation counter is used."),
    ]
    if scope:
        method[1] = ("Panel","Twelve independently authored prompts were sealed before scoring the revised scope checker. Six request a specific order and six require deferral, including unrelated deadlines, an ordinal adjective, and an extra group-total operation.")
    lines=["# "+title,"","## Measured comparison",""]
    if has_anpm and rows and groups["learned"]["supported"]:
        lines += ["| Arm | Correct order and amount | Supported requests deferred | Guard deferrals | Wrong accepts |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for k,arm_name in (("grammar","Earlier grammar"),("learned","Learned order")):
            s=groups[k]
            lines.append(f"| {arm_name} | {s['correct_paths']}/{s['supported']} | {s['missed_supported']} | {s['guard_deferrals']}/{s['guards']} | {s['wrong_accepts']} |")
            for name,value in (("Correct order and amount",f"{s['correct_paths']}/{s['supported']}"),
                               ("Guard deferrals",f"{s['guard_deferrals']}/{s['guards']}"),("Wrong accepts",s["wrong_accepts"]),
                               ("All requests wall time",fmt(s["all_elapsed_ms"])),("All Inkling positions",s["all_positions"])):
                metrics.append({"label":arm_name+" · "+name,"value":str(value),"scope":"All completed sealed cases"})
        s=groups["learned"]
        lines += ["",f"On the {s['correct_paths']} correctly composed prompts, the learned serving path took {fmt(s['correct_graph_ms'])} combined. Ordinary Inkling on those same prompts took {fmt(s['matched_direct_ms'])} over {s['matched_direct_positions']} positions.",
                  "",f"Direct Inkling returned the correct amount on {s['direct_answers_correct']}/{s['supported']} ordered requests.",
                  ""]
    lines += ["| Request | Expected order | Inkling only | Earlier grammar | Learned order | Learned route and grade |",
              "| --- | --- | ---: | ---: | ---: | --- |"]
    for i,row in enumerate(rows):
        case,arms,tr=row["case"],row["arms"],row["trace"]
        old,new,direct=arms.get("grammar"),arms.get("learned"),arms["direct"]
        order = " then ".join(x.replace("_"," ") for x in (case.get("order") or []))
        expected = order or ("Defer" if "expected" in case else "User prompt")
        actual = " then ".join(p["operation"].replace("_"," ") for p in tr["pathways"]) or tr["anpm"]["route"]
        status = new["grade"] if new else "Inkling bypass"
        pathfile="composition-trace.json" if not i else "trace-"+row["id"]+".json"
        lines.append(f"| [{row['id']}]({pathfile}) | {expected} | {fmt(direct['elapsed_ms'])} | {fmt(old['elapsed_ms'] if old else None)} | {fmt(new['elapsed_ms'] if new else None)} | {tr['anpm']['route']} · {status} |")
        details={"case_id":row["id"],"prompt":case["prompt"],"expected_order":expected,"expected_amount":case.get("expected"),"reference_reason":case.get("why"),
                 "inkling_only_answer":direct["answer"],"inkling_only_ms":direct["elapsed_ms"],"inkling_only_answer_grade":direct["answer_grade"],
                 "first_answer":old["answer"] if old else direct["answer"],"second_answer":tr["anpm"]["answer"],
                 "earlier_reason":old["reason"] if old else "", "learned_reason":tr["anpm"]["reason"],
                 "earlier_graph_ms":old["graph_ms"] if old else None,"learned_graph_ms":new["graph_ms"] if new else None,
                 "learned_final_answer_grade":new["answer_grade"] if new else "",
                 "nodes_executed":len(tr["nodes"]),"bridge_count":len(tr["bridges"]),"trace":pathfile}
        cases.append({"name":row["id"],"group":case["group"],"expected":expected,"predicted":actual,
                      "correct":status in ("Correct deferral","Correct graph and amount"),"outcome":status,"details":details})
        if new:
            pairs.append({"id":row["id"],"name":row["id"],"prompt":case["prompt"],
                          "baseline":arm_row(old),"candidate":arm_row(new),"inkling_control_ms":direct["elapsed_ms"],
                          "diagnosis":new["reason"]})
    lines += ["","## Answers after a guard deferral","",
              "A correct abstention describes ANPM's decision. The final answer comes from an independent Inkling call. The rubric checks its amount or the relevant clarification request.",
              "","| Case | Direct reply | Earlier fallback | Learned fallback |","| --- | --- | --- | --- |"]
    for row in rows:
        if "expected" not in row["case"] or row["case"]["expected"] is not None:
            continue
        a=row["arms"]
        values=[]
        for k in ("direct","grammar","learned"):
            v=a.get(k)
            values.append(v["answer_grade"] + " · " + v["answer"].replace("|","/").replace("\n"," ") if v else "—")
        lines.append("| " + " | ".join([row["id"],*values]) + " |")
    ablation = folder/"same-binder-ablation.json"
    if ablation.is_file():
        audit = json.loads(ablation.read_bytes())
        lines += ["","## What did the learned directions contribute?","",
                  "These CPU controls keep the same argument binder and arithmetic pathways. They independently replay the frozen predictor over every input.","",
                  "| Control | Correct order | Missed supported | Correct guard | Wrong accept |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for key,label in (("learned","Recorded order votes"),("no_weights","Remove learned votes"),
                          ("flipped_labels","Invert every learned direction"),("mention_first","Always execute in mention order")):
            c=audit["summary"][key]
            lines.append("| "+label+" | "+" | ".join(str(c.get(k,0)) for k in ("correct_order","missed_supported","correct_guard","wrong_accept"))+" |")
            metrics.append({"label":label,"value":str(c.get("correct_order",0)),
                            "scope":"Correct executed order on the same independently frozen positive cases; CPU-only ablation."})
        lines += ["",f"Compared with training, {audit['exact_duplicate_prompts']} evaluation prompts were exact normalized text duplicates. {audit['same_wording_except_numbers']} shared an identical normalized word sequence after masking numbers. Shared cue words and syntax remain possible.",
                  "","The two supported requests with implicit mathematical scope, ‘the sum of’ and ‘on top of’, were deferred. The fee-before and fee-after minimal pair changed the direction of the same two stored graphs. The unordered nonzero-fee case deferred correctly, but the actual fallback returned a specific amount without resolving the order.",
                  "","[Per-case ablations and training-overlap audit](same-binder-ablation.json)"]
    scope_audit=folder/"scope-before.json"
    if not scope and scope_audit.is_file():
        audits=json.loads(scope_audit.read_bytes())
        negatives=[r for r in audits if r["case"]["expect"] is None]
        unsafe=sum(bool(r["accepted"]) for r in negatives)
        lines += ["","## Additional scope stress test","",
                  f"A separate development audit found {unsafe}/{len(negatives)} incorrect accepts among its out-of-scope or ambiguous requests with this first router. An ordering word in a deadline can appear before an unrelated pair of adjustments. The independent 14-case study and the targeted stress suite have different distributions and are reported separately.",
                  "","[First router stress results](scope-before.json) · [Revised scope guard on the same development examples](scope-after.json)"]
    lines += ["","## Method and reproduction",""]
    for k,v in method:
        lines.append(f"**{k}.** {v}\n")
    if run["mode"] != "study" and rows and rows[0]["id"] == "custom":
        options = "--prompt "+quote(rows[0]["prompt"])
        if not has_anpm:
            options += " --inkling-only"
        if run.get("predictor_release") in ("archived v1","archived v2"):
            options += " --frozen-"+run["predictor_release"].split()[1]
    else:
        options = "--panel "+panel+(" --frozen-v2" if scope else " --frozen-v1")
        if not has_anpm:
            options += " --inkling-only"
    if scope:
        lines += ["The exact serving source recorded at the start of the published scope trial is retained in the training archive. The two releases use the same learned order weights. The scope revision restricts which temporal cues may vote.",
                  "","[Frozen scoped predictor](../2026-12-07-learned-order/predictor-scoped-frozen.py) · [Frozen router weights](../2026-12-07-learned-order/router.json)"]
    lines += ["Run from the WSL checkout with the existing trained store and a new output directory.",
              "","```bash",
              f"bash scripts/dev.sh run python scripts/bench-learned-order.py --output /tmp/anpm-order-new {options}",
              "```","",
              "After an interruption, pass the same arguments and add `--resume`. Completed arm measurements are reused only when identities for code, settings, prompts and model/pathway checkpoints still match.",
              "","[Raw records](run.json) · [Environment and hashes](environment.json) · [Paired assets](assets/)"]
    s=groups.get("learned",{})
    result=f"{s.get('correct_paths',0)} correct compositions, {s.get('guard_deferrals',0)} correct guard deferrals and {s.get('wrong_accepts',0)} wrong accepts." if run["mode"]=="study" else "Inspect the actual serving decision for the selected prompt."
    sources=["README.md","run.json","environment.json","composition-trace.json"]
    sources.extend(name for name in ("panel.sha256","training.json","router.json","same-binder-ablation.json","scope-before.json","scope-after.json","desktop-verification.json","predictor-frozen.py","evaluator-frozen.py") if (folder/name).is_file())
    study={"schema":"anpm.desktop-study.v1","iteration":"learned-order",
           "title":title,"description":method[0][1],
           "overview":{"purpose":method[0][1],"architecture":"A teacher-supervised router selects one of two legal orders for a fixed fee and a percentage reduction. ANPM executes the previously admitted numerical graphs and can defer.",
                       "baseline":"Frozen ordering grammar and real Inkling fallback. A third independent direct Inkling control is timed for every prompt.",
                       "candidate":"Learned ordering and an independent Inkling fallback on deferral.",
                       "method":method[4][1],"result":result,"limits":method[-1][1]},
           "arm_names":["Earlier grammar","Learned ordering"],"method":[{"label":k,"value":v} for k,v in method],
           "metrics":metrics,"pairs":pairs,"cases":cases,"sources":sources}
    save_report(folder/"summary.json",groups)
    save_report(folder/"desktop-study.json",study)
    (folder/"README.md").write_text("\n".join(lines)+"\n")
