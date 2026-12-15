"""Verify local corpus shards against an independently identified, ordered source manifest."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from time import monotonic

from moc_curriculum import write_durable
from moc_ram_guard import require_headroom
from moc_training_supervisor import training_cli


def inventory(path, expected_digest, check=require_headroom):
    check()
    # The manifest describes shards, not examples. The corpus itself is read in 1 MiB chunks.
    payload = path.read_bytes()
    identity = sha256(payload).hexdigest()
    if identity != expected_digest:
        raise ValueError("The source manifest differs from the supplied digest")
    manifest = json.loads(payload)
    if manifest.get("schema") != "anpm.ordered-source.v1" or manifest.get("model") != "thinkingmachines/Inkling-2-Mini":
        raise ValueError("Expected an ordered Inkling 2 Mini source manifest")
    for key in ("stage","source_reference","selection_and_order","encoding"):
        if not isinstance(manifest.get(key),str) or not manifest[key].strip():
            raise ValueError(f"Missing source description: {key}")
    if not isinstance(manifest.get("shards"),list) or not manifest["shards"]:
        raise ValueError("A source manifest needs at least one shard")
    buf = bytearray(1024*1024)
    shards = []
    root = path.parent.resolve()
    for i,record in enumerate(manifest["shards"]):
        check()
        relative = Path(record["file"])
        source = (root / relative).resolve()
        if relative.is_absolute() or not source.is_relative_to(root) or not source.is_file():
            raise ValueError(f"Unavailable corpus shard {i}")
        if not re.fullmatch("[a-f0-9]{64}", record["sha256"]):
            raise ValueError(f"Invalid shard digest {i}")
        checksum, count = sha256(), 0
        since = monotonic()
        with source.open("rb",buffering=0) as stream:
            while n := stream.readinto(buf):
                checksum.update(memoryview(buf)[:n])
                count += n
                if monotonic() - since >= .5:
                    check()
                    since = monotonic()
        if checksum.hexdigest() != record["sha256"] or count != record["bytes"]:
            raise ValueError(f"Shard {i} differs from its referenced source")
        shards.append({"ordinal":i,"file":str(relative),"bytes":count,"sha256":checksum.hexdigest()})
    check()
    return {"schema":"anpm.verified-source.v1","manifest_sha256":identity,"model":manifest["model"],
            "stage":manifest["stage"],"source_reference":manifest["source_reference"],
            "selection_and_order":manifest["selection_and_order"],"encoding":manifest["encoding"],
            "shards":shards,"bytes":sum(x["bytes"] for x in shards),"byte_integrity_verified":True,
            "membership_evidence":"Supplier reference in source_reference; matching bytes alone cannot establish training membership."}


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("--manifest-sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    output = args.output.resolve()
    if output.exists():
        p.error("Use a new inventory output path")
    result = inventory(args.source.resolve(),args.manifest_sha256)
    output.parent.mkdir(parents=True,exist_ok=True)
    write_durable(output,result)
    print(f"Verified {len(result['shards'])} ordered shards, {result['bytes']} bytes.")
    return 0


if __name__=="__main__":
    raise SystemExit(training_cli(main,Path(__file__).resolve()))
