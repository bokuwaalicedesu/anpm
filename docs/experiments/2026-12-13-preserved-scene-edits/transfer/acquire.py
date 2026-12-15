"""Acquire the external scene independently from the edit language lesson."""
from hashlib import sha256
from pathlib import Path
import json
import os
import shutil

from generate import run_scene
from moc_admission import ram_admission_store
from moc_router_cycle import _check_ram,active_model

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]/"2026-12-13-ring-color-followup/teaching/prospective-rerun/pathways"
STORE=HERE/"sphere-only-store"
PANEL=HERE/"frozen.json"
DIGEST="1be9be631ffdd1137056c432ee2e68affba487f39fa2f7197dfcb2b8e77b0c61"
CHAT="held-out-product-photo"
def frozen():
    assert sha256(PANEL.read_bytes()).hexdigest()==DIGEST
    return json.loads(PANEL.read_bytes())


def main():
    os.environ.update(ANPM_AUTO_SLEEP="off", ANPM_ROUTER_TEACHING="manual")
    panel=frozen()
    shutil.copytree(BASE,STORE)
    rules=active_model(ram_admission_store(STORE))["rules"]
    assert len(rules)==1 and rules[0]["noun"]=="sphere"
    _check_ram(10)
    r=run_scene(panel["source_prompt"],"anpm-enabled",HERE/"acquired",1024,768,
                store=STORE,conversation_id=CHAT)
    learn=json.loads((HERE/"acquired/learning.json").read_bytes())
    print(r.get('route'),learn.get("decision"),learn.get("reason"),flush=True)
    # A newly generated, teacher-qualified source cannot be either of the sphere rule's training sources.
    rev=r["scene_revision"]; assert rev["graph_id"] not in rules[0]["sources"]
    info=dict(route=r["route"],teacher_request_id=r["teacher_request_id"],
              prompt_positions=r["prompt_positions"],decode_positions=r["decode_positions"],
              original_png_sha256=learn["original_png_sha256"],reconstructed_png_sha256=learn["reconstructed_png_sha256"],
              graph_id=rev["graph_id"],revision=rev["revision_id"],source=rev["source_id"],sphere_rule=rules[0])
    (HERE/"acquired.json").write_text(json.dumps(info,indent=2)+"\n")
    assert r["engine_route"]=="inkling" and learn["decision"]=="admitted"
if __name__=="__main__": main()
