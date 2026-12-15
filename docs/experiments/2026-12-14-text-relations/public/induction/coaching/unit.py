import os
from draft import TRAIN,CASES,RamAdmissions,directory
from moc_rate_alias import units,shape
assert str(os.getppid())==os.environ["ANPM_RAM_SUPERVISOR_PID"]
store=RamAdmissions(TRAIN)
for key,text in CASES.items():
 f=directory(store,text)
 _,ports,order,scalar=shape(text)
 print(key,units(f,ports[order[1]]['unit']))
