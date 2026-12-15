from pathlib import Path
from moc_count_math_language import written_marks
from moc_ram import RamAdmissions
from inkling import save_report
d=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
v=written_marks(store)
save_report(d/'marks.json',v)
print({c:list(forms) for c,forms in v.items()})
