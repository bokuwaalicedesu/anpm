"""Exercise the actual loopback executable, plus the desktop launch adapter."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import fcntl
from time import monotonic, sleep
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from moc_native_portable import portable_library_path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/experiments/2026-12-13-topic-distillation/phase2/fix/after-store"
KEY = "kelvo-repair-fresh-transfer"
JOB = SOURCE / "example-induction-v1/jobs" / KEY
QUESTION = "How much do 3 velnits cost at $0.25 per item?"
RECEIPT = dict(id="fixture-001", teacher_identity=dict(adapter="submitted", model="fixture"),
               finish_reason="eos")
LINE = dict(lesson_id="line-001", capability="line_subtotal", proposal={
    "implementation": "def extend(a,b):\n return a*b"}, receipt=RECEIPT, expected_generation=0)


@contextmanager
def serve(store, host="cli"):
    if host == "binding":
        from moc_portable_server import create_server
        with create_server(store, port=0) as srv:
            yield srv.server_port
        return
    exe = portable_library_path().with_name("anpm-portable-server")
    with subprocess.Popen([str(exe), "--store", str(store), "--port", "0"], stdout=subprocess.PIPE,
                          text=True) as proc:
        try:
            yield json.loads(proc.stdout.readline())["port"]
        finally:
            proc.terminate()
            proc.wait(timeout=8)


def request(port, path, body=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.request("GET" if body is None else "POST", "/v1/"+path,
                           None if body is None else json.dumps(body),
                           {"Content-Type":"application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def inspect_hosts():
    logs = {}
    for host in ("cli", "binding"):
        with TemporaryDirectory() as folder:
            source = shutil.copytree(SOURCE, Path(folder)/"donor")
            source_request = json.loads((JOB/"request.json").read_text())
            with serve(source, host) as port:
                summary = {}
                state, desc = request(port, "describe")
                summary["describe"] = [state, len(desc["example_induction"]["concepts"])]
                for path, body in [
                        ("lessons/"+KEY, None),
                        ("discover", {k: source_request[k] for k in ("lesson_id", "lesson")}),
                        ("discover/"+KEY+"/evidence",None),
                        ("ask",dict(prompt=QUESTION)),
                        ("discover/wording",dict(lesson_id="invalid",graph_id="bad",prompts=[]))]:
                    code, result = request(port,path,body)
                    summary[path] = dict(code=code,status=result.get("status"),
                                         answer=result.get("answer"), outputs=result.get("outputs"),
                                         reason=result.get("error",result.get("reason")))
                    if path.endswith("/evidence") and code==200:
                        summary[path]["packet_sha256"] = result.get("sha256")
                logs[host] = summary
    return logs


class NativeTeachingHostTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ANPM_TEACHING_SERVER_TOKEN="",
                                    ANPM_TEACHER_ADAPTER="disconnected", ANPM_AUTO_SLEEP="off"))
        self.folder = Path(self.enterContext(TemporaryDirectory()))

    def test_hook_equivalence(self):
        traces=inspect_hosts()
        self.assertEqual(traces["cli"],traces["binding"])
        self.assertEqual(traces["cli"]["discover"]["status"],"admitted")
        self.assertEqual(traces["cli"]["ask"]["outputs"],{"subtotal_cents":625,"quantity":25})

    def test_blocked_discovery_does_not_serialize_published_queries(self):
        # The CLI uses its own C++ hook policy. Stall the job before any
        # publication and prove that a reader can finish before it resumes.
        source = shutil.copytree(SOURCE, self.folder / "concurrent")
        job = source / "example-induction-v1/jobs" / KEY
        saved = json.loads((job / "request.json").read_bytes())
        body = {k: saved[k] for k in ("lesson_id", "lesson")}
        with serve(source) as port, ThreadPoolExecutor(max_workers=2) as workers:
            with (job / "job.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                discovery = workers.submit(request, port, "discover", body)
                locks = Path("/proc/locks")
                deadline = monotonic() + 3
                token = ":" + str(os.fstat(lock.fileno()).st_ino) + " "
                while not any("->" in line and token in line for line in locks.read_text().splitlines()):
                    self.assertLess(monotonic(), deadline, "Discovery did not wait on the held lesson")
                    sleep(0.01)
                answer = workers.submit(request, port, "ask", {"prompt": QUESTION})
                code, result = answer.result(timeout=2)
                self.assertEqual((code, result.get("outputs")), (200, {"quantity": 25, "subtotal_cents": 625}))
                self.assertFalse(discovery.done())
            self.assertEqual(discovery.result(timeout=3)[0], 200)

    def test_replay_historical_wording_checks_unchanged_queries(self):
        study = ROOT / "docs/experiments"
        source = study / "2026-12-13-example-induction/repair/relocation/reopened"
        store = shutil.copytree(source, self.folder / "replay")
        archive = study / "2026-12-13-topic-distillation/wording/wording-induction-v1"
        dest = shutil.copytree(archive, store / archive.name)
        job = dest / "jobs/tessel-wording-01"
        raw = json.loads((job / "request.json").read_text())
        body = {k: raw[k] for k in ("lesson_id", "graph_id", "prompts")}
        self.assertTrue((job / "result.json").is_file())  # triggers existing-only mode
        with patch.dict(os.environ, ANPM_TEACHER_ADAPTER="native", ANPM_NATIVE_URL="http://127.0.0.1:18769"):
            with serve(store) as port:
                code, result = request(port, "discover/wording", body)
                self.assertEqual((code, result.get("status")), (200, "qualified"), result)
                self.assertEqual(len(result["accepted"]), 3)
                prompt = "I’m buying 6 tessels. Each loose item costs $2.10. What will I pay?"
                run = request(port, "ask", dict(prompt=prompt))[1]
                self.assertEqual((run["outputs"], run["teacher_calls"]),
                                 ({"quantity": 42, "subtotal_cents": 8820}, 0))
                active = dest / "active.json"
                before = active.read_bytes()
                path = job / "variants-0-query.json"
                original = json.loads(path.read_text())
                original["messages"][1]["content"] += " "
                path.write_text(json.dumps(original))
                self.assertEqual(request(port, "discover/wording", body)[0], 400)
                self.assertEqual(active.read_bytes(), before)
                self.assertEqual(request(port, "discover/wording", {**body, "replay_evidence": "/"})[0], 400)

    def test_offline_transfer_and_transaction(self):
        donor=shutil.copytree(SOURCE,self.folder/"donor")
        destination=self.folder/"receiver"
        with serve(donor) as port:
            code, packet=request(port,"discover/"+KEY+"/evidence")
            self.assertEqual(code,200)
        with serve(destination) as port:
            self.assertEqual(request(port,"describe")[1]["generation"],0)
            status,first=request(port,"lessons",LINE)
            self.assertEqual((status,first["status"],first["receipt_origin"]),
                             (200,"admitted","client_asserted"))
            self.assertEqual(request(port,"lessons",LINE)[1],first)
            self.assertEqual(request(port,"lessons",{**LINE,"unexpected":1})[0],400)
            self.assertEqual(request(port,"lessons",{**LINE,"receipt":{}})[0],400)
            self.assertEqual(request(port,"lessons",{**LINE,"receipt":{**RECEIPT,"id":"changed"}})[0],400)
            self.assertEqual(request(port,"lessons/line-001")[1]["status"],"admitted")
            self.assertEqual(request(port,"discover/import",{**packet,"broken":1})[0],400)
            self.assertEqual(request(port,"discover",{"lesson_id":KEY,"lesson":{"teacher_identity":{}}})[0],400)
            tax = dict(lesson_id="tax-001", capability="exclusive_tax", receipt={**RECEIPT,"id":"tax-01"},
                       proposal={"implementation":"def levy(a,b):\n tax=(a*b+5000)//10000\n return tax,a+tax"})
            code, stale=request(port,"lessons",{**tax,"lesson_id":"tax-old","expected_generation":0})
            self.assertEqual(stale["status"],"withheld")
            self.assertEqual(request(port,"lessons",tax)[1]["status"],"admitted")
            code,res=request(port,"discover/import",packet)
            self.assertEqual((code,res.get("status")),(200,"admitted"),res)
            self.assertEqual(request(port,"discover/import",packet)[1]["status"],"admitted")
            self.assertEqual(request(port,"discover",{"lesson_id":KEY,"lesson":"Changed observation"})[0],400)
        with serve(destination) as port:
            self.assertEqual(request(port,"lessons/"+KEY)[1]["status"],"admitted")
            answer=request(port,"ask",dict(prompt=QUESTION))[1]
            self.assertEqual((answer["outputs"],answer["teacher_calls"]),({"quantity":25,"subtotal_cents":625},0))
            for prompt in ("How much do 3 velnits cost at $0.25 per velnit?",
                           "What is the total for 3 velnits at $0.25 each with 3% sales tax?",
                           "Describe the sky."):
                result=request(port,"ask",dict(prompt=prompt))[1]
                self.assertEqual((result["status"],result["teacher_calls"]),("deferred",0))


if __name__ == "__main__":
    if sys.argv[1:] == ["--observe"]:
        with patch.dict(os.environ,ANPM_TEACHING_SERVER_TOKEN="",ANPM_AUTO_SLEEP="off",
                        ANPM_TEACHER_ADAPTER="disconnected"):
            print(json.dumps(inspect_hosts(), indent=2))
    else:
        unittest.main()
