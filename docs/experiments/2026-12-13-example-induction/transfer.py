"""Relocate an admitted example graph with its active claims; ablate only one checkpoint per copy."""
from datetime import datetime,timezone
import argparse,json,os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile,ZIP_DEFLATED
from hashlib import sha256

from moc_admission import ram_admission_store
from moc_goods_apps import identifier
from moc_induced_teaching import CLAIM,FOLDER
from moc_teaching_loop import _where
from snapshot import HERE,PERSONAL,descriptor,dump,inventory,stable_copy


def fingerprint(dir):
    return {str(p.relative_to(dir)):descriptor(p) for p in sorted(dir.rglob("*")) if p.is_file()}

def capture(source,destination,corpus):
    source=source.resolve()
    if destination.exists():raise ValueError("Preserve the earlier snapshot")
    destination.mkdir(parents=True)
    cat=json.loads((source/FOLDER/"catalog.json").read_bytes())
    alias="tessel" if corpus=="main" else "glintroll"
    matches=[(gid,meta) for gid,meta in cat["records"].items() if alias in meta["aliases"]]
    if len(matches)!=1:raise ValueError("No uniquely verifiable learned record in the selected store")
    gid,meta=matches[0]
    def add(f):stable_copy(f,destination/f.relative_to(source))
    for graph,domain in ((gid,CLAIM),(identifier("math"),"goods_app_component"),(identifier("economics"),"goods_app_component")):
        add(source/(graph+".apm"))
        _,claim=_where(source,domain,graph)
        for f in sorted(claim.iterdir()):
            if f.is_file() and f.suffix in (".bin",".json"): add(f)
    add(source/FOLDER/"catalog.json")
    job=source/FOLDER/"jobs"/meta["lesson_id"]
    for f in sorted(job.glob("*.json")):add(f)
    return gid,meta

def score(target,name,corpus,out,*,conversion,price):
    args=[sys.executable,"-B",str(HERE/"grade.py"),name,str(target),str(out),"--corpus",corpus]
    if conversion:args.append("--has-conversion")
    if price:args.append("--has-price")
    subprocess.run(args,check=True)

def arm(source,folder,corpus,score_dir=None):
    frozen=folder/"copied-checkpoint"
    gid,meta=capture(source,frozen,corpus)
    files=fingerprint(frozen)
    archive=folder/"validated-files.zip"
    with ZipFile(archive,"x",compression=ZIP_DEFLATED) as out:
        for name in files:out.write(frozen/name,name)
    moved=folder/"reopened"
    with ZipFile(archive) as archive_in:
        assert sorted(archive_in.namelist())==sorted(files)
        for name,digest in files.items():
            payload=archive_in.read(name)
            target=(moved/name).resolve()
            if moved.resolve() not in target.parents or sha256(payload).hexdigest()!=digest["sha256"]:raise ValueError("Unverified archive member")
            target.parent.mkdir(exist_ok=True,parents=True)
            with target.open("xb") as stream:stream.write(payload)
    assert fingerprint(moved)==files
    cohort=HERE if corpus=="main" else HERE/"independent"
    scores=score_dir or cohort/"runs"
    score(moved,"relocated",corpus,scores/"relocated.json",conversion=True,price=True)
    variants=[("without-conversion",gid,False,True),("without-price",identifier("math"),True,False),
              ("without-decoy",identifier("economics"),True,True)]
    for name,removed,present,price in variants:
        replica=folder/name
        shutil.copytree(moved,replica)
        deleted=replica/(removed+".apm")
        digest=descriptor(deleted)
        if digest!=files[deleted.name]:raise ValueError("Unexpected checkpoint selected for ablation")
        deleted.unlink()
        score(replica,name,corpus,scores/(name+".json"),conversion=present,price=price)
    active=ram_admission_store(moved)
    for graph in (gid,identifier("math"),identifier("economics")):active.lookup_execution_id(graph)
    dump(folder/"verified.json",dict(source=str(source),graph_id=gid,aliases=meta["aliases"],materialized=files,
        copied_at_utc=datetime.now(timezone.utc).isoformat(),zip=descriptor(archive),memory_in_comparable_reader=active.measure(),
        relocated_store=str(moved),removed={n:g+".apm" for n,g,_,_ in variants}))
    print("Verified identical files",len(files),"graph",gid)

def personal_after(out):
    original=json.loads((HERE/"personal-before.json").read_bytes())
    now=inventory(PERSONAL)
    keys=original["checkpoints"]
    delta=dict(added={k:v for k,v in now.items() if k not in keys},changed=[k for k,v in keys.items() if k in now and now[k]!=v],
               removed=[k for k in keys if k not in now])
    dump(out,dict(captured_utc=datetime.now(timezone.utc).isoformat(),path=str(PERSONAL),before_count=len(keys),after_count=len(now),
         before_bytes=original["checkpoint_bytes"],after_bytes=sum(x["bytes"] for x in now.values()),changes=delta))
    return delta

if __name__=="__main__":
    cli=argparse.ArgumentParser();cli.add_argument("source",type=Path);cli.add_argument("output",type=Path);cli.add_argument("--corpus",choices=("main","independent"),default="main")
    cli.add_argument("--score-dir",type=Path)
    a=cli.parse_args();arm(a.source,a.output,a.corpus,a.score_dir)
