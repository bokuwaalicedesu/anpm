"""Run the repository's unittest modules in isolation and retain their complete output."""
from pathlib import Path
import re
import subprocess
import sys


def main():
    total = 0
    failures = []
    for path in sorted(Path("tests").glob("test_*.py")):
        run = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", path.name],
            capture_output=True, text=True,
        )
        report = run.stdout + run.stderr
        print(path.name, report, sep="\n", flush=True)
        count = re.search(r"Ran (\d+) tests?", report)
        if count:
            total += int(count[1])
        if run.returncode or not count:
            failures.append(path.name)
    print("Total", total, "failed modules", failures)
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
