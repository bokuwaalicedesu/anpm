"""Blindly run the frozen oven panel through the desktop request path and its Inkling-only control."""
import argparse
import importlib
import json
from pathlib import Path
import subprocess
from time import perf_counter

from moc_admission import ram_admission_store
from moc_client import ask_moc, native_control
from moc_grounded import number
from moc_oven_composition import TYPE
from moc_ram_guard import require_headroom

STUDY = importlib.import_module("teach-oven-temperature")
ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT/"benchmarks/context-roots"


def run_control(prompt,image):
    start=perf_counter()
    evidence=STUDY.observations(image) if image else {}
    ocr_ms=(perf_counter()-start)*1000
    run=native_control(prompt,"2026-12-07T00:00:00+00:00",grounded_evidence=evidence,max_tokens=2048)
    return {**run,"elapsed_ms":(perf_counter()-start)*1000,"ocr_ms":ocr_ms}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    out=args.out
    subprocess.run(["sha256sum","-c",str(PANEL/"oven-seal.sha256")],cwd=ROOT,check=True)
    store=ram_admission_store(args.store)
    summary={"schema":"anpm.oven-cross-root.v1","protocol":"One paired observation per case. Alternate arm order. Both arms include local Tesseract when pixels are present. ANPM uses normal desktop ask_moc and persisted roots and links. The native text-only Inkling control receives OCR observations. Grade fallback controls for the routing decision only.","cases":[]}
    raw=out/"runs"
    raw.mkdir(exist_ok=True)
    cases=json.loads((PANEL/"oven-holdout-v1.json").read_text())["cases"]
    for idx,case in enumerate(cases):
        require_headroom()
        image=PANEL/"oven-images"/(case["image"]+".png") if case["image"] else None
        def request():
            return ask_moc(case["prompt"],grounded=True,image=image,save=False,
                           instant="2026-12-07T00:00:00+00:00",admissions_path=store)
        control_file=raw/(case["id"]+"-inkling.json")
        run_file=raw/(case["id"]+"-desktop.json")
        def read_or_run(path, run):
            if path.exists():
                return json.loads(path.read_text())
            result=run()
            STUDY.save(path,result)
            return result
        control=lambda: read_or_run(control_file,lambda:run_control(case["prompt"],image))
        hybrid=lambda: read_or_run(run_file,request)
        if idx % 2:
            result=hybrid(); baseline=control()
        else:
            baseline=control(); result=hybrid()
        trace=result.get("context_trace",{})
        actual=trace.get("result")
        served=result["route_kind"]=="anpm_evidence"
        passed=(result["route_kind"]=="fallback" and result["prompt_rows"]>0 if case["expected"]=="defer"
                else served and actual==case["expected"] and result["prompt_rows"]==result["decode_rows"]==0)
        score=None if case["expected"]=="defer" else number(baseline["answer"],case["expected"],
                                r"(?:°\s*)?(?:"+case["target"]+r"\b|"+TYPE[case["target"]]+")")
        fields=["answer","elapsed_ms","prompt_rows","decode_rows"]
        row={**case,"image":str(image.relative_to(ROOT)) if image else None,
             **{k:result.get(k) for k in fields+["reason","route_kind","execution_route"]},
             "context_trace":trace,"passed":bool(passed),
             "control":{**{k:baseline[k] for k in fields+["ocr_ms"]},"visible_target_correct":score}}
        summary["cases"].append(row)
        STUDY.save(out/"evaluation.json",summary)
        print(case["id"],result["route_kind"],passed,flush=True)


if __name__=="__main__":
    main()
