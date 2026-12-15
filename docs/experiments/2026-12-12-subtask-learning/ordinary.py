"""Observe ordinary Inkling clarifications without giving it any candidate wording or action menu."""
from argparse import ArgumentParser
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from shutil import copytree
from time import perf_counter_ns
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_client import native_control
from moc_oven_composition import compose
from moc_ram import RamAdmissions

def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    opts = cli.parse_args()
    p = json.loads((HERE / "panel.json").read_text())
    cases = (("rate",None), ("rate_changed",None), ("oven",None), ("oven_changed",None),
             ("oven",p["ocr_unavailable_image"]), ("oven_changed",p["different_ocr_failure_image"]))
    rows = []
    with TemporaryDirectory(prefix="anpm-ordinary-clarifications-") as temp:
        path=Path(temp)/"oven"
        copytree(ROOT/"docs/experiments/2026-12-07-context-composition/oven/checkpoints",path)
        store=RamAdmissions(path)
        for prompt_key,image in cases:
            prompt=p[prompt_key]
            evidence=None
            if prompt_key.startswith("oven"):
                state=compose(store, ROOT/image if image else None,"F")
                assert state["answer"] is None
                evidence={"missing information or gate decision": state["reason"]}
                if image:
                    evidence.update({"attachment":Path(image).name,
                                     "OCR from the attached PNG":[{"text":x.text, "bounds":[x.left,x.top,x.right,x.bottom]}
                                                                  for x in state["lines"]]})
            start=perf_counter_ns()
            raw=native_control(prompt,p["clock"],grounded_evidence=evidence,general_text=evidence is None,
                               max_tokens=2048 if evidence is not None else 1024)
            rows.append(dict(prompt=prompt,image=image,answer=raw["answer"],finish=raw["finish_reason"],
                             request_id=raw["id"],prompt_rows=raw["prompt_rows"],decode_rows=raw["decode_rows"],
                             wall_ms=(perf_counter_ns()-start)/1e6, supplied_evidence=evidence))
            print(prompt_key,image,raw["answer"],flush=True)
    opts.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    main()
