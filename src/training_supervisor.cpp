#include "anpm/graph_codec.h"
#include "anpm/ram_guard.h"
#include "transport_internal.hpp"

#include <fcntl.h>
#include <signal.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

extern char **environ;

namespace anpm::transport_detail {

namespace {

bool is_wsl_kernel() {
    struct utsname u {};
    if (::uname(&u) != 0) return false;
    std::string rel(u.release);
    for (char &c : rel) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return rel.find("microsoft") != std::string::npos;
}

int decode_wait_status(int wstatus) {
    if (WIFEXITED(wstatus)) return WEXITSTATUS(wstatus);
    if (WIFSIGNALED(wstatus)) return -WTERMSIG(wstatus);
    return 1;
}

void stop_child_pgrp(pid_t &child_pid) {
    if (child_pid <= 0) return;
    int wstatus = 0;
    pid_t w = ::waitpid(child_pid, &wstatus, WNOHANG);
    if (w == child_pid || (w < 0 && errno == ECHILD)) {
        child_pid = -1;
        return;
    }

    if (::kill(-child_pid, SIGTERM) < 0 && errno == ESRCH) {
        while (::waitpid(child_pid, &wstatus, 0) < 0 && errno == EINTR) {}
        child_pid = -1;
        return;
    }

    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(2);
    while (std::chrono::steady_clock::now() < deadline) {
        w = ::waitpid(child_pid, &wstatus, WNOHANG);
        if (w == child_pid || (w < 0 && errno == ECHILD)) {
            child_pid = -1;
            return;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }

    ::kill(-child_pid, SIGKILL);
    while (::waitpid(child_pid, &wstatus, 0) < 0 && errno == EINTR) {}
    child_pid = -1;
}

struct ChildGuard {
    pid_t &pid;
    ~ChildGuard() { stop_child_pgrp(pid); }
};

pid_t spawn_supervised_child(const char *const *argv, size_t argc) {
    std::vector<std::string> arg_storage;
    arg_storage.reserve(argc);
    for (size_t i = 0; i < argc; ++i) {
        arg_storage.emplace_back(argv[i]);
    }
    std::vector<char *> child_argv;
    child_argv.reserve(argc + 1);
    for (auto &s : arg_storage) child_argv.push_back(s.data());
    child_argv.push_back(nullptr);

    const std::string sup_prefix = "ANPM_RAM_SUPERVISOR_PID=";
    const std::string sup_entry = sup_prefix + std::to_string(static_cast<long>(::getpid()));

    std::vector<std::string> env_storage;
    if (environ) {
        for (char **ep = environ; *ep != nullptr; ++ep) {
            std::string_view entry(*ep);
            if (entry.rfind(sup_prefix, 0) == 0) continue;
            env_storage.emplace_back(entry);
        }
    }
    env_storage.push_back(sup_entry);

    std::vector<char *> child_envp;
    child_envp.reserve(env_storage.size() + 1);
    for (auto &s : env_storage) child_envp.push_back(s.data());
    child_envp.push_back(nullptr);

    int err_pipe[2] = {-1, -1};
    if (::pipe2(err_pipe, O_CLOEXEC) != 0) {
        throw TransportError("pipe2() failed for training supervisor", errno);
    }

    pid_t pid = ::fork();
    if (pid < 0) {
        int e = errno;
        ::close(err_pipe[0]);
        ::close(err_pipe[1]);
        throw TransportError("fork() failed for training supervisor", e);
    }
    if (pid == 0) {
        ::close(err_pipe[0]);
        if (::setsid() < 0) {
            int e = errno;
            ssize_t ignored = ::write(err_pipe[1], &e, sizeof(e));
            (void)ignored;
            ::_exit(127);
        }
        ::execvpe(child_argv[0], child_argv.data(), child_envp.data());
        int e = errno;
        ssize_t ignored = ::write(err_pipe[1], &e, sizeof(e));
        (void)ignored;
        ::_exit(127);
    }

    ::close(err_pipe[1]);
    int child_err = 0;
    ssize_t n = 0;
    while (true) {
        n = ::read(err_pipe[0], &child_err, sizeof(child_err));
        if (n < 0 && errno == EINTR) continue;
        break;
    }
    ::close(err_pipe[0]);

    if (n > 0) {
        int wstatus = 0;
        while (::waitpid(pid, &wstatus, 0) < 0 && errno == EINTR) {}
        throw TransportError(
            std::string("Failed to execute supervised command: ") + std::strerror(child_err),
            child_err);
    }
    return pid;
}

} // namespace

} // namespace anpm::transport_detail

using namespace anpm::transport_detail;

extern "C" {

int anpm_supervise_command_ex(const char *const *argv, size_t argc,
                              const char *report_path, double interval_s,
                              int floor_percent, int include_wsl_host,
                              anpm_headroom_sample_cb sample_cb, void *ctx,
                              int *exit_code_out, char **report_json_out) {
    clear_error();
    if (report_json_out) *report_json_out = nullptr;
    try {
        if (!argv || argc == 0) {
            throw TransportError("Supervised command requires a non-empty argv");
        }
        for (size_t i = 0; i < argc; ++i) {
            if (!argv[i]) {
                throw TransportError("Supervised command argv contains NULL element");
            }
        }
        if (argv[0][0] == '\0') {
            throw TransportError("Supervised command argv[0] must be non-empty");
        }
        if (!std::isfinite(interval_s) || interval_s <= 0.0) {
            throw TransportError("Supervisor polling interval must be a finite positive number");
        }
        if (floor_percent < 0 || floor_percent > 100) {
            throw TransportError("RAM reserve floor_percent must be in 0..100");
        }

        json data = {
            {"schema", "anpm.memory-stop.v1"},
            {"started", iso_utc_now()},
            {"floor_percent", floor_percent},
            {"interval_seconds", interval_s},
            {"sample_count", 0},
            {"minimum_percent", json::object()},
        };

        pid_t child_pid = -1;
        ChildGuard child_guard{child_pid};
        int exit_code = 0;

        while (true) {
            char *sample_out = nullptr;
            int rc = 0;
            bool free_with_store = false;
            if (sample_cb != nullptr) {
                rc = sample_cb(ctx, &sample_out);
            } else {
                rc = anpm_ram_require_headroom(floor_percent, include_wsl_host ? 1 : 0, &sample_out);
                free_with_store = true;
            }

            std::string sample_str;
            if (sample_out) {
                sample_str = sample_out;
                if (free_with_store) {
                    anpm_store_free(sample_out);
                } else {
                    std::free(sample_out);
                }
            }

            if (rc == 1) {
                json snap = json::parse(sample_str);
                if (!snap.is_object()) {
                    throw TransportError("Invalid RAM snapshot object");
                }
                json &mins = data["minimum_percent"];
                for (auto it = snap.begin(); it != snap.end(); ++it) {
                    double pct = it.value().at("available_percent").get<double>();
                    double prev = mins.contains(it.key()) ? mins[it.key()].get<double>() : 100.0;
                    mins[it.key()] = std::min(prev, pct);
                }
                data["sample_count"] = data["sample_count"].get<int64_t>() + 1;
            } else {
                stop_child_pgrp(child_pid);
                exit_code = 75;
                std::string reason;
                json stop_sample = json::object();
                if (rc == 0 && !sample_str.empty()) {
                    try {
                        json err_obj = json::parse(sample_str);
                        if (err_obj.is_object()) {
                            if (err_obj.contains("message") && err_obj["message"].is_string()) {
                                reason = err_obj["message"].get<std::string>();
                            }
                            if (err_obj.contains("snapshot") && err_obj["snapshot"].is_object()) {
                                stop_sample = err_obj["snapshot"];
                            }
                        }
                    } catch (...) {
                        reason = sample_str;
                    }
                } else {
                    if (sample_cb != nullptr) {
                        reason = sample_str.empty()
                                     ? "Training stopped because RAM headroom could not be measured"
                                     : sample_str;
                    } else {
                        const char *se = anpm_store_last_error();
                        reason = (se && se[0] != '\0')
                                     ? std::string(se)
                                     : "Training stopped because RAM headroom could not be measured";
                    }
                }
                if (reason.empty()) {
                    reason = "Training stopped due to insufficient RAM headroom";
                }
                data["status"] = "stopped_for_ram";
                data["reason"] = reason;
                data["stop_sample"] = stop_sample;
                std::fprintf(stderr, "%s\n", reason.c_str());
                std::fflush(stderr);
                break;
            }

            if (child_pid < 0) {
                child_pid = spawn_supervised_child(argv, argc);
            }

            auto wait_dur = std::chrono::duration_cast<std::chrono::steady_clock::duration>(
                std::chrono::duration<double>(interval_s));
            auto tick_deadline = std::chrono::steady_clock::now() + wait_dur;
            bool child_exited = false;
            while (true) {
                int wstatus = 0;
                pid_t w = ::waitpid(child_pid, &wstatus, WNOHANG);
                if (w == child_pid) {
                    exit_code = decode_wait_status(wstatus);
                    child_pid = -1;
                    data["status"] = (exit_code == 0) ? "complete" : "child_failed";
                    child_exited = true;
                    break;
                }
                if (w < 0 && errno != EINTR) {
                    child_pid = -1;
                    exit_code = 1;
                    data["status"] = "child_failed";
                    child_exited = true;
                    break;
                }
                auto now = std::chrono::steady_clock::now();
                if (now >= tick_deadline) break;
                auto rem = tick_deadline - now;
                auto step = std::min(rem, std::chrono::duration_cast<decltype(rem)>(
                                              std::chrono::milliseconds(10)));
                std::this_thread::sleep_for(step);
            }
            if (child_exited) break;
        }

        stop_child_pgrp(child_pid);
        data["finished"] = iso_utc_now();
        data["exit_code"] = exit_code;

        if (report_path && report_path[0] != '\0') {
            save_report_atomic(std::filesystem::path(report_path), data, false);
        }
        if (exit_code_out) *exit_code_out = exit_code;
        if (report_json_out) {
            *report_json_out = dup_string(data.dump(-1, ' ', false, json::error_handler_t::strict));
        }
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_supervise_command(const char *const *argv, size_t argc,
                           const char *report_path, double interval_s,
                           int *exit_code_out, char **report_json_out) {
    return anpm_supervise_command_ex(argv, argc, report_path, interval_s, 10,
                                     is_wsl_kernel() ? 1 : 0, nullptr, nullptr,
                                     exit_code_out, report_json_out);
}

} // extern "C"
