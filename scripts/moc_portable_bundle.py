"""Versioned, bounded ZIP transfer of committed ANPM lessons (backed by C++20 libanpm_portable.so)."""
import ctypes as C
import os
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import ZIP_STORED, ZipInfo

from moc_native_portable import lib, raise_portable, take_json, to_json_bytes
from moc_portable_capabilities import sync_native_plugins

ROOT = "portable-teaching-v1"
CATALOG = f"{ROOT}/catalog.json"
MARKER = f"{ROOT}/imported-bundle.json"
FORMAT = "anpm.portable-bundle.v1"
MAX_ENTRIES = 4096
MAX_FILE = 4 * 1024 * 1024
MAX_ARCHIVE = 64 * 1024 * 1024
LESSON = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
HEX = re.compile(r"[0-9a-f]{64}")


def _no_transport_secrets(value):
    if lib().anpm_portable_no_transport_secrets(to_json_bytes(value)) != 1:
        raise_portable(ValueError)


def _entry(out, name, blob):
    info = ZipInfo(name)
    info.compress_type = ZIP_STORED
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    out.writestr(info, blob)


def _allowed(name):
    if not isinstance(name, str) or len(name) > 240 or name != str(PurePosixPath(name)):
        return False
    h = "[0-9a-f]{64}"
    if name in ("manifest.json", CATALOG) or re.fullmatch(h + r"\.apm", name):
        return True
    return bool(
        re.fullmatch(f"{ROOT}/jobs/{LESSON.pattern}/(?:request|observation|result)\\.json", name)
        or re.fullmatch(f"teaching-v1/claims/{h}/(?:index\\.bin|{h}\\.json)", name)
    )


def export_store(store_or_path, archive_path):
    root = Path(getattr(store_or_path, "path", store_or_path)).expanduser().resolve()
    archive = Path(archive_path).expanduser().absolute()
    with sync_native_plugins():
        out = C.c_void_p()
        if lib().anpm_portable_export_store(os.fsencode(root), os.fsencode(archive), C.byref(out)) != 1:
            raise_portable(ValueError)
        return take_json(out)


def import_store(archive_path, destination_dir):
    archive = Path(archive_path).expanduser().resolve(strict=True)
    destination = Path(destination_dir).expanduser().absolute()
    with sync_native_plugins():
        out = C.c_void_p()
        if lib().anpm_portable_import_store(os.fsencode(archive), os.fsencode(destination), C.byref(out)) != 1:
            raise_portable(ValueError)
        return take_json(out)
