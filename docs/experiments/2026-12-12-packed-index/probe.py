"""Amortized read-only membership, with prebuilt digest arrays and no graph decoding."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from measure import ARCHIVE_SHA, HERE, PROCESSES, FrozenPython, RamAdmissions, checksum, fixture_rows, prepare_fixture, summary
from moc_packed_index import PackedIndex, library_path

REPEATS = 256
PAIRS = 16


def count_python(mapping, keys, repeats):
    hits = 0
    for _ in range(repeats):
        for key in keys:
            hits += key in mapping
    return hits


def run_block(folder, worker):
    store = RamAdmissions(folder)
    native = PackedIndex.from_store(store)
    frozen = FrozenPython(RamAdmissions(folder)).index
    # The query objects do not share object identity with the dictionary keys.
    keys = [bytes.fromhex(digest) for _,digest,_ in fixture_rows(folder)]
    misses = [key[:-1] + bytes([key[-1] ^ 1]) for key in keys]
    assert all(key not in frozen for key in misses)
    assert all(query is not saved for query in keys for saved in frozen)
    both = {"all_hits":keys, "half_misses":keys+misses}
    rng = random.Random(9012+worker)
    for seq in both.values():
        for key in seq:
            hash(key)
        assert count_python(frozen,seq,8) == native.batch_probe(b"".join(seq),8) == 12*8
    reports = []
    for p in range(PAIRS):
        for name in both if (p+worker)%2 == 0 else reversed(both):
            seq = rng.sample(both[name],len(both[name]))
            packed = b"".join(seq)
            ops = {"cpp":lambda:native.batch_probe(packed,REPEATS),
                   "python_frozen":lambda:count_python(frozen,seq,REPEATS)}
            sample = {}
            for arm in ops if (p+worker)%2 == 0 else reversed(ops):
                fn = ops[arm]
                start = perf_counter_ns()
                count = fn()
                elapsed = perf_counter_ns() - start
                assert count == 12*REPEATS
                sample[arm] = elapsed
            reports.append(dict(pair=p,case=name,probes=len(seq)*REPEATS,expected_hits=count,elapsed_ns=sample))
    return reports


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path)
    cli.add_argument("--cpu",type=int,default=4)
    cli.add_argument("--worker",type=int)
    cli.add_argument("--store",type=Path)
    args=cli.parse_args()
    if args.worker is not None:
        os.sched_setaffinity(0,{args.cpu})
        print(json.dumps(run_block(args.store,args.worker)))
        return
    if not args.out:
        cli.error("--out is required")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        digests = prepare_fixture(folder)
        blocks = []
        for i in range(PROCESSES):
            cmd = [sys.executable, __file__, "--store", str(folder), "--worker",str(i),"--cpu",str(args.cpu)]
            env = dict(os.environ,PYTHONDONTWRITEBYTECODE="1",PYTHONHASHSEED="0")
            blocks.append(json.loads(subprocess.check_output(cmd,env=env)))
        assert all(checksum(folder/name)==digest for name,digest in digests.items())
    stats={}
    for name in ("all_hits","half_misses"):
        rows=[s for b in blocks for s in b if s["case"]==name]
        stats[name] = {arm:summary([row["elapsed_ns"][arm]/row["probes"] for row in rows])
                       for arm in ("python_frozen","cpp")}
    result=dict(schema="anpm.packed-index.probe.v1", archive_sha256=ARCHIVE_SHA,cpu=args.cpu,
                release_library_sha256=checksum(library_path()),harness_sha256=checksum(Path(__file__)),
                repeats=REPEATS,stats_batch_mean_ns_per_key=stats,workers=blocks)
    args.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(stats))


if __name__=="__main__":
    main()
