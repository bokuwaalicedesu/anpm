"""Trusted, versioned compilers and independent verifiers (backed by C++20 libanpm_portable.so)."""
from contextlib import contextmanager
import ctypes as C
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from importlib import import_module
import json
import os
import re
from typing import Callable

from moc_native_portable import (
    CAP_CHECK_CB,
    CAP_COMPILE_CB,
    CAP_DIAGNOSE_CB,
    CapabilityDef,
    alloc_c_bytes,
    alloc_c_string,
    lib,
    raise_portable,
    take_bytes,
    take_json,
    take_string,
    to_json_bytes,
)
from moc_ram import encode

IMPLEMENTATION = {
    "type": "object",
    "properties": {"implementation": {"type": "string"}},
    "required": ["implementation"],
    "additionalProperties": False,
}

INTEGER_LANGUAGE = (
    " Supply a single Python function as the implementation string. Two nonnegative integer parameters. "
    "Use integer literals up to 65535, local assignments, +, -, *, floor division by positive literal "
    "integers and a final return. No imports, annotation requirements, external tools or floating point."
)

_BUILTINS = {"line_subtotal", "exclusive_tax", "receipt_cli"}


@dataclass(frozen=True)
class Capability:
    name: str
    version: str
    contract: dict
    claim_domain: str
    inputs: tuple
    outputs: tuple
    instruction: str
    proposal_schema: dict
    compile: Callable
    check: Callable
    teaching_examples: tuple = ()
    diagnose: Callable | None = None
    revision_schema: dict | None = None
    revision_instruction: str = ""

    @property
    def accepted_schema(self):
        if self.revision_schema:
            return {"anyOf": [self.proposal_schema, self.revision_schema]}
        return self.proposal_schema

    @property
    def graph_id(self):
        return sha256(encode(self.contract)).hexdigest()

    def description(self):
        return dict(
            capability=self.name,
            version=self.version,
            graph_id=self.graph_id,
            contract=self.contract,
            inputs=self.inputs,
            outputs=self.outputs,
            task=self.instruction,
            proposal_schema=self.accepted_schema,
            teaching_examples=self.teaching_examples,
        )


def _native_compile(name, proposal):
    out = C.c_void_p()
    out_len = C.c_size_t()
    if lib().anpm_portable_compile(name.encode("utf-8"), to_json_bytes(proposal), C.byref(out), C.byref(out_len)) != 1:
        raise_portable(ValueError)
    return take_bytes(out, out_len)


def _native_check(name, blob):
    if not isinstance(blob, (bytes, bytearray)):
        raise ValueError("Expected compiled bytes")
    raw = bytes(blob)
    out = C.c_void_p()
    if lib().anpm_portable_check(name.encode("utf-8"), raw, len(raw), C.byref(out)) != 1:
        raise_portable(ValueError)
    return take_json(out)


def _native_diagnose(name, proposal):
    out = C.c_void_p()
    rc = lib().anpm_portable_diagnose(name.encode("utf-8"), to_json_bytes(proposal), C.byref(out))
    if rc < 0:
        raise_portable(ValueError)
    return take_string(out) if rc == 1 else ""


def integer(kind, proposal):
    cap_name = {"math": "line_subtotal", "economics": "exclusive_tax"}[kind]
    return _native_compile(cap_name, proposal)


def integer_diagnostic(kind, proposal):
    cap_name = {"math": "line_subtotal", "economics": "exclusive_tax"}[kind]
    return _native_diagnose(cap_name, proposal)


def cli(proposal):
    return _native_compile("receipt_cli", proposal)


def _load_env_plugins():
    caps = []
    for driver in filter(None, os.environ.get("ANPM_TEACHING_PLUGINS", "").split(",")):
        module, sep, name = driver.strip().partition(":")
        if not sep or not name.isidentifier() or not all(s.isidentifier() for s in module.split(".")):
            raise ValueError("Expected a trusted capability provider as module:function")
        caps.extend(getattr(import_module(module), name)())
    return caps


def _builtin_capabilities():
    out = C.c_void_p()
    if lib().anpm_portable_registry_json(C.byref(out)) != 1:
        raise_portable(ValueError)
    rows = take_json(out)
    caps = []
    for row in rows:
        name = row["capability"]
        if name not in _BUILTINS:
            continue
        schema = row["proposal_schema"]
        if isinstance(schema, dict) and "anyOf" in schema and len(schema["anyOf"]) == 2:
            prop_schema, rev_schema = schema["anyOf"][0], schema["anyOf"][1]
        else:
            prop_schema, rev_schema = schema, None
        caps.append(
            Capability(
                name=name,
                version=row["version"],
                contract=row["contract"],
                claim_domain="goods_app_component",
                inputs=tuple(row["inputs"]),
                outputs=tuple(row["outputs"]),
                instruction=row["task"],
                proposal_schema=prop_schema,
                compile=partial(_native_compile, name),
                check=partial(_native_check, name),
                teaching_examples=tuple(row.get("teaching_examples") or ()),
                diagnose=partial(_native_diagnose, name) if name != "receipt_cli" else None,
                revision_schema=rev_schema,
            )
        )
    return caps


@contextmanager
def sync_native_plugins():
    """Temporarily register any ANPM_TEACHING_PLUGINS Python callbacks with libanpm_portable.so."""
    plugins = _load_env_plugins()
    if not plugins:
        yield
        return
    registered = []
    keepalive = []
    dll = lib()
    try:
        for cap in plugins:
            if not isinstance(cap, Capability) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", cap.name):
                raise ValueError("Invalid registered teaching capability")
            if not cap.version or not cap.claim_domain or not callable(cap.compile) or not callable(cap.check):
                raise ValueError("Capability needs executable verification and a versioned claim domain")

            def make_compile(c):
                @CAP_COMPILE_CB
                def cb(prop_b, _ctx, out_bytes, out_len, err_out):
                    try:
                        res = c.compile(json.loads(prop_b.decode("utf-8")))
                        if not isinstance(res, (bytes, bytearray)):
                            raise ValueError("The verifier must compile a bounded binary program")
                        raw = bytes(res)
                        out_bytes[0] = alloc_c_bytes(raw)
                        out_len[0] = len(raw)
                        return 1
                    except Exception as exc:
                        err_out[0] = alloc_c_string(str(exc))
                        return -1
                return cb

            def make_check(c):
                @CAP_CHECK_CB
                def cb(blob_p, blob_len, _ctx, checks_out, err_out):
                    try:
                        raw = C.string_at(blob_p, blob_len)
                        res = c.check(raw)
                        checks_out[0] = alloc_c_string(json.dumps(res, ensure_ascii=False, allow_nan=False))
                        return 1
                    except Exception as exc:
                        err_out[0] = alloc_c_string(str(exc))
                        return -1
                return cb

            def make_diag(c):
                if c.diagnose is None:
                    return CAP_DIAGNOSE_CB(0)
                @CAP_DIAGNOSE_CB
                def cb(prop_b, _ctx, text_out):
                    try:
                        txt = c.diagnose(json.loads(prop_b.decode("utf-8")))
                        if not txt:
                            return 0
                        text_out[0] = alloc_c_string(str(txt))
                        return 1
                    except Exception:
                        return -1
                return cb

            c_cb = make_compile(cap)
            k_cb = make_check(cap)
            d_cb = make_diag(cap)
            cdef = CapabilityDef(
                name=cap.name.encode("utf-8"),
                version=cap.version.encode("utf-8"),
                contract_json=to_json_bytes(cap.contract),
                claim_domain=cap.claim_domain.encode("utf-8"),
                inputs_json=to_json_bytes(list(cap.inputs)),
                outputs_json=to_json_bytes(list(cap.outputs)),
                instruction=cap.instruction.encode("utf-8"),
                proposal_schema_json=to_json_bytes(cap.proposal_schema),
                teaching_examples_json=to_json_bytes(list(cap.teaching_examples)),
                revision_schema_json=to_json_bytes(cap.revision_schema) if cap.revision_schema else None,
                revision_instruction=cap.revision_instruction.encode("utf-8") if cap.revision_instruction else None,
                compile=c_cb,
                check=k_cb,
                diagnose=d_cb,
                ctx=None,
            )
            keepalive.extend((c_cb, k_cb, d_cb, cdef))
            if dll.anpm_portable_register_capability(C.byref(cdef)) != 1:
                raise_portable(ValueError)
            registered.append(cap.name)
        yield
    finally:
        for name in reversed(registered):
            dll.anpm_portable_unregister_capability(name.encode("utf-8"))


def registry():
    caps = _builtin_capabilities() + _load_env_plugins()
    out = {}
    graphs = set()
    for cap in caps:
        if not isinstance(cap, Capability) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", cap.name):
            raise ValueError("Invalid registered teaching capability")
        if cap.name in out or cap.graph_id in graphs:
            raise ValueError("Duplicate portable capability name or contract")
        if not cap.version or not cap.claim_domain or not callable(cap.compile) or not callable(cap.check):
            raise ValueError("Capability needs executable verification and a versioned claim domain")
        out[cap.name] = cap
        graphs.add(cap.graph_id)
    return out
