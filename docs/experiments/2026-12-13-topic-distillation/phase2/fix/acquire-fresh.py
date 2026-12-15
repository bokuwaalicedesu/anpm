"""Seal the original gate and collect independent new source observations through Inkling's native API."""
from contextlib import contextmanager
import argparse
import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from time import perf_counter

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[2]/"2026-12-13-example-induction"
sys.path.insert(0,str(BASE))
from acquire import api,save

@contextmanager
def original_service(store):
    frozen=BASE/"promotion"/"serving-source"
    expected=json.loads((BASE/"promotion"/"serving-freeze.json").read_bytes())["files"]
    if any(sha256((frozen/name).read_bytes()).hexdigest()!=digest for name,digest in expected.items()):
        raise ValueError("The archived pre-fix teaching service differs from its recorded manifest")
    server=frozen/"moc_portable_server.py"
    env=dict(os.environ,ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769",
             ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off",PYTHONPATH=str(BASE.parents[2]/"scripts"))
    with subprocess.Popen([sys.executable,"-u",str(server),"--store",str(store),"--port","0"],
                          env=env,stdout=subprocess.PIPE,text=True) as child:
        try:
            ready=json.loads(child.stdout.readline())
            yield f"http://127.0.0.1:{ready['port']}/v1"
        finally:
            child.terminate()
            child.wait(timeout=15)

parser=argparse.ArgumentParser()
parser.add_argument("--output",type=Path,required=True,help="A new study directory for an independent rerun")
args=parser.parse_args()
args.output.mkdir(exist_ok=True, parents=True)
out=args.output/"before-store"
if (args.output/"before-acquisition.json").exists():
    raise SystemExit("Choose a new run directory")
if not out.exists():
    shutil.copytree(BASE/"qualification-store",out)
result={}
with original_service(out) as url:
    for filename,key in (("fresh","kelvo-repair-fresh-transfer"),("conditional","kelvo-repair-conditional-control")):
        lesson=(HERE/"sources"/(filename+".txt")).read_text().strip()
        start=perf_counter()
        answer=api(url,"/discover",dict(lesson_id=key,lesson=lesson))
        result[key]=dict(source=lesson,elapsed_ms=1000*(perf_counter()-start),result=answer)
grad=BASE/"promotion"/"serving-source"/"moc_induced_grounding.py"
expected=json.loads((BASE/"promotion"/"serving-freeze.json").read_bytes())["files"]["moc_induced_grounding.py"]
result["baseline_verifier_sha256"]=sha256(grad.read_bytes()).hexdigest()
result["loaded_file_still_matches_predecessor"]=(result["baseline_verifier_sha256"]==expected)
save(args.output/"before-acquisition.json",result)
print([(k,v["result"]["status"],v["result"].get("reason")) for k,v in result.items() if isinstance(v,dict)])
