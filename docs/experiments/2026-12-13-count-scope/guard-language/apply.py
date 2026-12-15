"""Check the same native drafts on concrete two-place applications after the abstract check."""
import os,sys
from collections import Counter
from pathlib import Path
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[2].parent/"scripts"))
from moc_count_guard_language import acquire
if os.environ.get("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise SystemExit("Run via with-training-ram.py.")
print(Counter(row['guard'] for row in acquire(here)),flush=True)
