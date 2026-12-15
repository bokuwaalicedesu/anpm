"""Local HTTP/SSE backend for the modern ANPM Web Research Console.

Binds strictly to 127.0.0.1 and bridges the C++20 runtime (libanpm_engine,
libanpm_store, libanpm_maintenance, libanpm_sleep, libanpm_workers) and
archived studies to the modern web UI in web/.
"""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import queue
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
WEB_DIR = REPO_ROOT / "web"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from desktop_sizes import format_size
from moc_admission import RamAdmissions, admission_store
import moc_client
from moc_context_links import inventory as context_inventory
from moc_desktop import (
    ADMISSION_LABELS,
    PHASES,
    PRIMITIVES,
    PROMPT_EXAMPLES,
    ROUTES,
    NativeConversation,
    answer_text,
    learning_status as run_learning_status,
    native_desktop_request,
    stage_label,
)
import moc_desktop_maintenance as maint
from moc_evidence import DEFAULT_ARCHIVE, load_studies
from moc_memory import calendar_records, export_records, paired_records
from moc_memory_desktop import ARCHIVES, LIVE, procedure_storage
from moc_pipeline_desktop import SCENE_LABELS, STUDY as PIPELINE_STUDY
from moc_scene_memory import from_store_row
from moc_training_desktop import ORDER_STUDY, SCOPE_STUDY, STUDY as TRAINING_STUDY, traces_in

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18770
INKLING_URL = os.environ.get("ANPM_INKLING_URL", "http://127.0.0.1:18769")

MIME_OVERRIDES = {
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
}


def _json_default(obj):
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, bytes):
        return obj.hex()
    if isinstance(obj, set):
        return sorted(obj)
    if hasattr(obj, "_asdict"):
        return obj._asdict()
    if hasattr(obj, "__dict__"):
        return obj.__dict__
    return str(obj)


def _dumps(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")


def _check_inkling(timeout: float = 0.35) -> dict:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"{INKLING_URL}/health", method="GET")
        with opener.open(req, timeout=timeout) as resp:
            ok = resp.status == 200
        runtime = None
        if ok:
            try:
                preq = urllib.request.Request(f"{INKLING_URL}/props", method="GET")
                with opener.open(preq, timeout=timeout) as presp:
                    props = json.loads(presp.read().decode("utf-8", errors="replace"))
                    runtime = props.get("anpm_runtime")
            except Exception:
                pass
        return {"reachable": ok, "url": INKLING_URL, "runtime": runtime}
    except Exception as exc:
        return {"reachable": False, "url": INKLING_URL, "error": str(exc)}


def _serialize_record(rec) -> dict:
    contract = rec.contract if isinstance(rec.contract, dict) else {}
    graph = rec.graph if isinstance(rec.graph, dict) else None
    decoded = rec.decoded if isinstance(rec.decoded, dict) else None
    kind = "Scene" if getattr(rec, "scene", None) else ("Decoded" if decoded else ("Graph" if graph else "Program"))
    return {
        "key": rec.key,
        "title": rec.title,
        "domain": contract.get("domain") or "general",
        "operation": contract.get("operation") or "",
        "policy": contract.get("policy") or "",
        "generation": contract.get("generation"),
        "kind": kind,
        "node_count": len(graph.get("nodes", [])) if graph else 0,
        "has_graph": bool(graph),
        "has_scene": bool(getattr(rec, "scene", None)),
        "has_decoded": bool(decoded),
        "summary": (decoded or {}).get("summary") or "",
        "contract": contract,
        "graph": graph,
        "program": rec.program if isinstance(rec.program, list) else None,
    }


def _enrich_run(run: dict) -> dict:
    if not isinstance(run, dict):
        return {}
    out = dict(run)
    stages = []
    for st in run.get("stages") or []:
        item = dict(st)
        item["display_label"] = stage_label(st)
        stages.append(item)
    out["stages"] = stages
    out["display_answer"] = answer_text(run, live=False)
    out["display_route"] = ROUTES.get(run.get("route"), run.get("route") or "Unknown")
    out["display_learning"] = run_learning_status(run)
    decision = (run.get("admission") or {}).get("decision")
    out["display_admission"] = ADMISSION_LABELS.get(decision, decision or "")
    return out


def _extract_activated_pathways(run: dict) -> dict:
    """Collect real pathway contract IDs, domains, and operations activated by one run."""
    keys = []
    domains = []
    operations = []

    def add_unique(target, value):
        if isinstance(value, str) and value and value not in target:
            target.append(value)

    def walk(obj, depth=0):
        if depth > 6 or obj is None:
            return
        if isinstance(obj, dict):
            for k in ("contract_id", "pathway_id", "key", "target"):
                val = obj.get(k)
                if isinstance(val, str) and len(val) >= 16:
                    add_unique(keys, val)
            if isinstance(obj.get("domain"), str):
                add_unique(domains, obj["domain"])
            if isinstance(obj.get("operation"), str):
                add_unique(operations, obj["operation"])
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(obj, list):
            for item in obj[:64]:
                if isinstance(item, (dict, list)):
                    walk(item, depth + 1)

    if isinstance(run, dict):
        if isinstance(run.get("skill"), str):
            add_unique(domains, run["skill"])
        walk(run.get("admission"))
        walk(run.get("semantic"))
        walk(run.get("stages"))
    return {
        "id": run.get("id") if isinstance(run, dict) else None,
        "prompt": (run.get("prompt") or "")[:160] if isinstance(run, dict) else "",
        "route": run.get("route") if isinstance(run, dict) else "",
        "keys": keys,
        "domains": domains,
        "operations": operations,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


class AppContext:
    """Thread-safe container for live ANPM store, conversation, maintenance, and study cache."""

    def __init__(
        self,
        *,
        store=None,
        client=None,
        history=None,
        archive: Path = DEFAULT_ARCHIVE,
        enable_maintenance: bool = True,
        web_dir: Path = WEB_DIR,
    ):
        self.archive = Path(archive)
        self.web_dir = Path(web_dir)
        self.store = store if store is not None else admission_store(native_owner=True)
        self.owns_store = store is None
        self.client = client or partial(native_desktop_request, admissions_path=self.store, grounded=True)
        self.history_loader = history or moc_client.load_moc_runs
        self.conversation = NativeConversation()
        self.started_at = time.time()
        self._studies_lock = threading.Lock()
        self._studies_cache = None
        self._subscribers_lock = threading.Lock()
        self._subscribers: set[queue.Queue] = set()
        self._last_activation: dict | None = None
        self._maintenance = None
        if enable_maintenance and hasattr(self.store, "_handle"):
            try:
                self._maintenance = maint.Maintenance(self.store)
            except Exception:
                self._maintenance = None

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=64)
        with self._subscribers_lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue):
        with self._subscribers_lock:
            self._subscribers.discard(q)

    def publish_event(self, event_type: str, payload: dict):
        if event_type == "activation":
            self._last_activation = payload
        with self._subscribers_lock:
            dead = []
            for q in self._subscribers:
                try:
                    q.put_nowait((event_type, payload))
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.discard(q)

    def close(self):
        if self._maintenance is not None:
            try:
                self._maintenance.close()
            except Exception:
                pass
            self._maintenance = None

    def get_studies(self, refresh: bool = False):
        with self._studies_lock:
            if self._studies_cache is None or refresh:
                studies, errors = load_studies(self.archive)
                self._studies_cache = (studies, errors)
            return self._studies_cache

    def health(self) -> dict:
        store_path = getattr(self.store, "path", None)
        return {
            "ok": True,
            "app": "ANPM Research Console",
            "store_path": str(store_path) if store_path else "",
            "native_owner": hasattr(self.store, "_handle"),
            "maintenance_active": self._maintenance is not None,
            "inkling": _check_inkling(),
            "uptime_s": round(time.time() - self.started_at, 1),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def examples(self) -> dict:
        return {
            "examples": [{"title": k, "prompt": v} for k, v in PROMPT_EXAMPLES.items()],
            "phases": PHASES,
            "primitives": PRIMITIVES,
            "routes": ROUTES,
            "admission_labels": ADMISSION_LABELS,
            "semantic_modes": ["off", "shadow", "assist"],
            "default_semantic_mode": os.environ.get("ANPM_SEMANTIC_MODE", "assist"),
            "conversation_id": self.conversation.scene_context()[0],
            "turn": self.conversation.turn,
        }

    def history(self, limit: int = 80) -> dict:
        try:
            runs = list(self.history_loader() or [])
        except Exception as exc:
            return {"runs": [], "total": 0, "error": str(exc)}
        runs.reverse()
        sliced = [_enrich_run(r) for r in runs[:limit]]
        return {"runs": sliced, "total": len(runs)}

    def ask(self, payload: dict, on_event=None) -> dict:
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("Prompt cannot be empty.")
        if payload.get("reset_conversation"):
            self.conversation.reset()
        kwargs = {
            "grounded": bool(payload.get("grounded", True)),
            "offline": bool(payload.get("offline", False)),
            "save": bool(payload.get("save", True)),
            "conversation": self.conversation,
        }
        semantic_mode = payload.get("semantic_mode")
        if semantic_mode in ("off", "shadow", "assist"):
            kwargs["semantic_mode"] = semantic_mode
        if on_event is not None:
            kwargs["on_event"] = on_event
        if payload.get("default_zone"):
            kwargs["default_zone"] = str(payload["default_zone"])
        try:
            run = self.client(prompt, **kwargs)
        except TypeError:
            # Support simpler stub clients in tests that only accept (prompt,) or (prompt, on_event=...)
            try:
                run = self.client(prompt, on_event=on_event) if on_event else self.client(prompt)
            except TypeError:
                run = self.client(prompt)
        enriched = _enrich_run(run)
        enriched["conversation_turn"] = self.conversation.turn
        activation = _extract_activated_pathways(enriched)
        enriched["activated_pathways"] = activation
        self.publish_event("activation", activation)
        return enriched

    def memory_snapshot(self, source: str = LIVE) -> dict:
        footprint = {}
        note = ""
        records = []
        links = []
        active_store = self.store if source == LIVE else None

        if source == LIVE:
            if isinstance(self.store, RamAdmissions):
                rows, footprint = self.store.snapshot(include_evidence=False, scene_disk=True)
                records = [from_store_row(self.store, row) for row in rows]
                note = "Live persistent ANPM pathway store shared with Inference and background learning."
                try:
                    raw_links = context_inventory(self.store.path)
                    seen_links = set()
                    for group in raw_links:
                        items = group if isinstance(group, (list, tuple)) else (group,)
                        for lk in items:
                            parent = getattr(lk, "parent", "")
                            target = getattr(lk, "target", "")
                            role = getattr(lk, "role", "")
                            sig = (parent, target, role)
                            if parent and target and sig not in seen_links:
                                seen_links.add(sig)
                                links.append({
                                    "parent": parent,
                                    "target": target,
                                    "role": role,
                                    "input_type": getattr(lk, "input_type", ""),
                                    "output_type": getattr(lk, "output_type", ""),
                                    "kind": "context_link",
                                })
                    for rec in records:
                        dec = getattr(rec, "decoded", None) or {}
                        for ref in dec.get("references") or []:
                            target = ref.get("target") or ""
                            role = ref.get("label") or "reference"
                            sig = (rec.key, target, role)
                            if target and sig not in seen_links:
                                seen_links.add(sig)
                                links.append({
                                    "parent": rec.key,
                                    "target": target,
                                    "role": role,
                                    "input_type": "",
                                    "output_type": "",
                                    "kind": "reference",
                                })
                except Exception:
                    links = []
            else:
                note = "Read-only memory store snapshot."
        elif source in ARCHIVES:
            rel_path, loader, note = ARCHIVES[source]
            full = self.archive / rel_path
            if full.is_file():
                records = list(loader(full))
        else:
            raise KeyError(f"Unknown memory source: {source}")

        serialized = [_serialize_record(r) for r in records]
        domain_counts = Counter(r["domain"] for r in serialized)
        kind_counts = Counter(r["kind"] for r in serialized)
        formatted_fp = dict(footprint) if isinstance(footprint, dict) else {}
        for k in ("resident_bytes", "budget_bytes", "checkpoint_bytes", "process_rss_bytes", "scene_checkpoint_bytes"):
            if isinstance(formatted_fp.get(k), (int, float)):
                formatted_fp[f"{k}_label"] = format_size(formatted_fp[k])

        return {
            "source": source,
            "sources": [LIVE, *ARCHIVES.keys()],
            "note": note,
            "total": len(serialized),
            "domains": [{"name": k, "count": v} for k, v in domain_counts.most_common()],
            "kinds": [{"name": k, "count": v} for k, v in kind_counts.most_common()],
            "footprint": formatted_fp,
            "records": serialized,
            "links": links,
            "store_path": str(getattr(active_store, "path", "")) if active_store else "",
        }

    def memory_record_detail(self, key: str, source: str = LIVE) -> dict:
        records = []
        active_store = self.store if source == LIVE else None
        if source == LIVE and isinstance(self.store, RamAdmissions):
            rows, _ = self.store.snapshot(include_evidence=False, scene_disk=True)
            records = [from_store_row(self.store, row) for row in rows]
        elif source in ARCHIVES:
            rel_path, loader, _ = ARCHIVES[source]
            full = self.archive / rel_path
            if full.is_file():
                records = list(loader(full))
        rec = next((r for r in records if r.key == key or r.key.startswith(key)), None)
        if rec is None:
            raise KeyError(f"Record not found: {key}")
        fields, evidence = procedure_storage(rec, active_store)
        item = _serialize_record(rec)
        item["storage_fields"] = [{"label": k, "value": v} for k, v in fields]
        item["evidence"] = evidence
        item["decoded"] = rec.decoded
        return item

    def pipeline_data(self) -> dict:
        folder = self.archive / PIPELINE_STUDY
        atlas_path = folder / "atlas.json"
        examples_path = folder / "examples.json"
        atlas = json.loads(atlas_path.read_text(encoding="utf-8")) if atlas_path.is_file() else {"routes": {}, "scenes": []}
        examples = json.loads(examples_path.read_text(encoding="utf-8")) if examples_path.is_file() else {}
        return {
            "atlas": atlas,
            "examples": examples,
            "scene_labels": SCENE_LABELS,
        }

    def learning_snapshot(self) -> dict:
        path = getattr(self.store, "path", None)
        data = {"learning": None, "queue": None, "sleep": None, "policy": None, "coverage": None, "maintenance": None, "errors": []}
        if path:
            for key, fn in (
                ("learning", maint.learning_status),
                ("queue", maint.router_status),
                ("sleep", maint.status),
                ("policy", maint.policy),
                ("coverage", maint.teaching_coverage),
            ):
                try:
                    data[key] = fn(path)
                except Exception as exc:
                    data["errors"].append(f"{key}: {exc}")
        if self._maintenance is not None:
            try:
                data["maintenance"] = self._maintenance.status()
            except Exception as exc:
                data["errors"].append(f"maintenance: {exc}")
        if isinstance(data.get("learning"), dict) and isinstance(data["learning"].get("model_bytes"), (int, float)):
            data["learning"]["model_bytes_label"] = format_size(data["learning"]["model_bytes"])
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        return data

    def update_sleep_policy(self, payload: dict) -> dict:
        path = getattr(self.store, "path", None)
        if not path:
            raise ValueError("Store path unavailable.")
        allowed = {}
        for k in ("mode", "idle_seconds", "min_changes", "window_start", "window_end", "timezone"):
            if k in payload and payload[k] is not None:
                allowed[k] = payload[k]
        result = maint.configure(path, **allowed)
        return {"ok": True, "policy": result}

    def trigger_sleep(self) -> dict:
        path = getattr(self.store, "path", None)
        if not path:
            raise ValueError("Store path unavailable.")
        result = maint.request(path)
        return {"ok": True, "status": result}

    def training_snapshot(self) -> dict:
        runs = []
        for study_name, label in (
            (ORDER_STUDY, "Learned execution order"),
            (TRAINING_STUDY, "Continual composition"),
            (SCOPE_STUDY, "Order scope transfer"),
        ):
            folder = self.archive / study_name
            for trace_path in traces_in(folder):
                try:
                    raw = json.loads(trace_path.read_text(encoding="utf-8"))
                    runs.append({
                        "id": f"{study_name}/{trace_path.name}",
                        "study": label,
                        "file": trace_path.name,
                        "prompt": raw.get("prompt") or raw.get("question") or "",
                        "summary": raw.get("summary") or "",
                        "data": raw,
                    })
                except Exception:
                    continue
        snap = self.learning_snapshot()
        return {
            "runs": runs,
            "sleep": snap["sleep"],
            "policy": snap["policy"],
            "queue": snap["queue"],
            "coverage": snap["coverage"],
            "errors": snap["errors"],
        }

    def list_studies(self, refresh: bool = False) -> dict:
        studies, errors = self.get_studies(refresh=refresh)
        items = []
        iterations = Counter()
        for idx, s in enumerate(studies):
            iterations[s.iteration] += 1
            items.append({
                "id": idx,
                "title": s.title,
                "iteration": s.iteration,
                "description": (s.overview.get("purpose") if isinstance(s.overview, dict) else None) or s.description or "",
                "folder": str(s.folder.relative_to(self.archive)) if s.folder.is_relative_to(self.archive) else str(s.folder),
                "metric_count": len(s.metrics or []),
                "case_count": len(s.cases or []),
                "has_pairs": bool(s.pairs),
                "has_routes": bool(s.route_samples),
                "has_inspection": bool(s.inspection),
                "arm_names": list(s.arm_names or []),
            })
        return {
            "studies": items,
            "total": len(items),
            "iterations": [{"name": k, "count": v} for k, v in iterations.most_common()],
            "errors": [str(e) for e in errors],
        }

    def study_detail(self, idx: int) -> dict:
        studies, _ = self.get_studies()
        if idx < 0 or idx >= len(studies):
            raise KeyError(f"Study index out of range: {idx}")
        s = studies[idx]
        sources = []
        for src in s.sources or []:
            if isinstance(src, (tuple, list)) and len(src) >= 2:
                label, path = src[0], Path(src[1])
            else:
                path = Path(src)
                label = path.name
            preview = ""
            if path.is_file():
                try:
                    preview = path.read_text(encoding="utf-8", errors="replace")[:16000]
                except OSError:
                    preview = ""
            sources.append({"label": str(label), "path": str(path), "content": preview})

        return {
            "id": idx,
            "title": s.title,
            "iteration": s.iteration,
            "description": s.description,
            "folder": str(s.folder),
            "overview": s.overview,
            "arm_names": list(s.arm_names or []),
            "metrics": [{"label": m[0], "value": m[1], "scope": m[2]} if isinstance(m, (list, tuple)) and len(m) >= 3 else m for m in (s.metrics or [])],
            "cases": s.cases or [],
            "cases_title": s.cases_title or "Cases",
            "method": [{"label": m[0], "value": m[1]} if isinstance(m, (list, tuple)) and len(m) >= 2 else m for m in (s.method or [])],
            "pairs": s.pairs or [],
            "route_samples": s.route_samples or [],
            "inspection": s.inspection,
            "sources": sources,
        }


def make_handler(ctx: AppContext):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            if os.environ.get("ANPM_WEB_VERBOSE"):
                super().log_message(fmt, *args)

        def _send_bytes(self, status: int, body: bytes, content_type: str, extra_headers: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload):
            self._send_bytes(status, _dumps(payload), "application/json; charset=utf-8")

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            if length > 2_000_000:
                raise ValueError("Request body too large")
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_static(self, rel_path: str):
            clean = rel_path.lstrip("/") or "index.html"
            if clean == "favicon.ico":
                clean = "assets/anpm-icon.ico"
            base = ctx.web_dir.resolve()
            target = (base / clean).resolve()
            if not target.is_relative_to(base) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: /{clean}"})
                return
            mime = MIME_OVERRIDES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._send_bytes(HTTPStatus.OK, target.read_bytes(), mime)

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, ctx.health())
                elif path == "/api/events":
                    self._handle_events_stream()
                elif path == "/api/examples":
                    self._send_json(HTTPStatus.OK, ctx.examples())
                elif path == "/api/history":
                    limit = int(qs.get("limit", ["80"])[0])
                    self._send_json(HTTPStatus.OK, ctx.history(limit=max(1, min(limit, 300))))
                elif path == "/api/memory":
                    source = qs.get("source", [LIVE])[0]
                    self._send_json(HTTPStatus.OK, ctx.memory_snapshot(source=source))
                elif path.startswith("/api/memory/record/"):
                    key = urllib.parse.unquote(path.removeprefix("/api/memory/record/"))
                    source = qs.get("source", [LIVE])[0]
                    self._send_json(HTTPStatus.OK, ctx.memory_record_detail(key, source=source))
                elif path == "/api/pipeline":
                    self._send_json(HTTPStatus.OK, ctx.pipeline_data())
                elif path == "/api/learning":
                    self._send_json(HTTPStatus.OK, ctx.learning_snapshot())
                elif path == "/api/training":
                    self._send_json(HTTPStatus.OK, ctx.training_snapshot())
                elif path == "/api/studies":
                    refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
                    self._send_json(HTTPStatus.OK, ctx.list_studies(refresh=refresh))
                elif path.startswith("/api/studies/"):
                    idx = int(path.removeprefix("/api/studies/").strip("/"))
                    self._send_json(HTTPStatus.OK, ctx.study_detail(idx))
                elif path.startswith("/api/"):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown API endpoint: {path}"})
                else:
                    self._serve_static(path)
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_POST(self):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                if path == "/api/ask":
                    result = ctx.ask(body)
                    self._send_json(HTTPStatus.OK, result)
                elif path == "/api/ask/stream":
                    self._handle_ask_stream(body)
                elif path == "/api/conversation/reset":
                    ctx.conversation.reset()
                    self._send_json(HTTPStatus.OK, {"ok": True, "conversation_id": ctx.conversation.scene_context()[0], "turn": 0})
                elif path == "/api/sleep/policy":
                    self._send_json(HTTPStatus.OK, ctx.update_sleep_policy(body))
                elif path == "/api/sleep/trigger":
                    self._send_json(HTTPStatus.OK, ctx.trigger_sleep())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown API endpoint: {path}"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def _handle_events_stream(self):
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            sub = ctx.subscribe()
            try:
                hello = f"event: ready\ndata: {_dumps({'ok': True}).decode('utf-8')}\n\n".encode("utf-8")
                self.wfile.write(hello)
                self.wfile.flush()
                while True:
                    try:
                        kind, data = sub.get(timeout=15.0)
                        chunk = f"event: {kind}\ndata: {_dumps(data).decode('utf-8')}\n\n".encode("utf-8")
                    except queue.Empty:
                        chunk = b": keepalive\n\n"
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                ctx.unsubscribe(sub)

        def _handle_ask_stream(self, body: dict):
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            events: queue.Queue = queue.Queue()

            def on_event(ev):
                events.put(("stage", ev))

            def worker():
                try:
                    res = ctx.ask(body, on_event=on_event)
                    events.put(("result", res))
                except Exception as exc:
                    events.put(("error", {"error": str(exc)}))
                finally:
                    events.put(("done", None))

            t = threading.Thread(target=worker, daemon=True)
            t.start()
            while True:
                kind, data = events.get()
                if kind == "done":
                    break
                chunk = f"event: {kind}\ndata: {_dumps(data).decode('utf-8')}\n\n".encode("utf-8")
                try:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                except BrokenPipeError:
                    break

    return Handler


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    ctx: AppContext | None = None,
) -> tuple[ThreadingHTTPServer, AppContext]:
    context = ctx or AppContext()
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((host, port), make_handler(context))
    return server, context


def main():
    parser = ArgumentParser(description="ANPM local web research console server")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-maintenance", action="store_true")
    args = parser.parse_args()

    ctx = AppContext(enable_maintenance=not args.no_maintenance)
    server, _ = create_server(args.host, args.port, ctx=ctx)
    actual_port = server.server_address[1]
    print(f"ANPM Research Console listening on http://{args.host}:{actual_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        ctx.close()


if __name__ == "__main__":
    main()
