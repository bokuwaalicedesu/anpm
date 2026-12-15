"""Present the separately frozen language revision in the shared-context desktop iteration."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path

from inkling import save_report


REPORT = run_path(str(Path(__file__).with_name("report-context-composition.py")))
AUDIT = run_path(str(Path(__file__).with_name("verify-offer-scope-study.py")))
read, metric, path_text = REPORT["read"], REPORT["metric"], REPORT["retail_path"]
ROOT = REPORT["ROOT"]
FOLDER = REPORT["STUDY"] / "phrasing"
LABEL = {"new":"New eligible–guard pairs", "replication":"Independent replication", "first":"Development · first retail panel",
         "deployment":"Previously sealed transfer guards", "prior_scope":"Earlier scope study",
         "prior_public":"Earlier public-binding study", "prior_guards":"Earlier deployment checks"}
ARMS = {"scope":"Original context parser", "phrasing":"Revised context parser"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def append_retry(retry, folder, controls, cases, pairs, metrics):
    original = controls[retry["id"]]
    review_file = folder / "fallback-answer-review.json"
    reviews = read(review_file)["rows"] if review_file.is_file() else []
    reviewed = {(r["protocol"],r["arm"]):r for r in reviews}
    if retry["original_control_sha256"] != digest(folder / "controls.json") or original != retry["original"]:
        raise ValueError("Retry belongs to different original calls")
    for trial in retry["pairs"]:
        protocol, budget = trial["protocol"], trial["max_tokens"]
        label = f"{retry['id']} · {protocol.replace('-', ' ')} · {budget:,} output tokens"
        key = retry["id"] + "-" + protocol
        item = dict(id=key, prompt=trial["prompt"])
        for arm in ("control","hybrid"):
            r = trial[arm]
            item[arm] = dict(**r, positions=r["prompt_rows"] + r["decode_rows"])
            if r["cache_n"] or item[arm]["positions"] <= 0:
                raise ValueError("Missing cache-disabled native retry")
        if trial["hybrid"]["calls"]:
            raise ValueError("A deferred coupon request entered the graph")
        case = dict(id=key, prompt=trial["prompt"], served=False,
                    grade={"outcome":"correct_deferral"}, reason=trial["hybrid"]["scope_reason"])
        paired = REPORT["PRIOR_REPORT"]["timing_arms"](case, item, max_tokens=budget)
        paired["name"] = label
        for k,a in (("control","baseline"),("hybrid","candidate")):
            paired[a]["reason"] += f" Output budget {budget:,}. Native stop reason {trial[k]['finish_reason']}."
            check = reviewed.get((protocol,k))
            if check:
                if (check["request_id"] != trial[k]["request_id"] or
                        check["sha256"] != sha256(trial[k]["answer"].encode()).hexdigest()):
                    raise ValueError("Answer differs from the one inspected by the reviewer")
                paired[a]["grade"] = check["label"]
                paired[a]["reason"] += " "+check["reason"]
                if k == "hybrid":
                    paired[a]["grade"] += " · correct deferral"
        pairs.append(paired)
        changed = trial["prompt"] != original["prompt"]
        details = dict(prompt=trial["prompt"], original_prompt=original["prompt"], output_budget=budget,
                       changed_wording="Yes" if changed else "No", first_answer=trial["control"]["answer"],
                       second_answer=trial["hybrid"]["answer"], fallback_stop_reason=trial["hybrid"]["finish_reason"],
                       direct_stop_reason=trial["control"]["finish_reason"], reason=trial["hybrid"]["scope_reason"],
                       control_answer_assessment=paired["baseline"]["grade"], fallback_answer_assessment=paired["candidate"]["grade"])
        cases.append(dict(name=key, group="Fallback retries · budget study", expected="Defer the graph. The teacher must preserve uncertainty about the buyer’s coupon.",
                          predicted="Inkling fallback", outcome=paired["candidate"]["grade"],
                          correct=(reviewed.get((protocol,"hybrid")) or {}).get("correct"), details=details))
        metrics.append(metric(label+" · visible answers",
                       f"{sum(bool((trial[k]['answer'] or '').strip()) for k in ('control','hybrid'))} / 2",
                       "Prompt wording changed in this pair." if changed else "Same question as the original 1,024-token pair."))
    costs = retry["totals_including_original"]
    metrics.append(metric("J06 · original and retry costs", f"{costs['evaluated_positions']:,} Inkling positions",
                   f"{costs['native_requests']} calls and {costs['elapsed_request_ms']/1000:.2f} seconds across both arms and all budgets."))


def build(folder):
    report = read(folder / "evaluation.json")
    seal = read(folder / "seal.json")
    if digest(folder / "seal.json") != report["seal_sha256"] or any(
            digest(ROOT / relative) != reference for relative,reference in seal["files"].items()):
        raise ValueError("Language revision differs from the measured freeze")
    control = read(folder / "controls.json")
    if control["evaluation_sha256"] != digest(folder / "evaluation.json"):
        raise ValueError("Native timing data belong to another revision")
    controls = {r["id"]:r for r in control["rows"]}
    panel = ROOT / "benchmarks/context-roots/retail-holdout-v2.json"
    independent = read(panel)["cases"]
    if digest(panel) != "37e69187734f0703b91df8c618b6ae7ee9dcc8f28d5ec7ccc9318b5acc69a771":
        raise ValueError("Independent follow-up panel changed")
    if ({r["id"] for r in independent} != {r["id"] for r in report["panels"]["new"]["arms"]["scope"]["rows"]}):
        raise ValueError("Missing follow-up case")
    by_id = {r["id"]:r for r in independent}
    metrics, cases, pairs = [], [], []
    for pair in controls.values():
        if "desktop_repeats" in pair:
            metrics.append(metric("Warm full desktop request · "+pair["id"],
                           f"{pair['desktop_median_ms']:.3f} ms median",
                           f"{pair['desktop_repeats']} persistent ANPM requests. Full wall time p95 was {pair['desktop_p95_ms']:.3f} ms."))
    seen_ids = set()
    node_count = checked = 0
    for key,title in LABEL.items():
        arms = report["panels"][key]["arms"]
        if len({tuple(r["id"] for r in arms[m]["rows"]) for m in ARMS}) != 1:
            raise ValueError("Comparison arm case order or IDs differ")
        for method, arm_name in ARMS.items():
            summary = arms[method]["summary"]
            metrics.extend([metric(title+" · "+arm_name+" · eligible answered",
                                  f"{summary['correct_serves']} / {summary['eligible']}", "All operands, result type, unit and displayed value must agree."),
                            metric(title+" · "+arm_name+" · wrong accepts", summary["wrong_acceptances"],
                                   f"{summary['eligible']} eligible cases and {summary['guards']} guards. Includes any wrongly answered eligible case.")])
            outcomes = Counter()
            eligible = guards = 0
            for row in arms[method]["rows"]:
                source = by_id[row["id"]] if key == "new" else row
                if row["expected"] != source["expected"]:
                    raise ValueError("Evaluation changed the ground truth")
                outcome = AUDIT["score"](source, row)
                outcomes[outcome] += 1
                eligible += row["expected"] is not None
                guards += row["expected"] is None
                node_count += len(row["node_trace"])
                checked += 1
            if (eligible != summary["eligible"] or guards != summary["guards"]
                    or outcomes["correct_serve"] != summary["correct_serves"]
                    or outcomes["wrong_accept"] != summary["wrong_acceptances"]
                    or outcomes["missed_supported"] != summary["missed_supported"]
                    or outcomes["correct_deferral"] != summary["correct_deferrals"]):
                raise ValueError("Independent arithmetic or route counts differ")
        prior = {r["id"]:r for r in arms["scope"]["rows"]}
        for row in arms["phrasing"]["rows"]:
            ident = row["id"]
            if ident in seen_ids:
                raise ValueError("Unexpected duplicate case across panels")
            seen_ids.add(ident)
            before = prior[ident]
            judgement = row["grade"]["outcome"]
            expect = row["expected"]
            details = dict(prompt=row["prompt"], before=REPORT["OUTCOMES"][before["grade"]["outcome"]],
                           earlier_reason=before["reason"], after=REPORT["OUTCOMES"][judgement],
                           revised_reason=row["reason"], executed_path=path_text(row))
            if row["answer"]:
                details["graph_answer"] = row["answer"]
            if item := controls.get(ident):
                paired = REPORT["PRIOR_REPORT"]["timing_arms"](row, item, max_tokens=1024)
                if ident == "J06":
                    paired["name"] = "J06 · Original · 1,024 output tokens"
                    metrics.append(metric("J06 · original visible answers",
                        f"{sum(bool((item[k]['answer'] or '').strip()) for k in ('control','hybrid'))} / 2",
                        "Direct Inkling and the actual Inkling fallback each used a 1,024-output-token budget. The graph correctly declined."))
                pairs.append(paired)
                details.update(first_answer=item["control"]["answer"],second_answer=item["hybrid"]["answer"])
            cases.append(dict(name=ident, group=title, expected=(f"{expect['amount']} {expect['unit']}" if expect else "Defer"),
                          predicted="Graph answer" if row["served"] else "Defer to Inkling", outcome=REPORT["OUTCOMES"][judgement],
                          correct=judgement in {"correct_deferral","correct_serve"},details=details))
    retry_file = folder / "fallback-retry.json"
    if retry_file.is_file():
        append_retry(read(retry_file), folder, controls, cases, pairs, metrics)
    if set(controls) - seen_ids:
        raise ValueError("Native timing includes unknown prompt")
    save_report(folder / "independent-audit.json", dict(evaluation_sha256=digest(folder/"evaluation.json"),
        checked_decisions=checked, checked_numerical_nodes=node_count, independent_new_panel_sha256=digest(panel),
        method="Recompute all numerical nodes and rendered outputs with rational arithmetic. Recount every decision and aggregate, "
               "and cross-check the 18 follow-up prompts and references against the blind evaluator's fixture."))
    def results(name):
        before, after = (report["panels"][name]["arms"][k]["summary"] for k in ARMS)
        return f"{before['correct_serves']} to {after['correct_serves']} of {after['eligible']}"
    overview = dict(
        purpose="Do more ways of expressing the same price or voucher fact reach the correct existing pathway?",
        architecture="The revised parser rewrites recognized whole clauses into the forms the original retail parent already understands. "
                     "It reuses the same binary scope evidence, typed dendrite and numerical percentage graph.",
        baseline="The original parent context and child execution with the first parser.",
        candidate="The same parent and evidence with reviewed English clause forms. Every checked discount still requires an item match and established eligibility.",
        method="Five misses on the first sealed panel informed this revision. Their complete panel is now labelled development. "
               "The primary follow-up has nine new eligible–guard pairs. A further replication uses five eligible and five guard cases.",
        result=f"Eligible graph answers went from {results('new')} on the new panel and from {results('replication')} on the replication. "
               f"The development panel moved from {results('first')}.",
        limits="This syntax revision used zero additional teacher positions. The original 10,152-position teaching run and earlier graph learning remain prerequisites. "
               "These small panels describe selective English retail routing. A declined request only has a measured end-to-end latency when a real model call was timed.")
    publication = read(folder / "publication.json")
    if publication["evaluation_sha256"] != digest(folder / "evaluation.json"):
        raise ValueError("Publication belongs to another evaluation")
    metrics.insert(0,metric("Additional teacher work",f"{seal['new_teacher_positions']} positions",
                            f"Both parser versions use the same {publication['checkpoint_bytes']:,}-byte scope checkpoint."))
    metrics.insert(1,metric("Deployment", "Active" if publication["active"] else "Archived",
                            "Publication checks cover wrong graph answers, positive coverage and additional unseen answers."))
    return dict(schema="anpm.desktop-study.v1",title="Which new checkout phrasings reach the same dendrite?",
                iteration="context-roots",description=overview["purpose"],overview=overview,
                arm_names=["Inkling control", "Revised parser with ANPM"], cases=cases, metrics=metrics, pairs=pairs,
                method=[dict(label=k.capitalize(),value=v) for k,v in overview.items()],
                sources=[f for f in ("README.md","seal.json","evaluation.json","controls.json","fallback-retry.json","fallback-answer-review.json","publication.json","independent-audit.json") if (folder/f).is_file()])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder",nargs="?",type=Path,default=FOLDER)
    folder = parser.parse_args().folder
    save_report(folder / "desktop-study.json", build(folder))
