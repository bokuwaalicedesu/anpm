from pathlib import Path
import sys
from moc_admission import ram_admission_store
from moc_purchase_denominations import acquire
from moc_router_cycle import _save
from moc_training_supervisor import supervise
root=Path(__file__).resolve().parent
if len(sys.argv)==1:
    raise SystemExit(supervise([sys.executable,__file__,"work"],root/"currency-ram.json"))
_save(root/"currencies.json",acquire(ram_admission_store()))
