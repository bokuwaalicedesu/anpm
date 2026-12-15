"""Use or teach a scoped transfer graph at the regular inference boundary."""
from time import perf_counter
from moc_transfer_learning import bind, learn, serve


def handle(prompt, store, reference, run, stage, admission, call, budget):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_transfer_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 1 and out.value:
            run.update(graph={"primitives": {}}, training_junctions=[])
            run.pop("artifact_sha256", None)
            apply_serve(take_json(out), run, stage, admission)
            return True
        if out.value:
            _sci_lib().anpm_science_free(out)
    frame = bind(prompt)
    if frame is None:
        return False
    run.update(variant="learned_transfer", skill="inventory_count", bindings=frame.bindings,
               graph={"primitives": {}}, training_junctions=[])
    run.pop("artifact_sha256", None)
    stage("bind", "Bind participants and quantities", "ok", frame.bindings)
    failure = None
    try:
        local = serve(store, frame)
    except (ValueError, ArithmeticError) as exc:
        local = None
        failure = str(exc)
    if local:
        run.update(accepted=True, route="moc", route_kind="anpm_only", execution_route="ANPM only",
                   answer=local["answer"], program=local["program"], learned_transfer=local)
        admission("hit", "Use verified transfer direction", "ok", contract=local["contract"])
        for i, (operation, value) in enumerate(zip(local["program"], (frame.base, frame.amount, local["value"]))):
            stage(f"node_transfer_{i}", "Evaluate " + operation, "ok",
                  {"node":i, "operation":operation, "operand_nodes":[0,1] if i==2 else [], "value":value})
        stage("native", "Teacher inference", "skipped", {"execution":"All transfer nodes ran locally."})
        return True
    reason = failure or "This construction has no verified direction in the current store."
    admission("miss", "Transfer needs the connected teacher", "miss", contract=frame.context, reason=reason)
    run["reason"] = reason
    started = perf_counter()
    try:
        primary = call(prompt, reference, general_text=True, max_tokens=budget)
    except (OSError, ValueError, RuntimeError) as exc:
        run.update(route="error", answer=None, reason=str(exc), prompt_rows=None, decode_rows=None)
        stage("native", "Teacher inference", "error", {"error":str(exc)})
        return True
    run.update(native=primary, answer=primary["answer"], ordinary_wall_ms=(perf_counter()-started)*1000,
               route=primary["route"], prompt_rows=primary["prompt_rows"], decode_rows=primary["decode_rows"])
    stage("native", "Teacher answered the original request", "executed",
          {"request_id":primary["id"], "output":primary["answer"], "teacher_provider":primary.get("teacher_provider"),
           "prompt_rows":primary["prompt_rows"],
           "decode_rows":primary["decode_rows"], "llama_cpp_timings":primary.get("engine_timings",{})})
    if failure:
        return True

    probes = []
    def ask(question):
        response = call(question, reference, general_text=True, max_tokens=budget)
        probes.append(response)
        return response

    started = perf_counter()
    try:
        learned = learn(store, frame, primary, ask, stage=stage)
    except (ValueError, ArithmeticError, RuntimeError, OSError) as exc:
        admission("rejected", "Transfer direction withheld", "abstain", contract=frame.context, reason=str(exc))
    else:
        run["learned_transfer"] = learned
        admission("admitted", "Direction agreed with the teacher on both holders", "ok",
                  contract=learned["contract"], operation=learned["operation"], changed=learned["changed"])
    run["qualification"] = {"elapsed_ms":(perf_counter()-started)*1000, "teacher_calls":len(probes),
                            "prompt_positions":sum(p["prompt_rows"] for p in probes),
                            "decode_positions":sum(p["decode_rows"] for p in probes),
                            "teacher_request_ids":[p["id"] for p in probes]}
    return True
