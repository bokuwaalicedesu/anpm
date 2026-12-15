"""Read hashes from the active ANPM and make a small research copy without opening the live store."""
from hashlib import sha256
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from moc_admission import ram_admission_store
from moc_goods_apps import _load,identifier
from moc_teaching_loop import _where,claim_status

HERE=Path(__file__).resolve().parent
PERSONAL=Path.home()/".local/state/anpm/pathways"
BASE=HERE/"qualification-store"
def dump(p,obj):
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open("x",encoding="utf8") as out:
        json.dump(obj,out,indent=2,ensure_ascii=False)
        out.write("\n")
def descriptor(f):return dict(bytes=f.stat().st_size,sha256=sha256(f.read_bytes()).hexdigest())
def inventory(folder):return {f.name:descriptor(f) for f in sorted(folder.glob("*.apm"))}
def stable_copy(src,dst):
    dst.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(src,dst)
    if descriptor(src)!=descriptor(dst):raise RuntimeError("Source changed during study snapshot")

def main():
    first=inventory(PERSONAL)
    BASE.mkdir()
    for kind in ("math","economics"):
        graph=identifier(kind)
        stable_copy(PERSONAL/(graph+".apm"),BASE/(graph+".apm"))
        _,claim=_where(PERSONAL,"goods_app_component",graph)
        for file in sorted(claim.iterdir()):
            if file.is_file() and file.suffix in (".bin",".json"):
                stable_copy(file,BASE/file.relative_to(PERSONAL))
    if inventory(PERSONAL)!=first:raise RuntimeError("Checkpoint set changed during acquisition")
    store=ram_admission_store(BASE)
    components={}
    for kind in ("math","economics"):
        blob,record=_load(store,kind)
        row=store.lookup_id(identifier(kind))
        src=record["source_id"]
        components[kind]=dict(execution=record,program_hex=blob.hex(),contract=row["contract"],
                provenance=row["provenance"],qualification=claim_status(store,"goods_app_component",identifier(kind),src))
    dump(HERE/"personal-before.json",dict(captured_utc=datetime.now(timezone.utc).isoformat(),path=str(PERSONAL),
            checkpoint_count=len(first),checkpoint_bytes=sum(v["bytes"] for v in first.values()),checkpoints=first,
            tested_copy=str(BASE),local_capabilities=components,copy_memory=store.measure()))
    print("Personal",len(first),"verified copy",components["math"]["execution"])
if __name__=="__main__":main()
