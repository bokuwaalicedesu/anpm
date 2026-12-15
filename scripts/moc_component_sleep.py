"""Select a physical layout for the pure integer components used to generate receipt apps."""
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns

from moc_goods_apps import context, identifier
from moc_goods_graph_view import decode_component
from moc_goods_sharing import describe_program, iter_candidates, verify_program
from moc_ram import Packed, RamAdmissions, Resident, encode, ensure_dir, fsync_dir
from moc_teaching_loop import _where, claim_status

BRIEFS = (
    "Build a Python CLI for paper sales with a fictional 5% add-on tax. The user enters a unit price in cents and a quantity. Print tax then total. Round tax once on the line to the nearest cent, half up.",
    "Build a Python CLI for ribbon sales with a fictional 8.25% add-on tax. The user enters a unit price in cents and a quantity. Print tax then total. Round tax once on the line to the nearest cent, half up.",
)
P95_RATIO = 1.05
ROUNDS = 320


def _atomic(path, data):
    ensure_dir(path.parent)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".writing-", delete=False) as fp:
        temp = Path(fp.name)
        try:
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(temp, path)
            fsync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def _record_stats(key, packed):
    contract = json.loads(packed.contract)
    program = json.loads(packed.program)
    view = decode_component(contract, program)
    return dict(program=program, **describe_program(contract, program),
                record_bytes=len(packed.serialize()), program_field_bytes=len(packed.program),
                resident_entry_bytes=RamAdmissions._weight(key, Resident.from_packed(packed)),
                graph_nodes=len(view["nodes"]), graph_edges=len(view["edges"]))


def _shadow(folder, source_path, records):
    """Reopen real checkpoint bytes and the same source-specific admission indexes in each arm."""
    folder.mkdir()
    for kind, record in records.items():
        digest = identifier(kind)
        (folder / (digest + ".apm")).write_bytes(record.serialize())
        _, original = _where(source_path, "goods_app_component", digest)
        _, cloned = _where(folder, "goods_app_component", digest)
        cloned.mkdir(parents=True)
        (cloned / "index.bin").write_bytes((original / "index.bin").read_bytes())
    return RamAdmissions(folder)


def _request(store, question):
    from moc_client import TEACHER_BLOCKED, ask_moc
    flag = TEACHER_BLOCKED.set(True)
    try:
        run = ask_moc(question, admissions_path=store, grounded=True, save=False)
    finally:
        TEACHER_BLOCKED.reset(flag)
    if run.get("route") != "moc" or run["prompt_rows"] != 0 or run["decode_rows"] != 0:
        raise ValueError("The shadow request did not run entirely on admitted components.")
    return run["goods_app"]["source"]


def _check_artifact(code, folder, bps):
    # Only the local bounded-integer compiler can supply this source.
    app = folder / "receipt.py"
    app.write_text(code)
    for price, quantity in ((10, 3), (275, 9), (0, 1), (101, 0)):
        completed = subprocess.run([sys.executable, "-I", str(app), str(price), str(quantity)],
                                   capture_output=True, text=True, timeout=3)
        subtotal = price * quantity
        tax = (subtotal * bps + 5000) // 10000
        if completed.returncode or completed.stdout.splitlines() != [f"tax={tax}", f"total={subtotal+tax}"]:
            return False
    return True


def _time_arms(arms, count, seed, check):
    samples = [[] for _ in arms]
    rng = Random(seed)
    order = list(range(len(arms)))
    for i in range(count):
        check()
        rng.shuffle(order)
        for index in order:
            start = perf_counter_ns()
            _request(arms[index], BRIEFS[i % len(BRIEFS)])
            samples[index].append((perf_counter_ns() - start) / 1000)
    return [dict(median_us=median(values), p95_us=sorted(values)[(95*len(values)+99)//100-1],
                 requests=len(values), samples_us=values) for values in samples]


def _commit(store, key, prior, candidate, records, check, *, expected_head=None, prepare=None):
    """Compare at publication time, retain a recoverable original and atomically install the new encoding."""
    from moc_sleep_generation import DIRECTORY, StaleGeneration, _head, _lock
    if (candidate._replace(program=prior.program) != prior or len(candidate.program) >= len(prior.program)
            or not verify_program(json.loads(prior.contract), json.loads(prior.program), json.loads(candidate.program))):
        raise ValueError("A component rewrite must preserve its contract, evidence and ordered outputs.")
    original = prior.serialize()
    folder = store.path / "sleep-v1" / "component-originals"
    backup = folder / (sha256(original).hexdigest() + ".apm")
    generation_dir = store.path / DIRECTORY
    with _lock(generation_dir, True, initialize=True), store._lock, store._exclusive():
        current_head = _head(generation_dir)
        if expected_head is not None and current_head != expected_head:
            raise StaleGeneration("The serving generation changed during component qualification.")
        if current_head["active"]:
            raise StaleGeneration("Component rewrites require the growing serving store.")
        check()
        for kind, expected in records.items():
            if Packed.read(store.path / (identifier(kind) + ".apm"), bytes.fromhex(identifier(kind))) != expected:
                raise StaleGeneration("A component changed during qualification.")
            source = json.loads(expected.program)[0]
            if not claim_status(store, "goods_app_component", identifier(kind), source)["active"]:
                raise StaleGeneration("A component no longer has an active claim.")
        if backup.exists():
            if backup.read_bytes() != original:
                raise ValueError("Original checkpoint archive differs from its digest.")
        else:
            _atomic(backup, original)
        if prepare is not None:
            prepare(backup)
        _atomic(store._file(key), candidate.serialize())
    return str(backup)


def _recover_intent(file, store_path):
    if file is None or not file.is_file():
        return None
    intent = json.loads(file.read_bytes())
    contract = intent["decision"]["contract_id"]
    if contract not in {identifier("math"), identifier("economics")}:
        raise ValueError("Unexpected component in publication journal.")
    current = store_path / (contract + ".apm")
    if current.is_file() and sha256(current.read_bytes()).hexdigest() == intent["checkpoint_sha256"]:
        return intent["decision"]
    return None


def consolidate(store_path, check=lambda: None, *, expected_head=None, journal=None):
    recovered = _recover_intent(journal, store_path)
    if recovered is not None:
        return recovered
    records = {}
    proposals = {}
    for kind in ("math", "economics", "python"):
        digest = identifier(kind)
        filename = store_path / (digest + ".apm")
        if not filename.exists():
            continue
        packed = Packed.read(filename, bytes.fromhex(digest))
        program = json.loads(packed.program)
        if not program or not claim_status(store_path, "goods_app_component", digest, program[0])["active"]:
            continue
        records[kind] = packed
        if kind != "python":
            variants = list(iter_candidates(context(kind), program))
            if variants:
                proposals[kind] = variants
    if not proposals:
        return None
    if len(records) < 3:
        return dict(published=False, reason="Awaiting the other admitted components for public app validation.", candidates=[])

    # Change only one physical component in each pass. Subsequent passes can compare remaining proposals.
    kind = max(proposals, key=lambda k: len(records[k].program)-len(encode(proposals[k][0][1])))
    before = records[kind]
    base_program = json.loads(before.program)
    key = bytes.fromhex(identifier(kind))
    candidates = [("incumbent", before)]
    for label, program in proposals[kind]:
        if verify_program(context(kind), base_program, program):
            candidates.append((label, before._replace(program=encode(program))))
    if len(candidates) == 1:
        return dict(published=False, reason="No smaller structurally equivalent component.", candidates=[])
    rows = []
    check()
    with tempfile.TemporaryDirectory(prefix="anpm-component-sleep-") as scratch:
        stores = []
        for index, (label, record) in enumerate(candidates):
            check()
            folder = Path(scratch) / f"arm-{index}"
            shadow = _shadow(folder, store_path, {**records, kind:record})
            stores.append(shadow)
            passed = all(_check_artifact(_request(shadow, q), folder, bps)
                         for q, bps in zip(BRIEFS, (500, 825), strict=True))
            rows.append(dict(layout=label, passed=passed, **_record_stats(key, record)))
        measured = _time_arms(stores, ROUNDS, 937, check)
        for row, samples in zip(rows, measured, strict=True):
            row.update(samples)
        limit = rows[0]["p95_us"] * P95_RATIO
        eligible = sorted((i for i in range(1, len(rows)) if rows[0]["passed"] and rows[i]["passed"]
                           and rows[i]["record_bytes"] < rows[0]["record_bytes"] and rows[i]["p95_us"] <= limit),
                          key=lambda i: (rows[i]["record_bytes"], rows[i]["p95_us"]))
        selected = 0
        if eligible:
            finalists = [0, *eligible]
            confirm = _time_arms([stores[i] for i in finalists], ROUNDS, 1543, check)
            for i, obs in zip(finalists, confirm, strict=True):
                rows[i]["confirmation"] = obs
            selected = next((i for i in eligible if rows[i]["confirmation"]["p95_us"]
                             <= rows[0]["confirmation"]["p95_us"] * P95_RATIO), 0)
    result = dict(domain=context(kind)["domain"], contract_id=key.hex(), candidates=rows,
                  selected=rows[selected]["layout"], published=False, p95_limit_us=limit,
                  p95_ratio=P95_RATIO, teacher_positions=0, measurement="Interleaved public app generation, warmed, microseconds.")
    if selected:
        store = RamAdmissions(store_path, budget_bytes=0)
        candidate = candidates[selected][1]
        result.update(published=True, checkpoint_sha256=sha256(candidate.serialize()).hexdigest(),
                      reason="Smaller equivalent checkpoint passed both public p95 comparisons and executable receipt checks.")

        def prepare(backup):
            result["original_checkpoint"] = str(backup)
            if journal is not None:
                _atomic(journal, encode(dict(checkpoint_sha256=result["checkpoint_sha256"], decision=result)))

        _commit(store, key, before, candidate, records, check, expected_head=expected_head, prepare=prepare)
    else:
        result["reason"] = "The incumbent passed selection; no smaller challenger cleared both checks."
    return result
