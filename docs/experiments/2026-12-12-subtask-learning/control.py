"""Prime the whole-question bypass once and record its second call as the matched control."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns

STUDY = Path(__file__).resolve().parent
sys.path.insert(0, str(STUDY.parents[2] / "scripts"))
from moc_client import native_control


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    panel = json.loads((STUDY / "panel.json").read_text())
    report = {}
    for role in ("excluded_primer", "scored_bypass"):
        start = perf_counter_ns()
        raw = native_control(panel["mixed"], panel["clock"], general_text=True, max_tokens=2048)
        ms = (perf_counter_ns() - start) / 1e6
        report[role] = dict(prompt=panel["mixed"], answer=raw["answer"], wall_ms=ms,
                            prompt_rows=raw["prompt_rows"], decode_rows=raw["decode_rows"],
                            engine_timings=raw["engine_timings"], finish=raw["finish_reason"],
                            request_id=raw["id"], rendered_hash=sha256(raw["rendered_prompt"].encode()).hexdigest())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    a,b=report.values()
    assert a["answer"]==b["answer"] and a["rendered_hash"]==b["rendered_hash"]
    assert all(x["engine_timings"]["cache_n"]==0 and x["finish"]=="eos" for x in (a,b))


if __name__=="__main__":
    main()
