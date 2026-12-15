"""Small durable references between independently identified pathway contracts."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import os
import struct
import tempfile
import zlib

from moc_learning_events import before_commit, committed
from moc_ram import encode, ensure_dir, fsync_dir


HEADER = struct.Struct("<4s32s32sBBB")
CHECK = struct.Struct("<I")


def contract_id(contract):
    return sha256(encode(contract)).hexdigest()


@dataclass(frozen=True)
class Link:
    parent: str
    target: str
    role: str
    input_type: str
    output_type: str

    def pack(self):
        fields = [s.encode("utf-8") for s in (self.role, self.input_type, self.output_type)]
        if self.parent == self.target or any(not 0 < len(s) < 256 for s in fields):
            raise ValueError("Invalid context reference")
        body = HEADER.pack(b"ACL1", bytes.fromhex(self.parent), bytes.fromhex(self.target),
                           *(len(s) for s in fields)) + b"".join(fields)
        return body + CHECK.pack(zlib.crc32(body))

    @classmethod
    def unpack(cls, data):
        if len(data) < HEADER.size+CHECK.size:
            raise ValueError("Incomplete context reference")
        magic, parent, target, *lengths = HEADER.unpack_from(data)
        end = len(data)-CHECK.size
        if (magic != b"ACL1" or sum(lengths)+HEADER.size != end
                or CHECK.unpack_from(data, end)[0] != zlib.crc32(data[:end])):
            raise ValueError("Invalid context reference")
        at, fields = HEADER.size, []
        for length in lengths:
            fields.append(data[at:at+length].decode("utf-8"))
            at += length
        link = cls(parent.hex(), target.hex(), *fields)
        if link.pack() != data:
            raise ValueError("Noncanonical context reference")
        return link


def reference(parent_contract, role, target_contract, input_type, output_type):
    return Link(contract_id(parent_contract), contract_id(target_contract), role, input_type, output_type)


def _file(store_path, payload):
    return Path(store_path)/"context-links"/(sha256(payload).hexdigest()+".acl")


def remember(store_path, parent_contract, role, target_contract, input_type, output_type):
    """Publish after validation. An interrupted or concurrent writer cannot expose a partial link."""
    link = reference(parent_contract, role, target_contract, input_type, output_type)
    payload = link.pack()
    path = _file(store_path, payload)
    ensure_dir(path.parent)
    if path.is_file():
        if path.read_bytes() != payload:
            raise ValueError("Damaged context reference")
        return link
    before_commit(store_path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        with temp.open("wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, path)
            created = True
        except FileExistsError:
            created = False
            if path.read_bytes() != payload:
                raise ValueError("Conflicting context reference")
        fsync_dir(path.parent)
    finally:
        temp.unlink(missing_ok=True)
    if created:
        committed(store_path, "Dendrite formed", path)
    return link


@lru_cache(maxsize=256)
def _read(path, inode, stamp, size):
    data = path.read_bytes()
    if sha256(data).hexdigest() != path.stem:
        raise ValueError("Context reference digest mismatch")
    return Link.unpack(data)


def _read_current(path):
    stat = path.stat()
    return _read(path, stat.st_ino, stat.st_ctime_ns, stat.st_size)


AUTO_PREFIX = "expr.v1."
ACTIVE_NAME = "active-expressions.bin"


@lru_cache(maxsize=32)
def _active_set(data):
    if (len(data) < 36 or data[:4] != b"AES1" or (len(data)-36) % 32
            or sha256(data[:-32]).digest() != data[-32:]):
        raise ValueError("Invalid active-expression manifest")
    return frozenset(data[i:i+32].hex() for i in range(4,len(data)-32,32))


def active_set(store_path):
    path = Path(store_path)/"context-links"/ACTIVE_NAME
    try:
        # Same-size in-place writes can share a filesystem timestamp. Only the
        # current manifest bytes identify which transfers are still authorized.
        data = path.read_bytes()
    except FileNotFoundError:
        return frozenset()
    return _active_set(data)


def publish_active(store_path, links):
    """Atomically choose one computed topology while preserving superseded certificates."""
    folder = Path(store_path)/"context-links"
    desired = {sha256(link.pack()).hexdigest() for link in links}
    current = active_set(store_path)
    path = folder/ACTIVE_NAME
    if desired != current:
        before_commit(store_path)
        body = b"AES1"+b"".join(bytes.fromhex(k) for k in sorted(desired))
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as stream:
            temp = Path(stream.name)
        try:
            with temp.open("wb") as stream:
                stream.write(body+sha256(body).digest())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp,path)
            fsync_dir(folder)
        finally:
            temp.unlink(missing_ok=True)
    # Include orphaned provisional files from interrupted earlier publications.
    retired = []
    for f in folder.glob("*.acl"):
        if f.stem in desired:
            continue
        try:
            link = _read_current(f)
        except (ValueError,OSError):
            continue
        if link.role.startswith(AUTO_PREFIX):
            dest=folder/"superseded"
            ensure_dir(dest)
            os.replace(f,dest/f.name)
            retired.append(f.stem)
    if retired:
        fsync_dir(folder/"superseded")
        fsync_dir(folder)
    if desired != current:
        committed(store_path, "Active dendrites changed", path)
    return retired


def resolve(store_path, parent_contract, role, target_contract, input_type, output_type):
    """A registered edge authorizes this signature. The caller also checks both endpoints."""
    link = reference(parent_contract, role, target_contract, input_type, output_type)
    try:
        path = _file(store_path, link.pack())
        if role.startswith(AUTO_PREFIX) and path.stem not in active_set(store_path):
            return False
        return _read_current(path) == link
    except (OSError, ValueError):
        return False


def inventory(store_path):
    links, errors = [], []
    try:
        active = active_set(store_path)
    except (OSError,ValueError) as exc:
        errors.append(str(exc))
        active = frozenset()
    for path in sorted((Path(store_path)/"context-links").glob("*.acl")):
        try:
            link = _read_current(path)
            if not link.role.startswith(AUTO_PREFIX) or path.stem in active:
                links.append(link)
        except (OSError, ValueError) as exc:
            errors.append(f"{path.name}: {exc}")
    return links, errors


@lru_cache(maxsize=32)
def _signature_index(store_path, inode, changed):
    links, _ = inventory(store_path)
    result = {}
    for link in links:
        key = (link.parent,link.role,link.input_type,link.output_type)
        result.setdefault(key,[]).append(link.target)
    return result


def matching_targets(store_path, parent_contract, role, input_type, output_type):
    """Index immutable link endpoints once per directory revision. Resolve the selected link before use."""
    directory = Path(store_path)/"context-links"
    try:
        stat = directory.stat()
    except FileNotFoundError:
        return ()
    index = _signature_index(Path(store_path),stat.st_ino,stat.st_ctime_ns)
    return tuple(index.get((contract_id(parent_contract),role,input_type,output_type),()))
