"""Run label and input-overlap checks against the exact router saved by the v1 ordering study."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
from collections import Counter

from inkling import save_report


def normalize(text, remove_numbers=False):
    text = text.casefold().replace("’","'")
    if remove_numbers:
        text = re.sub(r"[0-9]+(?:\.[0-9]+)?","#",text)
    return " ".join(re.findall(r"[a-z0-9#]+|\$|%",text))


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def predicted_order(binding):
    return [action[0] for action in (binding or {}).get("actions",[])]


def check(folder):
    run = json.loads((folder/"run.json").read_bytes())
    if run["status"] != "complete" or run["mode"] != "study":
        raise ValueError("A complete sealed evaluation is required")
    env = json.loads((folder/"environment.json").read_bytes())
    train = json.loads((folder/"training.json").read_bytes())
    model = json.loads((folder/"router.json").read_bytes())
    frozen = folder/"predictor-frozen.py"
    if hash_file(frozen) != env["source_sha256"]["moc_learned_order.py"]:
        raise ValueError("Frozen predictor disagrees with measured source fingerprint")
    if hash_file(folder/"router.json") != run["checkpoint_sha256"]["routers/money-order-v1.json"]:
        raise ValueError("Frozen model disagrees with measurement-time checkpoint")
    api=runpy.run_path(str(frozen))
    blank=dict(model,features={})
    flipped=dict(model,features={k:{**v,"direction":"reverse" if v["direction"]=="forward" else "forward"}
                                 for k,v in model["features"].items()})
    counts={k:Counter() for k in ("learned","no_weights","flipped_labels","mention_first")}
    rows=[]
    for row in run["cases"]:
        case=row["case"]
        after=predicted_order(api["bind_order"](case["prompt"],model))
        actual=[p["operation"] for p in row["trace"]["pathways"]]
        if after!=actual:
            raise ValueError("Replayed learned order differs from observed execution")
        blank_out=api["bind_order"](case["prompt"],blank)
        obs=(blank_out or {}).get("order_decision",{})
        versions={"learned":after,"no_weights":predicted_order(blank_out),
                  "flipped_labels":predicted_order(api["bind_order"](case["prompt"],flipped)),
                  "mention_first":obs.get("mention_order",[])}
        overlap={key:[r["id"] for r in train["lessons"] if fn(r["prompt"])==fn(case["prompt"])]
                 for key,fn in (("exact",normalize),("numbers_removed",lambda s:normalize(s,True)))}
        for key,order in versions.items():
            if order and order==case["order"]: outcome="correct_order"
            elif order: outcome="wrong_accept"
            elif case["order"]: outcome="missed_supported"
            else: outcome="correct_guard"
            counts[key][outcome]+=1
        rows.append({"case":case["id"],"expected":case["order"],"predictions":versions,
                     "training_overlap":overlap})
    report={"schema":"anpm.order-ablation.v1","scope":"No GPU calls. Identical v1 binder, input vocabulary, values, prompts and guard rules across variants. Only router orientation votes change. Mention-first uses both bound action mentions when available. The flip inverts every learned direction while retaining cue support. Counts grade pathway order, without using price to break ties.",
            "panel_sha256":env["evaluation_sha256"],"router_sha256":hash_file(folder/"router.json"),
            "acquisition_sha256":hash_file(folder/"training.json"),"source_sha256":hash_file(frozen),
            "summary":counts,"exact_duplicate_prompts":sum(bool(r["training_overlap"]["exact"]) for r in rows),
            "same_wording_except_numbers":sum(bool(r["training_overlap"]["numbers_removed"]) for r in rows),
            "cases":rows}
    save_report(folder/"same-binder-ablation.json",report)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study",type=Path)
    report=check(parser.parse_args().study)
    print(json.dumps(report["summary"],indent=2))
