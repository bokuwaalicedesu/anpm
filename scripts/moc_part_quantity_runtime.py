"""Serve a qualified portion-to-count graph and review the teacher's original observation."""
from moc_context_links import contract_id
from moc_part_quantity import PART_QUANTITY_CONTRACT, inspect_binding
from moc_part_quantity_teaching import evaluate, qualify


def handle(prompt, store, reference, run, stage, admission, call, budget, on_event):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_part_quantity_serve(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 1 and out.value:
            apply_serve(take_json(out), run, stage, admission)
            return True
        if out.value:
            _sci_lib().anpm_science_free(out)
    frame = inspect_binding(prompt)
    if frame is None:
        return False
    ctx = PART_QUANTITY_CONTRACT
    bindings = frame.bindings()
    run.update(variant="part_quantity", bindings=bindings)
    stage("bind", "Bind whole measure, measure per unit and requested share", "ok", bindings)
    try:
        scope_ready = True
        if frame.scope is not None:
            scope = frame.scope.contract()
            rule = store.lookup_execution(scope)
            scope_ready = bool(rule and rule.get("program") == ["resolve_selected_whole"])
            stage("scope", "Resolve the selected share to its measured whole", "ok" if scope_ready else "miss",
                  {"contract_id": contract_id(scope), **frame.scope.model_fields(), "admitted": scope_ready})
        record = store.lookup_execution(ctx) if scope_ready else None
        if record and record.get("numeric_qualified"):
            value, nodes = evaluate(record["graph"], frame)
            identity = contract_id(ctx)
            admission("hit", "Load verified unit-count calculation", "ok", contract=ctx, receipt_contract_id=identity)
            run.update(route="moc", accepted=True, answer=frame.format_answer(value),
                       program=record["program"], compiled_graph=record["graph"], contract_id=identity)
            for node in nodes:
                stage("node_" + str(node["node"]), node["operation"], "ok", node)
            stage("finish", "Return count in the requested unit", "ok", {"answer":run["answer"]})
            return True
        reason = ("A verified numerical graph is required." if scope_ready else
                  "The share names a container or its contents. This reference needs a teacher-verified relationship.")
        admission("miss", "Unit-count graph requires a teacher", "miss", contract=ctx, reason=reason)
    except (OSError, ArithmeticError, KeyError, ValueError) as exc:
        reason = str(exc)
        admission("unavailable", "Stored quantity graph could not run", "error", contract=ctx, reason=reason)
    run["reason"] = reason
    try:
        response = call(prompt, reference, general_text=True, max_tokens=budget, on_event=on_event)
    except (OSError, RuntimeError, ValueError) as exc:
        run.update(route="error", answer=None, prompt_rows=None, decode_rows=None)
        stage("native", "Unit-count request deferred to teacher", "error", {"error":str(exc)})
    else:
        run.update(route=response["route"], native=response, answer=response["answer"],
                   prompt_rows=response.get("prompt_rows"), decode_rows=response.get("decode_rows"))
        stage("native", "Teacher answers the original quantity question", "executed",
              {"request_id":response["id"], "stop":response["finish_reason"]})
    return True


def review(path, item):
    from moc_admission import ram_admission_store
    observations = []
    result = {"proposed_domain":item["proposed_domain"], "rules":[], "quantity_probes":observations}
    frame = inspect_binding(item["prompt"])
    primary = {"id":item["teacher_id"], "answer":item["teacher_answer"], "finish_reason":item["teacher_finish"],
               "route":"inkling" if item.get("teacher_adapter","native") == "native" else "teacher",
               "prompt_rows":item.get("prompt_positions"), "decode_rows":item.get("decode_positions"),
               **{k:item[k] for k in ("teacher_adapter","teacher_provider","teacher_identity","usage") if k in item}}
    if frame is None or item.get("image_present"):
        return {**result, "decision":"withheld", "reason":"The original text did not ground all quantity roles."}
    try:
        receipt = qualify(ram_admission_store(path), item["prompt"], frame, primary, observe=observations.append)
    except ValueError as exc:
        return {**result, "decision":"withheld", "reason":str(exc)}
    return {**result, "decision":"admitted" if receipt["admission"] == "admitted" else "verified",
            "reason": ("Teacher-grounded scope and numerical pathway passed changed-quantity and reference controls."
                       if frame.scope else "Teacher expression passed source, algebraic and changed-input checks."),
            **({"scope_contract_id": receipt["scope_id"], "scope": frame.scope.model_fields()} if frame.scope else {}),
            "contract_id":receipt["contract_id"], "graph":receipt["graph"], "qualification":receipt["evidence"]}
