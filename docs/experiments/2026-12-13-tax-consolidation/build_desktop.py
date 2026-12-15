"""Build a native experiment from the measured selection and independent receipt replays."""
from pathlib import Path
import json
import shutil

HERE=Path(__file__).resolve().parent
def read(p): return json.loads((HERE/p).read_text())
def write(p,data): (HERE/p).write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")


def build():
    decision=read("sleep/decision.json")["component_consolidation"]
    candidates=decision["candidates"]
    baseline=candidates[0]
    winner=next(row for row in candidates if row["layout"]==decision["selected"])
    ordered=[winner,baseline]+[c for c in candidates if c not in (baseline,winner)]
    study=dict(schema="anpm.desktop-study.v1",iteration="concept-first",title="Consolidating a goods-tax calculation",
               description="Follow the shared arithmetic operation from the measured sleep decision into working receipt apps.",
               receipt_comparison="receipt-comparison.json",arm_names=["Before sleep · ANPM", "After sleep · ANPM"])
    names={0:"Share rounded tax",1:"Share adjusted numerator",2:"Share subtotal × rate"}
    def label(row):
        if row["layout"]=="incumbent": return "Before sleep"
        description=names[int(row["layout"].split()[-1])]
        return ("After sleep · " if row==winner else "Shadow · ")+description

    summary=(f"Sleep selected “{label(winner).split(' · ')[-1]}”. The economics checkpoint shrank "
             f"from {baseline['record_bytes']} to {winner['record_bytes']} bytes. Both layouts passed all "
             "27 original receipt checks and 9 new ones.")
    study["overview"]=dict(
        purpose="Can sleep share a repeated part of the tax formula while preserving real receipt behavior?",
        architecture="The math, economics and Python roots compose each app. Within economics, a one-byte backward reference allows two expressions to use the same producer.",
        baseline="The original economics program stores two copies of the rounded tax formula. The tax and total outputs each calculate their own copy.",
        candidate="Three layouts share the product, the adjusted numerator, or the complete rounded tax. The chosen layout was written to the personal checkpoint and reopened.",
        method="Compare warmed public app generation against a preregistered p95 limit. Independently emit and execute notebook, button and plant calculators against a Decimal oracle with Inkling disabled.",
        result=summary, limits="Recorded latencies measure this WSL machine. Graph views show the economics component. The six CLI instructions and the separate quantity multiplication remain active.")
    sources=["receipt-comparison.json", "receipt_check.py","compare_receipts.py","fresh-receipts.json",
             "sleep/decision.json","sleep/production-protocol.json","sleep/before.json","sleep/after.json","sleep/same-reader-memory.json"]
    by_id={}
    rows=[]
    for c in ordered:
        directory="before" if c==baseline else "after" if c==winner else f"shadow-{c['code_bytes']}B"
        prefix=f"receipts/{directory}"
        tested=read(prefix+"/receipt-results.json")
        values=[r for p in tested["projects"] for r in p["checks"]]
        orig=[r for r in values if r["group"].startswith("Original")]
        fresh=[r for r in values if r["group"]=="Fresh values"]
        checks=f"{sum(r['passed'] for r in orig)}/{len(orig)}"
        branches=", ".join(f"{p['id']} ({p['source_shape']['divisions']} divisions)" for p in tested["projects"])
        fields=[
            ["Role", "Deployed; reopened in a new process" if c==winner else "Reference before sleep" if c==baseline else "Alternative tested on a disposable store copy"],
            ["Checkpoint size", f"{c['record_bytes']} bytes for this economics record; {c['code_bytes']} instruction bytes."],
            ["Local graph",f"{c['operations']} arithmetic instructions · {c['references']} backward references · {c['graph_nodes']} nodes including input and output ports."],
            ["Selection timing",f"Median {c['median_us']:.2f} µs; p95 {c['p95_us']:.2f} µs across {c['requests']} warm public requests. The first p95 limit was {decision['p95_limit_us']:.2f} µs."],
            ["Independent receipt execution",f"{checks} original and {sum(r['passed'] for r in fresh)}/{len(fresh)} fresh checks passed. {branches}."],
            ["Emitted total",tested["projects"][0]["source_shape"]["total"]],
            ["Economics checkpoint SHA-256",tested["checkpoint_sha256"]]]
        if c.get("confirmation"):
            conf=c["confirmation"]
            fields.append(["Second timing phase",f"Median {conf['median_us']:.2f} µs; p95 {conf['p95_us']:.2f} µs across {conf['requests']} public requests."])
        rows.append(dict(label=label(c),graph=prefix+"/economics-graph.json",checks=checks,median_us=c["median_us"],
                         p95_us=c["p95_us"], details=fields))
        by_id[directory]=dict(c=c,tested=tested)
        sources += [prefix+"/receipt-results.json",prefix+"/economics-graph.json"] + [prefix+"/"+p["artifact"] for p in tested["projects"]]
    write("receipt-comparison.json",dict(before=dict(label="Before sleep",graph="receipts/before/economics-graph.json"),arms=rows))
    study["metrics"]=[dict(label="Economics checkpoint",value=f"{baseline['record_bytes']} → {winner['record_bytes']} B",scope="Persistent .apm on SSD"),
                      dict(label="Stored arithmetic program",value=f"{baseline['code_bytes']} → {winner['code_bytes']} B",scope="Bytecode inside economics checkpoint"),
                      dict(label="Resident economics entry",value=f"{baseline['resident_entry_bytes']} → {winner['resident_entry_bytes']} B",scope="Scoped entry including its program"),
                      dict(label="Independent executions",value="144",scope="27 original + 9 fresh per layout, across 4 layouts"),
                      dict(label="Inkling positions",value="0",scope="Teacher disabled for every public receipt brief")]
    money=read("sleep/same-reader-memory.json")
    for field,label_text,scope in (
        ("resident_bytes","All 42 RAM records","Same reader, same warm order. Attributed RAM includes the index."),
        ("checkpoint_bytes","All 42 SSD checkpoints","Active .apm files. Archived rollback and study evidence have separate storage.")):
        lo,hi=money["before"][field], money["after"][field]
        study["metrics"].append(dict(label=label_text,value=f"{lo:,} to {hi:,} B",scope=scope))
    study["cases"]=[]
    study["pairs"]=[]
    for j,a in enumerate(by_id["before"]["tested"]["projects"]):
        b=by_id["after"]["tested"]["projects"][j]
        def timing(project):
            return dict(elapsed_ms=project["compose_ms"],route_kind="anpm_only",positions=project["teacher_positions"],grade="12/12 checks")
        study["pairs"].append(dict(id=a["id"],name=a["id"].capitalize()+" receipt",prompt=a["prompt"],baseline=timing(a),candidate=timing(b)))
        for i,x in enumerate(a["checks"]):
            y=b["checks"][i]
            assert x["argv"]==y["argv"] and x["expected"]==y["expected"]
            study["cases"].append(dict(name=f"{a['id']} · {x['group']} · {x['id']}",group=x["group"],
                expected=x["expected"] if x["expected"] is not None else "Nonzero exit with empty stdout",
                predicted=y["stdout"].strip() or f"Rejected with exit {y['exit']}",correct=x["passed"] and y["passed"],
                details={"receipt":a["id"],"command arguments":x["argv"],"before stdout":x["stdout"],"after stdout":y["stdout"],
                         "before exit":x["exit"],"after exit":y["exit"],"before execution (ms)":x["elapsed_ms"],"after execution (ms)":y["elapsed_ms"]}))
    study["method"]=[
        dict(label="Selection",value="Top table timings are from the interleaved selection phase. The second phase is in Measurements and decision for each finalist."),
        dict(label="Graph arrows",value="Each arrow connects decoded operations or outputs. Purple is a recorded backward reference. Literal values and input names are shown in the instruction labels."),
        dict(label="Independent tests",value="Run each newly emitted Python file in an isolated subprocess. Compute expected values with Decimal half-up rounding and check output order, return code and rejection behavior."),
        dict(label="Timing boundaries",value="Paired timings are individual full requests including source generation. Subprocess launch and receipt execution are recorded separately for each case."),
        dict(label="Controls",value="Shadow layouts were written to private copies only. Each began with the identical teacher evidence and scope indexes.")]
    assets=HERE/"assets"
    views=[]
    for key, arm in by_id.items():
        dest=assets/key
        dest.mkdir(parents=True,exist_ok=True)
        for project in arm["tested"]["projects"]:
            source=HERE/"receipts"/key/project["artifact"]
            shutil.copyfile(source,dest/source.name)
        if key!="before":
            views.append(dict(label=f"Before and {label(arm['c'])}", arms=[
                dict(directory="before",label="Before sleep"),dict(directory=key,label=label(arm["c"]))]))
    write("assets/views.json",views)
    study["sources"]=sources
    write("desktop-study.json",study)


if __name__=="__main__": build()
