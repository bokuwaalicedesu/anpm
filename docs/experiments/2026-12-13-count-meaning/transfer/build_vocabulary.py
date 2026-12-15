"""Build a compact grammatical lexicon from the Princeton WordNet 3.0 distribution."""
from collections import defaultdict
import json,re,sys,tarfile,zlib
from pathlib import Path
# The classes are WordNet lexicographer codes, as defined in dict/lexnames.
# Restrict nominal generalization to concrete entities and require syntactic binding in the runtime.
with tarfile.open(sys.argv[1]) as f:
    pos=defaultdict(set); syns=defaultdict(set); benign=defaultdict(set)
    for kind in ('noun','verb','adj','adv'):
        for line in f.extractfile('dict/data.'+kind).read().decode('ascii').splitlines():
            if not line[:1].isdigit():continue
            a=line.split(' | ',1)[0].split(); names=[w for w in a[4:4+int(a[3],16)*2:2] if re.fullmatch('[a-z]{2,25}',w)]
            n=int(a[1])
            for w in names:
                pos[w].add(kind)
                if kind=='noun' and n in (5,6,8,13,14,15,17,18,20,27):benign['concrete'].add(w)
                if kind=='verb':
                    syns[w].update(v for v in names if v!=w)
                    if n in (30,31,35,38,39,40,41):benign['action'].add(w)
        if kind=='verb':
            irregular={}
            if 'dict/verb.exc' in f.getnames():
                irregular=dict(v.decode().strip().split()[:2] for v in f.extractfile('dict/verb.exc') if len(v.decode().split())>=2)
    for k in ['concrete','action']:benign[k]=sorted(benign[k])
out=Path(__file__).resolve().parents[4]/'scripts/data/count-entity-nouns-v1.zlib'
out.write_bytes(zlib.compress(json.dumps(benign,separators=(',',':')).encode(),9))
print({k:len(v) for k,v in benign.items()},out.stat().st_size)
