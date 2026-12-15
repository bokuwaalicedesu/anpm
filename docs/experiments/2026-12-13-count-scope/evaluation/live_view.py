"""Open only this native viewer and record which studies and X11 window were observed."""
import json,os,re,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
D=HERE.parent
ROOT=HERE.parents[3]
unit='anpm-count-scope-evidence-20261213'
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
res=call(cmd+['/bin/bash',str(ROOT/'scripts/dev.sh'),'run','python','scripts/path_desktop.py','--study','count-scope']);res.check_returncode()
title='ANPM · Learning when ordered counting applies'
for _ in range(50):
    x=call(['xwininfo','-root','-tree']).stdout
    match=re.search(r'(0x[\da-f]+) "'+re.escape(title)+'"',x,re.I)
    if match:break
    time.sleep(.25)
if not match:raise RuntimeError(state('ActiveState')+' '+res.stderr)
info=call(['xwininfo','-id',match[1]]).stdout
assert 'IsViewable' in info and state('ActiveState')=='active'
verified=json.loads((HERE/'native/verified.json').read_bytes())
out=dict(title=title,unit=unit,systemd_state=state('ActiveState'),pid=int(state('MainPID')),window=match[1],native_state='IsViewable',verified_studies=verified)
(HERE/'native/live-window.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
print(out)
