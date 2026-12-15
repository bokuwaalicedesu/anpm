"""Check that the repair and its before/after traces are available in the actual desktop."""
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import tkinter as tk
from view import HERE,FIX,read,write
from moc_admission import ram_admission_store
from moc_evidence import manifest
from path_desktop import Desktop
src=FIX.parents[2]/'2026-12-12-scene-router-transfer'/'verify-native-memory.py'
spec=spec_from_file_location('x_capture',src);sc=module_from_spec(spec);spec.loader.exec_module(sc)
study=manifest(FIX/'desktop-study.json');assert all((FIX/path).is_file() for path in study.sources)
out=HERE/'native';out.mkdir(exist_ok=True)
root=tk.Tk();errors=[]
root.report_callback_exception=lambda k,e,t:errors.append(str(e))
def flush():
    latch=tk.BooleanVar(root);root.after(85,latch.set,True);root.wait_variable(latch);root.update();assert not errors,errors
try:
    with TemporaryDirectory() as tmp,patch('path_desktop.admission_store',return_value=ram_admission_store(tmp)):
        app=Desktop(root,history=lambda:[])
        app.open_page('Experiments');flush()
        ui=app.research
        ui.iteration.current(ui.iteration_ids.index('topic-distillation'));ui.choose_iteration(preferred=study.title);flush()
        assert ui.current.folder==FIX
        ui.select_section('Overview');flush();sc.capture(root,out/'overview.png',min_colors=8)
        ui.select_section('Paired timings');flush()
        assert len(ui.pair_table.get_children())==14
        i=str(next(i for i,p in enumerate(ui.current.pairs) if p['id']=='velnit-K1'))
        ui.pair_table.selection_set(i);ui.pair_table.see(i);ui.select_pair();flush()
        texts=[v.get('1.0','end-1c') for v in ui.pair_answers]
        assert 'Deferred' in texts[0] and '$27.06' in texts[1]
        sc.capture(root,out/'fresh-transfer.png',min_colors=8)
        assert any(c['name']=='personal-readback' and c['correct'] for c in study.cases)
        write(out/'verified.json',dict(study=study.title,pairs=len(study.pairs),cases=len(study.cases),callback_errors=errors,verified_text=texts,personal_readback=True))
finally:root.destroy()
