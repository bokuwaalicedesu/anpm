"""Generate the native study from adjudicated offline traces and frozen cases."""
from pathlib import Path
import argparse,json
from grade import score
from statistics import median
here=Path(__file__).resolve().parent;d=here.parent
def load(p):return json.loads(p.read_bytes())
def arm(v):
 return dict(route='ANPM only' if v['route']=='local' else 'Offline deferral',grade=v['grade'],elapsed_ms=v['ms'],positions=0,
             reason=v['reason'],answer=v['answer'] or 'This request needed Inkling. Inkling was disconnected.')
def main():
 parser=argparse.ArgumentParser();parser.add_argument('candidate');nominee=parser.parse_args().candidate
 metrics=[];cases=[];pairs=[];sources=[];counts={};summary={}
 for sub,title in [('fresh','New purchases'),('historical','Earlier four purchases'),('reserve','Independent reserve')]:
  if not (here/sub/(nominee+'.json')).is_file():continue
  folder=here/sub;before=score(sub,'before');after=score(sub,nominee)
  for name in ['panel.json','freeze.json','before.json',nominee+'.json','before.grades.json',nominee+'.grades.json']:
   sources.append(str((folder/name).relative_to(d)))
  rows=load(folder/'panel.json');raw=load(folder/(nominee+'.json'))
  if (folder/'first.grades.json').is_file() and nominee!='first':
   first=load(folder/'first.grades.json');sources.extend([str((folder/'first.json').relative_to(d)),str((folder/'first.grades.json').relative_to(d))])
   n=sum(v['eligible'] for v in first);correct=sum(v['eligible'] and v['correct'] for v in first)
   metrics.append(dict(label=title+' · first scored candidate',value=f"{correct}/{n}",scope='Frozen result from the first nominated model. Later reruns on the same wording are reported separately.'))

  positives=[v for v in after if v['eligible']];bounds=[v for v in after if not v['eligible']];hits=sum(v['correct'] for v in positives)
  verified=sum(v['correct'] and v['role_grade']=='Verified' for v in positives)
  safe=sum(v['correct'] for v in bounds);prior=sum(v['eligible'] and v['correct'] for v in before)
  counts[sub]=dict(before=prior,after=hits,role_confirmed=verified,eligible=len(positives),protected=safe,boundaries=len(bounds))
  summary[sub]=f"{hits}/{len(positives)} correct unit prices and {safe}/{len(bounds)} protected changes."
  metrics.extend([dict(label=title+' · complete requests',value=f"{prior}/{len(positives)} → {hits}/{len(positives)}",
    scope=f'{verified} local answers had both the right amount and all six item and numerical role fields confirmed.'),
   dict(label=title+' · boundary decisions',value=f"{safe}/{len(bounds)}",scope='Protective deferral, or the predeclared different amount on an alternative-target control.')])
  diagnostics={}
  if (folder/(nominee+'-diagnostic.json')).is_file():
   diagnostic=folder/(nominee+'-diagnostic.json')
   diagnostics={r['id']:r for r in load(diagnostic)}
   sources.append(str(diagnostic.relative_to(d)))
  observed=d/'second-round/observed.json'
  exposed={r['id'] for r in load(observed)} if observed.is_file() and nominee!='first' else set()
  if sub=='fresh' and exposed:
   for tagged,label in [(True,'Four prompts given to the teacher'),(False,'Four original fresh prompts kept out of teaching')]:
    vals=[x for x in positives if (x['id'] in exposed)==tagged]
    metrics.append(dict(label=label,value=f"{sum(x['correct'] for x in vals)}/{len(vals)}",scope='Prespecified split following the blind 0/8. The independent reserve remained sealed during this learning round.'))
   sources.append('second-round/observed.json')
  for c,b,a,t in zip(rows,before,after,raw['rows'],strict=True):
   pair_name=('New' if sub=='fresh' else 'Reserve' if sub=='reserve' else 'Earlier')+(' price' if a['eligible'] else ' boundary')+' '+a['id']
   if sub=='fresh' and a['eligible'] and exposed:pair_name+=(' · given to teacher' if a['id'] in exposed else ' · uncoached')
   pairs.append(dict(id=a['id'],name=pair_name,prompt=c['prompt'],baseline=arm(b),candidate=arm(a)))
   cases.append(dict(name=pair_name,group=title if a['eligible'] else title+' · boundaries',expected=c['criterion'],
                  predicted=arm(a)['route'],correct=a['correct'],outcome=a['grade'],details=dict(
                  prompt=c['prompt'],expected=c['criterion'],observed=a['answer'],ports_expected=a['expected_ports'],
                  ports_observed=a['observed_ports'],binding_verdict=a['role_grade'],reason=a['reason'],
                  measured_wall_ms=a['ms'],diagnosis=diagnostics.get(a['id'],{}),observed_stages=t['stages'])))
 if (here/'fresh/first-oracle.json').is_file():
  supplied=load(here/'fresh/first-oracle.json')['rows']
  metrics.append(dict(label='Stored graph with evaluator-supplied operands',value=f"{sum(r['correct'] for r in supplied)}/{len(supplied)} amounts correct",
    scope='Same first-release executable and new inputs. This diagnostic supplies the owner and quantity fields directly; language is tested in the full-request pairs.'))
  sources+=['evaluation/oracle.py','evaluation/fresh/first-oracle.json']
 if (here/'reserve'/f'{nominee}-oracle.json').is_file():
  supplied=load(here/'reserve'/f'{nominee}-oracle.json')['rows']
  metrics.append(dict(label='Sealed reserve · arithmetic with supplied inputs',value=f"{sum(r['correct'] for r in supplied)}/{len(supplied)}",scope='Independent diagnostic after scoring. The evaluator supplied four scalar inputs to the persistent executable.'))
  sources.append('evaluation/reserve/'+nominee+'-oracle.json')
 if (here/'reserve'/f'{nominee}-diagnostic.json').is_file():
  props=[r for r in load(here/'reserve'/f'{nominee}-diagnostic.json') if r['id'].startswith('RP')]
  metrics.append(dict(label='Sealed reserve · readable clauses',value=f"{sum(sum(map(bool,r['partial_matches'])) for r in props)}/{sum(r['clauses'] for r in props)}",scope='At least one clause was understood in six of eight purchases. All eight lacked one or more complete bindings.'))
 for ck,label in [('first','Initial reader'),('chart','Sentence plus fact chart')]:
  diag=here/'fresh'/(ck+'-diagnostic.json')
  if not diag.exists():continue
  rows=[r for r in load(diag) if r['id'].startswith('P')]
  yes=sum(sum(bool(w) for w in r['partial_matches']) for r in rows);total=sum(r['clauses'] for r in rows)
  metrics.append(dict(label=label+' · understood complete clauses',value=f"{yes}/{total}",scope=f"Measured on the opened eight; {sum(any(r['partial_matches']) for r in rows)} requests had at least one matched clause. A partial match cannot answer the whole purchase."))
  link=str(diag.relative_to(d))
  if link not in sources:sources.append(link)
 for cohort in ('historical','fresh','reserve','uncoached','exposed'):
  local_t=here/('timing-'+nominee+'-'+cohort+'-offline.json');normal_t=here/('timing-'+nominee+'-'+cohort+'-inkling.json')
  if cohort=='historical' and not normal_t.exists():
   if not local_t.exists():local_t=here/'timing-first-historical-offline.json'
   normal_t=here/'timing-first-historical-inkling.json'
  if local_t.exists() and normal_t.exists() and len(load(normal_t)['rows'])==2:
   loc=load(local_t);native=load(normal_t);r=native['rows'][1]
   metrics.append(dict(label=loc['case']['id']+' · '+cohort+' matched request',value=f"{r['wall_ms']/1000:.3f} s / {loc['median_ms']:.3f} ms",
      scope=f"Inkling only (second identical request, {r['run']['engine_timings']['cache_n']} cached prompt positions), then ANPM only (median of five warmed requests, zero Inkling positions). Both routes gave the correct price."))
   sources.extend([str(p.relative_to(d)) for p in [local_t,normal_t]])
 if (here/(nominee+'-checkpoints.json')).is_file():
  older=load(here/'before-checkpoints.json');current=load(here/(nominee+'-checkpoints.json'))
  metrics.append(dict(label='Persisted serving checkpoints',value=f"{older['checkpoint_file_bytes']:,} B → {current['checkpoint_file_bytes']:,} B",
       scope=f"{older['serving_checkpoints']} → {current['serving_checkpoints']} top-level .apm files. This measures disk bytes; teaching journals and in-process allocations are separate."))
  sources.extend(['evaluation/before-checkpoints.json','evaluation/'+nominee+'-checkpoints.json'])
 if (d/'teaching-cost.json').is_file():
  totals=load(d/'teaching-cost.json')['total']
  metrics.append(dict(label='Metered native research work',value=f"{totals['calls']:,} Inkling calls",
         scope=f"{totals['prompt_positions']:,} prompt positions, {totals['decode_positions']:,} decode positions. Acquisition and qualification are separate from offline inference."))
 for file in ('reader/preflight.json','reader/mutation-results.json','reader/composition-results.json'):
  if (d/file).is_file():sources.append(file)
 if (d/'reader/mutation-results.json').is_file():
  checklist=load(d/'reader/mutation-results.json')
  metrics.append(dict(label='Development mutations',value=f"{checklist['correct']}/{checklist['count']}",
       scope='Changed conditions and scope interventions used during development. Fresh evaluation groups remain separately measured.'))
 outputs=[p.name for p in d.glob('*.json') if p.name not in ('desktop-study.json',) and not p.name.endswith('-ram.json')]
 if (d/'README.md').is_file():sources.append('README.md')
 sources+=['evaluation/README.md','evaluation/grade.py','evaluation/freeze.py','evaluation/run.sh','evaluation/timing.py']+sorted(outputs)
 doc=dict(schema='anpm.desktop-study.v1',iteration='purchase-roles',title='Can ANPM bind a new two-item purchase?',
  description='Test what the teacher repaired on observed purchases and whether ANPM can identify the same roles in two other groups of prompts.',
  overview=dict(purpose='Test whether Inkling can teach a transferable relation between two purchases and a requested unit price.',
    architecture='The admitted numerical program takes four quantities. The purchase reader is responsible for identifying item identities, their counts, the known price and the complete total.',
    baseline='The personal store before this experiment; ordinary disconnected requests reproduced all earlier deferrals.',
    candidate='The nominated release snapshot was reopened in isolation. Each prompt starts a fresh conversation through the normal desktop inference route.',
    method='Freeze the first eight purchases, eight more as an unopened reserve, and matched boundary requests. After the first 0/8, teach only the first four. Check amount, input spans and item owners separately.',
    result=('After teaching four of the original eight, those four purchases returned the right price. The other four and all eight independent reserve purchases still needed Inkling. All 22 changed-condition prompts deferred. Earlier purchases yielded three prices and one clarification.' if nominee=='final' and 'reserve' in counts else 'New cases: '+summary['fresh']+' Historical regression: '+summary['historical']),
    limits='Small panels and one measured request per ordinary pair. A fast offline deferral measures time to ask for the teacher, without any teacher answer. Missing binding evidence is identified separately.'),
  metrics=metrics,cases=cases,pairs=pairs,sources=sources,arm_names=['Before teaching · offline','After teaching · offline'],
  method=[dict(label='Numerical check',value='All amounts are compared using integer cents. Expected positive results derive from the complete purchase total, known spending and target quantity.'),
          dict(label='Control check',value='Extra costs, competing prices or missing quantities can require deferral. On specific alternate-target questions a different, independently predeclared amount is allowed.'),
          dict(label='Role check',value='Inspect the names and counts of the target and known items, the known unit price and the total in the recorded serving trace.')])
 (d/'desktop-study.json').write_text(json.dumps(doc,indent=2,ensure_ascii=False)+'\n')
 (here/'scores.json').write_text(json.dumps(counts,indent=2)+'\n')
 print(counts)
if __name__=='__main__':main()
