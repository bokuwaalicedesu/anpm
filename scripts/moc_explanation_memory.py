"""Compact causal explanations. Text is inflated on demand; full teacher answers stay on SSD."""

from collections import OrderedDict
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import struct
import sys
import tempfile
import threading
import zlib

from moc_learning_events import before_commit, committed
from moc_ram import encode, ensure_dir, fsync_dir

# Only relation and paragraph roles have fixed IDs. The teacher supplies all topics,
# concept text, local node IDs, routing terms and memberships.
RELATIONS = {1: "conditions", 2: "explains", 3: "references", 4: "qualifies"}
ROLES = ("explanation", "summary", "qualifier")
MAGIC = b"AXG1"
HEADER = struct.Struct("<4sBBH")  # magic, codec, node count, edge count
CATALOG = struct.Struct("<4sI")
TOPIC = struct.Struct("<32sII")
U16 = struct.Struct("<H")
CRC = struct.Struct("<I")
STATE = struct.Struct("<4sII")  # magic, graph length, committed receipt count
DIRECTORY = "explanations-v1"
MAX_CLAUSE = 4096
MAX_ANSWER = 512 * 1024
MAX_RECEIPT = 512 * 1024
_CACHE = OrderedDict()
_LOCK = threading.RLock()


def _directory(store):
    base = getattr(store, "path", store)
    return Path(base).expanduser().resolve() / DIRECTORY


def _inflate(raw, limit):
    inflater = zlib.decompressobj()
    data = inflater.decompress(raw, limit + 1)
    if len(data) > limit or not inflater.eof or inflater.unused_data:
        raise ValueError("Invalid or oversized compressed explanation")
    return data


def _check_graph(clauses, edges):
    if not clauses or any(
        type(n) != int
        or not 1 <= n <= 255
        or not isinstance(text, str)
        or not text.strip()
        or "\0" in text
        or len(text.encode()) > MAX_CLAUSE
        for n, text in clauses.items()
    ):
        raise ValueError("Invalid explanation concepts or clause bank")
    deps = {n: [] for n in clauses}
    for edge in edges:
        if len(edge) != 3 or any(type(x) is not int for x in edge):
            raise ValueError("Invalid typed explanation edge")
        src, dst, relation = edge
        if (
            src == dst
            or src not in clauses
            or dst not in clauses
            or relation not in RELATIONS
        ):
            raise ValueError("Invalid explanation edge endpoint or relation")
        if relation in (1, 2):
            deps[dst].append(src)
    path, done = set(), set()

    def visit(n):
        if n in done:
            return
        if n in path:
            raise ValueError("Explanation prerequisites form a cycle")
        path.add(n)
        for parent in deps[n]:
            visit(parent)
        path.remove(n)
        done.add(n)

    for n in deps:
        visit(n)


def _pack(clauses, edges):
    _check_graph(clauses, edges)
    bank, nodes = {}, bytearray()
    for n, text in sorted(clauses.items()):
        data = text.encode("utf-8")
        slot = bank.setdefault(data, len(bank))
        nodes.extend((n, slot))
    plain = b"\0".join(bank)
    compressed = zlib.compress(plain, level=9)
    codec = int(len(compressed) < len(plain))
    links = sorted(set(edges))
    if len(links) > 65535:
        raise ValueError("Too many edges for the version-one vocabulary")
    body = (
        HEADER.pack(MAGIC, codec, len(clauses), len(links))
        + nodes
        + b"".join(map(bytes, links))
        + (compressed if codec else plain)
    )
    return body + CRC.pack(zlib.crc32(body))


def _unpack(image):
    if len(image) < HEADER.size + CRC.size or CRC.unpack_from(
        image, len(image) - CRC.size
    )[0] != zlib.crc32(image[: -CRC.size]):
        raise ValueError("Explanation graph checksum mismatch")
    magic, codec, n, e = HEADER.unpack_from(image)
    start = HEADER.size
    wires, bank_offset = start + 2 * n, start + 2 * n + 3 * e
    if magic != MAGIC or codec not in (0, 1) or bank_offset >= len(image) - CRC.size:
        raise ValueError("Invalid packed explanation")
    bank_bytes = image[bank_offset : -CRC.size]
    plain = _inflate(bank_bytes, 255 * (MAX_CLAUSE + 1)) if codec else bank_bytes
    bank = plain.split(b"\0")
    clauses = {}
    for node, ref in struct.iter_unpack("BB", image[start:wires]):
        if node in clauses or ref >= len(bank):
            raise ValueError("Invalid explanation clause reference")
        clauses[node] = bank[ref].decode("utf-8")
    edges = list(struct.iter_unpack("BBB", image[wires:bank_offset]))
    _check_graph(clauses, edges)
    return clauses, edges


def _string(value):
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("Invalid routing text")
    value = value.encode()
    if len(value) > 65535:
        raise ValueError("Routing field exceeds compact length")
    return U16.pack(len(value)) + value


def _pack_routing(clauses, routing):
    groups = routing["groups"]
    if (
        not isinstance(routing.get("prompt"), str)
        or not routing["prompt"].strip()
        or not 1 <= len(groups) <= 255
    ):
        raise ValueError("Topic routing needs a prompt and paragraph groups")
    body = bytearray(_string(routing["prompt"]))
    body.append(len(groups))
    covered = set()
    for g in groups:
        nodes = list(g["nodes"])
        if (
            g["role"] not in ROLES
            or type(g["paragraph"]) != int
            or not 1 <= g["paragraph"] <= 65535
            or not nodes
            or len(set(nodes)) != len(nodes)
            or not set(nodes) <= clauses.keys()
        ):
            raise ValueError("Invalid discovered paragraph membership")
        body.extend(
            struct.pack("<BHB", ROLES.index(g["role"]), g["paragraph"], len(nodes))
        )
        body.extend(nodes)
        covered.update(nodes)
    if covered != clauses.keys():
        raise ValueError("All learned concepts need a routing group")
    body.append(len(clauses))
    terms, labels = routing.get("terms", {}), routing.get("labels", {})
    for n, text in sorted(clauses.items()):
        words = terms.get(n, terms.get(str(n)))
        if words is None:
            words = sorted(set(re.findall(r"[^\W_]+", text.casefold())))
        value = words if isinstance(words, str) else " ".join(words)
        if not value.strip():
            raise ValueError("A concept needs routing terms")
        label = labels.get(n, labels.get(str(n), " ".join(value.split()[:5])))
        body.append(n)
        body.extend(_string(value))
        body.extend(_string(label))
    if len(body) > MAX_RECEIPT:
        raise ValueError("Oversized learned routing descriptor")
    compact = zlib.compress(body, 9)
    return b"\x01" + compact if len(compact) < len(body) else b"\x00" + body


def _routing(blob):
    if not blob or blob[0] not in (0, 1):
        raise ValueError("Invalid routing bank codec")
    raw = _inflate(blob[1:], MAX_RECEIPT) if blob[0] else blob[1:]
    pos = 0

    def take(size):
        nonlocal pos
        result = raw[pos : pos + size]
        if len(result) != size:
            raise ValueError("Truncated routing descriptor")
        pos += size
        return result

    def string():
        return take(U16.unpack(take(2))[0]).decode()

    prompt = string()
    groups = []
    for _ in range(take(1)[0]):
        role, number, count = struct.unpack("<BHB", take(4))
        if role >= len(ROLES):
            raise ValueError("Unknown paragraph role")
        groups.append(dict(role=ROLES[role], paragraph=number, nodes=list(take(count))))
    terms, labels = {}, {}
    for _ in range(take(1)[0]):
        n = take(1)[0]
        terms[n] = string().split()
        labels[n] = string()
    if pos != len(raw):
        raise ValueError("Unused routing descriptor bytes")
    return dict(prompt=prompt, groups=groups, terms=terms, labels=labels)


def _bundle(topics):
    # Full topic digest identifies the learned namespace. Locally numbered node IDs
    # can be reused by an unrelated topic without a collision.
    out = bytearray(CATALOG.pack(b"AXC1", len(topics)))
    for key, (route, graph) in sorted(topics.items()):
        out.extend(TOPIC.pack(key, len(route), len(graph)))
        out.extend(route)
        out.extend(graph)
    return bytes(out)


def _topics(bank):
    if not bank:
        return
    magic, count = CATALOG.unpack_from(bank)
    if magic != b"AXC1":
        raise ValueError("Invalid topic directory magic")
    cur = CATALOG.size
    last = b""
    # Views avoid copying or inflating any unrelated explanatory text.
    buf = memoryview(bank)
    for _ in range(count):
        key, r, g = TOPIC.unpack_from(buf, cur)
        cur += TOPIC.size
        if key <= last or min(r, g) < 1 or cur + r + g > len(buf):
            raise ValueError("Invalid topic directory lengths")
        yield key, buf[cur : cur + r], buf[cur + r : cur + r + g]
        cur += r + g
        last = key
    if cur != len(buf):
        raise ValueError("Unused topic directory data")


def _topic_id(text):
    if (
        not isinstance(text, str)
        or len(text) != 64
        or not re.fullmatch("[0-9a-f]{64}", text)
    ):
        raise ValueError("Supply the learned topic SHA-256 ID")
    return bytes.fromhex(text)


def catalog(store):
    """Decode routing features only; no original or compressed explanation is expanded here."""
    try:
        records = []
        for key, route, graph in _topics(_hot(_directory(store))):
            routing = _routing(bytes(route))
            _, _, n, e = HEADER.unpack_from(graph)
            start = HEADER.size + 2 * n
            edges = list(struct.iter_unpack("BBB", graph[start : start + 3 * e]))
            records.append(
                dict(
                    topic=key.hex(),
                    routing=routing,
                    labels=routing["labels"],
                    terms=routing["terms"],
                    clauses={
                        i: " ".join(values) for i, values in routing["terms"].items()
                    },
                    edges=edges,
                )
            )
        return records
    except (ValueError, OSError, zlib.error, struct.error, IndexError):
        return []


def _state(image, receipts):
    body = (
        STATE.pack(b"AXS1", len(image), len(receipts))
        + image
        + b"".join(sorted(receipts))
    )
    return body + sha256(body).digest()


def _split(raw):
    if len(raw) < STATE.size + 32 or sha256(raw[:-32]).digest() != raw[-32:]:
        raise ValueError("Explanation checkpoint checksum mismatch")
    magic, size, count = STATE.unpack_from(raw)
    off = STATE.size + size
    if magic != b"AXS1" or off + 32 * count + 32 != len(raw):
        raise ValueError("Invalid explanation checkpoint layout")
    ids = [raw[p : p + 32] for p in range(off, len(raw) - 32, 32)]
    if ids != sorted(set(ids)):
        raise ValueError("Invalid explanation proof directory")
    return raw[STATE.size : off], ids


def _snapshot(directory):
    try:
        return _split((directory / "state.bin").read_bytes())
    except FileNotFoundError:
        return b"", []


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)


def _hot(directory):
    file = directory / "state.bin"
    try:
        token = _signature(file.stat())
    except FileNotFoundError:
        with _LOCK:
            _CACHE.pop(str(file), None)
        return b""
    key = str(file)
    with _LOCK:
        entry = _CACHE.get(key)
        if entry and entry[0] == token:
            _CACHE.move_to_end(key)
            return entry[1]
        # fstat binds the bytes to the opened inode even when a concurrent writer advances state.
        with file.open("rb") as stream:
            token = _signature(os.fstat(stream.fileno()))
            image, _ = _split(stream.read())
        _CACHE[key] = (token, image)
        _CACHE.move_to_end(key)
        if len(_CACHE) > 8:
            _CACHE.popitem(last=False)
        return image


@contextmanager
def _writer(directory):
    ensure_dir(directory)
    with (directory / ".lock").open("ab") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def _write(path, data):
    ensure_dir(path.parent)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".writing-", delete=False
    ) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(tmp, path)
            fsync_dir(path.parent)
        finally:
            tmp.unlink(missing_ok=True)


def _immutable(path, data):
    if path.is_file():
        old = path.read_bytes()
        if old != data and _inflate(old, MAX_ANSWER) != _inflate(data, MAX_ANSWER):
            raise ValueError("A different durable explanation object uses the same key")
        fsync_dir(path.parent)
    else:
        _write(path, data)


def _proof(directory, key):
    raw = _inflate(
        (directory / "proofs" / (key.hex() + ".z")).read_bytes(), MAX_RECEIPT
    )
    if sha256(raw).digest() != key:
        raise ValueError("Teacher proof checksum mismatch")
    return json.loads(raw)


def admit(store, clauses, edges, *, evidence):
    """Publish one qualified teacher lesson. The state rename commits all referenced SSD objects."""
    directory = _directory(store)
    edges = sorted(set(tuple(x) for x in edges))
    _check_graph(clauses, edges)
    if (
        not isinstance(evidence, dict)
        or not isinstance(evidence.get("teacher_answer"), str)
        or not evidence.get("teacher_request_id")
    ):
        raise ValueError("An identified teacher answer is required")
    topic = _topic_id(evidence.get("topic"))
    route = _pack_routing(clauses, evidence["routing"])
    graph = _pack(clauses, edges)
    original = evidence["teacher_answer"].encode("utf-8")
    if not original or len(original) > MAX_ANSWER:
        raise ValueError("Empty or oversized teacher explanation")
    answer_key = sha256(original).hexdigest()
    if evidence.get("teacher_answer_sha256", answer_key) != answer_key:
        raise ValueError("Teacher answer hash differs from supplied receipt")
    proof = {
        k: v for k, v in evidence.items() if k not in ("teacher_answer", "routing")
    }
    proof.update(
        teacher_answer_sha256=answer_key,
        concept_ids=sorted(clauses),
        typed_edges=edges,
        proposed_graph_sha256=sha256(graph).hexdigest(),
        routing_sha256=sha256(route).hexdigest(),
    )
    proof_raw = encode(proof)
    if len(proof_raw) > MAX_RECEIPT:
        raise ValueError("Oversized explanation receipt")
    proof_key = sha256(proof_raw).digest()
    changed = False
    with _writer(directory):
        bank, previous = _snapshot(directory)
        topics = {key: (bytes(r), bytes(g)) for key, r, g in _topics(bank)}
        prior = topics.get(topic)
        # Local IDs name a teacher decomposition. They have no semantic identity across
        # independently worded lessons. Never union different decompositions by local ID.
        novel = prior is None
        if novel:
            topics[topic] = (route, graph)
        additions = sorted(clauses) if novel else []
        added_edges = edges if novel else []
        prior_sources = {
            _proof(directory, k)["teacher_answer_sha256"] for k in previous
        }
        if novel or answer_key not in prior_sources:
            before_commit(directory.parent)
            _immutable(
                directory / "answers" / (answer_key + ".z"), zlib.compress(original, 9)
            )
            _immutable(
                directory / "proofs" / (proof_key.hex() + ".z"),
                zlib.compress(proof_raw, 9),
            )
            _write(
                directory / "state.bin",
                _state(_bundle(topics), set(previous) | {proof_key}),
            )
            changed = True
        else:
            fsync_dir(directory)
    if changed:
        committed(
            directory.parent, "Explanation pathway admitted", directory / "state.bin"
        )
    return dict(
        changed=changed,
        graph_changed=novel,
        new_nodes=additions,
        new_edges=[list(e) for e in added_edges],
        retained_prior_decomposition=(prior is not None and prior != (route, graph)),
        topic=topic.hex(),
        answer_sha256=answer_key,
        sizes=measure(store),
    )


def explain(store, roots, *, topic, groups=None):
    """Run one learned topic's cited prerequisites and emit only the requested groups."""
    roots = list(roots)
    if not roots or any(type(r) != int or not 1 <= r <= 255 for r in roots):
        return None
    try:
        target = _topic_id(topic)
        bank = _hot(_directory(store))
        for key, route, graph in _topics(bank):
            if key == target:
                clauses, edges = _unpack(bytes(graph))
                names = _routing(bytes(route))["labels"]
                break
        else:
            return None
    except (ValueError, OSError, zlib.error, struct.error, IndexError):
        return None
    ordered_groups = (
        [list(g) for g in groups] if groups is not None else [[n] for n in roots]
    )
    if (
        not all(ordered_groups)
        or not all(
            type(n) == int and n in clauses for group in ordered_groups for n in group
        )
        or set(roots) != {n for g in ordered_groups for n in g}
    ):
        return None
    visited = set()
    used = set()
    output = []

    def visit(n, ordered):
        if n in visited:
            return
        for src, dst, role in edges:
            if dst == n and role in (1, 2):
                visit(src, ordered)
                used.add((src, dst, role))
        visited.add(n)
        ordered.append(n)

    for goals in ordered_groups:
        ordered = []
        for goal in goals:
            visit(goal, ordered)
        parts = []
        for n in ordered:
            text = clauses[n]
            if parts:
                parts.append("\n" if re.match(r"^(?:[-*+]|\d+[.)])\s", text) else " ")
            parts.append(text)
        output.append(
            dict(root=goals[-1], roots=goals, node_ids=ordered, text="".join(parts))
        )
    for src, dst, role in edges:
        if (role == 3 and dst in visited) or (role == 4 and src in visited):
            used.add((src, dst, role))
    steps = [
        dict(node_id=n, label=names[n], text=clauses[n])
        for group in output
        for n in group["node_ids"]
    ]
    return dict(
        topic=topic,
        answer="\n\n".join(g["text"] for g in output if g["text"]),
        roots=roots,
        node_ids=[step["node_id"] for step in steps],
        steps=steps,
        groups=output,
        edges=[list(e) for e in sorted(used)],
        packed_bytes=len(graph),
        resident_packed_bytes=len(bank),
    )


def read_teacher_answer(store, answer_sha256):
    """Decode the exact original UTF-8 after verifying a committed reference to that answer."""
    if (
        not isinstance(answer_sha256, str)
        or len(answer_sha256) != 64
        or any(c not in "0123456789abcdef" for c in answer_sha256)
    ):
        raise ValueError("Invalid teacher answer digest")
    directory = _directory(store)
    _, proofs = _snapshot(directory)
    if not any(
        _proof(directory, k)["teacher_answer_sha256"] == answer_sha256 for k in proofs
    ):
        raise KeyError("No committed teacher answer for that digest")
    raw = _inflate(
        (directory / "answers" / (answer_sha256 + ".z")).read_bytes(), MAX_ANSWER
    )
    if sha256(raw).hexdigest() != answer_sha256:
        raise ValueError("Original explanation checksum mismatch")
    return raw.decode("utf-8")


def measure(store):
    """Actual byte counts. Inspect cold objects here, outside the normal inference path."""
    directory = _directory(store)
    # One immutable snapshot for all counts, even if another writer commits during measurement.
    bank, proofs = _snapshot(directory)
    topic_count = node_count = edge_count = graph_bytes = routes_bytes = raw_clauses = 0
    for _, route, image in _topics(bank):
        clauses, edges = _unpack(bytes(image))
        topic_count += 1
        graph_bytes += len(image)
        routes_bytes += len(route)
        node_count += len(clauses)
        edge_count += len(edges)
        raw_clauses += sum(len(v.encode()) for v in set(clauses.values()))
    sources = {_proof(directory, k)["teacher_answer_sha256"] for k in proofs}
    answers = [(directory / "answers" / (s + ".z")).read_bytes() for s in sources]
    evidence = [(directory / "proofs" / (k.hex() + ".z")).read_bytes() for k in proofs]
    compact_sum = sum(map(len, answers))
    original_sum = sum(len(_inflate(a, MAX_ANSWER)) for a in answers)
    metadata_sum = sum(map(len, evidence))
    index_bytes = (STATE.size + 32 + 32 * len(proofs)) if bank else 0
    node_bytes = 2 * node_count
    edge_bytes = 3 * edge_count
    overhead = (HEADER.size + CRC.size) * topic_count
    labels = sum(len(v.encode()) for v in (*RELATIONS.values(), *ROLES))
    shared_py = (
        sys.getsizeof(RELATIONS)
        + sys.getsizeof(ROLES)
        + sum(sys.getsizeof(v) for v in (*RELATIONS.values(), *ROLES))
    )
    actual_files = (
        [p.stat() for p in directory.rglob("*") if p.is_file()]
        if directory.exists()
        else []
    )
    file_bytes = sum(s.st_size for s in actual_files)
    allocated_bytes = sum(s.st_blocks * 512 for s in actual_files)
    _hot(directory)
    cache_key = str(directory / "state.bin")
    with _LOCK:
        entry = _CACHE.get(cache_key)
        cache_bytes = (
            (
                sys.getsizeof(cache_key)
                + sys.getsizeof(entry)
                + sys.getsizeof(entry[0])
                + sum(sys.getsizeof(x) for x in entry[0])
                + sys.getsizeof(entry[1])
            )
            if entry
            else 0
        )
        directory_py = sys.getsizeof(_CACHE)
    return dict(
        topic_count=topic_count,
        node_count=node_count,
        edge_count=edge_count,
        source_count=len(sources),
        receipt_count=len(proofs),
        packed_graph_bytes=graph_bytes,
        routing_descriptor_bytes=routes_bytes,
        resident_packed_bytes=len(bank),
        topic_directory_bytes=len(bank) - graph_bytes - routes_bytes,
        node_table_bytes=node_bytes,
        edge_table_bytes=edge_bytes,
        graph_header_checksum_bytes=overhead,
        clause_bank_stored_bytes=graph_bytes - overhead - node_bytes - edge_bytes,
        raw_deduplicated_clause_utf8_bytes=raw_clauses,
        original_utf8_bytes=original_sum,
        original_archive_bytes=compact_sum,
        compressed_proof_bytes=metadata_sum,
        index_and_receipt_reference_bytes=index_bytes,
        committed_ssd_file_bytes=len(bank) + compact_sum + metadata_sum + index_bytes,
        actual_ssd_file_bytes=file_bytes,
        allocated_ssd_file_bytes=allocated_bytes,
        per_store_python_cache_bytes=cache_bytes,
        process_cache_container_bytes=directory_py,
        shared_schema_label_utf8_bytes=labels,
        shared_schema_python_table_bytes=shared_py,
    )
