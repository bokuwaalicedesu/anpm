"""Run a Three.js scene worker in an ephemeral WSL Linux security boundary."""
import argparse
import asyncio
import base64
import binascii
import fcntl
import json
import os
from pathlib import Path
import signal
import struct
import subprocess
import sys
import tempfile
from time import monotonic
from uuid import uuid4

MODULE = Path(__file__).resolve().parent
MAX_SOURCE = 128 * 1024
MAX_JOB = MAX_SOURCE * 6 + 8192   # Escaped UTF-8 source in JSON.
MAX_STDOUT = 16 * 1024 * 1024
MAX_STDERR = 24 * 1024
MAX_PIXELS = 2097152
RAM = 1073741824
TASKS = 192


def dimensions(width, height):
    if type(width) != int or type(height) != int or not (1 <= width <= 2048 and 1 <= height <= 2048) or width * height > MAX_PIXELS:
        raise ValueError("Invalid dimensions (1–2048 per side, at most 2,097,152 pixels)")
    return width, height


def checked_job(job, backend):
    if not isinstance(job, dict) or backend not in ("software", "hardware"):
        raise ValueError("Expected a JSON job with a software or hardware backend")
    width, height = dimensions(job.get("width", 1024), job.get("height", 768))
    if job.get("probe") is True:
        return dict(probe=True, width=64, height=64, backend=backend)
    source = job.get("source")
    if not isinstance(source, str) or not source or len(source.encode("utf-8")) > MAX_SOURCE:
        raise ValueError("A nonempty scene module up to 128 KiB is required")
    return dict(source=source, width=width, height=height, backend=backend)


def command(unit, root, node, browser, backend, timeout, mode):
    return ["/usr/bin/systemd-run", "--user", "--quiet", "--wait", "--collect", "--pipe",
            "--unit=" + unit, "-p", "Type=exec", "-p", "KillMode=control-group",
            "-p", "TimeoutStopSec=1", "-p", "RuntimeMaxSec=" + str(timeout),
            "-p", f"MemoryMax={RAM}", "-p", "MemorySwapMax=0", "-p", f"TasksMax={TASKS}",
            "-p", "NoNewPrivileges=yes", "-p", "LimitCORE=0",
            "/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "LANG=C.UTF-8",
            "/usr/bin/unshare", "--user", "--map-root-user", "--mount", "--propagation", "private",
            "--pid", "--fork", "--kill-child", "--ipc", "--uts", "--net",
            "/usr/bin/python3", "-I", "-B", str(MODULE/"scene_jail.py"),
            unit, str(root), str(node), str(browser), backend, str(timeout), mode]


def stop(unit):
    for action in (["kill", "--signal=KILL"], ["stop"]):
        try:
            subprocess.run(["/usr/bin/systemctl", "--user", *action, unit + ".service"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=4, check=False)
        except subprocess.TimeoutExpired:
            continue


async def bounded(pipe, limit):
    data = bytearray()
    while True:
        chunk = await pipe.read(65536)
        if not chunk:
            return bytes(data)
        if len(data) + len(chunk) > limit:
            raise ValueError("Renderer exceeded its output limit")
        data.extend(chunk)


async def communicate(proc, body):
    async def send():
        try:
            proc.stdin.write(body)
            await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()
    _, stdout, stderr, status = await asyncio.gather(send(), bounded(proc.stdout, MAX_STDOUT),
                                                      bounded(proc.stderr, MAX_STDERR), proc.wait())
    return stdout, stderr, status


class ServiceFailure(RuntimeError):
    def __init__(self, unit, message):
        super().__init__(message)
        self.unit = unit


async def run(job, node, browser, timeout, mode):
    unit = "anpm-scene-" + uuid4().hex
    started = monotonic()
    backend = job["backend"]
    with tempfile.TemporaryDirectory(prefix="anpm-render-mount-") as root:
        proc = await asyncio.create_subprocess_exec(*command(unit, root, node, browser, backend, timeout, mode),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True)
        success = False
        try:
            output, stderr, rc = await asyncio.wait_for(communicate(proc, json.dumps(job).encode()), timeout+3)
            try:
                result = json.loads(output)
            except (ValueError, UnicodeError):
                # Limit diagnostics. Tracebacks from trusted setup remain available when no scene ever ran.
                msg = stderr.decode("utf-8", "replace")[-3000:] or "Service returned no structured reply"
                raise RuntimeError(f"Render service exited {rc}. {msg}")
            if not isinstance(result, dict) or not isinstance(result.get("report"), dict) or type(result.get("ok")) != bool:
                raise ValueError("Invalid worker response")
            if result["ok"] and rc != 0:
                raise RuntimeError(f"Successful worker reply with service exit {rc}")
            result["report"]["sandbox"] = dict(network="private namespace; AF_UNIX only", service=unit,
                memory_max_bytes=RAM, swap_max_bytes=0, task_limit=TASKS, cpu_count_max=2,
                wall_limit_s=timeout, tmpfs_mib=128, shm_mib=64, stdout_limit_bytes=MAX_STDOUT,
                gpu_device_access=(backend=="hardware"), wall_ms=round((monotonic()-started)*1000,2))
            success = True
            return result
        except asyncio.TimeoutError:
            raise ServiceFailure(unit,"Renderer exceeded its wall time limit")
        except (OSError, ValueError, RuntimeError) as exc:
            raise ServiceFailure(unit,str(exc)) from exc
        finally:
            if not success:
                stop(unit)
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    await proc.wait()


def payload(args):
    if args.self_test:
        return dict(probe=True, width=64, height=64, backend="software")
    if args.scene:
        if not args.out:
            raise ValueError("--scene requires --out")
        with args.scene.open("rb") as f:
            raw = f.read(MAX_SOURCE+1)
        if len(raw)>MAX_SOURCE:
            raise ValueError("Scene exceeds 128 KiB")
        return checked_job(dict(source=raw.decode("utf-8"), width=args.width, height=args.height), args.backend or "software")
    if args.probe:
        return checked_job(dict(probe=True), args.backend or "hardware")
    raw = sys.stdin.buffer.read(MAX_JOB + 1)
    if len(raw)>MAX_JOB:
        raise ValueError("JSON job exceeds input limit")
    job = json.loads(raw)
    if not isinstance(job, dict):
        raise ValueError("Expected a JSON object")
    return checked_job(job, args.backend or job.get("backend", "software"))


def unpack_png(text, job):
    if not isinstance(text,str) or len(text)>MAX_STDOUT:
        raise ValueError("Missing or oversized image")
    image=base64.b64decode(text, validate=True)
    if len(image)<45 or image[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or struct.unpack(">II",image[16:24]) != (job["width"],job["height"]):
        raise ValueError("PNG dimensions or signature do not match job")
    return image


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene",type=Path)
    parser.add_argument("--out",type=Path, help="Existing result directory")
    parser.add_argument("--backend",choices=("hardware","software"))
    parser.add_argument("--width",type=int,default=1024)
    parser.add_argument("--height",type=int,default=768)
    parser.add_argument("--timeout",type=int,default=25)
    parser.add_argument("--node",type=Path,default=MODULE/".toolchain/node/bin/node")
    parser.add_argument("--chromium",type=Path,default=MODULE/".toolchain/chromium")
    parser.add_argument("--probe",action="store_true")
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.out and (not args.out.is_dir() or any((args.out/k).exists() or (args.out/k).is_symlink() for k in ("renderer.json","scene.png"))):
        parser.error("Choose an existing output directory with no renderer.json or scene.png")
    image = None
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    try:
        if sum(bool(x) for x in (args.probe,args.self_test,args.scene)) > 1 or not (1 <= args.timeout <= 60):
            raise ValueError("Choose one operation and a 1–60 second wall limit")
        job=payload(args)
        node,browser=args.node.resolve(strict=True),args.chromium.resolve(strict=True)
        # The production path must use the pinned, dedicated binary distribution.
        # Prevent an accidental --chromium /usr/bin/... from mounting all host tools.
        toolchain = (MODULE / ".toolchain").resolve()
        if toolchain not in browser.parents or toolchain not in node.parents:
            raise ValueError("Node and Chromium must come from the isolated module toolchain")
        if browser.name not in ("chrome-headless-shell","headless_shell","chrome") or not (browser.parent/"libEGL.so").is_file():
            raise ValueError("Expected an unpacked Chromium distribution with its own library directory")
        lock=Path(f"/run/user/{os.getuid()}/anpm-scene-render.lock")
        with lock.open("a") as handle:
            try:
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Another isolated render is active")
            probe_report = None
            if not job.get("probe") and job["backend"]=="hardware":
                try:
                    probe=asyncio.run(run(checked_job(dict(probe=True),"hardware"),node,browser,args.timeout,"render"))
                    probe_report=probe["report"]
                    accelerated=probe["ok"] and probe_report.get("backend")=="hardware"
                except ServiceFailure as exc:
                    probe_report=dict(status="probe_unavailable", service=exc.unit, error=str(exc)[:1500])
                    accelerated=False
                if not accelerated:
                    job["backend"]="software"
            result=asyncio.run(run(job,node,browser,args.timeout,"self-test" if args.self_test else "render"))
            if probe_report is not None:
                result["report"]["hardware_probe"]=probe_report
                result["report"]["requested_backend"]="hardware"
                if job["backend"]=="software":
                    result["report"]["backend_fallback_reason"]="Hardware acceleration unverified in the trusted probe"
        if result["ok"] and not job.get("probe"):
            image=unpack_png(result.get("png_base64"),job)
        if not result["ok"] or job.get("probe"):
            result.pop("png_base64",None)
    except ServiceFailure as exc:
        result=dict(ok=False, report=dict(status="sandbox_error",service=exc.unit,error=str(exc)[:3584]))
    except KeyboardInterrupt:
        result=dict(ok=False, report=dict(status="cancelled",error="Render job interrupted"))
    except (RuntimeError, OSError, ValueError, KeyError, binascii.Error) as exc:
        result=dict(ok=False,report=dict(status="sandbox_error", error=str(exc)[:3584]))
    if args.out:
        # Each result is an exclusive new file. Refuse to trample another experiment's artifacts.
        try:
            if image is not None:
                with (args.out/"scene.png").open("xb") as f:
                    f.write(image)
            report=dict(result["report"],ok=result["ok"])
            with (args.out/"renderer.json").open("x") as f:
                json.dump(report,f,ensure_ascii=False,indent=2)
                f.write("\n")
            result.pop("png_base64",None)
        except OSError as exc:
            print(str(exc),file=sys.stderr)
            return 1
    print(json.dumps(result,ensure_ascii=True,allow_nan=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
