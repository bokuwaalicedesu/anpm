"""Check lexical overlap between the sealed public-binding train and evaluation prompts."""
from argparse import ArgumentParser
from collections import Counter
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re

from inkling import save_report
from moc_public_binding_grade import load_panel, PANEL_SHA256


TRAIN = Path(__file__).resolve().parents[1] / "benchmarks/public-binding/train-v1.json"
TRAIN_SHA256 = "0f6fd89fd7997520bb0820aadf8502c59a6b1f325c53c84f2f0d4ba0061b3857"


def normalize(s):
    return " ".join(s.casefold().split())


def mask(s):
    return re.sub(r"\d+(?:[.,]\d+)*", "<number>", normalize(s))


def words(s):
    return re.findall(r"<number>|[a-z]+", mask(s))


def compare(train, test):
    a, b = words(train), words(test)
    left, right = set(zip(a,a[1:])), set(zip(b,b[1:]))
    jaccard = len(left & right) / len(left | right)
    span = SequenceMatcher(None,a,b,autojunk=False).find_longest_match()
    return {"normalized_exact":normalize(train)==normalize(test),
            "number_masked_exact":mask(train)==mask(test),
            "bigram_jaccard":jaccard,"longest_common_word_run":span.size}


def audit():
    payload = TRAIN.read_bytes()
    if hashlib.sha256(payload).hexdigest() != TRAIN_SHA256:
        raise ValueError("Training set changed")
    training = json.loads(payload)["examples"]
    holdout = load_panel()
    comparisons=[]
    for test in holdout:
        for train in training:
            if hashlib.sha256(train["prompt"].encode()).hexdigest() != train["prompt_sha256"]:
                raise ValueError("Donor digest mismatch")
            comparisons.append({"training":train["id"],"heldout":test["id"],
                                **compare(train["prompt"],test["prompt"])})
    sources=Counter(train["source"] for train in training)
    return {"schema":"anpm.public-binding-overlap.v1","heldout_sha256":PANEL_SHA256,
            "training_sha256":TRAIN_SHA256, "training_counts":dict(sources),
            "heldout_count":len(holdout),"cross_split_pairs":len(comparisons),
            "normalized_exact_count":sum(c["normalized_exact"] for c in comparisons),
            "number_masked_exact_count":sum(c["number_masked_exact"] for c in comparisons),
            "max_number_masked_bigram_jaccard":max(c["bigram_jaccard"] for c in comparisons),
            "number_masked_bigram_jaccard_at_least_half":sum(c["bigram_jaccard"] >= .5 for c in comparisons),
            "longest_common_word_run":max(c["longest_common_word_run"] for c in comparisons),
            "method":"Across all donor/heldout pairs, normalize by Unicode casefold and whitespace, then mask numeric spans. For lexical resemblance, take the Jaccard coefficient of sets of adjacent number-masked English word tokens and the longest contiguous common token run. These measures cannot establish semantic independence or absence from pretraining.",
            "comparisons":comparisons}


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    data=audit()
    save_report(args.report,data)
    print(json.dumps({k:v for k,v in data.items() if k not in {"comparisons","method"}},indent=2))
