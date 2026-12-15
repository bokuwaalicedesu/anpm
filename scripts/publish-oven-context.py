"""Import admitted grounded records and requalify their observations in a destination ANPM."""
import argparse
import json
from pathlib import Path

from moc_admission import ram_admission_store
from moc_context_links import inventory
from moc_curriculum import write_durable
from moc_dendrite_training import discover
from moc_grounded import validate
from moc_grounded_dendrites import archived_lesson
from moc_ram import RamAdmissions


def footprint(store):
    for row in store.records():
        store.lookup(row["contract"])
    links, errors = inventory(store.path)
    if errors:
        raise ValueError(errors)
    return {"pathways":store.measure(),"context_links":len(links),
            "checkpoint_link_bytes":sum(len(link.pack()) for link in links)}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--study",type=Path,required=True,help="Study containing admitted numeric records in checkpoints/")
    ap.add_argument("--lessons",type=Path,required=True,help="Development manifest next to assets/ and teacher/")
    ap.add_argument("--destination",type=Path)
    ap.add_argument("--report",type=Path,required=True)
    args=ap.parse_args()
    source=RamAdmissions(args.study/"checkpoints")
    personal=ram_admission_store(args.destination)
    candidates=[]
    for row in source.records():
        c=row["contract"]
        if c["domain"] not in ("oven","temperature"):
            continue
        validate(row["graph"],c["format"])
        prior=personal.lookup(c)
        if prior and prior["graph"]!=row["graph"]:
            raise ValueError("Destination contains a different graph for "+c["operation"])
        candidates.append(row)
    before=footprint(personal)
    for row in candidates:
        personal.admit(row["contract"],row["program"],row["provenance"],graph=row["graph"])
    events=[]
    for case in json.loads(args.lessons.read_text()):
        rec=archived_lesson(args.lessons.parent,case)
        events.append({"lesson":case["id"],**discover(personal,lesson=rec)["grounded"]})
    write_durable(args.report,{"before":before,"after":footprint(personal),"discovery":events})


if __name__=="__main__":
    main()
