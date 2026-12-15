"""Versioned, bounded ZIP transfer of committed ANPM lessons and their verifier evidence."""
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import BadZipFile, ZIP_STORED, ZipFile, ZipInfo
import zlib

from moc_portable_capabilities import registry
from moc_ram import RamAdmissions, fsync_dir
from moc_router_cycle import _lock
from moc_teaching_loop import CRC, ENTRY, HEADER, LOCAL, MAGIC, _id, _source, _where, claim_status

ROOT = "portable-teaching-v1"
CATALOG = f"{ROOT}/catalog.json"
MARKER = f"{ROOT}/imported-bundle.json"
FORMAT = "anpm.portable-bundle.v1"
MAX_ENTRIES = 4096
MAX_FILE = 4 * 1024 * 1024
MAX_ARCHIVE = 64 * 1024 * 1024
LESSON = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
HEX = re.compile(r"[0-9a-f]{64}")
END = struct.Struct("<4s4H2LH")


def _bytes(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def _json(data):
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result:
                raise ValueError("Repeated JSON field in portable evidence")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def _root(store):
    return Path(getattr(store,"path",store)).expanduser().resolve()


def _digest(data):
    return sha256(data).hexdigest()


def _read(root, relative):
    path = root / relative
    if (path.resolve() != path or not path.is_file() or path.stat().st_size > MAX_FILE):
        raise ValueError(f"Missing, linked or oversized portable record: {relative}")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("Oversized portable record")
    return data


def _catalog(data):
    cat = _json(data)
    if (not isinstance(cat, dict) or set(cat) != {"version","generation","lessons"} or
            type(cat["version"]) is not int or cat["version"] != 1 or
            type(cat["generation"]) is not int or cat["generation"] < 0 or not isinstance(cat["lessons"],dict)):
        raise ValueError("Unsupported portable catalog")
    if (not cat["lessons"] or len(cat["lessons"]) > MAX_ENTRIES//4 or any(
            not LESSON.fullmatch(k) or not isinstance(v,str) for k,v in cat["lessons"].items())):
        raise ValueError("Invalid or empty portable lesson list")
    return cat


def _no_transport_secrets(value):
    if isinstance(value,dict):
        for key,child in value.items():
            if key.casefold().replace("-","_") in ("authorization","api_key","apikey","access_token",
                                                   "refresh_token","proxy_authorization","cookie","set_cookie"):
                raise ValueError("Portable evidence contains transport credentials")
            _no_transport_secrets(child)
    elif isinstance(value,list):
        for child in value:
            _no_transport_secrets(child)


def _snapshot(store):
    from moc_portable_teaching import verify_installed
    root = _root(store)
    data = {CATALOG:_read(root,CATALOG)}
    cat = _catalog(data[CATALOG])
    caps = registry()
    versions = {}
    claims = {}
    total = len(data[CATALOG])

    def add(name, payload):
        nonlocal total
        if name in data:
            if data[name] != payload:
                raise ValueError("Conflicting evidence dependency")
            return
        total += len(payload)
        if total > MAX_ARCHIVE or len(data) >= MAX_ENTRIES-1:
            raise ValueError("Portable store exceeds the bundle size limit")
        data[name] = payload

    for lesson,name in sorted(cat["lessons"].items()):
        cap = caps.get(name)
        if cap is None:
            raise ValueError(f"Missing installed verifier for {name}")
        versions[name] = cap.version
        folder = f"{ROOT}/jobs/{lesson}"
        for filename in ("request.json","observation.json","result.json"):
            path = f"{folder}/{filename}"
            payload = _read(root,path)
            _no_transport_secrets(_json(payload))
            add(path,payload)
        result = _json(data[f"{folder}/result.json"])
        claim_id,_ = _where(root,cap.claim_domain,cap.graph_id)
        if (result.get("status") != "admitted" or result.get("lesson_id") != lesson or
                result.get("graph_id") != cap.graph_id or result.get("verifier_version") != cap.version or
                type(result.get("generation")) is not int or not 0 < result["generation"] <= cat["generation"] or
                result.get("capability") != name or result.get("claim_id") != claim_id or
                not isinstance(result.get("source_id"),str)):
            raise ValueError("Portable result disagrees with its catalog or capability")
        source = result["source_id"]
        status = claim_status(store,cap.claim_domain,cap.graph_id,source)
        if not status["active"] or not HEX.fullmatch(status.get("evidence_id") or ""):
            raise ValueError("Portable lesson has no active evidence witness")
        base = f"teaching-v1/claims/{claim_id}"
        local_proof = dict(domain=cap.claim_domain,relation=cap.graph_id,source_id=source,
                           teacher_id=result["teacher_id"],checks=result["checks"],challenge=None,
                           evidence=dict(verifier=cap.version,observation=result["observation_sha256"]))
        witness = _id(local_proof)
        if result.get("evidence_id",witness) != witness:
            raise ValueError("Portable result names a different evidence witness")
        witness_file = f"{base}/{witness}.json"
        proof = _read(root,witness_file)
        if _json(proof) != local_proof:
            raise ValueError("Portable evidence differs from the claimed source and observation")
        add(witness_file,proof)
        claims.setdefault(base,{})[_source(source)] = bytes.fromhex(status["evidence_id"])
        graph = cap.graph_id + ".apm"
        if graph not in data:
            record = store.lookup(cap.contract)
            if not record:
                raise ValueError("Missing portable graph checkpoint")
            _no_transport_secrets(record["provenance"])
            add(graph,_read(root,graph))
        if verify_installed(store,lesson) is not True:
            raise ValueError("Independent verification did not approve installed lesson")
    # Only the selected, independently verified source rows are transferred. Other
    # sources under the same claim ID can include unrelated or unverified evidence.
    for base,rows in claims.items():
        if any(f"{base}/{w.hex()}.json" not in data for w in rows.values()):
            raise ValueError("Active claim witness belongs to an unpublished lesson")
        body = HEADER.pack(MAGIC,0,len(rows),len(rows)) + b"".join(
            ENTRY.pack(key,LOCAL,rows[key]) for key in sorted(rows))
        add(base+"/index.bin",body+CRC.pack(zlib.crc32(body)))
    return cat, versions, data


def _file_map(data):
    return {name:{"bytes":len(blob),"sha256":_digest(blob)} for name,blob in sorted(data.items())}


def _entry(out,name,blob):
    info = ZipInfo(name)
    info.compress_type = ZIP_STORED
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    out.writestr(info,blob)


def _receipt(status,archive,store,digest,cat,files):
    return dict(status=status,archive=str(archive),store=str(store),sha256=digest,
                generation=cat["generation"],lessons=sorted(cat["lessons"]),files=len(files),
                bytes=sum(x["bytes"] for x in files.values()))


def _file_digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for data in iter(lambda:stream.read(1024*1024),b""):
            h.update(data)
    return h.hexdigest()


def export_store(store_or_path, archive_path):
    root = _root(store_or_path)
    archive = Path(archive_path).expanduser().absolute()
    if not (root/CATALOG).is_file():
        raise ValueError("No published portable curriculum")
    if archive.resolve().is_relative_to(root):
        subpath = archive.resolve().relative_to(root)
        if (not subpath.parts or subpath.parts[0] in (ROOT,"teaching-v1") or
                len(subpath.parts)==1 and subpath.suffix==".apm"):
            raise ValueError("A bundle destination cannot replace a serving checkpoint or its evidence")
    archive.parent.mkdir(parents=True,exist_ok=True)
    with _lock(root/ROOT/"publish.lock"):
        if (root/ROOT/"installing.json").exists():
            raise ValueError("A portable lesson installation is in progress")
        cat,versions,data = _snapshot(RamAdmissions(root,budget_bytes=0))
    files = _file_map(data)
    manifest = _bytes(dict(schema=FORMAT,capabilities=versions,files=files))
    with NamedTemporaryFile(prefix=".anpm-bundle-",dir=archive.parent,delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        with ZipFile(temp_path,"w",allowZip64=False) as out:
            _entry(out,"manifest.json",manifest)
            for name in sorted(data):
                _entry(out,name,data[name])
        if temp_path.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Bundle exceeds archive byte limit")
        with temp_path.open("rb") as stream:
            os.fsync(stream.fileno())
        checksum = _file_digest(temp_path)
        os.replace(temp_path,archive)
        fsync_dir(archive.parent)
    finally:
        temp_path.unlink(missing_ok=True)
    return _receipt("exported",archive,root,checksum,cat,files)


def _allowed(name):
    if not isinstance(name,str) or len(name)>240 or name!=str(PurePosixPath(name)):
        return False
    h = "[0-9a-f]{64}"
    if name in ("manifest.json",CATALOG) or re.fullmatch(h+r"\.apm",name):
        return True
    return bool(re.fullmatch(f"{ROOT}/jobs/{LESSON.pattern}/(?:request|observation|result)\\.json",name) or
                re.fullmatch(f"teaching-v1/claims/{h}/(?:index\\.bin|{h}\\.json)",name))


def _check_zip_header(stream):
    stream.seek(0,2)
    size=stream.tell()
    if not END.size <= size <= MAX_ARCHIVE:
        raise ValueError("Invalid bundle size")
    stream.seek(-END.size,2)
    magic, disk, start, count_here, count, central_len, central_off, comment = END.unpack(stream.read(END.size))
    if (magic!=b"PK\x05\x06" or disk or start or comment or count!=count_here or not 1<=count<=MAX_ENTRIES
            or central_len>count*(46+240) or central_off+central_len!=size-END.size):
        raise ValueError("Invalid or oversized ZIP table")


def _read_bundle(archive):
    with archive.open("rb") as stream:
        _check_zip_header(stream)
        with ZipFile(stream) as z:
            infos=z.infolist()
            names=[i.filename for i in infos]
            if len(infos)>MAX_ENTRIES or len(set(names))!=len(names) or "manifest.json" not in names:
                raise ValueError("Missing or duplicate portable bundle member")
            for i in infos:
                if (not _allowed(i.filename) or i.orig_filename!=i.filename or i.is_dir() or i.flag_bits&1
                        or i.compress_type!=ZIP_STORED or i.file_size!=i.compress_size or i.file_size>MAX_FILE
                        or stat.S_IFMT(i.external_attr>>16) not in (0,stat.S_IFREG)):
                    raise ValueError("Unsupported or unsafe portable bundle member")
            if sum(i.file_size for i in infos)>MAX_ARCHIVE:
                raise ValueError("Portable bundle exceeds expanded byte limit")
            manifest=_json(z.read("manifest.json"))
            if (not isinstance(manifest,dict) or set(manifest)!={"schema","capabilities","files"} or
                    manifest["schema"]!=FORMAT or not isinstance(manifest["files"],dict) or
                    set(manifest["files"])!=set(names)-{"manifest.json"}):
                raise ValueError("Invalid portable manifest")
            data={name:z.read(name) for name in manifest["files"]}
            if _file_map(data)!=manifest["files"] or CATALOG not in data:
                raise ValueError("Portable bundle checksum or coverage mismatch")
        stream.seek(0)
        checksum=sha256()
        for chunk in iter(lambda:stream.read(1024*1024),b""):
            checksum.update(chunk)
    return checksum.hexdigest(),manifest,data


def _write(path,blob):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with path.open("xb") as f:
        os.chmod(path,0o600)
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())


def _verify_snapshot(root,manifest,data):
    cat,versions,expected = _snapshot(RamAdmissions(root,budget_bytes=0))
    if versions!=manifest["capabilities"] or expected!=data:
        raise ValueError("Bundle includes unclaimed data or mismatched evidence/verifier versions")
    return cat


def import_store(archive_path,destination_dir):
    archive = Path(archive_path).expanduser().resolve(strict=True)
    destination = Path(destination_dir).expanduser().absolute()
    if destination.resolve()!=destination or destination==destination.parent:
        raise ValueError("Import destination must be a fresh canonical directory")
    try:
        checksum,manifest,data = _read_bundle(archive)
    except (BadZipFile, EOFError, UnicodeError, KeyError, RecursionError) as exc:
        raise ValueError("Damaged portable bundle") from exc
    catalog = _catalog(data[CATALOG])
    local = registry()
    versions = {name:local[name].version for name in set(catalog["lessons"].values()) if name in local}
    if set(versions)!=set(catalog["lessons"].values()) or versions!=manifest["capabilities"]:
        raise ValueError("An installed verifier is missing or has a different version")
    destination.parent.mkdir(parents=True,exist_ok=True)
    marker = _bytes(dict(schema=FORMAT,sha256=checksum))
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        if (not (destination/MARKER).is_file() or _read(destination,MARKER)!=marker or
                any(_read(destination,k)!=payload for k,payload in data.items())):
            raise ValueError("A fresh destination is required")
        _verify_snapshot(destination,manifest,data)
        return _receipt("already_installed",archive,destination,checksum,catalog,manifest["files"])
    with TemporaryDirectory(prefix=".anpm-import-",dir=destination.parent) as work:
        stage=Path(work)/"store"
        for name,blob in data.items():
            _write(stage/name,blob)
        _verify_snapshot(stage,manifest,data)
        _write(stage/MARKER,marker)
        for folder,_,_ in os.walk(stage,topdown=False):
            fsync_dir(Path(folder))
        os.rename(stage,destination)
        fsync_dir(destination.parent)
    return _receipt("imported",archive,destination,checksum,catalog,manifest["files"])
