"""Run the ordinary verifier for the queued source request under the common memory guard."""

import time, os
from source import D, S
import moc_router_cycle as cycle

assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
target = S / "train"
os.environ.update(
    ANPM_ROUTER_TEACHING="manual", ANPM_AUTO_SLEEP="off", ANPM_ROUTER_BATCH_SIZE="1"
)
feed = cycle._read(D / "source.json")["request"]["router_feedback"]["id"]
tic = time.perf_counter()
result = cycle.drain(target)
print(result, flush=True)
f = target / cycle.FOLDER / "done" / (feed + ".json")
assert f.exists(), str(f)
receipt = cycle._read(f)
cycle._save(
    D / "worker.json",
    dict(feedback=receipt, wall_ms=(time.perf_counter() - tic) * 1000),
)
print(receipt["decision"], receipt["reason"], flush=True)
