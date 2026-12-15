"""Exercise the native desktop trainer and controls against a loopback protocol fixture.

This is a transport and persistence test. It does not measure teacher quality.
"""
from contextlib import contextmanager
import ctypes as C
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_native_retail import lib, take_json
from moc_native_workers import workers_library_path

CURRICULUM = ROOT / "benchmarks/curriculum"
ORDER = CURRICULUM / "money-order-teaching-v1.json"
PROGRAM = Path(os.environ.get("ANPM_ORDER_BINARY", workers_library_path().with_name("anpm-order-training")))
PROMPT = "A purchase starts at USD 120. Add a fixed handling fee of USD 8, then apply a 25% discount. What is the final total?"
ARCHIVE = ROOT / "docs/experiments/2026-12-07-learned-order/training.json"


@contextmanager
def observer(directory, *, cache_n=0):
    """Use archived answer text. No model, live request log or external service."""
    archive = json.loads(ARCHIVE.read_bytes())
    answers = {row["prompt"]:row["answer"] for row in archive["lessons"]}
    calls = []
    sentinel = directory / "fixture.gguf"
    sentinel.write_bytes(b"unit-test")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, data):
            msg = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

        def do_GET(self):
            self.respond(dict(anpm_runtime="inkling-observer-v1", model_path=str(sentinel),
                              default_generation_settings=dict(n_ctx=4096), build_info="fixture"))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/apply-template":
                self.respond(dict(prompt="fixture"))
            elif self.path == "/tokenize":
                self.respond(dict(tokens=[10,11,12]))
            elif self.path == "/v1/chat/completions":
                prompt = body["messages"][-1]["content"]
                calls.append(prompt)
                self.respond(dict(model="fixture", choices=[dict(message=dict(role="assistant",
                                          content=answers.get(prompt, "USD 96.00")))],
                                  anpm=dict(request_id=body["anpm_request_id"], route="inkling",
                                            prompt_ids=[10,11,12], prompt_rows=3, decode_rows=2,
                                            before=0, after=0, lookup_us=0, record_us=0),
                                  **{"__verbose":dict(tokens=[7,8], stop_type="eos", prompt="fixture",
                                             timings=dict(predicted_n=2, cache_n=cache_n))}))
            else:
                self.send_error(404)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls
        finally:
            server.shutdown()
            thread.join(5)


@unittest.skipUnless(PROGRAM.is_file(), "Build anpm-order-training first")
class OrderTraining(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = self.base / "store"
        self.store.mkdir()

    def add_prerequisites(self):
        examples = json.loads((CURRICULUM / "money-v1.json").read_bytes())["examples"]
        for row, text in zip(examples, ["USD 71\n64 + 7 = 71", "USD 68\n80 - 80 * 0.15 = 68"]):
            out = C.c_void_p()
            req = dict(example=row, response=dict(id="fixture", finish_reason="stop", prompt_rows=3, answer=text))
            self.assertEqual(lib().anpm_money_learn(os.fsencode(self.store), json.dumps(req).encode(), C.byref(out)), 1)
            self.assertEqual(take_json(out)["status"], "admitted")

    def command(self, name, *args, url=None, success=True):
        cmd = [PROGRAM, "--output", self.base / name, *args]
        if url:
            cmd += ["--endpoint", url]
        env = dict(os.environ, XDG_STATE_HOME=str(self.base / "xdg"), ANPM_CHECKPOINT_DIR=str(self.store),
                   ANPM_ROUTER_TEACHING="off", ANPM_AUTO_SLEEP="off")
        rc = subprocess.run(cmd, capture_output=True, text=True, timeout=45, env=env)
        self.assertEqual(rc.returncode == 0, success, (rc.stderr + rc.stdout)[-600:])
        return rc

    def test_teach_resume_compare_and_tamper(self):
        self.add_prerequisites()
        args = ["--curriculum", ORDER, "--store", self.store]
        with observer(self.base) as (url, calls):
            first = self.command("first", *args, url=url)
            self.assertEqual(json.loads(first.stdout)["new_teacher_calls"], 42)
            second = self.command("again", *args, url=url)
            self.assertEqual(json.loads(second.stdout)["new_teacher_calls"], 0)
            self.assertEqual(len(calls), 42)
            learning = json.loads((self.base / "again/training.json").read_bytes())
            self.assertEqual(learning["training"]["accepted_labels"], 38)
            self.assertEqual(learning["training"]["rejected"], 1)
            self.assertFalse(learning["active_checkpoint_updated"])
            self.command("offline", *args, "--offline-replay", self.base/"first/training.json")
            self.assertEqual((self.base/"first/router.json").read_bytes(), (self.base/"offline/router.json").read_bytes())
            self.command("compared", "--mode", "compare", "--store", self.store, "--panel", "order",
                         "--prompt", PROMPT, url=url)
            comparison = json.loads((self.base/"compared/composition-trace.json").read_bytes())
            self.assertEqual(comparison["anpm"]["positions"], 0)
            self.assertEqual(comparison["anpm"]["answer"], "USD 96.00")
            self.assertEqual(len(comparison["pathways"]), 2)
            self.assertEqual(len(comparison["bridges"]), 1)
            self.assertEqual(len(calls), 44)
            receipt = next((self.store/"curriculum/order-v1").glob("*.json"))
            data = json.loads(receipt.read_bytes())
            data["response"]["answer"] = "USD 999"
            receipt.write_text(json.dumps(data))
            fail = self.command("tamper", *args, url=url, success=False)
            self.assertIn("checksum", fail.stderr)
            self.assertFalse((self.base/"tamper/router.json").exists())
            self.assertEqual(len(calls), 44)

    def test_unbound_operand_stops_before_teacher(self):
        self.add_prerequisites()
        bad = json.loads(ORDER.read_bytes())
        with observer(self.base) as (url, calls):
            for index in (0, 38, 39):  # Includes both explicitly unordered controls.
                with self.subTest(index=index):
                    row = bad["examples"][index]
                    row["operands"]["discount"] = "99"
                    path = self.base / "altered.json"
                    path.write_text(json.dumps(dict(bad, examples=[row])))
                    rc = self.command(f"altered{index}", "--store", self.store, "--curriculum", path,
                                      url=url, success=False)
                    self.assertIn("operands disagree", rc.stderr)
                    self.assertFalse(calls)
                    self.assertFalse((self.store / "routers/money-order-v1.json").exists())

    def test_bypass_excludes_warmup_and_rejects_prompt_cache(self):
        args = ["--mode", "inkling-only", "--panel", "amount", "--prompt", PROMPT]
        with observer(self.base) as (url, calls):
            self.command("control", *args, url=url)
            self.assertEqual(calls, [PROMPT, PROMPT])
            trace = json.loads((self.base/"control/composition-trace.json").read_bytes())
            log = json.loads((self.base/"control/run.json").read_bytes())
            self.assertEqual(trace["inkling"]["elapsed_ms"], log["inkling"]["elapsed_ms"])
            self.assertNotEqual(log["warmup"]["id"], log["inkling"]["id"])
            self.assertIsNone(trace["anpm"]["elapsed_ms"])
            self.assertFalse(list(self.store.iterdir()))
        with observer(self.base, cache_n=2) as (url, calls):
            rc = self.command("invalid", *args, url=url, success=False)
            self.assertIn("cache", rc.stderr)
            self.assertEqual(calls, [PROMPT])

    def test_fallback_calls_are_independent(self):
        with observer(self.base) as (url, calls):
            self.command("untrained", "--mode", "compare", "--panel", "order", "--store", self.store,
                         "--prompt", PROMPT, url=url)
            log = json.loads((self.base/"untrained/run.json").read_bytes())
            self.assertEqual(len(calls), 4)
            self.assertNotEqual(log["grammar"]["fallback"]["id"], log["learned"]["fallback"]["id"])
            self.assertFalse(log["learned"]["accepted"])
            self.assertEqual(log["learned"]["positions"], 5)
