"""Open only this native viewer and record which studies and X11 window were observed."""
import argparse,json,os,re,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
D=HERE.parent
ROOT=HERE.parents[3]
parser=argparse.ArgumentParser()
parser.add_argument('--unit-price',action='store_true')
parser.add_argument('--purchase-roles',action='store_true')
parser.add_argument('--purchase-relations',action='store_true')
parser.add_argument('--purchase-transfer',action='store_true')
parser.add_argument('--text-relations',action='store_true')
args=parser.parse_args()
study='purchase-roles' if args.purchase_roles else 'unit-price-transfer' if args.unit_price else 'count-meaning'
if args.purchase_roles:HERE=D.parent/'2026-12-13-purchase-roles/evaluation'
unit='anpm-purchase-roles-evidence-20261214' if args.purchase_roles else 'anpm-count-meaning-evidence-20261213'
if args.purchase_relations:
    study='purchase-relations'
    HERE=D.parent/'2026-12-14-purchase-relations/evaluation'
    unit='anpm-purchase-relations-evidence-20261214'
if args.purchase_transfer:
    study='purchase-timing'
    HERE=D.parent/'2026-12-14-purchase-transfer/evaluation'
    unit='anpm-purchase-transfer-evidence-20261214'
if args.text_relations:
    study='text-relations'
    HERE=D.parent/'2026-12-14-text-relations/evaluation'
    unit='anpm-text-relations-evidence-20261214'
call=lambda args: subprocess.run(args,text=True,capture_output=True)
def state(prop):
    return call(['systemctl','--user','show',unit+'.service','-p',prop,'--value']).stdout.strip()
if state('ActiveState')=='active':
    # This named transient unit was launched only for this specific study viewer.
    call(['systemctl','--user','stop',unit+'.service']).check_returncode()
    for _ in range(50):
        if state('LoadState')=='not-found':break
        time.sleep(.1)
cmd=['systemd-run','--user','--collect','--unit='+unit,'--working-directory='+str(ROOT)]
for k in ('DISPLAY','WAYLAND_DISPLAY','XDG_RUNTIME_DIR'):
    if os.getenv(k):cmd+=['--setenv='+k+'='+os.environ[k]]
res=call(cmd+['/bin/bash',str(ROOT/'scripts/dev.sh'),'run','python','scripts/path_desktop.py','--study',study]);res.check_returncode()
title='ANPM · Learning purchase roles' if args.purchase_roles else 'ANPM · Unit-price teaching follow-up' if args.unit_price else 'ANPM · Understanding counting instructions'
if args.purchase_relations:title='ANPM · Connecting purchase facts'
if args.purchase_transfer:title='ANPM · Transfer and public lessons'
if args.text_relations:title='ANPM · People and events in text'
for _ in range(50):
    x=call(['xwininfo','-root','-tree']).stdout
    match=re.search(r'(0x[\da-f]+) "'+re.escape(title)+'"',x,re.I)
    if match:break
    time.sleep(.25)
if not match:raise RuntimeError(state('ActiveState')+' '+res.stderr)
info=call(['xwininfo','-id',match[1]]).stdout
assert 'IsViewable' in info and state('ActiveState')=='active'
verified=json.loads((HERE/'native/verified.json').read_bytes())
if args.purchase_transfer:
    other=D.parent/'2026-12-14-phase3-resumed/evaluation/native/verified.json'
    if other.exists():verified+=json.loads(other.read_bytes())
out=dict(title=title,study=study,unit=unit,systemd_state=state('ActiveState'),pid=int(state('MainPID')),window=match[1],native_state='IsViewable',verified_studies=verified)
(HERE/'native/live-window.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
print(out)
