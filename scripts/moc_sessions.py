"""Thin Python FFI bridge for durable session recovery via libanpm_store.so."""
from datetime import datetime, timezone
import re

from moc_native_store import lib, raise_native

RUN_NAME = re.compile(r"\d{8}T\d{6}Z-[a-z0-9_]+")


def run_directories(parent):
    if not parent.is_dir():
        return
    for path in sorted(parent.iterdir()):
        if not RUN_NAME.fullmatch(path.name) or not path.is_dir() or path.is_symlink():
            continue
        try:
            instant = datetime.strptime(path.name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        yield path, instant


def recover_previous_sessions(store):
    if lib().anpm_store_recover_sessions(store._handle) < 0:
        raise_native()
