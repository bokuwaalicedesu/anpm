"""Bounded, non-streaming chat completions over HTTP(S), using only explicit credentials."""
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import ip_address
import json
import math
import os
import socket
from threading import Event, Thread
from urllib.parse import urlsplit

MAX_BODY = 2 * 1024 * 1024


def strict_json(text):
    def properties(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Teacher JSON contains a duplicate property")
            result[key] = value
        return result
    def nonfinite(_):
        raise ValueError("Teacher JSON contains a non-finite value")
    def finite_number(raw):
        number=float(raw)
        if not math.isfinite(number):
            raise ValueError("Teacher JSON contains an out-of-range number")
        return number
    try:
        return json.loads(text, object_pairs_hook=properties, parse_constant=nonfinite, parse_float=finite_number)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Teacher returned invalid JSON") from None


def _loopback(host):
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def config():
    raw = os.getenv("ANPM_TEACHER_URL", "")
    if not raw or any(ord(c) <= 32 for c in raw):
        raise ValueError("ANPM_TEACHER_URL must designate a chat endpoint")
    try:
        url = urlsplit(raw)
        host = url.hostname
        port = url.port
    except ValueError:
        raise ValueError("Invalid teacher endpoint") from None
    if (not host or url.scheme not in ("http", "https") or url.username is not None
            or url.password is not None or url.query or url.fragment):
        raise ValueError("Teacher endpoint requires an HTTP(S) URL without credentials, query or fragment")
    if url.scheme == "http" and not _loopback(host):
        raise ValueError("A non-loopback teacher requires HTTPS")
    path = url.path.rstrip("/")
    if not path:
        path = "/v1"
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    model = os.getenv("ANPM_TEACHER_MODEL", "")
    if not model.strip() or len(model)>256 or any(ord(c)<32 for c in model):
        raise ValueError("Supply the exact served model ID in ANPM_TEACHER_MODEL")
    timeout = float(os.getenv("ANPM_TEACHER_TIMEOUT_S", "120"))
    if not math.isfinite(timeout) or not 0 < timeout <= 600:
        raise ValueError("ANPM_TEACHER_TIMEOUT_S must be positive and at most 600")
    structured = os.getenv("ANPM_TEACHER_HTTP_STRUCTURED", "json_schema")
    if structured not in ("json_schema","prompt"):
        raise ValueError("ANPM_TEACHER_HTTP_STRUCTURED supports json_schema or prompt")
    syntax = os.getenv("ANPM_TEACHER_HTTP_GRAMMAR","off")
    if syntax not in ("on","off"):
        raise ValueError("ANPM_TEACHER_HTTP_GRAMMAR supports on or off")
    revision=os.getenv("ANPM_TEACHER_REVISION") or None
    identity={"adapter":"http", "model":model, "endpoint_sha256":sha256(
        json.dumps([url.scheme,host,port or (443 if url.scheme=="https" else 80),path],
                   separators=(",",":")).encode()).hexdigest(),"revision":revision}
    return url.scheme,host,port,path,timeout,structured,syntax,identity


def _usage(payload):
    usage = payload.get("usage")
    if usage is None:
        return {"kind":"unavailable","input":None,"output":None,"total":None}
    if not isinstance(usage,dict):
        raise ValueError("Invalid provider usage object")
    nums = {}
    for dest,src in (("input","prompt_tokens"),("output","completion_tokens"),("total","total_tokens")):
        n = usage.get(src)
        if n is not None and (type(n) is not int or n < 0):
            raise ValueError("Invalid provider token count")
        nums[dest] = n
    return {"kind":"provider_tokens" if any(x is not None for x in nums.values()) else "unavailable", **nums}


def _post(scheme,host,port,path,timeout,body):
    # http.client does not follow redirects or use ambient proxies/netrc/cookies.
    conn = (HTTPSConnection if scheme=="https" else HTTPConnection)(host,port,timeout=timeout)
    headers={"Content-Type":"application/json","Accept":"application/json"}
    key=os.getenv("ANPM_TEACHER_API_KEY")
    if key:
        if any(ord(c)<33 or ord(c)>126 for c in key):
            raise ValueError("Invalid teacher authorization header")
        headers["Authorization"]="Bearer "+key
    raw=json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
    if len(raw)>MAX_BODY:
        raise ValueError("Teacher request exceeded the size limit")
    # A socket timeout alone resets on every byte. Bound the whole operation, including
    # DNS and a slow chunked body. A late resolver must observe cancellation before POST.
    finished,expired=Event(),Event()
    result={}
    def exchange():
        try:
            conn.connect()
            result["socket"]=conn.sock
            if expired.is_set():
                return
            conn.request("POST",path,body=raw,headers=headers)
            response=conn.getresponse()
            if response.status!=200:
                raise RuntimeError(f"Teacher HTTP status {response.status}")
            blob=response.read(MAX_BODY+1)
            if len(blob)>MAX_BODY:
                raise ValueError("Teacher response exceeded the size limit")
            if key and key.encode() in blob:
                raise ValueError("Teacher echoed a credential in its response")
            result["packet"]=strict_json(blob)
        except (HTTPException,OSError,UnicodeEncodeError):
            result["error"]=RuntimeError("Teacher connection failed or timed out")
        except (ValueError,RuntimeError) as exc:
            result["error"]=exc
        finally:
            conn.close()
            finished.set()
    worker=Thread(target=exchange,daemon=True,name="teacher-http")
    worker.start()
    if not finished.wait(timeout):
        expired.set()
        sock=result.get("socket")
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        raise RuntimeError("Teacher connection timed out")
    if "error" in result:
        raise result["error"]
    return result["packet"]


def complete(messages, *, max_tokens, choices=(), grammar=None, response_schema=None):
    scheme,host,port,path,timeout,structured,syntax,identity=config()
    body={"model":identity["model"],"messages":list(messages),"stream":False,"max_tokens":max_tokens}
    if response_schema is not None and structured=="json_schema":
        body["response_format"]={"type":"json_schema","json_schema":{
            "name":"anpm_proposal","strict":True,"schema":response_schema}}
    if grammar is not None and syntax=="on":
        body["grammar"]=grammar
    elif grammar is not None and not choices:
        raise ValueError("Provider grammar is unavailable. Configure a grammar-capable endpoint to use GBNF.")
    if choices:
        body["messages"]=[{"role":"system","content":"Return exactly one of these values: "+json.dumps(list(choices))},
                          *body["messages"]]
    packet=_post(scheme,host,port,path,timeout,body)
    if not isinstance(packet,dict) or packet.get("model")!=identity["model"]:
        raise ValueError("The response model differs from the configured teacher model")
    if identity["revision"] is not None and packet.get("model_revision")!=identity["revision"]:
        raise ValueError("The response model revision differs from the pinned revision")
    choices_out=packet.get("choices")
    if not isinstance(choices_out,list) or len(choices_out)!=1 or not isinstance(choices_out[0],dict):
        raise ValueError("Teacher must return exactly one completion")
    choice=choices_out[0]
    msg=choice.get("message")
    if (not isinstance(msg,dict) or msg.get("role")!="assistant" or msg.get("tool_calls") or
            msg.get("function_call") or msg.get("refusal") or not isinstance(msg.get("content"),str)):
        raise ValueError("Teacher returned no usable assistant text")
    return dict(id=packet.get("id"),model=identity["model"],teacher_identity=identity,answer=msg["content"],
                finish_reason=choice.get("finish_reason"),usage=_usage(packet),
                service_fingerprint=packet.get("system_fingerprint"),model_revision=packet.get("model_revision"),
                prompt_rows=None,decode_rows=None)
