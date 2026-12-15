"""Create the morphology-independent open noun classes from WordNet 3.0 data files."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import re,tarfile,sys,zlib
archive=Path(sys.argv[1])
with tarfile.open(archive) as f:
    senses=defaultdict(set);non_nouns=set()
    for typ in ('noun','verb','adj','adv'):
        lines=f.extractfile('dict/data.'+typ).read().decode('ascii').splitlines()
        if typ=='noun':
            license_text='\n'.join(line for line in lines if line.startswith('  ') and not line.strip().startswith('1 This software'))
        for line in lines:
            if not line[:1].isdigit():continue
            fields=line.split(' | ',1)[0].split()
            words=[w for w in fields[4:4+int(fields[3],16)*2:2] if re.fullmatch('[a-z]{2,25}',w)]
            for w in words:
                if typ=='noun':senses[w].add(int(fields[1]))
                else:non_nouns.add(w)
    # WordNet lexicographer categories: animals, artifacts, bodies, food,
    # natural objects, people, plants and substances. A modifier, abstract
    # condition, verb, and any noun with a conflicting sense receives no licence.
    physical={5,6,8,13,17,18,20,27}
    safe=sorted(w for w,x in senses.items() if x<=physical and w not in non_nouns)
root=Path(__file__).resolve().parents[4]
out=root/'scripts/data/count-entity-nouns-v1.zlib'
out.write_bytes(zlib.compress(('\n'+'\n'.join(safe)+'\n').encode('ascii'),9))
print('source',sha256(archive.read_bytes()).hexdigest(),'physical nouns',len(safe),'packed',out.stat().st_size)
lic=Path(__file__).resolve().parent/'wordnet-license.txt'
with tarfile.open(archive) as f:
    text=f.extractfile('dict/data.noun').read().decode('ascii').splitlines()
    lic.write_text('\n'.join(re.sub(r'^\s*\d+\s?','',line) for line in text if line.startswith('  ')).strip()+'\n')
