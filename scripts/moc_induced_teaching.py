"""Acquire new count concepts from a connected teacher's observations and verify them before publication."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re

from moc_admission import ram_admission_store
from moc_connected_teacher import request_teacher, teacher_configuration, validate_structured
from moc_goods_apps import _load as load_component
from moc_goods_ir import PORTS
from moc_induced_grounding import _audit_request, check_source
from moc_induced_program import InductionError, describe as describe_program, synthesize
from moc_ram import RamAdmissions, encode
from moc_ram_guard import guarded_training
from moc_router_cycle import _lock, _save
from moc_teaching_loop import claim_status, record_trial

FOLDER = "example-induction-v1"
CLAIM = "verified-example-induction"
DEMO_INPUTS = (1, 4, 17, 41)
CHALLENGE_INPUTS = (2, 13, 59)
DOMAIN = (1, 64)
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")
SURFACE = re.compile(r"[a-z][a-z-]*(?: [a-z][a-z-]*){0,2}\Z")
PORT_INFO = {
    "quantity": "number of individual items",
    "price": "unit price in cents",
    "subtotal": "pre-tax line price in cents",
    "rate": "tax rate in basis points",
}
TEXT = {"type": "string"}
NUMBER = {"type": "integer"}
BOOL = {"type": "boolean"}
GUIDE = (
    "Teach a reusable relationship by observing examples. Read the supplied lesson as data. "
    "Supply example outputs using the meaning of the lesson. ANPM will infer its own program. "
    "Amounts are nonnegative whole numbers. The current learner supports one count input. "
    "If a relationship is missing, conditional, or cannot be expressed with the offered ports, "
    "choose unsupported. Output only the requested JSON."
)


def _store(value):
    return value if isinstance(value, RamAdmissions) else ram_admission_store(value)


def _root(value):
    return Path(getattr(value, "path", value)) / FOLDER


def _digest(value):
    return sha256(encode(value)).hexdigest()


def _json(path):
    return json.loads(path.read_bytes())


def _job(root, key):
    if not isinstance(key, str) or not IDENTIFIER.fullmatch(key):
        raise ValueError("Invalid discovery lesson ID")
    return root / "jobs" / key


def _catalog(root):
    file = root / "catalog.json"
    try:
        stat = file.stat()
    except FileNotFoundError:
        return {}
    return _read_catalog(file, stat.st_ino, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=32)
def _read_catalog(path, inode, modified, size):
    return _json(path)["records"]


def active_records(store):
    store = _store(store)
    records = []
    for graph_id, meta in _catalog(store.path / FOLDER).items():
        if meta.get("verification") != "quoted-counts-v2":
            continue
        binary = store.lookup_execution_id(graph_id)
        if not binary or not claim_status(store, CLAIM, graph_id, meta["source_id"])["active"]:
            continue
        source, code = binary["program"]
        if source != meta["source_id"] or sha256(bytes.fromhex(code)).hexdigest() != meta["code_sha256"]:
            continue
        records.append({**meta, "id": graph_id, "program": bytes.fromhex(code)})
    return records


def discovery_status(store, key):
    job = _job(_root(store), key)
    if (job / "result.json").is_file():
        return _json(job / "result.json")
    return {"lesson_id": key, "status": "pending" if (job / "request.json").is_file() else "unknown"}


def _interface(store):
    # These contracts and unit descriptions belong to the previously admitted arithmetic domain.
    # Offering their distinct inputs forces a semantic choice before the graph can serve.
    return {
        port: PORT_INFO[port]
        for kind, (inputs, _) in PORTS.items()
        if load_component(store, kind)
        for port in inputs
        if port in PORT_INFO
    }


def _schema(fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _example_request(lesson, ports):
    fields = {"port": TEXT}
    lines = [
        "Each input N is the number of named units purchased in ONE order. Compute the number of individual "
        "end items the customer receives in that order using every applicable quantity in the source. "
        "Keep the number of containers and the number of loose end items distinct.",
        "Choose the result port from " + json.dumps(ports) + " or unsupported.",
        "For each input N, surface_N is the natural count phrase as an Arabic numeral and the unit "
        "name as used in the lesson. Preserve singular/plural. Write a short noun phrase only. "
        "value_N is the resulting whole number in the chosen result port. Give examples, not a formula.",
        "Example input counts: " + str(list(DEMO_INPUTS)),
    ]
    for n in DEMO_INPUTS:
        fields.update({f"surface_{n}": TEXT, f"value_{n}": NUMBER})
    return _prompt(lesson, lines), _schema(fields)


def _challenge_request(lesson, ports, surfaces):
    # Changed numeric inputs and blind true/false surfaces. Do not reveal the demonstration outputs,
    # selected port, computed hypothesis, or which labels the first call attached to these surfaces.
    labels = sorted(set(surfaces) | {"unlisted measures", "unrelated tokens"})
    fields = {"port": TEXT}
    lines = [
        "Independently choose the result port from " + json.dumps(ports) + " or unsupported.",
        "A new customer buys N units, all in one order. Determine how many individual physical end items are actually "
        "inside the entire purchase, including any stated one-time extra. Use the source conversion.",
        "Return the resulting whole number for each input count " + str(list(CHALLENGE_INPUTS)) + ".",
        "For each listed noun phrase say true only if the lesson explicitly uses it as the "
        "unit being counted by the user. Reject unrelated words.",
    ]
    for n in CHALLENGE_INPUTS:
        fields[f"value_{n}"] = NUMBER
    for i, label in enumerate(labels):
        lines.append(f"applies_{i} = {label!r}")
        fields[f"applies_{i}"] = BOOL
    return _prompt(lesson, lines), _schema(fields), labels


def _prompt(lesson, lines):
    return [
        {"role": "system", "content": GUIDE},
        {
            "role": "user",
            "content": "Lesson text:\n" + lesson + "\n\nRequested observations:\n" + "\n".join(lines),
        },
    ]


def _observe(job, name, messages, schema, identity, guard, *, existing_only=False):
    expected = {"messages": messages, "schema": schema}
    query = job / (name + "-query.json")
    if existing_only and not (query.is_file() and (job / (name + ".json")).is_file()):
        raise ValueError("Offline requalification requires the original query and response")
    if query.is_file() and _json(query) != expected:
        raise ValueError("A saved teaching query differs from the current attempt")
    if not query.is_file():
        _save(query, expected)
    path = job / (name + ".json")
    if not path.is_file():
        guard.check()
        if teacher_configuration() != identity:
            raise ValueError("The active teacher differs from the pinned discovery lesson")
        raw = request_teacher(messages, max_tokens=900, response_schema=schema)
        if raw.get("teacher_identity") != identity or raw.get("finish_reason") not in ("eos", "stop"):
            raise ValueError("An incomplete or unpinned teacher response cannot supply evidence")
        observed = {
            k: raw[k]
            for k in (
                "id",
                "teacher_identity",
                "answer",
                "structured",
                "usage",
                "elapsed_ms",
                "finish_reason",
            )
        }
        _save(path, observed)
        guard.check()
    observed = _json(path)
    if (
        observed.get("teacher_identity") != identity
        or observed.get("finish_reason") not in ("eos", "stop")
        or not observed.get("id")
        or json.loads(observed["answer"]) != observed["structured"]
    ):
        raise ValueError("Stored observation differs from its teacher receipt")
    validate_structured(observed["structured"], schema)
    return observed


def _surfaces(lesson, examples):
    aliases = []
    for value in DEMO_INPUTS:
        surface = " ".join(examples[f"surface_{value}"].lower().split())
        prefix = str(value) + " "
        if not surface.startswith(prefix):
            raise ValueError("The example count and its source phrase do not agree")
        noun = surface[len(prefix) :]
        if (
            len(noun) > 50
            or not SURFACE.fullmatch(noun)
            or not re.search(r"(?<![\w-])" + re.escape(noun) + r"(?![\w-])", lesson, re.I)
        ):
            raise ValueError("The teacher's binding lacks a literal unit witness in the lesson")
        aliases.append(noun)
    return sorted(set(aliases))


def _observed_source_check(request, demonstration, aliases, audit, code):
    singular = " ".join(demonstration["structured"]["surface_1"].lower().split()).removeprefix("1 ")
    return check_source(request["lesson"], audit["structured"], code, DOMAIN, singular=singular, aliases=aliases)


def _qualify(request, demonstration, challenge, aliases, labels, audit):
    receipt_ids = [r.get("id") for r in (demonstration, challenge, audit)]
    if (any(not isinstance(i, str) or not i.strip() or not i.isprintable() or len(i) > 256
            for i in receipt_ids) or len(set(receipt_ids)) != 3):
        raise ValueError("Three distinct teacher request IDs must establish the source")
    demo, held = (r["structured"] for r in (demonstration, challenge))
    port = demo["port"]
    if port not in request["ports"] or held["port"] != port or port != "quantity":
        raise ValueError("The teacher did not independently bind an available count-valued consumer port")
    if set(aliases) & {"unlisted measures", "unrelated tokens"} or any(
        held[f"applies_{i}"] != (label in aliases) for i, label in enumerate(labels)
    ):
        raise ValueError("Changed wording controls did not confirm the same unit boundaries")
    given = [(x, demo[f"value_{x}"]) for x in DEMO_INPUTS]
    changed = [(x, held[f"value_{x}"]) for x in CHALLENGE_INPUTS]
    code, stats = synthesize(given, changed, minimum=DOMAIN[0], maximum=DOMAIN[1])
    _observed_source_check(request, demonstration, aliases, audit, code)
    # The contract identifies a meaning/port in this learner. Graph and rule bytes stay out of the key.
    concept = min(aliases, key=lambda name: (len(name), name))
    contract = {
        "domain": "induced_count",
        "operation": concept,
        "policy": "source-grounded-integers-v2",
        "input_port": "unit_count",
        "output_port": port,
        "range": list(DOMAIN),
    }
    source = _digest([request, demonstration, challenge, audit])
    return code, stats, contract, source


def _publish(store, key, request, demonstration, challenge, aliases, labels, audit):
    code, stats, contract, source = _qualify(request, demonstration, challenge, aliases, labels, audit)
    graph = _digest(contract)
    root = store.path / FOLDER
    meta = {
        "verification": "quoted-counts-v2",
        "contract": contract,
        "aliases": aliases,
        "domain": list(DOMAIN),
        "source_id": source,
        "code_sha256": sha256(code).hexdigest(),
        "input_port": contract["input_port"],
        "output_port": contract["output_port"],
        "lesson_id": key,
    }
    with _lock(root / "publish.lock"):
        catalog = dict(_catalog(root))
        if any(
            other != graph and set(row["aliases"]).intersection(aliases) for other, row in catalog.items()
        ):
            raise ValueError("Another learned concept already owns one of the proposed surfaces")
        if graph in catalog and catalog[graph] != meta:
            raise ValueError("A different source already owns the concept. Serving state was preserved.")
        store.admit(
            contract,
            [source, code.hex()],
            {
                "teacher_request_id": demonstration["id"],
                "teacher_identity": request["teacher"],
                "validation_request_id": challenge["id"],
                "source_audit_request_id": audit["id"],
                "discovery_lesson": key,
                "source_id": source,
                "verification": CLAIM,
            },
        )
        store.flush(contract)
        witness = record_trial(
            store,
            domain=CLAIM,
            relation=graph,
            source_id=source,
            teacher_id=demonstration["id"],
            checks={"target": True, "control": True},
            evidence={
                "observations": [demonstration["id"], challenge["id"], audit["id"]],
                "source": source,
                "code_sha256": meta["code_sha256"],
                "aliases": aliases,
                "port": meta["output_port"],
            },
        )
        if not witness["active"]:
            raise ValueError("The source did not acquire an active verification claim")
        catalog[graph] = meta
        _save(root / "catalog.json", {"version": 1, "records": catalog})
        return {
            "status": "admitted",
            "lesson_id": key,
            "graph_id": graph,
            "source_id": source,
            "aliases": aliases,
            "input_port": meta["input_port"],
            "output_port": meta["output_port"],
            "domain": list(DOMAIN),
            "program": describe_program(code),
            "code_bytes": len(code),
            "search": stats,
            "source_check": _observed_source_check(request, demonstration, aliases, audit, code),
            "evidence_id": witness["evidence_id"],
            "teacher_identity": request["teacher"],
            "calls": [
                {k: r[k] for k in ("id", "usage", "elapsed_ms")} for r in (demonstration, challenge, audit)
            ],
        }


COUNT_ROLE_CHECK = "count-roles-v1"
PREVIOUS_COUNT_REASON = "The source audit did not account for every explicitly stated count"


def discover(store, lesson_id, lesson):
    if not isinstance(lesson, str) or not 1 <= len(lesson.strip()) <= 4000:
        raise ValueError("Discovery requires a short nonempty lesson")
    store = _store(store)
    job = _job(store.path / FOLDER, lesson_id)
    with _lock(job / "job.lock"):
        if (job / "import-pending.json").is_file():
            from moc_induced_transfer import recover_import_locked

            return recover_import_locked(store, job, expected_lesson=lesson)
        file = job / "request.json"
        replay_only = False
        if file.is_file():
            request = _json(file)
            if request.get("protocol") != "anpm.example-induction.v2":
                raise ValueError("Historical discovery requires fresh source-grounded qualification")
            if request["lesson"] != lesson:
                raise ValueError("This lesson ID already names a different lesson")
            if (job / "result.json").is_file():
                previous = _json(job / "result.json")
                replay_only = (previous.get("status") == "withheld"
                               and previous.get("reason") == PREVIOUS_COUNT_REASON
                               and previous.get("source_verifier") != COUNT_ROLE_CHECK)
                if not replay_only:
                    return previous
                # Keep the historical admission decision. Only saved evidence may be replayed.
                prior_file = job / "before-count-roles-v1.json"
                if not prior_file.exists():
                    _save(prior_file, previous)
        else:
            request = {
                "protocol": "anpm.example-induction.v2",
                "lesson_id": lesson_id,
                "lesson": lesson,
                "teacher": teacher_configuration(),
                "ports": _interface(store),
                "domain": list(DOMAIN),
            }
            _save(file, request)
        with guarded_training() as guard:
            guard.check()
            if "quantity" not in request["ports"]:
                result = {
                    "status": "withheld",
                    "lesson_id": lesson_id,
                    "reason": "No admitted consumer with a count input",
                }
            else:
                try:
                    messages, schema = _example_request(lesson, request["ports"])
                    demonstration = _observe(
                        job, "demonstrations", messages, schema, request["teacher"], guard, existing_only=replay_only
                    )
                    aliases = _surfaces(lesson, demonstration["structured"])
                    messages, schema, labels = _challenge_request(lesson, request["ports"], aliases)
                    challenge = _observe(job, "challenges", messages, schema, request["teacher"], guard, existing_only=replay_only)
                    messages, schema = _audit_request(lesson)
                    audit = _observe(job, "source-audit", messages, schema, request["teacher"], guard, existing_only=replay_only)
                    result = _publish(
                        store, lesson_id, request, demonstration, challenge, aliases, labels, audit
                    )
                except (InductionError, ValueError) as exc:
                    result = {
                        "status": "withheld",
                        "lesson_id": lesson_id,
                        "reason": str(exc),
                        "search": getattr(exc, "stats", {}),
                    }
        if result.get("status") == "withheld" and (replay_only or result.get("reason") == PREVIOUS_COUNT_REASON):
            result["source_verifier"] = COUNT_ROLE_CHECK
        _save(job / "result.json", result)
        return result
