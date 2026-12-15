"""Audit the actual viewer receipts, then recover validated learning and render fresh PNGs."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "research/scene-renderer"), str(ROOT / "scripts")]
from generate import run_scene
from moc_admission import ram_admission_store
from scene_binding import learn
from scene_pathways import lookup, records
from scene_program import compile_scene, material_meshes

RECEIPTS = ("20261212-233459-ed680c93", "20261212-233526-e528gzb_", "20261212-233554-zk709hul")
FILES = Path.home() / ".local/state/anpm/experiments/scene-images"
JOURNAL = Path.home() / ".local/state/anpm/native-events.jsonl"
spec = importlib.util.spec_from_file_location("recover", HERE.parent/"2026-12-12-scene-pathways/recover-scenes.py")
recover = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recover)


def audit(store):
    result = []
    for receipt in RECEIPTS:
        assets = FILES / receipt / "assets"
        prompt = (assets/"prompt.txt").read_text()
        teacher = json.loads((assets/"inference.json").read_text())
        program = compile_scene((assets/"scene.mjs").read_text())
        meshes = material_meshes(program)
        _, reason = lookup(store, prompt, teacher["width"], teacher["height"])
        result.append(dict(folder=receipt, prompt=prompt, teacher_id=teacher["teacher_request_id"],
                           receipt_sha=teacher["request_sha256"], program_sha=teacher["module_sha256"],
                           png_sha=sha256((assets/"scene.png").read_bytes()).hexdigest(),
                           recorded_decision=json.loads((assets/"learning.json").read_text())["decision"],
                           wall_ms=teacher["wall_ms"], prompt_positions=teacher["prompt_positions"],
                           decode_positions=teacher["decode_positions"],
                           renderer_ms=json.loads((assets/"renderer.json").read_text())["sandbox"]["wall_ms"],
                           mesh_colors=[hex(m["color"]) for m in meshes if isinstance(m.get("color"),int)],
                           editable=learn(prompt, meshes) is not None, lookup_reason=reason))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("baseline","recover","repeat"))
    cli.add_argument("--store", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    store = ram_admission_store(args.store)
    if args.action == "baseline":
        evidence = audit(store)
        assert all(not row["editable"] and row["lookup_reason"] for row in evidence)
        assert all(evidence[0][k] == evidence[1][k] for k in ("prompt","program_sha","png_sha"))
        (out/"before.json").write_text(json.dumps(evidence, indent=2)+"\n")
        print(len(evidence), "reproduced", [r["mesh_colors"] for r in evidence])
        return
    result = {"initial_graphs":sum(1 for _ in records(store)), "cases":[]}
    for name, receipt in (("red", RECEIPTS[2]), ("yellow", RECEIPTS[0])):
        assets = FILES / receipt / "assets"
        target = out / name
        if args.action == "recover":
            recover.observe(assets, target, store, JOURNAL)
            result["cases"].append(json.loads((target/"learning.json").read_text()))
        else:
            prompt = (assets/"prompt.txt").read_text()
            source = json.loads((assets/"inference.json").read_text())
            outcome = run_scene(prompt, "anpm-enabled", target, source["width"], source["height"], store=args.store)
            same_png = (target/"scene.png").read_bytes() == (assets/"scene.png").read_bytes()
            assert outcome["engine_route"] == "moc" and outcome["teacher_request_id"] is None
            assert outcome["decode_positions"] == outcome["prompt_positions"] == 0 and same_png
            result["cases"].append(dict(name=name, graph=outcome["scene"]["graph_id"], identical_png=same_png,
                                        generation_ms=outcome["wall_ms"], teacher_positions=0,
                                        renderer_ms=json.loads((target/"renderer.json").read_text())["sandbox"]["wall_ms"]))
    result["final_graphs"] = sum(1 for _ in records(store))
    (out/"summary.json").write_text(json.dumps(result, indent=2)+"\n")
    print(args.action, result["initial_graphs"], result["final_graphs"])

if __name__ == "__main__":
    main()
