"""Durable, asynchronous nomination and verified rule publication for the native router."""

import argparse
from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
import base64
import fcntl
import json
import os
from pathlib import Path
import re
import plistlib
import tempfile
import threading
import zlib
import subprocess
import sys
import time
from urllib.parse import urlsplit

from inkling import save_report
from moc_ram import ensure_dir, fsync_dir

ROOT = Path(__file__).resolve().parents[1]
SCENES = ROOT / "research/scene-renderer"
FOLDER = "router-teaching-v1"
HEX = re.compile(r"[a-f0-9]{64}")
SCHEMA = "anpm.router.rules.v1"


def _path(store):
    return Path(getattr(store, "path", store)).expanduser().resolve()


def _policy(store):
    mode = os.getenv("ANPM_ROUTER_TEACHING", "auto")
    if mode not in {"auto", "on", "off", "manual"}:
        raise ValueError("Unknown router teaching mode")
    if mode == "auto":
        personal = Path(
            os.getenv(
                "ANPM_CHECKPOINT_DIR",
                Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state")) / "anpm/pathways",
            )
        )
        mode = "on" if _path(store) == personal.expanduser().resolve() else "off"
    return dict(
        mode=mode,
        batch=max(1, int(os.getenv("ANPM_ROUTER_BATCH_SIZE", "8"))),
        max_wait=max(0, float(os.getenv("ANPM_ROUTER_MAX_WAIT_S", "12"))),
        retry=max(1, float(os.getenv("ANPM_ROUTER_RETRY_S", "60"))),
        reserve=max(10, float(os.getenv("ANPM_ROUTER_RESERVE_PERCENT", "10"))),
    )


def enabled(store):
    """Off bypasses active learned rules and foreground feedback capture together."""
    return _policy(store)["mode"] != "off"


def _read(path):
    return json.loads(path.read_bytes())


def _save(path, obj):
    save_report(path, obj)
    fsync_dir(path.parent)


@contextmanager
def _lock(path, blocking=True):
    ensure_dir(path.parent)
    with path.open("a") as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
        else:
            yield True


def _empty():
    return {"schema": SCHEMA, "generation": 0, "rules": [], "conflicts": []}


BANK_MAGIC = b"ARTR1"
MAX_BANK = 64 * 1024 * 1024


def _unpack(blob):
    if len(blob) < 38 or len(blob) > MAX_BANK or not blob.startswith(BANK_MAGIC):
        raise ValueError("Invalid router bank size or format")
    if sha256(blob[:-32]).digest() != blob[-32:]:
        raise ValueError("Router bank checksum mismatch")
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(blob[len(BANK_MAGIC) : -32], MAX_BANK + 1)
        if len(raw) > MAX_BANK or not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid router bank frame")
        value = plistlib.loads(raw, fmt=plistlib.FMT_BINARY)
        if (
            value.get("schema") != SCHEMA
            or not isinstance(value["rules"], list)
            or not isinstance(value["conflicts"], list)
            or type(value["generation"]) is not int
        ):
            raise ValueError("Incompatible learned-router generation")
        return value
    except (zlib.error, plistlib.InvalidFileException, KeyError, AttributeError) as exc:
        raise ValueError("Damaged router bank") from exc


def _publish(root, model):
    # Binary plist interns repeated strings and numbers in an indexed object table.
    # Only verified serving fields enter the bank. Probe receipts stay in the SSD journal.
    raw = plistlib.dumps(model, fmt=plistlib.FMT_BINARY, sort_keys=True)
    image = BANK_MAGIC + zlib.compress(raw, level=3)
    blob = image + sha256(image).digest()
    if _unpack(blob) != model:
        raise ValueError("Router bank did not pass round-trip verification")
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(tmp, root / "model.bin")
            fsync_dir(root)
        finally:
            tmp.unlink(missing_ok=True)


@lru_cache(maxsize=8)
def _cached(filename, inode, modified, size):
    if size > MAX_BANK:
        raise ValueError("Oversized router bank")
    return _unpack(Path(filename).read_bytes())


def _load_bank(store):
    path = _path(store) / FOLDER / "model.bin"
    try:
        stat = path.stat()
    except FileNotFoundError:
        return _empty()
    return _cached(str(path), stat.st_ino, stat.st_mtime_ns, stat.st_size)


def active_model(store):
    """Immutable by convention. A damaged generation defers to ordinary inference via C++20 libanpm_workers.so."""
    import ctypes as _C
    from moc_native_workers import lib as _wrk_lib, take_json
    out = _C.c_void_p()
    rc = _wrk_lib().anpm_router_cycle_active_model(str(_journal(store).parent).encode("utf-8"), _C.byref(out))
    if rc == 1 and out.value:
        return take_json(out)
    return _empty()


def _teacher_data(native):
    if not isinstance(native, dict) or native.get("route") not in ("inkling", "teacher") or not native.get("id"):
        return None
    positions = (native.get("prompt_rows"), native.get("decode_rows"))
    from moc_connected_teacher import valid_meter
    if not valid_meter(native):
        return None
    return dict(
        teacher_id=native["id"],
        teacher_provider=native.get("teacher_provider", "Inkling 2 Mini"),
        teacher_adapter=native.get("teacher_adapter", "native"),
        teacher_answer=native.get("answer") or "",
        teacher_finish=native.get("finish_reason"),
        prompt_positions=positions[0],
        decode_positions=positions[1],
        **{k:native[k] for k in ("usage","teacher_identity") if k in native},
    )


def enqueue_text(store, *, prompt, run, kick=True):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1":
        import ctypes as C
        import moc_native_workers as native_queue
        out = C.c_void_p()
        if native_queue.lib().anpm_router_cycle_enqueue_text(
                os.fsencode(_path(store)), prompt.encode(), native_queue.to_json_bytes(run),
                0, C.byref(out)) != 1:
            native_queue.raise_workers()
        return native_queue.take_json(out)
    from moc_teaching_agenda import BACKGROUND
    native = _teacher_data(run.get("native"))
    route = run.get("route")
    confirmed_failure = route == "error" and run.get("direct_teacher_observed") is True
    if (
        not native
        or (route not in ("inkling", "teacher", "hybrid") and not confirmed_failure)
        or run.get("mode") in ("inkling-only", "control", "bypass", "anpm-only")
    ):
        return {"decision": "skipped", "reason": "No ordinary fallback receipt"}
    return _enqueue(
        store,
        dict(
            kind="request",
            execution_status=route,
            curriculum=BACKGROUND.get(),
            prompt=prompt,
            reference=run.get("instant"),
            default_zone=run.get("default_zone"),
            image_present=bool(run.get("image_present") or run.get("image")),
            admission=run.get("admission") or {},
            reason=run.get("reason"),
            bindings=run.get("bindings") or {},
            variant=run.get("variant"),
            count_scope_nomination=run.get("count_scope_nomination"),
            concept={key: run["concept_explanation"][key] for key in (
                "root_id", "subject", "facet", "graph_id", "claim_id", "source_id","teacher_id")
                if key in (run.get("concept_explanation") or {})},
            request_id=run.get("id"),
            **native,
        ),
        kick,
    )


def _native_scene_receipt(store, request):
    import ctypes as C
    import moc_native_workers as native_queue
    out = C.c_void_p()
    if native_queue.lib().anpm_router_cycle_enqueue_scene(
            os.fsencode(_path(store)), native_queue.to_json_bytes(request), 0, C.byref(out)) != 1:
        native_queue.raise_workers()
    return native_queue.take_json(out)


def enqueue_scene(
    store, *, prompt, inference, learning=None, teacher_program=None, candidate_ids=(), kick=True, parent_scene=None
):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1":
        request = dict(prompt=prompt, inference=inference, learning=learning, parent_scene=parent_scene,
                       candidate_ids=list(candidate_ids),
                       teacher_program_b64=base64.b64encode(teacher_program).decode("ascii")
                       if isinstance(teacher_program, bytes) else None)
        return _native_scene_receipt(store, request)
    if (
        inference.get("mode") != "anpm-enabled"
        or inference.get("engine_route") != "inkling"
        or not inference.get("teacher_request_id")
        or not inference.get("prompt_positions")
    ):
        return {"decision": "skipped", "reason": "No ordinary scene fallback receipt"}
    learning = learning or {}
    qualified = (
        learning.get("decision") == "admitted"
        and learning.get("teacher_request_id") == inference["teacher_request_id"]
        and isinstance(teacher_program, bytes)
        and bool(teacher_program)
        and inference.get("finish_reason") == "eos"
        and bool(HEX.fullmatch(learning.get("original_png_sha256") or ""))
        and learning["original_png_sha256"] == learning.get("reconstructed_png_sha256")
    )
    candidates = sorted(
        {
            key
            for key in candidate_ids
            if isinstance(key, str) and HEX.fullmatch(key) and key != learning.get("graph_id")
        }
    )
    item = dict(
        kind="scene",
        prompt=prompt,
        request_id=inference.get("request_id"),
        teacher_id=inference["teacher_request_id"],
        teacher_finish=inference.get("finish_reason"),
        prompt_positions=inference["prompt_positions"],
        decode_positions=inference.get("decode_positions", 0),
        reason=inference.get("reason"),
        candidate_ids=candidates,
        teacher_module_sha256=inference.get("module_sha256"),
        teacher_png=learning.get("original_png_sha256"),
        qualified=bool(qualified),
        teacher_graph_id=learning.get("graph_id"),
        teacher_program=base64.b64encode(teacher_program).decode("ascii") if qualified else None,
    )
    if parent_scene and qualified and isinstance(inference.get("scene_revision"), dict):
        item.update(parent_scene=parent_scene, child_revision=inference["scene_revision"],
                    review_key="scene-pair-v2/" + item["teacher_id"] + "/" + parent_scene["revision"]["revision_id"])
    return _enqueue(store, item, kick)


def _journal(store):
    return _path(store) / FOLDER


def _enqueue(store, item, kick):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1" and item.get("variant") == "preservation":
        return _native_scene_receipt(store, {"preservation_review": item})
    cfg = _policy(store)
    if cfg["mode"] == "off":
        return {"decision": "disabled"}
    if not isinstance(item.get("prompt"), str) or not item["prompt"].strip():
        raise ValueError("Missing original request")
    identity = item["agenda_key"] if item["kind"] in ("facet","inquiry","boundary","component") else item.get("review_key", item["teacher_id"])
    key = sha256((item["kind"] + "\0" + identity).encode()).hexdigest()
    root = _journal(store)
    # Wake and enqueue use the same mailbox lock as the worker's final empty check.
    with _lock(root / "mail.lock"):
        pending = root / "pending" / (key + ".json")
        done = root / "done" / pending.name
        # Receipts publish in done/ before pending/ is unlinked. Reading pending first
        # also covers a racing promotion without requiring its potentially heavy proof under this lock.
        existing = None
        for candidate in (pending, done):
            try:
                existing = _read(candidate)
                break
            except FileNotFoundError:
                continue
        duplicate = existing is not None
        if duplicate and item["kind"] not in ("facet","inquiry","boundary","component"):
            if any(
                existing.get(k) != item.get(k)
                for k in ("kind", "prompt", "teacher_id", "teacher_answer", "teacher_module_sha256")
            ):
                raise ValueError("Conflicting fallback observations claim the same teacher request ID")
        if not duplicate:
            ensure_dir(pending.parent)
            _save(pending, dict(**item, id=key, created_at=time.time(), attempts=0))
        if kick and cfg["mode"] == "on" and not done.exists():
            _launch(store)
    return {"decision": "duplicate" if duplicate else "queued", "id": key, "work_id": key}


def _launch(store, *, upgrade_handoff=False):
    if os.getenv("ANPM_DESKTOP_NATIVE_QUEUE") == "1":
        return False
    root = _journal(store)
    filename = "upgrade-handoff.lock" if upgrade_handoff else "service.lock"
    with (root / filename).open("a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        # Inherit the open-file-description lock before the foreground process returns.
        # Closing our descriptor keeps the child's lease in place.
        worker = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--store",
                str(_path(store)),
                "--handoff-fd" if upgrade_handoff else "--service-fd",
                str(lease.fileno()),
            ],
            pass_fds=(lease.fileno(),),
            start_new_session=True,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        threading.Thread(target=worker.wait, daemon=True, name="router-worker-reaper").start()
        return True


CONCEPT_REVIEW_VERSION = "explanation-review-scoped-v2"


QUANTITY_REVIEW_VERSION = "part-quantity-review-v1"
SCALAR_REVIEW_VERSION = "scalar-worked-review-v2"
SCOPE_REVIEW_VERSION = "part-quantity-scoped-review-v7"
EVENT_REVIEW_VERSION = "missing-equal-daily-events-v3"


def revisit_quantity_reviews(store):
    """Offer original, complete, previously withheld receipts to the new verifier once."""
    return _revisit_quantity_reviews(store, QUANTITY_REVIEW_VERSION, scoped=False)


def revisit_scope_reviews(store):
    """Requalify withheld primary observations when a scoped verifier becomes available."""
    return _revisit_quantity_reviews(store, SCOPE_REVIEW_VERSION, scoped=True)


def _revisit_quantity_reviews(store, version, *, scoped):
    from moc_part_quantity import inspect_binding
    def eligible(row):
        frame = inspect_binding(row["prompt"])
        if not frame or bool(frame.scope) != scoped:
            return False
        if scoped:
            from moc_admission import ram_admission_store
            return not ram_admission_store(_path(store)).lookup_execution(frame.scope.contract())
        return True
    return _revisit_text_reviews(store, version, eligible)


CHOICE_SYMBOLIC_VERSION = "choice-role-symbolic-permission-v1"
CHOICE_PROOF_REVIEW_VERSION = "choice-role-complete-interventions-v1"
CHOICE_ROLE_REVIEW_VERSION = "choice-role-source-review-v4"
# The source review key stays stable so an upgrade cannot repeat a teacher call.
CHOICE_ROLE_READY_VERSION = "choice-role-after-counting-admission-v1"
CHOICE_REVIEW_VERSION = "ordered-repeated-choice-review-v1"
CHOICE_CLAUSE_VERSION = "choice-clause-equivalence-v1"
MISSING_SLOT_REVIEW = "named-slot-source-clarification-v5"
COUNT_CLARIFICATION_REVIEW = "count-clarification-membership-witness-v6"
FACTOR_REVIEW_VERSION = "integer-linear-factor-review-v6"


def revisit_event_count_reviews(store):
    from moc_admission import ram_admission_store
    from moc_event_count import bind

    def eligible(row):
        frame = bind(row["prompt"], row.get("reference"), row.get("default_zone") or "Asia/Tokyo")
        return frame and not ram_admission_store(_path(store)).lookup_execution(frame.contract())
    return _revisit_text_reviews(store, EVENT_REVIEW_VERSION, eligible)


def revisit_choice_reviews(store):
    from moc_repeated_choices import bind, CONTRACT
    return _revisit_numeric_reviews(store, CHOICE_REVIEW_VERSION, bind, CONTRACT)


def revisit_choice_clause_reviews(store):
    from moc_admission import ram_admission_store
    from moc_choice_clauses import source_shape
    from moc_repeated_choices import CONTRACT
    memory = ram_admission_store(_path(store))
    record = memory.lookup(CONTRACT)
    primary = (record or {}).get("provenance", {}).get("teacher_request_id")
    return _revisit_text_reviews(store, CHOICE_CLAUSE_VERSION,
                                 lambda row: primary and row.get("teacher_id") == primary and source_shape(row["prompt"]),
                                 decisions=("withheld","admitted","verified"))


def recover_choice_role_proofs(store, *, symbolic=False):
    from moc_admission import ram_admission_store
    from moc_choice_role_teaching import recover_validated_values,recover_symbolic_scope
    root = _journal(store)
    version = CHOICE_SYMBOLIC_VERSION if symbolic else CHOICE_PROOF_REVIEW_VERSION
    stamp = root/(version+".json")
    if stamp.is_file():
        return
    memory = ram_admission_store(_path(store))
    recovered = []
    for path in sorted((root/"done").glob("*.json")):
        row = _read(path)
        if row.get("kind") != "request" or not (row.get("role_form") or {}).get("requalified"):
            continue
        result = recover_symbolic_scope(memory,row) if symbolic else recover_validated_values(memory,row)
        if result is not None:
            recovered.append({"review":row["id"],"form":result})
    _save(stamp,{"recovered":recovered,"review_mode":"symbolic qualification" if symbolic else "archive replay",
                 **({} if symbolic else {"teacher_calls":0})})


def revisit_choice_role_reviews(store):
    from moc_admission import ram_admission_store
    from moc_choice_role_teaching import compatible
    from moc_repeated_choices import CONTRACT, bind as known, graph
    root = _journal(store)
    stamp = root / (CHOICE_ROLE_READY_VERSION + ".json")
    if stamp.is_file():
        return _read(stamp)
    if not enabled(store):
        return {"work_ids":[]}
    record = ram_admission_store(_path(store)).lookup_execution(CONTRACT)
    if not record or not record.get("numeric_qualified") or record.get("graph") != graph():
        return {"work_ids":[]}
    seen=set()
    def eligible(row):
        if row.get("decision")=="admitted" and not (row.get("role_parent") and row.get("role_form")):
            return False
        if row["prompt"] in seen or known(row["prompt"]) or not compatible(row):
            return False
        seen.add(row["prompt"])
        return True
    return _revisit_text_reviews(store, CHOICE_ROLE_REVIEW_VERSION, eligible, decisions=("withheld","admitted"),
                                 stamp_version=CHOICE_ROLE_READY_VERSION)


def revisit_factor_reviews(store):
    from moc_linear_factor import bind, CONTRACT
    return _revisit_numeric_reviews(store, FACTOR_REVIEW_VERSION, bind, CONTRACT, reuse_version="integer-linear-factor-review-v5")


def revisit_scalar_reviews(store):
    from moc_scalar_relation import bind, CONTRACT
    return _revisit_numeric_reviews(store, SCALAR_REVIEW_VERSION, bind, CONTRACT)


def _revisit_numeric_reviews(store, version, bind, contract, *, reuse_version=None):
    from moc_admission import ram_admission_store
    seen = set()
    def eligible(row):
        prompt = row["prompt"]
        if prompt in seen or bind(prompt) is None or ram_admission_store(_path(store)).lookup_execution(contract):
            return False
        seen.add(prompt)
        return True
    return _revisit_text_reviews(store, version, eligible, reuse_version=reuse_version)


def _revisit_text_reviews(store, version, eligible, *, reuse_version=None, decisions=("withheld",), stamp_version=None):
    if not enabled(store):
        return {"work_ids":[]}
    root = _journal(store)
    stamp = root / ((stamp_version or version) + ".json")
    if stamp.is_file():
        return _read(stamp)
    queued = []
    for path in sorted((root / "done").glob("*.json")):
        row = _read(path)
        if (row.get("kind") != "request" or row.get("decision") not in decisions
                or row.get("review_of") or row.get("image_present") or row.get("teacher_finish") != "eos"
                or row.get("execution_status") not in ("inkling", "teacher") or not row.get("teacher_answer")):
            continue
        if not eligible(row):
            continue
        item = {k:row[k] for k in ("kind", "execution_status", "curriculum", "prompt", "reference", "default_zone",
                "image_present", "admission", "reason", "bindings", "variant", "concept", "request_id",
                "teacher_id", "teacher_adapter", "teacher_provider", "teacher_answer", "teacher_finish",
                "prompt_positions", "decode_positions", "usage", "teacher_identity", "role_parent", "role_author", "role_target") if k in row}
        item.update(review_of=row["id"], review_key=version + "/" + row["id"])
        if reuse_version:
            key = reuse_version + "/" + row["id"]
            prior_id = sha256(("request\0"+key).encode()).hexdigest()
            prior_file = root/"done"/(prior_id+".json")
            if prior_file.exists():
                prior = _read(prior_file)
                if (prior.get("review_key")==key and prior.get("review_of")==row["id"]
                        and prior.get("teacher_id")==row["teacher_id"] and prior.get("prompt")==row["prompt"]):
                    item["reuse_probe_review"] = prior_id
        receipt = _enqueue(store, item, kick=False)
        if receipt["decision"] in ("queued", "duplicate"):
            queued.append(receipt["id"])
    result = {"work_ids":queued}
    _save(stamp, result)
    return result


def _recover_concept_reviews(store):
    """Once per verifier version, reconsider previously unrecognized, completed explanations."""
    root = _journal(store)
    stamp = root / (CONCEPT_REVIEW_VERSION + ".json")
    if stamp.is_file():
        return
    count = 0
    for path in sorted((root / "done").glob("*.json")):
        row = _read(path)
        if (row.get("kind") != "request" or row.get("variant") != "concept_explanation"
                or row.get("decision") != "withheld" or row.get("teacher_finish") != "eos"
                or row.get("review_key") or row.get("nomination_version") == 2):
            continue
        original = {k:row[k] for k in (
            "kind","execution_status","prompt","reference","default_zone","image_present",
            "admission","reason","bindings","variant","concept","curriculum","request_id","teacher_id","teacher_provider",
            "teacher_adapter","teacher_answer","teacher_finish","prompt_positions","decode_positions","usage","teacher_identity"
        ) if k in row}
        original.update(review_of=row["id"], review_key="explanation-nomination-v2/" + row["id"])
        result = _enqueue(store, original, kick=False)
        count += result["decision"] == "queued"
    _save(stamp, dict(queued=count))


ARCHIVE_REVIEW_VERSIONS = (
    CONCEPT_REVIEW_VERSION, QUANTITY_REVIEW_VERSION, SCOPE_REVIEW_VERSION,
    SCALAR_REVIEW_VERSION, FACTOR_REVIEW_VERSION, EVENT_REVIEW_VERSION,
    CHOICE_REVIEW_VERSION, CHOICE_CLAUSE_VERSION, CHOICE_PROOF_REVIEW_VERSION,
    CHOICE_SYMBOLIC_VERSION, COUNT_CLARIFICATION_REVIEW, MISSING_SLOT_REVIEW,
)


def _needs_upgrade(root):
    if not (root / "done").is_dir():
        return False
    if any(not (root / (v + ".json")).is_file() for v in ARCHIVE_REVIEW_VERSIONS):
        return True
    # An unavailable prerequisite should not launch an idle worker repeatedly.
    from moc_context_links import contract_id
    from moc_repeated_choices import CONTRACT
    return (not (root / (CHOICE_ROLE_READY_VERSION + ".json")).is_file()
            and (root.parent / (contract_id(CONTRACT) + ".apm")).is_file())


def resume(store):
    root = _journal(store)
    if _policy(store)["mode"] != "on" or not root.is_dir():
        return False
    with _lock(root / "mail.lock"):
        upgrade = _needs_upgrade(root)
        if not (upgrade or _pending(root)):
            return False
        if _launch(store):
            return True
        # A running worker can drain ordinary mail. An older worker can never
        # create a newer migration stamp. Arrange a single lease handoff at startup.
        return _launch(store, upgrade_handoff=True) if upgrade else False


def _finish_upgrade(store, handoff_fd):
    root = _journal(store)
    with os.fdopen(handoff_fd, "a"):
        with (root / "service.lock").open("a") as service:
            # Wait inside the kernel without polling the journal or holding the
            # mailbox. A second desktop shares the same upgrade-handoff lease.
            fcntl.flock(service, fcntl.LOCK_EX)
            # Even when another current worker already upgraded, it may have
            # received new mail during the transfer. The ordinary service closes
            # its final descriptor under mail.lock after checking that queue.
            fd = os.dup(service.fileno())
        _service(store, fd)


def status(store, work_id=None):
    if work_id is not None and not isinstance(work_id, str):
        return None
    import ctypes as _C
    from moc_native_workers import lib as _wrk_lib, take_json
    out = _C.c_void_p()
    wid_b = work_id.encode("utf-8") if work_id is not None else None
    rc = _wrk_lib().anpm_router_cycle_status(str(_journal(store).parent).encode("utf-8"), wid_b, _C.byref(out))
    if rc == 1 and out.value:
        return take_json(out)
    return None


def _receipt_summary(data):
    probes = data.get("probes", [])
    counts=[r[k] for r in probes if not r.get("reused_from_review") for k in ("prompt_positions","decode_positions")]
    counts.extend(p.get(k) for p in data.get("quantity_probes", []) if not p.get("reused_from_review")
                  for k in ("prompt_rows", "decode_rows"))
    counts.append(data.get("facet_positions",0))
    return {
        k: data[k]
        for k in ("id", "kind", "decision", "reason", "proposed_domain", "classification", "facet", "root_id", "teaching_issue", "claim_id", "scope", "five_w", "contract_id", "component", "source_id")
        if k in data
    } | {
        "prompt": (data.get("prompt") or "")[:160],
        "teacher_positions": sum(counts) if all(type(n) is int for n in counts) else None,
    }


def _check_ram(reserve):
    from moc_ram_guard import memory_snapshot, LowMemoryError

    snapshot = memory_snapshot()
    for scope, row in snapshot.items():
        if row["available_bytes"] * 100 <= row["total_bytes"] * reserve:
            raise LowMemoryError(f"Available RAM in {scope} reached the {reserve:g}% reserve.", snapshot)


def _native(query, labels):
    from path_native_client import ask, continue_visible_answer, DEFAULT_URL

    if labels is not None and (not labels or any(not isinstance(x, str) or not x.strip() or len(x) > 128 for x in labels)):
        raise ValueError("Invalid teacher choices")
    from moc_connected_teacher import adapter_id, complete
    if adapter_id() != "native":
        return complete([{"role":"user","content":query}], max_tokens=192, choices=labels or ())
    url = os.getenv("ANPM_NATIVE_URL", DEFAULT_URL)
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("The native router teacher requires a local observer")
    grammar = ("root ::= " + " | ".join(json.dumps(x) for x in labels) if labels is not None
               else 'root ::= line "\\n" line "\\n" line\nline ::= [A-Za-z] [A-Za-z \'-]{3,74}')
    with continue_visible_answer(query, "\n"):
        result = ask(
            query,
            base_url=url,
            namespace="anpm-router-teaching",
            mode="control",
            save=False,
            pieces=False,
            max_tokens=192,
            output_grammar=grammar,
        )
    return {
        key: result.get(key)
        for key in ("id", "answer", "finish_reason", "route", "prompt_rows", "decode_rows", "elapsed_ms")
    }


def _watched_native(query, labels, check):
    return _watched_call("--nominate-stdin", [query, labels], check, 180)


def _watched_call(command, inputs, check, timeout):
    # The teacher client can block on model service; terminate its HTTP client when RAM falls below reserve.
    with subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), command],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=ROOT,
    ) as proc:
        payload = json.dumps(inputs)
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                check()
                try:
                    stdout, stderr = proc.communicate(payload, timeout=0.5)
                except subprocess.TimeoutExpired:
                    payload = None
                    continue
                if proc.returncode:
                    raise RuntimeError("Local router teacher failed: " + stderr[-450:])
                return json.loads(stdout)
            raise RuntimeError("Local router teacher timed out")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _nomination(root, item, query, labels, teacher, check, receipts):
    if not isinstance(query, str) or not query.strip() or (labels is not None and (not labels or len(set(labels)) != len(labels))):
        raise ValueError("Invalid router nomination question")
    file = root / "probes" / item["id"] / (_digest([query, labels]) + ".json")
    expected_provider = item.get("teacher_provider", "Inkling 2 Mini")
    origin = item.get("reuse_probe_review")
    if not file.exists() and isinstance(origin,str) and HEX.fullmatch(origin):
        archived = root/"probes"/origin/file.name
        if archived.is_file():
            old = _read(archived)
            if (old.get("question_sha256")==sha256(query.encode()).hexdigest()
                    and old.get("choices")==(list(labels) if labels is not None else None)
                    and (labels is None or old.get("label") in labels)
                    and old.get("teacher_provider")==expected_provider
                    and (not item.get("teacher_identity") or old.get("teacher_identity")==item["teacher_identity"])):
                ensure_dir(file.parent)
                _save(file, {**old,"reused_from_review":origin})
    if file.is_file():
        receipt = _read(file)
        if receipt.get("teacher_provider", "Inkling 2 Mini") != expected_provider:
            raise ValueError("The saved router probe belongs to a different teacher")
        if item.get("teacher_identity") and receipt.get("teacher_identity")!=item["teacher_identity"]:
            raise ValueError("The qualification teacher identity differs from the source.")
    else:
        check()
        result = teacher(query, labels) if teacher else _watched_native(query, labels, check)
        data = _teacher_data(result)
        if (not data or data["teacher_finish"] != "eos" or
                (labels is not None and data["teacher_answer"].strip() not in labels) or
                (labels is None and not 0 < len(data["teacher_answer"].strip()) <= 512)):
            raise RuntimeError("Qualification teacher returned no completed allowed choice")
        if data["teacher_provider"] != expected_provider:
            raise ValueError("The connected model changed after the original teacher observation")
        receipt = dict(
            request_id=data["teacher_id"],
            teacher_provider=data["teacher_provider"],
            label=data["teacher_answer"].strip(),
            choices=list(labels) if labels is not None else None,
            prompt_positions=data["prompt_positions"],
            decode_positions=data["decode_positions"],
            elapsed_ms=result.get("elapsed_ms"),
            question_sha256=sha256(query.encode()).hexdigest(),
            **{k:data[k] for k in ("usage","teacher_identity") if k in data},
        )
        if item.get("teacher_identity") and receipt.get("teacher_identity")!=item["teacher_identity"]:
            raise ValueError("The qualification teacher identity differs from the source.")
        ensure_dir(file.parent)
        _save(file, receipt)
    receipts.append(receipt)
    check()
    return receipt["label"]


def _scene_families():
    if str(SCENES) not in sys.path:
        sys.path.insert(0, str(SCENES))
    import scene_relation_learning

    result = [("scene_pair", scene_relation_learning)]
    if (SCENES / "scene_studio_learning.py").is_file():
        import scene_studio_learning

        result.append(("scene_studio", scene_studio_learning))
    return result


def match_scene_rules(prompt, descriptor, program, model):
    families = dict(_scene_families())
    rules = [r for r in model.get("rules", []) if r.get("kind") == "scene" and r.get("family") in families]
    if not rules:
        return None
    target = sha256(program).hexdigest()
    hits = []
    for rule in rules:
        if rule.get("target_program_sha256") != target:
            continue
        hit = families[rule["family"]].bind_learned(prompt, descriptor, program, rule)
        if hit is not None:
            edits, evidence = hit
            hits.append(
                (edits, {**evidence, "learned_rule": rule["key"], "router_generation": model["generation"]})
            )
    return hits[0] if len(hits) == 1 else None


def _classify_scene(item, nominate, reason):
    choices = ["MATERIAL_EDIT", "NEW_SCENE", "AMBIGUOUS", "UNKNOWN"]
    question = (
        "Classify the requested scene task. MATERIAL_EDIT requests a material/color change; "
        "NEW_SCENE requests a layout or object; AMBIGUOUS is unresolved; UNKNOWN is outside these. "
        "Return only the chosen label. Request:\n" + item["prompt"]
    )
    return dict(decision="withheld", reason=reason, classification=nominate(question, choices), rules=[])


def _teach_scene(item, nominate):
    from moc_ram import RamAdmissions

    families = _scene_families()
    from scene_pathways import records

    if item.get("variant") == "preservation":
        from scene_preservation import teach as teach_preservation
        return teach_preservation(item, RamAdmissions(item["store"]), nominate)
    if item.get("parent_scene"):
        from scene_edit_feedback import teach as teach_color_pair
        result = teach_color_pair(item, RamAdmissions(item["store"]), nominate)
        if result is not None:
            return result
    if not item["qualified"] or not item["candidate_ids"]:
        return _classify_scene(
            item, nominate, "No validated reconstruction and pre-existing target to compare."
        )
    supported = [
        (family, adapter, parsed)
        for family, adapter in families
        if (parsed := adapter.parse_request(item["prompt"])) is not None
    ]
    if not supported:
        return _classify_scene(
            item, nominate, "The complete request is outside the registered scene verifiers."
        )
    targets = set(item["candidate_ids"])
    teacher_program = base64.b64decode(item["teacher_program"], validate=True)
    candidates = []
    store = RamAdmissions(item["store"])
    source_id = item.get("teacher_graph_id")
    if not isinstance(source_id, str) or not HEX.fullmatch(source_id):
        return _classify_scene(item, nominate, "Missing source graph admission.")
    from scene_pathways import _payload, decode, OP

    ctx, _, observed = decode(_payload(store, source_id))
    teacher_entry = store.lookup(ctx) or {}
    proof = teacher_entry.get("provenance", {})
    if (
        observed != teacher_program
        or teacher_entry.get("program") != [OP, source_id]
        or proof.get("teacher_request_id") != item["teacher_id"]
        or proof.get("teacher_module_sha256") != item.get("teacher_module_sha256")
        or proof.get("original_png_sha256") != item["teacher_png"]
    ):
        return _classify_scene(
            item, nominate, "Teacher source admission disagrees with the recorded evidence."
        )
    for graph_id, _, descriptor, program in records(store):
        if graph_id not in targets:
            continue
        for family, adapter, parsed in supported:
            if not adapter.supports_target(parsed, program, descriptor):
                continue
            if family == "scene_pair":
                left, right = parsed["roles"]
                question = (
                    "In the rendered viewer's coordinates, classify the FIRST object's horizontal relation to "
                    "the SECOND. L means first on the left, R first on the right, X unknown, ambiguous, "
                    "or imposing any extra distance/contact constraint. Return L, R, or X.\n"
                    f"First: {left['noun']}. Second: {right['noun']}. Surface relation: {parsed['phrase']}."
                )
                choices = ["L", "R", "X"]
            else:
                question, choices = adapter.teacher_question(item["prompt"], parsed, descriptor, program)
            label = nominate(question, choices)
            rule = adapter.verify_lesson(item["prompt"], teacher_program, program, descriptor, label)
            if rule is not None:
                key = _digest([family, graph_id, rule["phrase"]])
                candidates.append(
                    {
                        **rule,
                        "family": family,
                        "kind": "scene",
                        "key": key,
                        "label": label,
                        "scene_id": graph_id,
                    }
                )
    if len(candidates) == 1:
        return dict(
            decision="verified",
            reason="Teacher nomination and independently verified scene evidence agree.",
            rules=candidates,
        )
    if len(candidates) > 1:
        return dict(
            decision="withheld", reason="Multiple scene graphs satisfied the proposed rule.", rules=[]
        )
    return _classify_scene(item, nominate, "No nomination satisfied the teacher and target geometry guards.")


def _teach(item, nominate):
    from moc_connected_teacher import adapter_id, teacher_configuration
    if item.get("teacher_adapter")=="http" and item.get("teacher_identity")!=teacher_configuration():
        return dict(decision="withheld", rules=[], reason="The connected HTTP teacher changed after this observation.")
    if item.get("teacher_adapter", "native") != adapter_id():
        return dict(decision="withheld", rules=[], reason="The connected teacher adapter changed after this observation.")
    if item.get("teacher_finish") != "eos" or (
        item["kind"] == "request" and not (item.get("teacher_answer") or "").strip()
    ):
        return dict(
            decision="withheld",
            reason="The foreground teacher supplied no completed visible evidence.",
            rules=[],
        )
    if item["kind"] == "scene":
        return _teach_scene(item, nominate)
    import moc_router_text

    if item.get("execution_status") == "error":
        from moc_admission import ram_admission_store

        predicted = nominate(*moc_router_text.domain_question(item, ram_admission_store(item["store"])))
        return dict(
            decision="withheld",
            proposed_domain=predicted,
            rules=[],
            reason="The foreground teacher completed, but the original request subsequently failed.",
        )
    from moc_food_router_feedback import teach as teach_food_roles
    food = teach_food_roles(item, nominate)
    if food is not None:
        return food
    if item.get("concept") or item.get("variant") == "concept_explanation":
        from moc_teaching_agenda import teach_concept_wording
        result = teach_concept_wording(item, nominate)
        if result is not None:
            return result
    return moc_router_text.teach(item, nominate)


def _merge(model, prepared):
    by_key = {(r.get("family", "request"), r["key"]): r for r in model["rules"]}
    conflicts = {tuple(row) for row in model["conflicts"]}
    for packet in prepared:
        for source in packet.get("rules", []):
            rule = {k: v for k, v in source.items() if k != "proof"}
            rule.setdefault("family", "request")
            rule.setdefault("kind", "request")
            if not isinstance(rule.get("key"), str) or not isinstance(rule.get("label"), str):
                raise ValueError("Verified rules require stable string key and label")
            key = (rule["family"], rule["key"])
            if key in conflicts:
                continue
            if key in by_key:
                if by_key[key]["label"] != rule["label"]:
                    conflicts.add(key)
                    del by_key[key]
            else:
                by_key[key] = rule
    rules = [by_key[key] for key in sorted(by_key)]
    conflict_rows = [list(key) for key in sorted(conflicts)]
    changed = model["rules"] != rules or model["conflicts"] != conflict_rows
    return dict(
        schema=SCHEMA, generation=model["generation"] + int(changed), rules=rules, conflicts=conflict_rows
    ), changed


def _retry(marker, item, reason, interval):
    attempts = item.get("attempts", 0) + 1
    _save(
        marker,
        {
            **item,
            "attempts": attempts,
            "reason": reason,
            "next_attempt": time.time() + min(900, interval * (2 ** min(5, attempts - 1))),
        },
    )


def _pending(root):
    entries = []
    pause_components = os.getenv("ANPM_COMPONENT_CURRICULUM", "on") == "off"
    for path in (root / "pending").glob("*.json"):
        try:
            if pause_components and _read(path).get("kind") == "component":
                continue
            entries.append((path.stat().st_mtime_ns, path))
        except FileNotFoundError:  # a concurrent worker completed this item
            continue
    return [path for _, path in sorted(entries)]


def drain(store, *, teacher=None, verifier=None, check=None, force=True):
    """Process one bounded batch now. Fixture callables are injectable for deterministic tests."""
    root = _journal(store)
    cfg = _policy(store)
    if cfg["mode"] == "off" or not (root / "pending").is_dir():
        return dict(decision="idle", completed=0)
    check = check or (lambda: _check_ram(cfg["reserve"]))
    verifier = verifier or _teach
    with _lock(root / "cycle.lock", blocking=False) as acquired:
        if not acquired:
            return dict(decision="busy", completed=0)
        return _batch(store, root, cfg, check, teacher, verifier, force)


def _batch(store, root, cfg, check, teacher, verifier, force):
    packets = []
    failed = []
    # Any prior publication that reached its done receipt can skip the remaining unlink.
    for marker in _pending(root):
        done = root / "done" / marker.name
        if done.is_file():
            marker.unlink(missing_ok=True)
            fsync_dir(marker.parent)
            continue
        item = _read(marker)
        if not force and item.get("next_attempt", 0) > time.time():
            continue
        staged = root / "prepared" / marker.name
        if not force and not staged.is_file() and item["kind"] in ("facet", "inquiry", "boundary", "component"):
            from moc_auto_sleep import _foreground
            active, last_ns = _foreground(_path(store))
            if active or time.monotonic_ns() - last_ns < 2_000_000_000:
                continue
        try:
            check()
            if staged.is_file():
                result = _read(staged)
            else:
                probes = []

                def nominate(question, labels):
                    return _nomination(root, item, question, labels, teacher, check, probes)

                if item["kind"] == "component":
                    evaluated = _watched_call("--component-stdin", [str(_path(store)), item], check, 360)
                elif item["kind"] == "boundary":
                    evaluated = _watched_call("--boundary-stdin", [str(_path(store)), item], check, 360)
                elif item["kind"] == "facet":
                    evaluated = _watched_call("--facet-stdin", [str(_path(store)), item], check, 360)
                elif item["kind"] == "inquiry":
                    evaluated = _watched_call("--inquiry-stdin", item, check, 180)
                else:
                    evaluated = verifier({**item, "store": str(_path(store))}, nominate)
                    if evaluated.get("qualification_kind") == "part_quantity" and evaluated["decision"] == "proposed":
                        source = {**item, "proposed_domain":evaluated["proposed_domain"]}
                        evaluated = _watched_call("--quantity-stdin", [str(_path(store)), source], check, 360)
                if item["kind"] != "inquiry":
                    from moc_teaching_agenda import review_issue
                    evaluated.setdefault("teaching_issue", review_issue(item, evaluated))
                if evaluated.get("rules") and evaluated.get("decision") not in ("verified", "admitted"):
                    raise ValueError("Unverified router rule")
                if evaluated.get("rules") and not probes:
                    raise ValueError("A learned rule requires native nomination evidence")
                result = {**evaluated, "id": item["id"], "kind": item["kind"], "probes": probes}
                _merge(_empty(), [result])  # Validate this proposal before staging any part of the batch.
                ensure_dir(staged.parent)
                _save(staged, result)
            packets.append((marker, item, result))
        except (RuntimeError, ValueError, OSError, ImportError, KeyError) as exc:
            _retry(marker, item, str(exc), cfg["retry"])
            failed.append({"id": item["id"], "reason": str(exc)})
        if len(packets) + len(failed) >= cfg["batch"]:
            break
    if not packets and not failed:
        return dict(decision="idle", completed=0)
    model = _load_bank(store)  # Never overwrite a damaged generation.
    next_model, changed = _merge(model, [p[2] for p in packets])
    if changed:
        try:
            check()
        except RuntimeError as exc:
            for marker, item, _ in packets:
                _retry(marker, item, str(exc), cfg["retry"])
            return dict(decision="paused", completed=0, reason=str(exc), generation=model["generation"])
        _publish(root, next_model)
    for marker, item, packet in packets:
        done = root / "done" / marker.name
        ensure_dir(done.parent)
        # Preserve raw source evidence and full verifier proof on SSD only.
        receipt = {**item, **packet, "generation": next_model["generation"], "updated_at": time.time()}
        if (verifier is _teach and teacher is None and item["kind"] in ("scene", "request")
                and not item.get("curriculum")
                and (packet.get("decision") == "withheld" or
                     (packet.get("decision") in ("admitted", "verified")
                      and item.get("variant") != "concept_explanation"))):
            from moc_teaching_agenda import enqueue_inquiry
            enqueue_inquiry(store, item, packet)
        if verifier is _teach and teacher is None and item["kind"]=="request":
            from moc_count_scope_teacher import enqueue_scope
            scope_job=enqueue_scope(store,item,receipt)
            if scope_job:
                receipt["count_scope_review"]=scope_job
        _save(done, receipt)
        if item["kind"] == "scene" and item.get("parent_scene"):
            _save(root / "last-scene-edit.json", {"id": item["id"]})
        marker.unlink(missing_ok=True)
        fsync_dir(marker.parent)
        staged = root / "prepared" / marker.name
        staged.unlink(missing_ok=True)
        fsync_dir(staged.parent)
    # A miss and the lesson that unlocks it can be in the same batch. Both
    # receipts must be durable before we mark the archive scan complete.
    if not (root / (CHOICE_ROLE_READY_VERSION + ".json")).is_file():
        revisit_choice_role_reviews(store)
    report = dict(
        decision="finished" if packets else "retry",
        generation=next_model["generation"],
        published=changed,
        completed=len(packets),
        failed=failed,
        updated_at=time.time(),
        items=[_receipt_summary({**item, **packet}) for _, item, packet in packets[-32:]],
    )
    _save(root / "last-cycle.json", report)
    return report


def _service(store, fd):
    os.nice(8)
    root = _journal(store)
    cfg = _policy(store)
    try:
        _recover_concept_reviews(store)
        revisit_quantity_reviews(store)
        revisit_scope_reviews(store)
        revisit_scalar_reviews(store)
        revisit_factor_reviews(store)
        revisit_choice_reviews(store)
        if not _pending(root):
            revisit_choice_role_reviews(store)
        recover_choice_role_proofs(store)
        recover_choice_role_proofs(store,symbolic=True)
        revisit_choice_clause_reviews(store)
        from moc_count_clarification import revisit as revisit_count_clarifications
        revisit_count_clarifications(store)
        from moc_missing_slot import revisit as revisit_named_slots
        revisit_named_slots(store)
        revisit_event_count_reviews(store)
        while True:
            with _lock(root / "mail.lock"):
                markers = _pending(root)
                if not markers:
                    # Release the launcher lease while holding the mailbox lock, so an enqueue
                    # racing the last request must either wake this worker or create the next one.
                    os.close(fd)
                    fd = None
                    return
                times = []
                now = time.time()
                # Scheduling metadata only; expensive bodies load in the bounded batch.
                for marker in markers:
                    try:
                        times.append(marker.stat().st_mtime)
                    except FileNotFoundError:
                        continue
                if not times:
                    continue
                oldest = min(times)
            if len(markers) < cfg["batch"] and now < oldest + cfg["max_wait"]:
                time.sleep(min(1, max(0.05, oldest + cfg["max_wait"] - now)))
                continue
            result = drain(store, force=False)
            if result["decision"] in ("idle", "busy", "retry", "paused"):
                time.sleep(min(cfg["retry"], 5))
    finally:
        if fd is not None:
            os.close(fd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path)
    parser.add_argument("--service-fd", type=int)
    parser.add_argument("--handoff-fd", type=int)
    parser.add_argument("--nominate-stdin", action="store_true")
    parser.add_argument("--quantity-stdin", action="store_true")
    parser.add_argument("--scalar-probe-stdin", action="store_true")
    parser.add_argument("--role-probe-stdin", action="store_true")
    parser.add_argument("--event-probe-stdin", action="store_true")
    parser.add_argument("--component-stdin", action="store_true")
    parser.add_argument("--facet-stdin", action="store_true")
    parser.add_argument("--boundary-stdin", action="store_true")
    parser.add_argument("--inquiry-stdin", action="store_true")
    parser.add_argument("--work", action="store_true")
    args = parser.parse_args()
    if args.role_probe_stdin:
        from moc_choice_role_teaching import complete_worker_probe
        print(json.dumps(complete_worker_probe(json.load(sys.stdin))))
        return
    if args.event_probe_stdin:
        from moc_event_count import complete_split_probe
        print(json.dumps(complete_split_probe(json.load(sys.stdin))))
        return
    if args.scalar_probe_stdin:
        from moc_scalar_relation import complete_worked_probe
        print(json.dumps(complete_worked_probe(json.load(sys.stdin))))
        return
    if args.quantity_stdin:
        from moc_part_quantity_runtime import review
        store, item = json.load(sys.stdin)
        print(json.dumps(review(store, item)))
        return
    if args.component_stdin:
        from moc_component_curriculum import study
        store, item = json.load(sys.stdin)
        print(json.dumps(study(store, item)))
        return
    if args.boundary_stdin:
        from moc_boundary_curriculum import study
        store, item = json.load(sys.stdin)
        print(json.dumps(study(store, item)))
        return
    if args.inquiry_stdin:
        from moc_teaching_agenda import study_inquiry
        print(json.dumps(study_inquiry(json.load(sys.stdin))))
        return
    if args.facet_stdin:
        from moc_teaching_agenda import study_facet
        store, item = json.load(sys.stdin)
        print(json.dumps(study_facet(store, item)))
        return
    if args.nominate_stdin:
        query, choices = json.load(sys.stdin)
        print(json.dumps(_native(query, choices)))
    elif args.store and args.handoff_fd is not None:
        _finish_upgrade(args.store, args.handoff_fd)
    elif args.store and args.service_fd is not None:
        _service(args.store, args.service_fd)
    elif args.store and args.work:
        print(json.dumps(drain(args.store)))
    else:
        parser.error("Supply --store PATH --work")


if __name__ == "__main__":
    main()
