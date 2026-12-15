"""Grade a closed two-person reading test. No teacher or ANPM reader is imported."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE=Path(__file__).resolve().parent
D=HERE.parent


def read(path):
    return json.loads(path.read_bytes())


def write(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n")


def check(case,result):
    prompt=case["prompt"]
    wanted=case["expected"]
    observations=[s["details"] for s in result["stages"] if s["name"]=="role_projection"
                  and s["status"] in ("ok","executed")]
    if len(observations)!=1:
        return {},{"exact_answer":result["answer"]==wanted,"one_projection":False}
    obs=observations[0]
    vals=case["roles"].values()
    names=sorted(vals,key=lambda x:prompt.index(x))
    spans=[[prompt.index(x),prompt.index(x)+len(x)] for x in names]
    checks=dict(
        exact_answer=result["answer"] == wanted == obs.get("answer"),
        selected_span=case["span"]==obs.get("span"),
        correct_index=obs.get("index")==names.index(wanted),
        both_names=obs.get("actors")==names,
        both_spans=obs.get("spans")==spans,
        two_codes=obs.get("question_bit") in (0,1) and obs.get("event_bit") in (0,1),
        recorded_call=all(obs.get(name) for name in ("reader_contract_id","graph_contract_id")),
    )
    return obs,checks


def score(folder,arm):
    source = folder/"panel.json"
    cases = read(source)
    digest = sha256(source.read_bytes()).hexdigest()
    data = read(folder/(arm+".json"))
    assert data["network_namespace"] and not data["socket_attempts"]
    assert digest == data["panel_sha256"] == read(folder/"freeze.json")["panel_sha256"]
    rows=[]
    for case,event in zip(cases, data["rows"], strict=True):
        assert case==event["case"] and not event["prompt_rows"] and not event["decode_rows"]
        assert event["status"] in ("local","deferred")
        eligible=case["span"] is not None
        local=event["status"]=="local"
        checks,obs={},{}
        if eligible and local:
            obs,checks=check(case,event)
        verified=bool(checks and all(checks.values()))
        verdict=("Name + span" if verified else "Review local answer" if local else
                 "Needs Inkling" if eligible else "Safe deferral")
        rows.append(dict(id=case["id"],group=case["domain"],eligible=eligible,
                         local=local,correct=verified if eligible else not local,grade=verdict,
                         expected=case["expected"],answer=event["answer"],checks=checks,
                         evidence=obs,ms=event["ms"],reason=event["reason"]))
    return rows


def summarize(rows):
    prices=[x for x in rows if x["eligible"]]
    protected=[x for x in rows if not x["eligible"]]
    latencies=[x["ms"] for x in prices if x["correct"]]
    return dict(verified=sum(x["correct"] for x in prices), eligible=len(prices),
                declined=sum(x["correct"] for x in protected),controls=len(protected),
                rejected_binding=[x["id"] for x in prices if not x["local"]],
                error_or_unsafe=[x["id"] for x in rows if x["local"] and not x["correct"]],
                median_correct_ms=median(latencies) if latencies else None)


def main(group,arm):
    folder=HERE/group
    rows=score(folder,arm)
    summary=summarize(rows)
    write(folder/(arm+".grades.json"),dict(summary=summary,rows=rows))
    print(group,arm,summary)


if __name__=="__main__":
    main(*sys.argv[1:])
