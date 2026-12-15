"""Read a promoted source-trained binder for the active RAM graph store."""
from functools import lru_cache
from pathlib import Path

from moc_percentage import contract
from moc_public_binding import Router
from moc_teacher_graph import POLICY, SCHEMA


def active_path(store):
    return Path(store.path) / "public-binding" / "active.bin"


@lru_cache(maxsize=8)
def _reader(path, device, inode, timestamp, size):
    return Router.load(path)


def admitted_binding(store, prompt):
    path = active_path(store)
    try:
        st = path.stat()
        router = _reader(path, st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        return None
    bindings = router.bind(prompt)
    if not bindings:
        return None
    key = {**contract(bindings), "policy": POLICY, "graph_schema": SCHEMA}
    if store.lookup_execution(key) is None:
        return None
    return bindings
