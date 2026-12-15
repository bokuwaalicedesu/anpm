"""Nominate via the real background qualifier, then activate the exact reviewed payload."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile
from moc_ram import RamAdmissions
from moc_receipt_role_teacher import qualify, teacher_folder
from moc_purchase_roles import _latest
from inkling import save_report

D = Path(__file__).resolve().parent
BASE = Path.home() / ".local/state/anpm/pathways"
CACHE = Path.home() / ".cache/anpm/study/2026-12-14-purchase-relations"


def work(store):
    # Overlay the real native answers after the receipt-only requalification
    # check. A shadow gets its own bank. Existing receipts cannot be replaced.
    source = D / "acquisition"
    verified = json.loads((source / "replayed.json").read_bytes())
    assert sha256((source / "qualified.json").read_bytes()).hexdigest() == verified["sha256"]
    for case in verified["sources"]:
        src = source / "work" / case["id"]
        target = teacher_folder(store) / case["source_id"]
        target.mkdir(parents=True, exist_ok=True)
        files = sorted(src.glob("*.json"), key=lambda f: (f.name == "qualified.json", f.name))
        for f in files:
            dest = target / f.name
            if dest.exists():
                assert f.read_bytes() == dest.read_bytes(), dest
            else:
                shutil.copyfile(f, dest)
    entries = [json.loads(p.read_bytes()) for p in teacher_folder(store).glob("*/qualified.json")]
    row = json.loads((D / "acquisition/work/RP01/qualified.json").read_bytes())
    seed = next(r for r in entries if r["source_id"] == row["source_id"])
    native = json.loads(
        (teacher_folder(store) / seed["source_id"] / "source-worked.json").read_bytes()
    )["native"]
    item = dict(
        prompt=seed["prompt"],
        teacher_id=native["id"],
        teacher_answer=native["answer"],
        teacher_finish=native["finish_reason"],
    )
    result = qualify(item, store, "basic_economics")
    assert result and result["decision"] in ("admitted", "verified"), result
    i, payload = _latest(store)
    record = json.loads(
        (store.path / "purchase-role-evidence" / f"qualification-{i}.json").read_bytes()
    )
    return dict(
        qualification=result,
        hash=sha256(payload.encode()).hexdigest(),
        generation=i,
        seeds=len(entries),
        sources=len(record["rows"]),
        qualification_controls=len(record["controls"]),
        source_ids=[r["source_id"] for r in record["rows"]],
    )


def main():
    mode, label = sys.argv[1:]
    target = CACHE / (label + "-candidate")
    report = D / "reader" / (label + "-production.json")
    if mode == "activate":
        nominated = json.loads(report.read_bytes())
        for file, expected in nominated["code"].items():
            assert sha256((D.parents[2] / "scripts" / file).read_bytes()).hexdigest() == expected, (
                file
            )
        observed = work(RamAdmissions(BASE))
        assert observed["hash"] == nominated["hash"], "Teacher data or code changed after nomination."
        save_report(D / "reader" / "activation.json", observed)
        print(observed["qualification"])
        return
    if mode != "nominate" or target.exists():
        raise SystemExit("Use a new nomination label.")
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        shadow = Path(tmp)
        for p in BASE.glob("*.apm"):
            shutil.copyfile(p, shadow / p.name)
        bank = shadow / "purchase-role-evidence"
        bank.mkdir()
        shutil.copytree(BASE / "purchase-role-evidence-v1", shadow / "purchase-role-evidence-v1")
        for p in (BASE / "purchase-role-evidence").iterdir():
            if p.is_dir():
                (bank / p.name).symlink_to(p, target_is_directory=True)
            elif p.name.startswith("qualification-") and p.suffix == ".json":
                shutil.copyfile(p, bank / p.name)
        result = work(RamAdmissions(shadow))
        target.mkdir()
        for p in shadow.glob("*.apm"):
            shutil.copyfile(p, target / p.name)
        q = target / "purchase-role-evidence"
        q.mkdir()
        for p in bank.glob("qualification-*.json"):
            shutil.copyfile(p, q / p.name)
        code = [
            *sorted((D.parents[2] / "scripts").glob("moc_purchase*.py")),
            *sorted((D.parents[2] / "scripts").glob("moc_receipt_role*.py")),
            D.parents[2] / "scripts/moc_client.py",
        ]
        result.update(
            candidate=str(target), code={p.name: sha256(p.read_bytes()).hexdigest() for p in code}
        )
        save_report(report, result)
        print(result["qualification"], "store", target)


if __name__ == "__main__":
    main()
