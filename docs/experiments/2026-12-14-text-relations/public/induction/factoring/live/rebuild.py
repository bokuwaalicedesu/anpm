"""Replay ordinary automatic lessons into an empty, disconnected temporary store."""
import tempfile,shutil,os,socket
from unittest.mock import patch
from release import SHADOW,HERE,sha,c,save_report
from moc_router_text import teach
from moc_ram import RamAdmissions

def copy_evidence(src,target):
    for f in sorted(src.glob('**/*.json')):
        if f.name in ('lesson.json','alias-proof.json') or f.name.startswith('group-'):
            continue
        dest=target/f.relative_to(src)
        dest.parent.mkdir(exist_ok=True,parents=True)
        shutil.copy2(f,dest)

def main():
    assert socket.if_nameindex()==[(1,'lo')] and os.environ['PARENT_NET']!=os.readlink('/proc/self/ns/net')
    known=c.latest(RamAdmissions(SHADOW))
    with tempfile.TemporaryDirectory(prefix='anpm-replay-') as scratch:
        store=RamAdmissions(scratch)
        assert not store.records()
        stages=[]
        copy_evidence(HERE/'evidence',store.path/c.VERSION)
        stream=['public','cost','energy','coaching/D01','coaching/D02','coaching/D03','coaching/D04']
        for case in stream:
            frame=HERE.parents[1]/case
            item=c.read(frame/"worker.json")
            item['store']=scratch
            copy_evidence(frame/"evidence",store.path/"three-port-lessons.v1")
            with patch('moc_three_port_teacher.request_teacher',side_effect=AssertionError("extra native call")):
                decision=teach(item,lambda *args:item["proposed_domain"])
            stage=c.latest(RamAdmissions(scratch))
            stages.append(dict(source=case,decision=decision['decision'],
                               generation=stage[0]["generation"] if stage else None))
        restored=c.latest(RamAdmissions(scratch))
        assert restored[1]==known[1]
        assert all(row['decision']==('withheld' if row['source']=='energy' else 'admitted') for row in stages)
        output=dict(stages=stages,matched_packed_program=True,teacher_calls=0,
                    nomination_sha256=sha(HERE/"nomination.json"))
        saved=HERE/'rebuild.json'
        if saved.exists():assert c.read(saved)==output
        else:save_report(saved,output)
        print(output)
if __name__=="__main__":main()
