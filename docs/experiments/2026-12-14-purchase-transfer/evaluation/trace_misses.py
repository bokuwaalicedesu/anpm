"""Inspect first rejected language terms on the opened questions without generating new inputs."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tarfile

from grade import HERE, score
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from moc_purchase_roles import decode, _latest
from moc_purchase_semantics import propose
from moc_ram import RamAdmissions


def trace_rejections(reader, question):
    reasons = set()

    def trace(frame, event, value):
        if (event == "return" and value is None and frame.f_code.co_name == "parse"
                and Path(frame.f_code.co_filename).name == "moc_purchase_semantics.py"):
            scope = frame.f_locals
            reasons.add((scope["mode"], " ".join(scope["seq"]), str(scope.get("word")), frame.f_lineno))
        return trace

    prior = sys.gettrace()
    try:
        sys.settrace(trace)
        propose(reader, reader.semantics, question)
    finally:
        sys.settrace(prior)
    return [dict(mode=a, roles=b, first_unlicensed_word=c, source_line=d) for a,b,c,d in sorted(reasons)]


def overlap(cases):
    prompts = [c["prompt"].casefold().encode("ascii") for c in cases]
    cohort = HERE.parent
    results = dict(checked_files=0, matched_files=[])

    def check(name, data):
        results["checked_files"] += 1
        if any(prompt in data.lower() for prompt in prompts):
            results["matched_files"].append(str(name))

    for folder in ("teaching","types"):
        for p in (cohort/folder).rglob("*.json"):
            check(p.relative_to(cohort), p.read_bytes())
        for p in (cohort/folder).rglob("*.tar.gz"):
            with tarfile.open(p) as archive:
                for member in archive:
                    if member.isfile() and member.name.endswith(".json"):
                        check(p.name + "/" + member.name, archive.extractfile(member).read())
    return results


if __name__ == "__main__":
    arm = sys.argv[1]
    group = sys.argv[2] if len(sys.argv)>2 else "prospective"
    folder = HERE / group
    evidence = json.loads((folder / (arm+".json")).read_bytes())
    reader = decode(_latest(RamAdmissions(Path(evidence["store"])))[1])
    results = {}
    for row, grade in zip(evidence["rows"], score(group,arm), strict=True):
        if grade["eligible"] and grade["route"] == "deferred":
            results[grade["id"]] = trace_rejections(reader,row["case"]["prompt"])
    source = HERE.parents[3]/"scripts/moc_purchase_semantics.py"
    report = dict(results=results, source_hash=sha256(source.read_bytes()).hexdigest(),
                  case_insensitive_exact_prompt_overlap=overlap([r["case"] for r in evidence["rows"]]))
    (folder / f"{arm}-misses.json").write_text(json.dumps(report, indent=2)+"\n")
    print(report)
