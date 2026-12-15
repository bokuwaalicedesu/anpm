"""Bind Inkling's numeric revision to the original teacher-authored source slots."""
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"research/scene-renderer")]
from path_native_client import ask, continue_visible_answer, fit_completion_to_context
from generate import write_json, render_file

GRAMMAR=r'''
root ::= ws "{" ws "\"camera\"" ws ":" ws vector ws "," ws "\"target\"" ws ":" ws vector ws "," ws "\"rock_x_radians\"" ws ":" ws num ws "," ws "\"pine_y_radians\"" ws ":" ws num ws "," ws "\"stream_srgb\"" ws ":" ws "\"" "#" hex hex hex hex hex hex "\"" ws "}" ws
vector ::= "[" ws num ws "," ws num ws "," ws num ws "]"
num ::= "-"? [0-9]{1,3} ("." [0-9]{1,5})?
hex ::= [a-fA-F0-9]
ws ::= " "?
'''.lstrip()

def digest(b): return sha256(b).hexdigest()

def edit(src, values):
    camera,target=values["camera"],values["target"]
    assert all(len(v)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in v) for v in (camera,target))
    rx=values["rock_x_radians"]; ry=values["pine_y_radians"]
    assert all(type(x) in (int,float) and math.isfinite(x) for x in (rx,ry))
    color=int(values["stream_srgb"][1:],16)
    def xyz(v): return ', '.join(map(str,v))
    changes={
        "camera.position.set(18, 12, 26);": f"camera.position.set({xyz(camera)});",
        "camera.lookAt(0, 4, 0);": f"camera.lookAt({xyz(target)});",
        "rock.rotation.y = 0.4;":f"rock.rotation.y = 0.4;\n  rock.rotation.x = {rx};",
        "g.rotation.y = Math.random() * 0.6;": f"g.rotation.y = {ry};",
        "new THREE.BoxGeometry(1.5, 4.6, 0.9), foam": "new THREE.BoxGeometry(1.5, 4.6, 0.9), "
               +f"new THREE.MeshStandardMaterial({{color: 0x{color:06x}}})",
    }
    for old,new in changes.items():
        assert src.count(old)==1,old
        src=src.replace(old,new)
    return src

def main():
    base=HERE/"composed"
    out=HERE/sys.argv[1]
    out.mkdir(exist_ok=False)
    original=(base/"scene.mjs").read_bytes()
    parent=json.loads((base/"inference.json").read_text())
    assert parent["module_sha256"]==digest(original) and parent["finish_reason"]=="eos"
    prompt=(base/"prompt.txt").read_text()
    request=("Choose the new numerical parameters for your own Three.js render. Original request: "+prompt+
        "\nImage review: keep your cabin, bridge, lake, pines and visible falls in their present positions. "
        "The floating base looks like a cropped pedestal. A THREE.ConeGeometry(9,12,9,3) centered at y=-6.5, "
        "tip initially UP and base below, should have its flat wide end at the grass and taper downward. "
        "Camera FOV is 45 degrees; current [18,12,26] looks at [0,4,0]. Frame the whole island from y=-12.5 "
        "through y=6, x/z within +/-10, with a visible margin; do not lose the top objects. "
        "Set the stream's sRGB to a vivid water-blue color that contrasts with gray rock and white foam. "
        "Use one deterministic rotation for pines in place of Math.random(). "
        "Return JSON with camera, target, rock_x_radians, pine_y_radians, stream_srgb.")
    if len(sys.argv)>2 and sys.argv[2]=="review":
        request += ("\nThe last trial returned the old camera and a zero rotation; both failed the visual inspection. "
                    "Turn the cone upside down by rotating it 180 degrees around X; supply that in radians. "
                    "Set target Y to the vertical center between -12.5 and 6. Move the camera farther away "
                    "than the last trial while keeping the same relative viewing side, roughly 1.25 times the distance. "
                    "Do not copy the failed pose or aim. Keep the flowing surface blue, with the original white foam pool.")
    (out/"prompt.txt").write_text(prompt)
    (out/"request.txt").write_text(request)
    with fit_completion_to_context(request,768) as budget,continue_visible_answer(request,"\n"):
        n=ask(request,mode="control",namespace="moc-control",save=False,pieces=False,max_tokens=768,
              chat_kwargs={"anpm_clock_supplied":True},output_grammar=GRAMMAR)
    answer=n["answer"]
    (out/"answer.txt").write_text(answer)
    (out/"templated-prompt.txt").write_text(n["rendered_prompt"])
    write_json(out/"revision.json",dict(request_id=n["id"],route=n["route"],finish=n["finish_reason"],
               prompt_positions=n["prompt_rows"],decode_positions=n["decode_rows"],wall_ms=n["elapsed_ms"],
               token_budget=budget,engine_timings=n["engine_timings"]))
    assert n["route"]=="inkling" and n["finish_reason"]=="eos"
    values=json.loads(answer)
    final=edit(original.decode(),values).encode()
    (out/"scene.mjs").write_bytes(final)
    write_json(out/"source-chain.json",dict(base_teacher_id=parent["teacher_request_id"],base_module_sha256=digest(original),
               edit_teacher_id=n["id"],edit_answer_sha256=digest(answer.encode()),edit_request_sha256=digest(request.encode()),
               resulting_module_sha256=digest(final),parameters=values))
    render_file(out/"scene.mjs",out,1024,768,"software")
    print(values)
if __name__=="__main__":main()
