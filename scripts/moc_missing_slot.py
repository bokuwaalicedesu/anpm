"""Learn when a specific request construction needs an unfilled, named input."""
import ctypes as C
from hashlib import sha256
import os
from pathlib import Path
import re

from moc_native_domains_core import lib as _core_lib, raise_core, take_json as _core_take_json

FORMAT = 'named-slot-clarification.v1'
MARKER = re.compile(r'\[([A-Za-z][A-Za-z _-]{0,39})\]')
FIELD = re.compile(r'[a-z]+(?: [a-z]+){0,3}')

def field_name(value):
    label=' '.join(re.split(r'[ _-]+',value.strip().casefold()))
    return label.removesuffix(' name') if label.endswith(' name') else label

def parts(prompt):
    if not isinstance(prompt, str):
        return None
    out = C.c_void_p()
    rc = _core_lib().anpm_missing_slot_parts(prompt.encode("utf-8"), C.byref(out))
    if rc < 0:
        raise_core(ValueError)
    if rc == 0:
        return None
    d = _core_take_json(out)
    return d["frame"], d["marker"], d["raw_marker"]

def contract(frame):
    out = C.c_void_p()
    if _core_lib().anpm_missing_slot_contract(frame.encode("utf-8"), C.byref(out)) != 1:
        raise_core(ValueError)
    return _core_take_json(out)

def handle(prompt, store, run, stage, admit):
    if not isinstance(prompt, str):
        return False
    root = Path(getattr(store, "path", store)).expanduser().resolve()
    out = C.c_void_p()
    rc = _core_lib().anpm_missing_slot_handle(os.fsencode(root), prompt.encode("utf-8"), C.byref(out))
    if rc <= 0:
        return False
    res = _core_take_json(out)
    run.update(route='moc', route_kind='anpm_clarification', variant='learned_missing_slot', accepted=True,
               answer=res['answer'], program=res['program'], prompt_rows=0, decode_rows=0)
    admit('hit', 'Load the verified missing-input construction', 'ok', contract=res['contract'], field=res['field'])
    stage('clarify_missing_slot', 'Ask which input the user means', 'ok',
          dict(contract_id=res['contract_id'], field=res['field'], source_marker=res['source_marker'], teacher_verified=True))
    return True

def eligible(item):
    return bool(parts(item.get('prompt')) and not item.get('image_present') and
                item.get('teacher_finish')=='eos' and item.get('teacher_answer'))

def revisit(store):
    from moc_router_cycle import _revisit_text_reviews,MISSING_SLOT_REVIEW
    return _revisit_text_reviews(store,MISSING_SLOT_REVIEW,eligible,decisions=('withheld','proposed'))

def qualify(item,store,guess):
    if not eligible(item):return None
    from moc_choice_role_teaching import _json_schema,_read_or_ask
    from moc_context_links import contract_id
    prompt=item['prompt']; text=item['teacher_answer']; src=parts(prompt)
    probes=[]
    def ask(instruction,user,schema):
        messages=[dict(role='system',content=instruction),dict(role='user',content=user)]
        return _read_or_ask(item,messages,_json_schema(schema),probes)['structured']
    def withheld(reason):
        return dict(decision='withheld',reason=reason,proposed_domain=guess,rules=[],quantity_probes=probes)
    typ={'type':'string'}
    packet=ask('Analyze this user request and its actual teacher answer. If the teacher explicitly asks for a missing named input, identify the input using a short common noun phrase, copy an exact short quote from the answer that shows it is missing, and propose one genuine substitute label for this same input in square brackets. Supply one concrete real-world value that would fill the input. Write one shorter paraphrase that still independently asks for the same underlying topic and keeps the ORIGINAL square bracket marker exactly once. Otherwise set missing=false. Return only structured fields.',
        prompt+'\n--- Teacher answer ---\n'+text,dict(missing={'type':'boolean'},field=typ,quote=typ,alias=typ,replacement=typ,paraphrase=typ))
    field=field_name(packet['field']); quote=packet['quote'].strip()
    if not packet['missing'] or not (8<=len(quote)<=350 and quote.casefold() in text.casefold() and FIELD.fullmatch(field)
                                    and field in quote.casefold()):return withheld('The visible teacher answer did not ground a missing input.')
    new=packet['paraphrase'].strip(); nxt=parts(new)
    alias=packet['alias'].strip()
    if '[' not in alias and ']' not in alias:
        alias='['+alias+']'
    replacement=packet['replacement'].strip()
    if not (nxt and nxt[1]==src[1] and nxt[0]!=src[0] and MARKER.fullmatch(alias) and
            re.fullmatch(r"[\w .'-]{1,64}",replacement) and len(new)<=len(prompt)*2):
        return withheld('Proposed paraphrase, replacement or marker failed binding.')
    alias_prompt=prompt.replace(src[2],alias)
    alias_key=parts(alias_prompt)[1]
    if alias_key==src[1]:return withheld('The proposed marker repeats the original.')
    schema={'action':{'type':'string','enum':['ask','filled','preserve','other']},'field':typ}
    classify=('Read this complete request independently. Does the answer genuinely require a missing input? '
              'Return ask only when the task needs a real value and the request supplies none. '
              'Return filled when the value is supplied, preserve when a template or literal is requested, and other for any other case. '
              'Name the missing input using a short common noun (if none, use an empty string).')
    variants=[(prompt,'ask'),(new,'ask'),(alias_prompt,'ask'),
              (prompt.replace(src[2],replacement),'filled'),
              ('Write a reusable template for the following request and preserve the literal marker '+src[2]+
               ' in your output. Do not fill it or ask for a value.\n'+prompt,'preserve')]
    for q,expected in variants:
        result=ask(classify,q,schema)
        if expected=='filled' and result['action'] in ('filled','other'):
            # A yes/no classification alone cannot identify which input was provided.
            value=ask('Identify the real-world subject explicitly named in this request for information. '
                      'Give its name copied verbatim from the request. If it is an unfilled variable, return an empty value.',
                      q,{'value':typ})
            subject=value['value'].strip()
            # The teacher may name the entity with its descriptor (e.g. Tokyo subway system).
            if not (0<len(subject)<=len(replacement)+32 and q.count(subject)==1 and
                    len(re.findall(r'(?<!\w)'+re.escape(replacement)+r'(?!\w)',subject,re.I))==1):
                return withheld('The subject in the filled request was not independently identified.')
            continue
        if result['action']!=expected or (expected=='ask' and field_name(result['field'])!=field):
            return withheld('Independent teacher judgments did not distinguish missing, filled and literal requests.')
    prog=[FORMAT,field,*sorted([src[1],alias_key])]
    contexts=[contract(src[0]),contract(nxt[0])]
    for ctx in contexts:
        prior=store.lookup_execution(ctx)
        if prior and list(prior.get('program',[]))!=prog:
            return withheld('Existing construction has a different qualified slot binding.')
    evidence=dict(source='Inkling visible omission and independent filled/literal controls',teacher_request_id=item['teacher_id'],
                  field=field,source_quote=quote,probe_ids=[p['id'] for p in probes])
    for ctx in contexts:store.admit(ctx,prog,evidence)
    return dict(decision='admitted',proposed_domain=guess,rules=[],reason='Verified missing input, named replacement and literal-preservation controls.',
                quantity_probes=probes,slot_construction=dict(field=field,paraphrase=new,alias=alias,contexts=[contract_id(c) for c in contexts]))
