"""Save the serving/qualification source delta or replay a learned checkpoint over the prior freeze."""
from argparse import ArgumentParser
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PREVIOUS = HERE.parent / "2026-12-12-next-concept"
BASE = PREVIOUS / "frozen-architecture.tar.gz"
DELTA = HERE / "phrase-runtime.tar.gz"
MANIFEST = HERE / "source-manifest.json"
SCRIPTS = ["moc_conditional_plan", "moc_next_concept", "moc_grounded_desktop", "moc_phrase_learning",
           "moc_phrase_memory", "moc_phrase_probe"]
ASSETS = ["study.py","verify.py","panel.json","panel.sha256","transfer.json","transfer.sha256","sample-bindings.bin"]
def digest(data):
    return sha256(data).hexdigest()

def create():
    files = [ROOT / "scripts" / (name + ".py") for name in SCRIPTS] + [HERE / name for name in ASSETS]
    members = {}
    with tarfile.open(DELTA,"w:gz") as archive:
        for file in sorted(files):
            name = file.relative_to(ROOT).as_posix()
            data = file.read_bytes()
            members[name] = digest(data)
            item = tarfile.TarInfo(name)
            item.size = len(data)
            archive.addfile(item,io.BytesIO(data))
    MANIFEST.write_text(json.dumps(dict(base_sha256=digest(BASE.read_bytes()), delta_sha256=digest(DELTA.read_bytes()),
                                       artifacts=members),indent=2)+"\n")

def replay():
    manifest=json.loads(MANIFEST.read_text())
    assert digest(BASE.read_bytes())==manifest["base_sha256"] and digest(DELTA.read_bytes())==manifest["delta_sha256"]
    with tempfile.TemporaryDirectory(prefix="anpm-learned-phrase-replay-") as tmp:
        root=Path(tmp)
        with tarfile.open(BASE) as archive:
            archive.extractall(root,filter="data")
        with tarfile.open(DELTA) as archive:
            assert {m.name:digest(archive.extractfile(m).read()) for m in archive.getmembers()}==manifest["artifacts"]
            archive.extractall(root,filter="data")
        study=root/HERE.relative_to(ROOT)
        code="""import runpy, sys
from pathlib import Path
w=runpy.run_path(sys.argv[1]); p=Path(sys.argv[2]); w['BASE']['seed'](p)
d=p/'phrase-lessons-v1'; d.mkdir(); (d/'bindings.bin').write_bytes((w['HERE']/'sample-bindings.bin').read_bytes())
"""
        store=root/"replay-store"
        subprocess.run([sys.executable,"-c",code,str(study/"study.py"),str(store)],cwd=root,check=True)
        out=root/"run.json"
        env=dict(os.environ,ANPM_NATIVE_URL="http://127.0.0.1:1")
        subprocess.run([sys.executable,str(study/"study.py"),"--worker","changed","--store",str(store),"--out",str(out)],
                       env=env,cwd=root,check=True)
        row=json.loads(out.read_text())["row"]
        assert row["route"]=="moc" and row["grade"]=="Correct local" and row["lesson"]["label"]=="LT"
        assert row["prompt_rows"]==row["decode_rows"]==0 and row["graphs_unchanged"]
        print("Restored learned phrase with unreachable Inkling endpoint:",row["answer"])
if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--create",action="store_true")
    if parser.parse_args().create:
        create()
    replay()
