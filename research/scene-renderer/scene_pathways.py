"""Persistent, content-addressed scene operands linked to admissions in the ordinary ANPM store."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

from moc_ram import ensure_dir, fsync_dir
import scene_binding
from scene_program import emit_scene, inspect_scene, material_meshes

HEADER = struct.Struct(">4sHHI32s")
MAX_DESCRIPTOR = 65536
MAX_IMAGE = 256 * 1024
FOLDER = "scene-pathways-v1"
OP = "execute_scene_ir"


def digest(data):
    return sha256(data).hexdigest()


def contract(prompt_sha, width, height):
    return {"domain": "scene_generation", "operation": OP, "source_context": prompt_sha,
            "canvas": [width, height], "format": "three187-scene-v1"}


def packed(prompt, width, height, binding, program):
    raw = json.dumps(binding, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > MAX_DESCRIPTOR or not 0 < len(program) < MAX_IMAGE:
        raise ValueError("Scene descriptor or program exceeds its size limit")
    metadata = zlib.compress(raw)
    blob = HEADER.pack(b"SCN1", width, height, len(metadata), sha256(prompt.encode()).digest()) + metadata + program
    if len(blob) > MAX_IMAGE:
        raise ValueError("Packed scene exceeds its size limit")
    return blob


def decode(blob):
    if not HEADER.size < len(blob) <= MAX_IMAGE:
        raise ValueError("Invalid scene record size")
    magic, width, height, length, prompt_sha = HEADER.unpack_from(blob)
    if magic != b"SCN1" or not 0 < length < len(blob) - HEADER.size:
        raise ValueError("Invalid scene image")
    unzip = zlib.decompressobj()
    try:
        raw = unzip.decompress(blob[HEADER.size:HEADER.size+length], MAX_DESCRIPTOR + 1)
    except zlib.error as exc:
        raise ValueError("Damaged scene input descriptor") from exc
    if len(raw) > MAX_DESCRIPTOR or not unzip.eof or unzip.unused_data:
        raise ValueError("Invalid scene input descriptor")
    return contract(prompt_sha.hex(), width, height), json.loads(raw), blob[HEADER.size+length:]


def save(store, prompt, width, height, binding, program, evidence):
    """Publish immutable operands first. The normal RAM admission is the final authority."""
    directory = Path(store.path) / FOLDER
    ensure_dir(directory)
    blob = packed(prompt, width, height, binding, program)
    key = digest(blob)
    ctx = contract(digest(prompt.encode()), width, height)
    prior = store.lookup_execution(ctx)
    if prior is not None and prior["program"] != [OP, key]:
        raise ValueError("Another scene graph already occupies this admission")
    path = directory / (key + ".bin")
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
            try:
                os.link(tmp, path)
            except FileExistsError:
                if path.read_bytes() != blob:
                    raise ValueError("Conflicting immutable scene payload")
            fsync_dir(directory)
        finally:
            tmp.unlink(missing_ok=True)
    store.admit(ctx, [OP, key], evidence)
    store.read_auxiliary("scene_payloads", bytes.fromhex(key), lambda: blob)
    return {"graph_id": key, "contract": ctx, "graph_bytes": len(program),
            "packed_bytes": len(blob), "descriptor_and_header_bytes": len(blob)-len(program)}


def _payload(store, key):
    def load():
        with (Path(store.path) / FOLDER / (key + ".bin")).open("rb") as stream:
            blob = stream.read(MAX_IMAGE + 1)
        if len(blob) > MAX_IMAGE or digest(blob) != key:
            raise ValueError("Scene checkpoint digest mismatch")
        return blob
    return store.read_auxiliary("scene_payloads", bytes.fromhex(key), load)


def _directory_keys(store, directory):
    try:
        info = directory.stat()
    except FileNotFoundError:
        return b""
    # Files publish by atomic link; changes to this directory invalidate its list.
    signature = sha256(struct.pack(">4Q", info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns)).digest()
    def load():
        with os.scandir(directory) as files:
            keys = sorted(bytes.fromhex(f.name[:-4]) for f in files if re.fullmatch(r"[0-9a-f]{64}\.bin", f.name))
        return b"".join(keys)
    return store.read_auxiliary("scene_directory", signature, load, single_version=True)


def records(store):
    keys = _directory_keys(store, Path(store.path) / FOLDER)
    for start in range(0, len(keys), 32):
        key = keys[start:start+32].hex()
        ctx, binding, program = decode(_payload(store, key))
        marker = store.lookup_execution(ctx)
        if marker and marker["program"] == [OP, key]:
            yield key, ctx, binding, program


def lookup(store, prompt, width, height, *, candidates=None, revision=None):
    source_id = digest(prompt.encode())
    ctx = contract(source_id, width, height)
    selected = []
    if revision:
        from scene_revision import restated_material
        parent = restated_material(store, prompt, width, height, *revision)
        if parent:
            selected.append((False, *parent))
    marker = None if selected else store.lookup_execution(ctx)
    if marker:
        ops = marker["program"]
        if (len(ops) != 2 or ops[0] != OP or not isinstance(ops[1], str)
                or not re.fullmatch(r"[0-9a-f]{64}", ops[1])):
            raise ValueError("Invalid admitted scene marker")
        key = ops[1]
        saved_ctx, binding, program = decode(_payload(store, key))
        if saved_ctx != ctx:
            raise ValueError("Scene checkpoint does not belong to its marker")
        match = scene_binding.bind_with_evidence(prompt, binding)
        if match is not None:
            selected.append((True, key, program, *match))
    if not selected:
        model = None
        learned = []
        from moc_router_cycle import active_model, match_scene_rules
        for key, ctx, binding, program in records(store):
            if ctx["canvas"] == [width, height]:
                if candidates is not None:
                    candidates.append(key)
                match = scene_binding.bind_with_evidence(prompt, binding)
                if match is not None:
                    selected.append((False, key, program, *match))
                else:
                    if model is None:
                        model = active_model(store)
                    if model and model.get("rules"):
                        match = match_scene_rules(prompt, binding, program, model)
                        if match is not None:
                            learned.append((False, key, program, *match))
        if not selected:
            selected = learned
    if len(selected) != 1:
        return None, ("Several admitted scenes match this request." if selected else
                      "No admitted scene binds every requested feature.")
    _, key, program, values, evidence = selected[0]
    structure = inspect_scene(program)
    return {"answer": emit_scene(program, values), "graph_id": key, "graph_bytes": len(program),
            "nodes": structure["nodes"], "edges": structure["edges"], "ports": material_meshes(program),
            "binding_evidence": evidence,
            "overrides": [{"material_id": k, "rgb": v} for k, v in sorted(values.items())]}, None
