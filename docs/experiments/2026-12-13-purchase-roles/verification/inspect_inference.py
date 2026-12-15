from pathlib import Path
import json
import sys
import tkinter as tk
from importlib.util import module_from_spec, spec_from_file_location
from moc_desktop import CompositionView

here=Path(__file__).resolve().parent
label=sys.argv[1]
sample=json.loads((here.parent/'evaluation'/'historical'/(label+'.json')).read_bytes())['rows'][0]
stages=sample['stages']
pos=next(i for i,s in enumerate(stages) if s['name']=='purchase_roles')
ui=tk.Tk()
ui.title("ANPM · Purchase ownership trace")
ui.geometry('1260x830+0+0')
view=CompositionView(ui, history=lambda: [])
run=dict(id='receipt-inspector',prompt=sample['case']['prompt'],route=sample['route'],answer=sample['answer'],
         elapsed_ms=sample['ms'],stages=stages,variant=sample['variant'],foreground_teacher_calls=[],
         prompt_rows=sample['prompt_rows'],decode_rows=sample['decode_rows'])
view.display(run)
view.go_stage(pos)
ui.update()
text=view.detail.get('1.0','end')
assert all(s in text for s in ('Item with a stated price','tea packet','mug','$9.00','Evidence in the prompt')),text
spec=spec_from_file_location('capture_x11', here.parents[1]/'2026-12-12-scene-router-transfer/verify-native-memory.py')
cap=module_from_spec(spec)
spec.loader.exec_module(cap)
gate=tk.BooleanVar(ui)
ui.after(130,gate.set,True)
ui.wait_variable(gate)
cap.capture(ui,here/'live-role-inspector.png',min_colors=8)
ui.destroy()
