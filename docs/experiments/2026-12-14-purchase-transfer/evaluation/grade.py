"""Reuse the adjudicated original grader and the independently frozen purchase roles."""
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
COHORTS = ("prospective","recombine","fresh","historical","reserve","unseen")
PRIOR = HERE.parents[1] / "2026-12-14-purchase-relations" / "evaluation"
spec = spec_from_file_location("purchase_grader",PRIOR/"grade.py")
reader = module_from_spec(spec)
spec.loader.exec_module(reader)
original = reader.original
reader.HERE = original.HERE = HERE
expected_ports = original.expected_ports
_normalized = original.noun

def score(cohort, arm):
    cases = json.loads((HERE/cohort/"panel.json").read_bytes())
    regular = {}
    for case in cases:
        if "clarification_terms" in case:
            original.CLARIFICATION_ANCHORS[case["id"]] = case["clarification_terms"]
        if "expected_ports" in case and case["expected_ports"]:
            for role in ("known_item","target_item"):
                value = case["expected_ports"][role]
                if not value.endswith("s"):
                    regular[value.casefold()+"s"] = value
    def plural(word):
        return _normalized(regular.get(word.casefold(), word))
    original.noun = plural
    try:
        return reader.score(cohort, arm)
    finally:
        original.noun = _normalized

if __name__=="__main__":
    arm=sys.argv[1]
    for group in (*COHORTS,"second","third"):
        if not (HERE/group/f"{arm}.json").exists():
            continue
        rows=score(group,arm)
        (HERE/group/f"{arm}.grades.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False)+"\n")
        eligible=[r for r in rows if r["eligible"]]
        other=[r for r in rows if not r["eligible"]]
        print(group,"verified",sum(r["confirmed"] for r in eligible),"of",len(eligible),
              "protected",sum(r["correct"] for r in other),"of",len(other),
              "needs review",[(r["id"],r["grade"]) for r in rows if 
                              (r["eligible"] and not r["confirmed"]) or not r["correct"]])
