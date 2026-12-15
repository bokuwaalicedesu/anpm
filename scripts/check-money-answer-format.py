"""A matched-output sensitivity measurement for the primary ANPM price answer."""

import argparse
import json
from pathlib import Path
from time import perf_counter_ns

from inkling import save_report
from path_native_client import ask
from moc_curriculum_teacher import AMOUNT_POLICY


def measure(folder):
    trace = json.loads((folder / "composition-trace.json").read_bytes())
    prompt = trace["prompt"]
    policy = AMOUNT_POLICY
    start = perf_counter_ns()
    run = ask(
        prompt,
        mode="control",
        namespace="curriculum-amount-only",
        max_tokens=2048,
        pieces=False,
        save=False,
        messages=[{"role": "system", "content": policy}, {"role": "user", "content": prompt}],
        chat_kwargs={"anpm_clock_supplied": True},
    )
    out = {
        "scope": "Output policy sensitivity. Same user prompt and model; require only a one-line total. "
        "Independent of the measured equation-formatted control.",
        "policy": policy,
        "prompt": prompt,
        "elapsed_ms": (perf_counter_ns() - start) / 1e6,
        "route": run["route"],
        "answer": run["answer"],
        "positions": run["prompt_rows"] + run["decode_rows"],
        "prompt_rows": run["prompt_rows"],
        "decode_rows": run["decode_rows"],
        "id": run["id"],
        "finish_reason": run["finish_reason"],
        "engine_timings": run["engine_timings"],
        "same_question": prompt == trace["prompt"],
        "text_matches_graph": run["answer"].strip() == trace["anpm"]["answer"].strip(),
    }
    if out["route"] != "inkling" or out["engine_timings"]["cache_n"] != 0:
        raise ValueError("Unexpected route or caching")
    save_report(folder / "amount-only-control.json", out)
    print(out["answer"], out["elapsed_ms"], out["positions"], flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("study", type=Path)
    args = ap.parse_args()
    if (args.study / "amount-only-control.json").exists():
        ap.error("A control exists for this study")
    measure(args.study)
