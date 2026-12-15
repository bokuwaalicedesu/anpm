"""Run the frozen panel on the public request entry point, with a fresh store."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch
from moc_admission import ram_admission_store
from moc_client import ask_moc

def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    parser.add_argument("--store",type=Path)
    parser.add_argument("--subjects",default="ram,disk")
    args=parser.parse_args()
    root=Path(__file__).parent
    assert sha256((root/"panel.json").read_bytes()).hexdigest()==(root/"panel.sha256").read_text().split()[0]
    panel=json.loads((root/'panel.json').read_bytes())
    args.out.mkdir(exist_ok=False,parents=True)
    store=ram_admission_store(args.store or args.out/'store')
    os.environ.update(ANPM_ROUTER_TEACHING='off',ANPM_AUTO_SLEEP='off')
    for name in args.subjects.split(","):
        seed, cases=(panel['train'],panel['positive']) if name=='ram' else (panel['transfer_seed'],panel['transfer'])
        def ask(q):return ask_moc(q,admissions_path=store,save=False,grounded=True,general_max_tokens=1400)
        row=ask(seed)
        save(args.out/(name+'-teaching.json'),row)
        print(name,row["route"],row.get("admission"),row.get("elapsed_ms"),flush=True)
        if row.get('admission',{}).get('decision') not in ('admitted','hit'):
            continue
        rows=[]
        with patch("moc_client.native_control", side_effect=AssertionError("unexpected teacher access")):
            for question,state,value in cases:
                reply=ask(question)
                detail=reply.get('capacity_comparison',{})
                valid_label=detail.get('result')==state.upper().replace('BOUNDARY','EXACT').replace('HEADROOM','SPARE')
                gap=float((detail.get('gap') or 'nan').split()[0])
                valid_effect=detail.get('effect') in {'shortage':('HELP',),'headroom':('UNNEEDED',),'boundary':('HEADROOM','UNNEEDED')}[state]
                ok=bool(reply['route']=='moc' and valid_label and gap==value and valid_effect
                        and reply['prompt_rows']==reply['decode_rows']==0)
                rows.append(dict(expected=state,gap=value,passed=ok,run=reply))
                save(args.out/(name+'-fresh.json'),rows)
        print(name,sum(x["passed"] for x in rows),"/",len(rows),flush=True)
    if "ram" in args.subjects:
        controls=[]
        for question in panel['controls']:
            reply=ask(question)
            bounded=reply.get('variant')=='capacity_comparison'
            controls.append(dict(passed=reply['route'] in ('inkling','teacher') and not bounded,run=reply))
            save(args.out/'controls.json',controls)
        print('controls',sum(x['passed'] for x in controls),'/',len(controls),flush=True)

if __name__=="__main__":main()
