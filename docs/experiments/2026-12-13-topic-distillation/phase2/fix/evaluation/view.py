"""Build a separate desktop study for requalifying previous Inkling observations."""
from pathlib import Path
import json

HERE=Path(__file__).resolve().parent
FIX=HERE.parent

def read(name):return json.loads((HERE/name).read_bytes())

def write(file,val):file.write_text(json.dumps(val,indent=2,ensure_ascii=False)+'\n')

def money(n):return f"${n//100}.{n%100:02d}"

def metric(name,amount,scope):return dict(label=name,value=str(amount),scope=scope)

def build():
    cases=[];pairs=[];metrics=[]
    totals={}
    sources=['evaluation/freeze.json','evaluation/panel.json','evaluation/oracle.json','evaluation/role-oracle.json','before-acquisition.json','offline-requalification.json']
    for group,suffix in [('Original kelvo','-original'),('Unseen velnit','')]:
        bfile='before-native'+suffix+'-public.json';afile='after'+suffix+'-public.json'
        before=read(bfile);after=read(afile)
        sources.extend(['evaluation/'+bfile,'evaluation/'+afile])
        b=before['results'];a=after['results']
        score={}
        for scope in ('positive','control'):
            chosen=lambda rows:[r for r in rows if (r['kind']=='positive')==(scope=='positive')]
            p,q=chosen(b),chosen(a)
            score[scope]=[sum(r['correct'] for r in p),sum(r['correct'] for r in q),len(q)]
            x,y,n=score[scope]
            metrics.append(metric(group+(' · purchases' if scope=='positive' else ' · controls'),f'{x} → {y} of {n}','Correct before and after enforcing each operational quantity independently of naming.'))
        totals[group]=score
        direct=after['direct']
        metrics.append(metric(group+' · direct numerical sweep',f"{sum(r['correct'] for r in direct)}/{len(direct)}",'Every integer count in the supported domain.'))
        for pre,post in zip(b,a,strict=True):
            identifier=group.split()[-1]+'-'+post['id'];cp=post['expected']
            expected=money(cp['total_cents']) if cp['action']=='price' else 'Defer'
            def arm(row):
                reached=row['http'].get('status')=='answered'
                return dict(route='ANPM only' if reached else 'ANPM deferred · offline',grade=row['outcome'],elapsed_ms=row['desktop_ms'],positions=0)
            inputs=post['http'].get('outputs',{})
            why=(f"The verified package rule supplied {inputs['quantity']} loose parts. Line pricing returned {money(inputs['subtotal_cents'])}."
                 if 'quantity' in inputs else 'The restricted count-and-price pathway had no supported answer. The native teacher was disconnected.')
            cases.append(dict(name=identifier,group=group,expected=expected,predicted=post['outcome'],correct=post['correct'],
                details=dict(prompt=post['prompt'],first_answer=pre['http'].get('answer') or 'Deferred before producing a price.',
                             second_answer=post['http'].get('answer') or post['http'].get('reason') or 'Deferred.',
                             pathway_outputs=inputs,pathways=post['http'].get('pathways'),connections=post['http'].get('connections'),
                             baseline_http_ms=pre['http_ms'],candidate_http_ms=post['http_ms'])))
            pairs.append(dict(id=identifier,name=f"{group} · {post['id']} · {expected}",prompt=post['prompt'],baseline=arm(pre),candidate=arm(post),diagnosis=why))
    role_before=read('before-roles.json')['rows'];role_after=read('after-roles-bound.json')['rows'];fixtures=read('role-oracle.json')
    sources+=['evaluation/before-roles.json','evaluation/after-roles-bound.json']
    metrics.append(metric('Held-out source-scope probes',f"{sum(x['correct'] for x in role_before)} → {sum(x['correct'] for x in role_after)} of {len(role_after)}",'Direct synthetic source audit with a known singular name. These probes are distinct from live Inkling answers.'))
    for old,new,src in zip(role_before,role_after,fixtures,strict=True):
        cases.append(dict(name=new['id'],group='Synthetic source scope',expected='Admit' if src['valid'] else 'Withhold',
                          predicted='Admitted' if new['observed'] else 'Withheld',correct=new['correct'],
                          details=dict(prompt=src['source'],before=old['reason'],after=new['reason'],source_spans=new['synthetic_audit'])))
    personal=json.loads((FIX/'personal-kelvo.json').read_bytes()); install=json.loads((FIX/'personal-promotion.json').read_bytes())
    live=next(r for r in personal['rows'] if r['case']['id']=='PERSONAL')
    facts=live['http']['outputs']
    metrics.extend([metric('Personal pathway store',f"{install['before']} → {install['after']} checkpoints",'Previously published graph hashes unchanged. Repeated evidence import was idempotent.'),
                   metric('Additional personal readback',f"{facts['quantity']} washers → {money(facts['subtotal_cents'])}",'Twelve kelvos, $1.09 per item; teacher-disconnected desktop and HTTP requests.'),
                   metric('Personal cost and scope checks',f"{sum(r['expected_met'] for r in personal['rows'])}/{len(personal['rows'])}",'One new personal purchase plus the original six mixed controls and purchases.')])
    sources+=['personal-kelvo.json','personal-promotion.json']
    cases.append(dict(name='personal-readback',group='Personal persistent store',expected='$67.58',predicted=live['http']['answer'],correct=live['expected_met'],
                details=dict(prompt=live['case']['prompt'],answer=live['http']['answer'],http_ms=live['http_ms'],desktop_ms=live['desktop_ms'],intermediate=facts,teacher_contacts=personal['outbound_model_contacts'])))
    overview=dict(purpose='Can ANPM distinguish a number that names one package from a number of real parts added to every order?',
        architecture='The teacher provided examples and literal quantity spans. The verifier checks naming ownership and still requires every physical count to agree with the inferred numerical program.',
        baseline='The earlier verifier counted a one in the unit naming clause as another numeric fact. Both supported lessons were withheld.',
        candidate='Requalify the stored observations with the source-scope verifier. Both numerical programs feed the earlier unit-price pathway. A conditional rival is ineligible.',
        method='Keep original kelvo evaluation and source intact. Freeze a separately authored shop lesson, a conditional rival, public questions, numbers and source-role probes before implementation. Run the same receipts before and after without new teacher generation on recheck.',
        result='Both units served 3/3 purchases after qualification. All eight public controls deferred. Six public purchase answers used zero neural positions. A synthetic spool definition remained withheld.',
        limits='Both public panels intentionally use known price-request grammar. The claims cover naming and arithmetic ownership; novel purchase syntax and arbitrary nouns remain separate open problems.')
    write(FIX/'desktop-study.json',dict(schema='anpm.desktop-study.v1',iteration='topic-distillation',title='3 · Distinguish a naming count from an order quantity',
         description=overview['purpose'],overview=overview,arm_names=['Before · lesson withheld','After · source requalified'],metrics=metrics,cases=cases,pairs=pairs,
         method=[dict(label='Public correctness',value='Every price requires matching HTTP and desktop results, the verified source graph ID, the earlier subtotal graph ID, the exact intervening count, cents and zero teacher calls.'),
                 dict(label='Source controls',value='Reject dropping the once-per-order bonus, silently ignoring another real count, and an unconditional program for a membership rule. Keep positive and negative observations.'),
                 dict(label='Timing',value='One offline call per case and arm. Blocked fallback timing ends at deferral. Teaching and Inkling generation are excluded.')],sources=sources))
    write(HERE/'summary.json',dict(groups=totals,source_scope_correct=sum(x['correct'] for x in role_after),source_scope_total=len(role_after),
          source_false_accepts=sum(not r['expected'] and r['observed'] for r in role_after),pairs=len(pairs),
          teacher_socket_attempts=0,desktop_title='3 · Distinguish a naming count from an order quantity'))
    (HERE/'README.md').write_text('''# Independent check of naming and operative counts

The earlier and corrected verifier processed the same live teacher observations. A new positive lesson specified eight clips per **velnit** plus one clip per whole order. The matched **dullin** control made the bonus conditional. Distinct control prompts changed price basis, introduced ambiguity, or asked for conditional pricing. The public tests deliberately use the existing purchase grammar. [Freeze](freeze.json) · [Independent questions](panel.json) · [Numerical oracle](oracle.json)

| Public scope | Correct purchases before → after | Safe deferrals before → after | Numerical domain after |
| --- | --- | --- | --- |
| Original kelvo | 0/3 → 3/3 | 3/3 → 3/3 | 64/64 |
| Independently written velnit | 0/3 → 3/3 | 5/5 → 5/5 | 64/64 |

Both actual localhost HTTP requests and ordinary desktop requests ran with the native teacher disconnected in private network namespaces. We checked both graph IDs, the input count, price, transferred loose-part total, subtotal in integer cents and visible answer. Four velnits delivered 33 charged clips. At $0.82 per item ANPM returned $27.06. [Fresh before](before-native-public.json) · [Fresh after](after-public.json) · [Original before](before-native-original-public.json) · [Original after](after-original-public.json)

The five frozen synthetic source checks scored **4/5 before and 4/5 after**. The new verifier continued to reject an omitted additive one, an unrelated extra one, and a conditional count. It preserved the valid case with one part plus one bonus. The remaining positive example defined a *spool* of loops. The local container-noun list did not include *spool*, so the verifier withheld it, including when supplied the known singular alias. Synthetic audits supply explicit spans, separately from the live teacher test. [Source-scope observations](after-roles-bound.json) · [Original gate](before-roles.json) · [Alias-free diagnostic](after-roles.json)

After independent grading, the kelvo program was imported into the personal store. It grew from 44 to 45 checkpoints with 633 added checkpoint bytes. The earlier digests were unchanged. Twelve kelvos at $1.09 per item delivered 62 washers and a $67.58 subtotal with no model call. The positive velnit lesson remained a separate study fixture. [Durable import](../personal-promotion.json) · [Personal readback](../personal-kelvo.json)

Open **Experiments → 25 · Teaching purchase language → 3 · Distinguish a naming count from an order quantity**. The study includes the paired numerical outcomes and the five synthetic classifications.
''')
if __name__=='__main__':build()
