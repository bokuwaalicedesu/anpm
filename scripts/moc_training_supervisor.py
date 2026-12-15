"""Run an acquisition command under the physical-RAM reserve (backed by C++20 libanpm_transport.so)."""
import ctypes as C
import json
import os
import platform
import signal
import subprocess
import sys

from moc_native_transport import HEADROOM_SAMPLE_CB, alloc_c_string, lib, raise_native, take_string
from moc_ram_guard import FLOOR_PERCENT, LowMemoryError, require_headroom

_WSL = "microsoft" in platform.release().lower()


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
    argv_bytes = [os.fsencode(str(part)) for part in cmd]
    argv_arr = (C.c_char_p * len(argv_bytes))(*argv_bytes)
    report_b = os.fsencode(report) if report else None

    if sample is require_headroom:
        cb = HEADROOM_SAMPLE_CB(0)
    else:
        @HEADROOM_SAMPLE_CB
        def cb(_ctx, out_json):
            try:
                snap = sample()
                out_json[0] = alloc_c_string(json.dumps(snap, ensure_ascii=False))
                return 1
            except LowMemoryError as exc:
                payload = {"message": str(exc), "snapshot": exc.snapshot}
                out_json[0] = alloc_c_string(json.dumps(payload, ensure_ascii=False))
                return 0
            except Exception as exc:
                out_json[0] = alloc_c_string(str(exc))
                return -1

    exit_code = C.c_int(0)
    report_out = C.c_void_p()
    rc = lib().anpm_supervise_command_ex(
        argv_arr,
        len(argv_bytes),
        report_b,
        float(interval),
        int(FLOOR_PERCENT),
        1 if _WSL else 0,
        cb,
        None,
        C.byref(exit_code),
        C.byref(report_out),
    )
    if report_out.value:
        take_string(report_out)
    if rc != 1:
        raise_native(OSError)
    return exit_code.value


def training_cli(main, script):
    """Give dedicated CLI acquisition a cancellable process even during a blocking model request."""
    if os.environ.get("ANPM_RAM_SUPERVISOR_PID") == str(os.getppid()):
        return main()
    return supervise([sys.executable, str(script), *sys.argv[1:]])
