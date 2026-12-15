"""Archive validated scope relationships and their receipts in persistent ANPM storage."""
import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path

from moc_admission import ram_admission_store
from moc_curriculum import write_durable
from moc_offer_scope import ScopeModel


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def publish(study):
    seal, evaluation = read(study/"seal.json"),read(study/"evaluation.json")
    if seal["model_sha256"] != digest(study/"scope.bin") or evaluation["seal_sha256"]!=digest(study/"seal.json"):
        raise ValueError("Refusing an unsealed scope model")
    qualification = read(study/"qualification.json")
    if seal["qualification_sha256"] != digest(study/"qualification.json"):
        raise ValueError("Qualification records changed")
    store=ram_admission_store()
    directory=store.path/"offer-scope"
    directory.mkdir(parents=True,exist_ok=True)
    prior=evaluation["arms"]["previous"]["summary"]
    learned=evaluation["arms"]["learned"]["summary"]
    regress=evaluation["regression"]
    known={r["id"] for r in regress["previous"] if r["grade"]["outcome"]=="wrong_accept"}
    blocked={r["id"] for r in regress["learned"] if r["grade"]["outcome"]=="correct_deferral"}
    criteria=dict(no_primary_false_accepts=learned["wrong_acceptances"]==0,
                  protects_known_cases=bool(known) and known<=blocked,
                  no_archived_false_accepts=all(r["grade"]["outcome"]!="wrong_accept" for r in regress["learned"]),
                  improves_guard_handling=learned["wrong_acceptances"]<prior["wrong_acceptances"],
                  preserves_positive_coverage=learned["correct_serves"]>=prior["correct_serves"] and learned["correct_serves"]>0)
    with (directory/".publish.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        dest=directory/"studies"/digest(study/"seal.json")
        archive=dest/"scope.bin"
        model=ScopeModel.load(study/"scope.bin")
        model.dump(archive)
        if digest(archive)!=seal["model_sha256"]:
            raise ValueError("Archived scope learner changed")
        write_durable(dest/"evidence.json",dict(qualification=qualification,seal=seal))
        data=dict(eligible=all(criteria.values()), criteria=criteria, archive=str(archive),
                  policy_bytes=archive.stat().st_size,retained_graph_memory=store.measure(),
                  active=False, status="archived research checkpoint",
                  validated_states=len(model.rules),teaching_positions=qualification["positions"])
        write_durable(dest/"decision.json",data)
        write_durable(study/"publication.json",data)
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study",type=Path)
    print(json.dumps(publish(parser.parse_args().study)["criteria"]))
