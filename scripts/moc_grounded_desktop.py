"""Use the growing desktop ANPM with current request evidence and typed grounded graphs."""
from pathlib import Path
import subprocess
from time import perf_counter

import moc_clarification as clarification
import moc_grounded as grounded
import moc_oven_composition as oven
from moc_grounded_vision import read_ocr
from moc_ram import RamAdmissions


def live_oat_quote():
    # The same pinned public retail adapter used in the supported Inkling control.
    # Load it only for pricing requests; ordinary graph hits do no network I/O.
    from importlib import import_module
    return import_module("bench-supported-six").quote(None)


def handle(prompt, store, reference, image, run, stage, admission, native_control, on_event):
    request = grounded.bind(prompt.rstrip().rstrip(".?!").rstrip())
    target = oven.bind(prompt)
    if target is not None:
        request = {"domain":"oven","prompt":prompt,"target_unit":target}
    if request is not None:
        request["prompt"] = prompt
    if not isinstance(store, RamAdmissions) or (not request and image is None):
        return False
    domain = request and request["domain"]
    context = grounded.contract(request) if request else None
    evidence = {"instant": reference.isoformat(), "image": image}
    reason = ""
    if domain == "retail":
        try:
            evidence["quote"] = live_oat_quote()
        except (OSError, ValueError, LookupError, subprocess.SubprocessError) as exc:
            reason = f"The retail quote is unavailable: {exc}"
    if image is not None and domain not in ("oven", "museum", "radio"):
        reason = "The selected operation does not consume the attached PNG."
    if image is not None and request is None and "oven" in prompt.casefold():
        reason = "The oven request must identify one setting and one target unit."
    if not reason and domain in ("oven", "museum", "radio") and image is None:
        reason = "This request needs an attached PNG."
    composed = None
    if target is not None:
        composed = oven.compose(store,image,target)
        result, reason = None, composed["reason"]
    elif not reason:
        result, reason = grounded.try_serve(store, request, **evidence)
    else:
        result = None
    if result is None and domain == "temperature" and image is None:
        # Earlier temperature admissions and the ordinary C/F teacher-first path remain usable.
        return False

    run.update(variant="grounded_desktop", bindings=request or {}, skill=domain, graph={"primitives": {}},
               training_junctions=[], router_work={}, reason=reason)
    sources = {}
    if image is not None:
        sources["attachment"] = Path(image).name
    if "quote" in evidence:
        sources["retail_quote"] = evidence["quote"]
    if domain == "calendar":
        sources["clock"] = reference.isoformat()
    run["evidence"] = sources
    run.pop("artifact_sha256", None)
    run["graph_policy"] = grounded.POLICY
    stage("bind", "Bind request and supplied evidence", "ok" if request else "abstain",
          {"domain": domain, "evidence": sources, "authority": "Grounded request grammar"})
    if composed is not None:
        trace = run["context_trace"] = composed["trace"]
        run.update(variant="oven_temperature_composition",skill="oven",bindings=trace["bindings"])
        stage("plan", "Oven → temperature dendrite", "ok" if composed["answer"] else "deferred",
              {"pathways":trace["pathways"],"edges":trace["edges"],"dendrite":trace["link"],"bindings":trace["bindings"],"reason":reason})
        if trace["nodes"]:
            route = "ANPM + OCR" if composed["answer"] else "ANPM → Inkling fallback + OCR"
            values = {n["id"]:n["value"] for n in trace["nodes"]}
            for path in trace["pathways"]:
                executed = [n for n in trace["nodes"] if n["contract_id"] == path["contract_id"]]
                if executed:
                    admission("hit", path["role"], "ok", contract=path["contract"], execution_route=route)
                    for node in executed:
                        consumed = [values[i] for i in node["inputs"]]
                        if node["op"] in ("source_celsius","source_fahrenheit"):
                            consumed = [trace["bindings"]["number"],trace["bindings"]["source_unit"]]
                        elif node["op"] == "source_png":
                            consumed = [str(image)]
                        stage("node_"+node["id"], node["op"].replace("_"," ").capitalize(), "ok",
                              {"node":node["local_index"],"node_id":node["id"],"operation":node["op"],
                               "operand_nodes":node["inputs"],"input_value":consumed,"output_value":node["value"],
                               "execution_us":node["execution_us"],"candidate_only":False})
        if composed["answer"]:
            run.update(accepted=True, route="moc",route_kind="anpm_evidence",execution_route=route,
                       answer=composed["answer"],program=[n["op"] for n in trace["nodes"]])
            stage("native","Inkling inference","skipped",{"execution":reason})
            stage("finish","Answer from oven and temperature pathways","ok",{"answer":run["answer"]})
            return True
    if result:
        medium = {"oven": "OCR", "museum": "OCR", "radio": "OCR", "retail": "retail quote", "calendar": "clock"}.get(domain)
        run["execution_route"] = f"ANPM + {medium}" if medium else "ANPM only"
        run["route_kind"] = "anpm_evidence" if medium else "anpm_only"
        graph = store.lookup_execution(context)["graph"]
        names = [n["op"] for n in graph["nodes"]]
        admission("hit", "Previously validated procedure", "ok", contract=context, execution_route=run["execution_route"])
        run.update(accepted=True, route="moc", answer=result["answer"], program=names, compiled_graph=graph)
        stage("plan", "Load typed graph", "ok", {"program": names, "candidate_only": False,
              "origin": "teacher_graph", "operand_edges": [n["inputs"] for n in graph["nodes"]]})
        for node in result["nodes"]:
            i, op = node["node"], node["op"]
            inputs = [result["nodes"][j]["output"] for j in node["inputs"]]
            stage(f"node_{i}_{op}", op.replace("_", " ").capitalize(), "ok",
                  {"node": i, "operation": op, "input_value": inputs, "output_value": node["output"],
                   "operand_nodes": node["inputs"], "candidate_only": False})
        stage("native", "Inkling inference", "skipped", {"execution": reason})
        stage("finish", "Answer from admitted procedure", "ok", {"answer": run["answer"]})
        return True

    admission("miss" if request else "unrecognized", "ANPM deferred to Inkling", "miss",
              **({"contract": context} if context else {}), reason=reason)
    teacher_inputs = dict(sources)
    lines = None
    if image is not None:
        # The local observer serves a text-only GGUF. Pass measured text and layout
        # from the selected pixels so the teacher knows exactly what it received.
        try:
            lines = composed["lines"] if composed and composed["lines"] is not None else read_ocr(image)
            teacher_inputs["OCR from the attached PNG"] = [
                {"text": line.text, "bounds": [line.left, line.top, line.right, line.bottom]} for line in lines
            ]
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            teacher_inputs["OCR error"] = str(exc)
    missing = clarification.oven_observation(target, image, lines)
    if clarification.try_serve(store, missing, run, stage, admission):
        return True
    teacher_inputs["missing information or gate decision"] = reason
    medium = "OCR" if "OCR from the attached PNG" in teacher_inputs else "retail quote" if "quote" in evidence else "clock" if domain == "calendar" else None
    run["execution_route"] = "ANPM → Inkling fallback" + (f" + {medium}" if medium else "")
    run["route_kind"] = "fallback"
    before = perf_counter()
    try:
        ordinary = native_control(prompt, reference, default_zone=run["default_zone"], on_event=on_event,
                                  max_tokens=2048, grounded_evidence=teacher_inputs,
                                  **({"clarification_choice":True} if missing is not None and missing.reason != "oven_missing_image" else {}))
        run["ordinary_wall_ms"] = (perf_counter() - before) * 1000
        run.update(answer=ordinary["answer"], native=ordinary, prompt_rows=ordinary["prompt_rows"],
                   decode_rows=ordinary["decode_rows"])
        stage("native", "Inkling with request evidence", "executed", {
            "request_id": ordinary["id"], "output": ordinary["answer"], "stop": ordinary["finish_reason"],
            "prompt_rows": ordinary["prompt_rows"], "decode_rows": ordinary["decode_rows"],
            "evidence_inputs": list(teacher_inputs), "qualifying_pathway": False,
            "clarification_candidate":missing is not None})
        clarification.learn(store, missing, ordinary, run, stage, admission)
        if run.get("phrase_learning",{}).get("status") == "unseen":
            from moc_phrase_learning import observe_fallback
            observe_fallback(store,run,lines,stage)
    except (OSError, RuntimeError, ValueError) as exc:
        run.update(route="error", execution_route="Inkling request failed", route_kind="error", answer=None, prompt_rows=None, decode_rows=None)
        stage("native", "Inkling inference", "error", {"error": str(exc)})
    return True
