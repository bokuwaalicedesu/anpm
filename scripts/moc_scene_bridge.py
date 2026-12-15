"""Route only requests carrying the explicit scene renderer contract."""
from pathlib import Path
import sys

MODULE = Path(__file__).resolve().parents[1] / "research" / "scene-renderer"

def scene_modules():
    if str(MODULE) not in sys.path:
        sys.path.insert(0, str(MODULE))
    import scene_pathways
    return scene_pathways


def handle(spec, store, run, stage, admission):
    if not isinstance(spec, tuple) or len(spec) not in (4, 5) or type(spec[3]) is not bool:
        raise ValueError("Invalid scene request binding")
    prompt, width, height, require_local = spec[:4]
    revision = spec[4] if len(spec) == 5 else None
    if revision is not None and (not isinstance(revision, tuple) or len(revision) != 2):
        raise ValueError("Invalid scene revision binding")
    scene = scene_modules()
    from scene_contract import request_text
    if run["prompt"] != request_text(prompt, width, height):
        raise ValueError("Scene arguments do not match the submitted prompt")
    graph = None
    candidates = [] if not require_local else None
    try:
        graph, reason = scene.lookup(store, prompt, width, height, candidates=candidates, **({"revision":revision} if revision else {}))
    except (OSError, ValueError) as exc:
        reason = f"Scene graph unavailable: {exc}"
    run.update(variant="scene_generation", skill="scene_generation", training_junctions=[],
               graph={"primitives": {}}, scene={"width": width, "height": height})
    run.pop("artifact_sha256", None)
    binding = {"prompt": prompt, "width": width, "height": height}
    if graph:
        binding["binding_evidence"] = graph["binding_evidence"]
    stage("bind", "Match the scene context and requested object properties", "ok" if graph else "deferred",
          binding)
    if graph is None:
        run["reason"] = reason
        if candidates is not None:
            run["scene"]["prior_scene_ids"] = candidates
        admission("miss", "Check for an admitted scene graph", "miss", reason=reason)
        if require_local:
            run.update(route="deferred", execution_route="ANPM deferred", answer=None)
            stage("native", "Inkling inference", "skipped", {"execution": "ANPM-only trial"})
        return False
    source = graph.pop("answer")
    run.update(accepted=True, route="moc", route_kind="anpm_only", execution_route="ANPM only",
               program=["execute_scene_ir"], answer=source, scene=graph)
    admission("hit", "Admitted scene graph", "ok", graph_id=graph["graph_id"])
    stage("node_scene", "Evaluate scene operations and bind material ports", "ok",
          {"graph_id": graph["graph_id"], "nodes": len(graph["nodes"]), "edges": len(graph["edges"]),
           "overrides": graph["overrides"]})
    stage("native", "Inkling inference", "skipped", {"teacher_positions": 0})
    stage("finish", "Emit Three.js scene for the isolated renderer", "ok", {"graph_id": graph["graph_id"]})
    return True
