"""Qualify object types and predicate operators by the difference they make to a two-position example."""
from hashlib import sha256
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import STRING,call,obj
from moc_router_cycle import _lock,_save
from moc_count_meaning import tokens_only

VERSION="count-object-interventions-v1"
SPECS={
 'ordered_output':(
    'common single nouns naming a complete configuration where exchanging two distinct symbols necessarily changes it',
    'In a {word} of exactly two entries, are AB and BA necessarily distinguishable by their places?',
    'Read the word {word} as a result made from two symbols. Must changing XY to YX make it different based on the ordinary meaning of this noun?',
    ['set','mixture'],'outcomes_noun'),
 'position':(
    'adjectives used immediately before positions that explicitly distinguish every position by its place or identity',
    'Two {word} positions hold A and B. Would AB and BA assign different values to the distinguishable positions?',
    'These are {word} locations. Does that adjective directly mark the individual locations as distinguishable?',
    ['optional','indistinguishable'],None),
 'unlimited':(
    'adjectives and verbs saying a material supply never runs out, even after drawing from it many times',
    'The supply of identical red markers is {word}. Does this quantity have no upper bound?',
    'The supply of blue letters is {word}. Is there enough stock to use that letter any number of times?',
    ['limited','scarce'],None),
 'reuse_verb':(
    'intransitive English verbs meaning to happen again or occur more than once (single uninflected words only)',
    'A symbol may {word}. Does the specific verb say it can appear again?',
    'A color is allowed to {word} in a finished layout. Does this verb explicitly permit another occurrence of this color?',
    ['vary','differ'],None),
 'mandatory':(
    'adjectives that state occupancy is obligatory, never optional',
    'Occupancy is {word} at each of the two places. Does that say both must be used?',
    'The entry in each of four places is {word}. Does this adjective rule out a vacant place?',
    ['optional','permitted'],None),
}
def acquire(store,rows):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'lock'):
        out={}
        for k,(desc,a,b,blanks,noun) in SPECS.items():
            uid,w=call(folder,'collect-'+k,
                'Give twelve different natural English words meeting the description. Use common, diverse terms. Each field is one single word. '
                'Do not repeat the question, provide phrases, invent words or use numbered examples.',desc,
                obj({chr(65+i):STRING for i in range(12)}))
            candidates={v.strip().lower() for v in w.values() if v.strip().isascii() and v.strip().isalpha()}
            if noun:
                candidates.update(r.get('names',{}).get(noun,'').strip().lower() for r in rows if r['qualified'])
            candidates=sorted(candidates-set(blanks)-{''})
            valid=[]
            for i in range(0,len(candidates),5):
                subset=candidates[i:i+5]
                keep=set(subset);verify=[]
                for j,frame in enumerate((a,b)):
                    mixed=sorted([*subset,*blanks],key=lambda s:sha256((s+str(j)+k).encode()).digest())
                    ids={chr(65+h):s for h,s in enumerate(mixed)}
                    gid,response=call(folder,k+'-'+str(i)+'-'+str(j),
                        'Judge each case separately; answer YES only if the candidate word itself in ordinary English establishes this property. '
                        'NO means it fails, reverses or leaves unknown. Do not infer the property from any other word.',
                        '\n'.join(key+' '+frame.format(word=wd) for key,wd in ids.items()),
                        obj({key:{'type':'string','enum':['NO','YES']} for key in ids}))
                    parsed={wd:response[key] for key,wd in ids.items()}
                    if any(parsed[x]!='NO' for x in blanks):keep.clear()
                    keep={x for x in keep if parsed[x]=='YES'};verify.append(gid)
                valid.extend(dict(term=x,teacher_id=uid,checks=verify) for x in sorted(keep))
            out[k]=valid;_save(folder/'types.json',dict(completed=k,terms=out))
    return out
