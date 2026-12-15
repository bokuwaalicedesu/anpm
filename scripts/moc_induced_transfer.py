"""Transfer bounded observations and independently reproduce their admission on a local store.

The packet records the donor's model identity as self-asserted. Checksums cover the
observations and local verification can reproduce the rule, without authenticating
the model operator. An import never contacts a teacher or executes donor-supplied code.
"""
from hashlib import sha256
import math
import re

import moc_induced_teaching as teaching
from moc_connected_teacher import validate_structured
from moc_induced_program import describe
from moc_ram import encode, fsync_dir
from moc_ram_guard import guarded_training
from moc_router_cycle import _lock, _save
from moc_teacher_http import strict_json
from moc_teaching_loop import _where, claim_status

FORMAT = "anpm.induced-evidence.v2"
VERIFIER = "quoted-counts-v2"
ATTESTATION = "The donor reports the teacher identity. Its origin is self-asserted. The destination verifies the observations locally."
MAX_PACKET_BYTES = 256 * 1024
FILES = ("request", "demonstrations-query", "demonstrations", "challenges-query", "challenges", "source-audit-query", "source-audit")
CHECKS = {"target": True, "control": True}
HEXDIGEST = re.compile(r"[0-9a-f]{64}")


def _digest(value):
    return sha256(encode(value)).hexdigest()


def _same(left, right):
    # bool and integer are different types in receipts, even when Python compares them equal.
    return encode(left) == encode(right)


def _keys(value, names):
    if not isinstance(value, dict) or len(value) != len(names) or set(value) != set(names):
        raise ValueError("Unexpected fields in induced transfer evidence")


def _bounded(packet):
    # Apply structural limits before canonical serialization, including for in-process callers.
    budget = MAX_PACKET_BYTES
    nodes = 0
    def visit(value, depth):
        nonlocal budget, nodes
        nodes += 1
        if depth > 16 or nodes > 4096:
            raise ValueError("Induced transfer evidence is too deeply nested or large")
        if isinstance(value, str):
            budget -= len(value) + 2
        elif isinstance(value, (list, dict)):
            if len(value) > 1024:
                raise ValueError("Induced transfer evidence contains an oversized collection")
            for key in value:
                visit(key, depth+1)
                if isinstance(value, dict):
                    if not isinstance(key, str):
                        raise ValueError("Transfer field names must be strings")
                    visit(value[key], depth+1)
        elif type(value) is int and value.bit_length() > 64:
            raise ValueError("Oversized integer in transfer evidence")
        elif value is not None and type(value) not in (bool, int, float):
            raise ValueError("Invalid transfer evidence type")
        if budget < 0:
            raise ValueError("Invalid induced evidence checksum, version or size")
    visit(packet, 0)


def _job(store, key):
    parent = store.path / teaching.FOLDER
    job = teaching._job(parent, key)
    if job.resolve() != job or (job/"job.lock").is_symlink() or (parent/"import.lock").is_symlink():
        raise ValueError("Linked discovery job or lock directory")
    return job


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable() and bool(value.strip())


def _read(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_PACKET_BYTES:
        raise ValueError("Missing, linked or oversized local evidence")
    with path.open("rb") as stream:
        raw = stream.read(MAX_PACKET_BYTES + 1)
    if len(raw) > MAX_PACKET_BYTES:
        raise ValueError("Oversized local evidence")
    return strict_json(raw.decode("utf-8"))


def _identity(value):
    if (not isinstance(value, dict) or not {"model", "adapter"} <= value.keys()
            or value.keys() - {"model", "adapter", "endpoint_sha256", "revision"}
            or not _text(value["model"], 256) or not _text(value["adapter"], 256)
            or (value.get("revision") is not None and not _text(value["revision"], 256))):
        raise ValueError("Invalid donor-reported teacher identity")
    endpoint = value.get("endpoint_sha256")
    if endpoint is not None and (not isinstance(endpoint, str) or not HEXDIGEST.fullmatch(endpoint)):
        raise ValueError("Only a digest of the teaching endpoint may travel in a receipt")


def _observation(value, identity, schema):
    _keys(value, ("id", "teacher_identity", "answer", "structured", "usage", "elapsed_ms", "finish_reason"))
    if (not _text(value["id"], 256) or not _same(value["teacher_identity"], identity)
            or value["finish_reason"] not in ("stop", "eos") or not isinstance(value["answer"], str)
            or not 0 < len(value["answer"]) <= 16384
            or not _same(strict_json(value["answer"]), value["structured"])):
        raise ValueError("Incomplete or inconsistent teacher observation")
    validate_structured(value["structured"], schema)
    elapsed = value["elapsed_ms"]
    if type(elapsed) not in (int, float) or not 0 <= elapsed <= 86_400_000 or not math.isfinite(elapsed):
        raise ValueError("Invalid observation duration")
    usage = value["usage"]
    _keys(usage, ("kind", "input", "output", "total"))
    fields = [usage[k] for k in ("input", "output", "total")]
    if any(n is not None and (type(n) is not int or not 0 <= n <= 2**31-1) for n in fields):
        raise ValueError("Invalid observed teacher usage counts")
    adapter = identity["adapter"]
    kinds = ({"native_positions"} if adapter == "native" else {"provider_tokens", "unavailable"}
             if adapter == "http" else {"adapter_reported"})
    if (usage["kind"] not in kinds or (usage["kind"] == "unavailable") != all(n is None for n in fields)
            or (adapter != "http" and (None in fields or fields[0] == 0))
            or (None not in fields and fields[0] + fields[1] != fields[2])):
        raise ValueError("Observed usage kind and counts disagree")


def _packet(files, proof):
    body = dict(format=FORMAT, verifier=VERIFIER, attestation=ATTESTATION, observations=files, proof=proof)
    packet = {**body, "sha256": _digest(body)}
    if len(encode(packet)) > MAX_PACKET_BYTES:
        raise ValueError("Induced evidence exceeds the packet byte limit")
    return packet


def _proof(request, code, contract, source, demo, challenge, audit, aliases):
    graph = _digest(contract)
    code_hash = sha256(code).hexdigest()
    evidence = dict(observations=[demo["id"], challenge["id"], audit["id"]], source=source,
                    code_sha256=code_hash, aliases=aliases, port=contract["output_port"])
    witness = dict(domain=teaching.CLAIM, relation=graph, source_id=source, teacher_id=demo["id"],
                   checks=CHECKS, challenge=None, evidence=evidence)
    proof = dict(lesson_id=request["lesson_id"], contract=contract, graph_id=graph, source_id=source,
                 code_sha256=code_hash, evidence_id=_digest(witness), checks=CHECKS)
    return proof, witness


def _verify(store, packet):
    _bounded(packet)
    _keys(packet, ("format", "verifier", "attestation", "observations", "proof", "sha256"))
    if (packet["format"] != FORMAT or packet["verifier"] != VERIFIER or packet["attestation"] != ATTESTATION
            or len(encode(packet)) > MAX_PACKET_BYTES or
            _digest({k:v for k,v in packet.items() if k != "sha256"}) != packet["sha256"]):
        raise ValueError("Invalid induced evidence checksum, version or size")
    files = packet["observations"]
    _keys(files, FILES)
    request = files["request"]
    _keys(request, ("protocol", "lesson_id", "lesson", "teacher", "ports", "domain"))
    teaching._job(store.path / teaching.FOLDER, request["lesson_id"])
    if (request["protocol"] != "anpm.example-induction.v2" or not isinstance(request["lesson"], str)
            or not 1 <= len(request["lesson"].strip()) <= 4000
            or not _same(request["domain"], list(teaching.DOMAIN))):
        raise ValueError("Invalid source lesson or input domain")
    _identity(request["teacher"])
    # Rebuild in interface order, even if the transfer serialized object keys in sorted order.
    available = teaching._interface(store)
    ports = request["ports"]
    if (not isinstance(ports, dict) or "quantity" not in ports
            or any(k not in available or available[k] != v for k, v in ports.items())):
        raise ValueError("The destination lacks a matching verified consumer interface")
    ordered = {k: v for k,v in available.items() if k in ports}
    demo, held = files["demonstrations"], files["challenges"]
    messages, schema = teaching._example_request(request["lesson"], ordered)
    if not _same(files["demonstrations-query"], dict(messages=messages, schema=schema)):
        raise ValueError("Demonstration query differs from the locally reconstructed query")
    _observation(demo, request["teacher"], schema)
    aliases = teaching._surfaces(request["lesson"], demo["structured"])
    messages, schema, labels = teaching._challenge_request(request["lesson"], ordered, aliases)
    if not _same(files["challenges-query"], dict(messages=messages, schema=schema)):
        raise ValueError("Challenge query differs from the locally reconstructed query")
    _observation(held, request["teacher"], schema)
    from moc_induced_grounding import _audit_request
    audit = files["source-audit"]
    messages, schema = _audit_request(request["lesson"])
    if not _same(files["source-audit-query"], dict(messages=messages, schema=schema)):
        raise ValueError("Source audit query differs from the locally reconstructed query")
    _observation(audit, request["teacher"], schema)
    if len({held["id"], demo["id"], audit["id"]}) != 3:
        raise ValueError("Independent observations must have distinct teacher request IDs")
    code, stats, contract, source = teaching._qualify(request, demo, held, aliases, labels, audit)
    proof, witness = _proof(request, code, contract, source, demo, held, audit, aliases)
    if not _same(packet["proof"], proof):
        raise ValueError("Replayed graph, source, checks or evidence witness differs from the packet")
    return code, stats, aliases, labels, witness


def _installed(store, packet, verified, result):
    code, stats, aliases, _, witness = verified
    proof = packet["proof"]
    graph, source = proof["graph_id"], proof["source_id"]
    contract = proof["contract"]
    files = packet["observations"]
    key = files["request"]["lesson_id"]
    identity = files["request"]["teacher"]
    status = claim_status(store, teaching.CLAIM, graph, source)
    _, folder = _where(store, teaching.CLAIM, graph)
    record = store.lookup(contract)
    expected_meta = dict(verification=VERIFIER, contract=contract, aliases=aliases, domain=list(teaching.DOMAIN), source_id=source,
                         code_sha256=proof["code_sha256"], input_port=contract["input_port"],
                         output_port=contract["output_port"], lesson_id=key)
    observed = [files[name] for name in ("demonstrations", "challenges", "source-audit")]
    source_check = teaching._observed_source_check(files["request"], observed[0], aliases, observed[2], code)
    expected_result = dict(status="admitted", lesson_id=key, graph_id=graph, source_id=source, aliases=aliases,
                           input_port=contract["input_port"], output_port=contract["output_port"],
                           domain=list(teaching.DOMAIN), program=describe(code), code_bytes=len(code), search=stats,
                           source_check=source_check,
                           evidence_id=proof["evidence_id"], teacher_identity=identity,
                           calls=[{k:r[k] for k in ("id","usage","elapsed_ms")} for r in observed])
    if (not _same(result, expected_result) or not status["active"] or status["evidence_id"] != proof["evidence_id"]
            or not _same(teaching._catalog(store.path / teaching.FOLDER).get(graph), expected_meta)
            or not record or record["program"] != [source, code.hex()]
            or not _same(_read(folder/(proof["evidence_id"]+".json")), witness)):
        raise ValueError("The installed result, graph, catalog or verification claim differs from its source")
    provenance = dict(teacher_request_id=observed[0]["id"], teacher_identity=identity,
                      validation_request_id=observed[1]["id"], source_audit_request_id=observed[2]["id"], discovery_lesson=key,
                      source_id=source, verification=teaching.CLAIM)
    if not _same(record["provenance"], provenance):
        raise ValueError("Graph provenance differs from its observed source")


def export_evidence(store, lesson_id):
    store = teaching._store(store)
    import ctypes as _C
    from moc_native_induced import lib as _ind_lib, raise_induced, take_json
    out = _C.c_void_p()
    rc = _ind_lib().anpm_induced_export_evidence(
        str(store.path).encode("utf-8"), str(lesson_id).encode("utf-8"), _C.byref(out)
    )
    if rc != 1:
        raise_induced(ValueError)
    return take_json(out)


def _check_collisions(store, packet, aliases):
    proof = packet["proof"]
    files = packet["observations"]
    teacher = files["request"]["teacher"]
    ids = {files[name]["id"] for name in ("demonstrations", "challenges", "source-audit")}
    for graph, row in teaching._catalog(store.path / teaching.FOLDER).items():
        if graph == proof["graph_id"]:
            if row["source_id"] != proof["source_id"] or row["lesson_id"] != proof["lesson_id"]:
                raise ValueError("An existing concept has different recorded evidence")
            continue
        if set(aliases).intersection(row["aliases"]):
            raise ValueError("Another learned concept owns this surface")
        other = store.lookup(row["contract"])
        if other:
            p = other["provenance"]
            if _same(p.get("teacher_identity"), teacher) and ids.intersection(
                    {p.get("teacher_request_id"), p.get("validation_request_id"), p.get("source_audit_request_id")}):
                raise ValueError("This teacher observation ID was already used for another lesson")
    status = claim_status(store, teaching.CLAIM, proof["graph_id"], proof["source_id"])
    if status.get("evidence_id") and status["evidence_id"] != proof["evidence_id"]:
        raise ValueError("An existing claim has different evidence")


def _install_locked(store, job, packet, guard):
    verified = _verify(store, packet)
    _, _, aliases, labels, _ = verified
    files = packet["observations"]
    if job.name != files["request"]["lesson_id"]:
        raise ValueError("A staged packet names another lesson")
    existing = set()
    for name in FILES:
        path = job/(name+".json")
        if path.exists():
            if not _same(_read(path), files[name]):
                raise ValueError("An existing job contains different observations")
            existing.add(name)
    journal = job/"import-pending.json"
    if journal.exists() and not _same(_read(journal), packet):
        raise ValueError("A different import is already staged")
    marker = job/"imported-evidence.json"
    attribution = dict(format=FORMAT, verifier=VERIFIER, sha256=packet["sha256"],
                       teacher_identity_attestation=ATTESTATION, destination_teacher_calls=0)
    if marker.exists() and not _same(_read(marker), attribution):
        raise ValueError("A different transfer was previously recorded for this lesson")
    result_file = job/"result.json"
    if result_file.exists():
        if len(existing) != len(FILES):
            raise ValueError("An existing result is missing source evidence")
        result = _read(result_file)
        _installed(store, packet, verified, result)
    else:
        _check_collisions(store, packet, aliases)
        guard.check()
        if not journal.exists():
            _save(journal, packet)
        for name in FILES:
            if name not in existing:
                _save(job/(name+".json"), files[name])
        guard.check()
        result = teaching._publish(store, job.name, files["request"], files["demonstrations"],
                                   files["challenges"], aliases, labels, files["source-audit"])
        _installed(store, packet, verified, result)
        _save(result_file, result)
    if journal.exists():
        if not marker.exists():
            _save(marker, attribution)
        journal.unlink()
        fsync_dir(job)
    return result


def recover_import_locked(store, job, *, expected_lesson):
    """Resume under discover's existing job lock, including after an interrupted write."""
    with _lock(store.path / teaching.FOLDER / "import.lock"), guarded_training() as guard:
        packet = _read(job/"import-pending.json")
        if packet["observations"]["request"]["lesson"] != expected_lesson:
            raise ValueError("A different original lesson is staged under this ID")
        return _install_locked(store, job, packet, guard)


_ORIG_SAVE = _save


def import_evidence(store, packet):
    """Verify and publish into an explicit destination with the original consumer interfaces via C++20 libanpm_induced.so."""
    store = teaching._store(store)
    if not isinstance(packet, dict):
        raise ValueError("Expected a versioned induced evidence packet")
    if _save is _ORIG_SAVE:
        import ctypes as _C
        from moc_native_induced import lib as _ind_lib, raise_induced, take_json, to_json_bytes
        out = _C.c_void_p()
        try:
            payload = to_json_bytes(packet)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid induced evidence packet") from exc
        rc = _ind_lib().anpm_induced_import_evidence(str(store.path).encode("utf-8"), payload, _C.byref(out))
        if rc != 1:
            raise_induced(ValueError)
        return take_json(out)
    if not isinstance(packet.get("observations"), dict):
        raise ValueError("Expected a versioned induced evidence packet")
    request = packet["observations"].get("request")
    if not isinstance(request, dict):
        raise ValueError("Missing source lesson")
    root = store.path / teaching.FOLDER
    job = _job(store, request.get("lesson_id"))
    with guarded_training() as guard, _lock(job/"job.lock"), _lock(root/"import.lock"):
        return _install_locked(store, job, packet, guard)
