"""Check that each published study and its paired evidence render on the real WSLg desktop."""
from importlib.util import module_from_spec, spec_from_file_location
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch

from publish import ARCH, HERE, STUDY, read, write
from moc_admission import ram_admission_store
from moc_evidence import manifest
from path_desktop import Desktop

module = spec_from_file_location("capture_native",STUDY.parent/"2026-12-12-scene-router-transfer/verify-native-memory.py")
capture_module = module_from_spec(module)
module.loader.exec_module(capture_module)


def main():
    import sys
    roots={"fresh":STUDY,"training":HERE/"originals","online":HERE/"online","batching":STUDY/"batching","limits":HERE/"limits","recovery":HERE/"recovery","targeted":STUDY/"targeted"}
    root=tk.Tk()
    errors=[]
    root.report_callback_exception=lambda typ,exc,trace:errors.append(str(exc))
    def draw():
        latch=tk.BooleanVar(root)
        root.after(100,latch.set,True)
        root.wait_variable(latch)
        root.update()
        assert not errors,errors
    native=HERE/"native"
    native.mkdir(exist_ok=True)
    reports={}
    try:
        with TemporaryDirectory() as temp,patch("path_desktop.admission_store",return_value=ram_admission_store(temp)):
            desktop=Desktop(root,history=lambda:[])
            desktop.open_page("Experiments")
            draw()
            ui=desktop.research
            for key in sys.argv[1:] or roots:
                folder=roots[key]
                study=manifest(folder/"desktop-study.json")
                assert all((folder/name).is_file() for name in study.sources),study.sources
                ui.iteration.current(ui.iteration_ids.index(ARCH))
                ui.choose_iteration(preferred=study.title)
                draw()
                assert ui.current.folder==folder
                ui.select_section("Overview")
                draw()
                capture_module.capture(root,native/(key+"-overview.png"),min_colors=8)
                ui.select_section("Paired timings")
                draw()
                assert len(ui.pair_table.get_children())==len(study.pairs)
                for case in (["F03","S1"] if key=="fresh" else [study.pairs[0]["id"]]):
                    index=str(next(i for i,r in enumerate(study.pairs) if r["id"]==case))
                    ui.pair_table.selection_set(index)
                    ui.pair_table.see(index)
                    ui.select_pair()
                    draw()
                    fields=[v.get("1.0","end-1c") for v in ui.pair_answers]
                    assert all(fields) and ui.pair_prompt.cget("text")
                    if case=="S1":assert all("$21.00" in v for v in fields),fields
                    capture_module.capture(root,native/(key+"-"+case+".png"),min_colors=8)
                reports[key]=dict(title=study.title,rows=len(study.pairs),checks="Opened native selector, overview, paired timings, prompt and both answer panels")
    finally:
        root.destroy()
    prior=native/"verified.json"
    verified=read(prior) if prior.exists() else {}
    write(prior,verified|reports)
    print(reports)


if __name__=="__main__":
    main()
