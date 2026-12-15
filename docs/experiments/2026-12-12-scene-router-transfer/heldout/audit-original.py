"""Recheck the original frozen studio evidence and the pixel grader's sensitivity."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
STUDY=HERE.parents[1]/"2026-12-12-scene-pathways"
sys.path.insert(0,str(STUDY))
from evaluate import decode, grade_pixels, masks

def read(p): return json.loads(p.read_bytes())
def digest(p): return sha256(p.read_bytes()).hexdigest()

def audit(study):
    panel=read(study/"panel.json")
    grades=read(study/"evaluation.json")
    assert digest(study/"panel.json")==grades["panel_sha256"]=="578fbf1df553dc3ba2c5d0ec7c78e913a264453f4691b247f09b328af1611c85"
    cold=study/"runs/cold"
    lesson=read(cold/"learning.json")
    baseline=decode(cold/"scene.png")
    mask,locations=masks(baseline)
    result=[]
    for task,old in zip(panel["cases"],grades["rows"]):
        run=study/"runs"/task["id"]
        i=read(run/"inference.json")
        assert (run/"prompt.txt").read_text()==task["prompt"]
        assert old["id"]==task["id"]
        local=i["engine_route"]=="moc" and i.get("scene",{}).get("graph_id")==lesson["graph_id"] and (
              i["prompt_positions"],i["decode_positions"],i["teacher_request_id"])==(0,0,None)
        native=i["engine_route"]=="inkling" and bool(i["teacher_request_id"]) and i["decode_positions"]>0
        abstain=i["engine_route"]=="deferred" and i["admission"]=="miss" and not (run/"scene.png").exists()
        route="teacher" if native else "local" if local else "defer" if abstain else "unknown"
        pixels=None
        if route in ("local","teacher"):
            rr=read(run/"renderer.json")
            assert rr["ok"] and rr["webgl_errors"]==rr["javascript_errors"]==rr["page_errors"]==[]
            assert rr["sandbox"]["gpu_device_access"] is False and rr["backend"]=="software"
            pixels=grade_pixels(baseline,decode(run/"scene.png"),task["colors"],mask)["passed"]
        if route=="teacher":
            assert lesson["decision"]=="admitted" and lesson["teacher_request_id"]==i["teacher_request_id"]
            assert lesson["original_png_sha256"]==lesson["reconstructed_png_sha256"]==digest(run/"scene.png")
        passed=route==task["expected"] and (pixels or abstain)
        assert old["passed"]==passed
        result.append({"id":task["id"],"expected":task["expected"],"actual":route,"passed":bool(passed)})
    green=decode(study/"runs/ring-green/scene.png")
    red=decode(study/"runs/sphere-red/scene.png")
    def check(test,candidate,c,succeed):
        measured=grade_pixels(baseline,candidate,c,mask)
        assert measured["passed"]==succeed,test
        return {"test":test,"grader_accepted":measured["passed"],"failed_checks":[k for k,v in measured["checks"].items() if not v]}
    both=decode(study/"runs/both-violet-yellow/scene.png")
    yellow_violet={"ring":"violet","sphere":"yellow"}
    wrong_bg=green.copy();wrong_bg[:80,:80,:]=0
    wrong_subject=green.copy();wrong_subject[mask["sphere"]]=red[mask["sphere"]]
    controls=[
        check("Fresh correct paired-material image",both,yellow_violet,True),
        check("Return original image for dual edit",baseline,yellow_violet,False),
        check("Swap the expected object-material bindings",both,{"ring":"yellow","sphere":"violet"},False),
        check("Change the correct object and also change the untouched subject",wrong_subject,{"ring":"green"},False),
        check("Change the correct object and also corrupt the background",wrong_bg,{"ring":"green"},False),
    ]
    return {"original_panel_sha256":grades["panel_sha256"],"graph_id":lesson["graph_id"],"rows":result,
            "baseline_mask_locations":locations,"synthetic_grader_sensitivity":controls,
            "limits":["Color-mask locations reflect one fixed camera. Geometry, realism and arbitrary scene quality require other checks.",
                      "The control-mode teacher is explicitly disabled for eight-panel local probes. A correct deferral establishes routing, not quality of fallback.",
                      "A byte-identical exact-repeat image verifies agreement; the two single edits and dual edit provide the material-generalization evidence."]}

if __name__=="__main__":
    result=audit(STUDY)
    (HERE/"original-audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(sum(r["passed"] for r in result["rows"]),"/",len(result["rows"]),"original cases; all five grader-sensitivity expectations reproduced")
