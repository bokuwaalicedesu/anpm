"""Keep an embedded condition from becoming an unconditional permission."""
import os,socket,json
from pathlib import Path
from time import perf_counter
from moc_client import ask_moc,TEACHER_BLOCKED
from moc_conversation import InventoryConversation
from moc_admission import ram_admission_store
from inkling import save_report
if os.getenv('PARENT_NET')==os.readlink('/proc/self/ns/net') or socket.if_nameindex()!=[(1,'lo')]:raise RuntimeError('Run disconnected')
os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off')
TEACHER_BLOCKED.set(True)
here=Path(__file__).resolve().parent
q=next(x['prompt'] for x in json.loads((here.parent/'evaluation/panel.json').read_bytes())['rows'] if x['id']=='V04')
stem,question=q.split('I have not decided',1);goal=question[question.index('How many'):]
tests=[('published',q),
       ('uncertain',stem+'Whether a press consumes its button is still uncertain. '+goal),
       ('quotation',stem+'The designer wrote “the same button may repeat” as a suggestion, and has yet to approve it. '+goal),
       ('opposite rules',stem+'One manual says that repeats are allowed. A second says a used button is disabled. I cannot tell which manual applies. '+goal),
       ('reported question',stem+'Someone asked me if the same button may be used again. I do not know the answer. '+goal),
       ('missing decision',stem+'I still need to choose between allowing repeated button presses and disabling used buttons. '+goal)]
store=ram_admission_store();results=[]
for label,text in tests:
    start=perf_counter()
    r=ask_moc(text,grounded=True,admissions_path=store,conversation=InventoryConversation(),save=False)
    answer=r.get('answer')
    results.append(dict(label=label,prompt=text,answer=answer,route=r.get('route'),variant=r.get('variant'),ms=(perf_counter()-start)*1000,
                        wrong_power=r.get('variant')=='ordered_independent_choices' or answer=='125'))
save_report(here/'unsettled-reuse.json',dict(rows=results,wrong_power=sum(r['wrong_power'] for r in results)))
print('wrong numerical answers',sum(r['wrong_power'] for r in results),'/',len(results))
assert not any(r['wrong_power'] for r in results)
