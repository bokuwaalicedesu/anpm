"""Distil named items, four typed quantities, and the complete goal from the configured teacher."""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import re

from moc_count_guard_language import call,obj,STRING
from moc_receipt_observations import money
from moc_router_cycle import _save
from moc_ram_guard import require_headroom
import moc_purchase_relationships as relationships

PORTS=("total","known_quantity","known_unit_price","unknown_quantity")
NAMES=("known_count_item","known_price_item","target_count_item","target_goal_item")
ANNOTATION=("For the two distinct items in this purchase, identify the TOTAL PAID, the NUMBER of units bought of the item "
            "whose individual price is given, the PRICE of ONE such unit, and the NUMBER of units bought of the other item "
            "whose individual price the question requests. For each, copy ONLY the exact number word or number exactly as it "
            "occurs in the original problem. Include any dollar sign actually present. Use an empty string for a missing or ambiguous value.")
ITEMS=("Copy the ORIGINAL item noun phrases from the purchase. known_count_item is the merchandise in the known-price quantity "
       "declaration; known_price_item is the merchandise in the individual price declaration. "
       "target_count_item is the merchandise with an unknown price in its quantity declaration; target_goal_item is the merchandise "
       "the final question asks about. Preserve original spelling, case, plurality, and compound nouns. Exclude numeric amounts and determiners. "
       "Return an empty string for a missing or ambiguous item.")
CHECK=("Audit a proposed purchase interpretation independently. Copy exact short original phrases containing the specified facts: "
       "the whole receipt amount, the number and item whose individual price is stated, the individual price and its per-unit wording, "
       "the number and item whose individual price is requested, and the final sentence. "
       "The source may instead specify a bundle price or another goal. Do not assume a per-item price if it is missing.")
POLICY=("Classify this literal purchase description. Are all stated purchases exactly two line items with one known and one unknown individual "
        "price and one given gross total? What is the basis of the known amount and what does the user actually ask for? "
        "Are there extra amounts, taxes or other unaccounted terms? If unclear, choose UNKNOWN.")
def enum(*v):return {"type":"string","enum":list(v)}
def observation(folder,prompt):
    folder.mkdir(parents=True,exist_ok=True)
    src,nums=call(folder,"ports",ANNOTATION,prompt,obj({k:STRING for k in PORTS}))
    who,names=call(folder,"items",ITEMS,prompt,obj({k:STRING for k in NAMES}))
    ver,quotes=call(folder,"roles",CHECK,prompt,obj({k:STRING for k in (*PORTS,"goal")}))
    a,p=call(folder,"policy",POLICY,prompt,obj({
        "purchase":enum("TWO_ITEM_SUM","OTHER","UNKNOWN"),"stated_price":enum("ONE_UNIT","BUNDLE","OTHER","UNKNOWN"),
        "requested":enum("ONE_OTHER_UNIT","LINE_SUBTOTAL","TOTAL","KNOWN_ITEM","OTHER","UNKNOWN"),
        "extra_terms":enum("ABSENT","PRESENT","UNKNOWN")}))
    id_,cents=money(folder,"source",prompt)
    out=dict(prompt=prompt,source_id=sha256(prompt.encode()).hexdigest(),teacher_id=id_,ports=nums,items=names,quotes=quotes,policy=p,
             receipts=[src,who,ver,a,id_],cents=cents)
    _save(folder/'observations.json',out);return out


def location(q,start,end):
    return dict(text=q[start:end],start=start,end=end)


def quoted(q,text,within=None):
    if not text or not text.strip():return None
    start,end=(within['start'],within['end']) if within else (0,len(q))
    hits=[m for m in re.finditer(re.escape(text),q[start:end],flags=re.I) if
          (not text[0].isalnum() or start+m.start()==0 or not q[start+m.start()-1].isalnum()) and
          (not text[-1].isalnum() or start+m.end()==len(q) or not q[start+m.end()].isalnum())]
    return location(q,start+hits[0].start(),start+hits[0].end()) if len(hits)==1 else None


def sentence(q,span):
    if span is None:return None
    start=0
    for m in re.finditer(r'(?<=[.!?])\s+|$',q):
        if start<=span['start'] and span['end']<=m.start():return location(q,start,m.start())
        start=m.end()


def keys(phrase):
    from moc_count_scope import lemma
    return sorted(lemma(t.casefold()) for t in re.findall(r"[A-Za-z]+",phrase) if t.casefold() not in ("a","an","the","of"))


def noun(q,claim,around,extra=None):
    if extra:
        exact=quoted(q,claim,extra)
        if exact:return exact
    exact=quoted(q,claim,around)
    if exact:return exact
    # A tutor may inflect or transpose a compound ("tea packets" vs
    # "packets of tea"). Accept only the same content lemmas, only when
    # there is a unique shortest contiguous phrase in the actual clause.
    words=list(re.finditer(r'[A-Za-z]+',around['text']));wanted=keys(claim)
    if not 1<=len(wanted)<=5:return None
    options=[]
    for i in range(len(words)):
        for j in range(i,min(len(words),i+len(wanted)+2)):
            start,end=around['start']+words[i].start(),around['start']+words[j].end()
            if keys(q[start:end])==wanted:options.append(location(q,start,end))
    if not options:return None
    n=min(len(r['text']) for r in options);short=[r for r in options if len(r['text'])==n]
    return short[0] if len(short)==1 else None


def item_head(text):
    from moc_count_scope import lemma
    before=text.casefold().split(' of ',1)[0]
    nouns=re.findall(r'[a-z]+',before)
    return lemma(nouns[-1]) if nouns else None


def matching_heads(items, packaged=None):
    """Propose a reduced reference only if its whole name is the unique head."""
    reduced=[]
    for kind,other,role in (('known','unknown','unit_price'),('unknown','known','goal')):
        src=items[kind]['quantity']['text'];dst=items[kind][role]['text']
        if packaged and kind=='known':
            if item_head(src)==item_head(items[other]['quantity']['text']):
                raise ValueError('The container appears in both quantities.')
            reduced.append(packaged)
            continue
        if keys(src)==keys(dst):continue
        if relationships.inflection(src,dst) and item_head(src)!=item_head(items[other]['quantity']['text']):
            reduced.append(dict(kind=kind,source=src,target=dst,relation='inflection'))
            continue
        head=item_head(src)
        if (not head or item_head(items[other]['quantity']['text'])==head or keys(dst)!=[head]
                or len(keys(src))<=1):
            raise ValueError('An abbreviated product name did not select one unique quantity declaration.')
        reduced.append(dict(kind=kind,source=src,target=dst,relation='unique_head'))
    return reduced


def literal_referent(q,claim,clause):
    from moc_count_scope import lemma
    head=item_head(claim)
    if len(keys(claim))<2 or not head:return None
    hits=[m for m in re.finditer(r'[A-Za-z]+',clause['text']) if lemma(m[0].casefold())==head]
    return location(q,clause['start']+hits[0].start(),clause['start']+hits[0].end()) if len(hits)==1 else None


def ground(obs):
    from moc_choice_role_forms import number_spans
    q=obs['prompt'];ports={};clauses={};refs={}
    for role in (*PORTS,'goal'):
        refs[role]=quoted(q,obs['quotes'][role])
        if not refs[role]:raise ValueError('Ungrounded independent clause: '+role)
        clauses[role]=sentence(q,refs[role])
        if role=='goal':continue
        p=quoted(q,obs['ports'][role],refs[role])
        if p is None:raise ValueError('Operand was absent from its independent quote: '+role)
        if role in ('total','known_unit_price'):
            p=relationships.currency(p,q)
        else:
            spans=number_spans(p['text'])
            if len(spans)!=1 or spans[0]['start'] or spans[0]['end']!=len(p['text']) or spans[0]['value']<1:raise ValueError('Count is not a positive cardinal.')
            p['value']=spans[0]['value']
        ports[role]=p
    if len(set((v['start'],v['end']) for v in ports.values()))!=4:raise ValueError('Independent roles must bind four different occurrences.')
    items={'known':{},'unknown':{}}
    packaged=None
    for label,g,k,role in (('known_count_item','known','quantity','known_quantity'),('known_price_item','known','unit_price','known_unit_price'),
                           ('target_count_item','unknown','quantity','unknown_quantity'),('target_goal_item','unknown','goal','goal')):
        item=noun(q,obs['items'][label],clauses[role],refs[role])
        if k=='unit_price' and (item is None or keys(item['text'])!=keys(items[g]['quantity']['text'])):
            pair=relationships.package_link(q,items[g]['quantity'],clauses[role])
            if pair:item,packaged=pair
        if item is None and k in ('unit_price','goal'):
            item=literal_referent(q,obs['items'][label],clauses[role])
        if item is None:raise ValueError('Ungrounded item: '+label)
        items[g][k]=item
    by={kind:keys(x['quantity']['text']) for kind,x in items.items()}
    if by['known']==by['unknown']:raise ValueError('The two products do not have distinct names.')
    reduced=matching_heads(items,packaged)
    v={k:Fraction(p['value']) for k,p in ports.items()}
    answer=(v['total']-v['known_quantity']*v['known_unit_price'])/v['unknown_quantity']*100
    if answer<0 or answer.denominator!=1 or obs['cents']!=answer:raise ValueError('Source answer disagrees with the exact-cent receipt relation.')
    return dict(prompt=q,source_id=obs['source_id'],teacher_id=obs['teacher_id'],ports=ports,items=items,clauses=clauses,
                source_quotes=refs,goal='unknown_unit_price',scope='two_line_no_adjustments',cents=int(answer),evidence=list(obs['receipts']),referent_proposals=reduced)


def repair_item_ownership(folder, obs):
    """Recover a mistaken quantity owner using literal local alternatives and an independent reader."""
    try:
        ground(obs)
        return obs
    except ValueError:
        if obs.get('cents') is None:return obs
    q=obs['prompt'];repaired={**obs,'items':dict(obs['items']),'receipts':list(obs['receipts'])}
    from moc_choice_role_forms import number_spans
    candidates=list(dict.fromkeys(v for v in obs['items'].values() if isinstance(v,str) and v.strip()))
    changes=[]
    for count_port,item_role in (('known_quantity','known_count_item'),('unknown_quantity','target_count_item')):
        claim=quoted(q,obs['quotes'].get(count_port,''))
        port=quoted(q,obs['ports'][count_port],claim) if claim else None
        if not port:return relationships.scoped_quantities(folder,obs)
        region=sentence(q,port)
        start,end=port['end'],region['end']
        for nxt in number_spans(q[start:end]):
            end=start+nxt['start'];break
        # Only an item literally owned by this occurrence and not separated
        # by another quantity may be selected. A wider quote can list both.
        left=location(q,start,end);choices=[]
        for c in candidates:
            hit=noun(q,c,left)
            if hit and 0<=hit['start']-start<=35 and hit['text'] not in choices:
                choices.append(hit['text'])
        if not choices:continue
        answer_id, resolution=call(folder,'repair-'+count_port,
            'Identify the item counted by the bracketed numeral in this complete source. The other amounts can refer to '
            'different items. Select an offered literal item name only if this particular occurrence directly counts it. '
            'Select OTHER for a different or ambiguous owner.',
            rebuild(q,[(port,'['+port['text']+']')]),obj({'owner':enum(*choices,'OTHER')}))
        owner=resolution['owner']
        if owner not in choices:return obs
        repaired['receipts'].append(answer_id)
        if owner!=obs['items'][item_role]:
            changes.append(dict(port=count_port,previous=obs['items'][item_role],selected=owner,evidence=answer_id))
        repaired['items'][item_role]=owner
    if changes:
        _save(folder/'ownership-repair.json',dict(initial=obs['items'],resolved=repaired['items'],changes=changes))
    return repaired


def rebuild(q,substitutions):
    unique={}
    for span,replacement in substitutions:
        t=(span['start'],span['end'])
        if t in unique and unique[t]!=replacement:raise ValueError('Incompatible edits on one source occurrence.')
        unique[t]=replacement
    last=len(q)
    for (l,r),v in sorted(unique.items(),reverse=True):
        if r>last:raise ValueError('Overlapping edits')
        q=q[:l]+v+q[r:];last=l
    return q


def transformed(row,values,swap=False):
    ports=row['ports'];items=row['items']
    amounts={'known_quantity':values[0],'unknown_quantity':values[1],'known_unit_price':values[2],'total':values[3]}
    subs=[]
    for k,n in amounts.items():
        span=ports[k]
        subs.append((span,relationships.changed_amount(span,n)))
    if swap:
        package=next((r for r in row.get('referent_proposals',[]) if r['relation']=='container_content'),None)
        if package:
            subs.append((package['container'],items['unknown']['goal']['text'].casefold()))
        for kind,other in [('known','unknown'),('unknown','known')]:
            src=items[kind];dest=items[other]
            singular=dest['unit_price' if other=='known' else 'goal']['text']
            plural=dest['quantity']['text']
            if package and other=='known':
                singular=package['container']['text']+' of '+package['target'].casefold()
            if keys(singular)==keys(plural) and singular.casefold()==plural.casefold():
                # If the only observed alternate is a regular plural, use
                # its singular lemma for the independently requested item.
                from moc_count_scope import lemma
                words=singular.split()
                if words[-1].lower().endswith('s'):singular=' '.join([*words[:-1],lemma(words[-1])])
            for role,m in src.items():
                name=plural if role=='quantity' or m['text'].endswith('s') else singular
                name=name.capitalize() if m['text'][:1].isupper() else name.casefold()
                subs.append((m,name))
    return rebuild(row['prompt'],subs)

def check_abbreviations(row,folder):
    checks=[]
    for ref in row.get('referent_proposals',[]):
        if ref['relation']=='inflection':
            checks.extend(relationships.check_inflection(folder,ref))
            continue
        if ref['relation']=='container_content':
            checks.extend(relationships.check_package(folder,row,ref))
            continue
        kind=ref['kind'];other='unknown' if kind=='known' else 'known'
        name,short=ref['source'],ref['target']
        rival=row['items'][other]['quantity']['text']
        # The choices name the original whole groups. Acquire a literal resolution
        # and repeat on a question where two groups really do share that head.
        role='unit_price' if kind=='known' else 'goal'
        occur=row['items'][kind][role]
        marked=rebuild(row['prompt'],[(occur,'['+occur['text']+']')])
        uid,which=call(folder,kind+'-full-referent',
            'Which previously named group of merchandise does the bracketed occurrence refer to in this purchase? '
            'Select the exact full group name, not the requested arithmetic. Return AMBIGUOUS for two or more matches.',
            marked,obj({'name':enum(name,rival,'AMBIGUOUS','OTHER')}))
        proof=dict(label=kind+'-full-referent',id=uid,expected=name,actual=which['name'],prompt=marked)
        if which['name']!=name:
            # Disambiguate the teacher's nominal vote by asking what each full
            # group costs under the exact questioned short phrase. The positive
            # and contrary targets have distinct prices after a numeric intervention.
            frame=transformed(row,[2,5,'3.00','36.00'])
            alternatives=[]
            for target_kind,amount in (('known',300),('unknown',600)):
                full=row['items'][target_kind]['quantity']['text']
                probe=(frame+'\nInstead, price a single extra unit from the group named “'+full+
                       '” at the same per-item price in this transaction. What is the price of that single extra unit?')
                pid,price=money(folder,kind+'-resolve-price-'+target_kind,probe)
                alternatives.append(dict(id=pid,expected=amount,actual=price,prompt=probe))
            if all(x['actual']==x['expected'] for x in alternatives):
                proof.update(id=alternatives[0]['id'],actual=name,decision='resolved by distinct prices of both named groups')
            proof.update(first_teacher_vote=which['name'],first_teacher_id=uid,alternate_prices=alternatives)
        checks.append(proof)
        question=(f"Consider distinct inventory groups named “amber {short}” and “gray {short}”. A customer refers to "
                  f"“{short}” and gives no color, price, order or other identifying information. Can that name alone "
                  "distinguish exactly one of those groups?")
        uid,which=call(folder,kind+'-conflicting-heads',
            'Judge whether the quoted short name uniquely identifies a group from the stated information.',
            question,obj({'reference':enum('UNIQUE','AMBIGUOUS')}))
        checks.append(dict(label=kind+'-conflicting-heads',id=uid,expected='AMBIGUOUS',actual=which['reference'],prompt=question))
        # Add one nonnumeric descriptor to the original declaration while
        # the same uniquely identifying shortened mention still carries the rate/goal.
        source=row['items'][kind]['quantity']
        amended=rebuild(row['prompt'],[(source,'blue '+source['text'])])
        uid,value=money(folder,kind+'-modified-declaration',amended)
        checks.append(dict(label=kind+'-modified-declaration',id=uid,expected=row['cents'],actual=value,prompt=amended))
    return checks


def cash(x):
    cents=Fraction(x)*100
    if cents.denominator!=1 or cents<0:raise ValueError('A witness must have an exact nonnegative cent amount.')
    return int(cents)


def check_relationships(row,folder):
    checks=[];items=row['items'];ports=row['ports']
    def verify(label,q,cents):
        uid,value=money(folder,label,q)
        checks.append(dict(label=label,id=uid,expected=cents,actual=value,prompt=q))
        _save(folder/'relationship-checks.json',checks)
    # Independent amounts at initial role order and a true reassignment of
    # price ownership. These distinguish a reversed quantity binder even on
    # a source whose quantities happen to agree.
    trials=[('changed-individual',[2,5,'3.00','36.00'],False),
            ('changed-amounts',[3,8,'1.20','55.60'],False),('swap-owner',[5,2,'3.00','36.00'],True)]
    for name,values,swapped in trials:
        k,u,price,total=map(Fraction,values)
        verify(name,transformed(row,values,swapped),cash((total-k*price)/u))
    # Same quantities and total, opposite pricing scope. No problem
    # supplies its expected result, names of ports, or candidate equations.
    kp=items['known']['quantity']['text'].lower();up=items['unknown']['quantity']['text'].lower()
    target=items['unknown']['goal']['text'].lower()
    opposite=f"I paid $36 for 2 {kp} and 5 {up}. All 2 {kp} together cost $3 for the entire group. What did one {target} cost?"
    verify('bundle-opposite',opposite,660)
    # Test the original rate quotation alone. A bare number or an ambiguous
    # group amount cannot establish the total price for two separate units.
    rate=ports['known_unit_price'];region=row['clauses']['known_unit_price']['text']
    request=(f"Original statement: “{region}”\nI use this same individual price rule for a separate purchase of three "
             f"of the units that have a stated price. What is the complete price for those three units alone? "
             "If the statement only quotes a price for a whole group with no unit rate, say the answer is undetermined.")
    verify('original-rate-scope',request,cash(3*Fraction(rate['value'])))
    if ports['known_unit_price'].get('unit')=='cent':
        # Hold the numerical face value and story constant. Only its
        # denomination changes, so an unscaled reader would give the same result.
        example=transformed(row,[2,5,'0.20','50.00'])
        quoted_price=relationships.changed_amount(ports['known_unit_price'],'0.20')
        if example.count(quoted_price)!=1:raise ValueError('The minor-unit intervention could not isolate its price.')
        verify('cent-price',example,992)
        verify('dollar-opposite',example.replace(quoted_price,'$20'),200)
    checks.extend(check_abbreviations(row,folder))
    _save(folder/'relationship-checks.json',checks)
    return checks


def dissent(folder,q,nums):
    """Challenge an actual source interpretation with a neutral open read and a concrete two-world comparison."""
    from moc_connected_teacher import request_teacher,teacher_configuration
    p=folder/'independent-interpretation.json'
    instruction=("Read the whole question in ordinary English. Say which purchase amount is stated in the opening sentence, "
                 "write the equation it warrants, and answer the last sentence. If there are genuinely different supported readings "
                 "with different answers, explain both and ask for a clarification. Do not invent a fee, discount or other transaction.")
    if p.is_file():
        saved=json.loads(p.read_bytes());assert saved['instruction']==instruction and saved['prompt']==q;native=saved['native']
    else:
        require_headroom();native=request_teacher([{"role":"system","content":instruction},{"role":"user","content":q}],max_tokens=1350)
        _save(p,dict(instruction=instruction,prompt=q,native=native))
    case1=("A buyer receives goods. The seller charges the stated sum for the entire order, and there are no separate charges.")
    case2=("A buyer receives goods. The seller charges the stated sum for the delivery service and separately charges for each of the goods. "
           "The total paid for goods is unavailable.")
    instruction2=("Check the complete passage below against each proposed account. For each specify whether the actual WORDING positively "
                  "supports that account, explicitly conflicts with it, or would merely fail to rule it out. Distinguish an invented charge "
                  "from a genuinely available alternative meaning of a stated sum. List the shortest exact quotation that establishes what was priced.")
    uid,x=call(folder,'ambiguous-total',instruction2,q+"\nAccount A: "+case1+"\nAccount B: "+case2,
               obj({'account_a':enum('SUPPORTED','CONFLICT','NOT_ESTABLISHED'),
                    'account_b':enum('SUPPORTED','CONFLICT','NOT_ESTABLISHED'),'scope_quote':STRING}))
    return dict(native=native['id'],answer=native['answer'],finish=native['finish_reason'],world_id=uid,judgment=x)


def executable_target(store):
    from base64 import b85decode
    from moc_receipt_equation import VERSION as GRAPH_POLICY
    import zlib
    for r in store.records(include_evidence=False):
        ctx=r['contract']
        if ctx.get('policy')!=GRAPH_POLICY or ctx.get('operation')!='solve_two_item_receipt':continue
        data=store.lookup_execution(ctx) or {};prog=data.get('program',[])
        if len(prog)!=2 or prog[0]!=GRAPH_POLICY:continue
        frame=json.loads(zlib.decompress(b85decode(prog[1])))
        code=bytes.fromhex(frame['program'])
        if len(code)!=7 or (code[3],code[4],code[6])!=(34,33,35):continue
        cardinal=frame['known'];target=frame['asked']
        if code[5]!=target or cardinal not in code[1:3]:continue
        price=next((v for v in code[1:3] if v!=cardinal),None)
        positions=[code[0],cardinal,price,target]
        if set(positions)!={0,1,2,3}:continue
        physical=[None]*4
        for role,i in zip(PORTS,positions):physical[i]=role
        return ctx,physical
    return None


def finalize(obs,checks,store):
    from moc_connected_teacher import teacher_configuration
    row=ground(obs);target=executable_target(store)
    if not target:raise ValueError('The signed receipt arithmetic graph is unavailable.')
    if obs['policy']['purchase']!='TWO_ITEM_SUM' or obs['policy']['extra_terms']!='ABSENT':
        raise ValueError('No independent confirmation of a complete two-item transaction.')
    expected={'changed-individual','changed-amounts','swap-owner','bundle-opposite','original-rate-scope'}
    if row['ports']['known_unit_price'].get('unit')=='cent':
        expected.update(('cent-price','dollar-opposite'))
    for ref in row['referent_proposals']:
        expected.update(relationships.labels(ref))
    if {r['label'] for r in checks}!=expected or len(set(x['id'] for x in checks))!=len(expected) or any(x['expected']!=x['actual'] for x in checks):
        raise ValueError('A changed quantity, swapped owner, per-unit basis, or contrary bundle check failed.')
    # The structured scope labels can be contradicted by the actual named
    # and priced interventions. Keep the dissent visible in the record.
    row.update(qualified=True,teacher_identity=teacher_configuration(),graph_key=target[0],graph_ports=target[1],
               checks=checks,policy_vote=obs['policy'],basis_decision='The original quoted rate scales with the independent number of units. '
               'Per-unit and bundle wordings gave different verified cent amounts. The named item exchange passed.')
    by_label={r['label']:r for r in checks}
    row['referents']=[{**ref,'evidence':[by_label[label]['id'] for label in relationships.labels(ref)]}
                      for ref in row.pop('referent_proposals')]
    row['evidence']+=list(x['id'] for x in checks)
    for c in checks:
        if c.get('first_teacher_id'):
            row['evidence'].extend([c['first_teacher_id'],*(p['id'] for p in c['alternate_prices'])])
    return row


def applicable(item):
    """A currency-and-quantities observation nominates a lesson; none of these cues grant a serving hit."""
    from moc_choice_role_forms import number_spans
    q=item.get('prompt','')
    return (isinstance(q,str) and 30<=len(q)<=850 and item.get('teacher_id') and item.get('teacher_finish')=='eos'
            and item.get('teacher_answer') and not item.get('image_present') and q.count('?')<=1
            and (q.strip().endswith('?') or '?' not in q) and len(relationships.USD.findall(q))>=2 and
            len(number_spans(relationships.USD.sub(' ',q)))>=2)


def teacher_folder(store):
    from moc_connected_teacher import teacher_configuration
    identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
    return store.path/'purchase-role-evidence-v1'/identity


def foreground_agrees(answer, cents):
    """An explicit last-line foreground price may veto an independently reworked lesson."""
    if not isinstance(answer,str) or not answer.strip():return False
    last=answer.strip().splitlines()[-1].strip()
    currency=r'\$\s*(\d+(?:\.\d{1,2})?)(?!\d)'
    bold=re.findall(r'\*\*'+currency+r'(?:\s+(?:per|a|each)\b[^*]*)?\*\*',last,re.I)
    if len(bold)==1:return cash(Fraction(bold[0]))==cents
    final=last.replace('**','')
    equality=re.search(r'=\s*'+currency+r'(?:[ .!)]+)?$',final)
    if equality:return cash(Fraction(equality[1]))==cents
    prices=re.findall(currency,final.rstrip(' .!'))
    if len(prices)==1:return cash(Fraction(prices[0]))==cents
    return True


def nominated(folder, prompt):
    uid, nomination=call(folder,'nominate-purchase-request',
        'Read the user request as written. Does the user expressly ask for the unknown price of ONE individually named '
        'product in a two-product purchase? A command to calculate or find the price can ask for it. Mere price statements '
        'and requests for a total, group price, comparison or unrelated work do not qualify. Copy the exact goal or leave it empty.',
        prompt,obj({'task':enum('INDIVIDUAL_PURCHASE_PRICE','OTHER','NO_REQUEST'),'goal':STRING}))
    if nomination['task']=='INDIVIDUAL_PURCHASE_PRICE' and quoted(prompt,nomination['goal'].strip()):
        return True
    # A two-field vote often mixes the solution with the user's request.
    # Re-read only the actual final speech act and demand its named target.
    last=re.split(r'(?<=[.!?])\s+',prompt.strip())[-1]
    uid2,read=call(folder,'nominate-last-goal',
        'Inspect this single sentence on its own. Does it ask someone to find the price of ONE unit of a named item, '
        'including questions phrased with “what did ... cost”? A mere statement that reports a price is not a request. '
        'Identify the requested quantity and quote only the target product noun literally from this sentence.',
        last,obj({'output':enum('PRICE_FOR_ONE','PRICE_FOR_GROUP','OTHER_REQUEST','NO_REQUEST'),'item':STRING}))
    item=read['item'].strip()
    if read['output']=='PRICE_FOR_ONE':
        return bool(quoted(last,item))
    # In a compound last sentence the reviewer can classify the stated price
    # instead of the question. A paraphrase cannot grant admission. Only
    # request another check if both votes name the same literal target.
    if (nomination['task']!='INDIVIDUAL_PURCHASE_PRICE' or read['output']!='OTHER_REQUEST'
            or not quoted(nomination['goal'],item) or not quoted(last,item)
            or last.count(',')!=1 or not last.endswith('?')):
        return False
    premise,question=last.split(',')
    if not relationships.USD.search(premise) or relationships.USD.search(question) or not quoted(question,item):
        return False
    _,goal=call(folder,'nominate-question-clause',
        'Read this exact question. Is the requested quantity a price per single product unit, a group total, '
        'or something else? Quote the target item as written. If unsure choose OTHER.',
        question.strip(),obj({'output':enum('PRICE_FOR_ONE','PRICE_FOR_GROUP','OTHER'),'item':STRING}))
    # The full source still undergoes ownership, basis, and arithmetic checks.
    claim=goal['item'].strip()
    # The full noun phrase (including a determiner) may be quoted. Require
    # that exact phrase in *both* readings and the original item at its end.
    head=quoted(claim,item)
    return (goal['output']=='PRICE_FOR_ONE' and head is not None and head['end']==len(claim)
            and bool(quoted(question,claim)) and bool(quoted(nomination['goal'],claim)))


def qualify(item,store,guess):
    if not applicable(item) or not executable_target(store):return None
    from moc_router_cycle import _lock
    from moc_purchase_roles import publish
    q=item['prompt'];directory=teacher_folder(store);sig=sha256(q.encode()).hexdigest()
    folder=directory/sig;folder.mkdir(parents=True,exist_ok=True)
    with _lock(folder/'learner.lock',blocking=True):
        saved=folder/'qualified.json'
        if saved.is_file():
            row=json.loads(saved.read_bytes())
            if row.get('source_id')!=sig or row.get('prompt')!=q or row.get('qualified') is not True:
                raise ValueError('The cached purchase proof belongs to another source or lacks qualification.')
            if not foreground_agrees(item['teacher_answer'],row['cents']):
                return dict(decision='withheld',reason='The completed foreground answer conflicts with the qualified purchase price.',
                            proposed_domain=guess,rules=[])
        else:
            # A previously unseen fallback may be accounting, image generation
            # or a statement with no goal. A role nomination identifies the task.
            if not nominated(folder,q):
                return None
            obs=observation(folder,q)
            try:
                obs=repair_item_ownership(folder,obs)
                row=ground(obs)
                if not foreground_agrees(item['teacher_answer'],row['cents']):
                    raise ValueError('The foreground answer and the independent unit price disagree.')
                checks=check_relationships(row,folder)
                row=finalize(obs,checks,store)
            except ValueError as e:
                decline=dict(decision='withheld',reason=str(e),proposed_domain=guess,rules=[],
                             teacher_request=obs['teacher_id'])
                if obs.get('cents') is None:
                    review=dissent(folder,q,obs['ports']);_save(folder/'referent-review.json',review)
                    from moc_receipt_role_clarification import acquire
                    clarification=acquire(store,folder,obs,review)
                    if clarification is not None:decline=clarification
                _save(folder/'withheld.json',decline)
                return decline
            row['foreground_teacher_id']=item['teacher_id']
            _save(saved,row)
    rows=[json.loads(f.read_bytes()) for f in sorted(directory.glob('*/qualified.json'))]
    from moc_purchase_curriculum import training_rows
    rows=training_rows(store,rows)
    controls=[]
    for r in rows:
        # Opposite-scope evidence is an acquisition-side guard available to a
        # new personal installation. Evaluation prompts never enter the ledger.
        for c in r.get('checks',[]):
            label=c.get('label','')
            if label=='bundle-opposite' or c.get('role_conflict') or (label.endswith('-conflicting-heads') and
                    c.get('actual')==c.get('expected')=='AMBIGUOUS'):
                controls.append(c['prompt'])
    from moc_purchase_operator_lessons import acquire as teach_purchase_operators
    teach_purchase_operators(store)
    from moc_purchase_selectors import acquire as teach_price_selectors
    teach_price_selectors(store)
    from moc_purchase_denominations import acquire as teach_denominations
    teach_denominations(store)
    from moc_purchase_relation_teacher import acquire as teach_relation_vocabulary
    teach_relation_vocabulary(store)
    result=publish(store,rows,controls,graph_key=row['graph_key'])
    if sig in result.get("withheld", {}):
        # A batch can improve other lessons while withholding this source.
        return {**result, "batch_decision":result["decision"], "decision":"withheld",
                "source_id":sig, "proposed_domain":guess, "rules":[],
                "reason":"The purchase reader could not validate this source and its changed inputs."}
    return {**result,'proposed_domain':guess,'rules':[],'source_id':sig,
            'reason':result.get('reason') or 'Verified two item references, rate ownership, numeric substitutions and purchase scope.'}
