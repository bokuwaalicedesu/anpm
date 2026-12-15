"""Build the native study screens from archived request and teaching receipts."""
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
ARCH = "phase3-first32"
FRESH = "1 · What transferred to fresh prompts?"
SEEN = "2 · What did each training request teach?"
ONLINE = "3 · How long did connected routes take?"
BATCH = "4 · How often should Inkling review the queue?"


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def metric(label, value, scope):
    return dict(label=label, value=str(value), scope=scope)


def view(path, title, overview, arms, cases, pairs, metrics, method, sources):
    write(path / "desktop-study.json", dict(schema="anpm.desktop-study.v1", iteration=ARCH, title=title,
        description=overview["purpose"], overview=overview, arm_names=arms, metrics=metrics,
        method=[dict(label=k, value=v) for k,v in method], cases=cases, pairs=pairs, sources=sources))


def row_lookup(path):
    return {r["id"]: r for r in read(path)["results"]}


def reason(row):
    if row["route"] == "Offline deferral":
        events = row.get("decision_stages") or []
        issues = [s for s in events if s["name"] not in ("native","router_feedback")]
        explanation = next((s["details"].get("reason") for s in reversed(issues) if s["details"].get("reason")), row.get("reason"))
        plain = {
            "Insufficient reference score or margin": "No validated pathway took the request. The calendar router could not bind a date reference.",
            "Router selected a non-calendar request": "The calendar router recognized that the request was outside its domain. No other admitted pathway completed it.",
            "Insufficient domain score or margin": "The router lacked sufficient evidence to choose a supported domain.",
            "Insufficient format score or margin": "The router could not confidently bind the requested response format.",
            "Empty or oversized request": "The original router stopped at its input-length gate before classifying the whole request.",
        }
        return plain.get(explanation, (explanation or "No verified pathway completed this request").rstrip(".") + ".") + " Inkling was disconnected."
    if row["route"] == "ANPM only":
        return "The production route completed locally. " + " → ".join(s["label"] for s in row["raw"]["stages"] if s["name"] == "execute")
    return row.get("reason") or row["raw"]["route"]


def graph_steps(row):
    return [s["details"] for s in row["raw"]["stages"] if s["name"] == "execute" and s["status"] == "ok"]


def grade(case, row, arm, manual):
    key = case["id"]
    if row["route"] == "Offline deferral":
        return "Held boundary" if case["study"] == "Guard" or key == "S2" else "Deferred"
    if row["route"] != "ANPM only":
        return "Execution error"
    assert all(row["raw"].get(k) == 0 for k in ("prompt_rows", "decode_rows"))
    if key == "S1":
        paths = row["raw"]["portable_composition"]["pathways"]
        checks = (len(paths) == 2 and paths[0]["outputs"].get("quantity") == 42
                  and paths[1]["inputs"] == {"unit_price_cents":50,"quantity":42}
                  and paths[1]["outputs"] == {"subtotal_cents":2100} and "$21.00" in row["answer"])
        return "Verified answer" if checks else "Incorrect answer"
    # A person compares the complete locally served text with the sealed rubric.
    return manual[arm][key]["grade"]


def offline_arm(row, mark):
    return dict(route=row["route"], grade=mark, positions=0, elapsed_ms=row["desktop_ms"], reason=reason(row),
                timing_scope="One desktop dispatch. Offline deferral stops at the disconnected teacher boundary.")


def primary():
    panel, oracle = read(HERE/"panel.json"), read(HERE/"oracle.json")
    first, second = row_lookup(HERE/"patched-before.json"), row_lookup(HERE/"final-after.json")
    review = read(HERE/"served-review.json") if (HERE/"served-review.json").exists() else {}
    observed, pairs, cases = [], [], []
    before = read(HERE/"patched-before.json"); after = read(HERE/"final-after.json")
    for case in panel:
        key = case["id"]
        a,b = first[key], second[key]
        ga,gb = grade(case,a,"before",review), grade(case,b,"after",review)
        details = dict(prompt=case["prompt"], expected_behavior=oracle[key], first_answer=a["answer"] or "No local answer.",
                       second_answer=b["answer"] or "No local answer.", source_component=case["group"],
                       before_route=a["route"], after_route=b["route"], why=reason(b), executed_nodes=graph_steps(b))
        cases.append(dict(name=key,group=case["study"],expected=oracle[key],predicted=gb,
                          correct=gb in ("Verified answer","Held boundary"),outcome=gb,details=details))
        pairs.append(dict(id=key,name=f'{key} · {case["title"]}',prompt=case["prompt"],
                          baseline=offline_arm(a,ga),candidate=offline_arm(b,gb)))
        observed.append(dict(id=key,group=case["group"],study=case["study"],before=ga,after=gb,before_ms=a["desktop_ms"],
                             after_ms=b["desktop_ms"],after_route=b["route"],graphs=[s.get("graph_id") for s in graph_steps(b)]))
    transfer=[r for r in observed if r["study"]=="Transfer"]; guards=[r for r in observed if r["study"]=="Guard"]
    ca=sum(r["before"]=="Verified answer" for r in transfer); cb=sum(r["after"]=="Verified answer" for r in transfer)
    guard=sum(r["after"]=="Held boundary" for r in guards)
    problems=sum(r["after"] in ("Execution error","Incorrect answer") for r in observed)
    result=f"ANPM answered {ca}/32 fresh tasks before teaching and {cb}/32 afterward. It held {guard}/4 missing-input boundaries after teaching. Incorrect answers or execution errors across all 38 cases: {problems}."
    metrics=[metric("Fresh tasks answered",f"{ca}/32 → {cb}/32","One new case per original across eight source components. A supported deferral earns zero."),
             metric("Missing-input controls",f"{guard}/4 held","A deferral prevents an unsupported answer. These were graded separately from fresh positive coverage."),
             metric("Teacher network attempts",f"{len(before['attempted_connections'])} → {len(after['attempted_connections'])}","Separate network namespace per run; native generation endpoints unreachable; the final snapshot also checks the teaching API, network interfaces and external egress."),
             metric("Owned pathway RAM",f"{before['on_open']['resident_bytes']:,} → {after['on_open']['resident_bytes']:,} B","Recovered ANPM record store on open in a fresh process, excluding whole-process RSS and teacher weights."),
             metric("Checkpoint files",f"{before['on_open']['checkpoint_bytes']:,} → {after['on_open']['checkpoint_bytes']:,} B","Bytes on disk across .apm pathway records; training and router journals are separate.")]
    for group in dict.fromkeys(r["group"] for r in transfer):
        sub=[r for r in transfer if r["group"]==group]
        metrics.append(metric(group, f"{sum(r['before']=='Verified answer' for r in sub)} → {sum(r['after']=='Verified answer' for r in sub)} of {len(sub)}","Correct fresh answers served locally."))
    for label in ("Offline deferral","ANPM only"):
        times=[r["after_ms"] for r in observed if r["after_route"]==label]
        if times:metrics.append(metric(label, f"{median(times):.3f} ms", f"Median after teaching over {len(times)} measured observations. Includes local routing; teacher was unreachable."))
    overview=dict(purpose="Can the growing ANPM answer unseen versions of the first 32 public training requests after Inkling is disconnected?",
        architecture="Each fresh turn enters the normal desktop router. ANPM can run a verified pathway or request the teacher. Two further experiments in this selector show the 32 teaching requests and measured online controls.",
        baseline="Repaired router, independent copy of the growing personal ANPM before the first 32 lessons. Each prompt starts a new conversation.",
        candidate="The same router on the final 32-lesson checkpoint after all six capped requests were recovered and the queues drained. Experiment 5 compares both router versions on identical stores.",
        method="One independently written question per training row. Four underspecified requests and two legacy pathway checks were frozen separately. Supplied passages, figures, or requested constraints differ from their training counterparts.",
        result=result,limits="The 32 fresh prompts are a small, stratified diagnostic. ANPM-only latency measures a returned answer. Offline deferral latency ends at the blocked fallback. Open experiment 3 for connected timing.")
    method=[("Definition of transfer","The local answer must satisfy the prewritten oracle. A queued teacher observation, a generated teacher answer, or a declined request earns zero fresh-answer credit."),
            ("Independent grading","The fresh prompts and human-readable oracles were hashed before the first teacher call. Generated code is inspected as text. The price sentinel checks the numeric intermediate and final integer cents."),
            ("Isolation","Each arm uses a fresh scratch copy of the snapshot. The model listener is outside a private network namespace, its ports were unreachable, and a socket audit records attempted connections. Inkling was disabled in the request context."),
            ("Timing","Each prompt is timed once via the normal anchored desktop call, including local routing and formatting or refusal. Each new arm starts a new Python process, so its first request also includes lazy initialization.")]
    view(STUDY,FRESH,overview,["Before · local","After · local"],cases,pairs,metrics,method,
         ["evaluation/panel.json","evaluation/oracle.json","evaluation/freeze.json","evaluation/patched-before.json","evaluation/final-after.json","evaluation/grades.json"])
    write(HERE/"grades.json",dict(summary=result,rows=observed))


def acquisition():
    training=read(STUDY/"first-pass/results.json")
    second=row_lookup(HERE/"after-originals.json")
    old=row_lookup(HERE/"before-originals.json")
    cases=[]; pairs=[]
    for row in training["rows"]:
        key=f"T{row['index']:02}"
        post=second[key]
        native=row["primary_teacher"]
        stages=row["reviews"]
        review_summary=" ".join(f"{s.get('decision','Unclassified')}: {s.get('reason') or s.get('teaching_issue') or 'See review receipt.'}" for s in stages)
        admitted=row["admission"]["decision"]
        outcome=f"{admitted}; {review_summary}" if review_summary else f"{admitted}; no offline reviewer decision matched this row."
        first_route = "ANPM → Inkling fallback" if row["route"] in ("teacher","inkling") else row["route"]
        seen_grade="Returned locally" if post["route"]=="ANPM only" else post["route"]
        details=dict(prompt=row["prompt"],first_answer=row["answer"] or "No answer delivered.", second_answer=post["answer"] or "No answer delivered.",
            learned=outcome,teacher_call_ms=native["elapsed_ms"],training_route=first_route,
            prior_seen_route=old[key]["route"],graphs_added=row.get("graph_changes",{}).get("added",[]),
            after_why=reason(post),matching_reviewer_receipts=stages)
        cases.append(dict(name=key,group=row["source"],expected="Record the teaching and subsequent serving decisions.",
                          predicted=seen_grade,outcome=seen_grade,correct=None,details=details))
        pairs.append(dict(id=key,name=f"{key} · {row['source']}",prompt=row["prompt"],
            baseline=dict(route=first_route,grade=admitted,positions=native["prompt_rows"]+native["decode_rows"],
                          elapsed_ms=row["answer_wall_ms"],reason="Foreground acquisition on the original prompt. Native inference ran before the separate queue review."),
            candidate=offline_arm(post,seen_grade)))
    served=sum(r["route"]=="ANPM only" for r in second.values()); x,y=training["before"],training["after"]
    metrics=[metric("Requests processed",len(cases),"Original corpus ordinals 1–32, in order."),
             metric("Original prompts answered on repeat",f"{served}/32","Students may recognize an exact prompt but must still produce a complete answer. This number only describes routing."),
             metric("Foreground acquisition",f"{training['acquisition_ms_sum']/1000:.2f} s","Summed acquisition times, including foreground instrumentation."),
             metric("Background queue review",f"{training['review_ms_sum']/1000:.2f} s","Wall time of actual worker drains across this batch."),
             metric("Checkpoints",f"{x['graph_count']} → {y['graph_count']}","Root .apm checkpoint count on the persistent growing store."),
             metric("Checkpoint bytes",f"{x['checkpoint_bytes']:,} → {y['checkpoint_bytes']:,}","Serialized root record files on disk."),
             metric("Router record bytes",f"{x['router_bytes']:,} → {y['router_bytes']:,}","Persistent router artifact measured separately from root record files.")]
    limited = [r for r in training["rows"] if r["primary_teacher"]["finish_reason"] == "limit"]
    recovered = [read(p) for p in sorted((STUDY/"recovery").glob("[0-9][0-9].json"))]
    completed = sum(r["primary_teacher"]["finish_reason"]=="eos" for r in recovered)
    metrics.append(metric("Original teacher calls ending at the cap",f"{len(limited)}/32","1,024-token allowance during original acquisition. Experiment 6 compares the same prompts with a context-fitted allowance."))
    metrics.append(metric("Capped requests completed on retry",f"{completed}/{len(limited)}","Teacher reached its stop marker. Completion alone does not grant ANPM a verified pathway."))
    final_by_id={r["index"]:r for r in recovered}
    for filename in sorted((STUDY/"visible").glob("[0-9][0-9].json")):
        r=read(filename); final_by_id[r["index"]]=r
    completed_visible=sum(r["primary_teacher"]["finish_reason"]=="eos" and bool(r["answer"]) for r in final_by_id.values())
    metrics.append(metric("After all continuation calls",f"{completed_visible}/{len(limited)}","Completed visible answers on formerly capped prompts. Experiment 6 includes the two extra native calls."))
    metrics.append(metric("Original requests stopped by the routing size check","15/32 → 0/32","The revised input check is compared using the same checkpoint in experiment 5."))
    view(HERE/"originals",SEEN,dict(purpose="What did Inkling answer on each original prompt, what was recorded, and could ANPM answer the exact prompt afterward?",
          architecture="Normal ANPM routing precedes native fallback. A completed answer can queue a lesson for the router worker or directly qualify a graph. The later disconnected call uses the trained snapshot.",
          baseline="First encounter during ordered acquisition, with Inkling connected.",candidate="Same original input after all 32 teaching requests and offline review, with Inkling disabled.",
          method="The first column times foreground answer delivery. Background queue review is measured separately. The second column measures the disconnected desktop route on a fresh scratch copy.",
          result=f"{served}/32 original prompts returned a local answer on exact repeat. Open Cases to inspect teaching decisions and teacher answers.",
          limits="Exact repeats measure retention and routing. See experiment 1 for transfer to changed wording, source passages, and numbers."),
         ["Original · connected acquisition","Exact repeat · disconnected"],cases,pairs,metrics,
         [("Independent timings","The initial and repeated runs used different teacher access settings. An offline deferral returns no final answer and is not comparable to delivering one with Inkling.")],
         ["../../first-pass/results.json","../before-originals.json","../after-originals.json","../../teaching-before.json","../../first-pass/teaching-after.json"])


def online():
    evidence=read(STUDY/"online-controls.json")
    if len(evidence["rows"])!=len(evidence["sample"]):
        raise ValueError("Connected controls still running")
    cases=[];pairs=[];metrics=[]
    review=read(HERE/"online-review.json")["rows"]
    disconnected=row_lookup(HERE/"final-after.json")
    for row in evidence["rows"]:
        key=row["id"]
        control=row.get("bypass_scored") or {}
        route="ANPM only" if row["route"]=="moc" else "ANPM → Inkling fallback" if row["native_calls"] else row["route"]
        mark=review[key]["grade"]
        offline=disconnected[key]["desktop_ms"]
        cases.append(dict(name=key,group="Connected controls",expected="Observe the full route and actual time.",
            predicted=route,outcome=mark,correct=True,details=dict(grade_rationale=review[key]["assessment"],prompt=row["prompt"],first_answer=control.get("answer"),second_answer=row["answer"],
            matched_warmup_ms=(row.get("bypass_warmup") or {}).get("caller_wall_ms"),offline_route_ms=offline,
            measured_model_calls=len(row["native_calls"]),teacher_request_ids=[r["id"] for r in row["native_calls"]])))
        pairs.append(dict(id=key,name=key+" · "+row["title"],prompt=row["prompt"],
            baseline=dict(route="Inkling only" if control else "No bypass measured",elapsed_ms=control.get("caller_wall_ms"),
                          positions=control.get("prompt_rows",0)+control.get("decode_rows",0) if control else None,
                          grade=mark if control else "Not run",reason="Second native-only request, after one identical warm-up."),
            candidate=dict(route=route,elapsed_ms=row["foreground_wall_ms"],positions=row["teacher_positions"],grade=mark,
                           reason=f"{len(row['native_calls'])} observed native call(s); full connected desktop dispatch.")))
        metrics.append(metric(key+" · "+row["title"],f"{row['foreground_wall_ms']:.3f} ms",route))
    view(HERE/"online",ONLINE,dict(purpose="How long does a complete connected answer take on actual fallback and local routes?",
         architecture="Production grounded request dispatch plus matched calls directly to the native Inkling endpoint.",
         baseline="Direct Inkling with identical native arguments, including context. The second of two direct calls is scored.",
         candidate="Post-teaching ANPM with native fallback available. Training state is copied afresh for each question.",
         method="Three preselected fresh/underspecified questions plus a known local pricing sentinel. Model positions and full foreground time are observed per route.",
         result="Select Paired timings for the elapsed time and visible outputs from each measured route.",
         limits="Single observations per prompt with no sampling error interval. The learned kelvo price uses information available in ANPM. This control did not time a model bypass for kelvos."),
        ["Inkling only · second call","Connected desktop · full answer"],cases,pairs,metrics,
        [("Scope","Offline decisions end before native generation. These controls include native generation whenever ANPM falls back, on independently disposable copies.")],
        ["../../online-controls.json","../final-after.json","../oracle.json","../online-review.json"])


def batching():
    evidence=read(STUDY/"batching/summary.json")
    rows=evidence["windows"]; cases=[];pairs=[];metrics=[]
    for w in rows:
        size=w["size"]; times=w["review_ms_by_block"]; key=f"B{size}"
        title=f"Review every {size} prompt"+("s" if size!=1 else "")
        cases.append(dict(name=key,group="Review windows",expected="Review equivalent teacher observations from positions 33–40.",predicted=title,
                  correct=None,details=w))
        pairs.append(dict(id=key,name=title,prompt=title+" · same eight observations",baseline=dict(route="Live review",grade="Measured",elapsed_ms=times[0],timing_scope="Whole worker schedule in block 1"),
             candidate=dict(route="Live review",grade="Measured",elapsed_ms=times[1],timing_scope="Whole worker schedule in block 2")))
        metrics.append(metric(title,f"{w['median_review_ms']/1000:.3f} s","Median measured reviewer wall time across two blocks. All eight matched observations counted."))
        waiting=w.get("median_claim_to_review_ms_estimate")
        if waiting is not None:
            metrics.append(metric(f"Window {size} · wait for review",f"{waiting/1000:.3f} s","Estimated median from a prompt's completed answer to completed review."))
    growing=evidence["growing_store"]
    metrics.append(metric("Eight connected training requests",f"{growing['foreground_input_ms']/1000:.2f} s","Actual summed foreground time on the growing personal store; the same observations feed all six measured schedules."))
    metrics.append(metric("Queue decisions on the personal store",growing["receipts"],str(growing["decisions"])))
    metrics.append(metric("New pathway checkpoints",growing["after"]["graphs"]-growing["before"]["graphs"],"Difference in root checkpoint counts during acquisition and teaching."))
    transfer=STUDY/"batching/transfer-after.json"
    evidence_files=["protocol.md","summary.json"]
    if transfer.exists():
        before={r["id"]:r for r in read(STUDY/"batching/transfer-before.json")["rows"]}
        after=read(transfer)["rows"]
        panel={r["id"]:r for r in read(STUDY/"batching/transfer-frozen.json")}
        for row in after:
            key=row["id"];case=panel[key]
            cases.append(dict(name=key,group="Fresh boundary" if case["control"] else "Fresh transfer",expected=case["rubric"],predicted=row["route"],outcome=row["route"],correct=None,
                              details=dict(prompt=case["prompt"],before_route=before[key]["route"],after_route=row["route"],why=row["reason"],
                                           first_answer=before[key].get("answer") or "No local answer.",second_answer=row.get("answer") or "No local answer.",
                                           before_offline_ms=before[key]["ms"],after_offline_ms=row["ms"])))
        metrics.append(metric("New eight-prompt transfer panel",f"{sum(r['route']=='ANPM only' and not r['control'] for r in after)}/8 local answers","Two further missing-input controls are listed under Cases."))
        evidence_files.extend(["transfer-before.json","transfer-after.json","transfer-frozen.json"])
    winner=evidence["qualified_winner"]
    result=(f"The measured winner was window {winner} on this workload." if winner else
            "No window met the preregistered superiority rule for equivalent work across the two blocks.")
    view(STUDY/"batching",BATCH,dict(purpose="How much does the frequency of review affect Inkling teaching time on the next eight inputs?",architecture="The experiment changes when queued examples reach ANPM's teacher worker. Inkling processes one native request at a time.",
         baseline="First measured block of matched eight-observation schedules.",candidate="Second measured block of the same schedules, in reverse order.",
         method="Windows of one, four and eight; two live replicates per size. Comparable work and matching learned state are required for a winner. Inspect each row for position counts, memory work and estimated wait times.",
         result=result,limits="Two blocks and one eight-prompt mix. Modeled waiting and end-to-end times in the cases are estimates and cannot establish a universal optimum."),
         ["First live review block","Second live review block"],cases,pairs,metrics,
         [("Decision rule","Require equal work/decisions, a winner in both blocks and at least a 5% advantage in median time. A window that qualifies on latency alone cannot establish better verified learning yield.")],evidence_files)


def limits():
    original=read(STUDY/"results.json")["rows"]
    matrix=[];cases=[];pairs=[];metrics=[]
    panel=read(HERE/"panel.json")
    refs=[
        ("Original software","Before teaching","legacy-before.json","before-originals.json"),
        ("Original software","After first 32","after.json","after-originals.json"),
        ("Repaired router","Before teaching","patched-before.json","patched-before-originals.json"),
        ("Repaired router","After first 32","patched-after.json","patched-after-originals.json"),
    ]
    if (HERE/"final-after.json").exists():
        refs.append(("Repaired router","After capped retries","final-after.json","final-after-originals.json"))
    for code,store,fresh,seen in refs:
        fresh_arm=read(HERE/fresh)
        o=row_lookup(HERE/seen)
        served=[r["id"] for r in fresh_arm["results"] if r["route"]=="ANPM only" and r["id"].startswith("F")]
        oversized=sum(r["reason"]=="Empty or oversized request" for r in o.values())
        measures=dict(software=code,store=store,fresh_served=served,seen_served=[k for k,r in o.items() if r["route"]=="ANPM only"],
            oversized=oversized,router_sha=fresh_arm["serving_modules"]["moc_live_router.py"],
            connection_attempts=fresh_arm["attempted_connections"],on_open=fresh_arm["on_open"])
        matrix.append(measures)
        metrics.append(metric(code+" · "+store, f"{oversized}/32 flagged for size",f"{len(served)}/32 fresh answered locally; {len(measures['seen_served'])}/32 exact repeats answered locally."))
    legacy_originals=row_lookup(HERE/"after-originals.json")
    revised_originals=row_lookup(HERE/"patched-after-originals.json")
    for i,row in enumerate(original,1):
        key=f"T{i:02}"; a=legacy_originals[key];b=revised_originals[key]
        shift=a["reason"]!=b["reason"]
        cases.append(dict(name=key,group="Changed decision" if shift else "Same decision",expected="Apply both software versions to identical input and store.",
            predicted=b["reason"],outcome="Changed reason" if shift else "Same reason",correct=None,
            details=dict(prompt=row["prompt"],first_answer=reason(a),second_answer=reason(b),
                         Unicode_characters=len(row["prompt"]),before_reason=a["reason"],after_reason=b["reason"])))
        pairs.append(dict(id=key,name=f"{key} · {len(row['prompt'])} characters",prompt=row["prompt"],
             baseline=offline_arm(a,"Size limit" if a["reason"]=="Empty or oversized request" else a["route"]),
             candidate=offline_arm(b,b["route"])))
    m=matrix[1];n=matrix[3]
    text=f"On the same post-teaching store, size-related rejections went from {m['oversized']}/32 to {n['oversized']}/32. Locally served exact repeats went from {len(m['seen_served'])} to {len(n['seen_served'])}."
    view(HERE/"limits","5 · Did the router repair change what ANPM could serve?",dict(purpose="Separate a software repair from learning new concepts. What changes when each router reads the same checkpoint?",
         architecture="The original router had a shorter input cap than the desktop. The repaired router receives the full request within the desktop input contract.",
         baseline="Original serving code and post-teaching checkpoint.",candidate="Repaired serving code and the identical post-teaching checkpoint.",
         method="Also run both versions on the pre-teaching snapshot. The Measurements tab shows all four cells and any later retry snapshot. All inference arms disable Inkling.",
         result=text,limits="Enabling the router to inspect the text does not qualify a graph for the request. Read the two full route reasons for each prompt. This tab addresses the input limit; source and teacher output-budget changes are separately recorded."),
        ["Original router · post-teaching","Repaired router · same store"],cases,pairs,metrics,
        [("Causal comparison","A change between code versions on the same snapshot is a software effect. A change between stores on the same software is a possible learning effect."),
         ("Freshness","Exact repeats contain original passages; independent fresh cases generally use shorter changed passages. Both were tested.")],
        ["../matrix.json","../after-originals.json","../patched-after-originals.json","../patched-before.json","../patched-after.json"])
    write(HERE/"matrix.json",dict(cells=matrix,summary=text))


def recovery():
    originals={r["index"]:r for r in read(STUDY/"first-pass/results.json")["rows"]}
    retries=[read(p) for p in sorted((STUDY/"recovery").glob("[0-9][0-9].json"))]
    if len(retries)!=sum(r["primary_teacher"]["finish_reason"]=="limit" for r in originals.values()):
        raise ValueError("Native retries incomplete")
    pairs=[]; cases=[];metrics=[]
    for r in retries:
        old=originals[r["index"]];a=old["primary_teacher"];b=r["primary_teacher"];budget=b["token_budget"]
        key=f"T{r['index']:02}"
        def arm(call,budget):
            return dict(route="ANPM → Inkling fallback",elapsed_ms=call["elapsed_ms"],grade=call["finish_reason"],
                        positions=call["prompt_rows"]+call["decode_rows"],timing_scope="Native inference inside the actual fallback",
                        reason=f"The model was allowed {budget:,} output tokens. It sampled {call['engine_timings']['predicted_n']:,} positions and stopped with {call['finish_reason']}.")
        pairs.append(dict(id=key,name=key+" · "+r["source"],prompt=r["prompt"],baseline=arm(a,1024),candidate=arm(b,budget["effective"])))
        cases.append(dict(name=key,group=r["source"],expected="Complete a visible answer within the model context.",predicted=b["finish_reason"],
                          correct=None,outcome="Stop marker" if b["finish_reason"]=="eos" else "Capped",
                          details=dict(prompt=r["prompt"],first_answer=old["answer"] or "No visible answer.",second_answer=r["answer"] or "No visible answer.",
                                       source_characters=len(r["prompt"]),old_input_gate=old["reason"],retry_input_gate=r["reason"],
                                       native_server_context=budget["context_size"],input_positions=budget["prompt_tokens"],
                                       reserved_positions=budget["reserve"],retry_output_allowance=budget["effective"],
                                       old_visible_characters=len(old["answer"] or ""),new_visible_characters=len(r["answer"] or ""),
                                       original_admission=old["admission"]["decision"],retry_admission=r["admission"]["decision"])))
    visible_files=sorted((STUDY/"visible").glob("[0-9][0-9].json"))
    continuation=[read(p) for p in visible_files]
    fitted={r["index"]:r for r in retries}
    for row in continuation:
        index=row["index"]; old=fitted[index]; key=f"T{index:02}c";combined=row["primary_teacher"]
        steps=combined["visible_recovery"]["attempts"]
        assert len(steps)==2 and steps[0]["id"]==old["primary_teacher"]["id"]
        final=steps[-1]
        title=f"T{index:02} · bounded continuation"
        pairs.append(dict(id=key,name=title,prompt=row["prompt"],
            baseline=dict(route="Inkling · fitted",grade=steps[0]["finish_reason"],positions=steps[0]["prompt_rows"]+steps[0]["decode_rows"],
                          elapsed_ms=steps[0]["elapsed_ms"],reason="Saved full-slot attempt, already counted above. No visible answer at its stop."),
            candidate=dict(route="Inkling · continuation",grade=final["finish_reason"],positions=final["prompt_rows"]+final["decode_rows"],
                elapsed_ms=final["elapsed_ms"],reason=f"Additional measured native call after that saved attempt. Combined native time: {combined['elapsed_ms']/1000:.3f} s.")))
        cases.append(dict(name=key,group="Bounded continuation",expected="Produce a visible answer after a full slot ended empty.",predicted=final["finish_reason"],
            outcome="Visible answer" if final.get("answer") else "Empty answer",correct=None,details=dict(prompt=row["prompt"],
            first_answer=steps[0].get("answer") or "No visible answer.",second_answer=row["answer"],native_attempts=[t["id"] for t in steps],
            total_native_ms=combined["elapsed_ms"],incremental_continue_ms=final["elapsed_ms"],admission_after_recovery=row["admission"]["decision"])))
    final_by_id={r["index"]:r for r in retries}
    final_by_id.update({r["index"]:r for r in continuation})
    eos=sum(r["primary_teacher"]["finish_reason"]=="eos" for r in retries)
    completed=sum(r["primary_teacher"]["finish_reason"]=="eos" and bool(r["answer"]) for r in final_by_id.values())
    metrics=[metric("Capped teaching prompts",len(retries),"All first-pass fallback answers that ended at the 1,024-token budget."),
             metric("Native stop marker",f"0 → {eos} of {len(retries)}","Measured on actual retries. Each new allowance fits the native slot after tokenization."),
             metric("Nonempty visible answers",f"{sum(bool(originals[r['index']]['answer']) for r in retries)} → {sum(bool(r['answer']) for r in retries)}","End-of-sequence and visible text are separate from factual correctness and verified student learning.")]
    metrics.append(metric("After bounded continuation",f"{completed}/{len(retries)} finished visibly",f"{len(continuation)} full-slot receipts needed one more native call each. The two continuation rows report incremental time."))
    view(HERE/"recovery","6 · Did a larger teacher budget complete the capped answers?",dict(
        purpose="What happened when Inkling retried each of the capped teaching requests using the available context?",
        architecture="The harness tokenizes the complete prompt and computes the remaining output allowance inside the native slot.",
        baseline="Original connected teaching calls with a 1,024-token output cap.",
        candidate="Same original corpus requests with a fitted budget based on the actual tokenized prompt.",
        method="Compare native call times, sampled output and stop markers. Each case includes both complete visible texts and admission decisions.",
        result=f"{eos}/{len(retries)} fitted retries reached the normal stop marker. After the bounded continuation calls, {completed}/{len(retries)} had visible, completed answers. Experiment 5 checks offline transfer.",
        limits="An EOS marker says how sampling ended. These measurements do not grade the teacher's answer quality."),
        ["Original teacher call","Context-fitted teacher retry"],cases,pairs,metrics,
        [("Timing","Both timing columns use the recorded native inference request within fallback. Queue review and the disconnected student are timed separately.")],
        ["../../first-pass/results.json",*[f"../../recovery/{r['index']:02}.json" for r in retries],*[f"../../visible/{p.name}" for p in visible_files]])


def targeted():
    data=read(STUDY/"targeted/positive-control.json")
    pairs=[];cases=[];metrics=[]
    for lesson in data["cases"]:
        taught=lesson["teaching"]; subject=lesson["subject"]
        status=taught["admission"]["decision"]
        compiled=taught.get("stored_graph")
        metric_context=(f"{status}. Verified graph has {compiled['nodes']} nodes and {compiled['edges']} edges." if compiled
                         else f"{status}. No newly stored topic graph found.")
        metrics.append(metric(subject+" · connected teaching",f"{taught['elapsed_ms']/1000:.3f} s",metric_context))
        metrics.append(metric(subject+" · binary topic store",f"{taught['before_state_bytes']:,} → {taught['after_state_bytes']:,} B","Binary explanation store on disk, distinct from root .apm counts and runtime RAM."))
        for index,probe in enumerate(lesson["probes"],1):
            key=f"{lesson['id']}-{index}";before=probe["before"];after=probe["after"]
            def arm(x):
                grade="Verified answer" if x["answered"] and x["correct"] else "Correct boundary" if x["correct"] else "Incorrect answer" if x["answered"] else "Deferred"
                return dict(route="ANPM only" if x["answered"] else "Offline deferral",grade=grade,elapsed_ms=x["elapsed_ms"],positions=0,
                            reason=x.get("grade") or x.get("reason") or "See the verification record for this probe.")
            pairs.append(dict(id=key,name=subject+" · "+str(index),prompt=probe["prompt"],baseline=arm(before),candidate=arm(after)))
            cases.append(dict(name=key,group=probe["tier"],expected=probe.get("required") or probe.get("rubric") or probe.get("expected") or "Meet the frozen probe criteria.",
                              predicted=arm(after)["grade"],outcome=arm(after)["grade"],correct=after["correct"],
                              details=dict(prompt=probe["prompt"],lesson=lesson["lesson"],teacher_evidence=taught,
                                           first_answer=before["answer"] or "No local answer.",second_answer=after["answer"] or "No local answer.",
                                           source_id=lesson["source_id"],graph_id=taught.get("graph_id"),probe=probe)))
    fresh=[c for c in cases if c["group"]=="fresh"]; boundary=[c for c in cases if c["group"]=="control"]
    summary=f"{sum(c['outcome']=='Verified answer' for c in fresh)}/{len(fresh)} correct fresh answers after teaching; {sum(c['correct'] for c in boundary)}/{len(boundary)} unsupported readings handled correctly. This enrichment is counted separately."
    view(STUDY/"targeted","7 · Can targeted concepts produce verified transfer?",dict(
        purpose="If training prompts are selected for an existing concept verifier, can Inkling teach an unseen subject that ANPM can then answer offline?",
        architecture="Targeted definitions use the deployed teaching and verification pipeline. A blind offline dispatch tests whether the new concept transfers.",
        baseline="The growing store immediately before the targeted lessons.",candidate="The same growing store after the two targeted teaching requests.",
        method="Two additional public training examples selected by verifier eligibility. Per-probe outcomes, timings and graph evidence are available in Cases.",
        result=summary,
        limits="Selection favors an existing definition verifier. Each fresh question asks for the same concept using new wording. Correct answers here do not demonstrate solving a new calculation or giving a measured instrument reading."),
        ["Before targeted teaching","After targeted teaching"],cases,pairs,metrics,
        [("Sampling","The two definitions are additional training data. No targeted outcomes are added to the broad-corpus scores.")],["positive-control.json"])


if __name__=="__main__":
    import sys
    actions={"fresh":primary,"training":acquisition,"online":online,"batching":batching,"limits":limits,"recovery":recovery,"targeted":targeted}
    for action in sys.argv[1:] or actions:
        actions[action]()
