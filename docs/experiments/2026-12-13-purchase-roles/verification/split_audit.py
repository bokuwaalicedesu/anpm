"""Check frozen inputs against the acquisition corpus after every panel has been opened."""
import json
from hashlib import sha256
from pathlib import Path
import sys
from inkling import save_report

D = Path(__file__).resolve().parents[1]
ROOT = Path.home() / ".local/state/anpm/pathways"

def norm(s):
    return " ".join(s.casefold().split())

def main():
    label = sys.argv[1]
    groups = ("historical","fresh","reserve")
    for group in groups:
        if not (D/"evaluation"/group/(label+".json")).is_file():
            raise SystemExit("Run the final official panel opening first.")
    texts = set()
    for folder in (ROOT/"purchase-role-evidence", ROOT/"purchase-role-evidence-v1",
                   D/"acquisition/work",D/"second-round/work"):
        for p in folder.rglob("*.json"):
            d=json.loads(p.read_bytes())
            if not isinstance(d,dict):
                continue
            n=d.get("native")
            if not isinstance(n,dict) or not n.get("id"):
                n=d if d.get("response_model") else {}
            if not n.get("id"):
                continue
            strings=[v for k,v in d.items() if k in ("prompt","question","user","instruction") and isinstance(v,str)]
            strings += [v for k,v in n.items() if k in ("prompt","rendered_prompt") and isinstance(v,str)]
            texts.update(norm(v) for v in strings)
    output={}
    for group in groups:
        folder = D/"evaluation"/group
        rows=json.loads((folder/"panel.json").read_bytes())
        matches=[]
        for c in rows:
            q=norm(c["prompt"])
            matches.append(dict(id=c.get("id",c.get("ordinal")),in_saved_native_training=any(q in s for s in texts)))
        output[group]=dict(freeze=sha256((folder/"panel.json").read_bytes()).hexdigest(),cases=matches)
    reserve_hits=[r for r in output["reserve"]["cases"] if r["in_saved_native_training"]]
    other=[r for r in output["fresh"]["cases"] if r["in_saved_native_training"] and r["id"] not in ("P01","P02","P03","P04")]
    save_report(D/"verification/split-audit.json",dict(method="Case- and whitespace-insensitive full-prompt substring check against the saved acquisition requests. Excludes evaluation-only teacher bypasses.",sources=len(texts),groups=output))
    if reserve_hits or other:raise SystemExit("Unplanned exposure found. Review split-audit.json before reporting.")
    print("Unplanned primary or reserve exposures:",len(reserve_hits)+len(other))

if __name__=="__main__":
    main()
