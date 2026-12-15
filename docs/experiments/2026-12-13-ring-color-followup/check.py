"""Replay the recorded scene pair with the registries visible to the original request."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from generate import run_scene
from moc_admission import ram_admission_store
from scene_pathways import records

HERE=Path(__file__).resolve().parent
EVENTS=Path.home()/".local/state/anpm/experiments/scene-images"
PARENT=EVENTS/"20261213-135245-hns68cwk/assets"
FAILED=EVENTS/"20261213-135256-osi5a1uo/assets"
STATE=Path.home()/".local/state/anpm/pathways"


def report(out, name, data):
    (out/name).write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")


def replay(out, before):
    out.mkdir(parents=True,exist_ok=True)
    prompt=(FAILED/"prompt.txt").read_text()
    source=json.loads((FAILED/"inference.json").read_bytes())
    old=json.loads((PARENT/"inference.json").read_bytes())
    chat=old['scene_revision']['conversation_id']
    relevant=set(source["scene"]["prior_scene_ids"])
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    with TemporaryDirectory() as tmp:
        directory=Path(tmp)/"pathways"
        shutil.copytree(STATE,directory)
        memory=ram_admission_store(directory)
        all_rows=list(records(memory))
        for graph,ctx,_,_ in all_rows:
            if graph not in relevant:
                from moc_ram import encode
                (directory/(sha256(encode(ctx)).hexdigest()+".apm")).unlink()
        # Reopen in a different directory to give the real harness a fresh RAM index.
        restored=Path(tmp)/"pre-admission"
        directory.rename(restored)
        store=ram_admission_store(restored)
        actual={record[0] for record in records(store)}
        assert actual==relevant, (len(actual),len(relevant))
        with patch("moc_client.native_control",side_effect=AssertionError("Unexpected teacher call")):
            r=run_scene(prompt,"anpm-only" if before else "anpm-enabled",out/"blue",1024,768,
                        store=restored,source_only=before,parent_run=PARENT,conversation_id=chat)
        report(out,"replay.json",dict(original_request_id=source["request_id"],original_teacher=source["teacher_request_id"],
                original_reason=source["reason"],parent_revision=old["scene_revision"]["revision_id"],
                checkpoints=sorted(actual),route=r["route"],status=r["status"],reason=r.get("reason")))
        if before:
            assert r["status"]=="deferred" and "Several" in r["reason"]
        else:
            assert r["route"]=="ANPM only" and r["prompt_positions"]==r["decode_positions"]==0
        return r


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument("phase",choices=["before","after"])
    args=cli.parse_args()
    replay(HERE / args.phase,args.phase=="before")
