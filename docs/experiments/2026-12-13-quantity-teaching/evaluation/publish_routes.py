"""Show actual native control times independently from disconnected routing tests."""
from publish import HERE, STUDY, load, make_manifest

def online():
    record=load(STUDY/"online.json")
    if not record.get("rows"): return
    seen=[]
    pairs=[]
    for r in record["rows"]:
        first,second=r["teacher_answer"],r["answer"]
        case=dict(name=r["id"],group="Connected route timing",expected="Compare answers and native positions",predicted=r.get("route","ANPM"),outcome="Measured",
                  details=dict(prompt=r["prompt"],first_answer=first,second_answer=second,
                      inkling_only_scored_ms=r["bypass_ms"],
                      measured_anpm_fallback_ms=r.get("fallback_ms"),local_first_dispatch_ms=r["anpm_ms"],
                      local_warm_7_median_ms=r.get("anpm_warm_median_ms")))
        seen.append(case)
        pairs.append(dict(id=r["id"],name=r.get("title",r["id"]),prompt=r["prompt"],
             baseline=dict(route="Inkling only",elapsed_ms=r["bypass_ms"],grade="Measured",timing_scope="Scored direct native control, after a prior identical warm-up."),
             candidate=dict(route=r.get("route","ANPM only"),elapsed_ms=r["anpm_ms"],grade="Measured",timing_scope=f"First local dispatch after opening the store in a new process. Median of seven further warm requests: {r['anpm_warm_median_ms']:.3f} ms.")))
    overview=dict(purpose="How much time does the learned route take compared with generating a fresh answer with native Inkling?",
        architecture="Use the ordinary ANPM entry point and a separate direct model control on the same question.",
        baseline="Inkling only. Warm the identical input once, then score the independent second call.",
        candidate="ANPM after verified learning. See the actual route and both visible answers in Paired timings.",
        method="Timing includes the complete request for each route. The before/after transfer panel tests capability separately.",
        result=" · ".join(f"{r['id']}: Inkling alone {r['bypass_ms']/1000:.3f} s, fallback {r['fallback_ms']/1000:.3f} s, warm ANPM {r['anpm_warm_median_ms']:.3f} ms" for r in record["rows"]),
        limits="Observed times are single samples on this GPU. Offline deferrals have a different timing scope.")
    path=HERE/"connected";path.mkdir(exist_ok=True)
    make_manifest(path/"desktop-study.json","Inkling alone and the connected ANPM route",overview,seen,pairs,
        [("Timed requests",len(pairs),"Connected production routes")]+[
            (r["id"]+" · ANPM fallback",f"{r['fallback_ms']/1000:.3f} s","Includes the route decision and generated answer")
            for r in record["rows"] if isinstance(r.get("fallback_ms"),(int,float))],[("Inspect", "Select a row to see the prompt and the two visible outputs.")],
        ["../../online.json"],["Inkling only","ANPM enabled"])

def continued():
    data=load(STUDY/"continued/results.json")
    if not data.get("rows"):return
    cases=[]; pairs=[]
    for j,r in enumerate(data["rows"]):
        key=str(r.get("ordinal",41+j))
        decisions=[i for batch in r.get("reviews",[]) for i in batch.get("items",[])]
        reasons=[f"{v.get('decision','Recorded')} · {v.get('reason','')}" for v in decisions]
        summary="\n".join(reasons) or "No pending reviews."
        route="ANPM → Inkling fallback" if r.get("route")=="inkling" else "ANPM only" if r.get("route")=="moc" else r.get("route","Unknown")
        cases.append(dict(name=key,group=r.get("source","Additional corpus input"),expected="Observe and verify an ordinary teaching request",
                          predicted=route,outcome="Completed" if r.get("finish")=="eos" else "Recorded",
                          details=dict(prompt=r["prompt"],first_answer=r.get("answer"),second_answer=summary,admission=r.get("admission"),native_positions=r.get("positions"))))
        pairs.append(dict(id=key,name=key+" · "+r.get("source","Corpus request"),prompt=r["prompt"],
                   baseline=dict(route=route,elapsed_ms=r["answer_ms"],grade=r.get("finish") or "Recorded",timing_scope="One measured public request, from routing until the response was returned."),
                   candidate=dict(route="Teaching queue",elapsed_ms=r["review_ms"],grade="Reviewed",timing_scope="Observed teaching time following the answer; the two columns are stages of the same request.",reason=summary)))
    overview=dict(purpose="What happened as the same ANPM continued training on the next eight corpus requests?",
        architecture="Keep growing the same personal store through ordinary native teaching and verification.",
        baseline="The first 32 and the earlier eight scheduling requests are documented in iteration 27.",
        candidate="Each fresh training turn can add a background teaching job. The paired table separates time to answer from time spent reviewing the lesson.",
        method="These are additional training inputs. Their teacher answers and discoveries do not contribute to the independent transfer score.",
        result=f"{len(cases)} additional requests are archived here.",
        limits="This consecutive batch describes the current corpus intake and is too small for a corpus-wide coverage estimate.")
    metrics=[("Additional source requests",len(cases),"Training intake")]
    evidence=["results.json"]
    before_file=STUDY/"continued/before.json"; after_file=STUDY/"continued/after.json"
    if after_file.exists():
        before={(r["group"],r["ordinal"]):r for r in load(before_file)["rows"]}
        after=load(after_file)["rows"]
        for kind in ("fresh","original"):
            subset=[r for r in after if r["group"]==kind]
            answered=sum(r["status"]=="local" for r in subset)
            metrics.append((f"Disconnected · {kind}",f"{answered}/{len(subset)}","Requests answered locally; see Cases for individual answers."))
        for r in after:
            b=before[(r["group"],r["ordinal"])]
            cases.append(dict(name=f"{r['group']} {r['ordinal']}",group="Disconnected · "+r["group"],expected="Check independent execution after teaching",
                predicted=r["status"],outcome=r["status"],details=dict(prompt=r["prompt"],before_ms=b["ms"],after_ms=r["ms"],before_answer=b["answer"],
                    after_answer=r["answer"],before_reason=b["reason"],after_reason=r["reason"])))
        evidence.extend(["before.json","after.json"])
    make_manifest(STUDY/"continued/desktop-study.json","Continued public corpus teaching",overview,cases,pairs,
                  metrics,[("Separate cohort","This table is not part of the sealed numerical transfer test.")],evidence,["Foreground answer","Teaching review"])

if __name__=="__main__":
    if (STUDY/"online.json").is_file():online()
    if (STUDY/"continued/results.json").is_file():continued()

def lesson():
    record=load(STUDY/"lesson.json")
    if not record.get("reviewed"): return
    promotion=load(STUDY/"promotion.json")
    r=record["reviewed"][0]
    g=r["graph"];checks=r["qualification"]
    rows=[]
    for i,node in enumerate(g["nodes"]):
        rows.append(dict(name=f"Node {i}",group="Learned graph",expected="Numerical node",predicted=node["op"],outcome="Stored",
                         details=dict(node=i,operation=node["op"],ordered_inputs=node["inputs"],is_output=i==g["output"])))
    for i,probe in enumerate(r["quantity_probes"],1):
        rows.append(dict(name=f"Call {i}",group="Qualification",expected="Complete teacher observation",predicted=probe["finish_reason"],
                  outcome="Recorded",details=dict(teacher_id=probe["id"],output=probe["answer"],model=probe.get("model"),
                    duration_ms=probe.get("elapsed_ms"),prompt_positions=probe.get("prompt_rows"),decode_positions=probe.get("decode_rows"))))
    overview=dict(purpose="What did the teacher actually supply and why did ANPM admit it?",
        architecture="The binder supplies three input roles. Inkling proposes the relations between them. ANPM compiles that expression to ordered graph operations after checking the equation, input types and counterfactual teacher answers.",
        baseline="The previous study saved a correct teacher answer and a basic-math nomination. Its original verifier could not turn that evidence into a graph.",
        candidate="The ordinary verified teaching queue has an additional procedure for this supported class of unit-count requests.",
        method="Read Cases for every node and ordered operand index, followed by each native qualification call. Graph packing, source hashes and challenge answers are recorded in the source file.",
        result=f"{len(g['nodes'])} numerical nodes admitted. The store progressed from {promotion['graphs_before']} to {promotion['graphs_after']} ordinary checkpoints.",
        limits="A supplied binder defines which roles and dimensions can be represented. This experiment tested whether Inkling supplied the numerical expression and whether it transferred to eligible fresh wording.")
    out=HERE/"lesson";out.mkdir(exist_ok=True)
    make_manifest(out/"desktop-study.json","How Inkling taught the numerical graph",overview,rows,[],
            [("Queue to durable checkpoint",f"{promotion['job_creation_to_commit_ms']/1000:.3f} s","Includes scheduling and review"),
             ("Completed job readback",f"{promotion['work_idempotently_read_back_ms']:.3f} ms","Read an existing receipt after the autonomous worker had committed"),
             ("Graph nodes",len(g["nodes"]),"Select Cases for ordered operand indices"),
             ("New checkpoint",r["contract_id"][:12],"Full ID and evidence in the source file")],
            [("Source answer",r["teacher_answer"]),("Numerical check",str(checks["proof"])),
             ("Admission",r["reason"])],["../../lesson.json","../../promotion.json"])
if __name__=="__main__" and (STUDY/"lesson.json").exists():lesson()

def empty_profile():
    home = STUDY / "empty"
    event=load(home/"auto.json"); before=load(home/"before.json"); after=load(home/"after.json")
    assert len(before["rows"])==len(after["rows"])
    cases=[]; pairs=[]; solved=held=0
    for i,(pre,post) in enumerate(zip(before["rows"],after["rows"]),1):
        assert pre["prompt"]==post["prompt"]
        key=f"E{i}"
        positive=post["expected"] is not None
        blocked=any("teacher is disabled" in s.get("details",{}).get("error","").lower() for s in post["stages"])
        if positive:
            ok=(post["route"]=="moc" and (post["answer"] or "").rstrip(".").strip()==post["expected"] and
                post["prompt_rows"]==post["decode_rows"]==0)
        else:
            ok=post["route"]=="error" and post["answer"] is None and blocked
        label="Correct local answer" if positive and ok else "Scope held" if ok else "Unresolved"
        solved+=int(positive and ok);held+=int(not positive and ok)
        cases.append(dict(name=key,group="Previously empty ANPM",expected=post["expected"] or "Defer missing evidence",outcome=label,
                         predicted=post["answer"] or "Deferred",correct=ok,
                         details=dict(prompt=post["prompt"],first_answer=pre["answer"] or "The empty ANPM deferred.",second_answer=post["answer"] or "A required input was missing.",
                            source_request=event["source"],source_answer=event["first"]["answer"],initial_file_count=event["initial_files"],
                            learned_contract=post["contract_id"],policy=event["policy"],source_teacher_positions=[event["first"]["prompt_rows"],event["first"]["decode_rows"]])))
        pairs.append(dict(id=key,name=post["title"],prompt=post["prompt"],baseline=dict(route="Empty · disconnected",grade="Deferred",elapsed_ms=pre["ms"],positions=0,reason=pre["reason"]),
                      candidate=dict(route="ANPM only" if post["route"]=="moc" else "Offline deferral",grade=label,elapsed_ms=post["ms"],positions=0,reason=post["reason"])))
    review=event["review"]
    overview=dict(purpose="Can an empty ANPM learn automatically from the first regular user turn, and then answer changed questions with the teacher disconnected?",
        architecture="The regular conversation asks Inkling for the first answer. Its default background worker reviews the observed fallback, checks the proposal and checkpoints the accepted graph.",
        baseline="A fresh profile with no prior persisted files. The desktop serving code and its generic binding and verification rules are installed.",
        candidate="The same isolated profile after one user question and the worker’s automatic admission. Each test uses ANPM with Inkling unreachable.",
        method="One ordinary user turn on the default automatic review policy. Wait for durable completion, reopen the store, then test changed quantities, a changed item and missing evidence.",
        result=f"First answer from Inkling. {len(event['final_graphs'])} graph persisted. Offline: {solved} correct answers and {held} missing-input deferrals.",
        limits="This is a clean-start demonstration of the supplied numerical capability, with one teacher example. The local timer for a deferral ends at the teacher boundary.")
    make_manifest(home/"desktop-study.json","Does one ordinary conversation teach an empty ANPM?",overview,cases,pairs,
       [("Files at start",event["initial_files"],"Fresh state directory"),("Time to first answer",f"{event['first_ms']/1000:.3f} s","Teacher route"),
        ("Additional wait to reviewed lesson",f"{event['wait_to_review_ms']/1000:.3f} s","Observed wall time after the first answer"),
        ("Automatic review",review["decision"],review["reason"])],
       [("Source question",event["source"]),("Source answer",event["first"]["answer"]),("Checkpoint ID",review["contract_id"])],
       ["auto.json","before.json","after.json"],["Empty · before","Automatically taught"])
if __name__=="__main__" and (STUDY/"empty/after.json").exists():empty_profile()
