"""Certify nominal units that state a fixed width for an output, as opposed to its alphabet size."""
from pathlib import Path
from hashlib import sha256
from collections import defaultdict
import json
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_meaning import stem
from moc_count_guard_language import call,STRING,obj
from moc_router_cycle import _lock,_save
VERSION='count-measured-outputs-v1'
SETTINGS=['written communication and security','timelines and recorded music','colored designs on surfaces','patterns or labels made by a machine']
def acquire(store):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());folder.mkdir(exist_ok=True,parents=True)
    with _lock(folder/'lock'):
        return _acquire(folder)
def _acquire(folder):
    approved={}
    for i,topic in enumerate(SETTINGS):
        uid,result=call(folder,str(i)+'-make','List FOUR realistic examples of a counted, fixed-length object and the units one per position. Use simple singular English nouns. '
                'In the ordinary expression "a five-UNIT OBJECT", the number must specifically give its length in units, '
                'not how many colors, materials or devices were used. Choose common phrasings people naturally write. Vary the object and the unit.',
                topic,obj({k:obj({'unit':STRING,'object':STRING}) for k in ('a','b','c','d')}))
        for pair in result.values():
            u,g=[w.strip().lower() for w in (pair['unit'],pair['object'])]
            if not u.isalpha() or not g.isalpha() or (u,g) in approved:continue
            token=u+'-'+g
            audits=[]
            for j,n in enumerate([3,5]):
                # The example containing a number of possible pigments provides
                # a negative control for conflating alphabet size with positions.
                a=f'An artist or writer creates a {n}-{u} {g}. According to ordinary English, how many {u} units does this definition require the complete object to contain? If the literal phrase is unnatural or does not fix this count, answer -1.'
                b=f'A maker produces a {n}-color code. How many letter positions must this code contain? If the count is not fixed, answer -1.'
                labels=['X','Y'] if sha256((str(j)+token).encode()).digest()[0]%2 else ['Y','X']
                vid,r=call(folder,token+'-'+str(j),
                    'Solve both tiny unit interpretation questions independently. Numbers describing the vocabulary or palette do not determine the number of positions; use -1 when unknown. Return an integer per question.',
                    labels[0]+' '+a+'\n'+labels[1]+' '+b,obj({k:{'type':'integer'} for k in labels}))
                if (r[labels[0]],r[labels[1]])!=(n,-1):break
                audits.append(vid)
            if len(audits)==2:approved[(u,g)]=dict(unit=u,output=g,teacher_id=uid,checks=audits)
        _save(folder/'qualified.json',dict(completed=i,pairs=list(approved.values())))
    return list(approved.values())
