from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import multiprocessing
import os
from contextlib import nullcontext
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_phrase_learning as learning
import moc_phrase_memory as memory
from moc_phrase_probe import ask_control
import moc_ram_guard
from moc_ram_guard import LowMemoryError

FRAME = "oven-temperature-to-bags|F|v1"
CUE = "north of"
OBS = {"user": "how many?", "visible_answer": "7 bags", "request_id": "example"}


def _enqueue_other_process(store, started, release):
    def qualify(observation):
        started.set()
        if not release.wait(10):
            raise TimeoutError()
        return {"label": "GT"}
    with patch.object(memory, "guarded_training", nullcontext):
        memory.enqueue(store, FRAME, CUE, OBS, qualify)
        memory.wait(store, 12)


class PhraseMemoryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "growing"
        self.enterContext(patch.object(memory, "guarded_training", nullcontext))
        self.qualify = Mock(return_value={"label": "GT", "probes": [True, True, False]})

    def test_reads_of_empty_store_have_no_side_effects(self):
        self.assertIsNone(memory.lookup(self.path, FRAME, CUE))
        self.assertIsNone(memory.receipt(self.path, FRAME, CUE))
        self.assertEqual(memory.stats(self.path)["packed_binding_bytes"], 0)
        self.assertEqual(memory.resume(self.path, self.qualify), 0)
        self.assertFalse(self.path.exists())

    def test_frame_scoping_restart_and_hot_hit_without_receipts(self):
        memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)
        self.assertTrue(memory.wait(self.path))
        record = memory.receipt(self.path, FRAME, CUE)
        self.assertEqual(record["status"], "admitted")
        self.assertEqual(record["observation"], OBS)
        self.assertEqual(record["qualification"], self.qualify.return_value)
        self.assertEqual(memory.stats(self.path)["packed_binding_bytes"], 33)
        memory._load_generation.cache_clear()
        with patch.object(memory, "_read", side_effect=AssertionError("audit read on hit")):
            self.assertEqual(memory.lookup(self.path, FRAME, CUE), "GT")
            self.assertIsNone(memory.lookup(self.path, "room-geometry", CUE))
            self.assertIsNone(memory.lookup(self.path.parent / "other", FRAME, CUE))
            self.assertIsNone(memory.lookup(self.path, FRAME, "south of"))
            self.assertEqual(memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)["status"], "known")
        self.qualify.assert_called_once_with(OBS)

    def test_rejection_is_durable_and_is_never_a_serving_match(self):
        self.qualify.return_value = {"label": None, "why": "boundary disagreement"}
        memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)
        self.assertTrue(memory.wait(self.path))
        self.assertIsNone(memory.lookup(self.path, FRAME, CUE))
        self.assertEqual(memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)["status"], "rejected")
        self.assertEqual(memory.stats(self.path)["rejected"], 1)
        self.qualify.assert_called_once_with(OBS)

    def test_second_process_does_not_reissue_teacher_while_worker_is_active(self):
        memory.enqueue(self.path, FRAME, "another cue", OBS, self.qualify)
        self.assertTrue(memory.wait(self.path))
        self.qualify.reset_mock()
        self.assertEqual(memory.lookup(self.path, FRAME, "another cue"), "GT")
        self.assertIsNone(memory.lookup(self.path, FRAME, CUE))
        ctx = multiprocessing.get_context("spawn")
        started, release = ctx.Event(), ctx.Event()
        process = ctx.Process(target=_enqueue_other_process, args=(self.path, started, release))
        process.start()
        try:
            self.assertTrue(started.wait(10))
            self.assertEqual(memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)["status"], "pending")
            self.assertTrue(memory.wait(self.path, 2))
            self.qualify.assert_not_called()
        finally:
            release.set()
            process.join(12)
        self.assertEqual(process.exitcode, 0)
        self.assertEqual(memory.lookup(self.path, FRAME, CUE), "GT")

    def test_interrupted_publication_reuses_durable_teacher_work(self):
        with patch.object(memory, "_publish", side_effect=OSError("publication interrupted")):
            memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)
            self.assertTrue(memory.wait(self.path))
        self.assertEqual(memory.stats(self.path)["pending"], 1)
        self.assertEqual(memory.receipt(self.path, FRAME, CUE)["status"], "awaiting_publication")
        self.assertIsNone(memory.lookup(self.path, FRAME, CUE))
        self.assertEqual(memory.resume(self.path, self.qualify), 1)
        self.assertTrue(memory.wait(self.path))
        self.assertEqual(memory.lookup(self.path, FRAME, CUE), "GT")
        self.assertEqual(memory.stats(self.path)["errors"], {})
        self.qualify.assert_called_once_with(OBS)

    def test_low_memory_preserves_observation_for_recovery(self):
        with patch.object(memory, "guarded_training", side_effect=LowMemoryError("10% reserve")):
            memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)
            self.assertTrue(memory.wait(self.path))
        self.qualify.assert_not_called()
        self.assertEqual(memory.stats(self.path)["pending"], 1)
        self.assertIn("LowMemoryError", str(memory.stats(self.path)["errors"]))
        memory.resume(self.path, self.qualify)
        self.assertTrue(memory.wait(self.path))
        self.assertEqual(memory.lookup(self.path, FRAME, CUE), "GT")

    def native_server(self, handler):
        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                handler(self, payload)

        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Endpoint))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        self.enterContext(patch.dict(os.environ, {"ANPM_NATIVE_URL": f"http://127.0.0.1:{server.server_port}"}))

    def test_latched_low_ram_disconnects_blocked_native_client_before_first_token(self):
        received, disconnected = threading.Event(), threading.Event()
        def headroom():
            if received.is_set():
                received.clear()  # A transient crossing still cancels the blocking request.
                raise LowMemoryError("WSL reached the 10% reserve")
            return {}
        def silent_server(endpoint, payload):
            received.set()
            endpoint.connection.settimeout(5)
            if endpoint.connection.recv(1) == b"":
                disconnected.set()

        self.native_server(silent_server)
        self.assertIsNone(memory.current_worker_guard())
        with (patch.object(memory, "guarded_training", moc_ram_guard.guarded_training),
              patch.object(moc_ram_guard, "require_headroom", side_effect=headroom)):
            memory.enqueue(self.path, FRAME, CUE, OBS, lambda obs: learning.ask_probe("conditional"))
            self.assertTrue(memory.wait(self.path, 4))
            self.assertTrue(disconnected.wait(1))
        stats = memory.stats(self.path)
        self.assertEqual((stats["pending"], stats["admitted"], stats["rejected"]), (1, 0, 0))
        self.assertEqual(next(iter(stats["errors"].values()))["error"], "LowMemoryError")

    def test_isolated_control_preserves_decoding_settings_and_returned_counters(self):
        requests = []
        def respond(endpoint, payload):
            requests.append(payload)
            response = {"choices": [{"message": {"content": "[1,1,0]"}}],
                        "__verbose": {"tokens": [101,202], "stop_type": "eos"},
                        "anpm": {"request_id": payload["anpm_request_id"], "route": "inkling",
                                 "prompt_ids": [1,2,3], "prompt_rows": 3, "decode_rows": 2,
                                 "before": 0, "after": 5, "lookup_us": 0, "record_us": 0}}
            endpoint.send_response(200)
            endpoint.end_headers()
            endpoint.wfile.write(json.dumps(response).encode())

        self.native_server(respond)
        result = ask_control("compare", "fixed system framing", guard=Mock(error=None))
        self.assertEqual(result["id"], requests[0]["anpm_request_id"])
        self.assertEqual((result["mode"], result["route"], result["answer"], result["finish_reason"]),
                         ("control", "inkling", "[1,1,0]", "eos"))
        self.assertEqual((result["prompt_rows"], result["decode_rows"]), (3, 2))
        self.assertEqual((requests[0]["seed"], requests[0]["temperature"], requests[0]["cache_prompt"]),
                         (42, 0, False))
        self.assertEqual(requests[0]["messages"][0]["content"], "fixed system framing")

    def test_corrupt_decision_index_defers(self):
        memory.enqueue(self.path, FRAME, CUE, OBS, self.qualify)
        self.assertTrue(memory.wait(self.path))
        idx = memory._directory(self.path) / "bindings.bin"
        raw = bytearray(idx.read_bytes())
        raw[-33] = 4
        idx.write_bytes(raw)
        self.assertIsNone(memory.lookup(self.path, FRAME, CUE))
