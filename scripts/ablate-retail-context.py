"""Measure which first-pass decisions depend on the new teacher-derived scope records."""
from argparse import ArgumentParser
from pathlib import Path
from runpy import run_path
from shutil import copyfile
from tempfile import TemporaryDirectory

from moc_context_retail_grade import grade, summarize
from moc_curriculum import write_durable
from moc_offer_scope import ScopeModel
from moc_ram import RamAdmissions
from moc_retail_context import RetailContextModel
from moc_retail_subcall import parent_for, prepare, reviewed_trial


BENCH = run_path(str(Path(__file__).with_name("evaluate-context-retail.py")))
read, digest = BENCH["read"], BENCH["digest"]


def ablate(study):
    original = read(study / "evaluation.json")
    full_rows = original["panels"]["fresh"]["arms"]["context"]["rows"]
    prior = BENCH["OLD_SCOPE"] / "scope.bin"
    if digest(prior) != read(study / "qualification.json")["inherited_sha256"]:
        raise ValueError("Inherited scope checkpoint changed")
    stripped = RetailContextModel(ScopeModel.load(prior))
    full = RetailContextModel.load(study / "retail.bin")
    if stripped.inherited.pack() != full.inherited.pack() or stripped.rules or not full.rules:
        raise ValueError("Unexpected retained or removed scope records")
    panel = BENCH["panels"]()["fresh"]
    rows = []
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        checkpoint = folder / "ablated.bin"
        stripped.dump(checkpoint)
        parent = parent_for(checkpoint)
        path = folder / "graphs"
        path.mkdir()
        for name, expected in original["numerical_checkpoints"].items():
            copyfile(study / "graph-store" / name, path / name)
            if digest(path / name) != expected:
                raise ValueError("Ablation must retain the numerical graph")
        store = RamAdmissions(path)
        if not prepare(store, parent):
            raise ValueError("Ablated context could not bind the target")
        for c, f in zip(panel, full_rows, strict=True):
            result = reviewed_trial(c["prompt"], stripped, store, parent)
            scored = grade(c, served=result["served"], binding=result["bindings"], answer=result["answer"])
            row = dict(id=c["id"], family=c["family"], prompt=c["prompt"], grade=scored, **result)
            BENCH["AUDIT"]["score"](c, row)
            rows.append(dict(**row, with_new_evidence=f["grade"]["outcome"]))
        checksum = digest(checkpoint)
    summary = summarize(panel, [r["grade"] for r in rows])
    return dict(schema="anpm.retail-scope-ablation.v1", evaluation_sha256=digest(study/"evaluation.json"),
                method="Post-hoc attribution test on the same sealed panel. Keep the new parser, inherited scope records "
                       "and identical numerical graph. Remove all new Inkling contrast records. Authorize the resulting "
                       "checkpoint in its own temporary graph store. No new lessons or native requests.",
                stripped_sha256=checksum, fresh_summary=summary,
                changed_ids=[r["id"] for r in rows if r["grade"]["outcome"] != r["with_new_evidence"]], rows=rows)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=BENCH["STUDY"])
    study = parser.parse_args().study
    report = ablate(study)
    write_durable(study / "ablation.json", report)
    print(report["fresh_summary"]["correct_serves"], report["fresh_summary"]["wrong_acceptances"], report["changed_ids"])
