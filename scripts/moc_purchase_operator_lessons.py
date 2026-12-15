"""Distil short role-bearing purchase expressions using signed independent interventions."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import call, obj, STRING
from moc_router_cycle import _save, _lock

VERSION = 'purchase-role-operators.v1'
TASK = {
    'total':('Report the total paid for the merchandise as $44. Do not state item names, individual charges or quantities. '
             'For the contrary version, state clearly that $44 was a service charge only and excludes all merchandise.',
             {'total':'$44'}),
    'unit':('State the individual price of a plate as $5. Use the name “plate” once. '
            'For the contrary version, make $5 the price of all the plates combined.',{'known_unit_price':'$5','owner':'plate'}),
    'goal':('Request the price of one cup. Use “cup” once. '
            'For the contrary version, ask how much all the cups cost together.',{'target':'cup'}),
}
VOICES = ('brief conversational English with varied verb constructions',
          'concise printed receipts and stockroom notes with purchases described in the past tense',
          'natural requests made by a shopper to another person, without using schoolbook wording')
SCALAR=re.compile(r'\$?\d+(?:\.\d+)?')


def folder(store):
    return store.path/'purchase-role-evidence'/VERSION/contract_id(teacher_configuration())


def _author(d,role,i):
    job=d/(role+'-'+str(i));job.mkdir(parents=True,exist_ok=True)
    task,slots=TASK[role]
    system=('Write three distinct and concise phrasings of one piece of an ordinary word problem. Each phrase may be a short '
            'sentence or an independent clause with 3 to 14 words. No quoted dialogue, labels, meta-instructions or invented facts. '
            'For each give its positive wording, a short decisive verbatim anchor from it (exclude product names, numerals and dollar amounts), '
            'and a nearly matching contrary sentence with the specified different meaning. Return only the requested fields.')
    schema=obj({c+k:STRING for c in 'abc' for k in ('_text','_anchor','_contrary')})
    uid,data=call(job,'author',system,task+' Voice: '+VOICES[i]+'. Preserve the supplied dollar notation and item names.',schema)
    accepted=[]
    for c in 'abc':
        text,anchor,opposite=(data[c+'_'+k].strip().strip('"').strip() for k in ('text','anchor','contrary'))
        if not (2<=len(text.split())<=24 and len(opposite.split())<=25 and len(anchor.split())<=8 and anchor):continue
        if text.casefold()==opposite.casefold() or text.casefold().count(anchor.casefold())!=1:continue
        # The tutor sometimes quotes the complete relation, including its port.
        # Split that exact quotation at verified slot spans; the reader uses
        # the residual literals only within the signed construction.
        split=r'(?<!\w)(?:'+'|'.join(re.escape(v) for v in slots.values())+r')(?!\w)'
        anchors=[x.strip(' .?!-') for x in re.split(split,anchor,flags=re.I) if x.strip(' .?!-')]
        if not anchors:continue
        if role != 'goal' and ('?' in text or re.match(r'^(please|could you|i need|can you|report that)\b',text,re.I)):
            continue
        offsets={};valid=True
        for name,v in slots.items():
            words=list(re.finditer(r'(?<!\w)'+re.escape(v)+r'(?!\w)',text,re.I))
            if len(words)!=1:valid=False;break
            offsets[name]=words[0][0]
        if not valid:continue
        expected=['$44'] if role=='total' else ['$5'] if role=='unit' else []
        if SCALAR.findall(text)!=expected or SCALAR.findall(opposite)!=expected:continue
        if re.search(r'\b(?:instead|contrary|original|first version)\b',text,re.I):continue
        accepted.append(dict(role=role,text=text,slots=offsets,anchors=anchors,contrary=opposite,author=uid))
    return accepted

def _story(expr,role,nums):
    k,u,p,t=nums
    e=expr.strip().rstrip('.?!')
    if role=='total': e=e.replace('$44','$'+str(t))
    if role=='unit': e=e.replace('$5','$'+str(p))
    parts=[f'I bought {k} plates and {u} cups as a single order.',
           e if role=='total' else f'I paid ${t} in total for those goods',
           e if role=='unit' else f'Each plate cost ${p}',
           e if role=='goal' else 'What is the price of one cup']
    return '. '.join(x.rstrip('.') for x in parts)+'?'

def _judge(d,name,q):
    uid,data=call(d,name,'Solve exactly what this ordinary shopper asks, including which amount is requested. '
        'Give its exact value in cents as digits, without a currency sign. If the facts do not uniquely determine '
        'that amount, output UNKNOWN. Think carefully about units and what the payment covers.',
        q,obj({'answer_cents':STRING}))
    ans=str(data['answer_cents']).strip()
    return uid,'UNKNOWN' if ans.upper()=='UNKNOWN' else int(ans) if re.fullmatch(r'[0-9]{1,8}',ans) else None

def _check(d,row):
    text=row['text'];role=row['role'];case=d/'checks'/sha256((role+'\0'+text+'\0'+row['contrary']).encode()).hexdigest()
    case.mkdir(parents=True,exist_ok=True)
    calls=[]
    for name,n,expr,expected in [('positive',(4,2,5,44),text,1200),
                                 ('changed',(2,3,8,58),text,1400),
                                 ('opposite',(4,2,5,44),row['contrary'],{'total':'UNKNOWN','unit':1950,'goal':2400}[role])]:
        request=_story(expr,role,n)
        uid,value=_judge(case,name,request)
        dissent=[]
        if value!=expected and expected!='UNKNOWN':
            # A short structured answer may skip arithmetic or mix up cents
            # and dollars. Keep the vote and require a completed visible solution.
            from moc_receipt_observations import money
            dissent.append(dict(teacher_id=uid,answer=value))
            uid,value=money(case,name+'-worked-recheck',request)
        calls.append(dict(kind=name,expected=expected,observed=value,teacher_id=uid,prompt=request,dissent=dissent))
        if value!=expected:break
    qualified=len(calls)==3 and all(x['expected']==x['observed'] for x in calls)
    result={**row,'qualified':qualified,'evidence':[row['author'],*(x['teacher_id'] for x in calls)],'checks':calls}
    _save(case/'qualification.json',result);return result

def acquire(store):
    root=folder(store);root.mkdir(parents=True,exist_ok=True)
    from moc_ram_guard import require_headroom
    with _lock(root/'trainer.lock',blocking=True):
        table, seal=root/'qualified.json',root/'complete.json'
        if seal.is_file() and table.is_file():
            data=table.read_bytes()
            if json.loads(seal.read_bytes()).get('sha256')==sha256(data).hexdigest():
                return json.loads(data)
        candidates={}
        for i in range(len(VOICES)):
            for role in TASK:
                for row in _author(root,role,i):
                    candidates.setdefault((role,row['text'],row['contrary']),row)
        rows=[]
        # Bound outstanding verifications; a single-slot teacher queues these submissions.
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(_check,root,r) for r in candidates.values()]
            for future in futures:
                require_headroom()
                row=future.result()
                if row['qualified']:rows.append(row)
                _save(root/'qualified.json',rows)
        unique={}
        for row in rows:
            identity=(row['role'],row['text'])
            if identity not in unique:unique[identity]=row
            else:
                first=unique[identity]
                first['evidence']=list(dict.fromkeys([*first['evidence'],*row['evidence']]))
        rows=list(unique.values())
        _save(table,rows)
        _save(seal,dict(sha256=sha256(table.read_bytes()).hexdigest(),operators=len(rows),candidates=len(candidates)))
        return rows
