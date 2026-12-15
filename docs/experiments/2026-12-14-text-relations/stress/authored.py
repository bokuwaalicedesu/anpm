"""An independent development oracle for the two initial teacher drafts. No serving imports."""
from ast import literal_eval
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

D=Path(__file__).resolve().parent
author=(D.parent/"teaching/author.log").read_bytes()
inputs=(D.parent/"teaching/inputs.json").read_bytes()
assert sha256(author).hexdigest()=="1de7e5bc91a6c6b4252a157797290770f8db9f672f3f1582a63aeffb9035d866"
assert sha256(inputs).hexdigest()=="a20c8a1fa3310e5e546755ebc37450395ad96bac41d1e7498f8482acd012047a"
pairs=[literal_eval(line) for line in author.decode().splitlines() if line.startswith('([')]
assert len(pairs)==2
rows={}
for domain,(qs,events) in zip(("file","contest"),pairs):
    s1,s2=json.loads(inputs)[domain].splitlines()
    assert len(qs)==len(events)==18
    for qi,q in enumerate([s1]+qs,-1):
        shifted=qi in ([14,15,16,17] if domain=="file" else [4,6,8])
        role=1 if qi<9 else 0
        for ei,body in enumerate([s2]+events,-1):
            # Exclude three borderline idioms from graded evidence. Their strength
            # as reports of a final result depends on domain assumptions.
            if domain=="contest" and ei in [3,11,15]:continue
            weak=domain=="contest" and ei in [2,4,5,12,13,14,16]
            for reverse in (False,True):
                left,right=("Kiran","Zelda") if reverse else ("Zelda","Kiran")
                stmt=body.replace("Mira",left).replace("Hugo",right)
                text=q+"\n"+stmt
                # File originator = Mira. Contest winner = Mira, *except* that
                # event 9 really is the opposite result, "Mira was beaten by Hugo".
                roles=(left,right) if domain=="file" or ei==9 else (right,left)
                who=roles[role]
                offsets=[text.index(who),text.index(who)+len(who)]
                expected=None
                if shifted:
                    block="Different object" if domain=="file" else "Specific event or prize"
                elif weak:
                    block="No decisive outcome"
                else:
                    block="Actor swaps" if domain=="file" else "Competitor swaps"
                    expected=dict(answer=who,span=offsets,index=int(offsets[0]>text.index(roles[1-role])))
                tag="positive" if expected else "control"
                row=dict(id=f"A{len(rows)+1:04}",kind=tag,domain=domain,block=block,
                         authored_question=qi,authored_event=ei,swapped=reverse,
                         prompt=text,expected=expected)
                if text in rows:
                    assert rows[text]["expected"]==expected
                else:rows[text]=row
records=list(rows.values())
path=D/"authored.json"
raw=(json.dumps(records,ensure_ascii=False,indent=2)+"\n").encode()
if path.is_file():assert path.read_bytes()==raw
else:
    with path.open("xb") as f:f.write(raw)
print(sha256(raw).hexdigest(),len(records),Counter(x['block'] for x in records))
