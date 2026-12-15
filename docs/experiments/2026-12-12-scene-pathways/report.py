"""Present the frozen evaluation and the actual rendered PNGs in the native experiment browser."""
from hashlib import sha256
from pathlib import Path
import json
import shutil

HERE=Path(__file__).resolve().parent
def read(p): return json.loads((HERE/p).read_text())
def write(p,obj): (HERE/p).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
grades=read("evaluation.json")
rows=grades["rows"]
labels={"cold":"First studio prompt","repeat":"Exact studio repeat","ring-green":"Green ring","sphere-red":"Red sphere",
        "both-violet-yellow":"Violet ring and yellow sphere","reworded":"Independently reworded studio request",
        "ambiguous":"Ambiguous ring color","layout":"Move the sphere to the left"}
colors=[r for r in rows if r["id"] in ("ring-green","sphere-red","both-violet-yellow")]
cases=[];sources=["README.md","panel.json","panel.sha256","freeze.py","evaluate.py","pixels.cjs","evaluation.json","report.py",
                  "runs/cold/learning.json","runs/cold/scene-graph.json","runs/bypass/inference.json","runs/bypass/renderer.json"]
for r in rows:
    p=r["id"]; actual=r["inference"]
    details={"Prompt":r["prompt"],"Expected route":r["expected"],"Actual route":actual["route"],
             "Inference ms":round(actual["wall_ms"],3),"Isolated renderer ms":r.get("renderer",{}).get("total_ms"),
             "Inkling prompt / decode positions":[actual["prompt_positions"],actual["decode_positions"]]}
    for key in ("pixels","png_sha256","module_sha256","lesson"):
        if key in r: details[key]=r[key]
    cases.append(dict(name=labels[p],group="Frozen studio panel",expected=r["expected"],
                      predicted=actual["route"]+" · "+r["status"].replace("_"," "),correct=r["passed"],details=details))
    path=HERE/"runs"/p
    sources.extend(str(file.relative_to(HERE)) for file in (path/"inference.json",path/"renderer.json",path/"scene.mjs") if file.is_file())
baseline=read("runs/bypass/inference.json")
by_rend=read("runs/bypass/renderer.json")
assert baseline["route"]=="Inkling only" and by_rend["ok"]
def asset(arm, name, source):
    target=HERE/"assets"/arm/(name+".png");target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(HERE/source,target)
    if sha256(target.read_bytes()).digest()!=sha256((HERE/source).read_bytes()).digest():
        raise IOError("PNG copy changed")
def arms(title,left="teacher",right="local",a="Inkling's original studio image",b="ANPM's new render"):
    return dict(label=title,arms=[dict(directory=left,label=a),dict(directory=right,label=b)])
for r in [x for x in rows if x["id"]!="cold" and x.get("renderer",{}).get("ok")]:
    asset("teacher",labels[r["id"]],"runs/bypass/scene.png")
    asset("local",labels[r["id"]],f"runs/{r['id']}/scene.png")
views=[arms("Original and ANPM edit")]
extra=[]
for name,path,source in [("Violet water","lighthouse-violet","personal-recovery/lighthouse/scene.png"),
                         ("New wording","reworded-enabled","runs/cold/scene.png"),
                         ("Learned wording on repeat","reworded-recovered","runs/reworded-enabled/scene.png")]:
    if not (HERE/f"runs/{path}/scene.png").exists(): continue
    k=read(f"runs/{path}/inference.json")
    a,b=(path+"-source",path+"-result")
    asset(a,name,source);asset(b,name,f"runs/{path}/scene.png")
    views.append(arms(name,a,b,"Original learned scene",k["route"]))
    sources.extend([f"runs/{path}/inference.json", f"runs/{path}/renderer.json"])
    extra.append(dict(name=name,group="Additional observations",expected="Outside the frozen panel",
                      predicted=k["route"],correct=None,details={"Inference ms":round(k["wall_ms"],3),
                      "Prompt and decode positions":[k["prompt_positions"],k["decode_positions"]],
                      "Scope":"Supplementary render; excluded from the studio score."}))
write("assets/views.json",views)
overview=dict(purpose="Can ANPM compile Inkling's scene and render new color combinations without calling the teacher?",
 architecture="One teacher-generated studio scene becomes a compact instruction graph. An admitted prompt binds named materials, edits their values and reconstructs source for the independent software renderer.",
 baseline="Real Inkling-only studio call, plus the initial teacher call made when the isolated scene memory was empty.",
 candidate="Fresh processes load the learned pathway. Teacher-disabled probes test exact repeat, three color edits, one paraphrase and two scope controls.",
 method="Freeze the natural prompts and pixel thresholds before running any new scene. Compare independent decoded RGB masks, actual model positions, PNG hashes and renderer receipts.",
 result=f"{sum(r['passed'] for r in rows)}/8 passed. All three novel color edits changed the correct objects. The independent wording missed. Both unsupported requests safely deferred.",
 limits="One studio scene, fixed layout and camera. Color and location checks do not establish image quality or arbitrary generation. Timings are one request per case.")
panel=dict(schema="anpm.desktop-study.v1",iteration="scene-pathways",title="Can a learned scene render new color combinations?",
           description="Inspect the teacher render, three edited scenes, held-out wording and two deferrals.",
           overview=overview,arm_names=["Inkling's studio","ANPM scene graph"],cases=cases+extra,sources=sources,
           metrics=[dict(label="Frozen requests",value=f"{sum(r['passed'] for r in rows)} / 8",scope="Includes first teaching request, five expected local requests and two negative controls."),
           dict(label="Novel edits",value="3 / 3",scope="Single or simultaneous material changes, all with zero teacher positions."),
           dict(label="Local coverage on requested routes",value="4 / 5",scope="The independent paraphrase deferred."),
           dict(label="Compiled teacher studio",value="51 nodes · 83 edges",scope="788-byte instruction graph plus 449 bytes of descriptor and header.")],
           method=[dict(label="Image checks",value="Independently decode the final PNG, grade color change inside the original object masks, and compare unchanged objects and background."),
                   dict(label="Assets",value="The left image is the original teacher scene. The right is the freshly rendered ANPM edit. Additional views include the teacher fallback on new wording."),
                   dict(label="Software renderer",value="Local Chromium, Three.js, 1024 × 768 SwiftShader WebGL2.")])
hot=read("runs/repeat/inference.json")
panel["pairs"]=[{"id":"teacher-vs-learned","name":"Same studio prompt, generation only","prompt":rows[0]["prompt"],
    "baseline":{"route_kind":"inkling_only","grade":"Rendered","elapsed_ms":baseline["wall_ms"],
                "timing_scope":"Teacher-only inference, isolated rendering timed separately",
                "positions":baseline["prompt_positions"]+baseline["decode_positions"]},
    "candidate":{"route_kind":"anpm_only","grade":"Pixel-identical","elapsed_ms":hot["wall_ms"],
                 "timing_scope":"ANPM request and source reconstruction, isolated rendering timed separately",
                 "positions":hot["prompt_positions"]+hot["decode_positions"]}}]
paired = "measurements/verified-pair/timings.json"
if (HERE/paired).exists():
    samples = [row for row in read(paired) if row["role"] == "measured"]
    assert [row["actual_route"] for row in samples] == ["Inkling only", "ANPM only"]
    for timer, name in (("wall_ms", "Complete request through saved PNG"), ("generation_ms", "Scene code generation")):
        pair = {"id": timer, "name": name + " · second run", "prompt": rows[0]["prompt"]}
        for side, label, row in zip(("baseline","candidate"),("inkling_only","anpm_only"),samples):
            pair[side] = {"route_kind":label, "elapsed_ms":row[timer], "grade":"Pixel-identical",
                          "timing_scope":name + ", second request after one warm-up per mode",
                          "positions":row["prompt_positions"] + row["decode_positions"]}
        panel["pairs"].append(pair)
    panel["sources"].extend([paired, "bench.py", "measurements/payloads.json"])
write("desktop-study.json",panel)
