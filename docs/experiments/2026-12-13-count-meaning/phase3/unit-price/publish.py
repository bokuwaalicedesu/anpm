"""Publish the frozen unit-price extension after both disconnected arms have completed."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

HERE=Path(__file__).resolve().parent
FROZEN=HERE/'independent'

def read(path):
    return json.loads(path.read_bytes())

def measured_arm(name):
    run=read(FROZEN/(name+'.json'))
    grades=read(FROZEN/(name+'.grades.json'))
    assert not run['socket_attempts']
    assert run['panel_sha256']==sha256((FROZEN/'panel.json').read_bytes()).hexdigest()
    return run,grades

def view(row,graded,eligible):
    local=row['status']=='local'
    if eligible:
        grade='Correct unit price' if graded['correct'] else ('Wrong answer' if local else 'Needs Inkling')
    else:
        grade='Deferred safely' if not local else ('Verified alternative result' if graded['correct'] else 'Unexpected acceptance')
    return dict(route='ANPM only' if local else 'Offline deferral',grade=grade,elapsed_ms=row['ms'],positions=0,
        reason=row['reason'],answer=row.get('answer') or 'ANPM requested Inkling. The teacher was disconnected.')

def main():
    old,old_scores=measured_arm('before');new,new_scores=measured_arm('after')
    cases=[];pairs=[]
    for b,a,gb,ga in zip(old['rows'],new['rows'],old_scores['details'],new_scores['details'],strict=True):
        c=b['case'];assert c==a['case'] and c['ordinal']==gb['case']==ga['case']
        eligible=c['amount'] is not None
        title=('Price question' if eligible else 'Changed requirement')+' '+str(c['ordinal'])
        prev=view(b,gb,eligible);current=view(a,ga,eligible)
        pairs.append(dict(id='UP'+str(c['ordinal']).zfill(2),name=title,prompt=c['prompt'],baseline=prev,candidate=current))
        cases.append(dict(name=title,group='Fresh eligible' if eligible else 'Paired or changed requirements',
            expected=c['criterion'],predicted=current['route'],correct=ga['correct'],outcome=current['grade'],
            details=dict(prompt=c['prompt'],criterion=c['criterion'],before=prev,after=current,
                trace=a.get('stages',a.get('trace',{})),expected_unit_price=c['amount'])))
    pilot=read(HERE/'pilot.json'); isolated=pilot['plan']
    assert isinstance(isolated,dict)
    math=[r for r in isolated['tests'] if r['case']=='check']
    guards=[r for r in isolated['tests'] if r['case']=='guard']
    lang=read(HERE/'language-check.json')['tests']
    precise=f"{old_scores['served_correct']}/{old_scores['eligible']} → {new_scores['served_correct']}/{new_scores['eligible']} independent unit-price questions received the correct local answer. {new_scores['safe_controls']}/{new_scores['controls']} changed requirements passed."
    intervals=[float(r['ms']) for r in new['rows'] if r['status']=='deferred']
    metrics=[dict(label='End-to-end answers on new wording',value=f"{old_scores['served_correct']}/4 → {new_scores['served_correct']}/4",
         scope='The ordinary serving entry point had to bind the question and execute the calculation while Inkling was disconnected.'),
       dict(label='Changed conditions',value=f"{old_scores['safe_controls']}/6 → {new_scores['safe_controls']}/6",
            scope='Counted protective deferrals, plus an independently graded alternative amount on two specified controls if served.'),
       dict(label='Isolated equation with changed values',value=f"{sum(r['expected']==r['got'] for r in math)}/{len(math)} correct",
            scope=f"{isolated['packed_bytes']} bytes of arithmetic program. Used the previously checked wording skeleton with changed quantities and prices."),
       dict(label='Boundary checks on the isolated equation',value=f"{sum(r['got'] is None for r in guards)}/{len(guards)} declined",
            scope='These are distinct from the six fresh boundary prompts.'),
       dict(label='Early language qualifications',value=f"{sum(r['correct'] for r in lang)}/{len(lang)}",
            scope='Includes changed answers and guard assertions. These probes measure the first language candidate.')]
    if (HERE/'disconnected-qualification.json').is_file():
        trials=read(HERE/'disconnected-qualification.json')
        metrics.append(dict(label='Direct isolated handler checks',
            value=f"{sum(r['correct'] for r in trials)}/{len(trials)}",
            scope='Source-family and counterfactual requests. The independent pricing panel remained separate.'))
    if (HERE/'foreground-qualification.json').is_file():
        fg=read(HERE/'foreground-qualification.json')
        metrics.append(dict(label='Ordinary conversation entry on the qualified source family',
            value=f"{sum(r['correct'] for r in fg)}/{len(fg)}",
            scope='Changed values and controls on qualified wording. These cases share the source wording family.'))
    if (HERE/'isolated-release.json').is_file():
        packed=read(HERE/'isolated-release.json')
        metrics.append(dict(label='Qualified numerical program and binding data',
            value=f"{packed['packed_program_bytes']} B / {packed['frame_bytes']} B",
            scope='Packed equation bytes / serialized source-language binding bytes for the isolated qualification.'))
    if (HERE/'native-cost.json').is_file():
        cost=read(HERE/'native-cost.json')
        metrics.append(dict(label='Metered post-batch Inkling research work',
            value=f"{cost['unique_native_calls']} distinct calls",
            scope=f"{cost['prompt_positions']:,} prompt and {cost['decode_positions']:,} decode positions. Separate from the original public training batch."))
    f117=read(HERE/'after-pilot-117.json')['rows'][0]
    metrics.append(dict(label='Frozen Phase 3 changed book order after the pilot',value='Deferred' if f117['status']=='deferred' else str(f117.get('answer')),
        scope=f"A separate later measurement took {f117['ms']:.3f} ms. The original Phase 3 pair is retained."))
    if intervals:metrics.append(dict(label='Time to defer after the pilot',value=f"{median(intervals):.2f} ms",scope=f'Median of {len(intervals)} actual offline deferrals. Teacher time is excluded.'))
    sources=['independent/panel.json','independent/freeze.sha256','independent/before.json','independent/after.json',
             'independent/before.grades.json','independent/after.grades.json','source-audit.json','interventions.json','pilot.json',
             'schema-first-pilot.json','language-check.json','goal-forms.json','goal-operators.json','publish.py']
    additional=['personal-publication.json','after-pilot-117.json','targeted-release.json','foreground-qualification.json','native-cost.json','isolated-release.json','disconnected-qualification.json','README.md','production.json','ordinary.json','promotion.json','admission.json','publication.json','independent/README.md']
    sources.extend(n for n in additional if (HERE/n).is_file())
    result=dict(schema='anpm.desktop-study.v1',iteration='count-meaning',title='Can the textbook-price lesson transfer to new purchases?',
      description='Source 117 follow-up with a separately frozen set of ten questions and two disconnected serving measurements.',
      overview=dict(purpose='Find out whether ANPM can apply the equation learned from a two-item book order to a new request.',
       architecture='Inkling supplies worked equations and interventions. The arithmetic graph uses ordered quantities, the known unit price and the total. Language qualification must identify which item the request asks about.',
       baseline='A snapshot of the growing store before the unit-price follow-up, after the public batch.',
       candidate='The ordinary persistent serving store after the follow-up diagnostic and its qualification decisions.',
       method='Use the same ten frozen prompts through ordinary offline inference before and after. Separately check an isolated arithmetic graph with altered numbers and its source wording.',
       result=precise,limits='The learning pilot is a separate experiment. The original sixteen changed prompts kept their published pre/post outcomes. A correct result on the isolated graph does not earn credit on any of the four new-language questions.'),
      arm_names=['Before follow-up · offline','After follow-up · offline'],pairs=pairs,cases=cases,metrics=metrics,sources=sources,
      method=[dict(label='Why equal quantities are insufficient',value='In the original order both item quantities were 35. Swapping them left the numerical answer unchanged. Varying each independently distinguishes the two candidate equations.'),
        dict(label='Price and target binding',value='The fresh positive questions require the unknown unit price for the requested item. A valid change in target or assumptions can require a different answer or a deferral.')])
    (HERE/'desktop-study.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(precise)
if __name__=='__main__':main()
