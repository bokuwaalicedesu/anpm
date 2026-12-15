"""Open the deployed record in both native Memory views and select its shared operand."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch

from moc_admission import ram_admission_store
from path_desktop import Desktop
from verify_desktop import cap

HERE=Path(__file__).resolve().parent


def main():
    os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    root=tk.Tk()
    root.geometry("1280x850+20+20")
    errors=[]
    root.report_callback_exception=lambda t,e,tr: errors.append(str(e))
    def settle():
        v=tk.BooleanVar(root)
        root.after(75,v.set,True)
        root.wait_variable(v)
        root.update_idletasks()
        assert not errors,errors
    out={}
    with TemporaryDirectory() as tmp:
        src=Path.home()/".local/state/anpm/pathways"
        snapshot=Path(tmp)/"after"
        shutil.copytree(src,snapshot)
        with patch("path_desktop.admission_store",return_value=ram_admission_store(snapshot)):
            try:
                app=Desktop(root,history=lambda:[])
                app.open_page("Memory")
                settle()
                ui=app.memory
                rec=next(x for x in ui.full_projection.records if x.contract.get("domain")=="basic_economics")
                ui.focus_path.set(rec.title)
                ui.focus_path.event_generate("<<ComboboxSelected>>")
                settle()
                for mode in ("2D","3D"):
                    ui.set_mode(mode)
                    ui.reset_camera()
                    settle()
                    edge,=ui.canvas.find_withtag("shared-operand")
                    tags=ui.canvas.gettags(edge)
                    assert ui.pick_edge(tags)
                    settle()
                    wire=ui.projection.decoded_edges[ui.selected_edge]
                    assert wire["kind"]=="shared" and wire["producer_offset"]==2
                    text=ui.details.get("1.0","end-1c")
                    assert "Multiply" in text and "Add" in text and "byte 2" in text
                    out[mode]=dict(node_role=ui.selected_edge[-1],wire=wire,readout=text,
                                   window=cap.capture(root,HERE/("memory-"+mode.lower()+".png")))
                (HERE/"memory-check.json").write_text(json.dumps(out,indent=2)+"\n")
            finally:
                root.destroy()
if __name__=="__main__": main()
