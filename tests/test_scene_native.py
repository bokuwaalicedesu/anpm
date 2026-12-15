"""Exercise the native scene CLI with a loopback teacher and throwaway stores.

Run the renderer cases under the same fail-closed service boundary as the
desktop by setting ANPM_TEST_SCENE_RENDER=1. No running teacher is involved.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_native_grounded import grounded_library_path

BIN = Path(os.getenv("ANPM_TEST_SCENE_EXE", grounded_library_path().with_name("anpm-scene")))
HOUSE = ROOT / "docs/experiments/2026-12-13-conversational-recolor"
STUDIO = ROOT / "docs/experiments/2026-12-12-scene-rendering/studio-anpm-enabled"
render = unittest.skipUnless(os.getenv("ANPM_TEST_SCENE_RENDER") == "1",
                             "explicitly enable the isolated Chromium tests")


class Observer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_json({"default_generation_settings": {"n_ctx": 4096}})

    def send_json(self, data):
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/apply-template":
            return self.send_json({"prompt": "fixture template"})
        if self.path == "/tokenize":
            return self.send_json({"tokens": list(range(300))})
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        self.server.calls.append(body)
        n = len(self.server.calls)
        answer = self.server.answers[n - 1] if n <= len(self.server.answers) else "UNCLEAR"
        self.send_json(dict(
            model="anpm-inkling-2-mini",
            choices=[dict(message=dict(role="assistant", content=answer))],
            anpm=dict(request_id=body["anpm_request_id"], route="inkling",
                      prompt_ids=[10, 11, 12], prompt_rows=3, decode_rows=2, before=0, after=0,
                      lookup_us=12, record_us=0),
            __verbose=dict(tokens=[40, 8], stop_type="eos", prompt="rendered",
                           timings={"predicted_n": 2})))


@unittest.skipUnless(BIN.is_file(), "build anpm-scene before native CLI tests")
class NativeSceneTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.store = self.home / "pathways"
        self.env = dict(os.environ, ANPM_NATIVE_URL="http://127.0.0.1:1", ANPM_TEACHER_ADAPTER="native",
                        XDG_STATE_HOME=str(self.home / "state"), ANPM_CHECKPOINT_DIR=str(self.store))
        # A Python compatibility path would fail immediately. Only this test
        # harness runs in Python. The binary and subprocesses inherit no working
        # Python runtime or import path.
        self.env.update(PYTHONHOME=str(self.home / "no-python"), PYTHONPATH="",
                        PATH=str(self.home / "no-interpreters"))


    def run_scene(self, *args, expected=0):
        run = subprocess.run([str(BIN), *map(str, args)], env=self.env, capture_output=True, text=True, timeout=80)
        self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
        return run

    def ask(self, name, prompt, *args, mode="anpm-only", expected=0, cid="test"):
        assets = self.home / name
        self.run_scene("--mode", mode, "--prompt", prompt, "--conversation-id", cid,
                       "--out", assets, *args, expected=expected)
        return json.loads((assets / "inference.json").read_text())

    def mock(self, answers):
        server = HTTPServer(("127.0.0.1", 0), Observer)
        self.addCleanup(server.server_close)
        server.calls = []
        server.answers = answers
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.env["ANPM_NATIVE_URL"] = f"http://127.0.0.1:{server.server_port}"
        return server

    def test_empty_store_offline_and_exclusive_output(self):
        self.run_scene("--check")
        receipt = self.ask("first", "Generate a red house", expected=2)
        self.assertEqual(receipt["engine_route"], "deferred")
        self.assertEqual(receipt["decode_positions"], 0)
        self.ask("first", "Generate a blue house", expected=1)
        self.assertEqual((self.home / "first/prompt.txt").read_text(), "Generate a red house")
        self.ask("missing", "Make it blue.", expected=2)
        self.assertFalse((self.home / "missing/scene.mjs").exists())

    def test_archive_compilation_is_not_needed_for_a_hit(self):
        shutil.copytree(HOUSE / "final-store", self.store)
        receipt = self.ask("hit", "Generate a red house", "--source-only")
        self.assertEqual(receipt["engine_route"], "moc")
        self.assertTrue(receipt["scene"]["graph_id"])
        self.assertEqual(receipt["decode_positions"], 0)

    @render
    def test_jail_and_reconstruction(self):
        self.run_scene("--self-test")
        out = self.home / "studio"
        self.run_scene("--verify-module", STUDIO / "scene.mjs", "--out", out)
        info = json.loads((out / "verification.json").read_text())
        self.assertEqual((info["nodes"], info["graph_bytes"]), (51, 788))
        self.assertEqual((out / "scene.png").read_bytes(), (out / "reconstructed/scene.png").read_bytes())
        report = json.loads((out / "renderer.json").read_text())
        self.assertEqual((report["width"], report["height"], report["backend"]), (1024, 768, "software"))
        self.assertFalse(report["sandbox"]["gpu_device_access"])
        self.assertEqual(report["sandbox"]["memory_max_bytes"], 1 << 30)

    @render
    def test_house_revision_and_tamper(self):
        shutil.copytree(HOUSE / "final-store", self.store)
        red = self.ask("red", "Generate a red house")
        old = self.home / "red"
        args = ("--parent-run", old)
        blue = self.ask("blue", "Make it blue.", *args)
        self.assertNotEqual(red["scene_revision"]["png_sha256"], blue["scene_revision"]["png_sha256"])
        self.assertEqual(blue["scene_revision"]["parent"], red["scene_revision"]["revision_id"])
        self.assertEqual(blue["decode_positions"], 0)
        self.assertEqual(len(blue["scene_revision"]["overrides"]), 1)
        self.ask("session", "Make it blue.", *args, expected=2, cid="wrong")
        self.ask("wrong", "Paint the roof red.", *args, expected=2)
        (old / "scene.png").write_bytes(b"corrupt")
        self.ask("mutated", "Make it blue.", *args, expected=2)

    @render
    def test_generated_lesson_and_offline_edit(self):
        teacher = self.mock([(HOUSE / "final/teacher-red/scene.mjs").read_text(), "M14", "0xc0392b"])
        user = "Generate a red house"
        receipt = self.ask("red", user, mode="anpm-enabled")
        learning = json.loads((self.home / "red/learning.json").read_text())
        self.assertEqual(learning["decision"], "admitted", learning)
        self.assertEqual(learning["scene_connection"]["decision"], "verified", learning)
        self.assertEqual(len(teacher.calls), 3)
        self.assertEqual(receipt["router_feedback"]["decision"], "queued", receipt.get("router_feedback"))
        self.env["ANPM_NATIVE_URL"] = "http://127.0.0.1:1"
        blue = self.ask("blue", "Make it blue.", "--parent-run", self.home / "red")
        self.assertEqual(blue["scene"]["graph_id"], learning["graph_id"])
        self.assertEqual(blue["prompt_positions"], 0)
        self.assertEqual(len(teacher.calls), 3)
        self.assertEqual(self.ask("repeat", user, "--source-only")["engine_route"], "moc")

    @render
    def test_failures_do_not_install_graphs(self):
        bad = self.home / "broken.mjs"
        bad.write_text('export function createScene(THREE){throw new Error("controlled scene failure")}')
        self.run_scene("--verify-module", bad, "--out", self.home / "bad", expected=1)
        report = json.loads((self.home / "bad/renderer.json").read_text())
        self.assertFalse(report["ok"])
        self.assertFalse((self.home / "bad/scene.png").exists())
        self.assertFalse(self.store.exists())


    @render
    def test_teacher_assisted_preservation_is_queued_before_promotion(self):
        study = ROOT / "docs/experiments/2026-12-13-preserved-scene-edits"
        shutil.copytree(study / "teaching/clean-verified/store", self.store,
                        ignore=shutil.ignore_patterns("router-teaching-v1"))
        queue = self.store / "router-teaching-v1"
        queue.mkdir()
        shutil.copyfile(study / "teaching/attempt-3/before-model.bin", queue / "model.bin")
        self.env["ANPM_ROUTER_TEACHING"] = "manual"
        fixture = study / "panel/trained/original/after/0/parent"
        cid = json.loads((fixture / "inference.json").read_text())["scene_revision"]["conversation_id"]
        server = self.mock(["PAINT ring KEEP sphere", "PRESERVE"])
        prompt = "Make the ring navy. Leave the sphere just as it is."
        self.ask("offline", prompt, "--parent-run", fixture, cid=cid, expected=2)
        self.assertFalse(server.calls)
        result = self.ask("online", prompt, "--parent-run", fixture, cid=cid, mode="anpm-enabled")
        self.assertEqual(result["engine_route"], "hybrid")
        self.assertEqual(result["decode_positions"], 4)
        self.assertEqual(result["router_feedback"]["decision"], "queued")
        self.assertEqual(len(server.calls), 2)
        self.assertEqual((self.home / "online/scene.png").read_bytes(),
                         (fixture.parent / "protect/scene.png").read_bytes())
        self.ask("not-admitted", prompt, "--parent-run", fixture, cid=cid, expected=2)
        self.assertEqual(len(server.calls), 2)

    @render
    @unittest.skipUnless(os.getenv("ANPM_TEST_SCENE_PANEL"), "provide frozen checkpoint corpus")
    def test_eight_frozen_edits_and_twelve_controls(self):
        study = ROOT / "docs/experiments/2026-12-13-preserved-scene-edits/panel"
        arm = study / "trained/original/after"
        cases = json.loads((study / "panel.json").read_text())
        shutil.copytree(os.environ["ANPM_TEST_SCENE_PANEL"], self.store,
                        ignore=shutil.ignore_patterns("router-teaching-v1"))
        queue = self.store / "router-teaching-v1"
        queue.mkdir()
        shutil.copyfile(arm / "model.bin", queue / "model.bin")
        self.env["ANPM_ROUTER_TEACHING"] = "manual"
        for index in range(2):
            parent = arm / str(index) / "parent"
            chat = json.loads((parent / "inference.json").read_text())["scene_revision"]["conversation_id"]
            for group in ("edits", "controls"):
                for name, prompt, *_ in cases[group]:
                    with self.subTest(source=index, case=name):
                        run = f"{index}-{name}"
                        data = self.ask(run, prompt, "--parent-run", parent, cid="other" if name == "wrong_chat" else chat,
                                        expected=0 if group == "edits" else 2)
                        self.assertEqual((data["prompt_positions"], data["decode_positions"]), (0, 0))
                        if group == "edits":
                            self.assertEqual(data["engine_route"], "moc")
                            for filename in ("scene.mjs", "scene.png"):
                                self.assertEqual((self.home / run / filename).read_bytes(),
                                                 (parent.parent / name / filename).read_bytes())
                        else:
                            self.assertFalse((self.home / run / "scene.png").exists())

    @render
    def test_teacher_control_bypasses_store(self):
        server = self.mock([(STUDIO / "scene.mjs").read_text()])
        result = self.ask("control", "Make a studio still life.", mode="inkling-only")
        self.assertEqual(result["route"], "Inkling only")
        self.assertEqual(len(server.calls), 1)
        self.assertFalse(self.store.exists())
        self.assertFalse((self.home / "control/learning.json").exists())
        self.assertFalse(result["scene_revision"]["graph_id"])

    def test_claimed_service_must_match_the_real_cgroup(self):
        self.env["ANPM_SCENE_CONTAINER"] = "anpm-scene-not-the-real-unit"
        failure = self.run_scene("--self-test", expected=1)
        self.assertIn("unexpected render service", failure.stderr)

    @render
    def test_uniform_background_is_rejected(self):
        bad = self.home / "uniform.mjs"
        bad.write_text("export function createScene(THREE){const scene=new THREE.Scene();"
                       "scene.background=new THREE.Color(0xff00ff);"
                       "const camera=new THREE.PerspectiveCamera(45,4/3,0.1,100);"
                       "camera.position.z=10;const m=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),"
                       "new THREE.MeshBasicMaterial({color:0xff00ff}));scene.add(m);"
                       "return {scene,camera}}")
        self.run_scene("--verify-module", bad, "--out", self.home / "bad", expected=1)
        report = json.loads((self.home / "bad/renderer.json").read_text())
        self.assertFalse(report["ok"])
        self.assertTrue(report["pixels"]["uniform"])
        self.assertFalse((self.home / "bad/scene.png").exists())

if __name__ == "__main__":
    unittest.main()
