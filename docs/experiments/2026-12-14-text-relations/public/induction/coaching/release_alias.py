"""Rebuild and nominate on a disposable copy. An approved release can replay locally."""
from receive import TRAIN as CACHE,HERE,read
import os,shutil,sys
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from inkling import save_report
from moc_ram import RamAdmissions
from moc_rate_alias import qualify
from moc_ram_guard import require_headroom

CANDIDATE = CACHE.parent/'alias-nominee'
PERSONAL = Path.home()/'.local/state/anpm/pathways'


def digest(f):
    return sha256(f.read_bytes()).hexdigest()


def files(folder):
    return {str(f.relative_to(folder)):digest(f)
            for pattern in ["*.apm","context-links/*.acl"] for f in sorted(folder.glob(pattern))}


def main(mode):
    assert mode in ["nomination", "activation"]
    assert os.environ.get("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
    assert not (HERE/(mode+".json")).exists()
    require_headroom()
    target=PERSONAL if mode=="activation" else CANDIDATE
    code={p.name:digest(p) for p in sorted(Path("scripts").glob("moc_three_port_*.py"))}
    code["moc_rate_alias.py"]=digest(Path("scripts/moc_rate_alias.py"))
    if mode=="nomination":
        shutil.copytree(CACHE.parent/"nominee",target)
    else:
        prior = read(HERE/"nomination.json")
        assert prior["code"]==code and read(HERE/"checks.json")["correct"]==24
    pre=files(target)
    old=RamAdmissions(target).measure()
    stages={}
    for case in ("D01","D02","D03","D04"):
        folder=HERE/case
        src=read(folder/"worker.json")
        assert src["teacher_id"]==read(folder/'answer.json')['native']['id']
        if mode=="activation":
            for k,d in prior['diff'].items():assert not (target/k).exists() or digest(target/k)==d
        for path in (folder/"evidence").glob("*/*/*.json"):
            place=target / "three-port-lessons.v1" / path.relative_to(folder/"evidence")
            if path.name in ("alias-proof.json", "independent.json"):
                continue
            place.parent.mkdir(parents=True,exist_ok=True)
            if not place.exists():shutil.copy2(path,place)
            assert digest(path)==digest(place)
        with patch("moc_three_port_teacher.request_teacher",side_effect=AssertionError("Unexpected teacher")):
            result=qualify(src,RamAdmissions(target),src['proposed_domain'])
        assert result['decision']=='admitted',result
        stages[case]=dict(decision=result,memory=RamAdmissions(target).measure())
    now=files(target)
    assert pre.items()<=now.items()
    delta={k:d for k,d in now.items() if k not in pre}
    assert sum(k.endswith('.apm') for k in delta)==4
    assert sum(k.endswith('.acl') for k in delta)==4
    if mode=="activation": assert delta==prior['diff']
    state=dict(store=str(target),pre=pre,code=code,diff=delta,before=old,after=stages['D04']['memory'],
               decisions=stages,additional_teacher_calls=0)
    save_report(HERE/(mode+".json"),state)
    print(mode,old['resident_bytes'],stages['D04']['memory']['resident_bytes'])
if __name__=='__main__':main(sys.argv[1])
