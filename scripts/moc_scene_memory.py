"""Read-only adapter from an admitted scene marker to its ASG1 operation graph."""
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import zlib

from moc_memory import Record
from moc_scene_bridge import scene_modules


def _read_blob(directory, key, limit):
    """Read a single bounded regular file, without populating the serving cache."""
    folder = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(key + ".bin", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    finally:
        os.close(folder)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise ValueError("Invalid scene operand file type or size")
        data = stream.read(limit + 1)
    if len(data) != info.st_size or sha256(data).hexdigest() != key:
        raise ValueError("Scene operand file failed its SHA-256 check")
    return data


def _description(binding, key):
    # Both the display name and the color spellings come from this teacher lesson.
    words = []
    for token in binding["template"]:
        if token == "<render>" or (not words and token in ("a", "an", "the")):
            continue
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z]+(?:-[A-Za-z]+)*", token):
            break
        if len(words) == 12 or (words and token in ("looking", "standing", "resting", "facing")):
            break
        words.append(token)
    if "with" in words:
        modifier = words.index("with")
        if len(words[modifier+1:]) <= 3:
            words = words[:modifier]
    while words and words[-1] in {"a", "an", "the", "with", "on", "to", "of"}:
        words.pop()
    lead = " ".join(words).capitalize() or "Compiled scene"
    ports = binding["ports"]
    if ports:
        roles = [" ".join([*p["wording"], p["noun"]]) for p in (ports[:1] if len(ports)==1 else [ports[0],ports[-1]])]
        lead += " · " + ", ".join(roles)
    return lead[:120].rstrip() + " · " + key[:8]


def _project_scene(key, blob, context, scene_module):
    from scene_program import METHODS, MUTATIONS, _Reader, inspect_scene
    saved_context, binding, program = scene_module.decode(blob)
    if saved_context != context:
        raise ValueError("Scene operand contract differs from the admission")
    graph = inspect_scene(program)
    nodes = graph["nodes"]
    owners = {}
    for item in graph["ports"]:
        mesh = nodes[item["mesh_id"]]
        for ref in mesh["inputs"]:
            owners.setdefault(ref["ref"], []).append(mesh["label"] or f"mesh {mesh['id']}")
    # Capture exact offsets from the verified byte stream, using the codec's value
    # reader to skip arguments. No compiler or graphics engine runs in the viewer.
    stream = _Reader(program[4:-4])
    stream.scalar("<H")
    # These fields are viewer labels. All operands, references and opcodes come from the decoder.
    for node in nodes:
        start = stream.offset
        opcode, argc, name_length = stream.take(3)
        stream.take(name_length)
        for _ in range(argc):
            stream.value()
        offset, length = 4+start, stream.offset-start
        node.update(opcode=opcode, packed_offset=offset, encoded_bytes=length,
                    hex=program[offset:offset+length].hex(" "))
        op = node["primitive"]
        if op == "output":
            family, title = "return", "Return scene and camera"
        elif op in MUTATIONS:
            family = "call" if op in METHODS else "set"
            receiver = nodes[node["inputs"][0]["ref"]]
            title = (receiver["label"] or f"{receiver['primitive']} #{receiver['id']}") + " · " + op
        else:
            family = "construct"
            labels = owners.get(node["id"], [])
            name = node["label"] or ", ".join(labels[:2])
            title = f"{name} · {op}" if name else op
        node.update(family=family, title=title)
    # Preserve every actual editable-material ownership row. Source role/wording is
    # optional enrichment and must agree with the compiled mesh/material IDs and RGB.
    if not isinstance(binding, dict) or not isinstance(binding.get("ports"), list) or not isinstance(binding.get("template"),list):
        raise ValueError("Malformed scene binding directory")
    editable = {(p["mesh_id"],p["material_id"]):p for p in graph["ports"]}
    seen = set()
    for p in binding["ports"]:
        pair = (p["mesh_id"],p["material_id"])
        actual = editable.get(pair)
        if (actual is None or pair in seen or actual["color"] != p["teacher_rgb"]
                or p["geometry"] != actual["geometry"] or not isinstance(p["noun"],str)
                or not isinstance(p["wording"],list) or not all(isinstance(word,str) for word in p["wording"])):
            raise ValueError("A binding does not match its compiled material and mesh")
        actual.update(noun=p["noun"],wording=p["wording"],grounding=p.get("grounding"),bound=True)
        seen.add(pair)
    returned = nodes[-1]
    scene_id, camera_id = (v["ref"] for v in returned["inputs"])
    graph.update(id=key, packed_bytes=len(blob), title=_description(binding,key),
                 fixed_composition=binding.get("schema") == scene_module.scene_binding.FIXED,
                 output=returned["id"], scene_id=scene_id, camera_id=camera_id)
    return graph


def from_store_row(store, row):
    """Keep normal records unchanged; resolve only an explicit scene marker in this store via C++20 libanpm_grounded.so."""
    context = row["contract"]
    if context.get("domain") != "scene_generation":
        return Record(**row)
    import ctypes as _C
    from moc_native_grounded import lib as _grd_lib, take_json, to_json_bytes
    spec = {"contract": context, "program": row.get("program")}
    out = _C.c_void_p()
    rc = _grd_lib().anpm_scene_memory_lookup(str(Path(store.path)).encode("utf-8"), to_json_bytes(spec), _C.byref(out))
    if rc == 1 and out.value:
        scene = take_json(out)
        return Record(contract=context, program=[n["primitive"] for n in scene["nodes"]],
                      provenance=row["provenance"], scene=scene)
    if out.value:
        err_scene = take_json(out)
        return Record(contract=context, program=["execute_scene_ir"], provenance=row["provenance"], scene=err_scene)
    marker = row.get("program")
    key = marker[1] if isinstance(marker, list) and len(marker) == 2 and isinstance(marker[1], str) else ""
    valid_key = key if re.fullmatch(r"[0-9a-f]{64}", key) else ""
    return Record(contract=context, program=["execute_scene_ir"], provenance=row["provenance"],
                  scene={"id": valid_key, "error": "Unavailable scene",
                         "title": "Unavailable scene" + (" · " + valid_key[:8] if valid_key else "")})
