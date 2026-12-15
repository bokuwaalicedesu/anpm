"""Record exact caption and value transcription independently of the numerical graph."""
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
import subprocess
from moc_client import ask_moc
from moc_grounded_vision import read_ocr
from moc_oven_composition import bind, compose
from moc_admission import ram_admission_store

ROOT=Path(__file__).resolve().parents[1]
PANEL=ROOT/"benchmarks/context-roots"
STUDY=ROOT/"docs/experiments/2026-12-07-context-composition/oven"


def norm(text):
    return "".join(text.split()).casefold()


def main():
    spec=PANEL/"oven-perception-audit-v1.json"
    subprocess.run(["sha256sum","-c",str(spec.with_suffix(".sha256"))],cwd=ROOT,check=True)
    report={"method":json.loads(spec.read_text())["purpose"],"manifest_sha256":sha256(spec.read_bytes()).hexdigest(),"images":[]}
    for rel,caption,expected in json.loads(spec.read_text())["readings"]:
        file=PANEL/rel
        t=perf_counter()
        lines=read_ocr(file)
        ms=(perf_counter()-t)*1000
        seen={norm(l.text) for l in lines}
        report["images"].append({"file":rel,"sha256":sha256(file.read_bytes()).hexdigest(),"caption":caption,
                     "expected_strings":expected,"ocr_ms":ms,"lines":[vars(l) for l in lines],
                     "caption_transcribed":norm(caption) in seen if caption else None,
                     "caption_supported_by_adapter":caption=="SET TEMPERATURE",
                     "all_numbers_and_units_transcribed":all(norm(s) in seen for s in expected)})
    rows=json.loads((STUDY/"evaluation.json").read_text())["cases"]
    store=ram_admission_store(STUDY/"checkpoints")
    # Re-read the actual PNGs with the final UI instrumentation. This CPU-only check cannot
    # supply a replacement full-response timing for a case that would require Inkling.
    current=[]
    for case in rows:
        target=bind(case["prompt"])
        image=ROOT/case["image"] if case["image"] else None
        res=compose(store,image,target) if target else None
        serves=bool(res and res["answer"])
        recorded=case["route_kind"]=="anpm_evidence"
        if recorded!=serves or (serves and res["answer"]!=case["answer"]):
            raise ValueError("Result changed: "+case["id"])
        if serves:
            run=ask_moc(case["prompt"],grounded=True,image=image,save=False,
                        instant="2026-12-07T00:00:00+00:00",admissions_path=store)
            if run["answer"]!=case["answer"] or run["route_kind"]!="anpm_evidence":
                raise ValueError("Desktop execution differed for "+case["id"])
            (STUDY/"runs"/(case["id"]+"-desktop-final-telemetry.json")).write_text(
                json.dumps(run,ensure_ascii=False,indent=2)+"\n")
        current.append({"id":case["id"],"serves":serves,"answer":res["answer"] if res else None,
                        "reason":res["reason"] if res else "Unrecognized oven request",
                        "context_trace":res["trace"] if res else {}})
    report["final_instrumentation_check"]=current
    (STUDY/"perception-audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    main()
