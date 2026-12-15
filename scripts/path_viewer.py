"""Local WSL path viewer for Inkling observations and ANPM graph traces."""

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener

from path_viewer_inkling import ENGINE_BASE, run_inkling
from path_viewer_store import PathStore


PAGE = Path(__file__).with_name("path_viewer_ui") / "index.html"
RUN_PATH = re.compile(r"/api/runs/([a-f0-9]{16})/(events|walk)")


def walk_capture(store, source):
    """Follow an observed path by capture ID. It cannot serve a different prompt."""
    if source["source"] not in ("live", "import") or source["status"] != "finished":
        raise ValueError("Select a completed Inkling recording.")
    tokens = [e for e in source["events"] if e["kind"] == "token"]
    if not tokens or any(e.get("route") == "anpm" for e in source["events"]):
        raise ValueError("Select an Inkling-only recording with sampled token IDs.")
    if 3 * len(tokens) + 5 > store.max_events:
        raise ValueError("This recording is too large for an interactive graph walk.")
    # Explicit successor links keep traversal independent of the storage order.
    transitions = {
        f"n{i}": (f"n{i + 1}", {k: e[k] for k in ("token_id", "position", "piece") if k in e})
        for i, e in enumerate(tokens)
    }
    reason = source["finish_reason"]
    run_id = store.start(f"Walk of recording {source['id'][:6]}", source["prompt"], "replay")
    def emit(kind, **fields):
        store.record(run_id, {"kind": kind, **fields})
    try:
        emit("route", route="anpm", reason="Viewer traversal of this recording's sampled IDs")
        current = "n0"
        emit("node", node_id=current, label="Captured prompt")
        while current in transitions:
            successor, token = transitions[current]
            emit("node", node_id=successor, label=f"After token {successor[1:]}")
            emit("edge", from_id=current, to_id=successor, **token)
            emit("token", route="anpm", from_id=current, to_id=successor, **token)
            current = successor
        if reason in ("eos", "word"):
            emit("node", node_id=current, terminal=True, finish_reason=reason)
        if source["answer"]:
            emit("text", text=source["answer"])
        emit("finish", reason=reason)
    except ValueError as exc:
        emit("error", reason=str(exc))
    return run_id


class Viewer:
    def __init__(self):
        self.store = PathStore()
        self.engine_slot = threading.Lock()
        self.health_lock = threading.Lock()
        self.last_probe = float("-inf")
        self.online = False
        self.opener = build_opener(ProxyHandler({}))

    def engine_online(self):
        with self.health_lock:
            if monotonic() - self.last_probe > 3:
                try:
                    with self.opener.open(ENGINE_BASE + "/health", timeout=0.6) as response:
                        self.online = json.load(response).get("status") == "ok"
                except (OSError, ValueError):
                    self.online = False
                self.last_probe = monotonic()
            return self.online

    def submit(self, prompt):
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4096:
            raise ValueError("Enter a prompt of 1 to 4096 characters.")
        if not self.engine_slot.acquire(blocking=False):
            raise RuntimeError("A viewer request is already using the model.")
        try:
            run_id = self.store.start("Inkling inference", prompt, "live")
            def observe():
                try:
                    run_inkling(prompt, lambda event: self.store.record(run_id, event))
                except Exception as exc:
                    self.store.record(run_id, {"kind": "error", "reason": str(exc)[:1024] or "Request failed"})
                finally:
                    self.engine_slot.release()
            threading.Thread(target=observe, daemon=True).start()
            return run_id
        except BaseException:
            self.engine_slot.release()
            raise


class Handler(BaseHTTPRequestHandler):
    server_version = "ANPM-Viewer/1"

    def reply(self, status, data=None, content_type="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=True).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local_host():
            self.reply(403, {"error": "Use the local viewer address."})
            return
        parts = urlsplit(self.path)
        if parts.path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif parts.path == "/api/state":
            query = parse_qs(parts.query)
            try:
                since = int(query.get("since", ["-1"])[0])
            except ValueError:
                self.reply(400, {"error": "Invalid revision."})
                return
            app = self.server.app
            state = app.store.snapshot(if_revision=since)
            if state is None:
                state = {"revision": since, "unchanged": True}
            self.reply(200, {**state, "engine_online": app.engine_online()})
        else:
            self.reply(404, {"error": "Unknown path."})

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host", "") in (f"localhost:{port}", f"127.0.0.1:{port}")

    def do_POST(self):
        host = self.headers.get("Host", "")
        if not self.local_host():
            self.reply(403, {"error": "Use the local viewer address."})
            return
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{host}":
            self.reply(403, {"error": "Use the same origin as the viewer."})
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415, {"error": "Expected application/json."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1048576:
                raise ValueError("Expected a JSON body no larger than 1 MiB.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            app = self.server.app
            if self.path == "/api/demo":
                run_id = app.store.demo()
            elif self.path == "/api/inkling":
                run_id = app.submit(data.get("prompt"))
            elif self.path == "/api/runs":
                run_id = app.store.start(data.get("label"), data.get("prompt", ""), "import")
            elif self.path == "/api/import":
                run_id = app.store.import_trace(data.get("label"), data.get("prompt", ""), data.get("events"))
            else:
                match = RUN_PATH.fullmatch(self.path)
                if not match:
                    self.reply(404, {"error": "Unknown path."})
                    return
                run_id, action = match.groups()
                if action == "walk":
                    run_id = walk_capture(app.store, app.store.get(run_id))
                else:
                    app.store.record(run_id, data, require_source="import")
            self.reply(201, {"id": run_id})
        except KeyError:
            self.reply(404, {"error": "Unknown trace."})
        except (ValueError, RecursionError) as exc:
            self.reply(400, {"error": str(exc)})
        except RuntimeError as exc:
            self.reply(409, {"error": str(exc)})

    def log_request(self, code="-", size="-"):
        if self.path.partition("?")[0] != "/api/state" or code != 200:
            super().log_request(code, size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18768)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.app = Viewer()
        print(f"ANPM path viewer at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
