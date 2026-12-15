"""Persist a sealed public-source lesson set and activate a transfer-tested router."""
import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

from moc_admission import ram_admission_store
from moc_curriculum import write_durable
from moc_public_binding import Router
from moc_public_binding_runtime import active_path


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def publish(study):
    engine = run_path(str(Path(__file__).with_name("evaluate-public-binding.py")))
    evaluation = read(study / "evaluation.json")
    qualification = read(study / "qualification.json")
    seal = engine["materialize"](study)
    if seal != evaluation["seal"]:
        raise ValueError("Evaluation and learned checkpoints have different identities")
    model = study / "arms/pooled/router.bin"
    if digest(model) != seal["arms"]["pooled"]["router_sha256"]:
        raise ValueError("Pooled router differs from the scored checkpoint")
    store = ram_admission_store()
    directory = active_path(store).parent
    directory.mkdir(parents=True,exist_ok=True)
    with (directory / ".publish.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        receipt = directory / "studies" / digest(study/"evaluation.json") / "receipt.json"
        before = store.measure()
        added = []
        verified = [item for item in qualification["results"] if item["status"]=="qualified"]
        for row in verified:
            q = row["qualified"]
            evidence = {**q["evidence"], "source_example":row["id"], "source_manifest":qualification["identity"]["source_sha256"]}
            if engine["store_graph"](store,engine["context"](q["bindings"]),q["graph"],evidence,q["bindings"]):
                added.append(q["bindings"]["operation"])
        confirmed = evaluation["arms"]["pooled"]["summary"]
        # Keep each scored router available independently of activation.
        frozen = Router.load(model)
        archive = receipt.parent / "router.bin"
        frozen.dump(archive)
        if digest(archive) != digest(model):
            raise ValueError("Archived router differs from the qualified model")
        path = active_path(store)
        active = False
        if (confirmed["wrong_acceptances"] or confirmed["incremental_correct"] <= 0 or
                evaluation["deployment_check"]["summary"]["wrong_acceptances"]):
            reason = "Live promotion requires positive primary transfer and zero wrong acceptances on both independent panels."
        elif path.is_file() and digest(path) != digest(model):
            reason = "An existing active router has additional evidence outside this study's sealed starting state."
        else:
            if not path.is_file():
                from moc_learning_events import before_commit, committed
                before_commit(store.path)
                frozen.dump(path)
                committed(store.path, "Public binding router updated", path)
            active = digest(path) == digest(model)
            reason = "The pooled checkpoint added correct answers with zero wrong accepts on both independent panels."
        after = store.measure()
        out = dict(active=active,reason=reason,router=str(archive),router_bytes=model.stat().st_size,
                   before=before,after=after,new_graph_operations=added,verified_examples=[r["id"] for r in verified],
                   active_path=str(path) if active else None,study=str(study.resolve()))
        proof_path = receipt.parent / "qualified-evidence.json"
        proof = dict(schema="anpm.public-binding-evidence.v1", qualification_sha256=digest(study/"qualification.json"),
                     teacher=qualification["identity"]["native"], source_sha256=qualification["identity"]["source_sha256"],
                     observations={f.name:digest(f) for f in sorted((study/"observations").glob("*.json"))},
                     lessons=verified)
        if proof_path.exists() and read(proof_path) != proof:
            raise ValueError("Archived evidence differs from the evaluated qualification")
        if not proof_path.exists():
            write_durable(proof_path, proof)
        if not receipt.is_file():
            write_durable(receipt,out)
        write_durable(study/"publication.json", read(receipt))
        return out


if __name__ == "__main__":
    from moc_training_supervisor import training_cli
    def main():
        parser=argparse.ArgumentParser(description=__doc__)
        parser.add_argument("study", type=Path)
        result=publish(parser.parse_args().study)
        print(result["reason"])
        return 0
    raise SystemExit(training_cli(main,__file__))
