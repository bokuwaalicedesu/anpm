"""Loopback-only HTTP access to ANPM's local lesson verifier and teacher-free answering."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import socket
from threading import BoundedSemaphore, Lock, Timer

from moc_portable_answers import offline_answer
from moc_portable_teaching import describe, get_result, submit_lesson
from moc_teacher_http import strict_json

MAX_BYTES=192*1024
LESSON=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")
CAPABILITY=re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


class RequestError(Exception):
    def __init__(self,status,message):
        self.status=status
        super().__init__(message)


def _required_keys(body,needed,optional=()):
    if not isinstance(body,dict) or set(body)-set(needed)-set(optional) or not set(needed)<=body.keys():
        raise RequestError(400,"Incorrect JSON request fields")


class Handler(BaseHTTPRequestHandler):
    server_version="ANPM-local-teaching/1"
    sys_version=""
    # Closing after each reply also prevents body/pipeline ambiguities on rejected requests.
    protocol_version="HTTP/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(15)
        # Bound total request reading as well as socket inactivity. The verifier may
        # then take its own time and write its result after the read side is closed.
        def stop_reading():
            try:
                self.connection.shutdown(socket.SHUT_RD)
            except OSError:
                pass
        self.read_deadline=Timer(15,stop_reading)
        self.read_deadline.daemon=True
        self.read_deadline.start()

    def finish(self):
        self.read_deadline.cancel()
        super().finish()

    def send_error(self,code,message=None,explain=None):
        # The default HTML response echoes malformed input and unknown method names.
        self._reply(code,{"error":"Unsupported or malformed HTTP request"})

    def log_message(self,*args):
        # The URL, headers and submitted teaching evidence can include sensitive values.
        pass

    def _reply(self,code,result):
        data=json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
        if any(key and key in data for key in self.server.secrets):
            code,data=500,b'{"error":"Sensitive response suppressed"}'
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _authorize(self):
        hosts=self.headers.get_all("Host",[])
        if len(hosts)!=1 or hosts[0].lower() not in self.server.allowed_hosts:
            raise RequestError(403,"Unknown local authority")
        origin=self.headers.get_all("Origin",[])
        if origin and (len(origin)!=1 or origin[0].lower()!="http://"+hosts[0].lower()):
            raise RequestError(403,"Foreign browser origin denied")
        sites=self.headers.get_all("Sec-Fetch-Site",[])
        if sites and (len(sites)!=1 or sites[0] not in ("none","same-origin")):
            raise RequestError(403,"Cross-site browser request denied")
        if self.server.token:
            auth=self.headers.get_all("Authorization",[])
            if len(auth)!=1 or not hmac.compare_digest(auth[0].encode(),"Bearer ".encode()+self.server.token):
                raise RequestError(401,"Bearer credential required")

    def _body(self):
        if self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding"):
            raise RequestError(400,"Submit one unencoded JSON body with Content-Length")
        if self.headers.get_content_type()!="application/json" or len(self.headers.get_all("Content-Type",[]))!=1:
            raise RequestError(415,"Expected application/json")
        lengths=self.headers.get_all("Content-Length",[])
        if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,9}",lengths[0]):
            raise RequestError(411,"A single bounded Content-Length is required")
        size=int(lengths[0])
        if not 0<size<=MAX_BYTES:
            raise RequestError(413,"Teaching request exceeds the permitted body size")
        data=self.rfile.read(size)
        if len(data)!=size:
            raise RequestError(400,"Incomplete request body")
        try:
            body=strict_json(data)
        except ValueError:
            raise RequestError(400,"Malformed JSON") from None
        # Account for escaped JSON strings when screening for configured credentials.
        if any(k and k in json.dumps(body,ensure_ascii=False).encode() for k in self.server.secrets):
            raise RequestError(400,"Credentials do not belong in teaching evidence")
        return body

    def _handle(self):
        self._authorize()
        if self.command=="GET":
            if self.path=="/v1/describe":
                with self.server.state_lock:
                    info=describe(self.server.store)
                    from moc_induced_teaching import active_records
                learned=[{k:row[k] for k in ("id","aliases","input_port","output_port","domain")}
                         for row in active_records(self.server.store)]
                return 200,{**info,"operations":["describe","submit","discover","result","ask"],
                            "example_induction":{"concepts":learned,"domain":"bounded scalar count"}}
            if self.path.startswith("/v1/discover/") and self.path.endswith("/evidence"):
                key=self.path[len("/v1/discover/"):-len("/evidence")]
                if not LESSON.fullmatch(key):
                    raise RequestError(400,"Invalid discovery lesson")
                from moc_induced_transfer import export_evidence
                return 200,export_evidence(self.server.store,key)
            if self.path.startswith("/v1/lessons/"):
                key=self.path[len("/v1/lessons/"):]
                if not LESSON.fullmatch(key):
                    raise RequestError(400,"Invalid lesson identifier")
                with self.server.state_lock:
                    row=get_result(self.server.store,key)
                    if row["status"]=="unknown":
                        from moc_induced_teaching import discovery_status
                        row=discovery_status(self.server.store,key)
                return (404 if row["status"] in ("unknown","missing","not_found") else 200),row
            raise RequestError(404,"Unknown operation")
        if self.path not in ("/v1/ask","/v1/lessons","/v1/discover","/v1/discover/import","/v1/discover/wording"):
            raise RequestError(404,"Unknown operation")
        body=self._body()
        if self.path=="/v1/discover/wording":
            _required_keys(body,("lesson_id","graph_id","prompts"),("curriculum",))
            from moc_purchase_wording_teach import teach
            return 200,teach(self.server.store,**body)
        if self.path=="/v1/discover/import":
            from moc_induced_transfer import import_evidence
            from moc_portable_bundle import _no_transport_secrets
            _no_transport_secrets(body)
            return 200,import_evidence(self.server.store,body)
        if self.path=="/v1/discover":
            _required_keys(body,("lesson_id","lesson"))
            from moc_induced_teaching import discover
            return 200,discover(self.server.store,body["lesson_id"],body["lesson"])
        if self.path=="/v1/ask":
            _required_keys(body,("prompt",))
            if not isinstance(body["prompt"],str) or not 0<len(body["prompt"])<=8192:
                raise RequestError(400,"Expected a short text prompt")
            with self.server.state_lock:
                return 200,offline_answer(self.server.store,body["prompt"])
        _required_keys(body,("capability","lesson_id","proposal","receipt"),("expected_generation",))
        if not isinstance(body["capability"],str) or not CAPABILITY.fullmatch(body["capability"]):
            raise RequestError(400,"Invalid capability name")
        if not isinstance(body["lesson_id"],str) or not LESSON.fullmatch(body["lesson_id"]):
            raise RequestError(400,"Invalid lesson identifier")
        if not isinstance(body["proposal"],dict) or not isinstance(body["receipt"],dict):
            raise RequestError(400,"Proposal and receipt must be objects")
        # Shared verifiers consume an attested proposal and report; no teacher is contacted.
        from moc_portable_bundle import _no_transport_secrets
        _no_transport_secrets(body)
        with self.server.state_lock:
            row=submit_lesson(self.server.store,**body)
        status=409 if row.get("status")=="conflict" else 200
        return status,{**row,"receipt_origin":"client_asserted"}

    def _dispatch(self):
        try:
            code,result=self._handle()
        except RequestError as exc:
            code,result=exc.status,{"error":str(exc)}
        except (ValueError,KeyError,TypeError):
            code,result=400,{"error":"Invalid lesson, receipt, capability or generation"}
        except socket.timeout:
            code,result=408,{"error":"Request timed out"}
        except (OSError,RuntimeError):
            code,result=503,{"error":"Teaching store or verifier unavailable"}
        try:
            self._reply(code,result)
        except (OSError,RuntimeError):
            pass

    do_GET=_dispatch
    do_POST=_dispatch


def create_server(store, *, host="127.0.0.1", port=18871):
    address=ip_address(host)
    if not address.is_loopback:
        raise ValueError("The teaching service must bind to a numeric loopback address")
    class LocalServer(ThreadingHTTPServer):
        address_family=socket.AF_INET6 if address.version==6 else socket.AF_INET
        daemon_threads=True
        def process_request(self,request,addr):
            if not self.worker_slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request,addr)
            except Exception:
                self.worker_slots.release()
                raise

        def process_request_thread(self,request,addr):
            try:
                super().process_request_thread(request,addr)
            finally:
                self.worker_slots.release()
    server=LocalServer((str(address),port),Handler)
    server.worker_slots=BoundedSemaphore(8)
    server.state_lock=Lock()
    server.store=Path(store).expanduser().resolve()
    server.token=(os.getenv("ANPM_TEACHING_SERVER_TOKEN") or "").encode()
    server.secrets=tuple(k for k in (server.token,(os.getenv("ANPM_TEACHER_API_KEY") or "").encode()) if k)
    formatted=f"[{address}]" if address.version==6 else str(address)
    server.allowed_hosts={f"{name}:{server.server_port}" for name in (formatted,"localhost")}
    if server.server_port==80:
        server.allowed_hosts.update((formatted,"localhost"))
    return server


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--store",type=Path,required=True)
    cli.add_argument("--host",default="127.0.0.1")
    cli.add_argument("--port",type=int,default=18871)
    args=cli.parse_args()
    try:
        with create_server(args.store,host=args.host,port=args.port) as server:
            print(json.dumps({"status":"listening","host":args.host,"port":server.server_port}),flush=True)
            server.serve_forever()
    except (ValueError,OSError) as exc:
        cli.exit(1,f"Could not start local teaching service: {exc}\n")
    except KeyboardInterrupt:
        pass


if __name__=="__main__":
    main()
