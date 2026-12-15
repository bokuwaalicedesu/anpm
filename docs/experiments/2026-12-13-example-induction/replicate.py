"""Freeze the final verifier, then train on the independent replication lesson with native Inkling."""
from hashlib import sha256
import json
import shutil
from time import perf_counter

from acquire import HERE, MANIFEST, PROJECT, api, save, serving

work = HERE / "replication"
files = (*MANIFEST, "moc_induced_grounding.py", "moc_induced_scope.py", "moc_induced_transfer.py")
frozen = work / "learner-freeze.json"
digests = {name: sha256((PROJECT / "scripts" / name).read_bytes()).hexdigest() for name in files}
if not frozen.exists():
    folder = work / "frozen-source"
    folder.mkdir(exist_ok=False)
    for name in files:
        shutil.copy2(PROJECT / "scripts" / name, folder / name)
    save(frozen, dict(files=digests, protocol="anpm.example-induction.v2", adapter="native", domain=[1,64],
                      study="Independent replication, exact same pricing router and program search"))
assert digests == json.loads(frozen.read_bytes())["files"]
lesson = (work / "lesson.txt").read_text().strip()
dst = work / "learned-store"
key = "inkling-final-transfer-03"
if not dst.exists():
    shutil.copytree(HERE / "qualification-store", dst)
with serving(dst, True) as url:
    start = perf_counter()
    result = api(url, "/discover", dict(lesson_id=key, lesson=lesson))
    elapsed = perf_counter() - start
    assert api(url, "/lessons/" + key) == result
save(work / "acquisition.json", dict(lesson=lesson, result=result, elapsed_ms=elapsed*1000, store=str(dst)))
print(result["status"], result.get("reason", result.get("program")), round(elapsed,3), flush=True)
