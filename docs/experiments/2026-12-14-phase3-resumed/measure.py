"""Verify and aggregate completed training windows. Never contacts a teacher."""
import json,sys
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import median
D=Path(__file__).resolve().parent

def read(f):return json.loads(f.read_bytes())
def digest(f):return sha256(f.read_bytes()).hexdigest()
def when(t):return datetime.fromisoformat(t)
def save(f,value):
    if "--verify" in sys.argv:
        assert read(f)==value, f
    else:
        f.write_text(json.dumps(value,indent=2,ensure_ascii=False)+"\n")
def histogram(items):
    return dict(Counter(str(x) for x in items))
def middle(numbers):
    vals=[n for n in numbers if n is not None]
    return round(median(vals),3) if vals else None
def charges(ids,native):
    calls=[native[uid] for uid in sorted(set(ids))]
    timings=[n["engine_timings"] for n in calls]
    return dict(calls=len(calls),prompt=sum(n['prompt_rows'] for n in calls),
                decode=sum(n['decode_rows'] for n in calls),cached=sum(t['cache_n'] for t in timings),
                sampled=sum(t['predicted_n'] for t in timings),
                elapsed_ms=round(sum(n['elapsed_ms'] for n in calls),3),
                prefill_ms=round(sum(t['prompt_ms'] for t in timings),3),
                decode_ms=round(sum(t['predicted_ms'] for t in timings),3),
                incomplete=[n['id'] for n in calls if n['finish_reason']!='eos'])
def linked(data,ids):
    if isinstance(data,dict): parts=data.values()
    elif isinstance(data,list):parts=data
    else:return {data} if isinstance(data,str) and data in ids else set()
    return set().union(*(linked(x,ids) for x in parts))
def disconnected(root,phase):
    record=read(root/(phase+".json"))
    panel=root/("repeat.json" if phase.startswith("repeat-") else "fresh.json")
    assert digest(panel)==record["panel_sha256"] and not record["socket_attempts"]
    checks=read(panel)
    rows=record["rows"]
    assert [r['case'] for r in rows]==checks
    assert all(r['status'] in ('deferred','local') for r in rows)
    assert all(not (r.get("decode_rows") or r.get("prompt_rows")) for r in rows)
    return [dict(ordinal=r['case']['ordinal'],status=r['status'],ms=r['ms']) for r in rows]

PHASES=("before","after","repeat-before","repeat-after")
def summary(rows,native,guards):
    foreground=set().union(*(set(r['calls']['foreground']) for r in rows))
    reviews=set().union(*(set(r['calls']['review']) for r in rows))
    followups=set().union(*(set(r['calls']['followup']) for r in rows))
    nested=set().union(*(set(r['calls']['nested']) for r in rows))
    unassigned=sorted(set(native)-foreground-reviews-followups-nested)
    groups=dict(all=set(native),foreground=foreground,initial_review=reviews,followup=followups,nested_review=nested,unassigned=unassigned)
    assert len(foreground)+len(reviews)+len(followups)+len(nested)+len(unassigned)==len(native)
    minima=defaultdict(list)
    for g in guards:
        assert g['floor_percent']>=10
        for system,pct in g['minimum_percent'].items():minima[system].append(pct)
    return dict(
        sources=len(rows),
        finish=histogram(r.get("finish") for r in rows),
        routes=histogram(r["route"] for r in rows),
        decisions=histogram(r["decision"] for r in rows),
        lessons=histogram(r["teaching_issue"] for r in rows),
        followups=histogram(d for r in rows for d in r["followup_decisions"]),
        proposed_domains=histogram(r["proposed_domain"] for r in rows),
        median_foreground_ms=middle(r["answer_ms"] for r in rows),
        median_initial_review_wait_ms=middle(r["review_wait_ms"] for r in rows),
        offline={p:dict(status=histogram(r[p]['status'] for r in rows),
                        median_ms=middle(r[p]['ms'] for r in rows)) for p in PHASES},
        minimum_available_percent={k:min(v) for k,v in minima.items()},
        supervised_wall_s=round(sum((when(r['finished'])-when(r['started'])).total_seconds() for r in guards),3),
        charges={k:charges(v,native) for k,v in groups.items()},unassigned=unassigned)

def batch(root):
    payload=read(root/'batch/results.json')
    src=read(root/'training.json')['examples']
    records=payload['rows']
    assert digest(root/'training.json')==payload['manifest']['batch_sha256']
    assert [r['source_id'] for r in records]==[r['id'] for r in src]
    native={p.stem:read(p) for p in sorted((root/'native').glob("*.json"))}
    assert all(n['route']=='inkling' and n['id']==k and n['response_model']=="anpm-inkling-2-mini" for k,n in native.items())
    tests={p:disconnected(root,p) for p in PHASES}
    rows=[]
    for i,r in enumerate(records):
        assert r==read(root/"batch"/("row-"+str(r['ordinal'])+".json"))
        fg={t["request_id"] for t in r['foreground_teacher_calls'] if t.get('request_id')}
        assert fg.issubset(native),fg-set(native)
        if r["native_request"]:assert r["native_request"] in fg
        review=r.get('review') or {}
        later=[f for f in payload["followups"] if f.get("teacher_id") in fg]
        rv=linked(review,native)-fg
        subtasks=linked(later,native)-rv-fg
        nested=set()
        if r["native_request"] and review.get("count_scope_review",{}).get("id"):
            marker=review['count_scope_review']['id']
            if "snapshot" in read(root/'checkpoint-after.json'):
                journal=Path(read(root/'checkpoint-after.json')['snapshot'])/'router-teaching-v1'
                extra=root/'nested'/str(r['ordinal'])
                if not (extra/'review.json').exists() and journal.is_dir():
                    extra.mkdir(parents=True,exist_ok=True)
                    child=journal/'done'/(marker+'.json')
                    if child.is_file():(extra/'review.json').write_bytes(child.read_bytes())
                    for f in (journal/'role-probes'/r['native_request']).glob('*.json'):
                        (extra/f.name).write_bytes(f.read_bytes())
                details=[read(p) for p in extra.glob("*.json")]
                nested=linked(details,native)-fg-rv-subtasks
        for check in [review]+later:
            for t in check.get("probes") or []:
                if not t.get("reused_from_review"):assert t["request_id"] in native
            for uid in check.get("teacher_request_ids") or []:assert uid in native
        row={k:r.get(k) for k in ("ordinal","source","route","finish","answer_ms","review_wait_ms")}
        row.update({k:review.get(k) for k in ("decision","teaching_issue","proposed_domain")})
        row.update(followup_decisions=[t.get("decision") for t in later],
                   calls=dict(foreground=sorted(fg),review=sorted(rv),followup=sorted(subtasks),nested=sorted(nested)))
        for p in PHASES:
            assert tests[p][i]['ordinal']==r['ordinal']
            row[p]=tests[p][i]
        rows.append(row)
    guards=[read(p) for p in sorted(root.glob("ram*.json"))]
    pre,post=(read(root/f"checkpoint-{stage}.json") for stage in ("before","after"))
    apm_diff=sorted(k for k in (pre["apm"].keys()|post["apm"].keys()) if pre["apm"].get(k)!=post["apm"].get(k))
    altered=sorted(k for k in (pre["code"].keys()|post["code"].keys()) if pre["code"].get(k)!=post["code"].get(k))
    totals=summary(rows,native,guards)
    totals.update(changed_apm=apm_diff,changed_module_files=altered)
    save(root/"measured.json",dict(summary=totals,rows=rows))
    return totals,rows,native,guards

def main():
    batches={}
    total=[];native={};guards=[]
    for f in sorted(D.glob("*/repeat-after.json")):
        root=f.parent
        report,rows,receipts,readings=batch(root)
        batches[root.name]=report
        total.extend(rows);guards.extend(readings)
        assert not (receipts.keys()&native.keys())
        native.update(receipts)
    if not batches:return
    report=summary(total,native,guards)
    save(D/"measured.json",dict(summary=report,batches=batches))
    print(json.dumps(report,indent=2))
if __name__=="__main__":main()
