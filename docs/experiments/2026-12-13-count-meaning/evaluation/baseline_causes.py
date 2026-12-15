"""Diagnose only the previous published misses on the initial checkpoint."""
import json
from pathlib import Path
from collections import Counter
from moc_choice_role_forms import number_spans
from moc_count_scope import _latest,_load,_source_id,_variables,parts,words
from moc_ram import RamAdmissions

here=Path(__file__).resolve().parent
old=here.parents[1]/'2026-12-13-count-scope/evaluation'
store=RamAdmissions(Path.home()/'.cache/anpm/study/2026-12-13-count-meaning/before')
_,prog=_latest(store);m=_load(prog[1])
rows=[]
for item in json.loads((old/'panel.json').read_bytes())['rows']:
    if item['group'] not in ('Independent eligible','Independent changed requirements','Independent missing conditions'):
        continue
    text=item['prompt'];tokens=words(text);segments=parts(tokens)
    role=m.lexical._roles(text,tokens,m.lexical.inventory(tokens))
    pair=[role[0].choices,role[0].slots] if role else None
    clauses=[]
    for seg,ask in segments:
        candidates=m.by_length.get((len(seg),ask),[])
        matches=sum(bool(_variables(pattern,seg,m.names) is not None) for pattern,_ in candidates)
        clauses.append(dict(text=text[seg[0].start:seg[-1].end],number_of_words=len(seg),as_question=ask,
                            equal_length_candidates=len(candidates),unified_candidates=matches))
    gold=[item['choices'],item['slots']] if item['policy']=='count' else None
    needed=[]
    if gold:
        for value in gold:
            if not any(x['value']==value for x in number_spans(text)):needed.append(value)
    rows.append(dict(id=item['id'],eligible=bool(gold),prompt=text,accepted_full_scope=bool(m.predict(text)),
            matches_complete_source=_source_id(tokens) in m.full_sources,has_question='?' in text,
            numeric_extractor_missing_role_values=needed,operand_only_prediction=pair,correct_operands=(gold==pair if gold else None),clauses=clauses))
positives=[r for r in rows if r['eligible']];controls=[r for r in rows if not r['eligible']]
seg=[c for r in positives for c in r['clauses']]
stats=dict(sources=len(positives),source_hits=sum(r['matches_complete_source'] for r in positives),
        correct_operand_only=sum(r['correct_operands'] for r in positives),any_operand_only=sum(bool(r['operand_only_prediction']) for r in positives),
        controls_with_operands=sum(bool(r['operand_only_prediction']) for r in controls),controls=len(controls),
        sources_without_question_mark=sum(not r['has_question'] for r in positives),sources_requiring_more_than_numeric_spans=sum(bool(r['numeric_extractor_missing_role_values']) for r in positives),
        clauses=len(seg),clauses_without_equal_length_candidate=sum(not c['equal_length_candidates'] for c in seg),
        clauses_with_equal_length_but_no_unification=sum(bool(c['equal_length_candidates']) and not c['unified_candidates'] for c in seg),
        clauses_matched=sum(bool(c['unified_candidates']) for c in seg))
(here/'baseline-causes.json').write_text(json.dumps(dict(summary=stats,cases=rows),indent=2)+'\n')
print(stats)
