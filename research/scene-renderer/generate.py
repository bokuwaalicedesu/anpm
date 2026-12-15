"""Ask the existing inference harness for a Three.js module, then render it in the offline sandbox."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

from scene_contract import request_text

FENCED_MODULE = re.compile(r"^\s*```(?:javascript|js|mjs|ecmascript)?[ \t]*\r?\n(.*?)\r?\n```\s*$", re.I | re.S)


def module_text(answer):
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Inference returned an empty answer")
    if answer.lstrip().startswith("```"):
        match = FENCED_MODULE.fullmatch(answer)
        if not match or re.search(r"(?m)^\s*```", match[1]):
            raise ValueError("Expected a single complete JavaScript code block")
        return match[1], "single Markdown fence removed"
    return answer, "verbatim"


def write_json(path, fields):
    path.write_text(json.dumps(fields, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def generate(prompt, mode, target, width, height, store=None, max_tokens=None, *, on_receipt=None, revision=None):
    from moc_client import ask_moc, native_control
    from moc_execution_routes import trace_label
    from path_native_client import continue_visible_answer, fit_completion_to_context

    request = request_text(prompt, width, height)
    if mode not in ("inkling-only", "anpm-enabled", "anpm-only"):
        raise ValueError("Unknown inference mode")
    target.mkdir(parents=True, exist_ok=False)
    (target / "prompt.txt").write_text(prompt, encoding="utf-8")
    (target / "request.txt").write_text(request, encoding="utf-8")
    instant = datetime.now(timezone.utc)
    receipt = dict(mode=mode, started=instant.isoformat(), width=width, height=height,
                   max_tokens=max_tokens, request_sha256=sha256(request.encode()).hexdigest())
    started = perf_counter()
    budget = {}
    try:
        with fit_completion_to_context(request, max_tokens) as budget, continue_visible_answer(request, "\n"):
            if mode == "inkling-only":
                native = native_control(request, instant, general_text=True, max_tokens=max_tokens)
                run = native
                route = "Inkling only"
            else:
                from moc_admission import ram_admission_store
                # Use the exact desktop request entry point and its admission/deferral policy.
                spec = (prompt, width, height, mode == "anpm-only")
                if revision:
                    spec += (revision,)
                run = ask_moc(request, admissions_path=ram_admission_store(store), grounded=True, save=False,
                              general_max_tokens=max_tokens, scene_spec=spec)
                native = run.get("native") or {}
                route = {"deferred": "ANPM deferred", "error": "Inference error"}.get(run["route"]) or trace_label(run)
        receipt.update(wall_ms=(perf_counter()-started)*1000, route=route, request_id=run["id"],
                       engine_route=run["route"], reason=run.get("reason"),
                       admission=(run.get("admission") or {}).get("decision"),
                       prompt_positions=run.get("prompt_rows"), decode_positions=run.get("decode_rows"),
                       teacher_request_id=native.get("id"), finish_reason=native.get("finish_reason"),
                       engine_timings=native.get("engine_timings"), assistant_prefix=native.get("assistant_prefix"))
        if mode == "anpm-enabled" and run.get("foreground_teacher_calls"):
            from moc_router_unanswered import completion_issue
            receipt["teacher_attempted"] = True
            issue = completion_issue(native)
            if issue:
                receipt["teacher_issue"] = (run.get("reason") if not native else None) or issue
        if "scene" in run:
            receipt["scene"] = run["scene"]
            receipt["stages"] = run["stages"]
        if run["route"] == "deferred":
            receipt["status"] = "deferred"
            return receipt
        if isinstance(native.get("completion_suffix"), str):
            (target / "completion.txt").write_text(native["completion_suffix"], encoding="utf-8")
        answer = run.get("answer")
        if isinstance(answer, str):
            (target / "answer.txt").write_bytes(answer.encode())
        if isinstance(native.get("rendered_prompt"), str):
            (target / "templated-prompt.txt").write_text(native["rendered_prompt"],encoding="utf-8")
        if run.get("route") == "error":
            raise ValueError(run.get("reason") or "Inference failed (see request trace)")
        if native.get("finish_reason") in ("limit", "length"):
            cap = budget.get("effective", max_tokens)
            raise ValueError(f"Inkling reached the {cap}-token completion limit before finishing the scene. "
                             "The partial source is saved in answer.txt.")
        module, extraction = module_text(answer)
        source = module.encode()
        if len(source) > 128 * 1024:
            raise ValueError("The generated module exceeds 128 KiB")
        (target / "scene.mjs").write_bytes(source)
        receipt.update(status="generated", extraction=extraction, module_sha256=sha256(source).hexdigest())
    except Exception as exc:
        receipt.update(status="failed", error=str(exc))
        raise
    finally:
        if "context_size" in budget:
            receipt.update(token_budget=budget.copy(), max_tokens=budget.get("effective"))
        write_json(target / "inference.json", receipt)
        if on_receipt is not None:
            on_receipt(receipt)
    return receipt


def render_file(source, out, width, height, backend):
    cmd = [sys.executable, str(HERE / "sandbox.py"), "--scene", str(source), "--out", str(out),
           "--width", str(width), "--height", str(height), "--backend", backend]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=100, check=False)
    report_path = out / "renderer.json"
    if not report_path.is_file():
        raise RuntimeError("Renderer returned no report: " + proc.stderr[-500:])
    report = json.loads(report_path.read_text())
    if proc.returncode or not report.get("ok") or report.get("status") != "rendered":
        raise ValueError("Scene did not render: " + str(report.get("error", "failed pixel or renderer check")))
    return report


def qualify(prompt, target, store, receipt, report, backend, *, observe_link=None):
    """Admit only a completed teacher whose reconstruction independently rendered the same PNG."""
    from scene_binding import learn
    from scene_program import compile_scene, emit_scene, inspect_scene, material_meshes
    from scene_pathways import save

    started = perf_counter()
    result = {"decision": "withheld", "teacher_request_id": receipt.get("teacher_request_id")}
    try:
        if not (receipt.get("engine_route") == "inkling" and receipt.get("finish_reason") == "eos"
                and receipt.get("teacher_request_id") and receipt.get("prompt_positions", 0) > 0):
            raise ValueError("A completed native teacher observation is required")
        if not report.get("ok") or report.get("status") != "rendered":
            raise ValueError("Teacher scene needs a successful render observation")
        source = (target / "scene.mjs").read_bytes()
        if sha256(source).hexdigest() != receipt["module_sha256"]:
            raise ValueError("Teacher module digest mismatch")
        graph = compile_scene(source.decode("utf-8"))
        meshes = material_meshes(graph)
        binding = learn(prompt, meshes)
        from scene_edit_learning import ask_models, descriptor_for_link, subject, teach
        primary = subject(prompt)
        if binding is None and primary is None:
            raise ValueError("Could not ground an unambiguous editable object and material in the teacher scene")
        with tempfile.TemporaryDirectory(prefix="scene-qualification-") as scratch:
            run_dir = Path(scratch)
            module_path = run_dir / "scene.mjs"
            module_path.write_text(emit_scene(graph))
            check = render_file(module_path, run_dir, receipt["width"], receipt["height"], backend)
            original_hash = sha256((target / "scene.png").read_bytes()).hexdigest()
            rebuilt_hash = sha256((run_dir / "scene.png").read_bytes()).hexdigest()
        result.update(original_png_sha256=original_hash, reconstructed_png_sha256=rebuilt_hash,
                      validation_render_ms=check["sandbox"]["wall_ms"])
        if (original_hash != rebuilt_hash or report["scene"] != check["scene"] or
                report["three_revision"] != check["three_revision"] or report["backend"] != check["backend"]):
            raise ValueError("Compiled graph did not reproduce the observed scene and image")
        if primary is not None:
            try:
                connection = teach(store, prompt, target, graph, report, backend, render=render_file,
                                   receipt=receipt, observe=observe_link or ask_models)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                connection = {"decision":"withheld", "reason":str(exc)}
            result["scene_connection"] = connection
            if binding is None and connection and connection["decision"] in ("verified","already_verified"):
                binding = descriptor_for_link(prompt, graph, connection)
        if binding is None:
            raise ValueError("Could not verify the primary material relationship in this teacher scene")
        info = inspect_scene(graph)
        proof = {"source": "Inkling visible scene and independent compiled render",
                 "teacher_request_id": receipt["teacher_request_id"], "teacher_module_sha256": receipt["module_sha256"],
                 "original_png_sha256": original_hash, "reconstructed_png_sha256": rebuilt_hash,
                 "renderer_revision": report["three_revision"], "backend": check["backend"]}
        payload = save(store, prompt, receipt["width"], receipt["height"], binding, graph, proof)
        result.update(payload, decision="admitted", nodes=len(info["nodes"]), edges=len(info["edges"]),
                      editable_ports=binding["ports"])
        write_json(target / "scene-graph.json", info)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
    result["elapsed_ms"] = (perf_counter() - started) * 1000
    write_json(target / "learning.json", result)
    return result


def offer_router_feedback(prompt, store, out, receipt, learning, *, parent_run=None, conversation_id=None):
    from moc_router_cycle import enqueue_scene
    from scene_pathways import decode, _payload
    started = perf_counter()
    try:
        if receipt.get("teacher_issue"):
            from moc_router_unanswered import enqueue_unanswered
            result = enqueue_unanswered(store, prompt=prompt, request_id=receipt["request_id"],
                                        reason=receipt["teacher_issue"],kind="scene")
        else:
            program = None
            if learning and learning.get("decision") == "admitted":
                _, _, program = decode(_payload(store, learning["graph_id"]))
            observation = None
            if program and parent_run and conversation_id:
                from scene_edit_feedback import parent_observation
                try:
                    observation = parent_observation(parent_run, conversation_id, store, receipt["width"], receipt["height"])
                except (KeyError, OSError, ValueError):
                    pass
            result = enqueue_scene(store, prompt=prompt, inference=receipt, learning=learning, parent_scene=observation,
                                   teacher_program=program, candidate_ids=(receipt.get("scene") or {}).get("prior_scene_ids", []))
    except (OSError, ValueError, RuntimeError) as exc:
        result = {"decision":"unavailable", "reason":str(exc)}
    if result.get("decision") != "disabled":
        receipt["router_feedback"] = {**result, "enqueue_ms":(perf_counter()-started)*1000}
        write_json(out / "inference.json", receipt)


def run_scene(prompt, mode, out, width, height, backend="software", store=None, max_tokens=None, source_only=False,
              *, parent_run=None, conversation_id=None):
    from moc_admission import ram_admission_store
    from moc_scene_edit_intent import is_edit_request
    from scene_revision import edit, seal, read_revision, set_revision
    if is_edit_request(prompt):
        if mode not in ("inkling-only", "anpm-enabled", "anpm-only"):
            raise ValueError("Unknown inference mode")
        if mode == "inkling-only":
            try:
                parent=read_revision(parent_run, conversation_id, width, height)
                source=(Path(parent_run)/"scene.mjs").read_bytes()
                if sha256(source).hexdigest() != parent.get("module_sha256"):
                    raise ValueError("Source module changed after the parent revision was published.")
            except (OSError,ValueError) as exc:
                out.mkdir(parents=True,exist_ok=False)
                (out/"prompt.txt").write_text(prompt)
                result=dict(status="deferred",route="Inkling control deferred",reason=str(exc),
                            width=width,height=height,prompt_positions=0,decode_positions=0)
                write_json(out/"inference.json",result)
                return result
            instruction=("Edit the provided previous Three.js source. Preserve camera, geometry, lights and "
                         "all properties beyond the requested edit. Return the complete module.\n"
                         +source.decode()+"\nUser edit: "+prompt)
            result=generate(instruction,mode,out,width,height,store,max_tokens)
            (out/"prompt.txt").write_text(prompt)
            if not source_only:
                render_file(out/"scene.mjs",out,width,height,backend)
                set_revision(out,result,conversation_id,None,result["module_sha256"],[],parent["revision_id"])
                write_json(out/"inference.json",result)
            return result
        return edit(prompt, mode, out, width, height, backend, ram_admission_store(store), parent_run,
                    conversation_id, render=render_file, save=write_json, source_only=source_only)
    learning = None
    # Only generate() can publish a receipt after acquiring its exclusive output directory.
    # A competing caller on the same path must never journal someone else's request.
    observed = []
    try:
        context = {"revision": (parent_run, conversation_id)} if parent_run and conversation_id and mode != "inkling-only" else {}
        receipt = generate(prompt, mode, out, width, height, store, max_tokens, on_receipt=observed.append, **context)
        if receipt["status"] == "deferred" or source_only:
            return receipt
        report = render_file(out / "scene.mjs", out, width, height, backend)
        if mode == "anpm-enabled" and receipt["engine_route"] == "inkling":
            learning = qualify(prompt, out, ram_admission_store(store), receipt, report, backend)
        if conversation_id:
            if mode=="inkling-only":
                set_revision(out,receipt,conversation_id,None,receipt["module_sha256"],[],None)
            else:
                evidence = (receipt.get("scene") or {}).get("binding_evidence", {})
                seal(ram_admission_store(store), out, receipt, conversation_id, learning,
                     parent_revision=evidence.get("parent_revision"))
            write_json(out / "inference.json",receipt)
        return receipt
    finally:
        if mode == "anpm-enabled" and observed and observed[0].get("teacher_attempted"):
            offer_router_feedback(prompt, ram_admission_store(store), out, observed[0], learning,
                                  parent_run=parent_run, conversation_id=conversation_id)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--prompt", required=True)
    cli.add_argument("--out", required=True, type=Path, help="New directory for this run")
    cli.add_argument("--mode", choices=("inkling-only","anpm-enabled","anpm-only"), default="anpm-enabled")
    cli.add_argument("--store", type=Path, help="ANPM checkpoint directory; defaults to the ordinary configured RAM store")
    cli.add_argument("--conversation-id", help="Session that owns this scene revision")
    cli.add_argument("--parent-run", type=Path, help="Previous rendered asset directory in this conversation")
    cli.add_argument("--source-only", action="store_true", help="Stop after recording inference and the generated module")
    cli.add_argument("--width", type=int, default=1024)
    cli.add_argument("--height", type=int, default=768)
    cli.add_argument("--backend", choices=("software","hardware"), default="software")
    cli.add_argument("--max-tokens", type=int, help="Optional teacher completion ceiling; defaults to the live slot capacity after tokenizing the request")
    args = cli.parse_args()
    if args.max_tokens is not None and args.max_tokens < 1:
        cli.error("--max-tokens must be positive")
    if args.store and args.mode == "inkling-only":
        cli.error("--store applies only to anpm-enabled")
    if not args.prompt.strip() or not all(1 <= v <= 2048 for v in (args.width,args.height)) or args.width * args.height > 2_097_152:
        cli.error("Supply a nonempty scene request and dimensions from 1 through 2048 (at most 2,097,152 pixels)")
    out = args.out.resolve()
    try:
        receipt = run_scene(args.prompt, args.mode, out, args.width, args.height, args.backend,
                            args.store, args.max_tokens, args.source_only,
                            parent_run=args.parent_run, conversation_id=args.conversation_id)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        cli.exit(1, f"Scene request failed: {exc}\n")
    if receipt["status"] == "deferred":
        print(f"ANPM deferred · {receipt['reason']}")
        return 2
    print(f"{receipt['route']} · {receipt['wall_ms']:.1f} ms · {out/('scene.mjs' if args.source_only else 'scene.png')}")
    if (out / "learning.json").is_file():
        lesson = json.loads((out / "learning.json").read_text())
        print(f"Scene learning {lesson['decision']} · {lesson.get('reason', lesson.get('graph_id'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
