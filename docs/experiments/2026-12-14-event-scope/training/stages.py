from pathlib import Path
from moc_event_teacher import propose,lesson_folder
from moc_event_paraphrases import stage_forms,folder_for
from moc_ram import RamAdmissions
from source import PROMPT,S
import os
assert os.getenv("ANPM_RAM_SUPERVISOR_PID")==str(os.getppid())
folder=lesson_folder(RamAdmissions(S/"augmented"),PROMPT)
print(stage_forms(folder_for(folder)))
