"""Treat a stated alphabet as values. Only a verified, completely bound frame can serve."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import re
from math import perm as nonrepeated_count

from moc_choice_role_forms import number_spans
from moc_context_links import contract_id
from moc_repeated_choices import CONTRACT,Dimensions,graph

VERSION="count-symbol-list.v1"
# An alphabet is a sequence of tokens. A numeral at the end of an unrelated
# sentence, a partial list, and a comma in an integer are not alphabet evidence.
LIST=re.compile(r'(?<![\w.,])\d(?:\s*,\s*\d){1,8}\s*,?\s+(and|or)\s+\d(?![\w.,]\d|\w)',re.I)

@dataclass(frozen=True)
class Frame:
    source:str
    alphabet:tuple
    length:int
    letters_at:tuple
    length_at:tuple
    conjunction:str

    def question(self,alphabet,length):
        sequence=', '.join(alphabet[:-1])+' '+self.conjunction+' '+alphabet[-1]
        return self.replace(sequence,str(length))

    def replace(self,letters,length):
        text=self.source
        for (a,b),word in sorted(((self.letters_at,letters),(self.length_at,length)),reverse=True):
            text=text[:a]+word+text[b:]
        return text


def parse(prompt):
    if not isinstance(prompt,str) or not 25<=len(prompt)<=650:return None
    if '<' in prompt or '>' in prompt or not re.search(r'\d\s*,',prompt):return None
    candidates=list(LIST.finditer(prompt))
    if len(candidates)!=1:return None
    group=candidates[0];alphabet=tuple(re.findall(r'\d',group[0]))
    if len(alphabet)!=len(set(alphabet)):return None
    # An adjacent numeral before the first matched value may indicate a partial
    # list with an identifier, a decimal, a range or a multi-digit member.
    before=prompt[:group.start()].rstrip();after=prompt[group.end():].lstrip()
    if re.search(r'\d\s*[,./–-]\s*$',before) or re.match(r'(?:,\s*|[-–./])\d',after):return None
    outside=[x for x in number_spans(prompt) if x['start']<group.start() or x['end']>group.end()]
    length=[x for x in outside if x['value']!=0]
    if len(length)!=1 or not 1<=length[0]['value']<=12:return None
    n=length[0]
    return Frame(prompt,alphabet,n['value'],group.span(),(n['start'],n['end']),group[1].lower())


def contract(frame):
    skeleton=' '.join(frame.replace('<alphabet>','<length>').lower().split())
    return {'domain':'basic_math','operation':'bind_enumerated_alphabet','policy':VERSION,
            'statement_id':sha256(skeleton.encode()).hexdigest()}


def lookup(store,prompt):
    f=parse(prompt)
    if not f:return None
    key=contract(f)
    rec=store.lookup_execution(key)
    if not rec or rec.get('program')!=[VERSION]:return None
    return Dimensions(len(f.alphabet),f.length),dict(rule_id=contract_id(key),target_contract_id=contract_id(CONTRACT),
            kind='qualified_symbol_alphabet',symbols=list(f.alphabet),alphabet_span=list(f.letters_at),
            slots_span=list(f.length_at),proof='Complete teacher-verified alphabet frame and ordered enumeration')


def teach(store,item):
    from moc_count_scope_teacher import _messages,_json_schema
    from moc_choice_role_teaching import _read_or_ask
    from moc_count_scope import unresolved_alternative
    q=item['prompt']; f=parse(q)
    if not f:return None
    rec=store.lookup_execution(CONTRACT)
    if not rec or not rec.get('numeric_qualified') or rec.get('graph')!=graph() or unresolved_alternative(q):return None
    receipts=[];checks=[]
    def ask(instruction,p,schema):
        return _read_or_ask(item,_messages(instruction,p),_json_schema(schema),receipts)['structured']
    def decision(k,why):
        return dict(decision=k,reason=why,checks=checks,teacher_ids=[x['id'] for x in receipts])
    flag={'type':'boolean'};num={'type':'integer'}
    scope=ask("Inspect this entire question without assuming missing PIN conventions. Does the displayed list enumerate literal selectable symbols? Is every position filled from that list? May its members repeat freely? Whenever zero occurs in the menu may the first position contain it? Is the sole goal counting all distinguishable strings with no other filter, preference, or requested quantity?",
              q,{k:flag for k in ('symbols','every_position','reuse','leading_zero','only_cardinality')})
    checks.append(dict(scope=scope))
    if not all(scope.values()):return decision('withheld','The teacher did not certify every part of the symbol-counting contract.')
    signed_grid_passed=False
    for symbols in (('0','3','6'),('2','5','8')):
        # Force actual strings, retaining leading zeros as elements of the answer.
        changed=f.question(symbols,2)
        got=ask("List every different possible complete answer under the user's rules. Output records as a comma-separated string of literal codes. Retain all digits in each record, including initial zeros. Return UNKNOWN if the rules are incomplete.",
                changed,{'records':{'type':'string'}})
        entries=[x.strip() for x in got['records'].split(',')]
        expected={''.join(t) for t in product(symbols,repeat=2)}
        matched=len(entries)==len(expected) and set(entries)==expected
        checks.append(dict(input=changed,observed=entries,expected=sorted(expected),matched=matched))
        if not matched:
            others=sorted(set('0123456789')-set(symbols))
            candidates=[*sorted(expected),symbols[0],others[0]+symbols[1],symbols[0]+others[0],symbols[1]*3]
            # Mix negative examples among positive examples. Decide membership
            # and equivalence rather than asking for the size of the set again.
            permuted=sorted(candidates,key=lambda w:sha256((q+w).encode()).digest())
            names={f"v{j}":word for j,word in enumerate(permuted)}
            concrete=changed+"\nInspect these exact recorded strings: "+", ".join(k+" = '"+w+"'" for k,w in names.items())
            answer=ask("Use the source as RULES, then judge each listed string. For each v-key return true if that exact string is an allowed complete output. Compare the strings to the full output format, including their length. Also return DISTINCT only if exchanging two unequal allowed symbols produces a different recorded output.",
                concrete,{**{k:flag for k in names},"reverse":{"type":"string","enum":["SAME","DISTINCT","UNKNOWN"]}})
            correct=all(answer[k]==(w in expected) for k,w in names.items()) and answer['reverse']=='DISTINCT'
            checks.append(dict(input=concrete,observed=answer,expected={k:w in expected for k,w in names.items()},matched=correct))
            if not correct:
                # Some teachers conflate JSON columns when judging a dozen
                # candidates at once. A complete independent row-by-row reading
                # must agree on every member and every retained negative.
                if answer['reverse']!='DISTINCT':
                    return decision('withheld','Swapped records were not counted separately.')
                for word in permuted:
                    sub=ask("Evaluate ONE completed record under the original rules. The user is now asking about membership, not the total. Each separated character is one entered symbol; the entire recorded value is a string. Return whether all entered symbols are available, whether its length is the required length, and whether the record is accepted.",
                        changed+"\nRecord to test (characters in order): ["+", ".join(word)+"]",
                        dict(symbols_available=flag,right_length=flag,accepted=flag))
                    truths=dict(symbols_available=set(word)<=set(symbols),right_length=len(word)==2,accepted=word in expected)
                    checks.append(dict(record=word,observed=sub,expected=truths))
                    if sub!=truths:
                        # A single PIN can also be read as a printed integer.
                        # Independently identify the generating rule under a
                        # contrast that changes only zero or reuse policy.
                        if signed_grid_passed:break
                        replacements=ask("Copy the exact substring in the question that decides both whether symbols can repeat and whether zero can occur first. Supply two complete replacement clauses that fit into that same sentence. In forbid_first, permit repeated digits and explicitly permit zero after the first position but not in the first. In forbid_reuse, prohibit reuse and keep a leading zero allowed. Do not change the alphabet, its size, or the length anywhere.",
                            q,{k:{"type":"string"} for k in ("quote","forbid_first","forbid_reuse")})
                        excerpt=replacements["quote"].strip().strip("?.!")
                        checks.append(dict(edits=replacements))
                        if not excerpt or q.casefold().count(excerpt.casefold())!=1:
                            return decision("withheld","Unable to ground the contrasted policy span.")
                        at=q.casefold().index(excerpt.casefold())
                        if at<f.letters_at[1] and at+len(excerpt)>f.letters_at[0]:
                            suffix=q[f.letters_at[1]:].strip(" ,;?!.")
                            if not 8<=len(suffix)<=180 or suffix.casefold() not in excerpt.casefold():
                                return decision("withheld","The proposed policy edit overlaps a bound input.")
                            excerpt=suffix
                        def edited(problem,field):
                            new=replacements[field].strip().strip("?.!")
                            if not new or len(new)>220:return ""
                            return re.sub(re.escape(excerpt),lambda _:new,problem,flags=re.I,count=1)
                        grid=[]
                        for menu,n in ((('0','3','6'),2),(('0','4','7','9'),3)):
                            original=f.question(menu,n)
                            asks=[('original',original,len(menu)**n),
                                  ('no first zero',edited(original,'forbid_first'),(len(menu)-1)*len(menu)**(n-1)),
                                  ('no repeats',edited(original,'forbid_reuse'),nonrepeated_count(len(menu),n))]
                            if len({req for _,req,_ in asks if req})!=3:
                                return decision('withheld','A proposed contrast failed to change the bound policy.')
                            for label,task,total in asks:
                                # Put changes after the old source to establish
                                # which policy is current, and request a single
                                # formula to avoid giving the verifier a menu.
                                res=ask('Solve for the total number of different complete PIN strings under the final stated policy. Return the final integer only. Give -1 if the information does not determine an answer.',
                                        task,dict(count=num))
                                actual=res['count']
                                grid.append(dict(rule=label,source=task,actual=actual,expected=total))
                                if actual!=total:
                                    # Distinguish arithmetic failure from a wrong
                                    # transition. Read the legal symbols at each
                                    # boundary without giving the expected total.
                                    picked=menu[1]
                                    transition=ask("Interpret only the input rules, regardless of the final count. Write a comma-separated list of every allowed first digit, then every legal second digit given the stated first digit. Use only distinct literal digits that the user permits at that step.",
                                        task+"\nThe digit actually selected at the first step was "+picked+".",
                                        {k:{"type":"string"} for k in ("first_symbols","next_symbols")})
                                    def observed_symbols(text):
                                        if not re.fullmatch(r"\s*[0-9](?:\s*,\s*[0-9])*\s*",text):return ()
                                        return tuple(sorted(w.strip() for w in text.split(",")))
                                    first=tuple(sorted(x for x in menu if x!="0" or label!="no first zero"))
                                    nxt=tuple(sorted(x for x in menu if x!=picked or label!="no repeats"))
                                    sets=(observed_symbols(transition['first_symbols']),observed_symbols(transition['next_symbols']))
                                    grid[-1].update(transitions=transition,expected_transitions=[first,nxt])
                                    if sets!=(first,nxt):
                                        answers=[]
                                        missing=next(d for d in "0123456789" if d not in menu)
                                        for prefix,digit in (("", "0"),("", picked),("",missing),(picked,"0"),(picked,picked),(picked,missing)):
                                            before=("The entry is still empty." if not prefix else "The entry already starts with '"+prefix+"'.")
                                            test=ask("The counting question provides rules for a device. Make ONE decision using those rules. Can the proposed next keypress be accepted at this precise position? Do not give the total number of possible strings.",
                                                task+"\n"+before+" The proposed NEXT keypress is '"+digit+"'.",
                                                {"accept_next":flag})["accept_next"]
                                            expected=digit in (nxt if prefix else first)
                                            answers.append(dict(prefix=prefix,symbol=digit,teacher=test,expected=expected))
                                            if test!=expected:break
                                        grid[-1]["membership"]=answers
                                        if len(answers)!=6 or not all(a["teacher"]==a["expected"] for a in answers):
                                            checks.append(dict(contrast_grid=grid))
                                            return decision('withheld','The tutor and finite enumerator disagreed on a boundary transition.')
                        checks.append(dict(contrast_grid=grid))
                        signed_grid_passed=True
                        break
    for task,value in ((q,len(f.alphabet)**f.length),(f.question(('0','4','7','9'),3),64)):
        got=ask('Solve this entire counting request. Return exactly its integer answer, or -1 if insufficiently specified.',task,{'answer':num})
        checks.append(dict(input=task,observed=got['answer'],expected=value))
        if got['answer']!=value:return decision('withheld','A changed alphabet or length disagreed with the independent teacher.')
    existing=store.lookup_execution(contract(f))
    if existing and existing.get('program')!=[VERSION]:return decision('withheld','Conflicting alphabet program already exists.')
    if not existing:
        store.admit(contract(f),[VERSION],dict(teacher_request_id=receipts[0]['id'],native_checks=[r['id'] for r in receipts],
                            proof='Literal menus, distinct outputs, leading-zero and repetition enumeration, and numerical interventions.'))
    return decision('verified' if existing else 'admitted','Independent examples verified the alphabet-to-cardinality binding.')
