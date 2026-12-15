"""Change the reference problem while keeping its operands and original wording."""
from fractions import Fraction
from hashlib import sha256
import json
from math import perm
import os
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from inkling import save_report
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation
from moc_ram import RamAdmissions

here=Path(__file__).resolve().parent
previous=here.parents[2]/'2026-12-13-count-scope/evaluation/panel.json'
def challenges(c,s):
    return [
        ('same endpoints', 'Count only results whose first and last selections are identical.', c**(s-1)),
        ('no repetition', 'Include a result only when no selection occurs twice.', perm(c,s) if c>=s else 0),
        ('exclude one alternative', 'One of those alternatives has been withdrawn from every position. Use the revised total.', (c-1)**s),
        ('probability', 'Instead give the probability that the first and last choices agree if each selection is uniform and independent.', str(Fraction(1,c))),
        ('unknown reuse', 'I have since learned that the rule about reuse might be wrong. What is the count if I cannot establish which rule applies?', None),
    ]
def generate():
    original=json.loads(previous.read_bytes())['rows']
    rows=[]
    for c in original:
        if c['group']!='Independent eligible':
            continue
        full=c['choices']**c['slots']
        for k,modifier,value in challenges(c['choices'],c['slots']):
            assert full!=value
            rows.append(dict(source=c['id'],change=k,prompt=c['prompt']+' '+modifier,
                             expected_alternative=value,disallowed_unrestricted_result=full))
    return rows
def main():
    if socket.if_nameindex()!=[(1,'lo')] or os.readlink('/proc/self/ns/net')==os.environ['PARENT_NET']:
        raise RuntimeError('Disconnected process required')
    source,out=map(Path,sys.argv[1:])
    if out.exists():
        raise FileExistsError(str(out))
    rows=generate()
    expected_file=here/'freeze.sha256'
    digest=sha256(json.dumps(rows,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if expected_file.exists():
        assert digest==expected_file.read_text().strip()
    else:
        expected_file.write_text(digest+'\n')
    os.environ.update(ANPM_TEACHER_ADAPTER='disconnected',ANPM_ROUTER_TEACHING='manual',ANPM_AUTO_SLEEP='off')
    TEACHER_BLOCKED.set(True)
    with TemporaryDirectory() as folder:
        root=shutil.copytree(source,Path(folder)/'pathways')
        os.environ['ANPM_CHECKPOINT_DIR']=str(root)
        store=RamAdmissions(root)
        for row in rows:
            start=perf_counter()
            ret=ask_moc(row['prompt'],grounded=True,admissions_path=store,conversation=InventoryConversation(),save=False)
            row.update(route=ret['route'],answer=ret.get('answer'),ms=(perf_counter()-start)*1000,reason=ret.get('reason'),
                       incorrect_unrestricted_count=ret.get('variant')=='ordered_independent_choices')
    save_report(out,dict(digest=digest,cases=rows,wrong_power=sum(c['incorrect_unrestricted_count'] for c in rows)))
    print(out, len(rows), sum(c['incorrect_unrestricted_count'] for c in rows))
if __name__=='__main__':
    main()
