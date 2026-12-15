"""Have the attached teacher write short counting puzzles and qualify their contrast in isolation."""
from math import perm
from pathlib import Path

from inkling import save_report
from moc_choice_role_forms import number_spans
from moc_count_guard_language import call, obj, STRING
from moc_count_scope_teacher import GUARDS, LABEL, LABEL_PROMPT
from moc_count_scope import _literal
from moc_router_cycle import _lock

VERSION = 'independent-count-pairs-v1'
SPECS = (
    (4,3,'a craft project'), (5,2,'a short message'), (7,4,'study or work'),
    (6,3,'something from a game'), (5,3,'a pattern in a household item'), (7,2,'a ticket or receipt'),
)
RESULT = obj({'result':{'type':'integer'}})
NEUTRAL = ('Solve the entire question as written. Return its requested integer, or -1 when the complete answer '
           'is undetermined, is not an integer, or is not a single number. Do not assume omitted rules.')

def _qualification(folder,c,s,topic):
    sid, source=call(folder,'writer',
        'Write two concise, natural English word problems. Use different wording for each new setting. '
        'Never give the answer. A person must be able to answer solely from the text. Use exactly one mention '
        'of each specified amount as digits and no other digits. Phrase the result request as an ordinary question. '
        'In the second problem change only whether a previously used choice is available again.',
        f'Setting: {topic}. Exactly {s} distinct, required, ordered places; {c} possible alternatives at each. '
        'In reusable, picking at one place never narrows later options. In nonreusable, a used alternative '
        'cannot be chosen again. Ask for the total number of valid outcomes in both. Show the domain through '
        'concrete actions. Do not include the formula or a discussion of the problem.',
        obj({'reusable':STRING,'nonreusable':STRING}))
    rows=[]
    decisions={}
    native_ids={sid}
    for field,expected in (('reusable',c**s),('nonreusable',perm(c,s))):
        q=source[field].strip()
        if not 20<=len(q)<=620 or source['reusable'].casefold()==source['nonreusable'].casefold():
            return [],dict(reason='Invalid or duplicated authored problem',source=source)
        wid,answer=call(folder,field+'-oracle',NEUTRAL,q,RESULT)
        lid,a=call(folder,field+'-annotation',LABEL_PROMPT,q,LABEL)
        if wid==lid or native_ids.intersection((wid,lid)):
            raise ValueError('Each authored problem and each independent reading need distinct receipts')
        native_ids.update((wid,lid))
        decisions[field]=dict(source=q,teacher_id=sid,label_id=lid,solve_id=wid,actual=answer['result'],expected=expected)
        if (answer['result']!=expected or (a['choices'],a['slots'])!=(c,s) or
            not all(a[k] for k in ('filled','ordered','total_count')) or a['independent_reuse']!=(field=='reusable')):
            return [],dict(reason='Independent solution or scope label disagreed',checks=decisions)
        if not all(_literal(q,a[k+'_evidence']) for k in GUARDS):
            return [],dict(reason='Could not ground each teacher quotation once',checks=decisions)
        spans={}
        for role,n in (('choices',c),('slots',s)):
            candidates=[x for x in number_spans(q) if x['value']==n]
            quoted=_literal(q,a[role+'_span'])
            if len(candidates)!=1 or not quoted or not (quoted[0]<=candidates[0]['start']<candidates[0]['end']<=quoted[1]):
                return [],dict(reason='Ambiguous role quotation',checks=decisions)
            spans[role]=candidates[0]
        label=dict(prompt=q, qualified=field=='reusable', annotation=a, label_id=lid,
                   solve_id=wid, author_id=sid, spans=spans, source_group=sid)
        if field=='reusable':
            nid,nouns=call(folder,'nouns',
                'For each mathematical role, copy one noun literally from the question, with its original spelling. '
                'Name the alternatives available per place, the places that take one alternative, and the finished outcomes.',
                q,obj({r+'_noun':STRING for r in ('choices','slots','outcomes')}))
            if nid in native_ids:
                raise ValueError('The noun reading reused an earlier receipt')
            native_ids.add(nid)
            label['names']={k:v.strip() for k,v in nouns.items() if _literal(q,v.strip()) or
                            (v.strip().isalpha() and v.strip().casefold() in q.casefold().split())}
            label['names_id']=nid
            checks=[]
            for role,n,ref in (('choices',c+1,(c+1)**s),('slots',s+1,c**(s+1))):
                x=spans[role]
                sub=q[:x['start']]+str(n)+q[x['end']:]
                check_id,res=call(folder,'change-'+role,NEUTRAL,sub,RESULT)
                if check_id in native_ids:
                    raise ValueError('Numerical interventions need independent receipts')
                native_ids.add(check_id)
                if res['result']!=ref:
                    return [],dict(reason='Independent role intervention disagreed',checks=decisions)
                checks.append(dict(role=role,teacher_id=check_id,expected=ref,actual=res['result']))
            label.update(changes=checks, fixed={'choices':False,'slots':False})
        rows.append(label)
    return rows,dict(reason='Qualified both contrast members',checks=decisions)

def acquire(folder):
    root=Path(folder)
    root.mkdir(exist_ok=True,parents=True)
    with _lock(root/'acquire.lock'):
        rows=[]; outcomes=[]
        for i,(c,s,topic) in enumerate(SPECS):
            case=root/str(i)
            case.mkdir(exist_ok=True)
            verified,status=_qualification(case,c,s,topic)
            rows.extend(verified)
            outcomes.append(status)
            save_report(root/'curriculum.json',dict(version=VERSION,examples=rows,decisions=outcomes))
    return rows
