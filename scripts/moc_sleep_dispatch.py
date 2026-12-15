"""Run a checked immutable image alongside the growing admission store."""
from pathlib import Path

from moc_ram import RamAdmissions


class DirectStore(RamAdmissions):
    """One native image per view. All growing-store writes belong to the original store.

    RamAdmissions methods operate on the same state dictionary as the canonical
    store, including its lock, pending records and resident-byte count. Generation
    fields live in separate slots. New records outside the image follow the
    canonical read path. The owner pins the underlying generation for this view.
    """
    __slots__ = ("image", "canonical")

    def __init__(self, path, blob, *, canonical=None):
        from moc_sleep_direct import DirectImage
        self.canonical = canonical if canonical is not None else RamAdmissions(path)
        if self.canonical.path != Path(path).expanduser().resolve():
            raise ValueError("Image and canonical store must belong to the same directory")
        self.__dict__ = self.canonical.__dict__
        self.image = DirectImage(blob)

    def lookup_execution(self, context):
        row = self.image.lookup_execution(context)
        return row if row is not None else self.canonical.lookup_execution(context)

    def lookup_execution_id(self, digest):
        row = self.image.lookup_execution_id(self._digest_key(digest))
        return row if row is not None else self.canonical.lookup_execution_id(digest)

    def numeric_ports(self, link, c, g, d, h):
        from moc_dendrite_numeric import numeric_ports
        if self.image.owns_graph(g) and self.image.owns_graph(h):
            return self.image.ports(link, c, g, d, h)
        return numeric_ports(link, c, g, d, h)

    def run_direct(self, parts, by_target):
        if all(self.image.owns_graph(g) for _, _, g in parts):
            rows, reused = self.image.run_direct(parts, by_target, self.path)
            return rows, reused, "C++ direct shared helpers"
        from moc_native_arena import run_resident
        rows, reused = run_resident(self, parts, by_target)
        return rows, reused, "C++ arena"

    def release_covered(self, blob):
        """The immutable image carries the contract directory. Retain just one serving copy."""
        from moc_sleep import ENTRY, HEADER
        count, _ = HEADER.unpack_from(blob)
        keys = (ENTRY.unpack_from(blob, HEADER.size + i * ENTRY.size)[0] for i in range(count))
        return self.canonical.release_checkpointed(keys)

    def close(self):
        self.image.close()
