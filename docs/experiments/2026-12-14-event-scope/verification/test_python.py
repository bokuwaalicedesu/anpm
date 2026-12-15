"""Run each test module in a clean Python process, as in previous study audits."""
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["PYTHONPATH"] = os.pathsep.join(str(Path(p).resolve()) for p in ("scripts", "tests"))
failures = []
total = 0
for module in sorted(Path("tests").glob("test_*.py")):
    run = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", module.name],
        capture_output=True,
        text=True,
    )
    output = run.stdout + run.stderr
    print(module.name, output, sep="\n", flush=True)
    counts = re.findall(r"^Ran (\d+) tests? in ", output, re.M)
    if counts:
        total += int(counts[-1])
    if not counts or run.returncode:
        failures.append(module.name)
print("Total", total, "failed modules", failures, flush=True)
sys.exit(bool(failures))
