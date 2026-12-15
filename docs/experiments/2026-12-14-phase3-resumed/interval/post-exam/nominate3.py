"""Validate the previously missed F138 after ordinary queue teaching. Rebuild offline."""

from coach import D, ROOT, old, shadow, read, digest
import os
import sys
import shutil
from pathlib import Path
from unittest.mock import patch
from inkling import save_report
from moc_ram import RamAdmissions
import moc_interval_induction as m
import moc_interval_binding as b

sys.path.insert(0, str(D.parent / "coaching"))
sys.path.insert(0, str(D.parent.parent))
from nominate2 import group, decisions, filemap
from measure import charges


def cases(prompt):
    everything = group()
    for triple in (
        (80, 26, 31),
        (75, 28, 33),
        (71, 35, 35),
        (92, 22, 13),
        (53, 10, 27),
    ):
        a, s, t = triple
        val = len(set(range(a)) - set(range(s)) - set(range(s, s + t)))
        everything.append(
            (
                m.substitute(prompt, triple),
                str(val) + " minute" + ("s" if val != 1 else ""),
            )
        )
    for triple in ((80, 40, 40), (80, 45, 43), (80, 26, 0)):
        everything.append((m.substitute(prompt, triple), None))
    for a, c in (
        ("off the field", "on the field"),
        ("sat out", "was injured and could not return"),
        ("another 31", "a total of 31"),
        ("31 minutes", "31 seconds"),
        ("31 minutes", "31 minutes twice"),
        ("did Nina", "did Bruno"),
    ):
        assert a in prompt
        everything.append((prompt.replace(a, c), None))
    return everything


def main(mode):
    assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
    proof = read(D / "worker.json")
    assert (
        proof["decision"] == "admitted"
        and proof["teacher_id"] == read(D / "answer.json")["native"]["id"]
    )
    pre, candidate = RamAdmissions(old), RamAdmissions(shadow)
    prior, present = filemap(pre), filemap(candidate)
    delta = {k: v for k, v in present.items() if k not in prior}
    assert prior | delta == present
    touched = dict(delta)
    delta = {k:v for k,v in touched.items() if k==proof['contract_id']+'.apm' or k.endswith(".acl")}
    other = {k:v for k,v in touched.items() if k not in delta}
    assert len(delta)==2, delta
    import json
    from moc_ram import Packed
    for file in other:
        p=candidate.path/file
        row=Packed.read(p,bytes.fromhex(p.stem))
        data=json.loads(row.contract)
        assert data["operation"] in ("certify_count_relations","compose_count_predicates")
    # Unrelated count-bank generations produced by the other queued review
    # are retained in the worker snapshot, never in this isolated release.
    signatures = {Path(v.__file__).name: digest(Path(v.__file__)) for v in (m, b)}
    tests = cases(proof["prompt"])
    native = {p.stem: read(p) for p in sorted((D / "native").glob("*.json"))}
    setup = read(D / "legacy-receipt.json")["id"]
    fg = {proof["teacher_id"]}
    background = set(native) - fg - {setup}
    assert all(x["route"] == "inkling" and x["id"] == i for i, x in native.items())
    cost = {
        name: charges(idx, native)
        for name, idx in dict(
            total=set(native), setup={setup}, foreground=fg, background=background
        ).items()
    }
    evidence_files = {p.name: digest(p) for p in (D / "evidence").glob("*.json")}
    summary = dict(code=signatures, cost=cost, fields=delta, excluded_count_models=other, evidence=evidence_files)

    def report(label, source, final):
        results = decisions(final, tests)
        save_report(
            D / (label + ".json"),
            dict(
                summary=summary,
                results=results,
                candidate=str(final.path),
                memory_before=source.measure(),
                memory_after=final.measure(),
            ),
        )
        print(label, len(results), cost["total"], final.measure()["resident_bytes"])

    if mode == "nominate":
        return report("nomination", pre, candidate)
    assert mode == "activate"
    assert read(D / "nomination.json")["summary"] == summary
    actual = Path.home() / ".local/state/anpm/pathways"
    before = ROOT / "F138-before"
    after = ROOT / "F138-after"
    shutil.copytree(actual, before)
    original, store = RamAdmissions(before), RamAdmissions(actual)
    start = filemap(original)
    assert start == filemap(store) and set(delta).isdisjoint(start)
    folder = m.teacher_directory(proof, store)
    folder.mkdir(parents=True, exist_ok=True)
    for name in evidence_files:
        src = D / "evidence" / name
        if not read(src).get("native"):
            continue
        target = folder / name
        if target.exists():
            assert digest(src) == digest(target)
        else:
            shutil.copyfile(src, target)
    with (
        patch("socket.socket.connect", side_effect=AssertionError("Network disabled")),
        patch(
            "moc_connected_teacher._complete",
            side_effect=AssertionError("Offline activation"),
        ),
    ):
        out = m.qualify(proof, store, proof["proposed_domain"])
    assert out["decision"] == "admitted" and filemap(store) == start | delta
    shutil.copytree(actual, after)
    dest = RamAdmissions(after)
    assert filemap(dest) == start | delta
    report("activation", original, dest)


if __name__ == "__main__":
    main(sys.argv[1])
