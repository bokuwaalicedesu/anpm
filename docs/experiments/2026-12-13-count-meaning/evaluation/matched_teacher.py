"""Warm native teacher-only control. The ordinary teaching queue is bypassed."""
import argparse,json,os,sys
from pathlib import Path
from time import perf_counter
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]/'scripts'))
from inkling import save_report
from moc_client import native_control,clock_value
from moc_repeated_choices import conclusion
if os.environ.get('ANPM_RAM_SUPERVISOR_PID')!=str(os.getppid()):raise SystemExit('Use RAM supervisor.')
ap=argparse.ArgumentParser();ap.add_argument('--historical',action='store_true');ap.add_argument('--comparison',choices=['matched','reserve','interpolation','textbook','everyday','mixed'],default='matched');args=ap.parse_args()
prefix='historical' if args.historical else args.comparison
case=json.loads((here/f'{prefix}-local.json').read_bytes())['case'];dest=here/f'{prefix}-teacher.json'
rows=json.loads(dest.read_bytes())['rows'] if dest.exists() else []
for name in ['warm-up','measured repeat']:
    if any(r['label']==name for r in rows):continue
    t=perf_counter();run=native_control(case['prompt'],clock_value(None),general_text=True)
    ms=(perf_counter()-t)*1000
    rows.append(dict(label=name,wall_ms=ms,run=run,parsed_conclusion=conclusion(run.get('answer',''))))
    save_report(dest,dict(case=case,rows=rows,selection='First correct transfer as selected by matched_local.py after scoring. Each teacher control bypasses ANPM. Report the second native request and the median of five subsequent local calls after a local warm-up.'))
    print(name,ms,run.get('answer',''),flush=True)
