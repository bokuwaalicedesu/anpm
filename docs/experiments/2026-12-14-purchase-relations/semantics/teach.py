from pathlib import Path
from collections import Counter
from moc_purchase_relation_teacher import acquire, directory
from moc_admission import ram_admission_store
from inkling import save_report
store=ram_admission_store()
model=acquire(store)
dest=Path(__file__).resolve().parent
save_report(dest/"lexicon.json",model)
(dest/"lexical-evidence.json").write_bytes((directory(store)/"lexical-evidence.json").read_bytes())
print(Counter(r[1] for r in model["lexicon"]))
