"""Pin and acquire the public prompt/document inputs for the third ANPM corpus study."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from fcntl import LOCK_EX, flock
from functools import lru_cache
from http.client import IncompleteRead, RemoteDisconnected
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import shutil
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

from moc_ram_guard import LowMemoryError, guarded_training

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/experiments/2026-12-13-phase3-corpus"
CACHE = Path.home() / ".local/share/anpm/corpora/phase3-v1/raw"
HUB = "https://huggingface.co"
MIB = 1024**2
SOURCES = {
    "smoltalk": ("HuggingFaceTB/smoltalk", "5feaf2fd3ffca7c237fc38d1861bc30365d48ffa"),
    "fineweb-edu": ("HuggingFaceFW/fineweb-edu", "87f09149ef4734204d70ed1d046ddc9ca3f2b8f9"),
}
LICENSES = {
    "smol-magpie-ultra": "apache-2.0",
    "smol-constraints": "apache-2.0",
    "smol-rewrite": "apache-2.0",
    "smol-summarize": "apache-2.0",
    "self-oss-instruct": "odc-by",
    "metamathqa-50k": "mit",
    "everyday-conversations": "apache-2.0",
    "fineweb-edu": "odc-by",
}
META_LIMIT = 1024**2
CHUNK = 1024**2
SEGMENT = 48 * MIB
DISK_RESERVE = 2 * 1024**3


def metadata(address):
    with urlopen(
        Request(address, headers={"User-Agent": "ANPM-research-corpus/1.0"}), timeout=25
    ) as response:
        raw = response.read(META_LIMIT + 1)
    if len(raw) > META_LIMIT:
        raise ValueError("Unexpectedly large dataset metadata response")
    return json.loads(raw)


def read_manifest():
    value = (STUDY / "sources.json").read_bytes()
    if sha256(value).hexdigest() != (STUDY / "sources.sha256").read_text().split()[0]:
        raise ValueError("The pinned source manifest digest differs")
    return json.loads(value)


def make_entry(dataset, component, path, size, digest, oid):
    repo, rev = SOURCES[dataset]
    if not re.fullmatch("[0-9a-f]{64}", digest) or not re.fullmatch("[0-9a-f]{40}", oid) or size <= 0:
        raise ValueError("Invalid upstream metadata")
    return dict(
        dataset=dataset,
        repository=repo,
        revision=rev,
        path=path,
        component=component,
        split="train",
        bytes=size,
        sha256=digest,
        pointer_blob=oid,
        license=LICENSES[component],
        url=f"{HUB}/datasets/{repo}/resolve/{rev}/{path}",
    )


def build_manifest():
    repo, rev = SOURCES["smoltalk"]
    smol = metadata(f"{HUB}/api/datasets/{repo}/revision/{rev}?blobs=true")
    if smol["sha"] != rev or smol["id"] != repo:
        raise ValueError("SmolTalk revision mismatch")
    files = []
    for item in smol["siblings"]:
        path = item["rfilename"]
        match = re.fullmatch(r"data/([a-z0-9-]+)/train-(\d{5})-of-(\d{5})\.parquet", path)
        if match and match[1] in LICENSES:
            lfs = item["lfs"]
            if lfs["size"] != item["size"]:
                raise ValueError("Unexpected SmolTalk LFS size")
            files.append(make_entry("smoltalk", match[1], path, item["size"], lfs["sha256"], item["blobId"]))
    for component in set(LICENSES) - {"fineweb-edu"}:
        shards = sorted(f["path"] for f in files if f["component"] == component)
        if not shards or shards != [
            f"data/{component}/train-{i:05}-of-{len(shards):05}.parquet" for i in range(len(shards))
        ]:
            raise ValueError(f"Incomplete shard sequence for {component}")
    repo, rev = SOURCES["fineweb-edu"]
    tree = metadata(f"{HUB}/api/datasets/{repo}/tree/{rev}/sample/10BT?limit=1000")
    selected = sorted(
        (x for x in tree if x["type"] == "file" and x["path"].endswith(".parquet")), key=lambda x: x["path"]
    )[:2]
    if [x["path"] for x in selected] != ["sample/10BT/000_00000.parquet", "sample/10BT/001_00000.parquet"]:
        raise ValueError("FineWeb-Edu sample shard selection differs")
    for item in selected:
        if item["lfs"]["size"] != item["size"]:
            raise ValueError("Unexpected FineWeb-Edu LFS size")
        files.append(
            make_entry(
                "fineweb-edu", "fineweb-edu", item["path"], item["size"], item["lfs"]["oid"], item["oid"]
            )
        )
    return dict(
        format="anpm.corpus.sources.v1",
        hash_algorithm="Git LFS SHA-256 of whole object",
        files=sorted(files, key=lambda f: (f["dataset"], f["path"])),
        total_bytes=sum(x["bytes"] for x in files),
    )


@lru_cache(maxsize=1)
def wsl_backing_mount():
    distro = os.environ.get("WSL_DISTRO_NAME")
    if not distro:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", distro):
        raise ValueError("Unable to identify the WSL distribution drive")
    command = (
        "$k=Get-ChildItem -LiteralPath 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Lxss' | "
        "Get-ItemProperty | Where-Object DistributionName -eq '" + distro + "'; "
        "if($null -eq $k.BasePath){exit 1}; [Console]::WriteLine($k.BasePath)"
    )
    path = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command], timeout=10, text=True
    ).strip()
    letter = re.search(r"([a-zA-Z]):", path)
    mount = Path("/mnt") / letter[1].lower() if letter else None
    if mount is None or not mount.is_mount():
        raise RuntimeError("Cannot measure the disk containing the WSL data volume")
    return mount


def free_bytes(folder):
    mount = wsl_backing_mount()
    guest = shutil.disk_usage(folder).free
    return min(guest, shutil.disk_usage(mount).free) if mount else guest


def digest_file(path, guard):
    digest = sha256()
    with path.open("rb") as input_file:
        while block := input_file.read(CHUNK):
            if guard.error:
                guard.check()
            digest.update(block)
    guard.check()
    return digest.hexdigest()


def safe_path(root, row):
    key = PurePosixPath(row["path"])
    if (
        key.is_absolute()
        or ".." in key.parts
        or len(key.parts) < 2
        or not re.fullmatch("[a-zA-Z0-9_./-]+", str(key))
    ):
        raise ValueError("Invalid manifest path")
    path = root / row["dataset"] / key
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Invalid source destination")
    return path


def grab_partial(row, partial, guard, attempt):
    count = partial.stat().st_size if partial.exists() else 0
    if not 0 <= count <= row["bytes"]:
        raise ValueError("Invalid partial file size")
    while count < row["bytes"]:
        guard.check()
        if free_bytes(partial.parent) < min(SEGMENT, row["bytes"] - count) + DISK_RESERVE:
            raise RuntimeError("Insufficient free disk space for next range")
        end = min(count + SEGMENT, row["bytes"]) - 1
        # A fresh resolve URL signs the exact byte range on the Hub's CDN.
        request = Request(
            f"{row['url']}?download=true&anpm_range={count}-{end}-{attempt}",
            headers={
                "Range": f"bytes={count}-{end}",
                "Accept-Encoding": "identity",
                "User-Agent": "ANPM-research-corpus/1.0",
            },
        )
        with urlopen(request, timeout=60) as stream:
            if stream.status == 206:
                if stream.headers.get("Content-Range") != f"bytes {count}-{end}/{row['bytes']}":
                    raise ValueError("Unexpected upstream Content-Range")
                stop = end + 1
            elif stream.status == 200 and count == 0:
                stop = row["bytes"]
            else:
                raise URLError("Server did not honor resume offset")
            if stream.getheader("Content-Encoding", "identity") != "identity":
                raise ValueError("Unexpected transfer encoding")
            with partial.open("ab") as output:
                while count < stop:
                    if guard.error:
                        guard.check()
                    block = stream.read(min(CHUNK, stop - count))
                    if not block:
                        raise URLError("Response ended before requested bytes")
                    output.write(block)
                    count += len(block)
                output.flush()
                os.fsync(output.fileno())


def fetch(root, row, guard, retries=5):
    target = safe_path(root, row)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    with target.with_name(target.name + ".lock").open("a+b") as lock:
        flock(lock, LOCK_EX)
        if target.exists():
            if target.stat().st_size != row["bytes"] or digest_file(target, guard) != row["sha256"]:
                raise ValueError(f"Existing source differs from pinned digest: {target}")
            return dict(
                path=row["path"], bytes=row["bytes"], sha256=row["sha256"], status="verified-existing"
            )
        for attempt in range(retries):
            try:
                grab_partial(row, partial, guard, attempt)
                if digest_file(partial, guard) != row["sha256"]:
                    partial.unlink()
                    raise URLError("Assembled partial failed checksum; restarting download")
                guard.check()
                os.replace(partial, target)
                fd = os.open(target.parent, os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                return dict(
                    path=row["path"],
                    bytes=row["bytes"],
                    sha256=row["sha256"],
                    status="downloaded-and-verified",
                )
            except LowMemoryError:
                raise
            except (URLError, TimeoutError, ConnectionError, IncompleteRead, RemoteDisconnected) as error:
                if attempt + 1 == retries:
                    raise RuntimeError(
                        f"Acquisition failed after {retries} attempts: {row['path']} ({type(error).__name__})"
                    ) from error
                time.sleep(min(2**attempt, 12))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pin", "download", "verify"])
    parser.add_argument("--raw", type=Path, default=CACHE)
    parser.add_argument("--jobs", type=int, choices=[1, 2, 3], default=2)
    args = parser.parse_args()
    if args.action == "pin":
        content = (json.dumps(build_manifest(), indent=2, ensure_ascii=False) + "\n").encode()
        dest = STUDY / "sources.json"
        if dest.exists() and dest.read_bytes() != content:
            raise ValueError("Existing pinned source inventory would change")
        dest.write_bytes(content)
        (STUDY / "sources.sha256").write_text(f"{sha256(content).hexdigest()}  sources.json\n")
        print(len(json.loads(content)["files"]), json.loads(content)["total_bytes"])
        return
    rows = read_manifest()["files"]
    args.raw.mkdir(parents=True, exist_ok=True)
    with guarded_training() as guard:
        if args.action == "verify":
            for row in rows:
                path = safe_path(args.raw, row)
                if (
                    not path.exists()
                    or path.stat().st_size != row["bytes"]
                    or digest_file(path, guard) != row["sha256"]
                ):
                    raise ValueError(f"Missing or unverified input: {row['path']}")
            print(f"All {len(rows)} raw objects verified")
            return
        remaining = 0
        for row in rows:
            path = safe_path(args.raw, row)
            part = path.with_name(path.name + ".part")
            if not path.exists():
                remaining += max(0, row["bytes"] - (part.stat().st_size if part.exists() else 0))
        if free_bytes(args.raw) < remaining + DISK_RESERVE:
            raise RuntimeError("The pinned files and disk reserve exceed available storage")
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for result in pool.map(
                lambda r: fetch(args.raw, r, guard), sorted(rows, key=lambda r: (0 if r["dataset"] == "fineweb-edu" and "000_00000" in r["path"] else 1, r["bytes"]))
            ):
                print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
