"""Ablate noun restrictions in the old clause matcher without permitting any answer."""
from collections import Counter
import json
from pathlib import Path

from moc_count_scope import _latest, _load, _variables, parts, words, NOUNS
from moc_ram import RamAdmissions
from moc_repeated_choices import CONTRACT, Dimensions, execute
from inkling import save_report

here=Path(__file__).resolve().parent
prior=here.parent/'2026-12-13-count-scope/evaluation/panel.json'
store=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/before')
generation,program=_latest(store)
model=_load(program[1])
arithmetic=store.lookup_execution(CONTRACT)
assert arithmetic['numeric_qualified']
rows=[]
for case in json.loads(prior.read_bytes())['rows']:
    if case['group']!='Independent eligible':
        continue
    source=case['prompt']
    tokens=words(source)
    vocabulary={role:{w.text for w in tokens if w.text.isalpha()} for role in NOUNS}
    clauses=[]
    for seg,question in parts(tokens):
        pats=model.by_length.get((len(seg),question),[])
        status='No learned structure with these literals'
        if any(_variables(p,seg,model.names) is not None for p,_ in pats):
            status='Matches original pattern'
        elif any(_variables(p,seg,vocabulary) is not None for p,_ in pats):
            status='Matches after treating every word as a possible noun'
        clauses.append(dict(source=source[seg[0].start:seg[-1].end],status=status))
    lexical=model.lexical._roles(source,tokens,model.lexical.inventory(tokens)) if model.lexical else None
    predicted=[lexical[0].choices,lexical[0].slots] if lexical else None
    dims=Dimensions(case['choices'],case['slots'])
    rows.append(dict(case=case['id'],clauses=clauses,
                     manual_roles=[dims.choices,dims.slots],old_lexical_roles=predicted,
                     expected=case['expected'],actual_with_gold=execute(arithmetic['graph'],dims)))
summary=dict(clause_outcomes=dict(Counter(f['status'] for row in rows for f in row['clauses'])),
             entire_requests_covered_with_open_nouns=sum(all('No learned' not in f['status'] for f in row['clauses']) for row in rows),
             predicted_old_roles=sum(r['old_lexical_roles'] is not None for r in rows),
             correct_old_roles=sum(r['old_lexical_roles']==r['manual_roles'] for r in rows),
             correct_with_gold=sum(r['expected']==r['actual_with_gold'] for r in rows))
save_report(here/'diagnosis.json',dict(generation=generation,rows=rows,summary=summary))
print(summary)
