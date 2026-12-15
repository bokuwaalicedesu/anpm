"""Bounded, non-streaming chat completions over HTTP(S) (backed by C++20 libanpm_transport.so)."""
import ctypes as C
import json

from moc_native_transport import lib, raise_native, take_json, to_json_bytes

MAX_BODY = 2 * 1024 * 1024


def strict_json(text):
    if isinstance(text, str):
        raw = text.encode("utf-8")
    elif isinstance(text, (bytes, bytearray)):
        raw = bytes(text)
    else:
        raise ValueError("Teacher returned invalid JSON")
    out = C.c_void_p()
    if lib().anpm_http_strict_json(raw, len(raw), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def config():
    out = C.c_void_p()
    if lib().anpm_teacher_http_config(C.byref(out)) != 1:
        raise_native(ValueError)
    d = take_json(out)
    return (
        d["scheme"],
        d["host"],
        d.get("port"),
        d["path"],
        d["timeout"],
        d["structured"],
        d["syntax"],
        d["identity"],
    )


def complete(messages, *, max_tokens, choices=(), grammar=None, response_schema=None):
    req = {
        "messages": list(messages),
        "max_tokens": max_tokens,
        "choices": list(choices or ()),
        "grammar": grammar,
        "response_schema": response_schema,
    }
    out = C.c_void_p()
    if lib().anpm_teacher_http_complete(to_json_bytes(req), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)
