"""Publish the measured numerical and evidence-based discovery study in the WSL desktop."""
from argparse import ArgumentParser
import json
from pathlib import Path

from inkling import save_report


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-07-dendrite-discovery"
TITLES = {"producer_first":"Calculate the shared amount before its consumers",
          "producer_last":"Calculate the same amount after the consumers",
          "changed_base":"Change the starting amount", "changed_rate":"Change the percentage",
          "changed_unit":"Change litres to dollars", "coincident_amount":"Change both inputs but keep their product"}
ARMS = {"independent":"Execute each equation independently", "connected":"Allow validated dendrites"}


def read(path):
    return json.loads(path.read_bytes())


def metric(label,value,scope):
    return dict(label=label,value=str(value),scope=scope)


def case(name,group,expected,observed,correct,details):
    return dict(name=name,group=group,expected=expected,predicted=observed,correct=correct,details=details)


def performance(folder,tag, cases,metrics,pairs):
    trial=read(folder/"execution-order.json")
    for scene in trial["scenarios"]:
        a,b=scene["arms"]["independent"],scene["arms"]["connected"]
        title=TITLES[scene["scenario"]]
        scenario=tag+" · "+scene["scenario"]
        reason=(f"{b['reused_values']} previously computed values crossed a validated connection. "
                f"Executed {b['arithmetic_operations']} arithmetic operations; the independent path executed {a['arithmetic_operations']}.")
        details=dict(case_id=scenario,prompt=title,measurement_scope=trial["method"],
                     first_answer=print_calls(a),second_answer=print_calls(b))
        cases.append(case(scenario,tag+" · execution order","Identical numerical answers in both arms.",
                          reason,all(x["result"]==y["result"] for x,y in zip(a["calls"],b["calls"],strict=True)),details))
        def arm(r):
            return dict(route_kind="anpm_only",elapsed_ms=r["wall_median_us"]/1000, positions=0,
                        grade=f"{r['arithmetic_operations']} arithmetic nodes",reason=f"{r['reused_values']} values reused.",
                        timing_scope=f"Median of {trial['trials_per_arm']} full CPU compound requests including creation; zero teacher calls.")
        pairs.append(dict(id=scenario,name=tag+" · "+title,prompt=title,baseline=arm(a),candidate=arm(b)))
        metrics.append(metric(tag+" · "+title,f"{a['wall_median_us']:.1f} to {b['wall_median_us']:.1f} μs",
                              reason+" Wall median across complete requests."))
    return trial["scenarios"][0]["arms"]


def print_calls(arm):
    lines=[]
    for r in arm["calls"]:
        lines.append(f"{r['operation'].replace('_',' ')} · {r['base']} {r['unit']} at {r['rate']}% = {r['result']}.")
        for reuse in r["reused"]:
            lines.append(f"  Used {reuse['value']} from {reuse['parent'][:8]}/{reuse['source_node']} at {reuse['target'][:8]}/{reuse['target_node']}.")
    return "\n".join(lines)


def decisions(folder,tag,cases,metrics):
    evaluation=read(folder/"evaluation.json")
    total=len(evaluation["rows"])
    good=sum(r["correct"] for r in evaluation["rows"])
    metrics.append(metric(tag+" · maximal-site decisions",f"{good} / {total}","Six eligible site pairs and seven negative controls."))
    for row in evaluation["rows"]:
        links=row["registered"]
        observed="\n".join(f"{e['source_id'][:8]}/{e['source_node']} to {e['target_id'][:8]}/{e['target_node']} · {e['input_type']} gives {e['output_type']}" for e in links)
        sites=row["expected_sites"]
        expected="No numerical connection." if not sites else f"Reuse the {sites[0]['meaning'].replace('_',' ')} site."
        cases.append(case(tag+" · "+row["id"],tag+" · sealed pair decisions",expected,observed or "No connection recorded.",row["correct"],
                          dict(prompt=row["title"],evidence=row["reason"],repeated_discovery_idempotent=row["restart_idempotent"],
                               positive_checks=row["independent_proofs"],declines=row["rejected"])))
    for row in evaluation["groups"]:
        cases.append(case(tag+" · "+row["id"],tag+" · batch overlap","Only maximal nonredundant connections.",
                          f"{len(row['registered'])} active dendrites.",row["correct"],
                          dict(prompt="Overlapping expressions across three or four records.",connections=row["registered"])))
    runtime=evaluation["runtime"]
    total_before=sum(r["baseline_arithmetic_nodes"] for r in runtime["rows"])
    total_after=sum(r["executed_arithmetic_nodes"] for r in runtime["rows"])
    metrics.append(metric(tag+" · original six calculations",f"{total_before} to {total_after} arithmetic nodes",
                          "The first observed request scheduled the donor after both matching consumers. All six results were checked."))


def growth(folder,tag,cases,metrics):
    file=folder/("incremental-pilot.json" if tag=="Initial" else "incremental.json")
    if not file.is_file():
        return
    groups=read(file)
    groups=groups.get("groups",groups)
    for group,rows in groups.items():
        passed=sum(r["correct"] for r in rows)
        metrics.append(metric(tag+" · "+group+" incremental insertion",f"{passed} / {len(rows)}",
                              "All admission orders compared to the batch active topology after recovery."))
        for i,r in enumerate(rows):
            cases.append(case(f"{tag} · {group} order {i+1}",tag+" · incremental learning",
                             "Converge to the same maximal graph as admitting the full set.",
                             f"{r['links']} active dendrites.",r["correct"],dict(prompt=" → ".join(s.replace('_',' ') for s in r["order"]))))


def build(study):
    metrics,cases,pairs=[],[],[]
    decisions(study,"Initial",cases,metrics)
    growth(study,"Initial",cases,metrics)
    initial=performance(study,"Initial",cases,metrics,pairs)
    current=initial
    if (study/"optimized/execution-order.json").is_file():
        decisions(study/"optimized","Optimized",cases,metrics)
        growth(study/"optimized","Optimized",cases,metrics)
        current=performance(study/"optimized","Optimized",cases,metrics,pairs)
    g=read(study/"grounded/study.json")
    cost=sum(r["prompt_rows"]+r["decode_rows"] for r in g["teacher"])
    metrics.append(metric("Grounded lessons · Inkling positions",cost,f"{len(g['teacher'])} ordinary teaching calls. Transfer cases had already been assessed in the earlier oven study."))
    for r in g["events"]:
        output=f"{len(r['registered'])} newly registered, {len(r['existing'])} already known."
        cases.append(case(r["event"],"Learning the image-to-temperature connection","Inspect the qualified observations before following the link.",
                          output,None,dict(prompt=r["event"],candidates=r["candidates"],new_dendrites=r["registered"],declines=r["rejected"],cpu_ms=r["elapsed_ms"])))
    for r in g["transfer"]:
        hit=r["actual"] is not None
        observed=f"{r['actual']} °{r['target']}" if hit else "Handoff to ordinary inference"
        expected=f"{r['expected']} °{r['target']}" if r["expected"] is not None else "Withhold the conversion"
        cases.append(case(r["file"],"Previously used oven images",expected,observed,r["passed"],
                          dict(prompt=r["file"],reason=r["reason"],child_input=r["trace"].get("bindings",{}),
                               nodes_and_results=r["trace"].get("nodes",[]))))
    metrics.append(metric("Grounded transfer checks",f"{sum(r['passed'] for r in g['transfer'])} / {len(g['transfer'])}",
                          "Two labelled settings plus a missing-unit guard from previous studies."))
    training=read(study/"training.json")
    native=read(study/"numeric-teacher.json")
    lesson=training["lesson"]
    if (lesson["teacher_id"]!=native["id"] or native["answer"]!=lesson["answer"] or
            lesson["positions"]!=native["prompt_rows"]+native["decode_rows"] or native["finish_reason"]!="eos"):
        raise ValueError("Native and lesson evidence disagree")
    before,after=training["before"],training["after"]
    links=training["discovery"]["numerical"]["registered"]
    cases.insert(0,case("Inkling lesson · "+lesson["example"]["id"],"Persistent training",
        "Admit the observed quantity lost and scan the growing graph for shared expressions.",
        f"{lesson['answer'].splitlines()[0]} · {len(links)} newly discovered numerical dendrite.",
        lesson["status"]=="admitted" and bool(links),dict(prompt=lesson["example"]["prompt"],answer=lesson["answer"],
            run_id=lesson["teacher_id"],teacher_positions=lesson["positions"],new_connections=links,
            background_worker_ms=lesson["training_ms"],enqueue_ms=lesson["enqueue_ms"],
            recovery_teacher_calls=training["recovery"]["additional_teacher_calls"])))
    metrics[0:0]=[
        metric("New numerical teaching work",f"{lesson['positions']} Inkling positions",
               f"The teacher took {lesson['teacher_wall_ms']:.2f} ms. Background compilation and discovery took {lesson['training_ms']:.2f} ms."),
        metric("Persistent numerical and grounded graph RAM",
               f"{before['memory']['resident_bytes']:,} to {after['memory']['resident_bytes']:,} bytes",
               "Retained pathway records when measured before and after the numerical lesson. Stored links are counted separately."),
        metric("Graph checkpoints", f"{before['memory']['checkpoint_bytes']:,} to {after['memory']['checkpoint_bytes']:,} bytes",
               f"{after['memory']['checkpoint_records']} graph records and {after['memory']['pending_records']} pending writes after admission."),
        metric("All active persisted dendrites",f"{len(before['links'])} to {len(after['links'])}",
               "Inventory from the same persistent personal store. One new numerical connection followed the lesson."),
        metric("Recovery · additional teacher calls",training["recovery"]["additional_teacher_calls"],
               "Rerunning the job reused its saved observation and graph.")]
    a,b=current["independent"],current["connected"]
    outcome=(f"Producer-first execution used {b['arithmetic_operations']} of {a['arithmetic_operations']} arithmetic operations. "
             f"The current complete request took {a['wall_median_us']:.1f} μs independently and {b['wall_median_us']:.1f} μs with dendrites. " +
             ("The connected request took longer." if b["wall_median_us"]>a["wall_median_us"] else "The connected request finished sooner."))
    overview=dict(
        purpose="Can training find the same useful calculation inside independently admitted pathways and execute it only once?",
        architecture="An index compares ordered expressions with bound input roles. Identical sites can share a validated result when the caller's input values and units match. "
                     "The oven study instead tests whether changed teacher observations qualify a connection from image evidence to a temperature pathway.",
        baseline="Run each admitted numerical graph independently. Both arms have the same teacher-derived equations.",
        candidate="Allow a consumer to use a value a donor has already computed in the same compound request. "
                  "Re-run acquisition in every insertion order to check for obsolete or redundant links.",
        method="Score six eligible and seven ineligible numerical pairs, two multigraph cases, and all 30 insertion orders. "
               "The paired timing rows compare the same two execution strategies over 101 samples per arm. They contain zero Inkling calls.",
        result=outcome,
        limits="These are small exact arithmetic graphs. Finding a common expression adds discovery and runtime work. Four new grounded lessons and the earlier numerical teachers are reported separately. Arithmetic node counts do not measure transformer computation.")
    files=["README.md","independent-findings.md","independent-protocol.md","oracle.json","evaluation.json","execution-order.json","incremental-pilot.json",
           "training.json","numeric-teacher.json","grounded/study.json","grounded/personal.json","grounded/discovery-tests.log","optimized/evaluation.json","optimized/incremental.json","optimized/execution-order.json"]
    return dict(schema="anpm.desktop-study.v1",title="Can training discover a reusable dendrite?",iteration="dendrite-discovery",
        description=overview["purpose"],overview=overview,arm_names=list(ARMS.values()),metrics=metrics,cases=cases,pairs=pairs,
        method=[dict(label=k.capitalize(),value=v) for k,v in overview.items()],sources=[f for f in files if (study/f).is_file()])


if __name__ == "__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("study",nargs="?",type=Path,default=STUDY)
    folder=p.parse_args().study
    save_report(folder/"desktop-study.json",build(folder))
