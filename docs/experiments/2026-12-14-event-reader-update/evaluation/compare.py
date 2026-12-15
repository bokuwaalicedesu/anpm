"""Keep implementation-only and learned-answer changes distinct across all three arms."""
from hashlib import sha256
import json
from pathlib import Path

D = Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_bytes())

def identity(row):
    facts = [f for s in row["stages"] if s["name"]=="event_scope" for f in s["details"]["facts"]]
    return dict(status=row["status"], answer=row["answer"] or "",
                roles=[(f["actor"],f["rank"],f["scope"],f["span"]) for f in facts])

panels = read(D/"freeze.json")["hashes"]
result = {}
for panel, digest in panels.items():
    old, blank, trained = [read(D/arm/(panel+".json")) for arm in ("before","no-lesson","after")]
    assert all(r["panel_sha256"]==digest and not r["socket_attempts"] for r in (old,blank,trained))
    assert (D/"before/checkpoints.sha256").read_bytes()==(D/"no-lesson/checkpoints.sha256").read_bytes()
    assert (D/"no-lesson/harness.sha256").read_bytes()==(D/"after/harness.sha256").read_bytes()
    code_changes, lesson_changes = [], []
    for a,b,c in zip(old["rows"],blank["rows"],trained["rows"],strict=True):
        assert a["case"]==b["case"]==c["case"]
        ident = a["case"]["id"]
        if identity(a)!=identity(b):
            code_changes.append(dict(id=ident,before=identity(a),no_lesson=identity(b)))
        if identity(b)!=identity(c):
            lesson_changes.append(dict(id=ident,no_lesson=identity(b),after=identity(c)))
    result[panel] = dict(total=len(old["rows"]), changed_with_new_code_only=code_changes, changed_with_lesson=lesson_changes)
(D/"attribution.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
print({k:(len(v["changed_with_new_code_only"]),len(v["changed_with_lesson"])) for k,v in result.items()})
