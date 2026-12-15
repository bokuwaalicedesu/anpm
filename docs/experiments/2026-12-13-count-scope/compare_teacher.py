"""Repeat a bypass control on the first coached source. This is a post-evaluation measurement only."""
import json
import os
from pathlib import Path
from time import perf_counter
from inkling import save_report
from moc_client import native_control, clock_value

here = Path(__file__).resolve().parent
if os.environ.get('ANPM_RAM_SUPERVISOR_PID') != str(os.getppid()):
    raise SystemExit('Use the RAM supervisor')
row = json.loads((here/'serving-readback.json').read_bytes())['development'][0]
prompt = row['prompt']
arms = []
for label in ('warm-up', 'measured repeat'):
    start = perf_counter()
    run = native_control(prompt, clock_value(None), general_text=True)
    elapsed = (perf_counter()-start)*1000
    arms.append(dict(label=label, wall_ms=elapsed, native=run))
    save_report(here/'bypass-repeat.json', dict(case=row['case'], prompt=prompt, expected=row['expected'],
                local=row, teacher=arms, method='ANPM bypassed for both calls. First call warms the endpoint. Second is the measured control. Native cache statistics are in each receipt. These calls were not routed through the teaching queue.'))
    print(label, round(elapsed,2), run.get('answer'), flush=True)
