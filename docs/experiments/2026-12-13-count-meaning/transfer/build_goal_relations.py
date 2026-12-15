"""Build a compact lexical resource of English common single-noun synonyms and immediate parents."""
from collections import defaultdict
from pathlib import Path
import tarfile,re,sys,json,zlib
D=Path(__file__).resolve().parents[4]
with tarfile.open(sys.argv[1]) as f:
    nouns={};forms=defaultdict(set)
    for line in f.extractfile('dict/data.noun'):
        fields=line.decode().split(' | ',1)[0].split()
        if not fields or not fields[0].isdigit() or len(fields[0])!=8:continue
        k=4+2*int(fields[3],16)
        words=set(w for w in fields[4:k:2] if re.fullmatch('[a-z]{2,24}',w))
        parents=[fields[k+2+j*4] for j in range(int(fields[k])) if fields[k+1+j*4]=='@']
        nouns[fields[0]]=(words,parents)
        for word in words:forms[word].add(fields[0])
    out={}
    for w,states in forms.items():
        others=set()
        for state in states:
            aliases,parents=nouns[state];others.update(aliases)
            for p in parents:others.update(nouns[p][0])
        others.discard(w)
        if others:out[w]=sorted(others)
    raw=json.dumps(out,separators=(',',':'),sort_keys=True).encode()
    blob=zlib.compress(raw,9);(D/'scripts/data/count-noun-candidates.zlib').write_bytes(blob)
    print(len(forms),len(blob))
