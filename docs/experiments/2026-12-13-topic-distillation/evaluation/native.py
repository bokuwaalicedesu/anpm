"""Verify real WSLg desktop rendering for both phases, two route outcomes and all pair rows."""
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch

from publish import HERE,STUDY,read,write
from moc_admission import ram_admission_store
from moc_evidence import manifest
from path_desktop import Desktop

capture_module=STUDY.parent/'2026-12-12-scene-router-transfer'/'verify-native-memory.py'
spec=spec_from_file_location('capture_study_native',capture_module)
screen=module_from_spec(spec)
spec.loader.exec_module(screen)

def run():
    native=HERE/'native'
    native.mkdir(exist_ok=True)
    study=manifest(STUDY/'desktop-study.json')
    expected=len(read(HERE/'panel.json'))
    assert len(study.pairs)==expected
    assert all((STUDY/p).is_file() for p in study.sources)
    root=tk.Tk()
    errors=[]
    root.report_callback_exception=lambda k,e,t:errors.append(str(e))
    def draw():
        latch=tk.BooleanVar(root)
        root.after(70,latch.set,True)
        root.wait_variable(latch)
        root.update()
        assert not errors,errors
    try:
        with TemporaryDirectory() as temp,patch("path_desktop.admission_store",return_value=ram_admission_store(temp)):
            app=Desktop(root,history=lambda:[])
            app.open_page('Experiments')
            draw()
            ui=app.research
            ui.iteration.current(ui.iteration_ids.index('topic-distillation'))
            ui.choose_iteration(preferred=study.title)
            draw()
            assert ui.current.folder==STUDY
            ui.select_section('Overview')
            draw()
            screen.capture(root,native/'overview.png',min_colors=8)
            ui.select_section('Paired timings')
            draw()
            assert len(ui.pair_table.get_children())==expected
            verified={}
            for identifier in ('P5','F1','S1'):
                i=str(next(i for i,r in enumerate(ui.current.pairs) if r['id']==identifier))
                ui.pair_table.selection_set(i)
                ui.pair_table.see(i)
                ui.select_pair()
                draw()
                texts=[v.get('1.0','end-1c') for v in ui.pair_answers]
                assert all(texts),texts
                if identifier=='S1':assert 'strip' in texts[1].lower(),texts
                if identifier=='P5':
                    result=study.pairs[int(i)]['candidate']['grade']
                    if result=='Correct price':assert '$56.00' in texts[1]
                screen.capture(root,native/(identifier+'.png'),min_colors=8)
                verified[identifier]=texts
            phase2=manifest(STUDY/'phase2'/'desktop-study.json')
            ui.choose_iteration(preferred=phase2.title)
            draw()
            assert ui.current.folder==STUDY/'phase2'
            ui.select_section('Overview')
            draw()
            screen.capture(root,native/'phase2.png',min_colors=8)
            write(native/'verified.json',dict(study=study.title,phase2=phase2.title,phase1_pairs=expected,
                  phase2_pairs=len(phase2.pairs),case_outcomes=verified,callback_errors=errors))
    finally:root.destroy()

if __name__=='__main__':
    run()
