# The rendering boundary

The inference harness passes a string to a host-side Python controller. Only a Chromium worker evaluates that string. The trusted Node program, Playwright and the browser all run in a fresh Linux service and a private filesystem. Rendering can run with an inference server offline.

## What the job can access

- The filesystem contains read-only copies or bind mounts of the pinned browser distribution, Node binary, module packages, built browser assets, trusted worker, system runtime libraries and fonts. Writable storage consists of private, size-limited temporary filesystems for the browser profile and shared memory. No project checkout, home directory, credential file, Windows drive, desktop socket, host temporary directory or host root is mounted.
- A new user namespace maps one unprivileged host UID. The trusted initializer mounts a read-only root and private procfs, changes root and working directory, closes unrelated file descriptors and drops every capability. No-new-privileges, locked securebits and a seccomp filter remain active through execution. The job sees only its PID namespace. Host-wide diagnostic files such as the kernel command line are masked. Chromium uses its outer jail mode in this deployment.
- A fresh network namespace and a syscall filter restrict sockets to AF_UNIX. IPv4, IPv6 and VSOCK socket creation is rejected. Playwright exchanges browser data over local pipes. Its page responses are supplied from local assets. The process environment is constructed from an allowlist.
- The default software mode exposes no GPU device. A small trusted capability probe may access allowed render devices and driver libraries. An explicitly requested hardware scene first requires an identified hardware backend. Otherwise the controller uses the software job. Dedicated GPU memory is outside Linux's cgroup memory accounting. Leave the default in place during inference to reserve the accelerator.
- Each job has a kernel-enforced 1 GiB memory limit, zero swap, 192 threads/processes, at most two schedulable CPU cores, a 128 MiB temporary filesystem, 64 MiB shared memory and a bounded output pipe. The service wall limit defaults to 25 seconds. A killed namespace init takes its descendants with it. Systemd supervises the entire cgroup and enforces its own deadline even if the client disappears. Concurrent local renders share an exclusive lock.

## Verification

Run these from the module directory with the pinned dependencies built.

```bash
ANPM_TEST_CREDENTIAL=local-marker python3 sandbox.py --self-test
python3 -m unittest discover -s tests -p test_sandbox.py -v
```

The boundary test checks actual namespace PID, effective capabilities, inherited descriptors, socket rejections, cgroup files and absent filesystem paths. The deadline test runs an unproductive scene under a two-second service limit. It checks the result, absence of a PNG, service termination and removal of the job's cgroup. A separate test terminates the launcher with SIGTERM during a live job and checks prompt removal of its service cgroup. An abrupt SIGKILL to the launcher leaves the independent service deadline in effect. Setup fails if the current WSL installation cannot enforce the required isolation. The controller applies this same boundary to every inference mode.

System dependencies on Ubuntu include systemd user services with cgroup v2 memory and PID controllers, util-linux unshare, unprivileged user namespaces and libseccomp.so.2. Generated code and the host kernel still share a kernel. Its protection depends on the WSL kernel, systemd and graphics driver.
