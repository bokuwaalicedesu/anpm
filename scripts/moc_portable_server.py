"""Loopback-only HTTP access to ANPM's local lesson verifier (backed by C++20 libanpm_portable.so)."""
import argparse
import ctypes as C
import json
import os
from pathlib import Path
import re
import threading

from moc_native_portable import (
    CONCEPTS_CB,
    DISCOVER_CB,
    LESSON_FALLBACK_CB,
    ServerHooks,
    alloc_c_string,
    lib,
    raise_portable,
)
from moc_portable_bundle import _no_transport_secrets

MAX_BYTES = 192 * 1024
LESSON = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")
CAPABILITY = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def _required_keys(body, needed, optional=()):
    if not isinstance(body, dict) or set(body) - set(needed) - set(optional) or not set(needed) <= body.keys():
        raise ValueError("Incorrect JSON request fields")


class NativeLocalServer:
    """Lifecycle wrapper around the native C++20 multi-threaded HTTP/1.0 loopback server."""

    def __init__(self, store_path, host="127.0.0.1", port=18871):
        self.store = Path(store_path).expanduser().resolve()
        self._stop_event = threading.Event()
        self._closed = False
        self._handle = C.c_void_p()

        @DISCOVER_CB
        def on_discover(store_b, method_b, path_b, body_b, _ctx, status_out, resp_out):
            try:
                sp = Path(os.fsdecode(store_b))
                method = method_b.decode("utf-8")
                path = path_b.decode("utf-8")
                if method == "GET" and path.startswith("/v1/discover/") and path.endswith("/evidence"):
                    key = path[len("/v1/discover/") : -len("/evidence")]
                    if not LESSON.fullmatch(key):
                        status_out[0] = 400
                        resp_out[0] = alloc_c_string(json.dumps({"error": "Invalid discovery lesson"}))
                        return 1
                    from moc_induced_transfer import export_evidence

                    res = export_evidence(sp, key)
                    status_out[0] = 200
                    resp_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
                    return 1
                if method == "POST" and path == "/v1/ask":
                    body = json.loads(body_b.decode("utf-8"))
                    _required_keys(body, ("prompt",))
                    if not isinstance(body["prompt"], str) or not 0 < len(body["prompt"]) <= 8192:
                        status_out[0] = 400
                        resp_out[0] = alloc_c_string(json.dumps({"error": "Expected a short text prompt"}))
                        return 1
                    from moc_portable_answers import offline_answer

                    res = offline_answer(sp, body["prompt"])
                    status_out[0] = 200
                    resp_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
                    return 1
                if method == "POST" and path == "/v1/discover/wording":
                    body = json.loads(body_b.decode("utf-8"))
                    _required_keys(body, ("lesson_id", "graph_id", "prompts"), ("curriculum",))
                    from moc_purchase_wording_teach import teach

                    res = teach(sp, **body)
                    status_out[0] = 200
                    resp_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
                    return 1
                if method == "POST" and path == "/v1/discover/import":
                    body = json.loads(body_b.decode("utf-8"))
                    _no_transport_secrets(body)
                    from moc_induced_transfer import import_evidence

                    res = import_evidence(sp, body)
                    status_out[0] = 200
                    resp_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
                    return 1
                if method == "POST" and path == "/v1/discover":
                    body = json.loads(body_b.decode("utf-8"))
                    _required_keys(body, ("lesson_id", "lesson"))
                    from moc_induced_teaching import discover

                    res = discover(sp, body["lesson_id"], body["lesson"])
                    status_out[0] = 200
                    resp_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
                    return 1
                return 0
            except (ValueError, KeyError, TypeError):
                status_out[0] = 400
                resp_out[0] = alloc_c_string(json.dumps({"error": "Invalid lesson, receipt, capability or generation"}))
                return 1
            except (OSError, RuntimeError):
                status_out[0] = 503
                resp_out[0] = alloc_c_string(json.dumps({"error": "Teaching store or verifier unavailable"}))
                return 1

        @CONCEPTS_CB
        def on_concepts(store_b, _ctx, concepts_out):
            try:
                sp = Path(os.fsdecode(store_b))
                from moc_induced_teaching import active_records

                learned = [
                    {k: row[k] for k in ("id", "aliases", "input_port", "output_port", "domain")}
                    for row in active_records(sp)
                ]
                concepts_out[0] = alloc_c_string(json.dumps(learned, ensure_ascii=False, allow_nan=False))
                return 1
            except Exception:
                return 0

        @LESSON_FALLBACK_CB
        def on_lesson_fallback(store_b, key_b, _ctx, result_out):
            try:
                sp = Path(os.fsdecode(store_b))
                key = key_b.decode("utf-8")
                from moc_induced_teaching import discovery_status

                row = discovery_status(sp, key)
                result_out[0] = alloc_c_string(json.dumps(row, ensure_ascii=False, allow_nan=False))
                return 1
            except Exception:
                return 0

        self._callbacks = (on_discover, on_concepts, on_lesson_fallback)
        self._hooks = ServerHooks(on_discover, on_concepts, on_lesson_fallback, None)
        bound_port = C.c_uint16(0)
        rc = lib().anpm_portable_server_start(
            os.fsencode(self.store),
            host.encode("utf-8") if host else None,
            int(port),
            C.byref(self._hooks),
            C.byref(self._handle),
            C.byref(bound_port),
        )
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
