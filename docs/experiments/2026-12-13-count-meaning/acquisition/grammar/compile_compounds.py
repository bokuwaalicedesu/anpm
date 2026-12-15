"""Compile WordNet's direct hypernym for transparent, unambiguous single-word compounds."""
import json,zlib,hashlib
from pathlib import Path
d=Path(__file__).resolve().parent
p=Path('/tmp/anpm-count-scope-wordnet/data.noun');by={};sets={}
for line in p.read_text('ascii').splitlines():
 if not line[:1].isdigit():continue
 fields=line.split(' | ',1)[0].split();i=4+int(fields[3],16)*2;n=int(fields[i]);ptr=fields[i+1:i+1+4*n]
 names=set(fields[4:i:2]);up=[ptr[j+1] for j in range(0,len(ptr),4) if ptr[j] in ('@','@i')]
 sets[fields[0]]=(names,up)
 for w in names:
  if w.isascii() and w.isalpha() and len(w)>=6:by.setdefault(w,[]).append(fields[0])
out={}
for w,codes in by.items():
 parents=None
 for syn in codes:
  options={v for parent in sets[syn][1] for v in sets[parent][0] if len(v)>=3 and v!=w and w.endswith(v) and v.isalpha()}
  parents=options if parents is None else parents&options
 if parents:out[w]=sorted(parents)
data=zlib.compress(json.dumps(out,separators=(',',':'),sort_keys=True).encode(),9)
(d.parents[4]/'scripts/data/count-transparent-noun-parents.zlib').write_bytes(data)
print('source',hashlib.sha256(p.read_bytes()).hexdigest(),len(out),'nouns',len(data),'packed bytes')
