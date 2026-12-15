"""Invoke the real Render Image UI, its example menu and subprocess on the personal store."""
from hashlib import sha256
from pathlib import Path
import json
import sys
import time
import tkinter as tk

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_desktop import CompositionView
from moc_scene_desktop import read_receipt
from path_native_client import STATE


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def records(store):
    return {p.name:fingerprint(p) for pat in ("*.apm","scene-pathways-v1/*.bin") for p in store.glob(pat)}


def descend(widget):
    for child in widget.winfo_children():
        yield child
        yield from descend(child)


def main(store,condition):
    initial=records(store)
    artifacts=HERE/"desktop-dialog-runs"/condition
    window=tk.Tk()
    window.withdraw()
    evidence={"store":str(store),"condition":condition,"source":"native CompositionView.Render image and SceneDialog.Render PNG",
              "cases":[],"initial_packed_scene_records":len(list((store/"scene-pathways-v1").glob("*.bin")))}
    view=CompositionView(window,history=lambda:[],scene_store=store,scene_run_root=artifacts)
    try:
        view.render_image.invoke()
        dialog=view.scene_dialog
        dialog.window.withdraw()
        dialog.mode.set("ANPM only")
        example="Green ring · different wording"
        menu=next(w for w in descend(dialog.window) if isinstance(w,tk.Menu) and w.index("end") is not None and any(
                  w.entrycget(i,"label")==example for i in range(w.index("end")+1)))
        menu.invoke(example)
        panel=json.loads((HERE.parents[0]/"2026-12-12-scene-pathways/panel.json").read_text())["cases"]
        cases=[next(c for c in panel if c["id"]=="reworded")]
        if condition=="personal":
            cases.append(next(c for c in panel if c["id"]=="layout"))
            cases.append(next(c for c in json.loads((HERE/"heldout/panel.json").read_text())["cases"] if c["id"]=="p6"))
        for idx,case in enumerate(cases):
            if idx:
                dialog.set_prompt(case["prompt"])
            assert dialog.prompt.get("1.0","end-1c")==case["prompt"]
            dialog.generate.invoke()
            job=dialog.process
            assert job is not None
            deadline=time.monotonic()+35
            while dialog.process is not None and time.monotonic()<deadline:
                window.update()
                time.sleep(.025)
            assert dialog.process is None
            window.update()
            receipt=read_receipt(dialog.folder,"inference.json")
            pane=dialog.details.get("1.0","end-1c")
            png=dialog.folder/"scene.png"
            row={"case":case["id"], "mode":dialog.mode.get(),"exit_code":job.returncode,"ui_status":dialog.status.get(),
                 "inspector":pane,"assets":str(dialog.folder.relative_to(HERE)),"png_sha256":fingerprint(png) if png.is_file() else None,
                 "route":receipt.get("route"),"graph_id":(receipt.get("scene") or {}).get("graph_id"),
                 "positions":[receipt.get("prompt_positions"),receipt.get("decode_positions")],
                 "teacher_request_id":receipt.get("teacher_request_id"),"preview":[dialog.photo.width(),dialog.photo.height()] if dialog.photo else None,
                 "request_id":receipt.get("request_id"),"generation_ms":receipt.get("wall_ms"),"expected_digest":None}
            evidence["cases"].append(row)
            assert row["positions"]==[0,0] and row["teacher_request_id"] is None and "0 / 0" in pane
            if idx==0:
                expected=(HERE/"runs/reworded")
                row["expected_digest"]=fingerprint(expected/"scene.png")
                oracle=read_receipt(expected,"inference.json")
                assert row["ui_status"]=="Rendered PNG" and row["exit_code"]==0 and row["preview"]
                row["matches_single_source_study"]=(row["png_sha256"]==row["expected_digest"] and row["graph_id"]==oracle["scene"]["graph_id"])
                if condition=="personal":
                    replay=HERE.parent/"2026-12-12-scene-pathways/runs/reworded-recovered"
                    receipt=read_receipt(replay,"inference.json")
                    assert row["png_sha256"]==fingerprint(replay/"scene.png") and row["graph_id"]==receipt["scene"]["graph_id"]
                    assert row["graph_id"] in pane and "Admitted wording with named material inputs" in pane
                    assert not row["matches_single_source_study"]
                else:
                    assert row["matches_single_source_study"] and row["graph_id"] in pane
                    assert all(item in pane for item in ("How the wording matched","Same objects, placement, camera, shadow and background",
                        "Matched relationships","ring on floor","sphere in front of ring","sphere to the right of ring","sphere smaller than ring"))
                assert row["route"]=="ANPM only"
            else:
                assert row["ui_status"]=="ANPM deferred" and row["exit_code"]==2 and row["preview"] is None
                why="No admitted scene binds" if case["id"]=="layout" else "Several admitted scenes match"
                assert row["route"]=="ANPM deferred" and not png.exists() and why in pane
    finally:
        view.close()
        window.destroy()
        evidence["checkpoint_files_unchanged"]=(initial==records(store))
        name="native-personal-dialog.json" if condition=="personal" else "native-single-source-dialog.json"
        (HERE/name).write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n")
    assert evidence["checkpoint_files_unchanged"]
    print([(r["case"],r["exit_code"],r["ui_status"],r["png_sha256"]) for r in evidence["cases"]])


if __name__=="__main__":
    personal=STATE/"pathways"
    main(personal,"personal")
