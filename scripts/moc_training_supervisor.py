"""Run an acquisition command under the physical-RAM reserve, including during blocking calls."""
from datetime import datetime, timezone
import json
import os
import signal
import subprocess
import sys

from inkling import save_report
from moc_ram_guard import FLOOR_PERCENT, LowMemoryError, require_headroom


def stop_child(proc):
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(2)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        except ProcessLookupError:
            proc.wait()


def supervise(cmd, report=None, interval=0.5, sample=require_headroom):
    def record():
        return datetime.now(timezone.utc).isoformat()

    proc = None
    data = {"schema":"anpm.memory-stop.v1","started":record(),"floor_percent":FLOOR_PERCENT,
            "interval_seconds":interval,"sample_count":0,"minimum_percent":{}}
    try:
        while True:
            snapshot = sample()
            for scope, counter in snapshot.items():
                data["minimum_percent"][scope] = min(data["minimum_percent"].get(scope,100),
                                                     counter["available_percent"])
            data["sample_count"] += 1
            if proc is None:
                proc = subprocess.Popen(cmd, start_new_session=True,
                                        env={**os.environ,"ANPM_RAM_SUPERVISOR_PID": str(os.getpid())})
            try:
                status = proc.wait(timeout=interval)
                data["status"] = "complete" if status == 0 else "child_failed"
                break
            except subprocess.TimeoutExpired:
                continue
    except LowMemoryError as exc:
        stop_child(proc)
        status = 75
        data.update(status="stopped_for_ram",reason=str(exc),stop_sample=exc.snapshot)
        print(str(exc), file=sys.stderr, flush=True)
    finally:
        stop_child(proc)
    data.update(finished=record(),exit_code=status)
    if report:
        save_report(report,data)
    return status


def training_cli(main, script):
    """Give dedicated CLI acquisition a cancellable process even during a blocking model request."""
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid()):
        return main()
    return supervise([sys.executable, str(script), *sys.argv[1:]])
