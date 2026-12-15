"""Run each unittest module in a fresh interpreter and keep all output."""
import re
from pathlib import Path
import subprocess
import sys

failures = []
tests = skips = 0
files = sorted(Path("tests").glob("test_*.py"))
with open(sys.argv[1], "w") as log:
    for f in files:
        proc = subprocess.run([sys.executable, "-m", "unittest", "tests."+f.stem],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(f.name, proc.stdout, file=log, flush=True)
        counts = re.findall(r"^Ran (\d+) tests?", proc.stdout, re.M)
        tests += sum(map(int, counts))
        skips += sum(map(int, re.findall(r'skipped=(\d+)', proc.stdout)))
        if proc.returncode or not counts:
            failures.append((f.name, proc.returncode))
    print(f'modules={len(files)} tests={tests} skips={skips} failed_modules={failures}', file=log)
sys.exit(bool(failures))
