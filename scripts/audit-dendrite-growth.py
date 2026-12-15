"""Replay all admission orders of the two frozen multigraph groups, reading active edges after restart."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

from moc_context_links import inventory
from moc_dendrite_numeric import discover_numeric
from moc_ram import RamAdmissions
from moc_curriculum import write_durable


SOURCE = run_path(str(Path(__file__).with_name("audit-discovered-dendrites.py")))


def permutation_result(order, group, records):
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        store = RamAdmissions(path)
        seen, counts = {}, []
        for name in order:
            rec = records[name]
            store.admit(rec["contract"], [n["op"] for n in rec["graph"]["nodes"]],
                        rec["provenance"], graph=rec["graph"])
            updated = discover_numeric(store)
            for item in updated["registered"] + updated["existing"]:
                seen[(item["source_id"],item["target_id"],item["role"])] = item
            counts.append(len([link for link in inventory(path)[0] if link.role.startswith("expr.v1.")]))
        edges, errors = inventory(RamAdmissions(path).path)
        active = [seen[(e.parent,e.target,e.role)] for e in edges if e.role.startswith("expr.v1.")]
        return dict(order=order, initial_to_final_counts=counts, links=len(active),
                    correct=not errors and SOURCE["group_grade"](active,{n:records[n] for n in order},group))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a fresh output file to preserve the first scores")
    panel, records = SOURCE["load_sources"]()
    rows = {g["id"]:[permutation_result(o,g,records) for o in permutations(g["records"])] for g in panel["multi_record"]}
    write_durable(args.out, dict(panel_sha256=SOURCE["SEAL"], method="New private store per permutation; discover after every admission.",
                                 learner_sha256=sha256(Path(__file__).with_name("moc_dendrite_numeric.py").read_bytes()).hexdigest(),
                                 groups=rows))
    print([(g,sum(r["correct"] for r in rs),len(rs)) for g,rs in rows.items()])
