#include "anpm/portable_host.h"

#include <nlohmann/json.hpp>

#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <iostream>
#include <poll.h>
#include <string>
#include <unistd.h>

namespace {

int g_sig_pipe[2] = {-1, -1};

void handle_signal(int) {
    if (g_sig_pipe[1] >= 0) {
        char b = 1;
        ssize_t r = ::write(g_sig_pipe[1], &b, 1);
        (void)r;
    }
}

void print_usage(const char *prog) {
    std::cerr << "Usage: " << prog << " --store PATH [--host 127.0.0.1] [--port 18871] [--teach CAPABILITY LESSON_ID]\n";
}

} // namespace

int main(int argc, char **argv) {
    std::string store_path;
    std::string host = "127.0.0.1";
    std::string capability, lesson_id;
    long port = 18871;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--store" && i + 1 < argc) {
            store_path = argv[++i];
        } else if (arg == "--teach" && i + 2 < argc) {
            capability = argv[++i];
            lesson_id = argv[++i];
        } else if (arg == "--host" && i + 1 < argc) {
            host = argv[++i];
        } else if (arg == "--port" && i + 1 < argc) {
            const char *val = argv[++i];
            char *endp = nullptr;
            port = std::strtol(val, &endp, 10);
            if (!endp || *endp != '\0' || port < 0 || port > 65535) {
                std::cerr << "Invalid --port value: " << val << "\n";
                return 2;
            }
        } else if (arg == "-h" || arg == "--help") {
            print_usage(argv[0]);
            return 0;
        } else {
            print_usage(argv[0]);
            return 2;
        }
    }

    if (store_path.empty()) {
        std::cerr << "Missing required --store argument\n";
        print_usage(argv[0]);
        return 2;
    }

    if (!capability.empty()) {
        char *out = nullptr;
        int rc = anpm_portable_host_teach(store_path.c_str(), capability.c_str(), lesson_id.c_str(), &out);
        if (rc != 1 || !out) {
            std::cerr << "Native lesson failed: " << anpm_portable_last_error() << "\n";
            return 1;
        }
        std::cout << out << "\n";
        anpm_portable_free(out);
        return 0;
    }

    if (::pipe2(g_sig_pipe, O_CLOEXEC | O_NONBLOCK) != 0) {
        std::cerr << "Could not initialize signal handler pipe\n";
        return 1;
    }

    struct sigaction sa {};
    sa.sa_handler = handle_signal;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = SA_RESTART;
    ::sigaction(SIGINT, &sa, nullptr);
    ::sigaction(SIGTERM, &sa, nullptr);
    ::signal(SIGPIPE, SIG_IGN);

    anpm_portable_server *srv = nullptr;
    uint16_t bound_port = 0;
    if (anpm_portable_host_start(store_path.c_str(), host.c_str(),
                                   static_cast<uint16_t>(port), &srv, &bound_port) != 1) {
        std::cerr << "Could not start local teaching service: " << anpm_portable_last_error() << "\n";
        ::close(g_sig_pipe[0]);
        ::close(g_sig_pipe[1]);
        return 1;
    }

    nlohmann::json ready = {
        {"status", "listening"},
        {"host", host},
        {"port", bound_port},
    };
    std::cout << ready.dump() << std::endl;
    std::fflush(stdout);

    struct pollfd pfd {};
    pfd.fd = g_sig_pipe[0];
    pfd.events = POLLIN;
    while (true) {
        int rc = ::poll(&pfd, 1, -1);
        if (rc < 0 && errno == EINTR) continue;
        if (rc > 0 && (pfd.revents & POLLIN)) break;
    }

    anpm_portable_server_stop(srv);
    ::close(g_sig_pipe[0]);
    ::close(g_sig_pipe[1]);
    return 0;
}
