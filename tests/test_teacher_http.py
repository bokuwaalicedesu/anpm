import json
import os
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import moc_connected_teacher as teacher
from moc_router_cycle import _nomination, _teacher_data
from moc_router_unanswered import completion_issue

SCHEMA={"type":"object","properties":{"code":{"type":"string"}},"additionalProperties":False,"required":["code"]}


@contextmanager
def endpoint(serve):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw=self.rfile.read(int(self.headers["Content-Length"]))
            try:
                serve(self,json.loads(raw))
            except (ConnectionResetError,BrokenPipeError):
                pass
        def log_message(self,*args):
            pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    t=threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    try:
        with patch.dict(os.environ,ANPM_TEACHER_ADAPTER="http", ANPM_TEACHER_MODEL="teacher-1",
                        ANPM_TEACHER_URL=f"http://127.0.0.1:{server.server_port}/v1",
                        ANPM_TEACHER_TIMEOUT_S="2", ANPM_TEACHER_HTTP_GRAMMAR="off",ANPM_TEACHER_HTTP_STRUCTURED="json_schema"):
            yield
    finally:
        server.shutdown()
        server.server_close()
        t.join()


def packet(answer='{"code":"x"}', **changes):
    return {"id":"chat-1","model":"teacher-1",
            "choices":[{"message":{"role":"assistant","content":answer},"finish_reason":"stop"}],**changes}


def send(h,data,code=200):
    h.send_response(code)
    h.end_headers()
    h.wfile.write(json.dumps(data).encode())


class HTTPTeacherTests(unittest.TestCase):
    def test_source_identity_secret_handling_schema_and_absent_usage(self):
        captured=[]
        def receive(h,body):
            captured.append((h.path,h.headers.get("Authorization"),body))
            send(h,packet())
        with endpoint(receive),patch.dict(os.environ,ANPM_TEACHER_API_KEY="local-sentinel-private"):
            identity=teacher.teacher_configuration()
            result=teacher.request_teacher([{"role":"user","content":"Return a code."}],response_schema=SCHEMA)
            self.assertEqual(identity,result["teacher_identity"])
            self.assertNotIn("local-sentinel-private",json.dumps(result))
            self.assertEqual(captured[0][:2],("/v1/chat/completions","Bearer local-sentinel-private"))
            self.assertEqual(captured[0][2]["response_format"]["json_schema"]["schema"],SCHEMA)
            self.assertEqual(result["usage"],{"kind":"unavailable","input":None,"output":None,"total":None})
            self.assertEqual(result["structured"],{"code":"x"})
            self.assertIsNone(result["prompt_rows"])
            self.assertIsNone(completion_issue(result))
            self.assertEqual(_teacher_data(result)["teacher_identity"],identity)

    def test_only_well_formed_assistant_output_and_matching_model_can_complete(self):
        seq=iter((packet(model="switched"),packet('{"code":"a","code":"b"}'),packet('{"code":4}'),
                  packet('{"code":"ok","extra":1}'),packet(usage={"prompt_tokens":True}),
                  packet(choices=[{"message":{"role":"assistant","content":"{}"},"finish_reason":"length"}]),
                  packet(choices=[{"message":{"role":"assistant","content":"{}","tool_calls":[{}]},"finish_reason":"stop"}])))
        with endpoint(lambda h,b:send(h,next(seq))):
            for _ in range(7):
                with self.assertRaises(ValueError):
                    teacher.request_teacher([{"role":"user","content":"JSON"}],response_schema=SCHEMA)

    def test_provider_usage_and_unavailable_grammar_and_plain_text_validation(self):
        seen=[]
        def receive(h,body):
            seen.append(body)
            send(h,packet("yes",usage={"prompt_tokens":18,"completion_tokens":3,"total_tokens":21}))
        with endpoint(receive):
            result=teacher.request_teacher([{"role":"user","content":"Answer?"}],choices=["yes","no"])
            self.assertEqual(result["usage"],{"kind":"provider_tokens","input":18,"output":3,"total":21})
            self.assertIsNone(result["decode_rows"])
            with self.assertRaisesRegex(ValueError,"grammar"):
                teacher.complete([{"role":"user","content":"Answer?"}],max_tokens=10,grammar="root ::= [0-9]+")
            with self.assertRaisesRegex(ValueError,"outside"):
                teacher.request_teacher([{"role":"user","content":"Answer?"}],choices=["left","right"])
            with patch.dict(os.environ,ANPM_TEACHER_HTTP_STRUCTURED="prompt"):
                with self.assertRaisesRegex(ValueError,"JSON"):
                    teacher.request_teacher([{"role":"user","content":"JSON"}],response_schema=SCHEMA)
                self.assertNotIn("response_format",seen[-1])

    def test_ordinary_unrecognized_request_queues_http_evidence_without_native_counts(self):
        from moc_client import ask_moc
        from moc_ram import RamAdmissions
        with endpoint(lambda h,b:send(h,packet("I need the puzzle pieces."))), TemporaryDirectory() as directory, patch.dict(
                os.environ, ANPM_ROUTER_TEACHING="manual",ANPM_SLEEP_GENERATIONS="off"):
            db=RamAdmissions(Path(directory)/"store")
            result=ask_moc("Can we sort the pieces of my star-shaped puzzle?",admissions_path=db,save=False)
            self.assertEqual(result["route"],"teacher")
            self.assertEqual(result["router_feedback"]["decision"],"queued")
            work=result["router_feedback"]["id"]
            job=json.loads((db.path/"router-teaching-v1"/"pending"/(work+".json")).read_bytes())
            self.assertEqual(job["teacher_identity"],teacher.teacher_configuration())
            self.assertEqual(job["usage"]["kind"],"unavailable")
            self.assertIsNone(job["prompt_positions"])

    def test_worker_cannot_change_endpoint_under_same_model_id(self):
        with endpoint(lambda h,b:send(h,packet("yes"))):
            original=teacher.request_teacher([{"role":"user","content":"first"}],choices=["yes","no"])
        with endpoint(lambda h,b:send(h,packet("yes"))), TemporaryDirectory() as directory:
            root=Path(directory)
            item={"id":"probe","teacher_provider":"teacher-1","teacher_identity":original["teacher_identity"]}
            with self.assertRaisesRegex(ValueError,"identity"):
                _nomination(root,item,"next?",["yes","no"],lambda q,l:teacher.request_teacher(
                    [{"role":"user","content":q}],choices=l),lambda:None,[])
            self.assertFalse(list(root.rglob("*.json")))

    def test_no_redirect_or_error_body_and_no_credential_echo(self):
        statuses=iter((307,500,200))
        def receive(h,body):
            s=next(statuses)
            if s==307:
                h.send_response(307)
                h.send_header("Location","http://127.0.0.1:1/unexpected")
                h.end_headers()
                return
            send(h,packet("example-secret-key"),s)
        with endpoint(receive),patch.dict(os.environ,ANPM_TEACHER_API_KEY="example-secret-key"):
            for expected in ("307","500","credential"):
                with self.assertRaisesRegex((RuntimeError,ValueError),expected) as c:
                    teacher.request_teacher([{"role":"user","content":"test"}])
                self.assertNotIn("example-secret-key",str(c.exception))

    def test_steady_trickle_cannot_extend_total_timeout(self):
        def receive(h,body):
            h.send_response(200)
            h.end_headers()
            for _ in range(90):
                h.wfile.write(b" ")
                h.wfile.flush()
                time.sleep(.025)
        with endpoint(receive),patch.dict(os.environ,ANPM_TEACHER_TIMEOUT_S=".13"):
            start=time.monotonic()
            with self.assertRaisesRegex(RuntimeError,"timed out"):
                teacher.request_teacher([{"role":"user","content":"test"}])
            self.assertLess(time.monotonic()-start,.8)

    def test_remote_cleartext_and_nonlocal_schema_references_rejected_locally(self):
        with patch.dict(os.environ,ANPM_TEACHER_ADAPTER="http",ANPM_TEACHER_URL="http://teacher.invalid/v1",
                        ANPM_TEACHER_MODEL="teacher-1"):
            with self.assertRaisesRegex(ValueError,"HTTPS"):
                teacher.teacher_configuration()
        with self.assertRaisesRegex(ValueError,"local"):
            teacher.validate_structured({},{"$ref":"https://invalid/schema.json"})
        with self.assertRaisesRegex(ValueError,"finite"):
            teacher.validate_structured(float("inf"),{"type":"number"})
