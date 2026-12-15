"""Build the inference-only server from the pinned control's original C++ unit and CUDA build."""
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PIN = "19bc41dbb41e858eebc269b49ccdec1f0d28880c"
CONTEXT = Path("tools/server/server-context.cpp")
DATA = Path(os.environ.get("ANPM_ENGINE_DIR", Path(os.environ.get("XDG_DATA_HOME", Path.home()/".local/share"))/"anpm"))


def build():
    repo = DATA / "src/llama.cpp"
    base = DATA / "build/llama.cpp-b12622-cuda"
    out = DATA / "build/inkling-observer"
    patch = ROOT / "native/llama.cpp-b12622-observe.patch"
    header = ROOT / "native/diagnostics/inkling-observer.h"
    if subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip() != PIN:
        raise RuntimeError("Expected pinned b12622 checkout")
    manifest = base / "compile_commands.json"
    archive_src = base / "tools/server/libserver-context.a"
    dest = out / "bin/libllama-server-impl.so"
    binary = out / "bin/llama-server"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        inputs = (patch, header, Path(__file__), manifest, archive_src, base/"bin/libllama-server-impl.so")
        if dest.exists() and binary.exists() and all(p.stat().st_mtime_ns < dest.stat().st_mtime_ns for p in inputs):
            return binary
        source = out / CONTEXT
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(subprocess.check_output(["git","-C",repo,"show",f"{PIN}:{CONTEXT}"]))
        subprocess.run(["patch", "--batch", "--forward", "-p1", "-i", patch], cwd=out, check=True)
        shutil.copy2(header, source.parent/header.name)
        entries = json.loads(manifest.read_text())
        unit = next(c for c in entries if Path(c["file"]).resolve() == repo / CONTEXT)
        obj = out / "server-context.cpp.o"
        args = shlex.split(unit["command"])
        args[args.index(str(repo / CONTEXT))] = str(source)
        args[args.index("-o")+1] = str(obj)
        args.extend(["-iquote",str((repo / CONTEXT).parent)])
        subprocess.run(args, cwd=unit["directory"], check=True)
        archive = out / "libserver-context.a"
        shutil.copy2(archive_src, archive)
        subprocess.run(["ar","r",archive,obj], check=True)
        dest.parent.mkdir(exist_ok=True)
        for entry in (base / "bin").iterdir():
            if entry.name == dest.name:
                continue
            target = dest.parent / entry.name
            if entry.name == binary.name:
                temp = target.with_suffix(".new")
                shutil.copy2(entry, temp)
                temp.replace(target)
            elif not target.is_symlink():
                target.symlink_to(entry)
        ninja = next(line.split("=",1)[1] for line in (base/"CMakeCache.txt").read_text().splitlines()
                     if line.startswith("CMAKE_MAKE_PROGRAM:FILEPATH="))
        commands = subprocess.check_output([ninja,"-t","commands","bin/libllama-server-impl.so"],cwd=base,text=True)
        args = shlex.split(commands.splitlines()[-1].removeprefix(": && ").removesuffix(" && :"))
        args[args.index("tools/server/libserver-context.a")] = str(archive)
        temp = dest.with_suffix(".linking")
        args[args.index("-o")+1] = str(temp)
        subprocess.run(args, cwd=base, check=True)
        temp.replace(dest)
    return binary


if __name__ == "__main__":
    print(build())
