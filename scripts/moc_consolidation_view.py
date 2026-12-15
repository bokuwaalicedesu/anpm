"""Native before/after graph of the recorded immutable definitions and their callers."""
import json
import tkinter as tk
from tkinter import ttk
from desktop_style import ANPM, PANEL, INK, MUTED, FONT

REPORT = "2026-12-12-direct-consolidation/results.json"
DISPLAY = {"growing":"Current ANPM","expanded":"Expand at lookup","direct":"Direct C++ call",
           "percentage_amount":"Percentage amount","rate_fraction":"Rate fraction",
           "amount_lost":"Amount lost","increased_final":"Amount after increase","remaining":"Amount remaining",
           "discount":"Purchase discount"}
def name(value):
    return DISPLAY.get(value,value.replace("_"," ").capitalize())

def load(study,report):
    folder=study.folder
    topologies=json.loads((folder/"topology.json").read_text())
    layouts = {key: topologies[layout["sha256"]] for key, layout in report["discovery"]["layouts"].items()}
    baseline = layouts["local"]
    s=report["summary"]
    winner=s["winner"]
    study.iteration="direct-consolidation"
    study.arm_names=("Current ANPM","Consolidation candidate")
    rows=[]
    by_id={r["id"]:r for r in report["candidates"]}
    # Show the challenged arrangement first so the initial graph exposes the physical calls.
    first=s["challenger"]
    ordered=[by_id[first]]+[r for r in report["candidates"] if r["id"]!=first]
    for row in ordered:
        memory = layouts[row["layout"]]
        layout=(" + ".join(name(h["name"]) for h in memory["helpers"]) or "Local programs")
        if memory["nested"]:layout+=" (nested)"
        details=[("Experiment","Isolated numerical benchmark"),("Executor",name(row["arm"])),("Arrangement",layout),("Selection evidence",row["reason"]),
                 ("Packed representation",f"{row['packed_bytes']:,} bytes" if row["packed_bytes"] else "The current growing store uses a Python index."),
                 ("Accounted serving footprint",f"{row['accounted_resident_bytes']:,} bytes"),
                 ("Native cost charged",f"{row['measured_native_bytes']:,} bytes"),
                 ("Public p50 / p95",f"{row['public_p50_us']:.1f} / {row['public_p95_us']:.1f} µs"),
                 ("Maximum qualifying p95",f"{row['limit_us']:.1f} µs"),
                 ("Kernel median",f"{row['kernel_p50_us']:.3f} µs"),
                 ("Native working arrays",f"{row['native_scratch_bytes']:,} bytes" if row["native_scratch_bytes"] is not None else "See native arena measurements"),
                 ("Estimated by", "Fresh Python processes for serving heap and native capacities. Public request times include routing, arithmetic, formatting and trace collection.")]
        if row["id"]==first:details.append(("Behavior on the sealed panel", f"{s['checks_passed']} of {s['checks_total']} checks passed"))
        rows.append(dict(values=("Layout trial",name(row["arm"]),layout.replace("Rate fraction + Percentage amount","Fraction + amount"),f"{row['accounted_resident_bytes']:,}",
                                 f"{row['public_p50_us']:.1f}",f"{row['public_p95_us']:.1f}"),
                         details=details,layout_graph=(baseline,memory)))
    decision=folder/"decision.json"
    live=json.loads(decision.read_text()) if decision.exists() else {}
    final = f"Isolated winner: {winner}. {s['checks_passed']}/{s['checks_total']} behavior checks passed."
    if live:
        primary = by_id[live["selected_shadow"]]
        challenger = layouts[primary["layout"]]
        deployed = live["measured"]
        current, proposed = deployed["growing"], deployed["leased"]
        delta = proposed["accounted_resident_bytes"] - current["accounted_resident_bytes"]
        decisive = {"behavior": "behavior", "source_stable": "source stability",
                    "resident_memory": "accounted serving memory", "physical_memory": "physical memory",
                    "tail_latency": "p95 latency"}
        failed = ", ".join(decisive.get(g, g) for g, ok in live["gates"].items() if not ok)
        outcome = "Current ANPM retained" if not live["eligible"] else "Direct generation qualified"
        final = (f"{outcome}. Direct calls used {abs(delta):,} B "
                 f"{'more' if delta >= 0 else 'less'} in the deployment test. "
                 f"p95 was {proposed['public_p95_us']:.0f} µs versus {current['public_p95_us']:.0f} µs.")
        def serving_row(arm, label, layout):
            measurement=deployed[arm]
            lo,hi=measurement["pss_bounds"]
            designation=(" + ".join(name(h["name"]) for h in layout["helpers"]) or "Local programs")
            public_title=designation.replace("Rate fraction + Percentage amount","Fraction + amount")
            values=("Deployment test",label,public_title,f"{measurement['accounted_resident_bytes']:,}",
                    f"{measurement['public_p50_us']:.1f}",f"{measurement['public_p95_us']:.1f}")
            details=[("Deployment decision",outcome),("Gates that failed",failed or "None"),
                     ("Experiment","Production request entry point on a disposable copy. "
                                   "The direct arm pins the selected generation. The current arm uses the growing store."),
                     ("Executor",label),("Compared layout",designation),
                     ("Accounted serving memory growth",f"{measurement['accounted_resident_bytes']:,} bytes"),
                     ("Python heap growth",f"{measurement['heap_delta']:,} bytes"),
                     ("Native storage charged",f"{measurement['native_bytes']:,} bytes"),
                     ("Process PSS growth across fresh runs",f"{lo:,}–{hi:,} bytes"),
                     ("Public p50 / p95",f"{measurement['public_p50_us']:.1f} / {measurement['public_p95_us']:.1f} µs"),
                     ("Maximum qualifying p95",f"{live['p95_limit_us']:.1f} µs"),
                     ("Personal store", "Generation published" if live["personal_published"] else "Original generation retained")]
            return dict(values=values,details=details,layout_graph=(baseline,layout))
        rows[0:0]=[serving_row("leased","Direct C++ call",challenger),serving_row("growing","Current ANPM",baseline)]
    study.inspection=dict(title="Compare layouts",headings=[("Experiment",110),("Executor",122),
          ("Shared definitions",210),("Serving RAM Δ (B)",125),("p50 (µs)",70),("p95 (µs)",70)],rows=rows)
    study.overview=dict(purpose="Can learned percentage pathways call a shared calculation directly in C++ and save serving memory?",
        architecture="Quantity and retail roots keep their roles, operand order and guards. Each candidate changes the physical representation of its arithmetic.",
        baseline="The growing ANPM executes original numerical graphs. Its store and prepared-plan memory count toward the comparison.",
        candidate="The expansion reader reconstructs a caller’s program. The direct reader follows compact references into a shared helper bank.",
        method=f"Five packed arrangements on the same 15 pathways. Each arm served {s['public_hits_per_arm']} timed public requests. Changed inputs, equality and deferrals were checked separately.",
        result=final,limits="Public arithmetic timings apply to this request mix and hardware. Disk checkpoints and teacher evidence are measured separately.")
    study.cases_title="Behavior checks"
    for ix,c in enumerate(report["checks"]["sealed"]):
        study.cases.append(dict(name=str(ix),title=c["name"],group="Sealed validation",outcome="Pass" if c["passed"] else "Fail",
             correct=c["passed"],route_explanation=c.get("answering_route",""),details=c))
    study.metric("Physical arrangements",s["layouts"],f"{s['candidate_count']} executor and layout combinations")
    study.metric("New Inkling work for layout search",s["teacher_positions_for_search"],"Evaluated positions")
    study.metric("Inkling work for fallback controls",s["teacher_positions_for_control"],"Reference native positions; candidates checked against the same teacher input")
    extra=folder/"replacement.json"
    if extra.exists():
        record=json.loads(extra.read_text())
        for arm,row in record["arms"].items():
            study.metric("Release trial · "+name(arm),f"{row['public_p95_us']:.1f} µs p95",
                         f"{row['records_released']} clean records released at activation; {row['resident_records']} resident after workload.")
    if live:
        study.procedure("Publication decision",live["description"])
    study.procedure("Candidate selection","Behavior, accounted resident bytes, and the preregistered p95 gate determine eligibility. The current arrangement is eligible.")
    study.sources=sorted(p.name for p in folder.iterdir() if p.suffix in (".md",".json",".py") and p.stat().st_size<2_000_000)

def graph_view(parent, pair):
    frame=ttk.Frame(parent)
    frame.columnconfigure(0,weight=1); frame.rowconfigure(0,weight=1)
    canvas=tk.Canvas(frame,bg="#f9fbf8",highlightthickness=0)
    sx=ttk.Scrollbar(frame,orient="horizontal",command=canvas.xview)
    sy=ttk.Scrollbar(frame,orient="vertical",command=canvas.yview)
    canvas.configure(xscrollcommand=sx.set,yscrollcommand=sy.set)
    canvas.grid(row=0,column=0,sticky="nsew");sx.grid(row=1,column=0,sticky="ew");sy.grid(row=0,column=1,sticky="ns")
    def redraw(event):
        canvas.delete("all")
        width=max(735,event.width)
        spacing=min(54, max(38, (event.height-58)//4))
        first_y=46 if spacing<48 else 62
        bottom=first_y + 3*spacing + 27
        half=width/2
        for side,(title,model) in enumerate(zip(("Before · local definitions","Selected arrangement"),pair)):
            left=side*half
            canvas.create_text(left+14,19,text=title,anchor="w",font=(FONT,13,"bold"),fill=INK)
            callers=model["callers"];helpers=model["helpers"]
            paths={h["name"]:h["operations"] for h in helpers}
            roots_x=left+16; target_x=left+half*.55; right=left+half-16
            if helpers:
                canvas.create_text((target_x+right)/2,19,text="Mathematics",font=(FONT,10,"bold"),fill=MUTED)
            def box(x1,y1,x2,y2,text,fill,outline):
                canvas.create_rectangle(x1,y1,x2,y2,fill=fill,outline=outline)
                canvas.create_text((x1+x2)/2,(y1+y2)/2,text=text,font=(FONT,10),fill=INK,justify="center",width=x2-x1-8)
            centers={h["name"]:first_y+8+i*(spacing+22) for i,h in enumerate(reversed(helpers))}
            for i,c in enumerate(callers):
                y=first_y+i*spacing
                ops=c["operations"]
                calls=[o["helper"] for o in ops if "helper" in o]
                if calls:
                    for h in calls:
                        canvas.create_line(target_x-35,y,target_x,centers[h],arrow="last",fill=ANPM,width=2)
                else:
                    if helpers:
                        continue
                    canvas.create_line(target_x-35,y,target_x,y,arrow="last",fill=MUTED)
                    box(target_x,y-15,right,y+15,f"{len(ops)} local nodes","#edf1f4","#a6b1b7")
            for i,c in enumerate(callers):
                y=first_y+i*spacing
                text=name(c["root"])
                if helpers:
                    n=sum("op" in o for o in c["operations"])
                    text+=f"\n{n} local node"+("" if n==1 else "s")
                box(roots_x,y-19,target_x-35,y+19,text,"#e9f2ed","#a5bbae")
            for h,ops in paths.items():
                y=centers[h]
                for c in (o["helper"] for o in ops if "helper" in o):
                    xpos=(target_x+right)/2
                    canvas.create_line(xpos,y+19,xpos,centers[c]-19,arrow="last",width=2,fill=ANPM)
            for h,y in centers.items():
                formula = ("base × fraction" if any("helper" in op for op in paths[h])
                           else "base × (rate ÷ 100)") if h=="percentage_amount" else "rate ÷ 100"
                box(target_x,y-19,right,y+19,name(h)+"\n"+formula,"#d7eee4",ANPM)
        canvas.create_line(half,8,half,bottom,fill="#cbd6cf")
        canvas.configure(scrollregion=(0,0,width,bottom+2))
    canvas.bind("<Configure>",redraw)
    return frame
