"""Use teacher-derived explanation graphs on the ordinary general-text route."""
from hashlib import sha256

import moc_explanation_lesson as lesson
import moc_explanation_memory as memory

ERRORS = (ValueError, OSError, ArithmeticError)


def lookup(prompt, store, run, stage, admission):
    from moc_native_science import apply_serve, lib as _sci_lib, store_is_native_ready, take_json
    if isinstance(prompt, str) and store_is_native_ready(store):
        import ctypes as _C
        out = _C.c_void_p()
        rc = _sci_lib().anpm_explanation_lookup(str(store.path).encode("utf-8"), prompt.encode("utf-8"), _C.byref(out))
        if rc == 1 and out.value:
            data = take_json(out)
            run.update(training_junctions=[], graph={"primitives": {}})
            run.pop("artifact_sha256", None)
            exp = data["explanation"]
            stage("explanation_lookup", "Look for a matching explanation in RAM", "started", {})
            stage("bind", "Bind requested parts to learned concepts", "ok", dict(data["bindings"]))
            apply_serve(data, run, stage, admission)
            stage("plan", "Follow explanation dependencies", "ok",
                  {"origin": "teacher_supported_explanation", "node_ids": exp["node_ids"],
                   "requested_node_ids": exp["roots"], "typed_edges": exp["edges"]})
            labels = exp.get("labels", {})
            for nid in exp["node_ids"]:
                label = labels.get(str(nid), "")
                stage(f"node_explanation_{nid}", f"Decode node {nid} · {label}", "ok",
                      {"node_id": nid, "teacher_supported_clause": "",
                       "incoming_links": [{"from_node": src, "relationship": memory.RELATIONS[kind]}
                                          for src, dst, kind in exp["edges"] if dst == nid]})
            for index, group in enumerate(exp["groups"], start=1):
                stage(f"explanation_group_{index}", f"Compose paragraph {index}", "ok",
                      {"output_root": group["root"], "visited_nodes": group["node_ids"], "paragraph": group["text"]})
            stage("native", "Inkling inference", "skipped", {"execution": "Resolved each requested part from RAM."})
            stage("finish", "Return the composed explanation", "ok", {"answer": run["answer"]})
            return True
        if out.value:
            _sci_lib().anpm_science_free(out)
    if not lesson.is_explanation_request(prompt):
        return False
    trace = {"roots": [], "groups": [], "node_ids": [], "edges": [], "state": "lookup"}
    run.update(variant="explanation_graph", skill="explanation", explanation=trace,
               training_junctions=[], graph={"primitives": {}})
    run.pop("artifact_sha256", None)
    stage("explanation_lookup", "Look for a matching explanation in RAM", "started", {})
    try:
        # Scoped facet records have a separate typed router and ledger checks.
        records = [row for row in memory.catalog(store) if "concept-facet-v1" not in row["terms"].get(1, [])]
        match = lesson.bind(prompt, records)
        resolved = None
        if match:
            roots = list(match["roots"])
            topic = match["topic"]
            trace.update(topic=topic, roots=roots)
            run["bindings"] = {"topic": topic, "requested_node_ids": roots}
            stage("bind", "Bind requested parts to learned concepts", "ok", dict(run["bindings"]))
            resolved = memory.explain(store, roots, topic=topic, groups=match["groups"])
    except ERRORS as exc:
        trace["state"] = "unavailable"
        run["reason"] = str(exc)
        admission("unavailable", "Explanation graph unavailable", "error", reason=run["reason"])
        return True
    if resolved is None:
        trace["state"] = "miss"
        run["reason"] = "No admitted explanation graph unambiguously covers the requested parts."
        admission("miss", "Look up explanation graph · teacher needed", "miss",
                  reason=run["reason"], requested_node_ids=trace["roots"])
        return True
    trace.update(state="hit", node_ids=resolved["node_ids"], groups=resolved["groups"],
                 edges=resolved["edges"], packed_bytes=resolved["packed_bytes"],
                 labels={str(step["node_id"]): step["label"] for step in resolved["steps"]})
    admission("hit", "Look up admitted explanation graph", "ok", requested_node_ids=roots,
              topic=topic, packed_bytes=resolved["packed_bytes"])
    stage("plan", "Follow explanation dependencies", "ok",
          {"origin": "teacher_supported_explanation", "node_ids": resolved["node_ids"],
           "requested_node_ids": roots, "typed_edges": resolved["edges"]})
    program = []
    for step in resolved["steps"]:
        i = step["node_id"]
        name = f"node_explanation_{i}"
        program.append(name)
        stage(name, f"Decode node {i} · {step['label']}", "ok",
              {"node_id": i, "teacher_supported_clause": step["text"],
               "incoming_links": [{"from_node": src, "relationship": memory.RELATIONS[kind]}
                                  for src, dst, kind in resolved["edges"] if dst == i]})
    for index, group in enumerate(resolved["groups"], start=1):
        stage(f"explanation_group_{index}", f"Compose paragraph {index}", "ok",
              {"output_root": group["root"], "visited_nodes": group["node_ids"], "paragraph": group["text"]})
    run.update(route="moc", route_kind="anpm_only", execution_route="ANPM only", accepted=True,
               answer=resolved["answer"], program=program, reason="All requested explanation parts were admitted.")
    stage("native", "Inkling inference", "skipped", {"execution": "Resolved each requested part from RAM."})
    stage("finish", "Return the composed explanation", "ok", {"answer": run["answer"]})
    return True


def admit_observation(store, prompt, ordinary, *, stage=lambda *args: None):
    """Offer a completed ordinary teacher observation to the same compiler used on fallback."""
    if not isinstance(ordinary, dict) or ordinary.get("route") != "inkling" or ordinary.get("finish_reason") != "eos":
        raise ValueError("A completed ordinary Inkling answer is required.")
    if not ordinary.get("id") or not isinstance(ordinary.get("answer"), str) or not ordinary["answer"].strip():
        raise ValueError("The visible teacher answer and its request ID are required.")
    if ordinary.get("prompt") is not None and ordinary["prompt"] != prompt:
        raise ValueError("Teacher prompt does not match the lesson.")
    if not lesson.is_explanation_request(prompt):
        raise ValueError("Unsupported explanation request.")
    stage("explanation_candidate", "Discover clauses in Inkling’s visible answer", "candidate",
          {"teacher_request_id": ordinary["id"]})
    candidate = lesson.compile_answer(prompt, ordinary)
    if not candidate:
        raise ValueError("The visible answer did not establish a supported explanation graph.")
    nodes = sorted(candidate["clauses"])
    edges = [list(edge) for edge in candidate["edges"]]
    witness = candidate["evidence"]
    if witness.get("teacher_answer") != ordinary["answer"] or witness.get("teacher_request_id") != ordinary["id"]:
        raise ValueError("Compiled evidence does not match the teacher observation.")
    stage("explanation_validate", "Validate teacher-supported clauses and relationships", "ok",
          {"node_ids": nodes, "typed_edges": edges, "source_sha256": sha256(ordinary["answer"].encode()).hexdigest()})
    evidence = memory.admit(store, **candidate)
    return dict(evidence, supported_node_ids=nodes, typed_edges=edges, teacher_request_id=ordinary["id"],
                paragraph_roles=witness["routing"]["groups"])


def learn(store, prompt, ordinary, run, stage, admission):
    try:
        result = admit_observation(store, prompt, ordinary, stage=stage)
    except ERRORS as exc:
        stage("explanation_lesson", "Explanation lesson withheld", "abstain", {"reason": str(exc)})
        admission("rejected", "Explanation graph was not admitted", "abstain", reason=str(exc))
    else:
        run["explanation"]["learned"] = result
        admission("admitted" if result["changed"] else "confirmed",
                  "Admit validated explanation" if result["changed"] else "Confirm existing explanation",
                  "ok", **result)
