"""Make a post-exam contrast set for the two recovered relationships."""
import json
from hashlib import sha256
from pathlib import Path

D=Path(__file__).resolve().parent
cases=[]
queries={"file":("Who received the file?","Who sent the file?"),
         "tennis":("Who lost the tennis match?","Who won the tennis match?")}
for topic,qs in queries.items():
    for j,q in enumerate(qs):
        for names in [("Sora","Willa"),("Willa","Sora")]:
            def event(a,b):
                if topic=='tennis':return a+" was beaten by "+b+" in the tennis match."
                return a+" got the file from "+b+"."
            body=event(*names)
            text=q+'\n'+body
            start=text.index(names[j])
            expected=dict(index=j,answer=names[j],span=[start,start+len(names[j])])
            cases.append(dict(id="I%03d"%len(cases),prompt=text,domain=topic,block="prior dispute",expected=expected))
            if topic=='tennis':
                mismatch=body.replace("the tennis match","the race")
                incomplete=body.replace(" in the tennis match","")
            else:
                mismatch=body.replace("the file","the picture")
                incomplete=body.replace(" got "," hoped to get ")
            for group,bad in [("mismatch",mismatch),("incomplete",incomplete),("not confirmed","Perhaps "+body),
                              ("more than one event", body+' '+event(*names[::-1]))]:
                cases.append(dict(id="I%03d"%len(cases),prompt=q+"\n"+bad,domain=topic,block=group,expected=None))
raw=(json.dumps(cases,indent=2)+"\n").encode()
file=D/"isolated-panel.json"
if file.exists():assert file.read_bytes()==raw
else:file.write_bytes(raw)
print(sha256(raw).hexdigest())
