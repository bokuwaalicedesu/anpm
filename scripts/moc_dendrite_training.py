"""Post-qualification discovery for the durable curriculum worker and historical backfill."""
import fcntl
from time import monotonic, perf_counter_ns

from moc_dendrite_numeric import discover_numeric
from moc_ram import ensure_dir
from moc_ram_guard import require_headroom


def discover(store,lesson=None,changed_contract=None,check=require_headroom):
    """Scan verified roots on the learning side. Concurrent admissions converge on immutable edges."""
    start=perf_counter_ns()
    folder=store.path/"context-links"
    ensure_dir(folder)
    with (folder/".discover.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        last=0.
        def headroom():
            nonlocal last
            now=monotonic()
            if not last or now-last>=0.25:
                check()
                last=now
        headroom()
        numerical=discover_numeric(store,headroom)
        headroom()
        from moc_grounded_dendrites import discover as grounded_discover
        grounded=grounded_discover(store,lesson,changed_contract,check=headroom)
        check()
    return dict(schema="anpm.dendrite-discovery.v1",numerical=numerical,grounded=grounded,
                elapsed_ms=(perf_counter_ns()-start)/1e6)
