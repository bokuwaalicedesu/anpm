"""Checkpoint and lease immutable C++ serving images alongside the canonical growing store."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import fcntl
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import tempfile
import threading

from moc_learning_events import GENERATION_DIRECTORY as DIRECTORY
from moc_ram import encode, ensure_dir, fsync_dir
from moc_ram_guard import guarded_training

IDENTIFIER = re.compile(r"[0-9a-f]{64}")
SELECTION_POLICY = "packed-graph-bytes-v1"
_FIXTURE_POLICY = "isolated-benchmark-v1"
_MARKER = ".anpm-benchmark-workspace"
START = {"active": None, "previous": None, "revision": 0}
_CACHE_LOCK = threading.RLock()


class StaleGeneration(ValueError):
    """A new publication or new learning invalidated the candidate."""


def _store(path):
    return Path(getattr(path, "path", path)).expanduser().resolve()


def _source_files(store):
    # The serving authority consists of admitted records, current links, phrase decisions,
    # and active router/policy release pointers and their versioned binary artifacts.
    for pattern in (
        "*.apm",
        "context-links/*.acl",
        "context-links/active-expressions.bin",
        "phrase-lessons-v1/bindings.bin",
        "routers/*.json",
    ):
        yield from store.glob(pattern)
    for name in ("public-binding", "offer-scope", "retail-context"):
        folder = store / name
        yield from folder.glob("active.json")
        yield from folder.rglob("*.bin")


def source_identity(path, *, check=None):
    store = _store(path)
    hasher = sha256()
    for index, file in enumerate(sorted(_source_files(store))):
        if check is not None and index % 32 == 0:
            check()
        part = sha256()
        with file.open("rb") as stream:
            for n, block in enumerate(iter(lambda: stream.read(65536), b"")):
                if check is not None and n > 0 and n % 16 == 0:
                    check()
                part.update(block)
        hasher.update(file.relative_to(store).as_posix().encode("utf-8") + b"\0" + part.digest())
    return hasher.hexdigest()


def _epoch(store, watched=()):
    # Normal publishers install complete records and use atomic replacements for changed
    # pointers. Subdirectory creation or a commit changes the corresponding directory epoch.
    # Recheck the full identity on a new epoch. Canonical guards always remain in force.
    values = []
    for sub in (
        ".",
        "context-links",
        "phrase-lessons-v1",
        "routers",
        "public-binding",
        "offer-scope",
        "retail-context",
        "phrase-lessons-v1/bindings.bin",
        "context-links/active-expressions.bin",
        "public-binding/active.json",
        "offer-scope/active.json",
        "retail-context/active.json",
        *watched,
    ):
        try:
            stat = (store / sub).stat()
            values.append((stat.st_ino, stat.st_ctime_ns, stat.st_size))
        except FileNotFoundError:
            values.append(None)
    return tuple(values)


def _id(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


@contextmanager
def _lock(folder, exclusive, *, initialize=False):
    if initialize:
        ensure_dir(folder)
    with (folder / "writer.lock").open("ab" if initialize else "rb") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield


def _head(folder):
    try:
        obj = json.loads((folder / "head.json").read_bytes())
    except FileNotFoundError:
        return dict(START)
    if not isinstance(obj, dict) or set(obj) != set(START):
        raise ValueError("Invalid generation head")
    if (
        type(obj["revision"]) is not int
        or obj["revision"] < 1
        or any(v is not None and not _id(v) for v in (obj["active"], obj["previous"]))
        or obj["active"] == obj["previous"]
    ):
        raise ValueError("Invalid generation head state")
    return obj


def head(path):
    # HEAD is one atomic file. The token includes revision to reject ABA publication.
    return _head(_store(path) / DIRECTORY)


def _write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".writing-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temp, path)
            fsync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def _switch(folder, old, target):
    row = {"active": target, "previous": old["active"], "revision": old["revision"] + 1}
    _write(folder / "head.json", encode(row))
    return row


def _check_results(q, source, checksum):
    if not isinstance(q, dict):
        raise ValueError("A measured qualification receipt is required")
    if (
        type(q.get("release_checkpointed", False)) is not bool
        or q.get("source") != source
        or q.get("arena_sha256") != checksum
        or type(q.get("heldout_cases")) is not int or q["heldout_cases"] < 1
        or type(q.get("heldout_passed")) is not int or q["heldout_passed"] != q["heldout_cases"]
        or type(q.get("regressions")) is not int or q["regressions"] != 0
        or any(type(q.get(k)) not in (int, float) or not isfinite(q[k]) or q[k] <= 0
               for k in ("candidate_p95_us", "limit_p95_us"))
        or q["candidate_p95_us"] > q["limit_p95_us"]
    ):
        raise ValueError("Generation failed identity, held-out correctness or tail latency")


def _check_qualification(q, source, checksum):
    _check_results(q, source, checksum)
    if (
        q.get("selection_policy") != SELECTION_POLICY or q.get("fixture")
        or not _id(q.get("baseline_arena_sha256"))
        or any(type(q.get(k)) is not int or q[k] < 1
               for k in ("baseline_packed_bytes", "candidate_packed_bytes"))
        or q["candidate_packed_bytes"] >= q["baseline_packed_bytes"]
    ):
        raise ValueError("A new release requires a strictly smaller verified packed graph")


def _benchmark_path(store):
    # Only roots created by benchmark_workspace carry this marker. Binding to the
    # real pathname prevents copying staged evidence into a serving store.
    for root in (store, *store.parents):
        marker = root / _MARKER
        if marker.is_file() and marker.read_text() == str(root):
            return True
    return False


@contextmanager
def benchmark_workspace(prefix="anpm-generation-benchmark-"):
    """Create a disposable workspace that may stage either side of an experiment."""
    with tempfile.TemporaryDirectory(prefix=prefix) as name:
        root = Path(name).resolve()
        (root / _MARKER).write_text(str(root))
        yield root


@dataclass(frozen=True)
class Generation:
    id: str
    path: Path
    source: str
    checksum: str
    release_checkpointed: bool

    def read(self):
        data = self.path.read_bytes()
        if sha256(data).hexdigest() != self.checksum:
            raise ValueError("Corrupt generation arena")
        return data


def _generation(folder, key):
    evidence = folder / "evidence" / (key + ".json")
    stat = evidence.stat()
    return _checked_generation(folder, key, stat.st_ino, stat.st_ctime_ns)


@lru_cache(maxsize=4)
def _checked_generation(folder, key, inode, changed):
    meta = json.loads((folder / "evidence" / (key + ".json")).read_bytes())
    if (
        sha256(encode(meta)).hexdigest() != key
        or not _id(meta.get("source"))
        or not _id(meta.get("arena_sha256"))
    ):
        raise ValueError("Invalid generation identity or qualification receipt")
    policy = meta.get("selection_policy")
    if policy == _FIXTURE_POLICY:
        if not meta.get("fixture") or not _benchmark_path(folder.parent):
            raise ValueError("Benchmark generation outside its disposable workspace")
    elif "selection_policy" not in meta:
        # An immutable legacy generation was already published with this receipt.
        # Keep it readable and rollbackable; publish() cannot admit a new one this way.
        _check_results(meta, meta["source"], meta["arena_sha256"])
        if (type(meta.get("baseline_resident_bytes")) is not int
            or type(meta.get("candidate_resident_bytes")) is not int
            or not 0 < meta["candidate_resident_bytes"] < meta["baseline_resident_bytes"]):
            raise ValueError("Invalid historical generation receipt")
    else:
        _check_qualification(meta, meta["source"], meta["arena_sha256"])
    return Generation(
        key,
        folder / "arenas" / (key + ".arena"),
        meta["source"],
        meta["arena_sha256"],
        meta.get("release_checkpointed", False),
    )


def _verify_arena(store, arena, guard, *, check=lambda: None):
    """Recover every canonical logical instruction, wire and qualification bit from the actual image."""
    from moc_ram import Packed, Resident, executable_fields
    from moc_sleep import HEADER
    from moc_sleep_direct import DirectImage

    files = sorted(store.glob("*.apm"))
    image = DirectImage(arena)
    try:
        if HEADER.unpack_from(arena)[0] != len(files):
            raise ValueError("Generation directory differs from canonical admissions")
        for file in files:
            check()
            guard.check()
            key = bytes.fromhex(file.stem)
            resident = Resident.from_packed(Packed.read(file, key))
            row = image.lookup_execution_id(key)
            expected = executable_fields(resident)
            if row is None or row["numeric_qualified"] != resident.numeric_qualified:
                raise ValueError(f"Generation qualification differs for {file.stem}")
            graph = row.get("graph")
            if graph is not None:
                graph = dict(graph, nodes=list(graph["nodes"]))
            if row["program"] != expected["program"] or graph != expected.get("graph"):
                raise ValueError(f"Generation changes a logical node, operand or result for {file.stem}")
    finally:
        image.close()


def _baseline_image(store, source, active, check):
    if active is not None and active.source == source:
        return active.read()
    from moc_sleep import load_roots, pack
    return pack(load_roots(store, check), {}, check=check)[0]


def incumbent_image(path, source, expected_head, *, check=lambda: None):
    """Return the executable baseline for this snapshot, including its directory and helper bank."""
    store = _store(path)
    with pin(store) as active:
        if (active.id if active else None) != expected_head["active"] or head(store) != expected_head:
            raise StaleGeneration("Generation head moved before reading the incumbent")
        image = _baseline_image(store, source, active, check)
        if source_identity(store, check=check) != source or head(store) != expected_head:
            raise StaleGeneration("Learned state or generation head changed while reading the incumbent")
        return image


def stage_benchmark(path, arena, *, source, expected_head, qualification, check=lambda: None):
    """Install a labelled control or challenger in an explicitly disposable benchmark workspace."""
    if not isinstance(qualification, dict) or not qualification.get("fixture") or not _benchmark_path(_store(path)):
        raise ValueError("Staging requires a labelled fixture inside a fresh benchmark workspace")
    receipt = dict(qualification, selection_policy=_FIXTURE_POLICY)
    if receipt.get("source") != source or receipt.get("arena_sha256") != sha256(arena).hexdigest():
        raise ValueError("Benchmark image and supplied snapshot identity differ")
    return _install(path, arena, source, expected_head, receipt, check, staged=True)


def publish(path, arena, *, source, expected_head, qualification, check=lambda: None):
    """Install a previously qualified layout. Publication never replaces canonical checkpoints."""
    if not isinstance(arena, bytes) or not arena:
        raise ValueError("Invalid generation arena")
    _check_qualification(qualification, source, sha256(arena).hexdigest())
    return _install(path, arena, source, expected_head, qualification, check, staged=False)


def _install(path, arena, source, expected_head, qualification, check, *, staged):
    store = _store(path)
    folder = store / DIRECTORY
    if not isinstance(arena, bytes) or not arena or not _id(source):
        raise ValueError("Invalid arena or source identity")
    checksum = sha256(arena).hexdigest()
    report = encode(qualification)
    key = sha256(report).hexdigest()
    with guarded_training() as guard, _lock(folder, True, initialize=True):
        state = _head(folder)
        if state != expected_head:
            raise StaleGeneration("Generation head moved during sleep")
        # Consistent with RamAdmissions._save. Concurrent additions either precede
        # the compare-and-swap and reject it, or follow it in the canonical store.
        with (store / ".admit.lock").open("ab") as checkpoint_lock:
            fcntl.flock(checkpoint_lock, fcntl.LOCK_SH)
            if source_identity(store, check=check) != source:
                raise StaleGeneration("Canonical learned state changed during sleep")
            check()
            _verify_arena(store, arena, guard, check=check)
            if state["active"] == key:
                if _generation(folder, key).read() != arena:
                    raise ValueError("Active immutable arena failed its checksum")
                return key
            if not staged:
                current = _generation(folder, state["active"]) if state["active"] else None
                def check_baseline():
                    check()
                    guard.check()

                before = _baseline_image(store, source, current, check_baseline)
                if (qualification["baseline_arena_sha256"] != sha256(before).hexdigest()
                    or qualification["baseline_packed_bytes"] != len(before)
                    or qualification["candidate_packed_bytes"] != len(arena)):
                    raise ValueError("Reported packed sizes or baseline hash differ from the actual images")
            ensure_dir(folder / "arenas")
            ensure_dir(folder / "evidence")
            artifact = folder / "arenas" / (key + ".arena")
            if artifact.exists():
                if sha256(artifact.read_bytes()).hexdigest() != checksum:
                    raise ValueError("Existing immutable arena failed its checksum")
            else:
                _write(artifact, arena)
            _write(folder / "evidence" / (key + ".json"), report)
            guard.check()
            if source_identity(store, check=check) != source:
                raise StaleGeneration("Live bindings or dendrites changed during checkpoint")
            check()
            _switch(folder, state, key)
    return key


@contextmanager
def pin(path):
    """Lease the active arena at one instant. Readers can finish across retirements."""
    folder = _store(path) / DIRECTORY
    if not (folder / "head.json").is_file():
        yield None
        return
    lease = None
    generation = None
    try:
        with _lock(folder, False):
            key = _head(folder)["active"]
            if key is not None:
                generation = _generation(folder, key)
                lease = generation.path.open("rb")
                fcntl.flock(lease, fcntl.LOCK_SH)
        yield generation
    finally:
        if lease is not None:
            lease.close()


def rollback(path, *, expected_head):
    folder = _store(path) / DIRECTORY
    with _lock(folder, True):
        state = _head(folder)
        if state != expected_head or not state["revision"]:
            raise StaleGeneration("No matching generation to roll back")
        previous = state["previous"]
        if previous is not None:
            _generation(folder, previous).read()
        return _switch(folder, state, previous)


def collect(path):
    """Reclaim only unreachable arena files once all cross-process leases have ended."""
    folder = _store(path) / DIRECTORY
    removed, busy = [], []
    if not (folder / "writer.lock").exists():
        return {"removed": removed, "leased": busy}
    with _lock(folder, True):
        state = _head(folder)
        protected = {state["active"], state["previous"]}
        for arena in sorted((folder / "arenas").glob("*.arena")):
            if not _id(arena.stem) or arena.stem in protected:
                continue
            with arena.open("rb") as lease:
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    busy.append(arena.stem)
                    continue
                arena.unlink()
                removed.append(arena.stem)
        if removed:
            fsync_dir(folder / "arenas")
        # Incomplete writes cannot be live while the generation writer lock is held.
        for parent in (folder, folder / "arenas", folder / "evidence"):
            stale = list(parent.glob(".writing-*"))
            for temp in stale:
                temp.unlink()
            if stale:
                fsync_dir(parent)
    return {"removed": removed, "leased": busy}


@contextmanager
def serving_store(canonical):
    """Use one validated resident adapter per canonical instance and generation.

    A different active revision is observed on the next public request. A request is
    pinned to its arena even if a later request retires and replaces the cache entry.
    Canonical authority remains available for newly learned contracts and guards.
    """
    from moc_ram import RamAdmissions

    if not isinstance(canonical, RamAdmissions):
        yield canonical
        return
    store = canonical.path
    selected = canonical
    with ExitStack() as leases:
        try:
            generation = leases.enter_context(pin(store))
            with _CACHE_LOCK:
                cached = getattr(canonical, "_sleep_generation_cache", None)
                if generation is None:
                    if cached is not None:
                        del canonical._sleep_generation_cache
                else:
                    # Current scope checkpoints may be atomically updated in their
                    # versioned directory. Their stat is cheap relative to rereading
                    # every graph, and the existing serving gates still consult them.
                    watched = cached[2] if cached and cached[0] == generation.id else ()
                    epoch = _epoch(store, watched)
                    if not cached or cached[:2] != (generation.id, epoch):
                        from moc_sleep_dispatch import DirectStore

                        watched = (
                            generation.path,
                            *sorted((store / "routers").glob("*.json")),
                            *(
                                x
                                for name in ("public-binding", "offer-scope", "retail-context")
                                for x in sorted((store / name).rglob("*.bin"))
                            ),
                        )
                        epoch = _epoch(store, watched)
                        adapter = None
                        if source_identity(store) == generation.source:
                            blob = generation.read()
                            adapter = DirectStore(store, blob, canonical=canonical)
                            if _epoch(store, watched) != epoch:
                                adapter = None
                            elif generation.release_checkpointed:
                                adapter.release_covered(blob)
                        cached = (generation.id, epoch, watched, adapter)
                        canonical._sleep_generation_cache = cached
                    if cached[3] is not None:
                        selected = cached[3]
        except (OSError, ValueError, RuntimeError, ImportError) as exc:
            # Corruption or a missing optional native implementation must not break
            # the ordinary canonical route. Expose why this generation did not serve.
            canonical.sleep_generation_error = str(exc)
            with _CACHE_LOCK:
                if hasattr(canonical, "_sleep_generation_cache"):
                    del canonical._sleep_generation_cache
        yield selected


def main(argv=None):
    from argparse import ArgumentParser

    cli = ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    inspect_cmd = commands.add_parser("inspect", help="Read the current source and publication baseline")
    install = commands.add_parser(
        "publish", help="Install an eligible, measured decision for this source and arena"
    )
    revert = commands.add_parser("rollback", help="Restore the predecessor of the inspected revision")
    prune = commands.add_parser("collect", help="Reclaim retired arenas whose readers have drained")
    for cmd in (inspect_cmd, install, revert, prune):
        cmd.add_argument("--store", type=Path, required=True)
    install.add_argument("--arena", type=Path, required=True)
    install.add_argument("--report", type=Path, required=True, help="The staged gate's decision.json")
    install.add_argument(
        "--primary", type=Path, required=True, help="Original measured report referenced by the decision"
    )
    for cmd in (install, revert):
        cmd.add_argument(
            "--baseline", type=Path, required=True, help="Output of inspect before the operation"
        )
    args = cli.parse_args(argv)
    if args.command == "inspect":
        result = {"head": head(args.store), "source": source_identity(args.store)}
    elif args.command == "collect":
        result = collect(args.store)
    else:
        baseline = json.loads(args.baseline.read_bytes())
        if args.command == "rollback":
            result = rollback(args.store, expected_head=baseline["head"])
        else:
            from moc_sleep_cycle import run_cycle
            folder = args.report.resolve().parent
            if (args.report.resolve() != folder / "decision.json"
                or args.primary.resolve() != folder / "results.json"):
                cli.error("Supply the independent bundle's decision.json and results.json")
            report = json.loads(args.report.read_bytes())
            checksum = sha256(args.arena.read_bytes()).hexdigest()
            if (report.get("eligible") is not True or report.get("fixture") is not False
                or checksum != report.get("selected_arena_sha256")
                or report.get("primary_report_sha256") != sha256(args.primary.read_bytes()).hexdigest()):
                cli.error("Supply the eligible production bundle and its matching arena")
            try:
                _check_qualification(report.get("publication_qualification"), baseline["source"], checksum)
            except ValueError as exc:
                cli.error(str(exc))
            with guarded_training() as guard:
                run = run_cycle(args.store, qualification_dir=folder, expected_head=baseline["head"],
                                expected_source=baseline["source"], expected_arena=checksum, check=guard.check)
            if not run["published"]:
                cli.error(run["reason"])
            result = {"generation": run["head_after"]["active"], "head": run["head_after"]}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
