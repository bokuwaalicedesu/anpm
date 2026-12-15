"""Probe the two component reductions of public original 110 with the baseline store."""
import json
import os
from fractions import Fraction
from pathlib import Path
import shutil
import socket
import tempfile
from time import perf_counter

from inkling import save_report
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_ram import RamAdmissions

here = Path(__file__).resolve().parent
source = json.loads((here/'batch/row-110.json').read_bytes())
assert socket.if_nameindex() == [(1, 'lo')] and os.readlink('/proc/self/ns/net') != os.environ['PARENT_NET']
TEACHER_BLOCKED.set(True)
remaining_first = int(200 * (1-Fraction(2, 5)))
remaining_second = int(remaining_first * (1-Fraction(60, 100)))
requests = [(source['prompt'], remaining_second),
            ('A stock of 200 items loses 40%. How many items remain?', remaining_first),
            (f'A stock of {remaining_first} items loses 60%. How many items remain?', remaining_second),
            ('A tank held 200 litres and lost 40%. What remains?', remaining_first),
            (f'A tank held {remaining_first} litres and lost 60%. What remains?', remaining_second)]
with tempfile.TemporaryDirectory() as tmp:
    root = shutil.copytree(Path.home()/'.cache/anpm/study/2026-12-13-count-scope/before', Path(tmp)/'pathways')
    os.environ['ANPM_CHECKPOINT_DIR'] = str(root)
    store = RamAdmissions(root)
    observations = []
    for prompt, expected in requests:
        start = perf_counter()
        run = ask_moc(prompt, grounded=True, admissions_path=store, save=False)
        observations.append(dict(prompt=prompt, expected=expected, answer=run.get('answer'), route=run['route'],
                                 reason=run.get('reason'), ms=(perf_counter()-start)*1000))
save_report(here/'delivery-components.json', dict(native_answer=source['answer'], observations=observations,
            method='The investigator translated 2/5 to 40%, supplied the two subquestions and passed the intermediate value. The last two arms substitute a previously supported volume unit as an arithmetic diagnostic. Each call ran with the teacher disconnected.'))
print([(r['expected'], r['route'], r['answer']) for r in observations])
