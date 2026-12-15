from contextlib import ExitStack
from unittest.mock import patch
from pathlib import Path
import json,os
from moc_admission import ram_admission_store
from moc_purchase_operator_lessons import acquire,folder
from moc_router_cycle import _save
d=Path(__file__).resolve().parent;store=ram_admission_store()
assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
with ExitStack() as stack:
 for f in ('moc_receipt_observations.request_teacher','moc_count_guard_language.request_teacher','moc_connected_teacher.request_teacher'):
    stack.enter_context(patch(f,side_effect=AssertionError('Unscheduled teacher call during freeze')))
 rows=acquire(store)
 _save(d/'qualified.json',rows);_save(d/'seal.json',json.loads((folder(store)/'complete.json').read_bytes()))
 print('bank',len(rows),{k:sum(x['role']==k for x in rows) for k in ('total','unit','goal')},flush=True)
