#include "scene_render.hpp"
#include <openssl/evp.h>
#include <openssl/rand.h>
#include <openssl/sha.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/file.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <unistd.h>
#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <memory>

namespace anpm::scene {
using namespace std;
void require(bool condition, const string &message) {
    if (!condition)
        throw runtime_error(message);
}
double ms(Clock::time_point start) { return chrono::duration<double, milli>(Clock::now() - start).count(); }
namespace {
constexpr size_t max_output = 16u << 20;
string hex(const unsigned char *data, size_t count) {
    string s;
    for (size_t i = 0; i < count; ++i) {
        s += "0123456789abcdef"[data[i] >> 4];
        s += "0123456789abcdef"[data[i] & 15];
    }
    return s;
}
struct Fd {
    int fd = -1;
    explicit Fd(int v = -1) : fd(v) {}
    Fd(const Fd &) = delete;
    ~Fd() { reset(); }
    void reset() {
        if (fd != -1)
            close(fd);
        fd = -1;
    }
};
void all(int fd, string_view bytes) {
    while (!bytes.empty()) {
        auto n = ::write(fd, bytes.data(), bytes.size());
        if (n < 0 && errno == EINTR)
            continue;
        require(n > 0, "Could not save scene asset");
        bytes.remove_prefix(n);
    }
}
void write_new(const fs::path &p, const string &data) {
    Fd fd(open(p.c_str(), O_WRONLY | O_NOFOLLOW | O_CLOEXEC | O_CREAT | O_EXCL, 0600));
    require(fd.fd >= 0, "Asset path is not available: " + p.string());
    all(fd.fd, data);
    require(fsync(fd.fd) == 0, "Cannot sync asset");
}
struct Pipes {
    Fd input, output;
    Pipes() {
        int p[2];
        require(pipe2(p, O_CLOEXEC) == 0, "pipe");
        input.fd = p[0];
        output.fd = p[1];
    }
};
volatile sig_atomic_t cancelled = 0;
void cancel(int) { cancelled = 1; }
void run_args(const vector<string> &args) {
    vector<char *> ptrs;
    for (auto &s : args)
        ptrs.push_back(const_cast<char *>(s.c_str()));
    ptrs.push_back(nullptr);
    execv(ptrs[0], ptrs.data());
    _exit(126);
}
void stop_service(const string &unit) {
    pid_t p = fork();
    if (!p)
        run_args({"/usr/bin/timeout", "4", "/usr/bin/systemctl", "--user", "stop", unit + ".service"});
    if (p > 0)
        while (waitpid(p, nullptr, 0) < 0 && errno == EINTR) {
        }
}
string pipe_request(const vector<string> &args, string_view source, int timeout, const string &service) {
    Pipes in, out, err;
    signal(SIGPIPE, SIG_IGN);
    signal(SIGTERM, cancel);
    signal(SIGINT, cancel);
    auto until = Clock::now() + chrono::seconds(timeout + 3);
    pid_t child = fork();
    require(child >= 0, "Cannot launch isolated renderer");
    if (!child) {
        if (setsid() < 0 || dup2(in.input.fd, 0) < 0 || dup2(out.output.fd, 1) < 0 ||
            dup2(err.output.fd, 2) < 0)
            _exit(127);
        signal(SIGPIPE, SIG_DFL);
        run_args(args);
    }
    in.input.reset();
    out.output.reset();
    err.output.reset();
    string stdout_text, stderr_text;
    int status = 0;
    bool alive = true;
    try {
        for (int fd : {in.output.fd, out.input.fd, err.input.fd})
            require(fcntl(fd, F_SETFL, O_NONBLOCK) == 0, "Cannot bound renderer I/O");
        while (alive || out.input.fd != -1 || err.input.fd != -1) {
            require(!cancelled && Clock::now() < until,
                    cancelled ? "Renderer cancelled" : "Renderer exceeded wall limit");
            if (source.empty())
                in.output.reset();
            pollfd fds[] = {{in.output.fd, POLLOUT, 0}, {out.input.fd, POLLIN, 0}, {err.input.fd, POLLIN, 0}};
            const int rc = poll(fds, 3, 15);
            if (rc < 0 && errno == EINTR)
                continue;
            require(rc >= 0, "Renderer I/O failure");
            if (fds[0].revents) {
                auto n = ::write(in.output.fd, source.data(), source.size());
                if (n > 0)
                    source.remove_prefix(n);
                else if (errno != EINTR && errno != EAGAIN)
                    in.output.reset();
            }
            auto consume = [](Fd &fd, string &s, size_t cap) {
                char buf[32768];
                auto n = read(fd.fd, buf, sizeof buf);
                if (n < 0 && (errno == EAGAIN || errno == EINTR))
                    return;
                if (n <= 0) {
                    fd.reset();
                    return;
                }
                require(s.size() + size_t(n) <= cap, "Renderer exceeded its output limit");
                s.append(buf, n);
            };
            if (fds[1].revents)
                consume(out.input, stdout_text, max_output);
            if (fds[2].revents)
                consume(err.input, stderr_text, 24u << 10);
            if (alive) {
                auto pid = waitpid(child, &status, WNOHANG);
                require(pid >= 0 || errno == EINTR, "Cannot monitor renderer");
                alive = pid != child;
            }
        }
        if (stdout_text.empty())
            throw runtime_error("Isolated render unavailable. " + stderr_text.substr(0, 1500));
        require(WIFEXITED(status), "Invalid worker exit");
        if (WEXITSTATUS(status) != 0)
            require(json::parse(stdout_text).at("ok") == false, "Invalid worker status");
        return stdout_text;
    } catch (...) {
        if (alive) {
            kill(-child, SIGKILL);
            kill(child, SIGKILL);
            while (waitpid(child, nullptr, 0) < 0 && errno == EINTR) {
            }
        }
        if (!service.empty())
            stop_service(service);
        throw;
    }
}
string decode_png(const string &b64, int w, int h) {
    require(!b64.empty() && b64.size() <= max_output && b64.size() % 4 == 0, "Invalid image size");
    string bytes(b64.size() / 4 * 3, '\0');
    int n = EVP_DecodeBlock(reinterpret_cast<unsigned char *>(bytes.data()),
                            reinterpret_cast<const unsigned char *>(b64.data()), int(b64.size()));
    require(n >= 45, "Invalid image encoding");
    n -= b64.ends_with("==") ? 2 : b64.ends_with("=") ? 1 : 0;
    bytes.resize(n);
    require(bytes.compare(0, 16, "\x89PNG\r\n\x1a\n\0\0\0\rIHDR", 16) == 0, "Invalid PNG signature");
    auto word = [&](int i) {
        uint32_t v = 0;
        for (int k = 0; k < 4; k++)
            v = v * 256 + static_cast<unsigned char>(bytes[i + k]);
        return v;
    };
    require(word(16) == uint32_t(w) && word(20) == uint32_t(h), "Wrong output dimensions");
    return bytes;
}
} // namespace
string id() {
    unsigned char bytes[16];
    require(RAND_bytes(bytes, 16) == 1, "No entropy");
    return hex(bytes, 16);
}
string hash(const string &content) {
    unsigned char data[32];
    SHA256(reinterpret_cast<const unsigned char *>(content.data()), content.size(), data);
    return hex(data, 32);
}
string file(const fs::path &p, size_t cap) {
    Fd fd(open(p.c_str(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC));
    struct stat st {};
    require(fd.fd >= 0 && fstat(fd.fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0 &&
                size_t(st.st_size) <= cap,
            "Missing or invalid scene asset: " + p.filename().string());
    string s(st.st_size, '\0');
    size_t pos = 0;
    while (pos < s.size()) {
        auto n = read(fd.fd, s.data() + pos, s.size() - pos);
        if (n < 0 && errno == EINTR)
            continue;
        require(n > 0, "Cannot read asset");
        pos += n;
    }
    return s;
}
void save(const fs::path &p, const string &s) { write_new(p, s); }
void write(const fs::path &p, const json &j) {
    auto tmp = p.parent_path() / ("." + id());
    write_new(tmp, j.dump(2, ' ', false, json::error_handler_t::replace) + "\n");
    fs::rename(tmp, p);
    Fd fd(open(p.parent_path().c_str(), O_CLOEXEC | O_DIRECTORY | O_RDONLY));
    require(fd.fd >= 0 && fsync(fd.fd) == 0, "Cannot sync asset directory");
}
Scratch::Scratch() {
    char path[] = "/tmp/anpm-v2scene-XXXXXX";
    require(mkdtemp(path), "Temporary storage unavailable");
    dir = path;
}
Scratch::~Scratch() {
    error_code ec;
    fs::remove_all(dir, ec);
}
json Renderer::invoke(string mode, string data, string selected) {
    auto start = Clock::now();
    Scratch tmp;
    auto user_dir = fs::path("/run/user") / to_string(getuid());
    auto lock = fs::is_directory(user_dir)
                    ? user_dir / "anpm-scene-render.lock"
                    : fs::path("/tmp") / ("anpm-scene-" + to_string(getuid()) + ".lock");
    Fd guard(open(lock.c_str(), O_RDWR | O_CLOEXEC | O_NOFOLLOW | O_CREAT, 0600));
    require(guard.fd >= 0 && flock(guard.fd, LOCK_EX | LOCK_NB) == 0,
            "One isolated scene worker may run at a time");
    require(timeout >= 1 && timeout <= 60 && (selected == "software" || selected == "hardware"),
            "Invalid render limits");
    // In externally provisioned deployments the same job limits must be present
    // on the caller's existing transient unit. The jail independently checks all three.
    const char *service = getenv("ANPM_SCENE_CONTAINER");
    const string unit = service ? service : "anpm-scene-" + id();
    vector<string> cmd;
    if (!service)
        cmd = {"/usr/bin/systemd-run",
               "--user",
               "--quiet",
               "--wait",
               "--collect",
               "--pipe",
               "--unit=" + unit,
               "-p",
               "Type=exec",
               "-p",
               "KillMode=control-group",
               "-p",
               "TimeoutStopSec=1",
               "-p",
               "RuntimeMaxSec=" + to_string(timeout),
               "-p",
               "MemoryMax=1073741824",
               "-p",
               "MemorySwapMax=0",
               "-p",
               "TasksMax=192",
               "-p",
               "NoNewPrivileges=yes",
               "-p",
               "LimitCORE=0"};
    const auto jail = fs::canonical("/proc/self/exe").parent_path() / "anpm-scene-jail";
    cmd.insert(cmd.end(), {"/usr/bin/env",
                           "-i",
                           "PATH=/usr/bin:/bin",
                           "LANG=C.UTF-8",
                           "/usr/bin/unshare",
                           "--user",
                           "--map-root-user",
                           "--mount",
                           "--propagation",
                           "private",
                           "--pid",
                           "--fork",
                           "--kill-child",
                           "--ipc",
                           "--uts",
                           "--net",
                           jail.string(),
                           unit,
                           tmp.dir.string(),
                           mode,
                           selected,
                           to_string(timeout)});
    auto raw = pipe_request(cmd, data, timeout, service ? "" : unit);
    auto result = json::parse(raw, [](int depth, json::parse_event_t, const json &) {
        require(depth <= 160, "Nested parser output limit");
        return true;
    });
    if (mode == "parse")
        return result;
    require(result.at("ok").is_boolean() && result.at("report").is_object(), "Malformed worker report");
    result["report"]["sandbox"] = {{"service", unit},
                                   {"network", "private namespace, AF_UNIX only"},
                                   {"memory_max_bytes", 1073741824},
                                   {"swap_max_bytes", 0},
                                   {"task_limit", 192},
                                   {"cpu_count_max", 2},
                                   {"wall_limit_s", timeout},
                                   {"tmpfs_mib", 128},
                                   {"shm_mib", 64},
                                   {"stdout_limit_bytes", max_output},
                                   {"gpu_device_access", selected == "hardware"},
                                   {"wall_ms", ms(start)}};
    return result;
}
json Renderer::parse(const string &source) {
    require(!source.empty() && source.size() <= 32768, "ASG1 compiler input up to 32 KiB");
    return invoke("parse", source, "software");
}
json Renderer::render(const fs::path &folder, int w, int h) {
    require(!fs::exists(folder / "renderer.json") && !fs::exists(folder / "scene.png"),
            "Existing render assets");
    auto source = file(folder / "scene.mjs", 128u << 10);
    json report;
    try {
        string selected = backend;
        json probe;
        if (selected == "hardware") {
            try {
                auto p = invoke("render", json{{"probe", true}, {"backend", selected}}.dump(), selected);
                probe = p["report"];
                if (!p.at("ok").get<bool>() || probe.value("backend", "") != "hardware")
                    selected = "software";
            } catch (const exception &e) {
                probe = {{"error", e.what()}};
                selected = "software";
            }
        }
        auto result = invoke(
            "render", json{{"width", w}, {"height", h}, {"source", source}, {"backend", selected}}.dump(),
            selected);
        report = result.at("report");
        report["ok"] = result.at("ok");
        if (!probe.is_null()) {
            report["hardware_probe"] = probe;
            report["requested_backend"] = backend;
        }
        require(report.at("ok") == true && report.at("status") == "rendered",
                report.value("error", "Scene failed the renderer checks"));
        auto png = decode_png(result.at("png_base64"), w, h);
        save(folder / "scene.png", png);
        write(folder / "renderer.json", report);
        return report;
    } catch (const exception &e) {
        if (report.is_null())
            report = {{"status", "sandbox_error"}};
        report["ok"] = false;
        report["error"] = e.what();
        write(folder / "renderer.json", report);
        throw;
    }
}
} // namespace anpm::scene
