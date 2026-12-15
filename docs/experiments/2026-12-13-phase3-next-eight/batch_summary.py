"""Summarize route and teaching meters without treating proposals as executable lessons."""
from collections import Counter
from pathlib import Path
import argparse
import json
from statistics import median
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"scripts"))
from inkling import save_report

def summarize(folder):
    r=json.loads((folder/"batch/results.json").read_bytes())
    grades=json.loads((folder/"offline-after.json").read_bytes())
    ram=json.loads((folder/"batch-ram.json").read_bytes())
    rows=r["rows"]
    reason=Counter((row.get("review") or {}).get("reason","No review") for row in rows)
    waits=[row["review_wait_ms"] for row in rows if "review_wait_ms" in row]
    return dict(first=rows[0]["ordinal"],last=rows[-1]["ordinal"],rows=len(rows),
          routes=dict(Counter(row["route"] for row in rows)),finished=dict(Counter(row["finish"] or "local" for row in rows)),
          answer_seconds=sum(row["answer_ms"] for row in rows)/1000,
          max_answer_ms=max(row["answer_ms"] for row in rows),
          primary_review_wait_seconds=sum(waits)/1000,
          primary_review_wait_median_seconds=median(waits)/1000 if waits else None,
          foreground_positions=sum((row.get("prompt_rows") or 0)+(row.get("decode_rows") or 0) for row in rows),
          reviews=dict(Counter((row.get("review") or {}).get("decision","none") for row in rows)),
          review_reasons=[{"n":n,"reason":s} for s,n in reason.most_common()],
          followups=dict(Counter(row.get("decision") for row in r["followups"])),
          offline_routes=dict(Counter(row["status"] for row in grades["rows"])),
          socket_attempts=grades["socket_attempts"],ram=ram)
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    data=summarize(args.folder)
    save_report(args.folder/"batch-summary.json",data)
    print(data["first"],data["last"],data["routes"],data["reviews"],data["offline_routes"])
