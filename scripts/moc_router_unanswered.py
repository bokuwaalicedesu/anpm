"""Durable diagnostics for attempted user fallbacks with no complete teacher evidence."""
from hashlib import sha256
from time import time

from moc_ram import ensure_dir
from moc_router_cycle import _journal, _lock, _policy, _save


def completion_issue(native):
    """Return None only for a complete visible ordinary teacher receipt."""
    if not isinstance(native,dict) or not native:
        return "The ordinary teacher returned no usable receipt."
    if native.get("route") not in ("inkling", "teacher") or not isinstance(native.get("id"),str) or not native["id"].strip():
        return "The ordinary teacher receipt has no confirmed request identity."
    if native.get("finish_reason") != "eos":
        return "The teacher stopped before completion (" + str(native.get("finish_reason") or "unknown")[:80] + ")."
    if not isinstance(native.get("answer"),str) or not native["answer"].strip():
        return "The ordinary teacher completed with an empty visible answer."
    from moc_connected_teacher import valid_meter
    if not valid_meter(native):
        return "The ordinary teacher receipt has invalid position counts."
    return None


def enqueue_unanswered(store, *, prompt, request_id, reason, kind="request", image_present=False):
    """Record once per original request/kind. No teacher call, queue wakeup, or label."""
    if _policy(store)["mode"]=="off":
        return {"decision":"disabled"}
    if kind not in ("request","scene"):
        raise ValueError("Unknown fallback diagnostic kind")
    if not isinstance(request_id,str) or not 0 < len(request_id.strip()) <= 256:
        raise ValueError("Expected the original request identifier")
    if not isinstance(prompt,str) or not prompt.strip():
        raise ValueError("Missing original request")
    key=sha256(("unanswered\0"+kind+"\0"+request_id).encode()).hexdigest()
    root=_journal(store)
    with _lock(root/"mail.lock"):
        path=root/"unanswered"/(key+".json")
        duplicate=path.exists()
        if not duplicate:
            ensure_dir(path.parent)
            _save(path,dict(id=key,kind=kind,request_id=request_id,prompt=prompt,
                            image_present=bool(image_present),decision="unanswered",
                            reason=str(reason or "No complete teacher evidence.")[:1000],
                            created_at=time()))
    return {"id":key,"work_id":key,"decision":"duplicate" if duplicate else "unanswered"}
