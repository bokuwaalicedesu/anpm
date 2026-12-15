"""Verify fresh and historical gates before publishing an item-scoped percentage parent."""
import fcntl
import json
from pathlib import Path
from runpy import run_path

from moc_admission import ram_admission_store
from moc_curriculum import write_durable
from moc_ram import ensure_dir
from moc_retail_context import RetailContextModel
from moc_retail_live import source_digest
from moc_retail_subcall import TARGET, prepare

ROOT=Path(__file__).resolve().parents[1]
STUDY=ROOT/"docs/experiments/2026-12-07-context-composition"
TRIAL=run_path(str(ROOT/"scripts/evaluate-retail-phrasing.py"))
HISTORIC=run_path(str(ROOT/"scripts/bench-offer-scope.py"))


def read(path):
    return json.loads(path.read_bytes())


def publish():
    folder=STUDY/"phrasing"
    result=read(folder/"evaluation.json")
    if result["seal_sha256"]!=source_digest(folder/"seal.json"):
        raise ValueError("Unmatched candidate seal")
    sources=read(folder/"seal.json")["files"]
    for name,digest in sources.items():
        if source_digest(ROOT/name)!=digest:
            raise ValueError("Validated sources changed")
    checkpoint=STUDY/"retail/retail.bin"
    original_seal=read(STUDY/"retail/candidate-seal.json")
    old, historical_store,_=HISTORIC["previous_assets"]()
    panels=result["panels"]
    comparisons={}
    for name in ("new","replication","first","prior_scope"):
        arm=panels[name]["arms"]["phrasing"]
        scored=[HISTORIC["apply"](q,"previous",old,historical_store)["grade"]["outcome"] for q in arm["rows"]]
        comparisons[name]=dict(phrase_correct=scored.count("correct_serve"),phrase_wrong=scored.count("wrong_accept"),
                               **arm["summary"])
    criteria=dict(no_wrong=all(p["arms"]["phrasing"]["summary"]["wrong_acceptances"]==0 for p in panels.values()),
                  preserves_coverage=all(v["correct_serves"]>=v["phrase_correct"] for v in comparisons.values()),
                  additional_unseen_answers=panels["new"]["arms"]["phrasing"]["summary"]["correct_serves"]>
                                             panels["new"]["arms"]["scope"]["summary"]["correct_serves"])
    parent=TRIAL["parent"](checkpoint)
    live=ram_admission_store()
    eligible=all(criteria.values()) and live.lookup(TARGET) is not None
    root=live.path/"retail-context"
    dest=root/parent["checkpoint_sha256"]/"retail.bin"
    ensure_dir(dest.parent)
    with (root/".publish.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if not dest.exists():
            RetailContextModel.load(checkpoint).dump(dest)
        if source_digest(dest)!=parent["checkpoint_sha256"]:
            raise ValueError("Archived evidence did not round-trip")
        record=dict(parent=parent,readers={Path(n).name:h for n,h in sources.items() if n.endswith(".py")},
                    evaluation_sha256=source_digest(folder/"evaluation.json"))
        write_durable(dest.parent/"candidate-seal.json",original_seal)
        write_durable(dest.parent/"qualification.json",read(STUDY/"retail/qualification.json"))
        active=bool(eligible and prepare(live,parent))
        pointer = root / "active.json"
        if active and (not pointer.is_file() or read(pointer) != record):
            from moc_learning_events import before_commit, committed
            before_commit(live.path)
            write_durable(pointer, record)
            committed(live.path, "Retail context router updated", pointer)
        write_durable(folder/"publication.json",dict(active=active,criteria=criteria,
                 comparison=comparisons,archive=str(dest),checkpoint_bytes=dest.stat().st_size,**record))


if __name__=="__main__":
    publish()
