"""Audit post-score clause coverage and overlaps with full purchase questions in recorded lessons."""
from base64 import b85decode
from hashlib import sha256
import json
from pathlib import Path
import sys

from grade import HERE, original, score

sys.path.insert(0, str(HERE.parents[3]/"scripts"))
from moc_purchase_roles import _latest, _chunks, decode, tokens
from moc_ram import RamAdmissions


def overlap(snapshot, cases):
    # Byte search covers questions embedded in a larger teacher prompt too.
    candidates = {c["id"]: c["prompt"].encode().lower() for c in cases}
    occurrences = {c["id"]: 0 for c in cases}
    files = 0
    for path in snapshot.glob("purchase*"):
        if not path.is_dir():
            continue
        for record in path.rglob("*.json"):
            files += 1
            blob = record.read_bytes().lower()
            for key, text in candidates.items():
                occurrences[key] += int(text in blob)
    return dict(checked_files=files, exact_casefolded_prompt_counts=occurrences)


def run(arm, cohort):
    folder = HERE / cohort
    readings = json.loads((folder / (arm + ".json")).read_bytes())
    snapshot = Path(readings["store"])
    store = RamAdmissions(snapshot)
    generation, encoded = _latest(store)
    reader = decode(encoded)
    payload = b85decode(encoded)
    if cohort == "reserve":
        size = dict(generation=generation, reader_bytes=len(payload), sha256=sha256(payload).hexdigest(),
                    postfix_bytes=len(bytes.fromhex(reader.model["code"])))
        (HERE / f"{arm}-reader.json").write_text(json.dumps(size, indent=2) + "\n")
    rows = []
    for request, grade in zip(readings["rows"], score(cohort,arm), strict=True):
        question = request["case"]["prompt"]
        if not grade["eligible"]:
            continue
        clauses = []
        for text, flag in _chunks(getattr(reader, 'tokens', tokens)(question)):
            matches = reader.parse_sentence(text, flag, question)
            if not matches and reader.chart:
                matches = reader.chart.parse(text, flag, question)
            clauses.append(dict(candidates=len(matches)))
        if grade["confirmed"]:
            diagnosis = "All roles verified"
        elif all(c["candidates"] for c in clauses):
            diagnosis = "Clauses matched but no verified complete purchase"
        else:
            diagnosis = "At least one phrase lacked a complete reading"
        binding = next((details for details in original.dictionaries(request["stages"]) if "ports" in details and "items" in details), {})
        lane = binding.get("reader")
        if not lane:
            lane = "clause reader" if grade["confirmed"] else "none"
        rows.append(dict(id=grade["id"], clauses=clauses, diagnosis=diagnosis, lane=lane,
                         sources=binding.get("source_ids",[])))

    (folder / (arm + "-diagnostic.json")).write_text(json.dumps(rows, indent=2) + "\n")
    if cohort == "unseen":
        teaching = overlap(snapshot, [r["case"] for r in readings["rows"]])
        (folder / (arm + "-overlap.json")).write_text(json.dumps(teaching, indent=2) + "\n")
        print(arm, "unseen exact teacher prompt matches", sum(teaching["exact_casefolded_prompt_counts"].values()),
              "files scanned", teaching["checked_files"])
    print(cohort, arm, "clauses matched",sum(bool(c["candidates"]) for r in rows for c in r["clauses"]),
          "of", sum(len(r["clauses"]) for r in rows))


if __name__=="__main__":
    for group in ("reserve", "unseen"):
        run(sys.argv[1], group)
