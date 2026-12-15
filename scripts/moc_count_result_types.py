"""Intervene on the requested noun and verify whether it denotes complete outcomes."""
from collections import defaultdict
from hashlib import sha256
import json,zlib
from pathlib import Path
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call,obj
from moc_count_meaning import stem,tokens_only
from moc_router_cycle import _lock,_save
VERSION='count-outcome-nouns-v1'
def propose(rows):
    nouns=defaultdict(set); words=set()
    for r in rows:
        if not r.get('qualified'):continue
        a=r.get('names',{});head=stem(a.get('outcomes_noun','').strip())
        if head.isalpha():nouns[head].add(r['label_id'])
        words.update(tokens_only(r['prompt']))
    graph=json.loads(zlib.decompress((Path(__file__).parent/'data/count-noun-candidates.zlib').read_bytes()))
    candidates=defaultdict(set)
    for n,ids in nouns.items():
        for word in graph.get(n,()):
            if word in words and word not in nouns:candidates[word].update(ids)
    return sorted(candidates.items(),key=lambda i:(-len(i[1]),i[0]))[:40]
def acquire(store,rows):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'lock'):
        return _acquire(folder,rows)
def _acquire(folder,rows):
    approved=[]
    frame=[
        ('An artist prints two characters on every small panel design. The characters A and B may be pressed freely into two positions. Four distinct complete layouts result, but just two characters are available. Read the requested noun literally. ',4,2),
        ('A designer places one mark in each of three positions to produce a finished display. There are exactly three marks available and 27 distinct finished layouts. ',27,3)]
    def plural(w):return w[:-1]+'ies' if w.endswith('y') and w[-2] not in 'aeiou' else w+'es' if w.endswith(('sh','ch','x','s')) else w+'s'
    for word,ids in propose(rows):
        ver=[];succeeded=True
        for i,(s,goal,alt) in enumerate(frame):
            nouns=sorted([word,'character' if not i else 'mark','animal'],key=lambda w:sha256((w+word+str(i)).encode()).digest());labels={chr(65+n):w for n,w in enumerate(nouns)}
            uid,r=call(folder,word+'-'+str(i),'Independently answer each question about the vignette. Return an integer or -1 if the quantity asked is unspecified or unrelated. Do not silently replace a question word with a different noun.',
                s+'\n'+'\n'.join(label+' How many distinct '+plural(w)+' can be produced or are available in this task?' for label,w in labels.items()),obj({label:{'type':'integer'} for label in labels}))
            parsed={w:r[label] for label,w in labels.items()};ver.append(uid)
            if parsed[word]!=goal or parsed[nouns[next(j for j,n in enumerate(nouns) if n not in (word,'animal'))]]!=alt or parsed['animal'] not in (-1,0):
                succeeded=False;break
        if succeeded:approved.append(dict(term=word,teacher_id=sorted(ids)[0],checks=ver))
        _save(folder/'qualified.json',dict(terms=approved,last_term=word))
    return approved
