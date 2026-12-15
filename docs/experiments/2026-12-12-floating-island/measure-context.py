"""Sample the running observer and device totals without invoking model inference."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

with urlopen("http://127.0.0.1:18769/props", timeout=4) as response:
    props = json.load(response)
with urlopen("http://127.0.0.1:18769/health", timeout=4) as response:
    health = json.load(response)
text = subprocess.check_output(["/usr/lib/wsl/lib/nvidia-smi","--query-gpu=name,memory.total,memory.used,memory.free","--format=csv,noheader,nounits"], text=True)
card, total, used, free = text.strip().split(", ")
host_avail = int(next(x for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable:")).split()[1]) * 1024
result = dict(utc=datetime.now(timezone.utc).isoformat(), runtime=props["anpm_runtime"],
              build=props["build_info"], slots=props["total_slots"], context=props["default_generation_settings"]["n_ctx"],
              model=props["model_path"], health=health, device=card, device_total_MiB=int(total), device_used_MiB=int(used),
              device_free_MiB=int(free), wsl_available_bytes=host_avail)
Path(sys.argv[1]).write_text(json.dumps(result,indent=2)+"\n")
print(result)
