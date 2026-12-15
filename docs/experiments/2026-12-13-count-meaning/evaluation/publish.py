"""Publish measured before/after arms and preserve training, independent, and reserve partitions."""
import json
import argparse
from pathlib import Path
from runpy import run_path
from statistics import median

HERE=Path(__file__).resolve().parent
D=HERE.parent
prior=HERE.parents[1]/'2026-12-13-count-scope/evaluation'
support=run_path(str(prior/'publish.py'))
read=support['read'];write=support['write']
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--candidate',default='after')
    candidate=parser.parse_args().candidate
    scores={};cases=[];pairs=[];sources=[];metrics=[]
    local=[];defer=[]
    reasons=read(HERE/'case-reasons.json') if candidate=='release' and (HERE/'case-reasons.json').is_file() else {}
    for folder in (HERE, HERE/'interventions', HERE/'reserve', HERE/'final', HERE/'recombined', HERE/'textbook', HERE/'everyday', HERE/'short-stories', HERE/'last-mixed'):
        if not (folder/f'{candidate}.json').is_file():
            continue
        arm_files={'before':'before','after':candidate}
        if candidate!='after' and (folder/'after.json').is_file(): arm_files['first-candidate']='after'
        arms={k:read(folder/(f+'.json')) for k,f in arm_files.items()}
        for alt in ('code-only','first-candidate'):
            if (folder/(alt+'.json')).is_file():
                arms[alt]=read(folder/(alt+'.json'));arm_files[alt]=alt
        ranks, group_cases, group_pairs=support['results'](arms,folder)
        for case,pair in zip(group_cases,group_pairs,strict=True):
            key=(folder.name if folder!=HERE else 'main')+'/'+pair['id']
            if key in reasons:
                case['details']['What stopped or selected the local route']=reasons[key]['reason']
                pair['candidate']['reason']=reasons[key]['reason']
        if candidate!='after':
            exposed={'Fresh independent wording':'Opened primary · later regression',
                     'Fresh paired boundaries':'Opened primary · paired boundaries'}
            for row in group_cases:
                row['group']=exposed.get(row.get('group'),row.get('group'))
        cases.extend(group_cases);pairs.extend(group_pairs);scores.update(ranks)
        for source_file in ['panel.json','freeze.json',*(a+'.json' for a in arm_files.values())]:
            sources.append(str((folder/source_file).relative_to(D)))
        for name, group in ranks.items():
            n=sum(group['after'].values())
            correct=sum(v for k,v in group['after'].items() if k in {'Correct count and roles','Protected deferral','Grounded clarification'})
            baseline=sum(v for k,v in group['before'].items() if k in {'Correct count and roles','Protected deferral','Grounded clarification'})
            label=exposed.get(name,name) if candidate!='after' else name
            metrics.append(dict(label=label,value=f'{baseline}/{n} → {correct}/{n}',
                                scope='; '.join(f'{v} {k.lower()}' for k,v in group['after'].items())))
        if folder.name in {'textbook','everyday','short-stories','last-mixed'}:
            for p in group_pairs:
                p['baseline']['experiment']='After the earlier contextual release, before bounded-concept teaching'
        for p in group_pairs:
            view=p['candidate']
            (defer if view['route']=='Offline deferral' else local).append(view['elapsed_ms'])
    if not cases:
        raise SystemExit('Publish after the first nominated candidate has been tested.')
    def counts(group):
        if group not in scores:return 'pending'
        g=scores[group]['after'];n=sum(g.values())
        return f"{g.get('Correct count and roles',0)}/{n}"
    for route,ms in [('ANPM answer',local),('Offline decision to defer',defer)]:
        if ms:metrics.append(dict(label=route+' · median wall time',value=f'{median(ms):.2f} ms',scope=f'One invocation per request, {len(ms)} measured routes.'))
    msg=f"Twelve earlier misses after teaching: {counts('Twelve previous misses')}. "
    if candidate=='after':
        msg+=f"First independent panel: {counts('Fresh independent wording')}. "
    else:
        msg+=f"Primary first blind attempt: 0/12; current regression on opened wording: {counts('Fresh independent wording')}. "
    if (HERE/'reserve/finite-reserve.json').is_file():
        msg+=f"Four-case reserve first attempt: 0/4; current score: {counts('Reserve · independent eligible')}. "
    if (HERE/'final/semantic-final.json').exists():
        msg+=f"Larger independently written panel, first release: 0/12; current: {counts('Final independent eligible')}."
    else:
        msg+=f"Larger final positives: {counts('Final independent eligible')}." 

    if 'Recombined clauses · eligible' in scores:
        msg+=f" Cross-source clause interpolation: {counts('Recombined clauses · eligible')}; this is a separate test of familiar fragments."
    if 'Fixed-length finite sequences · eligible' in scores:
        msg+=f" Textbook first attempt 0/8, current {counts('Fixed-length finite sequences · eligible')}. Everyday {counts('Everyday independent selections · eligible')}."
    if 'Final mixed follow-on · eligible' in scores:
        msg+=f" Last mixed follow-on: {counts('Final mixed follow-on · eligible')}."
    main_rows={r['id']:r for r in read(HERE/f'{candidate}.json')['rows']}
    for case_id, descr, words in [('H08','Thread choices or visible colors',('thread','color')),
                                  ('H05','Wheel to field correspondence',('wheel','field'))]:
        row=main_rows[case_id]; t=row['trace']; answer=(t.get('answer') or '').casefold().replace('colour','color')
        grounded=all(w in answer for w in words) or (case_id=='H08' and 'distinguishable choices' in answer)
        is_question=(row['status']=='local' and '?' in answer and grounded
                     and any('clarif' in str(k.get('name','')) for k in t['stages']))
        if is_question:
            metrics.append(dict(label=case_id+' · targeted local clarification',value=descr,
                scope='This response has a genuine reading-dependent result. It earns no credit toward the frozen numerical endpoint; inspect the answer and historical referent audit.'))
            msg+=' '+case_id+' returned a relevant clarification locally.'
    for name in ['evaluation/README.md','evaluation/baseline-causes.json','evaluation/historical-referents.md','evaluation/first-primary-diagnostic.json','evaluation/oracle-primary-scope.json','evaluation/reserve/first-diagnostic.json','evaluation/case-reasons.json','evaluation/first-primary-scores.json','evaluation/semantic-final-scores.json','evaluation/final/first-diagnostic.json','evaluation/textbook/constructor-stops.json','evaluation/everyday/constructor-stops.json','evaluation/recombined/source-frame-audit.json','evaluation/finite-reserve-scores.json','README.md','architecture.md','phase3/README.md','acquisition/README.md','transfer/README.md','cost/README.md','cost/audit.json']:
        if (D/name).is_file(): sources.append(name)
    for prefix in ('historical','reserve','matched','interpolation','textbook','everyday','mixed'):
        teacher_path=HERE/(prefix+'-teacher.json')
        if not teacher_path.is_file():continue
        teacher=read(teacher_path); local_control=read(HERE/(prefix+'-local.json'))
        if len(teacher['rows'])==2:
            sources.extend([str(teacher_path.relative_to(D)),'evaluation/'+prefix+'-local.json'])
            case=teacher['case']; repeat=teacher['rows'][1]
            clock='Historical prompt now coached' if prefix=='historical' else local_control['panel']
            metrics.append(dict(label=case['id']+' · teacher bypass / ANPM only',
                value=f"{repeat['wall_ms']/1000:.3f} s / {local_control['median_ms']:.3f} ms",
                scope=clock+'. Second consecutive Inkling-only request and median of five ANPM-only repeats. See receipts for cache statistics and answer wording.'))
    result=dict(schema='anpm.desktop-study.v1',iteration='count-meaning',title='Can ANPM apply its counting graph to unfamiliar wording?',
       description='Which new instructions and scope boundaries can the growing router handle after Inkling teaching?',
       overview=dict(purpose='Distinguish learning twelve previously missed examples from understanding new questions with the same mathematical conditions.',
        architecture='An admitted arithmetic graph counts ordered independent selections. The router must establish the roles of the numbers, the scope and the requested output.',
        baseline='Reopened the 81-checkpoint starting store for the general-language and clause-interpolation studies. The two bounded-concept follow-ons start from the later combined contextual release.',
        candidate='Current nominated persistent graph and routing evidence, with Inkling disconnected.',
        method='Frozen questions, one new conversation per request, identical serving entry point, and a private disconnected network. Count answers are checked against Cartesian enumeration and the actual bound operands.',
        result=msg,limits='Times to defer stop before a remote or native teacher would answer. A study with a small number of distinct constructions cannot establish language-wide coverage.'),
       metrics=metrics,cases=cases,pairs=pairs,sources=sources,arm_names=['Before teaching · offline','After teaching · offline'],
       method=[dict(label='What was measured',value='One end-to-end wall-clock observation per question per arm. Each case shows both full answers, routes and the final trace.'),
               dict(label='Development and transfer',value='Twelve earlier misses are available to Inkling during coaching. Newly authored questions and reserve cases were withheld. Each new positive has an altered-condition companion.')])
    write(HERE/'scores.json',dict(groups=scores,answer_median_ms=median(local) if local else None,deferral_median_ms=median(defer) if defer else None))
    write(D/'desktop-study.json',result);print(msg)
if __name__=='__main__':main()
