"""Populate the teacher-bound persistent predicate vocabulary and retain the trial evidence."""
from pathlib import Path
import shutil
from moc_count_meaning_words import acquire, countercheck, VERSION
from moc_connected_teacher import teacher_configuration
from hashlib import sha256
import json
from moc_admission import ram_admission_store
p=Path(__file__).resolve().parent
identity=sha256(json.dumps(teacher_configuration(),sort_keys=True).encode()).hexdigest()
cache=ram_admission_store().path/'count-scope-evidence'/VERSION/identity
from moc_count_scope_teacher import reviewed_rows
words=countercheck(cache,reviewed_rows(ram_admission_store()),acquire(cache))
shutil.copytree(cache,p/'lexicon',dirs_exist_ok=True)
print({k:len(v) for k,v in words.items()}, flush=True)
