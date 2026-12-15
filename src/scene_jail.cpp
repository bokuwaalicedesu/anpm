// Trusted setup, with no scene source available until the namespace is sealed.
// Only the worker and the inert AST parser receive job data.
#include <nlohmann/json.hpp>
#include <dlfcn.h>
#include <fcntl.h>
#include <linux/capability.h>
#include <linux/securebits.h>
#include <sched.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>
namespace fs = std::filesystem;
using namespace std;
using json = nlohmann::json;
namespace {
void need(bool ok, const string &why) {
    if (!ok)
        throw runtime_error(why);
}
void sys(int rc, const string &why) {
    if (rc < 0)
        throw system_error(errno, generic_category(), why);
}
string read_line(const fs::path &p) {
    string s;
    ifstream file(p);
    need(bool(getline(file, s)), "missing control " + p.string());
    return s;
}
void check_controller(const string &unit) {
    auto entry = read_line("/proc/self/cgroup");
    need(entry.starts_with("0::/"), "cgroup v2 required");
    auto dir = fs::path("/sys/fs/cgroup") / entry.substr(4);
    need(dir.filename() == unit + ".service" && unit.starts_with("anpm-scene-"), "unexpected render service");
    need(read_line(dir / "memory.max") == "1073741824" && read_line(dir / "memory.swap.max") == "0" &&
             read_line(dir / "pids.max") == "192",
         "missing job limits");
}
void mount_at(const char *src, const fs::path &dest, const char *kind, unsigned long flags,
              const char *opts = nullptr) {
    sys(::mount(src, dest.c_str(), kind, flags, opts), "mount " + dest.string());
}
constexpr unsigned long ro = MS_RDONLY | MS_NOSUID | MS_BIND | MS_REMOUNT;
constexpr unsigned long scratch = MS_NOSUID | MS_NODEV | MS_NOEXEC;
void readonly_mount(const fs::path &root, const fs::path &source, const fs::path &to, bool device = false) {
    auto target = root / to.relative_path();
    fs::create_directories(target.parent_path());
    if (fs::is_directory(source))
        fs::create_directory(target);
    else {
        need(fs::exists(source), "missing renderer runtime");
        ofstream(target).close();
    }
    mount_at(source.c_str(), target, nullptr, MS_BIND);
    mount_at(nullptr, target, nullptr, ro | (device ? 0 : MS_NODEV));
}
void isolate(const fs::path &root, const fs::path &node, const fs::path &browser, bool gpu, bool parser) {
    mount_at("tmpfs", root, "tmpfs", MS_NODEV | MS_NOSUID, "size=16m,nr_inodes=1024,mode=755");
    for (auto dir : {"tmp", "proc", "dev/shm", "usr/lib", "bin", "etc", "app"})
        fs::create_directories(root / dir);
    fs::create_symlink("usr/lib", root / "lib");
    fs::create_symlink("usr/lib64", root / "lib64");
    for (auto dir : {"/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/etc/fonts", "/usr/share/fonts",
                     "/usr/share/fontconfig"})
        if (fs::is_directory(dir))
            readonly_mount(root, dir, dir);
    readonly_mount(root, node, "/bin/node");
    if (!parser)
        readonly_mount(root, browser.parent_path(), "/browser");
    string entry = parser ? "parse_scene.mjs" : "worker.mjs";
    fs::path module(ANPM_RENDERER_ROOT);
    readonly_mount(root, module / "node_modules", "/app/node_modules");
    if (!parser)
        readonly_mount(root, module / "dist", "/app/dist");
    readonly_mount(root, module / entry, "/app/" + entry);
    for (auto dev : {"/dev/null", "/dev/zero", "/dev/random", "/dev/urandom"})
        readonly_mount(root, dev, dev, true);
    if (gpu) {
        if (fs::is_character_file("/dev/dxg"))
            readonly_mount(root, "/dev/dxg", "/dev/dxg", true);
        if (fs::is_directory("/dev/dri"))
            for (const auto &d : fs::directory_iterator("/dev/dri"))
                if (d.is_character_file() && d.path().filename().string().starts_with("renderD"))
                    readonly_mount(root, d.path(), d.path(), true);
        for (auto src : {"/usr/lib/wsl/lib", "/usr/lib/wsl/drivers", "/usr/share/vulkan/icd.d",
                         "/usr/share/glvnd/egl_vendor.d", "/usr/share/drirc.d", "/usr/share/libdrm"})
            if (fs::is_directory(src))
                readonly_mount(root, src, src);
    }
    mount_at("tmpfs", root / "tmp", "tmpfs", scratch, "size=128m,nr_inodes=8192,mode=1777");
    mount_at("tmpfs", root / "dev/shm", "tmpfs", scratch, "size=64m,nr_inodes=8192,mode=1777");
    fs::create_directory(root / "tmp/home");
    mount_at("proc", root / "proc", "proc", scratch | MS_RDONLY);
    auto mask = root / "proc-mask";
    ofstream(mask).close();
    for (auto item : {"cmdline", "config.gz", "keys", "key-users", "kallsyms", "kcore", "kmsg", "iomem",
                      "ioports", "slabinfo", "timer_list", "interrupts", "sysrq-trigger"}) {
        auto file = root / "proc" / item;
        if (fs::exists(file)) {
            mount_at(mask.c_str(), file, nullptr, MS_BIND);
            mount_at(nullptr, file, nullptr, ro | MS_NOEXEC | MS_NODEV);
        }
    }
    fs::remove(mask);
    fs::create_symlink("/proc/self/fd", root / "dev/fd");
    int i = 0;
    for (auto f : {"stdin", "stdout", "stderr"})
        fs::create_symlink("/proc/self/fd/" + to_string(i++), root / "dev" / f);
    mount_at(nullptr, root, nullptr, ro | MS_NODEV);
    sys(chroot(root.c_str()), "chroot");
    sys(chdir("/app"), "chdir");
#ifdef SYS_close_range
    if (syscall(SYS_close_range, 3u, ~0u, 0u) != 0)
#endif
    {
        for (int fd = 3; fd < 1048576; fd++)
            close(fd);
    }
}
// libseccomp's public ABI. Focal ships the runtime separately from the development headers.
struct Comparison {
    unsigned int arg;
    int op;
    uint64_t a, b;
};
template <class T> T symbol(void *lib, const char *name) {
    void *ptr = dlsym(lib, name);
    need(ptr, "missing seccomp export");
    return reinterpret_cast<T>(ptr);
}
void lockdown(void *lib, int last) {
    for (int cap = 0; cap <= last; cap++)
        sys(prctl(PR_CAPBSET_DROP, cap, 0, 0, 0), "drop capability");
    sys(prctl(PR_SET_SECUREBITS,
              SECBIT_NOROOT | SECBIT_NOROOT_LOCKED | SECBIT_NO_SETUID_FIXUP | SECBIT_NO_SETUID_FIXUP_LOCKED,
              0, 0, 0),
        "securebits");
    __user_cap_header_struct header{_LINUX_CAPABILITY_VERSION_3, 0};
    __user_cap_data_struct data[2]{};
    sys(syscall(SYS_capset, &header, data), "drop all capabilities");
    sys(prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0), "no new privileges");
    auto init = symbol<void *(*)(uint32_t)>(lib, "seccomp_init");
    auto resolve = symbol<int (*)(const char *)>(lib, "seccomp_syscall_resolve_name");
    auto add =
        symbol<int (*)(void *, uint32_t, int, unsigned, const Comparison *)>(lib, "seccomp_rule_add_array");
    auto load = symbol<int (*)(void *)>(lib, "seccomp_load");
    auto release = symbol<void (*)(void *)>(lib, "seccomp_release");
    auto ctx = init(0x7fff0000u);
    need(ctx, "no seccomp context");
    auto deny = [&](const char *name, int ec = EPERM, Comparison test = {}) {
        int n = resolve(name);
        need(n >= 0 && add(ctx, 0x50000u | ec, n, test.op ? 1 : 0, test.op ? &test : nullptr) == 0,
             string("seccomp ") + name);
    };
    for (auto name : {"socket", "socketpair"})
        deny(name, EAFNOSUPPORT, {0, 1, AF_UNIX, 0});
    for (auto name : {"bpf", "ptrace", "process_vm_readv", "process_vm_writev", "perf_event_open", "keyctl",
                      "add_key", "request_key", "io_uring_setup", "mount", "umount2", "setns", "unshare",
                      "pivot_root", "open_by_handle_at", "sched_setaffinity"})
        deny(name);
    deny("clone3", ENOSYS);
    for (uint64_t flag : {CLONE_NEWNS, CLONE_NEWCGROUP, CLONE_NEWUTS, CLONE_NEWIPC, CLONE_NEWUSER,
                          CLONE_NEWPID, CLONE_NEWNET})
        deny("clone", EPERM, {0, 7, flag, flag});
    need(load(ctx) == 0, "seccomp activation failed");
    release(ctx);
}
void check() {
    for (auto path : {"/home", "/root", "/mnt/c", "/mnt/wslg", "/run/user", "/proc/2", "/sys", "/dev/dxg",
                      "/var/lib", "/etc/passwd", "/etc/shadow", "/etc/resolv.conf", ANPM_RENDERER_ROOT})
        need(!fs::exists(path), "host path exposed");
    need(!getenv("ANPM_TEST_CREDENTIAL") && ifstream("/proc/cmdline").peek() == EOF, "private state exposed");
    cpu_set_t cpus;
    sys(sched_getaffinity(0, sizeof(cpus), &cpus), "CPU affinity");
    need(CPU_COUNT(&cpus) <= 2, "CPU cap");
    for (int i = 0; i < 3; i++) {
        struct stat st {};
        sys(fstat(i, &st), "fd check");
        need(S_ISFIFO(st.st_mode) || S_ISSOCK(st.st_mode), "unsafe inherited fd");
    }
    for (auto &it : fs::directory_iterator("/proc/self/fd"))
        need(stoi(it.path().filename()) <= 3, "extra fd");
    ifstream status("/proc/self/status");
    string text((istreambuf_iterator<char>(status)), {});
    need(text.find("CapEff:\t0000000000000000") != string::npos &&
             prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) == 1,
         "privileges retained");
    for (int family : {AF_INET, AF_INET6, AF_VSOCK})
        need(socket(family, SOCK_STREAM, 0) < 0 && errno == EAFNOSUPPORT, "permitted socket family");
    cout << json{{"ok", true},
                 {"report",
                  {{"isolation_self_test", "passed"},
                   {"effective_capabilities", 0},
                   {"cpu_count", CPU_COUNT(&cpus)},
                   {"closed_nonlocal_sockets", true},
                   {"pid", getpid()}}}}
                .dump()
         << endl;
}
} // namespace
int main(int argc, char **argv) try {
    need(argc == 6 && getpid() == 1 && getuid() == 0 && getgid() == 0, "expected mapped namespace init");
    string unit = argv[1], mode = argv[3], backend = argv[4];
    bool gpu = backend == "hardware", parser = mode == "parse";
    need((backend == "software" || gpu) && (mode == "render" || mode == "self-test" || parser),
         "invalid sandbox options");
    check_controller(unit);
    auto tool = fs::canonical(fs::path(ANPM_RENDERER_ROOT) / ".toolchain");
    auto node = fs::canonical(tool / "node/bin/node"), browser = fs::canonical(tool / "chromium");
    need(node.string().starts_with(tool.string() + "/") &&
             browser.string().starts_with(tool.string() + "/") &&
             fs::is_regular_file(browser.parent_path() / "libEGL.so"),
         "renderer toolchain unavailable");
    int last = stoi(read_line("/proc/sys/kernel/cap_last_cap"));
    auto library = dlopen("libseccomp.so.2", RTLD_NOW | RTLD_LOCAL);
    need(library, "seccomp unavailable");
    cpu_set_t cpus, subset;
    CPU_ZERO(&subset);
    sys(sched_getaffinity(0, sizeof(cpus), &cpus), "get affinity");
    for (unsigned i = 0; i < CPU_SETSIZE && CPU_COUNT(&subset) < 2; i++)
        if (CPU_ISSET(i, &cpus))
            CPU_SET(i, &subset);
    sys(sched_setaffinity(0, sizeof(subset), &subset), "restrict CPU");
    auto limit = [](int which, rlim_t n) {
        rlimit l{n, n};
        sys(setrlimit(which, &l), "rlimit");
    };
    limit(RLIMIT_NOFILE, 256);
    limit(RLIMIT_FSIZE, 48u << 20);
    limit(RLIMIT_CPU, clamp(stoi(argv[5]), 1, 60));
    umask(0077);
    isolate(argv[2], node, browser, gpu, parser);
    lockdown(library, last);
    if (mode == "self-test") {
        check();
        return 0;
    }
    string chrome = "CHROMIUM_PATH=/browser/" + browser.filename().string();
    const char *env[] = {"HOME=/tmp/home",
                         "TMPDIR=/tmp",
                         "PATH=/bin",
                         "LANG=C.UTF-8",
                         "ANPM_SCENE_JAIL=1",
                         "ANPM_BROWSER_SANDBOX=outer",
                         chrome.c_str(),
                         "FONTCONFIG_PATH=/etc/fonts",
                         gpu ? "LD_LIBRARY_PATH=/usr/lib/wsl/lib" : nullptr,
                         nullptr};
    const char *args[] = {"/bin/node", "--max-old-space-size=160",
                          parser ? "/app/parse_scene.mjs" : "/app/worker.mjs", nullptr};
    execve(args[0], const_cast<char **>(args), const_cast<char **>(env));
    throw system_error(errno, generic_category(), "isolated node");
} catch (const exception &e) {
    cerr << e.what() << endl;
    return 1;
}
