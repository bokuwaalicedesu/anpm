"""Check that the count-model renewal preserves performance on historical probes."""

import gzip
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from hashlib import sha256
from pathlib import Path

from moc_ram import RamAdmissions
from moc_ram_guard import require_headroom


HERE = Path(__file__).resolve().parent
FOLDER = HERE / "renewal"
PRIOR = HERE.parents[1] / "2026-12-13-count-meaning"


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def keep(path, value):
    if path.exists():
        assert read(path) == value, path
    else:
        assert "--verify" not in sys.argv
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def panel():
    files = sorted(PRIOR.glob("evaluation/**/panel.json"))
    files.append(PRIOR / "verification/constraints/veto.json")
    questions = []
    for document in files:
        rows = read(document)
        rows = rows["rows"] if isinstance(rows, dict) else rows
        questions.extend(
            {"id": document.parent.name + "-" + r["id"], "prompt": r["prompt"]}
            for r in rows
        )
    assert len({r["id"] for r in questions}) == len(questions)
    keep(FOLDER / "panel.json", questions)
    return {str(f.relative_to(PRIOR)): digest(f) for f in files}


def audit(name, folder):
    target = FOLDER / (name + ".json.gz")
    if not target.exists():
        assert "--verify" not in sys.argv
        require_headroom()
        with tempfile.TemporaryDirectory() as scratch:
            output = Path(scratch) / "out.json"
            env = os.environ.copy()
            env.update(PARENT_NET=os.readlink("/proc/self/ns/net"), ANPM_SLEEP_GENERATIONS="off")
            subprocess.run(
                ["unshare", "-Urn", "--", sys.executable, "scripts/probe-phase3-batch.py",
                 FOLDER / "panel.json", folder, output],
                env=env, check=True,
            )
            target.write_bytes(gzip.compress(output.read_bytes()))
    raw = json.loads(gzip.decompress(target.read_bytes()))
    assert raw["store"] == str(folder) and raw["panel_sha256"] == digest(FOLDER / "panel.json")
    assert not raw["socket_attempts"] and raw["network_namespace"]
    assert [r["case"] for r in raw["rows"]] == read(FOLDER / "panel.json")
    output = {}
    for r in raw["rows"]:
        assert r["status"] in ("local", "deferred") and not r["prompt_rows"] and not r["decode_rows"]
        output[r["case"]["id"]] = {k: r[k] for k in ("status", "answer", "variant")}
    return output


def main():
    FOLDER.mkdir(exist_ok=True)
    manifest = panel()
    before, after = [read(HERE / "194-201" / f"checkpoint-{stage}.json") for stage in ("before", "after")]
    assert before["apm"].items() <= after["apm"].items()
    changed = sorted(set(after["apm"]) - set(before["apm"]))
    assert len(changed) == 2
    stored = {}
    store = RamAdmissions(Path(after["snapshot"]))
    for name in changed:
        record = store.lookup_id(name[:-4])
        data = store.inspect_packed(record["contract"]).program
        stored[name] = dict(contract=record["contract"], packed_bytes=len(data),
                            sha256=sha256(data).hexdigest(), evidence=record["provenance"])
    counts = dict()
    results = []
    for phase, capture in (("before", before), ("after", after)):
        folder = Path(capture["snapshot"])
        assert {f.name: digest(f) for f in folder.glob("*.apm")} == capture["apm"]
        tested = audit(phase, folder)
        counts[phase] = dict(Counter(e["status"] for e in tested.values()))
        results.append(tested)
    old, new = results
    assert old.keys() == new.keys()
    changes = {key: {"before": old[key], "after": new[key]} for key in old if old[key] != new[key]}
    result = dict(manifest=manifest, attempts=len(new), counts=counts, added=stored, differences=changes,
                  sockets=0, positions=0, teacher_calls=0)
    keep(FOLDER / "summary.json", result)
    print(len(new), len(changes), counts, len(stored))


if __name__ == "__main__":
    main()
