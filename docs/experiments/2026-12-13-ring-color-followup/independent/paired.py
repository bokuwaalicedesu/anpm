"""Test the published bank and ablate only its named paint relationship on identical snapshots."""
import argparse
from pathlib import Path
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from moc_router_cycle import _unpack, _publish
from study import HERE, PERSONAL, BANK, write, digest

ap=argparse.ArgumentParser()
ap.add_argument('--source-store',type=Path,default=PERSONAL)
ap.add_argument('--bank',type=Path)
options=ap.parse_args()
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    snapshot=root/'store'
    shutil.copytree(options.source_store,snapshot)
    trained=options.bank or snapshot/BANK
    bank=_unpack(trained.read_bytes())
    selected=[r for r in bank['rules'] if r.get('family')=='scene.named-paint.v1' and r.get('noun')=='ring']
    assert len(selected)==1,"No qualified named ring rule is available"
    old_file=HERE/'bank-before/model.bin'
    old=_unpack(old_file.read_bytes())
    # The control's sphere is explicitly untaught in the frozen specification.
    # Isolate a later, independently qualified sphere skill from both arms if present.
    unrelated=[r for r in bank['rules'] if r.get('family')=='scene.named-paint.v1' and
               r.get('noun')!='ring' and r not in old['rules']]
    released_digest=digest(trained)
    if unrelated:
        scoped=root/'ring-only'
        scoped.mkdir()
        bank={**bank,'rules':[r for r in bank['rules'] if r not in unrelated]}
        _publish(scoped,bank)
        trained=scoped/'model.bin'
    rest=[r for r in bank['rules'] if r not in selected]
    if rest==old['rules'] and bank['conflicts']==old['conflicts']:
        removed=old_file
    else:
        isolated=root/'ablated'
        isolated.mkdir()
        _publish(isolated,{**bank,'rules':rest})
        removed=isolated/'model.bin'
    delta=dict(trained_sha256=digest(trained),ablated_sha256=digest(removed),
               old_sha256=digest(old_file),published_sha256=released_digest,removed=selected,
               unrelated_later_rules_removed_from_both=unrelated,base_rules=len(rest),unchanged_conflicts=True)
    write(HERE/'ablation-input.json',delta)
    for arm,image in [('after',trained),('ablate',removed)]:
        subprocess.run([sys.executable,str(HERE/'study.py'),arm,'--source-store',str(snapshot),'--bank',str(image)],check=True)
