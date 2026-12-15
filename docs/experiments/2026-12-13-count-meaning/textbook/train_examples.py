from pathlib import Path
from moc_count_math_language import acquire_examples
from moc_ram import RamAdmissions
from inkling import save_report
d=Path(__file__).resolve().parent
store=RamAdmissions(Path.home()/'.local/state/anpm/pathways')
v=acquire_examples(store)
save_report(d/'examples.json',v)
print({c:list(forms) for c,forms in v.items()})
