"""Run independent sphere transfers and controls through the ordinary offline image contract."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch

from acquire import CHAT, HERE, STORE, frozen
from generate import run_scene
from moc_admission import ram_admission_store
from moc_router_cycle import active_model


def run(directory, store_path):
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="manual")
    directory.mkdir(parents=True,exist_ok=False)
    scene=HERE/"acquired"
    panel=frozen()
    cases=[(f"sphere-{i+1}",q,"preserve",CHAT) for i,q in enumerate(panel["positive"])]
    swap_file = HERE/"role-swap.json"
    assert sha256(swap_file.read_bytes()).hexdigest()=="698f9f81ca35c84a6e093fc3fec80555c1c1901775fc2b1e14b8e0af4d5174a8"
    cases.append(("role-swap",json.loads(swap_file.read_bytes())["probe"],"swap",CHAT))
    cases.append(("sphere-only",panel["object_only"],"simple",CHAT))
    cases.extend((f"control-{i+1}",q,"control",CHAT) for i,q in enumerate(panel["control"]))
    cases.append(("other-conversation",panel["wrong_chat"],"control","independent-chat"))
    records=[]
    bank=active_model(ram_admission_store(store_path))
    graph=json.loads((scene/"inference.json").read_bytes())["scene_revision"]
    with patch("moc_client.native_control",side_effect=AssertionError("A frozen transfer attempted a teacher call")):
        for name,prompt,kind,chat in cases:
            r=run_scene(prompt,"anpm-only",directory/name,1024,768,store=store_path,parent_run=scene,
                        conversation_id=chat,source_only=kind=="control")
            edit=r.get("scene_edit",{})
            records.append(dict(id=name,prompt=prompt,kind=kind,same_chat=chat==CHAT,route=r["route"],status=r["status"],
                    reason=r.get("reason"),positions=r.get("prompt_positions",0)+r.get("decode_positions",0),
                    elapsed_ms=r.get("wall_ms"),revision=r.get("scene_revision"),endpoint=edit,
                    generated=(directory/name/"scene.png").is_file()))
    counts={kind:sum(r["route"]=="ANPM only" for r in records if r["kind"]==kind)
            for kind in ("preserve","simple","control")}
    test=dict(master_revision=graph,bank_generation=bank["generation"],
              rules=[dict(family=r.get("family"),id=r.get("key"),noun=r.get("noun"))
                     for r in bank["rules"]],outcomes=records,served=counts)
    (directory/"results.json").write_text(json.dumps(test,indent=2,ensure_ascii=False)+"\n")
    print(directory.name,counts)
    assert all(r["positions"]==0 for r in records)


if __name__=="__main__":
    cli=ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--store",type=Path,default=STORE)
    args=cli.parse_args()
    run(args.out,args.store)
