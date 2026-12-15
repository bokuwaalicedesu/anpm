"""Hermetic tests for the modern ANPM Web Research Console server & assets."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import anpm_web_desktop as web
from moc_admission import ram_admission_store


class WebDesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ram_admission_store(Path(self.tmp.name) / "store", native_owner=False)
        self.calls = []

        def fake_client(prompt, *, on_event=None, semantic_mode=None, **_kwargs):
            self.calls.append((prompt, semantic_mode))
            if on_event:
                on_event({"name": "normalize", "label": "Normalize prompt", "duration_us": 120})
                on_event({"name": "plan", "label": "Compose pathways", "duration_us": 340})
            return {
                "id": "run-test-1",
                "prompt": prompt,
                "route": "moc",
                "answer": "42",
                "elapsed_ms": 0.46,
                "stages": [
                    {"name": "normalize", "duration_us": 120},
                    {"name": "plan", "duration_us": 340},
                ],
                "graph": {
                    "output": 1,
                    "nodes": [
                        {"op": "const", "inputs": [], "value": 40},
                        {"op": "add_two", "inputs": [0], "value": 42},
                    ],
                },
                "admission": {"decision": "hit"},
            }

        self.ctx = web.AppContext(
            store=self.store,
            client=fake_client,
            history=lambda: [
                {"id": "h1", "prompt": "Previous prompt", "route": "moc", "answer": "OK", "elapsed_ms": 1.2}
            ],
            enable_maintenance=False,
        )
        self.server, _ = web.create_server("127.0.0.1", 0, ctx=self.ctx)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.ctx.close()

    def _get(self, path):
        with self.opener.open(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()

    def _post(self, path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.opener.open(req, timeout=5) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()

    def test_static_shell_and_custom_icons_served(self):
        code, ctype, html = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"ANPM", html)
        self.assertIn(b'name="color-scheme"', html)

        for asset, expected_mime in (
            ("/assets/anpm-icon.svg", "image/svg+xml"),
            ("/assets/anpm-icon-256.png", "image/png"),
            ("/favicon.ico", "image/x-icon"),
            ("/manifest.webmanifest", "application/manifest+json"),
            ("/styles.css", "text/css"),
            ("/app.js", "text/javascript"),
        ):
            c, m, data = self._get(asset)
            self.assertEqual(c, 200, asset)
            self.assertIn(expected_mime, m, asset)
            self.assertGreater(len(data), 16, asset)

    def test_path_traversal_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._get("/../pyproject.toml")
        self.assertEqual(cm.exception.code, 404)

    def test_api_endpoints_and_sse_streaming(self):
        code, _, raw = self._get("/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(raw)["ok"])

        code, _, raw = self._get("/api/history")
        self.assertEqual(code, 200)
        hist = json.loads(raw)
        self.assertEqual(hist["total"], 1)
        self.assertEqual(hist["runs"][0]["display_answer"], "OK")

        code, _, raw = self._post("/api/ask", {"prompt": "What is 40 + 2?", "semantic_mode": "shadow"})
        self.assertEqual(code, 200)
        ans = json.loads(raw)
        self.assertEqual(ans["answer"], "42")
        self.assertEqual(ans["display_route"], "ANPM composition")
        self.assertEqual(self.calls[-1], ("What is 40 + 2?", "shadow"))

        code, _, raw = self._get("/api/examples")
        self.assertEqual(code, 200)
        ex = json.loads(raw)
        self.assertEqual(ex["semantic_modes"], ["off", "shadow", "assist"])

        code, ctype, sse = self._post("/api/ask/stream", {"prompt": "Stream test"})
        self.assertEqual(code, 200)
        self.assertIn("text/event-stream", ctype)
        text = sse.decode("utf-8")
        self.assertIn("event: stage", text)
        self.assertIn("event: result", text)
        self.assertIn('"answer": "42"', text)

    def test_client_type_error_never_retries_or_loses_offline_flag(self):
        calls = []

        def failing(prompt, **options):
            calls.append((prompt, options.copy()))
            raise TypeError("response could not be decoded")

        self.ctx.client = failing
        with self.assertRaisesRegex(TypeError, "response could not be decoded"):
            self.ctx.ask({"prompt": "offline only", "offline": True, "save": False})
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][1]["offline"])
        self.assertFalse(calls[0][1]["save"])

    def test_native_offline_entry_has_no_teacher_calls(self):
        # Use the unmocked request adapter from an empty, temporary native store.
        ctx = web.AppContext(store=self.store, enable_maintenance=False, history=lambda: [])
        self.addCleanup(ctx.close)
        result = ctx.ask({"prompt": "Test an unseen topic in offline mode.",
                          "semantic_mode": "assist", "offline": True, "save": False})
        self.assertEqual(result["foreground_teacher_calls"], [])
        self.assertEqual(result["semantic"]["mode"], "assist")

    def test_memory_pipeline_and_studies_endpoints(self):
        for ep in ("/api/memory", "/api/pipeline", "/api/studies"):
            code, _, raw = self._get(ep)
            self.assertEqual(code, 200, ep)
            self.assertIsInstance(json.loads(raw), dict)

    def test_png_attachment_upload_and_scene_check(self):
        import base64
        # Minimal valid 1x1 PNG header + bytes
        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00"
            b"\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        code, _, raw = self._post("/api/upload-image", {
            "filename": "probe.png",
            "data_base64": "data:image/png;base64," + base64.b64encode(tiny_png).decode("ascii"),
        })
        self.assertEqual(code, 200)
        att = json.loads(raw)
        self.assertEqual(att["filename"], "probe.png")
        c2, m2, img = self._get(att["url"])
        self.assertEqual(c2, 200)
        self.assertIn("image/png", m2)
        self.assertEqual(img, tiny_png)

        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._post("/api/upload-image", {
                "filename": "bad.png",
                "data_base64": base64.b64encode(b"not a png").decode("ascii"),
            })
        self.assertEqual(cm.exception.code, 400)

        c3, _, raw3 = self._post("/api/scene/check", {"prompt": "What is 2 + 2?"})
        self.assertEqual(c3, 200)
        self.assertIn("scene_requested", json.loads(raw3))


if __name__ == "__main__":
    unittest.main()
