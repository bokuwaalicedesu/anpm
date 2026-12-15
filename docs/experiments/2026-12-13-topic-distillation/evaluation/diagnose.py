"""Read frozen lookup evidence for missed questions without adding any bindings."""
from hashlib import sha256
from pathlib import Path
from moc_purchase_wording import matches,signature,_part
from publish import HERE,STUDY,read,write

frozen=read(STUDY/'wording/candidate-freeze.json')['active_sha256']
artifacts=[p for p in (STUDY/'wording').rglob('active.json') if sha256(p.read_bytes()).hexdigest()==frozen]
assert artifacts
patterns=next(iter(read(artifacts[0])['records'].values()))['patterns']
result=[]
for case in read(HERE/'after.json')['results']:
    if case['group']!='Fresh purchases':continue
    q, spans=signature(case['prompt'],('tessel','tessels'))
    detail=[dict(segment=s,role=_part(s),known_as_standalone_role=s in patterns['parts'].get(_part(s),[])) for s in spans]
    result.append(dict(id=case['id'],prompt=case['prompt'],parsed_count=q.count,parsed_unit_price_cents=q.cents,
                       full_match=' '.join(spans) in patterns['full'],any_complete_match=matches(spans,patterns),segments=detail,
                       trace_status=case['http']['status']))
write(HERE/'binding-diagnosis.json',dict(frozen_artifact_sha256=frozen,method='Read-only inspection after scoring. A complete match must either equal an admitted full template or cover every token with the three admitted roles.',rows=result))
for r in result:
 print(r['id'],r['parsed_count'],r['parsed_unit_price_cents'],r['any_complete_match'],r['segments'])
