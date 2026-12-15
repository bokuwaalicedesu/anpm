"""Evaluate the full deployed bank, then drop only the newly qualified preservation rule."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from moc_router_cycle import _unpack, _publish

HERE=Path(__file__).resolve().parent
BANK=Path('router-teaching-v1/model.bin')

def load(f):
    return json.loads(f.read_bytes())

def write(f,data):
    f.write_text(json.dumps(data,indent=2)+'\n')

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def run(store,bank,arm):
    for panel in ('original','reserve'):
        subprocess.run([sys.executable,str(HERE/'score.py'),arm,panel,'--bank',str(bank),
                        '--source-store',str(store)],check=True)

def summary():
    compiled={}
    for panel in ('original','reserve'):
        arms={}
        for arm in ('initial','initial-local','trained','ablated'):
            raw=HERE/arm/panel/'after'
            outcomes=load(raw/'results.json')
            rules=_unpack((raw/'model.bin').read_bytes())['rules']
            preservation_keys={r['key'] for r in rules if r.get('family')=='scene.preserve-color.v1'}
            counts={'positive_correct':0,'positive_count':0,'control_deferred':0,'control_count':0,
                    'teacher_positions':0,'teacher_attempts':0,'observations':[]}
            for item in outcomes:
                positive=item['expected']
                counts['positive_count' if positive else 'control_count']+=1
                received=item.get('served')
                if not positive and not received and item['passed']:
                    counts['control_deferred']+=1
                counts['teacher_positions']+=item.get('teacher_positions',0)
                counts['teacher_attempts']+=int(item.get('teacher_attempt',False))
                row=dict(item)
                index=0 if panel=='reserve' else next(i for i,id in enumerate(load(HERE/'panel.json')['source_runs']) if id==row['source'])
                receipt=raw/str(index)/row['case']/'inference.json'
                if receipt.is_file():
                    record=load(receipt)
                    row['receipt']=str(receipt.relative_to(HERE))
                    row['edit_trace']=record.get('scene_edit')
                    if (receipt.parent/'scene.png').is_file():
                        row['output_png']=str((receipt.parent/'scene.png').relative_to(HERE))
                if positive and item['passed']:
                    protect=row['case'] in ('protect','as_is','remain')
                    witness=(row.get('edit_trace') or {}).get('preservation')
                    if protect:
                        sphere=load(raw/str(index)/'source.json')['sphere']
                        row['qualified_preservation_witness']=bool(
                            witness and witness.get('rule') in preservation_keys and
                            witness.get('source')=='learned router' and witness.get('protected_target')=='sphere'
                            and witness.get('protected_material_id')==sphere['material_id']
                            and witness.get('protected_mesh_id')==sphere['mesh_id']
                            and witness.get('protected_geometry')==sphere['geometry'])
                    else:
                        row['qualified_preservation_witness']=None
                    if protect and not row['qualified_preservation_witness']:
                        row['passed']=False
                    else:
                        counts['positive_correct']+=1
                counts['observations'].append(row)
            arms[arm]=counts
        def keyed(arm):
            return {(r['source'],r['case']):r for r in arms[arm]['observations']}
        init,active,ablated=(keyed(n) for n in ('initial','trained','ablated'))
        for key,row in active.items():
            row['pre_existing_png_unchanged']=bool(row.get('output_sha256') and row.get('output_sha256')==init[key].get('output_sha256'))
            row['selective_ablation_reproduces_original']=(
                (init[key].get('served'),init[key].get('output_sha256'))==
                (ablated[key].get('served'),ablated[key].get('output_sha256')))
        compiled[panel]=arms
    write(HERE/'comparison.json',compiled)
    for p,arms in compiled.items():
        for name,r in arms.items():
            print(p,name,{k:v for k,v in r.items() if k!='observations'})

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--source-store',type=Path,required=True)
    cli.add_argument('--bank',type=Path)
    cli.add_argument('--family',required=True)
    args=cli.parse_args()
    old=_unpack((HERE/'initial/model.bin').read_bytes())
    assert not any(r.get('family')==args.family for r in old['rules']),"The requested ablation was already present in the original bank"
    with TemporaryDirectory() as name:
        tmp=Path(name)
        snapshot=tmp/'store'
        shutil.copytree(args.source_store,snapshot)
        active=args.bank or snapshot/BANK
        bank=_unpack(active.read_bytes())
        selected=[r for r in bank['rules'] if r.get('family')==args.family]
        assert selected,"No verified preservation rule in this bank"
        rest=[r for r in bank['rules'] if r not in selected]
        target=tmp/'ablation'
        target.mkdir()
        _publish(target,{**bank,'rules':rest})
        ablated=target/'model.bin'
        assert _unpack(ablated.read_bytes())['rules']==rest
        write(HERE/'ablation.json',dict(family=args.family,before=digest(HERE/'initial/model.bin'),
            published=digest(active),ablated=digest(ablated),removed=selected,
            prior_rules=len(old['rules']),published_rule_count=len(bank['rules']),
            ablated_rule_count=len(rest),other_rules_unchanged=True,
            same_baseline_rules_ignoring_order=sorted(rest,key=lambda r:r['key'])==sorted(old['rules'],key=lambda r:r['key'])))
        run(snapshot,active,'trained')
        run(snapshot,ablated,'ablated')
    summary()

if __name__=='__main__':
    main()
