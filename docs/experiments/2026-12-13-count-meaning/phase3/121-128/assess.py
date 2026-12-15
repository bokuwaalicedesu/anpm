"""Grade offline service against the frozen rubric and retain the underlying receipts."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

D=Path(__file__).parent
read=lambda p:json.loads(p.read_bytes())

def assess():
    before=read(D/"before.json");after=read(D/"after.json");tr=read(D/"batch"/"results.json")
    checksum=sha256((D/"fresh.json").read_bytes()).hexdigest()
    assert before['panel_sha256']==after['panel_sha256']==checksum
    assert len(before['rows'])==len(after['rows'])==len(tr["rows"])==8
    assert not before['socket_attempts'] and not after['socket_attempts']
    frozen=read(D/"fresh.json")
    rows=[]
    for a,b,nom,case in zip(before['rows'],after['rows'],tr["rows"],frozen):
        idx=case["ordinal"]
        assert a['case']==b['case']==case
        record=read(D/"batch"/f"row-{idx}.json")
        assert record['ordinal']==idx
        ratings={}
        for label,v in [('before',a),('after',b)]:
            if v['status']=='local':
                grades=read(D/"local-grades.json")
                review=grades[str(idx)][label]
                assert sha256(v['answer'].encode()).hexdigest()==review['answer_sha256']
                ratings[label]=review
            else:
                assert v['status']=='deferred'
                ratings[label]=dict(correct_local=False,reason="No answer returned offline. This task requests an answer.")
        review=record.get('review') or {}
        rows.append(dict(ordinal=idx,source=record['source'],prompt=case['prompt'],criterion=case['criterion'],
                         before=dict(status=a['status'],ms=a['ms'],answer=a['answer'],**ratings['before']),
                         after=dict(status=b['status'],ms=b['ms'],answer=b['answer'],**ratings['after']),
                         teacher=dict(route=record['route'],ms=record['answer_ms'],finish=record['finish'],
                                      prompt_positions=record['prompt_rows'],decode_positions=record['decode_rows']),
                         review=dict(proposed_domain=review.get('proposed_domain'),decision=review.get('decision'),
                                     issue=review.get('teaching_issue'),reason=review.get('reason'),rules=len(review.get('rules') or []))))
    def stats(arm):
        return dict(correct=sum(r[arm]['correct_local'] for r in rows),deferred=sum(r[arm]['status']=='deferred' for r in rows),
                    median_elapsed_ms=median(r[arm]['ms'] for r in rows))
    out=dict(schema='anpm.phase3.independent-batch-check.v1',frozen_sha256=checksum,first_ordinal=121,last_ordinal=128,
             remote_connections=dict(before=before['socket_attempts'],after=after['socket_attempts']),
             before=stats('before'),after=stats('after'),rows=rows,
             native_source_calls=sum(r['teacher']['route']=='inkling' for r in rows),
             native_prompt_positions=sum(r['teacher']['prompt_positions'] for r in rows),
             native_decode_positions=sum(r['teacher']['decode_positions'] for r in rows),
             native_median_ms=median(r['teacher']['ms'] for r in rows))
    (D/'assessment.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n');print(out['before'],out['after'])
if __name__=='__main__':assess()
