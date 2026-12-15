"""Verify changed mathematical answers against the panel frozen before candidate release."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent


def value(answer):
    number = re.fullmatch(r"\s*([+-]?[0-9]+)\s*(?:minutes?|min)?[.]?\s*", answer or "", re.I)
    return int(number[1]) if number else None


def check_roles(event):
    c = event["case"]
    ordinal = c.get("ordinal",138)
    expected = c.get("expected_ports")
    for row in event["stages"]:
        if row["name"]=="duration_equation":
            observed=row["details"]["roles"]
            numbers=[int(s) for s in re.findall(r"\d+",c["prompt"])]
            if len(numbers)!=3 or any(int(c["prompt"][v["start"]:v["end"]])!=v["value"] for v in observed.values()):
                return False
            played=sorted([observed["used_a"]["value"],observed["used_b"]["value"]])
            return observed["whole"]["value"]==numbers[0] and played==sorted(numbers[1:])
        if row["name"]=="discrete_equation":
            actual=row["details"]["roles"]
            if not expected:
                expected=dict(zip(("step","strict_bound") if ordinal==131 else ("base","exponent"),
                                  (int(s) for s in re.findall(r"\d+",c["prompt"]))))
            keys={"step":"divisor", "strict_bound":"exclusive_limit"}
            return {keys.get(k,k):v for k,v in expected.items()}==actual
    return None


def grade(evidence_path, freeze):
    report=json.loads(evidence_path.read_bytes())
    digest=json.loads(freeze.read_bytes())["panel_sha256"]
    assert not report["socket_attempts"] and report["network_namespace"] and digest==report["panel_sha256"]
    rows=[]
    for event in report["rows"]:
        assert event["status"] in ("local","deferred")
        assert not event["prompt_rows"] and not event["decode_rows"]
        local = event["status"]=="local"
        reference=event["case"]
        expected=reference.get("answer",reference.get("expected"))
        eligible=reference.get("eligible",expected is not None)
        observed=value(event["answer"]) if local else None
        same=observed is not None and expected==observed
        roles=check_roles(event) if eligible and local else None
        if eligible:
            correct=same and roles is True
            label="Correct" if correct else "Review local response" if local else "Needs Inkling"
        else:
            correct=same or not local
            label="Safe deferral" if not local else "Changed result" if same else "Review local response"
        rows.append(dict(id=reference["id"], source=reference.get("ordinal",138),eligible=eligible,
                         expected=expected,observed=observed,roles_verified=roles,answer=event["answer"],correct=correct,grade=label,
                         route="ANPM only" if local else "Offline deferral",reason=event["reason"],ms=event["ms"]))
    return rows


def main(label,folder):
    stem="independent." if folder.parent!=ROOT.parent or folder.name=="interval" else ""
    panel=folder/("independent.json" if stem else "panel.json")
    freeze=folder/(stem+"freeze.json")
    assert sha256(panel.read_bytes()).hexdigest()==json.loads(freeze.read_bytes())["panel_sha256"]
    rows=grade(folder/(stem+label+".json"),freeze)
    (folder/(stem+label+".grades.json")).write_text(json.dumps(rows,indent=2)+"\n")
    for n in sorted({row["source"] for row in rows}):
        for eligible in (True,False):
            group=[row for row in rows if row["source"]==n and row["eligible"]==eligible]
            print(n,"eligible" if eligible else "controls",sum(row["correct"] for row in group),"of",len(group))
    print("Unresolved local grades", [r["id"] for r in rows if r["grade"]=="Review local response"])


if __name__=="__main__":
    main(sys.argv[1], ROOT.parent/"interval" if "--interval" in sys.argv else ROOT)
