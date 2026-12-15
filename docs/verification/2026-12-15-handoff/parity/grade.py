"""Check final local answers against the four archived panels' independently supplied targets."""
import json
import re
from decimal import Decimal
from pathlib import Path

here = Path(__file__).resolve().parent
archives = here.parents[3] / "docs/experiments"
read = lambda p: json.loads(p.read_bytes())
expected = {}
for domain, folder, field in [
    ("roles", "2026-12-14-text-relations/evaluation/first", "expected"),
    ("purchase", "2026-12-14-purchase-transfer/evaluation/recombine", "amount"),
]:
    for item in read(archives / folder / "panel.json"):
        expected[(domain, item["prompt"])] = item[field]
for domain, folder in [("food","2026-12-13-food-science"), ("ram","2026-12-13-learned-capacity")]:
    panel = read(archives / folder / "panel.json")
    for item in panel["positive"]:
        question, answer = (item[1],item[2:]) if domain=="food" else (item[0],item[1:])
        expected[(domain, question)] = answer
    for row in panel["controls"]:
        expected[(domain, row[1] if domain=="food" else row)] = None

def grade(domain, ans, oracle):
    if oracle is None:
        return not ans
    if not ans:
        return False
    if domain == "roles":
        return ans == oracle
    if domain == "purchase":
        return bool(re.fullmatch(r"\$[0-9]+(?:\.\d\d)?",ans)) and Decimal(ans[1:]) == Decimal(oracle)
    if domain == "food":
        return all(term in ans.lower() for term in oracle)
    kind, gap = oracle
    if kind == "boundary":
        return "fits exactly" in ans and "zero headroom" in ans
    if kind == "shortage":
        return bool(re.search(rf'shortfall is {re.escape(str(gap))} Gi?B\b', ans))
    if kind == "headroom":
        return bool(re.search(rf'{re.escape(str(gap))} Gi?B of spare capacity', ans))
    raise ValueError(kind)

results = []
for row in read(here / "cases.json"):
    domain = row["domain"]
    target = expected[domain,row["prompt"]]
    results.append(dict(id=row["id"], positive=row["positive"], oracle=target,
                        desktop=grade(domain,row["desktop"]["answer"],target),
                        native=grade(domain,row["native"]["answer"],target)))
(here / "answer-oracle.json").write_text(json.dumps(results, indent=2)+"\n")
print("positive",sum(r["positive"] for r in results),"control",sum(not r["positive"] for r in results),
      "failures",[r for r in results if not (r['desktop'] and r['native'])])
