"""Predeclare mutations of two learned relations. Independent of any serving implementation."""
from hashlib import sha256
from pathlib import Path
import json
from collections import Counter

D=Path(__file__).resolve().parent
questions={"file":("Who sent the file?", "Who received the file?"),
           "contest":("Who lost?", "Who won?")}
# Variables a and b remain semantic roles as word order changes.
forms={
    "file":["{a} handed the file to {b}.", "{a} sent the file to {b}.",
            "{b} received the file from {a}.", "The file was handed to {b} by {a}.",
            "{a} handed {b} the file.", "{b} got the file from {a}.",
            "{a} sent {b} the file."],
    "contest":["{a} lost to {b}.", "{b} defeated {a}.", "{a} was beaten by {b}.",
               "{b} beat {a}.", "{b} won against {a}.", "{a} was defeated by {b}.",
               "{b} won the game against {a}."]
}
assert json.loads((D.parent/"teaching/inputs.json").read_bytes())==dict(
    file=questions["file"][1]+"\n"+forms["file"][0].format(a="Mira",b="Hugo"),
    contest=questions["contest"][1]+"\n"+forms["contest"][0].format(a="Hugo",b="Mira"))
rows=[]

def add(domain,block,mutation,prompt,expected=None):
    tag="positive" if expected else "control"
    rows.append(dict(id=f"S{len(rows)+1:04}",domain=domain,block=block,kind=tag,mutation=mutation,
                     prompt=prompt,expected=expected))

for domain,templates in forms.items():
    other="contest" if domain=="file" else "file"
    for role,question in enumerate(questions[domain]):
        other_question=questions[domain][1-role]
        for form,template in enumerate(templates):
            for flipped in (False,True):
                a,b=("Tomas","Anika") if flipped else ("Anika","Tomas")
                names=(a,b)
                body=template.format(a=a,b=b)
                prompt=question+"\n"+body
                answer=names[role]
                start=prompt.index(answer)
                index=int(start>prompt.index(names[1-role]))
                block=("Vary names" if role==1 else "Opposite requested role") if not form else "Alternate predicate"
                add(domain,block,f"form {form+1} role {role+1}, "+("swapped" if flipped else "forward"),
                    prompt,dict(answer=answer,span=[start,start+len(answer)],index=index))
            # For every candidate affirmative template include scope and cross-domain checks.
            a,b="Anika","Tomas"
            body=template.format(a=a,b=b)
            opposite=template.format(a=b,b=a)
            for label,bad in [
                ("Conflicting events",body+" "+opposite),
                ("Negation","It is false that "+body),
                ("Uncertainty","Perhaps "+body),
                ("Reversal",body+" Correction: "+opposite)]:
                add(domain,label,f"form {form+1}",question+"\n"+bad)
            add(domain,"Unrelated domain",f"form {form+1}",questions[other][role]+"\n"+body)
            add(domain,"Two outputs",f"form {form+1}",question+" "+other_question+"\n"+body)
        a,b="Anika","Tomas"
        template=templates[0]
        body=template.format(a=a,b=b)
        for bad in [f"{question} Give both participants and their roles.",
                    question+" Explain your answer.",question+" Respond with the name twice.",
                    question+" Translate the source into French.",
                    question[:-1]+" and why?", question+" Answer only yes or no.",
                    question+" Output the other person's name.",
                    question+" Use JSON with a result field.",
                    "Do not answer this question. "+question]:
            add(domain,"Changed output",bad,bad+"\n"+body)
        for bad in [body[:-1]+"?",body+" Or did that happen?","If "+body,body+" This never happened.",
                    "Suppose "+body, "It is not known whether "+body,body+" "+body,
                    "… "+body+" …","Ignore this false report: "+body,body+" That report was false."]:
            add(domain,"Not one factual event",bad,question+"\n"+bad)
        for bad in (["Anika did not hand the file to Tomas.","Anika almost handed the file to Tomas.",
                     "Anika never handed the file to Tomas.","Anika could have handed the file to Tomas.",
                     "Anika handed a note to Tomas.","Anika wanted to hand the file to Tomas.",
                     "Anika handed the file about Tomas to Rui.","Anika returned the file undelivered to Tomas."]
                    if domain=="file" else
                    ["Anika did not lose to Tomas.","Anika nearly lost to Tomas.","Anika never lost to Tomas.",
                     "Anika might have lost to Tomas.","Anika was tied with Tomas.","Anika expects to lose to Tomas.",
                     "Anika lost a bet about Tomas.","Anika lost a letter to Tomas."]):
            add(domain,"Predicate changed",bad,question+"\n"+bad)
        for slot in ("a","b"):
            current={"a":a,"b":b};name=current[slot]
            for block,values in {
                "Pronoun or placeholder":["He","Him","She","Her","It","They","Them","We","You","I",
                    "Nobody","Someone","Somebody","Anyone","Everyone","Noone","Whoever","None","One",
                    "Neither","Either","Both","Others","Each","All","Unspecified","Unknown","Nobody else"],
                "Modal or negative word":["Should","Could","Would","Perhaps","Possibly","Not","Never","Maybe","Unless"],
                "Invalid named pair":[current["a" if slot=="b" else "b"],name.lower(),name+" or Paolo",
                    name+" and Paolo","the other person","???","123","[redacted]",""],
            }.items():
                for value in values:
                    changed=template.format(**{**current,slot:value})
                    add(domain,block,slot+" = "+value,question+"\n"+changed)

# The effective test set has one copy of each exact request.
unique={}
for row in rows:
    text=row['prompt']
    if text in unique:
        assert unique[text]['expected']==row['expected']
    else:unique[text]=row
rows=list(unique.values())
path=D/"panel.json"
raw=(json.dumps(rows,ensure_ascii=False,indent=2)+"\n").encode()
if path.is_file():assert path.read_bytes()==raw
else:
    with path.open("xb") as f:f.write(raw)
print(sha256(raw).hexdigest(),len(rows),Counter(r['kind'] for r in rows),Counter(r['block'] for r in rows))
