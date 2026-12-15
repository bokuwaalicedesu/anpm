"""Descriptive task groups for 64 public records. No fresh challenges or prompts enter policy."""
from collections import Counter,defaultdict
import json
from measure import D, read, save, digest

types={'smol-summarize':'Summarization','smol-rewrite':'Rewriting messages',
       'fineweb-edu':'Reasoning from a passage','metamathqa-50k':'Math questions',
       'self-oss-instruct':'Python code','smol-constraints':'Writing with output constraints',
       'smol-magpie-ultra':'Explanation, perspective or advice'}
special={155:'Python code',169:'JavaScript code',141:'Creative prose or role-play',148:'Creative prose or role-play'}
groups=read(D/'both-streams.json')['batches']
rows={}
for n in groups:
    root=D/n
    observed=read(root/'batch/results.json')['rows']
    outcome=read(root/'measured.json')['rows']
    assert len(observed)==len(outcome)
    for r,x in zip(observed,outcome):
        k=r['ordinal']
        assert k==x['ordinal'] and k not in rows
        assert x['repeat-after']['status']=='deferred' and x['after']['status']=='deferred'
        first,review=r['admission'],r['review']
        rows[k]=dict(group=special.get(k,types[r['source']]),id=r["source_id"],ordinal=k,
                     first=first['decision'],first_reason=first.get('reason',''),
                     nomination=review['proposed_domain'],review=review['decision'],
                     issue=review['teaching_issue'],reason=review['reason'])
assert sorted(rows)==[n for n in range(129,194) if n!=137]
def counts(entries,key):return dict(sorted(Counter(r[key] for r in entries).items()))
def report(elements):
    return dict(n=len(elements),**{k:counts(elements,k) for k in
           ('group','first','first_reason','nomination','review','issue','reason')})
ordered=list(rows.values())
task={name:report([r for r in ordered if r['group']==name]) for name in sorted(set(r['group'] for r in ordered))}
save(D/'stream-miss-audit.json',dict(cohort_sha=digest(D/'both-streams.json'),all=report(ordered),tasks=task,rows=ordered))
for k,v in task.items(): print(k,v['n'],v['nomination'])
