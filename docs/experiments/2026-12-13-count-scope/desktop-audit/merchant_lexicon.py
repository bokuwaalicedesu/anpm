"""Extract names of retail premises from the local Princeton WordNet 3.0 noun data."""
from hashlib import sha256
from pathlib import Path
import re
import sys

source=Path(sys.argv[1]).read_bytes()
out=Path(sys.argv[2])
prefix="03748162"  # mercantile_establishment.n.01
inventory={}
for line in source.decode("ascii").splitlines():
    if line[:1].isdigit():
        fields=line.split(" | ",1)[0].split()
        end=4+2*int(fields[3],16)
        names=[w.replace("_"," ") for w in fields[4:end:2]]
        links=fields[end+1:]
        children=[links[i+1] for i in range(0,len(links),4) if links[i]=="~"]
        inventory[fields[0]]=names,children
pending=[prefix]
terms=set()
seen=set()
while pending:
    synset=pending.pop()
    if synset in seen:continue
    seen.add(synset)
    words,children=inventory[synset]
    terms.update(w for w in words if re.fullmatch(r"[a-z]+(?: [a-z]+){0,3}",w))
    pending.extend(children)
out.write_text("# Princeton WordNet 3.0, noun descendants of "+prefix+
               "\n# data.noun SHA-256 "+sha256(source).hexdigest()+"\n"+"\n".join(sorted(terms))+"\n")
