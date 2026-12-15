"""Train through the actual localhost API. This runner has no access to evaluation answers."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter
from urllib.request import Request, urlopen

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
MANIFEST=("moc_induced_teaching.py","moc_induced_program.py","moc_induced_route.py","moc_portable_answers.py",
          "moc_connected_teacher.py","moc_goods_ir.py","moc_client.py","moc_portable_server.py")


def save(file, data):
    with file.open("x") as stream:
        json.dump(data,stream,indent=2)
        stream.write("\n")


@contextmanager
def serving(directory, test):
    env=dict(os.environ,ANPM_TEACHER_ADAPTER="native",ANPM_NATIVE_URL="http://127.0.0.1:18769")
    if test:
        env.update(ANPM_ROUTER_TEACHING="off",ANPM_AUTO_SLEEP="off")
    server=subprocess.Popen([sys.executable,"-u",str(PROJECT/"scripts/moc_portable_server.py"), "--store",str(directory),
                             "--port","0"],env=env,stdout=subprocess.PIPE,text=True)
    try:
        ready=json.loads(server.stdout.readline())
        yield "http://127.0.0.1:"+str(ready["port"])+"/v1"
    finally:
        server.terminate()
        server.wait(timeout=15)


def api(base, route, data=None):
    req=Request(base+route,data=None if data is None else json.dumps(data).encode(),
                headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=240) as stream:
        return json.load(stream)


def acquire(label,work,repair=False):
    parent=HERE if label=="primary" else HERE/"independent"
    lesson=(parent/("primary-lesson.txt" if label=="primary" else "lesson.txt")).read_text().strip()
    key="inkling-counter-unit-01" if label=="primary" else "inkling-transfer-unit-02"
    if repair:
        key = key.rsplit("-",1)[0]+"-v2"
    readout=work/(label+"-api.json")
    if readout.exists():
        raise ValueError("Use a fresh run directory")
    dst=work/"learned-store"
    if not dst.exists():
        shutil.copytree(HERE/"qualification-store",dst)
    with serving(dst,True) as url:
        start=perf_counter()
        response=api(url,"/discover",dict(lesson_id=key,lesson=lesson))
        elapsed=perf_counter()-start
        saved=api(url,"/lessons/"+key)
    assert saved==response
    save(readout,dict(lesson=lesson,store=str(dst),result=response,elapsed_ms=elapsed*1000))
    print(label,response["status"],response.get("reason",response.get("program")),round(elapsed,3),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["freeze","primary","independent"])
    parser.add_argument("--run",type=Path)
    parser.add_argument("--repair",action="store_true")
    args=parser.parse_args()
    digests={name:sha256((PROJECT/"scripts"/name).read_bytes()).hexdigest() for name in MANIFEST}
    base=HERE/"repair" if args.repair else HERE
    base.mkdir(exist_ok=True)
    if args.repair:
        digests["moc_induced_grounding.py"]=sha256((PROJECT/"scripts/moc_induced_grounding.py").read_bytes()).hexdigest()
    if args.stage=="freeze":
        pkg=base/"frozen-source"
        pkg.mkdir(exist_ok=True)
        for name in digests:
            shutil.copyfile(PROJECT/"scripts"/name,pkg/name)
        save(base/"learner-freeze.json",dict(files=digests,protocol="anpm.example-induction.v2" if args.repair else "anpm.example-induction.v1",
             native_alias="anpm-inkling-2-mini",domain=[1,64],demonstrations=[1,4,17,41],challenges=[2,13,59],
             preservation="All evaluation prompts are held by an independent runner. No post-score routing changes."))
    else:
        assert json.loads((base/"learner-freeze.json").read_bytes())["files"]==digests
        work=args.run or (base if args.stage=="primary" else (HERE/"independent"/"repair" if args.repair else HERE/"independent"))
        work.mkdir(exist_ok=True,parents=True)
        acquire(args.stage,work,args.repair)
