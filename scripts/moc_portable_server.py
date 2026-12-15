"""Loopback-only HTTP access to ANPM's local lesson verifier (backed by C++20 libanpm_portable.so)."""
import argparse
import ctypes as C
import json
import os
from pathlib import Path
import threading

from moc_native_portable import lib, portable_library_path, raise_portable

MAX_BYTES = 192 * 1024


class NativeLocalServer:
    """Lifecycle wrapper around the native C++20 multi-threaded HTTP/1.0 loopback server."""

    def __init__(self, store_path, host="127.0.0.1", port=18871):
        self.store = Path(store_path).expanduser().resolve()
        self._stop_event = threading.Event()
        self._closed = False
        self._handle = C.c_void_p()

        self._host_lib = C.CDLL(str(portable_library_path().with_name("libanpm_portable_host.so")))
        start = self._host_lib.anpm_portable_host_start
        start.argtypes = (C.c_char_p, C.c_char_p, C.c_uint16,
                          C.POINTER(C.c_void_p), C.POINTER(C.c_uint16))
        start.restype = C.c_int
        bound_port = C.c_uint16()
        rc = start(os.fsencode(self.store), host.encode() if host else None, int(port),
                   C.byref(self._handle), C.byref(bound_port))
        if rc != 1:
            raise_portable(ValueError)
        self.server_port = int(bound_port.value)

    def serve_forever(self):
        self._stop_event.wait()

    def shutdown(self):
        self._stop_event.set()
        if not self._closed and self._handle.value:
            self._closed = True
            lib().anpm_portable_server_stop(self._handle)
            self._handle = C.c_void_p()

    def server_close(self):
        self.shutdown()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.shutdown()
        return False


def create_server(store, *, host="127.0.0.1", port=18871):
    return NativeLocalServer(store, host=host, port=port)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--store", type=Path, required=True)
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=18871)
    args = cli.parse_args()
    try:
        with create_server(args.store, host=args.host, port=args.port) as server:
            print(json.dumps({"status": "listening", "host": args.host, "port": server.server_port}), flush=True)
            server.serve_forever()
    except (ValueError, OSError) as exc:
        cli.exit(1, f"Could not start local teaching service: {exc}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
