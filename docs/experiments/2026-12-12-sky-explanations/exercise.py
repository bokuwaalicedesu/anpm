"""Measure automatic teaching, restart and fresh questions through the public inference entry point."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT/"scripts"))


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n")


def ask(store, prompt):
    from moc_admission import ram_admission_store
    from moc_client import ask_moc
    from moc_execution_routes import trace_label
    run = ask_moc(prompt, grounded=True, admissions_path=ram_admission_store(store), save=False)
    native = run.get("native") or {}
    fields = ("id","created_at","prompt","answer","route","reason","elapsed_ms","prompt_rows",
              "decode_rows","stages","admission","explanation","variant")
    return {**{k:run.get(k) for k in fields}, "observed_route": trace_label(run),
            "teacher_id":native.get("id"),"teacher_finish":native.get("finish_reason")}


def closed_process(store, prompt, log):
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--store", str(store),
                    "--one", prompt, "--out", str(log)], check=True)
    return read(log)


def exercise(out):
    from moc_explanation_memory import read_teacher_answer
    from moc_admission import ram_admission_store
    out.mkdir(parents=True)
    original=read(HERE.parent/"2026-12-12-scene-rendering/sky-runs.json")[0]["prompt"]
    spoons=read(HERE/"transfer.json")
    topics=[("sky",original,read(HERE/"panel.json")),("spoons",spoons["train"],spoons["probes"])]
    with TemporaryDirectory(prefix="anpm-explanation-trial-") as tmp:
        store=Path(tmp)/"growing"
        store.mkdir()
        for name,prompt,_ in topics:
            cold=ask(store,prompt)
            write(out/(name+"-cold.json"),cold)
            hot=closed_process(store,prompt,out/(name+"-restart.json"))
            print(name,"first",cold["observed_route"],cold["admission"].get("decision"),"restart",hot["observed_route"],hot["decode_rows"],flush=True)
            if cold["admission"].get("decision")=="admitted":
                original_bytes=cold["answer"].encode()
                answer_hash=hashlib.sha256(original_bytes).hexdigest()
                restored=read_teacher_answer(ram_admission_store(store),answer_hash)
                if isinstance(restored,str):
                    restored=restored.encode()
                assert restored==original_bytes
                write(out/(name+"-roundtrip.json"),dict(source_bytes=len(original_bytes),sha256=answer_hash,identical=True))
        if (store/"explanations-v1").is_dir():
            shutil.copytree(store/"explanations-v1",out/"learned")
        checks=[]
        for name,_,probes in topics:
            for index,case in enumerate(probes,1):
                # Each probe starts from the identical two-topic state. A real fallback can learn
                # only on its own private copy and cannot change the next probe's result.
                copy=Path(tmp)/f"p-{name}-{index}"
                shutil.copytree(store,copy)
                result=closed_process(copy,case["prompt"],out/f"{name}-{index:02}.json")
                checks.append(dict(topic=name,**case,route=result["observed_route"],positions=result["decode_rows"],
                                   answer=result["answer"],elapsed_ms=result["elapsed_ms"],trace=f"{name}-{index:02}.json"))
                print(name,case["name"],result["observed_route"],result["decode_rows"],flush=True)
                write(out/"panel-results.json",checks)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store",type=Path)
    parser.add_argument("--one")
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    if args.one:
        write(args.out,ask(args.store,args.one))
    else:
        exercise(args.out)
