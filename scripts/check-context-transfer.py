"""Run the second evaluator's unchanged prompts and pixels through the sealed candidates."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from moc_admission import ram_admission_store
from moc_curriculum import write_durable
from moc_ram import RamAdmissions
from moc_retail_subcall import parent_for, reviewed_trial


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"benchmarks/context-roots"
STUDY = ROOT/"docs/experiments/2026-12-07-context-composition"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", choices=("oven","retail"))
    domain = parser.parse_args().domain
    path = DATA/"transfer-v1.json"
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != "bd398cd6a8210e993f8f46ba29e8f4851a305288f5451501317afe71597d8991":
        raise ValueError("Transfer panel changed")
    dest = STUDY/domain/"transfer.json"
    if dest.exists():
        raise ValueError("First transfer result already recorded")
    rows = []
    if domain == "retail":
        from moc_retail_context import RetailContextModel
        checkpoint = STUDY/domain/"retail.bin"
        parent = parent_for(checkpoint)
        model = RetailContextModel.load(checkpoint)
        store = RamAdmissions(STUDY/domain/"graph-store")
    else:
        import moc_oven_composition as oven
        store = ram_admission_store()
    for case in json.loads(path.read_bytes())[domain]:
        start = perf_counter_ns()
        if domain == "retail":
            result = reviewed_trial(case["prompt"],model,store,parent)
            answer = result["answer"]
            value = Fraction(answer.split()[0]) if answer else None
        else:
            image = DATA/case["file"]
            if sha256(image.read_bytes()).hexdigest() != case["sha256"]:
                raise ValueError("Image differs from sealed pixels")
            target = oven.bind(case["prompt"])
            result = oven.compose(store, image, target) if target else {"reason":"Unsupported task", "answer":None, "trace":{}}
            result.pop("lines",None)
            value = Fraction(result["trace"]["result"]) if result["answer"] else None
        expected = case["expected"]
        correct = (value is None and expected is None or
                   value is not None and expected is not None and value == Fraction(expected))
        outcome = ("correct serve" if value is not None else "correct deferral") if correct else (
            "missed eligible" if value is None else "wrong acceptance")
        rows.append(dict(**case, route="ANPM only" if value is not None else "gate deferred",
                         result=result,elapsed_ms=(perf_counter_ns()-start)/1e6, outcome=outcome))
    write_durable(dest,dict(panel_sha256=digest,rows=rows))


if __name__ == "__main__":
    main()
