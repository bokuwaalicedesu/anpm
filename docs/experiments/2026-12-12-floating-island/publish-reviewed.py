"""Rebuild and verify a two-observation scene before making it available in the growing store."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from time import perf_counter
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT/"research/scene-renderer"), str(ROOT/"scripts")]
from generate import module_text, render_file, run_scene, write_json
from moc_admission import ram_admission_store
from scene_binding import learn, bind_with_evidence
from scene_program import compile_scene, emit_scene, inspect_scene, material_meshes
from scene_pathways import save, records

BASE = HERE/"composed"
SELECTED = HERE/"reviewed"
PROOF = HERE/"qualification"
REPEAT = HERE/"repeat"
JOURNAL = Path.home()/".local/state/anpm/native-events.jsonl"
DIGEST = lambda data: sha256(data).hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(folder, name):
    return json.loads((folder/name).read_text())


def recover_teacher_calls(entries):
    ids = {key.encode():key for key in entries}
    events = {key:[] for key in entries}
    with JOURNAL.open("rb") as stream:
        for line in stream:
            if not any(k in line for k in ids):
                continue
            event = json.loads(line)
            key = event.get("request_id")
            if key in entries:
                events[key].append(event)
    verified = []
    for key, (folder, receipt) in entries.items():
        observed = events[key]
        starts = [e for e in observed if e["kind"] == "route"]
        ends = [e for e in observed if e["kind"] == "finish"]
        check(len(starts) == len(ends) == 1 and ends[0] == observed[-1], "Incomplete native observation")
        check(starts[0]["route"] == ends[0]["route"] == "inkling" and ends[0]["reason"] == "eos",
              "Expected ordinary complete Inkling answer")
        counters = ends[0]["anpm"]
        check((counters["prompt_rows"],counters["decode_rows"]) ==
              (receipt["prompt_positions"],receipt["decode_positions"]), "Event counters do not match receipt")
        tokens = [e["piece"] for e in observed if e["kind"] == "token"]
        if tokens[-2:] == ["<|end_message|>","<|content_model_end_sampling|>"]:
            del tokens[-2:]
        elif tokens[-1:] == ["<|endoftext|>"]:
            tokens.pop()
        else:
            raise ValueError("Missing native end-of-message token")
        suffix = "".join(tokens)
        visible = (folder/"answer.txt").read_text()
        # The chat harness can add its visible continuation prefix and separator.
        check(any(prefix + suffix == visible for prefix in ("", "\n", "\n\n")), "Teacher bytes differ from journal")
        template = (folder/"templated-prompt.txt").read_text()
        request = (folder/"request.txt").read_text()
        check(request in template, "Native message archive is missing the user request")
        verified.append(dict(teacher_request_id=key, prompt_positions=counters["prompt_rows"],
                             decode_positions=counters["decode_rows"], request_sha256=DIGEST(request.encode()),
                             answer_sha256=DIGEST(visible.encode()), evidence="local native token/EOS journal"))
    return verified


def reconstruct():
    chain = read(SELECTED,"source-chain.json")
    base = read(BASE,"inference.json")
    revision = read(SELECTED,"revision.json")
    source = (BASE/"scene.mjs").read_bytes()
    original_request = (BASE/"request.txt").read_bytes()
    prompt = (BASE/"prompt.txt").read_text()
    check(base["finish_reason"] == revision["finish"] == "eos", "Incomplete base or revision")
    check(base["teacher_request_id"] == chain["base_teacher_id"] and revision["request_id"] == chain["edit_teacher_id"]
          and chain["base_teacher_id"] != chain["edit_teacher_id"], "Teacher identity mismatch")
    check(DIGEST(source) == chain["base_module_sha256"] == base["module_sha256"] and
          DIGEST(original_request) == base["request_sha256"] and prompt == (SELECTED/"prompt.txt").read_text() and
          original_request.endswith(prompt.encode()), "Base request/module hash mismatch")
    check(module_text((BASE/"answer.txt").read_text())[0].encode() == source, "Base visible source mismatch")
    answer = (SELECTED/"answer.txt").read_bytes()
    check(DIGEST(answer) == chain["edit_answer_sha256"] and
          DIGEST((SELECTED/"request.txt").read_bytes()) == chain["edit_request_sha256"], "Revision digest mismatch")
    params = json.loads(answer)
    check(params == chain["parameters"], "Parameter observation differs from receipt")
    receipts = recover_teacher_calls({chain["base_teacher_id"]:(BASE,base),chain["edit_teacher_id"]:(SELECTED,revision)})
    spec = importlib.util.spec_from_file_location("edit_parameters",HERE/"edit-parameters.py")
    revision_code = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revision_code)
    reviewed = revision_code.edit(source.decode(),params).encode()
    check(DIGEST(reviewed) == chain["resulting_module_sha256"] and reviewed == (SELECTED/"scene.mjs").read_bytes(),
          "Reconstructed source differs from reviewed teacher revision")
    return prompt, reviewed, chain, receipts


def publish(store):
    started = perf_counter()
    prompt, source, chain, receipts = reconstruct()
    graph = compile_scene(source.decode())
    view = inspect_scene(graph)
    binding = learn(prompt,material_meshes(graph))
    check(bind_with_evidence(prompt,binding) == ({},{"kind":"fixed_composition"}), "Expected complete fixed scene binding")
    PROOF.mkdir(exist_ok=False)
    (PROOF/"scene.mjs").write_text(emit_scene(graph))
    old_report = read(SELECTED,"renderer.json")
    new_report = render_file(PROOF/"scene.mjs",PROOF,1024,768,"software")
    png = (SELECTED/"scene.png").read_bytes()
    check(png == (PROOF/"scene.png").read_bytes(), "Independent instruction-graph render differs from teacher PNG")
    for field in ("scene","width","height","backend","three_revision"):
        check(new_report[field] == old_report[field], "Different rendered " + field)
    review = HERE/"visual-inspection.md"
    check(review.is_file() and "(reviewed/scene.png)" in review.read_text(), "Missing associated visual inspection")
    proof = dict(source="Teacher-authored scene with independently observed teacher parameter revision",
                 teacher_request_ids=[r["teacher_request_id"] for r in receipts],
                 base_teacher_module_sha256=chain["base_module_sha256"], revision_answer_sha256=chain["edit_answer_sha256"],
                 reviewed_module_sha256=chain["resulting_module_sha256"], original_png_sha256=DIGEST(png),
                 reconstructed_png_sha256=DIGEST((PROOF/"scene.png").read_bytes()), backend="software",
                 renderer_revision=new_report["three_revision"], visual_review_sha256=DIGEST(review.read_bytes()))
    initial_count = sum(1 for _ in records(store))
    result = save(store,prompt,1024,768,binding,graph,proof)
    summary = dict(**result, provenance=proof, validated_receipts=receipts,
                   initial_scene_count=initial_count, final_scene_count=sum(1 for _ in records(store)),
                   nodes=len(view["nodes"]), edges=len(view["edges"]), reachable_meshes=len(view["ports"]),
                   independently_rendered_ms=new_report["sandbox"]["wall_ms"], qualification_wall_ms=(perf_counter()-started)*1000)
    write_json(PROOF/"admission.json",summary)
    return summary


def repeat(store):
    target = read(PROOF,"admission.json")
    result = run_scene((SELECTED/"prompt.txt").read_text(),"anpm-enabled",REPEAT,1024,768,"software",store.path)
    check(result["engine_route"] == "moc" and result["teacher_request_id"] is None and
          result["prompt_positions"] == result["decode_positions"] == 0, "Unexpected teacher positions on repeat")
    check(result["scene"]["graph_id"] == target["graph_id"] and
          (SELECTED/"scene.png").read_bytes() == (REPEAT/"scene.png").read_bytes(), "Different image or graph")
    summary = dict(graph_id=target["graph_id"],route=result["route"],generation_ms=result["wall_ms"],
                   render_ms=read(REPEAT,"renderer.json")["sandbox"]["wall_ms"], inkling_positions=0,
                   png_sha256=DIGEST((REPEAT/"scene.png").read_bytes()),
                   final_scene_count=sum(1 for _ in records(store)))
    write_json(REPEAT/"result.json",summary)
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action",choices=("publish","repeat"))
    cli.add_argument("--store",type=Path,default=Path.home()/".local/state/anpm/pathways")
    args=cli.parse_args()
    s=ram_admission_store(args.store)
    print((publish if args.action=="publish" else repeat)(s))
