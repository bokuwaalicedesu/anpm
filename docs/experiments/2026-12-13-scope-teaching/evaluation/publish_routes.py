"""Expose bypass, fallback, learned serving, and asynchronous review timings independently."""
from pathlib import Path
import json
from publish import HERE, STUDY, read, write, arm_view, grade


def main():
    target = HERE / "connected" / "desktop-study.json"
    acquisition = STUDY / "acquisition"
    numerical = {r["id"]:r for r in read("after.json")["results"]}
    oracle = read("oracle.json")
    overview = dict(purpose="For three previously missed questions, how long did Inkling alone, ANPM fallback and the taught ANPM each take?",
        architecture="The three requests use one arithmetic pathway. Each newly verified scope relation can connect another description of the whole to the same calculation.",
        baseline="Connected Inkling alone. The timing shown is the second consecutive direct call using identical input token IDs after that request's normal fallback.",
        candidate="The taught ANPM receives the identical question with Inkling disconnected. Select the case to see the earlier fallback, teaching attempt and background review separately.",
        method="One timed observation per route for each request. Elapsed time spans the caller. The background wait includes scheduling and review. The model receipt supplies actual prefill and decode positions.",
        result="",limits="One sample per question and route. This comparison quantifies the observed runs and does not establish population latency or global acceleration.")
    cases, pairs, metrics, sources = [], [], [], ["../oracle.json","../after.json"]
    for key in ("Q08","RQ1","RQ4"):
        path=acquisition/f"baseline-{key}.json"
        base=json.loads(path.read_bytes())
        sources.append("../../acquisition/"+path.name)
        bypass=base["bypass_scored"]
        native=base["native_calls"][0]
        assert bypass["prompt_ids_sha256"] == native["prompt_ids_sha256"] == base["bypass_warmup"]["prompt_ids_sha256"]
        local=numerical[key]
        result=grade(key,local,oracle[key])
        details = dict(case_id=key,prompt=base["prompt"],first_answer=bypass["answer"],second_answer=local["answer"] or "Teacher required.",
            bypass_only_ms=bypass["caller_wall_ms"],fallback_to_inkling_ms=base["foreground_wall_ms"],after_teaching_ms=local["desktop_ms"],
            native_token_id_digest=bypass["prompt_ids_sha256"],bypass_prefill=bypass["prompt_rows"],bypass_decode=bypass["decode_rows"],
            fallback_answer=base["answer"],post_teaching_route=local["route"],post_teaching_bindings=local["raw"].get("bindings"))
        for folder in sorted(acquisition.glob("automatic*")):
            if not folder.is_dir(): continue
            event=folder / (key+".json")
            if not event.is_file(): continue
            review=json.loads(event.read_bytes())
            if "response" not in review:continue
            job=review.get("review") or {}
            details[folder.name]=dict(foreground_ms=review.get("elapsed_ms"),foreground_route=review["response"].get("route"),
                return_to_background_review_ms=review.get("ms_from_answer_to_review"),decision=job.get("decision"),
                reason=job.get("reason"),teaching_issue=job.get("teaching_issue"),teacher_answer=job.get("teacher_answer"))
            sources.append("../../acquisition/"+folder.name+"/"+event.name)
        for folder in sorted(acquisition.glob("review*")):
            event = folder / (key + ".json")
            if not event.is_file():
                continue
            job = json.loads(event.read_bytes())
            details[folder.name] = dict(decision=job.get("decision"), reason=job.get("reason"),
                scope_contract_id=job.get("scope_contract_id"), arithmetic_graph=job.get("contract_id"),
                bound_reference=job.get("scope"), qualification=job.get("qualification"),
                background_job_ms=round((job["updated_at"]-job["created_at"])*1000, 2),
                source_request_id=job.get("request_id"), review_of=job.get("review_of"))
            sources.append("../../acquisition/"+folder.name+"/"+event.name)
        baseline=dict(route="Inkling only",grade="Exact input control",elapsed_ms=bypass["caller_wall_ms"],
                      positions=bypass["prompt_rows"]+bypass["decode_rows"],answer=bypass["answer"],reason="Second consecutive direct Inkling call.")
        pairs.append(dict(id=key,name=f"{key} · {base['title']}",prompt=base["prompt"],baseline=baseline,candidate=arm_view(local,result)))
        cases.append(dict(name=f"{key} · {base['title']}",group="Connected control comparison",expected=oracle[key],predicted=result,correct=result=="Correct answer",outcome=result,details=details))
        metrics.append(dict(label=key,value=f"{bypass['caller_wall_ms']/1000:.3f} s  /  {base['foreground_wall_ms']/1000:.3f} s  /  {local['desktop_ms']:.3f} ms",
                            scope="Inkling only  /  ANPM fallback to Inkling  /  post-teaching ANPM route"))
    hits=sum(c["correct"] for c in cases)
    overview["result"]=f"The post-teaching ANPM correctly answered {hits}/3 affected questions without a connected model. All three original fallback and bypass calls used identical model input IDs for their respective question."
    write(target,dict(schema="anpm.desktop-study.v1",iteration="scope-teaching",title="Inkling alone, fallback and learned ANPM",
        description=overview["purpose"],overview=overview,arm_names=["Inkling alone · second direct call","After teaching · disconnected"],
        cases=cases,pairs=pairs,metrics=metrics,method=[dict(label="Background time",value="Open a case to inspect wall time from the reply to completion of the queued teaching job. It is excluded from foreground serving.")],sources=sources))


if __name__=="__main__":
    main()
