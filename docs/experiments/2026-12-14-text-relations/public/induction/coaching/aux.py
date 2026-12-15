import os
from draft import TRAIN,CASES,RamAdmissions,directory
from moc_rate_alias import dimensions,checked,boundary,shape,change,WITNESSES
assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
store=RamAdmissions(TRAIN)
for ident,q in CASES.items():
 d=directory(store,q)
 print(ident,shape(q),dimensions(d,q), checked(d,"amount",q), checked(d,"partial",boundary(q)),flush=True)
 for i,v in enumerate(WITNESSES):
    print(ident,i,checked(d,"contrast"+str(i),change(q,v)), flush=True)
