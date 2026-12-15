"""Publish the independently recorded topic study alongside the wording experiment."""
from publish import STUDY,read,write,metric,usd

def main():
    folder=STUDY/'phase2'
    row=read(folder/'summary.json')
    c=row['counts']
    metrics=[metric('Teacher proposals',c['candidate_claims'],'First sampling pass'),
        metric('First-draft family labels',c['first_draft_unique_family_labels'],'Different labels used in the initial proposal; independent semantic diversity was not measured.'),
        metric('Teacher calls',c['calls'],f"{c['prompt_positions']:,} input and {c['decode_positions']:,} output positions"),
        metric('Contrast calculations',f"{c['verified_contrast_values']}/{c['contrast_values_total']}",'Correct per-part quantities and prices under both price bases'),
        metric('Admitted numerical graphs',c['admitted_programs'],f"Initially {c['first_pass_admissions']} admitted"),
        metric('Fresh requests served correctly',f"{c['offline_correct']}/{c['offline_total']}",'Purchases scored using the admission and an existing subtotal graph'),
        metric('Unsupported requests deferred',f"{c['correct_deferrals']}/{c['controls']}",'Teacher disconnected'),
        metric('Direct numerical sweep',f"{c['direct_correct']}/{c['direct_total']}" if c['admitted_programs'] else 'No admitted program','Finite integer domain, testable only after admission'),
        metric('Learning yield',c['cumulative_correct_purchases_per_1000_teacher_positions'],'New correct fresh purchases per 1,000 teacher positions, including failed attempts')]
    results=row['results']
    pairs=[];cases=[]
    for sample in results:
        ident=sample['id']
        baseline=dict(route='ANPM only' if 'answer' in sample['before'] and 'def' not in sample['before'] else 'ANPM deferred · offline',
                      grade=sample['before'],elapsed_ms=sample['before_ms'],positions=0)
        local=sample.get('quantity') is not None and sample.get('subtotal_cents') is not None
        candidate=dict(route='ANPM only' if local else 'ANPM deferred · offline',
                       grade=sample['after'], elapsed_ms=sample['ms'], positions=0)
        explanation=(f"The learned count passed {sample['quantity']} items to line pricing, which returned {usd(sample['subtotal_cents'])}."
                     if local else 'The public harness withheld the local price; Inkling was disconnected for this evaluation.')
        pairs.append(dict(id=ident,name=ident+' · '+sample['expected'],prompt=sample['prompt'],baseline=baseline,candidate=candidate,diagnosis=explanation))
        expected=sample['expected']
        okay=('correct' in sample['after'].lower() and 'incorrect' not in sample['after'].lower())
        cases.append(dict(name=ident,group='Scope controls' if expected=='Defer' else 'Purchases',expected=expected,predicted=sample['after'],correct=okay,
             details=dict(prompt=sample['prompt'],first_answer=sample['before'],second_answer=explanation,initial_attempt=sample['initial'],
                          pathways=sample.get('pathways',[]),format_scope=sample.get('route'))))
    purpose='Can directed probes around a single shop topic yield a second, different numerical relationship and a correct composition?'
    overview=dict(purpose=purpose,architecture='The harness gives the teacher a fictional reference and asks it to explore a relation, cost basis and exceptions. It compiles a supported relation and runs it against the existing subtotal graph.',
        baseline='The earlier pricing program is present. The new package meaning is unknown.',
        candidate='The topic study requests variations and counterfactuals, verifies them against separate arithmetic oracles, and attempts to admit an executable rule.',
        method='Scores include failed acquisition attempts. The held-out purchase prompts and their prices were excluded from the teacher messages. Bounded offline queries test the actual graphs and their deferrals.',
        result=f"{c['admitted_programs']} new program(s), {c['offline_correct']}/{c['offline_total']} fresh purchases correct and {c['correct_deferrals']}/{c['controls']} correct control deferrals.",
        limits='This selected topic and finite input range cannot estimate coverage of all topics or the contents of the weights. Single-request wall times include public routing and output formatting.')
    write(folder/'desktop-study.json',dict(schema='anpm.desktop-study.v1',iteration='topic-distillation',title='2 · Probe purchase rules around a topic',description=purpose,
          arm_names=['Before · existing price pathway','After · topic teaching'],overview=overview,metrics=metrics,cases=cases,pairs=pairs,
          method=[dict(label='Teaching budget',value=f"Measured {c['positions']:,} native positions across {c['calls']} actual calls."),
                  dict(label='Initial source audit',value=row['first_decision'].get('reason') or row['first_decision'].get('status')),
                  dict(label='Repeated source audit',value=row['repair_decision'].get('reason') or row['repair_decision'].get('status')),
                  dict(label='Ground truth',value='Independent integer calculations for delivered loose parts, per-part subtotal and per-package counterfactual.'),
                  dict(label='Serving test',value='New teacher-blocked process for previously unseen purchases. Each price requires the expected two graph IDs and passed quantity.')],
          sources=['summary.json',*row['sources']]))
if __name__=='__main__':
    main()
