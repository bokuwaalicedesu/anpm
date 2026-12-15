"""Recheck final verifier against the actual teacher receipts, without another model call."""
from hashlib import sha256
import json
from pathlib import Path
from moc_admission import ram_admission_store
from moc_food_router_feedback import teach
from moc_router_cycle import _save

HERE = Path(__file__).resolve().parent
verified = []
for name in ("contrast-isolated", "final-personal"):
    store = ram_admission_store(HERE/name/"store" if name == "contrast-isolated" else None)
    for i in range(2):
        receipt=json.loads((HERE/name/f"qualification-{i}.json").read_text())
        votes = {p["question_sha256"]:p for p in receipt["probes"]}
        used = []
        def replay(prompt, labels):
            key = sha256(prompt.encode()).hexdigest()
            vote = votes[key]
            assert list(labels) == vote["choices"]
            used.append(vote["request_id"])
            return vote["label"]
        proof = teach({**receipt, "store": str(store.path)}, replay)
        assert proof["decision"] == "verified" and proof["rules"] == receipt["rules"]
        assert proof["nominations"] == receipt["nominations"] and proof["food_claims"] == receipt["food_claims"]
        assert len(used) == len(set(used)) == len(votes)
        verified.append(dict(source=name, question=receipt["prompt"], verified=True, original_teacher=receipt["teacher_id"],
                             checked_probe_ids=used, verified_claims=proof["food_claims"]))
_save(HERE/"final-verifier-replay.json", verified)
print(len(verified),"qualifications recomputed from their unique signed-source dependencies and teacher probes")
