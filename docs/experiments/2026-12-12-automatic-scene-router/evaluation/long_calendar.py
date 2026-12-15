"""Preserve both calendar receipts while submitting the same public question with a larger explicit allowance."""
import sys
import os
from cycle import HERE,STUDY,read,write,train_text
os.environ.update(ANPM_ROUTER_TEACHING='on',ANPM_ROUTER_BATCH_SIZE='30',ANPM_ROUTER_MAX_WAIT_S='65',ANPM_ROUTER_RETRY_S='5')
target=STUDY/'runs'/sys.argv[1]
wanted=next(r for r in read(HERE/'text-panel.json')['cases'] if r[0]=='wrapped-date')
out=target/'calendar-expanded.json'
if out.exists(): raise SystemExit('Existing receipt')
row=train_text('wrapped-date-expanded',wanted[1],target/'store',wanted[2],1728)
write(out,row)
print(row['route'],row['native'],row.get('router_feedback'),flush=True)
