from pathlib import Path
from moc_count_math_language import acquire_vocabulary
from moc_ram import RamAdmissions
from inkling import save_report
d=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
v=acquire_vocabulary(store)
save_report(d/'terms.json',v)
print({c:list(forms) for c,forms in v.items()})
