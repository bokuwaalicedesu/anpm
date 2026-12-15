"""Reconstruct the two public study cohorts, excluding intervening diagnostics."""
from measure import D,read,summary,save
native={};guards=[];rows=[];batches=[]
for root in (D,D/'follow-on'):
    for name in read(root/'measured.json')['batches']:
        work=root/name
        entries=read(work/'measured.json')['rows']
        rows.extend(entries)
        guards.extend(read(p)for p in sorted(work.glob('ram*.json')))
        for f in sorted((work/'native').glob('*.json')):
            assert f.stem not in native
            native[f.stem]=read(f)
        batches.append(str(work.relative_to(D)))
assert [r['ordinal'] for r in rows]==[n for n in range(129,194) if n!=137]
out=summary(rows,native,guards)
assert not out['unassigned']
save(D/'both-streams.json',dict(batches=batches,withheld=[137],next_ordinal=194,summary=out))
