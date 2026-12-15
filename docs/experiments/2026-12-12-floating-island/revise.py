"""Ask the same frozen teacher for a scoped revision to its own composed scene."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT/"scripts"), str(ROOT/"research/scene-renderer")]
from generate import render_file, write_json
from path_native_client import ask, continue_visible_answer, fit_completion_to_context

def fingerprint(data):
    return sha256(data).hexdigest()

def main():
    base = HERE/"composed"
    out = HERE/"revised"
    out.mkdir(exist_ok=False)
    source = (base/"scene.mjs").read_bytes()
    evidence = json.loads((base/"inference.json").read_text())
    assert evidence["finish_reason"] == "eos" and evidence["module_sha256"] == fingerprint(source)
    lines = source.decode().splitlines(keepends=True)
    permitted = [8,9,10,34,35,60,61,62,134]
    excerpt = "".join(f"{i} {lines[i-1]}" for i in range(3,70))+"\n"+"".join(f"{i} {lines[i-1]}" for i in range(118,143))
    prompt = (base/"prompt.txt").read_text()
    critique = ("A reviewer inspected your render. The cabin, pine forest, lake and bridge are visible. "
                "The waterfall looks like a nearly white upright block. The island looks like a pedestal because its "
                "rock cone points up and the bottom is cropped off. Keep the existing composition, make the floating "
                "rock taper downward under its matching grass disk and fit the entire island in the picture with a margin. "
                "Make the waterfall read as blue moving water ending in its white foam pool. "
                "Replace randomness in the six pine rotations with deterministic arithmetic using pine(x,z,s,tone).")
    request = (f"Original request: {prompt}\n\n{critique}\n\nRevise your Three.js module by replacing lines. "
               "Output only a JSON object mapping original line numbers to complete replacement JavaScript statements as strings. "
               "Use only these line numbers: "+str(permitted)+". Each line may contain multiple statements. "
               "Unlisted lines will remain as you wrote them. Do not include markdown. "
               "Use arithmetic operators, Math.PI, Three.js primitives and existing materials, without other Math calls.\n"
               "Source excerpt with original line numbers:\n"+excerpt)
    (out/"prompt.txt").write_text(prompt)
    (out/"request.txt").write_text(request)
    messages=[{"role":"system","content":"You are revising your own rendered image after an inspection. Provide the requested source edits as JSON."},
              {"role":"user","content":request}]
    with fit_completion_to_context(request,1450) as budget, continue_visible_answer(request,"\n"):
        native=ask(request,mode="control",namespace="moc-control",messages=messages,save=False,pieces=False,
                   chat_kwargs={"anpm_clock_supplied":True},max_tokens=1450)
    (out/"answer.txt").write_text(native["answer"])
    (out/"templated-prompt.txt").write_text(native["rendered_prompt"])
    assert native["finish_reason"] == "eos" and native["route"] == "inkling"
    edits=json.loads(native["answer"])
    assert isinstance(edits,dict) and "134" in edits and all(k in set(map(str,permitted)) for k in edits)
    for key,value in edits.items():
        assert isinstance(value,str) and 0<len(value)<1024
        lines[int(key)-1]=value+"\n"
    final="".join(lines).encode()
    (out/"scene.mjs").write_bytes(final)
    stamp=dict(base_teacher_id=evidence["teacher_request_id"],base_module_sha256=fingerprint(source),
               edit_teacher_id=native["id"],edit_answer_sha256=fingerprint(native["answer"].encode()),
               edit_request_sha256=fingerprint(request.encode()),edited_lines=sorted(map(int,edits)),
               resulting_module_sha256=fingerprint(final))
    write_json(out/"source-chain.json",stamp)
    write_json(out/"revision.json",dict(request_id=native["id"],route=native["route"],finish=native["finish_reason"],
               prompt_positions=native["prompt_rows"],decode_positions=native["decode_rows"],wall_ms=native["elapsed_ms"],
               token_budget=budget,engine_timings=native["engine_timings"]))
    render_file(out/"scene.mjs",out,1024,768,"software")
    print(stamp)
if __name__ == "__main__":
    main()
