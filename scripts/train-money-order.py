"""Learn a persistent money order router from real, checkable Inkling responses."""
import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import runpy
from urllib.request import ProxyHandler, build_opener

from moc_admission import ram_admission_store
from moc_curriculum import fingerprint, write_durable
from moc_curriculum_teacher import teacher
from moc_ram import ensure_dir
from moc_ram_guard import guarded_training

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "benchmarks/curriculum/money-order-teaching-v1.json"
POLICY = (
    "Calculate the final USD price from the adjustments in the order specified by the user. "
    "If the order is unknown or not specified, reply only CLARIFY. Otherwise reply only with "
    "USD and the final amount to two decimals. Do not invent a missing order."
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--curriculum", type=Path, default=MANIFEST)
    parser.add_argument("--endpoint", default="http://127.0.0.1:18769")
    args = parser.parse_args()
    with guarded_training() as guard:
        if (args.output / "training.json").exists():
            raise ValueError("A completed study already exists here. Select a new output directory to measure a resume from the same durable journal.")
        store = ram_admission_store(args.store)
        from moc_money_learning import contract
        if any(store.lookup(contract(op)) is None for op in ("flat_fee","discount")):
            raise ValueError("Order training requires both numerical pathways. First learn the fee and discount lessons in this same store.")
        before = store.measure()
        raw = args.curriculum.read_bytes()
        lessons = json.loads(raw)["examples"]
        ledger = store.path / "curriculum" / "order-v1"
        ensure_dir(ledger)
        ensure_dir(args.output)
        with (ledger / ".train.lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            props = json.load(build_opener(ProxyHandler({})).open(args.endpoint+"/props", timeout=10))
            if props.get("anpm_runtime") != "inkling-observer-v1":
                raise ValueError("This curriculum requires the ordinary Inkling observer endpoint.")
            digest = runpy.run_path(str(ROOT / 'scripts/bench-continual-composition.py'))['model_digest']
            model_sha, _ = digest(Path(props["model_path"]))
            identity = {"model_sha256":model_sha,"engine":props.get("build_info"),"policy":POLICY,
                        "temperature":0,"seed":42,"max_tokens":2048,"cache_prompt":False}
            rows=[]
            called=0
            for i, lesson in enumerate(lessons):
                guard.check()
                key = fingerprint({"lesson":lesson,"teacher":identity})
                path = ledger / (key+".json")
                if path.exists():
                    receipt = json.loads(path.read_bytes())
                    if receipt["key"] != key or receipt["lesson"] != lesson:
                        raise RuntimeError("Mismatched durable teacher observation")
                else:
                    result = teacher(lesson,args.endpoint,policy=POLICY)
                    guard.check()
                    receipt = {"key":key,"lesson":lesson,"teacher":identity,"response":result}
                    write_durable(path,receipt)
                    called += 1
                rows.append(receipt)
                print(json.dumps({"event":"case","pass":"Observe order","index":i+1,"total":len(lessons),
                                  "name":lesson["id"],"answer":receipt["response"]["answer"]}),flush=True)
            guard.check()
            from moc_learned_order import fit_and_publish
            report = fit_and_publish(store, rows, args.output, sha256(raw).hexdigest(), guard)
            report.update(initial_memory=before,final_memory=store.measure(),source_teacher=identity,
                          curriculum_path=str(args.curriculum.resolve()),journal=str(ledger))
            report["training"]["new_teacher_calls"] = called
            write_durable(args.output/"training.json",report)
            print(json.dumps({"event":"complete","training":report["training"],"checkpoint":report["checkpoint"]}),flush=True)


if __name__ == "__main__":
    from moc_training_supervisor import training_cli
    raise SystemExit(training_cli(main, Path(__file__).resolve()))
