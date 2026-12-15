"""One real foreground question, a new store, and the normal automatic router worker."""
import argparse
import json
import os
import time
from pathlib import Path
from unittest.mock import patch

from moc_admission import ram_admission_store
from moc_client import ask_moc
from moc_router_cycle import _journal
from moc_teaching_agenda import coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    os.environ.update(ANPM_ROUTER_TEACHING="on", ANPM_ROUTER_MAX_WAIT_S="1", ANPM_AUTO_SLEEP="off")
    store = ram_admission_store(args.output / "store")
    first = ask_moc("What is RAM?", admissions_path=store, grounded=True, save=False)
    (args.output / "first.json").write_text(json.dumps(first, indent=2))
    root = _journal(store)
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        rows = [json.loads(f.read_bytes()) for f in (root / "done").glob("*.json")]
        if len([r for r in rows if r["kind"] == "facet"]) >= 4 and not any((root / "pending").glob("*.json")):
            break
        time.sleep(1)
    else:
        raise RuntimeError("Worker still has outstanding lessons")
    facets = [dict(facet=r["facet"], decision=r["decision"], reason=r["reason"],
                   positions=r["facet_positions"]) for r in rows if r["kind"] == "facet"]
    queries = ("Define RAM.", "Why is RAM like that?", "Who benefits more from RAM?",
               "When do systems use RAM?", "Where do we use RAM?")
    answers = []
    with patch("moc_client.native_control", side_effect=AssertionError("An independent probe called Inkling")):
        for prompt in queries:
            reply = ask_moc(prompt, admissions_path=store, grounded=True, save=False)
            answers.append({k:reply[k] for k in ("prompt","route","elapsed_ms","answer","prompt_rows","decode_rows")})
    nominations = [dict(prompt=r["prompt"], decision=r["decision"], generated=r.get("curriculum",False),
                       claim=r.get("claim_id"), reason=r.get("reason")) for r in rows if r["kind"]=="request"]
    result = dict(coverage=coverage(store), facets=facets, nominations=nominations, answers=answers)
    (args.output / "result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(dict(coverage=result["coverage"], nominations=len(nominations), facets=facets)))
    assert all(r["route"]=="moc" and r["prompt_rows"]+r["decode_rows"]==0 for r in answers)


if __name__ == "__main__":
    main()
