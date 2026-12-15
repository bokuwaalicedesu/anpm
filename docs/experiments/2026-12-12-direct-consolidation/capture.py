"""Capture a stable WSL pathway store for a read-only consolidation experiment."""
import argparse
from contextlib import ExitStack
from hashlib import file_digest, sha256
from itertools import chain
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_ram_guard import guarded_training

def inventory(root):
    found = {}
    for path in chain((root,),root.rglob("*")):
        info = path.lstat()
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ValueError(f"Unsupported snapshot entry: {path}")
        found[path.relative_to(root)] = (info.st_dev, info.st_ino, info.st_mode, info.st_size,
                                         info.st_mtime_ns, info.st_ctime_ns)
    return found

def portable(path):
    return ((len(path.parts)==1 and path.suffix==".apm") or
            path.parts[0] in {"context-links","routers","public-binding","offer-scope","retail-context"}
            or path.as_posix()=="phrase-lessons-v1/bindings.bin")

def capture(source, destination, archive, manifest):
    source, destination = source.resolve(strict=True), destination.resolve()
    archive, manifest=archive.resolve(),manifest.resolve()
    outputs=(destination,archive,manifest)
    if not source.is_dir() or any(p.exists() for p in outputs):
        raise ValueError("Provide a source directory and three unused output paths")
    if any(source==p or source in p.parents for p in outputs):
        raise ValueError("Snapshot output must be outside the learned store")
    if len(set(outputs))!=3 or any(p in q.parents for p in outputs for q in outputs):
        raise ValueError("Snapshot directory, archive and manifest must be separate")
    for target in outputs:
        target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with guarded_training() as guard, ExitStack() as stages:
        def temp_in(parent):
            return Path(stages.enter_context(tempfile.TemporaryDirectory(dir=parent)))
        copy=temp_in(destination.parent)/"input"
        staged_archive=temp_in(archive.parent)/"serving.tar.gz"
        staged_manifest=temp_in(manifest.parent)/"manifest.json"
        before=inventory(source)
        def copy_file(src,dst):
            if guard.error:
                guard.check()
            return shutil.copy2(src,dst)
        shutil.copytree(source,copy,symlinks=True,copy_function=copy_file)
        if inventory(source)!=before or set(inventory(copy))!=set(before):
            raise RuntimeError("The source changed during capture. Retry in a stable interval.")
        rows={}
        for name,meta in sorted(before.items()):
            if not stat.S_ISREG(meta[2]):
                continue
            if guard.error:
                guard.check()
            with (copy/name).open("rb") as stream:
                digest=file_digest(stream,"sha256").hexdigest()
            with (source/name).open("rb") as stream:
                if file_digest(stream,"sha256").hexdigest()!=digest:
                    raise RuntimeError("Source content changed during capture")
            rows[name.as_posix()]={"sha256":digest,"bytes":meta[3],"mtime_ns":meta[4]}
        if inventory(source)!=before:
            raise RuntimeError("Source entries changed during final verification")
        files={Path(name) for name in rows if portable(Path(name)) and not name.endswith(".lock")}
        with tarfile.open(staged_archive,"w:gz",format=tarfile.PAX_FORMAT) as tar:
            for path in sorted(files):
                if guard.error:
                    guard.check()
                tar.add(copy/path,arcname=path.as_posix(),recursive=False)
        signature=sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        with staged_archive.open("rb") as stream:
            portable_hash=file_digest(stream,"sha256").hexdigest()
        staged_manifest.write_text(json.dumps(dict(files=len(rows),source_bytes=sum(f["bytes"] for f in rows.values()),
            inventory_sha256=signature,portable_sha256=portable_hash,
            portable_records={name:data for name,data in rows.items() if Path(name) in files},
            policy="Complete private snapshot, checked for concurrent mutation. Portable archive contains serving checkpoints and routing data; request history and background training journals remain private."),indent=2)+"\n")
        guard.check()
        # The manifest is the completion record. Link each staged file without
        # replacing an existing artifact. Temporary directories share the
        # corresponding output filesystem, including when outputs span mounts.
        destination.mkdir(mode=0o700)
        try:
            os.link(staged_archive,archive)
            try:
                os.rename(copy,destination)
                os.link(staged_manifest,manifest)
            except BaseException:
                archive.unlink()
                raise
        except BaseException:
            # Only this call's newly reserved private destination is removed.
            shutil.rmtree(destination)
            raise
        print(f"Captured {len(rows)} files, {len(files)} portable records, generation {signature}")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    args=p.parse_args()
    capture(args.store,args.output,args.archive,args.manifest)
