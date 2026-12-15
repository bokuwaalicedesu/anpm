"""A single text-lesson request contract (backed by C++20 libanpm_transport.so)."""
from contextvars import ContextVar
import ctypes as C
from importlib import import_module
import json
import os
from pathlib import Path

from moc_native_transport import (
    PLUGIN_TEACHER_CB,
    alloc_c_string,
    last_error,
    lib,
    raise_native,
    take_json,
    take_string,
    to_json_bytes,
)

LESSON_TEACHER = ContextVar("anpm_lesson_teacher", default=None)
_GBNF_PATH = str(Path(__file__).with_name("moc_teacher_json.gbnf"))


class IncompleteStructuredResponse(ValueError):
    """A teacher completed a call without producing a complete structured lesson."""

    def __init__(self, receipt):
        super().__init__("Structured teacher response was empty or incomplete")
        self.receipt = receipt


def adapter_id():
    return os.environ.get("ANPM_TEACHER_ADAPTER") or "native"


def teacher_configuration():
    """Comparable public identity at the start of a lesson (C++)."""
    out = C.c_void_p()
    if lib().anpm_teacher_configuration(C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def capabilities():
    out = C.c_void_p()
    if lib().anpm_teacher_capabilities(C.byref(out)) != 1:
        raise_native(ValueError)
    return take_json(out)


def valid_meter(result):
    """API usage may be absent. Native observations still require actual decoder counts (C++)."""
    if not isinstance(result, dict):
        return False
    try:
        raw = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return False
    rc = lib().anpm_teacher_valid_meter(raw)
    if rc < 0:
        return False
    return rc == 1


def validate_structured(value, schema):
    """Enforce the local JSON Schema Draft 2020-12 contract via C++20."""
    try:
        val_raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise ValueError("Teacher values must be finite JSON data") from None
    if not isinstance(schema, dict):
        raise ValueError("Invalid or oversized teacher response schema")
    try:
        schema_raw = json.dumps(schema, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise ValueError("Invalid or oversized teacher response schema") from None
    rc = lib().anpm_teacher_validate_structured(val_raw, schema_raw)
    if rc != 1:
        raise_native(ValueError)
    return value


def _native_grammar(schema):
    if not isinstance(schema, dict):
        raise ValueError("Invalid teacher response schema")
    out = C.c_void_p()
    if lib().anpm_teacher_native_grammar(to_json_bytes(schema), _GBNF_PATH.encode("utf-8"), C.byref(out)) != 1:
        raise_native(ValueError)
    return take_string(out)


def _plugin(key):
    module, separator, name = key.partition(":")
    if not separator or not name.isidentifier() or not all(p.isidentifier() for p in module.split(".")):
        raise ValueError("ANPM_TEACHER_ADAPTER must name native, http or a Python module:function")
    try:
        return getattr(import_module(module), name)
    except (ImportError, AttributeError) as exc:
        raise RuntimeError(f"Could not load the configured teacher adapter {key}") from exc


def _complete(messages, *, max_tokens, choices, grammar, response_schema, require_messages=False):
    if max_tokens is not None and (type(max_tokens) is not int or not 0 < max_tokens <= 131072):
        raise ValueError("Teacher token budget must be an integer from 1 to 131072")
    if not isinstance(messages, (tuple, list)):
        raise ValueError("Teacher transport accepts text messages with role and content")
    choices_list = list(choices or ())
    expected = LESSON_TEACHER.get()
    req = {
        "messages": list(messages),
        "max_tokens": max_tokens,
        "choices": choices_list,
        "grammar": grammar,
        "response_schema": response_schema,
        "expected_teacher": list(expected) if expected is not None else None,
        "require_messages": bool(require_messages),
        "gbnf_path": _GBNF_PATH,
    }
    try:
        req_bytes = json.dumps(req, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise ValueError("Teacher transport accepts text messages with role and content") from None

    plugin_exc = []

    @PLUGIN_TEACHER_CB
    def plugin_cb(_ctx, adapter_b, call_b, result_out, err_out):
        try:
            key = adapter_b.decode("utf-8")
            call = json.loads(call_b.decode("utf-8"))
            fn = _plugin(key)
            res = fn(
                messages=list(call["messages"]),
                max_tokens=call["max_tokens"],
                choices=tuple(call.get("choices") or ()),
                grammar=call.get("grammar"),
            )
            result_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
            return 1
        except Exception as exc:
            plugin_exc.append(exc)
            err_out[0] = alloc_c_string(str(exc))
            return -1

    resp_out = C.c_void_p()
    inc_out = C.c_void_p()
    rc = lib().anpm_teacher_complete(req_bytes, plugin_cb, None, C.byref(resp_out), C.byref(inc_out))
    if rc == 1:
        return take_json(resp_out)
    if rc == -2:
        receipt = take_json(inc_out) if inc_out.value else {}
        raise IncompleteStructuredResponse(receipt)
    if plugin_exc:
        raise plugin_exc[0]
    raise_native(ValueError)


def complete(messages, *, max_tokens, choices=(), grammar=None):
    """Compatibility entry point for the existing foreground and background teaching loops."""
    return _complete(messages, max_tokens=max_tokens, choices=choices, grammar=grammar, response_schema=None)


def request_teacher(messages, *, max_tokens=512, choices=(), response_schema=None):
    """Obtain a locally validated response and provider-scoped measurement for one lesson."""
    if not messages:
        raise ValueError("At least one text teacher message is required")
    return _complete(
        messages,
        max_tokens=max_tokens,
        choices=choices,
        grammar=None,
        response_schema=response_schema,
        require_messages=True,
    )
