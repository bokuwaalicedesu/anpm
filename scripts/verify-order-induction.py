"""Offline reproduction of the direction labels and feature counts in a captured teacher dataset."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path

from moc_learned_order import analyze, amounts, fit, label_observation
from moc_ram import RamAdmissions


def verify(folder):
    study=json.loads((folder/"training.json").read_bytes())
    model=json.loads((folder/"router.json").read_bytes())
    store=RamAdmissions(folder / "teaching-graphs")
    cases=[]
    for line in (folder/"teacher-observations.jsonl").read_bytes().splitlines():
        record=json.loads(line)
        lesson,teacher=record["lesson"],record["response"]
        obs=analyze(lesson["prompt"]) or {}
        direction,reason=label_observation(teacher,obs,amounts(store,lesson["operands"]))
        cases.append({"id":lesson["id"],"label":direction,"features":obs.get("features",[]),
                      "mention_order":obs.get("mention_order",[])})
    if [(r["id"],r["label"]) for r in cases]!=[(r["id"],r["label"]) for r in study["lessons"]]:
        raise ValueError("Recovered learner evidence differs from the study")
    features, counts=fit(cases)
    if features!=model["features"] or counts!=study["feature_counts"]:
        raise ValueError("Recovered directional features or support differs from the published model")
    print(f"Verified {len(cases)} real teacher observations and {len(features)} learned cues without model inference.")
    return features


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    verify(p.parse_args().folder)
