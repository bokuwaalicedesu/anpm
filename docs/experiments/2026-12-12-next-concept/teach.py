"""Ask Inkling to label comparison cues via strict boundary counterfactuals."""
import argparse
from hashlib import sha256
import json
import re
from pathlib import Path
from random import Random
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"scripts"))
from path_native_client import ask
from moc_ram_guard import guarded_training

TRUTH = {"001":"GT", "100":"LT", "011":"GE", "110":"LE"}
SYS = """Return a JSON array of strings in input order. For each sentence, test it separately with oven readings 399, 400 and 401 Fahrenheit in that order. Encode false as 0, true as 1. If the sentence does not specify a clear single monotone threshold predicate, answer X. Output no explanation."""
def decode(bits):
    # The model sometimes punctuates the three booleans. Preserve the original receipt.
    if re.fullmatch("[01],[01],[01]",bits):
        bits=bits.replace(",","")
    if bits=="X" or bits in ("010","101"):
        return "X"
    return TRUTH.get(bits)

def extract(text):
    a=text.find('[')
    if a<0: return []
    try: return json.JSONDecoder().raw_decode(text[a:])[0]
    except (ValueError,TypeError): return []

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    source=HERE/'lessons.json'
    corpus=json.loads(source.read_text())
    rows=[dict(cue=cue, independent_label=label) for label,cues in corpus.items() for cue in cues]
    Random(76821).shuffle(rows)
    digest=sha256(source.read_bytes()).hexdigest()
    if args.output.exists():
        report=json.loads(args.output.read_text())
        assert report['lessons_sha256']==digest
    else: report=dict(lessons_sha256=digest,system=SYS,batches=[],examples=[])
    with guarded_training() as guard:
        for start in range(0,len(rows),6):
            if any(b['start']==start for b in report['batches']): continue
            batch=rows[start:start+6]
            prompt='\n'.join(f"{i+1}. The oven temperature {r['cue']} 400 °F." for i,r in enumerate(batch))
            guard.check()
            tick=perf_counter()
            run=ask(prompt,mode="control",namespace="anpm-comparison-labels",save=False,pieces=False,
                    messages=[{"role":"system","content":SYS},{"role":"user","content":prompt}],
                    chat_kwargs={"reasoning_effort":"none","enable_thinking":False},max_tokens=1950,
                    on_event=lambda _:guard.check() if guard.error else None)
            bounds=guard.check()
            receipt={k:run[k] for k in ('id','answer','prompt_rows','decode_rows','engine_timings','finish_reason')}
            receipt.update(start=start,prompt=prompt,ram=bounds,wall_ms=(perf_counter()-tick)*1000)
            report['batches'].append(receipt)
            output=extract(run['answer'] or '')
            for i,r in enumerate(batch):
                bits=output[i] if isinstance(output,list) and len(output)==len(batch) and type(output[i])==str else ''
                label=decode(bits)
                report['examples'].append(dict(**r,teacher_bits=bits,label=label,
                        qualified=(label==r['independent_label'] and run['finish_reason']=='eos'),teacher_request_id=run['id']))
            report['summary']=dict(calls=len(report['batches']),examples=len(report['examples']),
                    qualified=sum(r['qualified'] for r in report['examples']),
                    teacher_positions=sum(b['prompt_rows']+b['decode_rows'] for b in report['batches']))
            tmp=args.output.with_suffix('.tmp')
            tmp.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
            tmp.replace(args.output)
            print(start,run['finish_reason'],repr(run['answer']),report['summary'],flush=True)

    # Replaying completed receipts also revalidates legacy punctuated responses without teacher calls.
    completed={b['id']:b['finish_reason']=='eos' for b in report['batches']}
    for row in report['examples']:
        row['label']=decode(row['teacher_bits'])
        row['qualified']=row['label']==row['independent_label'] and completed[row['teacher_request_id']]
    report['summary']['qualified']=sum(r['qualified'] for r in report['examples'])
    tmp=args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    tmp.replace(args.output)

if __name__=='__main__': main()
