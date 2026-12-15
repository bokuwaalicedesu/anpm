from source import PROMPT, S
from moc_ram import RamAdmissions
from moc_event_teacher import lesson_folder, propose, propose_words
from moc_ram_guard import require_headroom
import os

assert os.getenv("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid())
require_headroom()
folder = lesson_folder(RamAdmissions(S / "train"), PROMPT)
folder.mkdir(parents=True, exist_ok=True)
plan = propose(folder, PROMPT)
print(plan, flush=True)
propose_words(folder, PROMPT, plan)
