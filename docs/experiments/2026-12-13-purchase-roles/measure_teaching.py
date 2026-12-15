"""Measure durable native acquisition, counting each teacher request ID once."""
from collections import Counter
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from inkling import save_report


def main():
    root = Path.home() / ".local/state/anpm/pathways"
    # The stopped pilot is included. Ignore isolated test directories and
    # timing arms, which did not contribute evidence to the teaching job.
    folders = [*(p for p in (root / "purchase-role-evidence").iterdir() if p.is_dir()),
               root / "purchase-role-evidence-v1", HERE / "acquisition/work", HERE / "second-round/work"]
    seen = {}
    families = {}
    totals = Counter()
    for folder in sorted(folders):
        local = Counter()
        for path in sorted(folder.rglob("*.json")):
            doc = json.loads(path.read_bytes())
            if not isinstance(doc, dict):
                continue
            native = doc.get("native")
            if not isinstance(native, dict) and doc.get("teacher_identity"):
                native = doc
            if not isinstance(native, dict) or not native.get("response_model"):
                continue
            if not all(k in native for k in ("id", "prompt_rows", "decode_rows")):
                continue
            identity = native["id"]
            if identity in seen:
                continue
            seen[identity] = native["response_model"]
            local.update(calls=1, prompt_positions=native["prompt_rows"],
                         decode_positions=native["decode_rows"],
                         native_elapsed_ms=round(native["elapsed_ms"], 3))
            if native.get("finish_reason") != "eos":
                local["non_eos"] += 1
        families[str(folder.relative_to(root)) if folder.is_relative_to(root) else str(folder.relative_to(HERE))] = dict(local)
        totals.update(local)
    save_report(HERE / "teaching-cost.json", dict(
        scope="Unique saved Inkling responses from purchase teaching, including withheld attempts. Native durations are sums of reported per-call time, not elapsed experiment time.",
        models=sorted(set(seen.values())), families=families, total=dict(totals)))
    print(totals)


if __name__ == "__main__":
    main()
