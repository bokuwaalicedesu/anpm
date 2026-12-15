"""Attribute each independent miss to the parser, local language, stage grouping or route."""

from hashlib import sha256
import json, sys
from pathlib import Path
from moc_admission import ram_admission_store
import moc_event_scope as e

d = Path(__file__).resolve().parent
arm = sys.argv[1]
report = json.loads((d / (arm + ".json")).read_bytes())
store = ram_admission_store(
    Path.home() / ".cache/anpm/study/2026-12-14-event-scope" / ("offline-" + arm)
)
model = e.unpack(store.lookup_execution(e.key())["program"])
rows = []
for r in report["rows"]:
    c = r["case"]
    if r["status"] != "deferred" or c["group"] == "control":
        continue
    p = c["prompt"]
    parts = e._split_request(p)
    row = dict(id=c["id"], group=c["group"], task=parts[0] if parts else None)
    if parts:
        question, start, end = parts
        q = e._bind_question(question, model)
        facts = e._facts(p, start, end, model)
        groups = e._groups(facts) if facts else None
        row.update(
            bound_question=q, facts=facts, scopes=list(groups) if groups else None
        )
        if not q and not facts:
            reason = "Question and evidence wording"
        elif not q:
            reason = "Question wording"
        elif not facts:
            reason = "Evidence wording"
        elif not groups:
            reason = "Conflicting event identity or placements"
        elif not e._decision(groups, q[1], q[0]):
            reason = "Their scopes do not support the request."
        else:
            reason = "Dispatch"
    else:
        reason = "Question/evidence segmentation"
    row["reason"] = reason
    rows.append(row)
from collections import Counter

out = dict(
    panel=report["panel_sha256"],
    module=sha256(Path(e.__file__).read_bytes()).hexdigest(),
    summary=Counter(r["reason"] for r in rows),
    rows=rows,
)
(d / (arm + ".reasons.json")).write_text(json.dumps(out, indent=2) + "\n")
print(out["summary"])
