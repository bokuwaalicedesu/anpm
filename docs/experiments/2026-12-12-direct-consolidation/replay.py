"""Restore the portable store, verify measured arenas, and replay two local routes without Inkling."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tarfile
import tempfile
import study
from moc_sleep_generation import head,source_identity

def load(name):
    return json.loads((study.HERE/name).read_bytes())
def replay():
    manifest=load("input.json")
    decision=load("decision.json")
    results=load("results.json")
    assert decision["primary_report_sha256"]==study.digest(study.HERE/"results.json")
    assert all(c["passed"] for c in results["checks"]["sealed"])
    assert decision["eligible"]==all(decision["gates"].values())
    os.environ["ANPM_NATIVE_URL"]="http://127.0.0.1:1"
    os.environ["ANPM_PHRASE_LEARNING"]="on"
    os.environ.pop("ANPM_NEXT_CONCEPT_MODEL",None)
    scan=load("scan.json")
    with tempfile.TemporaryDirectory(prefix="anpm-consolidation-replay-") as tmp:
        tmp=Path(tmp);path=tmp/"pathways";path.mkdir()
        seed=study.HERE/"serving-seed.tar.gz"
        assert study.digest(seed)==manifest["portable_sha256"]
        with tarfile.open(seed) as tar:
            tar.extractall(path,filter="data")
        for name,record in manifest["portable_records"].items():
            assert study.digest(path/name)==record["sha256"]
        assert decision["source"]==source_identity(path)
        roots,groups,layouts=study.build_images(path,tmp)
        assert {d["payload_sha256"] for d in scan["candidates"]}=={study.digest(l["path"]) for l in layouts.values()}
        layout=next(s for s in layouts.values() if study.digest(s["path"])==decision["selected_arena_sha256"])
        assert layout["path"].read_bytes()==(study.HERE/decision["arena_file"]).read_bytes()
        control=study.RamAdmissions(path);direct=study.DirectStore(path,layout["path"].read_bytes())
        panel=load("deployment-cases.json")
        c=panel["pair"];pair=study.signature(study.public(direct,c["prompt"]))
        assert pair==study.signature(study.public(control,c["prompt"]))
        assert [s.split()[0] for s in pair["answers"]]==c["values"]
        c=panel["equality"]
        oven=study.public_observation(study.public(direct,c["prompt"],study.ROOT/c["image"]))
        assert oven==study.public_observation(study.public(control,c["prompt"],study.ROOT/c["image"]))
        assert oven["phrase"]=="LT" and oven["prompt_rows"]==oven["decode_rows"]==0
        assert head(path)["active"] is None
        print("Portable snapshot:",len(roots),"pathways,",len(layouts),"identical layouts.")
        print("Numerical pair:",pair["answers"])
        print("Learned strict comparison at equality:",oven["answer"])
    print("Verified the published selection receipt, measured arena and deployment decision.")
if __name__=="__main__":replay()
