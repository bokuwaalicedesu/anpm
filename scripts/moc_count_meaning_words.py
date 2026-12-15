"""Ask the attached teacher for small lexical classes in fixed semantic environments."""
from pathlib import Path
from hashlib import sha256
import json
import re
from moc_count_guard_language import call, obj, STRING
from moc_router_cycle import _save

VERSION = 'count-predicate-lexicon-v1'
# These frames define the formal property under intervention. Accepted surface
# words are supplied by the attached teacher and verified in a second context.
FRAMES = {
    'sequence': ('a common noun naming an ordered collection, whose order itself is meaningful',
                 'I compare the {x} of marks.', 'I wrote a {x} of colors.',
                 'Does permuting two different members change the named mathematical object? Answer yes only if order is intrinsic; an ordinary group of objects is insufficient.'),
    'index': ('an adjective applied to positions which distinguishes them by identity or order',
              'The three {x} positions form a display.', 'We fill four {x} positions.',
              'Can two different positions be distinguished in this statement? Answer yes only if the adjective explicitly distinguishes positions.'),
    'independence': ('an adverb denoting independence from every other selection',
                     'At each position we choose {x} from the same menu.', 'For each slot, pick {x} from the entire set.',
                     'Does the adverb or phrase explicitly assert that any previous choice cannot restrict the choice here, given the stated shared menu?'),
    'repeat': ('a short verb phrase including any modal verb explicitly permitting repeated use of a choice',
               'The available marks {x}.', 'The three available types {x}.',
               'Does the predicate expressly permit using a previously selected type again? Treat a mere possibility of a similar type as insufficient.'),
    'obligatory': ('an adjective meaning that something must be present, and cannot be omitted',
                   'The form has three {x} entries.', 'The four components are {x}.',
                   'Does the word itself indicate that these entries or components are required, instead of optional or merely identifiable?'),
    'selection': ('a transitive verb governing the selection or assignment of one supplied alternative',
                  'For every slot, {x} one of the colors.', 'At each step, {x} one of the options.',
                  'Is this an instruction to assign one alternative, as opposed to removing, excluding, or simply discussing one?'),
    'hazard': ('a short word or expression introducing an exception, uncertainty, restriction, exclusion, conditional dependency or negative polarity',
               '', '', ''),
}
KEYS = tuple('term'+str(i) for i in range(1,11))
def acquire(folder):
    folder=Path(folder); folder.mkdir(exist_ok=True,parents=True)
    result={}
    for name,(kind,frame,frame2,ask) in FRAMES.items():
        if name=='hazard':
            terms=[]
            for index,family in enumerate(('uncertainty whether a condition holds','restriction to a subset, or exception to a rule','negative or limited availability, including exclusions and dependencies')):
                packet=call(folder,'hazard-'+str(index),'List ten different common English expressions of the specified logical function. Return short words or phrases only. They may consist of one to four words.',family,obj({k:STRING for k in KEYS}))
                terms.extend((v,packet[0]) for v in packet[1].values())
            result[name]=terms
            continue
        packet=call(folder,'words-'+name,'Produce ten different common English words or short phrases for the specified property. Each must fit literally in BOTH blanks. Use varied ordinary wording. No explanations.',
                    kind+'\n'+frame.replace('{x}','____')+'\n'+frame2.replace('{x}','____'),obj({k:STRING for k in KEYS}))
        terms={k:v.strip().lower() for k,v in packet[1].items() if re.fullmatch("[a-zA-Z]+(?:[ -][a-zA-Z]+){0,4}",v.strip())}
        passed=set(terms)
        for j,example in enumerate((frame,frame2)):
            query={k:example.format(x=v) for k,v in terms.items()}
            # Reverse the order independently on the second pass and include the
            # unsupported interpretation as a control. Do not show prior labels.
            query['control']='Membership of this set is being discussed.'
            if j: query=dict(reversed(list(query.items())))
            check=call(folder,'check-'+name+'-'+str(j),'For each sentence answer the following independently. '+ask+
                       ' Use false if insufficient or irrelevant. Judge only what was actually stated.',json.dumps(query),
                       obj({k:{'type':'boolean'} for k in query}))
            answers=check[1]
            if answers['control']: passed.clear()
            passed={k for k in passed if answers[k]}
        result[name]=[(terms[k],packet[0]) for k in sorted(passed)]
    _save(folder/'verified.json',result)
    return result

SURVEYS = {
    'sequence': (
        'AB and BA contain the same letters. I am recording a {t} of letters. Are these always distinct in this representation?',
        'I ask for all possible {t}s of two letters, where letters may repeat. Does swapping two different letters give a different {t} by the meaning of the noun itself?',
        'set', 'AB_BA_DISTINCT', 'SAME_OR_UNSPECIFIED'),
    'index': (
        'There are two {t} positions. Place a red and a blue mark. Does the modifier make it meaningful to distinguish which position has red?',
        'An observer knows the identity of the occupied position because the positions are {t}. Does this adjective describe distinguishable positions in ordinary English?',
        'identical', 'IDENTIFIABLE', 'NOT_ESTABLISHED'),
    'independence': (
        'A selection of A or B is made {t} for each position. Is the second selection constrained by the first as a consequence of the stated rule?',
        'At every step, I choose {t} from A or B. If I chose A on the previous step, does the wording assure the same full menu is available?',
        'conditionally', 'ALL_OPTIONS', 'MAY_DEPEND'),
}

def countercheck(folder,rows,lexicon):
    """Grade candidates on a second, concrete intervention. Permute labels and controls."""
    base=Path(folder); extra=base/'interventions';extra.mkdir(exist_ok=True)
    result={k:list(v) for k,v in lexicon.items()}
    for kind,(f1,f2,control,yes,no) in SURVEYS.items():
        original=json.loads((base/('words-'+kind+'.json')).read_bytes())
        authored=json.loads(original['native']['answer']).values()
        candidates={w.strip().lower() for w in authored if re.fullmatch('[a-z]{2,22}',w.strip().lower())}
        if kind=='index':
            # Additional words come directly from the quoted predicate that
            # licensed order for a verified source. Do not manufacture examples.
            for row in rows:
                if row['qualified']:
                    cue=row['annotation']['ordered_evidence']
                    candidates.update(re.findall(r'\b[a-z]{3,20}(?:ed|al)\b',cue.lower()))
        # Ordinal numbers alone cannot be a generic modifier of *all* positions.
        from moc_choice_role_forms import number_spans
        candidates=sorted(w for w in candidates if not number_spans(w))
        for serial in range(0,len(candidates),4):
            test=candidates[serial:serial+4]; surviving=set(test); receipts=[]
            for j,frame in enumerate((f1,f2)):
                keys=['m','x','v','h','r','s']; order=test[:] if j==0 else list(reversed(test))
                order.insert((len(order)+1)//2 if j else 0,control)
                queries={keys[i]:frame.format(t=t) for i,t in enumerate(order)}
                prompt='Answer each hypothetical case. Use '+yes+' only when the sentence establishes the described property; otherwise use '+no+'.'
                if kind=='independence':prompt+=' ALL_OPTIONS means either value still works at the next position; MAY_DEPEND means the wording permits prior choices to restrict it.'
                choices={'type':'string','enum':([yes,no] if j==1 else [no,yes])}
                rid,ans=call(extra,sha256(json.dumps([prompt,queries,choices],sort_keys=True).encode()).hexdigest(),prompt,json.dumps(queries),obj({k:choices for k in queries}))
                receipts.append(rid)
                if ans[keys[order.index(control)]]!=no:surviving.clear()
                surviving={w for w in surviving if ans[keys[order.index(w)]]==yes}
            for word in sorted(surviving):
                if not any(w==word for w,_ in result[kind]):result[kind].append([word,receipts[-1]])
    _save(extra/'verified.json',result)
    return result
