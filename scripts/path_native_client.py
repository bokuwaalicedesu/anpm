"""Client for the native Inkling/ANPM server and its local observation journal (C++20)."""
from contextlib import contextmanager
from contextvars import ContextVar
import ctypes as C
import datetime
import json
import os
from pathlib import Path
import time
import uuid
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from inkling import ALIAS, NoRedirect
from moc_native_transport import (
    NATIVE_EVENT_CB,
    lib,
    raise_native,
    take_json,
    to_json_bytes,
)

STATE = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state")) / "anpm"
DEFAULT_URL = "http://127.0.0.1:18769"
_continuation = ContextVar("native_visible_continuation", default=None)
_context_budget = ContextVar("native_context_budget", default=None)


@contextmanager
def fit_completion_to_context(prompt, ceiling=None):
    """Use the live slot and templated request only if this prompt actually reaches Inkling."""
    if ceiling is not None and (type(ceiling) is not int or ceiling < 1):
        raise ValueError("A completion ceiling must be a positive integer")
    receipt = {"requested": ceiling}
    token = _context_budget.set((prompt, receipt))
    try:
        yield receipt
    finally:
        _context_budget.reset(token)


def journal_path():
    return Path(os.environ.get("ANPM_EVENTS", STATE / "native-events.jsonl"))


def _history_file():
    return Path(os.environ.get("ANPM_HISTORY", STATE / "desktop-runs.jsonl"))


def load_runs():
    """Return durable, completed native runs in observation order (C++)."""
    out = C.c_void_p()
    if lib().anpm_native_load_runs(os.fsencode(_history_file()), C.byref(out)) != 1:
        raise_native(OSError)
    return take_json(out)


def _save_run(run):
    if lib().anpm_native_save_run(os.fsencode(_history_file()), to_json_bytes(run)) != 1:
        raise_native(OSError)


def _post(opener, url, payload):
    req = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    begin = time.perf_counter_ns()
    try:
        with opener.open(req, timeout=180) as response:
            data = response.read()
    except HTTPError as exc:
        message = exc.read(1200).decode(errors="replace")
        raise RuntimeError(f"llama.cpp returned HTTP {exc.code}: {message}") from exc
    elapsed = (time.perf_counter_ns() - begin) / 1e6
    return json.loads(data), elapsed


_ORIG_BUILD_OPENER = build_opener
_ORIG_POST = _post


def fit_teacher_budget(opener, base_url, body, receipt):
    if opener is None and _post is _ORIG_POST and build_opener is _ORIG_BUILD_OPENER:
        body_out = C.c_void_p()
        receipt_out = C.c_void_p()
        if lib().anpm_native_fit_budget(
            base_url.encode("utf-8"),
            to_json_bytes(body),
            to_json_bytes(receipt),
            C.byref(body_out),
            C.byref(receipt_out),
        ) != 1:
            raise_native(ValueError)
        body.update(take_json(body_out))
        receipt.update(take_json(receipt_out))
        return
    with opener.open(base_url + "/props", timeout=10) as response:
        size = json.load(response).get("default_generation_settings", {}).get("n_ctx")
    if type(size) is not int or size <= 0:
        raise ValueError("Native server did not report its per-slot context size")
    options = {
        k: body[k]
        for k in ("messages", "chat_template_kwargs", "continue_final_message", "add_generation_prompt")
        if k in body
    }
    template, _ = _post(opener, base_url + "/apply-template", options)
    ids, _ = _post(
        opener,
        base_url + "/tokenize",
        {"content": template["prompt"], "parse_special": True, "add_special": True},
    )
    if not isinstance(ids.get("tokens"), list) or not ids["tokens"]:
        raise ValueError("Native tokenizer returned no usable prompt positions")
    prompt_tokens = len(ids["tokens"])
    reserve = 8
    available = size - prompt_tokens - reserve
    receipt.update(context_size=size, prompt_tokens=prompt_tokens, reserve=reserve)
    if available <= 0:
        raise ValueError(f"The formatted prompt needs {prompt_tokens} positions in a {size}-position slot")
    ceiling = receipt["requested"]
    effective = available if ceiling is None else min(ceiling, available)
    receipt["effective"] = effective
    body["max_tokens"] = effective


@contextmanager
def continue_visible_answer(prompt, prefix):
    """Request a visible assistant continuation for this exact experiment prompt only."""
    if not isinstance(prefix, str) or not prefix:
        raise ValueError("Expected a nonempty assistant prefix")
    token = _continuation.set((prompt, prefix))
    try:
        yield
    finally:
        _continuation.reset(token)


def ask(
    prompt,
    *,
    namespace="default",
    mode="control",
    base_url=None,
    messages=None,
    on_event=None,
    save=True,
    pieces=True,
    chat_kwargs=None,
    max_tokens=256,
    output_grammar=None,
    fit_context=False,
):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("A nonempty prompt is required.")
    continuation = _continuation.get()
    prefix = continuation[1] if continuation and continuation[0] == prompt else None
    budget = _context_budget.get()
    budget_receipt = budget[1] if budget and budget[0] == prompt else None

    if build_opener is _ORIG_BUILD_OPENER and _post is _ORIG_POST:
        req = {
            "prompt": prompt,
            "namespace": namespace,
            "mode": mode,
            "base_url": base_url,
            "messages": messages,
            "save": bool(save),
            "pieces": bool(pieces),
            "chat_kwargs": chat_kwargs,
            "max_tokens": max_tokens,
            "output_grammar": output_grammar,
            "fit_context": bool(fit_context or budget_receipt is not None),
            "events_path": str(journal_path()),
            "history_path": str(_history_file()),
        }
        if prefix is not None:
            req["assistant_prefix"] = prefix
        if budget_receipt is not None:
            req["budget_ceiling"] = budget_receipt["requested"]

        cb_exc = []
        if on_event is not None:
            @NATIVE_EVENT_CB
            def cb(_ctx, event_b):
                try:
                    on_event(json.loads(event_b.decode("utf-8")))
                except Exception as exc:
                    cb_exc.append(exc)
        else:
            cb = NATIVE_EVENT_CB(0)

        out = C.c_void_p()
        if lib().anpm_native_ask(to_json_bytes(req), cb, None, C.byref(out)) != 1:
            if cb_exc:
                raise cb_exc[0]
            raise_native(ValueError)
        if cb_exc:
            raise cb_exc[0]
        run = take_json(out)
        if budget_receipt is not None and isinstance(run.get("token_budget"), dict):
            budget_receipt.update(run["token_budget"])
        return run

    # Test-only monkeypatched HTTP transport path (e.g., unittest patch on build_opener/_post).
    base_url = (base_url or os.getenv("ANPM_NATIVE_URL", DEFAULT_URL)).rstrip("/")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    request_id = uuid.uuid4().hex
    created_at = datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")
    body = {
        "model": ALIAS,
        "messages": messages if messages is not None else [{"role": "user", "content": prompt}],
        "temperature": 0,
        "seed": 42,
        "max_tokens": max_tokens,
        "cache_prompt": False,
        "stream": False,
        "verbose": True,
        "return_tokens": True,
        "anpm_mode": mode,
        "anpm_namespace": namespace,
        "anpm_request_id": request_id,
    }
    if prefix is not None:
        body["messages"] = [*body["messages"], {"role": "assistant", "content": prefix}]
        body.update(continue_final_message="content", add_generation_prompt=False, echo=False)
    if output_grammar is not None:
        body["grammar"] = output_grammar
    if chat_kwargs is not None:
        body["chat_template_kwargs"] = chat_kwargs
    if budget_receipt is None and (fit_context or max_tokens is None):
        budget_receipt = {"requested": max_tokens}
    if budget_receipt is not None:
        fit_teacher_budget(opener, base_url, body, budget_receipt)
    response, elapsed = _post(opener, base_url + "/v1/chat/completions", body)
    trace = response.get("__verbose", {})
    metadata = response.get("anpm", trace.get("anpm"))
    if not isinstance(metadata, dict) or metadata.get("request_id") != request_id:
        raise RuntimeError("The response did not identify this request in the native ANPM engine.")
    route = metadata["route"]
    if route not in ("inkling", "anpm") or (mode == "control" and route != "inkling"):
        raise ValueError(f"Unexpected native route {route!r}")
    ids = trace.get("tokens")
    if not isinstance(ids, list) or not all(type(i) is int and i >= 0 for i in ids):
        raise ValueError("The server did not return a raw token sequence.")
    prompt_ids = metadata.get("prompt_ids")
    if not isinstance(prompt_ids, list) or not prompt_ids:
        raise ValueError("The native server did not return the exact prompt IDs.")
    tokens = [{"token_id": token_id, "position": len(prompt_ids) + i} for i, token_id in enumerate(ids)]
    if pieces and ids:
        labels, _ = _post(opener, base_url + "/tokenize", {"content": ids, "with_pieces": True})
        rows = labels["tokens"]
        if [r["id"] for r in rows] != ids:
            raise ValueError("Vocabulary IDs changed during lookup.")
        for token, row in zip(tokens, rows):
            if isinstance(row.get("piece"), str):
                token["piece"] = row["piece"]
    run = {
        "id": request_id,
        "created_at": created_at,
        "namespace": namespace,
        "mode": mode,
        "prompt": prompt,
        "rendered_prompt": trace.get("prompt"),
        "answer": response["choices"][0]["message"]["content"],
        "finish_reason": trace["stop_type"],
        "route": route,
        "elapsed_ms": elapsed,
        "tokens": tokens,
        "native": metadata,
        "response_model": response.get("model"),
        "engine_timings": trace.get("timings", response.get("timings")),
        **{k: metadata[k] for k in ("prompt_rows", "decode_rows", "before", "after", "lookup_us", "record_us")},
    }
    if budget_receipt is not None:
        budget_receipt["sampled"] = (run.get("engine_timings") or {}).get("predicted_n", len(ids))
        run["token_budget"] = budget_receipt.copy()
    if prefix is not None:
        run["assistant_prefix"] = prefix
        run["completion_suffix"] = run["answer"]
        run["answer"] = prefix + (run["completion_suffix"] or "")
    if save:
        _save_run(run)
    return run
