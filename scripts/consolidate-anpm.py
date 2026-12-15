"""Scan an ANPM store read-only and report candidate layouts. No inference or publication."""

import argparse
import ctypes as C
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import os

from moc_native_sleep import (
    ANPM_SLEEP_ERR_FOREGROUND,
    ANPM_SLEEP_ERR_LOW_MEMORY,
    SLEEP_CHECK_FN,
    lib as _sleep_lib,
    raise_sleep,
    take_json as _sleep_take_json,
)
from moc_ram_guard import LowMemoryError, guarded_training


def revision(path):
    result = {}
    for file in path.glob("*.apm"):
        stat = file.stat()
        result[file.name] = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return result


def scan(source, check):
    source = Path(source)
    if not source.is_dir():
        raise ValueError("Choose an existing checkpoint directory (an empty directory is valid).")
    captured = []

    @SLEEP_CHECK_FN
    def cb(_ctx):
        try:
            check()
            return 0
        except LowMemoryError as exc:
            captured.append(exc)
            return ANPM_SLEEP_ERR_LOW_MEMORY
        except Exception as exc:
            captured.append(exc)
            return ANPM_SLEEP_ERR_FOREGROUND

    out = C.c_void_p()
    rc = _sleep_lib().anpm_sleep_scan(os.fsencode(source), cb, None, C.byref(out))
    if captured:
        raise captured[0]
    if rc != 1:
        raise_sleep(rc, RuntimeError if "changed during the scan" in _sleep_lib().anpm_sleep_last_error().decode("utf-8", "replace") else ValueError)
    return _sleep_take_json(out)


def protected_output(file, source):
    return any(
        file.resolve().is_relative_to(directory.resolve())
        for directory in (
            source,
            Path(os.getenv("ANPM_CHECKPOINT_DIR", str(Path.home() / ".local/state/anpm/pathways"))),
        )
    )


def write_report(file, source, report):
    if file is None:
        print(json.dumps(report, indent=2))
        return
    if protected_output(file, source):
        raise ValueError("Report output must be outside the source directory")
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=file.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(report, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, file)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=Path.home() / ".local/state/anpm/pathways")
    parser.add_argument("--output", type=Path, help="Write outside the store. Default is stdout.")
    args = parser.parse_args()
    if args.output is not None and protected_output(args.output, args.store):
        parser.error("Report output must be outside the source directory")
    with guarded_training() as guard:
        result = scan(args.store, guard.check)
        guard.check()
        write_report(args.output, args.store, result)


if __name__ == "__main__":
    main()
