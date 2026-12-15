"""Follow the actual Render image → Memory control in the WSLg application."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk

STUDY = Path(__file__).resolve().parent
sys.path.insert(0, str(STUDY.parents[2] / 'scripts'))
from path_desktop import Desktop

def main():
    original = json.loads((STUDY / 'runs/cold/learning.json').read_text())['graph_id']
    root = tk.Tk()
    root.withdraw()
    app = Desktop(root, history=lambda: [])
    with TemporaryDirectory() as temp:
        try:
            app.composition.scene_run_root = Path(temp)
            dialog = app.composition.open_scene()
            dialog.set_prompt(dialog.choices['Studio still life'])
            dialog.mode.set('ANPM only')
            dialog.generate.invoke()
            limit = time.monotonic() + 60
            while dialog.process is not None and time.monotonic() < limit:
                root.update()
                time.sleep(0.025)
            assert dialog.process is None and dialog.status.get() == 'Rendered PNG'
            receipt = json.loads((dialog.folder / 'inference.json').read_text())
            assert receipt['scene']['graph_id'] == original and dialog.result_graph == original
            assert receipt['prompt_positions'] == receipt['decode_positions'] == 0
            assert str(dialog.inspect_graph.cget('state')) == 'normal'
            dialog.inspect_graph.invoke()
            root.update()
            memory = app.memory
            assert dialog.window.state() == 'withdrawn' and app.current_page == 'Memory'
            assert len(memory.projection.records) == 1
            record = memory.projection.records[0]
            assert record.scene['id'] == original
            assert len(record.scene['nodes']) == 51 and len(record.scene['edges']) == 83
            evidence = dict(mode=receipt['mode'], opened_page=app.current_page,
                            clicked=dialog.inspect_graph.cget('text'), selected_graph=original,
                            selection=memory.focus_path.get(), nodes=51, connections=83,
                            prompt_positions=receipt['prompt_positions'], decode_positions=receipt['decode_positions'])
            (STUDY/'render-to-memory.json').write_text(json.dumps(evidence,indent=2)+'\n')
            print(evidence)
        finally:
            app.close()

if __name__ == '__main__':
    main()
