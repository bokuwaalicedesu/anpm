"""Build the native archive exclusively from recorded model, graph and network receipts."""
import json
from pathlib import Path
from statistics import median
import subprocess
from xml.sax.saxutils import escape

from grade import HERE, freeze
from study import admitted_teaching,acquisition_costs

TITLE = "Two teachers, one offline purchase total"
STAGES = ("empty","only-Inkling","both","relocated","without-extend","without-levy")

def read(path):
    return json.loads(path.read_bytes())

def write(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n",encoding="utf8")

def money(cents):
    return f"${cents//100}.{cents%100:02}"

def diagram(case,row,math_provider,tax_provider):
    receipt=row["public"]["portable_composition"]
    first,second=receipt["pathways"]
    subtotal=receipt["connections"][0]["value"]
    outputs=receipt["outputs"]
    base=HERE/"assets/cases"/case["id"]/"anpm"
    base.mkdir(parents=True,exist_ok=True)
    def text(x,y,value,size=19,bold=False,fill="#193c35"):
        return f'<text x="{x}" y="{y}" font-family="DejaVu Sans" font-size="{size}" font-weight="{700 if bold else 400}" fill="{fill}">{escape(str(value))}</text>'
    def box(x,y,w,h,fill):
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="#b6c9bd"/>'
    def arrow(x,y):
        return f'<path d="M{x} {y}v20m-5 -5l5 5 5 -5" fill="none" stroke="#157961" stroke-width="3"/>'
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="680" height="420" viewBox="0 0 680 420">',
         '<rect width="680" height="420" fill="#f6f8f4"/>',
         text(27,44,"Purchase total · recorded execution",26,True),
         text(27,73,f"{case['quantity']} × {money(case['unit_cents'])}   ·   {case['bps']/100:g}% exclusive sales tax",19),
         box(26,94,628,80,"#e3f0e8"),text(43,122,"1   Line subtotal",21,True),
         text(43,152,f"{math_provider}  ·  {first['graph_id'][:12]}  ·  output {money(subtotal)}",16),
         arrow(86,174),text(106,193,f"subtotal_cents = {subtotal}",16),
         box(26,204,628,80,"#e3edf3"),text(43,233,"2   Tax and final total",21,True),
         text(43,262,f"{tax_provider}  ·  {second['graph_id'][:12]}  ·  input {subtotal} cents",16),
         arrow(86,284),text(106,303,f"tax_cents = {outputs['tax_cents']}   ·   total_cents = {outputs['total_cents']}",16),
         box(26,315,628,75,"#183c33"),
         text(43,348,f"Tax {money(outputs['tax_cents'])}    Total {money(outputs['total_cents'])}",23,True,"#ffffff"),
         text(43,374,f"{row['public_ms']:.3f} ms from the public harness   ·   0 teacher calls",15,False,"#d9eee1"),'</svg>']
    source=HERE/"diagrams"/(case["id"]+".svg")
    source.parent.mkdir(exist_ok=True)
    source.write_text("\n".join(svg))
    png=base/"execution.png"
    subprocess.run(["gdk-pixbuf-thumbnailer","-s","680",str(source),str(png)],check=True)
    (base/"answer.txt").write_text(row["public"]["answer"]+"\n")
    return png

def control_diagram(case,row,folder):
    receipt=row["receipt"]
    status=receipt["finish_reason"]
    if not receipt["answer"].strip(): visible="No visible answer"
    else: visible=receipt["answer"].splitlines()[0][:56]
    blocks=[
        (94,"1   Prompt prefill",f"{receipt['prompt_rows']} native prompt positions"),
        (204,"2   Token generation",f"{receipt['decode_rows']} native decode positions  ·  stop reason {status}"),
    ]
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="680" height="420" viewBox="0 0 680 420">',
         '<rect width="680" height="420" fill="#f6f8f4"/>']
    def line(x,y,string,size=18,bold=False,color="#193c35"):
        return f'<text x="{x}" y="{y}" font-family="DejaVu Sans" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{escape(string)}</text>'
    svg.extend([line(27,44,"Inkling only · measured bypass",26,True),
                line(27,73,"Second call on the same purchase prompt",19)])
    for y,title,detail in blocks:
        svg.extend([f'<rect x="26" y="{y}" width="628" height="80" rx="8" fill="#e3edf3" stroke="#b6c9bd"/>',
            line(43,y+29,title,21,True),line(43,y+60,detail,16),
            f'<path d="M86 {y+80} v20m-5 -5l5 5 5 -5" fill="none" stroke="#157961" stroke-width="3"/>'])
    svg.extend(['<rect x="26" y="315" width="628" height="75" rx="8" fill="#263b49"/>',
       line(43,347,visible,22,True,"#ffffff"),
       line(43,374,f"{row['public_ms']/1000:.2f} s  ·  "+("Correct" if row["correct"] else "Completion limit" if status=="limit" else "Wrong monetary result"),15,False,"#e2eaf2"),'</svg>'])
    source=HERE/"diagrams"/(case["id"]+"-control.svg")
    source.parent.mkdir(exist_ok=True)
    source.write_text("\n".join(svg))
    subprocess.run(["gdk-pixbuf-thumbnailer","-s","680",str(source),str(folder/"execution.png")],check=True)


def main():
    panel=freeze()
    eligible={c["id"]:c for c in panel["eligible"]}
    runs={s:read(HERE/("reverse" if s in ("empty","only-Inkling") else "runs")/(s+".json")) for s in STAGES}
    control={r["id"]:r for r in read(HERE/"bypass/scores.json")}
    warmed={r["id"]:r for r in read(HERE/"warmed-local/scores.json")}
    migrated=runs["relocated"]
    local={r["id"]:r for r in migrated["rows"]}
    xs=[r for r in migrated["rows"] if r["group"]=="eligible"]
    controls=[r for r in migrated["rows"] if r["group"]=="controls"]
    training=admitted_teaching()
    teacher_labels={"line_subtotal":"Phi-4-mini","exclusive_tax":"Inkling 2 Mini"}
    costs=acquisition_costs()
    write(HERE/"acquisition-costs.json",costs)
    transport=read(HERE/"transfer/comparison.json")
    cases=[]
    for arm,report in runs.items():
        for r in report["rows"]:
            p=r["portable"]
            cases.append(dict(name=r["id"] if arm=="relocated" else arm+"-"+r["id"],group=arm,expected=r["expected"],predicted=p["status"],correct=r["correct"],
                  details=dict(prompt=r["prompt"],public_answer=r["public"].get("answer"),
                       first_answer=control[r["id"]]["receipt"]["answer"] if arm=="relocated" and r["id"] in control else None,
                       second_answer=r["public"].get("answer") if arm=="relocated" else None,
                       reason=p.get("reason") or r["public"].get("reason"),pathways=p.get("pathways",[]),connections=p.get("connections",[]),
                       outputs=p.get("outputs",{}),public_ms=r["public_ms"],portable_ms=r["local_ms"],network_attempts=r["socket_attempts"])))
    assets=HERE/"assets"
    write(assets/"views.json",[dict(label="Available evidence",arms=[dict(directory="inkling",label="Inkling only"),dict(directory="anpm",label="Relocated ANPM")])])
    pairs=[]
    for cid,c in eligible.items():
        r=local[cid];b=control[cid];rc=b["receipt"];hot=warmed[cid]
        directory=assets/"cases"/cid/"inkling";directory.mkdir(parents=True,exist_ok=True)
        (directory/"answer.txt").write_text(rc["answer"]+"\n")
        control_diagram(c,b,directory)
        if r["correct"]: diagram(c,r,teacher_labels["line_subtotal"],teacher_labels["exclusive_tax"])
        status=("Correct" if b["correct"] else "Completion limit" if rc["finish_reason"]=="limit" else "Wrong monetary result")
        pairs.append(dict(id=cid,name=cid.capitalize(),prompt=c["prompt"],
              diagnosis="Both verified programs are present. Phi supplies subtotal cents to the tax input Inkling learned.",
              baseline=dict(route="Inkling only",elapsed_ms=b["public_ms"],positions=rc["prompt_rows"]+rc["decode_rows"],grade=status,answer=rc["answer"]),
              candidate=dict(route="ANPM only" if r["public"]["route"]=="moc" else "ANPM deferred",elapsed_ms=hot["public_ms"],positions=0,grade="Correct" if hot["correct"] else "Incorrect",answer=r["public"].get("answer"))))
    def metric(label,value,scope):return dict(label=label,value=str(value),scope=scope)
    correct=sum(r["correct"] for r in xs);deferred=sum(r["correct"] for r in controls)
    sizes=[r["storage_after"]["apm_bytes"] for r in training]
    resident=[training[0]["memory_before"]["resident_bytes"],*[r["memory_after"]["resident_bytes"] for r in training]]
    medians=[median(b["public_ms"] for b in control.values()),median(r["public_ms"] for r in warmed.values())]
    metrics=[metric("Fresh purchases",f"{correct}/{len(xs)}","Reopened in a new directory and process without a network"),
             metric("Unsupported requests deferred",f"{deferred}/{len(controls)}","Includes tax-inclusive price, exemption, shipping, missing rate and another currency"),
             metric("Native bypass correctness",f"{sum(b['correct'] for b in control.values())}/{len(xs)}","Same prompt twice, score the second model response"),
             metric("Warm Inkling median",f"{medians[0]:,.2f} ms","Median of four different purchases, second bypass call for each"),
             metric("Offline ANPM median",f"{medians[1]:,.3f} ms","Second normal ask_moc call for each purchase, including binding and formatting"),
             metric("Checkpoint sizes",f"0 → {sizes[0]} → {sizes[1]} B","Sum of .apm bytes after the first and second public teaching calls"),
             metric("Resident ANPM holdings"," → ".join(str(v) for v in resident)+" B","RamAdmissions.measure includes the owned index and resident graph records. Model and interpreter RSS are measured separately."),
             metric("Export size",f"{transport['bundle_bytes']:,} B","Portable bundle with both contracts and provenance"),
             metric("ANPM evaluation network calls",sum(len(v["socket_attempts"]) for v in runs.values()),"All six arms, both model ports unreachable; excludes teaching and direct Inkling control")]
    for group,model,cap in dict.fromkeys((t.get("assignment","original"),t["model"],t["capability"]) for t in costs):
        attempts=[t for t in costs if (t.get("assignment","original"),t["model"],t["capability"])==(group,model,cap)]
        cost_ms=sum(trial["teaching_ms"] for trial in attempts)
        usage=sum(trial["usage"]["total"] for trial in attempts)
        metrics.append(metric(group.capitalize()+" · "+model.split("/")[-1]+" · "+cap.replace("_"," "),f"{len(attempts)} attempt(s) · {cost_ms/1000:.2f} s",
            f"{sum(t['decision']=='admitted' for t in attempts)} admitted. {usage} {attempts[0]['usage']['kind'].replace('_',' ')} across admissions and withheld proposals"))
    for arm in ("without-extend","without-levy"):
        rows=[r for r in runs[arm]["rows"] if r["group"]=="eligible"]
        metrics.append(metric("Remove "+("Phi subtotal" if arm.endswith("extend") else "Inkling tax"),f"{sum(r['correct'] for r in rows)}/{len(rows)} deferred","Copy of the same relocated store with this .apm removed and its lesson history intact"))
    overview=dict(purpose="Can two different models teach separate executable calculations to the same ANPM, then disconnect and transfer their composed answer?",
        architecture="In the reversed assignment, Inkling teaches line tax and total. Phi teaches multiplication from unit price and quantity. The executing graph passes integer subtotal cents into the tax calculation.",
        baseline="Warm Inkling bypass. An empty store and an Inkling tax-only store show when the composition first becomes usable.",
        candidate="Relocate the combined checkpoint and lesson receipts. Start a fresh process with both teacher endpoints inaccessible.",
        method="Freeze four changed purchase requests and five controls. Check outputs against decimal arithmetic, inspect the actual intermediate, and remove each program independently.",
        result=f"The original direction failed to acquire tax in six Phi attempts. In the reversed assignment, a fourth, expression-only Phi submission passed. Then the relocated store answered {correct}/{len(xs)} purchases and deferred {deferred}/{len(controls)} controls. Each of the two serving programs was acquired from a different teacher.",
        limits="The verifier, numerical ports and English request grammar were supplied. The test covers a bounded USD sales-tax task. Four measured requests give a descriptive median.")
    data=dict(schema="anpm.desktop-study.v1",iteration="portable-teachers",title=TITLE,description="Trace one purchase from a Phi subtotal to an Inkling tax calculation and compare it with ordinary Inkling.",overview=overview,
        metrics=metrics,cases=cases,pairs=pairs,arm_names=["Warmed Inkling only","Warmed relocated ANPM only"],
        method=[dict(label="Identical store",value="The original assignment produced an Inkling subtotal, but Phi’s six tax proposals were withheld. The reversed assignment began empty. Phi first supplied the multiplication in invalid Python. A separately registered single-expression request asked for a fresh, independently qualified proposal. Export and re-import preserved its two graph hashes."),
                dict(label="Disconnected inference",value="Each arm ran in its own Linux network namespace. Both TCP probes failed before the public and offline entry points ran."),
                dict(label="Independent validation",value="The arithmetic oracle uses decimal rounding and a half-cent boundary. Typed graph traces identify the program IDs, inputs, outputs and intermediate cents. Rejected requests retain their reasons."),
                dict(label="Timing scope",value="Both arms receive a prime and timed call per supported prompt. The offline wall timer surrounds the full public ask. Equipment startup, training and export are outside these timings.")],
        sources=["README.md","api-lesson/README.md","control-grading.md","panel.json","panel.sha256","native-lineage/verified.json","acquisition-costs.json",*[str(f.relative_to(HERE)) for f in sorted((HERE/"runs").glob("from-*.json")) if not f.stem.endswith("-before")],"transfer/comparison.json","bypass/scores.json","warmed-local/scores.json","reverse/precommit.json","reverse/inkling.json","reverse/phi.json","reverse/format-followup.json","reverse/phi-format.json",*[("reverse/" if name in ("empty","only-Inkling") else "runs/")+name+".json" for name in STAGES]])
    write(HERE/"desktop-study.json",data)

if __name__=="__main__":main()
