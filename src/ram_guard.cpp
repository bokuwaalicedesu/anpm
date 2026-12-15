#include "anpm/ram_guard.h"
#include "store_internal.hpp"

#include <cmath>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <poll.h>
#include <signal.h>
#include <sstream>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

namespace anpm::store_detail {
namespace {

namespace fs = std::filesystem;

bool is_wsl_kernel() {
    struct utsname u {};
    if (::uname(&u) != 0) return false;
    std::string rel(u.release);
    for (char &c : rel) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return rel.find("microsoft") != std::string::npos;
}

std::string trim(std::string s) {
    while (!s.empty() && std::isspace(static_cast<unsigned char>(s.back()))) s.pop_back();
    size_t i = 0;
    while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) ++i;
    return s.substr(i);
}

std::string read_text_file(const fs::path &p) {
    std::ifstream in(p);
    if (!in) throw std::runtime_error("Cannot open " + p.string());
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

struct HostProbe {
    std::mutex lock;
    pid_t pid = -1;
    int in_fd = -1;
    int out_fd = -1;

    ~HostProbe() { close_locked(); }

    void close_locked() {
        if (in_fd >= 0) { ::close(in_fd); in_fd = -1; }
        if (out_fd >= 0) { ::close(out_fd); out_fd = -1; }
        if (pid > 0) {
            int status = 0;
            bool done = false;
            for (int i = 0; i < 20; ++i) {
                if (::waitpid(pid, &status, WNOHANG) > 0) { done = true; break; }
                ::usleep(50000);
            }
            if (!done) {
                ::kill(pid, SIGKILL);
                ::waitpid(pid, &status, 0);
            }
            pid = -1;
        }
    }

    std::pair<uint64_t, uint64_t> query() {
        std::lock_guard guard(lock);
        if (pid < 0) {
            const char *ps = "/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0/powershell.exe";
            if (::access(ps, X_OK) != 0)
                throw std::runtime_error("powershell.exe not accessible for WSL host RAM probe");
            int to_child[2], from_child[2];
            if (::pipe(to_child) != 0)
                throw std::runtime_error("pipe() failed for host RAM probe");
            if (::pipe(from_child) != 0) {
                ::close(to_child[0]); ::close(to_child[1]);
                throw std::runtime_error("pipe() failed for host RAM probe");
            }
            pid_t child = ::fork();
            if (child < 0) {
                ::close(to_child[0]); ::close(to_child[1]);
                ::close(from_child[0]); ::close(from_child[1]);
                throw std::runtime_error("fork() failed for host RAM probe");
            }
            if (child == 0) {
                ::dup2(to_child[0], STDIN_FILENO);
                ::dup2(from_child[1], STDOUT_FILENO);
                int devnull = ::open("/dev/null", O_WRONLY);
                if (devnull >= 0) { ::dup2(devnull, STDERR_FILENO); ::close(devnull); }
                ::close(to_child[0]); ::close(to_child[1]);
                ::close(from_child[0]); ::close(from_child[1]);
                const char *cmd =
                    "Add-Type -AssemblyName Microsoft.VisualBasic; "
                    "$m=New-Object Microsoft.VisualBasic.Devices.ComputerInfo; "
                    "while ($null -ne [Console]::ReadLine()) { "
                    "[Console]::WriteLine(\"$($m.AvailablePhysicalMemory) $($m.TotalPhysicalMemory)\"); "
                    "[Console]::Out.Flush() }";
                ::execl("/init", "/init", ps, "-NoProfile", "-NonInteractive", "-NoLogo", "-Command", cmd, nullptr);
                ::_exit(127);
            }
            ::close(to_child[0]);
            ::close(from_child[1]);
            pid = child;
            in_fd = to_child[1];
            out_fd = from_child[0];
        }
        try {
            const char req[2] = {'?', '\n'};
            if (::write(in_fd, req, 2) != 2)
                throw std::runtime_error("Write to host RAM probe failed");
            std::string line;
            char ch = 0;
            while (true) {
                struct pollfd pfd { out_fd, POLLIN, 0 };
                int rc = ::poll(&pfd, 1, 5000);
                if (rc <= 0)
                    throw std::runtime_error("Windows physical memory counter timed out");
                ssize_t n = ::read(out_fd, &ch, 1);
                if (n <= 0)
                    throw std::runtime_error("Windows physical memory counter closed");
                if (ch == '\n') break;
                line.push_back(ch);
            }
            std::istringstream iss(line);
            uint64_t avail = 0, total = 0;
            if (!(iss >> avail >> total))
                throw std::runtime_error("Malformed Windows physical memory output");
            return {avail, total};
        } catch (...) {
            close_locked();
            throw;
        }
    }
};

HostProbe &host_probe() {
    static HostProbe probe;
    return probe;
}

std::map<std::string, std::pair<uint64_t, uint64_t>> cgroup_limits_cpp(
    const fs::path &proc, const fs::path &mount) {
    std::string text = read_text_file(proc / "self" / "cgroup");
    std::istringstream iss(text);
    std::string line;
    std::string v1, unified;
    bool has_v1 = false, has_unified = false;
    while (std::getline(iss, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.rfind("0::", 0) == 0 && !has_unified) {
            unified = line.substr(3);
            has_unified = true;
        }
        auto c1 = line.find(':');
        if (c1 != std::string::npos) {
            auto c2 = line.find(':', c1 + 1);
            if (c2 != std::string::npos && !has_v1) {
                std::string ctrls = line.substr(c1 + 1, c2 - c1 - 1);
                std::istringstream cs(ctrls);
                std::string tok;
                while (std::getline(cs, tok, ',')) {
                    if (tok == "memory") {
                        v1 = line.substr(c2 + 1);
                        has_v1 = true;
                        break;
                    }
                }
            }
        }
    }
    fs::path root;
    std::string subgroup, limit_file, current_file;
    if (has_v1) {
        root = mount / "memory";
        subgroup = v1;
        limit_file = "memory.limit_in_bytes";
        current_file = "memory.usage_in_bytes";
    } else if (has_unified) {
        root = mount;
        subgroup = unified;
        limit_file = "memory.max";
        current_file = "memory.current";
    } else {
        return {};
    }
    if (!fs::is_directory(root))
        throw std::runtime_error("Memory cgroup mount unavailable");
    while (!subgroup.empty() && subgroup.front() == '/')
        subgroup.erase(subgroup.begin());
    fs::path rel(subgroup);
    for (const auto &part : rel)
        if (part == "..")
            throw std::invalid_argument("Unresolvable memory cgroup");
    fs::path current = subgroup.empty() ? root : (root / rel);
    std::map<std::string, std::pair<uint64_t, uint64_t>> result;
    constexpr uint64_t MAX_LIMIT = 1ULL << 60;
    while (true) {
        if (!fs::is_directory(current))
            throw std::runtime_error("Unavailable memory cgroup " + current.string());
        fs::path cap = current / limit_file;
        if (fs::exists(cap)) {
            std::string raw = trim(read_text_file(cap));
            if (raw != "max") {
                uint64_t lim = std::stoull(raw);
                if (lim < MAX_LIMIT) {
                    int64_t used = std::stoll(trim(read_text_file(current / current_file)));
                    if (used < 0)
                        throw std::invalid_argument("Invalid cgroup usage");
                    uint64_t u = static_cast<uint64_t>(used);
                    uint64_t avail = u >= lim ? 0 : (lim - u);
                    std::string rel_str = fs::relative(current, root).string();
                    result["cgroup:" + rel_str] = {avail, lim};
                }
            }
        }
        if (current == root) break;
        current = current.parent_path();
    }
    return result;
}

json snapshot_cpp(bool include_wsl_host) {
    std::string meminfo = read_text_file("/proc/meminfo");
    std::istringstream iss(meminfo);
    std::string line;
    uint64_t mem_total = 0, mem_avail = 0;
    bool got_total = false, got_avail = false;
    while (std::getline(iss, line)) {
        auto colon = line.find(':');
        if (colon == std::string::npos) continue;
        std::string key = line.substr(0, colon);
        if (key == "MemTotal" || key == "MemAvailable") {
            std::istringstream vs(line.substr(colon + 1));
            uint64_t n = 0;
            std::string unit;
            if (!(vs >> n >> unit) || unit != "kB")
                throw std::invalid_argument("Unexpected unit for " + key);
            if (key == "MemTotal") { mem_total = n * 1024ULL; got_total = true; }
            else { mem_avail = n * 1024ULL; got_avail = true; }
        }
    }
    if (!got_total || !got_avail)
        throw std::runtime_error("Missing MemTotal or MemAvailable");

    std::map<std::string, std::pair<uint64_t, uint64_t>> counters;
    counters["linux"] = {mem_avail, mem_total};
    for (auto &[k, v] : cgroup_limits_cpp("/proc", "/sys/fs/cgroup"))
        counters[k] = v;
    if (include_wsl_host && is_wsl_kernel())
        counters["windows_host"] = host_probe().query();

    json snap = json::object();
    for (const auto &[scope, pair] : counters) {
        const auto [avail, total] = pair;
        if (total == 0 || avail > total)
            throw std::invalid_argument("Invalid capacity for " + scope);
        double pct = std::round((100.0 * static_cast<double>(avail) / static_cast<double>(total)) * 1000.0) / 1000.0;
        snap[scope] = {
            {"available_bytes", avail},
            {"total_bytes", total},
            {"available_percent", pct},
        };
    }
    return snap;
}

} // namespace
} // namespace anpm::store_detail

using namespace anpm::store_detail;

extern "C" {

int anpm_ram_cgroup_limits(const char *proc_dir, const char *cgroup_mount, char **out_json) {
    clear_error();
    try {
        if (!proc_dir || !cgroup_mount || !out_json)
            throw std::invalid_argument("Null argument");
        auto lims = cgroup_limits_cpp(proc_dir, cgroup_mount);
        json out = json::object();
        for (const auto &[k, v] : lims)
            out[k] = json::array({v.first, v.second});
        *out_json = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_ram_host_memory(uint64_t *available_bytes, uint64_t *total_bytes) {
    clear_error();
    try {
        if (!available_bytes || !total_bytes)
            throw std::invalid_argument("Null output pointer");
        auto [a, t] = host_probe().query();
        *available_bytes = a;
        *total_bytes = t;
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_ram_snapshot(int include_wsl_host, char **out_json) {
    clear_error();
    try {
        if (!out_json) throw std::invalid_argument("Null output pointer");
        auto snap = snapshot_cpp(include_wsl_host != 0);
        *out_json = dup_string(snap.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_ram_require_headroom(int floor_percent, int include_wsl_host, char **out_json) {
    clear_error();
    try {
        if (!out_json) throw std::invalid_argument("Null output pointer");
        auto snap = snapshot_cpp(include_wsl_host != 0);
        for (auto it = snap.begin(); it != snap.end(); ++it) {
            uint64_t avail = it.value().at("available_bytes").get<uint64_t>();
            uint64_t total = it.value().at("total_bytes").get<uint64_t>();
            double pct = it.value().at("available_percent").get<double>();
            if (static_cast<unsigned __int128>(avail) * 100ULL <=
                static_cast<unsigned __int128>(floor_percent) * total) {
                char msg[256];
                std::snprintf(msg, sizeof(msg),
                              "Training stopped at %.3f%% available RAM in %s (reserve %d%%).",
                              pct, it.key().c_str(), floor_percent);
                json err = {{"message", msg}, {"snapshot", snap}};
                *out_json = dup_string(err.dump());
                return 0;
            }
        }
        *out_json = dup_string(snap.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(std::string("Training stopped because RAM headroom could not be measured: ") + e.what());
        return -1;
    }
}

} // extern "C"
