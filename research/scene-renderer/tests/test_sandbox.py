"""Linux namespace and process lifecycle regression probes for the installed renderer."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest


MODULE = Path(__file__).resolve().parents[1]


def launch(*args, body=None):
    run = subprocess.run([sys.executable, str(MODULE/"sandbox.py"), *args],
                         input=body, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=dict(os.environ, ANPM_TEST_CREDENTIAL="caller-only-marker"), timeout=35)
    return run.returncode, json.loads(run.stdout)


class RendererIsolation(unittest.TestCase):
    def test_private_root_network_and_cgroup(self):
        code, result = launch("--self-test")
        self.assertEqual(code,0,result)
        checks = result["report"]["checks"]
        self.assertTrue(checks["inherited_secret_absent"])
        self.assertEqual(checks["effective_capabilities"],0)
        self.assertEqual(checks["pid"],1)
        self.assertEqual(checks["cgroup"]["memory.swap.max"],0)
        self.assertIn("VSOCK", checks["rejected_socket_families"])

    def test_invalid_job_is_rejected_before_launch(self):
        code, result = launch(body="[]")
        self.assertNotEqual(code,0)
        self.assertNotIn("service",result["report"])

    def test_launcher_cancellation_reaps_service(self):
        group=Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")
        before=set(group.glob("anpm-scene-*.service"))
        with TemporaryDirectory() as folder:
            root=Path(folder)
            scene=root/"pending.mjs"
            scene.write_text("export function createScene() { for (;;) {} }")
            proc=subprocess.Popen([sys.executable,str(MODULE/"sandbox.py"),"--scene",str(scene),
                                   "--out",str(root),"--timeout","15"],
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                end=time.monotonic()+6
                fresh=set()
                while not fresh and time.monotonic()<end and proc.poll() is None:
                    fresh=set(group.glob("anpm-scene-*.service"))-before
                    time.sleep(.05)
                self.assertEqual(len(fresh),1)
                proc.terminate()
                stdout,stderr=proc.communicate(timeout=8)
                self.assertNotEqual(proc.returncode,0,stderr)
                self.assertEqual(json.loads(stdout)["report"]["status"],"cancelled")
                self.assertFalse(any(entry.exists() for entry in fresh))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_wall_deadline_removes_job_and_children(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            scene = root/"busy.mjs"
            scene.write_text("export function createScene() { for (;;) {} }")
            started=time.monotonic()
            code, _ = launch("--scene",str(scene),"--out",str(root),"--timeout","2")
            report=json.loads((root/"renderer.json").read_bytes())
            self.assertNotEqual(code,0,report)
            self.assertEqual(report["status"],"sandbox_error")
            self.assertGreater(time.monotonic()-started,1.)
            self.assertLess(time.monotonic()-started,10.)
            self.assertFalse((root/"scene.png").exists())
            self.assertRegex(report["service"],r"^anpm-scene-[a-f0-9]{32}$")
            state=subprocess.run(["systemctl","--user","is-active",report["service"]+".service"],
                                  text=True,capture_output=True)
            self.assertNotEqual(state.returncode,0)
            group=Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")
            self.assertFalse((group/(report["service"]+".service")).exists())


if __name__ == "__main__":
    unittest.main()
