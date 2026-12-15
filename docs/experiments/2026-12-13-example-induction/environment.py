"""Fingerprint the already running native model and record inference-relevant flags."""
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import platform
import subprocess
import sys

allowed = {"--alias","--ctx-size","--threads","--threads-batch","--batch-size","--ubatch-size","--device",
           "--gpu-layers","--flash-attn","--cache-type-k","--cache-type-v","--parallel","--fit","--port"}
apps = []
for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
    try:
        args = cmdline.read_bytes().decode().split("\x00")
        if Path(args[0]).name == "llama-server" and "--alias" in args and args[args.index("--alias")+1] == "anpm-inkling-2-mini":
            apps.append((cmdline.parent,args))
    except (OSError,UnicodeError):
        continue
if len(apps)!=1:
    raise RuntimeError("Expected the active native Inkling server")
proc,args=apps[0]
def describe(path):
    with path.open("rb") as f:
        digest=file_digest(f,"sha256").hexdigest()
    return dict(path=str(path),bytes=path.stat().st_size,sha256=digest)
model_path=Path(args[args.index("--model")+1]).resolve()
executable=(proc/"exe").resolve()
root=Path.home()/".local/share/anpm/src/llama.cpp"
out=dict(captured_utc=datetime.now(timezone.utc).isoformat(), model=describe(model_path), runtime=describe(executable),
         checkout_head=subprocess.check_output(["git","-C",root,"rev-parse","HEAD"],text=True).strip(),
         flags={k:args[i+1] for i,k in enumerate(args) if k in allowed}, backing_checkout="Recorded running executable digest identifies the build",
         kernel=platform.release(),cpu=platform.machine(), python=sys.version,
         gpu=subprocess.check_output(["nvidia-smi","--query-gpu=name,memory.total,driver_version","--format=csv,noheader"],text=True).strip())
with Path(__file__).with_suffix(".json").open("x") as f:
    json.dump(out,f,indent=2)
    f.write("\n")
