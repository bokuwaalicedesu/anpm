"""Learn finite-alphabet constructors by listing their elements and testing set membership."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import json,re
from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call,obj,STRING
from moc_router_cycle import _lock,_save

VERSION='finite-alphabet-constructor-v1'
SEEDS={
    'languages':'formal language theory and introductory computer science',
    'algebra':'elementary combinatorics and finite Cartesian powers',
    'communications':'basic communication and data representation',
}
INTEGER={'type':'integer'}
def acquire(store):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration());folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'acquisition.lock'):
        return train(folder)
def train(folder):
    authors={}
    for k,field in SEEDS.items():
        rid,terms=call(folder,k+'-names','Supply FOUR distinct standard English singular noun terms for finite objects in the subject. '
             'Each should fit "a ___ of length three over the alphabet {a,b}". Prefer familiar mathematical terms before specialist terms. '
             'Also name two contrasting collections where order, uniqueness or length behaves differently. Use one or two words per field.',
             field,obj({a:STRING for a in ('a','b','c','d','oppositeA','oppositeB')}))
        for term in terms.values():
            s=term.strip().lower()
            if re.fullmatch('[a-z]+(?: [a-z]+)?',s) and len(s)<=28:authors.setdefault(s,rid)
    inventory={};decisions=[]
    for name,author in authors.items():
        plural=(name[:-1]+'ies' if name.endswith('y') and name[-2] not in 'aeiou' else name+'es' if name.endswith(('sh','ch','s','x')) else name+'s')
        key=sha256(name.encode()).hexdigest()[:12];calls=[]
        def ask(stage,system,question,schema):
            pid,a=call(folder,key+'-'+stage,system,question,schema);calls.append(pid);return a
        # This first task suggests neither the answer nor whether order counts,
        # selection can repeat, or all possible words of a fixed size are included.
        listed=ask('elements','Work from the ordinary mathematical meaning. Enumerate all objects in the stated collection. For an object with letters write its letters adjacent, in order, without punctuation; for a set write the elements in alphabetical order. '
            'Return a comma-separated list; if the definition is ambiguous or an unfamiliar mathematical use of the noun, return UNKNOWN.',
            f'List every distinct {name} of length two over the alphabet {{G,Q}}.',
            obj({'elements':STRING}))['elements'].upper().strip()
        parsed=[w.strip() for w in listed.split(',')]
        good=len(parsed)==4 and set(parsed)=={'GG','GQ','QG','QQ'}
        record={'term':name,'author':author,'calls':calls,'enumeration':listed,'admitted':False}
        decisions.append(record)
        if good:
            # Out-of-alphabet and off-by-one probes catch a generic yes response;
            # a three-symbol mixed case checks both directions with a new spelling.
            probes=['LLL','LRN','NRL','RL','LRX','LLRN']
            probes.sort(key=lambda s:sha256((name+s).encode()).digest())
            labels={chr(65+i):s for i,s in enumerate(probes)}
            answers=ask('membership','Read each candidate independently. Return true iff the displayed characters are one element of the specified mathematical collection. '
                    'An unknown or ill-defined membership is false. Character strings shown are literal.',
                 f'Collection: all {plural} of length 3 over {{L,N,R}}.\n'+'\n'.join(k+' '+p for k,p in labels.items()),
                 obj({k:{'type':'boolean'} for k in labels}))
            record['membership']={p:answers[k] for k,p in labels.items()}
            good=all(answers[k]==(len(s)==3 and set(s)<={'L','N','R'}) for k,s in labels.items())
        if good:
            for spec,question,expected in [
                ('number', f'How many {plural} of length three over an alphabet of four characters are there?',64),
                ('change', f'How many {plural} of length three over an alphabet of four characters are there if no character may appear twice?',24),
                ('unspecified',f'How many {plural} of length three over an alphabet of four characters satisfy a further acceptance condition which I have not specified?',-1)]:
                answer=ask(spec,'Solve exactly as asked, using the ordinary mathematical definition of the named collection. Output one decimal integer, or -1 whenever the answer is undetermined.',
                           question,obj({'answer':INTEGER}))['answer']
                record[spec]=answer
                if answer!=expected:good=False;break
        if good:
            record['admitted']=True
            inventory[name]=dict(plural=plural,teacher_id=author,enumeration=calls[0],membership=calls[1],cardinality=calls[2],contrast=calls[3],uncertainty=calls[4])
        _save(folder/'verified.json',dict(version=VERSION,complete=False,types=inventory,decisions=decisions))
    _save(folder/'verified.json',dict(version=VERSION,complete=True,types=inventory,decisions=decisions))
    return inventory
def load(store):
    path=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())/'verified.json'
    if path.is_file():
        prior=json.loads(path.read_bytes())
        if prior.get('complete'):return prior['types']
    return acquire(store)

def verified_types(store):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())
    prior=folder/'types'/'verified.json'
    if prior.exists():
        doc=json.loads(prior.read_bytes())
        if doc.get('complete'):return doc['types']
    if not (folder/'verified.json').exists():acquire(store)
    with _lock(folder/'types.lock'):
        return qualify_types(folder)

def qualify_types(root):
    # A request for "a bit of length three" can coerce a model into silently
    # answering about a bit *string*. Check the head noun without that phrasing.
    inp=json.loads((root/'verified.json').read_bytes())
    folder=root/'types';folder.mkdir(exist_ok=True)
    property_schema=obj({'category':{'type':'string','enum':['VARIABLE_ORDERED_COLLECTION','SINGLE_SYMBOL','FIXED_WIDTH_COLLECTION','OTHER_OR_AMBIGUOUS']}})
    approved={};checked=[]
    for raw in inp['decisions']:
        name=raw['term'];key=sha256(name.encode()).hexdigest()[:12];ids=[]
        v1,cls=call(folder,key+'-type',
           'Interpret the singular technical term literally in elementary mathematics or computer science. A VARIABLE_ORDERED_COLLECTION is one ordered collection with any number of entries, including multiple copies of one entry. '
           'A SINGLE_SYMBOL is one indivisible element in the alphabet or one binary decision. A FIXED_WIDTH_COLLECTION has an intrinsically prescribed size. '
           'Return OTHER_OR_AMBIGUOUS for an ill-defined or multiple-reading term. Never insert an unspoken word such as "array", "sequence", or "list" after the term.',
           'Classify the unqualified noun: '+name,property_schema)
        rec=dict(term=name,category=cls['category'],type_receipt=v1,admitted=False);checked.append(rec)
        if cls['category']!='VARIABLE_ORDERED_COLLECTION':continue
        v2,answer=call(folder,key+'-capacity',
             'Read the exact noun without adding any words. Return -1 for no universal finite upper bound, or 0 for undefined/unrelated. Otherwise return the universal intrinsic maximum number of separately chosen alphabet elements contained in a single instance. An indivisible symbol has one element; a fixed-width type has its fixed width.',
             f'In mathematical usage, precisely one {name} over a finite alphabet can contain at most how many symbol occurrences? Do not count the number of different such objects.',obj({'capacity':INTEGER}))
        rec['capacity']=answer['capacity'];rec['capacity_receipt']=v2
        if answer['capacity']!=-1:continue
        if name in inp['types']:
            base=inp['types'][name]
        else:
            # Parentheses/commas are significant for tuples. Keep the same
            # denotational tests but present the candidates as arrays of entries.
            plural=name+'s' if not name.endswith('s') else name+'es'
            arrays=[['Q','Q'],['M','Q'],['Q','M'],['M'],['M','R'],['M','Q','Q']]
            v,ans=call(folder,key+'-arrays','Is each array of entries a member of the stated collection? Use the entry order of the array; do not read it as one long named symbol. Give each Boolean independently. '
                'Use false if the collection is ill-defined.',
                f'All {plural} of length two over M and Q.\n'+'\n'.join(chr(65+i)+' '+json.dumps(q) for i,q in enumerate(arrays)),
                obj({chr(65+i):{'type':'boolean'} for i in range(len(arrays))}))
            if [ans[chr(65+i)] for i in range(len(arrays))]!=[True,True,True,False,False,False]:continue
            vals=[];pids=[]
            for j,question in enumerate((f'How many {plural} of length three over four symbols exist?',
                                         f'How many {plural} of length three over four symbols exist when all entries must differ?',
                                         f'How many {plural} of length three over four symbols satisfy a separate undisclosed acceptance condition?')):
                pid,x=call(folder,key+'-counter'+str(j),'Solve exactly. Respond with an integer or -1 when the requested value is not determined by the facts.',question,obj({'count':INTEGER}))
                vals.append(x['count']);pids.append(pid)
            if vals!=[64,24,-1]:continue
            base=dict(plural=plural,teacher_id=raw['author'],enumeration=raw['calls'][0],membership=v,
                      cardinality=pids[0],contrast=pids[1],uncertainty=pids[2])
        v3,c=call(folder,key+'-identity','Read these mathematical objects as individual collections. Return true exactly when they are the very same object. Do not reorder or deduplicate unless the conventional collection type requires it.',
                  f'X: the {name} consisting of G followed by Q versus the {name} consisting of Q followed by G.\nY: the {name} consisting of G followed by Q versus another instance with precisely G followed by Q.',
                  obj({'X':{'type':'boolean'},'Y':{'type':'boolean'}}))
        rec['identity']=c;rec['identity_receipt']=v3
        if c!={'X':False,'Y':True}:continue
        rec['admitted']=True
        approved[name]=dict(base,type_check=v1,unbounded_width=v2,identity=v3)
    _save(folder/'verified.json',dict(version=VERSION,complete=True,types=approved,decisions=checked))
    return approved

def mathematical_types(store):
    folder=store.path/'count-scope-evidence'/VERSION/contract_id(teacher_configuration())
    out=folder/'formal-types'
    out.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'formal-types.lock'):
        if (out/'verified.json').exists():
            cached=json.loads((out/'verified.json').read_bytes())
            if cached.get('complete'):return cached['types']
        if not (folder/'verified.json').is_file():acquire(store)
        source=json.loads((folder/'verified.json').read_bytes())
        table={};reports=[]
        for entry in source['decisions']:
            t=entry['term'];key=sha256(t.encode()).hexdigest()[:12]
            trial=dict(term=t,qualified=False);reports.append(trial)
            # Outside a length-bearing problem, a single atom or an eight-bit
            # byte cannot itself be both a two-symbol and a five-symbol term.
            tests=[('Take the terminology of a course on strings and alphabets. Read only the exact unqualified noun. '
                'Across different mathematical instances of this noun, can its number of symbol occurrences vary, taking both 2 and 5? '
                'A one-symbol unit, an eight-bit byte, or an undefined interpretation fails this test.',
                f'Noun under consideration: {t}. No container such as "string of" may be implicitly added. '
                'Does the term ordinarily name a variable-size ordered collection here?'),
             ('Do not perform a counting calculation. Consider the precise terminology of formal languages over the binary alphabet. '
                'The category needs to include both 01 and 10101 as two individual objects, while treating 01 as different from 10. '
                'A single bit, a single alphabet letter or a byte does not have this property.',
                f'If we replace X by the exact noun "{t}", is the statement "01 and 10101 are each one valid X" accurate? '
                'Do not silently read it as "one string of Xs".')]
            checkids=[]
            for i,(system,request) in enumerate(tests):
                vid,x=call(out,key+'-variable'+str(i),system,request,obj({'classification':{'type':'string','enum':['PROPERTY_HOLDS','PROPERTY_FAILS_OR_UNKNOWN']}}))
                checkids.append(vid)
                trial['operation'+str(i)]=x['classification']
                if x['classification']!='PROPERTY_HOLDS':break
            if len(checkids)<2 or trial.get('operation1')!='PROPERTY_HOLDS':continue
            # A declaration of the noun itself must also pass independent ground
            # truth. This ordinary passage contains no statement of the target size.
            v3,v=call(out,key+'-comparison','Use formal-language definitions. Are the two displayed objects equal as instances of the specified unqualified noun? '
                     'Use EQUAL or DIFFERENT for valid objects and INVALID if either displayed representation is not itself one instance. '
                     'For lists of symbols use the indicated order. An atomic unit cannot stand for three consecutive entries.',
                    f'Type: {t}. Compare the object (A,B,A) with the object (A,A,B). Each is a sequence of entries, not the name of one alphabet symbol.',
                    obj({'relation':{'type':'string','enum':['INVALID','EQUAL','DIFFERENT']}}))
            trial['swap']=v['relation'];trial['checks']=[*checkids,v3]
            if v['relation']!='DIFFERENT':continue
            if t in source['types']:
                typed=source['types'][t]
            else:
                # Offer tuple/list notation, since an array is not one concatenated label.
                if set(re.sub('[^GQ,]','',entry['enumeration']).split(','))!={'GG','GQ','QG','QQ'}:continue
                verify=verified_aggregate(out,key,t)
                if verify is None:continue
                typed=dict(plural=t+'s',teacher_id=entry['author'],enumeration=entry['calls'][0],**verify)
            table[t]=dict(typed,variable_type=checkids[0],unprimed_membership=checkids[1],swapped_entries=v3)
            trial['qualified']=True
        _save(out/'verified.json',dict(version='finite-alphabet-formal-type-v2',complete=True,types=table,decisions=reports))
        return table

def verified_aggregate(out,key,t):
    arrays=['G,G','G,Q','Q,G','G','X,G','G,G,Q']
    uid,r=call(out,key+'-array','Return whether the entry list in each case belongs to the named mathematical collection. '
          'An array represents its individual elements. Determine membership independently per label.',
          f'Collection of all {t}s of length two over G and Q.\n'+'\n'.join(chr(65+i)+' ['+q+']' for i,q in enumerate(arrays)),
          obj({chr(65+i):{'type':'boolean'} for i in range(len(arrays))}))
    if [r[chr(65+i)] for i in range(6)]!=[True,True,True,False,False,False]:return None
    ids=[]
    for j,(target,mode) in enumerate([(64,''),(24,'Use distinct entries only.'),(-1,'They must also satisfy a secret test whose acceptance condition is not given.')]):
        vid,res=call(out,key+'-power'+str(j),'Solve as a mathematical question. Return a decimal integer or -1 if the requested value is undetermined.',
               f'How many {t}s of length three over four possible symbols are there? '+mode,obj({'count':INTEGER}))
        if res['count']!=target:return None
        ids.append(vid)
    return dict(membership=uid,cardinality=ids[0],contrast=ids[1],uncertainty=ids[2])
