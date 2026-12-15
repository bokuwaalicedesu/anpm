"""Trace-aware map of the foreground request and independent learning cycle."""
from desktop_style import ANPM, INK, MUTED, NEURAL, FONT

OCHRE = "#8b5516"
PURPLE = "#695183"
# In display order. The bottom row runs right to left from the teacher answer.
ROWS = (
    ("normalize", "route", "admission", "plan", "finish"),
    ("native", "tokens", "prefill", "decode", "reply"),
    ("promote", "compare", "sleep", "publish", "validation"),
)
BOXES = {
    "normalize": ("Request mode", "Prompt + inputs"),
    "route": ("Plan & bind", "Concepts, roles, units"),
    "admission": ("Check pathway", "Contract, ports, guards"),
    "plan": ("Execute graph", "Nodes & dendrites"),
    "finish": ("Assemble answer", "Requested output order"),
    "native": ("Inkling 2 Mini", "Whole request or clause"),
    "tokens": ("Template → IDs", "Messages to tokens"),
    "prefill": ("Transformer prefill", "Prompt → KV + logits"),
    "decode": ("Sample & decode", "Token loop until stop"),
    "reply": ("Teacher answer", "Parse visible output"),
    "validation": ("Verify lesson", "Eligible evidence only"),
    "publish": ("Admit change", "Memory + checkpoint"),
    "sleep": ("Queue sleep", "Policy or manual start"),
    "compare": ("Compare layouts", "Validate & measure"),
    "promote": ("Keep or promote", "Next serving layout"),
}
GUIDE = {
    "normalize": ("Request mode", "Input", "The harness receives the prompt and available inputs. An Inkling-only control goes directly to the teacher.",
                  "In ordinary inference, the request enters the ANPM router first."),
    "route": ("Plan and bind", "Routing", "Recognize the requested concepts and bind quantities, units and requested outputs. A supported compound request gets a plan with ordered dependencies.",
              "The planner can select one conditional branch, or bind independent clauses separately. An unclear binding can defer to Inkling."),
    "admission": ("Check pathway", "Decision", "Look up the contract in resident memory, then check the required inputs, guards and typed output ports.",
                  "A missing oven image can select an admitted clarification. A missing pathway or unresolved input can send the unresolved work to the teacher."),
    "plan": ("Execute graph", "Execution", "Evaluate each ready node using its ordered operands. A typed dendrite can supply a compatible value from another root.",
             "The operation trace identifies nodes that ran, a branch that was skipped and any earlier work retained for an unresolved clause."),
    "finish": ("Assemble answer", "Output", "Gather the requested outputs in order. A mixed answer can include a local graph result and a teacher result.",
               "A single teacher answer can return directly. Learning eligibility is evaluated separately from the correctness of the returned text."),
    "native": ("Inkling 2 Mini", "Inference", "An explicit control sends the whole prompt. On fallback, the harness sends either the whole request or the unresolved clause with any available evidence.",
               "Look for teacher calls, their actual request text, and prompt and decode position counts."),
    "tokens": ("Template and tokenize", "Inference", "The teacher harness prepares system and user messages. The model chat template and tokenizer produce token IDs, including model-specific control tokens.",
               "The request trace reports model positions. The Pipeline and Transformer visits views describe the model internals."),
    "prefill": ("Transformer prefill", "Inference", "llama.cpp evaluates uncached prompt positions through the embedding and transformer stack. Attention state enters the KV cache and the output projection gives next-token logits.",
                "A prompt position count gives the amount of observed prefill work. The repeated middle block belongs to the model forward pass."),
    "decode": ("Sample and decode", "Inference", "Sample the next token from logits. If generation continues, feed the token through the transformer using the KV cache, update the cache and obtain the next logits.",
               "Generation stops at a stop token or a configured limit. Decode positions count the continuation positions actually evaluated."),
    "reply": ("Teacher answer", "Output", "The response parser assembles visible text from decoded pieces. An ordinary fallback offers the missed request to the background router trainer, including when its domain is unknown.",
              "Training → Router teaching shows the review. A missing or incomplete teacher answer leaves a separate diagnostic."),
    "validation": ("Verify lesson", "Learning", "A supported teacher result can propose a graph, clarification or qualified wording. Validate it against the corresponding admission criteria.",
                   "A numerical graph requires an independent check. A changed-input check, typed wiring or a qualification probe applies where required by the lesson."),
    "publish": ("Admit change", "Learning", "A successful admission publishes the validated record. The growing store retains pathways and compatible typed dendrites, with persistence governed by the store policy.",
                "Admission and dendrite receipts are separate evidence. Only validated learning changes can contribute to automatic sleep."),
    "sleep": ("Queue consolidation", "Scheduling", "Accumulated changes can schedule background sleep once the configured conditions permit. A manual request can queue a cycle directly.",
              "Open Training → Consolidation for the live store policy, pending work and last cycle. These are store-level facts independent of a selected request trace."),
    "compare": ("Compare layouts", "Maintenance", "A background cycle scans the store, proposes compatible shared subgraphs and ranks correct layouts by the size of the packed graph. Public inference latency must meet the measured limit.",
                "The report can retain the incumbent or propose a smaller verified layout. Process memory is a diagnostic. The free-RAM reserve protects the machine while sleep runs."),
    "promote": ("Keep or promote", "Maintenance", "A qualifying arrangement can become the serving generation. Otherwise the incumbent remains available.",
                "Use the recorded cycle decision to identify an actual promotion."),
}


def observed(run):
    """Evidence per box. Control, attempted execution and completed work are distinct."""
    if not run:
        return {}
    evidence = {"normalize": "Request received"}
    stages = {s.get("name"): s for s in run.get("stages", [])}
    planner = run.get("planner") or {}
    clauses = run.get("subtasks") or []
    decision = (run.get("admission") or {}).get("decision") or run.get("decision")
    if any(n in stages for n in ("route", "task_facets", "bind", "planner_bind")) or planner or clauses:
        evidence["route"] = "Routing or binding recorded"
    if decision or "admission" in stages:
        evidence["admission"] = str(decision or stages["admission"].get("status", "Checked")).replace("_", " ")
    if (any(n and n.startswith("node_") and s.get("status") in ("ok", "executed") for n,s in stages.items())
            or any(s.get("nodes") and s.get("status") == "executed" for s in planner.get("steps", []))
            or any(c.get("answered_by") == "anpm" for c in clauses)
            or run.get("route") == "moc" and (run.get("program") or run.get("compiled_graph"))):
        evidence["plan"] = "Local work recorded"
    if stages.get("three_port_expression", {}).get("status") == "ok":
        evidence.update(route="Bind three quantities", plan="Evaluate learned formula")
    if stages.get("event_scope", {}).get("status") == "ok":
        outcome = stages["event_scope"].get("details", {}).get("outcome")
        evidence.update(route="Bind two placings", plan="Report qualifying result" if outcome == "scope_only" else "Select requested placing")
    if stages.get("role_projection", {}).get("status") == "ok":
        evidence.update(route="Question + event", plan="Select original name")
    if run.get("answer"):
        evidence["finish"] = "Answer returned"
    prompt = run.get("prompt_rows") or 0
    decode = run.get("decode_rows") or 0
    if prompt or decode or (run.get("native") or {}).get("request_id") or run.get("teacher_calls") or run.get("_native_request_id"):
        evidence["native"] = ("Unresolved clause" if clauses and any(c.get("answered_by") == "inkling" for c in clauses)
                              or any(s.get("op") == "teacher_subtask" and s.get("status") == "executed" for s in planner.get("steps", []))
                              else "Teacher called")
        evidence["tokens"] = "Model input submitted"
        if prompt:
            evidence["prefill"] = f"{prompt:,} prompt positions"
        if decode:
            evidence["decode"] = f"{decode:,} decode positions"
        elif run.get("_observed_sample"):
            evidence["decode"] = "Token stream observed"
        if ((run.get("native") or {}).get("answer") or any(t.get("answer") for t in run.get("teacher_calls", []))
                or any(c.get("answered_by") == "inkling" and c.get("answer") for c in clauses)
                or run.get("answer") and run.get("route") in ("inkling", "hybrid")):
            evidence["reply"] = "Visible teacher output"
    feedback = run.get("router_feedback") or {}
    if feedback.get("decision") in ("queued", "duplicate") and "reply" in evidence:
        evidence["reply"] = "Router observation saved"
    if run.get("router_binding"):
        evidence["route"] = "Teacher-verified wording"
    decisions = [decision, (run.get("negative_lesson") or {}).get("decision")]
    for c in clauses:
        admission = c.get("admission")
        decisions.append(admission.get("decision") if isinstance(admission, dict) else c.get("decision", admission))
    if any(d in ("rejected", "admitted") for d in decisions):
        evidence["validation"] = "Lesson decision recorded"
    if "admitted" in decisions or planner.get("dendrite_publication") == "qualified":
        evidence["publish"] = "Change admitted"
    ex = run.get("explanation") or {}
    if ex.get("state"):
        evidence["route"] = "Explanation request"
        evidence["admission"] = "Graph available" if ex["state"] == "hit" else "Teacher needed"
    if ex.get("node_ids"):
        evidence["plan"] = f"{len(ex['node_ids'])} clauses decoded"
        evidence["finish"] = f"{len(ex['groups'])} output groups"
    if ex.get("learned"):
        evidence["validation"] = f"{len(ex['learned']['supported_node_ids'])} clauses checked"
    return evidence


def draw_map(canvas, run, select):
    canvas.delete("all")
    width = canvas.winfo_width()
    if width < 100:
        return
    active = observed(run)
    colors = (ANPM, NEURAL, OCHRE)
    fills = ("#eaf4ef", "#edf2fa", "#fbf3e4")
    row_y = (29, 101, 174)
    gap = 21
    margin = 12
    col = (width - 2 * margin + gap) / 5
    half = (col - gap) / 2
    x = [margin + half + i * col for i in range(5)]
    h = 19
    bg = "#f9fbf8"
    quiet = "#a9b3ac"
    def wire(points, color, seen=False, dashed=False):
        canvas.create_line(*points, fill=color if not run or seen else quiet, width=2 if seen else 1,
                           dash=(4, 3) if dashed else (), arrow="last", arrowshape=(6, 8, 3))
    for r,row in enumerate(ROWS):
        pairs = list(zip(range(4),range(1,5))) if r < 2 else list(zip(range(4,0,-1),range(3,-1,-1)))
        for a,b in pairs:
            sign = 1 if b>a else -1
            wire((x[a]+sign*half, row_y[r], x[b]-sign*half, row_y[r]), colors[r],
                 row[a] in active and row[b] in active, dashed=r==2 and a<=3)
    y0,y1,y2 = row_y
    # Control entry and fallbacks take separate tracks into the teacher lane.
    left = x[0]-half*.65
    control = (run or {}).get("route_kind") == "inkling_only"
    wire((left,y0+h,left,y1-h),NEURAL, control and "native" in active)
    canvas.create_text(left+5,65,anchor="w",text="bypass",fill=MUTED,font=(FONT,9))
    target = x[0]+half*.78
    rail = 67
    for i in (1,2,3):
        canvas.create_line(x[i],y0+h,x[i],rail,fill=quiet)
    wire((x[3],rail,target,rail,target,y1-h),NEURAL, False)
    if not control and "native" in active and ("admission" in active or "route" in active):
        source = x[2] if "admission" in active else x[1]
        wire((source, y0+h, source, rail, target, rail, target, y1-h), NEURAL, True)
    canvas.create_text((x[1]+x[3])/2,rail+1,anchor="n",text="Unresolved work → teacher",fill=MUTED,font=(FONT,9))
    wire((x[4],y1-h,x[4],y0+h),NEURAL,"reply" in active and "finish" in active)
    wire((x[4],y1+h,x[4],y2-h),OCHRE,"validation" in active,dashed=True)
    canvas.create_text(margin,137,anchor="w",text="Background consolidation",fill=PURPLE,font=(FONT,10,"bold"))
    canvas.create_text(x[3]+half,137,anchor="e",text="Validated learning",fill=OCHRE,font=(FONT,10,"bold"))
    for r,row in enumerate(ROWS):
        for i,key in enumerate(row):
            title, caption = BOXES[key]
            color, fill = colors[r], fills[r]
            if r==2 and i<=2:
                color, fill = PURPLE, "#f1edf5"
            seen = key in active
            if run and not seen:
                color, fill = "#718077", bg
            tag = "stage_" + key
            xx, yy = x[i], row_y[r]
            canvas.create_rectangle(xx-half, yy-h, xx+half, yy+h, fill=fill, outline=color,
                                    width=2 if seen else 1, tags=tag)
            canvas.create_text(xx, yy-7, text=title, font=(FONT,10,"bold"), fill=color, tags=tag)
            canvas.create_text(xx, yy+9, text=active.get(key, caption), fill=INK if seen else MUTED, font=(FONT,9),tags=tag)
            canvas.tag_bind(tag, "<Button-1>", lambda _, k=key: select(k))


def draw_explanation(canvas, width, trace, jump):
    """Draw only observed typed edges. A referenced clause can exist without a visit."""
    learned = trace.get("learned") or {}
    visited = set(trace.get("node_ids") or ())
    roots = set(trace.get("roots") or ())
    group_ids = [g.get("root") for g in trace.get("groups", ())]
    edges = trace.get("edges") or learned.get("typed_edges", ())
    ids = sorted(visited | set(learned.get("supported_node_ids", ())) | {n for a,b,_ in edges for n in (a,b)})
    if width < 80:
        return
    if not ids:
        canvas.create_text(width/2, 39, text="No complete learned explanation matched. Inkling handles this request.",
                           fill=MUTED, font=(FONT,11))
        return
    parents = {n: {a for a,b,_ in edges if b == n and a != n} for n in ids}
    levels = []
    placed = set()
    while len(placed) < len(ids):
        level = [n for n in ids if n not in placed and parents[n] <= placed]
        if not level:
            level = [n for n in ids if n not in placed]
        levels.append(level)
        placed.update(level)
    # Compress long graphs into the requested output groups; individual clauses remain inspectable.
    if len(ids)>24 or width/len(levels)<46 or max(map(len,levels))>6:
        groups = trace.get("groups", ())
        if not groups:
            canvas.create_text(width/2,39,text=f"{len(ids)} admitted clauses · {len(edges)} typed connections",
                               fill=INK,font=(FONT,11))
            return
        columns = min(3, len(groups))
        for k,g in enumerate(groups):
            x = width*((k % columns)+.5)/columns
            y = 26 + 32*(k//columns)
            tag = f"explanation_paragraph_{k+1}"
            canvas.create_text(x,y,text=f"Paragraph {k+1} · {len(g['node_ids'])} clauses",
                               fill=ANPM,font=(FONT,11,"bold"),tags=tag)
            canvas.tag_bind(tag,"<Button-1>",lambda _,i=k+1:jump(f"explanation_group_{i}"))
        return
    height = max(100, max(map(len,levels))*30+12)
    canvas.configure(height=height)
    col = (width - 16)/len(levels)
    half = min(76,col*.4)
    xy = {n:(8+col*(i+.5),height*(j+.5)/len(level)) for i,level in enumerate(levels) for j,n in enumerate(level)}
    for a,b,kind in edges:
        xa,ya=xy[a];xb,yb=xy[b]
        canvas.create_line(xa+half,ya,xb-half,yb,arrow="last",fill=MUTED,
                           dash=(3,3) if kind in (3,4) else (),width=1)
    for n in ids:
        x,y=xy[n]; tag=f"explanation_node_{n}"
        fill=ANPM if n in visited else "#fbf3e4" if learned else "#eef0ed"
        color="white" if n in visited else INK
        canvas.create_rectangle(x-half,y-11,x+half,y+11,fill=fill,outline=ANPM if n in roots else MUTED,tags=tag)
        text=f"Clause {n}"
        if n in group_ids:
            text+=f" · ¶{group_ids.index(n)+1}"
        canvas.create_text(x,y,text=text,width=2*half-2,fill=color,font=(FONT,9,"bold"),tags=tag)
        target=f"node_explanation_{n}" if n in visited else "explanation_validate" if learned else "plan"
        canvas.tag_bind(tag,"<Button-1>",lambda _,key=target:jump(key))



def update_live_explanation(run, stage):
    name = stage.get("name")
    fields = stage.get("details", {})
    if name == "explanation_lookup":
        run["explanation"] = {"state": "lookup", "roots": [], "groups": [], "node_ids": [], "edges": [], "labels": {}}
    trace = run.get("explanation")
    if trace is None:
        return
    if name == "admission":
        if fields.get("decision") in ("miss", "hit", "unavailable"):
            trace["state"] = fields["decision"]
        elif fields.get("decision") in ("admitted", "confirmed") and "supported_node_ids" in fields:
            trace["learned"] = fields
    if name == "bind":
        trace.update(roots=fields.get("requested_node_ids", []), topic=fields.get("topic"))
    elif name == "plan":
        trace["edges"] = fields.get("typed_edges", [])
    elif name.startswith("node_explanation_"):
        trace["node_ids"].append(fields["node_id"])
    elif name.startswith("explanation_group_"):
        trace["groups"].append({"root": fields["output_root"], "node_ids": fields["visited_nodes"], "text": fields["paragraph"]})
