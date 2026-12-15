"""Measure the independent positive panel after unsealing. Diagnostic inputs never enter learning."""
from pathlib import Path
import json
from moc_count_scope import _latest, _load, _variables, parts, words
from moc_ram import RamAdmissions
from moc_repeated_choices import CONTRACT, Dimensions, execute

here = Path(__file__).resolve().parent
rows = json.loads((here/'panel.json').read_bytes())['rows']
snapshot = Path(json.loads((here/'post-gate.json').read_bytes())['snapshot'])
store = RamAdmissions(snapshot)
generation, program = _latest(store)
model = _load(program[1])
record = store.lookup_execution(CONTRACT)
assert record['numeric_qualified']
out = []
for row in rows:
    if row['group'] != 'Independent eligible':
        continue
    prompt = row['prompt']
    clauses = []
    for tokens, question in parts(words(prompt)):
        patterns = model.by_length.get((len(tokens), question), ())
        witnesses = {source for pattern, source in patterns if _variables(pattern, tokens, model.names) is not None}
        clauses.append(dict(text=prompt[tokens[0].start:tokens[-1].end], compatible_training_sources=len(witnesses)))
    actual = execute(record['graph'], Dimensions(row['choices'], row['slots']))
    out.append(dict(id=row['id'], clauses=clauses, expected=row['expected'], with_supplied_operands=actual))
summary = dict(cases=len(out), arithmetic_correct=sum(o['expected']==o['with_supplied_operands'] for o in out),
               with_unmatched_clause=sum(any(not c['compatible_training_sources'] for c in o['clauses']) for o in out),
               matched_clauses=sum(bool(c['compatible_training_sources']) for o in out for c in o['clauses']),
               total_clauses=sum(len(o['clauses']) for o in out))
(here/'transfer-diagnostic.json').write_text(json.dumps(dict(summary=summary, rows=out,
        method='Post-evaluation diagnostic. Gold operands supplied only to the pre-existing arithmetic graph; compare actual clause signatures to the released qualified fragment inventory. No teacher calls or training.'),indent=2)+'\n')
print(summary)
