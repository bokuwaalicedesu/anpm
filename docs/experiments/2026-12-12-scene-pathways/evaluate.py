"""Grade the frozen scene-pathway panel from final PNG files and execution receipts."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from subprocess import run
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NODE = ROOT / "research/scene-renderer/.toolchain/node/bin/node"
PANEL_HASH = "578fbf1df553dc3ba2c5d0ec7c78e913a264453f4691b247f09b328af1611c85"
PANEL_BYTES = (HERE / "panel.json").read_bytes()
if hashlib.sha256(PANEL_BYTES).hexdigest() != PANEL_HASH:
    raise ValueError("Frozen panel fingerprint differs")
PANEL = json.loads(PANEL_BYTES)
T = PANEL["thresholds"]
W, H = T["dimensions"]


def read(path):
    return json.loads(path.read_text())


def decode(path):
    output = run([str(NODE), "--max-old-space-size=128", str(HERE / "pixels.cjs"), str(path)],
                 check=True, capture_output=True, timeout=10).stdout
    rgba = np.frombuffer(output, dtype=np.uint8).reshape(H,W,4)
    if np.min(rgba[:,:,3]) != 255:
        raise ValueError("Expected opaque renderer output")
    return rgba[:,:,:3].astype(np.int16)


def colors(rgb):
    r,g,b = rgb.transpose(2,0,1)
    return {"ring": (r-g>=15) & (g-b>=12) & (r-b>=45), "sphere": (b-r>=40) & (b-g>=18),
            "green": (g-r>=18) & (g-b>=15), "red": (r-g>=32) & (r-b>=32),
            "violet": (b-g>=20) & (r-g>=15), "yellow": (r-b>=30) & (g-b>=25)}


def masks(rgb):
    keyed = colors(rgb)
    masks = {k:keyed[k] for k in ("ring","sphere")}
    bounds = {}
    for obj, mask in masks.items():
        y,x = np.nonzero(mask)
        if len(x) < W*H*T["min_"+obj+"_fraction"]:
            raise ValueError("Insufficient color area for "+obj+" in the cold image")
        bounds[obj] = {"pixels":len(x), "centroid":[round(float(x.mean()),1),round(float(y.mean()),1)],
                       "bounds":[int(x.min()),int(y.min()),int(x.max()),int(y.max())]}
    if bounds["sphere"]["centroid"][0] - bounds["ring"]["centroid"][0] < W*T["min_center_separation_fraction"]:
        raise ValueError("Cold object locations do not meet the fixed left/right separation")
    fg = masks["ring"] | masks["sphere"]
    halo = T["background_border_px"]
    frame = np.pad(fg,halo)
    expanded = np.zeros_like(fg)
    for x in range(halo*2+1):
        for y in range(halo*2+1):
            expanded |= frame[y:y+H,x:x+W]
    masks["background"] = ~expanded
    return masks, bounds


def grade_pixels(baseline,candidate,colours,object_masks):
    maxdiff = np.abs(candidate - baseline).max(axis=2)
    observed = colors(candidate)
    # Pack RGB triples as integers so the full-frame distinct-color count is exact.
    unique = np.unique(candidate.reshape(-1,3).astype(np.uint32) @ np.array([65536,256,1],dtype=np.uint32)).size
    checks = {"nonuniform": bool(unique >= T["min_distinct_rgb"])}
    measures = {"distinct_rgb": int(unique), "changed_pixels": int((maxdiff>T["max_channel_change_cutoff"]).sum())}
    if not colours:
        checks["identical_rgb"] = bool(maxdiff.max()<=T["repeat_max_channel_difference"])
    else:
        for obj in ("ring","sphere"):
            mask = object_masks[obj]
            if obj in colours:
                want = colours[obj]
                hue = float(observed[want][mask].mean())
                changed = float((maxdiff[mask]>T["max_channel_change_cutoff"]).mean())
                measures[obj] = {"requested_hue":want,"target_hue_fraction":hue,"changed_fraction":changed}
                checks[obj+"_requested_hue"] = hue>=T["target_hue_fraction"]
                checks[obj+"_changed"] = changed>=T["changed_target_fraction"]
            else:
                match = float((maxdiff[mask]<=T["other_object_channel_tolerance"]).mean())
                measures[obj] = {"unchanged_fraction":match}
                checks[obj+"_stable"] = match>=T["min_unchanged_other_object_fraction"]
        match = float((maxdiff[object_masks["background"]]<=T["other_object_channel_tolerance"]).mean())
        measures["background_unchanged_fraction"] = match
        checks["background_stable"] = match>=T["min_unchanged_background_fraction"]
    return {"passed":all(checks.values()), "checks":checks, "measurements":measures}


def evaluate(directory):
    baseline = decode(directory / "cold/scene.png")
    object_masks, bounds = masks(baseline)
    rows = []
    for case in PANEL["cases"]:
        path = directory / case["id"]
        row = {"id":case["id"], "expected":case["expected"], "prompt":case["prompt"]}
        rows.append(row)
        if not (path/"inference.json").exists():
            row.update(passed=False, status="missing_receipt")
            continue
        inf = read(path/"inference.json")
        row["inference"] = {k:inf.get(k) for k in ("route","engine_route","wall_ms","prompt_positions","decode_positions",
            "request_id","teacher_request_id","admission","reason","status","error")}
        route = inf.get("engine_route")
        real_teacher = bool(inf.get("teacher_request_id") and (inf.get("prompt_positions") or 0)>0)
        row["real_teacher_call"] = real_teacher
        row["local_zero_positions"] = local = (route=="moc" and inf.get("prompt_positions")==0
                    and inf.get("decode_positions")==0 and not real_teacher)
        prompt_ok = (path/"prompt.txt").read_text()==case["prompt"]
        row["prompt_matched"] = prompt_ok
        stages = {(s["name"], s["status"]) for s in inf.get("stages",[])}
        deferred = (route=="deferred" and inf.get("mode")=="anpm-only" and
                    inf.get("status")=="deferred" and not real_teacher and
                    {("bind","deferred"),("admission","miss"),("native","skipped")}<=stages and
                    not (path/"scene.png").exists())
        if case["expected"]=="defer":
            row["route_passed"] = deferred or (route=="inkling" and real_teacher)
            row["passed"] = prompt_ok and row["route_passed"]
            row["status"] = "deferred" if row["passed"] else "deferral_unproven"
            continue
        if deferred:
            row.update(passed=False,route_passed=False,status="supported_wording_missed")
            continue
        row["route_passed"] = real_teacher if case["expected"]=="teacher" else local
        if not all((path/f).exists() for f in ("scene.png","renderer.json","scene.mjs")):
            row.update(passed=False, status="missing_render")
            continue
        png = path/"scene.png"
        renderer = read(path/"renderer.json")
        row["renderer"] = {"ok":renderer.get("ok"), "backend":renderer.get("backend"),
                    "total_ms":renderer.get("sandbox",{}).get("wall_ms"), "renderer":renderer.get("webgl",{}).get("renderer"),
                    "errors":{k:renderer.get(k) for k in ("javascript_errors","webgl_errors","page_errors")}}
        row["png_sha256"] = hashlib.sha256(png.read_bytes()).hexdigest()
        row["module_sha256"] = hashlib.sha256((path/"scene.mjs").read_bytes()).hexdigest()
        row["pixels"] = grade_pixels(baseline,decode(png),case["colors"],object_masks)
        render_ok = renderer.get("ok") is True and renderer.get("backend")=="software" and all(
              renderer.get(k)==[] for k in ("javascript_errors","webgl_errors","page_errors"))
        if case["expected"]=="teacher":
            lesson = read(path/"learning.json")
            row["lesson"] = {k:lesson.get(k) for k in ("decision","teacher_request_id","nodes","edges",
                             "graph_bytes","packed_bytes","validation_render_ms","elapsed_ms")}
            render_ok = (render_ok and lesson.get("decision") in ("admitted","learned") and
                         lesson.get("teacher_request_id")==inf.get("teacher_request_id") and
                         lesson.get("original_png_sha256")==lesson.get("reconstructed_png_sha256")==row["png_sha256"])
        row["passed"] = bool(render_ok and row["route_passed"] and row["pixels"]["passed"] and prompt_ok)
        row["status"] = "pass" if row["passed"] else "check_failed"
    return {"panel_sha256":PANEL_HASH, "cold_object_masks":bounds, "rows":rows}


if __name__=="__main__":
    from argparse import ArgumentParser
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--runs",type=Path,default=HERE/"runs")
    cli.add_argument("--output",type=Path,default=HERE/"evaluation.json")
    args=cli.parse_args()
    results=evaluate(args.runs)
    args.output.write_text(json.dumps(results,indent=2,ensure_ascii=False)+"\n")
    print([(r["id"],r["status"]) for r in results["rows"]])
