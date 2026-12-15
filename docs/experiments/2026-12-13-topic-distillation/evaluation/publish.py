"""Build the native experiment from captured results; no training or scoring."""
from collections import Counter
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
STUDY=HERE.parent
TITLE="1 · Teach phrasing for an existing price pathway"

def read(path):
    return json.loads(path.read_bytes())

def write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')

def usd(cents):
    return f"${cents//100}.{cents%100:02d}"

def metric(label,value,scope):
    return dict(label=label,value=str(value),scope=scope)

def arm(row):
    approved=row['http']['status']=='answered'
    return dict(route='ANPM only' if approved else 'ANPM deferred · offline',grade=row['result'],
                elapsed_ms=row['desktop_ms'],positions=0,reason=why(row))

def why(row):
    if row.get('binding_diagnosis') and row['result']=='Deferred':
        diagnosis=row['binding_diagnosis']
        missing=[s['segment'].replace('@price','the quoted price').replace('@count','the requested quantity')
                 for s in diagnosis['segments'] if not s['known_as_standalone_role']]
        if missing:
            return (f"ANPM read {diagnosis['parsed_count']} tessels and {usd(diagnosis['parsed_unit_price_cents'])}. "
                    +"No admitted full wording or combination covered the request. Unmatched clauses: "+' / '.join(missing)+".")
    if row['http']['status']=='answered':
        p=row['http']
        return f"The conversion passed {p['outputs']['quantity']} loose items to the existing unit-price pathway. The final amount was {usd(p['outputs']['subtotal_cents'])}."
    if row['expected']['action']=='defer':
        return ('Expected scope: '+row['expected']['reason']+' Recorded decision: '+str(row['http'].get('reason') or 'No verified subtotal ran.')+' An online request can continue to Inkling.')
    return 'The actual route could not bind the wording to the admitted purchase graph. The desktop attempted fallback with Inkling disabled.'

def answer(row):
    return row['http'].get('answer') or 'Deferred. '+str(row['http'].get('reason',''))

def build():
    index=read(HERE/'attribution.json')
    before=read(HERE/'before.json')['results']
    after=read(HERE/'after.json')['results']
    lookup={d['id']:d for d in read(HERE/'binding-diagnosis.json')['rows']}
    for r in after:
        if r['id'] in lookup:r['binding_diagnosis']=lookup[r['id']]
    baseline={r['id']:r for r in before}
    pairs=[];cases=[];metrics=[]
    titles={'Original purchases':'Known purchases','Fresh purchases':'Fresh purchases','Original controls':'Known controls',
            'Fresh per-strip controls':'Fresh per-strip controls','Fresh scope controls':'Other fresh controls'}
    for label,g in index['groups'].items():
        metrics.append(metric(titles[label],f"{g['before']} → {g['after']} of {g['count']}",'Correct local subtotals' if 'purchases' in label else 'Correctly deferred'))
    def contrast_score(rows):
        by_id={r['id']:r for r in rows}
        return sum(r['passed'] and by_id[r['pair']]['passed'] for r in rows if r['group']=='Fresh purchases')
    metrics.append(metric('Distinguished the price basis',f"{contrast_score(before)} → {contrast_score(after)} of 8",'Both the per-item purchase and its matched per-strip control must pass. Deferring both earns no credit.'))
    for r in after:
        first=baseline[r['id']]
        expected=r['expected']
        if expected['action']=='price' or r['group']=='Fresh per-strip controls':
            price=expected if expected['action']=='price' else baseline[r['pair']]['expected']
            name=f"{r['id']} · {price['count']} {'tessel' if price['count']==1 else 'tessels'}, {usd(price['price_cents'])} per {'item' if expected['action']=='price' else 'strip'}"
        else:
            name=r['id']+' · '+expected['reason'].split('.')[0]
        ref=usd(expected['total_cents']) if expected['action']=='price' else 'Defer'
        cases.append(dict(name=r['id'],group=titles[r['group']],expected=ref,predicted=r['result'],correct=r['passed'],
            details=dict(prompt=r['prompt'],expected_behavior=ref,first_answer=answer(first),second_answer=answer(r),
                         why=why(r),pair=r['pair'] or '',baseline_http_ms=round(first['http_ms'],3),
                         after_http_ms=round(r['http_ms'],3),quantity=r['http'].get('outputs',{}).get('quantity'),
                         pathways=r['http'].get('pathways',[]),connections=r['http'].get('connections',[]))))
        pairs.append(dict(id=r['id'],name=name,prompt=r['prompt'],baseline=arm(first),candidate=arm(r),diagnosis=why(r)))
    metrics.append(metric('Isolating the learned bindings',f"{index['baseline_equivalent_on_ablation']}/{index['rows']}",'Cases that returned to baseline when only the wording artifact was removed'))
    metrics.append(metric('Prior pathway checkpoints',str(index['checkpoint_count'])+' unchanged','Every .apm digest matches the archived personal snapshot'))
    training=[]
    for receipt in sorted((STUDY/'wording').glob('**/acquisition.json')):
        candidate=read(receipt).get('response') or {}
        if 'calls' in candidate:
            training.append((receipt,candidate))
    calls={c['id']:c for _,candidate in training for c in candidate['calls']}
    comparison=[str(path.relative_to(STUDY)) for path,_ in training]
    if calls:
        positions=sum(c['usage']['total'] for c in calls.values())
        gain=index['groups']['Fresh purchases']['after']-index['groups']['Fresh purchases']['before']
        metrics.append(metric('Wording teaching',f"{len(calls)} native calls · {positions:,} positions",'Distinct teacher requests across archived acquisition attempts; shared call IDs counted once.'))
        metrics.append(metric('Fresh coverage gained per 1,000 positions',f"{gain*1000/positions:.3f}",f"{gain} additional correct blind purchases, {positions:,} teacher positions. Excludes separate topic sampling and native bypass controls."))
    for grade in ('individual','strip'):
        path=STUDY/'bypass'/(grade+'-scored.json')
        if path.is_file():
            data=read(path); trace=data['trace']; prompt=data['messages'][-1]['content']
            label='Inkling only · '+('per item' if grade=='individual' else 'per strip')
            metrics.append(metric(label,f"{data['wall_ms']/1000:.3f} s, {usd(data['last_dollar_amount_cents'])}",'Second native bypass call after an identical warm-up. Definition supplied in the system context.'))
            cases.append(dict(name='bypass-'+grade,group='Inkling only',expected=usd(data['expected_cents']),predicted=usd(data['last_dollar_amount_cents']),
                   correct=data['correct'],details=dict(prompt=prompt,answer=trace['answer'],wall_ms=data['wall_ms'],prompt_positions=trace['prompt_rows'],decode_positions=trace['decode_rows'])))
            comparison.append(str(path.relative_to(STUDY)))
    a=index['groups']['Original purchases']; f=index['groups']['Fresh purchases']; s=index['groups']['Fresh per-strip controls']
    wrong=sum(g['false_accepts'] for g in index['groups'].values())
    method=[dict(label='Two versions of the same store',value=f"The personal snapshot began with {index['checkpoint_count']} pathway checkpoints. The candidate kept each checkpoint byte-identical and added the teacher-derived wording artifact."),
        dict(label='Original and fresh numbers',value='The original six revisit known wording. A different evaluator froze eight additional complete purchases, their per-strip counterfactuals and four scope controls before teaching. None supplied a training example.'),
        dict(label='What counts as correct',value='Both the real localhost API and ordinary desktop path must execute the proper two graph IDs and pass the exact loose-item count and integer-cent result. A deferral on a supported request counts as a miss.'),
        dict(label='What a per-strip deferral means',value='The admitted graph consumes an individual-item price. A strip price belongs to another calculation. No price was delivered by ANPM; the ordinary path requested Inkling.'),
        dict(label='Timing boundary',value='One sequential HTTP call and one desktop call per prompt in each arm. Paired timings show the ordinary desktop call with lookup, execution and formatting. Blocked fallback timings end at deferral and exclude Inkling. Training and checkpoint writes are outside these timers.')]
    overview=dict(purpose='Can Inkling teach an existing ANPM purchase calculation to recognize new wording and preserve the distinction between an item price and a strip price?',
        architecture='The tessel pathway calculates seven loose items per sleeve. The preexisting math pathway multiplies that quantity by the price per item. The teacher can supply new bindings to those same numerical operations.',
        baseline='The personal snapshot already holds the conversion and price graphs. It has no learned wording artifact for this study.',
        candidate='The same graph checkpoints with independently verified language bindings learned from Inkling. Teacher access is disabled throughout the offline comparison.',
        method='The known targets were available during teaching. A separately authored panel remained sealed until the candidate was frozen. The ablation tests the same code with the additional wording data removed.',
        result=f"Known purchases {a['before']} → {a['after']} of {a['count']}. Fresh purchases {f['before']} → {f['after']} of {f['count']}. The candidate deferred {s['after']} of {s['count']} fresh per-strip controls. Wrong prices, unexpected accepts or route disagreements: {wrong}.",
        limits='Supported inputs are bounded shop counts and USD prices. Timing here is a single observation per request. A control deferral leaves actual answering to the teacher in an online session.')
    sources=['protocol.md','evaluation/freeze.json','evaluation/panel.json','evaluation/oracle.json','evaluation/before.json','evaluation/after.json',
             'evaluation/without-wording.json','evaluation/attribution.json','evaluation/README.md','evaluation/binding-diagnosis.json','evaluation/novelty.json','wording/candidate-freeze.json',*comparison]
    write(STUDY/'desktop-study.json',dict(schema='anpm.desktop-study.v1',iteration='topic-distillation',title=TITLE,description=overview['purpose'],
          arm_names=['Before · existing ANPM','After · learned wording'],metrics=metrics,overview=overview,cases=cases,pairs=pairs,method=method,sources=sources))
    table='\n'.join(f"| {titles[k]} | {v['count']} | {v['before']} | {v['after']} | {v['ablated']} | {v['false_accepts']} |" for k,v in index['groups'].items())
    individual='\n'.join(f"| {r['id']} | {r['prompt'].replace('|','/')} | {baseline[r['id']]['result']} | {r['result']} | {baseline[r['id']]['desktop_ms']:.3f} | {r['desktop_ms']:.3f} |" for r in after)
    (HERE/'README.md').write_text(f"""# Frozen purchase-wording evaluation

{overview['purpose']}

| Group | N | Correct before | Correct after | Correct without new wording | Wrong acceptances or route errors after |
| --- | ---: | ---: | ---: | ---: | ---: |
{table}

The [question panel](panel.json) and [independent expected outcomes](oracle.json) were hashed before training. Original questions and their known misses were available to development. Complete fresh sentences, their numerical values and expected answers were withheld. The per-strip questions change just the priced noun in their paired per-item request. Correct deferral on a strip price means this particular purchase pathway refused to multiply the number of strips by seven. In an ordinary connected session the teacher can answer instead. The native comparison in the experiment records this separately.

Read-only inspection of the frozen artifact shows that all eight fresh questions yielded an integer count and dollar price, but none had a complete admitted wording. F1 differed at “each loose item **is**” where the learned price clause used “each loose item **costs**”. The count and question spans matched. The two numerical pathways did not run. No fresh purchase or its count-and-price pair occurred in the archived candidate prompts. [All binding diagnoses](binding-diagnosis.json) · [Training overlap check](novelty.json)

Matched-pair discrimination was **{contrast_score(before)}/8 before and {contrast_score(after)}/8 after**. A pair earns credit only when its per-item purchase is correct and its per-strip variant defers. A blanket refusal earns zero.

Each price requires matching execution on the actual HTTP and ordinary desktop routes, the verified source and destination graph IDs, the exact intermediate quantity and currency amount, and zero model calls. Each arm ran in a new private network namespace with teacher connections disabled and audited. We checked unchanged hashes for all {index['checkpoint_count']} earlier .apm checkpoints. Removing only the learned wording artifact restored the former outcomes on {index['baseline_equivalent_on_ablation']}/{index['rows']} questions. The receipts record semantic failures, deferrals, and the exact data passed between the graphs. [Baseline](before.json) · [Candidate](after.json) · [Remove learned wording](without-wording.json) · [Ablation and gate](attribution.json)

| Case | Prompt | Before | After | Before desktop ms | After desktop ms |
| --- | --- | --- | --- | ---: | ---: |
{individual}

One call per arm and prompt. HTTP was measured separately; a desktop timing includes all work up to returning the local answer or reaching the blocked fallback. These deferral timings exclude Inkling generation.

In the native viewer choose **Experiments → 25 · Teaching purchase language → {TITLE}**, then **Paired timings**. Select a fresh per-strip control and its matching purchase to inspect the two outcomes and the independent reason for deferral.
""")

if __name__=='__main__':
    build()
