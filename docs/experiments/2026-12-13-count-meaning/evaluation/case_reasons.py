"""Explain each measured route, keeping the evaluation grade separate from diagnostic reader observations."""
from hashlib import sha256
from pathlib import Path
import json,linecache,sys
from moc_ram import RamAdmissions
from moc_count_set_language import SetReader,lookup as set_read
from moc_count_scope import _latest,_load,unresolved_alternative
from moc_count_relational_store import latest,_unpack
from moc_choice_role_forms import number_spans

h=Path(__file__).resolve().parent
files=dict(x.split('  ',1)[::-1] for x in (h/'release-installed.tsv').read_text().splitlines())
for name in ('moc_count_set_language','moc_count_scope','moc_count_relational_store'):
    p='scripts/'+name+'.py'
    assert sha256(Path(p).read_bytes()).hexdigest()==files[p]
runs=json.loads((h/'release.json').read_bytes());store=RamAdmissions(Path(runs['snapshot']))
model=_load(_latest(store)[1][1]);relation=_unpack(latest(store)[1][2])
def set_stop(q):
    obs={}
    def watch(f,event,val):
        if f.f_code is SetReader.read.__code__ and event=='return':
            d=f.f_locals;l=linecache.getline(f.f_code.co_filename,f.f_lineno).strip()
            if val is not None:why='The finite-set reader certified complete operands and grammar.'
            elif 'len(heads)' in l:why='The finite-set reader could not identify one mathematical object type.'
            elif 'not widths' in l:
                w=len({x['value'] for x in d['widths']});a=len({x['value'] for x in d['menus']})
                why=f'The finite-set reader found {w} distinct candidate widths and {a} alphabet sizes. It needs one of each.'
            elif 'not explicit' in l:why='The finite-set reader could not establish unrestricted reuse.'
            elif 'fullmatch' in l or 'parts' in l:why='The finite-set reader left a clause outside its supported grammar.'
            else:why='The finite-set reader returned without certifying a complete count.'
            obs.update(condition=l,reason=why)
        return watch
    sys.settrace(watch)
    try:set_read(store,q)
    finally:sys.settrace(None)
    return obs
out={}
for sub in ['', 'interventions','reserve','final','recombined','textbook','everyday','short-stories','last-mixed']:
    p=h/sub
    rows=json.loads((p/'release.json').read_bytes())['rows']
    cases=json.loads((p/'panel.json').read_bytes())['rows']
    for c,r in zip(cases,rows,strict=True):
        t=r['trace'];q=c['prompt'];outkey=(sub or 'main')+'/'+c['id'];diagnostics={}
        if r['status']=='local':
            witness=next((s['details'] for s in t['stages'] if s['name']=='learned_choice_roles'),{})
            kind=witness.get('kind',t.get('variant',''))
            if 'clarif' in str(kind):reason='ANPM had a learned clarification for the missing interpretation. It asked the question shown in the answer.'
            else:reason='ANPM produced its answer through '+str(kind).replace('_',' ')+'.'
            if c.get('expected') is not None and t.get('answer','').strip()==str(c['expected']):
                reason+=f" The expected calculation is {c['choices']} choices at each of {c['slots']} ordered positions."
            diagnostics['trace_witness']=kind
        elif unresolved_alternative(q):
            reason='An undecided alternative prevents executing the unrestricted-count graph.'
        elif not model.permits_new_reading(q):
            reason='The source-level rule for new readings declined this prompt. It could not authorize unrestricted counting.'
        else:
            dims,rel=relation.read(q);s=set_stop(q);stop=rel.get('stop')
            first={'no independent operand agreement':'The contextual reader did not get two agreeing witnesses for the numbers of choices and positions.',
                'operand witnesses disagree':'The candidate operands were inconsistent across independent readings.',
                'unaccounted clause':'The contextual reader found the numbers but could not verify a full clause.',
                'modifier without complete witness':'A modifier changed the reading without a complete witness.'}.get(stop)
            reason=(first or ('The contextual reader stopped at '+str(stop)+'.' if stop else 'The combined router could not certify this request.'))+' '+s.get('reason','')
            diagnostics=dict(contextual_stop=stop,finite_set=s)
        if r['status']!='local' and c['policy']!='count':
            reason+=' No number was returned. A safe deferral can occur before the specific changed condition is recognized.'
        out[outkey]={'reason':reason.strip(),'diagnostics':diagnostics,'status':r['status']}
(h/'case-reasons.json').write_text(json.dumps(out,indent=2)+'\n')
print(len(out),'case explanations')
