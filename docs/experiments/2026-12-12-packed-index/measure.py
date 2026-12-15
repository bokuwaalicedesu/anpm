"""Compare independently owned read indexes with matching decoded lookup results."""
import argparse
import gc
import gzip
from hashlib import sha256
import itertools
import json
import math
import os
from pathlib import Path
import platform
import random
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import get_clock_info, perf_counter_ns
import weakref
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from moc_ram import Packed, RamAdmissions, Resident, encode, executable_fields, numeric_receipt_qualified

FIXTURE = HERE.parent / "2026-12-12-cold-evidence"
ARCHIVE_SHA = "3c5b890186d67187fa68f37e5073ca9ed858536f8bd60bd8c4fdfffb076d2542"
ARMS = ("python", "cpp", "python_frozen")
ENDPOINTS = ("contract", "id")
ORDERS = tuple(itertools.permutations(ARMS))
BLOCKS, PROCESSES, WARMUPS = 24, 6, 12


class FrozenPython:
    """One read-only generation with the same digest keys and decoded API."""
    __slots__ = ("index",)

    def __init__(self, store):
        assert store.measure()["resident_records"] == 12
        self.index = dict(store._hot)
        assert all(isinstance(entry, Resident) for entry in self.index.values())

    def _lookup(self, key):
        entry = self.index.get(key)
        return None if entry is None else {**executable_fields(entry), "numeric_qualified": entry.numeric_qualified}

    def lookup_execution(self, context):
        return self._lookup(sha256(encode(context)).digest())

    def lookup_execution_id(self, digest):
        return self._lookup(RamAdmissions._digest_key(digest))

    def owned_bytes(self):
        # Exclude references to singleton booleans and b"". Deduplicate aliases.
        objects = [self, self.index]
        for key, row in self.index.items():
            objects.extend((key, row))
            objects.extend(buf for buf in row if isinstance(buf, bytes) and buf)
        return sum({id(obj): sys.getsizeof(obj) for obj in objects}.values())


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def prepare_fixture(folder):
    archive = FIXTURE / "pathways.zip"
    assert checksum(archive) == ARCHIVE_SHA
    expected = json.loads((FIXTURE / "results.json").read_text())["checkpoints"]
    with ZipFile(archive) as z:
        assert set(z.namelist()) == set(expected)
        for name, digest in expected.items():
            assert not Path(name).is_absolute() and ".." not in Path(name).parts
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
            assert checksum(target) == digest
    return expected


def fixture_rows(folder):
    rows = []
    for path in sorted(folder.glob("*.apm")):
        key = bytes.fromhex(path.stem)
        saved = Packed.read(path, key)
        row = saved.public()
        expected = {"program":row["program"], "numeric_qualified":numeric_receipt_qualified(row["provenance"])}
        if saved.nodes:
            expected["graph"] = row["graph"]
        assert sha256(encode(row["contract"])).digest() == key
        rows.append((row["contract"], path.stem, expected))
    assert len(rows) == 12
    return rows


def indexes(folder):
    from moc_packed_index import PackedIndex
    native_source = RamAdmissions(folder)
    reference = weakref.ref(native_source)
    native = PackedIndex.from_store(native_source)
    del native_source
    gc.collect()
    assert reference() is None, "Native snapshot still owns the source store"
    return {"python": RamAdmissions(folder), "cpp": native,
            "python_frozen": FrozenPython(RamAdmissions(folder))}


def check_lookups(instances, rows):
    for arm, index in instances.items():
        for c, digest, expected in rows:
            actual = index.lookup_execution(c)
            assert actual == expected and index.lookup_execution_id(digest) == expected, (arm, digest)
            # Mutating public results cannot alter the packed graph or another lookup.
            actual["program"].append("modified")
            if "graph" in actual:
                actual["graph"]["nodes"].clear()
            assert index.lookup_execution(c) == expected
            unknown = {**c, "study_revision":"unseen"}
            assert index.lookup_execution(unknown) is None
            assert index.lookup_execution_id(sha256(encode(unknown)).hexdigest()) is None


def accounting(instances, rows):
    store = instances["python"]
    c, digest, _ = next(r for r in rows if r[0]["operation"] == "explain_dual_scale")
    key = bytes.fromhex(digest)
    record = store._hot[key]
    oven = dict(entry_bytes=store._weight(key,record), contract_id_bytes=len(key),
                graph_bytes=len(record.nodes)+len(record.edges), nodes_bytes=len(record.nodes),
                edges_bytes=len(record.edges), key_header_bytes=sys.getsizeof(key)-len(key),
                nodes_header_bytes=sys.getsizeof(record.nodes)-len(record.nodes),
                edges_header_bytes=sys.getsizeof(record.edges)-len(record.edges),
                resident_tuple_bytes=sys.getsizeof(record))
    assert not record.program and oven["entry_bytes"] == sum(oven[name] for name in (
        "contract_id_bytes","graph_bytes","key_header_bytes","nodes_header_bytes","edges_header_bytes","resident_tuple_bytes"))
    m = store.measure()
    return dict(python={"resident_bytes":m["resident_bytes"], "breakdown":m["breakdown"]},
                cpp=instances["cpp"].measure(), python_frozen={"resident_bytes":instances["python_frozen"].owned_bytes()}), oven


def run_timed(folder, sequence):
    rows = fixture_rows(folder)
    instances = indexes(folder)
    check_lookups(instances, rows)
    for index in instances.values():
        for _ in range(WARMUPS):
            for context, digest, expected in rows:
                assert index.lookup_execution(context) == expected
                assert index.lookup_execution_id(digest) == expected
    rng = random.Random(68723 + sequence)
    blocks = []
    for block in range(BLOCKS):
        keys = rng.sample(range(len(rows)), len(rows))
        order = ORDERS[(sequence + block) % len(ORDERS)]
        block_data = {"keys":keys, "order":order}
        for endpoint in ENDPOINTS if (sequence+block)%2 == 0 else reversed(ENDPOINTS):
            input_idx, name = (0,"lookup_execution") if endpoint == "contract" else (1,"lookup_execution_id")
            by_arm = {}
            for arm in order:
                lookup = getattr(instances[arm], name)
                ns = []
                for i in keys:
                    row = rows[i]
                    query = row[input_idx]
                    start = perf_counter_ns()
                    value = lookup(query)
                    elapsed = perf_counter_ns() - start
                    assert value == row[2], (arm, i)
                    ns.append(elapsed)
                    del value
                by_arm[arm] = ns
            block_data[endpoint] = by_arm
        blocks.append(block_data)
    return dict(blocks=blocks, native_bytes=instances['cpp'].measure())


def summary(values):
    vals = sorted(values)
    return {"p50_ns":median(vals), "p95_ns":vals[math.ceil(.95*len(vals))-1], "n":len(vals)}


def describe(blocks, arm, endpoint, i=None):
    values = []
    for block in blocks:
        measured = block[endpoint][arm]
        values.extend(measured if i is None else [measured[block["keys"].index(i)]])
    return summary(values)


def run(args, folder):
    from moc_packed_index import library_path
    fixtures = prepare_fixture(folder)
    rows = fixture_rows(folder)
    arms = indexes(folder)
    check_lookups(arms, rows)
    memory, oven = accounting(arms, rows)
    # Install the I/O hook in this controller only; fresh timed children have none.
    opens = []
    def watch(event, fields):
        if event == "open" and isinstance(fields[0], str) and fields[0].endswith(".apm"):
            opens.append(fields[0])
    sys.addaudithook(watch)
    for index in arms.values():
        for context, digest, expected in rows:
            assert index.lookup_execution(context) == expected and index.lookup_execution_id(digest) == expected
    assert not opens
    pinned = sorted(os.sched_getaffinity(0))
    cpu = args.cpu if args.cpu is not None else pinned[min(4,len(pinned)-1)]
    assert cpu in pinned
    trials = []
    worker_storage = []
    for seq in range(PROCESSES):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", str(seq), "--store", str(folder), "--cpu", str(cpu)]
        trial = json.loads(subprocess.check_output(cmd, env=env))
        trials.append(trial['blocks'])
        worker_storage.append(trial['native_bytes'])
    all_blocks = [block for trial in trials for block in trial]
    report = {}
    for arm in ARMS:
        hits = describe(all_blocks, arm, "contract")
        ids = describe(all_blocks, arm, "id")
        report[arm] = dict(ram_bytes=memory[arm]["resident_bytes"],lookup_p50_ns=hits["p50_ns"],
                           lookup_p95_ns=hits["p95_ns"],id_p50_ns=ids["p50_ns"],id_p95_ns=ids["p95_ns"],
                           samples_per_endpoint=hits["n"],
                           process_lookup_medians_ns=[describe(trial,arm,"contract")["p50_ns"] for trial in trials])
    paths = []
    for i, (c, key, _) in enumerate(rows):
        paths.append(dict(domain=c["domain"], operation=c["operation"], id=key,
                          arms={a: {e:describe(all_blocks,a,e,i) for e in ENDPOINTS} for a in ARMS}))
    assert all(checksum(folder / name) == wanted for name,wanted in fixtures.items())
    sources = ["scripts/moc_packed_index.py","src/packed_index.cpp","include/anpm/packed_index.h",
               "scripts/moc_ram.py","scripts/moc_graph_codec.py","CMakeLists.txt"]
    build = Path(library_path()).resolve()
    info = dict(os=platform.platform(),cpu=next(s.split(": ",1)[-1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                  if s.startswith("model name")),cpu_pinned=cpu,allowed_cpus=pinned,python=sys.version,
                clock=str(get_clock_info("perf_counter")),compiler=subprocess.check_output(["g++-13","--version"],text=True).splitlines()[0],
                lib_sha256=checksum(build),build=build.parent.name, gc_enabled=gc.isenabled(),
                sources_sha256={s:checksum(ROOT/s) for s in sources},harness_sha256=checksum(Path(__file__)))
    result = dict(schema="anpm.packed-index-study.v1", count=len(rows),rows=report,oven=oven,memory=memory,
                  paths=paths,environment=info,native_bytes_by_worker=worker_storage,archive_sha256=ARCHIVE_SHA,record_files_sha256=fixtures,
                  result_sha256=sha256(encode([r[2] for r in rows])).hexdigest(),correctness=dict(hits=12,distinct_misses=12,
                  apm_opens_on_warm_hit=0, independent_native_lifetime=True, returned_copies=True))
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out/"raw.json.gz").open("wb") as f:
        f.write(gzip.compress(json.dumps(trials,separators=(",",":")).encode(), mtime=0))
    result["raw_sha256"] = checksum(args.out/"raw.json.gz")
    (args.out/"results.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(report,indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path)
    p.add_argument("--cpu", type=int)
    p.add_argument("--worker", type=int, help=argparse.SUPPRESS)
    p.add_argument("--store", type=Path, help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.worker is not None:
        os.sched_setaffinity(0,{args.cpu})
        print(json.dumps(run_timed(args.store,args.worker)))
    else:
        if not args.out:
            p.error("--out is required")
        with TemporaryDirectory() as tmp:
            run(args, Path(tmp))


if __name__ == "__main__":
    main()
