"""Measure unchanged percentage-language binding on a pinned, bounded prefix of GSM8K train."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

from inkling import save_report
from moc_percentage import BINDER_SHA256, bind, oracle
from moc_percentage_policy import RATE_MENTION


ROOT = Path(__file__).resolve().parents[1]
ROWS = 1000
PREFIX_SHA256 = "73e81c100d0c321f074b5740e4365cad29bae7577d770d7f9cce722f00b4ff3e"
# Reviewed before teacher inference. "sale" also retrieves "wholesale" in row 375.
DISCOUNT_SCREEN_REVIEW = {
    152: "forward discount",
    375: "inverse markup, original wholesale price requested",
    937: "forward discount",
}


def audit(stream):
    digest = hashlib.sha256()
    count_bytes = 0
    marked = 0
    bound = []
    discount_candidates = []
    for index in range(ROWS):
        line = stream.readline(16385)
        count_bytes += len(line)
        if len(line) > 16384 or not line.endswith(b"\n") or count_bytes > 1048576:
            raise ValueError("Incomplete row or audit prefix exceeds its byte budget")
        digest.update(line)
        record = json.loads(line)
        question = record["question"]
        marked += bool(RATE_MENTION.search(question))
        if (re.search(r"\d\s*(%|percent)", question, re.I) and re.search(r"\$|dollars?\b", question, re.I)
                and len(re.findall(r"\d+(?:\.\d+)?", question)) == 2
                and re.search(r"discount|off\b|sale|sav(e|ing)", question, re.I)):
            discount_candidates.append(index)
        binding = bind(question)
        if binding is not None:
            reference = Fraction(record["answer"].rsplit("#### ", 1)[1].strip().replace(",", ""))
            bound.append({"row": index, "binding": binding, "expected_scalar": str(reference),
                          "scalar_agrees": oracle(binding) == reference})
    if digest.hexdigest() != PREFIX_SHA256 or discount_candidates != list(DISCOUNT_SCREEN_REVIEW):
        raise ValueError("Prefix or the reviewed targeting screen differs from the pinned sample")
    return {"source_bytes": count_bytes, "rows_scanned": ROWS, "prefix_sha256": PREFIX_SHA256,
            "percentage_markers": marked, "naturally_bound": len(bound),
            "unbound_all_scanned": ROWS-len(bound), "bound_with_publisher_scalar_agreement": sum(
                row["scalar_agrees"] for row in bound), "bound_rows": bound,
            "reviewed_targeted_screen": DISCOUNT_SCREEN_REVIEW,
            "known_eligible_unbound_within_screen": sum(label == "forward discount" and
                all(row["row"] != idx for row in bound) for idx, label in DISCOUNT_SCREEN_REVIEW.items()),
            "eligibility_scope": "Only the three targeted lexical candidates were adjudicated. Other rows are unlabeled.",
            "binder_sha256": BINDER_SHA256, "teacher_calls": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Optional local copy of the pinned train JSONL prefix")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    meta = json.loads((ROOT / "benchmarks/public-gsm8k-percentage-v1.json").read_text())["source"]
    source_url = f"https://raw.githubusercontent.com/{meta['repository']}/{meta['revision']}/{meta['file']}"
    with (args.source.open("rb") if args.source else urlopen(source_url, timeout=15)) as stream:
        report = audit(stream)
    save_report(args.report, {"schema": "anpm.public-corpus-bind-audit.v1", "url": source_url, **report})
