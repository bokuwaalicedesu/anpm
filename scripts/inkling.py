"""Run the local Inkling checkpoint with a dedicated, offline llama.cpp process."""
import argparse
import ctypes
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


DATA = Path(os.getenv("ANPM_ENGINE_DIR", Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "anpm"))
MODEL = DATA / "models/Inkling-2-Mini-8GB-32K.gguf"
ALIAS = "anpm-inkling-2-mini"
PROMPT = "What is seven plus eight? Reply with only the decimal number."
PIN = "19bc41dbb"
TOKEN_SAMPLE_INPUTS = ("What day is today?", "今日は何日ですか？", "¿Qué día es hoy?")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("smoke", "serve"))
    parser.add_argument("--model", type=Path, default=Path(os.getenv("ANPM_INKLING_MODEL", MODEL)))
    parser.add_argument("--server", type=Path, help="path to llama-server (default: ANPM b12622 build)")
    parser.add_argument("--core24", action="store_true", help="use the Ubuntu Core 24 loader for a prebuilt runtime")
    parser.add_argument("--expected-commit", default=PIN, help="expected llama.cpp commit prefix")
    parser.add_argument("--gpu-layers", type=int, help="default: 99 for serve, 0 for smoke")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, help="default: 4096 for the native observer, 2048 for other serve modes, 512 for smoke")
    parser.add_argument("--max-tokens", type=int, default=128)
    parser.add_argument("--port", type=int, help="default: OS-selected for smoke, 18767 for serve")
    backend_mode = parser.add_mutually_exclusive_group()
    backend_mode.add_argument("--native-observer", action="store_true", help="serve ordinary inference with native counters on port 18769")
    backend_mode.add_argument("--anpm-store", type=Path, help="archived exact-path experiment with an explicit store (default port 18770)")
    parser.add_argument("--event-log", type=Path, help="native route and token observations (JSONL)")
    parser.add_argument("--clock-date", type=datetime.date.fromisoformat, help="fixed YYYY-MM-DD date for a reproducible serve experiment")
    parser.add_argument("--token-check", action="store_true",
                        help="round-trip English, Japanese and Spanish text after the timed smoke")
    parser.add_argument("--output", type=Path, help="write smoke measurement to this JSON file")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--timezone", help="serve the current local date in this IANA zone (default: Asia/Tokyo)")
    profile.add_argument("--raw-prompt", action="store_true", help="serve the original GGUF template without clock context")
    args = parser.parse_args()
    if args.gpu_layers is None:
        args.gpu_layers = 99 if args.mode == "serve" else 0
    if (args.native_observer or args.anpm_store or args.event_log or args.clock_date) and args.mode != "serve":
        parser.error("ANPM and clock options require serve mode")
    if args.clock_date and args.raw_prompt:
        parser.error("a clock fixture requires a clock-grounded template")
    if args.event_log and not (args.native_observer or args.anpm_store):
        parser.error("--event-log requires --native-observer or the archived --anpm-store")
    if args.native_observer and args.port is None:
        args.port = 18769
    if args.anpm_store:
        if args.port == 18769:
            parser.error("port 18769 is reserved for the inference-only desktop backend")
        if args.port is None:
            args.port = 18770
    if args.ctx_size is None:
        if args.native_observer:
            args.ctx_size = 4096
        else:
            args.ctx_size = 2048 if args.mode == "serve" else 512
    if args.mode == "smoke" and (args.timezone is not None or args.raw_prompt):
        parser.error("--timezone and --raw-prompt apply to serve")
    if args.mode == "serve" and not args.raw_prompt:
        args.timezone = "Asia/Tokyo" if args.timezone is None else args.timezone
        try:
            ZoneInfo(args.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            parser.error(f"unknown IANA timezone {args.timezone!r}: {exc}")

    if not (0 <= args.gpu_layers <= 999 and 1 <= args.threads <= 128 and 128 <= args.ctx_size <= 32768):
        parser.error("gpu-layers must be 0..999, threads 1..128 and ctx-size 128..32768")
    if not (1 <= args.max_tokens <= args.ctx_size - 64):
        parser.error("max-tokens must fit in the selected context with 64 prompt tokens reserved")
    if args.port is not None and not (1 <= args.port <= 65535):
        parser.error("port must be 1..65535")
    if (args.output or args.token_check) and args.mode != "smoke":
        parser.error("--output and --token-check apply to smoke")
    if not re.fullmatch(r"[0-9a-f]{7,40}", args.expected_commit):
        parser.error("expected-commit must be a 7 to 40 digit lowercase hexadecimal Git commit prefix")
    backend = "cuda" if args.gpu_layers else "cpu"
    default = DATA / "build" / ("llama.cpp-b12622-" + backend) / "bin/llama-server"
    if args.native_observer:
        default = DATA / "build/inkling-observer/bin/llama-server"
    elif args.anpm_store:
        default = DATA / "build/anpm-native/bin/llama-server"
    args.server = (args.server or Path(os.getenv("ANPM_INKLING_SERVER", default))).expanduser().resolve()
    args.model = args.model.expanduser().resolve()
    if args.output and args.output.resolve() in (args.model, args.server):
        parser.error("report destination must be a separate file from the model and runtime")
    return args


def runtime(args):
    if not args.server.is_file() or not args.model.is_file():
        raise RuntimeError("Missing server or checkpoint. Checked %s and %s" % (args.server, args.model))
    # Environment flags can override host, port, model, download and API settings.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LLAMA_", "HF_"))}
    for key in ("ANPM_STORE", "ANPM_PROFILE", "ANPM_EVENTS"):
        env.pop(key, None)
    libdirs = [str(args.server.parent), "/usr/lib/wsl/lib"]
    cmd = []
    if args.core24:
        core = Path("/snap/core24/current/usr/lib/x86_64-linux-gnu")
        loader = core / "ld-linux-x86-64.so.2"
        if not loader.is_file():
            raise RuntimeError("Ubuntu Core 24 loader is unavailable")
        cmd += [str(loader), "--library-path", ":".join(libdirs + [str(core)])]
    else:
        inherited = env.get("LD_LIBRARY_PATH")
        env["LD_LIBRARY_PATH"] = ":".join(libdirs + ([inherited] if inherited else []))
    cmd.append(str(args.server))
    check = subprocess.run(cmd + ["--version"], env=env, cwd=args.server.parent, text=True, capture_output=True, timeout=30)
    info = check.stdout + check.stderr
    version = next((s.strip() for s in info.splitlines() if "version:" in s and "commit " in s), "")
    match = re.search(r"commit ([0-9a-f]+)", version)
    actual = match.group(1) if match else ""
    prefix_len = min(len(actual), len(args.expected_commit))
    if check.returncode or prefix_len < 7 or actual[:prefix_len] != args.expected_commit[:prefix_len]:
        raise RuntimeError("Runtime version check failed: " + info.strip()[-1200:])
    return cmd, env, version


def calendar_template(args):
    """Read only the GGUF metadata and prepend one system message to the native template."""
    # gguf.h accepts a by-value gguf_init_params and leaves all tensor data on disk
    # when the output ggml_context pointer is null.
    class InitParams(ctypes.Structure):
        _fields_ = [("no_alloc", ctypes.c_bool), ("ctx", ctypes.c_void_p)]

    library = args.server.parent / "libggml-base.so"
    if args.core24:
        # The packaged binary uses a newer loader; read GGUF with the native WSL build.
        library = DATA / "build/llama.cpp-b12622-cpu/bin/libggml-base.so"
    gguf = ctypes.CDLL(str(library))
    ptr, string, key_id = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int64
    open_file = ctypes.CFUNCTYPE(ptr, string, InitParams)(("gguf_init_from_file", gguf))
    find_key = ctypes.CFUNCTYPE(key_id, ptr, string)(("gguf_find_key", gguf))
    value_type = ctypes.CFUNCTYPE(ctypes.c_int, ptr, key_id)(("gguf_get_kv_type", gguf))
    get_string = ctypes.CFUNCTYPE(string, ptr, key_id)(("gguf_get_val_str", gguf))
    close = ctypes.CFUNCTYPE(None, ptr)(("gguf_free", gguf))
    ctx = open_file(os.fsencode(args.model), InitParams(True, None))
    if not ctx:
        raise ValueError(f"Unable to read GGUF metadata from {args.model}")
    try:
        key = find_key(ctx, b"tokenizer.chat_template")
        if key < 0 or value_type(ctx, key) != 8:  # GGUF_TYPE_STRING
            raise ValueError("The model needs an embedded string chat template for clock grounding")
        original = get_string(ctx, key).decode("utf-8")
    finally:
        close(ctx)
    label = json.dumps(f"Current local calendar date in {args.timezone}: ")
    if args.clock_date:
        value = json.dumps(args.clock_date.strftime("%A, %Y-%m-%d"))
    else:
        value = "strftime_now('%A, %Y-%m-%d')"
    return ("{%- if not (anpm_clock_supplied is defined and anpm_clock_supplied) -%}{%- set messages = [{'role': 'system', 'content': " + label +
            " ~ " + value + "}] + messages -%}{%- endif -%}" + original)


def free_port(requested):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # Probe the same way as a restarting TCP server. An active listener
        # must fail, but a closed connection in TIME_WAIT can reuse the port.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", requested or 0))
        sock.listen(1)
        return sock.getsockname()[1]


def owned_listener(pid, port):
    """Check Linux TCP inode ownership before sending a request to the port."""
    target = "0100007F:%04X" % port
    rows = Path("/proc/net/tcp").read_text().splitlines()[1:]
    sockets = set()
    for row in rows:
        fields = row.split()
        if fields[1] == target and fields[3] == "0A":
            sockets.add("socket:[%s]" % fields[9])
    if not sockets:
        return False
    for fd in Path("/proc/%d/fd" % pid).iterdir():
        try:
            if os.readlink(fd) in sockets:
                return True
        except FileNotFoundError:
            continue
    return False


def process_memory(pid):
    fields = {}
    for line in Path("/proc/%d/status" % pid).read_text().splitlines():
        name, _, value = line.partition(":")
        if name in ("VmRSS", "VmHWM"):
            fields[name + "_kib"] = int(value.split()[0])
    return fields


def gpu_sample():
    smi = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    try:
        r = subprocess.run([smi, "--id=0", "--query-gpu=name,memory.total,memory.used,memory.free",
                            "--format=csv,noheader,nounits"], text=True, capture_output=True, timeout=10, check=True)
        name, total, used, free = r.stdout.strip().split(", ")
        return {"name": name, "total_mib": int(total), "used_mib": int(used), "free_mib": int(free)}
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def smoke(args, process, port, version, started, gpu_before):
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(path, body=None, timeout=5):
        data = json.dumps(body).encode() if body is not None else None
        req = Request("http://127.0.0.1:%d%s" % (port, path), data=data,
                      headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=timeout) as response:
            return json.load(response)

    while time.monotonic() - started < 240:
        if process.poll() is not None:
            raise RuntimeError("Server exited during startup with code %s" % process.returncode)
        if owned_listener(process.pid, port):
            try:
                if request("/health").get("status") == "ok":
                    break
            except HTTPError as e:
                if e.code != 503:
                    raise
            except (URLError, TimeoutError):
                pass
        time.sleep(0.2)
    else:
        raise RuntimeError("Owned server did not become ready within 240 s")
    ready_ms = round((time.monotonic() - started) * 1000, 3)
    if [m["id"] for m in request("/v1/models")["data"]] != [ALIAS]:
        raise RuntimeError("Owned server reported an unexpected model")
    gpu_loaded = gpu_sample()
    memory_ready = process_memory(process.pid)
    body = {"model": ALIAS, "messages": [{"role": "user", "content": PROMPT}],
            "temperature": 0, "seed": 42, "max_tokens": args.max_tokens,
            "cache_prompt": False, "stream": False,
            "chat_template_kwargs": {"reasoning_effort": "none", "enable_thinking": False}}
    begin = time.monotonic()
    reply = request("/v1/chat/completions", body, timeout=480)
    elapsed_ms = round((time.monotonic() - begin) * 1000, 3)
    choice = reply["choices"][0]
    answer = choice["message"].get("content") or ""
    after_request = gpu_sample()
    memory_after = process_memory(process.pid)
    roundtrips = []
    if args.token_check:
        for phrase in TOKEN_SAMPLE_INPUTS:
            ids = request("/tokenize", {"content": phrase, "add_special": False, "parse_special": False})["tokens"]
            if not isinstance(ids, list) or not ids or any(type(i) is not int or i < 0 for i in ids):
                raise ValueError("Tokenizer returned invalid numerical IDs")
            decoded = request("/detokenize", {"tokens": ids})["content"]
            roundtrips.append({"input": phrase, "ids": ids, "decoded": decoded,
                               "same_utf8_bytes": decoded.encode("utf-8") == phrase.encode("utf-8")})
    return {"model": args.model.name, "model_bytes": args.model.stat().st_size,
            "runtime": version, "binary": str(args.server), "core24": args.core24,
            "device": "CUDA0" if args.gpu_layers else "CPU", "gpu_layers_requested": args.gpu_layers,
            "context": args.ctx_size, "threads": args.threads, "batch": 64, "ubatch": 16, "parallel": 1,
            "seed": 42, "temperature": 0, "max_tokens": args.max_tokens,
            "prompt_cache": False, "warmup": False, "startup_to_health_ms": ready_ms,
            "prompt": PROMPT, "expected": "15", "answer": answer, "finish_reason": choice["finish_reason"],
            "pass": answer.strip() == "15" and choice["finish_reason"] == "stop",
            "request_wall_ms": elapsed_ms, "usage": reply.get("usage"), "server_timings": reply.get("timings"),
            "gpu_device_totals_before": gpu_before, "gpu_device_totals_ready": gpu_loaded,
            "gpu_device_totals_after_request": after_request, "tokenizer_roundtrips": roundtrips,
            "server_memory_ready": memory_ready, "server_memory_after_request": memory_after}


def terminate(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def save_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=path.name + ".", delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(report, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def main(args):
    cmd, env, version = runtime(args)
    port = free_port(args.port or (18767 if args.mode == "serve" else 0))
    cmd += ["--model", str(args.model), "--alias", ALIAS, "--host", "127.0.0.1", "--port", str(port),
            "--device", "CUDA0" if args.gpu_layers else "none", "--gpu-layers", str(args.gpu_layers),
            "--fit", "off", "--flash-attn", "auto", "--cache-type-k", "f16", "--cache-type-v", "f16",
            "--ctx-size", str(args.ctx_size), "--threads", str(args.threads),
            "--threads-batch", str(args.threads), "--threads-http", "2", "--batch-size", "64",
            "--ubatch-size", "16", "--log-verbosity", "4", "--parallel", "1", "--poll", "0", "--n-predict", str(args.max_tokens),
            "--no-warmup", "--no-ui", "--no-slots", "--no-cache-prompt", "--cache-ram", "0",
            "--no-context-shift", "--offline", "--no-mmproj", "--jinja", "--reasoning", "off",
            "--chat-template-kwargs", '{"reasoning_effort":"none","enable_thinking":false}']
    if args.mode == "serve":
        if args.native_observer:
            state = Path(os.getenv("XDG_STATE_HOME", Path.home()/".local/state"))/"anpm"
            events = (args.event_log or state/"native-events.jsonl").expanduser().resolve()
            if events in (args.model, args.server):
                raise ValueError("Choose a separate event journal")
            events.parent.mkdir(parents=True, exist_ok=True)
            env["ANPM_EVENTS"] = str(events)
            print("Inkling ordinary-inference observation journal " + str(events), flush=True)
        elif args.anpm_store:
            store = args.anpm_store.expanduser().resolve()
            state = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state")) / "anpm"
            events = (args.event_log or state / "native-events.jsonl").expanduser().resolve()
            if store == events or {store, events} & {args.model, args.server}:
                raise ValueError("Choose distinct files for the model, binary, graph and event journal")
            store.parent.mkdir(parents=True, exist_ok=True)
            events.parent.mkdir(parents=True, exist_ok=True)
            # Prompt IDs bind the rendered date. The engine fingerprint binds numerical behavior.
            binaries = {file.resolve() for file in args.server.parent.glob("*.so*") if file.is_file()}
            binaries.add(args.server)
            identity = {
                "model_sha256": sha256(args.model),
                "binaries": {file.name: sha256(file) for file in sorted(binaries)},
                "settings": cmd[cmd.index("--device"):],
                "backend_env": {k: v for k, v in env.items() if k.startswith(("GGML_", "CUDA_", "NVIDIA_"))},
                "gpu": subprocess.check_output(["/usr/lib/wsl/lib/nvidia-smi",
                        "--query-gpu=uuid,driver_version,name", "--format=csv,noheader"], text=True).strip(),
            }
            profile = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            env.update(ANPM_PROFILE=profile, ANPM_STORE=str(store), ANPM_EVENTS=str(events))
            print("ANPM runtime " + json.dumps({"store": str(store), "events": str(events), "profile": profile,
                                                "identity": identity}, sort_keys=True), flush=True)
        if not args.raw_prompt:
            env["TZ"] = args.timezone
            cmd.extend(["--chat-template", calendar_template(args)])
        print("Serving %s at http://127.0.0.1:%d/v1 (Ctrl-C to stop)" % (ALIAS, port), flush=True)
        os.chdir(args.server.parent)
        os.execvpe(cmd[0], cmd, env)
    before = gpu_sample()
    with tempfile.TemporaryFile(mode="w+b") as log:
        started = time.monotonic()
        process = subprocess.Popen(cmd, env=env, cwd=args.server.parent, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        try:
            try:
                result = smoke(args, process, port, version, started, before)
            finally:
                terminate(process)
        except Exception:
            if process.returncode:
                log.seek(0)
                lines = log.read().decode(errors="replace").splitlines()
                diagnostics = [line for line in lines if any(term in line.lower() for term in
                               ("error", "failed to", "out of memory", "invalid device"))]
                print("\n".join(diagnostics[-8:]), file=sys.stderr)
            raise
        log.seek(0)
        output = log.read().decode(errors="replace")
        # Keep bounded runtime diagnostics. Never record reasoning fields from a response.
        match = re.search(r"offloaded (\d+)/(\d+) layers to GPU", output)
        result["placement_log"] = [line.strip() for line in output.splitlines() if any(v in line for v in ("repeating layers to GPU", "layers to GPU", "model buffer size", "KV buffer size", "compute buffer size"))][:28]
        result["server_argv"] = cmd
        result["kv_k_type_requested"] = "f16"
        result["kv_v_type_requested"] = "f16"
        result["flash_attention_requested"] = "auto"
        result["attention_config_log"] = [line.strip() for line in output.splitlines()
                                          if any(term in line.lower() for term in
                                                 ("flash_attn", "flash attention", "k (f16)", "v (f16)"))][:20]
        result["gpu_layers_reported"] = list(map(int, match.groups())) if match else None
        if not re.search(r"(?:general\.architecture[^\n]*=|arch\s*=)\s*inkling2_loop\b", output):
            raise RuntimeError("Runtime log did not confirm the inkling2_loop architecture")
        result["architecture"] = "inkling2_loop"
        result["answer_pass"] = result["pass"]
        if args.gpu_layers:
            placed = result["gpu_layers_reported"]
            result["placement_pass"] = bool(placed and placed[1] > 0 and placed[0] == min(args.gpu_layers, placed[1]))
        else:
            placed = result["gpu_layers_reported"]
            result["placement_pass"] = placed is None or placed[0] == 0
        result["pass"] = (result["answer_pass"] and result["placement_pass"]
                          and all(item["same_utf8_bytes"] for item in result["tokenizer_roundtrips"]))
    result["gpu_device_totals_after_shutdown"] = gpu_sample()
    # Hash after the measurements so verification does not populate the OS model page cache before startup.
    result["sha256"] = {"model": sha256(args.model), "server": sha256(args.server)}
    result["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if args.output:
        save_report(args.output, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["pass"] else 1


def interrupted(signum, frame):
    raise KeyboardInterrupt(signal.Signals(signum).name)


if __name__ == "__main__":
    args = cli()
    if args.mode == "smoke":
        signal.signal(signal.SIGTERM, interrupted)
    try:
        sys.exit(main(args))
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError, IndexError, KeyboardInterrupt) as exc:
        detail = str(exc) or type(exc).__name__
        if args.output:
            save_report(args.output, {"pass": False, "error": detail, "model": str(args.model),
                                      "binary": str(args.server), "gpu_layers_requested": args.gpu_layers})
        sys.exit(detail)
