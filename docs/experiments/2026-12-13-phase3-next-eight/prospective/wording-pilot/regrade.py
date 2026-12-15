"""Regrade archived T75 and wording-pilot responses. No store or teacher is opened."""
from itertools import product
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[4]/"scripts"))
from moc_repeated_choices import bind, conclusion


def enumeration(c,s):
    return sum(1 for _ in product(range(c), repeat=s))


def main():
    lesson=json.loads((HERE.parent/"counting/recovery.json").read_bytes())["review"]
    source=dict(prompt=lesson["prompt"],answer=lesson["teacher_answer"],id=lesson["teacher_id"])
    saved=[]
    for receipt in [source,*lesson["quantity_probes"]]:
        frame=bind(receipt["prompt"])
        expected=enumeration(frame.choices,frame.slots)
        observed=conclusion(receipt["answer"])
        assert expected==observed
        saved.append(dict(id=receipt["id"],choices=frame.choices,slots=frame.slots,oracle=expected,observed=observed))
    old=json.loads((HERE/"grade.json").read_bytes())["rows"]
    changes=[]
    for row in old:
        resp=json.loads((HERE/f"{row['id']}-solution.json").read_bytes())["response"]
        score=conclusion(resp["answer"])
        assert (score==row["oracle"])==row["all_explicit_results_agree"]
        changes.append(dict(case=row["id"],id=resp["id"],before=row["production_extraction"],
                            after=score,explicit_claims=row["explicit_claims"],oracle=row["oracle"]))
    (HERE/"verifier-regrade.json").write_text(json.dumps(dict(teacher_calls=0,personal_writes=0,
        persisted_lesson=saved,pilot=changes),indent=2)+"\n")
    print([r["observed"] for r in saved],[(c["before"],c["after"]) for c in changes])


if __name__ == "__main__":
    main()
