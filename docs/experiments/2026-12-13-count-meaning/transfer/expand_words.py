"""Ground close Princeton WordNet neighbours of Inkling's terms using independent negative controls."""
import json,sys,tarfile
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from moc_admission import ram_admission_store
from moc_count_modal_words import FRAMES,VERSION,acquire
from moc_count_guard_language import call,STRING,obj
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_router_cycle import _lock,_save
here=Path(__file__).resolve().parent
store=ram_admission_store();identity=contract_id(teacher_configuration());folder=store.path/'count-scope-evidence'/VERSION/identity
wordnet=defaultdict(set)
with tarfile.open(sys.argv[1]) as wn:
    for kind in ('noun','verb','adj','adv'):
        for row in wn.extractfile('dict/data.'+kind).read().decode().splitlines():
            if not row[:1].isdigit():continue
            a=row.split(' | ',1)[0].split(); names=[n for n in a[4:4+int(a[3],16)*2:2] if n.isalpha() and len(n)>2]
            for w in names:wordnet[w].update(names)
r=acquire(store)
target=folder/'wordnet';target.mkdir(exist_ok=True)
result={}
def forms(w):
    v={w}
    if w.endswith('d'):v|={w[:-1],w[:-2]}
    if w.endswith('ed') and w[-3:-2]==w[-4:-3]:v.add(w[:-3])
    if w.endswith('s'):v.add(w[:-1])
    return v
for k,words in r.items():
    desc,f1,f2,negative=FRAMES[k];known={v['term'] for v in words}; authors={v['term']:v['teacher_id'] for v in words}
    alternatives=defaultdict(set)
    for term in known:
        for raw in forms(term):
            for alt in wordnet.get(raw,()):
                alternatives[alt].add(term)
    options=[]
    for w,refs in alternatives.items():
        if w in known or w in negative:continue
        if k=='permission' and not w.endswith(('ed','al','ble')):
            if w.endswith('e'):w+='d'
            else:w+='ed'
        if k in ('repeat_noun','occurrences') and not w.endswith('s'):w+='s'
        options.append((w,sorted(refs)))
    options=sorted(options,key=lambda s:(-len(s[1]),s[0]))[:16];kept=[]
    for i in range(0,len(options),4):
        source=dict(options[i:i+4]);ok=set(source);vid=[]
        for j,frame in enumerate([f1,f2]):
            ws=sorted([*source,*negative],key=lambda w:sha256((str(j)+k+w).encode()).digest());keys={chr(65+h):v for h,v in enumerate(ws)}
            g,v=call(target,k+'-'+str(i)+'-'+str(j),'Each question tests one word in ordinary English. Say YES only when the word itself establishes the property. NO otherwise. A grammatical error is NO.',
                        '\n'.join(a+' '+frame.format(x=w) for a,w in keys.items()),obj({a:{'type':'string','enum':['YES','NO']} for a in keys}))
            vals={w:v[a] for a,w in keys.items()}
            if any(vals[w]!='NO' for w in negative):ok.clear()
            ok={w for w in ok if vals[w]=='YES'};vid.append(g)
        kept.extend(dict(term=w,teacher_id=authors[source[w][0]],checks=vid) for w in sorted(ok))
    result[k]=kept;_save(target/'qualified.json',dict(completed=k,terms=result))
_save(here/'wordnet-qualified.json',result)
