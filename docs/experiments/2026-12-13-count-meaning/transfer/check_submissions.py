from pathlib import Path
from moc_count_goal_verbs import confirm_submissions
from moc_admission import ram_admission_store
from moc_router_cycle import _save
s=ram_admission_store();_save(Path(__file__).resolve().parent/'submission-verbs.json',confirm_submissions(s))
