"""Register the two paired image trials with the desktop using their actual route and artifacts."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
cases, metrics, sources = [], [], ["README.md","prompts.json","report.py","all-module-tests.log","sandbox-checks.json","safety-test.log","probe-hardware/renderer.json","probe-software/renderer.json"]
assets = HERE / "assets"
assets.mkdir(exist_ok=True)
rows = []
for case, trial in (("Studio still life","studio"),("Lighthouse","island-1728")):
    hashes = []
    for mode in ("inkling-only","anpm-enabled"):
        path = HERE / f"{trial}-{mode}"
        inference = json.loads((path/"inference.json").read_bytes())
        renderer = json.loads((path/"renderer.json").read_bytes())
        assert renderer["ok"] and renderer["backend"]=="software"
        image = path/"scene.png"
        digest = sha256(image.read_bytes()).hexdigest()
        hashes.append(digest)
        group = assets/mode
        group.mkdir(exist_ok=True)
        shutil.copyfile(image, group/f"{case}.png")
        sources.extend(f"{path.name}/{name}" for name in ("renderer.json","inference.json","scene.mjs","answer.txt"))
        details={"Inference ms":round(inference["wall_ms"],2),"Isolated render ms":renderer["sandbox"]["wall_ms"],
                 "Inference route":inference["route"],"Prompt / decode positions":f"{inference['prompt_positions']} / {inference['decode_positions']}",
                 "Geometry":f"{renderer['scene']['meshes']} meshes", "PNG SHA-256":digest}
        cases.append(dict(name=case,group=inference["route"], expected="Valid nonuniform PNG",predicted="1024 × 768 software WebGL2 PNG",
                          correct=True,details=details))
        rows.append(dict(case=case,mode=mode,**details))
    assert len(set(hashes))==1
(assets/"views.json").write_text(json.dumps([dict(label="Matched scene outputs",arms=[
    dict(directory="inkling-only",label="Inkling only"),dict(directory="anpm-enabled",label="ANPM enabled · Inkling fallback")])],indent=2)+"\n")
overview=dict(purpose="Can the existing inference harness generate executable scene code, and can we compare both modes with the same isolated renderer?",
              architecture="The growing ANPM and teacher are unchanged in these trials. A separate Linux job evaluates model-written Three.js code and captures the canvas.",
              baseline="Inkling alone generates JavaScript.", candidate="The same wrapped prompt goes to the normal ANPM request handler on a disposable copy of 15 learned pathways.",
              method="Use a newline to open the visible answer channel. Render both modules through identically configured offline Chromium with local Three.js. Read the measured route and inspect the delivered image.",
              result="Both modes produced pixel-identical PNG files for each of two scenes. Both ANPM-enabled requests used Inkling fallback.",
              limits="One observation per arm per scene. The lighthouse needed a larger generation budget. Image equivalence verifies reproducibility and does not establish ANPM scene competence.")
metrics=[dict(label="Published outputs",value="4 PNGs · 2 distinct scenes",scope="Both modes for each scene"),dict(label="Actual rendering backend",value="SwiftShader WebGL2",scope="The hardware-permitted probe also returned software.")]
panel=dict(schema="anpm.desktop-study.v1", iteration="automatic-sleep", title="Rendering model-written Three.js scenes",
           description="Compare two inference modes on the same headless renderer.",overview=overview,metrics=metrics,cases=cases,
           arm_names=["Inkling only","ANPM enabled"],method=[dict(label="Model contract",value="The model supplies createScene(THREE), builds all geometry and materials and returns a scene and camera."),
             dict(label="Rendering",value="1024 × 768, antialiasing and shadows, no external network, no GPU devices in software mode.")],sources=sources)
(HERE/"desktop-study.json").write_text(json.dumps(panel,indent=2,ensure_ascii=False)+"\n")
(HERE/"results.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False)+"\n")
