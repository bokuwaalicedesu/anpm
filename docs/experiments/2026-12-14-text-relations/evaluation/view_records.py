"""Run the two seed examples offline and inspect their real stages and typed calls in Tk."""
from contextlib import ExitStack
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import sys
import shutil
import socket
import tkinter as tk

HERE=Path(__file__).resolve().parent
D=HERE.parent
ROOT=D.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
out=HERE/"native"
out.mkdir(exist_ok=True)
spec=spec_from_file_location("cap",D.parent/"2026-12-12-scene-router-transfer"/"verify-native-memory.py")
cap=module_from_spec(spec)
spec.loader.exec_module(cap)


def capture_native(copy, cases):
    from moc_conversation import InventoryConversation
    from moc_client import ask_moc, TEACHER_BLOCKED
    from moc_ram import RamAdmissions
    from path_desktop import Desktop

    TEACHER_BLOCKED.set(True)
    store=RamAdmissions(copy)
    errors=[]
    root=tk.Tk()
    root.report_callback_exception=lambda typ,exception,trace:errors.append(str(exception))
    checked={}
    with patch("path_desktop.admission_store",return_value=store):
        app=Desktop(root,history=lambda:[])
        try:
            def capture(label):
                root.update()
                cap.capture(root,out/(label+".png"),min_colors=8)
            app.open_page("Pipeline")
            v=app.pipeline
            v.scene_buttons["text-relations"].invoke()
            v.select("table")
            v.fit()
            capture("people-pipeline")
            for label,prompt in cases.items():
                app.open_page("Inference")
                response=ask_moc(prompt,grounded=True,admissions_path=store,conversation=InventoryConversation(),save=False)
                if response.get("route")!="moc":
                    checked[label]=dict(route=response.get("route"),reason=response.get("reason"))
                    continue
                comp=app.composition
                comp.set_prompt(prompt)
                comp.display(response)
                comp.latest_live_result=response
                stage,details=next((i,x["details"]) for i,x in enumerate(response["stages"])
                                    if x["name"] in ("role_projection","three_port_expression"))
                comp.go_stage(stage)
                capture(label+"-inference")
                app.open_page("Memory")
                v=app.memory
                root.update()
                origin=response["contract_id"]
                paired=(origin,details["graph_contract_id"])
                assert set(paired)<=v.lesson.lit and len(v.lesson.transfers)==1
                assert set(paired)<=set(v.projection.nodes), (label,paired)
                for style in ("2D","3D"):
                    v.set_mode(style)
                    v.reset_camera()
                    v.inspector.select(v.details.master)
                    capture(label+"-"+style)
                checked[label]=dict(route="moc",answer=response["answer"],observed=details,
                                    sizes=v.counts.cget("text"),connections=v.lesson.transfers)
            assert not errors,errors
            return checked
        finally:
            app.close()


def main(source):
    assert socket.if_nameindex()==[(1,"lo")]
    def guard(event, args):
        if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            raise RuntimeError("Network blocked")
    sys.addaudithook(guard)
    examples=json.loads((D/"teaching"/"inputs.json").read_bytes())
    examples["distance"]=json.loads((D/"public/194-201/repeat.json").read_bytes())[0]["prompt"]
    examples["rechecked"]=json.loads((HERE/"last/panel.json").read_bytes())[0]["prompt"]
    examples["extension"]=json.loads((HERE/"first/panel.json").read_bytes())[12]["prompt"]
    examples["crossed"]=json.loads((HERE/"distance-combine/panel.json").read_bytes())[0]["prompt"]
    examples["height"]=json.loads((D/"comparison/panel.json").read_bytes())["seed"]
    with TemporaryDirectory() as temp:
        path=Path(temp)/"pathways"
        shutil.copytree(source,path)
        os.environ.update(ANPM_CHECKPOINT_DIR=str(path),XDG_STATE_HOME=temp,ANPM_TEACHER_ADAPTER="disconnected",
                          ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
        data=capture_native(path,examples)
    (out/"verified-graphs.json").write_text(json.dumps(dict(source=source,rows=data),indent=2)+"\n")
    print({k:v.get("answer") for k,v in data.items()})


if __name__=="__main__":
    main(sys.argv[1])
