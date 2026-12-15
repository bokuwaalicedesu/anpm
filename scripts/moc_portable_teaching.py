"""Portable teaching transactions. Model proposals enter RAM only through installed, versioned verifiers."""

from hashlib import sha256
import json
import re
import math

from moc_admission import ram_admission_store
from moc_portable_capabilities import registry
from moc_ram import RamAdmissions, encode, fsync_dir
from moc_goods_sharing import verify_program
from moc_ram_guard import guarded_training
from moc_router_cycle import _lock, _save
from moc_teaching_loop import claim_status, record_trial

ROOT = "portable-teaching-v1"
GUIDE = (
    "ANPM stores validated executable relationships. Teach a reusable computation on typed inputs, "
    "using the requested proposal format and the listed operations. ANPM compiles your proposal, "
    "checks changed inputs and counterexamples, then admits or withholds it. Each lesson concerns "
    "one capability. Other capabilities can later consume its output. Return a proposal for this "
    "contract only. The verifier, its tests, the graph index and deployment decisions belong to ANPM."
)


def _store(store):
    return store if isinstance(store, RamAdmissions) else ram_admission_store(store)


def _id(value):
    return sha256(encode(value)).hexdigest()


def _job(root, lesson_id):
    if not isinstance(lesson_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", lesson_id):
        raise ValueError("Invalid portable lesson ID")
    return root / "jobs" / lesson_id


def _read(path):
    return json.loads(path.read_bytes())


def _catalog(root):
    f = root / "catalog.json"
    return _read(f) if f.is_file() else {"version": 1, "generation": 0, "lessons": {}}


def describe(store):
    store = _store(store)
    recover(store)
    catalog = _catalog(store.path / ROOT)
    capabilities = []
    for cap in registry().values():
        # Only advertise an installed capability if its serving claim is active.
        row = store.lookup_execution(cap.contract)
        active = bool(
            row
            and isinstance(row.get("program"), list)
            and row["program"]
            and claim_status(store, cap.claim_domain, cap.graph_id, row["program"][0])["active"]
        )
        capabilities.append(dict(**cap.description(), installed=active))
    return dict(
        protocol="anpm.teaching.v1",
        guide=GUIDE,
        generation=catalog["generation"],
        operations=["describe", "train", "teach", "submit", "result", "ask", "export", "import"],
        capabilities=capabilities,
        lessons=catalog["lessons"],
    )


def get_result(store, lesson_id):
    folder = _job(_store(store).path / ROOT, lesson_id)
    if (folder / "result.json").is_file():
        return _read(folder / "result.json")
    if (folder / "request.json").is_file():
        return dict(
            status="observed" if (folder / "observation.json").is_file() else "pending", lesson_id=lesson_id
        )
    return dict(status="unknown", lesson_id=lesson_id)


def _cap(name):
    try:
        return registry()[name]
    except KeyError as exc:
        raise ValueError(f"Unknown registered capability: {name}") from exc


def _proof(cap, observation):
    from moc_connected_teacher import validate_structured

    proposal = validate_structured(observation["proposal"], cap.accepted_schema)
    if len(encode(proposal)) > 65536:
        raise ValueError("Proposal exceeds the portable lesson limit")
    program = cap.compile(proposal)
    if not isinstance(program, bytes) or not 0 < len(program) <= 65536:
        raise ValueError("The verifier must compile a bounded binary program")
    checks = cap.check(program)
    if (
        not isinstance(checks, dict)
        or not {"target", "control"} <= checks.keys()
        or any(type(i) != bool for i in checks.values())
    ):
        raise ValueError("Incomplete target or control validation")
    if not all(checks.values()):
        raise ValueError(
            "The compiled proposal failed independent checks: "
            + ", ".join(k for k, v in checks.items() if not v)
        )
    return program, checks


def _observation(proposal, receipt, identity):
    if not isinstance(receipt, dict):
        raise ValueError("The teacher receipt must be an object")
    if not isinstance(identity, dict) or not all(
        isinstance(identity.get(k), str) and identity[k].strip() for k in ("adapter", "model")
    ):
        raise ValueError("Teacher identity requires a named model")
    if (
        not isinstance(receipt.get("id"), str)
        or not 0 < len(receipt["id"]) <= 256
        or receipt.get("teacher_identity") != identity
    ):
        raise ValueError("Teacher identity or request ID differs from the lesson")
    if receipt.get("finish_reason") not in ("stop", "eos"):
        raise ValueError("The teacher response was incomplete")
    elapsed = receipt.get("elapsed_ms")
    if elapsed is not None and (
        type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0
    ):
        raise ValueError("Invalid elapsed time in teacher receipt")
    usage = receipt.get("usage")
    if usage is not None and (
        not isinstance(usage, dict)
        or any(
            value is not None and (type(value) is not int or value < 0)
            for key, value in usage.items()
            if key in ("input", "output", "total")
        )
    ):
        raise ValueError("Invalid token counts in teacher receipt")
    raw = receipt.get("answer")
    if raw is not None and (not isinstance(raw, str) or len(raw.encode()) > 131072):
        raise ValueError("Invalid teacher response payload")
    # Use canonical JSON bytes, so boolean true cannot masquerade as numeric 1.
    # An external submitter may provide just the proposal and source identity. In
    # that case preserve the absent answer; there is no provider text to attest.
    if raw is not None:
        from moc_teacher_http import strict_json

        if encode(strict_json(raw)) != encode(proposal):
            raise ValueError("Teacher answer describes a different proposal")
    if receipt.get("structured") is not None and encode(receipt["structured"]) != encode(proposal):
        raise ValueError("Normalized teacher response describes a different proposal")
    fields = ("id", "teacher_identity", "finish_reason", "usage", "elapsed_ms", "answer")
    return dict(proposal=proposal, receipt={k: receipt.get(k) for k in fields})


def _commit(store, intent):
    root = store.path / ROOT
    job = _job(root, intent["lesson_id"])
    request = _read(job / "request.json")
    observation = _read(job / "observation.json")
    cap = _cap(request["capability"])
    if (
        intent["observation_sha256"] != _id(observation)
        or request["verifier_version"] != cap.version
        or request["graph_id"] != cap.graph_id
    ):
        raise ValueError("Pending publication no longer matches its verifier or observed proposal")
    reply = observation["receipt"]
    _observation(observation["proposal"], reply, request["teacher_identity"])
    blob, checks = _proof(cap, observation)
    source = _id([cap.graph_id, cap.version, reply["teacher_identity"], observation["proposal"]])
    value = [source, blob.hex()]
    evidence = dict(
        teacher_request_id=reply["id"],
        source_id=source,
        teacher_identity=reply["teacher_identity"],
        verification=cap.version,
        portable_lesson=request["lesson_id"],
    )
    try:
        store.admit(cap.contract, value, evidence)
        store.flush(cap.contract)
    except ValueError:
        # Another writer may win the ANPM checkpoint lock before an interrupted
        # publication resumes. Resolve the journal while preserving the first graph.
        current = store.lookup_id(cap.graph_id)
        if not current or _agrees(cap.contract, current["program"], value):
            raise
        result = dict(
            status="withheld",
            lesson_id=request["lesson_id"],
            capability=cap.name,
            reason="An independently admitted program already occupies this contract",
        )
        _save(job / "result.json", result)
        (root / "installing.json").unlink()
        fsync_dir(root)
        return result
    trial = record_trial(
        store,
        domain=cap.claim_domain,
        relation=cap.graph_id,
        source_id=source,
        teacher_id=reply["id"],
        checks=checks,
        evidence=dict(verifier=cap.version, observation=_id(observation)),
    )
    if not trial["active"]:
        raise ValueError("The serving claim is inactive")
    catalog = _catalog(root)
    catalog["generation"] = intent["generation"]
    catalog["lessons"][request["lesson_id"]] = cap.name
    _save(root / "catalog.json", catalog)
    result = dict(
        status="admitted",
        lesson_id=request["lesson_id"],
        capability=cap.name,
        verifier_version=cap.version,
        graph_id=cap.graph_id,
        source_id=source,
        claim_id=trial["claim_id"],
        evidence_id=trial["evidence_id"],
        teacher_id=reply["id"],
        teacher_identity=reply["teacher_identity"],
        usage=reply["usage"],
        checks=checks,
        code_bytes=len(blob),
        observation_sha256=_id(observation),
        generation=catalog["generation"],
    )
    _save(job / "result.json", result)
    (root / "installing.json").unlink()
    fsync_dir(root)
    return result


def _agrees(contract, present, candidate):
    return present == candidate or verify_program(contract, present, candidate)


def recover(store):
    """Finish a journaled publication after restart using its saved model response."""
    root = store.path / ROOT
    pending = root / "installing.json"
    if pending.is_file():
        with _lock(root / "publish.lock"):
            if pending.is_file():
                return _commit(store, _read(pending))


def _publish(store, request, observation):
    cap = _cap(request["capability"])
    root = store.path / ROOT
    job = _job(root, request["lesson_id"])
    try:
        blob, _ = _proof(cap, observation)
    except (TypeError, ValueError, SyntaxError, KeyError, OverflowError, RecursionError) as exc:
        result = dict(
            status="withheld",
            lesson_id=request["lesson_id"],
            capability=cap.name,
            reason=str(exc),
            teacher_identity=request["teacher_identity"],
            observation_sha256=_id(observation),
        )
        _save(job / "result.json", result)
        return result
    with _lock(root / "publish.lock"):
        pending = root / "installing.json"
        if pending.is_file():
            _commit(store, _read(pending))
        if (job / "result.json").is_file():
            return _read(job / "result.json")
        catalog = _catalog(root)
        expected = request["expected_generation"]
        if expected is not None and expected != catalog["generation"]:
            result = dict(
                status="withheld",
                lesson_id=request["lesson_id"],
                capability=cap.name,
                reason="Stale ANPM generation",
            )
            _save(job / "result.json", result)
            return result
        prior = store.lookup_execution(cap.contract)
        source = _id(
            [cap.graph_id, cap.version, observation["receipt"]["teacher_identity"], observation["proposal"]]
        )
        if prior:
            # Never silently overwrite another teacher or invalidate a serving contract.
            if not _agrees(cap.contract, prior.get("program"), [source, blob.hex()]):
                result = dict(
                    status="withheld",
                    lesson_id=request["lesson_id"],
                    capability=cap.name,
                    reason="An independently admitted program already occupies this contract",
                )
                _save(job / "result.json", result)
                return result
        intent = dict(
            lesson_id=request["lesson_id"],
            observation_sha256=_id(observation),
            generation=catalog["generation"] + 1,
        )
        _save(pending, intent)
        return _commit(store, intent)


def _feedback(root, cap, previous_id, identity):
    previous = _job(root, previous_id)
    result = _read(previous / "result.json")
    request = _read(previous / "request.json")
    if (
        result.get("status") != "withheld"
        or not result.get("observation_sha256")
        or request.get("teacher_identity") != identity
        or request.get("capability") != cap.name
    ):
        raise ValueError("Revision needs a withheld proposal for this capability and teacher")
    observation = _read(previous / "observation.json")
    if _id(observation) != result["observation_sha256"]:
        raise ValueError("Prior proposal does not match its recorded observation")
    return [
        dict(role="assistant", content=json.dumps(observation["proposal"])),
        dict(
            role="user",
            content=(
                "The local verifier withheld that proposal. Diagnostic: " + result["reason"] + ". "
                "Revise the implementation under the original contract. Respect its list of allowed operations. "
                + " ".join(cap.teaching_examples)
                + " "
                + (cap.diagnose(observation["proposal"]) if cap.diagnose else "")
            ),
        ),
    ]


def _lesson(store, capability, lesson_id, expected_generation, external=None, revise=None):
    from moc_connected_teacher import request_teacher, teacher_configuration

    store = _store(store)
    cap = _cap(capability)
    if expected_generation is not None and (type(expected_generation) != int or expected_generation < 0):
        raise ValueError("Expected generation must be a nonnegative integer")
    root = store.path / ROOT
    job = _job(root, lesson_id)
    with _lock(job / "job.lock"):
        origin = "external_submission" if external else "configured_teacher"
        request_file = job / "request.json"
        if request_file.is_file():
            request = _read(request_file)
            if (capability, cap.version, cap.graph_id, origin, expected_generation) != (
                request["capability"],
                request["verifier_version"],
                request["graph_id"],
                request["origin"],
                request["expected_generation"],
            ) or revise != request.get("revision_of"):
                raise ValueError("The lesson ID already names a different request")
            if external:
                incoming = _observation(*external, request["teacher_identity"])
                if (job / "observation.json").is_file() and _read(job / "observation.json") != incoming:
                    raise ValueError("The lesson ID already has a different teacher observation")
            if (job / "result.json").is_file():
                recover(store)
                return _read(job / "result.json")
        else:
            if external and not isinstance(external[1], dict):
                raise ValueError("The teacher receipt must be an object")
            identity = external[1].get("teacher_identity") if external else teacher_configuration()
            if external:
                _observation(*external, identity)
            request = dict(
                protocol="anpm.teaching.v1",
                capability=cap.name,
                lesson_id=lesson_id,
                verifier_version=cap.version,
                origin=origin,
                graph_id=cap.graph_id,
                teacher_identity=identity,
                expected_generation=expected_generation,
                messages=[
                    dict(role="system", content=GUIDE),
                    dict(
                        role="user",
                        content=cap.instruction
                        + "\nInput ports: "
                        + ", ".join(cap.inputs)
                        + "\nOutput ports in order: "
                        + ", ".join(cap.outputs),
                    ),
                ],
            )
            if revise is not None:
                if revise == lesson_id:
                    raise ValueError("A revision must have a new lesson ID")
                request["messages"].extend(_feedback(root, cap, revise, identity))
                request["revision_of"] = revise
                if cap.revision_schema:
                    request["proposal_schema"] = cap.revision_schema
                    request["messages"][-1]["content"] += "\n" + cap.revision_instruction
            _save(request_file, request)
        observed = job / "observation.json"
        if observed.is_file():
            observation = _read(observed)
        else:
            if external:
                observation = _observation(*external, request["teacher_identity"])
            else:
                if teacher_configuration() != request["teacher_identity"]:
                    raise ValueError("The pending lesson belongs to another teacher")
                with guarded_training() as guard:
                    guard.check()
                    receipt = request_teacher(
                        request["messages"],
                        max_tokens=1536,
                        response_schema=request.get("proposal_schema", cap.proposal_schema),
                    )
                    observation = _observation(receipt["structured"], receipt, request["teacher_identity"])
                    _save(observed, observation)
                    guard.check()
            if external:
                _save(observed, observation)
        with guarded_training() as guard:
            guard.check()
            return _publish(store, request, observation)


def teach(store, capability, lesson_id, *, expected_generation=None, revise=None):
    return _lesson(store, capability, lesson_id, expected_generation, revise=revise)


def train(store, capability, lesson_id, *, expected_generation=None, attempts=3):
    """Run bounded feedback on verifier failures. Preserve every model response."""
    if type(attempts) is not int or not 1 <= attempts <= 8:
        raise ValueError("Training allows one to eight attempts")
    if attempts > 1:
        _job(_store(store).path / ROOT, lesson_id + "-r" + str(attempts))
    history = []
    for attempt in range(1, attempts + 1):
        key = lesson_id if attempt == 1 else f"{lesson_id}-r{attempt}"
        result = teach(
            store,
            capability,
            key,
            expected_generation=expected_generation,
            revise=history[-1]["lesson_id"] if history else None,
        )
        history.append(result)
        if result["status"] != "withheld" or not result.get("observation_sha256"):
            break
    return dict(status=history[-1]["status"], result=history[-1], attempts=history)


def submit_lesson(store, capability, lesson_id, proposal, receipt, *, expected_generation=None):
    return _lesson(store, capability, lesson_id, expected_generation, (proposal, receipt))


def verify_installed(store, lesson_id):
    """Recompile the saved proposal and validate its exact source-bound serving claim."""
    store = _store(store)
    root = store.path / ROOT
    job = _job(root, lesson_id)
    request = _read(job / "request.json")
    obs = _read(job / "observation.json")
    result = _read(job / "result.json")
    cap = _cap(request["capability"])
    reply = obs["receipt"]
    _observation(obs["proposal"], reply, request["teacher_identity"])
    blob, checks = _proof(cap, obs)
    source = _id([cap.graph_id, cap.version, reply["teacher_identity"], obs["proposal"]])
    record = store.lookup(cap.contract)
    trial = claim_status(store, cap.claim_domain, cap.graph_id, source)
    expected = dict(
        status="admitted",
        lesson_id=lesson_id,
        capability=cap.name,
        verifier_version=cap.version,
        graph_id=cap.graph_id,
        source_id=source,
        claim_id=trial["claim_id"],
        teacher_id=reply["id"],
        teacher_identity=reply["teacher_identity"],
        checks=checks,
        observation_sha256=_id(obs),
    )
    proof = dict(
        domain=cap.claim_domain,
        relation=cap.graph_id,
        source_id=source,
        teacher_id=reply["id"],
        checks=checks,
        challenge=None,
        evidence=dict(verifier=cap.version, observation=_id(obs)),
    )
    witness = _id(proof)
    witness_path = store.path / "teaching-v1" / "claims" / trial["claim_id"] / (witness + ".json")
    if (
        result.get("evidence_id", witness) != witness
        or not witness_path.is_file()
        or _read(witness_path) != proof
    ):
        raise ValueError("Independent teacher witness does not match the observed proposal")
    if (
        request["lesson_id"] != lesson_id
        or request["verifier_version"] != cap.version
        or request["graph_id"] != cap.graph_id
        or any(result.get(k) != v for k, v in expected.items())
        or not trial["active"]
        or not record
        or not _agrees(cap.contract, record["program"], [source, blob.hex()])
        or record["provenance"].get("teacher_identity") != reply["teacher_identity"]
        or _catalog(root)["lessons"].get(lesson_id) != cap.name
    ):
        raise ValueError("Installed program, teaching receipt and active verifier do not agree")
    return True


# Public entry points are also available to the local CLI.
from moc_portable_answers import offline_answer


def export_store(store, path):
    from moc_portable_bundle import export_store as export_bundle

    store = _store(store)
    recover(store)
    return export_bundle(store, path)


def import_store(path, destination):
    from moc_portable_bundle import import_store as import_bundle

    return import_bundle(path, destination)
