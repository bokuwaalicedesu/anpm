"""Measure train and held-out surface overlap for each offer-scope contrast."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

from inkling import save_report
from moc_offer_scope_grade import PANEL_SHA256, load_panel


ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "benchmarks/offer-scope/train-v1.json"
TRAIN_SHA256 = "82b2728472e6cea05365addf0f83b42dcf8fe13260258edd19ccf0bba9ce14a5"


def audit():
    payload = TRAIN.read_bytes()
    if sha256(payload).hexdigest() != TRAIN_SHA256:
        raise ValueError("Source panel differs from the frozen revision")
    source = json.loads(payload)["examples"]
    holdout = load_panel()
    compare = run_path(str(ROOT / "scripts/audit-binding-split.py"))["compare"]
    pairs = [{"train": t["id"],"test": e["id"],**compare(t["prompt"],e["prompt"])}
             for t in source for e in holdout]
    nearest = [max((p for p in pairs if p["test"] == e["id"]),key=lambda p:p["bigram_jaccard"])
               for e in holdout]
    return {"train_sha256":TRAIN_SHA256, "panel_sha256":PANEL_SHA256, "cross_split_pairs":len(pairs),
            "exact":sum(p["normalized_exact"] for p in pairs),
            "number_masked_exact":sum(p["number_masked_exact"] for p in pairs),
            "max_number_masked_bigram_jaccard":max(p["bigram_jaccard"] for p in pairs),
            "pair_jaccard_at_least_half":sum(p["bigram_jaccard"] >= .5 for p in pairs),
            "holdouts_with_a_pair_at_least_half":sum(p["bigram_jaccard"] >= .5 for p in nearest),
            "longest_common_word_run":max(p["longest_common_word_run"] for p in pairs),
            "nearest_training_by_masked_bigrams":nearest}


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    result=audit()
    save_report(parser.parse_args().report,result)
    print({k:v for k,v in result.items() if k!="nearest_training_by_masked_bigrams"})
