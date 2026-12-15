from pathlib import Path
from inkling import save_report
from moc_purchase_variation import vary
from moc_ram import RamAdmissions
here=Path(__file__).resolve().parent
out=vary(RamAdmissions(Path.home()/'.local/state/anpm/pathways'))
save_report(here/'variations.json',out)
print(len(out),'verified narrative constructions',flush=True)
