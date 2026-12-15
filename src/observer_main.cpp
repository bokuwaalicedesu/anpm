// Standalone native bootstrap for the pinned, inference-only Inkling observer.
#include "anpm/ram_guard.h"
#include <cstdlib>
#include <dlfcn.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <nlohmann/json.hpp>
#include <string>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>
namespace fs = std::filesystem;
using namespace std;
static string env(const char *name, string fallback) {
    auto s = getenv(name);
    return s && *s ? s : fallback;
}
static string calendar(fs::path lib, const fs::path &model) {
    auto *so = dlopen(lib.c_str(), RTLD_NOW | RTLD_LOCAL);
    if (!so)
        throw runtime_error(dlerror());
    struct Params {
        bool no_alloc;
        void **ctx;
    };
    auto symbol = [&](const char *n) {
        auto p = dlsym(so, n);
        if (!p)
            throw runtime_error(dlerror());
        return p;
    };
    auto ctx = reinterpret_cast<void *(*)(const char *, Params)>(symbol("gguf_init_from_file"))(
        model.c_str(), {true, nullptr});
    if (!ctx)
        throw runtime_error("Invalid model metadata");
    auto k = reinterpret_cast<int64_t (*)(void *, const char *)>(symbol("gguf_find_key"))(
        ctx, "tokenizer.chat_template");
    if (k < 0 ||
        reinterpret_cast<int (*)(void *, int64_t)>(symbol("gguf_get_kv_type"))(ctx, k) != 8)
        throw runtime_error("Missing chat template");
    string s =
        reinterpret_cast<const char *(*)(void *, int64_t)>(symbol("gguf_get_val_str"))(ctx, k);
    reinterpret_cast<void (*)(void *)>(symbol("gguf_free"))(ctx);
    dlclose(so);
    return R"({%- if not (anpm_clock_supplied is defined and anpm_clock_supplied) -%}{%- set messages = [{'role': 'system', 'content': "Current local calendar date in Asia/Tokyo: " ~ strftime_now('%A, %Y-%m-%d')}] + messages -%}{%- endif -%})" +
           s;
}
int main(int argc, char **argv) try {
    if (argc == 2 && string(argv[1]) == "--check-props") {
        nlohmann::json obj;
        cin >> obj;
        return obj.value("anpm_runtime", "") == "inkling-observer-v1" ? 0 : 1;
    }
    if (argc != 1)
        throw runtime_error("anpm-observer [--check-props]");
    auto home = env("HOME", "");
    fs::path root = env("ANPM_ENGINE_DIR", env("XDG_DATA_HOME", home + "/.local/share") + "/anpm");
    auto server = fs::canonical(root / "build/inkling-observer/bin/llama-server");
    auto path = server.parent_path();
    auto model = fs::canonical(
        env("ANPM_INKLING_MODEL", (root / "models/Inkling-2-Mini-8GB-32K.gguf").string()));
    fs::path events =
        fs::absolute(env("ANPM_EVENTS", env("XDG_STATE_HOME", home + "/.local/state") +
                                            "/anpm/native-events.jsonl"));
    if (fs::exists(events) && (fs::equivalent(events, server) || fs::equivalent(events, model)))
        throw runtime_error("Invalid event path");
    char *msg = nullptr;
    if (anpm_ram_require_headroom(10, 1, &msg) != 1)
        throw runtime_error(msg ? msg : "Insufficient headroom");
    fs::create_directories(events.parent_path());
    setenv("ANPM_EVENTS", events.c_str(), 1);
    setenv("TZ", "Asia/Tokyo", 1);
    unsetenv("ANPM_STORE");
    unsetenv("ANPM_PROFILE");
    setenv("LD_LIBRARY_PATH", (path.string() + ":/usr/lib/wsl/lib").c_str(), 1);
    int fds[2];
    if (pipe(fds))
        throw runtime_error("version pipe");
    pid_t pid = fork();
    if (pid < 0)
        throw runtime_error("version process");
    if (pid == 0) {
        close(fds[0]);
        dup2(fds[1], 1);
        dup2(fds[1], 2);
        close(fds[1]);
        execl(server.c_str(), server.c_str(), "--version", nullptr);
        _exit(1);
    }
    close(fds[1]);
    char buf[1024];
    string v;
    while (true) {
        auto n = read(fds[0], buf, sizeof buf);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            break;
        v.append(buf, n);
    }
    close(fds[0]);
    int st = 0;
    if (waitpid(pid, &st, 0) != pid || st || v.find("commit 19bc41d") == string::npos)
        throw runtime_error("Expected pinned observer 19bc41d");
    vector<string> args = {server.string(),
                           "--model",
                           model.string(),
                           "--load-mode",
                           env("ANPM_OBSERVER_LOAD_MODE","dio"),
                           "--alias",
                           "anpm-inkling-2-mini",
                           "--host",
                           "127.0.0.1",
                           "--port",
                           "18769",
                           "--device",
                           "CUDA0",
                           "--gpu-layers",
                           "99",
                           "--fit",
                           "off",
                           "--flash-attn",
                           "auto",
                           "--cache-type-k",
                           "f16",
                           "--cache-type-v",
                           "f16",
                           "--ctx-size",
                           "4096",
                           "--threads",
                           "4",
                           "--threads-batch",
                           "4",
                           "--threads-http",
                           "2",
                           "--batch-size",
                           "64",
                           "--ubatch-size",
                           "16",
                           "--log-verbosity",
                           "4",
                           "--parallel",
                           "1",
                           "--poll",
                           "0",
                           "--n-predict",
                           "128",
                           "--no-warmup",
                           "--no-ui",
                           "--no-slots",
                           "--no-cache-prompt",
                           "--cache-ram",
                           "0",
                           "--no-context-shift",
                           "--offline",
                           "--no-mmproj",
                           "--jinja",
                           "--reasoning",
                           "off",
                           "--chat-template-kwargs",
                           R"({"reasoning_effort":"none","enable_thinking":false})",
                           "--chat-template",
                           calendar(path / "libggml-base.so", model)};
    vector<char *> raw;
    for (auto &a : args)
        raw.push_back(a.data());
    raw.push_back(nullptr);
    fs::current_path(path);
    execv(server.c_str(), raw.data());
    throw runtime_error("observer exec failed");
} catch (const exception &e) {
    cerr << e.what() << '\n';
    return 1;
}
