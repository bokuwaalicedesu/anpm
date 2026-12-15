"""Compare the accepted local counts with the same stored records through C++ readers."""
from pathlib import Path
import json
import os
import socket
import sys

from inkling import save_report
from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions
from moc_repeated_choices import handle
from moc_sleep import candidates, discover, load_roots, pack
from moc_sleep_direct import DirectImage

here = Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_bytes())

def run(reader, expected):
    outcomes=[]
    for key,prompt,want in expected:
        obj={}
        accepted=handle(prompt,reader,obj,lambda *a:None,lambda *a,**k:None)
        answer=obj.get('answer') if accepted else None
        outcomes.append(dict(case=key,expected=str(want),actual=answer,matched=answer==str(want)))
    return dict(checked=len(outcomes),same=sum(c['matched'] for c in outcomes),cases=outcomes)

if __name__=='__main__':
    panel,trace=map(Path,sys.argv[1:3])
    output=Path(sys.argv[3]) if len(sys.argv)>3 else here/"readback.json"
    assert socket.if_nameindex()==[(1,'lo')] and os.readlink('/proc/self/ns/net')!=os.environ['PARENT_NET']
    obs=read(trace)
    assert obs['teacher_blocked'] and not obs['contacts']
    cases={c['id']:c for c in read(panel)['rows']}
    expected=[]
    for r in obs['rows']:
        c=cases[r['id']]
        if r['status']=='local' and r['trace'].get('variant')=='ordered_independent_choices' and c.get('expected') is not None:
            expected.append((c['id'],c['prompt'],c['expected']))
    assert expected
    store=RamAdmissions(Path(obs['snapshot']))
    roots=load_roots(store.path)
    groups=discover(roots)
    results={'resident':run(store,expected),'packed_cpp':run(PackedIndex(store),expected)}
    for i,(helpers,nested) in enumerate(candidates(groups)):
        image=DirectImage(pack(roots,groups,helpers,nested)[0])
        try:
            results['layout_'+str(i)]={**run(image,expected),'helpers':helpers,'nested':nested}
        finally:
            image.close()
    save_report(output,results)
    for label,counts in results.items():
        print(label,counts['same'],counts['checked'])
        assert counts['same']==counts['checked']
