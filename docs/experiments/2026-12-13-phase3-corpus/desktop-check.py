"""Open the actual corpus study in WSLg and verify the prepared/learned distinction."""
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch
import json

from path_desktop import Desktop
from moc_admission import ram_admission_store
from moc_evidence import manifest
HERE=Path(__file__).resolve().parent
spec=spec_from_file_location('study_capture',HERE.parent/'2026-12-12-scene-router-transfer/verify-native-memory.py')
screen=module_from_spec(spec);spec.loader.exec_module(screen)
study=manifest(HERE/'desktop-study.json')
assert all((HERE/n).is_file() for n in study.sources)
assert study.iteration=='corpus-preparation' and not study.pairs
assert any(m['label']=='Inkling teaching' and m['value']=='0' for m in study.metrics)
splits={r['name']:r['details']['verified'] for r in study.cases if r['group']=='Preparation by split'}
assert splits=={'train':2031525,'validation':20738,'test':20787}
out=HERE/'native';out.mkdir(exist_ok=True)
root=tk.Tk();errors=[]
root.report_callback_exception=lambda k,e,t:errors.append(str(e))
def draw():
    t=tk.BooleanVar(root);root.after(80,t.set,True);root.wait_variable(t);root.update();assert not errors,errors
try:
    with TemporaryDirectory() as scratch,patch('path_desktop.admission_store',return_value=ram_admission_store(scratch)):
        app=Desktop(root,history=lambda:[])
        app.open_page('Experiments');draw();ui=app.research
        ui.iteration.current(ui.iteration_ids.index('corpus-preparation'));ui.choose_iteration(preferred=study.title);draw()
        assert ui.current.folder==HERE
        for section in ('Overview','Measurements','Cases'):
            ui.select_section(section);draw();screen.capture(root,out/(section.lower()+'.png'),min_colors=8)
        (out/'verified.json').write_text(json.dumps(dict(study=study.title,split_counts=splits,teaching_calls=0,views=['Overview','Measurements','Cases'],
                   metrics=len(study.metrics),source_and_split_rows=len(study.cases),callback_errors=errors),indent=2)+'\n')
finally:root.destroy()
