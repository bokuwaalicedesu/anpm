"""Submit an authentic saved fallback with its available conversation parent to the default router worker."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import shutil
import time
from unittest.mock import patch
from generate import offer_router_feedback, run_scene
from moc_admission import ram_admission_store
from moc_router_cycle import _check_ram, _journal, _read, _save
from scene_revision import seal

HERE = Path(__file__).resolve().parent
panel = HERE/"panel.json"
assert sha256(panel.read_bytes()).hexdigest() == (HERE/"panel.sha256").read_text().split()[0]
spec = _read(panel)
state = Path.home()/".local/state/anpm"
events = state/"experiments/scene-images"
parent = events/spec["historical_parent"]/"assets"
child = events/spec["historical_fallback"]/"assets"
independent = events/spec["independent_scene"]/"assets"
source = _read(child/"inference.json")
primary = _read(parent/"inference.json")
chat = primary["scene_revision"]["conversation_id"]
args = ArgumentParser()
args.add_argument("phase",choices=["ask","wait","before","after"])
args.add_argument("out",type=Path)
args.add_argument("--store",type=Path)
o = args.parse_args()
o.out.mkdir(exist_ok=True,parents=True)
store = ram_admission_store(o.store)
if o.phase == "ask":
    actual = _read(_journal(ram_admission_store())/"done"/(source["router_feedback"]["id"]+".json"))
    assert actual["decision"] == "withheld" and not actual["rules"]
    _save(o.out/"historical-worker.json",actual)
    _check_ram(10)
    # Check actual conversation ordering. The archived UI did not yet stamp an explicit parent on the child.
    revisions=[]
    for f in events.glob("*/assets/inference.json"):
        row=_read(f).get("scene_revision") or {}
        if row.get("conversation_id")==chat:
            revisions.append((f.parent.parent.name, row.get("revision_id")))
    revisions.sort()
    position=next(i for i,r in enumerate(revisions) if r[0]==spec["historical_fallback"])
    assert revisions[position-1][0] == spec["historical_parent"]
    _save(o.out/"conversation-order.json",revisions)
    offer_router_feedback((child/"prompt.txt").read_text(),store,o.out,dict(source),_read(child/"learning.json"),
                          parent_run=parent,conversation_id=chat)
    print(_read(o.out/"inference.json")["router_feedback"],flush=True)
elif o.phase=="wait":
    work = _read(o.out/"inference.json")["router_feedback"]["id"]
    done = _journal(store)/"done"/(work+".json")
    deadline = time.monotonic()+300
    while not done.is_file() and time.monotonic()<deadline:
        _check_ram(10)
        time.sleep(.8)
    assert done.is_file(), work
    r=_read(done)
    _save(o.out/"worker.json",r)
    print(r["decision"],r["reason"],r.get("votes"),flush=True)
else:
    used = o.out/"transfer-source"
    if not used.exists():
        used.mkdir()
        # The independent source predates conversational revision receipts. Seal a copy using
        # the same public helper as a newly selected asset, after checking the original qualification.
        transfer_receipt=_read(independent/"inference.json")
        saved=_read(independent/"learning.json")
        assert saved["decision"]=="admitted" and saved["teacher_request_id"]==transfer_receipt["teacher_request_id"]
        assert saved["original_png_sha256"] == saved["reconstructed_png_sha256"] == sha256((independent/"scene.png").read_bytes()).hexdigest()
        assert transfer_receipt["module_sha256"]==sha256((independent/"scene.mjs").read_bytes()).hexdigest()
        for name in ("scene.png","scene.mjs","prompt.txt"):
            shutil.copy2(independent/name,used/name)
        seal(store,used,transfer_receipt,"frozen-third-scene",saved)
        _save(used/"inference.json",transfer_receipt)
    rows=[]
    for name,prompt,src,room in [
            ("historical-parent",spec["unseen_edit"],parent,chat),
            ("changed-scene",spec["changed_color"],used,"frozen-third-scene"),
            *[(f"control-{i}",q,used,"frozen-third-scene") for i,q in enumerate(spec["negative"])],
            ("wrong-conversation",spec["unseen_edit"],used,"some-other-chat")]:
        target=o.out/o.phase/name
        target.parent.mkdir(parents=True,exist_ok=True)
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected model call")):
            r=run_scene(prompt,"anpm-enabled",target,1024,768,store=store.path,parent_run=src,conversation_id=room)
        rows.append({**{k:r.get(k) for k in ("status","route","reason","wall_ms","prompt_positions","decode_positions","scene_edit")},
                     "case":name,"prompt":prompt,"render_ms":(_read(target/"renderer.json")["sandbox"]["wall_ms"]
                                               if (target/"renderer.json").exists() else 0)})
    _save(o.out/(o.phase+".json"),rows)
    print([(r["case"],r["route"]) for r in rows],flush=True)
