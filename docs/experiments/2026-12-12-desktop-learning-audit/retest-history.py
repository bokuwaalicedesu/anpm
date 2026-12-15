"""Replay audited desktop requests on recovered personal pathways, with Inkling unavailable."""
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]/"scripts"))
from moc_admission import ram_admission_store
from moc_client import ask_moc, history_file

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

if __name__ == "__main__":
    tests = json.loads((HERE/"desktop-traces.json").read_text())["rows"]
    requested = {row["id"] for row in tests}
    source = {}
    for line in history_file().read_text().splitlines():
        row = json.loads(line)
        if row["id"] in requested:
            source[row["id"]] = row
    assert set(source) == requested
    store = ram_admission_store()
    receipts = []
    with patch("moc_client.native_control", side_effect=AssertionError("Unexpected teacher call")):
        for test in tests:
            old = source[test["id"]]
            r = ask_moc(old["prompt"], desktop_clock=old["instant"], default_zone=old["default_zone"], grounded=True,
                        admissions_path=store, save=False)
            assert r["route"] == "moc" and r["prompt_rows"] == r["decode_rows"] == 0, r
            answer = r["answer"]
            if r.get("explanation"):
                checked = len(answer.split("\n\n")) == 3 and len(r["explanation"]["node_ids"]) == 14
                check = "all 14 original clause nodes in three assembled paragraphs; text reviewed separately"
            elif r.get("variant") == "integer_induction":
                expected = "197 apples left." if "eat" in old["prompt"] else "197 apples." if "apples" in old["prompt"] else "197."
                checked, check = answer == expected, expected
            elif "10%" in old["prompt"]:
                checked, check = answer.strip().splitlines()[0].split(".")[0].strip() == "20", "first result is 20"
            elif "||" in old["prompt"]:
                checked, check = answer == old["answer"], "identical to the reviewed 180/220-litre answer"
            else:
                from datetime import datetime, timedelta
                from zoneinfo import ZoneInfo
                fields = r["bindings"]
                date = datetime.fromisoformat(old["instant"]).astimezone(ZoneInfo(fields["zone"])).date()
                shifted = date + timedelta(days=1 if "tomorrow" in old["prompt"].lower() else 0)
                expected = shifted.strftime("%A, %Y-%m-%d")
                checked, check = answer == expected, expected
            assert checked, (old["prompt"], answer, check)
            receipts.append({"source_id": old["id"], "prompt": old["prompt"], "previous_decision": test["admission"],
                             "route": r["route"], "elapsed_ms": r["elapsed_ms"], "teacher_positions": [0,0],
                             "answer_sha256": digest(answer), "answer": None if r.get("explanation") else answer,
                             "check": check, "passed": checked})
    (HERE/"all-personal-retests.json").write_text(json.dumps(receipts, indent=2)+"\n")
    print(f"{len(receipts)} of {len(tests)} local responses passed their specified checks.")
