"""Measure visible answer throughput in the configured Inkling GGUF vocabulary."""
from http.client import HTTPException
import ipaddress
import json
import math
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from inkling import ALIAS, DATA, MODEL, NoRedirect
from path_native_client import DEFAULT_URL


def _ids(values):
    if not isinstance(values, list) or any(type(i) is not int or i < 0 for i in values):
        raise ValueError("Expected an array of GGUF token IDs")
    return values


def _server_ids(answer, model):
    url = os.environ.get("ANPM_NATIVE_URL", DEFAULT_URL).rstrip("/")
    parsed = urlsplit(url)
    host = parsed.hostname
    if not host or not (host == "localhost" or ipaddress.ip_address(host).is_loopback):
        raise ValueError("Expected a loopback tokenizer address")
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Expected a local HTTP llama.cpp server")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(url + "/props", timeout=2) as response:
        props = json.load(response)
    if (not isinstance(props, dict) or props.get("model_alias") != ALIAS
            or not props.get("model_path") or Path(props["model_path"]).resolve() != model):
        raise ValueError("The local server is serving a different checkpoint")
    body = json.dumps(dict(content=answer, add_special=False, parse_special=False)).encode()
    req = Request(url + "/tokenize", body, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=5) as response:
        result = json.load(response)
    return _ids(result.get("tokens") if isinstance(result, dict) else None)


def _offline_ids(answer, model):
    binary = Path(os.environ.get("ANPM_INKLING_TOKENIZER", DATA / "build/llama.cpp-b12622-cpu/bin/llama-tokenize"))
    if not binary.is_file() or not model.is_file():
        raise FileNotFoundError("The local llama-tokenize executable or Inkling GGUF is missing")
    # This llama.cpp tool loads model_params.vocab_only. Read stdin verbatim, including
    # trailing newlines, NULs and literal backslashes, without creating a transcript file.
    args = [str(binary), "-m", str(model), "--offline", "--stdin", "--ids", "--no-bos",
            "--no-parse-special", "--no-escape", "--log-disable"]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LLAMA_", "HF_"))}
    run = subprocess.run(args, input=answer.encode("utf-8"), capture_output=True, timeout=20, env=env)
    if run.returncode:
        raise ValueError(f"llama-tokenize exited with code {run.returncode}")
    return _ids(json.loads(run.stdout))


def answer_equivalent(answer, elapsed_ms):
    """Count the visible answer after timing. Both routes use the same tokenization policy."""
    if not isinstance(answer, str):
        return dict(tokens=None, rate=None, error="There is no visible text answer to tokenize.")
    model = Path(os.environ.get("ANPM_INKLING_MODEL", MODEL)).expanduser().resolve()
    try:
        ids = _server_ids(answer, model)
    except (HTTPException, OSError, TypeError, ValueError) as online:
        try:
            ids = _offline_ids(answer, model)
        except (OSError, ValueError, subprocess.SubprocessError) as offline:
            return dict(tokens=None, rate=None, error=f"Inkling tokenizer unavailable. Server: {online}. Offline: {offline}.")
    if type(elapsed_ms) not in (float, int) or not math.isfinite(elapsed_ms) or elapsed_ms <= 0:
        return dict(tokens=len(ids), rate=None, error="A positive measured elapsed time is required for a rate.")
    return dict(tokens=len(ids), rate=len(ids) * 1000 / elapsed_ms, error=None)
