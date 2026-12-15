"""Publish raw, independently graded session receipts to the desktop Experiments view."""
import argparse
import json
from pathlib import Path
from statistics import median
from grade import read, write

HERE=Path(__file__).resolve().parent
KINDS={'teach':'Inkling and admission','hold':'Clarification or deferral','fresh':'New full request','follow':'Conversational transfer','mixed':'Ordered composition','recall':'Recall'}
ROUTES={'inkling':'Inkling fallback','moc':'ANPM only','hybrid':'ANPM and Inkling'}
def measurement(label,value,scope): return dict(label=label,value=value,scope=scope)
def fixture(h): return ', '.join(f'{v} {k}' for k,v in h.items()) or 'empty'
def latency(x): return f'{x:,.3f} ms' if x<100 else f'{x/1000:.2f} s'

def build(target):
    scores=read(target/'scores.json')
    previous=read(HERE/'development-01'/'scores.json')
    outcomes=scores['rows']
    primary=[r for r in outcomes if not r['id'].startswith('E')]
    reserve=[r for r in outcomes if r['id'].startswith('E')]
    warm=[r for r in outcomes if r['kind'] not in ('hold','teach')]
    controls=[r for r in outcomes if r['kind']=='hold']
    lessons=[r for r in outcomes if r['kind']=='teach']
    def ratio(rows): return f"{sum(int(r['correct']) for r in rows)}/{len(rows)}"
    raw={r['id']:r for p in target.glob('session_?.json') for r in read(p)['rows']}
    checks=read(target/'audit.json')
    recovered=read(target/'lessons.json')
    memory=recovered['recovered_memory']
    initial_runs=read(HERE/'before-boundaries.json')
    bypass={r['id']:r for r in read(target/'bypass.json') if r['pass_number']==2}
    cases=[]
    for r in outcomes:
        evidence=raw[r['id']]
        answer=r['answer'] or ''
        before=fixture(r['before']); after=fixture(r['actual'])
        c=evidence['result'].get('conversation') or {}
        expected='Preserve holdings and clarify or defer' if r['kind']=='hold' else fixture(r['expected'])
        details={'case_id':r['id'],'Prompt':r['prompt'],'Visible answer':answer,'Answer supplied by':ROUTES.get(r['route'],r['route']),
                 'Holdings before':before,'Expected holdings after':fixture(r['expected']),'Observed holdings after':after,
                 'Response time':latency(r['wall_ms']),'Foreground Inkling calls':r['calls'],'Foreground Inkling positions':r['positions'],
                 'Operation trace':c.get('steps',[]),'Updated holdings':c.get('committed'), 'Request IDs':[n['id'] for n in evidence['native_calls']]}
        if r['kind']=='teach':
            q=evidence['result'].get('qualification',{})
            details.update({'Primary Inkling only':latency(evidence['native_calls'][0]['teacher_ms']),
                            'Additional qualification, validation and admission':latency(q.get('elapsed_ms',0)),
                            'Admission':evidence['result'].get('admission')})
        cases.append(dict(name=r['id']+' · '+KINDS[r['kind']], group=('Untouched reserve' if r in reserve else 'Frozen sessions')+' · '+r['session'][-1],
                          expected=expected,predicted=answer,correct=r['correct'],details=details))
    pairs=[]
    for ident,control in bypass.items():
        r=next(x for x in outcomes if x['id']==ident)
        pairs.append(dict(id=ident,name=ident+' · '+KINDS[r['kind']],prompt=r['prompt'],
            baseline=dict(elapsed_ms=control['wall_ms'],route_kind='inkling_only',positions=sum(control['native_counts']),
                          grade=control['answer'],timing_scope='Second consecutive bypass of this exact prompt. Measured foreground wall time.'),
            candidate=dict(elapsed_ms=r['wall_ms'],route_kind='fallback' if r['kind']=='teach' else 'anpm_only',positions=r['positions'],
                           grade=r['answer'],timing_scope='Full natural turn, including any synchronous qualification and admission.')))
    source=str(target.relative_to(HERE))
    docs=['README.md','METHOD.md','panel.json','multiple-items.json','reserve.json','oracle.json','reserve-oracle.json','before.sha256','reserve.sha256',
          'baseline.json','before-boundaries.json','development-01/scores.json',source+'/scores.json',source+'/audit.json',source+'/bypass.json',source+'/lessons.json',source+'/environment.json']
    docs.extend(source+'/'+p.name for p in sorted(target.glob('session_?.json')))
    title='Learning who gives or receives across a conversation'
    answer_ms=[r['wall_ms'] for r in warm]
    checkpoints=sorted((target/'store').glob('*.apm'))
    background=[]
    for p in (target/'store'/'router-teaching-v1'/'probes').rglob('*.json'):
        item=read(p)
        background.append({'request_id':item.get('request_id'),'prompt':item.get('prompt_positions',0),'decode':item.get('decode_positions',0)})
    summary=dict(
        metrics=[measurement('Primary sessions',ratio(primary),'Natural conversational turns with frozen prompts and holdings'),
                 measurement('Untouched reserve',ratio(reserve),'A new process and six separately sealed turns'),
                 measurement('Learned local answers',ratio(warm),'All positive acquisition-free turns must have zero teacher calls, correct values and correct state'),
                 measurement('Guarded turns',ratio(controls),'Visible clarification or safe deferral and stable holdings'),
                 measurement('Cold teaching',ratio(lessons),'The real teacher names direction and validates changed roles and numeric inputs'),
                 measurement('Median local response',latency(median(answer_ms)),'Answer wall time on successful learned positive turns' if len(answer_ms)==sum(r['correct'] for r in warm) else 'All warm positives including failures'),
                 measurement('Recovered pathway RAM',f"{memory['resident_bytes']:,} B",'Three resident pathways, including their contract IDs, index and accounting. Teacher evidence read separately from SSD.'),
                 measurement('Checkpoint footprint',f'{sum(p.stat().st_size for p in checkpoints):,} B',f'{len(checkpoints)} binary checkpoint files including evidence'),
                 measurement('Foreground native audit',str(checks['total']),'Conversation plus six independent control runs matched by request ID to server finish events'),
                 measurement('Separate background labels',str(len(background)),f"{sum(r['prompt']+r['decode'] for r in background)} measured teacher positions in the offline feedback worker")],
        schema='anpm.desktop-study.v1',iteration='desktop-learning',title=title,
        description='Can a connected teacher teach transfer direction once and can ANPM track quantities through new turns, items and sessions?',
        overview=dict(purpose='Learn the sign of an inventory event from observed teacher evidence and apply it to later numerical inputs and compound turns.',
                      architecture='The binder identifies a speaker, counterparty and count. Inkling supplies the sign. A compact arithmetic graph computes the result. Session-local balances supply implicit inputs.',
                      baseline=f"{sum(bool(r['called']) for r in initial_runs)} of {len(initial_runs)} original turns reached the teacher boundary. The real original request returned 5 apples and no pathway.",
                      candidate='A single empty persistent store receives all teaching through the regular inference entry. Five separate conversation objects share its learned pathways. Personal balances start empty in each process.',
                      method='Read the Cases tab in ID order to follow each conversation. Inspect the before/after holdings, ordered node trace, teacher calls and qualification. Paired timings use the second Inkling-only run on exactly the same full prompt.',
                      result=f'{ratio(primary)} primary and {ratio(reserve)} reserve turns passed. {ratio(warm)} learned positive turns returned a correct answer with zero teacher calls.',
                      limits='English counted-item transfers in recognized speaker/peer surface forms. The new session remembers the pathway but starts with empty personal holdings. Timing pairs are single observations.'),
        method=[dict(label='Primary procedure',value='Three initial lessons, independent processes with changed numbers, multiple items, compound operations and ambiguity guards.'),
                dict(label='Cold and learned timings',value='The primary Inkling answer is timed separately from qualification. Both are included in the first-turn wall time. Bypass reference is pass two. The server process was warm and cache_prompt was false in every submitted request.'),
                dict(label='Ground truth',value='The independent grader checks the visible result, conversational holdings, each ordered intermediate operation, and native events. No grader label or answer is passed to the system.'),
                dict(label='First development iteration',value=f"{previous['correct']}/{previous['total']} after applying the full visible-answer and order checks; failures are preserved in development-01.")],
        arm_names=['Inkling alone · second run','Current ANPM route · full turn'],pairs=pairs,cases=cases,sources=docs)
    write(HERE/'desktop-study.json',summary)
    lines=['# Learning transfer direction and using it in a conversation','',
           f"{ratio(primary)} frozen primary turns and {ratio(reserve)} separately sealed reserve turns passed. {ratio(warm)} learned positive turns ran locally with zero configured teacher calls. {ratio(controls)} guarded turns preserved personal holdings.",'',
           '## What changed','',
           'With the previous public inference path, the exact statement about giving away three of eight apples reached Inkling. Inkling returned five. The router recorded an observation but admitted no reusable operation. All 31 original boundary probes also reached Inkling. Only the exact original answer was actually generated in that baseline. [Original response](baseline.json) · [Boundary measurements](before-boundaries.json)','',
           'The new binder extracts the item, two counts and parties. Inkling labels the observed completed event and answers numerical counterfactuals. Only agreement admits a three-node computation. The session can then supply an omitted opening balance and use the output of one action as the input to the next. A new conversation retains the learned operation and clears the speaker’s personal balances.','',
           '## Actual turns','',
           '| Turn | Prompt | Answer | Route | Teacher calls | Full wall |','| --- | --- | --- | --- | ---: | ---: |']
    for r in outcomes:
        lines.append(f"| {r['id']} | {r['prompt']} | {(r['answer'] or 'Empty').replace('|',' / ')} | {ROUTES.get(r['route'],r['route'])} | {r['calls']} | {latency(r['wall_ms'])} |")
    lines+=['','## What the teacher established','',
            'For each novel construction, Inkling answered the user, labeled the event IN or OUT, solved a changed-number example, gave reciprocal balances for both parties, and solved one case with a different countable item. Independent checks reopened the three binary programs, checked that each operator reads nodes 0 and 1 in order, and matched the hashes of the five visible answers to the saved evidence. For give, the changed amounts yielded 24 apples, the two-holder check yielded 36 and 34, and the new-item probe yielded 21 pencils. For collect, the corresponding values were 38, then 58 and 12, then 31. [Verified lessons and recovered graphs]('+source+'/lessons.json)','',
            f"The three persisted pathways contain {memory['graph_nodes']} numerical nodes and {memory['graph_edges']} operand edges. The recovered pathway store measured {memory['resident_bytes']:,} bytes including its lookup data and accounting. The three checkpoint files with teacher evidence occupy {memory['checkpoint_bytes']:,} bytes, excluding filesystem block allocation, the offline routing bank and its journal. All four later processes reopened the same three files.",'',
            '## Teacher cost and bypass controls','',
            '| Cold turn | Ordinary teacher wall | Additional qualification | Total request wall | Foreground positions |',
            '| --- | ---: | ---: | ---: | ---: |']
    for r in lessons:
        row=raw[r['id']]
        lines.append(f"| {r['id']} | {latency(row['native_calls'][0]['teacher_ms'])} | {latency(row['result'].get('qualification',{}).get('elapsed_ms',0))} | {latency(r['wall_ms'])} | {r['positions']} |")
    lines+=['','| Same prompt | Second Inkling-only wall | Current route wall | Current route |','| --- | ---: | ---: | --- |']
    for pair in pairs: lines.append(f"| {pair['id']} | {latency(pair['baseline']['elapsed_ms'])} | {latency(pair['candidate']['elapsed_ms'])} | {ROUTES[raw[pair['id']]['result']['route']]} |")
    lines+=['',f"Median wall time for the {len(warm)} acquisition-free positive turns was {latency(median(answer_ms))}. All measured local timings include session resolution, an HTTP observer wrapper and Python orchestration. Values are individual observations. Bypass controls used two consecutive submissions of each prompt to an already running server. All captured foreground calls requested cache_prompt=false. The second ordinary control warms the server process without requesting reuse of the prompt KV cache. Foreground audit reconciled {checks['total']} request IDs. An independent feedback worker issued {len(background)} background label probes ({sum(r['prompt']+r['decode'] for r in background)} positions), excluded from foreground counts. It verified three domain labels and withheld the uncertain reserve observation. [Native audit]({source}/audit.json) · [Controls]({source}/bypass.json)",'',
            '## Scope and failed development round','',
            f"The first integrated version passed {previous['correct']}/{previous['total']} after visible-answer checks. One incoming phrasing failed admission, corrupting later expected holdings. A conditional fallback returned empty output. A third-party fallback fabricated a friend’s inventory. A fresh item unexpectedly retrained a known action. All earlier traces are retained. [First results](development-01/scores.json)",'',
            'The grammar supplies a supported count-transfer frame and two candidate operations. The study measures automatic selection and validation within those assumptions. It does not establish unrestricted sentence understanding or learned arithmetic opcodes. Local holdings are personal to one session. A new construction may need separate teaching.','',
            '## Reproduce in WSL','',
            'From the ANPM checkout, start the existing configured teacher server. Use a new output directory for each run. The acceptance panels and their answers are read only by the evaluation process.','',
            '```sh','d=docs/experiments/2026-12-13-session-transfer','out="$d/reproduction-$(date +%s)"','export PYTHONPATH=scripts ANPM_ROUTER_TEACHING=on','for s in A B C D E; do','  bash scripts/dev.sh run python "$d/run-session.py" session_"$s" "$out" || exit 1','done','bash scripts/dev.sh run python "$d/run-session.py" bypass "$out"','bash scripts/dev.sh run python "$d/grade.py" "$out"','bash scripts/dev.sh run python "$d/audit.py" "$out"','bash scripts/dev.sh run python "$d/inspect-lessons.py" "$out"','```','',
            'See [the frozen protocol](METHOD.md) and [all case scores]('+source+'/scores.json).']
    (HERE/'README.md').write_text('\n'.join(lines)+'\n')
    write(target/'background.json',background)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('target',type=Path)
    build(parser.parse_args().target.resolve())
