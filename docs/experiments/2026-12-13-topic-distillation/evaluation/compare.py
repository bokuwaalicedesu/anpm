"""Score a frozen candidate and identical ablation; freeze every input to the comparison."""
import argparse
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def files(root,pattern):
    return {str(p.relative_to(root)):digest(p) for p in sorted(root.glob(pattern)) if p.is_file()}

def run(arm,path):
    out=HERE/(arm+'.json')
    if out.exists():
        raise ValueError("New arm needs a separate output location")
    subprocess.run([sys.executable,str(HERE/'score.py'),arm,str(path),str(out)],check=True)
    return json.loads(out.read_text())

def write(path, value):
    with path.open('x') as f:
        json.dump(value,f,indent=2);f.write('\n')

def comparable(r):
    return (r['id'],r['result'],r['http'].get('status'),r['http'].get('answer'),r['http'].get('outputs'),
            r['http'].get('connections'),r['desktop'].get('route'))

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('candidate',type=Path)
    args=cli.parse_args()
    old=json.loads((HERE/'baseline-snapshot.json').read_text())['checkpoints']
    code=files(args.candidate,'*.apm')
    if code!=old:
        raise RuntimeError("Changed checkpoints invalidate the controlled wording comparison")
    policy=args.candidate/'wording-induction-v1'
    if not policy.is_dir():raise RuntimeError("Candidate wording data is absent")
    learned=files(policy,'**/*')
    if not learned:raise RuntimeError("Candidate wording data is empty")
    before=json.loads((HERE/'before.json').read_text())
    # Keep the user's full state in a private temporary directory off the archive.
    with tempfile.TemporaryDirectory(dir=args.candidate.parent) as tmp:
        isolated=Path(tmp)/'candidate'
        shutil.copytree(args.candidate,isolated,symlinks=True)
        if files(isolated,'*.apm')!=old or files(isolated/policy.name,'**/*')!=learned:
            raise RuntimeError("Candidate changed while being copied")
        ablated=Path(tmp)/'without-wording'
        shutil.copytree(isolated,ablated,symlinks=True,ignore=lambda folder,names:
                        {policy.name} if Path(folder)==isolated and policy.name in names else set())
        if files(ablated,'*.apm')!=old or (ablated/policy.name).exists():
            raise RuntimeError("Wording was not isolated for ablation")
        no_policy=run('without-wording',ablated)
        fixed=run('after',isolated)
    baseline_equivalent=[comparable(a)==comparable(b) for a,b in zip(before['results'],no_policy['results'],strict=True)]
    summary={}
    for group in dict.fromkeys(x['group'] for x in fixed['results']):
        subsets=[[r for r in arm['results'] if r['group']==group] for arm in (before,fixed,no_policy)]
        summary[group]=dict(count=len(subsets[0]),before=sum(r['passed'] for r in subsets[0]),
            after=sum(r['passed'] for r in subsets[1]),ablated=sum(r['passed'] for r in subsets[2]),
            false_accepts=sum(r['result'] in ('Wrong price or route','False acceptance','Route disagreement') for r in subsets[1]))
    totals=[r for r in fixed['results'] if not r['passed']]
    promoted_gate=(summary['Original purchases']['after']==6 and all(g['false_accepts']==0 for g in summary.values())
                   and all(g['after']==g['count'] for label,g in summary.items() if 'controls' in label.lower())
                   and summary['Fresh purchases']['after']>summary['Fresh purchases']['before'] and all(baseline_equivalent))
    write(HERE/'attribution.json',dict(scored_utc=datetime.now(timezone.utc).isoformat(),checkpoint_count=len(old),
          matching_prior_checkpoint_digests=(old==code),wording_artifact=learned,wording_artifact_root=policy.name,
          baseline_equivalent_on_ablation=sum(baseline_equivalent),rows=len(baseline_equivalent),
          approval_gate=promoted_gate,groups=summary))
    print('Attribution and admission gate',sum(baseline_equivalent),len(baseline_equivalent),promoted_gate,flush=True)
