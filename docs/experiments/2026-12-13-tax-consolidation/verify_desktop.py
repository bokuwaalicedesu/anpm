"""Drive the native experiment navigator and inspect its real drawing primitives."""
import os
import json
from pathlib import Path
import importlib.util
import tempfile
import tkinter as tk
from unittest.mock import patch

from moc_admission import ram_admission_store
from path_desktop import Desktop

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("window_capture",HERE.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py")
cap=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cap)


def all_children(widget):
    for child in widget.winfo_children():
        yield child
        yield from all_children(child)


def main():
    os.environ.update(ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off")
    root=tk.Tk()
    root.geometry("1280x850+20+20")
    errors=[]
    root.report_callback_exception=lambda t,e,trace: errors.append(str(e))
    def settle():
        v=tk.BooleanVar(root)
        root.after(80,v.set,True)
        root.wait_variable(v)
        root.update_idletasks()
        assert not errors,errors
    with tempfile.TemporaryDirectory() as tmp, patch("path_desktop.admission_store", return_value=ram_admission_store(Path(tmp)/"readout")):
        try:
            app=Desktop(root,history=lambda:[])
            app.open_page("Experiments")
            settle()
            ui=app.research
            ui.iteration.current(ui.iteration_ids.index("concept-first"))
            ui.choose_iteration(preferred="Consolidating a goods-tax calculation")
            settle()
            assert ui.current.folder==HERE
            ui.select_section("Compare layouts")
            settle()
            samples=[]
            for idx,slug in ((0,"deployed"),(2,"whole-tax-alternative")):
                ui.inspection_table.selection_set(str(idx))
                ui.select_inspection()
                settle()
                canvas=next(w for w in all_children(ui.inspection_detail) if isinstance(w,tk.Canvas))
                labels=[canvas.itemcget(item,"text") for item in canvas.find_all() if canvas.type(item)=="text"]
                refs=canvas.find_withtag("shared_operand")
                assert len(refs)==1 and "Subtotal × rate" in labels
                left,right=ui.current.inspection["rows"][idx]["receipt_graph"]
                assert left[1]["shared_operations"]==[]
                assert right[1]["shared_operations"]==(["Subtotal × rate"] if idx==0 else ["Divide by 10000"])
                if int(canvas["scrollregion"].split()[-1])>canvas.winfo_height():
                    canvas.yview_moveto(0)
                samples.append(dict(arm=right[0],reference=right[1]["shared_operations"],
                              visible_labels=labels,widget_pixels=cap.capture(root,HERE/(slug+".png"))))
            ui.select_section("Cases")
            settle()
            assert len(ui.current.cases)==36
            (HERE/"desktop-check.json").write_text(json.dumps(dict(layouts=samples,cases=len(ui.current.cases),errors=errors),indent=2)+"\n")
        finally:
            root.destroy()
if __name__=="__main__": main()
