"""Save the active multimodal study server's hardware, runtime and immutable file identities."""
import argparse
import hashlib
import json
import platform
from shutil import which
import subprocess
from pathlib import Path
from urllib.request import ProxyHandler, build_opener


def fingerprint(path):
    with open(path, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--endpoint", default="http://127.0.0.1:18773")
    args = parser.parse_args()
    client = build_opener(ProxyHandler({}))
    with client.open(args.endpoint + "/props", timeout=10) as response:
        props = json.load(response)
    unit = "anpm-article-vision"
    pid = output("systemctl", "--user", "show", unit, "-p", "MainPID", "--value")
    argv = Path("/proc", pid, "cmdline").read_bytes().decode().rstrip("\0").split("\0")
    files = [argv[0], props["model_path"], argv[argv.index("--mmproj") + 1]]
    if argv[argv.index("--port") + 1] != args.endpoint.rsplit(":", 1)[-1]:
        raise ValueError("The study unit and endpoint must describe the same process")
    gpu = output(which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free,driver_version", "--format=csv,noheader")
    record = {
        "props": {k: props[k] for k in ("build_info", "modalities", "model_path", "model_alias", "total_slots")},
        "generation_defaults": props["default_generation_settings"],
        "sha256": {path: fingerprint(path) for path in files},
        "python": platform.python_version(),
        "kernel": platform.release(),
        "gpu": gpu,
        "argv": argv,
    }
    args.destination.write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
