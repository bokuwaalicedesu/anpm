"""Learn when a quoted amount needs a scope decision before a verified purchase graph can run."""
from base64 import b85decode
from contextvars import ContextVar
from fractions import Fraction
from hashlib import sha256
import json
import re
import zlib

from moc_choice_role_forms import _NAMES, _WORDS
from moc_context_links import contract_id, remember

VERSION = 'receipt-total-scope.v1'
SELECTED = ContextVar('purchase_total_scope_reply', default=None)
NUMBER = re.compile(r'(?<!\w)(?:\$\d+(?:\.\d{1,2})?(?![\d.,]\d)|\d+|' + _NAMES + r')(?!\w)', re.I)
QUESTION = ('A teacher is explaining ambiguity in a two-product purchase. Write two different possible replacement sentences '
            'for the first sentence, each using the exact monetary amount. One must explicitly make the stated sum the total '
            'price of all the merchandise; the other must explicitly make it solely the delivery service fee. In the last field '
            'give one natural affirmative/negative clarification question asking whether the amount is the total paid for all items. Do not give a solution.')
FEE = ('Write a single short English sentence, under 12 words. State explicitly that the given sum covers ONLY the shipping fee '
       'and does not cover any merchandise. Use the exact dollar amount. Do not include any product names.')


def frame(prompt):
    if not isinstance(prompt, str) or len(prompt) > 850 or '$' not in prompt:
        return None
    matches = list(NUMBER.finditer(prompt))
    if len(matches) != 4:
        return None
    spans, signature, end = [], [], 0
    for m in matches:
        raw = m[0].lower().replace('-', ' ')
        cash = raw.startswith('$')
        if cash: amount = Fraction(raw[1:])
        elif raw.isdigit() and len(raw) <= 6: amount = Fraction(int(raw))
        elif raw in _WORDS: amount = Fraction(_WORDS[raw])
        else: return None
        if amount <= 0 or amount > 1000000: return None
        spans.append((m.start(), m.end(), amount))
        signature.extend([prompt[end:m.start()], '@money' if cash else '@units'])
        end = m.end()
    signature.append(prompt[end:])
    text = ' '.join(''.join(signature).casefold().replace('’', "'").split())
    return {'domain':'purchase_clarification', 'operation':'resolve_merchandise_total',
            'policy':VERSION, 'frame':sha256(text.encode()).hexdigest()}, spans


def teaching_examples(folder, obs, review):
    from moc_receipt_role_teacher import call, obj, STRING, enum, observation, money, ground, check_relationships
    q = obs['prompt']
    lead, separator, rest = q.partition('. ')
    dispute = review.get('judgment') or {}
    amount = obs['ports']['total']
    if (not separator or dispute.get('account_b') != 'SUPPORTED' or dispute.get('scope_quote','').rstrip('.').casefold() != lead.casefold()
            or obs['cents'] is not None or review.get('finish') != 'eos' or not frame(q)):
        raise ValueError('No confirmed ambiguous opening amount in a four-port receipt.')
    sub = folder/'clarification'
    sub.mkdir(exist_ok=True)
    author, proposed = call(sub, 'propose', QUESTION, q, obj({'merchandise':STRING, 'shipping':STRING, 'clarify':STRING}))
    clauses = [s.strip(' .') for s in proposed['merchandise'].split(';') if amount in s and
               not any(re.search(r'\b' + re.escape(obs['ports'][k]) + r'\b', s, re.I) for k in ('known_quantity','unknown_quantity'))]
    question = proposed['clarify'].strip()
    if len(clauses) != 1 or question.count(amount) != 1 or not question.endswith('?') or len(question) > 180:
        raise ValueError('The teacher did not provide a scope-specific, parameterized question and affirmative clause.')
    work = folder/'scope-contrast'
    work.mkdir(exist_ok=True)
    negative_id, neg = call(work, 'fee-only', FEE, amount, obj({'sentence':STRING}))
    alternative = neg['sentence'].strip().rstrip('.')
    if alternative.count(amount) != 1 or '?' in alternative or len(alternative.split()) > 22:
        raise ValueError('The excluded amount needs one independently stated contrary clause.')
    positive, negative = (s+'. '+rest for s in (clauses[0].capitalize(), alternative))
    restrict_id, scope = call(work, 'check-explicit-exclusion',
        'Compare the exact two opening sentences. Does each sentence EXPLICITLY say the sum covers only the service '
        'or excludes the goods? Merely describing a delivery cost does not say whether a total for all delivered goods was meant. '
        'Look for actual restrictive wording that rules out the goods. Quote its exact words, or return an empty quote if absent.',
        'A: '+lead+'.\nB: '+alternative+'.',
        obj({'a':enum('EXPRESSLY_EXCLUDES','NO_EXPRESS_EXCLUSION'),'b':enum('EXPRESSLY_EXCLUDES','NO_EXPRESS_EXCLUSION'),
             'quote_b':STRING}))
    signed = [restrict_id]
    if scope['b']!='EXPRESSLY_EXCLUDES' or not scope['quote_b'].strip() or scope['quote_b'].strip(' .').casefold() not in alternative.casefold():
        raise ValueError('The contrasting fee needs an explicit restriction.')
    if scope['a']=='EXPRESSLY_EXCLUDES':
        # A lexicalized noun such as “delivery” can prompt the teacher to infer a
        # service charge. Asking to confirm it is safe, while an express exclusion
        # means that question was already answered. Request a syntax-level witness.
        witness, syntax = call(work,'exclusion-syntax',
            'Perform a literal syntactic annotation on A and B. Copy the EXACT focus adverb or negated verb phrase '
            'that restricts the sum to one purpose or explicitly rules out merchandise. Bare positive nouns, names, '
            'prices and the positive verb “cost” are not exclusion markers. Output NONE if there is no such operator. '
            'Do not infer purchasing policy from what was named. Use an exact substring or NONE.',
            'A: '+lead+'.\nB: '+alternative+'.', obj({'operator_a':STRING,'operator_b':STRING}))
        signed.append(witness)
        a,b=syntax['operator_a'].strip(),syntax['operator_b'].strip()
        if not b or b.upper()=='NONE' or b.casefold() not in alternative.casefold():
            raise ValueError('The restrictive alternative does not contain its claimed operator.')
        if a.upper()!='NONE':
            if a.casefold() in lead.casefold():
                raise ValueError('The original contains the claimed restriction.')
            # A witness copied from B into A did not occur in A. Use only
            # real source tokens, and do not show B to this independent reader.
            words=list(dict.fromkeys(re.findall(r"[^\W\d_]+",lead)))
            if not words or len(words)>25: raise ValueError('Unbounded source scope.')
            uid, only=call(work,'original-only-syntax',
                'Given exactly this one literal sentence, pick a token from it that is grammatically a focus adverb, '
                'a negative, or an exclusivity modifier explicitly limiting coverage of the amount. '
                'A service noun, an article or a positive verb without any restrictive marker does not qualify. '
                'Pick NONE if none of the supplied tokens has this grammatical role.',
                lead+'.',obj({'marker':enum('NONE', *words)}))
            signed.append(uid)
            marker = only['marker']
            if marker!='NONE':
                # Test the disputed word in exactly the same predicate. Changing
                # only its grammatical subject must yield a determinate purchase.
                # This checks the scope of the predicate without accepting a vote.
                if b.casefold() in lead.casefold() or lead.casefold().split().count(marker.casefold())!=1:
                    raise ValueError('The original contains an explicit or unresolved restrictive marker.')
                cut = next(m.start() for m in re.finditer(r'\b'+re.escape(marker)+r'\b', lead, re.I))
                uid2, contrast=call(work,'counterfactual-subject',
                    'Extract the complete bare grammatical subject of the amount predicate from the given sentence, '
                    'quoting its original words exactly. Give a second subject noun phrase which means all the '
                    'merchandise together and which can grammatically replace that subject. No verb, punctuation, '
                    'number, money amount or fee in the replacement. Do not change the predicate.',lead+'.',
                    obj({'original_subject':STRING,'all_goods_subject':STRING}))
                signed.append(uid2)
                prefix, replacement = contrast['original_subject'].strip(),contrast['all_goods_subject'].strip()
                if prefix!=lead[:cut].strip() or not re.fullmatch(r"[A-Za-z '-]{3,55}",replacement):
                    raise ValueError('The exclusive reading cannot be refuted by changing only the subject.')
                alt_q = replacement+' '+lead[cut:]+'. '+rest
                rid,cents = money(work,'same-predicate-all-goods',alt_q)
                signed.append(rid)
                known = Fraction(obs['ports']['known_unit_price'].lstrip('$'))
                from moc_choice_role_forms import number_spans
                base = number_spans(obs['ports']['known_quantity'])
                need = number_spans(obs['ports']['unknown_quantity'])
                if len(base)!=1 or len(need)!=1 or not need[0]['value'] or cents!=100*(Fraction(amount.lstrip('$'))-known*base[0]['value'])/need[0]['value']:
                    raise ValueError('The shared price predicate did not qualify under an all-merchandise subject.')
    yes = observation(work/'included', positive)
    no = observation(work/'excluded', negative)
    if no['cents'] is not None:
        raise ValueError('The teacher gave a numerical price for an explicitly missing merchandise total.')
    # The arithmetic prompt can exhaust its budget on a genuinely insufficient problem.
    # Require a separately completed neutral decision; a truncated refusal is insufficient.
    refusal_id, refusal = call(work, 'missing-scope-decision',
        'Determine whether the price of the requested single item is uniquely determined by the complete wording. '
        'Name the missing quantity if one is required. Indicate whether a merchandise total is GIVEN or MISSING. '
        'Quote the words establishing what the first dollar amount covers. Ask one short question for the needed input.',
        negative, obj({'value':enum('UNIQUE','UNDETERMINED'), 'goods_total':enum('GIVEN','MISSING'),
                       'quote':STRING, 'question':STRING}))
    if (refusal['value'],refusal['goods_total']) != ('UNDETERMINED','MISSING') or not refusal['quote'].strip() or refusal['quote'].strip(' .').casefold() not in alternative.casefold():
        raise ValueError('The explicit fee-only alternative lacks independently verified missing-input evidence.')
    follow = refusal['question'].strip()
    if not follow.endswith('?') or len(follow)>180 or NUMBER.search(generic_followup(follow)): raise ValueError('The missing amount lacks a bounded clarification question.')
    grounded = ground(yes)
    checks = check_relationships(grounded, work/'included')
    known = Fraction(grounded['ports']['known_quantity']['value']) * Fraction(grounded['ports']['known_unit_price']['value'])
    unknown = Fraction(grounded['ports']['unknown_quantity']['value'])
    original = Fraction(grounded['ports']['total']['value'])
    item = grounded['items']['unknown']['goal']['text'].strip().lower()
    recovery = []
    for index, value in enumerate((original, original + unknown)):
        dec = str(int(value)) if value.denominator == 1 else f'{float(value):.2f}'
        probe = negative + ' Additional information: the total price of the merchandise alone is $' + dec + '. What did one ' + item + ' cost?'
        req, cents = money(work, 'supplying-missing-'+str(index), probe)
        expected = 100*(value-known)/unknown
        if cents is None or cents != expected: raise ValueError('Supplying the missing merchandise amount failed an independent arithmetic check.')
        recovery.append(req)
    return yes, checks, question, follow, [author, *signed, negative_id, refusal_id, *recovery], alternative


def reply_contract(parent):
    return {'domain':'purchase_clarification','operation':'recognize_charge_only_reply','policy':VERSION,'parent':contract_id(parent)}


def acquire_charge_replies(store,key,folder,question):
    from moc_receipt_role_teacher import call,obj,STRING,enum
    work=folder/'scope-contrast'
    uid,data=call(work,'short-customer-answers',
        'A shopper is answering the given clarification question. Write two different brief and natural replies, '
        'three to seven words each, which unambiguously mean the payment was only for the service of delivering the goods. '
        'Do not use money amounts, product names, or the word no. Write replies, with no extra explanation.',
        question,obj({'first':STRING,'second':STRING}))
    options=[];ids=[uid]
    for i,option in enumerate(data.values()):
        option=option.strip().rstrip('.!').casefold()
        if not re.fullmatch(r"[a-z' -]{4,65}",option) or not 2<=len(option.split())<=9 or option in options:continue
        check,read=call(work,'short-reply-meaning-'+str(i),
            'What does this customer reply, in this dialogue, say about the first amount? Select INCLUDED if the '
            'merchandise is included, EXCLUDED if the amount was purely a delivery charge, UNKNOWN for ambiguous or irrelevant.',
            'Question: '+question+'\nCustomer: '+option,obj({'coverage':enum('INCLUDED','EXCLUDED','UNKNOWN')}))
        if read['coverage']=='EXCLUDED':options.append(option);ids.append(check)
    if options:
        store.admit(reply_contract(key),[VERSION,*options],dict(teacher_request_id=uid,native_checks=ids))

def acquire(store, folder, obs, review):
    from moc_receipt_role_teacher import finalize
    from moc_router_cycle import _save
    try:
        yes, checks, question, follow, evidence, contrary = teaching_examples(folder, obs, review)
        row = finalize(yes, checks, store)
        q = obs['prompt']; key, spans = frame(q)
        original = q.index('. ')+2
        amended = yes['prompt'].index('. ')+2
        amount = obs['ports']['total']
        positions = []
        for name in row['graph_ports']:
            if name == 'total':
                start = q[:original].find(amount)
                if start < 0 or q[:original].count(amount) != 1: raise ValueError('Opening amount cannot be uniquely grounded.')
                end = start + len(amount)
            else:
                s = row['ports'][name]
                start, end = s['start']-amended+original, s['end']-amended+original
                if q[start:end] != s['text']: raise ValueError('A purported shared operand changed across the scope intervention.')
            ids = [i for i,(a,b,_) in enumerate(spans) if (a,b)==(start,end)]
            if len(ids) != 1: raise ValueError('Incomplete correspondence between verified source and serving frame.')
            positions.append(ids[0])
        if sorted(positions) != list(range(4)): raise ValueError('The four price operands must bind independently.')
        target = contract_id(row['graph_key'])
        total_idx = row['graph_ports'].index('total')
        # A context-bound natural language reply can be copied from the actual negative lesson.
        options = [contrary.casefold().replace(amount.casefold(), '{amount}').rstrip('.')]
        program = [VERSION,target,bytes(positions).hex(),str(total_idx),question.replace(amount,'{amount}'),follow,*options]
        prior = store.lookup_execution(key)
        if prior and prior['program']!=program: raise ValueError('Conflicting independently verified scope prompts.')
        store.admit(key,program,dict(teacher_request_id=obs['teacher_id'],native_checks=list(dict.fromkeys([*obs['receipts'],review['native'],
            review['world_id'],*row['evidence'],*evidence])),basis='Compared inclusion, charge-only and independently supplied merchandise amounts.'))
        remember(store.path,key,'confirmed_merchandise_total',row['graph_key'],'purchase_amounts','unit_price')
        result = dict(decision='verified' if prior else 'admitted',reason='The total needs a scope clarification before a numerical answer.',
                    proposed_domain='purchase_clarification',rules=[],contract=key,contract_id=contract_id(key),target=target)
        try:
            acquire_charge_replies(store,key,folder,question)
        except ValueError as e:
            result['additional_reply_lesson']={'decision':'withheld','reason':str(e)}
        _save(folder/'clarification-admission.json',result)
        return result
    except ValueError as e:
        _save(folder/'clarification-withheld.json',{'reason':str(e)})
        return None


def generic_followup(question):
    """A tutor may restate the same question with the original example quantities.
    Keep its complete, quantity-free first question when it supplied that alternative.
    """
    first, joined, rest = question.partition(' or ')
    if (joined and NUMBER.search(rest) and not NUMBER.search(first)
            and re.match(r"^(?:what|which|how)\b", first, re.I) and len(first.split()) >= 4):
        return first.rstrip(' ?')+'?'
    return question


def selected_reply(pending, answer):
    if not pending or not isinstance(answer,str): return None
    text = answer.casefold().strip().rstrip('.!').strip()
    if pending['kind']=='scope':
        choice = {'yes':'include','no':'exclude'}.get(text)
        if not choice and text in pending.get('options',[]): choice = 'exclude'
        if choice: return {**pending,'choice':choice,'reply':answer}
    elif pending['kind']=='goods_total':
        m = re.fullmatch(r'(?:\$(\d{1,7}(?:\.\d{1,2})?)|(\d{1,7}(?:\.\d{1,2})?)(?: dollars?)?)',text)
        if m: return {**pending,'choice':'supply','amount':m.group(1) or m.group(2),'reply':answer}
    return None


def handle(prompt,store,run,stage,admission):
    selected=SELECTED.get()
    if (isinstance(prompt, str) and hasattr(store, "path")
            and (not hasattr(store, "measure") or store.measure().get("pending_records", 0) == 0)):
        import ctypes as _C
        from moc_native_purchase import lib as _pur_lib, take_json, to_json_bytes
        out = _C.c_void_p()
        sel_b = to_json_bytes(selected) if selected else None
        rc = _pur_lib().anpm_receipt_role_clarification_serve_ex(
            str(store.path).encode("utf-8"), prompt.encode("utf-8"), sel_b, _C.byref(out)
        )
        if rc == 0:
            return False
        if rc == 1:
            d = take_json(out)
            run.update(
                route="moc",
                route_kind=d["route_kind"],
                accepted=True,
                variant="purchase_total_clarification",
                answer=d["answer"],
                purchase_scope=d["purchase_scope"],
                contract_id=d["contract_id"],
            )
            if "purchase_clarification_pending" in d and d["purchase_clarification_pending"] is not None:
                run["purchase_clarification_pending"] = d["purchase_clarification_pending"]
            for st in d.get("stages", ()):
                stage(st["name"], st["summary"], st["status"], st["details"])
            adm = d.get("admission")
            if adm:
                admission(adm["kind"], adm["summary"], adm["status"], contract=adm["contract"])
            else:
                admission("served", "Resolve the missing scope of the purchase amount", "ok",
                          contract=d.get("contract"))
            return True
    resumed=selected and selected['reply']==prompt
    source=selected['source'] if resumed else prompt
    result=frame(source)
    if not result: return False
    key, spans=result
    rec=store.lookup_execution(key)
    if not rec: return False
    program=rec['program']
    if len(program)<6 or program[0]!=VERSION: return False
    target=store.lookup_execution_id(program[1])
    if not target or (resumed and selected['key']!=contract_id(key)): return False
    positions=bytes.fromhex(program[2]); total=int(program[3])
    values=[spans[i][2] for i in positions]
    a,b,_=spans[positions[total]]
    shown=source[a:b]; options=[s.replace('{amount}',shown.casefold()) for s in program[6:]]
    extra=store.lookup_execution(reply_contract(key))
    if extra and extra['program'][:1]==[VERSION]:
        options.extend(extra['program'][1:])
    transition=selected['choice'] if resumed else 'question'
    if transition=='question':
        answer=program[4].replace('{amount}',shown); kind='scope'
    elif transition=='exclude':
        answer=generic_followup(program[5]); kind='goods_total'
    else:
        if transition=='supply': values[total]=Fraction(selected['amount'])
        from moc_receipt_algebra import run as execute
        from moc_receipt_equation import VERSION as numeric_policy
        if target['program'][0]!=numeric_policy: return False
        packed=json.loads(zlib.decompress(b85decode(target['program'][1])))
        cents=100*execute(bytes.fromhex(packed['program']),values)
        if cents.denominator!=1 or cents<0: return False
        answer=f'${int(cents)//100}.{int(cents)%100:02d}'; kind=None
    info=dict(source_contract=contract_id(key),target_contract=program[1],transition=transition)
    run.update(route='moc',route_kind='anpm_clarification' if kind else 'anpm_only', accepted=True,
               variant='purchase_total_clarification',answer=answer,purchase_scope=info,contract_id=info['source_contract'])
    if kind: run['purchase_clarification_pending']=dict(key=info['source_contract'],source=source,kind=kind,options=options)
    stage('purchase_scope','Check what the quoted amount covers','executed',info)
    if not kind: stage('price_equation','Execute admitted unit-price graph with confirmed merchandise total','executed',
                       dict(contract=program[1],operands=list(map(str,values)),answer=answer))
    admission('served','Resolve the missing scope of the purchase amount','ok',contract=key)
    return True
