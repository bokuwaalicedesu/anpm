from pathlib import Path
from moc_purchase_curriculum import acquire
from moc_ram import RamAdmissions
from inkling import save_report
root=Path(__file__).resolve().parent
rows=acquire(RamAdmissions(Path.home()/".local/state/anpm/pathways"))
save_report(root/"auxiliary-lessons.json",rows)
print(len(rows),"verified full lessons")
