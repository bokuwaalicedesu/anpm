"""Observe a single ordinary Inkling chat run via the pinned local llama.cpp server."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from inkling import ALIAS, NoRedirect


ENGINE_BASE = "http://127.0.0.1:18767"
MAX_GENERATED = 256


def _request(opener, path, payload=None, timeout=5):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(ENGINE_BASE + path, data=body, headers={"Content-Type": "application/json"})
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as exc:
        info = exc.read(8192).decode("utf-8", errors="replace")
        try:
            message = json.loads(info)["error"]["message"]
        except (KeyError, TypeError, ValueError):
            message = exc.reason
        raise RuntimeError(f"llama.cpp returned HTTP {exc.code}: {message}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not reach Inkling at {ENGINE_BASE}: {exc}") from exc


def _token_pieces(opener, ids):
    # Integer inputs to the native /tokenize route pass through unchanged. This is
    # a batched vocabulary lookup, so it also preserves spaces and control tokens.
    try:
        response = _request(opener, "/tokenize", {"content": ids, "with_pieces": True})
    except (RuntimeError, ValueError):
        return {}
    rows = response.get("tokens", []) if isinstance(response, dict) else []
    if (not isinstance(rows, list) or len(rows) != len(ids)
            or any(not isinstance(row, dict) or row.get("id") != token
                   for row, token in zip(rows, ids))):
        return {}
    # The server can return a byte array for an incomplete UTF-8 character.
    # In that case keep the exact ID and omit the unavailable text label.
    return {row["id"]: row["piece"] for row in rows if isinstance(row.get("piece"), str)}


def run_inkling(prompt, emit):
    """Report the actual chat response, with sampled IDs delivered together on completion."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4096:
        raise ValueError("Enter a prompt of 1 to 4096 characters.")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    models = _request(opener, "/v1/models")
    if not any(model.get("id") == ALIAS for model in models.get("data", [])):
        raise RuntimeError(f"The server at {ENGINE_BASE} does not report the model {ALIAS}.")

    emit({"kind": "route", "route": "inkling", "reason": "Submitted to the local llama.cpp chat endpoint"})
    result = _request(opener, "/v1/chat/completions", {
        "model": ALIAS,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0, "seed": 42, "max_tokens": MAX_GENERATED, "cache_prompt": False,
        # Streaming chat can hide control tokens when turns are parsed. The verbose
        # nonstream response returns the sampled IDs and the parsed answer together.
        "stream": False, "verbose": True, "return_tokens": True,
    }, timeout=120)
    trace = result.get("__verbose")
    if not isinstance(trace, dict):
        raise RuntimeError("The chat endpoint did not return the requested llama.cpp token trace.")
    ids = trace.get("tokens")
    if (not isinstance(ids, list) or len(ids) != trace.get("tokens_predicted")
            or len(ids) > MAX_GENERATED or any(type(t) is not int or t < 0 for t in ids)):
        raise RuntimeError("llama.cpp returned an incomplete or invalid sampled token trace.")
    stop_reason = trace.get("stop_type")
    if not isinstance(stop_reason, str) or not stop_reason or stop_reason == "none":
        raise RuntimeError("llama.cpp did not report a final stop reason.")
    content = result["choices"][0]["message"].get("content")
    if content is not None and not isinstance(content, str):
        raise RuntimeError("The chat endpoint returned an unsupported message content type.")

    prompt_size = trace.get("tokens_evaluated")
    known_positions = type(prompt_size) is int and prompt_size > 0 and trace.get("truncated") is False
    pieces = _token_pieces(opener, ids)
    for offset, token_id in enumerate(ids):
        event = {"kind": "token", "route": "inkling", "token_id": token_id}
        if token_id in pieces:
            event["piece"] = pieces[token_id]
        if known_positions:
            event["position"] = prompt_size + offset
        emit(event)
    if content:
        emit({"kind": "text", "text": content})
    emit({"kind": "finish", "reason": stop_reason})
