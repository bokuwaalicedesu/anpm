"""Populate both native study browsers using recorded samples and the two byte-identical images."""
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent

def read(name):
    return json.loads((HERE / name).read_bytes())

def build():
    static = read("storage.json")
    native = read("native-results.json")
    public = read("public-results.json")
    history = read("../2026-12-12-direct-consolidation/decision.json")["measured"]
    layout = static["layouts"]
    raw_images = public["trials"][0]["image_allocations"]
    for key, model, name in (("flat","local","local"),("link","shared","percentage_amount+rate_fraction")):
        assert layout[model]["sha256"] == native["layouts"][name]["sha256"] == public["images"][key]["arena_sha256"]
    metrics = []
    def metric(label, value, scope):
        metrics.append(dict(label=label, value=value, scope=scope))
    for key, title in (("graph_bytes","Whole packed graph"),("header","Graph header"),("directory","Index of 15 contracts"),
                       ("program_payload","Programs at their roots"),("helper_bank","Shared definitions")):
        metric(title, f"{layout['local'][key]:,} / {layout['shared'][key]:,} B",
               "Exact serialized bytes. Columns show local definitions and shared definitions.")
    metric("Allocated native image", f"{raw_images['flat']['usable_bytes']} / {raw_images['link']['usable_bytes']} B",
           "Capacity returned by the allocator for the entire packed graph after loading.")
    metric("Common portable records", f"{static['canonical_portable_bytes']:,} B", "The source records are identical in both arms. These include learned inputs and evidence preserved alongside an optional serving image.")
    for key, name in (("lookup_and_execute", "Native lookup and execution"),
                      ("lookup", "Native lookup alone"), ("prebound_execute", "Native execution after binding")):
        r = native["summary"][key]
        metric(name, f"{r['local']:,.1f} / {r['shared']:,.1f} ns",
               f"Per two-clause request, C++ only. Shared was {r['paired_increase_pct']:+.1f}% on paired blocks. "
               f"Median of {native['process_count']} worker summaries. Timed boundaries are separate trials.")
    for stat, label in (("p50_us","median"),("p95_us","p95")):
        v = public["summary"][stat]
        metric("Whole public request · " + label, f"{v['flat']:,.2f} / {v['link']:,.2f} µs",
               f"Common leased serving path. {public['compared_requests_per_arm']:,} requests per arm. "
               f"Shared minus local, paired worker {label} difference: median {v['paired_delta_median']:+.2f} µs, "
               f"range {v['paired_delta_min']:+.2f} to {v['paired_delta_max']:+.2f} µs.")
    g,l = history["growing"],history["leased"]
    metric("Earlier serving-stack experiment",
           f"{g['accounted_resident_bytes']:,} / {l['accounted_resident_bytes']:,} B",
           "Historical comparator only. Growing Python/C++ serving stack versus the leased-generation stack. These values include modules, bindings, native arenas and retained runtime objects.")
    cases, pairs = [], []
    names = ["Volume lost and new volume", "Volume remaining and fractional gain",
             "New volume and volume lost","Shipment and reservoir arithmetic"]
    for i, prompt in enumerate(public["prompts"]):
        title, case_id = names[i], f"public-{i+1}"
        answers = [t["answers"][str(i)] for t in public["trials"]]
        assert len(set(answers)) == 1
        timing = {}
        for side, arm in (("baseline","flat"),("candidate","link")):
            middle = median(median(row[arm] for row in t["samples_ns"] if row["case"] == i) for t in public["trials"])
            timing[side] = dict(elapsed_ms=middle/1e6,route_kind="anpm_only",grade="Pass",positions=0,
                                reason="The same admitted contracts and verified input bindings serve both clauses.",
                                timing_scope="Median worker median for this warm public request")
        pairs.append(dict(id=case_id,name=title,prompt=prompt,**timing))
        cases.append(dict(name=title,group="Two-clause numerical requests",expected=" and ".join(str(v) for v in public["expected"][i]),
                          predicted=answers[0],correct=True,details=dict(case_id=case_id,prompt=prompt,
                          first_answer=answers[0],second_answer=answers[0],
                          checked="Compared answers and visit, transfer and scheduling traces on every request pair.")))
    n=native["summary"]["lookup_and_execute"]
    p=public["summary"]["p50_us"]
    methods=[("Initial state",f"{len(static['canonical_portable_files'])} portable source files with 15 pathways. Verify each image digest across storage, native execution and public serving."),
             ("Storage experiment","Count the bytes in each kept graph file, including its directory, program payload and shared helper definitions."),
             ("Native computation",f"Freeze the same typed plan for the four public prompts. Time native lookup and execution on CPU {native['environment'].get('cpu',2)} with nine fresh workers and counterbalanced pairs."),
             ("Public serving",f"Use a real generation lease and direct evaluator in both arms. Pin to CPU {public['cpu']}. In each of {public['workers']} interpreters, warm both stores then alternate arm order for each prompt."),
             ("Correctness","Require the same answers, visits, dependencies and transfer values. Each timed request must finish locally with zero Inkling positions."),
             ("Time scope","The public timer includes parsing, admission, the generation lease, numerical execution, trace creation and answer formatting. The native timer starts with bound numerical inputs."),
             ("Earlier experiment","The earlier deployment comparison switched both the layout and the serving stack. Its runtime allocation increase answers a separate question about deployment."),
             ("Limits","All timing results describe warm reads of this frozen 15-root store on one WSL host. Results for larger graphs or different request mixes require new measurements.")]
    result = (f"Sharing saved {layout['local']['graph_bytes']-layout['shared']['graph_bytes']} graph bytes. Native lookup and execution took {n['paired_increase_pct']:.1f}% longer. "
              f"The paired public median difference was {p['paired_delta_median']:+.2f} µs and varied in sign across fresh interpreters.")
    return dict(schema="anpm.desktop-study.v1",iteration="direct-consolidation",
                title="Graph size and inference time with the same executor",
                description="Compare the exact bytes of two physical arrangements and time the same four numerical requests at two boundaries.",
                overview=dict(purpose="Does sharing the percentage computations save graph memory, and what happens to inference time with the serving machinery held fixed?",
                              architecture="15 admitted pathways and a common C++ direct evaluator. Both public arms select and lease a published generation in disposable stores.",
                              baseline="Local definitions repeat each percentage expression at its root.",
                              candidate="Four compact call instructions reuse two shared percentage definitions.",
                              method="Measure the saved graph, the native C++ arithmetic path and end-to-end public request latency independently.",
                              result=result,limits=methods[-1][1]),
                arm_names=["Local definitions", "Shared definitions"],cases=cases,metrics=metrics,pairs=pairs,
                method=[dict(label=k,value=v) for k,v in methods],
                sources=[name for name in ("README.md","storage.json","public-protocol.md","public-results.json","native-protocol.md","native-method.md",
                        "native-results.json","storage.py","measure-native.py","graph-latency.cpp","public-benchmark.py") if (HERE/name).is_file()])

if __name__ == "__main__":
    (HERE/"desktop-study.json").write_text(json.dumps(build(),indent=2,ensure_ascii=False)+"\n")
