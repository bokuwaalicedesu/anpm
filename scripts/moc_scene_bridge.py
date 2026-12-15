"""Route only requests carrying the explicit scene renderer contract (backed by C++20 libanpm_grounded.so)."""
import ctypes as C
import os
from pathlib import Path
import sys

from moc_native_grounded import lib as _grounded_lib, take_json as _grounded_take_json, to_json_bytes as _grounded_json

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
    req = {
        "prompt": prompt,
        "width": width,
        "height": height,
        "require_local": require_local,
        "submitted_prompt": run["prompt"],
    }
    if revision is not None:
        req["revision"] = [revision[0], revision[1]]
    root = Path(getattr(store, "path", store)).expanduser().resolve()
    out = C.c_void_p()
    rc = _grounded_lib().anpm_scene_bridge_handle(os.fsencode(root), _grounded_json(req), C.byref(out))
    if rc < 0:
        from moc_native_grounded import last_error

        raise ValueError(last_error())
    res = _grounded_take_json(out)
    run.update(
        variant="scene_generation",
        skill="scene_generation",
        training_junctions=[],
        graph={"primitives": {}},
        scene=res.get("scene") or {"width": width, "height": height},
    )
    run.pop("artifact_sha256", None)
    binding = res.get("binding") or {"prompt": prompt, "width": width, "height": height}
    stage("bind", "Match the scene context and requested object properties", "ok" if rc == 1 else "deferred", binding)
    if rc == 0:
        run["reason"] = res.get("reason")
        admission("miss", "Check for an admitted scene graph", "miss", reason=run["reason"])
        if require_local:
            run.update(route="deferred", execution_route="ANPM deferred", answer=None)
            stage("native", "Inkling inference", "skipped", {"execution": "ANPM-only trial"})
        return False
    graph = res["scene"]
    run.update(
        accepted=True,
        route="moc",
        route_kind="anpm_only",
        execution_route="ANPM only",
        program=["execute_scene_ir"],
        answer=res["answer"],
        scene=graph,
    )
    admission("hit", "Admitted scene graph", "ok", graph_id=graph["graph_id"])
    stage(
        "node_scene",
        "Evaluate scene operations and bind material ports",
        "ok",
        {
            "graph_id": graph["graph_id"],
            "nodes": len(graph["nodes"]),
            "edges": len(graph["edges"]),
            "overrides": graph["overrides"],
        },
    )
    stage("native", "Inkling inference", "skipped", {"teacher_positions": 0})
    stage("finish", "Emit Three.js scene for the isolated renderer", "ok", {"graph_id": graph["graph_id"]})
    return True
