"""Exercise the public ANPM-only route against exactly one original scene checkpoint."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
PREVIOUS=HERE.parents[1]/"2026-12-12-scene-pathways"
RENDER=ROOT/"research/scene-renderer"
sys.path.insert(0,str(RENDER))
from generate import generate, render_file
FINGERPRINT="004a0229e4b869bc113df155b98193bbacde83e85a348413923046d831370950"


def digest(p): return sha256(p.read_bytes()).hexdigest()


def read(p): return json.loads(p.read_bytes())


def write(p,x): p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n")


def exercise(arm):
    panel=read(HERE/"panel.json")
    assert digest(HERE/"panel.json")==FINGERPRINT
    hashes=read(HERE/"pre-router-hashes.json")
    current={name:digest(ROOT/name) for name in hashes}
    if arm=="before" and hashes!=current:
        raise ValueError("Baseline implementation changed before this evaluation")
    source=PREVIOUS/"measurements/store"
    packed=list((source/"scene-pathways-v1").glob("*.bin"))
    assert len(packed)==1 and packed[0].stem==panel["prior_graph"]
    runs=HERE/arm
    runs.mkdir(exist_ok=False)
    source_bank={f.name:digest(f) for f in [*source.glob("*.apm"),*packed]}
    rows=[]
    with TemporaryDirectory(prefix="anpm-studio-holdout-") as tmp:
        working=copytree(source,Path(tmp)/"store")
        with patch("moc_client.native_control",side_effect=AssertionError("Teacher access in ANPM-only arm")) as teacher:
            for c in panel["cases"]:
                out=runs/c["id"]
                infer=generate(c["prompt"],"anpm-only",out,1024,768,store=working,max_tokens=1728)
                graph=(infer.get("scene") or {}).get("graph_id")
                zero=(infer.get("prompt_positions")==infer.get("decode_positions")==0 and not infer.get("teacher_request_id"))
                actual="local" if infer.get("engine_route")=="moc" else "defer" if infer.get("engine_route")=="deferred" else "unexpected"
                rows.append({"case":c["id"],"expected":c["expected"],"actual":actual,"graph_id":graph,
                             "source_sha256":infer.get("module_sha256"),"zero_teacher_positions":zero,
                             "route_ok":actual==c["expected"] and zero and (actual!="local" or graph==panel["prior_graph"]),
                             "inference_ms":infer["wall_ms"]})
                assert zero
            teacher.assert_not_called()
        final_bank={f.name:digest(f) for f in [*working.glob("*.apm"),*(working/"scene-pathways-v1").glob("*.bin")]}
        assert source_bank==final_bank
    write(runs/"results.json",{"panel_sha256":FINGERPRINT,"source_bank":source_bank,"code":current,"rows":rows})
    print(arm,dict(Counter((r["expected"],r["actual"]) for r in rows)))


def pixels(arm):
    data=read(HERE/arm/"results.json")
    sys.path.insert(0,str(PREVIOUS))
    from evaluate import decode, masks, grade_pixels
    base=decode(PREVIOUS/"runs/cold/scene.png")
    srcm,_=masks(base)
    panel=read(HERE/"panel.json")
    for row,case in zip(data["rows"],panel["cases"]):
        assert row["case"]==case["id"]
        if row["actual"]!="local":
            continue
        out=HERE/arm/case["id"]
        if not (out/"renderer.json").exists():
            render_file(out/"scene.mjs",out,1024,768,"software")
        renderer=read(out/"renderer.json")
        row["render_ms"]=renderer["sandbox"]["wall_ms"]
        row["png_sha256"]=digest(out/"scene.png")
        row["renderer_ok"]=(renderer.get("ok") is True and renderer.get("backend")=="software" and all(
            renderer.get(k)==[] for k in ("webgl_errors","javascript_errors","page_errors")))
        if case["expected"]=="local":
            row["pixels"]=grade_pixels(base,decode(out/"scene.png"),case["colors"],srcm)
    for row in data["rows"]:
        row["passed"]=row["route_ok"] and (row["expected"]=="defer" or (
            row.get("renderer_ok") and row.get("pixels",{}).get("passed")))
    write(HERE/arm/"verified.json",data)
    print(arm,"final",sum(r["passed"] for r in data["rows"]),"/",len(data["rows"]))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("arm",choices=["before","after"])
    parser.add_argument("--render",action="store_true")
    a=parser.parse_args()
    (pixels if a.render else exercise)(a.arm)
