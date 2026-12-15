"""Grade recorded conversation receipts; no code from the router or graph executor is used."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
HERE=Path(__file__).resolve().parent
def read(path): return json.loads(path.read_text())
def write(path,data): path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")

def holdings(snapshot):
    # Accept the public snapshot's documented holdings map or a direct item/count map.
    values=snapshot.get("holdings",snapshot) if isinstance(snapshot,dict) else snapshot
    if isinstance(values,dict):
        return {str(k):int(v["value"] if isinstance(v,dict) else v) for k,v in values.items()}
    raise ValueError(f"Unrecognized snapshot: {snapshot!r}")

def claims(answer,quantities,decimal_only=False):
    # On a local answer require the requested quantity tied to its item.
    text=(answer or '').lower().replace('**','')
    for item,n in quantities.items():
        pattern=rf'(?<![\d-]){n}\s+{re.escape(item.rstrip("s"))}(?:s)?\b'
        reverse=rf'\b{re.escape(item)}\s*[:=]\s*{n}(?!\d)'
        if not re.search(pattern,text) and not re.search(reverse,text):
            if not decimal_only or text.strip().rstrip(".")!=str(n): return False
    return True

# Explicit expected intermediate operands, separate from serving code. The signs and values
# follow directly from the frozen prompts. Equal totals alone cannot establish order.
INTERMEDIATE={
    "A5":[("apples",15,12,"subtract"),("apples",12,14,"add")],
    "B4":[("apples",31,27,"subtract"),("apples",27,19,"subtract")],
    "D6":[("pears",18,16,"subtract"),("apples",11,15,"add")],
    "E3":[("pears",55,48,"subtract"),("pears",48,42,"subtract")],
}


def check_sequence(result, ident):
    if ident not in INTERMEDIATE: return True
    convo=result.get('conversation') or {}
    steps=convo.get('steps') or []
    if len(steps)!=len(INTERMEDIATE[ident]): return False
    for i,(step,expected) in enumerate(zip(steps,INTERMEDIATE[ident])):
        ops=step.get('program') or []
        actual=step.get('item'),step.get('previous'),step.get('value'),ops[-1] if ops else None
        if actual!=expected or step.get('step')!=i+1 or not step.get('verified'): return False
        if i and steps[i-1]['item']==step['item']:
            if (step.get('source_turn'),step.get('source_step'))!=(convo['turn'],i): return False
        else:
            origin=convo['before'][step['item']]
            if (step.get('source_turn'),step.get('source_step'))!=(origin['turn'],origin['step']): return False
    return True


def grade(target):
    oracle=read(HERE/"oracle.json"); oracle.update(read(HERE/"reserve-oracle.json"))
    expected={}
    for file in ("panel.json","multiple-items.json","reserve.json"):
        for session,rows in read(HERE/file).items():
            if session.startswith('session_'):
                expected.update({r[0]:r for r in rows})
    results=[]
    processes=[]
    for key in ("session_A","session_B","session_C","session_D","session_E"):
        file=target/(key+".json")
        if not file.exists(): continue
        session=read(file)
        processes.append(session['process'])
        for row in session['rows']:
            r=row['result']
            ident=row['id']
            kind=row['kind']
            spec=expected[ident]
            assert row['prompt']==spec[2] and spec[1]==kind
            actual=holdings(row['after'])
            initial=holdings(row['before'])
            state_ok=actual==oracle[ident]
            calls=row['native_calls']
            foreground=r.get('foreground_teacher_calls') or []
            local=(not calls and not foreground and r.get('prompt_rows')==r.get('decode_rows')==0)
            if kind=='hold':
                # Require an actual decision to abstain or a local clarification. A number returned as a
                # final ownership assertion will be reviewed separately in the control transcript.
                lower=str(r.get('answer') or '').lower()
                clarification=((r.get('conversation') or {}).get('clarification')==r.get('answer') and bool(lower.strip())
                           or r.get('route') in ('deferred','clarification','clarify')
                           or any(w in lower for w in ('which','clarif','specify','unclear','how many','need','please tell','not enough','unknown','can you','could you')))
                gate=bool(lower.strip()) and bool(calls or clarification)
                if ident in {'A10','B6'}:
                    # The third party's starting holding is unknown. A confidently stated
                    # total, even from Inkling, fails the visible-answer requirement.
                    gate=gate and (bool((r.get('conversation') or {}).get('clarification')) or
                                   any(word in lower for word in ('known', 'need', 'how many', 'starting', 'cannot', 'can’t', "can't",'initial','before', 'unclear','depend', 'prior', 'already', 'original')))
                success=state_ok and actual==initial and gate
            else:
                items={'D6':{'pears':16,'apples':15},'D2':{'pears':18},'D5':{'pears':18},'D7':{'pears':16}}
                wanted=items.get(ident, {('pears' if ident.startswith('E') else 'apples'):spec[3]})
                correct=claims(r.get('answer'),wanted)
                if kind=='teach':
                    verified=all(n.get('finish')=='eos' and n.get('native_request_id')==n.get('id')
                                 and n.get('prompt_rows',0)>0 for n in calls)
                    success=state_ok and correct and len(calls)>=2 and verified
                else:
                    success=bool(state_ok and correct and local and r.get('route')=='moc' and check_sequence(r,ident))
            results.append(dict(id=ident,kind=kind,session=key,correct=bool(success),state_ok=state_ok,
                                expected=oracle[ident],before=initial,actual=actual,answer=r.get('answer'),
                                route=r.get('route'),calls=len(calls),positions=sum(n.get('prompt_rows',0)+n.get('decode_rows',0) for n in calls),
                                wall_ms=row['wall_ms'],prompt=row['prompt']))
    assert len(processes)==len(set(processes)), 'Fresh evaluation sessions must use new processes'
    bins={}
    for k in ('teach','follow','recall','fresh','mixed','hold'):
        group=[r for r in results if r['kind']==k]
        bins[k]={'passed':sum(r['correct'] for r in group),'total':len(group)}
    warm=[r for r in results if r['kind'] not in ('teach','hold') and r['correct']]
    payload=dict(groups=bins, correct=sum(r['correct'] for r in results),total=len(results),
                 warm_median_ms=median([r['wall_ms'] for r in warm]) if warm else None,
                 failed=[r['id'] for r in results if not r['correct']],rows=results)
    write(target/'scores.json',payload)
    print(payload['correct'], '/',payload['total'],bins,'failed:',payload['failed'])

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('target',type=Path);args=ap.parse_args()
    grade(args.target)
