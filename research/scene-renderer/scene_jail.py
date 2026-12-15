"""Trusted namespace initializer. Invoked by sandbox.py before reading any scene code."""
import ctypes as C
import errno
import json
import os
from pathlib import Path
import resource
import sys

MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC = 1, 2, 4, 8
MS_BIND, MS_REMOUNT = 4096, 32
RAM = 1024 * 1024 * 1024
TASKS = 192
LIBC = C.CDLL(None, use_errno=True)
MODULE = Path(__file__).resolve().parent


def checked(value, label):
    if value < 0:
        error = C.get_errno()
        raise OSError(error, label + ": " + os.strerror(error))


def mount(source, target, kind=None, flags=0, options=None):
    def string(value):
        return os.fsencode(value) if value is not None else None

    checked(LIBC.mount(string(source), string(target), string(kind), C.c_ulong(flags), string(options)), str(target))


def verify_cgroup(unit):
    entry = next(l[3:] for l in Path("/proc/self/cgroup").read_text().splitlines() if l.startswith("0::"))
    group = Path("/sys/fs/cgroup") / entry.lstrip("/")
    if group.name != unit + ".service":
        raise RuntimeError("Renderer is outside its transient service")
    for file, expected in (("memory.max", RAM), ("memory.swap.max", 0), ("pids.max", TASKS)):
        if (group / file).read_text().strip() != str(expected):
            raise RuntimeError("Required cgroup control unavailable: " + file)
    return {"memory.max": RAM, "memory.swap.max": 0, "pids.max": TASKS}


def bind(root, source, destination, *, device=False):
    source, target = Path(source), root / destination.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        target.mkdir(exist_ok=True)
    else:
        if not source.exists():
            raise FileNotFoundError(source)
        target.touch()
    # A non-recursive bind omits any unexpected subordinate host mounts.
    mount(source, target, flags=MS_BIND)
    flags = MS_BIND | MS_REMOUNT | MS_RDONLY | MS_NOSUID
    mount(None, target, flags=flags | (0 if device else MS_NODEV))


def private_root(root, node, browser, backend, *, selftest=False):
    # All writes beneath this point are to scoped tmpfs instances. The host
    # directory is only an empty mount point owned by the launcher.
    mount("tmpfs", root, "tmpfs", MS_NOSUID | MS_NODEV, "size=16m,nr_inodes=1024,mode=755")
    for name in ("tmp", "proc", "dev/shm", "usr/lib", "bin", "etc", "app"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "lib").symlink_to("usr/lib")
    (root / "lib64").symlink_to("usr/lib64")
    bind(root, "/usr/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu")
    bind(root, "/usr/lib64", "/usr/lib64")
    for directory in ("/etc/fonts", "/usr/share/fonts", "/usr/share/fontconfig"):
        if Path(directory).is_dir():
            bind(root, directory, directory)
    if not selftest:
        bind(root, node, "/bin/node")
        bind(root, browser.parent, "/browser")
        for name in ("node_modules", "dist", "worker.mjs"):
            bind(root, MODULE / name, "/app/" + name)
    for name in ("null", "zero", "random", "urandom"):
        bind(root, "/dev/" + name, "/dev/" + name, device=True)
    if backend == "hardware":
        devices = [p for p in [Path("/dev/dxg"), *Path("/dev/dri").glob("renderD*")] if p.is_char_device()]
        for device in devices:
            bind(root, device, str(device), device=True)
        for directory in ("/usr/lib/wsl/lib", "/usr/lib/wsl/drivers", "/usr/share/vulkan/icd.d",
                          "/usr/share/glvnd/egl_vendor.d", "/usr/share/drirc.d", "/usr/share/libdrm"):
            if Path(directory).is_dir():
                bind(root, directory, directory)
    for name, megs in (("tmp", 128), ("dev/shm", 64)):
        mount("tmpfs", root / name, "tmpfs", MS_NODEV | MS_NOSUID | MS_NOEXEC,
              f"size={megs}m,nr_inodes=8192,mode=1777")
    (root / "tmp/home").mkdir(mode=0o700)
    mount("proc", root / "proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC | MS_RDONLY)
    # procfs is tied to the private PID namespace. Also mask host-wide diagnostic
    # files and kernel knobs that the renderer never needs to inspect.
    empty = root / "proc-mask"
    empty.touch()
    for name in ("cmdline", "config.gz", "keys", "key-users", "kallsyms", "kcore", "kmsg", "iomem",
                 "ioports", "slabinfo", "timer_list", "interrupts", "sysrq-trigger"):
        entry = root / "proc" / name
        if entry.exists():
            mount(empty, entry, flags=MS_BIND)
            mount(None, entry, flags=MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NOEXEC | MS_NODEV)
    empty.unlink()
    # Mount tree and chroot: no inherited directory fd or cwd can reference the
    # outer root. The fd table and all capabilities are stripped before exec.
    for name in ("stdin", "stdout", "stderr"):
        (root / "dev" / name).symlink_to("/proc/self/fd/" + str(("stdin","stdout","stderr").index(name)))
    (root / "dev/fd").symlink_to("/proc/self/fd")
    mount(None, root, flags=MS_REMOUNT | MS_BIND | MS_RDONLY | MS_NOSUID | MS_NODEV)
    os.chroot(root)
    os.chdir("/app")
    os.closerange(3, 1048576)


def restrict_kernel(sec):
    # Linux network namespaces alone do not cover every address family.
    # Chromium and Playwright communicate over existing pipes and local sockets.
    allow = 0x7fff0000
    ctx = None
    sec.seccomp_init.argtypes = [C.c_uint32]
    sec.seccomp_init.restype = C.c_void_p
    sec.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    sec.seccomp_rule_add_array.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint, C.c_void_p]
    sec.seccomp_load.argtypes = [C.c_void_p]
    sec.seccomp_release.argtypes = [C.c_void_p]
    class Cmp(C.Structure):
        _fields_ = [("arg", C.c_uint), ("op", C.c_uint), ("x", C.c_uint64), ("y", C.c_uint64)]
    ctx = sec.seccomp_init(allow)
    if not ctx:
        raise RuntimeError("seccomp initialization failed")
    try:
        def block(name, code=errno.EPERM, arg=None):
            nr = sec.seccomp_syscall_resolve_name(name.encode())
            if nr < 0:
                raise RuntimeError("Unknown syscall on this ABI: " + name)
            rc = sec.seccomp_rule_add_array(ctx, 0x00050000 | code, nr, int(arg is not None),
                                             C.byref(arg) if arg is not None else None)
            if rc < 0:
                raise OSError(-rc, "seccomp: " + name)
        for name in ("socket", "socketpair"):
            block(name, errno.EAFNOSUPPORT, Cmp(0, 1, 1, 0))  # SCMP_CMP_NE, AF_UNIX
        for name in ("bpf", "ptrace", "process_vm_writev", "process_vm_readv", "perf_event_open",
                     "keyctl", "add_key", "request_key", "io_uring_setup", "mount", "umount2",
                     "setns", "unshare", "pivot_root", "open_by_handle_at", "sched_setaffinity"):
            block(name)
        block("clone3", errno.ENOSYS)
        for flag in (0x00020000, 0x02000000, 0x04000000, 0x08000000, 0x10000000, 0x20000000, 0x40000000):
            block("clone", errno.EPERM, Cmp(0, 7, flag, flag))  # SCMP_CMP_MASKED_EQ
        rc = sec.seccomp_load(ctx)
        if rc < 0:
            raise OSError(-rc, "Cannot load renderer seccomp policy")
    finally:
        sec.seccomp_release(ctx)


def lock_down(sec, cap_last):
    for cap in range(cap_last + 1):
        checked(LIBC.prctl(24, cap, 0, 0, 0), "drop capability bound")
    checked(LIBC.prctl(28, 15, 0, 0, 0), "lock securebits")  # NOROOT and NO_SETUID_FIXUP
    zeros = (C.c_uint32 * 6)()
    header = (C.c_uint32 * 2)(0x20080522, 0)
    checked(LIBC.capset(C.byref(header), C.byref(zeros)), "drop capabilities")
    checked(LIBC.prctl(38, 1, 0, 0, 0), "no new privileges")
    restrict_kernel(sec)


def main():
    unit, root_name, node_name, browser_name, backend, timeout, mode = sys.argv[1:]
    if os.getpid() != 1 or os.getuid() != 0 or os.getgid() != 0:
        raise RuntimeError("Expected an isolated PID namespace init with mapped uid/gid")
    if backend not in ("software", "hardware"):
        raise ValueError("Unknown backend")
    verified = verify_cgroup(unit)
    cap_last = int(Path("/proc/sys/kernel/cap_last_cap").read_text())
    root, browser = Path(root_name), Path(browser_name)
    sec = C.CDLL("libseccomp.so.2", use_errno=True)
    # Also limits aggregate runnable CPU even where WSL does not delegate CPUQuota.
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_FSIZE, (48 << 20, 48 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (int(timeout), int(timeout)))
    os.umask(0o077)
    private_root(root, Path(node_name), browser, backend, selftest=(mode == "self-test"))
    lock_down(sec, cap_last)
    env = {"HOME": "/tmp/home", "TMPDIR": "/tmp", "PATH": "/bin", "LANG": "C.UTF-8",
           "ANPM_SCENE_JAIL": "1", "ANPM_BROWSER_SANDBOX": "outer",
           "CHROMIUM_PATH": "/browser/" + browser.name, "FONTCONFIG_PATH": "/etc/fonts"}
    if backend == "hardware":
        env["LD_LIBRARY_PATH"] = "/usr/lib/wsl/lib"
    if mode == "self-test":
        # Use already-loaded Python code; no interpreter or tools are mounted.
        import socket
        hidden = ["/home", "/root", "/mnt/c", "/mnt/wslg", "/run/user", "/proc/2", "/sys", "/dev/dxg",
                  "/var/lib", "/etc/passwd", "/etc/shadow", "/etc/resolv.conf", str(MODULE)]
        assert not any(Path(x).exists() for x in hidden)
        assert "ANPM_TEST_CREDENTIAL" not in os.environ
        assert Path("/proc/cmdline").read_bytes() == b""
        assert all(os.readlink("/proc/self/fd/" + str(i)).startswith(("pipe:[", "socket:[")) for i in (0, 1, 2)), [os.readlink("/proc/self/fd/" + str(i)) for i in (0, 1, 2)]
        assert len(os.sched_getaffinity(0)) <= 2
        assert sorted(os.listdir("/proc/self/fd")) == ["0", "1", "2", "3"]
        status = Path("/proc/self/status").read_text()
        assert "CapEff:\t0000000000000000" in status and "NoNewPrivs:\t1" in status
        for family in (socket.AF_INET, socket.AF_INET6, 40):  # includes AF_VSOCK
            try:
                socket.socket(family, socket.SOCK_STREAM)
            except OSError as exc:
                assert exc.errno == errno.EAFNOSUPPORT
            else:
                raise AssertionError("Non-Unix socket was allowed")
        checks = dict(confirmed_absent=hidden, inherited_secret_absent=True, descriptors="only stdin, stdout, stderr via pipes or local sockets",
                      effective_capabilities=0, pid=os.getpid(), no_new_privileges=True,
                      rejected_socket_families=["IPv4", "IPv6", "VSOCK"], cgroup=verified,
                      usable_cpu_count=len(os.sched_getaffinity(0)), boot_command_line_masked=True)
        print(json.dumps(dict(ok=True, report=dict(isolation_self_test="passed", checks=checks))), flush=True)
    else:
        os.execve("/bin/node", ["/bin/node", "--max-old-space-size=160", "/app/worker.mjs"], env)


if __name__ == "__main__":
    # Preload self-test modules before the jail drops filesystem access.
    import socket
    main()
